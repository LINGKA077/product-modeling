# V1.2.2

## 文档调整

- 将 README 收敛为面向 GitHub 使用者的简明入口。
- 明确本项目是通用 Agent Skill，不绑定或安装到某个宿主 Agent。
- 详细执行规则继续放在 `SKILL.md` 和 `references/` 中。
# V1.2.1

## 发布管理

- 采用 MIT License，许可证文本见 `LICENSE`。
- 仓库使用 `main` 分支和 Git tag 管理版本。
- 本次仅补充开源许可证和仓库元数据，不改变 V1.2.0 的建模、PDF 证据、DXF 或五金功能。
# V1.2.0

## 新增

- `scripts/hardware.py`：离线五金选型与装配包入口。
- `scripts/hardware_select.py`：三种外壳装配路径、螺长试算、有效牙深/嵌件/承压/工具空间检查、标准隔柱调整。
- `scripts/hardware_model.py`：不含真实螺纹的五金参考实体。
- `scripts/hardware_check.py`：SolidCraft 与 Blender 五金数量、闭合体、包围盒回读。
- `scripts/bom_export.py`：BOM.csv、BOM-total.csv、BOM.xlsx、ASSEMBLY.md、assembly.svg 和现场补测模板。
- `data/hardware.json`：可替换的名义五金库；所有数据明确标为参考而非库存。
- `references/hardware.md`、`references/assembly.md`、`references/hardware-catalog.md`。
- `model.py plan/build --review`：绑定五金库、配方、BOM 和人工料号复核指纹。

## 安全边界

- PDF 没给主板孔径时不再用壳孔直径代替。
- 概念/示例项目保留 `purchase_ready=false`，缺证据时只生成待核报告。
- `--fit-stock` 只向上选择标准净空并要求新输出目录，旧模型和旧 DXF 不得混用。
- 所有输出都是候选/复核资料，不自动下单、不访问库存、不部署到 Codex。

## 验证

- 离线回归：48 项通过。
- `examples/panel.json` 完整 `model.py build --engine both --quality none`：通过；原有六片 DXF 回读和 Blender/SolidCraft 检查未被破坏。
- 五金参考实体集成检查：CNC 12 个闭合实体、亚克力 40 个闭合实体；Blender 参考网格回读分别为 16/52 个（螺钉头和螺杆为独立视觉网格）。
