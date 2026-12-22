#!/usr/bin/env python3
"""Edit plain native text/table/notes slots in an existing .pptx.

Keeps every other OOXML part untouched (masters, layouts, theme, media).
"""
import argparse
import copy
import json
import posixpath
import shutil
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree as ET

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}


def x(e, q):
    return e.xpath(q, namespaces=NS)


def read(z, p):
    return ET.fromstring(z.read(p), parser=ET.XMLParser(resolve_entities=False, no_network=True))


def refs(z, p):
    folder, f = posixpath.split(p)
    rel = posixpath.join(folder, "_rels", f + ".rels")
    if rel not in z.namelist():
        return {}
    return {
        r.get("Id"): (r.get("Type").split("/")[-1], posixpath.normpath(posixpath.join(folder, r.get("Target"))).lstrip("/"))
        for r in read(z, rel)
        if r.get("TargetMode") != "External"
    }


def pages(z):
    p = "ppt/presentation.xml"
    rel = refs(z, p)
    for rid in x(read(z, p), "./p:sldIdLst/p:sldId/@r:id"):
        name = rel[rid][1]
        linked = dict(refs(z, name).values())
        yield name, linked.get("notesSlide"), linked.get("slideLayout")


def slots(root):
    return x(root, "./p:cSld/p:spTree/p:sp | ./p:cSld/p:spTree/p:graphicFrame[.//a:tbl]")


def tag(s):
    t = x(s, "./*/p:cNvPr")[0]
    return t.get("id"), t.get("name")


def note(root):
    items = x(root, './/p:sp[p:nvSpPr/p:nvPr/p:ph[@type="body"]]/p:txBody')
    if len(items) != 1:
        raise ValueError("missing notes body; create notes using the installed office API")
    return items[0]


def inventory(path):
    out = []
    with ZipFile(path) as z:
        for i, (p, n, layout) in enumerate(pages(z), 1):
            items = []
            for s in slots(read(z, p)):
                sid, name = tag(s)
                items.append(
                    dict(
                        id=sid,
                        name=name,
                        placeholder=x(s, ".//p:ph/@idx"),
                        role=x(s, ".//p:ph/@type"),
                        geometry=[dict(a.attrib) for a in x(s, "./p:spPr/a:xfrm/* | ./p:xfrm/*")],
                        paragraphs=["".join(x(a, ".//a:t/text()")) for a in x(s, ".//a:p")],
                        table=[len(x(a, "./a:tc")) for a in x(s, ".//a:tr")],
                    )
                )
            out.append(dict(page=i, part=p, layout=layout, notes=n, slots=items))
    return out


def replace_text(body, value):
    if not isinstance(value, str) or body is None:
        raise ValueError("plain text only")
    if x(body, ".//a:fld | .//a:hlinkClick | .//a:hlinkMouseOver"):
        raise ValueError("protected field or link")
    old = x(body, "./a:p")
    if not old:
        raise ValueError("unsupported empty paragraph list")
    for p in old:
        body.remove(p)
    for j, line in enumerate(value.split("\n")):
        src = old[min(j, len(old) - 1)]
        p = ET.SubElement(body, "{" + NS["a"] + "}p")
        for prop in x(src, "./a:pPr"):
            p.append(copy.deepcopy(prop))
        r = ET.SubElement(p, "{" + NS["a"] + "}r")
        for prop in x(src, "./a:r[1]/a:rPr"):
            r.append(copy.deepcopy(prop))
        ET.SubElement(r, "{" + NS["a"] + "}t").text = line
        for prop in x(src, "./a:endParaRPr"):
            p.append(copy.deepcopy(prop))


def update(s, v):
    tables = x(s, ".//a:tbl")
    if not tables:
        if not x(s, "./p:txBody"):
            raise ValueError("no editable text frame")
        replace_text(x(s, "./p:txBody")[0], v)
        return
    rows = x(tables[0], "./a:tr")
    if not isinstance(v, list) or len(v) != len(rows):
        raise ValueError("table row count")
    for row, values in zip(rows, v):
        cells = x(row, "./a:tc")
        if not isinstance(values, list) or len(values) != len(cells):
            raise ValueError("table column count")
        for c, item in zip(cells, values):
            if set(c.attrib) & {"gridSpan", "rowSpan", "hMerge", "vMerge"}:
                raise ValueError("merged table")
            replace_text(x(c, "./a:txBody")[0], item)


def save_xml(root):
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)


def apply(path, plan, out):
    out = Path(out)
    if out.exists():
        raise FileExistsError(out)
    with ZipFile(path) as z:
        info = list(pages(z))
        if len(info) != len(plan["slides"]):
            raise ValueError("page count mismatch")
        if any(f.startswith("_xmlsignatures/") for f in z.namelist()):
            raise ValueError("signed source")
        changes = {}
        for (p, n, _), action in zip(info, plan["slides"]):
            root = read(z, p)
            for ref, v in action.get("set", {}).items():
                matches = [s for s in slots(root) if tag(s)[0] == str(ref)]
                if len(matches) != 1:
                    raise ValueError(f"{p}: no unique shape id {ref}")
                update(matches[0], v)
            changes[p] = save_xml(root)
            if "note" in action:
                if not n:
                    raise ValueError(f"{p}: no notes part")
                notes = read(z, n)
                replace_text(note(notes), action["note"])
                changes[n] = save_xml(notes)
        with ZipFile(out, "x", compression=ZIP_DEFLATED) as o:
            for f in z.namelist():
                o.writestr(f, changes[f] if f in changes else z.read(f))
    with ZipFile(out) as z:
        if z.testzip() or len(list(pages(z))) != len(info):
            raise ValueError("unreadable result")
        for f in changes:
            read(z, f)


def render(path, folder):
    binary = shutil.which("soffice") or shutil.which("libreoffice")
    if not binary:
        raise RuntimeError("no office renderer; use the available environment renderer")
    folder = Path(folder).resolve()
    folder.mkdir(exist_ok=True, parents=True)
    pdf = folder / (Path(path).stem + ".pdf")
    if pdf.exists():
        raise FileExistsError(pdf)
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run(
            [binary, "-env:UserInstallation=" + Path(profile).as_uri(), "--headless", "--convert-to", "pdf", "--outdir", str(folder), str(Path(path).resolve())],
            check=True,
            timeout=110,
        )
    if not pdf.exists() or not pdf.stat().st_size:
        raise ValueError("PDF not written")
    if shutil.which("pdftoppm"):
        subprocess.run(["pdftoppm", "-scale-to", "1280", "-png", str(pdf), str(folder / "page")], check=True, timeout=90)
    return pdf


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("mode", choices=["inspect", "apply", "render"])
    a.add_argument("source", type=Path)
    a.add_argument("dest", type=Path)
    a.add_argument("--plan", type=Path)
    b = a.parse_args()
    if b.mode == "inspect":
        with b.dest.open("x", encoding="utf8") as f:
            json.dump(inventory(b.source), f, ensure_ascii=False, indent=2)
    elif b.mode == "apply":
        apply(b.source, json.loads(b.plan.read_text(encoding="utf8")), b.dest)
    else:
        print(render(b.source, b.dest))
