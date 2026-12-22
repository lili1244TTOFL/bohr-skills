"""Read-only final-file checks. Expectations come from the task, not from guesses."""
import argparse
import csv
import json
from collections import Counter
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def inspect(path):
    if not path.is_file() or not path.stat().st_size:
        raise ValueError("missing or empty")
    ext = path.suffix.lower()
    if ext == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = csv.reader(stream, strict=True)
            header = next(rows, [])
            if not header:
                raise ValueError("missing header")
            n = 0
            for n, row in enumerate(rows, 1):
                if len(row) != len(header):
                    raise ValueError(f"record {n}: width mismatch")
            return {"rows": n, "columns": header}
    if ext == ".json":
        read_json(path)
    if ext == ".svg":
        root = ET.parse(path).getroot()
        if root.tag.split("}")[-1] != "svg":
            raise ValueError("not SVG")
        return {"elements": sum(1 for _ in root.iter())}
    if ext in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
        from PIL import Image
        with Image.open(path) as im:
            im.load()
            if im.format != {".png":"PNG", ".jpg":"JPEG", ".jpeg":"JPEG", ".tif":"TIFF", ".tiff":"TIFF"}[ext]:
                raise ValueError("image format disagrees with suffix")
            return {"pixels": list(im.size)}
    if ext == ".pdf":
        from pypdf import PdfReader
        with path.open("rb") as stream:
            count = len(PdfReader(stream).pages)
            if not count:
                raise ValueError("empty PDF")
            return {"pages": count}
    if ext == ".pptx":
        from pptx import Presentation
        with zipfile.ZipFile(path) as z:
            if z.testzip():
                raise ValueError("CRC failure")
        slides = Presentation(str(path)).slides
        if not len(slides):
            raise ValueError("empty deck")
        return {"pages": len(slides), "shapes": [len(s.shapes) for s in slides]}
    return {"bytes": path.stat().st_size}


def verify(folder, files, case_id=None, expected=None, bindings=None, fields=(), metrics=False):
    folder = Path(folder).resolve()
    errors, facts = [], {}
    expected, bindings = expected or {}, bindings or {}
    try:
        manifest = (folder / "result.json").resolve()
        manifest.relative_to(folder)
        data = read_json(manifest)
        if not isinstance(data, dict):
            raise ValueError("expected object")
    except Exception as exc:
        return {"errors": [f"result.json: {exc}"]}
    if case_id is not None and data.get("case_id") != case_id:
        errors.append("case_id mismatch")
    for field in fields:
        if field not in data or data[field] is None:
            errors.append("missing field: " + field)
    for field, filename in bindings.items():
        if data.get(field) != filename:
            errors.append("path mismatch: " + field)
    for name in dict.fromkeys([*files, *expected, *bindings.values()]):
        try:
            path = (folder / name).resolve()
            path.relative_to(folder)
            info = facts[name] = inspect(path)
            for key, value in expected.get(name, {}).items():
                if info.get(key) != value:
                    errors.append(f"{name}: expected {key}={value}, got {info.get(key)}")
        except Exception as exc:
            errors.append(f"{name}: {type(exc).__name__} {exc}")
    if metrics:
        try:
            table = (folder / "clean.csv").resolve()
            quality = (folder / "quality.json").resolve()
            for path in (table, quality):
                path.relative_to(folder)
            with table.open(encoding="utf-8-sig", newline="") as stream:
                counts = Counter(row["metric"] for row in csv.DictReader(stream))
            reference = read_json(quality)
            for name in sorted(set(counts) | set(reference)):
                if name not in reference or counts[name] != reference[name]["kept"]:
                    errors.append(f"metric mismatch: {name} ({counts[name]} rows)")
        except Exception as exc:
            errors.append(f"metric check: {exc}")
    return {"declared_status": data.get("status"), "files": facts, "errors": errors}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder")
    cli.add_argument("files", nargs="+")
    cli.add_argument("--case-id")
    cli.add_argument("--metrics", action="store_true", help="compare clean.csv metric counts to quality.json kept")
    cli.add_argument("--field", action="append", default=[])
    cli.add_argument("--bind", action="append", default=[], metavar="FIELD=PATH")
    cli.add_argument("--count", action="append", default=[], metavar="PATH=NUMBER")
    args = cli.parse_args()
    counts = {}
    for item in args.count:
        name, number = item.rsplit("=", 1)
        key = "rows" if name.lower().endswith(".csv") else "pages"
        counts[name] = {key: int(number)}
    report = verify(args.folder, args.files, args.case_id, counts,
                    dict(item.split("=", 1) for item in args.bind), args.field, args.metrics)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(int(bool(report["errors"])))
