---
name: artwork-preflight
description: 按期刊 JSON 要求运行可信的 Matplotlib 作图脚本，交付单页 TIFF、PDF 或 EPS，回读文件核对尺寸、字体、线宽、位图分辨率、透明度和字节数，记录未通过项。
---

# 科研图稿导出与预检

从原作图脚本重绘。先辨明版面、数据范围、符号、误差带和图例的对应关系。只调整导出所需的页面、边距、字号、图例位置和描边。保留数据、坐标含义、显著性标记及面板次序。只运行可信的输入脚本。

## 调用

把本目录的四个 Python 文件放在一起。预装 Python 3、Matplotlib、NumPy、Pillow、PyMuPDF（fitz）和 pypdf。无需联网、外部程序或额外字体服务。建议每次使用独立输出目录。生成新图后才替换同名图。若作图失败，目录中可能保留旧图，请以本次 result.json 的状态和交付清单为准。平台可以直接运行以下命令。

~~~sh
python -X utf8 export_artwork.py 要求.json 作图脚本.py 输出目录
~~~

作图脚本公开无参 make_figure() 并返回 matplotlib.figure.Figure。JSON 使用 UTF-8。下例只说明调用参数。

~~~json
{"journal":"Example Energy Letters","file_name":"Fig2.pdf","format":"PDF","width_mm":89,"max_height_mm":240,"dpi":300,"color_mode":"RGB","compression":null,"transparency_allowed":false,"fonts":"embed","min_line_width_pt":0.5,"max_file_size_mb":5}
~~~

每次以输入为准，journal 仅为备注。file_name 是不含目录的单个文件名。TIFF 支持 RGB、CMYK、Grayscale，compression 为 LZW 或 null，fonts 和 min_line_width_pt 为空。PDF、EPS 按 embed 或 outline 选择嵌字或全转曲，应用最细线宽，以目标 dpi 核实嵌入位图。纯矢量没有固有 dpi。内嵌位图时，preflight 同时记录输出采样密度和源图原生有效 dpi；源图原生细节不足时写入 result.limits。复制计划到新案例时不要复用旧图、旧报告或测量值。

## 如何执行和核对

1. layout.py 为可见文字、整图图例和多面板标题留出空间。窄图的外置图例若横向超界，优先移到轴下的独立留白。挤在一起的水平刻度旋转后保留全部类别。长轴标题优先按词换行。export_artwork.py 设置宽度、按原纵横比计算高度，受最大高度约束。按真实输出像素渲染 TIFF，直接生成目标模式，回读 TIFF 物理单位、两轴分辨率、像素和压缩标签。检查宽度误差不超过 0.5 mm，最大高度和文件大小不越界。1 MB 按 1048576 字节计算。
2. drawing.py 在矢量绘制时处理线宽、字形和颜色。转曲时按后端接口选择参数。EPS 标记边框若因舍入低于下限，向上调整到可写入的精度。渐变三角网格按顶点合成后保留矢量插值。禁用透明时，半透明颜色按白底混合，TIFF 内的图像和映射色在采样后逐像素或逐图元处理，空填充保持为空。EPS 总按不透明交付。原图含位图时，按最终显示尺寸采样；preflight.measurements.source_image_dpis 记录源图原生有效 dpi，有效 dpi 只反映输出采样密度，原始细节仍受输入限制。
3. inspect_vector.py 解析 PDF 页面、绘制指令、字体流、图像变换及透明状态。对重复使用的标记，进入 PDF Form 时继承调用处的描边宽度与透明度。PDF 另用 PyMuPDF 渲染并检查可提取文本。EPS 读边界框、路径、线宽、字形指令、字体程序和图像流。EPS 的检查限于本导出器生成的文件结构，未用 PostScript 解释器渲染。无法承诺特定排版软件兼容。
4. 从输出目录取回 file_name 指定的图、preflight.json 和 result.json。前者报告中的 file 标识目标图，checks 每项列出 required、measured、pass，all_pass 取各项合取。measurements 中保存字节数、SHA-256、读取细节与来源文字检查，errors 记录失败原因。result.json 标明状态、交付物和问题。把测量结果同文件核对，留意字形缺失、标注越界、细线和图例遮挡。比较原图和导出图中的单位、端点、色标和位置，边缘留白检查不能替代语义复核。

## 失败处理

返回 0 才表示脚本检查全部通过。非零时查 errors、失败项和缺失资源。检查脚本入口、尺寸预算、字体覆盖和实际输出权限，修正输入后重跑（输出目录同名文件会覆盖）。若必须减少文件体积，先核查压缩方式和多余位图，保留要求的尺寸与 dpi。无法满足时保留失败证据。缺少 PyMuPDF 时仅能进行 PDF 结构检查并在 measurements 中注明。特殊绘制后端、外部 TeX、非标准字体、极密集布局及超大图需额外验证。
