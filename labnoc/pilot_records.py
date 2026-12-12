"""Чтение разделов SQLite и сохранение выборки."""
import json
import sqlite3
from contextlib import closing

from openpyxl import Workbook

SECTIONS = ("ИПБС 2024", "Диаграммы 2025", "Сотрудники КЕК")


def records(path, section):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if section == SECTIONS[0]:
            return ("Металл", "Форма", "Уровень", "ИПБС, %", "Лист", "Ячейка", "Блок Word", "Редакция"), list(
                db.execute("SELECT metal,form,level,value,sheet,cell,block,revision FROM observation ORDER BY revision,row_num,col_num,component"))
        if section == SECTIONS[1]:
            rows = []
            for source, payload in db.execute("SELECT source,payload FROM chart_point_2025 ORDER BY source,part,series,point_index"):
                r = json.loads(payload)
                rows.append((r["figure"], r["variant"], r["indicator"], r["series"], float(r["chart_raw"]),
                             r["sheet"], ", ".join(r["cells"]), source))
            return ("Рисунок", "Вариант", "Показатель", "Ряд", "Значение диаграммы", "Лист", "Ячейки", "Источник"), rows
        rows = []
        for uid, name, payload, source in db.execute("SELECT uuid,name,payload,source FROM kek_person ORDER BY name,source"):
            p = json.loads(payload)
            org = ", ".join(dict.fromkeys(c["Организация / подразделение"] for c in p["contributions"]))
            rows.append((name, uid, org, p["code"], p["status"], len(p["contributions"]), p["row"], source))
        return ("ФИО", "UUID7", "Подразделение", "Код", "Статус источника", "Строк вклада", "Строка wel-card", "Источник"), rows


def save_book(path, headers, rows):
    book = Workbook()
    sheet = book.active
    sheet.title = "Выборка"
    for row in (headers, *rows):
        sheet.append(row)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    book.save(path)
