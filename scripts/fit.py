"""Independent drawing observations, never inferred from the proposed windows."""
import argparse
import json
import math
from itertools import combinations
import sys
from pathlib import Path

from recipe import fields, nums, pos, require
from pdf_ledger import port_center, text


def template(device):
    return dict(
        source="",
        board=[None] * 3,
        mounts=[[None] * 3 for _ in device["mounts"]],
        inventory=[
            {
                "label": p[4],
                "action": "open",
                "face": None,
                "from": None,
                "offset": None,
                "width": None,
                "height": None,
                "z": None,
                "out": None,
                "ref": "",
            }
            for p in device["ports"]
        ],
        inventory_reviewed=False,
        overlay_review="",
        conflicts=[],
    )


def compare(s, obs):
    fields(obs, "source board mounts inventory inventory_reviewed overlay_review conflicts")
    require(text(obs["source"]) and text(obs["overlay_review"]), "记录复核来源和叠图观察，不可只写通过")
    require(obs["inventory_reviewed"] is True, "请核对所有接口、按键、卡槽、排线")
    require(isinstance(obs["conflicts"], list) and not obs["conflicts"], "未解决的尺寸冲突")
    require(pos(obs["board"], 3, "复核板框") == s["board"], "板框/厚度冲突")
    holes = obs["mounts"]
    require(isinstance(holes, list) and len(holes) == len(s["mounts"]), "安装孔数量不一致")
    for i, (hole, xy) in enumerate(zip(holes, s["mounts"]), 1):
        pos(hole, 3, f"M{i}: X,Y,孔径")
        require(hole[:2] == xy, f"M{i} 孔心冲突：复核 {hole[:2]} / 设计 {xy}")
    proof = s.get("mount_evidence")
    if proof:
        require(all(v is None or v == h[2] for v, h in zip(proof["diameters"], holes)), "孔径冲突")
    ports = {p[4]: p for p in s["ports"]}
    require(len(ports) == len(s["ports"]), "每个开窗需要唯一标签")
    require(isinstance(obs["inventory"], list), "inventory 必须是列表")
    seen, errors, checked = set(), [], []
    for row in obs["inventory"]:
        name, action = row["label"], row["action"]
        require(text(name) and name not in seen and text(row["ref"]), "重复标签或缺出处: " + str(name))
        seen.add(name)
        if action in ("internal", "sealed"):
            fields(row, "label action ref")
            require(name not in ports, name + " 标为内部/封闭却存在开窗")
            continue
        fields(row, "label action face from offset width height z out ref")
        require(action == "open" and name in ports, name + " 未解决或漏开窗")
        face, u, width, height = ports[name][:4]
        w, h = pos([row["width"], row["height"]], 2, name + " 宽高")
        z, out = nums([row["z"], row["out"]], 2, name + " 底高与外伸")
        require(z == 0, name + " 底高非零，需 custom 或原生路线")
        f = row["face"]
        actual = port_center(s["board"], f, row["from"], row["offset"], w, name)
        require(actual is not None, name + " 缺中心距")
        if face != f or abs(actual - u) > 1e-6 or (width, height) != (w, h):
            hint = "，疑似宽高颠倒" if w != h and (width, height) == (h, w) else ""
            errors.append(
                f"{name}: 复核 {f} u={actual} {w}×{h} / 设计 {face} u={u} {width}×{height}, Δu={u-actual:.6g} mm{hint}"
            )
        checked.append([f, actual, w, h, name, out])
    missing = sorted(ports.keys() - seen)
    require(not missing, "缺复核: " + str(missing))
    require(not errors, " | ".join(errors))
    return checked


def screen(s, info):
    obs = s.get("fit_evidence")
    paths = []
    if obs is not None:
        require(not s["demo_pcb"], "示例板不能绑定实物复核")
        w, d, _ = s["board"]
        z = info["pcb_top_z"]
        reach = (
            info["wall_gap"] + s["sheet"] if s["kind"] == "acrylic" else s["gap"] + s["wall"]
        ) + 1
        for face, u, b, h, name, out in compare(s, obs):
            a, c = u - b / 2, u + b / 2
            bounds = {
                "front": [a, -reach, c, 0],
                "back": [a, d, c, d + reach],
                "left": [-reach, a, 0, c],
                "right": [w, a, w + reach, c],
            }[face]
            paths.append(
                dict(label=name, box=bounds + [z, z + h], recess_mm=round(reach - 1 - out, 6))
            )
    return dict(
        dimensions="matched" if obs is not None else "unverified",
        paths=paths,
        assembly_verified=False,
        manufacturing_ready=False,
        cooling="no_vents" if not info["vents"] else "not_tested",
        scope="独立抄录比对；通道为接口正面矩形投影，不代表插头护套、插深、按键行程或完整装配。",
    )


def check_dxf(device, path, diameter):
    """Compare distance multisets, without assuming an origin or mirror direction."""
    pos([diameter], 1, "--diameter")
    points = []
    units = None
    entity = section = None
    attrs = {}
    with path.open(encoding="latin1") as src:
        for line in src:
            code = line.strip()
            value = next(src, None)
            require(value is not None and code.isdigit(), "需要 ASCII DXF 组码对")
            value = value.strip()
            if code == "0":
                if section == "ENTITIES" and entity == "CIRCLE" and attrs.get("67", "0") == "0":
                    if abs(2 * float(attrs["40"]) - diameter) < 1e-5:
                        require(
                            all(
                                float(attrs.get(k, v)) == float(v)
                                for k, v in [("210", "0"), ("220", "0"), ("230", "1")]
                            ),
                            "圆不在标准 XY 平面",
                        )
                        points.append([float(attrs["10"]), float(attrs["20"])])
                if value == "ENDSEC":
                    section = None
                entity, attrs = value, {}
            elif code == "2" and entity == "SECTION":
                section = value
                entity = None
            elif code == "70" and section == "HEADER" and attrs.get("9") == "$INSUNITS":
                units = value
            else:
                attrs[code] = value
    require(entity == "EOF" and section is None, "DXF 文件截断或缺少 ENDSEC/EOF")
    require(units == "4", "DXF 未明确标为 mm，先核实单位")
    mounts = device["mounts"]
    require(
        2 <= len(points) == len(mounts) <= 32,
        f"匹配直径的独立圆 {len(points)} 个，设计孔 {len(mounts)} 个；请隔离板框视图或核对块引用",
    )

    def distances(rows):
        require(all(len(row) == 2 and all(math.isfinite(x) for x in row) for row in rows), "无效圆心")
        return sorted(round(math.dist(a, b), 6) for a, b in combinations(rows, 2))

    actual, expected = distances(points), distances(mounts)
    delta = max(abs(a - b) for a, b in zip(actual, expected))
    return dict(
        state="conflict" if delta > 1e-5 else "pitch_only",
        centres=points,
        drawing_mm=actual,
        design_mm=expected,
        max_delta_mm=round(delta, 6),
        scope="仅模型空间独立圆两两间距；不验证镜像、板边距、块或加工公差。",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--init", type=Path)
    group.add_argument("--check", type=Path)
    group.add_argument("--dxf", type=Path)
    parser.add_argument("--diameter", type=float)
    args = parser.parse_args()
    data = json.loads(args.device.read_text(encoding="utf-8-sig"))
    if args.dxf:
        result = check_dxf(data, args.dxf, args.diameter)
        print(json.dumps(result, ensure_ascii=False))
        if result["state"] == "conflict":
            sys.exit(2)
    elif args.init:
        with args.init.open("x", encoding="utf8") as f:
            json.dump(template(data), f, ensure_ascii=False, indent=2)
    else:
        rows = compare(data, json.loads(args.check.read_text(encoding="utf-8-sig")))
        print(json.dumps(dict(matched=rows, manufacturing_ready=False), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, IndexError, OSError) as exc:
        sys.exit(str(exc))
