---
name: product-modeling
description: 用 Blender 与 SolidCraft 新建、修改和检查硬表面产品、开发板外壳、安装板、支架，生成参数化 CAD、分件网格、亚克力展开图、产品与拆解渲染。优先支持用户只有厂商 PDF 规格书、没有 STEP/DXF/电子可编辑图纸的情况。适用于实际三维建模或审查，不用于 PCB 布线、人物雕刻或只生成一张概念图。
---

# 产品建模｜先建立 PDF 证据，再定基准，最后做结构和复核

你负责读需求、读图和决定什么可以确认。**当输入是开发板 PDF 规格书而非 CAD 时，先走 PDF 入口，不要求用户先把全部尺寸抄成 JSON。** 让模型做页码定位、图像阅读和证据分级；让确定性程序做渲染、几何计算、实体检查、导出和回读。

**直接处理用户任务。** 不先跑自检或演示，不从测试资料补尺寸。先确认本次输入、交付物和授权输出目录；缺输入就询问，缺工具就说明哪一步受限。实际板卡使用 `demo_pcb:false`。

## 0　按手头资料选路，不先索要 CAD

- **只有开发板 PDF（含扫描件、照片和混排图）**：先读 [PDF 操作卡](references/pdf.md)。用户只给文件即可，Agent 自己读图、填账本。先从技能根目录执行下列第一步，输出用项目内的新目录：

```sh
python scripts/pdf_ingest.py inspect "spec.pdf" --out "PROJECT/read-01"
```

打开全部缩略图，找接口、板框、孔位、侧视页。裁图看箭头 → 复制本次模板填写 `evidence.json` → `overlay` 叠回原图核对 → `validate` 检查缺项 → `to-device` → 独立复核 → `family.py`。**`blocked` 非空时停在读图阶段，不能改用示例绕过**。缺值留 `null`；只有明确允许时另开概念副本，保留原始读数。没有 CAD 不等于只能画概念图，关键是标注是否齐全。

- **已有 STEP/DXF/原生工程或只审查**：读 [现场与原生工具](references/tools.md)，保留原件。
- **已有完整板卡数字**：读 [填参卡](references/inputs.md)。只有透视照片时只能做外观概念，不虚构隐藏孔位、板厚或准确包络。

**三种真实板外壳都必须读 [主板复核卡](references/fit.md)**，即使同时有 PDF、DXF 或 Agent 已写好 `device.json`。先核对原厂孔距，再用 `fit.py --init` 从原图独立录入同名 `.fit.json`，`--check` 通过后才派生配方。缺项先停，不切换示例板。复核是 Agent 的任务，不让用户重填两张表。

## 1　只选一条建模入口

- **用户要修改当前窗口、已有工程，或只审查**：先读 [现场与原生工具](references/tools.md)。不要拿模板重建替代原件，不要覆盖源文件。
- **新建**：从下表选最接近的一行。外壳只用本次板卡派生的配方；安装板和支架示例仅供查看字段格式，全部尺寸按本次任务填写。读取 [填参卡](references/inputs.md) 对应段。不要默认全做。需要多种工艺时只录入一次板卡，见填参卡首节。
- **没有命令行、只有 MCP，或形状超出模板**：走 [原生工具](references/tools.md)。没有可执行工具时，只给标明未执行的方案或参数，不声称模型已完成。

| 要做的东西 | 项目配方或格式参考 | 建议 `--engine` | 必看证据 |
|---|---|---|---|
| 3D 打印上下壳、波形通风 | `arc.json` | `blender` | 槽贯通、柱孔、分件摆放 |
| 铝合金 CNC 壳、上下无通风 | `mill.json` | `both` | 盲孔、沉孔、侧窗、剖面 |
| 六片插装亚克力 | `panel.json` | `both` | 16 槽、隔柱、试切卡、展开回读 |
| 孔槽安装板 | [plate](examples/plate.json) | `solidcraft` | 孔径、孔距、余边 |
| 其他正交拉伸件、支架 | [bracket](examples/bracket.json) | `both` | 分步布尔结果、探针 |

**先写一张不超过六行的任务卡**：对象/版本；交付物；坐标与单位；有来源的尺寸；假设或冲突；不可改变的量和验收数字。只有 PDF 时把页码证据和缺项写进去；不能把空白处补成“标准值”。

## 2　执行最短闭环

以下 `job.json` 指你填写的项目副本，`v01` 和 `v02-images` 都必须不存在。用绝对路径替换示例；路径有空格就加引号。外部程序名或路径见[工具卡](references/tools.md)。

```sh
python scripts/model.py plan job.json
python scripts/model.py build job.json --engine both --quality draft --out v01
```

1. **先看 plan 输出**：件数、包围盒、开口和探针数与任务卡对不上，就先修输入。`plan` 不生成实体。`--engine both` 是 SolidCraft 生成同一套实体，再把分件导入 Blender；不是独立画两个相似模型。只要 CAD 用 `solidcraft`；只要 Blender 用 `blender`；不需要渲染用 `--quality none`。
2. **只读短证据**：`status.json`、`summary.json` 和实际存在的 `cad.json`、`verify.json`、`reimport.json`、`printcheck.json`、`cut_readback.json`。大文件 `plan.json` / `steps.json` 仅定位失败项时按需提取。退出非零、`running`、`failed`、缺失必需证据都不能通过。`review` 只表示等你复核。
3. **亲自看图**：先开 `review.png` 或单张检查图，再看 `hero.png`、`reverse.png`、`exploded.png`；纯 CAD 看 `cad_*.png`。按 [验收卡](references/review.md) 对照任务卡逐项找错。看不到图就写“视觉未核验”。
4. **一次修一个原因，换新目录重跑并复看同一角度。** 不为过检查改用户孔位、放大模型、降低阈值或删除失败探针。同一问题两次没改善就保留证据，说明卡点和需要的数据。工具超时先查是否仍在运行，不重复提交。
5. 草图确认后若需要高清图，复用已通过的本包构建目录，不重复造型：

```sh
python scripts/model.py render v01 --quality final --out v02-images
```

交付只列真实存在的工程、加工候选件、图和检查报告。写清 **已测 / 假设 / 未验证**；如果来自 PDF，额外列出每个关键事实的页码和是否为 verified。说明哪些是示意件、如何改尺寸、怎么试装。分别报告尺寸比对、壳体几何、通道代理数量、五金和试装。代理数为零或未运行不得说已验证适配；几何通过不等于可投产。不得自行上传图纸、调用收费生成、下单或改全局设置。

需要配置宿主时，另读 [接入说明](references/host.md)。
## 3　五金和装配闭环

完成几何 `plan` 后，外壳路线会自动运行五金试算并写出 BOM。也可以单独运行：

```sh
python scripts/hardware.py JOB.json --out hardware-01
```

查看 `hardware.json`、`ASSEMBLY.md`、`BOM.xlsx`、`assembly.svg`。缺孔径、有效牙深、工具空间或 PDF 证据时必须让 Agent 停在待核状态。亚克力若希望改用标准隔柱/隔套，只有明确执行 `--fit-stock` 后才可以生成一份新 spec；不得把旧加工文件和新高度混用。五金参考实体不是加工实体，真实螺纹、料号、扭矩、绝缘、强度和装配公差仍需人工核对。

`model.py plan/build` 支持 `--review REVIEW.json`，其记录绑定当前配方和五金库的指纹。概念项目和带冲突的项目不能签核，也不会设置 `purchase_ready=true`。
