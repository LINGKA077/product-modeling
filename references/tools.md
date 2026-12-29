# 现场与原生工具

## 独立命令行（新建、重建、离线）

如需 PDF 读图、叠图和拼图，用户可在 Skill 根目录的 Python 虚拟环境中执行 `python -m pip install -r requirements.txt`。仅做参数规划或五金试算无需安装这些库。

需要能执行命令和读写用户授权目录的 Agent，系统 Python 3.9+。`plan`、`family.py` 只用标准库；`build` 按引擎找 `blender` / `solidcraft-cli`。Blender 脚本由 Blender 自带 Python 执行，不能直接用系统 Python 跑 `worker.py`。本包实测 Blender 5.3.1、SolidCraft CLI 0.67.1；其他版本先用小件验证。系统 Python 的 Pillow 用于拼检查图、PDF 缩略图和定位叠图，缺少时看独立 PNG。PDF 页图需要 PyMuPDF。不自动安装、不用 API 密钥。默认本机 CPU 渲染，已有可用后端可为当前进程指定 `STUDIO_DEVICE=OPTIX`、`CUDA`、`METAL` 或 `HIP`；首次编译可能慢，不要同时重复启动。

- 在 PATH 中就直接调用；否则给 `build` / `render` 增加 `--blender "可执行文件绝对路径"`，给 `build` 增加 `--cad "solidcraft-cli绝对路径"`。也可仅在本次进程设置 `BLENDER_BIN`、`SOLIDCRAFT_CLI`。不修改全局 PATH。
- 已有可信的 `.blend` 要离线检查：`python scripts/model.py audit part.blend --part Lid --part Base --out audit-v1`。逐一填写精确网格名，查当前保存帧、当前场景、求值后的世界坐标。无单位时先查基准。审查不保存原件，**即使存在问题也会成功输出报告**，须读 `audit.json.issues`。开曲面、多个刻意分离的网格和贴合接触均需按目标解读。不检查未保存状态、所有帧或安装过程。
- 工具在别的机器：`python scripts/model.py plan job.json --out instructions-v1` 只生成计划和无文件写入指令的 `commands.json`。可在另一台机器运行完整包重建，或将命令列表交给支持相同 API 的 SolidCraft MCP。不要将本机路径当成远端路径，不发送未授权资料。
- 如果只需原生 CAD，不要为使用脚本强迫用户安装 Blender。只要求效果图则不要强迫安装 SolidCraft。纯聊天模型没有工具时，最多产出参数与操作说明。

## 实时场景 / 已有工程

工具前缀随 Agent 而异，按能力与当前 schema 匹配。先只读，检查文件、活动场景或标签、选择、单位、脏状态和修改范围。用户说“只看”不落盘，除非另有输出请求。用户说“当前”不偷偷改磁盘旧副本。修改前保存经允许的独立快照；禁止清空用户场景、关闭未保存标签或自动安装插件。遇到超时先检查 `pending` 或重读现场，确认已执行的部分。

### Blender

1. 能用 MCP 就先 `get_addon_status`，再 `get_scene_info(fields=["settings","location","size","scale","modifiers","materials","topology"])`，用目标名过滤。若接口要求 `user_prompt`，按工具说明填写用户原话。目标不符先停。共享网格和材质只在需要改单个实例时复制，不改其他部件。不要将后台建模脚本粘到实时会话。
2. 先用纯色块和正交图校形。按结构、参照、图文、灯光分集合，真实开孔用布尔，不用黑贴片。毫米换算 `mm = BU × scale_length × 1000`（已明确物理标度时）。检查非均匀缩放，先看倒角前后差异，再处理夹痕或自交。检查求值后网格，而非仅看基网格。
3. `look(mode="angles", target=[目标], shading="solid", views=["top","front","left","three_quarter"])`，换反面和内部；`look(mode="camera",shading="rendered")` 检真实材质。仅对副本做大改，恢复临时相机、可见性和帧。导出按白名单选件，重开独立文件复核。
4. 非模板产品：用 65–90 mm 等效长焦作为起点，三分之四前视先看到主要接口。视觉外框留约一成余白。主光刻画倒角，细长后灯拉出轮廓，前方补光分开暗件。透明件调整灯的反射位置而非抹掉顶板；金属看高光是否连续、纹理尺度是否合理。`scripts/studio.py` 提供 `material`、`frame` 和 `setup`，只在新建后台副本使用；不要把已有原生材质一键覆盖。

### SolidCraft

1. 按当前版本查 `skill_reference` 或 `solidcraft-cli skill solidcraft-modeling reference.md`。`inspect_design(measure=false,sketches=false)` 先看参数、命名、错误与选中体。不要在现有设计上直接灌入完整模板。确认空白目标或新建获准的独立设计；跨标签用明确 document。只改局部时找创建该孔/槽的特征与参数，不删掉整个历史重画。
2. 有固定计划用 `batch(commands=…,dry_run=true,report=true)` 试跑，无副作用成功后才实际执行。`commands.json` 是对象，传其中的 `commands` 数组。复杂循环可用支持的 `run_script`，先查函数签名。每段只完成轮廓 → 腔体 → 孔槽 → 圆角中的一个目标。`find_commands` 按具体词查询；不要读全量目录。`failed` 且已回滚才改错后重试；`failing`、部分执行或未回滚要重查时间线，不能盲目重放。
3. 原生草图轴：XY=(X,Y)，法向 +Z；XZ=(X,−Z)，法向 +Y；YZ=(Y,Z)，法向 +X。点选倒角用当前边上的数值点；拓扑改变后重取。切除明确 `targets`，成功也查 `changed_bodies`。孔位查 `body_topology(faces="cylinders")`，双面同轴盲孔要另查深度或剖切。总装查完整 `inspect.interference`；未检、超时、截断都不能当零干涉。再看 `measure(summary=true)`、`screenshot(source="model")`；连接用户桌面时避免未经同意转相机。
4. 用原生参数驱动需要反复修改的尺寸，在副本改变一个数值后测量并恢复。模板以 JSON 为完整重建源；`.sc` 的打印/铣削件内置 `PilotDia`、`PassDia`，板件示例内置 `PlateT`。其余数值不承诺自动联动，也不声称每张草图完全约束。`.step` 是交换实体，`.blend` 是渲染/网格；两者编辑不会自动回写对方。变更必须同步主源再导出。
