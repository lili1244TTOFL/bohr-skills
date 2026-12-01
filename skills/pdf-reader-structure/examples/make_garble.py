#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""造一份「乱码字体」样本：把 PDF 所有字体的 /ToUnicode 改成「每个字符 → U+FFFD」。

用法：
    python examples/make_garble.py --src <源 PDF> --out <乱码 PDF>

原理：字体带 /ToUnicode 时，解析库按 CMap 解码；把 0x20–0x7E 全部映射到 U+FFFD，
文字还能画出来、解码却是替换符——这正是「字体没嵌入/映射坏了」的表现。
不修改内容流，只改字体字典，PDF 结构仍然合法（不破坏偏移）。
"""
from __future__ import annotations

import argparse
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

CMAP = """/CIDInit /ProcSet findresource begin
12 dict begin
begincmap
/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def
/CMapName /Adobe-Identity-UCS def
/CMapType 2 def
1 begincodespacerange
<00> <FF>
endcodespacerange
95 beginbfchar
%s endbfchar
endcmap
CMapName currentdict /CMap defineresource pop
end
end
"""


def garble(src: Path, out: Path) -> int:
    reader = PdfReader(str(src))
    writer = PdfWriter()
    writer.append(reader)
    entries = "".join("<%02X> <FFFD>\n" % c for c in range(0x20, 0x7F))
    cmap = (CMAP % entries).encode("latin-1")
    n = 0
    for page in writer.pages:
        res = page.get("/Resources")
        if not res:
            continue
        fonts = res.get_object().get("/Font")
        if not fonts:
            continue
        for _, ref in fonts.get_object().items():
            f = ref.get_object()
            st = DecodedStreamObject()
            st.set_data(cmap)
            f[NameObject("/ToUnicode")] = writer._add_object(st)
            n += 1
    with out.open("wb") as fh:
        writer.write(fh)
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    n = garble(Path(a.src), Path(a.out))
    print(f"wrote {a.out}：改写 {n} 个字体的 ToUnicode → U+FFFD")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
