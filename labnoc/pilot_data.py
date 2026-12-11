"""Наполнение базы «ПочваКонтроля» из локальной поставки ЛабНОЦ и КЕК."""
import argparse
import hashlib
import json
import os
from tempfile import TemporaryDirectory
from html.parser import HTMLParser
from pathlib import Path
from uuid import UUID

from . import chart_check2025, provenance


class InternalSheets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.active = dict(attrs).get("id") == "x-int"

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = False

    def handle_data(self, data):
        if self.active:
            self.parts.append(data)


def employees(content):
    parser = InternalSheets()
    parser.feed(content.decode("utf-8-sig"))
    sheets = {s["name"]: s["rows"] for s in json.loads("".join(parser.parts))["sheets"]}
    people = {}
    header, *rows = sheets["wel-card"]
    for number, values in enumerate(rows, 2):
        row = dict(zip(header, values, strict=True))
        if row["Сущность"] != "person":
            continue
        uid = row["UUID7"]
        if UUID(uid).version != 7 or uid in people:
            raise ValueError(f"Проверьте UUID7 в wel-card, строка {number}")
        people[uid] = dict(name=row["Наименование"], row=number, code=row["inv_no"],
                           status=row["Статус"], contributions=[])
    header, *rows = sheets["Вклад"]
    for number, values in enumerate(rows, 2):
        row = dict(zip(header, values, strict=True))
        person = people[row["UUID7"]]
        if person["name"] != row["Исполнитель"]:
            raise ValueError(f"Расходятся ФИО в строке {number} листа Вклад")
        item = {key: row[key] for key in ("Организация / подразделение", "Опыт", "Исследование",
                                         "Вид вклада", "Что сделано", "Редакция", "Основание", "Прибор")}
        person["contributions"].append(dict(item, row=number))
    return people


def source_key(sources):
    return hashlib.sha256(json.dumps(sources, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def populate(directory, database, *, internal=True):
    def one(pattern):
        files = [p for p in directory.glob(pattern) if not p.name.startswith("~$")]
        if len(files) != 1:
            raise ValueError(f"Ожидается один файл {pattern}, найдено {len(files)}")
        return files[0]

    people = {}
    if internal:
        html = one("Кек_Балтика_исполнители_внутр.html")
        raw = html.read_bytes()
        people = employees(raw)
        staff_sources = {html.name: hashlib.sha256(raw).hexdigest()}
    charts = chart_check2025.compare(one("*2025*.xlsx"), one("*2025*.docx"))
    revision = provenance.register(database, one("*1.5*.xlsx"), one("*226-312.docx"),
                                   "Импорт ЛабНОЦ", "Архивная таблица 1.5.1")
    chart_id = source_key(charts["sources"])
    with provenance.archive_writer(database) as conn:
        def add_source(key, kind, sources):
            conn.exec_driver_sql("INSERT INTO pilot_source VALUES (?,?,?) ON CONFLICT(id) DO NOTHING",
                                 (key, kind, json.dumps(sources, ensure_ascii=False)))
        add_source(chart_id, "ЛабНОЦ 2025", charts["sources"])
        if internal:
            staff_id = source_key(staff_sources)
            add_source(staff_id, "КЕК", staff_sources)
            conn.exec_driver_sql("INSERT INTO kek_person VALUES (?,?,?,?,?) ON CONFLICT(source,uuid) DO NOTHING",
                                 [(staff_id, uid, p["name"], p["row"], json.dumps(p, ensure_ascii=False))
                                  for uid, p in people.items()])
        conn.exec_driver_sql("INSERT INTO chart_point_2025 VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
                             [(chart_id, r["part"], r["series"], r["point_index"], json.dumps(r, ensure_ascii=False))
                              for r in charts["records"]])
    return dict(revision=revision, employees=len(people), contributions=sum(len(p["contributions"]) for p in people.values()),
                chart_points=len(charts["records"]))


def build_science_sample(directory, database):
    """Сформировать новую базу только из двух научных наборов."""
    database.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=database.parent) as tmp:
        staged = Path(tmp) / "sample.sqlite"
        result = populate(directory, staged, internal=False)
        os.link(staged, database)  # Атомарная публикация на том же томе без замены чужой базы.
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path)
    parser.add_argument("database", type=Path)
    parser.add_argument("--science-sample", action="store_true", help="Новая база для испытаний без внутреннего справочника")
    args = parser.parse_args()
    build = build_science_sample if args.science_sample else populate
    print(json.dumps(build(args.sources, args.database), ensure_ascii=False))
