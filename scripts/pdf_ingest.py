"""Offline PDF page preparation and review; never interpret a photo as CAD."""
import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
from pdf_ledger import template, evaluate


def modules():
    try:
        import pymupdf as pdf
    except ImportError:
        try:
            import fitz as pdf
        except ImportError:
            raise ValueError("PDF 读图需要 PyMuPDF；也可以让宿主先在本地渲染页面。")
    return pdf


def pillow():
    try:
        from PIL import Image, ImageDraw, ImageFont

        return Image, ImageDraw, ImageFont
    except ImportError:
        raise ValueError("叠图需要 Pillow；缺少时直接看原页，标明未叠图。")


def write(path, data):
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def source(path, doc):
    if not doc.is_pdf or doc.needs_pass or not len(doc):
        raise ValueError("需要已解锁、含页面的 PDF。")
    return dict(file=path.name, sha256=digest(path), page_count=len(doc))


def rectangle(box):
    x, y, X, Y = box
    if not (0 <= x < X <= 100 and 0 <= y < Y <= 100):
        raise ValueError("页面百分比坐标须满足 0 <= left < right <= 100；top < bottom 同理。")
    return x, y, X, Y


def render(page, dpi, box=(0, 0, 100, 100)):
    pdf = modules()
    x, y, X, Y = rectangle(box)
    w, h = page.rect.width / 100, page.rect.height / 100
    area = pdf.Rect(x * w, y * h, X * w, Y * h)
    if not 1 <= dpi <= 600 or area.is_empty:
        raise ValueError("无效的页面或分辨率。")
    z = min(
        dpi / 72,
        4500 / max(area.width, area.height),
        math.sqrt(14000000 / (area.width * area.height)),
    )
    return page.get_pixmap(matrix=pdf.Matrix(z, z), clip=area, colorspace=pdf.csRGB, alpha=False)


def sheets(paths, out):
    try:
        Image, Draw, _ = pillow()
    except ValueError:
        return []
    names = []
    for start in range(0, len(paths), 12):
        batch = paths[start : start + 12]
        sheet = Image.new("RGB", (1050, 512 * math.ceil(len(batch) / 3)), "#e1e7eb")
        for j, path in enumerate(batch):
            x, y = (j % 3) * 350, (j // 3) * 512
            with Image.open(path) as im:
                im.thumbnail((340, 475))
                sheet.paste(im, (x + (350 - im.width) // 2, y + 27))
            Draw.Draw(sheet).text((x + 12, y + 6), f"PDF / {start+j+1:03}", fill="#11364a")
        name = "contact-sheet.png" if not start else f"contact-{start+1:03}.png"
        sheet.save(out / name)
        names.append(name)
    return names


def inspect(path, out, dpi=144):
    if not 60 <= dpi <= 300:
        raise ValueError("整页使用 60–300 dpi，放大局部用 crop。")
    pdf = modules()
    with pdf.open(str(path)) as doc:
        src = source(path, doc)
        out.mkdir(parents=True, exist_ok=False)
        (out / "pages").mkdir()
        (out / "text").mkdir()
        rows = []
        for n, page in enumerate(doc, 1):
            text = page.get_text("text")
            slim = re.sub(r"\s+", "", text.lower())
            dims = re.findall(r"\d+(?:\.\d+)?\s*(?:mm|毫米)", text, re.I)
            keywords = [
                k
                for k in (
                    "尺寸",
                    "dimension",
                    "机械",
                    "mechanical",
                    "外形",
                    "outline",
                    "安装孔",
                    "mounting",
                    "接口描述",
                    "interfacedescription",
                    "板厚",
                    "thickness",
                    "height",
                    "keepout",
                )
                if k in slim
            ]
            sparse = len(slim) < 55
            toc = "目录" in slim or "tableofcontents" in slim
            # Never eliminate sparse pages: embedded dimensions and scans have no text layer.
            score = (
                (4 if dims else 0)
                + (4 if keywords else 0)
                + (1 if sparse else 0)
                - (9 if toc else 0)
            )
            stem = f"page-{n:03d}"
            img = f"pages/{stem}.png"
            pix = render(page, dpi)
            pix.save(str(out / img))
            (out / f"text/{stem}.txt").write_text(text, encoding="utf8")
            # Percent boxes refer to the rotated page shown to the model, not PDF user space.
            boxes = []
            for block in page.get_text("blocks"):
                if block[6] != 0:
                    continue
                rect = pdf.Rect(block[:4]) * page.rotation_matrix
                xy = [
                    round(100 * v / d, 2)
                    for v, d in zip(rect, (page.rect.width, page.rect.height) * 2)
                ]
                boxes.append([xy, block[4].strip()])
            write(out / f"text/{stem}.json", boxes)
            rows.append(
                dict(
                    page=n,
                    render=img,
                    px=[pix.width, pix.height],
                    text_chars=len(text),
                    image_count=len(page.get_images()),
                    keyword_hits=keywords,
                    dimension_tokens=dims,
                    sparse_text=sparse,
                    priority=score,
                )
            )
        previews = sheets([out / p["render"] for p in rows], out)
        candidates = [
            p["page"] for p in sorted(rows, key=lambda a: -a["priority"]) if p["priority"] > 0
        ]
        index = dict(source=src, contact_sheets=previews, candidate_pages=candidates, pages=rows)
        write(out / "manifest.json", index)
        write(out / "evidence.template.json", template(src))
        return dict(
            pages=len(doc),
            candidate_pages=candidates,
            contact_sheets=previews,
            next="检查所有缩略页，逐页打开尺寸与接口图；候选页非穷尽。" if previews else "缺少 Pillow，逐张打开 pages 中的 PNG。",
        )


def page_at(doc, n):
    if type(n) is not int or not 1 <= n <= len(doc):
        raise ValueError("PDF page 从 1 开始，不能超过总页数。")
    return doc[n - 1]


def overlay(page, box, positions):
    Image, Draw, Font = pillow()
    pix = render(page, 230)
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    x, y, X, Y = rectangle(box)
    l, t, r, b = [v * span / 100 for v, span in zip((x, y, X, Y), im.size * 2)]
    w, d = positions["board"][:2]
    if not (w and d) or abs((r - l) / (b - t) * d / w - 1) > 0.035:
        raise ValueError("需要正俯视板框与两条标注边长；宽深比偏差超过 3.5% 时先检查框选/方向/变形。")
    draw = Draw.Draw(im)

    def xy(a, c):
        return round(l + (r - l) * a / w), round(b - (b - t) * c / d)

    blue, orange, ink = "#007a95", "#da4b19", "#103447"
    draw.rectangle((l, t, r, b), outline=blue, width=3)
    try:
        font = Font.truetype("DejaVuSans.ttf", 19)
    except OSError:
        try:
            font = Font.load_default(size=19)
        except TypeError:
            font = Font.load_default()

    def tag(a, c, key, color, dx, dy):
        u, v = xy(a, c)
        draw.ellipse((u - 10, v - 10, u + 10, v + 10), outline=color, width=4)
        draw.line((u - 14, v, u + 14, v), fill=color, width=2)
        draw.line((u, v - 14, u, v + 14), fill=color, width=2)
        u += dx
        v += dy
        text = draw.textbbox((u, v), key, font=font, anchor="mm")
        draw.rounded_rectangle(
            (text[0] - 5, text[1] - 3, text[2] + 5, text[3] + 3), radius=4, fill=color
        )
        draw.text((u, v), key, fill="white", font=font, anchor="mm")

    for i, p in enumerate(positions["mounts"], 1):
        if None not in p:
            tag(*p, f"M{i}", orange, 0, 30 if p[1] > d / 2 else -30)
    for i, (f, u, width, _, label, kind) in enumerate(positions["ports"], 1):
        if u is not None:
            a, c, dx, dy = {
                "front": (u, 0, 0, -33),
                "back": (u, d, 0, 33),
                "left": (0, u, 36, 0),
                "right": (w, u, -36, 0),
            }[f]
            if width:
                half = width / 2
                da, dc = (half, 0) if f in ("front", "back") else (0, half)
                draw.line([xy(a - da, c - dc), xy(a + da, c + dc)], fill=blue, width=8)
            caption = f"P{i} {label}" if label.isascii() else f"P{i}"
            tag(a, c, caption, blue, dx, dy)
    pad = max(48, round(0.06 * (r - l)))
    crop = im.crop(
        (
            max(0, int(l - pad)),
            max(0, int(t - pad)),
            min(im.width, int(r + pad)),
            min(im.height, int(b + pad)),
        )
    )
    review = Image.new("RGB", (max(780, crop.width), crop.height + 58), ink)
    review.paste(crop, ((review.width - crop.width) // 2, 0))
    footer = Draw.Draw(review)
    footer.text(
        (20, crop.height + 18),
        "XY REVIEW ONLY     /     PCB  (0,0)  LOWER LEFT     /     +X RIGHT    +Y UP",
        font=font,
        fill="white",
    )
    return review


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="action", required=True)
    for op in ("inspect", "crop", "overlay", "validate", "to-device"):
        p = sub.add_parser(op)
        p.add_argument(
            "input", type=Path, help="PDF" if op in ("inspect", "crop") else "evidence.json"
        )
        if op != "validate":
            p.add_argument("--out", type=Path, required=True)
        if op in ("inspect", "crop"):
            p.add_argument("--dpi", type=int, default=144 if op == "inspect" else 320)
        if op == "crop":
            p.add_argument("--page", type=int, required=True)
            p.add_argument(
                "--box", type=float, nargs=4, required=True, help="left top right bottom (%)"
            )
        if op in ("overlay", "to-device", "validate"):
            p.add_argument("--pdf", type=Path, required=op != "validate")
        if op in ("validate", "to-device"):
            p.add_argument("--mode", choices=("concept", "manufacturing"), default="manufacturing")
    a = ap.parse_args()
    if a.action == "inspect":
        result = inspect(a.input, a.out, a.dpi)
    elif a.action == "crop":
        with modules().open(str(a.input)) as doc:
            pix = render(page_at(doc, a.page), a.dpi, a.box)
            with a.out.open("xb") as f:
                f.write(pix.tobytes("png"))
            result = dict(page=a.page, box_pct=a.box, px=[pix.width, pix.height])
    else:
        ledger = json.loads(a.input.read_text(encoding="utf-8-sig"))
        mode = getattr(a, "mode", "concept")
        result, device = evaluate(ledger, mode)
        if a.pdf:
            with modules().open(str(a.pdf)) as doc:
                src = source(a.pdf, doc)
                if any(src[k] != ledger["source"][k] for k in ("sha256", "page_count")):
                    raise ValueError("PDF 指纹或页数不一致，请重新核对证据。")
                result["matched_pdf"] = True
                if a.action == "overlay":
                    view = ledger["top_view"]
                    preview = overlay(page_at(doc, view["page"]), view["box_pct"], device)
                    with a.out.open("xb") as f:
                        preview.save(f, "PNG")
                    result = dict(
                        scope="XY only / 非尺寸验收",
                        mounts=device["mounts"],
                        ports=[p[:2] for p in device["ports"]],
                        legend={f"P{i}": p[4] for i, p in enumerate(device["ports"], 1)},
                    )
        if a.action == "to-device" and not result["blocked"]:
            provenance = a.out.with_suffix(".provenance.json")
            if a.out.suffix != ".json" or provenance.exists() or a.out.exists():
                raise ValueError("请用新的 .json 文件名；勿覆盖历史输出。")
            write(provenance, dict(review=result, ledger=ledger))
            write(a.out, device)
    if hasattr(a, "out") and not result.get("blocked"):
        result["output"] = str(a.out)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    if result.get("blocked"):
        sys.exit(2)


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        RuntimeError,
        OSError,
        AttributeError,
        OverflowError,
    ) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        sys.exit(1)
