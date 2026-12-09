"""Инвентаризация архивных материалов без изменения первоисточников."""
import argparse
import hashlib
import json
import re
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from openpyxl import load_workbook

WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
NUMBERED = re.compile(r"^(?:раздел\s+)?\d+(?:\.\d+){1,4}\.?\s+\S", re.I)


def inspect_book(path):
    with closing(load_workbook(path, read_only=True, data_only=True)) as book:
        sheets = []
        for sheet in book:
            first = next(sheet.rows, ())
            labels = {cell.coordinate: str(cell.value) for cell in first if cell.value is not None}
            sheets.append(dict(sheet=sheet.title, dimension=sheet.calculate_dimension(), first_row=labels))
        return {"sheets": sheets}


def inspect_report(path):
    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    body = root.find(WORD + "body")
    headers = []
    for pos, block in enumerate(body, 1):
        if block.tag != WORD + "p":
            continue
        text = "".join(t.text or "" for t in block.iter(WORD + "t")).strip()
        style = block.find("./" + WORD + "pPr/" + WORD + "pStyle")
        code = style.get(WORD + "val", "") if style is not None else ""
        if text and (NUMBERED.match(text) or code.lower().startswith(("heading", "заголовок"))):
            headers.append(dict(body_block=pos, style=code, title=text))
    return dict(tables=len(list(body.iter(WORD + "tbl"))), candidate_headings=headers)


def inventory(directory):
    records = []
    for path in sorted(directory.iterdir()):
        if not path.is_file() or path.name.startswith("~$"):
            continue
        if path.suffix.lower() not in {".xlsx", ".docx"}:
            continue
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        detail = inspect_book(path) if path.suffix.lower() == ".xlsx" else inspect_report(path)
        records.append(dict(name=path.name, bytes=path.stat().st_size, sha256=digest, **detail))
    if not records:
        raise ValueError(f"В каталоге {directory} не найдены XLSX или DOCX")
    return records


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            json.dump(data, out, ensure_ascii=False, indent=2)
            out.write("\n")
        except Exception:
            out.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    records = inventory(args.directory)
    write_json(args.output, records)
    print(f"Файлов: {len(records)}; листов XLSX: {sum(len(r.get('sheets', [])) for r in records)}")


if __name__ == "__main__":
    main()
