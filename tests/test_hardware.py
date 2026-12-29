"""Regression fixtures are synthetic, never a procurement recommendation."""
import json, unittest, sys, subprocess, csv
from tempfile import TemporaryDirectory
from copy import deepcopy
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from hardware_select import ROOT, read, catalog, fit_stock, choose
from hardware import prepare
from hardware_check import check_counts, check_bounds
from hardware_model import cad_parts
from family import evidence_from_device, variants
from pdf_ledger import evaluate
from bom_export import safe


def load(name):
    folder = ROOT / "examples" if name in ("plate", "bracket") else ROOT / "tests" / "fixtures"
    return read(folder / (name + ".json"))


def complete(name="panel"):
    c = catalog()
    c["post"]["usable_depth"] = 6
    for k in ("case", "cnc"):
        c[k]["usable_depth"] = 7.5
    s = load(name)
    s.update(demo_pcb=False, hardware_catalog=c)
    if name == "panel":
        s = fit_stock(s, c)
    s["mount_evidence"] = dict(
        mode="measured",
        source="synthetic fixture only",
        board=s["board"][:],
        mounts=deepcopy(s["mounts"]),
        diameters=[3.2] * 4,
        radius=0,
    )
    s["mount_access"] = dict(
        source="synthetic fixture only",
        mounts=deepcopy(s["mounts"]),
        upper_free_d=[10] * 4,
        lower_free_d=[9] * 4,
        nut_driver_d=8 if name == "panel" else None,
    )
    return s


def result(s, record=None):
    return prepare(s, record)["hardware"]


def has(r, code):
    return any(x["code"] == code for x in r["issues"])


def sign(r):
    return dict(
        fingerprint=r["fingerprint"],
        items={"H01": dict(sku="fixture", source="drawing 01", reviewer="test user")},
    )


class Hardware(unittest.TestCase):
    def test_shared_fasteners_and_seating(self):
        for name, q, length, grip in [
            ("arc", [4], 16, 9.6),
            ("mill", [4, 8], 14, 8.9),
            ("panel", [4, 8, 8, 4, 4, 4, 8], 8, 3.5),
        ]:
            r = result(complete(name))
            self.assertEqual([x["qty"] for x in r["rows"]], q)
            self.assertEqual(len(cad_parts(r)), sum(q))
            self.assertEqual(r["joints"][0]["length_mm"], length)
            self.assertEqual(r["joints"][0]["grip_mm"], grip)
            self.assertEqual(set(row["state"] for row in r["rows"]), {"候选"})
            self.assertFalse(r["purchase_ready"])

    def test_length_fallback_and_projection(self):
        s = complete()
        s["hardware_catalog"]["threads"]["M3"]["lengths"] = [8]
        r = result(s)
        self.assertEqual([j["thread"] for j in r["joints"]], ["M3", "M2.5"])
        self.assertEqual(r["state"], "review")
        self.assertEqual(r["bottom_projection_mm"], 3.5)

    def test_length_tolerance_is_not_nominal(self):
        s = complete("mill")
        s["hardware_catalog"]["cnc"]["usable_depth"] = 5.65
        r = result(s)
        self.assertEqual(r["joints"][0]["length_mm"], 14)
        self.assertTrue(has(r, "length_tolerance"))
        with self.assertRaises(ValueError):
            result(s, sign(r))

    def test_sorted_by_length_margin(self):
        self.assertEqual(choose([16, 14], 10, 4, 7), [16, 14])
        self.assertTrue(
            has(
                result(
                    dict(
                        complete("arc"),
                        hardware_catalog={**catalog(), "case": dict(catalog()["case"], usable_depth=7)},
                    )
                ),
                "length_tolerance",
            )
        )

    def test_totals(self):
        r = result(complete())
        self.assertEqual(len(r["totals"]), 6)
        self.assertEqual(next(x for x in r["totals"] if x["ids"] == ["H03", "H07"])["qty"], 16)

    def test_actual_mount_count(self):
        s = load("panel")
        s["mounts"] = s["mounts"][:3]
        r = result(s)
        self.assertEqual([x["qty"] for x in r["rows"]], [4, 8, 8, 3, 3, 3, 6])
        self.assertEqual(sum(check_counts(r).values()), 35)

    def test_no_shell_hole_substitution(self):
        s = complete()
        s["mount_evidence"]["diameters"][0] = None
        r = result(s)
        self.assertTrue(has(r, "holes"))
        self.assertEqual(r["rows"][4]["state"], "待核")
        self.assertEqual(r["rows"][0]["state"], "候选")

    def test_smallest_hole_and_too_small(self):
        s = complete()
        s["mount_evidence"]["diameters"][2] = 2.7
        r = result(s)
        self.assertEqual([j["thread"] for j in r["joints"]], ["M3", "M2.5"])
        s["mount_evidence"]["diameters"][2] = 2.5
        r = result(s)
        self.assertEqual(r["state"], "blocked")
        self.assertTrue(has(r, "clearance"))

    def test_stale_mounted_positions(self):
        s = complete()
        s["mounts"][0][0] += 1
        with self.assertRaisesRegex(ValueError, "孔径记录"):
            result(s)

    def test_depth_not_pilot(self):
        s = complete("mill")
        s["hardware_catalog"]["cnc"]["usable_depth"] = 3.8
        r = result(s)
        self.assertTrue(has(r, "length"))
        self.assertIsNone(r["joints"][0]["length_mm"])
        s["hardware_catalog"]["cnc"]["usable_depth"] = 11
        self.assertTrue(has(result(s), "depth"))

    def test_pilot_and_head(self):
        s = complete("mill")
        s["pilot_d"] = 2.5
        s["counterbore"] = [4.55, 1.6]
        r = result(s)
        self.assertTrue(has(r, "cb_width"))
        self.assertTrue(has(r, "pilot"))
        self.assertAlmostEqual(r["bottom_projection_mm"], 0.9)

    def test_counterbore_uses_max_not_nominal_head(self):
        s = complete("mill")
        s["counterbore"] = [4.65, 1.6]
        self.assertTrue(has(result(s), "cb_width"))

    def test_opposing_screws(self):
        s = complete()
        c = s["hardware_catalog"]
        c["post"]["usable_depth"] = 32
        c["threads"]["M3"]["lengths"] = [22, 24]
        r = result(s)
        self.assertIsNone(r["joints"][0]["length_mm"])
        self.assertEqual(r["state"], "blocked")

    def test_no_unsafe_round_up(self):
        self.assertEqual(choose([12, 8, 6], 3.5, 4, 4.49), [])
        self.assertEqual(choose([10, 8], 3.5, 4.5, 6.5), [8, 10])

    def test_stock_raises_both_and_recomputes_windows(self):
        s = load("panel")
        s["below"] = 6.2
        old = deepcopy(s)
        new = fit_stock(s, catalog())
        self.assertEqual(s, old)
        self.assertEqual((new["below"], new["post_height"]), (7, 35))
        self.assertEqual(new["ports"], s["ports"])
        self.assertEqual(new["mounts"], s["mounts"])
        a, b = [prepare(t) for t in [old, new]]
        self.assertGreaterEqual(new["post_height"] - new["below"], s["post_height"] - s["below"])
        self.assertAlmostEqual(
            b["parts"][2]["steps"][1]["profiles"][0][2] - a["parts"][2]["steps"][1]["profiles"][0][2],
            0.8,
        )
        c = catalog()
        c["post"]["lengths"] = [30]
        with self.assertRaisesRegex(ValueError, "净空"):
            fit_stock(s, c)

    def test_stock_wrong_kind(self):
        with self.assertRaises(ValueError):
            fit_stock(load("arc"), catalog())

    def test_tool_and_board_access(self):
        s = complete()
        s["mount_access"]["upper_free_d"][2] = 7.9
        self.assertTrue(has(result(s), "access_fit"))
        s["mount_access"]["nut_driver_d"] = 45
        self.assertTrue(has(result(s), "tool_collision"))

    def test_insert_must_be_matched(self):
        s = complete("arc")
        s.update(pilot_d=3.6, boss_od=7.2, ports=[])
        with self.assertRaisesRegex(ValueError, "insert"):
            result(s)
        c = s["hardware_catalog"]
        c["case"].update(
            insert=dict(od=4, hole=3.6, length=5.5, min_depth=6, source="dummy fixture"),
            min_engagement=3,
            usable_depth=5.2,
        )
        r = result(s)
        self.assertEqual(check_counts(r)["H02"], 4)
        self.assertEqual(r["joints"][0]["length_mm"], 14)
        c["case"]["insert"]["od"] = 4.5
        self.assertTrue(has(result(s), "insert_fit"))

    def test_review_bound_to_geometry_and_catalog(self):
        s = complete()
        r = result(s)
        signed = sign(r)
        approved = result(s, signed)
        self.assertEqual(approved["rows"][0]["state"], "规格已人审")
        self.assertEqual(approved["rows"][1]["state"], "候选")
        self.assertFalse(approved["purchase_ready"])
        for change in ("catalog", "geo"):
            other = deepcopy(s)
            if change == "geo":
                other["sheet"] = 3.1
            else:
                other["hardware_catalog"]["limits"]["end_margin"] = 0.6
            with self.assertRaisesRegex(ValueError, "签核"):
                result(other, signed)

    def test_concept_review_blocked(self):
        for name in ("panel", "arc", "mill"):
            s = load(name)
            r = result(s)
            with self.assertRaisesRegex(ValueError, "不能签核"):
                result(s, sign(r))

    def test_invalid_catalog(self):
        for v in (True, -1, 0, "M3", float("nan")):
            c = catalog()
            c["threads"]["M3"]["lengths"] = [v]
            with self.assertRaises(ValueError):
                catalog(c)

    def test_readback_guards(self):
        r = result(complete())
        r["pieces"].pop()
        with self.assertRaises(ValueError):
            check_counts(r)
        for invalid in ({}, {"A": [[1, 2, 3], [4, 5, 6]]}, {"A": [[]]}):
            with self.assertRaises(ValueError):
                check_bounds(invalid, {"A": [[1, 2, 3], [4, 5, 7]]}, 0.025)

    def test_reject_lost_pdf_sidecar(self):
        with TemporaryDirectory() as tmp:
            dev = evaluate(load("pdf-evidence"), "manufacturing")[1]
            with self.assertRaisesRegex(ValueError, "provenance"):
                evidence_from_device(Path(tmp) / "device.json", dev)

    def test_source_sidecar_and_unverified_dia(self):
        with TemporaryDirectory() as d:
            side = Path(d) / "device.provenance.json"
            ledger = load("pdf-evidence")
            for mode in ("manufacturing", "concept"):
                if mode == "concept":
                    ledger["mounts"][0]["dia"] = [3.2, "assumed", "fixture"]
                review, dev = evaluate(ledger, mode)
                review["matched_pdf"] = True
                side.write_text(json.dumps(dict(review=review, ledger=ledger)), encoding="utf8")
                path = Path(d) / "device.json"
                proof = evidence_from_device(path, dev)
                self.assertEqual(proof["diameters"][0], None if mode == "concept" else 3.2)
                for _, spec in variants(dev, True):
                    spec["mount_evidence"] = proof
                    self.assertEqual(has(result(spec), "holes"), mode == "concept")
                dev["board"][0] += 1
                with self.assertRaisesRegex(ValueError, "Evidence"):
                    evidence_from_device(path, dev)

    def test_bad_access_and_overlapping_points(self):
        s = complete()
        s["mount_access"]["upper_free_d"][2] = None
        with self.assertRaises(ValueError):
            result(s)
        s = complete()
        s["mount_access"]["mounts"][0][0] += 1
        with self.assertRaisesRegex(ValueError, "孔位已变"):
            result(s)

    def test_csv_safe(self):
        for value in ["   =1+1", "\t@SUM(1)", "+123", "-22", "\n=2+3"]:
            self.assertTrue(safe(value).startswith("'"))

    def test_bom_cli_is_offline_and_no_overwrite(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec = complete()
            job = root / "spec.json"
            job.write_text(json.dumps(spec), encoding="utf8")
            dest = root / "run"
            cmd = [
                sys.executable,
                "-X",
                "utf8",
                str(ROOT / "scripts/hardware.py"),
                str(job),
                "--out",
                str(dest),
            ]

            def invoke(args):
                return subprocess.run(args, capture_output=True, encoding="utf8")

            run = invoke(cmd)
            self.assertEqual(run.returncode, 0, run.stdout)
            r = read(dest / "hardware.json")
            self.assertEqual(invoke(cmd).returncode, 1)
            self.assertFalse(list(dest.rglob("*.dxf")))
            self.assertFalse(list(dest.rglob("*.blend")))
            self.assertFalse(list(dest.rglob("*.sc")))
            ET.parse(dest / "assembly.svg")
            self.assertIn("H07", (dest / "ASSEMBLY.md").read_text(encoding="utf8"))
            with (dest / "BOM.csv").open(encoding="utf-8-sig") as f:
                self.assertEqual(len(list(csv.reader(f))), 8)
            template = read(dest / "access-template.json")
            self.assertEqual(template, spec["mount_access"])
            self.assertEqual(result(read(dest / "spec.json"))["fingerprint"], r["fingerprint"])
            if read(dest / "status.json")["xlsx"]:
                with ZipFile(dest / "BOM.xlsx") as z:
                    self.assertIsNone(z.testzip())
                    ET.fromstring(z.read("xl/worksheets/sheet4.xml"))
            spec["hardware_catalog"]["post"]["usable_depth"] = 2
            job.write_text(json.dumps(spec), encoding="utf8")
            fail = invoke(cmd[:-1] + [str(root / "blocked")])
            self.assertEqual(fail.returncode, 2)
            self.assertFalse((root / "blocked/hardware-cad.json").exists())
            self.assertTrue((root / "blocked/ASSEMBLY.md").is_file())
            plan = invoke(
                cmd[:3]
                + [str(ROOT / "scripts/model.py"), "plan", str(job), "--out", str(root / "plan")]
            )
            self.assertEqual(plan.returncode, 2)
            self.assertFalse((root / "plan/commands.json").exists())
