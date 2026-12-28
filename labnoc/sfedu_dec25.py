"""Редакция ЮФУ 25.12.2026. Привязка столбцов к таблицам записки 5–12."""
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import sqlite3
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import coordinate_from_string


# Порядок столбцов проверен только для этой пары документов.
BOOK = "f13a1847239f0954bd2721dfed5d86311d6bda6d57df7c6f2104d9429a5d4372"
NOTE = "ddd9491bda37ce83d46c4440074e1c6765190d0e0df145280d50ee824692a28a"
LAYOUT = {
    "Мод с почвой НчГРЭС": (4, "EIJK", 12, [(5,16),(6,30),(8,5),(9,12),(10,5),(11,2),(12,9)]),
    "Мод с почвой Батайского полигон": (5, "DEFG", 8, [(7,5),(8,5),(9,12),(10,5),(11,2),(12,9)]),
    "микрополевой НчГРЭС": (4, "CDE", 6, [(5,16),(6,30),(8,11),(9,12),(10,5),(11,5),(12,9)]),
    "микрополевой Батайский полигон": (4, "EFG", 8, [(7,5),(11,5),(8,11),(10,5),(9,12)]),
}


def summary_only(sheet, table):
    return table in (6, 8, 12) or (table == 11 and sheet.startswith("Мод с почвой Бат"))


def measurements(cells, sources, *, expected=BOOK):
    if (sha256(sources.get(9, ("", b""))[1]).hexdigest() != expected or
            sha256(sources.get(10, ("", b""))[1]).hexdigest() != NOTE):
        raise ValueError("Для разметки 25.12 требуются проверенные книга и пояснительная записка")
    with ZipFile(BytesIO(sources[10][1])) as doc:
        tables = ET.fromstring(doc.read("word/document.xml")).findall(".//{*}tbl")
    units = {}
    for sheet, (_, fields, start, blocks) in LAYOUT.items():
        col = start
        for table, count in blocks:
            rows = tables[table-1].findall("{*}tr")[1:]
            for i in range(count):
                index = i // 5 if table == 6 else i
                if table == 11 and len(fields) == 3:
                    index += 2
                cell = rows[index].findall("{*}tc")[-1]
                unit = "".join(t.text or "" for t in cell.findall(".//{*}t")).strip()
                units[sheet, get_column_letter(col)] = unit, table
                col += 1
    for (sid, sheet, addr), (value, formula) in cells.items():
        if sid != 9:
            continue
        header, fields, _, _ = LAYOUT[sheet]
        col, row = coordinate_from_string(addr)
        if row <= header or (sheet, col) not in units:
            continue
        labels = [cells[sid, sheet, f"{c}{row}"][0] for c in fields]
        if len(labels) == 3:
            labels.insert(1, None)  # Однолетний опыт без календарной даты.
        indicator = cells[sid, sheet, f"{col}{header}"][0]
        yield (sid, sheet, addr, *labels, indicator, *units[sheet, col], value, formula)


REPORTS = {
    11: "dd6c7c4ff77c4f9fa1873c4d7b32f8c49ce705773021a92e22f964f81657ee65",
    12: "f88f959288eabde4963bbbac0a09e72dde26528dd23e98e443cbdb1323b42537",
}


def revision(previous, book, note, questions, reports=()):
    """Создать новую редакцию в памяти. Старая книга доступна в предыдущей редакции."""
    from .sfedu_archive import Archive
    sources = {}
    cells = {}
    files = [(9, book, BOOK), (10, note, NOTE)]
    if reports:
        files.extend((sid, path, REPORTS[sid]) for sid, path in zip(REPORTS, reports, strict=True))
    for sid, path, expected in files:
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError(f"Другая редакция файла {path.name}")
        sources[sid] = path.name, raw
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(previous)
        db.execute("PRAGMA foreign_keys=ON")
        if db.execute("SELECT COUNT(*) FROM model_values WHERE source=5").fetchone()[0] != 2904:
            raise ValueError("Нужна исходная редакция 24 декабря")
        db.execute("DELETE FROM model_values WHERE source=5")
        db.execute("DELETE FROM workbook_cells WHERE source=5")
        db.execute("DELETE FROM sources WHERE id=5")
        for sid, (name, raw) in sources.items():
            db.execute("INSERT INTO sources VALUES (?,?,?,?)", (sid, name, sha256(raw).hexdigest(), raw))
        cells.update(Archive.book_cells(9, sources[9][1]))
        db.execute("""CREATE TABLE measurement_units(source INTEGER, sheet TEXT, addr TEXT,
                    unit TEXT NOT NULL, note_table INTEGER NOT NULL, PRIMARY KEY(source,sheet,addr),
                    FOREIGN KEY(source,sheet,addr) REFERENCES model_values)""")
        records = list(measurements(cells, sources))
        years = {r[:3]: {"1 год": 2025, "2 год": 2026, None: None}[r[4]] for r in records}
        db.executemany("INSERT INTO workbook_cells VALUES (?,?,?,?,?,?)",
                       [(*k, *v, years.get(k)) for k, v in cells.items()])
        db.executemany("INSERT INTO model_values VALUES (?,?,?,?,?,?,?,?)", [r[:8] for r in records])
        db.executemany("INSERT INTO measurement_units VALUES (?,?,?,?,?)",
                       [r[:3] + r[8:10] for r in records])
        db.execute("DROP VIEW model_data")
        db.execute("""CREATE VIEW model_data AS SELECT m.*,y.year,c.value,c.formula,u.unit,u.note_table
                    FROM model_values m LEFT JOIN study_year y ON y.label=m.year_label
                    JOIN workbook_cells c USING(source,sheet,addr)
                    JOIN measurement_units u USING(source,sheet,addr)""")
        db.execute("DELETE FROM questions WHERE id LIKE 'M24-%'")
        db.executemany("INSERT INTO questions VALUES (?,?,?)", questions)
        db.commit()
        db.execute("VACUUM")
        return db.serialize()
