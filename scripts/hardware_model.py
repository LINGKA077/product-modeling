"""Hardware envelopes kept outside shell manufacturing meshes. Units: mm."""
from math import pi, cos, sin, sqrt
from recipe import require


def name(p):
    layer = {"base": "B", "lid": "T", "washer": "W", "board": "M"}[p["layer"]]
    return f"{p['id']}_{p['station']:02}_{p['shape']}_{layer}"


def cad_parts(report):
    """A separate hardware-only SolidCraft job. Screws use one combined solid."""
    parts = []
    for p in report["pieces"]:
        x, y = p["x"], p["y"]
        r = p["od"] / 2
        z, Z = p["z0"], p["z1"]
        kind = p["shape"]

        def poly(rad):
            return ["poly"] + [[x + rad * cos(i * pi / 3), y + rad * sin(i * pi / 3)] for i in range(6)]

        def disk(rad):
            return ["circle", x, y, rad]

        steps = []

        def action(op, a, b, profile):
            steps.append(dict(op=op, axis="Z", lo=a, hi=b, profiles=[profile], rim=0, param=None))

        if kind == "shaft":
            continue
        action("new", z, Z, poly(r) if kind in ("post", "nut") else disk(r))
        if p["bore"]:
            action("cut", z - 0.1, Z + 0.1, disk(p["bore"] / 2))
        if kind == "head":
            rod = next(
                a
                for a in report["pieces"]
                if a["shape"] == "shaft" and all(a[k] == p[k] for k in ("id", "layer", "station"))
            )
            sign = p["key"] > 0
            mid = (z + Z) / 2
            action(
                "join",
                rod["z0"] - (0.05 if sign else 0),
                rod["z1"] + (0 if sign else 0.05),
                disk(rod["od"] / 2),
            )
            action(
                "cut", z - 0.1 if sign else mid, mid if sign else Z + 0.1, poly(abs(p["key"]) / sqrt(3))
            )
            z = min(z, rod["z0"])
            Z = max(Z, rod["z1"])
        ry = r * sqrt(3) / 2 if kind in ("nut", "post") else r
        parts.append(dict(name=name(p), steps=steps, bounds=[[x - r, y - ry, z], [x + r, y + ry, Z]]))
    require(
        len({a["name"] for a in parts}) == len(parts) == sum(row["qty"] for row in report["rows"]),
        "五金实体与 BOM 数量不一致",
    )
    return parts


def cad_job(report):
    import cad

    job = {"spec": {"kind": "hardware", "finish": "alloy"}, "parts": cad_parts(report)}
    # Contacts are intended at seats and in simplified tapped bores, not a shell clearance test.
    return {"commands": [x for x in cad.commands(job) if x["command"] != "inspect.interference"]}


def blender_setup(report, collection, link, mats):
    """Closed ring/hex meshes and recessed socket-heads, no helical thread representation."""
    import bpy

    for p in report["pieces"]:
        k = p["shape"]
        r = p["od"] / 2
        z, Z = p["z0"], p["z1"]
        x, y = p["x"], p["y"]
        verts = []
        faces = []
        N = 48

        def ring(level, rad, hexagon=False):
            a = len(verts)
            for i in range(N):
                ang = 2 * pi * i / N
                radius = rad * cos(pi / 6) / cos((i % 8 - 4) * pi / 24) if hexagon else rad
                verts.append((x + radius * cos(ang), y + radius * sin(ang), level))
            return [a + i for i in range(N)]

        def bridge(a, b):
            for i in range(N):
                j = (i + 1) % N
                faces.append((a[i], a[j], b[j], b[i]))

        low = ring(z, r, k in ("post", "nut"))
        high = ring(Z, r, k in ("post", "nut"))
        bridge(low, high)
        if p["bore"]:
            a = ring(z, p["bore"] / 2)
            b = ring(Z, p["bore"] / 2)
            bridge(high, b)
            bridge(b, a)
            bridge(a, low)
        elif k == "head":
            is_bottom = p["key"] > 0
            R = abs(p["key"]) / sqrt(3)
            lip = ring(z if is_bottom else Z, R, True)
            recess = ring((z + Z) / 2, R, True)
            if is_bottom:
                bridge(lip, low)
                bridge(recess, lip)
                faces.extend([high, recess[::-1]])
            else:
                bridge(high, lip)
                bridge(lip, recess)
                faces.extend([low[::-1], recess])
        else:
            faces.extend([low[::-1], high])
        label = name(p)
        mesh = bpy.data.meshes.new(label)
        mesh.from_pydata(verts, [], faces)
        mesh.update()
        o = link(collection, mesh, label)
        o["layer"] = p["layer"]
        o["bom_id"] = p["id"]
        o["role"] = "hardware_reference_only"
        o["station"] = p["station"]
        o["bom_fingerprint"] = report["fingerprint"]
        mesh.materials.append(mats[k])
        bevel = o.modifiers.new("Edge light", "BEVEL")
        bevel.width = min(0.075, (Z - z) / 8)
        bevel.segments = 3
    bpy.data.texts.new("Hardware-BOM.json").write(
        __import__("json").dumps(
            {k: report[k] for k in ("rows", "joints", "issues", "fingerprint")},
            ensure_ascii=False,
            indent=2,
        )
    )
