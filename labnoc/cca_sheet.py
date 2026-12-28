"""Ведомость CCA. Общий код проверки и трассировки для CCA и ЛабНОЦ."""
from datetime import date, datetime
from io import BytesIO
import json
import math
from uuid import UUID
from zipfile import ZipFile

from openpyxl import load_workbook


def is_uuid7(value):
    try:
        return UUID(str(value)).version == 7
    except ValueError:
        return False


def _read(blob):
    try:
        if len(blob) > 10_000_000:
            raise ValueError
        with ZipFile(BytesIO(blob)) as archive:
            items = archive.infolist()
            if (len(items) > 200 or sum(i.file_size for i in items) > 32_000_000
                    or any(i.filename.lower().endswith(".bin") or "externalLinks/" in i.filename for i in items)):
                raise ValueError
        book = load_workbook(BytesIO(blob), keep_links=False)
        if any(s.max_column > 15 or s.max_row > 30000 for s in book):
            raise ValueError
        return book
    except Exception as exc:
        raise ValueError("Нужна корректная книга задания XLSX до 10 МБ без макросов и внешних книг") from exc


def _check(name, i, row):
    resource = name == "Ресурсы"
    def fail(col, reason):
        raise ValueError(f"{name}!{col}{i} · {reason}")
    required = "BGHM" if resource else "CDEFIJKL"
    numbers = "IJK" if resource else "L"
    if resource:
        if all(row[k] is None for k in (8,9,10)):
            fail("I", "Укажите часы, топливо или расход")
        if row[8] is not None or row[9] is not None:
            required += "C"
        if row[10] is not None:
            required += "EL"
    elif name == "Средние":
        required += "M"
        numbers += "MNO"
    elif name == "С отклонениями":
        required += "MO"
        numbers += "M"
    for col in required:
        value = row[ord(col)-65]
        if value is None or not str(value).strip():
            fail(col, "Пропуск обязательного значения")
    for col in numbers:
        value = row[ord(col)-65]
        if value is None:
            continue
        if type(value) not in (int,float) or not math.isfinite(value):
            fail(col, "Требуется число")
        if (resource or name == "Средние" and col != "L") and value < 0:
            fail(col, "Отрицательное значение недопустимо")
        if name == "Средние" and col == "M" and (value < 1 or value % 1):
            fail(col, "Требуется целое число проб от 1")
    k = 6 if resource else 8
    try:
        d = row[k]
        row[k] = (d.date() if isinstance(d, datetime) else date.fromisoformat(str(d))).isoformat()
    except ValueError:
        fail("G" if resource else "I", "Укажите дату в Excel или ГГГГ-ММ-ДД")
    if name == "С отклонениями":
        row[13] = row[11] + row[12]
        if not math.isfinite(row[13]):
            fail("N", "Проверьте сумму")
    return tuple(row[:8]+[row[12]]) if resource else tuple(row[:10]+[row[12] if name=="Первичные" else None])


def performer(info):
    if info.max_row < 16:
        return None, None, None
    original = info["B16"].value
    actual = info["B17"].value
    reason = info["B18"].value
    if not original and not actual and not reason:
        return None, None, None
    if not is_uuid7(actual) or str(UUID(str(actual))) != str(actual).lower():
        raise ValueError("Задание!B17 · Введите UUIDv7 фактического исполнителя")
    actual = actual.lower()
    if reason is not None and (not isinstance(reason, str) or info["B18"].data_type != "s"):
        raise ValueError("Задание!B18 · Укажите текстовое основание")
    if actual != original and not (reason or "").strip():
        raise ValueError("Задание!B18 · Укажите основание замены исполнителя")
    return original, actual, (reason or "").strip()


def compare(original, book, current=None):
    info = original["Задание"]
    ticket = info["B1"].value
    if current is None:
        current = original
    if book.sheetnames != original.sheetnames:
        raise ValueError("Изменены состав или порядок листов")
    identity = performer(book["Задание"])
    if current is not original:
        current["Задание"]["B1"] = ticket
    records, seen, forms = [], set(), {}
    for sheet in original:
        name = sheet.title
        other = book[name]
        template = list(sheet.values)
        planned = [tuple(None if x == "" else x for x in r) for r in current[name].values]
        if name == "Задание":
            planned = planned[:7] + template[7:]
        if name != "Роли" and planned != template:
            raise ValueError(f"{name} · План изменился. Сверьте редакцию и выдайте новое задание")
        if name in ("Задание", "Роли"):
            supplied = list(other.values)
            if name == "Задание":
                if len(template) == 15:
                    supplied = supplied[:15] if all(not any(r) for r in supplied[15:]) else supplied
                elif len(supplied) == len(template) and other.max_column == 2:
                    for idx in (16,17):
                        supplied[idx] = (supplied[idx][0], template[idx][1])
            if template != supplied:
                raise ValueError(f"{name} · Изменены сведения о выдаче")
            continue
        width = sheet.max_column
        if other.max_column != width or tuple(c.value for c in other[1]) != template[0]:
            raise ValueError(f"{name} · Изменены столбцы")
        fixed = 6 if name == "Ресурсы" else 8
        keys = {r[:fixed] for r in template[1:]}
        for i, cells in enumerate(other.iter_rows(min_row=2), 2):
            row = [c.value for c in cells]
            for c in cells:
                if c.data_type in ("f", "e") and not (
                        name == "С отклонениями" and c.column == 14 and
                        c.value == f'=IF(COUNT(L{i}:M{i})=2,L{i}+M{i},"")'):
                    raise ValueError(f"{name}!{c.coordinate} · Формула или ошибка Excel")
            if name == "С отклонениями":
                if row[13] is not None and cells[13].data_type != "f":
                    raise ValueError(f"{name}!N{i} · Итог вычисляется автоматически")
                row[13] = None
            if tuple(row[:fixed]) in keys and all(x is None for x in row[fixed:]):
                continue
            if all(x is None for x in row):
                continue
            if not any(all(a == b or a is None and (j >= 2 or name == "Ресурсы")
                           for j,(a,b) in enumerate(zip(key,row))) for key in keys):
                raise ValueError(f"{name}!A{i} · Строка не соответствует заданию")
            key = _check(name, i, row)
            if name != "Ресурсы":
                sample = (row[0], row[2], row[6], row[8], row[9])
                if forms.setdefault(sample, name) != name:
                    raise ValueError(f"{name}!J{i} · Проба уже представлена на листе «{forms[sample]}»")
            if key in seen:
                raise ValueError(f"{name}!A{i} · Повтор результата или операции")
            seen.add(key)
            records.append([name, i, row])
    if not records:
        raise ValueError("Нет заполненных строк")
    who = info["B6"].value
    if identity[0] != identity[1]:
        who += f" · замена {identity[1]} · {identity[2]}"
    return who, records


def claims(book, digest, records):
    """Перенос из ведомости не доказывает первичность или решение эксперта."""
    info = book["Задание"]
    ticket = info["B1"].value
    given, actual, _ = performer(info)
    for name, line, row in records:
        resource = name == "Ресурсы"
        prefix = f"urn:uuid:{ticket}#"
        common = dict(ticket=ticket, project=info["B2"].value, trial=info["B3"].value,
                      protocol_revision=info["B4"].value, protocol_hash=info["B5"].value,
                      protocol_status=info["B7"].value, assigned=given, performer=actual,
                      issuer=info["B19"].value, file_sha256=digest, sheet=name, row=line,
                      status=None, status_by=None, check_outcome="not_checked", fraction=None,
                      document_revision=None, corrected=False,
                      prior_ticket=info["B21"].value if info.max_row >= 21 else None,
                      prior_row=info["B22"].value if info.max_row >= 22 else None)
        if resource:
            for index, key, unit in ((8,"machine_hours","ч"),(9,"fuel","л"),(10,"material",row[11])):
                if row[index] is None:
                    continue
                cell = chr(65+index) + str(line)
                yield dict(common, subject="urn:uuid:"+info["B3"].value, predicate=key,
                           value=row[index], raw_value=str(row[index]), unit=unit, raw_unit=unit,
                           time=row[6], layer=None, method=None, source=row[12], source_ref=row[12],
                           data_origin="transcribed", value_origin="resource", cell=cell,
                           observation=prefix+"resource-"+cell, operation=row[1], operation_no=row[0],
                           machine=row[2], material=row[4], dose=row[5])
            continue
        origin = {"Первичные":"primary","Средние":"mean","С отклонениями":"mean_deviation"}[name]
        computed = origin == "mean_deviation"
        cell = ("N" if computed else "L") + str(line)
        yield dict(common, subject="urn:uuid:"+info["B3"].value, predicate=row[2],
                   property_name=row[3], variant=row[0], plot=row[1], sample=row[9],
                   value=row[13] if computed else row[11], raw_value=str(row[11]), unit=row[4],
                   raw_unit=row[4], time=row[8], timing=row[7], layer=row[6], method=row[5],
                   source=row[10], source_ref=row[10], data_origin="calculated" if computed else "transcribed",
                   value_origin=origin, cell=cell, observation=prefix+origin+"-"+cell,
                   instrument_repeat=row[12] if origin=="primary" else None,
                   n=row[12] if origin=="mean" else None, sd=row[13] if origin=="mean" else None,
                   se=row[14] if origin=="mean" else None, basis_mean=row[11] if computed else None,
                   signed_deviation=row[12] if computed else None, calculation=row[14] if computed else None)


def jsonl(rows):
    return "".join(json.dumps(r, ensure_ascii=False, allow_nan=False, default=str) + "\n" for r in rows).encode("utf8")
