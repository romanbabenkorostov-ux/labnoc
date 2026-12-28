"""Внутренний архив ЮФУ. Измерения рабочей пары не изменяются."""
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
from math import isfinite
from pathlib import Path
import json
import sqlite3
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_from_string

from . import workspace_pair as pair
from .chart_check2025 import CHART, points

MAX_SIZE = 64 * 1024 * 1024


def chart_values(raw, numbers):
    result = {}
    with ZipFile(BytesIO(raw)) as doc:
        for chart in numbers:
            root = ET.fromstring(doc.read(f"word/charts/chart{chart}.xml"))
            for series in root.iter(CHART + "ser"):
                year = series.findtext(CHART + "tx/*/*/" + CHART + "pt/" + CHART + "v")
                for index, value in points(series, "val").items():
                    key = chart, year, index + 1
                    if key in result or not isfinite(float(value)):
                        raise ValueError("Неоднозначная точка диаграммы")
                    result[key] = float(value)
    return result


class Archive:
    def __init__(self, raw):
        if len(raw) > MAX_SIZE or not raw.startswith(b"SQLite format 3\0"):
            raise ValueError("Выберите архив ЮФУ 2026 в формате SQLite до 64 МБ")
        self.digest = pair.digest(raw)
        self.sources = {}
        self.cells = {}
        self.samples = {}
        self.units = {}
        self.remarks = {}
        self.micro = {}
        self.zernograd = {}
        self.updated = {}
        self.identities = {}
        self.npk = []
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(raw)
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            tables = {r[1] for r in db.execute("PRAGMA table_list") if r[2] == "table"}
            if not ({"sources", "questions", "zg_values"} <= tables or
                    {"sources", "questions", "sfedu28"} <= tables or
                    {"sources", "points", "npk_links", "questions", "model_values"} <= tables):
                raise ValueError("В этом файле нет архива опытов ЮФУ. Рабочие и учебные базы SQLite открываются через меню «Данные».")
            if db.execute("PRAGMA integrity_check").fetchone() != ("ok",) or db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Нарушена целостность архива ЮФУ")
            self.questions = list(db.execute("SELECT id,topic,question FROM questions ORDER BY id"))
            self._read(db, "zg_values" in tables, "sfedu28" in tables)
        self.rows = defaultdict(list)
        for source, sheet, addr in self.cells:
            self.rows[source, sheet, coordinate_from_string(addr)[1]].append(addr)
        self.field = dict(self.field_labels())
        self.field.update(self.micro)

    def _read(self, db, zg=False, updated=False):
        charts = {}
        for sid, name, digest, data in db.execute("SELECT id,name,sha256,original FROM sources ORDER BY id"):
            if (not isinstance(data, bytes) or pair.digest(data) != digest or Path(name).name != name
                    or any(ch in name for ch in ":/\\") or not isinstance(sid, int)):
                raise ValueError(f"Повреждён исходный файл {name}")
            with ZipFile(BytesIO(data)) as package:
                if sum(i.file_size for i in package.infolist()) > MAX_SIZE:
                    raise ValueError("Слишком большой вложенный документ")
            self.sources[sid] = name, data
            if zg or updated:
                continue
            if name.endswith(".docx"):
                numbers = [r[0] for r in db.execute("SELECT DISTINCT chart FROM points WHERE doc=?", (sid,))]
                charts[sid] = chart_values(data, numbers)
            elif name.endswith(".xlsx"):
                self.cells.update(self.book_cells(sid, data))
            else:
                raise ValueError("Допустимы только документы DOCX и XLSX")
        if updated:
            from .sfedu_dec28 import measurements
            actual = set(db.execute("SELECT * FROM sfedu28"))
            for entry in measurements(self.sources, self.cells):
                if entry not in actual:
                    raise ValueError(f"Расхождение 28.12 {entry[1]}!{entry[2]}")
                actual.remove(entry)
                key = entry[:3]
                self.updated[key] = entry[3:8]
                self.units[key] = entry[8]
                self.remarks[key] = entry[10]
                if entry[11]:
                    self.identities[key] = entry[11]
            if actual:
                raise ValueError("Лишние записи 28.12")
            return
        if zg:
            from .sfedu_zg import measurements, plot
            actual = set(db.execute("SELECT * FROM zg_values"))
            for entry in measurements(self.sources, self.cells):
                if entry not in actual:
                    raise ValueError(f"Зерноград · расхождение {entry[1]}!{entry[2]}")
                actual.remove(entry)
                key = entry[:3]
                self.zernograd[key] = entry[3:8]
                self.units[key] = entry[8]
                if 4 in self.sources and key[0] == 1:
                    code, self.identities[key] = plot(entry[4], entry[6])
                    self.remarks[key] = f"сопряжённый учёт · {code} по схеме CCA (рабочая привязка)"
            if actual:
                raise ValueError("Лишние записи Зернограда")
            return
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='measurement_units'").fetchone():
            from .sfedu_dec25 import REPORTS, measurements, summary_only
            reports = all(s in self.sources and pair.digest(self.sources[s][1]) == h
                          for s, h in REPORTS.items())
            actual = set(db.execute("""SELECT source,sheet,addr,variant,year_label,object,rep,
                indicator,unit,note_table,value,formula FROM model_values
                JOIN measurement_units USING(source,sheet,addr)
                JOIN workbook_cells USING(source,sheet,addr)"""))
            for entry in measurements(self.cells, self.sources):
                if entry not in actual:
                    raise ValueError(f"Данные 25.12 не соответствуют ячейке {entry[1]} {entry[2]}")
                actual.remove(entry)
                key = entry[:3]
                variant, label, obj, rep, indicator, unit = entry[3:9]
                self.units[key] = unit
                table = entry[9]
                if label is None and table == 11:
                    self.remarks[key] = "повтор показателя у двух органов"
                elif summary_only(key[1], table):
                    self.remarks[key] = "только n1, уточнить уровень"
                elif "КОК" in indicator:
                    self.remarks[key] = "КОК в книге, КОЕ в записке"
                if reports and table == 11 and indicator.startswith("Высота"):
                    self.units[key] = "мм (записка) / см (отчёт)"
                    self.remarks[key] = (self.remarks.get(key, "") + " · уточнить единицу измерения").strip(" ·")
                if reports and label is None and table == 7 and variant == "К" and obj.lower() == "ризосфера":
                    self.remarks[key] = "в табл. раздела 3.2 — н/о, проверить контроль"
                if label is None:
                    self.micro[key] = "Микрополевой", variant, obj, rep, indicator
                else:
                    year = {"1 год": 2025, "2 год": 2026}[label]
                    self.samples[key] = year, variant, obj, rep, indicator
            if (actual or len(self.samples) != 6614 or len(self.micro) != 1245
                    or db.execute("SELECT COUNT(*) FROM model_values").fetchone()[0] != 7859):
                raise ValueError("Неполная редакция ЮФУ от 25.12")
        else:
            self._legacy_samples(db)
        self._npk(db, charts)

    def _legacy_samples(self, db):
        for sid, sheet, addr, variant, label, obj, rep, indicator in db.execute(
                "SELECT source,sheet,addr,variant,year_label,object,rep,indicator FROM model_values"):
            key = sid, sheet, addr
            column, row = coordinate_from_string(addr)
            header, fields = {"Модельный ПАУ": (4, "DFGH"), "пестициды модельный": (3, "CDEF")}[sheet]
            actual = tuple(self.cells[sid, sheet, f"{c}{row}"][0] for c in fields)
            year = {"1 год": 2025, "2 год": 2026}.get(label)
            if (not year or key not in self.cells or actual != (variant, label, obj, rep)
                    or self.cells[sid, sheet, f"{column}{header}"][0] != indicator):
                raise ValueError(f"Строка модели не соответствует книге: {sheet} {addr}")
            self.samples[key] = year, variant, obj, rep, indicator
        if len(self.samples) != 2904:
            raise ValueError("Ожидаются 2904 записи модели в редакции 24.12")

    def _npk(self, db, charts):
        for doc, chart, year, pos, figure, variant, indicator, unit, sid, sheet, addr in db.execute(
                """SELECT doc,chart,year,position,figure,variant,indicator,unit,source,sheet,addr
                   FROM points JOIN npk_links USING(doc,chart,year,position) ORDER BY doc,chart,year,position"""):
            try:
                word = charts[doc].pop((chart, year, pos))
                excel = self.cells[sid, sheet, addr][0]
            except KeyError as exc:
                raise ValueError(f"Нет точки диаграммы {chart} или ячейки {sheet} {addr}") from exc
            if not self.sources[sid][0].endswith("_Отчет_v2.xlsx"):
                raise ValueError("Для сверки необходимы книги Отчет_v2")
            if type(excel) not in (float, int) or not isfinite(excel):
                raise ValueError(f"Нет числа для сверки {sheet} {addr}")
            self.npk.append((doc, chart, figure, year, variant, indicator, unit, word, excel,
                             excel - word, sid, sheet, addr))
        # shortcut: размеры сверены для комплекта 24.12, пересмотреть при новом составе источников.
        if (len(self.npk) != 392 or len({r[:2] for r in self.npk}) != 40 or any(charts.values())
                or len({r[-3:] for r in self.npk}) != 392
                or len({r[0] for r in self.npk}) != 3 or len({r[10] for r in self.npk}) != 2
                or db.execute("SELECT count(*) FROM npk_links").fetchone()[0] != 392):
            raise ValueError("Неполный комплект ЮФУ. Ожидаются 392 адреса и 40 диаграмм")

    @staticmethod
    def book_cells(sid, data):
        with closing(load_workbook(BytesIO(data), data_only=True, keep_links=False)) as values, \
                closing(load_workbook(BytesIO(data), keep_links=False)) as formulas:
            for sheet in formulas:
                if sheet.max_row * sheet.max_column > 500000:
                    raise ValueError("Слишком большой диапазон листа")
                for row in sheet:
                    for cell in row:
                        if cell.value is not None:
                            formula = cell.value if cell.data_type == "f" else None
                            value = values[sheet.title][cell.coordinate].value
                            yield (sid, sheet.title, cell.coordinate), (value, formula)

    def field_labels(self):
        """На одном листе меняются заголовки. Год и общую пробу по номеру не выводим."""
        for (sid, sheet, row), addresses in self.rows.items():
            if sheet == "ПАУ_пестициды_полевой":
                header, block = (3, "ПАУ") if row < 35 else (35, "Пестициды")
                fields = "BCD"
            elif sheet == "морфометрия_полевой":
                header, block, fields = 2, "Морфометрия и урожайность", "BC"
            else:
                continue
            if row <= header:
                continue
            labels = [self.cells[sid, sheet, f"{col}{row}"][0] for col in fields]
            for addr in addresses:
                col = coordinate_from_string(addr)[0]
                if col not in fields:
                    indicator = self.cells[sid, sheet, f"{col}{header}"][0]
                    yield (sid, sheet, addr), (block, *labels, indicator)

    def export(self, sid, folder):
        name, data = self.sources[sid]
        target = folder / name
        with target.open("xb") as stream:
            stream.write(data)
        return target


def receive(path, source, confirm=None):
    if source.samefile(path):
        raise ValueError("Выбрана текущая рабочая база. Она уже открыта.")
    with source.open("rb") as stream:
        raw = stream.read(MAX_SIZE + 1)
    archive = Archive(raw)
    if confirm is not None and not confirm():
        return None
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        stored = db.execute("SELECT content FROM sfedu_archive WHERE digest=?", (archive.digest,)).fetchone()
        if not stored:
            db.execute("INSERT INTO sfedu_archive VALUES (?,?,?)", (archive.digest, source.name, raw))
        elif stored[0] != raw:
            raise ValueError("Сохранённая копия повреждена")
    return archive


def read(path, digest):
    with closing(pair.connect(path, True)) as db:
        row = db.execute("SELECT content FROM sfedu_archive WHERE digest=?", (digest,)).fetchone()
    if not row or pair.digest(row[0]) != digest:
        raise ValueError("Проверьте целостность сохранённого архива")
    return Archive(row[0])


def history(db, digest):
    result = defaultdict(list)
    for subject, uid, previous, recorded, author, decision, reason in db.execute(
            """SELECT subject,id,previous,recorded,author,decision,reason FROM sfedu_review
               WHERE archive=? ORDER BY recorded DESC,id DESC""", (digest,)):
        result[subject].append((uid, json.loads(previous), recorded, author, decision, reason))
    return result


def current(records):
    # При объединении двух пар сохраняем обе независимые редакции до нового решения.
    superseded = {uid for r in records for uid in r[1]}
    return [r for r in records if r[0] not in superseded]


def review(path, digest, subject, seen, author, decision, reason):
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        record_review(db, digest, subject, seen, author, decision, reason)


def record_review(db, digest, subject, seen, author, decision, reason):
    if not all(v.strip() for v in (author, decision, reason)):
        raise ValueError("Укажите автора, решение и основание")
    records = history(db, digest)[subject]
    if records != seen:
        raise ValueError("Решения изменились. Откройте архив заново")
    previous = pair.dumps([r[0] for r in current(records)])
    db.execute("INSERT INTO sfedu_review VALUES (?,?,?,?,?,?,?,?)",
               (pair.uuid7(), digest, subject, previous, datetime.now(timezone.utc).isoformat(),
                author.strip(), decision.strip(), reason.strip()))
