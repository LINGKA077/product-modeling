"""Compile the shared plan to SolidCraft's documented command format."""
import json, subprocess
from recipe import require


def commands(plan):
    s = plan["spec"]
    out = []

    def do(command, **params):
        out.append(dict(command=command, params=params))

    params = {
        "case": {"PilotDia": s.get("pilot_d"), "PassDia": s.get("pass_d")},
        "plate": {"PlateT": s.get("size", [0] * 3)[2]},
    }.get("case" if s["kind"] == "cnc" else s["kind"], {})
    for k, v in params.items():
        do("parameters.add", name=k, expression=f"{v} mm")
    for part in plan["parts"]:
        name = part["name"]
        for step in part["steps"]:
            axis = step["axis"]
            z, Z = step["lo"], step["hi"]
            op = step["op"]
            param = step["param"]
            do("sketch.create", plane={"X": "YZ", "Y": "XZ", "Z": "XY"}[axis], offset=z)
            for typ, *v in step["profiles"]:
                if typ == "poly":
                    do(
                        "sketch.line",
                        points=[[x, -y if axis == "Y" else y] for x, y in v],
                        closed=True,
                        infer=False,
                    )
                    continue
                x, y = v[:2]
                y = -y if axis == "Y" else y
                if typ == "circle":
                    do(
                        "sketch.circle.center",
                        center=[x, y],
                        radius=param + "/2" if param in ("PassDia", "PilotDia") else v[2],
                    )
                else:
                    X, Y, r = v[2:]
                    Y = -Y if axis == "Y" else Y
                    if typ == "slot":
                        do("sketch.slot.center_to_center", p0=[x, y], p1=[X, Y], width=r)
                    else:
                        p = dict(p0=[x, min(y, Y)], p1=[X, max(y, Y)])
                        if r:
                            do("sketch.rectangle.rounded", **p, radius=r)
                        else:
                            do("sketch.rectangle.two_point", **p)
            do("sketch.finish")
            target = dict(body_name=name) if op == "new" else dict(targets=[name])
            h = Z - z if param != "PlateT" else ("PlateT" if op == "new" else "PlateT + 2 mm")
            do("solid.extrude", operation=op, distance=h, **target)
            if step["rim"]:
                _, x, y, X, Y, r = step["profiles"][0]
                do(
                    "solid.fillet",
                    body=name,
                    edges=[[(x + X) / 2, y, Z if step["rim"] > 0 else z]],
                    radius=abs(step["rim"]),
                )
        color = {"chalk": "#E7E4DA", "ink": "#253649", "alloy": "#A8B3BD"}[s["finish"]]
        do(
            "appearance.assign",
            bodies=[name],
            color=("#233345" if name == "Base" and s["kind"] in ("case", "cnc", "acrylic") else color),
        )
    if len(plan["parts"]) > 1:
        do("inspect.interference")
    do("inspect.measure")
    return out


def run(cli, root, plan, save):
    def call(args):
        p = subprocess.run(
            [cli, *args], cwd=root, capture_output=True, encoding="utf8", errors="replace"
        )
        with (root / "cad.log").open("a", encoding="utf8") as f:
            print(*args, "\n", p.stderr, file=f)
        if p.returncode:
            raise ValueError("SolidCraft: " + (p.stderr or p.stdout)[-1100:])
        return p.stdout

    def read(fn):
        return json.loads((root / fn).read_text(encoding="utf8"))

    def check(report, tol=0.025, native=True, subset=None):
        expect = plan["parts"] if subset is None else subset
        rows = report["bodies"]
        require(len(rows) == len(expect), "CAD body count mismatch")
        remaining = list(rows)
        for part in expect:

            def match(b):
                box = b["bbox"]
                return (not native or b["name"] == part["name"]) and all(
                    abs(a - u) <= tol
                    for va, vb in zip(part["bounds"], [box["min"], box["max"]])
                    for a, u in zip(va, vb)
                )

            row = next((b for b in remaining if match(b)), None)
            require(
                row and row.get("closed") and row["volume_mm3"] > 0,
                f"CAD: {part['name']} not closed or bounds mismatch; read measurement",
            )
            if not native:
                original = next(item for item in res[-1]["bodies"] if item["name"] == part["name"])
                require(
                    abs(original["volume_mm3"] - row["volume_mm3"])
                    < max(0.025, original["volume_mm3"] * 0.0002),
                    part["name"] + ": STEP volume differs",
                )
            remaining.remove(row)

    if "hardware" in plan:
        from hardware_check import cad_check

        call(
            [
                "run",
                "hardware-cad.json",
                "--param-check",
                "strict",
                "--save",
                "hardware.sc",
                "--json-out",
                "hardware-steps.json",
                "--results",
            ]
        )
        call(["eval", "hardware.sc", "--json-out", "hardware-reopened.json"])
        save("hardware-cad-check.json", cad_check(plan["hardware"], read("hardware-reopened.json")))
    cmds = commands(plan)
    save("commands.json", dict(commands=cmds))
    call(
        [
            "run",
            "commands.json",
            "--param-check",
            "strict",
            "--results",
            "--json-out",
            "steps.json",
            "--save",
            "design.sc",
        ]
    )
    res = read("steps.json")
    require(len(res) == len(cmds), "Unexpected CAD result length")
    warnings = []
    for i, (cmd, r) in enumerate(zip(cmds, res)):
        if r.get("warning"):
            warnings.append([i, r["warning"]])
        if cmd["command"] == "solid.extrude":
            p = cmd["params"]
            expected = [p["body_name"]] if p["operation"] == "new" else p["targets"]
            require(
                r.get("created_bodies" if p["operation"] == "new" else "changed_bodies") == expected,
                f"CAD step {i} did not change expected body",
            )
    if len(plan["parts"]) > 1:
        r = res[-2]
        require(
            r.get("count") == 0
            and not any(
                r.get(k)
                for k in (
                    "unchecked",
                    "truncated",
                    "budget_exceeded",
                    "pairs_not_checked",
                    "skipped_pairs",
                    "pairs_excluded",
                )
            ),
            "CAD interference or incomplete check: see steps.json",
        )
    check(res[-1])
    call(["eval", "design.sc", "--json-out", "reopened.json"])
    check(read("reopened.json"))
    exports = [
        dict(
            command="file.export",
            params=dict(
                path=b["name"] + ".stl",
                bodies=[b["name"]],
                chord=0.01,
                flat_faces="compact",
                curved_faces="chord",
            ),
        )
        for b in plan["parts"]
    ]
    if len(plan["parts"]) > 1:
        exports.extend(
            dict(command="file.export", params=dict(path=b["name"] + ".step", bodies=[b["name"]]))
            for b in plan["parts"]
        )
    save("export.json", dict(commands=exports))
    call(
        [
            "run",
            "export.json",
            "--in",
            "design.sc",
            "--out",
            "design.step",
            "--param-check",
            "strict",
        ]
    )
    call(["eval", "design.step", "--json-out", "step_readback.json"])
    check(read("step_readback.json"), 0.05, False)
    if len(plan["parts"]) > 1:
        for part in plan["parts"]:
            row = json.loads(call(["eval", part["name"] + ".step"]))
            check(row, 0.05, False, [part])
    if plan["spec"]["kind"] == "acrylic":
        counts = {}
        for stem, expected in read("cut_readback.json")["files"].items():
            inquiry = [
                dict(command="sketch.create", params=dict(plane="XY")),
                dict(command="sketch.insert_dxf", params=dict(path=f"cut/{stem}.dxf")),
                dict(command="sketch.solve", params={}),
            ]
            save("dxf_check.json", dict(commands=inquiry))
            result = json.loads(call(["run", "dxf_check.json", "--results"]))[-1]
            require(
                result["profiles"] == expected["closed_contours"] and not result["failing"],
                f"{stem}: imported DXF profile count or solve mismatch",
            )
            counts[stem] = result["profiles"]
        save("dxf_profiles.json", counts)
    if plan["spec"]["kind"] == "cnc":
        call(
            [
                "snapshot",
                "design.sc",
                "--section",
                f"y={plan['spec']['mounts'][0][1]}",
                "--view",
                "back",
                "--no-grid",
                "--no-axes",
                "--out",
                "cad_section.png",
            ]
        )
    for view in ("iso", "top", "front"):
        r = json.loads(
            call(
                [
                    "snapshot",
                    "design.sc",
                    "--view",
                    view,
                    "--no-grid",
                    "--no-axes",
                    "--out",
                    f"cad_{view}.png",
                ]
            )
        )
        require(not r.get("failed_features"), f"Failed features in {view}")
    save(
        "cad.json",
        dict(
            reopened=True,
            step_bounds=True,
            single_step_checks=len(plan["parts"]) if len(plan["parts"]) > 1 else 0,
            warnings=warnings,
            interference=res[-2] if len(plan["parts"]) > 1 else None,
        ),
    )
    return warnings
