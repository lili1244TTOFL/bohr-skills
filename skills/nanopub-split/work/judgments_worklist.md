# 待判断言（材料，不含结论）

共 16 句。每句：能不能拆成可判断真假的断言、拆几条、主体/关系/客体是什么。

| 句号 | 字符区间 | 关系词候选 | 原文 |
|-|-|-|-|
| `S-0001` | 96–330 | — | Visual working memory (VWM) is a core cognitive function in humans, which enables flexible and efficient storage of visu |
| `S-0002` | 331–466 | shows | Among these two states, the offline state demonstrates greater advantages in resisting interference and stabilizing stor |
| `S-0003` | 467–574 | shows、predicts | Previous research has demonstrated that an individual's sleep quality can predict performance in VWM tasks. |
| `S-0004` | 575–656 | — | However, these studies have primarily focused on the online storage state of VWM. |
| `S-0005` | 657–819 | — | To date, there remains unclear whether sleep quality affects the offline storage state, and whether its influence differ |
| `S-0006` | 820–944 | correlates_with | This study aimed to clarify the behavioral association between sleep quality and VWM online and offline storage performa |
| `S-0007` | 958–1184 | uses | The present study employed a mixed experimental design, combining the Pittsburgh Sleep Quality Index with a sequential p |
| `S-0008` | 1185–1287 | — | Valid data were obtained from 76 volunteers (mean age = 19.95 ± 1.72 years, male proportion = 27.63%). |
| `S-0009` | 1288–1526 | uses、predicts、correlates_with | All participants completed the standard Pittsburgh Sleep Quality Index assessment to obtain comprehensive subjective sle |
| `S-0010` | 1540–1716 | shows、correlates_with | The experimental results showed that the total score of participants' sleep quality was significantly negatively correla |
| `S-0011` | 1717–1917 | — | In addition, for VWM accuracy, the main effects of sleep quality and VWM storage state were significant, and a significa |
| `S-0012` | 1918–2112 | shows、compares、decreases | Simple effect analyses further revealed that participants with higher sleep quality exhibited significantly higher VWM a |
| `S-0013` | 2113–2203 | — | For VWM reaction time, only a significant main effect of VWM storage state was identified. |
| `S-0014` | 2221–2337 | causes | These behavioral findings indicate that sleep quality exerts differential influences on distinct VWM storage states. |
| `S-0015` | 2338–2469 | causes | Specifically, poor sleep quality imposes a more pronounced detrimental effect on VWM offline accuracy relative to the on |
| `S-0016` | 2470–2692 | supports、correlates_with | This study provides empirical behavioral evidence supporting the differentiation between online and offline VWM storage  |

## 判定写在哪

输入目录下写 `judgments.json`：

```json
{"items":[{"id":"S-0001","assertions":[{"subject":"…","relation":"…","object":"…","quote":"原文里逐字截取的片段"}],"basis":"为什么这么拆","filled_by":"你的名字"}]}
```

`relation` 取 `rules/relations.md` 的受控关系；`quote` 必须是该句原文的逐字子串。
写好后重跑本命令。
