"""Двусторонняя сверка файлов опыта, заданий XLSX и квитанций JSON-LD с профилями digital_shadow."""
import argparse
import hashlib
import json
from contextlib import closing
from io import BytesIO
from pathlib import Path
from subprocess import PIPE, run
import sys
from tempfile import TemporaryDirectory

from openpyxl import Workbook, load_workbook

from checks.verify_receipt import SPEC, verify as verify_receipt
from checks.verify_work_order import example
from checks.verify_replication import replication_example
from labnoc import design, measurement_book, work_profile


def check_contract(profile):
    from rdflib import Graph
    from rdflib.compare import isomorphic

    def schema(folder):
        data = json.loads((folder / "receipt.schema.json").read_bytes())
        return json.dumps(data, sort_keys=True, allow_nan=False)

    if schema(SPEC) != schema(profile):
        raise ValueError("Различаются правила Receipt в receipt.schema.json")
    local = Graph().parse(SPEC / "receipt.ttl", format="turtle")
    public = Graph().parse(profile / "receipt.ttl", format="turtle")
    if not isomorphic(local, public):
        raise ValueError("Различаются графы OWL в receipt.ttl")


def check_receipts(repo, paths):
    checker = repo / "scripts/check_receipt.py"
    if not checker.is_file():
        raise ValueError("В выбранной копии digital_shadow отсутствует scripts/check_receipt.py")
    profile = repo / "odses"
    check_contract(profile)
    examples = (SPEC / "receipt.example.jsonld", profile / "receipt.example.jsonld")
    for path in (*examples, *paths):
        doc = json.loads(path.read_bytes())
        count = verify_receipt(doc, profile=profile)
        result = run([sys.executable, checker, path, "--json"], stdout=PIPE, check=True, timeout=120)
        returned = json.loads(result.stdout)
        if json.dumps(returned, sort_keys=True) != json.dumps(doc, sort_keys=True):
            raise ValueError("После чтения в digital_shadow изменились данные квитанции")
        if path in examples:
            kinds = {row["result:kind"] for row in returned["observations"]}
            if kinds != {"numeric", "text", "missing", "upperBound", "belowLOD", "belowLOQ"}:
                raise ValueError("В учебной квитанции должны быть все шесть видов записей")
        print(f"Двустороннее чтение Receipt — {count} наблюдений", flush=True)


def check_design_files(repo, root):
    public = json.loads((repo / "odses/design-files.example.jsonld").read_bytes())
    source, = public["sources"]
    path = root / source["filename"]
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Учебный файл должен находиться во временной папке")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(exist_ok=False)
    form = root / "design.json"
    data = dict(experiment=public["dct:subject"], description=public["dct:description"],
                evidence=dict(file=source["filename"], locator="учебный файл"), assignments=[],
                files=[dict(file=source["filename"], description=source["dct:description"])])
    form.write_text(json.dumps(data), encoding="utf-8")
    db = root / "files.sqlite"
    revision = design.register(db, form, "Методист", "Учебная проверка")
    exported = design.export_files(design.read(db, revision))
    if exported != dict(public, id="urn:sha256:" + revision):
        raise ValueError("Реквизиты учебного файла не совпали с примером digital_shadow")
    output = root / "files.jsonld"
    path.write_bytes(b"demo")
    updated = design.register(db, form, "Методист", "Изменение файла", revision)
    current = design.export_files(design.read(db, updated))
    changed, = current["sources"]
    if (changed["sha256"] != hashlib.sha256(b"demo").hexdigest() or changed["dcat:byteSize"] != 4
            or current["prov:wasRevisionOf"]["id"] != exported["id"]
            or design.export_files(design.read(db, revision)) != exported):
        raise ValueError("Нарушена история файлов опыта")
    for doc in (exported, current):
        output.write_text(json.dumps(doc), encoding="utf-8")
        run([sys.executable, repo / "scripts/check_design_files.py", output], check=True)


def verify(repo):
    profile = repo / "odses"
    receipt = json.loads((SPEC / "receipt.example.jsonld").read_bytes())
    count = verify_receipt(receipt, profile=profile)
    print(f"Квитанция ЛабНОЦ — {count} наблюдений, проверены поля ODSES и RDF", flush=True)
    checker = repo / "scripts/check_work_order.py"
    public = repo / "odses/work-order.example.jsonld"
    run([sys.executable, checker, public], check=True)
    reference = json.loads(public.read_bytes())
    with closing(Workbook()) as book:
        work_profile.write(book, reference)
        stream = BytesIO()
        book.save(stream)
    stream.seek(0)
    with closing(load_workbook(stream)) as book:
        assert work_profile.read(book) == reference
        work_profile.verify(book, reference)
        rows = reference["lab:rows"]
        if not rows or any("lab:determination" not in row for row in rows):
            raise ValueError("Для сверки нужен учебный пример digital_shadow с разметкой определений")
        entries = [{k.removeprefix("lab:"): v for k, v in row["lab:determination"].items()} for row in rows]
        measurement_book.validate_plan(rows[0]["lab:variant"], len(rows), entries)
        counts = measurement_book.replication_counts(entries)
        assert counts["experimental_units"] == 1 and counts["determinations"] == 2
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        workbook = root / "training.xlsx"
        _, _, revision, order = example(root, workbook)
        with closing(load_workbook(workbook)) as book:
            data = work_profile.read(book)
            assert data["id"] == "urn:uuid:" + order
            assert data["lab:design"]["id"] == "urn:sha256:" + revision
            assert [r["id"][9:] for r in data["lab:rows"]] == [row[0] for row in list(book["Результаты"].values)[1:]]
        exported = root / "training.jsonld"
        exported.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, checker, exported], check=True)
        nested = root / "replication"
        nested.mkdir()
        _, output, entries = replication_example(nested)
        with closing(load_workbook(output)) as book:
            data = work_profile.read(book)
            assert [r["lab:determination"] for r in data["lab:rows"]] == [
                {"lab:" + k: v for k, v in entry.items()} for entry in entries]
        exported.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        run([sys.executable, checker, exported], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public_repo", type=Path)
    parser.add_argument("--receipt", type=Path, nargs="*", metavar="JSONLD",
                        help="Сверить оба учебных примера Receipt и дополнительные квитанции")
    parser.add_argument("--files", action="store_true", help="Сверить две редакции списка файлов опыта")
    args = parser.parse_args()
    if args.files:
        with TemporaryDirectory() as tmp:
            check_design_files(args.public_repo, Path(tmp))
        print("Проверены две редакции списка файлов опыта", flush=True)
    verify(args.public_repo)
    if args.receipt is not None:
        try:
            check_receipts(args.public_repo, args.receipt)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
