"""PDF → 带坐标的文字片段、图像落点与矢量线段。纯标准库，无第三方依赖。

设计约束（见 docs/对比与边界.md 第 4 节）：
- 只认「有文字层」的 PDF。读不出字的页面留给上层记异常类 A02，这里不 OCR。
- 坐标用 PDF 用户空间（y 向上）。上层按 y 降序做阅读顺序。
- 字体映射覆盖三类：/Differences 差异表、/ToUnicode CMap、WinAnsi 基编码。
  映射不到的字记进 undecodable，不猜。
"""

import re
import zlib

# ---------------------------------------------------------------- 字形名 → Unicode

GLYPHS = {
    "space": " ", "exclam": "!", "quotedbl": '"', "numbersign": "#", "dollar": "$",
    "percent": "%", "ampersand": "&", "quotesingle": "'", "quoteright": "\u2019",
    "quoteleft": "\u2018", "parenleft": "(", "parenright": ")", "asterisk": "*",
    "plus": "+", "comma": ",", "hyphen": "-", "minus": "\u2212", "period": ".",
    "slash": "/", "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9", "colon": ":",
    "semicolon": ";", "less": "<", "equal": "=", "greater": ">", "question": "?",
    "at": "@", "bracketleft": "[", "backslash": "\\", "bracketright": "]",
    "asciicircum": "^", "underscore": "_", "grave": "`", "braceleft": "{", "bar": "|",
    "braceright": "}", "asciitilde": "~", "endash": "\u2013", "emdash": "\u2014",
    "bullet": "\u2022", "dagger": "\u2020", "daggerdbl": "\u2021",
    "quotedblleft": "\u201c", "quotedblright": "\u201d", "ellipsis": "\u2026",
    "fi": "fi", "fl": "fl", "ff": "ff", "ffi": "ffi", "ffl": "ffl",
    "plusminus": "\u00b1", "multiply": "\u00d7", "divide": "\u00f7",
    "degree": "\u00b0", "periodcentered": "\u00b7", "lessequal": "\u2264",
    "greaterequal": "\u2265", "notequal": "\u2260", "approxequal": "\u2248",
    "infinity": "\u221e", "summation": "\u2211", "product": "\u220f",
    "radical": "\u221a", "integral": "\u222b", "partialdiff": "\u2202",
    "alpha": "\u03b1", "beta": "\u03b2", "gamma": "\u03b3", "delta": "\u03b4",
    "epsilon": "\u03b5", "epsilon1": "\u03f5", "zeta": "\u03b6", "eta": "\u03b7",
    "theta": "\u03b8", "theta1": "\u03d1", "iota": "\u03b9", "kappa": "\u03ba",
    "lambda": "\u03bb", "mu": "\u03bc", "nu": "\u03bd", "xi": "\u03be",
    "omicron": "\u03bf", "pi": "\u03c0", "pi1": "\u03d6", "rho": "\u03c1",
    "rho1": "\u03f1", "sigma": "\u03c3", "sigma1": "\u03c2", "tau": "\u03c4",
    "upsilon": "\u03c5", "phi": "\u03c6", "phi1": "\u03d5", "chi": "\u03c7",
    "psi": "\u03c8", "omega": "\u03c9",
    "Alpha": "\u0391", "Beta": "\u0392", "Gamma": "\u0393", "Delta": "\u0394",
    "Epsilon": "\u0395", "Zeta": "\u0396", "Eta": "\u0397", "Theta": "\u0398",
    "Iota": "\u0399", "Kappa": "\u039a", "Lambda": "\u039b", "Mu": "\u039c",
    "Nu": "\u039d", "Xi": "\u039e", "Omicron": "\u039f", "Pi": "\u03a0",
    "Rho": "\u03a1", "Sigma": "\u03a3", "Tau": "\u03a4", "Upsilon": "\u03a5",
    "Phi": "\u03a6", "Chi": "\u03a7", "Psi": "\u03a8", "Omega": "\u03a9",
}
for _c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz":
    GLYPHS.setdefault(_c, _c)


def _glyph_to_unicode(name):
    """字形名 → 字符；uniXXXX / uXXXX 形式按码点解。"""
    if name in GLYPHS:
        return GLYPHS[name]
    m = re.fullmatch(r"uni([0-9A-Fa-f]{4})", name)
    if m:
        return chr(int(m.group(1), 16))
    m = re.fullmatch(r"u([0-9A-Fa-f]{4,6})", name)
    if m:
        return chr(int(m.group(1), 16))
    return None


# ---------------------------------------------------------------- 对象扫描

OBJ_RE = re.compile(rb"(\d+)\s+(\d+)\s+obj\b")
REF_RE = re.compile(rb"(\d+)\s+(\d+)\s+R\b")


def _skip_ws(data, i):
    n = len(data)
    while i < n and data[i] in b"\x00\t\n\x0c\r ":
        i += 1
    return i


def _match_brace(data, i, open_ch, close_ch):
    """data[i] == open_ch，返回匹配的 close_ch 下标；不配平返回 -1。"""
    depth = 0
    n = len(data)
    while i < n:
        ch = data[i:i + 1]
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i
        elif ch == b"(" and open_ch == b"<":
            pass
        i += 1
    return -1


class RawObj(object):
    __slots__ = ("num", "body", "stream")

    def __init__(self, num, body, stream):
        self.num = num
        self.body = body
        self.stream = stream


def scan_objects(data):
    """扫出所有 `N 0 obj ... endobj`。只用于非对象流 PDF；对象流 PDF 交给上层兜底。"""
    objs = {}
    for m in OBJ_RE.finditer(data):
        num = int(m.group(1))
        start = m.end()
        body_end = start
        stream = None
        lm = re.search(rb"/Length\s+(\d+)", data[start:start + 2000])
        s_idx = data.find(b"stream", start)
        e_obj = data.find(b"endobj", start)
        if s_idx != -1 and (e_obj == -1 or s_idx < e_obj):
            body_end = s_idx
            j = s_idx + len(b"stream")
            if data[j:j + 2] == b"\r\n":
                j += 2
            elif data[j:j + 1] in (b"\n", b"\r"):
                j += 1
            length = None
            if lm is not None:
                length = int(lm.group(1))
            if length is not None and j + length <= len(data):
                stream = data[j:j + length]
                end = j + length
            else:
                end = data.find(b"endstream", j)
                stream = data[j:end] if end != -1 else b""
            e_obj = data.find(b"endobj", end if end != -1 else j)
        if e_obj == -1:
            e_obj = len(data)
        if stream is None:
            body_end = e_obj
        body = data[start:body_end].strip()
        objs[num] = RawObj(num, body, stream)
    return objs


def _decode_stream(obj, warnings):
    raw = obj.stream or b""
    head = obj.body
    if b"/FlateDecode" in head:
        try:
            return zlib.decompress(raw)
        except Exception:
            try:
                return zlib.decompressobj().decompress(raw)
            except Exception as exc:  # 解码失败不猜内容
                warnings.append("obj %d FlateDecode 解码失败: %s" % (obj.num, exc))
                return b""
    if b"/ASCIIHexDecode" in head:
        hexs = re.sub(rb"[^0-9A-Fa-f]", b"", raw)
        if len(hexs) % 2:
            hexs += b"0"
        return bytes.fromhex(hexs.decode("ascii"))
    return raw


def _ref(body):
    m = REF_RE.search(body)
    return int(m.group(1)) if m else None


def _dict_slice(body, key):
    """取 /Key 之后那段（到同层配平），返回 bytes；没有返回 None。"""
    m = re.search(re.escape(b"/" + key) + rb"\s*", body)
    if not m:
        return None
    i = m.end()
    if i < len(body) and body[i:i + 1] == b"<":
        j = _match_brace(body, i, b"<", b">")
        return body[i:j + 1] if j != -1 else None
    if i < len(body) and body[i:i + 1] == b"[":
        j = _match_brace(body, i, b"[", b"]")
        return body[i:j + 1] if j != -1 else None
    if i < len(body) and body[i:i + 1] == b"/":
        m2 = re.match(rb"/[^\s/\[\]<>()]+", body[i:])
        return m2.group(0) if m2 else b""
    j = i
    while j < len(body) and body[j:j + 1] not in b"/[]>":
        j += 1
    return body[i:j].strip()


# ---------------------------------------------------------------- 字体

class Font(object):
    def __init__(self, name, subtype, basefont, diffs, tounicode, twobyte, ucs2=False):
        self.name = name
        self.subtype = subtype
        self.basefont = basefont
        self.diffs = diffs          # {code: glyph_name}
        self.tounicode = tounicode  # {code(int): str}
        self.twobyte = twobyte      # Type0 用双字节码
        self.ucs2 = ucs2            # 预定义 CMap /UniGB-UCS2-H、/Uni*-UTF16-*：双字节即 UCS-2

    def as_dict(self):
        return {
            "name": self.name,
            "subtype": self.subtype,
            "basefont": self.basefont,
            "differences": {"%d" % k: v for k, v in sorted(self.diffs.items())},
            "tounicode_codes": len(self.tounicode),
            "twobyte": self.twobyte,
            "ucs2": self.ucs2,
        }

    def decode(self, raw):
        out = []
        bad = []
        trace = []
        if self.twobyte:
            for i in range(0, len(raw) - 1, 2):
                code = (raw[i] << 8) | raw[i + 1]
                ch = self.tounicode.get(code)
                if ch is None and self.ucs2:
                    ch = chr(code) if code >= 0x20 else None
                if ch is None:
                    bad.append("0x%04X" % code)
                else:
                    out.append(ch)
                    if self.tounicode:
                        trace.append([ch, code, "tounicode"])
            return "".join(out), bad, trace
        for b in raw:
            if b in self.diffs:
                name = self.diffs[b]
                ch = _glyph_to_unicode(name)
                if ch is None:
                    bad.append("%d/%s" % (b, name))
                else:
                    out.append(ch)
                    trace.append([ch, b, name])
            else:
                ch = self.tounicode.get(b)
                if ch is None:
                    ch = bytes([b]).decode("cp1252", "replace")
                    if ch == "\ufffd":
                        bad.append("0x%02X" % b)
                    out.append(ch)
                else:
                    out.append(ch)
                    trace.append([ch, b, "tounicode"])
        return "".join(out), bad, trace


def _parse_cmap(text):
    """极简 ToUnicode：bfchar 与 bfrange。"""
    table = {}
    for m in re.finditer(rb"beginbfchar(.*?)endbfchar", text, re.S):
        for pair in re.finditer(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", m.group(1)):
            src = int(pair.group(1), 16)
            dst = bytes.fromhex(pair.group(2).decode("ascii"))
            table[src] = dst.decode("utf-16-be", "replace")
    for m in re.finditer(rb"beginbfrange(.*?)endbfrange", text, re.S):
        for trip in re.finditer(
            rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(?:<([0-9A-Fa-f]+)>|\[(.*?)\])",
            m.group(1), re.S,
        ):
            lo = int(trip.group(1), 16)
            hi = int(trip.group(2), 16)
            if trip.group(3):
                base = bytes.fromhex(trip.group(3).decode("ascii"))
                start = int.from_bytes(base, "big")
                for k in range(hi - lo + 1):
                    val = start + k
                    table[lo + k] = val.to_bytes(len(base), "big").decode("utf-16-be", "replace")
            elif trip.group(4):
                items = re.findall(rb"<([0-9A-Fa-f]+)>", trip.group(4))
                for k, item in enumerate(items):
                    table[lo + k] = bytes.fromhex(item.decode("ascii")).decode("utf-16-be", "replace")
    return table


def _build_fonts(objs, fontdict_body, warnings):
    """fontdict_body: `<< /F1 3 0 R /F2 4 0 R >>` 形式。"""
    fonts = {}
    for m in re.finditer(rb"/([^\s/<>\[\]]+)\s+(\d+)\s+0\s+R", fontdict_body or b""):
        res_name = m.group(1).decode("latin-1")
        obj = objs.get(int(m.group(2)))
        if obj is None:
            warnings.append("字体对象 %s 缺失" % m.group(2).decode())
            continue
        body = obj.body
        basefont = (_dict_slice(body, b"BaseFont") or b"").decode("latin-1").lstrip("/")
        subtype = (_dict_slice(body, b"Subtype") or b"").decode("latin-1").lstrip("/")
        twobyte = subtype == "Type0"
        diffs = {}
        enc = _dict_slice(body, b"Encoding")
        if enc and enc.startswith(b"<<"):
            d = _dict_slice(enc, b"Differences")
            if d:
                code = None
                for it in re.findall(rb"/[^\s/\[\]()<>]+|-?\d+|\[|\]", d):
                    tok = it.decode("latin-1")
                    if tok.lstrip("-").isdigit():
                        code = int(tok)
                    elif tok.startswith("/"):
                        if code is not None:
                            diffs[code] = tok[1:]
                            code += 1
        enc_name = (enc or b"").decode("latin-1")
        ucs2 = twobyte and ("UCS2" in enc_name.upper() or "UTF16" in enc_name.upper())
        tounicode = {}
        tu = _dict_slice(body, b"ToUnicode")
        tu_ref = _ref(tu or b"")
        if tu_ref and tu_ref in objs:
            tounicode = _parse_cmap(_decode_stream(objs[tu_ref], warnings))
        fonts[res_name] = Font(res_name, subtype, basefont, diffs, tounicode, twobyte, ucs2)
    return fonts


# ---------------------------------------------------------------- 内容流

TOKEN_RE = re.compile(
    rb"(?P<num>[+-]?(?:\d+\.?\d*|\.\d+))"
    rb"|(?P<name>/[^\s/<>\[\](){}%]*)"
    rb"|(?P<str>\((?:\\[\s\S]|[^\\()])*\))"
    rb"|(?P<hex><[0-9A-Fa-f\s]*>)"
    rb"|(?P<arrstart>\[)"
    rb"|(?P<arrend>\])"
    rb"|(?P<op>[A-Za-z'\"*][A-Za-z0-9'\"*]*)"
    rb"|(?P<ws>\s+)"
    rb"|(?P<comment>%[^\r\n]*)"
)


def _mul(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return [
        a1 * a2 + b1 * c2, a1 * b2 + b1 * d2,
        c1 * a2 + d1 * c2, c1 * b2 + d1 * d2,
        e1 * a2 + f1 * c2 + e2, e1 * b2 + f1 * d2 + f2,
    ]


def _apply(m, x, y):
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def _unescape_string(tok):
    body = tok[1:-1]
    out = bytearray()
    i = 0
    while i < len(body):
        ch = body[i:i + 1]
        if ch == b"\\":
            nxt = body[i + 1:i + 2]
            if nxt in (b"n", b"r", b"t", b"b", b"f", b"(", b")", b"\\"):
                out += {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b",
                        b"f": b"\f", b"(": b"(", b")": b")", b"\\": b"\\"}[nxt]
                i += 2
                continue
            m = re.match(rb"\\([0-7]{1,3})", body[i:])
            if m:
                out.append(int(m.group(1), 8) & 0xFF)
                i += 1 + len(m.group(1))
                continue
            i += 2
            continue
        out += ch
        i += 1
    return bytes(out)


class PageContent(object):
    def __init__(self, index):
        self.index = index
        self.runs = []
        self.images = []
        self.segments = []
        self.undecodable = []
        self.text_chars = 0


def parse_content(data, page, fonts, xobjects, warnings):
    """解释内容流：出文字片段、图像落点、矢量线段。"""
    ctm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    stack = []
    tm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    tlm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    leading = 0.0
    font = None
    size = 10.0
    operands = []
    seq = 0
    path = []          # [(x0,y0,x1,y1)] 设备坐标
    cur = None
    for m in TOKEN_RE.finditer(data):
        kind = m.lastgroup
        tok = m.group(kind)
        if kind in ("ws", "comment"):
            continue
        if kind == "num":
            operands.append(("num", float(tok)))
            continue
        if kind == "name":
            operands.append(("name", tok[1:].decode("latin-1")))
            continue
        if kind == "str":
            operands.append(("str", _unescape_string(tok)))
            continue
        if kind == "hex":
            hexs = re.sub(rb"[^0-9A-Fa-f]", b"", tok)
            if len(hexs) % 2:
                hexs += b"0"
            operands.append(("str", bytes.fromhex(hexs.decode("ascii"))))
            continue
        if kind == "arrstart":
            operands.append(("[", None))
            continue
        if kind == "arrend":
            # 折叠成 TJ 数组
            arr = []
            while operands and operands[-1][0] != "[":
                arr.append(operands.pop())
            if operands and operands[-1][0] == "[":
                operands.pop()
            arr.reverse()
            operands.append(("array", arr))
            continue
        if kind != "op":
            continue
        op = tok.decode("latin-1")
        nums = [v for k, v in operands if k == "num"]
        if op == "q":
            stack.append(list(ctm))
        elif op == "Q":
            if stack:
                ctm = stack.pop()
        elif op == "cm" and len(nums) >= 6:
            ctm = _mul([nums[-6], nums[-5], nums[-4], nums[-3], nums[-2], nums[-1]], ctm)
        elif op == "BT":
            tm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
            tlm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
        elif op == "Tf":
            names = [v for k, v in operands if k == "name"]
            if names:
                font = fonts.get(names[-1])
            if nums:
                size = nums[-1]
        elif op == "TL" and nums:
            leading = nums[-1]
        elif op == "Td" and len(nums) >= 2:
            tlm = _mul([1, 0, 0, 1, nums[-2], nums[-1]], tlm)
            tm = list(tlm)
        elif op == "TD" and len(nums) >= 2:
            leading = -nums[-1]
            tlm = _mul([1, 0, 0, 1, nums[-2], nums[-1]], tlm)
            tm = list(tlm)
        elif op == "Tm" and len(nums) >= 6:
            tlm = [nums[-6], nums[-5], nums[-4], nums[-3], nums[-2], nums[-1]]
            tm = list(tlm)
        elif op == "T*":
            tlm = _mul([1, 0, 0, 1, 0, -leading], tlm)
            tm = list(tlm)
        elif op in ("Tj", "TJ", "'", '"'):
            if op in ("'", '"'):
                tlm = _mul([1, 0, 0, 1, 0, -leading], tlm)
                tm = list(tlm)
            pieces = []
            for k, v in operands:
                if k == "str":
                    pieces.append(("s", v))
                elif k == "array":
                    for kk, vv in v:
                        if kk == "str":
                            pieces.append(("s", vv))
                        elif kk == "num":
                            pieces.append(("n", vv))
            text = []
            glyphs = []
            for kind2, val in pieces:
                if kind2 == "s" and font is not None:
                    dec, bad, trace = font.decode(val)
                    text.append(dec)
                    glyphs.extend(trace)
                    for b in bad:
                        if b not in page.undecodable:
                            page.undecodable.append("%s:%s" % (font.name, b))
            shown = "".join(text)
            if shown:
                m2 = _mul(tm, ctm)
                x, y = _apply(m2, 0.0, 0.0)
                scale = (m2[0] ** 2 + m2[1] ** 2) ** 0.5 or 1.0
                page.runs.append({
                    "seq": len(page.runs),
                    "x": round(x, 2),
                    "y": round(y, 2),
                    "size": round(size * scale, 2),
                    "font": font.name if font else "?",
                    "text": shown,
                    "glyphs": glyphs,
                })
                page.text_chars += len(shown)
                seq += 1
        elif op == "Do":
            names = [v for k, v in operands if k == "name"]
            if names and names[-1] in xobjects:
                xo = xobjects[names[-1]]
                if xo.get("image"):
                    x0, y0 = _apply(ctm, 0.0, 0.0)
                    x1, y1 = _apply(ctm, 1.0, 1.0)
                    page.images.append({
                        "name": names[-1],
                        "bbox": [round(min(x0, x1), 2), round(min(y0, y1), 2),
                                 round(max(x0, x1), 2), round(max(y0, y1), 2)],
                        "pixel": [xo.get("width"), xo.get("height")],
                    })
        elif op in ("m", "l") and len(nums) >= 2:
            p = _apply(ctm, nums[-2], nums[-1])
            if op == "m" or cur is None:
                cur = p
            else:
                path.append((cur[0], cur[1], p[0], p[1]))
                cur = p
        elif op == "re" and len(nums) >= 4:
            x, y, w, h = nums[-4:]
            pts = [_apply(ctm, x, y), _apply(ctm, x + w, y),
                   _apply(ctm, x + w, y + h), _apply(ctm, x, y + h)]
            for i in range(4):
                a, b = pts[i], pts[(i + 1) % 4]
                path.append((a[0], a[1], b[0], b[1]))
        elif op in ("S", "s", "f", "F", "f*", "B", "b"):
            for seg in path:
                page.segments.append({
                    "x1": round(seg[0], 2), "y1": round(seg[1], 2),
                    "x2": round(seg[2], 2), "y2": round(seg[3], 2),
                })
            path = []
            cur = None
        elif op == "n":
            path = []
            cur = None
        operands = []
    return page


# ---------------------------------------------------------------- 文档

def load(path):
    """读一份 PDF：返回 {backend, warnings, pages[{...}]}。"""
    data = open(path, "rb").read()
    warnings = []
    doc = {"backend": "builtin", "warnings": warnings, "pages": [], "pdf_bytes": len(data)}
    if not data.startswith(b"%PDF"):
        warnings.append("文件头不是 %PDF")
    objs = scan_objects(data)
    doc["objects"] = len(objs)
    if not objs:
        warnings.append("未扫到对象：可能是对象流 PDF，本解析器不支持")
        return doc
    if b"/Encrypt" in data:
        doc["encrypted"] = True

    # 页面顺序：Catalog → Pages → Kids
    page_nums = []
    catalog = None
    for num, obj in objs.items():
        if b"/Catalog" in obj.body:
            catalog = obj
            break
    if catalog is not None:
        pages_ref = _ref(_dict_slice(catalog.body, b"Pages") or b"")
        if pages_ref and pages_ref in objs:
            page_nums = _walk_pages(objs, pages_ref, warnings, set())
    if not page_nums:
        page_nums = sorted(n for n, o in objs.items() if b"/Type" in o.body and b"/Page" in o.body)
        warnings.append("按 /Type /Page 扫页，共 %d 页" % len(page_nums))

    for idx, pnum in enumerate(page_nums):
        obj = objs.get(pnum)
        if obj is None:
            warnings.append("页对象 %d 缺失" % pnum)
            continue
        page = PageContent(idx + 1)
        mediabox = _dict_slice(obj.body, b"MediaBox")
        nums = [float(x) for x in re.findall(rb"-?\d+\.?\d*", mediabox or b"")]
        page.mediabox = nums if len(nums) >= 4 else [0, 0, 595, 842]
        res = _dict_slice(obj.body, b"Resources")
        font_body = _dict_slice(obj.body, b"Font") if res else None
        if font_body is None and res:
            font_body = None
        if res and res.startswith(b"<<") and font_body is None:
            font_body = _dict_slice(res, b"Font")
        fonts = _build_fonts(objs, font_body or b"", warnings)
        page.fonts = {k: v.as_dict() for k, v in fonts.items()}
        xobjects = {}
        xo_body = _dict_slice(res, b"XObject") if res else None
        for m in re.finditer(rb"/([^\s/<>\[\]]+)\s+(\d+)\s+0\s+R", xo_body or b""):
            sub = objs.get(int(m.group(2)))
            if sub is None:
                continue
            xobjects[m.group(1).decode("latin-1")] = {
                "image": b"/Image" in sub.body,
                "width": _int_key(sub.body, b"Width"),
                "height": _int_key(sub.body, b"Height"),
            }
        contents = _dict_slice(obj.body, b"Contents")
        stream_data = []
        refs = [int(r) for r in re.findall(rb"(\d+)\s+0\s+R", contents or b"")]
        if refs:
            for r in refs:
                if r in objs:
                    stream_data.append(_decode_stream(objs[r], warnings))
        else:
            stream_data.append(_decode_stream(obj, warnings))
        parse_content(b"\n".join(stream_data), page, fonts, xobjects, warnings)
        doc["pages"].append({
            "number": page.index,
            "mediabox": page.mediabox,
            "runs": page.runs,
            "images": page.images,
            "declared": {k: dict(v) for k, v in xobjects.items()},
            "segments": page.segments,
            "text_chars": page.text_chars,
            "undecodable": page.undecodable,
            "fonts": page.fonts,
        })
    return doc


def _walk_pages(objs, num, warnings, seen):
    if num in seen:
        return []
    seen.add(num)
    obj = objs.get(num)
    if obj is None:
        return []
    if b"/Type" in obj.body and re.search(rb"/Type\s*/Page\b", obj.body):
        return [num]
    kids = _dict_slice(obj.body, b"Kids")
    out = []
    for m in re.finditer(rb"(\d+)\s+0\s+R", kids or b""):
        out.extend(_walk_pages(objs, int(m.group(1)), warnings, seen))
    return out


def _int_key(body, key):
    v = _dict_slice(body, key)
    if not v:
        return None
    m = re.search(rb"-?\d+", v)
    return int(m.group(0)) if m else None
