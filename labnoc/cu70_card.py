"""Автономная сверка рисунка 1.5.10, текста отчёта и книги 1.5."""
import argparse
import base64
import hashlib
from html import escape
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .coverage15 import scan
from .inventory import WORD
from .report_index import CAPTION, text

DRAW = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def render(workbook, report):
    data = scan(workbook, report)
    with ZipFile(report) as archive:
        body = ET.fromstring(archive.read("word/document.xml")).find(WORD + "body")
        block, = [i for i, node in enumerate(body, 1) if node.tag == WORD + "p"
                  and (match := CAPTION.match(text(node)))
                  and match.group(1).lower() == "рисунок" and match.group(2) == "1.5.10"]
        if block < 2:
            raise ValueError("Перед подписью ожидается абзац с рисунком")
        image, = body[block - 2].iter(DRAW + "blip")
        links = ET.fromstring(archive.read("word/_rels/document.xml.rels"))
        link, = [node for node in links if node.get("Id") == image.get(REL + "embed")
                 and node.get("Type") == REL[1:-1] + "/image" and not node.get("TargetMode")]
        member = "word/" + link.attrib["Target"]
        jpeg = archive.read(member)
        if not jpeg.startswith(b"\xff\xd8\xff"):
            raise ValueError("Ожидается исходная иллюстрация JPEG")
    rows = []
    for item in data["cu70_comparison"]:
        values = [item["substance"], item["level"], item["cell"],
                  str(round(item["workbook_percent"], 2)).replace(".", ","),
                  item["report_reduction"], item["report_percent"]]
        rows.append("<tr>" + "".join(f"<td>{escape(str(value))}</td>" for value in values) + "</tr>")
    sources = "".join(f"<li>{escape(name)} — SHA-256 <code>{digest}</code></li>"
                      for name, digest in data["sources"].items())
    caption = escape(text(body[block - 1]))
    image_data = base64.b64encode(jpeg).decode("ascii")
    return f"""<!doctype html><html lang="ru"><meta charset="utf-8"><title>Сверка ИПБС для Cu 70 нм</title>
<style>body{{font:1rem/1.5 system-ui;max-width:65rem;margin:2rem auto;padding:0 1rem}}
img{{max-width:100%;height:auto}}td,th{{border:1px solid #bbb;padding:.4rem}}table{{border-collapse:collapse}}
code{{overflow-wrap:anywhere}}</style><h1>Сверка ИПБС для Cu 70 нм</h1>
<p>Лист «ИПБС Cu разной формы и размеров» и блок 452 отчёта за 2024 год. Для сопоставления
из 100 % вычтено указанное в тексте снижение. Числа из книги показаны с округлением до сотых.</p>
<table><thead><tr><th>Вещество</th><th>Концентрация</th><th>Ячейка</th><th>Книга, % от контроля</th>
<th>Текст, снижение, %</th><th>По тексту, % от контроля</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<figure><img alt="{caption}" src="data:image/jpeg;base64,{image_data}"><figcaption>{caption}</figcaption></figure>
<p>Для установления расчётной редакции требуется журнал опыта. Значения в таблице получены из книги и текста отчёта.</p>
<h2>Источники</h2><ul>{sources}<li>Иллюстрация в DOCX, блок {block-1}, подпись в блоке {block}.
{escape(member)} — SHA-256 <code>{hashlib.sha256(jpeg).hexdigest()}</code></li></ul></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("workbook", "report", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    page = render(args.workbook, args.report)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(page, encoding="utf-8")


if __name__ == "__main__":
    main()
