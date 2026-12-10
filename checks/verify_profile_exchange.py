"""Двусторонняя сверка XLSX labnoc с публичным профилем digital_shadow."""
import argparse
import json
from contextlib import closing
from io import BytesIO
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory

from openpyxl import Workbook, load_workbook

from checks.verify_work_order import example
from labnoc import work_profile


def verify(repo):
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public_repo", type=Path)
    verify(parser.parse_args().public_repo)
