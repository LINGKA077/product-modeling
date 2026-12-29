# product-modeling

让 AI Agent 用 Blender 和 SolidCraft 设计产品外壳、安装板和支架。只有开发板 PDF 规格书也可以开始，不必先准备 CAD 图纸。

## 怎么用

解压后让 Agent 读取 [SKILL.md](SKILL.md)，附上你的规格书、尺寸或工程文件，直接说明需求。例如：

> 根据这份开发板 PDF 设计六片式亚克力外壳，输出激光切割用的 DXF、五金清单和装配说明。看不清或缺少的尺寸先问我。

也可以改成 3D 打印壳或 CNC 铝壳。加工前请核对尺寸并试装。

## 测试环境

Windows · Python 3.9.13 · Blender 5.3.1 · SolidCraft CLI 0.67.1

PDF 读图使用 PyMuPDF 和 Pillow。按任务准备所需软件，详见[环境说明](references/tools.md)。

[MIT License](LICENSE)
