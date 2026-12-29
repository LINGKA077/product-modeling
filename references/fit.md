# 主板复核｜从图纸重新读一次，不从设计反填

适用：打印、CNC、亚克力三种外壳。以下命令在 Skill 根目录执行，替换项目路径。复核由 Agent 做；只把无法消解的冲突交给用户。

## 1. 先查孔距（有原厂 DXF 时）

```sh
python scripts/fit.py PROJECT/device.json --dxf PROJECT/board.dxf --diameter 3.2
```

把 `3.2` 换成图纸确认的**主板通孔直径**，不是 R、焊盘外径或壳孔。仅支持明确标为 mm 的 ASCII DXF、模型空间标准 XY 独立 CIRCLE、同径孔。块、混合孔径、多视图重叠或圆数不符时，用 CAD 隔离目标视图逐孔量。`pitch_only` 仅说明两两间距集合相同；另查镜像、边距和孔号。`conflict`（退出 2）表示几何读数有差异，不是公差判废。把双方数值、图号和版本记入 `conflicts` 并停下，核实单位、比例和版本；不取平均，不自行缩放。此命令只读，结果不会自动写入复核表。

## 2. 对照原图独立录入

```sh
python scripts/fit.py PROJECT/device.json --init PROJECT/device.fit.json
```

新表只带标签，不带设计尺寸。优先用第二视图、原厂 CAD 或实测；只有一张图时重新沿箭头读，注明同源复读。**不允许从 device、配方、模型或成品 DXF 复制数值作证据**。软件不能证明两次读图真的独立。

- `source`：板号、版次、文件、页/视图或实测记录。`board` 为 `[宽,深,厚]`；`mounts` 按原孔号填 `[X,Y,通孔直径]`，坐标换至 PCB 左前角。单位 mm。
- `inventory`：先看正反面接口清单，再与开窗逐一对号。`open` 每个标签唯一，`face` 是板边，`from` 是引线起点边。前后窗从 left/right，左右窗从 front/back；`offset` 抄图纸到**该接头中心**的原值，不先反转。不要把按键中心当 USB 中心。
- `width` 沿板边，`height` 沿 Z，填接口正面未加余量的外包，不能拿俯视深度、金属开口、插头护套代替。`z` 是底部相对板顶的高度，非零转原生或 custom；`out` 是端面相对板边外伸，内缩为负。`ref` 写标签与引线终点、宽高、底高、外伸的出处。
- 补上没有开窗的按键、卡槽、排线、排针等，格式 `{"label":"标签","action":"internal","ref":"图号及内部使用依据"}`。仅明确允许封闭才用 `sealed`；待确认写入 `conflicts`。没有窗口也要说明理由。盘点完再设 `inventory_reviewed:true`。
- `overlay_review`：亲自打开 PDF 叠图或 CAD 对照视图，写下两个不对称锚点、接口顺序及孔心检查结果。无图只有实测时，写明未叠图和独立复测方法。未知留 null，不猜零。

## 3. 比对、构建、验收

```sh
python scripts/fit.py PROJECT/device.json --check PROJECT/device.fit.json
python scripts/family.py PROJECT/device.json --adapt --out PROJECT/jobs
```

`family.py` 自动读取同目录同名 `.fit.json`，并保留 PDF 的 `.provenance.json` 校验。报错时回查标注，修原始证据再派生，不是让第二份表照抄第一份。旧配方需要重新派生。缺复核表仅可 `plan`；用户明确授权概念样件时才可给 `model.py build` 加 `--draft-unverified`，不能绕过已有冲突或把草稿当加工件。不要改成 demo 板。

- `summary.json → fit.paths`：每个端口一条矩形通道。`recess_mm` 为外壁到接口端面的名义退距，正值表示内凹；核对插头有效长度、护套宽高、锁扣、圆角和线缆弯折。不能用通道通过推断插头一定插得到。
- `status.json → dimensions:matched` 只表示两组输入一致。Blender 的 `verify.json` 应检查到对应通道，`proxy_meshes_tested` 为 0 或未运行时明确写未验证。线框 PCB 仅定位，不参与通道碰撞；无完整器件、五金和插拔运动验证。纯 CAD 要另做干涉复核。
- 分开报告：尺寸来源、壳体几何、通道、五金、散热、实物试装。无通风槽时说明散热路径；隔柱、脚垫与工具净空看 `ASSEMBLY.md`。仅列实际存在的文件，切割图在 `cut/`。不得自动放行加工或采购。
