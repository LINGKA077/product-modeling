"""Six tabbed PMMA sheets. One set of profiles drives the CAD, render and flat patterns."""
from recipe import require, fields, pos, nums, xyz, inward, dist


def acrylic(plan):
    s = plan.s
    fields(
        s,
        "kind label finish board below mounts pass_d min_web ports port_clearance demo_pcb sheet post_height post_d post_hole tab slot_clearance tab_clearance vent_count vent_width",
    )
    w, d, t = pos(s["board"], 3)
    T, H, D, h, tab, sw, sl, m, B, P, c, q = pos(
        [
            s[k]
            for k in "sheet post_height post_d post_hole tab slot_clearance tab_clearance min_web below pass_d port_clearance vent_width".split()
        ],
        12,
    )
    n = s["vent_count"]
    require(type(n) is int and 0 <= n <= 40, "vent_count must be integer 0..40")
    require(
        type(s["demo_pcb"]) is bool
        and 1.5 <= T <= 6
        and 0.1 <= sw <= 1.2
        and 0.1 <= sl <= 1.5
        and D > h
        and H > B + t + 4
        and min(w, d) > 4 * tab,
        "Check sheet, clearances, spacer and board span",
    )
    g = max(2.5, D / 2)
    post = g + T / 2 + D * 0.23
    e = post + D / 2 + max(3, m)
    Z = 2 * T + H
    seat = T + B
    top = seat + t
    xc = [0.21 * w, 0.79 * w]
    yc = [0.24 * d, 0.76 * d]
    posts = [[x, y] for x in (-post, w + post) for y in (-post, d + post)]
    for i, p in enumerate(s["mounts"]):
        x, y = nums(p, 2, "mount")
        plan.web(min(x, y, w - x, d - y) - P / 2, "board mounting edge")
        for a in s["mounts"][:i]:
            plan.web(dist(a, p) - P, "mount pitch")
    require(s["mounts"], "Specify board mounts")
    plan.info.update(
        assembly_mm=[w + 2 * e, d + 2 * e, Z],
        seat_z=seat,
        pcb_top_z=top,
        posts=posts,
        wall_gap=g,
        ports=len(s["ports"]),
        vents=2 * n,
        slot_mm=[tab + sl, T + sw],
        tab_width=tab,
        post_height=H,
        engagement=0.8 * T,
        shoulder_play=0.3,
    )
    locks = []
    for x in xc:
        for y in (-g - T / 2, d + g + T / 2):
            locks.append(
                [
                    "rect",
                    x - (tab + sl) / 2,
                    y - (T + sw) / 2,
                    x + (tab + sl) / 2,
                    y + (T + sw) / 2,
                    0,
                ]
            )
    for y in yc:
        for x in (-g - T / 2, w + g + T / 2):
            locks.append(
                [
                    "rect",
                    x - (T + sw) / 2,
                    y - (tab + sl) / 2,
                    x + (T + sw) / 2,
                    y + (tab + sl) / 2,
                    0,
                ]
            )

    def box(p):
        kind, x, y, *v = p
        if kind == "circle":
            return [x - v[0], y - v[0], x + v[0], y + v[0]]
        a, b, r = v
        if kind == "rect":
            return [x, y, a, b]
        return [min(x, a) - r / 2, min(y, b) - r / 2, max(x, a) + r / 2, max(y, b) + r / 2]

    def sheet(name, axis, z, outline, holes, bounds):
        x, y, X, Y = bounds
        plan.part(name, xyz(axis, x, y, z), xyz(axis, X, Y, z + T))
        plan.add("new", axis, z, z + T, [outline])
        if holes:
            plan.add("cut", axis, z - 0.5, z + T + 0.5, holes)
        boxes = []
        for i, p in enumerate(holes):
            a, b, A, C = box(p)
            if axis == "Z":
                if p[0] == "circle":
                    plan.web(
                        inward(p[1] + e, p[2] + e, w + 2 * e, d + 2 * e, 6) - p[3],
                        name + " hole perimeter",
                    )
                else:
                    plan.web(min(a - x, b - y, X - A, Y - C), name + " slot perimeter")
            else:
                plan.web(
                    min(a - x, b - T - 0.15, X - A, Z - T - 0.15 - C), name + " window to shoulder"
                )
            for l, j, r, k in boxes:
                plan.web(max(a - r, l - A, b - k, j - C), f"{name} cut {i+1} to adjacent cut")
            boxes.append([a, b, A, C])
            tag = f"{name} opening {i+1}"
            if p[0] == "slot":
                plan.slot_probes(axis, z - 0.2, z + T + 0.2, p, tag)
                continue
            for u, v in [(0, 0), (0.35, 0), (-0.35, 0), (0, 0.35), (0, -0.35)]:
                U = (a + A) / 2 + u * (A - a)
                V = (b + C) / 2 + v * (C - b)
                plan.ray(name, xyz(axis, U, V, z - 0.2), xyz(axis, U, V, z + T + 0.2), "clear", tag)
            plan.ray(
                name,
                xyz(axis, A + m * 0.4, (b + C) / 2, z - 0.2),
                xyz(axis, A + m * 0.4, (b + C) / 2, z + T + 0.2),
                "hit",
                tag + " edge",
            )

    for name, z in [("Base", 0), ("Lid", T + H)]:
        holes = locks + [["circle", x, y, h / 2] for x, y in posts]
        if name == "Base":
            holes += [["circle", x, y, P / 2] for x, y in s["mounts"]]
        sheet(name, "Z", z, ["rect", -e, -e, w + e, d + e, 6], holes, [-e, -e, w + e, d + e])
    groups = {a: [] for a in ("front", "back", "left", "right")}
    for f, u, b, l, label, kind in s["ports"]:
        pos([u, b, l], 3, "port")
        require(
            f in groups
            and kind in ("usb-c", "usb-a", "lan", "dc", "plain")
            and isinstance(label, str)
            and len(label) <= 16,
            "Bad port",
        )
        groups[f].append(["rect", u - b / 2 - c, top - c, u + b / 2 + c, top + l + c, min(0.8, c)])
    for f, axis, z, L, cs in [
        ("front", "Y", -g - T, w, xc),
        ("back", "Y", d + g, w, xc),
        ("left", "X", -g - T, d, yc),
        ("right", "X", w + g, d, yc),
    ]:
        low = -g + 0.3
        high = L + g - 0.3

        def line(y, Y):
            path = [[low, y]]
            for mid in cs:
                a, b = mid - tab / 2, mid + tab / 2
                path.extend([[a, y], [a, Y], [b, Y], [b, y]])
            return path + [[high, y]]

        outline = ["poly", *line(T + 0.15, 0.2 * T), *reversed(line(Z - T - 0.15, Z - 0.2 * T))]
        holes = groups[f]
        if f in ("back", "right"):
            for j in range(n):
                u = L / 2 + (j - (n - 1) / 2) * 0.78 * L / max(1, n - 1)
                holes.append(["slot", u - 1, T + 0.23 * H, u + 1, T + 0.77 * H, q])
        sheet(
            f.title(),
            "X" if axis == "X" else "Y",
            z,
            outline,
            holes,
            [low, 0.2 * T, high, Z - 0.2 * T],
        )
        for u in cs:
            for y in (0.55 * T, Z - 0.55 * T):
                plan.ray(
                    f.title(),
                    xyz(axis, u, y, z - 0.2),
                    xyz(axis, u, y, z + T + 0.2),
                    "hit",
                    f + " tab",
                )
