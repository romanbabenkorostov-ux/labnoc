"""Изолированное занятие по двум фонам § 3.2. Все числа условны."""
from contextlib import closing
from html import escape
from io import BytesIO
import json
from math import isfinite
from statistics import mean

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink

from . import lab_summaries, odses_exchange as ex, odses_profiles, workspace_pair as pair

CASES = {
    "Ф1": ("НчГРЭС", "Бенз(а)пирен", "нг/г", (255, 260, 265, 135, 140, 145)),
    "Ф2": ("Батайский полигон", "ДДТ", "мкг/кг", (330, 340, 335, 155, 165, 160)),
}
FILES = ("01_Задание.xlsx", "02_Пропуск.xlsx", "03_Первичный.xlsx", "04_Уточнение.xlsx")
SUMMARIES = ("01а_Среднее.xlsx", "01б_Среднее_и_ошибка.xlsx")
MATERIAL = "Ризосфера горчицы"
REASON = "Сверено с учебным протоколом. Исправлена опечатка."


def instructions(sheets, plan):
    nums = CASES[plan["course34"]][3]
    hints = {
        ex.PASSPORT: ["1 из 4. Сверьте фон и гипотезу.", "Передайте копию всей книги исполнителю."],
        ex.ENVIRONMENT: ["2 из 4. В C2 внесите факт — " + MATERIAL + "."],
        ex.DESIGN: ["3 из 4. Сверьте варианты и номера делянок. План не меняйте."],
        ex.REACTION: [f"D{i} — введите {v}." + (" Проверьте по протоколу." if i == 6 else "")
                      for i, v in enumerate(nums, 2)],
    }
    for name, rows in sheets.items():
        rows[0].extend(["← Назад" if name != ex.PASSPORT else "К результатам",
                        "Далее →" if name != ex.REACTION else "К началу"])
        for row, hint in zip(rows[1:], hints[name]):
            row.append(hint)


def navigation(sheet):
    index = ex.SHEETS.index(sheet.title)
    widths = ((25, 68), (12, 31, 32, 30), (8, 28, 17, 15, 17), (8, 23, 13, 16, 29, 11, 14, 19, 13))[index]
    sheet.sheet_view.showGridLines = False
    sheet.sheet_view.zoomScale = 85
    sheet.auto_filter.ref = None
    if index >= 2:
        sheet.column_dimensions["A"].hidden = True
    for j, width in enumerate((*widths, 32, 19), 1):
        sheet.column_dimensions[get_column_letter(j)].width = width
    for i, row in enumerate(sheet.rows, 1):
        sheet.row_dimensions[i].height = 40 if index else 34
        for c in row:
            c.alignment = Alignment(vertical="center", wrap_text=True)
            if i == 1:
                c.fill = PatternFill("solid", fgColor="19394A")
                c.font = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
            elif c.column > len(widths):
                c.fill = PatternFill("solid", fgColor="E0F2EF")
            elif c.value is not None:
                c.fill = PatternFill("solid", fgColor="EDF2F6" if i % 2 else "F6F8FB")
    for col, offset in ((len(widths)+1, -1), (len(widths)+2, 1)):
        c = sheet.cell(1, col)
        target = ex.SHEETS[(index+offset) % 4]
        c.hyperlink = Hyperlink(ref=c.coordinate, location=f"'{target}'!A1", display=c.value)
        c.fill = PatternFill("solid", fgColor="00685F")
        c.alignment = Alignment(horizontal="center", vertical="center")


def task(base):
    place, name, unit, _ = CASES[base]
    return dict(project=f"Учебный опыт {base} · {place}", author="Учебная группа",
                executor="Учебная лаборатория", indicator=name, unit=unit,
                hypothesis=f"{name} в ризосфере горчицы. При обработке среднее ниже, чем на фоне {base}.",
                goal="Сравнить средние двух вариантов в один срок", method="Учебный протокол М-1",
                axes="Обработка", variants=base+" без обработки\n"+base+" + НК + H₂O₂",
                control=base+" без обработки", environment=MATERIAL, plots=3, parallels=1,
                questions="Данные условные. Для уточнения числа укажите основание в столбце E.")


def create(folder, base):
    root = folder / ("Занятие_" + base)
    if not (root / "Учебная_база").exists() and any((root / name).exists() for name in FILES):
        raise ValueError("Книги без базы задания. Выберите новую папку или восстановите папку целиком.")
    path = pair.discover(root / "Учебная_база")
    with closing(pair.connect(path, True)) as db:
        orders = db.execute("SELECT id,plan,workbook FROM odses_order").fetchall()
    if not orders:
        fields = task(base)
        profile = odses_profiles.custom_profile(fields["axes"], MATERIAL, True)
        search, _ = odses_profiles.search(path, profile, fields["indicator"])
        plan = ex.prepare(path, search, fields)
        plan["course34"] = base
        file = ex.issue_plan(path, plan, root)
        uid, raw = file.stem, file.read_bytes()
        file.rename(root / FILES[0])
    else:
        if len(orders) != 1 or json.loads(orders[0][1]).get("course34") != base:
            raise ValueError("Выберите отдельную папку занятия.")
        uid, _, raw = orders[0]
        if not (root / FILES[0]).exists():
            with (root / FILES[0]).open("xb") as stream:
                stream.write(raw)
    for n, filename in enumerate(FILES[1:], 1):
        target = root / filename
        if target.exists():
            continue
        with closing(load_workbook(BytesIO(raw))) as book:
            book[ex.ENVIRONMENT]["C2"] = MATERIAL
            sheet = book[ex.REACTION]
            for i, value in enumerate(CASES[base][3], 2):
                sheet[f"D{i}"] = value
            if n == 1:
                sheet["D4"] = None
            if n < 3:
                sheet["D6"] = CASES[base][3][4] + 30
            else:
                sheet["E6"] = REASON
            with target.open("xb") as stream:
                book.save(stream)
    for spread, filename in zip((None, 2.89), SUMMARIES):
        if not (root / filename).exists():
            values = CASES[base][3]
            examples = {v: (mean(xs), spread, "SE" if spread else None, 3, "Учебная ведомость")
                        for v, xs in zip(task(base)["variants"].splitlines(), (values[:3], values[3:]))}
            lab_summaries.template(path, uid, root / filename, examples)
    if not (root / "01в_Бланк_сводки.xlsx").exists():
        lab_summaries.template(path, uid, root / "01в_Бланк_сводки.xlsx")
    return path, uid


def versions(db, uid):
    return [(digest, json.loads(rows)) for digest, rows in db.execute(
        "SELECT digest,results FROM odses_receipt WHERE order_id=? ORDER BY received,digest", (uid,))]


def accept(path, uid, source, *, preview=False):
    raw = source.read_bytes()
    with closing(load_workbook(BytesIO(raw))) as book, closing(pair.connect(path, preview)) as db, db:
        if not preview:
            db.execute("BEGIN IMMEDIATE")
        stored = db.execute("SELECT plan FROM odses_order WHERE id=?", (uid,)).fetchone()
        if not stored or ex.order_id(book) != uid:
            raise ValueError("Выберите книгу того же задания и фона.")
        plan = json.loads(stored[0])
        if plan.get("course34") not in CASES:
            raise ValueError("Нужно учебное задание.")
        actual, rows = ex.verify(book, uid, plan)
        if actual["1"][0] != MATERIAL:
            raise ValueError("Среда-окружение!C2 — укажите «" + MATERIAL + "».")
        values = ex.row_values(rows)
        for r in rows:
            x = values[r["key"]][0]
            if type(x) not in (float, int) or not isfinite(x) or x < 0:
                raise ValueError(f"{ex.REACTION}!D{r['n']} — требуется неотрицательное число.")
        history = versions(db, uid)
        for number, (_, old) in enumerate(history, 1):
            if ex.row_values(old) == values:
                return f"Повтор версии {number}. Новых измерений нет. Текущая версия {len(history)}."
        changes = []
        if history:
            previous = ex.row_values(history[-1][1])
            for row in rows:
                key = row["key"]
                x, note = values[key]
                if previous[key][0] != x:
                    if not (note or "").strip() or note == previous[key][1]:
                        raise ValueError(f"Укажите новое основание исправления в E{row['n']}.")
                    changes.append(f"D{row['n']} · {previous[key][0]} → {x}")
        if not preview:
            ex.store_return(db, uid, source.name, raw, actual, rows)
        return ("Проверено. Записи нет." if preview else f"Принята версия {len(history)+1}.") + (
            " 6 измерений. " + ", ".join(changes))


def summary(path, uid):
    with closing(pair.connect(path, True)) as db:
        plan = json.loads(db.execute("SELECT plan FROM odses_order WHERE id=?", (uid,)).fetchone()[0])
        history = versions(db, uid)
    keys = ex.plan_rows(uid, plan)
    rows = []
    for n, (digest, version) in enumerate(history, 1):
        values = ex.row_values(version)
        nums = [values[k[0]][0] for k in keys]
        a, b = mean(nums[:3]), mean(nums[3:])
        rows.append((n, a, b, b-a, digest[:12]))
    return rows


def interpretation(diff):
    if diff < 0:
        return "Среднее при обработке ниже фона. Направление согласуется с гипотезой."
    if diff > 0:
        return "Среднее при обработке выше фона. Направление противоречит гипотезе."
    return "Средние равны. Снижение не наблюдается."


def report(path, uid):
    from .soil_conclusion import table
    rows = summary(path, uid)
    if not rows:
        raise ValueError("Сначала примите заполненную книгу.")
    with closing(pair.connect(path, True)) as db:
        plan = json.loads(db.execute("SELECT plan FROM odses_order WHERE id=?", (uid,)).fetchone()[0])
        history = versions(db, uid)
    data = []
    for n, (digest, version) in enumerate(history, 1):
        values = ex.row_values(version)
        for key, variant, plot, sample, _ in ex.plan_rows(uid, plan):
            data.append((n, variant, plot, sample, *values[key], digest[:12]))
    html = ('<!doctype html><html lang="ru"><meta charset="utf-8"><title>Учебный опыт</title>'
            '<style>body{font:17px Calibri,sans-serif;margin:4%;color:#183546}th,td{padding:8px;'
            'border:1px solid #c0d3d9}th{background:#e8f4f3}table{border-collapse:collapse}</style>'
            f'<h1>{escape(plan["project"])}</h1><p>{escape(plan["hypothesis"])}</p>'
            f'<p>Условные значения, {escape(plan["unit"])}. Текущая версия {len(rows)}. '
            f'Разность средних {rows[-1][3]:.6g}. {interpretation(rows[-1][3])} '
            'Один срок не позволяет оценить динамику. Статистическая значимость не проверялась.</p>'
            + table(("Версия", "Фон", "Обработка", "Разность", "Квитанция"), rows)
            + '<h2>Сводки и пересчёт по первичным измерениям</h2>'
            + '<p>С — сообщение лаборатории, П — версия первичных данных. Сводки не входят в число делянок. '
              'SD — выборочное стандартное отклонение, SE — ошибка среднего. Допуск сверки 0,005.</p>'
            + table(lab_summaries.HEADERS, lab_summaries.reconcile(path, uid))
            + '<h2>Проверка по делянкам</h2>'
            + table(("Версия", "Вариант", "Делянка", "Проба", "Значение", "Основание", "Квитанция"), data)
            + '<p>Для оценки эффективности нужны исходные замеры, повторные обследования обеих групп, '
              'биологические показатели и продуктивность. Доза не назначается.</p></html>')
    return html
