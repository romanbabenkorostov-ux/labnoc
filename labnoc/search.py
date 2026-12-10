"""Поиск по архивному ряду ИПБС и принятым книгам лаборатории."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .provenance import SERIES, archive_writer, database, export_revision
from .work_order import planned_rows


def normalize(value):
    return " ".join(value.casefold().replace("ё", "е").split())


def add_returns(conn, expected, sources, matches, missing, conclusions):
    receipts = conn.exec_driver_sql("""
        SELECT r.id,r.digest,r.filename,r.ordinal,r.order_id,w.design,d.snapshot,q.criteria
        FROM order_return r JOIN work_order w ON w.id=r.order_id
        JOIN design_revision d ON d.id=w.design JOIN assignment_draft a ON a.id=w.draft
        JOIN observation_search q ON q.id=a.search_id
        WHERE NOT EXISTS (SELECT 1 FROM order_return newer
                          WHERE newer.order_id=r.order_id AND newer.ordinal>r.ordinal)
        ORDER BY r.order_id""").mappings()
    for receipt in receipts:
        criteria = json.loads(receipt["criteria"])
        if any(normalize(criteria.get(key, "")) != value for key, value in expected.items()):
            continue
        conclusion = conn.exec_driver_sql(
            "SELECT * FROM conclusion WHERE receipt=? ORDER BY ordinal DESC LIMIT 1",
            (receipt["id"],)).mappings().first()
        if conclusion:
            conclusions.append(dict(conclusion, design=receipt["design"], order=receipt["order_id"]))
        plan = json.loads(receipt["snapshot"])["work_plan"]
        variants = {key: (name, repeat) for key, name, repeat in planned_rows(receipt["order_id"], plan)}
        file_id = "urn:sha256:" + receipt["digest"]
        sources.append(dict(id=file_id, type="SourceFile", filename=receipt["filename"], sha256=receipt["digest"]))
        rows = conn.exec_driver_sql("SELECT * FROM returned_row WHERE receipt=? ORDER BY row_number",
                                    (receipt["id"],)).mappings()
        for row in rows:
            key = row["row_key"]
            variant, repeat = variants[key]
            value = json.loads(row["value_json"])
            record = dict(criteria, value=value, comment=row["comment"], variant=variant, repeat=repeat,
                          row_key=key, method=plan["method"], unit=plan["unit"], order=receipt["order_id"],
                          design=receipt["design"], receipt=receipt["id"], return_ordinal=receipt["ordinal"],
                          aggregation="Строка повторности", origin="work_order_return",
                          locations=[dict(type="Locator", file=file_id, sheet="Результаты",
                                          cell=f"D{row['row_number']}")])
            if value is None:
                missing.append(record)
            else:
                matches.append(record)


def search(path, substance, environment, indicator, *, form=None, level=None, revision=None,
           project=None, hypothesis=None):
    if not path.is_file():
        raise FileNotFoundError(path)
    criteria = dict(substance=substance, environment=environment, indicator=indicator)
    criteria.update({key: value for key, value in (("form", form), ("level", level)) if value is not None})
    if any(not isinstance(value, str) or not value.strip() for value in criteria.values()):
        raise ValueError("Укажите непустое значение каждого условия")
    expected = {key: normalize(value) for key, value in criteria.items()}
    research = {}
    for key, value in (("project", project), ("hypothesis", hypothesis)):
        if value is not None:
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Укажите непустое значение {key}")
            research[key] = value.strip()
    include_returns = revision is None
    with archive_writer(path) as conn:
        if revision is None:
            revision = conn.exec_driver_sql("SELECT id FROM revision WHERE series=? ORDER BY ordinal DESC LIMIT 1",
                                            (SERIES,)).scalar_one_or_none()
        elif not conn.exec_driver_sql("SELECT 1 FROM revision WHERE series=? AND id=?",
                                      (SERIES, revision)).first():
            raise ValueError("Неизвестная редакция ряда ИПБС")
        matches = []
        sources = []
        if revision:
            document = export_revision(path, revision)
            sources = document["sources"]
            matches = [obs for obs in document["observations"]
                       if all(normalize(obs[key]) == value for key, value in expected.items())]
        missing = []
        conclusions = []
        if include_returns:
            add_returns(conn, expected, sources, matches, missing, conclusions)
        snapshot = dict(sources=sources, observations=matches, missing=missing,
                        scope="archive_and_returns" if include_returns else "archive_revision")
        if conclusions:
            snapshot["conclusions"] = conclusions
        if research:
            snapshot["research"] = research
        result = dict(id=str(uuid4()), recorded=datetime.now(timezone.utc).isoformat(), series=SERIES,
                      revision=revision, criteria=criteria, **snapshot)
        conn.exec_driver_sql("INSERT INTO observation_search VALUES (?,?,?,?,?)",
                             (result["id"], result["recorded"], revision, json.dumps(criteria, ensure_ascii=False),
                              json.dumps(snapshot, ensure_ascii=False)))
    return result


def read(path, identifier):
    if not path.is_file():
        raise FileNotFoundError(path)
    engine = database(path)
    try:
        with engine.connect() as conn:
            row = conn.exec_driver_sql("SELECT * FROM observation_search WHERE id=?", (identifier,)).mappings().one()
            return dict(id=row["id"], recorded=row["recorded"], series=SERIES, revision=row["revision"],
                        criteria=json.loads(row["criteria"]), **json.loads(row["matches"]))
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    find = commands.add_parser("find")
    find.add_argument("database", type=Path)
    for field in ("substance", "environment", "indicator"):
        find.add_argument("--" + field, required=True)
    for field in ("form", "level", "revision", "project", "hypothesis"):
        find.add_argument("--" + field)
    show = commands.add_parser("show")
    show.add_argument("database", type=Path)
    show.add_argument("identifier")
    args = vars(parser.parse_args())
    action, path = args.pop("action"), args.pop("database")
    result = search(path, **args) if action == "find" else read(path, args["identifier"])
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
