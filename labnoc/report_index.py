"""Адресный указатель таблиц и подписей оригинальных отчётов ЛабНОЦ."""
import argparse
import hashlib
import re
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .inventory import WORD, write_json

CAPTION = re.compile(r"^(таблица|рисунок)\s+(\d+(?:\.\d+)*)\s*(?:[.\s–—:-]|$)", re.I)


def text(element):
    return " ".join("".join(node.text or "" for node in element.iter(WORD + "t")).split())


def report_index(path):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    with ZipFile(path) as archive:
        body = ET.fromstring(archive.read("word/document.xml")).find(WORD + "body")
    captions, tables, toc_anchors = [], [], []
    nearest_toc_block = None
    preceding_caption = None
    for block, element in enumerate(body, 1):
        if element.tag == WORD + "p":
            title = text(element)
            if not title:
                continue
            bookmarks = [node.get(WORD + "name", "") for node in element.iter(WORD + "bookmarkStart")]
            toc_names = [name for name in bookmarks if name.startswith("_Toc")]
            if toc_names:
                nearest_toc_block = block
                toc_anchors.append(dict(block=block, bookmarks=toc_names, text=title))
            match = CAPTION.match(title)
            preceding_caption = None
            if match:
                kind, number = match.groups()
                captions.append(dict(block=block, kind=kind.lower(), number=number, title=title,
                                     nearest_toc_block=nearest_toc_block))
                if kind.lower() == "таблица":
                    preceding_caption = block
            continue
        if element.tag == WORD + "tbl":
            for ordinal, table in enumerate(element.iter(WORD + "tbl"), 1):
                rows = table.findall(WORD + "tr")
                header = [text(cell) for cell in rows[0].findall(WORD + "tc")] if rows else []
                tables.append(dict(block=block, ordinal=ordinal, rows=len(rows), header=header,
                                   nearest_toc_block=nearest_toc_block,
                                   preceding_caption=preceding_caption if ordinal == 1 else None))
        preceding_caption = None
    return dict(filename=path.name, sha256=digest, captions=captions, tables=tables, toc_anchors=toc_anchors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    reports = [report_index(p) for p in sorted(args.sources.glob("*.docx")) if not p.name.startswith("~$")]
    if not reports:
        parser.error("В исходном каталоге нет отчётов DOCX")
    write_json(args.output, reports)
    for report in reports:
        print(report["filename"], len(report["captions"]), len(report["tables"]))


if __name__ == "__main__":
    main()
