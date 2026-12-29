"""Blender background worker. No startup edit, no overwriting of source files."""
import bpy, bmesh, json, sys, math, itertools
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree
from pathlib import Path
from math import sin, cos, pi, atan2

if not bpy.app.background or "--" not in sys.argv:
    raise RuntimeError("Run via model.py, in a separate background Blender process")
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from recipe import xyz, require

mode, out, quality = sys.argv[sys.argv.index("--") + 1 :]
out = Path(out)


def load(fn):
    return json.loads((out / fn).read_text(encoding="utf8"))


def write(fn, data):
    (out / fn).write_text(
        json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf8"
    )


plan = load("plan.json")
if mode in ("native", "bridge", "reimport", "printcheck"):
    require(not bpy.data.filepath, "New scene required")
    bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene


def loop(p):
    typ, *args = p

    def arc(x, y, r, a, b, n):
        return [
            (x + r * cos(a + (b - a) * i / n), y + r * sin(a + (b - a) * i / n)) for i in range(n + 1)
        ]

    if typ == "poly":
        return args
    if typ == "circle":
        return arc(*args, 0, 2 * pi, 64)[:-1]
    x, y, X, Y, r = args
    if typ == "slot":
        a = atan2(Y - y, X - x) - pi / 2
        return arc(X, Y, r / 2, a, a + pi, 20) + arc(x, y, r / 2, a + pi, a + 2 * pi, 20)
    if not r:
        return [(x, y), (X, y), (X, Y), (x, Y)]
    pts = []
    for j, (u, v) in enumerate(((X - r, Y - r), (x + r, Y - r), (x + r, y + r), (X - r, y + r))):
        pts += arc(u, v, r, j * pi / 2, (j + 1) * pi / 2, 14)
    return pts


def prism(name, axis, lo, hi, profiles, col, rim=0):
    verts = []
    faces = []
    for p in profiles:
        points = loop(p)
        n = len(points)
        k = len(verts)
        if axis == "Y":
            points.reverse()
        for z in (lo, hi):
            verts.extend(xyz(axis, x, y, z) for x, y in points)
        faces.extend([tuple(reversed(range(k, k + n))), tuple(range(k + n, k + 2 * n))])
        for i in range(n):
            a = k + i
            b = k + (i + 1) % n
            faces.append((a, b, b + n, a + n))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    if rim:
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.normal_update()
        level = hi if rim > 0 else lo
        edges = [e for e in bm.edges if all(abs(v.co.z - level) < 0.0001 for v in e.verts)]
        bmesh.ops.bevel(bm, geom=edges, offset=abs(rim), segments=6, affect="EDGES", profile=0.5)
        bm.to_mesh(mesh)
        bm.free()
        mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    return obj


def native(part, col):
    name = part["name"]
    target = None
    for i, op in enumerate(part["steps"]):
        tool = prism(
            "Tool" if i else name, op["axis"], op["lo"], op["hi"], op["profiles"], col, op["rim"]
        )
        if i == 0:
            target = tool
            continue
        mod = target.modifiers.new(f"{i} {op['op']}", "BOOLEAN")
        mod.solver = "EXACT"
        mod.object = tool
        mod.operation = "UNION" if op["op"] == "join" else "DIFFERENCE"
        bpy.context.view_layer.objects.active = target
        require("FINISHED" in bpy.ops.object.modifier_apply(modifier=mod.name), "Boolean failed")
        bpy.data.objects.remove(tool, do_unlink=True)
    bm = bmesh.new()
    bm.from_mesh(target.data)
    bm.normal_update()
    bmesh.ops.triangulate(
        bm, faces=[face for face in bm.faces if len(face.verts) > 4], ngon_method="BEAUTY"
    )
    bm.normal_update()
    es = [
        e
        for e in bm.edges
        if e.calc_face_angle(2) < 0.00001 and all(len(f.verts) == 3 for f in e.link_faces)
    ]
    bmesh.ops.beautify_fill(bm, faces=[p for p in bm.faces if len(p.verts) == 3], edges=es)
    bm.to_mesh(target.data)
    bm.free()
    target.data.update()
    return target


def read_stl(name, col, folder=None):
    p = (folder or out) / (name + ".stl")
    before = set(s.objects)
    bpy.ops.wm.stl_import(
        filepath=str(p),
        use_scene_unit=False,
        global_scale=1,
        forward_axis="Y",
        up_axis="Z",
        use_mesh_validate=False,
    )
    objects = list(set(s.objects) - before)
    require(len(objects) == 1, name + " STL is not one object")
    obj = objects[0]
    obj.name = name
    if col and obj.name not in col.objects:
        for old in list(obj.users_collection):
            old.objects.unlink(obj)
        col.objects.link(obj)
    return obj


def collection(name):
    c = bpy.data.collections.new(name)
    s.collection.children.link(c)
    return c


def build():
    import studio

    s.unit_settings.system = "METRIC"
    s.unit_settings.scale_length = 0.001
    s.unit_settings.length_unit = "MILLIMETERS"
    col = collection("01 Parts")
    tools = []
    for p in plan["parts"]:
        o = read_stl(p["name"], col) if mode == "bridge" else native(p, col)
        o["geometry_source"] = "SolidCraft / mm" if mode == "bridge" else "Blender / mm"
        o["role"] = "part"
        tools.append(o)
    bpy.context.view_layer.update()
    if mode == "native":
        for o in tools:
            bpy.ops.object.select_all(action="DESELECT")
            o.select_set(True)
            bpy.context.view_layer.objects.active = o
            bpy.ops.wm.stl_export(
                filepath=str(out / (o.name + ".stl")),
                check_existing=True,
                ascii_format=False,
                export_selected_objects=True,
                apply_modifiers=True,
                use_scene_unit=False,
                global_scale=1,
                forward_axis="Y",
                up_axis="Z",
            )
    studio.setup(s, tools, plan, collection, prism)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = None
    bpy.data.texts.new("Spec.json").write(json.dumps(plan["spec"], ensure_ascii=False, indent=2))
    s.render.filepath = "//studio_"
    s.render.image_settings.file_format = "PNG"
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "model.blend"), compress=True)


def topology(o, factor):
    dg = bpy.context.evaluated_depsgraph_get()
    eo = o.evaluated_get(dg)
    me = eo.to_mesh()
    bm = bmesh.new()
    try:
        bm.from_mesh(me)
        bm.transform(Matrix.Scale(factor, 4) @ eo.matrix_world)
        bm.normal_update()
        bm.verts.index_update()
        vs = [v.co.copy() for v in bm.verts]
        ts = [tuple(l.vert.index for l in tri) for tri in bm.calc_loop_triangles()]
        require(vs and ts, f"{o.name}: empty mesh")
        bounds = [[round(fn(v[j] for v in vs), 5) for j in range(3)] for fn in (min, max)]
        unseen = set(bm.verts)
        count = 0
        while unseen:
            queue = [unseen.pop()]
            count += 1
            while queue:
                v = queue.pop()
                for edge in v.link_edges:
                    other = edge.other_vert(v)
                    if other in unseen:
                        unseen.remove(other)
                        queue.append(other)
        tree = BVHTree.FromPolygons(vs, ts, all_triangles=True)
        cross = [(i, j) for i, j in tree.overlap(tree) if i < j and set(ts[i]).isdisjoint(ts[j])]
        bad = sum((vs[b] - vs[a]).cross(vs[c] - vs[a]).length < 1e-8 for a, b, c in ts)
        errors = dict(
            non_manifold_edges=sum(not e.is_manifold for e in bm.edges),
            non_manifold_vertices=sum(not v.is_manifold for v in bm.verts),
            winding=sum(not e.is_contiguous for e in bm.edges),
            degenerate=bad,
            nonadjacent_crossings=len(cross),
        )
        volume = round(bm.calc_volume(signed=True), 5)
        return (
            dict(
                bounds_mm=bounds,
                triangles=len(ts),
                components=count,
                signed_mm3=volume,
                errors=errors,
                crossing_samples_mm=[list(vs[ts[i][0]]) for i, j in cross[:3]],
                closed_candidate=not any(errors.values()) and count == 1 and volume > 0,
            ),
            tree,
        )
    finally:
        bm.free()
        eo.to_mesh_clear()


def compare(a, b, tol=0.025):
    return all(abs(x - y) <= tol for row, row2 in zip(a, b) for x, y in zip(row, row2))


def verify():
    audit = mode == "audit"
    again = mode == "reimport"
    errors = []
    trees = {}
    rows = {}
    hits = {}
    tested = 0
    proxy_hits = {}
    proxy_count = 0
    factor = 1
    if audit:
        names = plan["audit"]
        require(
            s.unit_settings.system != "NONE",
            "Scene units are NONE: cannot assert millimetres; check scene scale first",
        )
        factor = s.unit_settings.scale_length * 1000
    else:
        names = [p["name"] for p in plan["parts"]]
        if again:
            for n in names:
                read_stl(n, None)
            before = load("verify.json")["parts"]
        else:
            factor = s.unit_settings.scale_length * 1000
    bpy.context.view_layer.update()
    if mode == "verify":
        for n in names:
            o = s.objects[n]
            require(
                o.active_material and all(f.material_index == 0 for f in o.data.polygons),
                n + ": missing part material",
            )
    for i, n in enumerate(names):
        o = s.objects.get(n)
        require(o and o.type == "MESH", f"Missing mesh: {n}")
        r, tree = topology(o, factor)
        trees[n] = tree
        rows[n] = r
        if not r["closed_candidate"]:
            errors.append(n + ": topology/volume")
        if not audit:
            if not compare(r["bounds_mm"], plan["parts"][i]["bounds"]):
                errors.append(n + ": bounds")
            if again:
                ref = before[n]
                size = (out / (n + ".stl")).stat().st_size
                if not (
                    size == 84 + 50 * r["triangles"]
                    and ref["triangles"] == r["triangles"]
                    and compare(ref["bounds_mm"], r["bounds_mm"], 0.001)
                    and abs(ref["signed_mm3"] - r["signed_mm3"]) < max(0.1, ref["signed_mm3"] * 0.00001)
                ):
                    errors.append(n + ": STL roundtrip")
            elif (out / "reopened.json").exists():
                native = next(b for b in load("reopened.json")["bodies"] if b["name"] == n)
                r["mesh_vs_cad_volume_ratio"] = r["signed_mm3"] / native["volume_mm3"]
                if abs(r["mesh_vs_cad_volume_ratio"] - 1) > 0.005:
                    errors.append(n + ": mesh volume deviates from CAD >0.5%")
    for a, b in itertools.combinations(names, 2):
        count = len(trees[a].overlap(trees[b]))
        if count:
            hits[a + " / " + b] = count
    if hits:
        errors.append("part surface contact or crossing")
    failed = []
    for n, a, b, expect, tag in plan.get("rays", []):
        d = Vector(b) - Vector(a)
        tested += 1
        hit = trees[n].ray_cast(Vector(a), d.normalized(), d.length)[0] is not None
        if hit != (expect == "hit"):
            failed.append([n, tag, a, b, expect])
    if failed:
        errors.append(f"{len(failed)} probes failed; first: {failed[0][:2]}")
    if mode == "verify" and "hardware" in plan:
        from hardware_check import blender_check

        write(
            "hardware-blender-check.json",
            blender_check(plan["hardware"], bpy.data.collections["04 Hardware"].objects),
        )
    if mode == "verify" and "02 Proxy" in bpy.data.collections:
        dg = bpy.context.evaluated_depsgraph_get()
        for ob in bpy.data.collections["02 Proxy"].objects:
            if ob.type != "MESH" or not ob.get("check_proxy"):
                continue
            proxy_count += 1
            eo = ob.evaluated_get(dg)
            mesh = eo.to_mesh()
            mesh.calc_loop_triangles()
            tree = BVHTree.FromPolygons(
                [eo.matrix_world @ v.co for v in mesh.vertices],
                [t.vertices[:] for t in mesh.loop_triangles],
                all_triangles=True,
            )
            eo.to_mesh_clear()
            for name, tr in trees.items():
                n = len(tree.overlap(tr))
                if n:
                    proxy_hits[ob.name + " / " + name] = n
        if proxy_hits:
            errors.append("proxy surface collision: " + str(list(proxy_hits)[:3]))
    report = dict(
        parts=rows,
        part_surface_contacts=hits,
        probes=tested,
        failed_probes=failed,
        proxy_meshes_tested=proxy_count,
        proxy_hits=proxy_hits,
        issues=errors,
        scope="Evaluated frame, world mm. Surface tests exclude full containment; no certification of fit, tolerances, strength, tool access or cooling.",
    )
    write(mode + ".json", report)
    print(json.dumps(report)[:1600], flush=True)
    if not audit:
        require(not errors, "; ".join(errors))
    if again and plan["spec"]["kind"] == "case":
        folder = out / "print_mm"
        folder.mkdir()
        for name in names:
            obj = s.objects[name]
            lo, hi = rows[name]["bounds_mm"]
            if name == "Lid":
                obj.matrix_world = (
                    Matrix.Translation((-lo[0], hi[1], hi[2]))
                    @ Matrix.Diagonal((1, -1, -1, 1))
                    @ obj.matrix_world
                )
            else:
                obj.matrix_world = Matrix.Translation(tuple(-v for v in lo)) @ obj.matrix_world
            bpy.context.view_layer.update()
            bpy.ops.object.select_all(action="DESELECT")
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            bpy.ops.wm.stl_export(
                filepath=str(folder / (name + ".stl")),
                ascii_format=False,
                export_selected_objects=True,
                apply_modifiers=True,
                use_scene_unit=False,
                global_scale=1,
                forward_axis="Y",
                up_axis="Z",
            )


def printcheck():
    rows = {}
    ref = load("verify.json")["parts"]
    for name, original in ref.items():
        obj = read_stl(name, None, out / "print_mm")
        bpy.context.view_layer.update()
        r, _ = topology(obj, 1)
        rows[name] = r
        lo, hi = original["bounds_mm"]
        size = [b - a for a, b in zip(lo, hi)]
        require(
            compare(r["bounds_mm"], [[0] * 3, size], 0.001)
            and r["closed_candidate"]
            and r["triangles"] == original["triangles"]
            and abs(r["signed_mm3"] - original["signed_mm3"])
            < max(0.15, original["signed_mm3"] * 0.00002),
            "Print orientation or integrity failed: " + name,
        )
    write("printcheck.json", rows)


if mode in ("native", "bridge"):
    build()
elif mode in ("verify", "reimport", "audit"):
    verify()
elif mode == "printcheck":
    printcheck()
elif mode == "studio":
    import studio

    studio.render(s, out, plan, quality)
else:
    raise ValueError(mode)
