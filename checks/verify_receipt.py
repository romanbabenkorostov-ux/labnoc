"""Проверка квитанции ODSES 4.1 без изменения исходного JSON-LD и SQLite."""
import argparse
from contextlib import closing
from datetime import date
from hashlib import sha256
from io import BytesIO
import json
import sqlite3
from pathlib import Path
from zipfile import BadZipFile

from jsonschema import Draft202012Validator, ValidationError

from labnoc.odses_receipt import export
from labnoc.result_value import describe_result

SPEC = Path(__file__).resolve().parents[1] / "spec"


def check_workbook(doc, path):
    from openpyxl import load_workbook
    from labnoc import odses_exchange as exchange

    data = path.read_bytes()
    if sha256(data).hexdigest() != doc["sources"][0]["sha256"]:
        raise ValueError("SHA-256 возвращённого XLSX расходится с квитанцией")
    with closing(load_workbook(BytesIO(data))) as book:
        if set(book.sheetnames) != set(exchange.SHEETS):
            raise ValueError("Проверьте четыре листа ODSES 4.1")
        passport = {}
        for row in book[exchange.PASSPORT].values:
            label = row[0]
            if not any(value is not None for value in row):
                continue
            if (not isinstance(label, str) or label in passport or len(row) < 2
                    or (label.startswith("Прибор ") and len(row) < 18)):
                raise ValueError("Повреждён паспорт задания XLSX")
            passport[label] = row[1:]
        if not {"Задание", "Методика", "Показатель", "Единица"} <= passport.keys():
            raise ValueError("В паспорте отсутствуют обязательные поля")
        if (passport["Задание"][0] != doc["result:order"]["id"].removeprefix("urn:uuid:")
                or passport["Методика"][0] != doc["result:method"]):
            raise ValueError("Номер задания или методика расходится с паспортом")
        devices = [(v[12], v[13], v[16], v[5], v[6]) for k, v in passport.items() if k.startswith("Прибор ")]
        planned = [(item["result:instrument"]["id"][9:], item["result:organization"]["id"][9:],
                    item["result:set"]["id"][9:], item["result:from"], item["result:to"])
                   for item in doc["result:plannedEquipment"]]
        if len(devices) != len(planned) or set(devices) != set(planned):
            raise ValueError("Оборудование, организация или даты расходятся с паспортом")

        def indexed(sheet):
            rows = {}
            for n, row in enumerate(book[sheet].iter_rows(min_row=2, values_only=True), 2):
                if any(value is not None for value in row):
                    key = f"D{n}" if sheet == exchange.REACTION else row[0]
                    if key in rows:
                        raise ValueError(f"{sheet} — повтор ключа строки")
                    rows[key] = row
            return rows

        conditions = indexed(exchange.ENVIRONMENT)
        for i, item in enumerate(doc["result:conditions"], 1):
            if conditions.pop(str(i), ())[1:4] != (item["environment"], item["result:actual"], item["reason"]):
                raise ValueError(f"Условие {i} расходится с XLSX")
        design = indexed(exchange.DESIGN)
        results = indexed(exchange.REACTION)
        for row in doc["observations"]:
            cell = row["locations"][0]["cell"]
            key = row["result:row"]["id"][9:]
            identity = (key, row["result:variant"], row["result:plot"])
            sample = (row["result:sample"], row["result:parallel"])
            expected = (*identity, row["value"], row.get("reason"), *sample, row["indicator"], row["unit"])
            if (results.pop(cell, ())[:9] != expected or design.pop(key, ())[:5] != identity + sample
                    or row["indicator"] != passport["Показатель"][0] or row["unit"] != passport["Единица"][0]):
                raise ValueError(f"{cell} — запись или ключ строки расходится с XLSX")
        if conditions or design or results:
            raise ValueError("В квитанции пропущены строки XLSX")


def check_result_values(doc, graph):
    from rdflib import Literal, URIRef

    context = doc["@context"]
    for row in doc["observations"]:
        node = URIRef(row["id"])
        for key in ("value", "reason", "result:kind", "result:qualifier", "result:limit"):
            prefix, _, term = key.rpartition(":")
            predicate = URIRef(context[prefix or "@vocab"] + term)
            expected = set() if row.get(key) is None else {Literal(row[key])}
            if set(graph.objects(node, predicate)) != expected:
                cell = row["locations"][0]["cell"]
                raise ValueError(f"{cell} — поле {key} изменилось при чтении RDF")


def check_profile(doc, profile):
    from rdflib import Graph, RDF, URIRef

    context = json.loads((profile / "context.jsonld").read_bytes())["@context"]
    if doc["@context"] != {**context, "result": "urn:labnoc:result:v1:"}:
        raise ValueError("Контекст возврата расходится с публичным профилем ODSES")
    public = json.loads((profile / "provenance.schema.json").read_bytes())["properties"]
    source = public["sources"]["items"]["properties"]
    fields = public["observations"]["items"]["properties"]
    Draft202012Validator(public["recordedAt"]).validate(doc["recordedAt"])
    for key in ("id", "type", "sha256"):
        Draft202012Validator(source[key]).validate(doc["sources"][0][key])
    for entry in doc["observations"]:
        for key in ("type", "indicator", "unit", "locations", "value"):
            if key == "value" and entry["result:kind"] != "numeric":
                continue
            try:
                Draft202012Validator(fields[key]).validate(entry[key])
            except ValidationError as exc:
                cell = entry["locations"][0]["cell"]
                raise ValueError(f"{cell} — поле {key} расходится с профилем ODSES") from exc

    vocabulary = Graph().parse(profile / "provenance.ttl", format="turtle")
    vocabulary.parse(SPEC / "receipt.ttl", format="turtle")
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    terms = (set(graph.predicates()) - {RDF.type}) | set(graph.objects(None, RDF.type))
    missing = terms - set(vocabulary.subjects(RDF.type))
    if missing:
        raise ValueError(f"В словарях нет терминов {sorted(missing)}")
    check_result_values(doc, graph)
    nodes = set(graph.subjects(RDF.type, URIRef(context["@vocab"] + "Observation")))
    if nodes != {URIRef(row["id"]) for row in doc["observations"]}:
        raise ValueError("Состав наблюдений изменился при чтении RDF")


def verify(doc, database=None, *, workbook=None, profile=None):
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
        if raw is None and not (entry.get("reason") or "").strip():
            raise ValueError(f"{cell} — отсутствует причина пропуска")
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
    if workbook is not None:
        check_workbook(doc, workbook)
    if profile is not None:
        check_profile(doc, profile)
    return len(keys)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--workbook", type=Path, help="Возвращённая книга XLSX")
    parser.add_argument("--profile", type=Path, help="Каталог odses доверенной копии digital_shadow")
    args = parser.parse_args()
    try:
        count = verify(json.loads(args.receipt.read_bytes()), args.database,
                       workbook=args.workbook, profile=args.profile)
    except ValidationError as exc:
        parser.error(f"{exc.json_path} — {exc.message}")
    except (BadZipFile, KeyError) as exc:
        parser.error(f"Проверьте структуру XLSX и файлов профиля ODSES — {exc}")
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print("Проверено наблюдений —", count)
    if args.workbook:
        print("SHA-256 и строки четырёх листов совпадают с квитанцией")
    if args.profile:
        print("Проверены общие поля ODSES и словарь Receipt. Проверка Revision не выполнялась.")
