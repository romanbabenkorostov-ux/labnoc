"""Внутренняя выгрузка одной квитанции ODSES 4.1 в JSON-LD."""
import argparse
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path

from openpyxl import load_workbook

from . import odses_exchange as exchange, workspace_pair as pair
from .result_value import describe_result


def export(database, digest):
    with closing(pair.connect(database, True)) as db:
        db.execute("BEGIN")
        record = db.execute("""SELECT r.order_id,o.plan,r.workbook,r.received,r.actual,r.results
            FROM odses_receipt r JOIN odses_order o ON o.id=r.order_id WHERE r.digest=?""",
                            (digest,)).fetchone()
        if not record:
            raise ValueError("Квитанция ODSES не найдена")
        uid, plan, content, received, actual, results = record
        reviews = {}
        for key, version, status, outcome, role, reason, date in db.execute("""
            SELECT row_key,version,status,check_outcome,status_by,reason,recorded
            FROM odses_result_review WHERE receipt=? ORDER BY version""", (digest,)):
            reviews.setdefault(key, []).append({
                "type": "result:Review", "result:version": version, "result:status": status,
                "result:outcome": outcome, "author": role, "reason": reason, "recordedAt": date})
    if pair.digest(content) != digest:
        raise ValueError("Контрольная сумма книги не совпадает с квитанцией")
    plan = json.loads(plan)
    with closing(load_workbook(BytesIO(content))) as book:
        facts, rows = exchange.verify(book, uid, plan)
    if facts != json.loads(actual) or rows != json.loads(results):
        raise ValueError("Данные квитанции расходятся с исходной книгой")
    return document(uid, plan, digest, received, facts, rows, reviews)


def document(uid, plan, digest, received, facts, rows, reviews):
    context = json.loads(Path(__file__).with_name("odses-context.jsonld").read_bytes())["@context"]
    context["result"] = "urn:labnoc:result:v1:"
    source = "urn:sha256:" + digest
    doc = {"@context": context, "type": "result:Receipt", "recordedAt": received,
           "result:order": {"id": "urn:uuid:" + uid},
           "sources": [{"id": source, "type": "SourceFile", "sha256": digest}],
           "result:method": plan["method"], "observations": [], "result:conditions": [],
           "result:plannedEquipment": []}
    for i, line in enumerate(plan["environment"].splitlines(), 1):
        fact, note = facts[str(i)]
        doc["result:conditions"].append({"environment": line, "result:actual": fact, "reason": note})
    for item in plan.get("equipment", []):
        doc["result:plannedEquipment"].append({
            "result:set": {"id": "urn:uuid:" + item[16]},
            "result:instrument": {"id": "urn:uuid:" + item[12]},
            "result:organization": {"id": "urn:uuid:" + item[13]},
            "result:from": item[5], "result:to": item[6]})
    design = {key: parts for key, *parts in exchange.plan_rows(uid, plan)}
    for row in rows:
        key = row["key"]
        variant, plot, sample, parallel = design[key]
        raw = json.loads(row["value"])
        decisions = reviews.get(key, [])
        entry = {"id": source + "#" + key, "type": "Observation",
                 "result:row": {"id": "urn:uuid:" + key}, "result:variant": variant,
                 "result:plot": plot, "result:sample": sample, "result:parallel": parallel,
                 "indicator": plan["indicator"], "unit": plan["unit"], "value": raw,
                 "reason": row["note"], **describe_result(raw),
                 "locations": [{"type": "Locator", "file": source, "sheet": exchange.REACTION,
                                "cell": f"D{row['n']}"}],
                 "result:reviews": decisions, "result:outcome": "not_checked"}
        if decisions:
            for field in ("result:status", "result:outcome"):
                entry[field] = decisions[-1][field]
        elif raw is None:
            entry["result:status"] = "not_measured"
        doc["observations"].append(entry)
    return doc


def save(database, digest, output):
    data = json.dumps(export(database, digest), ensure_ascii=False, indent=2, allow_nan=False)
    try:
        with output.open("x", encoding="utf8") as stream:
            stream.write(data + "\n")
    except FileExistsError as exc:
        raise ValueError("Файл уже существует. Выберите другое имя.") from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("receipt")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        save(args.database, args.receipt, args.output)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
