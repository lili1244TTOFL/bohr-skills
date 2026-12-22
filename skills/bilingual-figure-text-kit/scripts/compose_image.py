#!/usr/bin/env python3
"""Render the corrected, language-specific label text onto the figure.

Raster path: only pixels inside the declared label boxes are edited. Every
pixel outside those boxes is copied from the source image unchanged.
SVG path: only the cited <text> elements are edited; the rest of the tree is
kept as-is.

An optional "inpaint" image (produced by an image-model tool that removes the
old text inside the label boxes while leaving everything else untouched) can
replace the default solid-fill erase step. Text itself is always drawn by this
script from the exact strings in the plan so the glyphs are not left to an
image model.
"""
from __future__ import annotations

import argparse
import statistics
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402


def _normalize_mode(img):
    from PIL import Image

    if img.mode in ("RGB", "RGBA"):
        return img
    if "A" in img.getbands():
        return img.convert("RGBA")
    return img.convert("RGB")


def _parse_color(value, default=(0, 0, 0)):
    try:
        from PIL import ImageColor

        if value is None:
            return default
        return tuple(ImageColor.getrgb(str(value))[:3])
    except Exception:
        return default


def _sample_border(img, box, pad=3):
    w, h = img.size
    x0, y0, x1, y1 = box
    pts = []
    for d in range(1, pad + 1):
        for y in (y0 - d, y1 + d - 1):
            if 0 <= y < h:
                for x in range(max(0, x0 - d), min(w, x1 + d)):
                    pts.append(tuple(img.getpixel((x, y))[:3]))
        for x in (x0 - d, x1 + d - 1):
            if 0 <= x < w:
                for y in range(max(0, y0 - d), min(h, y1 + d)):
                    pts.append(tuple(img.getpixel((x, y))[:3]))
    if not pts:
        return (255, 255, 255)
    return tuple(sorted(p[i] for p in pts)[len(pts) // 2] for i in range(3))


def _int_box(box, width, height):
    x0, y0, x1, y1 = [int(round(float(v))) for v in box]
    x0 = max(0, min(width, x0))
    x1 = max(0, min(width, x1))
    y0 = max(0, min(height, y0))
    y1 = max(0, min(height, y1))
    if x0 >= x1 or y0 >= y1:
        return None
    return [x0, y0, x1, y1]


def _render_raster(plan, layout, case_root, out_dir, work_dir, inpaint_path, report):
    from PIL import Image, ImageDraw, ImageFont

    source_path = case_root / plan["source_image"]
    src = _normalize_mode(Image.open(source_path))
    width, height = src.size
    canvas = plan.get("canvas") or {}
    if canvas and (canvas.get("width") != width or canvas.get("height") != height):
        report["problems"].append(
            f"canvas {canvas.get('width')}x{canvas.get('height')} differs from source {width}x{height}; "
            "the image is not resized so non-target pixels stay unchanged"
        )

    cand = None
    if inpaint_path and Path(inpaint_path).is_file():
        try:
            cand = _normalize_mode(Image.open(inpaint_path))
            if cand.size != src.size:
                report["problems"].append(f"inpaint image size {cand.size} != source {src.size}; ignored")
                cand = None
            elif cand.mode != src.mode:
                cand = cand.convert(src.mode)
        except Exception as exc:
            report["problems"].append(f"could not open inpaint image {inpaint_path}: {exc}")
    elif inpaint_path:
        report["problems"].append(f"inpaint image not found: {inpaint_path}")

    base = src.copy()
    draw = ImageDraw.Draw(base)
    rgba = base.mode == "RGBA"

    for lab in layout.get("labels", []):
        lid = lab["id"]
        if not lab.get("fit", True):
            report["problems"].append(f"{lid}: layout fit is false; skipped drawing to avoid covering graphics")
            continue
        box = _int_box(lab["bbox"], width, height)
        if box is None:
            report["problems"].append(f"{lid}: bbox is empty after clipping to the canvas")
            continue
        erase = lab.get("erase") or {}
        if not isinstance(erase, dict):
            erase = {"mode": str(erase)}
        mode = str(erase.get("mode") or "fill").lower()
        used_erase = mode

        if cand is not None:
            base.paste(cand.crop(box), box)
            used_erase = "inpaint_image"
        elif mode != "none":
            fill = erase.get("color") or plan.get("erase_color")
            rgb = _parse_color(fill, None) if fill else _sample_border(base, box)
            if rgb is None:
                rgb = _sample_border(base, box)
            fill_value = rgb + (255,) if rgba else rgb
            draw.rectangle(box, fill=fill_value)
            used_erase = "fill"
        # else: keep existing background and draw on top

        font_path = lab.get("font_path") or ""
        size = int(lab.get("font_size") or 12)
        try:
            font = ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default()
        except Exception as exc:
            report["problems"].append(f"{lid}: could not load font {font_path!r}: {exc}")
            font = ImageFont.load_default()

        color = _parse_color(lab.get("color") or "#000000")
        fill_value = color + (255,) if rgba else color
        rotation = float(lab.get("rotation") or 0)

        if rotation:
            from PIL import Image as PILImage

            bw, bh = box[2] - box[0], box[3] - box[1]
            layer = PILImage.new("RGBA", (bw, bh), (0, 0, 0, 0))
            ld = ImageDraw.Draw(layer)
            for line in lab.get("lines", []):
                ld.text(
                    (line["x"] - box[0], line["y"] - box[1]),
                    line["text"],
                    font=font,
                    fill=color + (255,),
                    anchor="la",
                )
            rotated = layer.rotate(-rotation, resample=PILImage.BICUBIC, expand=False)
            base.paste(rotated, (box[0], box[1]), rotated)
            # pixels outside the box are untouched; pixels inside are now the rotated text layer
        else:
            for line in lab.get("lines", []):
                draw.text((line["x"], line["y"]), line["text"], font=font, fill=fill_value, anchor="la")

        report["labels"].append(
            {
                "id": lid,
                "font_path": font_path,
                "font_size": size,
                "erase": used_erase,
                "rotation": rotation,
                "lines": [line["text"] for line in lab.get("lines", [])],
            }
        )

    ext = Path(plan["output_image"]).suffix.lower()
    out_path = out_dir / plan["output_image"]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if ext in (".jpg", ".jpeg"):
        base.convert("RGB").save(out_path, quality=95, subsampling=0)
    elif ext == ".webp":
        base.save(out_path, quality=95)
    else:
        base.save(out_path)
    report["outputs"].append({"path": str(out_path), "size": [width, height], "mode": base.mode})
    return str(out_path)


def _local_name(tag):
    return str(tag).split("}")[-1]


def _find_svg_texts(root, ids):
    found = []
    wanted = set(str(x) for x in ids)
    for el in root.iter():
        if _local_name(el.tag) == "text" and el.get("id") in wanted:
            found.append(el)
    return found


def _render_svg(plan, layout, case_root, out_dir, work_dir, report):
    source_path = case_root / plan["source_image"]
    tree = ET.parse(source_path)
    root = tree.getroot()
    ns = ""
    if root.tag.startswith("{"):
        ns = root.tag.split("}")[0] + "}"
        try:
            ET.register_namespace("", ns[1:-1])
        except Exception:
            pass

    layout_by_id = {lab["id"]: lab for lab in layout.get("labels", [])}
    plan_by_id = {}
    for lab in plan.get("labels", []):
        if isinstance(lab, dict) and lab.get("id"):
            plan_by_id[lab["id"]] = lab

    for lid, plab in plan_by_id.items():
        lay = layout_by_id.get(lid)
        if lay is None:
            report["problems"].append(f"{lid}: no layout entry")
            continue
        if not lay.get("fit", True):
            report["problems"].append(f"{lid}: layout fit is false; skipped editing the SVG text node")
            continue
        ids = plab.get("svg_ids") or ([plab["svg_id"]] if plab.get("svg_id") else [])
        elements = _find_svg_texts(root, ids) if ids else []
        if not elements:
            # fall back to matching old/given text in text elements
            needle = (plab.get("old_text") or "")
            if isinstance(needle, list):
                needle = needle[0] if needle else ""
            if needle:
                for el in root.iter():
                    if _local_name(el.tag) == "text":
                        content = "".join(el.itertext())
                        if needle and needle in content:
                            elements.append(el)
                            break
        if not elements:
            report["problems"].append(f"{lid}: no matching <text> element (set svg_ids in the plan)")
            continue

        el = elements[0]
        lines = [line["text"] for line in lay.get("lines", [])]
        font = plab.get("font") or {}
        if isinstance(font, dict):
            if font.get("family"):
                el.set("font-family", str(font["family"]))
            if font.get("size"):
                el.set("font-size", str(font["size"]))
            if font.get("color"):
                el.set("fill", str(font["color"]))
            elif plab.get("color"):
                el.set("fill", str(plab["color"]))
        rotation = float(lay.get("rotation") or 0)
        if rotation:
            el.set("transform", f"rotate({rotation} {el.get('x', 0)} {el.get('y', 0)})")

        # replace children with tspans, one per rendered line
        for child in list(el):
            el.remove(child)
        el.text = lines[0] if lines else ""
        base_x = el.get("x") or "0"
        base_y = el.get("y") or "0"
        try:
            size = float(lay.get("font_size") or 12)
            line_h = float(lay.get("line_height") or size * 1.25)
        except Exception:
            line_h = 15.0
        for line in lines[1:]:
            tspan = ET.SubElement(el, f"{ns}tspan")
            tspan.set("x", base_x)
            if base_y is not None:
                tspan.set("dy", str(line_h))
            tspan.text = line
        report["labels"].append(
            {
                "id": lid,
                "font_path": lay.get("font_path"),
                "font_size": lay.get("font_size"),
                "erase": "svg_text_node",
                "rotation": rotation,
                "lines": lines,
                "svg_ids": ids,
            }
        )

    ext = Path(plan["output_image"]).suffix.lower()
    out_path = out_dir / plan["output_image"]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tree.write(out_path, encoding="utf-8", xml_declaration=True)
    report["outputs"].append({"path": str(out_path), "size": None, "mode": "svg"})
    return str(out_path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--layout", required=True)
    ap.add_argument("--case-root", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default=None)
    ap.add_argument("--inpaint-image", "--image-model-output", dest="inpaint_image", default=None)
    args = ap.parse_args(argv)

    plan_path = Path(args.plan)
    case_root = Path(args.case_root)
    out_dir = Path(args.out)
    work_dir = Path(args.work) if args.work else plan_path.parent
    plan = common.load_json(plan_path)
    layout = common.load_json(args.layout)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    report = {"labels": [], "outputs": [], "problems": [], "inpaint_image": args.inpaint_image}
    source = str(plan.get("source_image") or "").lower()
    ext = Path(str(plan.get("output_image") or "")).suffix.lower()
    try:
        if source.endswith(".svg") or ext == ".svg" or str(plan.get("output_type", "")).lower() == "svg":
            out_path = _render_svg(plan, layout, case_root, out_dir, work_dir, report)
        else:
            out_path = _render_raster(plan, layout, case_root, out_dir, work_dir, args.inpaint_image, report)
    except Exception as exc:
        report["problems"].append(f"render failed: {exc}")
        common.save_json(work_dir / "render_report.json", report)
        print(f"render: FAILED  {exc}")
        return 1

    report["ok"] = not report["problems"]
    common.save_json(work_dir / "render_report.json", report)
    status = "OK" if report["ok"] else "FAILED"
    print(f"render: {status}  labels={len(report['labels'])} outputs={len(report['outputs'])} problems={len(report['problems'])}")
    for p in report["problems"]:
        print(f"  PROBLEM {p}")
    print(f"render_report -> {work_dir / 'render_report.json'}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
