<!-- page 1 -->

Journal of Hard Layouts, Vol. 3, No. 1, 2025

# Recovering Figures, Formulas and Footnotes

Q. Zhang\*, L. Wang, M. Ito

Institute of Document Engineering, Example University, Tokyo 100-0001

## Abstract

We test a parser on a page that carries an embedded image, a numbered equation with super- and subscripts, a footnote marked with an asterisk and a body paragraph that ends without terminal punctuation. The parser must place the figure box, rebuild the equation scripts and list the footnote without guessing any missing text.

**Keywords:** figures; formulas; footnotes; reading order

**Figure 1** Parsing pipeline with figure placement

*图本体：页内嵌入图像 XObject /Im1，8×8 px、DeviceRGB，属占位位图，无可用像素内容；此处只录图注文字与图位，不臆造图形内容。*

λ = Σ α x²/N_k    (1)

Equation (1) combines a Greek alphabet with a true superscript and a true subscript, so the extraction can be checked character by character. The paragraph below continues on the next page and is left unterminated

^1 \* Corresponding author. qz@example.edu. Funded by grant 6217.

<!-- page 2 -->

Journal of Hard Layouts, Vol. 3, No. 1, 2025

## 2 Results

clusters the line starts into reading-order bands and assigns a role to every band before it is finally written out.

**Table 1** Accuracy by layout class

| Layout | Class | Accuracy |
|-|-|-|
| single | 1 | 99.1% |
| double | 2 | 97.4% |

**Table 2** Entries recovered per feature

| Feature | Found | Missed |
|-|-|-|
| formula | 2 | 0 |

Both grids share the same left and right borders but never touch, so they must come out as two tables rather than one tall grid.

## 3 Discussion

Two equations carry scripts: the first uses Greek letters, the second only symbols.

P ≤ 0.05 ± 0.01    (2)

The symbol inventory must show the less-or-equal and plus-minus signs with their code points, and drop no character.

## References

[1] A. Author. Figure boxes from content streams.

[2] B. Li. Equation scripts by font size. DocEng.

<!-- page 3 -->

Journal of Hard Layouts, Vol. 3, No. 1, 2025

## 4 Three-column page

Column one holds the opening lines of a paragraph that keeps going into the second column. Column two continues the same argument and adds the numbered sentence about ordering. Column three closes the paragraph and gives the pair that must come last.

**结构记录（版面与异常，标注层，非论文正文）**

- 页序：3 页，均为 A4（595×842 pt），无扫描件，文本层可取。
- 页 1：单栏。标题 16 pt、正文 9 pt、图注 9 pt、脚注 7 pt；图注在图框下方，图位在正文与公式之间。
- 页 2：两栏（左栏 x≈50，右栏 x≈310），按列序拼读：左栏「2 Results」→ 表 1 → 表 2 → 两表说明段，右栏「3 Discussion」→ 公式 (2) → 符号说明 → References。
- 页 3：三栏（x≈50 / 215 / 380），同一段的三处断行按 x 序拼成一段，列的先后即阅读顺序。
- 表：两表线框左右对齐但不相接，按两个表格输出（表 1 两行数据，表 2 一行数据），未合并为一张长表。
- 公式：公式 (1) 的上标 2 挂在 x 之后（基线 +7 pt、6.5 pt 字号），下标 k 挂在 N 之后（基线 −4 pt、6.5 pt 字号），两者均按字符坐标判定，非猜测；公式 (2) 只含符号 ≤ 与 ±，无上下标。
- 图：页 1 仅一个嵌入图像 XObject（8×8 px 占位），图注文字为 PDF 文本层原文；图注位置在图框下沿、正文与公式之间。
- 脚注：页 1 星号脚注按原文录为 ^1，未并入正文。
- 跨页续接：页1→页2 之间未找到续接正文——页 1 末段以 "…is left unterminated" 结尾且无终止标点，页 2 左栏首行却是「2 Results」，故该段的续接部分不在本 PDF 内。
- 缺段落开头：页 2 左栏「2 Results」下首段自 "clusters the line starts into…" 起，句首小写，前文缺失；照录，不补写。
- 页眉页脚：页眉「Journal of Hard Layouts, Vol. 3, No. 1, 2025」逐页保留；页脚「Preprint submitted to Journal of Hard Layouts」与页码未录入。

**转换说明**
本稿由基础 Agent 直接读输入 PDF 的文本层写出（pypdf 6.20.0），未使用未加载 Skill 的任何规则或脚本，也未参考任何已存在的 Skill 产物。数学符号取自字体 /F4 的 /Differences 表（A→α、C→λ、D→Σ、E→μ、F→±、H→≤、I→≥、J→·），按字符坐标还原文中展示的上下标。表格按线框行重建，栏序按字符 x 坐标判定。字体为 Helvetica 与 STSong-Light（UniGB-UCS2-H），页内无中文字符实际使用。未做版面区块切分与图元级渲染，未输出 bbox 坐标。
