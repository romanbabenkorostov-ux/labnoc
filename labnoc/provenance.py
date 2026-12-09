"""Регистрация и экспорт проверенного архивного ряда 1.5.1."""
import argparse
import hashlib
import json
import shutil
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, create_engine, text

from .check_ipbs import compare
from .inventory import write_json

SERIES = "urn:labnoc:series:2024:ipbs:table-1.5.1:cu-zn-ni"
HERE = Path(__file__).parent


def database(path):
    return create_engine(URL.create("sqlite", database=str(path)), connect_args={"timeout": 30})


@contextmanager
def archive_writer(db_path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = database(db_path)
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            conn.exec_driver_sql("PRAGMA recursive_triggers=ON")
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            config = Config()
            config.set_main_option("script_location", str(HERE / "migrations").replace("%", "%%"))
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
            yield conn
            conn.commit()
    finally:
        engine.dispose()


def snapshot(source, target):
    shutil.copyfile(source, target)
    with target.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def register(db_path, workbook, report, author, reason, previous=None):
    if not author.strip() or not reason.strip():
        raise ValueError("Укажите автора регистрации и основание редакции")
    with TemporaryDirectory() as dirname:
        book_copy = Path(dirname) / "source.xlsx"
        report_copy = Path(dirname) / "source.docx"
        book_hash = snapshot(workbook, book_copy)
        report_hash = snapshot(report, report_copy)
        pairs = compare(book_copy, report_copy)
    if len(pairs) != 18 or not all(item["equal"] for item in pairs):
        raise ValueError("Для регистрации требуется совпадение всех 18 значений")
    with archive_writer(db_path) as conn:
        existing = conn.exec_driver_sql("SELECT id FROM revision WHERE series=? AND book=? AND report=?",
                                        (SERIES, book_hash, report_hash)).scalar_one_or_none()
        if existing:
            return existing
        head = conn.exec_driver_sql("SELECT id,ordinal FROM revision WHERE series=? ORDER BY ordinal DESC LIMIT 1",
                                    (SERIES,)).first()
        if previous != (head.id if head else None):
            raise ValueError("Укажите текущую исходную редакцию в --previous")
        revision = "urn:uuid:" + str(uuid4())
        for digest in (book_hash, report_hash):
            conn.exec_driver_sql("INSERT INTO source(digest) VALUES (?) ON CONFLICT(digest) DO NOTHING", (digest,))
        conn.exec_driver_sql("INSERT INTO revision VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                             (revision, SERIES, head.ordinal + 1 if head else 1, previous,
                              author.strip(), reason.strip(), datetime.now(timezone.utc).isoformat(),
                              book_hash, report_hash, workbook.name, report.name))
        conn.execute(text("""INSERT INTO observation VALUES
            (:rev,:sheet,:cell,:metal,:form,:level,:excel,:block,:table_row,:table_column,:component)"""),
                     [dict(p, rev=revision, component=1 if p["form"] == "оксид" else 2) for p in pairs])
        return revision



def export_revision(db_path, revision):
    if not db_path.is_file():
        raise FileNotFoundError(db_path)
    engine = database(db_path)
    try:
        with engine.connect() as conn:
            rec = conn.exec_driver_sql("SELECT * FROM revision WHERE id=?", (revision,)).mappings().one()
            rows = conn.exec_driver_sql("SELECT * FROM observation WHERE revision=? ORDER BY block,row_num,col_num,component",
                                        (revision,)).mappings().all()
    finally:
        engine.dispose()
    sources = [{"id": "urn:sha256:" + rec[key], "type": "SourceFile", "sha256": rec[key],
                "filename": rec[key + "_name"]} for key in ("book", "report")]
    document = {"@context": json.loads((HERE / "odses-context.jsonld").read_text(encoding="utf-8"))["@context"],
                "id": revision, "type": "Revision", "series": rec["series"], "author": rec["author"],
                "reason": rec["reason"], "recordedAt": rec["recorded"], "sources": sources, "observations": []}
    if rec["previous"]:
        document["previous"] = rec["previous"]
    for row in rows:
        document["observations"].append({
            "type": "Observation", "indicator": "ИПБС", "unit": "% от контроля",
            "environment": "Чернозем обыкновенный", "substance": row["metal"], "form": row["form"],
            "level": row["level"], "aggregation": "Среднее значение по источнику", "value": row["value"],
            "locations": [{"type": "Locator", "file": sources[0]["id"], "sheet": row["sheet"], "cell": row["cell"]},
                          {"type": "Locator", "file": sources[1]["id"], "block": row["block"], "row": row["row_num"],
                           "column": row["col_num"], "component": row["component"]}]})
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    importer = sub.add_parser("register")
    for arg in ("database", "workbook", "report"):
        importer.add_argument(arg, type=Path)
    importer.add_argument("--author", required=True)
    importer.add_argument("--reason", required=True)
    importer.add_argument("--previous")
    exporter = sub.add_parser("export")
    exporter.add_argument("database", type=Path)
    exporter.add_argument("revision")
    exporter.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "register":
        print(register(args.database, args.workbook, args.report, args.author, args.reason, args.previous))
    else:
        if args.database.resolve() == args.output.resolve():
            parser.error("Путь экспорта совпадает с базой")
        write_json(args.output, export_revision(args.database, args.revision))


if __name__ == "__main__":
    main()