"""Optional visual proof sheet. Individual views work without Pillow."""
import json


def assemble(root):
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return False
    data = json.loads((root / "views.json").read_text(encoding="utf8"))
    thumbs = []

    def font(n):
        for f in (
            "DejaVuSans-Bold.ttf",
            "arialbd.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        ):
            try:
                return ImageFont.truetype(f, n)
            except OSError:
                pass
        return ImageFont.load_default()

    for name, sz in data.items():
        im = Image.open(root / (name + ".png"))
        im.load()
        if im.size != tuple(sz) or not im.getbbox():
            raise ValueError("Blank or wrong size: " + name)
        if name not in ("hero", "reverse", "exploded"):
            thumbs.append((name, im))
    W = thumbs[0][1].width
    H = sum(im.height + 50 for name, im in thumbs[::2]) + 92
    dst = Image.new("RGB", (W * 2 + 48, H), "#EDF1F2")
    dr = ImageDraw.Draw(dst)
    dr.text((26, 22), "FORM    /    ASSEMBLY REVIEW", font=font(int(W * 0.044)), fill="#142C3B")
    dr.text((W * 2 - 170, 30), "NOT TO SCALE", font=font(16), fill="#516375")
    y = 78
    for i, (name, im) in enumerate(thumbs):
        x = 16 + i % 2 * (W + 16)
        dr.line((x, y, x + W, y), fill="#ABC1C5", width=1)
        dr.text((x + 10, y + 10), f"{i+1:02}", font=font(18), fill="#E05224")
        dr.text(
            (x + 52, y + 10),
            {"inside": "LID / INSIDE", "tray": "BASE / INSIDE"}.get(name, name.upper()),
            font=font(18),
            fill="#193248",
        )
        dst.paste(im, (x, y + 41), im.getchannel("A"))
        if i % 2:
            y += im.height + 50
    dst.save(root / "review.png")
    return True
