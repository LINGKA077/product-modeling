"""Write only nominal laser contours (no text, no kerf offset). Check serialized geometry."""
from math import hypot, dist, sqrt, tan, pi
from xml.etree import ElementTree as ET
from recipe import require


def contour(p, dx, dy):
    kind, *v = p
    if kind == "circle":
        return (v[0] + dx, v[1] + dy, v[2])
    if kind == "poly":
        return [(x + dx, y + dy, 0) for x, y in v]
    x, y, X, Y, r = v
    x += dx
    X += dx
    y += dy
    Y += dy
    if kind == "slot":
        k = r / 2 / hypot(X - x, Y - y)
        a, b = k * (Y - y), k * (x - X)
        return [(x + a, y + b, 0), (X + a, Y + b, 1), (X - a, Y - b, 0), (x - a, y - b, 1)]
    if not r:
        return [(x, y, 0), (X, y, 0), (X, Y, 0), (x, Y, 0)]
    k = tan(pi / 8)
    return [
        (x + r, y, 0),
        (X - r, y, k),
        (X, y + r, 0),
        (X, Y - r, k),
        (X - r, Y, 0),
        (x + r, Y, k),
        (x, Y - r, 0),
        (x, y + r, k),
    ]


def num(a):
    return str(round(a, 9))


def output(dest, w, h, loops):
    header = [
        (0, "SECTION"),
        (2, "HEADER"),
        (9, "$ACADVER"),
        (1, "AC1015"),
        (9, "$INSUNITS"),
        (70, 4),
        (0, "ENDSEC"),
        (0, "SECTION"),
        (2, "ENTITIES"),
    ]
    dxf = list(header)
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{num(w)}mm" height="{num(h)}mm" viewBox="0 0 {num(w)} {num(h)}">',
        f'<g fill="none" stroke="#000000" stroke-width="0.08" transform="translate(0 {num(h)}) scale(1 -1)">',
    ]
    for j, pts in enumerate(loops):
        circle = isinstance(pts, tuple)
        dxf.extend(
            [
                (0, "CIRCLE" if circle else "LWPOLYLINE"),
                (5, format(256 + j, "X")),
                (100, "AcDbEntity"),
                (8, "CUT"),
                (100, "AcDbCircle" if circle else "AcDbPolyline"),
            ]
        )
        if circle:
            x, y, r = map(num, pts)
            dxf.extend([(10, x), (20, y), (30, 0), (40, r)])
            svg.append(f'<circle cx="{x}" cy="{y}" r="{r}"/>')
            continue
        dxf.extend([(90, len(pts)), (70, 1)])
        path = ["M", num(pts[0][0]), num(pts[0][1])]
        for (x, y, k), (X, Y, _) in zip(pts, pts[1:] + pts[:1]):
            dxf.extend([(10, num(x)), (20, num(y)), (42, num(k))])
            require(hypot(X - x, Y - y) > 0.0001, "Duplicate laser vertices")
            if k:
                r = num(hypot(X - x, Y - y) * (1 + k * k) / (4 * k))
                path += ["A", r, r, "0", "0", "1"]
            else:
                path += ["L"]
            path.extend([num(X), num(Y)])
        svg.append('<path d="' + " ".join(path) + ' Z"/>')
    svg += ["</g>", "</svg>"]
    dxf += [(0, "ENDSEC"), (0, "EOF")]
    dest.with_suffix(".svg").write_text("\n".join(svg), encoding="ascii")
    dest.with_suffix(".dxf").write_text(
        "".join(f"{code}\n{data}\n" for code, data in dxf), encoding="ascii"
    )
    tags = dest.with_suffix(".dxf").read_text(encoding="ascii").splitlines()
    require(len(tags) % 2 == 0, "Truncated DXF")
    pairs = list(zip(map(int, tags[::2]), tags[1::2]))
    require(pairs[-1] == (0, "EOF") and (70, "4") in pairs[:10], "DXF header/units")
    records = [i for i, (k, v) in enumerate(pairs) if k == 0 and v in ("CIRCLE", "LWPOLYLINE")] + [
        len(pairs) - 2
    ]
    tree = ET.parse(dest.with_suffix(".svg")).getroot()
    group = tree[0]
    require(
        group.get("transform") == f"translate(0 {num(h)}) scale(1 -1)"
        and tree.get("width") == num(w) + "mm"
        and tree.get("height") == num(h) + "mm",
        "SVG scaling",
    )
    require(len(records) - 1 == len(group) == len(loops), "Missing cut contour")
    for pts, el, i, j in zip(loops, group, records, records[1:]):
        data = pairs[i:j]
        attrs = dict(data)
        require(attrs[8] == "CUT", "Non-cut layer")
        if isinstance(pts, tuple):
            require(
                dist(pts, [float(attrs[k]) for k in (10, 20, 40)]) < 1e-6
                and dist(pts, [float(el.get(k)) for k in ("cx", "cy", "r")]) < 1e-6,
                "Circle mismatch",
            )
            continue
        require(attrs[70] == "1" and int(attrs[90]) == len(pts), "Open DXF contour")
        vert = list(zip(*[[float(v) for k, v in data if k == code] for code in (10, 20, 42)]))
        require(
            len(vert) == len(pts) and all(dist(a, b) < 1e-6 for a, b in zip(vert, pts)),
            "DXF vertices",
        )
        tok = iter(el.get("d").split())
        require(next(tok) == "M", "SVG move")
        a = [float(next(tok)), float(next(tok))]
        for x, y, k in pts:
            require(dist(a, [x, y]) < 1e-6, "SVG vertex mismatch")
            require(next(tok) == ("A" if k else "L"), "SVG edge")
            if k:
                r, R, rot, large, sweep = [float(next(tok)) for _ in range(5)]
            b = [float(next(tok)), float(next(tok))]
            if k:
                require(
                    r == R
                    and rot == large == 0
                    and sweep == 1
                    and abs(dist(a, b) * (1 + k * k) / (4 * k) - r) < 1e-6,
                    "SVG arc",
                )
            a = b
        require(list(tok) == ["Z"] and dist(a, pts[0][:2]) < 1e-6, "Open SVG contour")
    return dict(canvas_mm=[w, h], closed_contours=len(loops))


def make(root, plan, save):
    dest = root / "cut"
    dest.mkdir()
    s = plan["spec"]
    info = plan["info"]
    N = info["assembly_mm"]
    rows = []
    report = {}
    all_loops = []
    y = 5
    W = 0
    for j, part in enumerate(plan["parts"]):
        a, b = part["bounds"]
        axes = {"Z": (0, 1), "Y": (0, 2), "X": (1, 2)}[part["steps"][0]["axis"]]
        u, v = axes
        w = b[u] - a[u]
        h = b[v] - a[v]
        paths = [p for step in part["steps"] for p in step["profiles"]]
        paths = paths[1:] + paths[:1]

        def placed(x, y):
            return [contour(p, x - a[u], y - a[v]) for p in paths]

        if j % 2 == 0:
            x = 5
            row_h = 0
        row_h = max(row_h, h)
        report[part["name"]] = output(dest / part["name"], w + 10, h + 10, placed(5, 5))
        rows.append([part["name"], x, y, w, h])
        all_loops.extend(placed(x, y))
        x += w + 8
        W = max(W, x - 3)
        if j % 2:
            y += row_h + 8
    for j, (_, x, y0, w, h) in enumerate(rows):
        for _, a, b, c, d in rows[:j]:
            require(max(a - x - w, x - a - c, b - y0 - h, y0 - b - d) > 7.99, "Kit layout overlap")
    report["Kit"] = output(dest / "Kit", W, y - 3, all_loops)
    l, r = info["slot_mm"]
    T = s["sheet"]
    tab = s["tab"]
    widths = [r + delta for delta in (-0.3, -0.15, 0, 0.15, 0.3)]
    pitch = r + 5
    end = 5 * pitch + 6
    test = [
        ["rect", 3 + pitch * (i + 0.5) - q / 2, 7, 3 + pitch * (i + 0.5) + q / 2, 7 + l, 0]
        for i, q in enumerate(widths)
    ]
    test.append(["rect", 2, 2, end - 2, l + 12, 1])
    test.append(
        [
            "poly",
            [end + 4, 2],
            [end + tab + 12, 2],
            [end + tab + 12, 14],
            [end + tab + 8, 14],
            [end + tab + 8, 14 + T],
            [end + 8, 14 + T],
            [end + 8, 14],
            [end + 4, 14],
        ]
    )
    report["Fit_ONLY"] = output(
        dest / "Fit_ONLY", end + tab + 16, max(16 + T, l + 14), [contour(p, 0, 0) for p in test]
    )
    save(
        "cut_readback.json",
        dict(
            units="mm",
            kerf_applied=False,
            slot_widths_left_to_right=widths,
            kit_layout=rows,
            files=report,
            scope="Own-format parser verifies coordinates, arcs and closure; not machine or external software compatibility.",
        ),
    )
