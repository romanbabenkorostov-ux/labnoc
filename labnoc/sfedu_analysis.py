"""Анализ одной редакции архива ЮФУ без изменения первичных измерений."""
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
import json
from typing import NamedTuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import sfedu_archive as archive, workspace_pair as pair

RELATIONS = ("Уточняет", "Требует", "Исключает")
EVIDENCE = ("Поддерживает", "Противоречит", "Недостаточно данных")
REMOVE = "Снять связь"
CONFLICT = "Конфликт решений"
COLUMNS = ("Показатель", "Значение", "Единица", "Год", "Вариант", "Материал", "Повторность",
           "Вид записи", "Объект учёта", "Лист", "Ячейка", "Книга", "Формула Excel", "Решение о связи")
FILTERS = (0, 3, 4, 5, 6, 7, 8, 9, 2)


class Node(NamedTuple):
    uid: str
    title: str
    author: str
    recorded: str
    criteria: str
    selection: str | None


def rows(data, history):
    """Одна строка — одна ячейка. Год для полевых блоков не выводим из имени файла."""
    labels = {}
    for key, (year, variant, obj, rep, indicator) in data.samples.items():
        labels[key] = (indicator, data.units.get(key, "Уточнить"), year, variant, obj, rep, "Модель")
    for key, (block, variant, *other) in data.field.items():
        obj, rep, indicator = other if len(other) == 3 else ("", *other)
        labels[key] = (indicator, data.units.get(key, "Уточнить"), "", variant, obj, rep, block)
    for _, _, _, year, variant, indicator, unit, _, _, delta, sid, sheet, addr in data.npk:
        labels[sid, sheet, addr] = (indicator, unit, int(year), variant, "", "",
                                    "Сводка NPK" if not delta else "Расхождение NPK")
    result = {}
    for key, (indicator, unit, year, variant, obj, rep, kind) in labels.items():
        sid, sheet, addr = key
        value, formula = data.cells[key]
        active = archive.current(history.get(pair.dumps(key), []))
        link, decision = "", ""
        if len(active) > 1:
            link = CONFLICT
        elif active:
            decision = active[0][0]
            if active[0][4] != "Связь снята":
                link = active[0][4]
        if formula:
            kind += " · формула"
        if key in data.remarks:
            kind += " · " + data.remarks[key]
        result[key] = (indicator, value, unit, year, variant, obj, rep, kind, link,
                       sheet, addr, data.sources[sid][0], formula or "", decision)
    return result


def select(records, filters):
    return {key: row for key, row in records.items()
            if all(not wanted or row[i] in wanted for i, wanted in filters.items())}


def summary(records):
    values = list(records.values())
    links = {r[8] for r in values} - {"", CONFLICT}
    linked = [(r[8], r[0], r[2], r[3], r[5]) for r in values if r[8] in links]
    return (f"Ячеек {len(values)} · разных шифров {len(links)} · без связи {sum(not r[8] for r in values)}"
            f" · возможных повторов {len(linked) - len(set(linked))}"
            f" · конфликтов {sum(r[8] == CONFLICT for r in values)} · без числа "
            f"{sum(type(r[1]) not in (int, float) for r in values)} · формул {sum(bool(r[12]) for r in values)}")


def save(path, data, title, author, criteria, records=None, *, grouped=False, finding=None):
    if not all(s.strip() for s in (title, author, criteria)):
        raise ValueError("Укажите название, автора и условия проверки или состав выборки")
    uid = pair.uuid7()
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        selection = None
        if records is not None:
            if not records:
                raise ValueError("Пустую выборку сохранить нельзя")
            actual = rows(data, archive.history(db, data.digest))
            if any(actual.get(k) != r for k, r in records.items()):
                raise ValueError("Сопоставления изменились. Обновите выборку и проверьте строки.")
            if any(r[8] == CONFLICT for r in records.values()):
                raise ValueError("Разрешите конфликт в матрице или исключите спорные записи")
            selection = pair.dumps(list(records.items()))
        db.execute("INSERT INTO sfedu_analysis VALUES (?,?,?,?,?,?,?)",
                   (uid, data.digest, title.strip(), author.strip(), datetime.now(timezone.utc).isoformat(),
                    criteria.strip(), selection))
        if grouped:
            from .sfedu_groups import VERSION, calculate
            if not records:
                raise ValueError("Для расчёта нужна выборка")
            db.execute("INSERT INTO sfedu_groups VALUES (?,?,?)",
                       (uid, VERSION, pair.dumps(calculate(records))))
        if finding is not None:
            question, reason = finding
            if not grouped or not question.strip():
                raise ValueError("Для вывода нужны групповой расчёт и гипотеза")
            hypothesis = pair.uuid7()
            db.execute("INSERT INTO sfedu_analysis VALUES (?,?,?,?,?,?,NULL)",
                       (hypothesis, data.digest, question, author.strip(),
                        datetime.now(timezone.utc).isoformat(), criteria.strip()))
            archive.record_review(db, data.digest, pair.dumps(["Граф", hypothesis, uid]),
                                  [], author, "Поддерживает", reason)
    return uid


def group_report(path, uid):
    with closing(pair.connect(path, True)) as db:
        row = db.execute("SELECT method, results FROM sfedu_groups WHERE sample=?", (uid,)).fetchone()
    if row:
        return row[0], json.loads(row[1])


def snapshot(node):
    entries = json.loads(node.selection)
    records = {tuple(k): tuple(row) for k, row in entries}
    if not records or len(entries) != len(records) or any(
            len(k) != 3 or len(r) != len(COLUMNS) or k[1:] != r[9:11] for k, r in records.items()):
        raise ValueError("Повреждён состав выборки")
    return records


def graph(db, digest):
    nodes = {r[0]: Node(*r) for r in db.execute(
        "SELECT id,title,author,recorded,criteria,selection FROM sfedu_analysis WHERE archive=? ORDER BY recorded,id",
        (digest,))}
    links = {}
    for key, records in archive.history(db, digest).items():
        if not key.startswith('["Граф",'):
            continue
        _, source, target = json.loads(key)
        if source in nodes and target in nodes:
            active = archive.current(records)
            links[source, target] = (active[0][4] if len(active) == 1 else CONFLICT, records)
    return nodes, links


def connect(path, digest, source, target, relation, seen, author, reason):
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        nodes, links = graph(db, digest)
        if source == target or source not in nodes or target not in nodes or nodes[source].selection:
            raise ValueError("Выберите гипотезу и другой объект этой редакции")
        choices = EVIDENCE if nodes[target].selection else RELATIONS
        if relation not in (*choices, REMOVE):
            raise ValueError("Неподходящий тип связи")
        if relation == REMOVE and not seen:
            raise ValueError("Связь ещё не установлена")
        if relation in RELATIONS[:2]:
            pending, visited = [target], set()
            while pending:
                node = pending.pop()
                if node == source:
                    raise ValueError("Циклическая зависимость гипотез")
                if node not in visited:
                    visited.add(node)
                    pending.extend(b for (a, b), (kind, _) in links.items() if a == node and kind in RELATIONS[:2])
        archive.record_review(db, digest, pair.dumps(["Граф", source, target]), seen, author, relation, reason)


def export(path, digest, node, extra=(), *, guided=False):
    book = Workbook()
    sheet = book.active
    sheet.title = "Выборка"
    meta = book.create_sheet("Паспорт")
    for name, value in (("Название", node.title), ("Автор", node.author), ("Зафиксировано", node.recorded),
                        ("Состав", node.criteria), ("ID", node.uid), ("SHA-256 архива", digest)):
        meta.append([name, value])
    sheet.append(COLUMNS)
    for row in snapshot(node).values():
        sheet.append(row)
    sheet.auto_filter.ref = sheet.dimensions
    for title, headers, rows in extra:
        page = book.create_sheet(title)
        page.append(headers)
        for row in rows:
            page.append(row)
        page.auto_filter.ref = page.dimensions
    for page in book:
        if not guided:
            page.freeze_panes = "B2"
        for column in range(1, page.max_column + 1):
            width = 24
            if page.title in ("Паспорт", "Достаточность", "Модель", "Итоги", "Методика"):
                width = 44 if column == 1 else 85
            elif page.title == "Выборка" and column in (10, 12):
                width = 45
            page.column_dimensions[get_column_letter(column)].width = width
        for line in page:
            for cell in line:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                if page.title == "Паспорт" and cell.column == 1 or page.title != "Паспорт" and cell.row == 1:
                    cell.font = Font(bold=True, color="FFFFFF")
                    cell.fill = PatternFill("solid", fgColor="14594F")
                if page.title in ("Паспорт", "Достаточность", "Модель", "Итоги", "Методика") or cell.row == 1:
                    cell.alignment = Alignment(wrap_text=True, vertical="center")
                if page.title == "Сочетания" and isinstance(cell.value, float):
                    cell.number_format = "0.0000"
    if guided:
        from .sfedu_workbook_guide import annotate
        annotate(book)
    stream = BytesIO()
    book.save(stream)
    with path.open("xb") as file:
        file.write(stream.getvalue())
