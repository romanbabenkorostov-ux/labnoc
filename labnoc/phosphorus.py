"""Автономная сверка подвижного фосфора в малом опыте 2025 года."""
import argparse
from html import escape
from pathlib import Path

from .catalog_files import download_name
from .chart_check2025 import compare
from .portable_html import pack

INDICATOR = "Подвижный фосфор, мг/кг"
TITLE = "Подвижный фосфор"
ALIAS = "case-element-small25.html"


def section(row, book, report):
    variant = escape(row["variant"])
    cells = []
    for address, value in zip(row["cells"], row["values"], strict=True):
        number = str(value).replace(".", ",")
        cells.append(f'<tr><td>{escape(row["sheet"])}!{address}</td><td>{number}</td></tr>')
    point = row["point_index"]
    published = str(float(row["chart_raw"])).replace(".", ",")
    opened = " open" if point == 0 else ""
    return f"""<details{opened}>
<summary>{variant}</summary>
<p>{escape(book)}</p>
<table><thead><tr><th>Повторность · ячейка</th><th>мг/кг</th></tr></thead>
<tbody>{''.join(cells)}</tbody></table>
<h2>Рисунок {row['figure']} · точка {point}</h2>
<strong>{published} мг/кг</strong>
<p>{escape(report)}<br>Ряд «{INDICATOR}»<br>{escape(row['part'])}</p>
<aside>Вопрос автору. Какие строки вошли в значение {published} мг/кг для варианта
«{variant}»? Какую формулу и какое правило округления применили?</aside>
</details>"""


def render(data, book, report):
    rows = [r for r in data["records"] if r["figure"] == "2.3.10" and r["indicator"] == INDICATOR]
    if len(rows) != 4 or any(r["series"] != INDICATOR or len(r["cells"]) != 3 for r in rows):
        raise ValueError("Проверьте ряд подвижного фосфора и состав повторностей")
    sources = [{"type": "SourceFile", "id": "urn:sha256:" + digest,
                "filename": name, "sha256": digest} for name, digest in data["sources"].items()]
    body = f"""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{TITLE} · ЛабНОЦ 2025</title>
<style>
body {{margin:auto;padding:4vw;max-width:980px;background:#f4f6ef;color:#183e36;font:17px/1.5 system-ui}}
h1 {{font:clamp(2rem,6vw,4rem) Georgia;margin:0}}
main {{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr));gap:16px;align-items:start}}
details {{background:white;border:1px solid #becdc3;border-radius:12px;padding:18px;overflow-wrap:anywhere}}
summary {{cursor:pointer;font-size:1.35rem;font-weight:600}}
table {{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}}
th,td {{padding:6px 0;border-bottom:1px solid #dfe5df;text-align:left}}
td:last-child,th:last-child {{text-align:right}}
h2 {{font-size:1rem;margin-bottom:0}}
strong {{font-size:1.6rem}}
details p,aside {{font-size:.92rem}}
aside {{background:#fff3dc;color:#603f1d;padding:12px}}
</style><body>
<p>ЛабНОЦ · Малый опыт 2025 года</p><h1>{TITLE}</h1>
<p>Откройте несколько вариантов для сравнения. Владелец данных подтвердил три независимые
повторности опыта для каждого варианта. Индексы точек рисунка начинаются с нуля.</p>
<main>{''.join(section(r, book, report) for r in rows)}</main>"""
    return pack(body, ALIAS, TITLE + " · Малый опыт 2025", sources, [])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("output", type=Path, help="Каталог новой редакции")
    args = parser.parse_args()
    book, = args.inputs.glob("ЛабНОЦ 2025*.xlsx")
    report, = args.inputs.glob("ЛабНОЦ_2025_ИТОГ*.docx")
    page = render(compare(book, report), book.name, report.name)
    args.output.mkdir(parents=True, exist_ok=True)
    target = args.output / download_name(ALIAS)
    with target.open("xb") as stream:
        stream.write(page)
    print(target)
