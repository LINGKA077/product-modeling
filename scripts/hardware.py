"""BOM only. Never starts Blender, SolidCraft or a cutting export."""
import argparse, sys, json
from pathlib import Path

sys.dont_write_bytecode = True
from hardware_select import Plan, read, require, assess, catalog, fit_stock
from bom_export import export
from hardware_model import cad_job


def prepare(spec, review=None):
    plan = Plan(spec).compile()
    result = assess(plan, review)
    if result["state"] != "blocked":
        from hardware_check import check_counts

        check_counts(result)
    plan["hardware"] = result
    return plan


def write_packet(plan, root, save):
    report = plan["hardware"]
    result = export(root, report, plan["spec"], save)
    m = plan["spec"]["mounts"]
    save(
        "access-template.json",
        plan["spec"].get("mount_access")
        or dict(
            source="",
            mounts=m,
            upper_free_d=[None] * len(m),
            lower_free_d=[None] * len(m),
            nut_driver_d=None,
        ),
    )
    if report["state"] != "blocked":
        save("hardware-cad.json", cad_job(report))
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("spec", type=Path)
    ap.add_argument("--catalog", type=Path)
    ap.add_argument("--review", type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument(
        "--access", type=Path, help="Measured free diameters from a completed access-template.json"
    )
    ap.add_argument(
        "--fit-stock",
        action="store_true",
        help="Explicitly permit taller acrylic posts and PCB sleeves; write a NEW spec",
    )
    args = ap.parse_args()
    spec = read(args.spec)
    old = spec.copy()
    if args.access:
        spec["mount_access"] = read(args.access)
        require(isinstance(spec["mount_access"], dict), "避让记录须为完整对象")
    if args.catalog:
        supplied = read(args.catalog)
        require(isinstance(supplied, dict), "五金库须为 JSON 对象")
        spec["hardware_catalog"] = catalog(supplied)
    if args.fit_stock:
        spec = fit_stock(spec, catalog(spec.get("hardware_catalog")))
    plan = prepare(spec, read(args.review) if args.review else None)
    report = plan["hardware"]
    changes = {
        k: [old[k], spec[k]] for k in ("below", "post_height") if k in spec and spec[k] != old[k]
    }
    if changes:
        report["changes"] = changes
    root = args.out
    root.mkdir(parents=True, exist_ok=False)

    def save(name, data):
        (root / name).write_text(
            json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf8"
        )

    save("spec.json", dict(spec, hardware_catalog=catalog(spec.get("hardware_catalog"))))
    save("catalog.json", catalog(spec.get("hardware_catalog")))
    status = write_packet(plan, root, save)
    status.update(
        action="hardware",
        changes=changes,
        manufacturing_ready=False,
        concept_only=report["concept_only"],
    )
    save("status.json", status)
    print(json.dumps(dict(**status, out=str(root), check="ASSEMBLY.md"), ensure_ascii=False))
    if status["state"] == "blocked":
        sys.exit(2)


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        OSError,
        OverflowError,
        RuntimeError,
    ) as err:
        print(json.dumps({"state": "failed", "error": str(err)}, ensure_ascii=False))
        sys.exit(1)
