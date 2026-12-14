"""Сверка автономной поставки раздела 2.1 с каждой адресованной записью."""
from collections import Counter
from contextlib import closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from openpyxl import load_workbook

from labnoc import report21, workspace_pair as pair
from labnoc.portable_html import read_package, register_html


def verify(report, folder):
    with TemporaryDirectory(dir=folder) as tmp:
        root = Path(tmp)
        db = pair.discover(root)
        page = report21.publish(db, report, root / "export")
        register_html(db, page)
        with closing(pair.connect(db, True)) as conn:
            cards = {alias: read_package(content) for alias, content in
                     conn.execute("SELECT filename,content FROM html_package")}
            assert len(cards) == 1165
            assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        counts = Counter()
        with closing(load_workbook(page.with_suffix(".xlsx"), read_only=True)) as book:
            for row in book.active.iter_rows(min_row=2, values_only=True):
                number, block, n, col, kind, variant, group, indicator, value, note, uid, digest = row
                card = cards[f"report25-b{block}-r{n}-c{col}.html"]
                obs, = card["lab:elementaryExperiment"]["lab:observations"]
                assert card["sources"][0]["sha256"] == digest
                assert obs["lab:value"] == value
                assert report21.KINDS[obs["lab:role"]] == kind
                counts[block] += 1
        assert counts == report21.EXPECTED
        assert "Стебли" in cards["report25-b320-r10-c16.html"]["lab:title"]
        assert "НБ" in cards["report25-b320-r6-c2.html"]["lab:searchText"]
        assert "Ni · Обменные · НрП" in cards["report25-b386-r5-c2.html"]["lab:title"]
        assert "К · РП · Cu" in cards["report25-b380-r3-c3.html"]["lab:title"]
        assert "Справочные данные" in cards["report25-b412-r2-c2.html"]["lab:searchText"]
        print(sum(counts.values()), "адресов, повторный импорт проверен")


if __name__ == "__main__":
    verify(Path(sys.argv[1]), Path(sys.argv[2]))
