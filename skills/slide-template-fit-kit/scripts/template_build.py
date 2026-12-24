#!/usr/bin/env python3
"""Build a deck on a real template, or migrate an existing deck to it.

Uses python-pptx. Text stays native, tables stay native, pictures are added
from their original bytes, notes are copied. Local charts and vector groups
stay editable. Unresolved dependencies are reported per object.
"""
from __future__ import annotations

import argparse
import copy
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}


def _pptx():
    from pptx import Presentation
    from pptx.util import Inches, Emu

    return Presentation, Inches, Emu


def _ph_type(ph):
    try:
        return str(ph.placeholder_format.type).split(" ")[0]
    except Exception:
        return ""


def _ph_idx(ph):
    try:
        return str(ph.placeholder_format.idx)
    except Exception:
        return None


def _layout_catalog(prs):
    out = []
    for mi, master in enumerate(prs.slide_masters):
        for li, layout in enumerate(master.slide_layouts):
            out.append({"master": mi, "index": li, "name": layout.name, "layout": layout})
    return out


def _find_layout(prs, name):
    catalog = _layout_catalog(prs)
    for item in catalog:
        if item["name"] == name:
            return item["layout"]
    lowered = [item for item in catalog if item["name"].strip().lower() == str(name).strip().lower()]
    if lowered:
        return lowered[0]["layout"]
    raise ValueError(f"layout not found in template: {name!r}; available: {[i['name'] for i in catalog]}")


def _remove_all_slides(prs):
    sld_id_lst = prs.slides._sldIdLst
    for sld_id in list(sld_id_lst):
        rid = sld_id.get(f"{{{NS['r']}}}id")
        prs.part.drop_rel(rid)
        sld_id_lst.remove(sld_id)


def _clear_placeholders(slide, keep_indices=()):
    keep = set(str(x) for x in keep_indices)
    for shape in list(slide.placeholders):
        idx = _ph_idx(shape)
        if idx in keep:
            continue
        # placeholders are kept for template inheritance; no clearing needed


def _fill_text_frame(tf, value):
    if value is None:
        return
    tf.word_wrap = True
    if isinstance(value, str):
        blocks = [{"text": line} for line in value.split("\n")]
    elif isinstance(value, list):
        blocks = []
        for item in value:
            if isinstance(item, dict):
                blocks.append(item)
            else:
                blocks.append({"text": str(item)})
    else:
        blocks.append({"text": str(value)})
    # clear existing paragraphs
    for p in list(tf.paragraphs)[1:]:
        p._p.getparent().remove(p._p)
    tf.paragraphs[0].text = ""
    for i, block in enumerate(blocks):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = str(block.get("text", ""))
        if block.get("level") is not None:
            p.level = int(block["level"])
        if block.get("bold"):
            for run in p.runs:
                run.font.bold = True
        if block.get("size_pt"):
            for run in p.runs:
                run.font.size = _pt(block["size_pt"])


def _pt(value):
    from pptx.util import Pt

    return Pt(float(value))


def _placeholder_maps(slide):
    by_idx = {}
    by_type = {}
    for ph in slide.placeholders:
        idx = _ph_idx(ph)
        if idx is not None:
            by_idx[idx] = ph
        by_type.setdefault(_ph_type(ph), ph)
    return by_idx, by_type


def _title_ph(slide):
    by_idx, by_type = _placeholder_maps(slide)
    for key in ("TITLE", "CENTER_TITLE"):
        if key in by_type:
            return by_type[key]
    return None


def _body_ph(slide, by_idx, body_idx=None):
    if body_idx is not None and str(body_idx) in by_idx:
        return by_idx[str(body_idx)]
    _, by_type = _placeholder_maps(slide)
    for key in ("BODY", "OBJECT", "SUBTITLE"):
        if key in by_type:
            ph = by_type[key]
            if _ph_type(ph) in ("TITLE", "CENTER_TITLE"):
                continue
            return ph
    return None


def _image_size_of(img):
    from PIL import Image

    if hasattr(img, "seek"):
        img.seek(0)
    with Image.open(img) as im:
        size = im.size
    if hasattr(img, "seek"):
        img.seek(0)
    return size


def _contained_rect(img, left, top, width, height):
    iw, ih = _image_size_of(img)
    if not iw or not ih:
        return left, top, width, height
    img_ratio = iw / ih
    box_ratio = width / height if height else img_ratio
    if img_ratio > box_ratio:
        w = width
        h = int(round(width / img_ratio))
        x = left
        y = top + (height - h) / 2
    else:
        h = height
        w = int(round(height * img_ratio))
        x = left + (width - w) / 2
        y = top
    return int(x), int(y), int(w), int(h)


def _add_picture(slide, img, left, top, width, height, fit="contain", name=None):
    if hasattr(img, "seek"):
        img.seek(0)
    source = img if hasattr(img, "seek") else str(img)
    if fit == "cover":
        iw, ih = _image_size_of(img)
        if hasattr(img, "seek"):
            img.seek(0)
        img_ratio = iw / ih if ih else 1.0
        box_ratio = width / height if height else img_ratio
        pic = slide.shapes.add_picture(source, left, top, width, height)
        if img_ratio > box_ratio:
            crop = (1 - box_ratio / img_ratio) / 2
            pic.crop_left = crop
            pic.crop_right = crop
        elif img_ratio < box_ratio:
            crop = (1 - img_ratio / box_ratio) / 2
            pic.crop_top = crop
            pic.crop_bottom = crop
        if name:
            pic.name = name
        return pic
    x, y, w, h = _contained_rect(img, left, top, width, height)
    if hasattr(img, "seek"):
        img.seek(0)
    pic = slide.shapes.add_picture(source, x, y, w, h)
    if name:
        pic.name = name
    return pic


def _add_image_to_placeholder(slide, ph, img_path, fit="contain", name=None):
    try:
        if _ph_type(ph) == "PICTURE":
            pic = ph.insert_picture(img_path)
            if fit != "cover":
                # insert_picture crops to fill the placeholder; reset to a contained, uncropped placement.
                for attr in ("crop_left", "crop_right", "crop_top", "crop_bottom"):
                    try:
                        setattr(pic, attr, 0.0)
                    except Exception:
                        pass
                x, y, w, h = _contained_rect(img_path, ph.left, ph.top, ph.width, ph.height)
                pic.left, pic.top, pic.width, pic.height = x, y, w, h
            if name:
                pic.name = name
            return pic
    except Exception:
        pass
    return _add_picture(slide, img_path, ph.left, ph.top, ph.width, ph.height, fit=fit, name=name)


def _apply_placeholder_spec(slide, spec, report, source_slide=None):
    by_idx, by_type = _placeholder_maps(slide)
    src_by_idx = src_by_type = {}
    if source_slide is not None:
        src_by_idx, src_by_type = _placeholder_maps(source_slide)
    placed = 0

    # explicit placeholder text overrides win
    for key, value in (spec.get("placeholders") or {}).items():
        ph = by_idx.get(str(key))
        if ph is None:
            report["warnings"].append(f"placeholder idx {key} not present in layout")
            continue
        _fill_text_frame(ph.text_frame, value)
        placed += 1

    if spec.get("title") is not None:
        ph = _title_ph(slide)
        if ph is None:
            report["warnings"].append("layout has no title placeholder for spec.title")
        else:
            _fill_text_frame(ph.text_frame, spec["title"])
            placed += 1

    if spec.get("body") is not None:
        ph_body = _body_ph(slide, by_idx, spec.get("body_idx"))
        if ph_body is None:
            report["warnings"].append("layout has no body placeholder for spec.body")
        else:
            _fill_text_frame(ph_body.text_frame, spec["body"])
            placed += 1

    if source_slide is not None:
        # copy text from matching placeholders when not overridden
        overrides = set(str(k) for k in (spec.get("placeholders") or {}).keys())
        body_override_idx = None
        if spec.get("body") is not None:
            body_ph = _body_ph(slide, by_idx, spec.get("body_idx"))
            body_override_idx = _ph_idx(body_ph) if body_ph is not None else None
        # Consume a source once. A two-column layout must not duplicate one body.
        def role(ph):
            k=_ph_type(ph)
            if k in ('TITLE','CENTER_TITLE'):return 'title'
            if k in ('BODY','OBJECT'):return 'body'
            return k
        consumed=set()
        report['text_mapping']=[]
        wanted={k:p for k,p in src_by_idx.items() if p.has_text_frame and p.text.strip()
                and role(p) not in ('DATE','FOOTER','SLIDE_NUMBER','HDR')}
        explicit={str(k):[str(v) for v in (values if isinstance(values,list) else [values])]
                  for k,values in spec.get('source_slots',{}).items()}
        if not set(explicit)<=set(by_idx):raise ValueError('unknown destination placeholder')
        pool=[v for values in explicit.values() for v in values]
        if len(set(pool))!=len(pool) or not set(pool)<=set(wanted):
            raise ValueError('source_slots must reference unique populated source slots')
        for idx,tph in by_idx.items():
            if not tph.has_text_frame:continue
            candidates=[k for k,ph in wanted.items() if k not in consumed and k not in pool and role(ph)==role(tph)]
            if idx in explicit:
                take=explicit[idx]
            elif idx in candidates:take=[idx]
            else:take=candidates[:1]
            if not take:continue
            consumed.update(take)
            override=(idx in overrides or (spec.get('title') is not None and role(tph)=='title')
                      or idx==body_override_idx)
            if override and idx in explicit:raise ValueError('slot cannot be both mapped and rewritten')
            report['text_mapping'].append(dict(source=take,target=idx,rewritten=override))
            if override:continue
            blocks=[{'text':p.text,'level':p.level} for k in take for p in wanted[k].text_frame.paragraphs]
            _fill_text_frame(tph.text_frame,blocks)
            placed+=1
        for idx,ph in wanted.items():
            if idx not in consumed:
                report["dropped"].append(dict(name=ph.name,source_slot=idx,
                    reason='no unique matching destination; map with source_slots or split page'))
    return placed


def _scale_box(el, sx, sy, dx, dy):
    for off in el.xpath(".//*[local-name()='xfrm']/*[local-name()='off']"):
        off.set("x", str(int(int(off.get("x")) * sx + dx)))
        off.set("y", str(int(int(off.get("y")) * sy + dy)))
    for ext in el.xpath(".//*[local-name()='xfrm']/*[local-name()='ext']"):
        ext.set("cx", str(int(int(ext.get("cx")) * sx)))
        ext.set("cy", str(int(int(ext.get("cy")) * sy)))


def _max_shape_id(slide):
    ids = [int(n.get("id")) for n in slide.shapes._spTree.xpath(".//p:cNvPr")]
    return max(ids) if ids else 1


def _renumber(el, start):
    n = start
    for cnv in el.xpath(".//p:cNvPr"):
        n += 1
        cnv.set("id", str(n))
    return n


def _sp_tree(slide):
    return slide.shapes._spTree


def _has_external_ref(el):
    return bool(el.xpath(".//*[local-name()='hlinkClick'] | .//*[local-name()='blip'] | .//*[local-name()='chart']"))


def _copy_free_text(slide, source_slide, sx, sy, dx, dy, report):
    count = 0
    for sh in source_slide.shapes:
        if sh.is_placeholder:
            continue
        if not getattr(sh, "has_text_frame", False):
            continue
        if not sh.text_frame.text.strip():
            continue
        el = copy.deepcopy(sh._element)
        if _has_external_ref(el):
            report["warnings"].append(f"free text shape {sh.name!r} has a link/picture/chart rel; skipped")
            continue
        _scale_box(el, sx, sy, dx, dy)
        nid = _renumber(el, _max_shape_id(slide))
        _sp_tree(slide).append(el)
        count += 1
    return count


def _copy_pictures(slide, source_slide, spec, sx, sy, dx, dy, report):
    from pptx.util import Emu

    count = 0
    targets = spec.get("image_targets") or {}
    for sh in source_slide.shapes:
        if sh.shape_type != 13 and not hasattr(sh, "image"):
            continue
        try:
            blob = sh.image.blob
        except Exception:
            report["warnings"].append(f"picture {sh.name!r} has no readable image blob; skipped")
            continue
        target = targets.get(sh.name) or targets.get(str(sh.shape_id))
        try:
            if target:
                idx, box = target.get("placeholder"), target.get("box_in")
                place_id = target.get("placeholder")
                if place_id is not None:
                    by_idx, _ = _placeholder_maps(slide)
                    ph = by_idx.get(str(place_id))
                    if ph is None:
                        report["warnings"].append(f"picture target placeholder {place_id} missing")
                        continue
                    pic = _add_image_to_placeholder(slide, ph, io.BytesIO(blob), fit=target.get("fit", "contain"), name=sh.name)
                elif box:
                    from pptx.util import Inches

                    pic = _add_picture(slide, io.BytesIO(blob), Inches(box[0]), Inches(box[1]), Inches(box[2]), Inches(box[3]), fit=target.get("fit", "contain"), name=sh.name)
                else:
                    pic = _add_picture(slide, io.BytesIO(blob), Inches(0.5), Inches(0.5), Inches(9), Inches(5), fit="contain", name=sh.name)
            else:
                _, _, _ = _pptx()
                x = int(sh.left * sx + dx)
                y = int(sh.top * sy + dy)
                w = int(sh.width * sx)
                h = int(sh.height * sy)
                pic = _add_picture(slide, io.BytesIO(blob), x, y, w, h, fit=spec.get("image_fit", "contain"), name=sh.name)
            count += 1
        except Exception as exc:
            report["warnings"].append(f"picture {sh.name!r} copy failed: {exc}")
    return count


def _copy_tables(slide, source_slide, sx, sy, dx, dy, report):
    count = 0
    for sh in source_slide.shapes:
        if not getattr(sh, "has_table", False):
            continue
        el = copy.deepcopy(sh._element)
        if _has_external_ref(el):
            report["warnings"].append(f"table {sh.name!r} carries a rel; skipped")
            continue
        _scale_box(el, sx, sy, dx, dy)
        # PowerPoint also uses the native grid dimensions when drawing a table.
        # Allocate rounding to cumulative edges to keep their sum equal to the frame.
        frame=el.xpath('./p:xfrm/a:ext')[0]
        for nodes,attr,dimension in [(el.xpath('.//a:tblGrid/a:gridCol'),'w','cx'),
                                     (el.xpath('.//a:tbl/a:tr'),'h','cy')]:
            widths=[int(x.get(attr)) for x in nodes]
            total=sum(widths)
            if total<=0:raise ValueError('empty table grid')
            limit=int(frame.get(dimension))
            offset=last=0
            for node,old in zip(nodes,widths):
                offset+=old
                edge=round(offset*limit/total)
                node.set(attr,str(edge-last))
                last=edge
        _renumber(el, _max_shape_id(slide))
        _sp_tree(slide).append(el)
        count += 1
    return count


def _add_tables(slide, spec, report):
    from pptx.util import Inches

    count = 0
    for tspec in spec.get("tables") or []:
        rows = tspec.get("rows") or []
        if not rows:
            report["warnings"].append("table spec has no rows")
            continue
        nrows = len(rows)
        ncols = max(len(r) for r in rows)
        if tspec.get("placeholder") is not None:
            by_idx, _ = _placeholder_maps(slide)
            ph = by_idx.get(str(tspec["placeholder"]))
            if ph is None:
                report["warnings"].append(f"table placeholder {tspec['placeholder']} missing")
                continue
            left, top, width, height = ph.left, ph.top, ph.width, ph.height
        else:
            box = tspec.get("box_in") or [0.6, 1.4, 8.0, 3.5]
            left, top, width, height = Inches(box[0]), Inches(box[1]), Inches(box[2]), Inches(box[3])
        shape = slide.shapes.add_table(nrows, ncols, left, top, width, height)
        shape.name = tspec.get("name") or f"Table {count + 1}"
        table = shape.table
        if tspec.get("first_row", True):
            try:
                table.first_row = True
            except Exception:
                pass
        for r in range(nrows):
            for c in range(ncols):
                val = rows[r][c] if c < len(rows[r]) else ""
                cell = table.cell(r, c)
                tf = cell.text_frame
                tf.word_wrap = True
                tf.paragraphs[0].text = str(val)
                if tspec.get("font_size_pt"):
                    for p in tf.paragraphs:
                        for run in p.runs:
                            run.font.size = _pt(tspec["font_size_pt"])
        count += 1
    return count


def _add_images(slide, spec, case_root, report):
    from pptx.util import Inches

    count = 0
    for ispec in spec.get("images") or []:
        path = Path(ispec["path"])
        if not path.is_absolute():
            path = Path(case_root) / path
        if not path.is_file():
            report["warnings"].append(f"image not found: {ispec.get('path')}")
            continue
        if ispec.get("placeholder") is not None:
            by_idx, _ = _placeholder_maps(slide)
            ph = by_idx.get(str(ispec["placeholder"]))
            if ph is None:
                report["warnings"].append(f"image placeholder {ispec['placeholder']} missing")
                continue
            _add_image_to_placeholder(slide, ph, path, fit=ispec.get("fit", "contain"), name=ispec.get("name"))
        else:
            box = ispec.get("box_in") or [0.6, 1.4, 8.0, 3.5]
            _add_picture(slide, path, Inches(box[0]), Inches(box[1]), Inches(box[2]), Inches(box[3]), fit=ispec.get("fit", "contain"), name=ispec.get("name"))
        count += 1
    return count


def _notes_text(slide):
    try:
        if slide.has_notes_slide:
            return slide.notes_slide.notes_text_frame.text
    except Exception:
        return ""
    return ""


def _check_title(template,slide,spec,report):
    """A resized canvas can retain a master title box wider than the page."""
    ph=_title_ph(slide)
    if ph is None or not ph.has_text_frame or not ph.text.strip():return
    x,y,w,h=ph.left,ph.top,ph.width,ph.height
    if None in (x,y,w,h) or not w:return
    if x>=0 and x+w<=template.slide_width:return
    if not spec.get("fit_offpage_title"):
        report["warnings"].append("Title placeholder outside canvas. Select another layout or allow fit_offpage_title.")
        return
    from pptx.util import Pt
    margin=max(0,min(x,template.slide_width//16))
    new_width=template.slide_width-2*margin
    ratio=min(1,new_width/w)
    sizes=slide.slide_layout.slide_master._element.xpath('.//p:titleStyle/a:lvl1pPr/a:defRPr/@sz')
    ph.left=margin
    ph.width=new_width
    ph.top=round(y*ratio)
    ph.height=round(h*ratio)
    for para in ph.text_frame.paragraphs:
        for run in para.runs:
            old=run.font.size.pt if run.font.size else float(sizes[0])/100 if sizes else None
            if old:
                run.font.size=Pt(min(old,max(float(spec.get("min_title_pt",24)),old*ratio)))
    report["title_adjustment"]={"original_emu":[x,y,w,h],"new_emu":[ph.left,ph.top,ph.width,ph.height],
                                "review":"check font size and line breaks in exported preview"}


def _build(plan, case_root, out_path):
    from pptx import Presentation

    template = Presentation(str(Path(case_root) / plan["template"]))
    if not plan.get("keep_template_slides"):
        _remove_all_slides(template)
    report = {"mode": "build", "template": plan["template"], "out": str(out_path), "slides": [], "warnings": []}
    for spec in plan.get("slides") or []:
        layout = _find_layout(template, spec["layout"])
        slide = template.slides.add_slide(layout)
        r = {"index": len(report["slides"]) + 1, "layout": spec["layout"], "warnings": []}
        r["placeholders"] = _apply_placeholder_spec(slide, spec, r)
        _check_title(template,slide,spec,r)
        r["images"] = _add_images(slide, spec, case_root, r)
        r["tables"] = _add_tables(slide, spec, r)
        if spec.get("notes") is not None:
            slide.notes_slide.notes_text_frame.text = str(spec["notes"])
            r["notes"] = True
        report["slides"].append(r)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    template.save(str(out_path))
    Presentation(str(out_path))
    report["out_sha256"] = common.sha256_file(out_path)
    return report


def _migrate(plan, case_root, out_path):
    from pptx import Presentation

    template = Presentation(str(Path(case_root) / plan["template"]))
    source = Presentation(str(Path(case_root) / plan["source_deck"]))
    if not plan.get("keep_template_slides"):
        _remove_all_slides(template)
    sw, sh = source.slide_width, source.slide_height
    tw, th = template.slide_width, template.slide_height
    sx = tw / sw if sw else 1.0
    sy = th / sh if sh else 1.0
    if abs(sx - sy) > 0.01:
        s = min(sx, sy)
        dx = (tw - sw * s) / 2
        dy = (th - sh * s) / 2
        sx = sy = s
    else:
        dx = dy = 0
    report = {"mode": "migrate", "template": plan["template"], "source": plan["source_deck"], "out": str(out_path), "slides": [], "warnings": []}
    src_slides = list(source.slides)
    for spec in plan.get("slides") or []:
        src_idx = spec.get("source")
        if src_idx is None:
            source_slide = None
        else:
            if not (1 <= int(src_idx) <= len(src_slides)):
                raise ValueError(f"source slide index out of range: {src_idx}")
            source_slide = src_slides[int(src_idx) - 1]
        layout = _find_layout(template, spec["layout"])
        slide = template.slides.add_slide(layout)
        r = {"index": len(report["slides"]) + 1, "source": src_idx, "layout": spec["layout"], "warnings": [], "dropped": []}
        r["placeholders"] = _apply_placeholder_spec(slide, spec, r, source_slide=source_slide)
        _check_title(template,slide,spec,r)
        if source_slide is not None:
            r["free_text"] = _copy_free_text(slide, source_slide, sx, sy, dx, dy, r)
            r["pictures"] = _copy_pictures(slide, source_slide, spec, sx, sy, dx, dy, r)
            r["tables"] = _copy_tables(slide, source_slide, sx, sy, dx, dy, r)
            from native_move import transfer
            from pptx.enum.shapes import MSO_SHAPE_TYPE
            r["native"]=[]
            for shp in source_slide.shapes:
                if shp.has_chart or shp.shape_type==MSO_SHAPE_TYPE.GROUP:
                    try:
                        r["native"].append(transfer(shp,slide,spec,(sx,sy,dx,dy)))
                    except (ValueError,KeyError,TypeError,AttributeError) as error:
                        r["dropped"].append({"name":shp.name,"reason":str(error)})
            if spec.get("notes") is not None:
                slide.notes_slide.notes_text_frame.text = str(spec["notes"])
                r["notes"] = True
            else:
                notes = _notes_text(source_slide)
                if notes:
                    slide.notes_slide.notes_text_frame.text = notes
                    r["notes"] = True
        if spec.get("notes") is not None and source_slide is None:
            slide.notes_slide.notes_text_frame.text = str(spec["notes"])
            r["notes"] = True
        r["images_extra"] = _add_images(slide, spec, case_root, r)
        r["tables_extra"] = _add_tables(slide, spec, r)
        report["slides"].append(r)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    template.save(str(out_path))
    Presentation(str(out_path))
    report["out_sha256"] = common.sha256_file(out_path)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--case-root", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)
    plan = common.load_json(args.plan)
    mode = str(plan.get("mode") or "build").lower()
    try:
        if mode == "migrate":
            report = _migrate(plan, args.case_root, args.out)
        elif mode == "build":
            report = _build(plan, args.case_root, args.out)
        else:
            raise ValueError(f"unsupported mode: {mode!r} (use build or migrate; edit an existing deck with deck_edit.py)")
    except Exception as exc:
        report = {"mode": mode, "error": str(exc)}
        out = Path(args.report) if args.report else Path(args.out).with_suffix(".build_report.json")
        common.save_json(out, report)
        print(f"build: FAILED  {exc}")
        print(f"report -> {out}")
        return 1
    out = Path(args.report) if args.report else Path(args.out).with_suffix(".build_report.json")
    common.save_json(out, report)
    warn_count = len(report.get("warnings", [])) + sum(len(s.get("warnings", [])) for s in report.get("slides", []))
    dropped = sum(len(s.get("dropped", [])) for s in report.get("slides", []))
    print(f"build: OK  mode={mode} slides={len(report.get('slides', []))} warnings={warn_count} dropped={dropped}")
    print(f"out -> {args.out}")
    print(f"report -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
