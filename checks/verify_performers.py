"""Проверка ведомости по исходному перечню и таблицам отчёта."""
import hashlib
import json
from pathlib import Path
from uuid import UUID
from xml.etree import ElementTree
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def verify():
    data = json.loads((ROOT / "spec/performers.json").read_bytes())
    sources = {}
    for key, entry in data["sources"].items():
        path = ROOT / "опыты" / entry["file"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"], path
        sources[key] = path

    lines = sources["list"].read_text(encoding="utf-8-sig").splitlines()
    people = {person["id"]: person for person in data["people"]}
    assert len(people) == len(data["people"]) == 11
    assert all(UUID(key).version == 7 for key in people)
    seen = set()
    assert [group["number"] for group in data["groups"]] == list(range(1, 8))
    for group in data["groups"]:
        line = lines[group["line"] - 1]
        assert group["title"] in line
        for key in group["people"]:
            assert people[key]["source_name"] in line
            seen.add(key)
        for item in group["items"]:
            assert lines[item["line"] - 1].lstrip("·").strip() == item["text"]
    assert seen == set(people)
    assert sum(len(group["items"]) for group in data["groups"]) == 28

    academy = sources["academy"].read_text(encoding="utf-8-sig").splitlines()
    for person in people.values():
        entry = person["academy"]
        assert entry["source"] == "academy"
        record = academy[entry["line"] - 1].removeprefix("- ")
        name = person["full_name"]
        surname, given, patronymic = name.split()
        assert person["source_name"].split()[0] == surname
        initials = f"{given[0]}.{patronymic[0]}."
        if person.get("report_name"):
            assert person["report_name"] == f"{initials} {surname}"
        else:
            assert person["source_name"] == f"{surname} {initials}"
        if record.endswith(" — профессора"):
            assert name in record.removesuffix(" — профессора").split(", ")
            assert entry["positions"] == ["профессор"]
        else:
            fields = record.split(", ")
            assert fields[0] == name and fields[-2:] == ["н/д", "н/д"]
            assert fields[1:-2] == entry["positions"] and entry["positions"]

    with ZipFile(sources["report2025"]) as archive:
        tables = ElementTree.fromstring(archive.read("word/document.xml")).findall(".//{*}tbl")
    for person in people.values():
        pos = person["reported_position"]
        if pos:
            row = tables[pos["table"] - 1].findall("{*}tr")[pos["row"] - 1]
            cells = ["".join(node.text or "" for node in cell.findall(".//{*}t"))
                     for cell in row.findall("{*}tc")]
            assert cells[0] == pos["text"]
            surname, initials = person["source_name"].split()
            assert cells[-1] == person.get("report_name", f"{initials} {surname}")


if __name__ == "__main__":
    verify()
    print("OK")
