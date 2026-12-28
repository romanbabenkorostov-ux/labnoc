"""Проверка двух книг CCA, хранение и выдача неизменённого ответа."""
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path

from . import cca_sheet as sheet, workspace_pair as pair


def _blob(path):
    with Path(path).open("rb") as stream:
        return stream.read(10_000_001)


def prepare(original, answer):
    blank, filled = sheet._read(original), sheet._read(answer)
    names = ["Задание", "Первичные", "Средние", "С отклонениями", "Ресурсы", "Роли"]
    if blank.sheetnames != names or [s.max_column for s in blank] != [2,13,15,15,13,6]:
        raise ValueError("Выберите исходное задание CCA с шестью листами.")
    base = ("Вариант","Делянка","Код","Показатель","Ед.","Метод","Слой","Срок / BBCH",
            "Дата отбора","Объект / проба","Источник, лист и ячейка")
    headers = {
        "Первичные": base + ("Значение","Повтор прибора"),
        "Средние": base + ("Среднее","Число проб","SD","SE"),
        "С отклонениями": base + ("Среднее","Отклонение ±","Значение","Метод расчёта"),
        "Ресурсы": ("№","Операция","Машина","Госномер","Материал","Норма","Дата","Исполнитель",
                    "Машино-часы","ГСМ, л","Расход материала","Ед.","Документ"),
        "Роли": ("Функция","Участник","UUID","С","По","Редакция назначения"),
    }
    for name, header in headers.items():
        if next(blank[name].values) != header:
            raise ValueError(f"{name} · Незнакомая редакция заголовков CCA")
    for book in (blank, filled):
        for name in ("Задание","Роли"):
            if name not in book or any(c.data_type in ("f","e") for r in book[name] for c in r):
                raise ValueError(f"{name} · Проверьте сведения о выдаче")
    info = blank["Задание"]
    ticket, project, trial = (info[key].value for key in ("B1","B2","B3"))
    if (info["A1"].value != "Задание CCA" or not all(sheet.is_uuid7(k) for k in
            (ticket, trial, info["B16"].value)) or not isinstance(project, str) or not project.strip()
            or info["B17"].value != info["B16"].value or info["B18"].value is not None
            or not isinstance(info["B6"].value, str)):
        raise ValueError("Проверьте UUIDv7 задания, опыта и исполнителя исходного бланка CCA.")
    if info["B19"].value is not None and not sheet.is_uuid7(info["B19"].value):
        raise ValueError("Неверный UUIDv7 автора выдачи.")
    for ws in list(blank)[1:5]:
        fixed = 6 if ws.title == "Ресурсы" else 8
        if any(c.value is not None and not (ws.title == "С отклонениями" and c.column == 14
                and c.data_type == "f") for row in ws.iter_rows(min_row=2, min_col=fixed+1) for c in row):
            raise ValueError("Первым выберите незаполненный оригинал, полученный от координатора CCA.")
    _, records = sheet.compare(blank, filled)
    digest = sha256(answer).hexdigest()
    claims = list(sheet.claims(filled, digest, records))
    if info.max_row >= 21 and (not sheet.is_uuid7(info["B21"].value) or len(records) != 1):
        raise ValueError("Исправление должно ссылаться на прежнее задание и содержать одну строку.")
    return ticket, project, trial, claims, len(records)


def receive(database, original, answer):
    ticket, project, trial, claims, count = prepare(original, answer)
    sha = sha256(original).hexdigest()
    digest = sha256(answer).hexdigest()
    with closing(pair.connect(database)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT original_sha256,file_sha256,returned FROM cca_sheet WHERE ticket=?",
                           (ticket,)).fetchone()
        if old:
            if old[0] != sha:
                raise ValueError("Под этим UUID уже зарегистрирован другой оригинал.")
            if old[1] != digest:
                book = sheet._read(answer)
                previous = sheet._read(old[2])
                blank = sheet._read(original)
                def signature(w):
                    return (sheet.performer(w["Задание"]), Counter((n,tuple(r)) for n,_,r in sheet.compare(blank,w)[1]))
                if signature(book) != signature(previous):
                    raise ValueError("Ответ отличается. Запросите в CCA новое задание на исправление.")
            return ticket, False
        conn.execute("INSERT INTO cca_sheet(ticket,project,trial,original,original_sha256,returned,file_sha256,row_count)"
                     " VALUES(?,?,?,?,?,?,?,?)",(ticket,project,trial,original,sha,answer,digest,count))
        conn.executemany("INSERT INTO cca_claim VALUES(?,?,?)",
                         [(ticket,r["observation"],sheet.jsonl([r]).decode().strip()) for r in claims])
    return ticket, True


def entries(database):
    with closing(pair.connect(database,True)) as conn:
        return conn.execute("SELECT ticket,project,row_count,recorded FROM cca_sheet ORDER BY recorded DESC,ticket DESC").fetchall()


def read(database, ticket):
    with closing(pair.connect(database,True)) as conn:
        hit = conn.execute("SELECT original,original_sha256,returned,file_sha256,row_count FROM cca_sheet WHERE ticket=?",
                           (ticket,)).fetchone()
        stored = {k:json.loads(p) for k,p in conn.execute(
            "SELECT observation,payload FROM cca_claim WHERE ticket=?", (ticket,))}
    if not hit or sha256(hit[0]).hexdigest() != hit[1] or sha256(hit[2]).hexdigest() != hit[3]:
        raise ValueError("Проверьте целостность ведомости в архиве.")
    key, _, _, rows, count = prepare(hit[0],hit[2])
    if key != ticket or count != hit[4] or stored != {r["observation"]:r for r in json.loads(json.dumps(rows,default=str))}:
        raise ValueError("Состав записей не соответствует книгам. Проверьте версии архива.")
    return hit[2], rows


def export(database, ticket, path, *, trace=False):
    answer, rows = read(database,ticket)
    with Path(path).open("xb") as stream:
        stream.write(sheet.jsonl(rows) if trace else answer)
