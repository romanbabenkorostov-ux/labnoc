"""Приём заполненного Excel-задания по ключам выданных строк."""
import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from openpyxl import load_workbook
from sqlalchemy import text

from . import assignment, design, work_profile, measurement_book
from .provenance import archive_writer, database
from .work_order import RESULT_HEADERS, order_fields, planned_rows, result_headers


def validated_rows(sheet, expected, headers=RESULT_HEADERS, *, issues=None):
    for column, header in enumerate(headers, 1):
        cell = sheet.cell(1, column)
        if cell.value != header:
            raise ValueError(f"Результаты!{cell.coordinate}: изменён заголовок")
    found = set()
    rows = []
    for n, cells in enumerate(sheet.iter_rows(min_row=2, max_col=5), 2):
        key, variant, repeat, value, note = (c.value for c in cells)
        if all(v is None for v in (key, variant, repeat, value, note)):
            continue
        if key not in expected or key in found:
            raise ValueError(f"Результаты!A{n}: неизвестный или повторный ключ строки")
        name, number = expected[key]
        if variant != name or cells[1].data_type != "s":
            raise ValueError(f"Результаты!B{n}: вариант отличается от задания")
        if type(repeat) is not int or repeat != number:
            raise ValueError(f"Результаты!C{n}: проверьте номер повторности")
        found.add(key)
        error = None
        if note is not None and (cells[4].data_type != "s" or not isinstance(note, str)):
            error = f"{sheet.title}!E{n}: комментарий должен быть текстом"
        elif value is None:
            if not (note or "").strip():
                error = f"{sheet.title}!D{n}: внесите результат или укажите причину пропуска в E{n}"
        elif cells[3].data_type not in ("n", "s") or type(value) not in (int, float, str) or (
                isinstance(value, str) and not value.strip()):
            error = f"{sheet.title}!D{n}: требуется число или текстовое значение"
        if error:
            if issues is None:
                raise ValueError(error)
            issues.append(error)
            continue
        rows.append(dict(key=key, n=n, value=json.dumps(value, ensure_ascii=False, allow_nan=False), note=note))
    if found != expected.keys():
        missing = next(iter(expected.keys() - found))
        name, number = expected[missing]
        raise ValueError(f"Результаты!A:A: отсутствует строка {name}, повторность {number}, ключ {missing}")
    return rows


def receive(path, source, previous=None):
    if not path.is_file():
        raise FileNotFoundError(path)
    contents = source.read_bytes()
    digest = hashlib.sha256(contents).hexdigest()
    with closing(load_workbook(BytesIO(contents))) as book, archive_writer(path) as conn:
        for name in ("Задание", "Результаты"):
            if name not in book.sheetnames:
                raise ValueError(f"Отсутствует лист «{name}»")
        meta = book["Задание"]
        order = conn.exec_driver_sql("SELECT * FROM work_order WHERE id=?", (meta["B1"].value,)).mappings().first()
        if not order:
            raise ValueError("Задание!B1: неизвестный идентификатор задания")
        identifier = order["id"]
        existing = conn.exec_driver_sql("SELECT id FROM order_return WHERE order_id=? AND digest=?",
                                        (identifier, digest)).scalar_one_or_none()
        if existing:
            return existing
        draft = assignment.read(path, order["draft"])
        snapshot = design.read(path, order["design"])
        fields = order_fields(identifier, order["issued"], draft, snapshot)
        for n, (label, expected) in enumerate(fields, 1):
            for col, wanted in (("A", label), ("B", expected)):
                cell = meta[f"{col}{n}"]
                if cell.value != wanted or cell.data_type in ("f", "e"):
                    raise ValueError(f"Задание!{cell.coordinate}: содержимое отличается от выданного задания")
        keys = {key: (name, repeat) for key, name, repeat in planned_rows(identifier, snapshot["work_plan"])}
        if order["profile_version"] or work_profile.SHEET in book.sheetnames:
            profile = work_profile.document(identifier, draft, snapshot,
                                            ((key, name, repeat) for key, (name, repeat) in keys.items()))
            work_profile.verify(book, profile)
        measurement_book.verify_order(book, identifier, draft, snapshot, planned_rows(identifier, snapshot["work_plan"]))
        rows = validated_rows(book["Результаты"], keys, result_headers(snapshot["work_plan"]))
        head = conn.exec_driver_sql("SELECT id,ordinal FROM order_return WHERE order_id=? ORDER BY ordinal DESC LIMIT 1",
                                    (identifier,)).first()
        if previous != (head.id if head else None):
            raise ValueError("Для исправления укажите текущий возврат в --previous")
        receipt = str(uuid4())
        conn.exec_driver_sql("INSERT INTO order_return VALUES (?,?,?,?,?,?,?)",
                             (receipt, identifier, head.ordinal+1 if head else 1, previous,
                              datetime.now(timezone.utc).isoformat(), source.name, digest))
        conn.execute(text("INSERT INTO returned_row VALUES (:receipt,:key,:n,:value,:note)"),
                     [dict(row, receipt=receipt) for row in rows])
    return receipt


def read_receipt(path, receipt):
    if not path.is_file():
        raise FileNotFoundError(path)
    engine = database(path)
    try:
        with engine.connect() as conn:
            header = conn.exec_driver_sql(
                "SELECT r.*, w.design, w.draft FROM order_return r JOIN work_order w ON w.id=r.order_id "
                "WHERE r.id=?", (receipt,)).mappings().one()
            rows = conn.exec_driver_sql("SELECT * FROM returned_row WHERE receipt=? ORDER BY row_number",
                                        (receipt,)).mappings()
            plan = design.read(path, header["design"])["work_plan"]
            profiles = {v["name"]: v.get("determinations") for v in plan["variants"]}
            by_key = {key: profiles[name][position - 1] for key, name, position in
                      planned_rows(header["order_id"], plan) if profiles[name]}
            results = [dict(key=r["row_key"], cell=f"Результаты!D{r['row_number']}",
                                              value=json.loads(r["value_json"]), comment=r["comment"],
                                              **({"determination": by_key[r["row_key"]]} if r["row_key"] in by_key else {})) for r in rows]
            summary = {}
            received = {r["key"] for r in results if r["value"] is not None}
            for variant in plan["variants"]:
                if variant.get("determinations"):
                    name = variant["name"]
                    actual = [by_key[key] for key, label, _ in planned_rows(header["order_id"], plan)
                              if key in received and label == name]
                    summary[name] = dict(planned=measurement_book.replication_counts(variant["determinations"]),
                                         received=measurement_book.replication_counts(actual))
            return dict(header, results=results, **({"replication": summary} if summary else {}))
    finally:
        engine.dispose()


def preview(path, source, previous=None):
    """Проверить приём на согласованном снимке, включая возможную миграцию старой базы."""
    with TemporaryDirectory() as tmp:
        snapshot = Path(tmp) / "preview.sqlite"
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as original:
            with closing(sqlite3.connect(snapshot)) as copy:
                original.backup(copy)
        identifier = receive(snapshot, source, previous)
        receipt = read_receipt(snapshot, identifier)
        missing = sum(row["value"] is None for row in receipt["results"])
        return dict(order=receipt["order_id"], design=receipt["design"], sha256=receipt["digest"],
                    rows=len(receipt["results"]), missing=missing, ordinal=receipt["ordinal"],
                    **({"replication": receipt["replication"]} if "replication" in receipt else {}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("receive", "preview", "show"):
        cmd = commands.add_parser(action)
        cmd.add_argument("database", type=Path)
        if action in ("receive", "preview"):
            cmd.add_argument("workbook", type=Path)
            cmd.add_argument("--previous")
        else:
            cmd.add_argument("receipt")
    args = parser.parse_args()
    if args.action == "receive":
        print(receive(args.database, args.workbook, args.previous))
    elif args.action == "preview":
        print(json.dumps(preview(args.database, args.workbook, args.previous), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(read_receipt(args.database, args.receipt), ensure_ascii=False, indent=2))
