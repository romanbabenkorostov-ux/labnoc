"""Регистрация и чтение версий дизайна опыта."""
import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .inventory import write_json
from .provenance import archive_writer, database

ROLES = ("постановщик", "руководитель дизайна", "исполнитель", "нормоконтроль")
REGISTRY = Path(__file__).resolve().parents[1] / "spec" / "performers.json"


def required(record, key):
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Заполните поле {key}")
    return value.strip()


def evidence(record, directory):
    path = directory / required(record, "file")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"file": path.name, "sha256": digest, "locator": required(record, "locator")}


def register(db_path, form, author, reason, previous=None):
    if not author.strip() or not reason.strip():
        raise ValueError("Укажите автора и основание редакции")
    data = json.loads(form.read_text(encoding="utf-8-sig"))
    experiment = required(data, "experiment")
    people = {p["id"]: p["full_name"] for p in json.loads(REGISTRY.read_bytes())["people"]}
    if db_path.is_file() and data.get("assignments"):
        engine = database(db_path)
        try:
            with engine.connect() as conn:
                if conn.exec_driver_sql("SELECT 1 FROM sqlite_master WHERE type='table' AND name='kek_person'").first():
                    for uid, name in conn.exec_driver_sql("SELECT DISTINCT uuid,name FROM kek_person"):
                        if uid in people and people[uid] != name:
                            raise ValueError(f"Разные ФИО для UUID {uid} в справочниках исполнителей")
                        people[uid] = name
        finally:
            engine.dispose()
    roles = []
    if not isinstance(data.get("assignments"), list):
        raise ValueError("Укажите массив assignments")
    seen = set()
    for item in data["assignments"]:
        role, person, scope = (required(item, key) for key in ("role", "person", "scope"))
        if role not in ROLES or person not in people:
            raise ValueError("Проверьте роль и UUID специалиста")
        key = (role, person, scope)
        if key in seen:
            raise ValueError("Назначение повторяется")
        seen.add(key)
        roles.append({"role": role, "person": person, "full_name": people[person],
                      "scope": scope, "evidence": evidence(item["evidence"], form.parent)})
    snapshot = {"experiment": experiment, "description": required(data, "description"),
                "evidence": evidence(data["evidence"], form.parent), "assignments": roles,
                "previous": previous, "author": author.strip(), "reason": reason.strip()}
    for key in ("project", "hypothesis"):
        if key in data:
            snapshot[key] = required(data, key)
    if "files" in data:
        if not isinstance(data["files"], list):
            raise ValueError("Укажите массив files")
        attachments = []
        seen_paths = set()
        for item in data["files"]:
            relative = Path(required(item, "file"))
            if relative.anchor or relative in seen_paths:
                raise ValueError("Укажите уникальный относительный путь к файлу опыта")
            seen_paths.add(relative)
            with (form.parent / relative).open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
                size = os.fstat(stream.fileno()).st_size
            attachments.append(dict(file=relative.as_posix(), description=required(item, "description"),
                                    sha256=digest, bytes=size))
        if attachments:
            snapshot["files"] = attachments
    if "work_plan" in data:
        plan = data["work_plan"]
        variants = plan.get("variants")
        if not isinstance(variants, list) or not variants:
            raise ValueError("Укажите варианты задания")
        rows = []
        names = set()
        total = 0
        for variant in variants:
            name = required(variant, "name")
            entries = variant.get("determinations")
            repeats = variant.get("repeats", len(entries) if isinstance(entries, list) else None)
            if name.casefold() in names or type(repeats) is not int or repeats < 1:
                raise ValueError("Проверьте название варианта и число повторностей")
            total += repeats
            if total > 1048575:
                raise ValueError("Строки задания превышают вместимость листа Excel")
            names.add(name.casefold())
            record = dict(name=name, repeats=repeats)
            if "determinations" in variant:
                from .measurement_book import validate_plan
                record["determinations"] = validate_plan(name, repeats, variant["determinations"])
            rows.append(record)
        snapshot["work_plan"] = dict(draft=required(plan, "draft"), method=required(plan, "method"),
                                     unit=required(plan, "unit"), variants=rows,
                                     approval=evidence(plan["approval"], form.parent))
    if "protocol" in data:
        from .design_reference import protocol
        snapshot["protocol"]=protocol(data["protocol"], internal=True)
    if "cooperation" in data:
        from .cooperation import FIELDS
        public = data["cooperation"]
        if not isinstance(public,dict) or set(public)!=set(FIELDS) or not all(
                isinstance(public[k],str) and public[k].strip() for k in ("entity","environment","description","basis")):
            raise ValueError("Проверьте поля самостоятельного публичного описания дизайна")
        if public["hypothesis"] is not None and not isinstance(public["hypothesis"],str):
            raise ValueError("Гипотеза должна быть текстом")
        if not isinstance(public["parameters"],list) or not public["parameters"] or not all(
                isinstance(v,str) and v.strip() for v in public["parameters"]):
            raise ValueError("Укажите перечень исследуемых параметров")
        snapshot["cooperation"] = public
    body = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    identifier = hashlib.sha256(body.encode()).hexdigest()
    with archive_writer(db_path) as conn:
        from .experiment_identity import ensure
        if conn.exec_driver_sql("SELECT 1 FROM sqlite_master WHERE name='experiment_identity'").first():
            ensure(conn.connection.driver_connection,"design:"+experiment)
        if conn.exec_driver_sql("SELECT id FROM design_revision WHERE id=?", (identifier,)).first():
            return identifier
        head = conn.exec_driver_sql(
            "SELECT id,ordinal FROM design_revision WHERE experiment=? ORDER BY ordinal DESC LIMIT 1",
            (experiment,)).first()
        if previous != (head.id if head else None):
            raise ValueError("Укажите текущую версию этого опыта в --previous")
        conn.exec_driver_sql("INSERT INTO design_revision VALUES (?,?,?,?,?,?)",
                             (identifier, experiment, head.ordinal + 1 if head else 1, previous,
                              datetime.now(timezone.utc).isoformat(), body))
    return identifier


def read(db_path, revision):
    if not db_path.is_file():
        raise FileNotFoundError(db_path)
    engine = database(db_path)
    try:
        with engine.connect() as conn:
            row = conn.exec_driver_sql("SELECT * FROM design_revision WHERE id=?", (revision,)).one()
            return dict(json.loads(row.snapshot), id=row.id, ordinal=row.ordinal, recorded=row.recorded)
    finally:
        engine.dispose()


def research_fields(snapshot):
    return [(label, snapshot[key]) for key, label in (("project", "Проект"), ("hypothesis", "Гипотеза"))
            if key in snapshot]


def export_files(snapshot):
    context = json.loads(Path(__file__).with_name("odses-context.jsonld").read_text(
        encoding="utf-8"))["@context"]
    context.update(prov="http://www.w3.org/ns/prov#", dct="http://purl.org/dc/terms/",
                   dcat="http://www.w3.org/ns/dcat#")
    document = {"@context": context, "id": "urn:sha256:" + snapshot["id"], "type": "prov:Plan",
                "dct:subject": snapshot["experiment"], "dct:description": snapshot["description"],
                "sources": []}
    if "project" in snapshot:
        document["dct:isPartOf"] = {"type": "http://xmlns.com/foaf/0.1/Project",
                                    "dct:title": snapshot["project"]}
    if "hypothesis" in snapshot:
        document["urn:labnoc:design:hypothesis"] = snapshot["hypothesis"]
    if "protocol" in snapshot:
        document["urn:labnoc:design:protocol"]={"@value":snapshot["protocol"],"@type":"@json"}
    if snapshot["previous"]:
        document["prov:wasRevisionOf"] = {"id": "urn:sha256:" + snapshot["previous"]}
    for item in snapshot.get("files", []):
        document["sources"].append({"type": ["SourceFile", "dcat:Distribution"],
                                    "filename": item["file"], "sha256": item["sha256"],
                                    "dcat:byteSize": item["bytes"], "dct:description": item["description"]})
    return document


def evidence_location(item):
    return {"type": "Locator", "dct:description": item["locator"],
            "file": {"id": "urn:sha256:" + item["sha256"], "type": "SourceFile",
                     "filename": item["file"], "sha256": item["sha256"]}}


def export_assignments(snapshot):
    document = export_files(snapshot)
    document.update(author=snapshot["author"], reason=snapshot["reason"],
                    recordedAt=snapshot["recorded"], locations=[evidence_location(snapshot["evidence"])])
    document["prov:qualifiedAttribution"] = [
        {"type": "prov:Attribution",
         "prov:agent": {"id": "urn:uuid:" + assignment["person"], "type": "prov:Person",
                        "http://www.w3.org/2000/01/rdf-schema#label": assignment["full_name"]},
         "prov:hadRole": {"type": "prov:Role",
                          "http://www.w3.org/2000/01/rdf-schema#label": assignment["role"]},
         "dct:description": assignment["scope"], "locations": [evidence_location(assignment["evidence"])]}
        for assignment in snapshot["assignments"]]
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    add = sub.add_parser("register")
    add.add_argument("database", type=Path)
    add.add_argument("form", type=Path)
    add.add_argument("--author", required=True)
    add.add_argument("--reason", required=True)
    add.add_argument("--previous")
    show = sub.add_parser("show")
    show.add_argument("database", type=Path)
    show.add_argument("revision")
    for name in ("export-files", "export-assignments"):
        export = sub.add_parser(name)
        export.add_argument("database", type=Path)
        export.add_argument("revision")
        export.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "register":
        print(register(args.database, args.form, args.author, args.reason, args.previous))
    elif args.action == "export-assignments":
        write_json(args.output, export_assignments(read(args.database, args.revision)))
    elif args.action == "export-files":
        write_json(args.output, export_files(read(args.database, args.revision)))
    else:
        print(json.dumps(read(args.database, args.revision), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
