# Contributing

感谢你对 `product-modeling` 的改进。这个仓库是给其它 AI Agent 使用的独立 Blender / SolidCraft 产品建模 Skill，不是 Codex Skill。

## 提交前检查

在仓库根目录运行：

```sh
python scripts/selftest.py
python scripts/test_hardware.py
```

如果修改了 PDF 证据、几何计算、五金选型或装配检查，请同时更新相关 `references/`、`CHANGELOG.md` 和示例输入，并说明哪些数据是已验证、假设或待核。

## 不要提交

- 用户的开发板规格书、私有工程、真实项目输出和本地路径；
- `__pycache__`、构建缓存、渲染结果、BOM 导出物和 CAD 生成物；
- 任何密钥、令牌或私密配置；
- 没有许可证或来源说明的第三方模型、图片、PDF 和数据。

## 变更原则

- 保持 PDF-only 工作流：没有可编辑 CAD 时，先建立证据账本，不把推断尺寸伪装成确认尺寸。
- 保持三种工艺路径的边界：3D 打印、CNC 和亚克力展开不可互相混用。
- 保持五金输出的安全边界：名义五金库不是实时库存，`purchase_ready=false` 不能被无证据升级。
- 不自动访问库存、下单、上传图纸或修改宿主 Agent 的全局配置。