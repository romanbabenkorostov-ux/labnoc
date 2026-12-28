"""Печать одних и тех же результатов в редактируемых документах и HTML."""
from html import escape

from docx import Document
from docx.shared import Cm, Pt, RGBColor
from openpyxl import Workbook
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.dml.color import RGBColor as Color
from pptx.enum.text import MSO_ANCHOR
from pptx.util import Inches, Pt as Points

TITLE = "3.4. Управление здоровьем почв"
INK, TEAL, PAPER, MINT, WHITE = "153533", "086653", "F5F6F0", "D9EEE4", "FFFFFF"
SOURCE = ("Код", "Исследование", "SHA-256 архива", "ID выборки", "ID модели", "Условия или ID гипотезы")
PLOTS = ("Проект CCA", "Опыт CCA", "UUID делянки", "Код CCA", "Вариант", "Обработка",
         "Повторность", "Условный код P", "Шифр ЛабНОЦ")


def _sources(folder, sources, plots):
    book = Workbook()
    book.remove(book.active)
    for title, headers, rows in (("Источники", SOURCE, sources), ("ZG-2026", PLOTS, plots)):
        if not rows:
            continue
        sheet = book.create_sheet(title)
        sheet.append(headers)
        for row in rows:
            sheet.append(row)
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = min(85, max(len(str(c.value)) for c in column)+4)
            for cell in column:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                if cell.row == 1:
                    cell.style = "Headline 3"
        sheet.freeze_panes = "B2"
        sheet.auto_filter.ref = sheet.dimensions
    book.save(folder/"sources.xlsx")


def _text(slide, left, top, width, height, text, size, color=INK, bold=False):
    frame = slide.shapes.add_textbox(*map(Inches, (left, top, width, height))).text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.auto_size = None
    frame.text = text
    for p in frame.paragraphs:
        p.font.name, p.font.size, p.font.bold = "Calibri", Points(size), bold
        p.font.color.rgb = Color.from_string(color)


def _slide(deck, page, index):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    bg = slide.background.fill
    bg.solid()
    bg.fore_color.rgb = Color.from_string(PAPER if index else INK)
    if not index:
        return slide
    _text(slide, .58, .32, 11.6, .35, "ЮФУ   /   3.4     •     "+page.topic, 14, TEAL, True)
    _text(slide, .58, .77, 12.2, .7, page.title, 28 if len(page.title) < 55 else 22, INK, True)
    _text(slide, .58, 1.53, 12.1, 1.03, page.lead, 17)
    rows = [page.columns, *page.rows]
    n = len(page.columns)
    height = min(3.12, len(rows)*.57)
    width_in = 5.3 if n == 2 else 12.12
    table = slide.shapes.add_table(len(rows), n, Inches(.58), Inches(2.64),
                                   Inches(width_in), Inches(height)).table
    widths = ([.6, .4] if n == 2 else [.33,.1,.1,.12,.12,.23] if page.topic.startswith("Модели")
              else [.15]+[.6/(n-2)]*(n-2)+[.25])
    for j, width in enumerate(widths):
        table.columns[j].width = Inches(width*width_in)
    for i, row in enumerate(rows):
        table.rows[i].height = Inches(height/len(rows))
        for j, value in enumerate(row):
            cell = table.cell(i, j)
            cell.margin_top = cell.margin_bottom = 0
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = Color.from_string(TEAL if not i else WHITE if i%2 else MINT)
            cell.text = value
            p = cell.text_frame.paragraphs[0]
            p.font.name = "Calibri"
            p.font.size = Points(13 if len(value)>20 or not i else 15)
            p.font.bold = not i or j == 0
            p.font.color.rgb = Color.from_string(WHITE if not i else INK)
    if page.topic.startswith("Перенос"):
        errors = [(name, float(value.replace(",", "."))) for name, value in page.rows if name.startswith("MAE")]
        series = CategoryChartData()
        series.categories = [k.removeprefix("MAE ") for k, _ in errors]
        series.add_series("MAE", [v for _, v in errors])
        chart = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(6.25), Inches(2.6),
                                       Inches(6.45), Inches(3.1), series).chart
        chart.has_legend = False
        chart.value_axis.minimum_scale = 0
        chart.value_axis.tick_labels.font.size = Points(11)
        chart.category_axis.tick_labels.font.size = Points(14)
        for i, point in enumerate(chart.series[0].points):
            point.format.fill.solid()
            point.format.fill.fore_color.rgb = Color.from_string(TEAL if not i else "9AAEA7")
        _text(slide, 6.32, 2.26, 6, .3, "Средняя абсолютная ошибка  ·  меньше лучше", 13, TEAL, True)
    _text(slide, .58, 5.99, 12.1, .9, page.note, 15, TEAL, True)
    _text(slide, .58, 7.01, 11.4, .3, "ЛабНОЦ     /     sources.xlsx     /     "+page.refs, 12, TEAL)
    _text(slide, 12.18, 7.01, .6, .3, f"{index:02}", 12, TEAL, True)


def render(folder, pages, sources, plots):
    _sources(folder, sources, plots)
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    cover = _slide(deck, None, 0)
    _text(cover, .8, .7, 11.5, .5, "ЮЖНЫЙ ФЕДЕРАЛЬНЫЙ УНИВЕРСИТЕТ     /     ЛабНОЦ", 17, MINT, True)
    _text(cover, .8, 2, 11.8, 1.7, TITLE, 48, WHITE, True)
    intro = ("Оценивали, какие обработки заслуживают дальнейшей проверки и насколько точно модели "
             "описывают новые наблюдения. Для каждой оценки сохранена связь с выборкой и редакцией исходных данных.")
    counts = "   ·   ".join(f"{name} — {sum(r[0].startswith(k) for r in sources)}"
                          for k, name in (("С", "Сценарии"), ("М", "Модели"), ("П", "Проверки переноса")))
    _text(cover, .8, 4.12, 11.2, 1.5, intro, 21, WHITE)
    _text(cover, .8, 6.43, 11.2, .55, counts, 19, MINT, True)
    notes = [intro, counts]
    if any(p.topic.startswith("Сценарии") for p in pages):
        notes.extend(["Сравнивали средние по вариантам одного опыта и срока. Ф1 и Ф2 обозначают загрязнённый "
                      "фон без обработки. В Зернограде использовали контроль К. НК — нанокомпозит, НС — "
                      "наносорбент, Х — хелатор, H2O2 — пероксид водорода. БП — биопрепарат, Бг и Бп — "
                      "гранулированный и порошковый биочар соответственно.",
                      "Для отбора кандидата требовались три разные единицы на вариант, неперекрывающиеся "
                      "диапазоны приоритетного показателя и отсутствие ухудшения остальных средних. "
                      "Это описательный отбор для следующего опыта. Безопасность продукции требует отдельного анализа."])
    if plots:
        notes.append(f"Для ZG-2026 сверены вариант, повторность и UUID опыта и делянки в CCA. "
                     f"Совпадений — {len(plots)}. Таблица соответствий приведена в sources.xlsx. "
                     "Сверка не подтверждает географическую преемственность с 2025 годом.")
    if any(p.topic.startswith("Модели") for p in pages):
        notes.append("Внутри опыта точность оценивали на вариантах, исключённых из обучения вместе со всеми "
                     "повторностями. Базовый прогноз равен среднему остальных вариантов. При переносе "
                     "использовали фиксированные коэффициенты и фактически измеренные факторы нового опыта. "
                     "Эта проверка не устанавливает причинную связь между обработкой и результатом.")
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2)
    section.header.paragraphs[0].text = "ЛабНОЦ   /   ЮФУ                                          Исследовательский отчёт   •   3.4"
    section.footer.paragraphs[0].text = "Коды источников приведены в приложении sources.xlsx"
    normal = doc.styles["Normal"].font
    normal.name, normal.size, normal.color.rgb = "Calibri", Pt(12), RGBColor.from_string(INK)
    doc.add_heading(TITLE, 0)
    doc.add_heading("Постановка задачи и метод", 1)
    html = ['<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<title>'+TITLE+'</title><style>body{background:#f5f6f0;color:#153533;font:17px/1.5 Segoe UI,sans-serif;'
            'max-width:1080px;margin:auto;padding:3vw}a,h2,b{color:#086653}article{padding:2em;margin:2em 0;'
            'background:white;border-radius:12px;break-inside:avoid}div{overflow:auto}table{width:100%;'
            'border-collapse:collapse}th,td{text-align:left;padding:.6em}tr:nth-child(even){background:#e8f4ed}'
            'th{background:#086653;color:white}small{color:#46685e}</style><body><h1>'+TITLE+'</h1>']
    for note in notes:
        doc.add_paragraph(note)
        html.append("<p>"+escape(note)+"</p>")
    html.append('<a href="sources.xlsx">Реестр источников и идентификаторов</a>')
    for i, page in enumerate(pages, 1):
        _slide(deck, page, i)
        doc.add_page_break()
        doc.add_paragraph(page.topic)
        doc.add_heading(page.title, 1)
        doc.add_paragraph(page.lead)
        html.append(f"<article><small>{escape(page.topic)}</small><h2>{escape(page.title)}</h2>"
                    f"<p>{escape(page.lead)}</p><div><table>")
        table = doc.add_table(rows=0, cols=len(page.columns))
        table.style = "Light Shading Accent 1"
        for j, row in enumerate([page.columns, *page.rows]):
            cells = table.add_row().cells
            tag = "td" if j else "th"
            html.append("<tr>")
            for cell, text in zip(cells, row):
                cell.paragraphs[0].add_run(text).font.size = Pt(10)
                html.append(f"<{tag}>{escape(text)}</{tag}>")
            html.append("</tr>")
        doc.add_paragraph(page.note)
        doc.add_paragraph("Источники · "+page.refs)
        html.append(f"</table></div><p><b>{escape(page.note)}</b></p><small>{escape(page.refs)}</small></article>")
    doc.save(folder/"report-3.4.docx")
    deck.save(folder/"report-3.4.pptx")
    (folder/"report-3.4.html").write_text("".join(html)+"</body></html>", "utf8")
