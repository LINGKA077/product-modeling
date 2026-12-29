"""Entry point for standalone agents. Only creates new run directories."""
import argparse, json, os, sys, shutil, subprocess
from pathlib import Path

sys.dont_write_bytecode = True
from recipe import Plan, require
import cad
import hardware
from hardware_select import KINDS, catalog

HERE = Path(__file__).resolve().parent


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def show(obj):
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def run():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["plan", "build", "render", "audit"])
    ap.add_argument("input", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--engine", choices=["both", "blender", "solidcraft"], default="both")
    ap.add_argument("--quality", choices=["none", "draft", "final"], default="draft")
    ap.add_argument("--part", action="append")
    ap.add_argument(
        "--review", type=Path, help="Human-checked SKU records for this exact enclosure"
    )
    ap.add_argument("--blender", default=os.environ.get("BLENDER_BIN", "blender"))
    ap.add_argument("--cad", default=os.environ.get("SOLIDCRAFT_CLI", "solidcraft-cli"))
    ap.add_argument(
        "--draft-unverified", action="store_true", help="Explicitly authorized geometry draft only"
    )
    a = ap.parse_args()
    require(not a.review or a.action in ("plan", "build"), "--review only for plan/build")
    path = a.input.resolve(strict=True)
    stage = a.action
    if stage in ("build", "plan"):
        require(path.suffix.lower() == ".json", "Expected JSON specification")
        spec = read(path)
        if spec["kind"] in KINDS:
            if stage == "build" and not spec.get("fit_evidence") and a.draft_unverified:
                require(not a.review, "未核草案不能签核")
                spec = dict(spec, label="CONCEPT / UNVERIFIED")
            plan = hardware.prepare(spec, read(a.review) if a.review else None)
            result = plan["hardware"]
            plan["info"]["hardware"] = {
                "state": result["state"],
                "flags": [x["code"] for x in result["issues"] if x["level"] != "check"],
                "purchase_ready": False,
            }
        else:
            require(not a.review, "--review requires a supported enclosure")
            plan = Plan(spec).compile()
        show(plan["info"])
        if (
            stage == "build"
            and "hardware" in plan
            and not spec["demo_pcb"]
            and plan["info"]["fit"]["dimensions"] != "matched"
            and not a.draft_unverified
        ):
            show(
                dict(
                    state="blocked",
                    reason="缺少独立复核：fit.py --init → 填写同名 .fit.json → family.py。仅经授权的概念草稿可用 --draft-unverified。",
                )
            )
            sys.exit(2)
        if stage == "plan" and a.out is None:
            if plan.get("hardware", {}).get("state") == "blocked":
                show({"state": "blocked", "issues": plan["hardware"]["issues"]})
                sys.exit(2)
            return
    elif stage == "render":
        require(
            path.is_dir()
            and (path / "model.blend").is_file()
            and read(path / "status.json")["state"] == "review"
            and read(path / "status.json")["action"] == "build",
            "render requires a completed build directory",
        )
        plan = read(path / "plan.json")
        require(a.quality != "none", "Choose draft or final")
    else:
        require(
            path.suffix.lower() == ".blend" and a.part,
            "audit needs a .blend and --part ExactObjectName (repeatable)",
        )
        plan = {"audit": a.part}
    use_b = stage != "plan" and (stage != "build" or a.engine != "solidcraft")
    use_sc = stage == "build" and a.engine != "blender"

    def exe(value):
        p = shutil.which(value)
        require(p, f"Executable not found: {value}. Supply --cad / --blender or set PATH.")
        return str(Path(p).resolve())

    blender = exe(a.blender) if use_b else None
    sc = exe(a.cad) if use_sc else None
    require(a.out, "Specify --out NEW_DIRECTORY")
    root = a.out.resolve()
    root.mkdir(parents=True, exist_ok=False)

    def save(fn, data):
        (root / fn).write_text(
            json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf8"
        )

    def bpy(mode, blend=None):
        args = [blender, "-b", "--factory-startup", "--disable-autoexec"]
        if blend:
            args.append(str(blend))
        args += [
            "--python-exit-code",
            "1",
            "-P",
            str(HERE / "worker.py"),
            "--",
            mode,
            str(root),
            a.quality,
        ]
        log = root / (mode + ".log")
        show({"stage": mode})
        env = os.environ.copy()
        if (
            mode == "studio"
            and env.get("STUDIO_DEVICE", "").upper() == "OPTIX"
            and not env.get("OPTIX_CACHE_PATH")
        ):
            cache = root / "optix"
            cache.mkdir()
            env["OPTIX_CACHE_PATH"] = str(cache)
        with log.open("wb") as f:
            p = subprocess.run(args, cwd=root, stdout=f, stderr=subprocess.STDOUT, env=env)
        require(
            not p.returncode,
            f"{mode}: {log.name}\n" + log.read_text(encoding="utf8", errors="replace")[-950:],
        )

    if stage in ("build", "plan"):
        export_spec = plan["spec"]
        if "hardware" in plan:
            export_spec = dict(
                export_spec, hardware_catalog=catalog(export_spec.get("hardware_catalog"))
            )
        save("spec.json", export_spec)
        save("summary.json", plan["info"])
    save("plan.json", plan)
    status = dict(
        state="running", action=stage, engine=a.engine if stage == "build" else None, warnings=[]
    )
    if plan.get("spec", {}).get("label", "").startswith("CONCEPT /"):
        status.update(concept_only=True, manufacturing_ready=False)
        status["warnings"].append(
            "CONCEPT / UNVERIFIED: geometry tests do not confirm board fit. See device provenance."
        )
    if "hardware" in plan:
        fit = plan["info"].get("fit", {})
        status["dimensions"] = fit.get("dimensions", "unverified")
        status["assembly_verified"] = False
        status["proxy_meshes_tested"] = None
        if status["dimensions"] != "matched":
            status["warnings"].append("尺寸未独立复核；仅限概念展示，禁止加工。")
        if not plan["info"]["vents"]:
            status["warnings"].append("无通风槽；需核对散热方案。")
        status.update(
            concept_only=plan["hardware"]["concept_only"] or status["dimensions"] != "matched",
            purchase_ready=False,
            manufacturing_ready=False,
        )
    save("status.json", status)
    try:
        if stage in ("plan", "build") and "hardware" in plan:
            save("catalog.json", catalog(plan["spec"].get("hardware_catalog")))
            status["hardware"] = hardware.write_packet(plan, root, save)
            status["purchase_ready"] = status["manufacturing_ready"] = False
            if plan["hardware"]["concept_only"]:
                status["concept_only"] = True
            if status["hardware"]["state"] == "blocked":
                status.update(
                    state="blocked",
                    reason="Hardware conflict: inspect ASSEMBLY.md before geometry export",
                )
                save("status.json", status)
                show(status)
                sys.exit(2)
        if stage == "plan":
            save("commands.json", dict(commands=cad.commands(plan)))
        if stage == "build" and plan["spec"]["kind"] == "acrylic":
            import flat

            flat.make(root, plan, save)
        if use_sc:
            show({"stage": "cad"})
            status["warnings"].extend(cad.run(sc, root, plan, save))
        if stage == "audit":
            bpy("audit", path)
            status["warnings"].extend(read(root / "audit.json")["issues"])
        if stage == "build" and use_b:
            bpy("bridge" if use_sc else "native")
            bpy("verify", root / "model.blend")
            if "hardware" in plan:
                tested = read(root / "verify.json")["proxy_meshes_tested"]
                status["proxy_meshes_tested"] = tested
                require(tested >= len(plan["info"]["fit"]["paths"]), "缺少接口通道代理")
                if not tested:
                    status["warnings"].append("未执行代理碰撞检查；壳体无干涉不代表主板适配。")
            bpy("reimport")
            if plan["spec"]["kind"] == "case":
                bpy("printcheck")
        if use_b and stage != "audit" and a.quality != "none":
            bpy("studio", (path if stage == "render" else root) / "model.blend")
            from sheet import assemble

            if not assemble(root):
                status["warnings"].append("Pillow unavailable: inspect individual PNGs.")
        status["state"] = "planned" if stage == "plan" else "review"
    except Exception as e:
        status.update(state="failed", reason=str(e))
        save("status.json", status)
        raise
    save("status.json", status)
    show(dict(**status, output=str(root)))


if __name__ == "__main__":
    try:
        run()
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        RuntimeError,
        AttributeError,
    ) as exc:
        show({"state": "failed", "error": str(exc)})
        sys.exit(1)
