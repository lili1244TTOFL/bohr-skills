# 交付前自查（六条，逐条给命令或看点）

1. `work/review.md` 存在，三节齐全（自报状态 / 逐条处置 / 表外情形）。

```bash
python -c "print(open('work/review.md',encoding='utf-8').read()[:200])"
```

2. 处置表行数 ≥ `work/defects.md` 的缺陷条数，`未处置=0`。

```bash
python run.py --stage finalize --input /input --work /app/work --out /app/output
# 看 stdout 的 uncovered
```

3. 每条「已改」的改后片段能在稿里逐字找到（`已改不可回指=0`）。

```bash
# stdout 不直接给这一项，看 out/result.json：
python -c "import json;d=json.load(open('out/result.json',encoding='utf-8'));print(d['体检']['已改不可回指'])"
```

4. 改后稿 `residue_error=0`，或 `status=partial` 且理由写清哪条没解决。

```bash
python -c "import json;d=json.load(open('out/result.json',encoding='utf-8'));print(d['体检']['修复稿残留'])"
```

5. `体检.与模型状态不符` 是 `false`。

```bash
python -c "import json;d=json.load(open('out/result.json',encoding='utf-8'));print(d['体检']['与模型状态不符'])"
```

6. 成品在：`out/fixed.tex` 非空，`out/result.json` 的 `output_contract` 键与 `case.json` 一致。

```bash
ls -l out/fixed.tex
python -c "import json;c=json.load(open('/input/case.json',encoding='utf-8'));d=json.load(open('out/result.json',encoding='utf-8'));print(sorted(c.get('output_contract',{}))==sorted(d['output_contract']))"
```

六条里有任何一条不过，回第 3 步改稿或把状态降成 `partial`，不要只改状态不改稿。
