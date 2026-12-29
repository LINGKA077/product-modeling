# product-modeling

通用的 Blender / SolidCraft 产品建模 Skill，供其它 AI Agent 加载和使用。

本仓库只提供 Skill 内容，不绑定或自动安装到任何宿主 Agent。目标 Agent 读取 `SKILL.md` 后，按自身可用的命令行、MCP 或 Blender / SolidCraft 工具执行流程。

## 支持范围

- 从开发板 PDF 规格书建立尺寸证据账本；
- 生成 3D 打印外壳、CNC 外壳、六片式亚克力外壳、安装板和支架；
- 输出 Blender 分件模型、SolidCraft 实体、亚克力 DXF/SVG 展开图；
- 进行孔位、接口避让、尺寸链、实体和展开图回读；
- 选择螺钉、隔柱、隔套、螺母、垫片和热熔嵌件；
- 生成 BOM、装配说明、装配示意图和五金参考实体。

## 使用方式

把本目录交给目标 Agent，先读取：

```text
SKILL.md
references/
```

如果需要验证脚本，可在仓库根目录运行：

```sh
python scripts/selftest.py
```

## 目录结构

- `SKILL.md`：完整的 Agent 工作流和执行规则；
- `scripts/`：PDF、建模、展开、五金、BOM 和检查脚本；
- `references/`：操作卡、验收规则和输入说明；
- `examples/`：通用示例配置；
- `data/hardware.json`：可替换的名义五金库。

## 边界

缺失的孔径、板厚、接口包络、有效牙深或工具空间必须保留为待核，不能用猜测值直接生成采购结论。模型和五金参考实体不能替代实际强度、绝缘、激光切缝、扭矩和实物试装验证。

本项目不用于 PCB 布线、电子原理图设计、自动采购或实时库存查询。

## 许可证

MIT License，详见 [`LICENSE`](LICENSE)。
