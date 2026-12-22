#!/usr/bin/env python3
"""Inspect a real .pptx package: masters, layouts, placeholders, theme, slides.

Uses only zipfile + lxml. It reports facts (geometry, text, fonts, images,
tables, notes) and does not decide whether the deck matches the task.
"""
from __future__ import annotations

import argparse
import posixpath
import struct
import sys
import zipfile
from pathlib import Path

from lxml import etree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}
P, A, R, C = NS["p"], NS["a"], NS["r"], NS["c"]
PARSER = ET.XMLParser(resolve_entities=False, no_network=True, remove_comments=True)

DEFAULT_L, DEFAULT_T = 91440, 45720
TITLE_TYPES = {"title", "ctrTitle"}
TEXT_TYPES = {"title", "ctrTitle", "subTitle", "body", "obj", "tbl", "chart", "pic", "dt", "ftr", "sldNum"}


def read_xml(z, part):
    return ET.fromstring(z.read(part), parser=PARSER)


def q(tag_ns, name):
    return f"{{{tag_ns}}}{name}"


def part_rels(z, part, names):
    folder, fname = posixpath.split(part)
    rel_part = posixpath.join(folder, "_rels", fname + ".rels")
    if rel_part not in names:
        return {}
    root = read_xml(z, rel_part)
    out = {}
    for rel in root:
        if rel.get("TargetMode") == "External":
            continue
        target = rel.get("Target") or ""
        if target.startswith("/"):
            resolved = target.lstrip("/")
        else:
            resolved = posixpath.normpath(posixpath.join(folder, target))
        out[rel.get("Id")] = {"type": (rel.get("Type") or "").split("/")[-1], "target": resolved}
    return out


def find_child(el, ns, name):
    return el.find(q(ns, name)) if el is not None else None


def collect_text(tx_body):
    if tx_body is None:
        return ""
    return "\n".join(p.get("text", "") for p in parse_paragraphs(tx_body))


def _font_of(rpr, def_rpr=None):
    out = {}
    for key, tag in (("latin", "latin"), ("ea", "ea"), ("cs", "cs")):
        for src in (rpr, def_rpr):
            el = find_child(src, A, tag)
            if el is not None and el.get("typeface"):
                out[key] = el.get("typeface")
                break
    for key, attr in (("size_pt", "sz"), ("bold", "b"), ("italic", "i"), ("underline", "u")):
        for src in (rpr, def_rpr):
            if src is not None and src.get(attr) is not None:
                val = src.get(attr)
                if key == "size_pt":
                    try:
                        out[key] = round(int(val) / 100.0, 2)
                    except Exception:
                        pass
                else:
                    out[key] = val in ("1", "true", "on")
                break
    for src in (rpr, def_rpr):
        if src is None:
            continue
        for tag in ("srgbClr", "schemeClr", "sysClr", "prstClr"):
            el = find_child(src, A, tag)
            if el is not None:
                out["color_kind"] = tag
                out["color"] = el.get("val") or el.get("lastClr") or el.get("prst")
                break
        if "color" in out:
            break
    return out


def parse_paragraphs(tx_body):
    paras = []
    for p in tx_body.findall(q(A, "p")):
        ppr = find_child(p, A, "pPr")
        def_rpr = find_child(ppr, A, "defRPr") if ppr is not None else None
        runs = []
        for child in p:
            tag = ET.QName(child).localname
            if tag == "r":
                t = find_child(child, A, "t")
                text = t.text if t is not None else ""
                rpr = find_child(child, A, "rPr")
                runs.append({"text": text, "font": _font_of(rpr, def_rpr)})
            elif tag == "br":
                runs.append({"text": "\n", "font": {}})
            elif tag == "fld":
                t = find_child(child, A, "t")
                runs.append({"text": t.text if t is not None else "", "font": {}, "field": True})
        paras.append(
            {
                "text": "".join(r["text"] for r in runs),
                "runs": runs,
                "alignment": ppr.get("algn") if ppr is not None else None,
                "level": ppr.get("lvl") if ppr is not None else None,
            }
        )
    return paras


def xfrm_box(xfrm):
    if xfrm is None:
        return None
    off = find_child(xfrm, A, "off")
    ext = find_child(xfrm, A, "ext")
    if off is None or ext is None:
        return None
    try:
        return [int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy"))]
    except Exception:
        return None


def shape_xfrm(el):
    tag = ET.QName(el).localname
    if tag == "sp":
        spr = find_child(el, P, "spPr")
        return xfrm_box(find_child(spr, A, "xfrm")) if spr is not None else None
    if tag == "pic":
        spr = find_child(el, P, "spPr")
        return xfrm_box(find_child(spr, A, "xfrm")) if spr is not None else None
    if tag == "graphicFrame":
        return xfrm_box(find_child(el, P, "xfrm"))
    if tag == "grpSp":
        spr = find_child(el, P, "grpSpPr")
        return xfrm_box(find_child(spr, A, "xfrm")) if spr is not None else None
    if tag == "cxnSp":
        spr = find_child(el, P, "spPr")
        return xfrm_box(find_child(spr, A, "xfrm")) if spr is not None else None
    return None


def nv_props(el):
    tag = ET.QName(el).localname
    if tag == "pic":
        nv = find_child(el, P, "nvPicPr")
    elif tag == "graphicFrame":
        nv = find_child(el, P, "nvGraphicFramePr")
    elif tag == "grpSp":
        nv = find_child(el, P, "nvGrpSpPr")
    else:
        nv = find_child(el, P, "nvSpPr")
    cnv = find_child(nv, P, "cNvPr") if nv is not None else None
    ph = None
    if nv is not None:
        nvpr = find_child(nv, P, "nvPr")
        if nvpr is not None:
            ph = find_child(nvpr, P, "ph")
    return {
        "id": cnv.get("id") if cnv is not None else None,
        "name": cnv.get("name") if cnv is not None else None,
        "hidden": cnv.get("hidden") if cnv is not None else None,
        "ph": {"type": (ph.get("type") or "obj"), "idx": (ph.get("idx") or "0")} if ph is not None else None,
    }


def placeholder_catalog(root, parent=None):
    out = {}
    for sp in root.xpath("./p:cSld/p:spTree/p:sp", namespaces=NS):
        info = nv_props(sp)
        ph = info.get("ph")
        if not ph:
            continue
        box = shape_xfrm(sp)
        if box is None and parent:
            for key in (ph["idx"], "type:" + ph["type"]):
                v = parent.get(key)
                if isinstance(v, dict):
                    v = v.get("box_emu")
                if v:
                    box = v
                    break
        out[ph["idx"]] = {"type": ph["type"], "idx": ph["idx"], "name": info.get("name"), "box_emu": box}
        sizes = sp.xpath("./p:txBody//a:rPr/@sz | ./p:txBody//a:defRPr/@sz", namespaces=NS)
        if sizes:
            try:
                out[ph["idx"]]["default_size_pt"] = round(int(sizes[0]) / 100.0, 2)
            except Exception:
                pass
        if box:
            out.setdefault("type:" + ph["type"], box)
    return out


def _image_size(data):
    try:
        from PIL import Image
        import io

        with Image.open(io.BytesIO(data)) as im:
            return im.width, im.height, im.format
    except Exception:
        pass
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack(">II", data[16:24])
            return w, h, "PNG"
        if data[:2] == b"\xff\xd8":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", data[i + 5 : i + 9])
                    return w, h, "JPEG"
                if marker in (0xD8, 0xD9):
                    i += 2
                    continue
                seg_len = struct.unpack(">H", data[i + 2 : i + 4])[0]
                i += 2 + seg_len
        if data[:6] in (b"GIF87a", b"GIF89a"):
            w, h = struct.unpack("<HH", data[6:10])
            return w, h, "GIF"
        if data[:2] == b"BM":
            w, h = struct.unpack("<ii", data[18:26])
            return abs(w), abs(h), "BMP"
    except Exception:
        pass
    return None, None, None


def master_text_styles(mroot):
    out = {}
    for key, path in (
        ("title", "./p:txStyles/p:titleStyle/a:lvl1pPr/a:defRPr/@sz"),
        ("body", "./p:txStyles/p:bodyStyle/a:lvl1pPr/a:defRPr/@sz"),
        ("other", "./p:txStyles/p:otherStyle/a:lvl1pPr/a:defRPr/@sz"),
    ):
        vals = mroot.xpath(path, namespaces=NS)
        if vals:
            try:
                out[key] = round(int(vals[0]) / 100.0, 2)
            except Exception:
                pass
    return out


def _theme_info(theme_root, part):
    out = {"part": part, "major": {}, "minor": {}, "colors": {}}
    fonts = theme_root.xpath("./a:themeElements/a:fontScheme", namespaces=NS)
    if fonts:
        for kind, tag in (("major", "majorFont"), ("minor", "minorFont")):
            node = fonts[0].find(q(A, tag))
            if node is None:
                continue
            for key, sub in (("latin", "latin"), ("ea", "ea"), ("cs", "cs")):
                el = node.find(q(A, sub))
                if el is not None and el.get("typeface"):
                    out[kind][key] = el.get("typeface")
    scheme = theme_root.xpath("./a:themeElements/a:clrScheme", namespaces=NS)
    if scheme:
        for el in scheme[0]:
            name = ET.QName(el).localname
            for sub in el:
                subname = ET.QName(sub).localname
                val = sub.get("val") or sub.get("lastClr")
                if val:
                    out["colors"][name] = {"kind": subname, "value": val}
                    break
    return out


def inspect(path):
    path = Path(path)
    result = {"schema": "pptx-inspect/v1", "path": str(path), "sha256": common.sha256_file(path), "bytes": path.stat().st_size}
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        result["zip_ok"] = z.testzip() is None
        pres = read_xml(z, "ppt/presentation.xml")
        pres_rels = part_rels(z, "ppt/presentation.xml", names)
        sld_sz = pres.find(q(P, "sldSz"))
        slide_w = int(sld_sz.get("cx")) if sld_sz is not None else None
        slide_h = int(sld_sz.get("cy")) if sld_sz is not None else None
        result["slide_size"] = {
            "cx": slide_w,
            "cy": slide_h,
            "inches": [common.emu_to_in(slide_w), common.emu_to_in(slide_h)],
            "ratio": round(slide_w / slide_h, 4) if slide_w and slide_h else None,
        }

        masters = []
        layout_by_part = {}
        master_by_part = {}
        theme = None
        for rel in pres_rels.values():
            if rel["type"] != "slideMaster":
                continue
            mpart = rel["target"]
            mroot = read_xml(z, mpart)
            mrels = part_rels(z, mpart, names)
            mname = mroot.xpath("./p:cSld/@name", namespaces=NS)
            mname = mname[0] if mname else Path(mpart).name
            mph = placeholder_catalog(mroot)
            mstyles = master_text_styles(mroot)
            master = {"part": mpart, "name": mname, "placeholders": _clean_ph(mph), "text_styles": mstyles, "layouts": []}
            master_by_part[mpart] = {"name": mname, "placeholders": mph, "text_styles": mstyles}
            for r2 in mrels.values():
                if r2["type"] == "theme" and theme is None:
                    try:
                        theme = _theme_info(read_xml(z, r2["target"]), r2["target"])
                    except Exception as exc:
                        theme = {"part": r2["target"], "error": str(exc)}
                if r2["type"] == "slideLayout":
                    lpart = r2["target"]
                    lroot = read_xml(z, lpart)
                    lname = lroot.xpath("./p:cSld/@name", namespaces=NS)
                    lname = lname[0] if lname else Path(lpart).name
                    lph = placeholder_catalog(lroot, mph)
                    layout = {"part": lpart, "name": lname, "master": mname, "placeholders": _clean_ph(lph)}
                    master["layouts"].append(layout)
                    layout_by_part[lpart] = layout
            masters.append(master)
        result["masters"] = masters
        result["theme"] = theme or {}

        slides = []
        sld_ids = pres.xpath("./p:sldIdLst/p:sldId", namespaces=NS)
        for index, sld in enumerate(sld_ids, 1):
            rid = sld.get(q(R, "id"))
            rel = pres_rels.get(rid)
            if not rel:
                continue
            spart = rel["target"]
            sroot = read_xml(z, spart)
            srels = part_rels(z, spart, names)
            layout_part = None
            notes_part = None
            for r2 in srels.values():
                if r2["type"] == "slideLayout":
                    layout_part = r2["target"]
                elif r2["type"] == "notesSlide":
                    notes_part = r2["target"]
            layout = layout_by_part.get(layout_part, {})
            master_name = layout.get("master")
            lph_map = {}
            if layout_part:
                lph_map = placeholder_catalog(read_xml(z, layout_part), master_by_part.get(next((m["part"] for m in masters if m["name"] == master_name), ""), {}).get("placeholders"))
            mph_map = {}
            mstyles = {}
            for m in masters:
                if m["name"] == master_name:
                    mph_map = placeholder_catalog(read_xml(z, m["part"]))
                    mstyles = m.get("text_styles") or {}
                    break
            sp_tree = sroot.xpath("./p:cSld/p:spTree", namespaces=NS)
            shapes = []
            fonts = {}
            colors = {}
            if sp_tree:
                _collect_shapes(sp_tree[0], shapes, srels, z, names, layout, lph_map, mph_map, slide_w, slide_h, fonts, colors, None, mstyles)
            notes = _notes_info(z, names, srels, notes_part)
            hidden = sroot.get("show") == "0"
            slides.append(
                {
                    "index": index,
                    "part": spart,
                    "hidden": hidden,
                    "layout": layout.get("name"),
                    "layout_part": layout_part,
                    "master": master_name,
                    "notes": notes,
                    "shapes": shapes,
                    "fonts_used": fonts,
                    "colors_used": colors,
                }
            )
        result["slides"] = slides
        result["slide_count"] = len(slides)

        # summary facts
        all_fonts = {}
        all_colors = {}
        off_slide = []
        aspect_issues = []
        charts = 0
        tables = 0
        pictures = 0
        for s in slides:
            for k, v in s["fonts_used"].items():
                all_fonts[k] = all_fonts.get(k, 0) + v
            for k, v in s["colors_used"].items():
                all_colors[k] = all_colors.get(k, 0) + v
            for sh in s["shapes"]:
                kind = sh.get("kind")
                if kind == "picture":
                    pictures += 1
                    if sh.get("picture", {}).get("aspect_delta", 0) and sh["picture"]["aspect_delta"] > 0.02:
                        aspect_issues.append({"slide": s["index"], "shape": sh.get("name"), "aspect_delta": sh["picture"]["aspect_delta"]})
                elif kind == "table":
                    tables += 1
                elif kind == "chart":
                    charts += 1
                if sh.get("off_slide"):
                    off_slide.append({"slide": s["index"], "shape": sh.get("name"), "id": sh.get("id")})
        result["summary"] = {
            "slide_count": len(slides),
            "master_count": len(masters),
            "layout_count": sum(len(m["layouts"]) for m in masters),
            "fonts_used": all_fonts,
            "colors_used": all_colors,
            "pictures": pictures,
            "tables": tables,
            "charts": charts,
            "off_slide_shapes": off_slide,
            "image_aspect_issues": aspect_issues,
            "slides_with_notes": sum(1 for s in slides if (s.get("notes") or {}).get("text")),
            "hidden_slides": [s["index"] for s in slides if s.get("hidden")],
        }
    return result


def _clean_ph(map_):
    out = {}
    for k, v in map_.items():
        if k.startswith("type:"):
            continue
        out[k] = v
    return out


def _notes_info(z, names, srels, notes_part):
    if not notes_part or notes_part not in names:
        return {"present": False, "part": notes_part, "text": ""}
    root = read_xml(z, notes_part)
    paras = []
    body_text = ""
    for sp in root.xpath("./p:cSld/p:spTree/p:sp", namespaces=NS):
        info = nv_props(sp)
        ph = info.get("ph") or {}
        tx = find_child(sp, P, "txBody")
        text = collect_text(tx)
        if text:
            paras.append({"ph_type": ph.get("type"), "ph_idx": ph.get("idx"), "text": text})
            if ph.get("type") == "body":
                body_text = text
    return {"present": True, "part": notes_part, "text": body_text or "\n".join(p["text"] for p in paras), "parts": paras}


def _apply_transform(box, transform):
    if box is None or transform is None:
        return box
    x, y, cx, cy = box
    ox, oy, ocx, ocy, chx, chy, ch_ox, ch_oy = transform
    sx = ocx / chx if chx else 1.0
    sy = ocy / chy if chy else 1.0
    return [int(ox + (x - ch_ox) * sx), int(oy + (y - ch_oy) * sy), int(cx * sx), int(cy * sy)]


def _collect_shapes(sp_tree, shapes, srels, z, names, layout, lph_map, mph_map, slide_w, slide_h, fonts, colors, transform, master_styles=None):
    for child in sp_tree:
        tag = ET.QName(child).localname
        if tag == "AlternateContent":
            for sub in child:
                _collect_shapes(sub, shapes, srels, z, names, layout, lph_map, mph_map, slide_w, slide_h, fonts, colors, transform, master_styles)
            continue
        if tag not in ("sp", "pic", "graphicFrame", "grpSp", "cxnSp"):
            continue
        info = nv_props(child)
        box = shape_xfrm(child)
        geom_source = "slide"
        ph = info.get("ph")
        if box is None and ph:
            if ph["idx"] in lph_map and lph_map[ph["idx"]].get("box_emu"):
                box = lph_map[ph["idx"]]["box_emu"]
                geom_source = "layout"
            elif ("type:" + ph["type"]) in lph_map and lph_map["type:" + ph["type"]]:
                box = lph_map["type:" + ph["type"]]
                geom_source = "layout"
            elif ph["idx"] in mph_map and mph_map[ph["idx"]].get("box_emu"):
                box = mph_map[ph["idx"]]["box_emu"]
                geom_source = "master"
            elif ("type:" + ph["type"]) in mph_map and mph_map["type:" + ph["type"]]:
                box = mph_map["type:" + ph["type"]]
                geom_source = "master"
        if transform is not None:
            box = _apply_transform(box, transform)
            geom_source = "group"
        off_slide = False
        if box and slide_w and slide_h:
            tol = max(12700, int(slide_w * 0.002))
            off_slide = box[0] < -tol or box[1] < -tol or box[0] + box[2] > slide_w + tol or box[1] + box[3] > slide_h + tol

        sh = {
            "id": info.get("id"),
            "name": info.get("name"),
            "ph": ph,
            "kind": "other",
            "geometry_source": geom_source,
            "box_emu": box,
            "box_in": [common.emu_to_in(v) for v in box] if box else None,
            "off_slide": off_slide,
        }
        if ph:
            for map_ in (lph_map, mph_map):
                v = map_.get(ph["idx"])
                if isinstance(v, dict) and v.get("default_size_pt"):
                    sh["inherited_size_pt"] = v["default_size_pt"]
                    break
            if "inherited_size_pt" not in sh and master_styles:
                t = ph.get("type")
                if t in TITLE_TYPES:
                    v = master_styles.get("title")
                elif t in ("body", "obj", "subTitle"):
                    v = master_styles.get("body")
                else:
                    v = master_styles.get("other")
                if v:
                    sh["inherited_size_pt"] = v

        if tag == "sp":
            tx = find_child(child, P, "txBody")
            paras = parse_paragraphs(tx) if tx is not None else []
            text = "\n".join(p["text"] for p in paras)
            body = {}
            if tx is not None:
                bpr = find_child(tx, A, "bodyPr")
                if bpr is not None:
                    body = {
                        "lIns": bpr.get("lIns"),
                        "tIns": bpr.get("tIns"),
                        "rIns": bpr.get("rIns"),
                        "bIns": bpr.get("bIns"),
                        "anchor": bpr.get("anchor"),
                        "vert": bpr.get("vert"),
                        "wrap": bpr.get("wrap"),
                        "normAutofit": {"fontScale": bpr.xpath("./a:normAutofit/@fontScale", namespaces=NS), "lnSpcReduction": bpr.xpath("./a:normAutofit/@lnSpcReduction", namespaces=NS)} if bpr.xpath("./a:normAutofit", namespaces=NS) else None,
                        "spAutoFit": bool(bpr.xpath("./a:spAutoFit", namespaces=NS)),
                        "noAutofit": bool(bpr.xpath("./a:noAutofit", namespaces=NS)),
                    }
            sh.update({"kind": "text", "paragraphs": paras, "text": text, "body": body, "is_title": bool(ph and ph["type"] in TITLE_TYPES)})
            _record_fonts(paras, fonts, colors)
            if child.xpath(".//a:hlinkClick | .//a:hlinkMouseOver", namespaces=NS):
                sh["links"] = len(child.xpath(".//a:hlinkClick | .//a:hlinkMouseOver", namespaces=NS))
            if child.xpath(".//a:fld", namespaces=NS):
                sh["fields"] = len(child.xpath(".//a:fld", namespaces=NS))
            if child.xpath(".//a:tbl", namespaces=NS):
                pass
        elif tag == "pic":
            pic = {"media": None, "image_px": None, "format": None, "crop": None, "aspect_delta": None, "vector": False}
            blip = child.xpath("./p:blipFill/a:blip", namespaces=NS)
            if blip:
                embed = blip[0].get(q(R, "embed"))
                rel = srels.get(embed)
                if rel:
                    media = rel["target"]
                    pic["media"] = media
                    pic["vector"] = media.lower().endswith((".emf", ".wmf", ".svg"))
                    if media in names:
                        try:
                            data = z.read(media)
                            w, h, fmt = _image_size(data)
                            pic["image_px"] = [w, h] if w else None
                            pic["format"] = fmt
                        except Exception:
                            pass
            src = child.xpath("./p:blipFill/a:srcRect", namespaces=NS)
            crop = {"l": 0.0, "t": 0.0, "r": 0.0, "b": 0.0}
            if src:
                for k in crop:
                    v = src[0].get(k)
                    if v is not None:
                        crop[k] = int(v) / 100000.0
                pic["crop"] = crop
            if box and pic["image_px"]:
                px_w, px_h = pic["image_px"]
                vis_w = px_w * max(0.0, 1 - crop["l"] - crop["r"])
                vis_h = px_h * max(0.0, 1 - crop["t"] - crop["b"])
                if vis_w > 0 and vis_h > 0 and box[3]:
                    shape_aspect = box[2] / box[3]
                    image_aspect = vis_w / vis_h
                    pic["aspect_delta"] = round(abs(shape_aspect - image_aspect) / image_aspect, 4)
            sh.update({"kind": "picture", "picture": pic})
        elif tag == "graphicFrame":
            tbl = child.xpath(".//a:tbl", namespaces=NS)
            chart = child.xpath(".//c:chart", namespaces=NS)
            if tbl:
                rows = []
                for tr in tbl[0].findall(q(A, "tr")):
                    cells = []
                    for tc in tr.findall(q(A, "tc")):
                        tx = find_child(tc, A, "txBody")
                        paras = parse_paragraphs(tx) if tx is not None else []
                        cell_sizes = [r.get("font", {}).get("size_pt") for p in paras for r in p.get("runs") or [] if r.get("font", {}).get("size_pt")]
                        cells.append(
                            {
                                "text": "\n".join(p.get("text", "") for p in paras),
                                "min_size_pt": min(cell_sizes) if cell_sizes else None,
                                "paragraphs": paras,
                                "gridSpan": tc.get("gridSpan"),
                                "rowSpan": tc.get("rowSpan"),
                                "hMerge": tc.get("hMerge"),
                                "vMerge": tc.get("vMerge"),
                            }
                        )
                    rows.append({"height": tr.get("h"), "cells": cells})
                grid = [g.get("w") for g in tbl[0].xpath("./a:tblGrid/a:gridCol", namespaces=NS)]
                sh.update({"kind": "table", "table": {"rows": rows, "cols": len(grid), "col_widths": grid, "row_count": len(rows)}})
            elif chart:
                rid = chart[0].get(q(R, "id"))
                rel = srels.get(rid)
                cpart = rel["target"] if rel else None
                ctype = None
                if cpart and cpart in names:
                    try:
                        croot = read_xml(z, cpart)
                        ctype = [
                            ET.QName(el).localname
                            for el in croot.xpath("./c:chart/c:plotArea/*", namespaces=NS)
                        ]
                    except Exception:
                        pass
                sh.update({"kind": "chart", "chart": {"part": cpart, "chart_types": ctype}})
            else:
                sh.update({"kind": "other", "graphic_type": (child.xpath("./a:graphic/a:graphicData/@uri", namespaces=NS) or [None])[0]})
        elif tag == "grpSp":
            xfrm = child.xpath("./p:grpSpPr/a:xfrm", namespaces=NS)
            ch_off = ch_ext = None
            gbox = box
            if xfrm:
                ch_off = find_child(xfrm[0], A, "chOff")
                ch_ext = find_child(xfrm[0], A, "chExt")
            child_transform = None
            if gbox and ch_off is not None and ch_ext is not None:
                child_transform = (
                    gbox[0],
                    gbox[1],
                    gbox[2],
                    gbox[3],
                    int(ch_ext.get("cx") or 1),
                    int(ch_ext.get("cy") or 1),
                    int(ch_off.get("x") or 0),
                    int(ch_off.get("y") or 0),
                )
            sub_shapes = []
            _collect_shapes(child, sub_shapes, srels, z, names, layout, lph_map, mph_map, slide_w, slide_h, fonts, colors, child_transform, master_styles)
            for sub in sub_shapes:
                shapes.append(sub)
            sh.update({"kind": "group", "children": len(sub_shapes)})
        elif tag == "cxnSp":
            sh.update({"kind": "connector"})
        shapes.append(sh)


def _record_fonts(paras, fonts, colors):
    for p in paras:
        for r in p.get("runs", []):
            f = r.get("font") or {}
            for key in ("latin", "ea", "cs"):
                if f.get(key):
                    fonts[f[key]] = fonts.get(f[key], 0) + 1
            if f.get("color"):
                colors[f["color"]] = colors.get(f["color"], 0) + 1
    # paragraph size / color at line level
    for p in paras:
        for r in p.get("runs", []):
            f = r.get("font") or {}
            if f.get("size_pt"):
                fonts[f"{f['size_pt']}pt"] = fonts.get(f"{f['size_pt']}pt", 0) + 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pptx")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    try:
        data = inspect(args.pptx)
    except Exception as exc:
        print(f"inspect failed: {exc}", file=sys.stderr)
        return 1
    out = Path(args.out) if args.out else Path(args.pptx).with_suffix(".inspect.json")
    common.save_json(out, data)
    s = data["summary"]
    print(
        f"slides={s['slide_count']} masters={s['master_count']} layouts={s['layout_count']} "
        f"pictures={s['pictures']} tables={s['tables']} charts={s['charts']} "
        f"off_slide={len(s['off_slide_shapes'])} aspect_issues={len(s['image_aspect_issues'])}"
    )
    print(f"inspect -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
