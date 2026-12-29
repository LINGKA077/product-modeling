"""Expand one board datum into editable, explicitly provisional manufacturing variants."""
import sys, argparse, json
from pathlib import Path

sys.dont_write_bytecode = True
from recipe import Plan, fields, require, pos, nums


def evidence_from_device(path, data):
    # Sidecar emitted by pdf_ingest (also handles existing v1.1 projects).
    from pdf_ledger import evaluate

    side = path.with_suffix(".provenance.json")
    if not side.exists():
        require(" | PDF " not in data["source"], "PDF 证据文件缺失；保留同名 .provenance.json，或重新执行 to-device")
        return None
    record = json.loads(side.read_text(encoding="utf-8-sig"))
    ledger, review = record["ledger"], record["review"]
    checked, original = evaluate(ledger, review["mode"])
    require(
        not checked["blocked"] and review["matched_pdf"] is True and original == data,
        "Evidence does not match this board; rerun to-device from original PDF",
    )
    holes = [
        r["dia"][0] if r["dia"] and r["dia"][1] in ("verified", "measured") else None
        for r in ledger["mounts"]
    ]
    radius = ledger["board"]["r"]
    return dict(
        mode=review["mode"],
        source=data["source"],
        board=data["board"],
        mounts=data["mounts"],
        diameters=holes,
        radius=radius[0] if radius and radius[1] in ("verified", "measured") else None,
    )


def variants(data, adapt=False):
    fields(data, "board ports mounts demo_pcb source datum max_above max_below margin")
    require(
        data["datum"] == "PCB front-left, X right, Y back, Z up",
        "Transform the source to the documented PCB datum first",
    )
    require(
        isinstance(data["source"], str) and data["source"].strip(),
        "Record the source or state assumption",
    )
    pos(data["board"], 3, "board")
    a, b, m = nums([data["max_above"], data["max_below"], data["margin"]], 3, "envelope")
    require(min(a, b) >= 0 and m > 0, "Need nonnegative heights and positive margin")
    require(
        isinstance(data["mounts"], list) and isinstance(data["ports"], list),
        "Confirm mounting points and ports; use [] only if absent",
    )
    high = max([a] + [p[3] for p in data["ports"]]) + m
    low = b + m
    folder = Path(__file__).resolve().parents[1] / "data" / "presets"
    for stem in ("arc", "mill", "panel"):
        spec = json.loads((folder / (stem + ".json")).read_text(encoding="utf-8-sig"))
        for key in ("board", "ports", "mounts", "demo_pcb"):
            spec[key] = data[key]
        spec["label"] = (
            "CONCEPT / " + stem.upper() if data["source"].startswith("CONCEPT / UNVERIFIED") else ""
        )
        if adapt:
            # Only change template defaults, never move board holes or connector centres.
            sides = {row[0] for row in data["ports"]}
            if stem == "panel":
                if sides.intersection({"back", "right"}):
                    spec["vent_count"] = 0
            else:
                if "back" in sides:
                    spec["vents"]["rear"] = 0
                if data["mounts"]:
                    w, d, _ = data["board"]
                    edge = min(min(x, y, w - x, d - y) for x, y in data["mounts"])
                    spec["gap"] = max(
                        spec["gap"],
                        round(spec["boss_od"] / 2 + spec.get("cutter_d", 0) + 0.15 - edge, 4),
                    )
        spec["below"] = max(spec["below"], low)
        if stem != "panel":
            spec["above"] = max(spec["above"], high + spec["port_clearance"] + spec["min_web"])
        else:
            spec["post_height"] = max(
                spec["post_height"],
                spec["below"]
                + data["board"][2]
                + high
                + spec["port_clearance"]
                + spec["min_web"]
                + 0.3,
            )
        yield stem, spec


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("device", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--adapt",
        action="store_true",
        help="Adjust provisional vent banks and wall gaps to occupied faces / bosses; review thermal and plug reach.",
    )
    a = p.parse_args()
    data = json.loads(a.device.read_text(encoding="utf-8-sig"))
    proof = evidence_from_device(a.device, data)
    side = a.device.with_suffix(".fit.json")
    fit = None
    if side.exists():
        from fit import compare

        fit = json.loads(side.read_text(encoding="utf-8-sig"))
        compare(dict(data, mount_evidence=proof), fit)
        if proof is not None:
            ledger = json.loads(
                a.device.with_suffix(".provenance.json").read_text(encoding="utf-8-sig")
            )["ledger"]
            observed = {row["label"]: row for row in fit["inventory"]}
            for port in ledger["ports"]:
                if port["out"] is not None:
                    require(
                        observed[port["label"]]["out"] == port["out"][0], port["label"] + " 外伸冲突"
                    )
        if proof is None:
            proof = dict(
                mode="manufacturing",
                source=fit["source"],
                board=data["board"],
                mounts=data["mounts"],
                diameters=[h[2] for h in fit["mounts"]],
                radius=None,
            )
    elif not data["demo_pcb"]:
        print("UNVERIFIED: 缺少独立复核，先用 fit.py --init 生成", side)
    jobs = list(variants(data, a.adapt))
    if a.adapt:
        original = dict(variants(data))
        for name, spec in jobs:
            changed = {k: v for k, v in spec.items() if original[name][k] != v}
            if changed:
                print(name, "template changes:", changed, "; recheck plug reach and cooling")
    a.out.mkdir(parents=True, exist_ok=False)
    (a.out / "source.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8"
    )
    fail = False
    for name, spec in jobs:
        if fit is not None:
            spec["fit_evidence"] = fit
        if proof:
            spec["mount_evidence"] = proof
        f = a.out / (name + ".json")
        f.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf8")
        try:
            Plan(spec).compile()
            print(f, "=> planned; check provisional dimensions and hardware")
        except (KeyError, TypeError, ValueError, IndexError) as err:
            print(f, "=> revise:", err)
            fail = True
    if fail:
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError, IndexError) as exc:
        sys.exit(str(exc))
