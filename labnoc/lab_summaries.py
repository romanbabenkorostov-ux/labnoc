"""Сверка сводок одного задания ODSES с отдельными версиями первичных данных."""
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
import json
from math import isfinite, sqrt
from statistics import mean, stdev

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from . import odses_exchange as ex, workspace_pair as pair

COLUMNS = ("Вариант", "Показатель", "Единица", "Среднее", "±", "Тип ±", "n", "Источник / пояснение")
HEADERS = ("Источник", "Вариант", "Среднее", "±", "Тип", "n", "Сверка с первичными")
KINDS = ("SD", "SE", "Не указан")


def design(db, uid):
    row = db.execute("SELECT plan FROM odses_order WHERE id=?", (uid,)).fetchone()
    if not row:
        raise ValueError("Задание не найдено.")
    plan = json.loads(row[0])
    groups = {}
    for key, variant, plot, _, _ in ex.plan_rows(uid, plan):
        if plot in groups.setdefault(variant, {}):
            raise ValueError("Сначала разграничьте технические параллели и независимые делянки.")
        groups[variant][plot] = key
    return plan, groups


def template(path, uid, target, examples=None):
    with closing(pair.connect(path, True)) as db:
        plan, groups = design(db, uid)
    with closing(Workbook()) as book:
        sheet = book.active
        sheet.title = "Сводка"
        sheet.append(["Задание", uid])
        sheet.merge_cells("B1:H1")
        sheet.append(list(COLUMNS))
        for variant in groups:
            sheet.append([variant, plan["indicator"], plan["unit"], *(examples or {}).get(variant, ())])
        for j, width in enumerate((28, 22, 14, 14, 12, 16, 8, 41), 1):
            sheet.column_dimensions[sheet.cell(2, j).column_letter].width = width
        for row in sheet.iter_rows(min_row=2, max_col=8):
            for c in row:
                if isinstance(c.value, str):
                    c.data_type = "s"
                header = c.row == 2
                c.fill = PatternFill("solid", fgColor="174252" if header else
                                     "FFF2BE" if c.column >= 4 else "E0F2EF")
                c.font = Font(name="Calibri", size=11, bold=header, color="FFFFFF" if header else "153642")
                c.alignment = Alignment(wrap_text=True, vertical="center")
                sheet.row_dimensions[c.row].height = 36
        check = DataValidation(type="list", formula1='"SD,SE,Не указан"', allow_blank=True)
        sheet.add_data_validation(check)
        check.add(f"F3:F{sheet.max_row}")
        sheet.freeze_panes = "D3"
        note = book.create_sheet("Пояснения")
        note.column_dimensions["A"].width = 110
        for line in ("Одна строка на вариант одного задания. Указывайте только полученные сведения.",
                     "D — среднее. Если разброс не прислан, оставьте E и F пустыми.",
                     "E — число после ±. В F выберите SD (стандартное отклонение) или SE (ошибка среднего).",
                     "Если смысл ± неизвестен, выберите «Не указан». Программа не угадывает тип.",
                     "G — число независимых делянок, если оно известно. H — протокол или пояснение.",
                     "Для сверки заносите значения с точностью до сотых. Первичные числа верните в отдельном задании ODSES."):
            note.append([line])
        with target.open("xb") as stream:
            book.save(stream)


def numeric(value):
    return type(value) in (float, int) and isfinite(value)


def receive(path, uid, source):
    content = source.read_bytes()
    with closing(load_workbook(BytesIO(content))) as book, closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        plan, groups = design(db, uid)
        if "Сводка" not in book.sheetnames or book["Сводка"]["B1"].value != uid:
            raise ValueError("Нужна сводка выбранного задания.")
        sheet = book["Сводка"]
        if sheet.max_column != 8 or tuple(c.value for c in sheet[2]) != COLUMNS:
            raise ValueError("Изменены столбцы сводки.")
        records = {}
        for i, cells in enumerate(sheet.iter_rows(min_row=3), 3):
            variant, name, unit, value, spread, kind, n, note = (c.value for c in cells)
            if variant not in groups or variant in records or (name, unit) != (plan["indicator"], plan["unit"]):
                raise ValueError(f"Сводка!A{i} — проверьте вариант, показатель и единицу.")
            if any(c.data_type in ("f", "e") for c in cells):
                raise ValueError(f"Строка {i} — замените формулы и ошибки Excel числами.")
            if value is None and all(x is None for x in (spread, kind, n, note)):
                continue
            if not numeric(value) or (plan.get("course34") and value < 0):
                raise ValueError(f"Сводка!D{i} — проверьте среднее.")
            if n is not None and (type(n) is not int or n < 1):
                raise ValueError(f"Сводка!G{i} — n должно быть положительным целым.")
            if spread is not None:
                kind = kind or "Не указан"
                if not numeric(spread) or spread < 0 or kind not in KINDS or (n == 1 and kind in ("SD", "SE")):
                    raise ValueError(f"Сводка!E{i} — проверьте разброс, его тип и число повторностей.")
            elif kind is not None:
                raise ValueError(f"Сводка!E{i} — отсутствует величина после ±.")
            if not isinstance(note, str) or not note.strip():
                raise ValueError(f"Сводка!H{i} — укажите источник.")
            records[variant] = (value, spread, kind, n, note.strip())
        if not records:
            raise ValueError("Нет средних для записи.")
        raw = pair.dumps(records)
        if any(json.loads(old) == json.loads(raw) for old, in db.execute(
                "SELECT observations FROM odses_summary WHERE order_id=?", (uid,))):
            return "Повтор сводки. Новых записей нет."
        db.execute("INSERT INTO odses_summary VALUES (?,?,?,?,?,?,?)",
                   (pair.uuid7(), uid, datetime.now(timezone.utc).isoformat(), source.name,
                    content, pair.digest(content), raw))
    return f"Принята сводка. Вариантов — {len(records)}. Первичные измерения не добавлены."


def reconcile(path, uid):
    with closing(pair.connect(path, True)) as db:
        _, groups = design(db, uid)
        summaries = db.execute("""SELECT filename,observations FROM odses_summary
                                WHERE order_id=? ORDER BY received,id""", (uid,)).fetchall()
        receipts = db.execute("""SELECT results FROM odses_receipt
                               WHERE order_id=? ORDER BY received,digest""", (uid,)).fetchall()
    result = []
    original = []
    for number, (filename, raw) in enumerate(summaries, 1):
        for variant, fields in json.loads(raw).items():
            value, spread, kind, n, note = fields
            result.append((f"С{number} · {filename}", variant, value, spread, kind or "Среднее", n, note))
            original.append((number, variant, value, spread, kind, n))
    for index, (raw,) in enumerate(receipts, 1):
        values = ex.row_values(json.loads(raw))
        for variant, keys in groups.items():
            xs = [values[key][0] for key in keys.values()]
            label = f"П{index} · делянки"
            if not all(numeric(v) for v in xs):
                result.append((label, variant, None, None, None, None, "Неполный числовой ряд"))
                continue
            n = len(xs)
            avg = mean(xs)
            sd = stdev(xs) if n > 1 else None
            se = sd / sqrt(n) if sd is not None else None
            checks = []
            for number, group, value, spread, kind, count in original:
                if group != variant:
                    continue
                issues = []
                if count is not None and n != count:
                    issues.append("n отличается")
                if abs(avg-value) > 0.005:
                    issues.append("среднее отличается")
                if spread is not None:
                    calc = {"SD": sd, "SE": se}.get(kind)
                    if calc is None:
                        issues.append("± не проверено")
                    elif abs(calc-spread) > 0.005:
                        issues.append(kind + " отличается")
                checks.append(f"С{number} — " + (", ".join(issues) or "совпадает"))
            result.append((label, variant, round(avg, 4), round(sd, 4) if sd is not None else None,
                           f"SD · SE {se:.4g}" if se is not None else "Нет SD", n, ". ".join(checks)))
    return result
