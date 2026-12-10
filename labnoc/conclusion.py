"""Вывод исследователя по гипотезе и квитанции о приёме измерений."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from .provenance import archive_writer, database

OUTCOMES = ("подтверждена", "не подтверждена", "недостаточно данных")


def register(path, receipt, outcome, explanation, author, previous=None):
    if not path.is_file():
        raise FileNotFoundError(path)
    if outcome not in OUTCOMES or not explanation.strip() or not author.strip():
        raise ValueError("Укажите статус гипотезы, обоснование и автора вывода")
    with archive_writer(path) as conn:
        row = conn.exec_driver_sql("""SELECT d.snapshot FROM order_return r
            JOIN work_order w ON w.id=r.order_id JOIN design_revision d ON d.id=w.design
            WHERE r.id=?""", (receipt,)).first()
        if row is None:
            raise ValueError("Квитанция не найдена")
        hypothesis = json.loads(row.snapshot).get("hypothesis")
        if not hypothesis:
            raise ValueError("В выбранной редакции дизайна отсутствует согласованная гипотеза")
        facts = (receipt, previous, hypothesis, outcome, explanation.strip(), author.strip())
        identifier = hashlib.sha256(json.dumps(facts, ensure_ascii=False).encode()).hexdigest()
        if conn.exec_driver_sql("SELECT id FROM conclusion WHERE id=?", (identifier,)).first():
            return identifier
        head = conn.exec_driver_sql("SELECT id,ordinal FROM conclusion WHERE receipt=? ORDER BY ordinal DESC LIMIT 1",
                                    (receipt,)).first()
        if previous != (head.id if head else None):
            raise ValueError("Укажите текущую версию вывода в --previous")
        conn.exec_driver_sql("""INSERT INTO conclusion
            (id,ordinal,receipt,previous,hypothesis,outcome,explanation,author,recorded)
            VALUES (?,?,?,?,?,?,?,?,?)""", (identifier, head.ordinal + 1 if head else 1, *facts,
                                             datetime.now(timezone.utc).isoformat()))
    return identifier


def read(path, identifier):
    if not path.is_file():
        raise FileNotFoundError(path)
    engine = database(path)
    try:
        with engine.connect() as conn:
            row = conn.exec_driver_sql("SELECT * FROM conclusion WHERE id=?", (identifier,)).mappings().one()
            return dict(row)
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    add = commands.add_parser("register")
    add.add_argument("database", type=Path)
    add.add_argument("receipt")
    add.add_argument("--outcome", choices=OUTCOMES, required=True)
    add.add_argument("--explanation", required=True)
    add.add_argument("--author", required=True)
    add.add_argument("--previous")
    show = commands.add_parser("show")
    show.add_argument("database", type=Path)
    show.add_argument("identifier")
    args = parser.parse_args()
    if args.action == "register":
        print(register(args.database, args.receipt, args.outcome, args.explanation, args.author, args.previous))
    else:
        print(json.dumps(read(args.database, args.identifier), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
