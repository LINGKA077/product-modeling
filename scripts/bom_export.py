"""Local review packet; no purchasing links, macros or live lookups."""
import csv
from html import escape
from hardware_select import catalog

COLUMNS = [
    ("id", "编号"),
    ("name", "零件"),
    ("spec", "候选规格 · mm"),
    ("qty", "每套"),
    ("spare", "建议备件"),
    ("state", "审核状态"),
    ("location", "位置"),
    ("keyword", "采购检索词（非下单）"),
    ("sku", "人审料号"),
    ("source", "复核出处"),
    ("reviewer", "复核人"),
]
TITLES = {"case": "3D 打印", "cnc": "CNC ", "acrylic": "亚克力"}
LEVEL = {"block": "冲突", "pending": "待核", "check": "复查"}


def safe(x):
    if not isinstance(x, str):
        return x
    x = " ".join(x.split())
    return "'" + x if x.startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")) else x


def table(r):
    return [[title for _, title in COLUMNS]] + [[safe(row[k]) for k, _ in COLUMNS] for row in r["rows"]]


def rollup(r):
    return [["对应编号", "品名", "候选规格 · mm", "每套合计", "合并后备用", "审核状态", "人审料号"]] + [
        [", ".join(x["ids"]), x["name"], x["spec"], x["qty"], x["spare"], x["state"], safe(x["sku"])]
        for x in r["totals"]
    ]


def spreadsheet(path, r):
    try:
        import xlsxwriter
    except ImportError:
        return False
    with xlsxwriter.Workbook(str(path), {"strings_to_formulas": False, "strings_to_urls": False}) as wb:
        title = wb.add_format(
            dict(bg_color="#15344A", font_color="white", bold=True, font_size=14, valign="vcenter")
        )
        head = wb.add_format(dict(bg_color="#08796F", font_color="white", bold=True, valign="vcenter"))
        cells = [
            wb.add_format(dict(text_wrap=True, valign="vcenter", bg_color=color, font_color="#15344A"))
            for color in ["#FFFFFF", "#EFF6F6"]
        ]
        alert = wb.add_format(
            dict(text_wrap=True, valign="vcenter", bold=True, font_color="#8B3A14", bg_color="#FFF0DB")
        )

        def page(name, title_text, values, widths):
            sheet = wb.add_worksheet(name)
            sheet.hide_gridlines(2)
            sheet.merge_range(0, 0, 0, len(widths) - 1, title_text, title)
            sheet.set_row(0, 36)
            for i, width in enumerate(widths):
                sheet.set_column(i, i, width)
            for j, row in enumerate(values, 1):
                sheet.set_row(j, 26 if j == 1 else 56)
                for i, val in enumerate(row):
                    fmt = head if j == 1 else (alert if val in ("待核", "冲突") else cells[j % 2])
                    sheet.write(j, i, val, fmt)
            sheet.freeze_panes(2, 2)
            sheet.autofilter(1, 0, len(values), len(widths) - 1)
            sheet.set_landscape()
            sheet.fit_to_pages(1, 1)

        page(
            "五金清单",
            TITLES[r["kind"]]
            + "   /   "
            + ("冲突 · 停止装配" if r["state"] == "blocked" else "概念试算" if r["concept_only"] else "装配复核")
            + "   ·   不是采购放行单   /   "
            + r["fingerprint"][:10],
            table(r),
            [9, 23, 37, 9, 12, 16, 28, 48, 20, 36, 15],
        )
        page("同规格汇总", "合并同规格、同审核状态及同复核记录  /  备件按合计量向上取整，勿重复累加", rollup(r), [18, 28, 42, 13, 15, 16, 28])
        page(
            "复核与装配",
            "先处理冲突与待核，再进行实物试装",
            [["级别", "组别", "检查事项"]]
            + [
                [LEVEL[x["level"]], "全部" if x["group"] == "*" else x["group"], x["message"]]
                for x in r["issues"]
            ]
            + [["工具", "—", "、".join(r["tools"])]]
            + [["装配", i, s] for i, s in enumerate(r["steps"], 1)],
            [15, 16, 104],
        )
        page(
            "螺长试算",
            "头下长度与伸入量   /   mm   ·   螺母组伸入量含螺母厚度",
            [["编号", "螺纹", "夹层", "最小伸入", "最大伸入", "候选长度", "实际伸入", "其他候选长度"]]
            + [
                [
                    j["id"],
                    j["thread"],
                    j["grip_mm"],
                    j["min_thread_mm"],
                    j["max_thread_mm"],
                    j["length_mm"] or "无解",
                    j["engagement_mm"] or "—",
                    ", ".join(map(str, j["alternatives_mm"])) or "—",
                ]
                for j in r["joints"]
            ],
            [12, 13, 15, 16, 16, 16, 16, 32],
        )
    return True


def diagram(r, s):
    # BOM callouts are from the same rows as the table. Left: plan positions. Right: exploded stack, top down.
    panel = s["kind"] == "acrylic"
    mill = s["kind"] == "cnc"
    c = catalog(s.get("hardware_catalog"))
    ink = "#173649"
    teal = "#087970"
    amber = "#AA501C"
    grey = "#516B7A"
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1480" height="940" viewBox="0 0 1480 940">',
        '<style>text{font-family:"Microsoft YaHei","Noto Sans CJK SC",sans-serif}</style>',
    ]

    def rect(x, y, w, h, color, rad=0, stroke="none"):
        svg.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rad}" fill="{color}" stroke="{stroke}" stroke-width="2"/>'
        )

    def text(x, y, content, size=20, color=ink, bold=False, anchor="start"):
        svg.append(
            f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{700 if bold else 400}" fill="{color}" text-anchor="{anchor}">{escape(str(content))}</text>'
        )

    def line(x, y, X, Y, col="#C6D8DF", dash=""):
        svg.append(
            f'<line x1="{x}" y1="{y}" x2="{X}" y2="{Y}" stroke="{col}" stroke-width="2" stroke-dasharray="{dash or "none"}"/>'
        )

    rect(0, 0, 1480, 940, "#F0F5F6")
    rect(0, 0, 1480, 132, ink)
    text(48, 57, TITLES[s["kind"]] + "外壳  /  五金装配索引", 36, "white", True)
    text(50, 100, "按元件面朝上、前边朝下定位。右图为单个安装点的拆分示意，不按比例。", 20, "#C0DFE2")
    label = (
        "冲突 · 停止装配"
        if r["state"] == "blocked"
        else ("概念试算 · 勿下单" if r["concept_only"] else "待实物复核 · 勿下单")
    )
    text(1430, 57, label, 26, "#FFCD92", True, "end")
    text(1430, 99, "BOM    /    " + r["fingerprint"][:10], 18, "#C0DFE2", False, "end")
    rect(40, 162, 652, 676, "white", 20)
    text(72, 216, "安装位置", 26, ink, True)
    w, d, _ = s["board"]
    pp = r["stations"]["P"]
    ext = -pp[0][0] if panel else s["wall"] + s["gap"]
    k = min(494 / (w + 2 * ext), 345 / (d + 2 * ext))
    cx, cy = 364, 458
    X = lambda x: cx + k * (x - w / 2)
    Y = lambda y: cy - k * (y - d / 2)
    text(cx, 258, "后  /  +Y", 17, grey, False, "middle")
    if panel:
        rect(
            X(-ext) - 17,
            Y(d + ext) - 17,
            k * (w + 2 * ext) + 34,
            k * (d + 2 * ext) + 34,
            "#FAF3E7",
            16,
            "#EACDA4",
        )
    rect(X(0), Y(d), k * w, k * d, "#E2F3F1", 9, "#70B2A9")
    text(cx, cy, "PCB", 32, teal, True, "middle")
    text(cx, cy + 36, f"{w:g} × {d:g} mm", 19, teal, False, "middle")
    for key, pts in r["stations"].items():
        col = teal if key == "M" else amber
        for i, (x, y) in enumerate(pts, 1):
            X0, Y0 = X(x), Y(y)
            side = 1 if (x < w / 2) == (key == "M") else -1
            svg.append(
                f'<circle cx="{X0}" cy="{Y0}" r="7.5" fill="{col}" stroke="white" stroke-width="2"/>'
            )
            if len(pts) <= 8:
                text(
                    X0 + side * 15, Y0 + 6, key + str(i), 17, col, True, "start" if side > 0 else "end"
                )
    text(cx, 690, "前  /  −Y", 17, grey, False, "middle")
    line(75, 718, 652, 718)
    text(75, 760, f'M    主板固定  ·  {len(s["mounts"])} 处', 21, teal, True)
    text(
        75,
        804,
        "P    外壳隔柱  ·  4 处" if panel else "底壳、PCB 和上盖共用同一组螺钉",
        21,
        amber if panel else grey,
        True,
    )
    rows = {x["id"]: x for x in r["rows"]}

    def stack(x, y, title, items, space):
        text(x, y, title, 23, ink, True)
        y += 48
        line(x + 63, y - 19, x + 63, y + space * (len(items) - 1) + 18, "#97ACB1", "5 5")
        for j, (code, desc) in enumerate(items):
            yy = y + j * space
            col = teal if code else grey
            if code:
                row = rows[code]
                name = row["name"]
                col = amber if row["group"] == "POST" else teal
                if "螺钉" in name:
                    flip = 1 if j == 0 else -1
                    rect(x + 42, yy - 9 - 8 * flip, 42, 16, ink, 3)
                    rect(x + 57, yy + (-3 if flip > 0 else -19), 12, 22, col, 1)
                elif "垫片" in name:
                    rect(x + 37, yy - 4, 52, 8, "#719FAB", 3)
                    rect(x + 56, yy - 4, 14, 8, "white")
                else:
                    rect(x + 40, yy - 13, 46, 26, "#CC934A" if "铜" in name else "#47647B", 4)
                    rect(x + 57, yy - 13, 12, 26, "#F2F6F7")
            else:
                rect(x, yy - 6, 126, 12, "#91BDC4" if desc != "PCB" else "#33947A", 3)
            line(x + 135, yy, x + 166, yy)
            text(x + 179, yy + 7, code or "—", 18, col, True)
            text(x + 247, yy + 7, desc, 19, ink)

    def bolt(code):
        j = next(x for x in r["joints"] if x["id"] == code)
        return (j["thread"] + " × " + str(j["length_mm"]) if j["length_mm"] else "长度无解") + "  螺钉"

    rect(716, 162, 724, 676, "white", 20)
    if panel:
        stack(
            758,
            210,
            "P    外壳夹紧  /  两端各一颗",
            [
                ("H02", bolt("H02")),
                ("H03", "尼龙垫片"),
                ("", "顶板"),
                ("H01", f"双内牙隔柱  ·  {s['post_height']:g} mm"),
                ("", "底板"),
                ("H03", "尼龙垫片"),
                ("H02", bolt("H02")),
            ],
            38,
        )
        line(749, 519, 1400, 519)
        stack(
            758,
            558,
            "M    主板固定  /  从底向上穿",
            [
                ("H06", "六角螺母"),
                ("H07", "尼龙垫片"),
                ("", "PCB"),
                ("H04", f"无牙隔套  ·  {s['below']:g} mm"),
                ("", "底板"),
                ("H07", "尼龙垫片"),
                ("H05", bolt("H05")),
            ],
            34,
        )
    else:
        seq = [("", "上盖 · 柱内牙")]
        if not mill and c["case"]["insert"]:
            seq.append(("H02", "热熔嵌件 · 埋入上盖柱"))
        if mill:
            seq.append(("H02", "上绝缘垫片"))
        seq.append(("", "PCB"))
        if mill:
            seq.append(("H02", "下绝缘垫片"))
        seq += [("", "底壳 · 通孔"), ("H01", bolt("H01"))]
        stack(758, 230, "M    贯穿主板  /  由底向上紧固", seq, 77)
        text(758, 776, "先做试柱或复核攻牙深度，孔深不等于有效牙深。", 20, grey)
    text(
        48,
        900,
        "编号对应 BOM  ·  底部最大名义突出 " + str(r["bottom_projection_mm"]) + " mm  ·  请看装配说明中的待核项和停用条件。",
        21,
        ink,
        True,
    )
    return "\n".join(svg + ["</svg>"])


def export(root, r, s, save):
    save("hardware.json", r)
    save(
        "review-template.json",
        dict(
            fingerprint=r["fingerprint"],
            items={x["id"]: dict(sku="", source="", reviewer="") for x in r["rows"]},
        ),
    )
    with (root / "BOM.csv").open("x", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(table(r))
    with (root / "BOM-total.csv").open("x", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(rollup(r))
    xlsx = spreadsheet(root / "BOM.xlsx", r)
    (root / "assembly.svg").write_text(diagram(r, s), encoding="utf8")
    lines = [
        "# " + TITLES[r["kind"]] + "外壳｜五金与装配复核",
        "",
        "**"
        + (
            "发现冲突，禁止照此装配。"
            if r["state"] == "blocked"
            else "概念试算，禁止采购。"
            if r["concept_only"]
            else "规格核对用，不是采购或制造放行单。"
        )
        + "** 单位 mm，每套用量不含备件。",
        "",
        "主板依据："
        + escape(r["board_evidence"]["source"]).replace("[", "［").replace("!", "！").replace("\n", " "),
        "",
        "五金库：" + escape(r["catalog_source"]).replace("[", "［").replace("!", "！").replace("\n", " "),
        "",
        "版本指纹：`" + r["fingerprint"] + "`",
        "",
        "![安装点与分层示意](assembly.svg)",
        "",
        "## 先处理这些问题",
        "",
    ]
    for i in r["issues"]:
        lines.append(
            f"- **{LEVEL[i['level']]} / {i['group'] if i['group']!='*' else '全部'}**：{i['message']}"
        )
    lines += ["", "## 每套用量", "", "|编号|零件|候选规格|数量|备用|状态|位置|", "|---|---|---|---:|---:|---|---|"]
    for row in table(r)[1:]:
        lines.append("|" + "|".join(str(x).replace("|", "／") for x in row[:7]) + "|")
    lines += [
        "",
        "同规格合计看 `BOM-total.csv`。分项及汇总分别向上取整算备件，只选一种口径，不重复累加。",
        "",
        "## 长度复算",
        "",
        "长度从螺头下方量。伸入量＝螺长－夹层；螺母组的伸入量包括螺母厚度。备选只表示长度落在名义范围内。",
        "",
    ]
    for j in r["joints"]:
        eq = (
            f"{j['length_mm']:g} − {j['grip_mm']:g} = {j['engagement_mm']:g}"
            if j["length_mm"]
            else "无合适长度"
        )
        tol = j.get("reference_length_tolerance_mm")
        tol_note = f"参考螺长偏差 ±{tol:g} mm；" if tol else ""
        lines.append(
            f"- {j['id']}：{eq}；{tol_note}允许 {j['min_thread_mm']:g} 至 {j['max_thread_mm']:g}。其他可复核长度："
            + ("、".join(map(str, j["alternatives_mm"])) or "无")
            + "。"
        )
    lines += ["", "## 安装点与顺序", "", "PCB 左前为原点，向右 +X，向后 +Y。M 为板孔，P 为壳柱。", ""]
    for key, pts in r["stations"].items():
        if pts:
            lines += ["；".join(f"{key}{i} ({x:g}, {y:g})" for i, (x, y) in enumerate(pts, 1)), ""]
    lines += ["工具：" + "、".join(r["tools"]) + "。另备卡尺和试件。", ""] + [
        f"{i}. {x}" for i, x in enumerate(r["steps"], 1)
    ]
    if r.get("changes"):
        lines += (
            ["", "## 按指定选项调整的配方", ""]
            + [f"- {k}：{a:g} → {b:g} mm。" for k, (a, b) in r["changes"].items()]
            + ["", "需按新 spec.json 重新生成模型与加工件；旧版不可混用。"]
        )
    lines += ["", "不得仅凭渲染图、候选规格或运行成功判定可装。先核实料号图、有效牙深、工具空间、支承和板面电气间隙，再实物试装。"]
    (root / "ASSEMBLY.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    return dict(
        state=r["state"],
        items=len(r["rows"]),
        flags=[i["code"] for i in r["issues"] if i["level"] != "check"],
        purchase_ready=False,
        xlsx=xlsx,
    )
