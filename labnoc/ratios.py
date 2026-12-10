"""Регистрация коэффициентов таблицы 1.5.2 по редакции исходного ряда ИПБС."""
import argparse
import hashlib
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from sqlalchemy import inspect, text

from .coverage15 import reduction_ratios
from .inventory import WORD, write_json
from .provenance import SERIES, archive_writer, database


def register(path, revision, report):
    if not path.is_file():
        raise FileNotFoundError(path)
    contents = report.read_bytes()
    with archive_writer(path) as conn:
        digest = conn.exec_driver_sql("SELECT report FROM revision WHERE id=? AND series=?",
                                      (revision, SERIES)).scalar_one_or_none()
        if digest != hashlib.sha256(contents).hexdigest():
            raise ValueError("Проверьте редакцию ИПБС и SHA-256 исходного отчёта")
        existing = conn.exec_driver_sql("SELECT count(*) FROM reduction_ratio WHERE revision=?",
                                        (revision,)).scalar_one()
        if existing == 9:
            return existing
        with ZipFile(BytesIO(contents)) as archive:
            body = ElementTree.fromstring(archive.read("word/document.xml")).find(WORD + "body")
        inputs = conn.exec_driver_sql("SELECT sheet,cell,metal,level,form,value AS excel "
                                      "FROM observation WHERE revision=?", (revision,)).mappings().all()
        ratios = reduction_ratios(body, inputs)
        if len(ratios) != 9 or not all(r["equal_rounded"] for r in ratios):
            raise ValueError("Требуется совпадение всех девяти коэффициентов до десятых")
        conn.execute(text("""INSERT INTO reduction_ratio VALUES
            (:revision,:sheet,:micro_cell,:nano_cell,:calculated,:reported,:report_block,:report_row,:report_column)
            """), [dict(row, revision=revision) for row in ratios])
    return len(ratios)


def export(path, revision, *, optional=False):
    if not path.is_file():
        raise FileNotFoundError(path)
    engine = database(path)
    try:
        with engine.connect() as conn:
            if optional and not inspect(conn).has_table("reduction_ratio"):
                return None
            rows = conn.exec_driver_sql("""SELECT m.metal,m.level,r.sheet,r.micro_cell,m.value AS micro_value,
                r.nano_cell,n.value AS nano_value,r.calculated,r.reported,r.block,r.row_num,r.col_num
                FROM reduction_ratio r JOIN observation m ON (m.revision,m.sheet,m.cell) =
                (r.revision,r.sheet,r.micro_cell) JOIN observation n ON (n.revision,n.sheet,n.cell) =
                (r.revision,r.sheet,r.nano_cell) WHERE r.revision=? ORDER BY r.row_num,r.col_num""",
                (revision,)).mappings().all()
            if optional and not rows:
                return None
            if len(rows) != 9:
                raise ValueError("Для выбранной редакции нет полного ряда таблицы 1.5.2")
            src = conn.exec_driver_sql("SELECT book_name,book AS book_sha256,report_name,report AS report_sha256 "
                                       "FROM revision WHERE id=?", (revision,)).mappings().one()
            return dict(revision=revision, table="1.5.2", formula="(100 - nano_value) / (100 - micro_value)",
                        sources=dict(src), coefficients=[dict(r) for r in rows])
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action, arg in (("register", "report"), ("export", "output")):
        command = sub.add_parser(action)
        command.add_argument("database", type=Path)
        command.add_argument("revision")
        command.add_argument(arg, type=Path)
    args = parser.parse_args()
    if args.action == "register":
        print(register(args.database, args.revision, args.report))
    else:
        if args.output.suffix.lower() != ".json" or args.output.resolve() == args.database.resolve():
            parser.error("Укажите отдельный выходной файл JSON")
        write_json(args.output, export(args.database, args.revision))
