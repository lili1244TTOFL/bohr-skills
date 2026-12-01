# 交付前自查（七条，逐条给命令或看点）

1. `work/findings.md` 存在，一节 `## 诊断`，每条都有根因。

```bash
python -c "print(open('work/findings.md',encoding='utf-8').read()[:300])"
```

2. `work/review.md` 存在，`状态：` 与 `引擎：` 两行都在。

```bash
python -c "print(open('work/review.md',encoding='utf-8').read()[:300])"
```

3. 跑一遍复核，看六个数。

```bash
python run.py --stage finalize --input /input --work /app/work --out /app/output
# stdout: findings / extra / unmentioned / unlanded / residue_error / mismatch
```

4. `已改未落地=0`。

```bash
python -c "import json;d=json.load(open('out/result.json',encoding='utf-8'));print(d['复核']['已改未落地'])"
```

5. `脚本初检未提及` 里的 error 条数为 0（每条要么改了，要么写了 `不成立` + 理由）。

```bash
python -c "import json;d=json.load(open('out/result.json',encoding='utf-8'));print(d['复核']['脚本初检未提及_error'], d['复核']['脚本初检未提及'])"
```

6. 改后稿 `复检残留.error=0`，且 `与模型状态不符` 是 `false`。

```bash
python -c "import json;d=json.load(open('out/result.json',encoding='utf-8'));print(d['复核']['复检残留'], d['复核']['与模型状态不符'])"
```

7. 成品在：`out/fixed.tex` 非空，`out/fixed.pdf` 在（本机有 TeX 且 0 error 时），契约键与 `case.json` 一致。

```bash
ls -l out/fixed.tex out/fixed.pdf
python -c "import json;c=json.load(open('/input/case.json',encoding='utf-8'));d=json.load(open('out/result.json',encoding='utf-8'));print(sorted(c.get('output_contract',{}))==sorted(d['output_contract']))"
```

七条里有任何一条不过，回第 3–4 步改稿，或把状态降成 `partial` 并写清哪条没解决。不要只改状态不改稿。
