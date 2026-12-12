"""Вывод исследователя по гипотезе и квитанции о приёме измерений."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from . import assignment, design
from .inventory import write_json
from .result_value import describe_result
from .order_return import read_receipt
from .work_order import planned_rows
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


def export(path, identifier):
    item = read(path, identifier)
    receipt = read_receipt(path, item["receipt"])
    snapshot = design.read(path, receipt["design"])
    plan = snapshot["work_plan"]
    criteria = assignment.read(path, receipt["draft"])["criteria"]
    variants = {key: (name, repeat) for key, name, repeat in planned_rows(receipt["order_id"], plan)}
    source = {"id": "urn:sha256:" + receipt["digest"], "type": "SourceFile",
              "filename": receipt["filename"], "sha256": receipt["digest"]}
    evidence = {"id": "urn:uuid:" + receipt["id"], "type": "result:Receipt",
                "result:order": {"id": "urn:uuid:" + receipt["order_id"]},
                "result:design": {"id": "urn:sha256:" + receipt["design"]},
                "sources": [source], "observations": [], "result:missing": []}
    for row in receipt["results"]:
        name, repeat = variants[row["key"]]
        sheet, cell = row["cell"].rsplit("!", 1)
        entry = {**criteria, **describe_result(row["value"]), "unit": plan["unit"], "result:method": plan["method"],
                 "result:plannedRow": {"id": "urn:uuid:" + row["key"]},
                 "result:variant": name, "result:repeat": repeat,
                 "locations": [{"type": "Locator", "file": source["id"], "sheet": sheet, "cell": cell}]}
        if row["comment"] is not None:
            entry["result:comment"] = row["comment"]
        if row["value"] is None:
            entry["type"] = "result:MissingResult"
            evidence["result:missing"].append(entry)
        else:
            entry.update(type="Observation", value=row["value"])
            evidence["observations"].append(entry)
    context = json.loads(Path(__file__).with_name("odses-context.jsonld").read_bytes())["@context"]
    context.update(prov="http://www.w3.org/ns/prov#", result="urn:labnoc:result:v1:")
    doc = {"@context": context, "id": "urn:sha256:" + identifier, "type": "result:Conclusion",
           "result:hypothesis": item["hypothesis"], "result:outcome": item["outcome"],
           "reason": item["explanation"], "author": item["author"], "recordedAt": item["recorded"],
           "prov:wasDerivedFrom": evidence}
    if item["previous"]:
        doc["prov:wasRevisionOf"] = {"id": "urn:sha256:" + item["previous"]}
    return doc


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
    save = commands.add_parser("export")
    save.add_argument("database", type=Path)
    save.add_argument("identifier")
    save.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "register":
        print(register(args.database, args.receipt, args.outcome, args.explanation, args.author, args.previous))
    elif args.action == "export":
        write_json(args.output, export(args.database, args.identifier))
    else:
        print(json.dumps(read(args.database, args.identifier), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
