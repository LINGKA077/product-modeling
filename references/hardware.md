# 五金选型与装配模块

本目录是独立交给其它 Agent 使用的 Skill，不需要注册到 Codex、插件目录或全局配置。五金模块的目标不是“凭经验报一个螺丝型号”，而是：从已经确认的外壳参数和主板证据，计算装配叠层、筛选候选五金、输出 BOM、生成五金参考实体，并在缺少关键数据时停在“待核”，不把概念试算变成采购单。

## 入口

先对主板 PDF 完成 `evidence.json -> validate -> to-device -> family.py`。然后只在**新建的独立输出目录**运行：

```sh
# 只做五金试算和文档，不启动 Blender / SolidCraft
python scripts/hardware.py JOB/panel.json --out PROJECT/hardware-01

# 显式允许把亚克力净空抬到五金库中的下一个标准尺寸；会写出新 spec.json
python scripts/hardware.py JOB/panel.json --fit-stock --out PROJECT/hardware-02

# 用现场量到的安装孔周围上下可用直径补齐工具空间
python scripts/hardware.py JOB/panel.json --access PROJECT/hardware-01/access-template.json --out PROJECT/hardware-03

# 使用项目自己核对过的尺寸库；库必须是 data/hardware.json 的同一 schema
python scripts/hardware.py JOB/panel.json --catalog PROJECT/hardware-catalog.json --out PROJECT/hardware-04
```

`hardware.py` 是离线入口，不访问网购网站，不读取库存，不替用户下单。它只产生新目录，不覆盖输入。

## 三种默认装配路径

- **3D 打印 `case`**：底壳通孔、PCB、上盖柱内牙；默认选全牙 M2.5 螺钉。若是热熔嵌件，必须在五金库中显式填写外径、预孔、长度、最小埋深和出处，不能因为“常见”自动添加。
- **CNC `cnc`**：底壳通孔和盲孔柱，按沉孔、垫片、主板孔和有效牙深试算；如果只有盲孔深度而没有有效牙深，报告会标为待核。
- **亚克力 `acrylic`**：外壳隔柱、上下板夹紧是一组五金；PCB 由独立的无牙绝缘隔套、螺钉、螺母和垫片固定。两组五金分开编号，不能把外壳隔柱误当作 PCB 隔柱。

## 输出

- `hardware.json`：结构化 BOM、长度计算、待核项、装配步骤、安装点、参考实体和版本指纹。
- `BOM.csv`：逐个编号的清单。
- `BOM-total.csv`：相同规格和相同审核状态的合计，避免把 H03/H07 这类同规格垫片重复算备件。
- `BOM.xlsx`：有五金清单、同规格汇总、复核与装配、螺长试算四个工作表。文本以字符串写入，避免采购关键词被 Excel 当公式。
- `ASSEMBLY.md`：中文装配说明、公式、工具、安装顺序、停用条件。
- `assembly.svg`：安装点和分层示意，不按比例，不能替代尺寸图。
- `access-template.json`：需要现场补测的每个安装孔上下可用直径及亚克力方案的螺母套筒外径。
- `hardware-cad.json`：仅在五金试算不是冲突时生成的 SolidCraft 参考实体命令；不含真实螺纹牙型。
- `hardware-cad-check.json`、`hardware-blender-check.json`：实体数量、闭合和包围盒回读。它们不证明螺纹配合、扭矩、抗拔、绝缘或工具可达。

## 硬约束

1. 规格书 PDF 中没有主板孔径时，五金报告保留 `holes` 待核；不得拿外壳孔 `post_hole` 或 `pass_d` 代替主板孔径。
2. PDF 的概念派生、示例板和 `CONCEPT /` 标签不能签核；即使尺寸计算成功，`purchase_ready` 仍为 `false`。
3. 没有 `mount_access` 时，报告保留工具空间待核。`access-template.json` 中的数值必须来自卡尺、带尺照片或明确的机械图记录，并且安装孔数组必须与当前 spec 完全一致。
4. 螺钉长度采用“螺头下长度 - 夹层厚度 = 名义伸入量”，先检查最小/最大伸入，再给出参考长度偏差提示。长度落在名义区间不等于料号已核对。
5. 螺纹孔深度不等于有效牙深。没有有效牙深、嵌件长度或供应商料号图时，报告只能是 `待核`。
6. `--fit-stock` 是唯一允许自动改亚克力五金高度的选项。它只选择不小于当前净空的标准隔套和隔柱，并重算外壳；旧版 DXF、STEP、Blender 文件不能和新 spec 混用。
7. 任何 `冲突` 都会停止 `model.py plan/build` 的几何导出；先解决 `ASSEMBLY.md` 中的冲突，再建立新输出目录重跑。

## 人审签核

五金库中的数字只是可替换的名义库，不是库存保证。先生成 `review-template.json`，再由人工填写每个编号的 `sku`、`source`、`reviewer`。重新运行时：

```sh
python scripts/model.py plan JOB/panel.json --review PROJECT/hardware-01/review-template.json --out PROJECT/plan-reviewed
```

审核记录绑定外壳、五金库、BOM 和装配计算的 SHA-256 指纹。改动板厚、孔位、槽宽、螺钉长度库或任意外壳参数后，旧签核自动失效。概念数据、待核项、冲突项和全局复查项都不能被签核绕过。
