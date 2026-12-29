"""Small evidence grammar. No upload, OCR, inference from pixels, or 3-D dependencies."""
import math
import re
from recipe import fields, require

SCHEMA = "product-modeling.pdf-evidence.v2"
DATUM = "PCB front-left, X right, Y back, Z up"
FACES = ("front", "back", "left", "right")


def template(src):
    return dict(
        schema=SCHEMA,
        source=src,
        units="mm",
        datum=DATUM,
        anchors=[],
        top_view={"page": None, "box_pct": None},
        refs={},
        board={"x": None, "y": None, "t": None, "r": None},
        mounts=[],
        ports=[],
        inventory_reviewed=False,
        deferred=[],
        envelope={"above": None, "below": None},
        margin=None,
        conflicts=[],
        notes=[],
    )


def text(x):
    return isinstance(x, str) and bool(x.strip())


def number(x):
    return type(x) in (float, int) and math.isfinite(x) and abs(x) <= 10000


def port_center(board, face, origin, offset, width, tag):
    require(face in FACES, tag + ": face")
    horizontal = face in ("front", "back")
    ends = ("left", "right") if horizontal else ("front", "back")
    require(origin in ends, tag + ": from " + " or ".join(ends))
    length = board[0 if horizontal else 1]
    if offset is None or length is None:
        return None
    require(number(offset), tag + ": invalid offset")
    u = round(length - offset, 6) if origin == ends[1] else offset
    require(min(u, length - u) > (width or 0) / 2, tag + ": port outside PCB span")
    return u


def evaluate(d, mode):
    strict = mode == "manufacturing"
    require(mode in ("concept", "manufacturing"), "mode")
    fields(d, " ".join(template({})))
    require(
        d["schema"] == SCHEMA and d["units"] == "mm" and d["datum"] == DATUM,
        "schema / units / datum",
    )
    src = d["source"]
    fields(src, "file sha256 page_count")
    require(
        text(src["file"])
        and re.fullmatch("[0-9a-f]{64}", src["sha256"])
        and type(src["page_count"]) is int
        and src["page_count"] > 0,
        "请从本次 inspect 模板复制 source。",
    )
    for k in ("anchors", "mounts", "ports", "conflicts", "deferred", "notes"):
        require(isinstance(d[k], list), k + " must be a list")
    for k in ("anchors", "conflicts", "deferred", "notes"):
        require(all(text(t) for t in d[k]), k + " must contain non-empty strings")
    require(isinstance(d["refs"], dict), "refs must be a dictionary")
    for name, ref in d["refs"].items():
        require(
            text(name)
            and isinstance(ref, list)
            and len(ref) == 3
            and type(ref[0]) is int
            and 1 <= ref[0] <= src["page_count"]
            and text(ref[1])
            and text(ref[2]),
            f"refs.{name}: [实际页码, 局部, 可核对的标注/事实]",
        )
    fields(d["top_view"], "page box_pct")
    fields(d["board"], "x y t r")
    fields(d["envelope"], "above below")
    blocked = {}
    review = {}

    def group(target, key, name):
        target.setdefault(key, []).append(name)

    def block(reason, name):
        group(blocked, reason, name)

    def value(a, name, *, zero=False, signed=False, optional=False):
        if a is None:
            group(review, "unknown", name)
            if not optional:
                block("missing", name)
            return None
        require(isinstance(a, list) and len(a) == 3, name + ": null 或 [数值,状态,出处]")
        n, status, ref = a
        require(number(n) and (signed or n > 0 or (zero and n == 0)), name + ": invalid mm")
        require(
            status in ("verified", "inferred", "assumed", "measured") and text(ref),
            name + ": status or reference",
        )
        if status in ("verified", "inferred"):
            require(ref in d["refs"], name + ": missing PDF reference " + ref)
        if status != "verified":
            group(review, status, name)
        if strict and not optional and status not in ("verified", "measured"):
            block("unverified", name)
        return n

    if len(set(d["anchors"])) < 2:
        block("orientation", "anchors")
    if d["conflicts"]:
        block("conflicts", "请先处理冲突，不取平均")
    if d["inventory_reviewed"] is not True:
        block("inventory", "核对正反面全部接口、按钮和安装孔")
    if not d["ports"] and not d["notes"]:
        block("inventory", "ports 为空：请说明为什么不需要侧窗")
    if d["deferred"] and strict:
        block("deferred", "仍有未解决项，见 deferred")
    w, h, t = [value(d["board"][k], "board." + k) for k in ("x", "y", "t")]
    r = value(d["board"]["r"], "board.r", zero=True, optional=True)
    if w and h and r:
        require(r * 2 < min(w, h), "board.r: check radius vs diameter")
    above, below = [value(d["envelope"][k], "envelope." + k, zero=True) for k in ("above", "below")]
    m = d["margin"]
    if m is None:
        block("design", "margin")
    else:
        require(number(m) and m > 0, "margin must be positive mm")
    if not d["mounts"]:
        block("missing", "mounts")
    require(len(d["mounts"]) <= 32, "mount count")
    holes = []
    for i, row in enumerate(d["mounts"], 1):
        tag = f"M{i}."
        fields(row, "x y dia")
        x, y = [value(row[k], tag + k) for k in ("x", "y")]
        dia = value(row["dia"], tag + "dia", optional=not strict)
        if x and y and w and h:
            require(min(x, w - x, y, h - y) > (dia or 0) / 2, tag + "hole outside PCB")
            require([x, y] not in holes, tag + "duplicate hole")
        holes.append([x, y])
    ports = []
    for i, p in enumerate(d["ports"], 1):
        tag = f"P{i}."
        fields(p, "label kind face ref from u w h z out")
        f = p["face"]
        require(
            f in FACES
            and p["ref"] in d["refs"]
            and text(p["label"])
            and len(p["label"]) <= 16
            and p["kind"] in ("plain", "usb-a", "usb-c", "dc", "lan"),
            tag + "face / ref / label / kind",
        )
        u, b, a = [value(p[k], tag + k) for k in ("u", "w", "h")]
        z = value(p["z"], tag + "z", signed=True)
        value(p["out"], tag + "out", signed=True, optional=not strict)
        u = port_center([w, h], f, p["from"], u, b, tag)
        if z is not None and z != 0:
            block("custom_required", tag + "z: 非板顶起算，转 custom，不能强制归零")
        if a and above is not None and a > above:
            block("envelope", tag + "h > envelope.above")
        ports.append([f, u, b, a, p["label"], p["kind"]])
    device = dict(
        board=[w, h, t],
        mounts=holes,
        ports=ports,
        demo_pcb=False,
        datum=DATUM,
        source=("CONCEPT / UNVERIFIED" if not strict else "DIMENSION REVIEW ONLY")
        + " | PDF "
        + src["file"]
        + " | "
        + src["sha256"],
        max_above=above,
        max_below=below,
        margin=m,
    )
    report = dict(
        mode=mode,
        blocked=blocked,
        review=review,
        deferred=d["deferred"],
        matched_pdf=False,
        manufacturing_ready=False,
        scope="仅校验输入证据和模板边界，不验证原图真伪、器件干涉、五金、插拔或工艺。",
    )
    return report, device
