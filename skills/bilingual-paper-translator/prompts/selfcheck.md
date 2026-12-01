# 交付前自查

跑完 `--stage finalize` 之后，逐条核。每条都要能指到文件或字段，答不上就是没做。

## 一、成品在不在

- `bilingual.md` 在输出目录，段数与 `evidence.md` 首表的段数相等。
- `result.json` 里有 `阅读/解析结果`、`证据与边界`、`运行状态` 三个键。
- `result.json.status` 与你写在 `work/review.md` 里的「状态：」一致。

## 二、记录在不在

- `work/review.md` 有三节：自报状态、逐段比对、表外情形。
- 逐段比对的段数等于段数（可以是每段一行，也可以按角色分组，但段号要覆盖全部）。
- `result.json.表外情形.逐段比对` 的「段数 = 命中表内 + 表外」。
- 表外情形每行都有「依据」，依据指到题面哪句或原文哪段。

## 三、状态说的是实情

- `result.json.体检.与模型状态不符` 是 `false`。
- 是 `true` 就说明你写了 `success` 但体检有未过的守恒项。回去看 `result.json.checks.problems` 与 `未过项`：要么改译文，要么把状态改成 `partial` 并在理由里写清哪条没解决。
- `result.json.gaps` 里的每一条都是「材料本身没有」或「确实没做到」，不是「我懒得做」。

## 四、术语与记号

- `result.json.checks.term_consistency.missed` 为空；不为空就是有段没用指定译名。
- `result.json.checks.term_consistency.banned` 为空；不为空就是用了禁用译名。
- `result.json.checks.未过项` 逐条看过，`num` / `cite` / `neg` / `hedge` 有未过的，回去改译文。

## 五、表外情形

哪些算表外、记几条，由你判，脚本不设门槛。

- 可以是 0 条。0 条时在理由里写明「逐段比对 N 段，全部命中表内案例」，N 是段数以 `result.json.表外情形.逐段比对.段数` 为准。
- 也可以有多条，每条给位置、情形、怎么判的、依据。
- 不要为了凑数把命中的案例写成表外；也不要为了让表好看把明显的表外情形省掉。

## 六、下一步命令

```bash
python run.py --stage finalize --input <材料目录> --work <中间目录> --out <输出目录>
```

改完任何一处都要重跑这条。重跑后 `result.json.status` 与 `体检` 跟着变，才算改到了。
