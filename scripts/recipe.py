"""Small geometry vocabulary. Millimetres; front is -Y. No eval, plugins or file operands."""
from math import cos, sin, hypot, dist, isfinite, pi
import re


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fields(obj, names):
    expected = set(names.split())
    require(isinstance(obj, dict), "Expected a JSON object")
    require(
        set(obj) == expected,
        f"Missing {sorted(expected-set(obj))}; unknown {sorted(set(obj)-expected)}",
    )


def nums(v, n, name="dimensions"):
    require(
        isinstance(v, (list, tuple))
        and len(v) == n
        and all(type(a) in (int, float) and isfinite(a) and abs(a) <= 10000 for a in v),
        f"{name}: expected {n} finite numbers in mm (|value| <= 10000)",
    )
    return v


def pos(v, n, name="dimensions"):
    nums(v, n, name)
    require(min(v) > 0, f"{name}: dimensions must be positive")
    return v


def xyz(axis, u, v, t):
    return {"X": [t, u, v], "Y": [u, t, v], "Z": [u, v, t]}[axis]


def point_segment(p, a, b):
    x, y = b[0] - a[0], b[1] - a[1]
    f = max(0, min(1, ((p[0] - a[0]) * x + (p[1] - a[1]) * y) / (x * x + y * y or 1)))
    return dist(p, [a[0] + f * x, a[1] + f * y])


def gap_between(a, b, c, d):
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    if side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0:
        return 0
    return min(
        point_segment(a, c, d),
        point_segment(b, c, d),
        point_segment(c, a, b),
        point_segment(d, a, b),
    )


def inward(x, y, w, h, r):
    # Signed clearance inside a rounded rectangle, including its four arcs.
    a, b = abs(x - w / 2) - w / 2 + r, abs(y - h / 2) - h / 2 + r
    return r - hypot(max(a, 0), max(b, 0)) - min(max(a, b), 0)


def profile(p):
    kind, *v = p
    if kind == "rect":
        x, y, X, Y, r = nums(v, 5, kind)
        require(0 <= 2 * r < min(X - x, Y - y), f"Invalid rounded rectangle {p}")
    elif kind == "poly":
        require(3 <= len(v) <= 256, "poly: 3..256 vertices")
        for a in v:
            nums(a, 2, "vertex")
    elif kind == "circle":
        x, y, r = nums(v, 3, kind)
        require(r > 0, f"Invalid radius {p}")
    elif kind == "slot":
        x, y, X, Y, w = nums(v, 5, kind)
        require(w > 0 and hypot(X - x, Y - y) > 0.001, f"Invalid slot {p}")
    else:
        raise ValueError(f"Unknown profile {kind!r}")


class Plan:
    def __init__(self, s):
        self.input_spec = s
        self.s = s.copy()
        if s.get("kind") in ("case", "cnc", "acrylic"):
            self.s.pop("fit_evidence", None)
            self.s.pop("mount_evidence", None)
            self.s.pop("hardware_catalog", None)
            self.s.pop("mount_access", None)
        self.parts = []
        self.rays = []
        self.info = {}
        self.gaps = []

    def part(self, name, lo, hi):
        nums(lo, 3)
        nums(hi, 3)
        require(all(i < j for i, j in zip(lo, hi)), f"{name}: invalid bounds")
        require(
            isinstance(name, str)
            and re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,31}", name)
            and name.upper()
            not in (
                "DESIGN",
                "CON",
                "PRN",
                "AUX",
                "NUL",
                *[f"{n}{i}" for n in ("COM", "LPT") for i in range(1, 10)],
            )
            and name.lower() not in [p["name"].lower() for p in self.parts],
            "Use unique simple ASCII part names",
        )
        self.parts.append(dict(name=name, bounds=[lo, hi], steps=[]))

    def add(self, op, axis, z, Z, profiles, *, rim=0, param=None):
        nums([z, Z], 2)
        steps = self.parts[-1]["steps"]
        require(
            (op in ("join", "cut") if steps else op == "new") and axis in ("X", "Y", "Z") and Z > z,
            "Start each part with new; then join/cut; use X/Y/Z and increasing limits",
        )
        require(
            0 < len(profiles) <= 128 and len(steps) < 128,
            "Use 1–128 profiles per step and <=128 steps",
        )
        for p in profiles:
            profile(p)
        steps.append(dict(op=op, axis=axis, lo=z, hi=Z, profiles=profiles, rim=rim, param=param))

    def ray(self, name, a, b, mode, tag):
        nums(a, 3)
        nums(b, 3)
        require(
            name in [p["name"] for p in self.parts] and mode in ("clear", "hit") and dist(a, b) > 0.001,
            "Bad probe",
        )
        self.rays.append([name, a, b, mode, tag])

    def slot_probes(self, axis, z, Z, p, tag):
        _, x, y, X, Y, w = p
        L = hypot(X - x, Y - y)
        nx, ny = (y - Y) / L, (X - x) / L
        for t in (0, 0.25, 0.5, 0.75, 1):
            for f in (-0.38, 0, 0.38):
                a = x + t * (X - x) + nx * f * w
                b = y + t * (Y - y) + ny * f * w
                self.ray(self.parts[-1]["name"], xyz(axis, a, b, z), xyz(axis, a, b, Z), "clear", tag)
        for f in (-0.5, 0.5):
            r = f * (w + self.s["min_web"])
            a = (x + X) / 2 + nx * r
            b = (y + Y) / 2 + ny * r
            self.ray(
                self.parts[-1]["name"], xyz(axis, a, b, z), xyz(axis, a, b, Z), "hit", tag + " web"
            )

    def web(self, value, where):
        self.gaps.append(value)
        require(
            value >= self.s["min_web"] - 1e-6,
            f'{where}: web {value:.3f} mm < min_web {self.s["min_web"]}; move or shrink features',
        )

    def plate(self):
        s = self.s
        fields(s, "kind label finish size corner min_web holes slots")
        w, d, h = pos(s["size"], 3)
        r, m = pos([s["corner"], s["min_web"]], 2)
        self.part("Plate", [0, 0, 0], [w, d, h])
        self.add(
            "new",
            "Z",
            0,
            h,
            [["rect", 0, 0, w, d, r]],
            rim=min(0.6, h * 0.15, r * 0.4),
            param="PlateT",
        )
        cuts = []
        axes = []
        for j, hole in enumerate(s["holes"]):
            x, y, diam = nums(hole, 3, "hole")
            profile(["circle", x, y, diam / 2])
            cuts.append(["circle", x, y, diam / 2])
            axes.append(([x, y], [x, y], diam / 2))
            for dx, dy in [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)]:
                for reach, mode in (
                    [(0, "clear")]
                    if dx == dy == 0
                    else [(0.44 * diam, "clear"), (diam / 2 + 0.5 * m, "hit")]
                ):
                    a = [x + dx * reach, y + dy * reach]
                    self.ray("Plate", a + [-1], a + [h + 1], mode, f"hole {j+1}")
        for j, slot in enumerate(s["slots"]):
            p = ["slot", *slot]
            profile(p)
            cuts.append(p)
            axes.append((slot[:2], slot[2:4], slot[-1] / 2))
            self.slot_probes("Z", -1, h + 1, p, f"slot {j+1}")
        for j, (a, b, R) in enumerate(axes):
            self.web(min(inward(*a, w, d, r), inward(*b, w, d, r)) - R, f"cut {j+1} to perimeter")
            for k, (c, e, q) in enumerate(axes[:j]):
                self.web(gap_between(a, b, c, e) - R - q, f"cuts {j+1}/{k+1}")
        if cuts:
            self.add("cut", "Z", -1, h + 1, cuts, param="PlateT")
        self.info.update(holes=len(s["holes"]), slots=len(s["slots"]))

    def case(self):
        s = self.s
        cnc = s["kind"] == "cnc"
        fields(
            s,
            "kind label finish board above below wall gap seam corner mounts boss_od pass_d pilot_d pilot_depth min_web port_clearance ports vents demo_pcb"
            + (" cutter_d counterbore washer" if cnc else ""),
        )
        w, d, t = pos(s["board"], 3, "board")
        A, B, T, g, seam, R, od, D, P, L, m, c = pos(
            [
                s[k]
                for k in "above below wall gap seam corner boss_od pass_d pilot_d pilot_depth min_web port_clearance".split()
            ],
            12,
        )
        require(type(s["demo_pcb"]) is bool, "demo_pcb must be true or false")
        if P >= D:
            require(
                not cnc
                and (s0 := self.input_spec.get("hardware_catalog"))
                and s0["case"]["insert"]
                and abs(s0["case"]["insert"]["hole"] - P) < 1e-6,
                "Oversized pilot needs a matching heat-set insert",
            )
        require(
            0 < seam < min(t, B) and T < R and max(P, D) < od and L < A and min(T, B, A) > 0.5,
            "Check seam, corner > wall, max(pilot_d,pass_d) < boss_od, pilot_depth < above and wall/clearances > 0.5",
        )
        require((od - max(P, D)) / 2 >= m - 1e-6, "boss ring thinner than min_web")
        e = T + g
        seat = T + B
        top = seat + t
        H = top + A + T
        split = seat + seam / 2
        base = seat - seam / 2
        washer = 0
        tip = 0
        if cnc:
            cb, depth = pos(s["counterbore"], 2, "counterbore")
            washer, tool = pos([s["washer"], s["cutter_d"]], 2)
            tip = tool / 2
            require(
                s["vents"]["top_pairs"] == s["vents"]["bottom"] == 0,
                "CNC closed faces: set top_pairs and bottom to 0",
            )
            require(
                D < cb
                and depth < seat - m
                and T - depth >= m * 0.5
                and washer < L
                and L + washer < A
                and R - T >= tip
                and (s["vents"]["rear"] == 0 or s["vents"]["width"] >= tool),
                "Review counterbore, washer, pilot depth, cutter and roof thickness",
            )
            base = seat - washer - seam / 2
            split = base + seam
            require(base > T and split < seat, "Washer stack incompatible with split")
            self.info.update(
                cutter_d_mm=tool,
                counterbore_mm=[cb, depth],
                post_span=t + 2 * washer,
                washer_each=washer,
                roof_mm=T,
                top_bottom_vents=0,
            )
        W = w + 2 * e
        F = d + 2 * e
        posts = s["mounts"]
        require(1 <= len(posts) <= 32, "Provide actual mount centres")
        require(
            inward(g, g, w + 2 * g, d + 2 * g, R - T) > 0,
            "Rounded cavity crosses PCB corners; reduce corner or increase gap",
        )
        for i, xy in enumerate(posts):
            x, y = nums(xy, 2, "mount")
            require(
                min(x, y, w - x, d - y) > D / 2
                and inward(x + g, y + g, w + 2 * g, d + 2 * g, R - T) > od / 2 + 0.1,
                f"mount {i+1}: boss hits wall or board edge",
            )
            if cnc:
                require(
                    inward(x + g, y + g, w + 2 * g, d + 2 * g, R - T) - od / 2 >= tool,
                    "Cutter blocked between boss and sidewall",
                )
                require(inward(x + e, y + e, W, F, R) - cb / 2 >= m, "Counterbore too close to rim")
            for ab in posts[:i]:
                self.web(dist(xy, ab) - (max(od, cb) if cnc else od), "adjacent bosses")
        v = s["vents"]
        fields(v, "top_pairs bottom rear width")
        q = v["width"]
        pos([q], 1)
        for k in ("top_pairs", "bottom", "rear"):
            require(type(v[k]) is int and 0 <= v[k] <= 48, f"vents.{k} must be integer 0..48")
        count = 2 * v["top_pairs"] + v["bottom"] + v["rear"]
        self.info.update(
            assembly_mm=[W, F, H],
            seat_z=seat,
            pcb_top_z=top,
            split_z=split,
            ports=len(s["ports"]),
            vents=count,
            mounts=len(posts),
        )

        def shells(lid):
            a, b = (split, H) if lid else (0, base)
            name = "Lid" if lid else "Base"
            self.part(name, [-e, -e, a], [w + e, d + e, b if lid else seat - washer])
            rim = min(T * 0.46, 1.25) * (1 if lid else -1)
            self.add("new", "Z", a, b, [["rect", -e, -e, w + e, d + e, R]], rim=rim)
            low, high = (a - 1, H - T) if lid else (T, b + 1)
            self.add("cut", "Z", low, high, [["rect", -g, -g, w + g, d + g, R - T]])
            low, high = (top + washer, H - T + 0.2) if lid else (T - 0.2, seat - washer)
            self.add("join", "Z", low, high, [["circle", x, y, od / 2] for x, y in posts])
            low, high = (top + washer - 0.3, top + washer + L) if lid else (-1, seat - washer + 0.3)
            self.add(
                "cut",
                "Z",
                low,
                high,
                [["circle", x, y, (P if lid else D) / 2] for x, y in posts],
                param=("PilotDia" if lid else "PassDia"),
            )
            if cnc and not lid:
                self.add("cut", "Z", -0.5, depth, [["circle", x, y, cb / 2] for x, y in posts])
            for j, (x, y) in enumerate(posts):
                if cnc and not lid:
                    self.ray(
                        name,
                        [x + (cb + D) / 4, y, -0.1],
                        [x + (cb + D) / 4, y, depth - 0.05],
                        "clear",
                        f"counterbore {j+1}",
                    )
                    self.ray(
                        name,
                        [x + (cb + D) / 4, y, depth - 0.05],
                        [x + (cb + D) / 4, y, depth + 0.05],
                        "hit",
                        f"counterbore floor {j+1}",
                    )
                rad = (P if lid else D) / 2
                for offset in [0, rad * 0.86, -rad * 0.86, (rad + od / 2) / 2]:
                    self.ray(
                        name,
                        [x + offset, y, low],
                        [x + offset, y, high - (0.05 if lid else 0)],
                        "hit" if offset > rad else "clear",
                        f"{name} bore {j+1}",
                    )
                if lid:
                    self.ray(name, [x, y, high - 0.1], [x, y, high + 0.1], "hit", f"blind end {j+1}")
                level = top + washer if lid else seat - washer
                zs = [level - 0.1, level + 0.1]
                self.ray(
                    name,
                    [x, y + od * 0.43, zs[0]],
                    [x, y + od * 0.43, zs[1]],
                    "hit",
                    f"{name} seat {j+1}",
                )
            n = v["top_pairs" if lid else "bottom"]
            slots = []
            if n:
                pitch = w * 0.74 / max(n - 1, 1)
                angle = 0.215 if lid else 0
                for j in range(n):
                    u = (j - (n - 1) / 2) * pitch + w / 2
                    mid = d * (0.52 + 0.095 * sin(j * pi * 2 / n - 0.95))
                    sep = (q + m + 1) * 0.52
                    for y, Y in (
                        [(0.24 * d, mid - sep), (mid + sep, 0.84 * d)]
                        if lid
                        else [(0.29 * d, 0.71 * d)]
                    ):
                        require(Y - y > q, "Panel too small for this grille")
                        a = [u + (y - d * 0.5) * angle, y]
                        b2 = [u + (Y - d * 0.5) * angle, Y]
                        self.web(
                            min(inward(*a, w, d, R - T), inward(*b2, w, d, R - T)) - q / 2,
                            "grille margin",
                        )
                        for pt in posts:
                            self.web(point_segment(pt, a, b2) - (od + q) / 2, "vent to boss")
                        for prev in slots:
                            self.web(gap_between(a, b2, prev[1:3], prev[3:5]) - q, "vent pitch")
                        slots.append(["slot", *a, *b2, q])
                z, Z = (H - T - 0.4, H + 0.4) if lid else (-0.4, T + 0.4)
                self.add("cut", "Z", z, Z, slots)
                for j, p in enumerate(slots):
                    self.slot_probes("Z", z, Z, p, f"{name} vent {j+1}")

        shells(False)
        shells(True)
        faces = {
            "front": ("Y", -e - 0.5, -g + 0.5, w),
            "back": ("Y", d + g - 0.5, d + e + 0.5, w),
            "left": ("X", -e - 0.5, -g + 0.5, d),
            "right": ("X", w + g - 0.5, w + e + 0.5, d),
        }
        spans = {f: [] for f in faces}
        groups = {f: [] for f in faces}
        for j, row in enumerate(s["ports"]):
            f, u, b, h, label, kind = row
            pos([u, b, h], 3, "port")
            require(
                f in faces
                and kind in ("usb-c", "usb-a", "lan", "dc", "plain")
                and isinstance(label, str)
                and len(label) <= 16,
                f"Bad port {j+1}",
            )
            axis, z, Z, size = faces[f]
            x = u - b / 2 - c
            X = u + b / 2 + c
            y = top + h + c
            self.web(min(x + e - R, size + e - R - X, H - T - y), f"port {j+1} to corner/roof")
            if s["demo_pcb"]:
                for px, py in posts:
                    along, inside = {
                        "front": (px, py),
                        "back": (px, d - py),
                        "left": (py, px),
                        "right": (py, w - px),
                    }[f]
                    require(
                        hypot(max(0, abs(u - along) - b / 2), max(0, inside - min(12, b * 0.77)))
                        > od / 2 + 0.01,
                        f"{f} port {j+1}: demo connector envelope hits mount at {(px,py)}; verify connector and board datum first",
                    )
            for lo, hi in spans[f]:
                self.web(max(x - hi, lo - X), f"{f} port {j+1} to neighbour")
            spans[f].append((x, X))
            groups[f].append(["rect", x, split - max(1, tip + 0.1), X, y, max(tip, min(c, 0.9))])
            for a in (x + c, u, X - c):
                for b2 in (top, top + h * 0.5, top + h):
                    self.ray(
                        "Lid", xyz(axis, a, b2, z), xyz(axis, a, b2, Z), "clear", f"{f} port {j+1}"
                    )
            self.ray(
                "Lid",
                xyz(axis, u, y + m / 2, z),
                xyz(axis, u, y + m / 2, Z),
                "hit",
                f"{f} port {j+1} lintel",
            )
        for f, ps in groups.items():
            if ps:
                self.add("cut", *faces[f][:3], ps)
        if cnc:
            for x in (0.2 * w, 0.5 * w, 0.8 * w):
                for y in (0.2 * d, 0.5 * d, 0.8 * d):
                    self.ray("Lid", [x, y, H + 0.1], [x, y, H - 0.1], "hit", "continuous roof sample")
                    self.ray("Base", [x, y, -0.1], [x, y, 0.1], "hit", "floor sample")
        n = v["rear"]
        if n:
            axis, z, Z, _ = faces["back"]
            step = 0.72 * w / max(1, n - 1)
            rear = []
            for j in range(n):
                x = w * 0.5 + (j - (n - 1) / 2) * step
                lo = top + A * 0.21
                hi = top + A * 0.75
                self.web(min(lo - split, H - T - hi, x + e - R, w - x + e - R) - q / 2, "rear margin")
                if j:
                    self.web(step - q, "rear pitch")
                for a, b in spans["back"]:
                    self.web(max(a - x, x - b) - q / 2, "rear grille vs port")
                p = ["slot", x, lo, x, hi, q]
                rear.append(p)
                self.slot_probes(axis, z, Z, p, f"rear vent {j+1}")
            self.add("cut", axis, z, Z, rear)

    def custom(self):
        s = self.s
        fields(s, "kind label finish parts probes")
        require(1 <= len(s["parts"]) <= 32, "Expected 1..32 parts")
        for part in s["parts"]:
            fields(part, "name bounds steps")
            self.part(part["name"], *part["bounds"])
            require(part["steps"], "Missing solid")
            for step in part["steps"]:
                self.add(*step)
        for j, ray in enumerate(s["probes"]):
            self.ray(*ray, f"probe {j+1}")

    def compile(self):
        s = self.s
        require(s["finish"] in ("chalk", "alloy", "ink"), "finish: chalk/alloy/ink")
        require(isinstance(s["label"], str) and len(s["label"]) <= 24, "label: <=24 characters")
        from panels import acrylic

        route = {
            "case": self.case,
            "cnc": self.case,
            "acrylic": lambda: acrylic(self),
            "plate": self.plate,
            "custom": self.custom,
        }.get(s["kind"])
        require(route, "kind: case/cnc/acrylic/plate/custom")
        route()
        if s['kind'] in ('case', 'cnc', 'acrylic'):
            from fit import screen
            self.info['fit'] = screen(self.input_spec, self.info)
        if self.gaps:
            self.info["min_checked_web_mm"] = round(min(self.gaps), 4)
        self.info.update(parts={p["name"]: p["bounds"] for p in self.parts}, probes=len(self.rays))

        def tidy(value):
            if isinstance(value, dict):
                return {k: tidy(v) for k, v in value.items()}
            if isinstance(value, list):
                return [tidy(v) for v in value]
            return round(value, 6) if isinstance(value, float) else value

        return dict(spec=self.input_spec, parts=self.parts, rays=self.rays, info=tidy(self.info))
