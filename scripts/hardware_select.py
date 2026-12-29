"""Conservative nominal checks for the three supported enclosure load paths (mm)."""
from math import ceil, dist, hypot, sqrt
from pathlib import Path
import json, hashlib
from recipe import fields, pos, require, inward, point_segment, Plan

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("case", "cnc", "acrylic")
EPS = 1e-6


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def fingerprint(data):
    s = json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(s.encode("utf8")).hexdigest()


def catalog(data=None):
    default = read(ROOT / "data/hardware.json")
    c = default if data is None else data

    def schema(v, ref):
        fields(v, " ".join(ref))

    def lengths(v):
        require(isinstance(v, list) and 0 < len(v) <= 200, "给出 1–200 个可选长度")
        pos(v, len(v))
        require(len(set(v)) == len(v), "长度重复")

    def values(row, omit=()):
        v = [x for k, x in row.items() if k not in omit]
        pos(v, len(v))

    schema(c, default)
    require(
        c["schema"] == "product-modeling.hardware.v1"
        and isinstance(c["source"], str)
        and c["source"].strip(),
        "五金库缺版本或来源",
    )
    fields(c["threads"], "M2.5 M3")
    for tag, t in c["threads"].items():
        schema(t, default["threads"][tag])
        lengths(t["lengths"])
        values(t, ["lengths"])
        d = t["d"]
        require((d, t["pitch"]) == {"M2.5": (2.5, 0.45), "M3": (3, 0.5)}[tag], "仅支持 M2.5 / M3 粗牙")
        require(
            t["tap_drill"] < d < t["washer_id"] < min(t["washer_od"], t["head_d"], t["nut_af"])
            and d < t["sleeve_id"] < t["sleeve_od"]
            and t["hex"] * 2 / sqrt(3) < t["head_d"]
            and d < t["bearing_min_d"] <= t["head_d"] <= t["head_max_d"],
            "检查孔径、头部及垫片尺寸",
        )
    p = c["post"]
    schema(p, default["post"])
    lengths(p["lengths"])
    lengths(c["sleeve_lengths"])
    values(p, ["lengths", "thread", "usable_depth"])
    if p["usable_depth"] is not None:
        pos([p["usable_depth"]], 1)
    require(p["thread"] in c["threads"], "隔柱牙型不支持")
    for k in ["case", "cnc"]:
        j = c[k]
        schema(j, default[k])
        require(j["thread"] in c["threads"], "螺纹不支持")
        pos([j["min_engagement"]], 1)
        if j["usable_depth"] is not None:
            pos([j["usable_depth"]], 1)
    ins = c["case"]["insert"]
    if ins is not None:
        fields(ins, "od hole length min_depth source")
        values(ins, ["source"])
        require(
            isinstance(ins["source"], str)
            and ins["source"].strip()
            and c["threads"][c["case"]["thread"]]["d"] < ins["hole"] < ins["od"]
            and ins["min_depth"] >= ins["length"],
            "嵌件外径、预孔、长度、深度或来源有误",
        )
    lim = c["limits"]
    schema(lim, default["limits"])
    values(lim, ["spare_percent"])
    require(
        type(lim["spare_percent"]) in (float, int)
        and 0 <= lim["spare_percent"] <= 100
        and lim["nut_min_extra"] <= lim["nut_max_extra"],
        "检查备件比例、螺母伸出范围",
    )
    return c


def fit_stock(s, c):
    """Explicit opt-in only. Grow upwards; never take away existing component space."""
    require(s["kind"] == "acrylic", "--fit-stock 仅适用亚克力；其他工艺请先改项目配方")
    Plan(s).compile()

    def at_least(v, sizes, label):
        options = [x for x in sizes if x + EPS >= v]
        require(options, f"{label}至少需 {v:g} mm，现有长度不够；不可缩小净空")
        return min(options)

    below = at_least(s["below"], c["sleeve_lengths"], "主板隔套")
    height = at_least(s["post_height"] + below - s["below"], c["post"]["lengths"], "外壳隔柱")
    proposed = dict(s, below=below, post_height=height, hardware_catalog=c)
    Plan(proposed).compile()
    return proposed


def evidence(s):
    proof = s.get("mount_evidence")
    if proof is None:
        return {
            "mode": "unknown",
            "diameters": [None] * len(s["mounts"]),
            "source": "缺主板安装孔记录",
            "radius": None,
        }
    fields(proof, "mode source board mounts diameters radius")
    require(
        proof["mode"] in ("measured", "manufacturing", "concept")
        and isinstance(proof["source"], str)
        and proof["source"].strip(),
        "缺孔径证据或来源",
    )
    require(
        proof["board"] == s["board"]
        and proof["mounts"] == s["mounts"]
        and len(proof["diameters"]) == len(s["mounts"]),
        "孔径记录与主板不一致，重新核对实物或从 PDF 派生",
    )
    require(isinstance(proof["diameters"], list), "孔径须为数组")
    for v in proof["diameters"]:
        if v is not None:
            pos([v], 1, "PCB hole")
    r = proof["radius"]
    require(r is None or (type(r) in (int, float) and 0 <= r < min(s["board"][:2]) / 2), "板角半径无效")
    return proof


def xy_gap(p, rect):
    (x, y, _), (X, Y, _) = rect
    return hypot(max(x - p[0], p[0] - X, 0), max(y - p[1], p[1] - Y, 0))


def tolerance(length):
    # Westfield Fasteners, DIN 912 product guide Table 2. Do not interpolate gaps.
    return next(
        (
            tol
            for a, b, tol in [(4, 6, 0.24), (8, 10, 0.29), (12, 16, 0.35), (20, 30, 0.42)]
            if a <= length <= b
        ),
        None,
    )


def choose(lengths, grip, lo, hi):
    def risk(x):
        tol = tolerance(x)
        return (tol is None or x - grip - tol < lo - EPS or x - grip + tol > hi + EPS, x)

    return sorted((x for x in lengths if lo - EPS <= x - grip <= hi + EPS), key=risk)


def assess(plan, review=None):
    s, info = plan["spec"], plan["info"]
    require(
        "hardware_catalog" not in s or isinstance(s["hardware_catalog"], dict),
        "hardware_catalog 应为完整对象",
    )
    kind = s["kind"]
    require(kind in KINDS, "仅支持 case / cnc / acrylic 三种外壳")
    c = catalog(s.get("hardware_catalog"))
    limits = c["limits"]
    threads = c["threads"]
    proof = evidence(s)
    holes = proof["diameters"]
    mounts = s["mounts"]
    n = len(mounts)
    require(1 <= n <= 32, "需要 1–32 个安装孔")
    panel = kind == "acrylic"
    mill = kind == "cnc"
    w, d, t = s["board"]
    top = info["pcb_top_z"]
    H = info["assembly_mm"][2]
    play = limits["diametral_play"]
    bear = limits["min_bearing"]
    margin = limits["end_margin"]
    issues = []
    rows = []
    joints = []
    pieces = []
    steps = []
    tools = set()
    concept = (
        proof["mode"] == "concept"
        or proof["source"].startswith("CONCEPT /")
        or s["label"].startswith("CONCEPT /")
        or s["demo_pcb"]
    )

    def note(group, code, msg, level="block"):
        rec = dict(group=group, code=code, message=msg, level=level)
        if rec not in issues:
            issues.append(rec)

    def pending(g, code, msg):
        note(g, code, msg, "pending")

    def warn(g, code, msg):
        note(g, code, msg, "check")

    if concept:
        pending("*", "concept", "示例或概念数据，不能转采购；请用有来源的实板数据重建。")
    unknown = [f"M{i+1}" for i, v in enumerate(holes) if v is None]
    if unknown:
        pending("PCB", "holes", "补测主板通孔：" + ", ".join(unknown) + "；不能用壳孔径代替。")
    if proof["radius"] is None:
        pending("PCB", "radius", "主板角半径未知，支承面先按矩形筛查。")
    if proof["mode"] == "unknown":
        pending("PCB", "datum", "未绑定孔位证据；核对主板、板厚及孔中心。")

    def add(code, g, name, spec, count, where):
        rows.append(
            dict(
                id=code,
                group=g,
                name=name,
                spec=spec,
                qty=count,
                spare=ceil(count * limits["spare_percent"] / 100),
                location=where,
                keyword=f"{name} {spec}",
            )
        )

    def piece(code, shape, positions, z0, z1, outer, inner=0, layer="base", key=0):
        if z1 <= z0 or outer <= inner:
            return
        for j, (x, y) in enumerate(positions, 1):
            pieces.append(
                dict(
                    id=code,
                    station=j,
                    shape=shape,
                    x=x,
                    y=y,
                    z0=round(z0, 6),
                    z1=round(z1, 6),
                    od=outer,
                    bore=inner,
                    layer=layer,
                    key=key,
                )
            )

    def bearing(g, tag, od, hole):
        if (od - hole) / 2 + EPS < bear:
            note(g, "bearing", f"{tag} 单边承压宽度不足：{(od-hole)/2:g} mm。")

    def seats(g, coords, diameter, support_d=None):
        board = support_d is not None
        base = plan["parts"][0]
        (x0, y0, _), (x1, y1, _) = base["bounds"]
        for j, p in enumerate(coords):
            tag = ("M" if board else "P") + str(j + 1)
            r = diameter / 2
            if inward(p[0] - x0, p[1] - y0, x1 - x0, y1 - y0, 6 if panel else s["corner"]) + EPS < r:
                note(g, "edge", tag + "：头部或垫片越出壳体。")
            if board and inward(*p, w, d, proof["radius"] or 0) + EPS < support_d / 2:
                note(g, "pcb_edge", tag + "：支承包络超出板边，复核板角和禁布区。")
            if any(dist(p, q) < diameter + play - EPS for q in coords[:j]):
                note(g, "adjacent", tag + "：相邻五金包络不足。")
            for step in base["steps"]:
                if step["op"] != "cut" or step["axis"] != "Z":
                    continue
                for cut in step["profiles"]:
                    if cut[0] == "slot":
                        gap = point_segment(p, cut[1:3], cut[3:5]) - cut[5] / 2
                    elif cut[0] == "rect" and panel:
                        gap = xy_gap(p, [cut[1:3] + [0], cut[3:5] + [0]])
                    else:
                        continue
                    if gap < r + play / 2 - EPS:
                        note(g, "slot", tag + "：垫片或头部侵入插槽/通风槽。")

    def screw(code, g, tag, grip, low, high, count, where, positions, faces):
        a = threads[tag]
        options = choose(a["lengths"], grip, low, high)
        length = options[0] if options else None
        desc = f"{tag}×{length:g}" if length else f"{tag}×待定"
        deviation = tolerance(length) if length else None
        if length:
            if deviation is None:
                pending(g, "length_tolerance", f"{code} 未收录该螺长的偏差区间，核对具体料号。")
            elif length - grip - deviation < low - EPS or length - grip + deviation > high + EPS:
                pending(
                    g, "length_tolerance", f"{code} 仅名义长度匹配；按参考螺长 ±{deviation:g} mm 可能越界，请核对所选料号与叠层公差。"
                )
        add(
            code,
            g,
            "全牙内六角圆柱头螺钉",
            desc + f" / 螺距 {a['pitch']:g} / 头 Ø{a['head_d']:g}×{a['head_h']:g}",
            count,
            where,
        )
        tools.add(f"{a['hex']:g} mm 内六角扳手")
        joints.append(
            dict(
                id=code,
                thread=tag,
                grip_mm=round(grip, 5),
                min_thread_mm=round(low, 5),
                max_thread_mm=round(high, 5),
                length_mm=length,
                engagement_mm=round(length - grip, 5) if length else None,
                alternatives_mm=options[1:],
                reference_length_tolerance_mm=deviation,
            )
        )
        if not length:
            note(g, "length", f"{code} 目录无合适长度：夹层 {grip:g}，允许伸入 {low:g}–{high:g} mm，核对有效牙深、库和叠层。")
            return
        for z, direction, layer in faces:
            piece(
                code,
                "head",
                positions,
                *sorted([z, z - direction * a["head_h"]]),
                a["head_d"],
                layer=layer,
                key=a["hex"] * direction,
            )
            piece(code, "shaft", positions, *sorted([z, z + direction * length]), a["d"], layer=layer)

    def washers(code, g, a, where, coords, levels, thick):
        add(
            code,
            g,
            "尼龙平垫片",
            f"内 Ø{a['washer_id']:g} / 外 Ø{a['washer_od']:g} / 厚 {thick:g}",
            len(coords) * len(levels),
            where,
        )
        for z, layer in levels:
            piece(code, "washer", coords, z, z + thick, a["washer_od"], a["washer_id"], layer)

    def shank(g, a, diam, tag):
        if diam < a["d"] + play - EPS:
            note(g, "clearance", f"{tag} Ø{diam:g} 不满足螺杆 Ø{a['d']:g} 加直径余量 {play:g}。")

    if panel:
        q = c["post"]
        tag = q["thread"]
        a = threads[tag]
        A = s["sheet"]
        B = s["below"]
        L = s["post_height"]
        post = info["posts"]
        k = len(post)
        thick = a["washer_t"]
        corner_d = 2 * q["af"] / sqrt(3)
        post_depth = q["usable_depth"]
        if post_depth is None:
            post_depth = q["trial_depth"]
            pending("POST", "post_depth", "两端有效牙深未核，暂用每端 " + str(post_depth) + " mm 试算，需核对所选料号。")
        if post_depth > L + EPS:
            note("POST", "post_depth", "单端有效牙深不能超过隔柱长度。")
        if q["af"] <= a["d"] + 2 * bear - EPS:
            note("POST", "post_wall", "六角隔柱对边不足以容纳内牙和端面余量。")
        if L not in q["lengths"]:
            pending("POST", "post_stock", f"隔柱净高 {L:g} 不在库中。可单独授权 --fit-stock 或核实定制。")
        if B not in c["sleeve_lengths"]:
            pending("PCB", "sleeve_stock", f"隔套高度 {B:g} 不在库中；更改后需重算侧窗。")
        if corner_d > s["post_d"] + EPS:
            note("POST", "post_od", f"隔柱六角外接圆 Ø{corner_d:.3f} 大于预留 Ø{s['post_d']:g}。")
        for part in plan["parts"][2:]:
            if any(xy_gap(p, part["bounds"]) < corner_d / 2 + play / 2 - EPS for p in post):
                note("POST", "side", part["name"] + " 与隔柱包络冲突。")
        shank("POST", a, s["post_hole"], "壳孔")
        shank("POST", a, a["washer_id"], "壳垫片")
        bearing("POST", "隔柱端面", q["af"], s["post_hole"])
        bearing("POST", "垫片", a["washer_od"], s["post_hole"])
        bearing("POST", "螺头", a["bearing_min_d"], a["washer_id"])
        outer = max(a["head_max_d"], a["washer_od"], corner_d)
        seats("POST", post, outer)
        add("H01", "POST", "六角双内牙黄铜隔柱", f"{tag} / 长 {L:g} / 对边 {q['af']:g}", k, "P · 顶底板之间")
        tools.add(f"{q['af']:g} mm 隔柱扳手")
        piece("H01", "post", post, A, H - A, corner_d, a["d"])
        screw(
            "H02",
            "POST",
            tag,
            A + thick,
            limits["post_min_engagement"],
            min(post_depth - margin, (L - margin) / 2),
            2 * k,
            "P · 顶底各一颗",
            post,
            [(-thick, 1, "base"), (H + thick, -1, "lid")],
        )
        washers("H03", "POST", a, "P · 两端螺头下", post, [(-thick, "base"), (H, "lid")], thick)
        protrusion = thick + a["head_h"]
        # Independent screw up through the base, unthreaded insulating sleeve, PCB, washer and nut.
        limit = min([s["pass_d"]] + [v for v in holes if v is not None])
        tags = sorted(threads, key=lambda x: threads[x]["d"], reverse=True)
        eligible = [x for x in tags if threads[x]["d"] + play <= limit + EPS]

        def feasible(x):
            part = threads[x]
            wt = part["washer_t"]
            depth = part["nut_h"]
            return choose(
                part["lengths"],
                A + B + t + 2 * wt,
                depth + limits["nut_min_extra"],
                min(depth + limits["nut_max_extra"], H - A - top - wt - margin),
            )

        tag = next((x for x in eligible if feasible(x)), eligible[0] if eligible else tags[-1])
        b = threads[tag]
        thick = b["washer_t"]
        shank("PCB", b, b["sleeve_id"], "隔套")
        shank("PCB", b, b["washer_id"], "垫片")
        bearing("PCB", "螺母", b["nut_af"], b["washer_id"])
        bearing("PCB", "螺头", b["bearing_min_d"], b["washer_id"])
        bearing("PCB", "底板垫片", b["washer_od"], s["pass_d"])
        bearing("PCB", "底板隔套", b["sleeve_od"], s["pass_d"])
        support = min(b["washer_od"], b["sleeve_od"])
        bearing("PCB", "螺母压垫面", min(b["nut_af"], b["washer_od"]), b["washer_id"])
        body = max(b["sleeve_od"], b["head_max_d"], b["washer_od"], b["nut_af"] * 2 / sqrt(3))
        if any(dist(p, m) < (outer + body) / 2 + play - EPS for p in post for m in mounts):
            note("PCB", "joint_overlap", "两组五金相交。")
        if any(
            xy_gap(m, part["bounds"]) < body / 2 + play / 2 - EPS
            for m in mounts
            for part in plan["parts"][2:]
        ):
            note("PCB", "side", "主板固定件碰侧片。")
        add(
            "H04",
            "PCB",
            "尼龙无牙隔套",
            f"内 Ø{b['sleeve_id']:g} / 外 Ø{b['sleeve_od']:g} / 长 {B:g}",
            n,
            "M · 底板与 PCB 之间",
        )
        piece("H04", "sleeve", mounts, A, A + B, b["sleeve_od"], b["sleeve_id"])
        grip = thick + A + B + t + thick
        screw(
            "H05",
            "PCB",
            tag,
            grip,
            b["nut_h"] + limits["nut_min_extra"],
            min(b["nut_h"] + limits["nut_max_extra"], H - A - top - thick - margin),
            n,
            "M · 由底向上",
            mounts,
            [(-thick, 1, "base")],
        )
        add("H06", "PCB", "六角螺母", f"{tag} / 对边 {b['nut_af']:g} / 厚 {b['nut_h']:g}", n, "M · PCB 上侧垫片上")
        tools.add(f"{b['nut_af']:g} mm 螺母扳手")
        piece(
            "H06",
            "nut",
            mounts,
            top + thick,
            top + thick + b["nut_h"],
            2 * b["nut_af"] / sqrt(3),
            b["d"],
            "board",
        )
        washers("H07", "PCB", b, "M · 螺头下及 PCB 上", mounts, [(-thick, "base"), (top, "board")], thick)
        protrusion = max(protrusion, thick + b["head_h"])
        steps = [
            "先试插同批料的舌槽。H02 穿 H03 与底板，接 H01，暂不锁死。",
            "H05 向上穿 H07、底板、H04、主板、H07，再上 H06。逐孔确认不压焊点。",
            "试插侧片与实际线缆，扣顶板；另用 H02 和 H03 从上旋入 H01。对角轻紧，隔柱承力，勿靠螺钉拉拢错位板。",
        ]
    else:
        rule = c[kind]
        tag = rule["thread"]
        b = threads[tag]
        depth = s["pilot_depth"]
        washer = s.get("washer", 0)
        cb, seat = s.get("counterbore", (0, 0))
        ins = rule.get("insert")
        support = s["boss_od"]
        body = max(support, b["head_max_d"])
        if b["head_max_d"] > s["boss_od"] + EPS:
            warn("PCB", "oversize_head", "螺头大于柱外径，另核承压平面和近旁实体。")
        if mill:
            if cb + EPS < b["head_max_d"] + play:
                note("PCB", "cb_width", "沉孔直径不足以容纳螺头和余量。")
            if abs(washer - b["washer_t"]) > EPS:
                pending("PCB", "washer_stock", "所需垫厚与库不同，请确认厚度或重配上下支承面。")
            support = min(support, b["washer_od"])
            body = max(body, b["washer_od"])
            shank("PCB", b, b["washer_id"], "垫片")
            washers(
                "H02",
                "PCB",
                b,
                "M · PCB 上下各一片",
                mounts,
                [(top, "lid"), (info["seat_z"] - washer, "base")],
                washer,
            )
            warn("PCB", "isolation", "上下垫片不能隔离金属螺杆，复核板孔铜环、接地及是否另需绝缘肩套。")
        protrusion = max(0, b["head_h"] - seat)
        bearing("PCB", "头部承压", b["bearing_min_d"], s["pass_d"])
        if rule["usable_depth"] is None:
            pending("PCB", "thread_depth", "有效牙深未知，暂按盲孔深度扣除末端预留估算；请提供攻牙或嵌件数据。")
        usable = (
            rule["usable_depth"] if rule["usable_depth"] is not None else depth - limits["unusable_end"]
        )
        expected = b["tap_drill"]
        if ins:
            expected = ins["hole"]
            usable = min(usable, ins["length"])
            if depth + EPS < ins["min_depth"] or (s["boss_od"] - ins["od"]) / 2 + EPS < s["min_web"]:
                note("PCB", "insert_fit", "嵌件包络或最小安装深度不合格，请重新设计柱。")
            if rule["usable_depth"] and rule["usable_depth"] > ins["length"] + EPS:
                note("PCB", "insert_thread", "给出的有效牙深超过嵌件长度。")
            add(
                "H02",
                "PCB",
                "热熔铜嵌件",
                f"{tag} / 外 Ø{ins['od']:g} / 长 {ins['length']:g} / 预孔 Ø{expected:g}",
                n,
                "M · 上盖柱齐平热装",
            )
            piece("H02", "insert", mounts, top, top + ins["length"], ins["od"], b["d"], "lid")
            tools.add("适配的热装头与深度限位")
            prep = "先在同材试柱验证嵌件预孔、埋深与抗拔，再将 H02 齐平装到上盖；冷却后试牙。"
        else:
            prep = f'先复核底孔、导牙与有效牙深，在上盖柱加工 {tag}×{b["pitch"]:g} 内牙。CAD 只有底孔，没有牙。'
            if not mill:
                warn("PCB", "printed_thread", "打印版为试攻牙方案，非直接自攻。验证层向、孔缩、抗拔；反复拆装可改嵌件方案。")
        if abs(s["pilot_d"] - expected) > EPS:
            note("PCB", "pilot", f"预孔 Ø{s['pilot_d']:g} 与库要求 Ø{expected:g} 不符。")
        if usable > depth + EPS:
            note("PCB", "depth", "有效牙深不能超过实体盲孔深度。")
        if (s["boss_od"] - b["d"]) / 2 + EPS < s["min_web"]:
            note("PCB", "ring", "攻牙后的柱壁余量不足。")
        # The bottom washer displaces the lower boss, not the board. Count it only once.
        grip = top + washer - seat
        screw(
            "H01",
            "PCB",
            tag,
            grip,
            rule["min_engagement"],
            min(depth, usable) - margin,
            n,
            "M · 从底壳穿板到上盖柱",
            mounts,
            [(seat, 1, "base")],
        )
        steps = [
            prep,
            "断电；底壳 → " + ("H02 → PCB → H02" if mill else "PCB") + " → 上盖。试插端口，检查座面不压器件。",
            "从底面装 H01，对角逐步轻紧。检查板弯、螺头突出和重复拆装；不得以强拧消除错位。",
        ]
    shank("PCB", b, s["pass_d"], "底部通孔")
    for i, hole in enumerate(holes, 1):
        if hole is not None:
            shank("PCB", b, hole, f"M{i}")
            bearing("PCB", f"M{i} 支承", support, hole)
    seats("PCB", mounts, body, support)
    # Optional real-board keepouts. Free diameter around each hole across the whole stack, not pad OD.
    access = s.get("mount_access")
    if access is None:
        pending("PCB", "access", "逐孔补充主板上下可用直径；亚克力方案另量螺母套筒外径。没有这组值不能确认器件和工具避让。")
    else:
        fields(access, "source mounts upper_free_d lower_free_d nut_driver_d")
        require(
            isinstance(access["source"], str)
            and access["source"].strip()
            and access["mounts"] == mounts,
            "工具空间记录缺出处或孔位已变",
        )
        above_free = pos(access["upper_free_d"], n, "upper_free_d")
        below_free = pos(access["lower_free_d"], n, "lower_free_d")
        if panel:
            tool_d = pos([access["nut_driver_d"]], 1, "nut_driver_d")[0]
            require(tool_d > 2 * b["nut_af"] / sqrt(3), "套筒外径须大于螺母外接圆")
            upper = max(tool_d, b["washer_od"])
            lower = b["sleeve_od"]
        else:
            require(access["nut_driver_d"] is None, "壳体盲孔方案无顶侧螺母套筒")
            upper = lower = body
        for i, m in enumerate(mounts):
            if upper + play > above_free[i] + EPS or lower + play > below_free[i] + EPS:
                note(
                    "PCB",
                    "access_fit",
                    f"M{i+1} 周围避让不足，所需上/下直径含余量 {upper+play:g}/{lower+play:g}，可用 {above_free[i]:g}/{below_free[i]:g}。",
                )
            if panel and (
                any(dist(m, p) < (corner_d + tool_d) / 2 + play - EPS for p in post)
                or any(
                    dist(m, other) < (body + tool_d) / 2 + play - EPS
                    for j, other in enumerate(mounts)
                    if j != i
                )
            ):
                note("PCB", "tool_collision", f"M{i+1} 套筒可能碰相邻螺母或隔柱。")

    if any(len(j["alternatives_mm"]) for j in joints):
        warn("*", "alternatives", "备选只通过名义长度筛查；若换长，先按实际可买长度改库并重新试算。")
    if protrusion > EPS:
        warn("*", "protrusion", f"底面最大突出 {protrusion:g} mm。需平放时选更高的脚垫并确认落点，或重新设计沉孔。")
    warn("*", "clearance", "逐孔核对工具进出、板面禁布区、插头路径、绝缘及实物公差；未执行连续碰撞、扭矩或强度认证。")
    rows.sort(key=lambda r: r["id"])
    for row in rows:
        if "螺钉" in row["name"]:
            row["keyword"] = row["name"] + " " + row["spec"].split(" / ")[0]
    digest = fingerprint(
        dict(
            spec={k: v for k, v in s.items() if k != "hardware_catalog"},
            catalog=c,
            rows=rows,
            joints=joints,
            issues=issues,
        )
    )
    signed = {}
    if review is not None:
        fields(review, "fingerprint items")
        signed = review["items"]
        require(
            review["fingerprint"] == digest
            and isinstance(signed, dict)
            and set(signed) <= set(r["id"] for r in rows),
            "签核表与当前配方或五金库不一致，请重新导出",
        )
    for row in rows:
        alerts = [i for i in issues if i["group"] in ("*", row["group"]) and i["level"] != "check"]
        row["state"] = (
            "冲突" if any(i["level"] == "block" for i in alerts) else ("待核" if alerts else "候选")
        )
        row["source"] = ""
        row["sku"] = ""
        row["reviewer"] = ""
        if row["id"] in signed:
            item = signed[row["id"]]
            fields(item, "sku source reviewer")
            require(all(isinstance(v, str) for v in item.values()), "签核字段须为文字")
            if any(v.strip() for v in item.values()):
                require(
                    not alerts
                    and not any(i["level"] == "block" for i in issues)
                    and all(v.strip() for v in item.values()),
                    row["id"] + " 仍有待核项或缺料号、出处、复核人；不能签核",
                )
                row.update(item)
                row["state"] = "规格已人审"
    totals = {}
    for row in rows:
        group = (row["name"], row["spec"], row["state"], row["sku"], row["source"], row["reviewer"])
        entry = totals.setdefault(
            group,
            dict(name=row["name"], spec=row["spec"], state=row["state"], sku=row["sku"], ids=[], qty=0),
        )
        entry["ids"].append(row["id"])
        entry["qty"] += row["qty"]
    for item in totals.values():
        item["spare"] = ceil(item["qty"] * limits["spare_percent"] / 100)
    return dict(
        totals=list(totals.values()),
        schema="product-modeling.bom.v1",
        kind=kind,
        concept_only=concept,
        manufacturing_ready=False,
        purchase_ready=False,
        state="blocked" if any(x["level"] == "block" for x in issues) else "review",
        fingerprint=digest,
        board_evidence=proof,
        catalog_source=c["source"],
        rows=rows,
        joints=joints,
        issues=issues,
        tools=sorted(tools),
        steps=steps,
        stations={"M": mounts, "P": info.get("posts", [])},
        bottom_projection_mm=round(protrusion, 5),
        pieces=pieces,
    )
