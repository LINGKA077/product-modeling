"""Offline regression checks for the recipe layer. Does not call either 3D program."""
import sys
import json
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
from recipe import Plan
from family import variants
from test_hardware import Hardware, load as example
from cad import commands
from pdf_ledger import evaluate, template
import pdf_ingest
from tempfile import TemporaryDirectory


def make_pdf(folder, ledger):
    """Make a text page and a raster-only drawing; bind only this test's ledger."""
    pdf = pdf_ingest.modules()
    path = folder / ledger["source"]["file"]
    with pdf.open() as doc, pdf.open() as drawing:
        page = doc.new_page()
        page.insert_text(
            (40, 50),
            "TEST ONLY / Outline 100 x 68 mm, thickness 1.6 mm, R0\n"
            "Mounting 4 x diameter 3.2 mm; max height 15 above / 3.5 below\n"
            "C1 front 10 x 4 mm, A1 right 14 x 7 mm; Z=0; projections 1 and 2 mm",
        )
        scan = drawing.new_page(width=800, height=600)
        scan.draw_rect((150, 130, 650, 470))
        for x in (175, 625):
            for y in (155, 445):
                scan.draw_circle((x, y), 8)
        scan.insert_text((150, 100), "100 x 68 mm / hole centres 5 mm from both edges")
        scan.draw_rect((210, 450, 260, 475))
        scan.insert_text((200, 500), "C1: 17 mm from left")
        scan.draw_rect((625, 205, 660, 275))
        scan.insert_text((662, 240), "A1: 22 mm from back")
        page = doc.new_page(width=800, height=600)
        page.insert_image(page.rect, pixmap=scan.get_pixmap())
        doc.save(str(path), deflate=True)
    ledger["source"]["sha256"] = pdf_ingest.digest(path)
    return path


class Recipes(unittest.TestCase):
    def test_project_inputs_are_not_demo_defaults(self):
        data = Path(__file__).resolve().parents[1] / "data"
        board = json.loads((data / "device.template.json").read_text())
        self.assertFalse(board["demo_pcb"])
        with self.assertRaises(ValueError):
            list(variants(board))
        for stem, spec in variants(dict(example("device"), demo_pcb=False)):
            defaults = json.loads((data / "presets" / (stem + ".json")).read_text())
            self.assertTrue(
                set(defaults).isdisjoint({"board", "mounts", "ports", "demo_pcb", "label"})
            )
            self.assertFalse(spec["demo_pcb"])

    def test_common_datum(self):
        device = example("device")
        device["max_above"] = 27
        device["ports"][0][1] = 16.7
        designs = list(variants(device))
        self.assertEqual(len(designs), 3)
        for _, spec in designs:
            plan = Plan(spec).compile()
            self.assertEqual(plan["spec"]["ports"][0][1], 16.7)
            roof = plan["info"]["assembly_mm"][2] - spec.get("wall", spec.get("sheet"))
            self.assertGreaterEqual(roof - plan["info"]["pcb_top_z"], 28)

    def test_grille(self):
        p = Plan(example("arc")).compile()
        vents = [r for r in p["rays"] if "vent" in r[-1] and r[3] == "clear"]
        self.assertEqual(len(vents), 58 * 15)
        self.assertEqual(p["info"]["assembly_mm"], [107.1, 75.1, 31.2])

    def test_sealed_faces(self):
        s = example("mill")
        for face in ("top_pairs", "bottom"):
            bad = {**s, "vents": {**s["vents"], face: 1}}
            with self.assertRaisesRegex(ValueError, "closed faces"):
                Plan(bad).compile()

    def test_port_collision(self):
        s = example("arc")
        s["ports"][4][1] = 88
        with self.assertRaisesRegex(ValueError, "hits mount"):
            Plan(s).compile()

    def test_grille_density(self):
        s = example("panel")
        s["vent_count"] = 9
        with self.assertRaisesRegex(ValueError, "web"):
            Plan(s).compile()

    def test_tab_and_slot(self):
        p = Plan(example("panel")).compile()
        self.assertEqual(len(p["parts"]), 6)
        for sheet in p["parts"][:2]:
            cuts = sheet["steps"][1]["profiles"]
            slots = [x for x in cuts if x[0] == "rect"]
            self.assertEqual(len(slots), 8)
            for _, x, y, X, Y, r in slots:
                self.assertEqual(sorted([round(X - x, 3), round(Y - y, 3)]), [3.35, 12.55])

    def test_cutter(self):
        s = example("mill")
        s["cutter_d"] = 3.1
        with self.assertRaisesRegex(ValueError, "Cutter blocked"):
            Plan(s).compile()

    def test_crossed_slots(self):
        s = example("plate")
        s["slots"].append([14, 23, 26, 23, 2])
        with self.assertRaisesRegex(ValueError, "web"):
            Plan(s).compile()

    def test_side_axis(self):
        cmds = commands(Plan(example("bracket")).compile())
        slot = next(c["params"] for c in cmds if c["command"] == "sketch.slot.center_to_center")
        self.assertEqual(slot["p0"], [21, -25])
        self.assertEqual(slot["p1"], [43, -25])
        self.assertFalse(any(c["command"].startswith("file.") for c in cmds))

    def test_invalid_name(self):
        s = example("bracket")
        s["parts"][0]["name"] = "../invalid"
        with self.assertRaisesRegex(ValueError, "part names"):
            Plan(s).compile()

    def test_unknown_field(self):
        s = example("mill")
        s["height"] = 42
        with self.assertRaisesRegex(ValueError, "unknown"):
            Plan(s).compile()

    def test_unit_guard(self):
        s = example("plate")
        s["holes"][0][2] = "M4"
        with self.assertRaisesRegex(ValueError, "finite"):
            Plan(s).compile()


class FitReview(unittest.TestCase):
    def setUp(self):
        import fit

        self.fit = fit
        self.device = evaluate(example("pdf-evidence"), "manufacturing")[1]
        self.obs = fit.template(self.device)
        self.obs.update(
            source="test drawing",
            board=[100, 68, 1.6],
            mounts=[[5, 5, 3.2], [95, 5, 3.2], [5, 63, 3.2], [95, 63, 3.2]],
            inventory_reviewed=True,
            overlay_review="C1 front; A1 right",
        )
        for row, values in zip(
            self.obs["inventory"], [("front", "left", 17, 10, 4), ("right", "back", 22, 14, 7)]
        ):
            row.update(zip(["face", "from", "offset", "width", "height"], values))
            row.update(ref="side view", z=0, out=1 if row["label"] == "C1" else 2)

    def test_check_each_face_and_path(self):
        for stem, spec in variants(self.device, True):
            self.assertEqual(Plan(spec).compile()["info"]["fit"]["dimensions"], "unverified")
            spec["fit_evidence"] = self.obs
            result = Plan(spec).compile()["info"]["fit"]
            self.assertEqual(result["paths"][1]["box"][:2], [100, 39])
            self.assertFalse(result["assembly_verified"])
            self.assertEqual(result["dimensions"], "matched")

    def test_stale_recipe_rejected(self):
        spec = dict(variants(self.device, True))["panel"]
        spec["fit_evidence"] = self.obs
        spec["ports"][1][1] += 4
        with self.assertRaisesRegex(ValueError, "Δu=4"):
            Plan(spec).compile()

    def test_swapped_dimensions_and_wrong_datum(self):
        row = self.obs["inventory"][1]
        row.update(width=7, height=14)
        with self.assertRaisesRegex(ValueError, "宽高颠倒"):
            self.fit.compare(self.device, self.obs)
        row.update(width=14, height=7)
        row["from"] = "front"
        with self.assertRaisesRegex(ValueError, "Δu=24"):
            self.fit.compare(self.device, self.obs)

    def test_inventory_and_mount_conflicts(self):
        self.obs["inventory"].append(dict(label="button", action="sealed", ref="approved"))
        self.fit.compare(self.device, self.obs)
        self.obs["inventory"][-1]["action"] = "open"
        with self.assertRaises(ValueError):
            self.fit.compare(self.device, self.obs)
        self.obs["inventory"].pop()
        self.obs["mounts"][1][0] -= 0.1
        with self.assertRaisesRegex(ValueError, "M2"):
            self.fit.compare(self.device, self.obs)

    def test_dxf_units_and_pitch(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "drawing.dxf"
            header = "0 SECTION 2 HEADER 9 $INSUNITS 70 4 0 ENDSEC 0 SECTION 2 ENTITIES "
            entities = "".join(
                f"0 CIRCLE 10 {x+20} 20 {y} 40 1.6 " for x, y in self.device["mounts"]
            )
            data = (header + entities + "0 ENDSEC 0 EOF").replace(" ", "\n")
            path.write_text(data)
            self.assertEqual(self.fit.check_dxf(self.device, path, 3.2)["state"], "pitch_only")
            self.device["mounts"][0][0] += 0.1
            self.assertEqual(self.fit.check_dxf(self.device, path, 3.2)["state"], "conflict")
            path.write_text(data.replace("70\n4", "70\n1"))
            with self.assertRaisesRegex(ValueError, "mm"):
                self.fit.check_dxf(self.device, path, 3.2)

    def test_no_evidence_blocks_before_engine_and_cut(self):
        import subprocess

        with TemporaryDirectory() as tmp:
            job = Path(tmp) / "panel.json"
            job.write_text(json.dumps(dict(variants(self.device, True))["panel"]))
            output = Path(tmp) / "build"
            result = subprocess.run(
                [
                    sys.executable,
                    str(Path(self.fit.__file__).with_name("model.py")),
                    "build",
                    job,
                    "--out",
                    output,
                    "--blender",
                    "nonexistent",
                ],
                capture_output=True,
            )
            self.assertEqual(result.returncode, 2, result.stdout)
            self.assertIn(b"blocked", result.stdout)
            self.assertFalse(output.exists())


class PdfInput(unittest.TestCase):
    def setUp(self):
        self.d = example("pdf-evidence")

    def test_empty_ledger_blocks_both_modes(self):
        for mode in ("concept", "manufacturing"):
            report, _ = evaluate(template(self.d["source"]), mode)
            self.assertIn("board.t", report["blocked"]["missing"])
            self.assertIn("mounts", report["blocked"]["missing"])
            self.assertIn("orientation", report["blocked"])
            self.assertIn("inventory", report["blocked"])

    def test_dimension_chain_to_three_plans(self):
        report, device = evaluate(self.d, "manufacturing")
        self.assertFalse(report["blocked"])
        self.assertFalse(report["manufacturing_ready"])
        self.assertFalse(device["demo_pcb"])
        self.assertEqual(device["ports"][1][:2], ["right", 46])
        self.assertEqual(device["ports"][0][:2], ["front", 17])
        planned = [Plan(s).compile()["info"]["ports"] for _, s in variants(device, True)]
        self.assertEqual(planned, [2, 2, 2])

    def test_assumptions_and_unknown_diameter(self):
        self.d["mounts"][0]["dia"] = None
        self.d["board"]["t"] = [1.5, "assumed", "fixture only"]
        blocked = evaluate(self.d, "manufacturing")[0]["blocked"]
        self.assertIn("M1.dia", blocked["missing"])
        self.assertIn("board.t", blocked["unverified"])
        report, dev = evaluate(self.d, "concept")
        self.assertFalse(report["blocked"])
        self.assertTrue(all(s["label"].startswith("CONCEPT /") for _, s in variants(dev, True)))

    def test_never_omit_a_port(self):
        self.d["ports"][0]["h"] = None
        self.assertIn("P1.h", evaluate(self.d, "concept")[0]["blocked"]["missing"])
        self.d["ports"][1]["z"] = [-2, "measured", "underside fixture"]
        self.assertIn("custom_required", evaluate(self.d, "concept")[0]["blocked"])

    def test_conflict_and_button_travel(self):
        self.d["deferred"] = ["button travel"]
        self.assertIn("deferred", evaluate(self.d, "manufacturing")[0]["blocked"])
        self.d["conflicts"] = ["two inconsistent heights"]
        self.assertIn("conflicts", evaluate(self.d, "concept")[0]["blocked"])

    def test_units_and_false_evidence(self):
        for v in (True, "3.2", float("nan"), -1):
            self.d["mounts"][0]["dia"] = [v, "verified", "hole"]
            with self.assertRaises(ValueError):
                evaluate(self.d, "manufacturing")
        self.d["mounts"][0]["dia"] = [3.2, "verified", "missing-reference"]
        with self.assertRaisesRegex(ValueError, "missing PDF reference"):
            evaluate(self.d, "manufacturing")
        self.d["refs"]["hole"][0] = 3
        with self.assertRaisesRegex(ValueError, "refs.hole"):
            evaluate(self.d, "manufacturing")

    def test_board_boundary_and_reference_edge(self):
        self.d["ports"][0]["from"] = "right"
        self.assertEqual(evaluate(self.d, "concept")[1]["ports"][0][1], 83)
        self.d["ports"][0]["from"] = "front"
        with self.assertRaisesRegex(ValueError, "from"):
            evaluate(self.d, "concept")
        self.d["ports"][0]["from"] = "left"
        self.d["mounts"][2]["y"][0] = 100
        with self.assertRaisesRegex(ValueError, "outside"):
            evaluate(self.d, "concept")

    def test_cli_rejects_unmatched_or_incomplete_source(self):
        import subprocess

        try:
            pdf_ingest.modules()
        except ValueError as exc:
            self.skipTest(str(exc))
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            pdf_path = make_pdf(base, self.d)
            evidence = base / "ledger.json"
            device = base / "device.json"
            args = [
                sys.executable,
                "-X",
                "utf8",
                str(Path(pdf_ingest.__file__)),
                "to-device",
                str(evidence),
                "--pdf",
                str(pdf_path),
                "--out",
                str(device),
            ]
            for error in ("missing", "wrong_file", "complete", "repeat"):
                d = json.loads(json.dumps(self.d))
                if error == "missing":
                    d["board"]["t"] = None
                elif error == "wrong_file":
                    d["source"]["sha256"] = "0" * 64
                evidence.write_text(json.dumps(d), encoding="utf8")
                proc = subprocess.run(args, capture_output=True)
                expected = {"missing": 2, "wrong_file": 1, "complete": 0, "repeat": 1}[error]
                self.assertEqual(proc.returncode, expected, proc.stdout)
                self.assertEqual(device.exists(), error in ("complete", "repeat"))
                self.assertEqual(device.with_suffix(".provenance.json").exists(), device.exists())

    def test_scanned_page_and_overlay(self):
        try:
            pdf = pdf_ingest.modules()
            pdf_ingest.pillow()
        except ValueError as exc:
            self.skipTest(str(exc))
        with TemporaryDirectory() as tmp:
            pdf_path = make_pdf(Path(tmp), self.d)
            out = Path(tmp) / "intake"
            report = pdf_ingest.inspect(pdf_path, out, 72)
            self.assertIn(2, report["candidate_pages"])
            self.assertTrue((out / "contact-sheet.png").is_file())
            self.assertEqual((out / "text/page-002.txt").read_text(encoding="utf8").strip(), "")
            self.assertEqual(
                json.loads((out / "manifest.json").read_text(encoding="utf8"))["source"],
                self.d["source"],
            )
            with self.assertRaises(FileExistsError):
                pdf_ingest.inspect(pdf_path, out)
            with pdf.open(str(pdf_path)) as doc:
                page = pdf_ingest.page_at(doc, 2)
                dev = evaluate(self.d, "manufacturing")[1]
                im = pdf_ingest.overlay(page, self.d["top_view"]["box_pct"], dev)
                self.assertGreater(im.width, im.height)
                with self.assertRaises(ValueError):
                    pdf_ingest.overlay(page, [0, 0, 12, 90], dev)
                with self.assertRaises(ValueError):
                    pdf_ingest.render(page, 144, [50, 50, 40, 80])
                with self.assertRaises(ValueError):
                    pdf_ingest.page_at(doc, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
