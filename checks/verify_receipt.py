"""Проверка квитанции ODSES 4.1 без изменения исходного JSON-LD и SQLite."""
import argparse
from datetime import date
import json
import sqlite3
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError

from labnoc.odses_receipt import export
from labnoc.result_value import describe_result

SPEC = Path(__file__).resolve().parents[1] / "spec"


def verify(doc, database=None):
    schema = json.loads((SPEC / "receipt.schema.json").read_bytes())
    Draft202012Validator(schema).validate(doc)
    source, = doc["sources"]
    digest = source["sha256"]
    if source["id"] != "urn:sha256:" + digest:
        raise ValueError("Идентификатор источника не совпадает с SHA-256")
    instruments = set()
    sets = set()
    for item in doc["result:plannedEquipment"]:
        instrument = item["result:instrument"]["id"]
        sets.add(item["result:set"]["id"])
        if instrument in instruments or len(sets) != 1:
            raise ValueError("Повтор прибора или разные наборы в одном задании")
        instruments.add(instrument)
        start, end = (date.fromisoformat(item[k]) for k in ("result:from", "result:to"))
        if end < start:
            raise ValueError("Конец использования прибора раньше начала")
    cells = set()
    keys = set()
    for entry in doc["observations"]:
        key = entry["result:row"]["id"].removeprefix("urn:uuid:")
        location, = entry["locations"]
        cell = location["cell"]
        if cell in cells or key in keys:
            raise ValueError(f"{cell} — повтор ячейки или ключа")
        cells.add(cell)
        keys.add(key)
        if location["file"] != source["id"] or entry["id"] != source["id"] + "#" + key:
            raise ValueError(f"{cell} — неверная ссылка на книгу или ключ строки")
        raw = entry["value"]
        fields = ("result:kind", "result:qualifier", "result:limit")
        if {k: entry[k] for k in fields if k in entry} != describe_result(raw):
            raise ValueError(f"{cell} — вид записи или предел расходится со значением")
        status = "not_measured" if raw is None else None
        outcome = "not_checked"
        for version, review in enumerate(entry["result:reviews"], 1):
            status, outcome = review["result:status"], review["result:outcome"]
            if version != review["result:version"] or not review["reason"].strip():
                raise ValueError(f"{cell} — нарушен порядок решений или пропущено основание")
            if raw is None and status != "not_measured":
                raise ValueError(f"{cell} — недопустимый статус пропуска")
        if (entry.get("result:status"), entry["result:outcome"]) != (status, outcome):
            raise ValueError(f"{cell} — итог расходится с журналом решений")
    if database is not None and doc != export(database, digest):
        raise ValueError("Квитанция отличается от текущей выгрузки из базы")
    return len(keys)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--database", type=Path)
    args = parser.parse_args()
    try:
        count = verify(json.loads(args.receipt.read_bytes()), args.database)
    except ValidationError as exc:
        parser.error(f"{exc.json_path} — {exc.message}")
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print("Проверено наблюдений —", count)
