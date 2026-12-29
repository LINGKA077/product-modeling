"""Local product studio: colours and proxy parts are NOT machining geometry."""
import math, random, os, json
import bpy
from mathutils import Vector, Matrix, Quaternion
from math import pi


def material(name, h, rough=0.4, metal=0, glass=0, edge=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    rgb = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    m.diffuse_color = tuple(x / 12.92 if x < 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in rgb) + (
        1,
    )
    nt = m.node_tree
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    for key, val in [
        ("Base Color", m.diffuse_color),
        ("Metallic", metal),
        ("Roughness", rough),
        ("Transmission Weight", glass),
        ("IOR", 1.49),
    ]:
        b.inputs[key].default_value = val
    if edge:
        bevel = nt.nodes.new("ShaderNodeBevel")
        bevel.inputs["Radius"].default_value = edge
        bevel.samples = 3
        bevel.location = (-350, -120)
        nt.links.new(bevel.outputs[0], b.inputs["Normal"])
    if glass:
        mix = nt.nodes.new("ShaderNodeMixShader")
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        lightpath = nt.nodes.new("ShaderNodeLightPath")
        nt.links.new(lightpath.outputs["Is Shadow Ray"], mix.inputs[0])
        tr.inputs["Color"].default_value = (0.84, 0.92, 0.94, 1)
        nt.links.new(b.outputs[0], mix.inputs[1])
        nt.links.new(tr.outputs[0], mix.inputs[2])
        nt.links.new(
            mix.outputs[0],
            next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL").inputs["Surface"],
        )
    if name == "Satin alloy":
        coord = nt.nodes.new("ShaderNodeTexCoord")
        stretch = nt.nodes.new("ShaderNodeVectorMath")
        stretch.operation = "MULTIPLY"
        stretch.inputs[1].default_value = (1, 135, 88)
        nt.links.new(coord.outputs["Generated"], stretch.inputs[0])
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 8
        noise.inputs["Detail"].default_value = 2
        nt.links.new(stretch.outputs[0], noise.inputs["Vector"])
        ramp = nt.nodes.new("ShaderNodeMapRange")
        ramp.inputs["To Min"].default_value = 0.23
        ramp.inputs["To Max"].default_value = 0.37
        nt.links.new(noise.outputs["Fac"], ramp.inputs["Value"])
        nt.links.new(ramp.outputs[0], b.inputs["Roughness"])
    return m


def link(col, data, name):
    o = bpy.data.objects.new(name, data)
    col.objects.link(o)
    return o


def proxies(spec, i, coll, prism, hardware):
    board = coll("02 Proxy")
    marks = coll("03 Graphics")
    hw = coll("04 Hardware")
    w, d, t = spec["board"]
    z = i["pcb_top_z"]
    H = i["assembly_mm"][2]
    panel = spec["kind"] == "acrylic"
    mill = spec["kind"] == "cnc"
    steel = material("Nickel", "BBC5CC", 0.26, 0.82)
    black = material("Socket", "101720", 0.42)
    gold = material("Brass", "E1A856", 0.27, 0.74)
    resin = material("Resin", "252C34", 0.48)
    pcb = material("Solder mask", "23343B", 0.51)
    tan = material("Ceramic", "C9AF8D")
    white = material("Salt", "F6F3E9")
    ink = material("Carbon", "243446")
    accent = material("Signal", "FF6228", 0.32)
    blue = material("Insert", "1C79BA")
    green = material("Link", "8EC65F")
    dark = material("Void", "050810", 0.9)

    def shape(name, axis, p, a, b, mat, col=board, r=0, check=False, group="board"):
        o = prism(name, axis, a, b, [p], col)
        o.data.materials.append(mat)
        o["layer"] = group
        o["check_proxy"] = check
        if r:
            mod = o.modifiers.new("Highlight", "BEVEL")
            mod.width = r
            mod.segments = 3
        return o

    def box(name, x, y, X, Y, a, b, mat, r=0.1, check=True):
        return shape(name, "Z", ["rect", x, y, X, Y, 0], a, b, mat, r=r, check=check)

    def text(body, loc, size, mat, angles=(0, 0, 0), layer="lid", align="LEFT"):
        if not body:
            return
        font = bpy.data.curves.new("Mark", "FONT")
        font.body = body
        font.size = size
        font.align_x = align
        font.align_y = "CENTER"
        font.space_character = 1.12
        font.offset = 0.021 * size
        o = link(marks, font, "Mark " + body)
        o.location = loc
        if layer == "lid" and primary_view(spec) < 0:
            angles = (0, 0, math.pi)
            font.align_x = "RIGHT"
        o.rotation_euler = angles
        font.materials.append(mat)
        o["layer"] = layer

    if hardware:
        from hardware_model import blender_setup

        blender_setup(
            hardware,
            hw,
            link,
            dict(
                post=gold, head=black, nut=steel, insert=gold, shaft=steel, washer=white, sleeve=resin
            ),
        )
    if spec["label"]:
        a, b = (0.37 * w, 0.52 * d) if mill else (0.09 * w, 0.09 * d)
        tone = white if (panel or spec["finish"] == "ink" or mill) else ink
        for j in range(3):
            shape(
                "Signal",
                "Z",
                ["slot", a + j * 2.6, b - 1.65, a + 0.95 + j * 2.6, b + 1.65, 1.55],
                H + 0.008,
                H + 0.033,
                accent,
                marks,
                group="lid",
            )
        text(
            spec["label"],
            (a + 8.5, b, H + 0.04),
            min(5.2, w * 0.44 / max(len(spec["label"]), 1)),
            tone,
        )
    if not spec["demo_pcb"]:
        # Clearance solids are not parts and must not appear in product renders or STL.
        if i.get('fit', {}).get('dimensions') == 'matched':
            outline = box('PCB reference', 0, 0, w, d, z-t, z, pcb, r=0, check=False)
            outline.hide_render = True
            outline.display_type = 'WIRE'
            for j, path in enumerate(i['fit']['paths'], 1):
                probe = box(f"Access {j} {path['label']}", *path['box'], accent, r=0)
                probe.hide_render = True
                probe.display_type = 'WIRE'
        return
    shape("PCB envelope", "Z", ["rect", 0, 0, w, d, 1.6], z - t, z, pcb, r=0.09)
    for x, y in spec["mounts"]:
        for r, mat, k in [(2.8, gold, 0.035), (spec["pass_d"] / 2, dark, 0.05)]:
            shape("Pad", "Z", ["circle", x, y, r], z, z + k, mat)
    # Visual proxies only. Mark all connector envelopes and raised packages for shell checks.
    for f, u, b, h, label, kind in spec["ports"]:
        axis = "Y" if f in ("front", "back") else "X"
        sg = -1 if f in ("front", "left") else 1
        end = 0 if sg < 0 else (w if axis == "X" else d)
        edge = spec["sheet"] + i["wall_gap"] if panel else spec["gap"] + spec["wall"]
        face = end + sg * (edge - 0.5)
        yy = z + h / 2

        def plug(name, mat, du, dv, width, height, delta, thick=0.08, rad=0.08, check=False):
            a = face + sg * delta
            b2 = a - sg * thick
            x = u + du
            y = yy + dv
            p = [
                "rect",
                x - width / 2,
                y - height / 2,
                x + width / 2,
                y + height / 2,
                min(rad, 0.48 * width, 0.48 * height),
            ]
            return shape(
                name, axis, p, min(a, b2), max(a, b2), mat, r=0.045 if check else 0, check=check
            )

        plug(
            "Envelope " + label,
            black if kind == "dc" else steel,
            0,
            0,
            b,
            h,
            0,
            min(12, b * 0.77) + edge,
            0.65,
            True,
        )
        if kind == "dc":
            for j, (r, mat) in enumerate([(0.414, gold), (0.351, dark), (0.087, steel)]):
                a = face + sg * (j + 1) * 0.055
                shape(
                    "DC",
                    axis,
                    ["circle", u, yy, min(b, h) * r],
                    min(a, a - sg * 0.07),
                    max(a, a - sg * 0.07),
                    mat,
                )
        else:
            plug(
                "Mouth",
                dark,
                0,
                0.01 * h,
                0.89 * b,
                0.81 * h,
                0.06,
                rad=(1.5 if kind == "usb-c" else 0.3),
            )
            if kind == "lan":
                for sign in (-1, 1):
                    plug("Shoulder", steel, sign * 0.31 * b, -h * 0.33, 0.29 * b, 0.19 * h, 0.12)
                    plug(
                        "LED",
                        green if sign < 0 else gold,
                        sign * 0.34 * b,
                        -h * 0.36,
                        0.155 * b,
                        0.086 * h,
                        0.17,
                    )
                for j in range(8):
                    plug(
                        "Contact",
                        gold,
                        (j - 3.5) * b * 0.071,
                        0.35 * h,
                        0.021 * b,
                        0.095 * h,
                        0.11,
                    )
            elif kind in ("usb-a", "usb-c"):
                plug(
                    "Tongue",
                    blue if kind == "usb-a" else resin,
                    0,
                    h * 0.11,
                    0.72 * b,
                    0.23 * h,
                    0.12,
                    rad=0.25,
                )
                for j in range(6):
                    plug("Contact", gold, (j - 2.5) * b * 0.096, 0.11 * h, 0.032 * b, 0.05 * h, 0.15)
        if not panel and f in ("front", "left"):
            loc = (u, -edge - 0.02, z * 0.37) if axis == "Y" else (-edge - 0.02, u, z * 0.37)
            text(
                label,
                loc,
                min(1.46, b / max(1, len(label)) * 1.4),
                accent if kind == "dc" else white,
                (pi / 2, 0, 0 if axis == "Y" else -pi / 2),
                "base",
                "CENTER",
            )
    if min(w, d) < 48:
        return
    rng = random.Random(7)
    for relx, rely, rx, ry in [
        (0.52, 0.53, 0.18, 0.24),
        (0.31, 0.53, 0.12, 0.19),
        (0.75, 0.48, 0.11, 0.16),
        (0.72, 0.71, 0.14, 0.105),
        (0.32, 0.77, 0.12, 0.08),
    ]:
        x = relx * w
        y = rely * d
        a = rx * w / 2
        b = ry * d / 2
        box("BGA", x - a, y - b, x + a, y + b, z, z + 1.25, black)
        box(
            "Package",
            x - a + 0.35,
            y - b + 0.35,
            x + a - 0.35,
            y + b - 0.35,
            z + 1.24,
            z + 1.85,
            resin,
        )
        for j in range(6):
            u = x - a + 2 * a * (j + 0.5) / 6
            for side in (-1, 1):
                v = y + side * (b + 1.45)
                box("Terminal", u - 0.56, v - 0.8, u + 0.56, v + 0.8, z, z + 0.6, steel, 0.045)
                box(
                    "Capacitor",
                    u - 0.54,
                    v - 0.53,
                    u + 0.54,
                    v + 0.53,
                    z + 0.12,
                    z + 0.68,
                    rng.choice([tan, resin]),
                    0.055,
                )
    for j in range(12):
        x = 0.18 * w + (0.054 * w) * j
        y = d * 0.323
        box("SMT pad", x - 0.75, y - 1.2, x + 0.75, y + 1.2, z, z + 0.48, steel, 0.05)
        box("Filter", x - 0.74, y - 0.78, x + 0.74, y + 0.78, z + 0.08, z + 0.58, tan, 0.05)
        if j < 10:
            x = w * 0.885
            y = d * (0.25 + 0.05 * j)
            box("IC", x - 2, y - 0.99, x + 2, y + 0.99, z, z + 0.86, resin, 0.12)
            for sign in (-1, 1):
                box(
                    "Lead",
                    x + 2.27 * sign - 0.21,
                    y - 0.58,
                    x + 2.27 * sign + 0.21,
                    y + 0.58,
                    z,
                    z + 0.4,
                    steel,
                    0.04,
                )
    for j in range(12):
        for row in (0, 1):
            x = w * 0.5 + (j - 5.5) * 2.54
            y = d - 5.6 + 2.54 * row
            box("Header", x - 1.26, y - 1.26, x + 1.26, y + 1.26, z, z + 2.35, black, 0.12)
            box("Pin", x - 0.32, y - 0.32, x + 0.32, y + 0.32, z + 2.35, z + 7.8, gold, 0.06)


def frame(s, cam, points, direction, ortho, margin=1.13):
    unit = Vector(direction).normalized()
    q = (
        (Quaternion((1, 0, 0, 0)) if unit.z > 0 else Quaternion((0, 1, 0, 0)))
        if abs(unit.z) > 0.99999
        else (-unit).to_track_quat("-Z", "Y")
    )
    local = [q.inverted() @ p for p in points]
    low, high = [Vector([fn(v[i] for v in local) for i in range(3)]) for fn in (min, max)]
    ctr = (low + high) * 0.5
    aspect = s.render.resolution_x / s.render.resolution_y
    span = max(high.x - low.x, aspect * (high.y - low.y))
    cam.data.type = "ORTHO" if ortho else "PERSP"
    cam.data.ortho_scale = span * margin
    cam.data.lens = 78
    cam.data.sensor_fit = "HORIZONTAL"
    dist = (
        span * 4
        if ortho
        else max(
            (p.z - ctr.z)
            + max(abs(p.x - ctr.x), aspect * abs(p.y - ctr.y)) * margin * 2 * cam.data.lens / 36
            for p in local
        )
    )
    cam.data.clip_end = max(10000, dist * 6)
    cam.data.clip_start = 0.05
    cam.location = q @ ctr + unit * dist
    cam.rotation_euler = q.to_euler()
    s.camera = cam


def primary_view(spec):
    # Keep a common board datum. Rotate only the camera to show the busy sides first.
    ports = spec.get("ports", [])
    return -1 if sum(1 if p[0] in ("back", "right") else -1 for p in ports) > 0 else 1


def setup(s, parts, plan, coll, prism):
    spec = plan["spec"]
    kind = spec["kind"]
    info = plan["info"]
    studio = coll("90 Studio")
    mats = {
        "chalk": material("Chalk", "EBE9DE", 0.38, edge=0.12),
        "ink": material("Basalt", "253447", 0.35, 0.09, edge=0.12),
        "alloy": material("Satin alloy", "77838F", 0.31, 0.89, edge=0.13),
    }
    if kind == "acrylic":
        mats.update(
            clear=material("Clear PMMA", "F3FCFF", 0.022, 0, 1, 0.07),
            tint=material("Lagoon PMMA", "8EBDCA", 0.067, 0, 1, 0.095),
        )
    for o in parts:
        key = spec["finish"]
        if o.name == "Base" and kind in ("case", "cnc", "acrylic"):
            key = "ink"
        elif kind == "acrylic":
            key = "clear" if o.name == "Lid" else "tint"
        o.data.materials.clear()
        o.data.materials.append(mats[key])
        o.data.set_sharp_from_angle(angle=math.radians(31))
        for f in o.data.polygons:
            f.material_index = 0
            f.use_smooth = True
    if kind in ("case", "cnc", "acrylic"):
        proxies(spec, info, coll, prism, plan.get("hardware"))
    points = [Vector(v) for o in parts for v in o.bound_box]
    lo, hi = [Vector([fn(v[j] for v in points) for j in range(3)]) for fn in (min, max)]
    c = (lo + hi) / 2
    L = max(hi - lo)
    scale = L / 115
    s.world = bpy.data.worlds.new("Soft studio")
    s.world.use_nodes = True
    bg = s.world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.72, 0.83, 1, 1)
    bg.inputs["Strength"].default_value = 0.32
    s.render.engine = "CYCLES"
    s.cycles.samples = 48
    s.cycles.use_denoising = True
    s.cycles.max_bounces = 10
    s.cycles.transparent_max_bounces = 12
    s.cycles.transmission_bounces = 8
    s.render.resolution_percentage = 100
    s.render.resolution_x = 1800
    s.render.resolution_y = 1350
    s.render.image_settings.color_mode = "RGB"
    s.view_settings.view_transform = "AgX"
    s.view_settings.look = "AgX - Medium High Contrast"
    mesh = bpy.data.meshes.new("Sweep")
    mesh.from_pydata(
        [
            (
                c.x + x * L,
                c.y + y * L,
                lo.z - plan.get("hardware", {}).get("bottom_projection_mm", 0) - 0.015,
            )
            for x, y in [(-80, -80), (80, -80), (80, 80), (-80, 80)]
        ],
        [],
        [(0, 1, 2, 3)],
    )
    floor = link(studio, mesh, "Sweep")
    mesh.materials.append(material("Stone", "8699A6", 0.74))
    sign = primary_view(spec)
    for name, offset, power, w, h, rgb in [
        ("Key", (-125, -90, 155), 405000, 125, 86, (1, 0.91, 0.79)),
        ("Rim", (88, 105, 139), 365000, 150, 48, (0.85, 0.93, 1)),
        ("Fill", (75, -158, 47), 146000, 100, 86, (0.81, 0.91, 1)),
        ("Strip", (-140, 61, 54), 80000, 100, 47, (1, 0.91, 0.8)),
    ]:
        light = bpy.data.lights.new(name, "AREA")
        light.shape = "RECTANGLE"
        light.energy = power * scale**2
        light.size = w * scale
        light.size_y = h * scale
        light.color = rgb
        if name == "Rim" and kind in ("acrylic", "cnc"):
            offset = (152, 42, 110) if kind == "cnc" else (165, -54, 95)
            light.size_y *= 0.7
            light.energy *= 0.69
        o = link(studio, light, name)
        # Keep the reflection cards aligned with the hero view when the port side changes.
        o.location = c + Vector((sign * offset[0], sign * offset[1], offset[2])) * scale
        o.rotation_euler = (c - o.location).to_track_quat("-Z", "Y").to_euler()
    cam = link(studio, bpy.data.cameras.new("Product"), "Product")
    frame(s, cam, points, (-0.79 * sign, -sign, 0.83), False, 1.14)
    for a in bpy.context.screen.areas:
        if a.type == "VIEW_3D":
            sp = a.spaces.active
            sp.clip_start = 0.04
            sp.clip_end = 50000
            sp.shading.color_type = "MATERIAL"
            sp.overlay.show_overlays = False
            reg = sp.region_3d
            reg.view_location = c
            reg.view_distance = L * 1.65
            reg.view_rotation = cam.rotation_euler.to_quaternion()
            reg.view_perspective = "ORTHO"
    studio.hide_viewport = True


def render(s, out, plan, quality):
    studio = bpy.data.collections["90 Studio"]
    studio.hide_viewport = False
    parts = list(bpy.data.collections["01 Parts"].objects)
    cam = s.camera
    floor = studio.objects["Sweep"]
    kind = plan["spec"]["kind"]
    panel = kind == "acrylic"
    case = kind in ("case", "cnc", "acrylic")
    final = quality == "final"
    s.render.use_persistent_data = True
    s.render.image_settings.file_format = "PNG"
    s.render.image_settings.color_mode = "RGB"
    s.render.resolution_percentage = 100
    if os.getenv("STUDIO_DEVICE", "").upper() in ("OPTIX", "CUDA", "METAL", "HIP"):
        try:
            p = bpy.context.preferences.addons["cycles"].preferences
            backend = os.environ["STUDIO_DEVICE"].upper()
            p.compute_device_type = backend
            devices = p.get_devices_for_type(backend)
            for dev in devices:
                dev.use = dev.type == backend
            if any(d.use for d in devices):
                s.cycles.device = "GPU"
        except Exception as e:
            print("GPU unavailable; local CPU fallback", e)
    print("Rendering:", s.cycles.device, flush=True)
    others = [
        o for c in s.collection.children if c.name not in ("01 Parts", "90 Studio") for o in c.objects
    ]
    rest = {o: o.location.copy() for o in parts + others}
    shots = {}
    hidden = {o for o in others if o.hide_render}

    def reset():
        for o, x in rest.items():
            o.location = x.copy()
            o.hide_render = o in hidden

    def shoot(name, direction, w, h, samples, ortho=False, margin=1.15):
        s.render.resolution_x = w
        s.render.resolution_y = h
        s.cycles.samples = samples
        bpy.context.view_layer.update()
        visible = [o for o in parts if not o.hide_render]
        visible.extend(o for o in others if o.get("bom_id") and not o.hide_render)
        pts = [o.matrix_world @ Vector(v) for o in visible for v in o.bound_box]
        frame(s, cam, pts, direction, ortho, margin)
        s.render.filepath = str(out / (name + ".png"))
        s.render.film_transparent = ortho
        floor.hide_render = ortho
        s.render.image_settings.color_mode = "RGBA" if ortho else "RGB"
        print("VIEW", name, flush=True)
        bpy.ops.render.render(write_still=True)
        shots[name] = [w, h]

    size = 1920 if final else 960
    spp = 56 if final else (18 if panel else 10)
    sign = primary_view(plan["spec"])
    shoot("hero", (-0.8 * sign, -sign, 0.8), size, size * 3 // 4, spp)
    shoot("reverse", (0.8 * sign, sign, 0.6), size, size * 3 // 4, spp)
    if case:
        L = plan["info"]["assembly_mm"][0]
        dz = L * (1.63 if panel else 0.94)
        for o in parts + others:
            layer = o.get("layer", o.name.lower())
            if layer == "lid":
                o.location.z += dz
            elif layer == "board":
                o.location.z += L * (0.5 if panel else 0.335)
            elif layer == "washer":
                o.hide_render = True
            elif layer in ("front", "back", "left", "right"):
                o.location.z += L * 1.05
                o.location += (
                    Vector(
                        {
                            "front": (0, -0.17, 0),
                            "back": (0, 0.17, 0),
                            "left": (-0.15, 0, 0),
                            "right": (0.15, 0, 0),
                        }[layer]
                    )
                    * L
                )
        shoot(
            "exploded",
            (-0.57 * sign, -sign, 0.63),
            int(size * 0.83),
            int(size * (1.37 if panel else 1.04)),
            spp,
            margin=1.105,
        )
    k = 960 if final else 540
    for name, vec in [
        ("top", (0, 0, 1)),
        ("bottom", (0, 0, -1)),
        ("front", (0, -1, 0)),
        ("back", (0, 1, 0)),
        ("left", (-1, 0, 0)),
        ("right", (1, 0, 0)),
        ("inside", (-0.6, -1, -1.3)),
        ("tray", (-0.6, -1, 1.3)),
    ]:
        reset()
        if name in ("inside", "tray"):
            if not case:
                continue
            for o in others:
                o.hide_render = True
            for o in parts:
                o.hide_render = o.name != "Lid" if name == "inside" else o.name != "Base"
        shoot(name, vec, k, int(k * (0.7 if vec[2] else 0.47)), 10 if final else 4, True, 1.105)
    (out / "views.json").write_text(json.dumps(shots), encoding="utf8")
