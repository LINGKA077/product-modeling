# product-modeling V1.2

这是给其它 AI Agent 使用的独立产品建模 Skill，不是 Codex Skill，也不会自动注册、部署或修改宿主的全局配置。

它支持：

- 只有开发板 PDF 规格书时的页面渲染、尺寸证据账本、概念/制造门槛分离；
- Blender 与 SolidCraft 的打印壳、CNC 壳、六片亚克力壳和 DXF/SVG 展开；
- V1.2 新增的五金选型、装配叠层、螺钉长度筛选、工具空间待测项、BOM CSV/XLSX、中文装配说明和五金参考实体；
- 以指纹绑定的人工料号复核，不把概念参数升级为采购放行。

## 最短使用

```sh
python scripts/selftest.py
python scripts/model.py plan examples/panel.json
python scripts/hardware.py examples/panel.json --out ../hardware-01
```

需要完整模型时：

```sh
python scripts/model.py build examples/panel.json --engine both --quality draft --out ../panel-01
```

需要标准亚克力隔柱时，必须明确选择新配方：

```sh
python scripts/hardware.py examples/panel.json --fit-stock --out ../panel-hardware-stock-01
```

先读 `SKILL.md`，再按需读 `references/pdf.md`、`references/hardware.md` 和 `references/assembly.md`。没有 Blender/SolidCraft 的 Agent 仍可运行离线五金试算和 PDF 证据流程，但不能声称已经完成三维回读。

## 重要边界

默认五金库是可替换的名义尺寸库，不是实时库存，也不是供应商料号表。缺主板孔径、有效牙深、工具空间、板厚或接口包络时，输出会保留待核，不得直接采购。五金参考实体不含真实螺旋螺纹，不能替代扭矩、抗拔、绝缘、强度、材料脆裂或实物试装验证。

## 许可证

本项目采用 MIT License，详见 [`LICENSE`](LICENSE)。除另有说明或第三方内容自带许可证外，仓库中的 Skill 文档、脚本、示例配置和项目资料均按 MIT 条款发布。

这个仓库是给其它 AI Agent 使用的独立 Skill，不是 Codex Skill，不会自动注册、部署或修改宿主 Agent 的全局配置。
