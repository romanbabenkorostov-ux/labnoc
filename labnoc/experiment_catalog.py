"""Локальный выпуск разделов отчётов и исходных ведомостей ЛабНОЦ."""
import argparse
import hashlib
import os
import posixpath
from collections import defaultdict
from contextlib import closing
from html import escape
from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from . import archive2025, cu70_card, threshold_card
from .inventory import WORD
from .report_index import text

REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
CHART = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
STYLE = ("body{max-width:76rem;margin:2rem auto;padding:0 1rem;font:16px/1.48 system-ui;color:#172e28}"
         "table{border-collapse:collapse;max-width:100%;display:block;overflow:auto}td,th{padding:.35rem;"
         "border:1px solid #cad7d0}img{max-width:90%;max-height:34rem}small{color:#456}a{color:#164c74}")


def link(url, label):
    return f'<a href="{escape(url, quote=True)}">{escape(label)}</a>'


def write_page(path, title, parts):
    path.write_text('<!doctype html><html lang="ru"><meta charset="utf-8"><title>' + escape(title)
                    + '</title><style>' + STYLE + '</style><body>' + link("index.html", "Опытные данные ЛабНОЦ")
                    + '<h1>' + escape(title) + '</h1>' + '\n'.join(parts) + '</body></html>', "utf8")


def source_note(path, directory):
    try:
        href = quote(Path(os.path.relpath(path, directory)).as_posix(), safe="/")
    except ValueError:  # Первичные документы и каталог выпуска на разных томах Windows.
        href = "#sources"
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return f'<p>{link(href, path.name)}<br><small>SHA-256 {digest}</small></p>'


def chart_data(raw):
    parts = []
    for series in ET.fromstring(raw).iter(CHART + "ser"):
        for field in ("tx", "cat", "val", "xVal", "yVal"):
            element = series.find(CHART + field)
            if element is None:
                continue
            points = [f'{p.get("idx")}: {p.findtext(CHART + "v", "")}' for p in element.iter(CHART + "pt")]
            if points:
                parts.append(f'<p><b>{field}</b> {escape(" · ".join(points))}</p>')
    return "".join(parts)


def report_pages(path, directory, prefix, start, related):
    pages = []
    source = source_note(path, directory)
    with ZipFile(path) as archive:
        body = ET.fromstring(archive.read("word/document.xml")).find(WORD + "body")
        refs = {r.attrib["Id"]: posixpath.normpath(posixpath.join("word", r.attrib["Target"]))
                for r in ET.fromstring(archive.read("word/_rels/document.xml.rels"))
                if r.get("TargetMode") != "External"}
        headings = [(i, text(node)) for i, node in enumerate(body, 1)
                    if i >= start and node.tag == WORD + "p" and text(node)
                    and any(b.get(WORD + "name", "").startswith("_Toc")
                            for b in node.iter(WORD + "bookmarkStart"))]
        end = next((i for i, title in headings if title.upper() == "ЗАКЛЮЧЕНИЕ"), len(body)+1)
        headings = [(i, title) for i, title in headings if i < end]
        for j, (first, title) in enumerate(headings):
            stop = headings[j+1][0] if j+1 < len(headings) else end
            parts = [source, f"<p>Блоки Word {first}–{stop-1}.</p>"]
            parts.extend("<p>" + link(url, label) + "</p>" for url, label in related.get(first, []))
            for idx in range(first+1, stop):
                node = body[idx-1]
                if node.tag == WORD + "tbl":
                    rows = ["<tr>" + "".join("<td>" + escape(text(c)) + "</td>" for c in r.findall(WORD+"tc"))
                            + "</tr>" for r in node.findall(WORD+"tr")]
                    parts.append(f"<small>Таблица · блок {idx}</small><table>{''.join(rows)}</table>")
                elif node.tag == WORD+"p" and text(node):
                    parts.append(f'<p id="b{idx}">{escape(text(node))}</p>')
                for obj in node.iter():
                    rid = obj.get(REL+"embed") or obj.get(REL+"id")
                    member = refs.get(rid, "")
                    if member.startswith("word/media/") and Path(member).suffix.lower() in (".png",".jpg",".jpeg",".gif"):
                        data = archive.read(member)
                        name = "media/" + hashlib.sha256(data).hexdigest() + Path(member).suffix.lower()
                        if not (directory/name).exists():
                            (directory/name).write_bytes(data)
                        parts.append(f'<img loading="lazy" src="{name}" alt="Иллюстрация отчёта, блок {idx}">')
                    elif member.startswith("word/charts/") and obj.tag == CHART+"chart":
                        parts.append(f"<details><summary>Данные диаграммы · блок {idx}</summary>"
                                     + chart_data(archive.read(member)) + "</details>")
            name = f"{prefix}-b{first}.html"
            write_page(directory/name, title, parts)
            pages.append((name, title))
    return pages


def workbook_pages(path, directory, prefix):
    pages = []
    with closing(load_workbook(path, read_only=True, data_only=True)) as book:
        for i, sheet in enumerate(book, 1):
            parts = [source_note(path, directory), "<p>Координаты соответствуют строкам и столбцам исходного листа.</p>"]
            parts.append("<table><tr><th></th>"+ "".join(f"<th>{get_column_letter(c)}</th>"
                         for c in range(1, sheet.max_column+1))+"</tr>")
            for n, row in enumerate(sheet.values, 1):
                parts.append(f"<tr><th>{n}</th>"+"".join("<td>"+escape(str(v) if v is not None else "")
                             +"</td>" for v in row)+"</tr>")
            parts.append("</table>")
            name = f"{prefix}-sheet-{i}.html"
            write_page(directory/name, sheet.title, parts)
            pages.append((name, sheet.title))
    return pages


def generate(sources, directory, ipbs_card=None):
    directory.mkdir(parents=True, exist_ok=True)
    (directory/"media").mkdir(exist_ok=True)
    sources = sources.resolve()
    books = [next(sources.glob(pattern)) for pattern in ("данные 1.5*.xlsx", "ЛабНОЦ 2025*.xlsx", "данные 3.3*.xlsx")]
    reports = sorted(sources.glob("*ИТОГ*2024*.docx"))
    report25, = sources.glob("*2025*ИТОГ*.docx")
    if len(reports) != 4:
        raise ValueError("Проверьте наличие четырёх частей отчёта за 2024 год")
    groups = []
    related = defaultdict(list)
    for book, year in zip(books, (2024, 2025, 2026), strict=True):
        pages = workbook_pages(book, directory, str(year))
        groups.append((f"{year} · " + ("нормативные интервалы по книге 3.3" if year==2026 else "исходные листы"), pages))
    archive2025.export(books[1], directory)
    threshold_card.export(books[2], directory/"thresholds-2026.html")
    page = cu70_card.render(books[0], reports[2], media_dir=directory/"media", html_dir=directory)
    (directory/"cu70.html").write_text(page, "utf8")
    related[392] = [("2024-sheet-1.html","Исходные биологические показатели"),("2024-sheet-2.html","Исходный лист ИПБС")]
    related[432] = [("cu70.html","Сопоставление опыта с Cu 70 нм"),("2024-sheet-5.html","Лист по формам и размерам Cu")]
    for i, report in enumerate(reports, 1):
        pages = report_pages(report, directory, f"2024-part-{i}", (67,1,2,1)[i-1], related if i==3 else {})
        groups.append((f"2024 · разделы отчёта, часть {i}", pages))
    connections = {423:[("2025-large.html","Большой опыт · ведомость")],
                   783:[("2025-small.html","Маленький опыт · ведомость")]}
    groups.append(("2025 · разделы отчёта", report_pages(report25, directory,"2025-report",68,connections)))
    groups.insert(0, ("Адресно сверенные материалы", [("cu70.html","Формы и размеры частиц Cu"),
        ("2025-large.html","Большой опыт 2025 года"),("2025-small.html","Маленький опыт 2025 года"),
        ("thresholds-2026.html","Нормативные интервалы книги 3.3")]))
    if ipbs_card:
        html = ipbs_card.read_text("utf8")
        for path in (books[0], reports[2]):
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() not in html:
                    raise ValueError(f"Карточка ИПБС относится к другой версии {path.name}")
        (directory/"ipbs.html").write_text(html, "utf8")
        groups[0][1].append(("ipbs.html","ИПБС · таблица 1.5.1, выпуск оконной программы"))
    from .portable_html import publish
    full = publish(directory, groups, books, reports, report25)
    parts = ["<p>" + link(full.name, "Полный архив одним HTML, включая восемь первоисточников") + "</p>",
             "<p>" + link("case-2025-large.html","Большой опыт 2025 · одним файлом") + " · " + link("case-2025-small.html","Маленький опыт 2025 · одним файлом") + "</p>",
             "<p>Разделы сохраняют структуру авторских отчётов. Один опыт может включать несколько разделов, "
             "методик и листов. За 2026 год доступна книга нормативов 3.3. Год постановки отдельных опытов "
             "по ней не установлен.</p>"]
    for title, pages in groups:
        parts.append(f"<h2>{escape(title)}</h2><ul>"+ "".join("<li>"+link(n,t)+"</li>" for n,t in pages)+"</ul>")
    write_page(directory/"index.html","Опыты ЛабНОЦ · 2024–2026",parts)
    from .elementary import publish as publish_elementary
    publish_elementary(sources, directory)
    print([(label,len(items)) for label,items in groups])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--ipbs-card", type=Path, help="Карточка ИПБС из soilcontrol.exe")
    args = parser.parse_args()
    generate(args.sources, args.directory, args.ipbs_card)
