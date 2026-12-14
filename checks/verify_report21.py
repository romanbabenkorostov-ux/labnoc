"""Сверка автономной поставки раздела 2.1 с каждой адресованной записью."""
from collections import Counter
from contextlib import closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from xml.etree import ElementTree as ET

from openpyxl import Workbook, load_workbook

from labnoc import report21, report2025, workspace_pair as pair
from labnoc.chart_check2025 import CHART
from labnoc.portable_html import read_package, register_html


def verify(report, folder):
    with TemporaryDirectory(dir=folder) as tmp:
        root = Path(tmp)
        db = pair.discover(root)
        digest = pair.filehash(report)
        with closing(pair.connect(db)) as conn, conn:
            conn.execute("INSERT INTO odses_package VALUES ('test','2026-12-14',X'00')")
            conn.execute("""INSERT INTO odses_data_file(batch,id,checksum_sha256)
                            VALUES ('test','report',?)""", (digest,))
            conn.execute("""INSERT INTO odses_experiment(batch,id,kind,code,title)
                            VALUES ('test','root','research','LABNOC','Тест')""")
        page = report21.publish(db, report, root / "export")
        register_html(db, page)
        with closing(pair.connect(db, True)) as conn:
            cards = {alias: read_package(content) for alias, content in
                     conn.execute("SELECT filename,content FROM html_package")}
            assert len(cards) == sum(report21.EXPECTED.values()) + 1
            assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        with closing(pair.connect(db)) as conn, conn:
            records = list(report21.extract(report))
            count, = conn.execute("SELECT count(*) FROM odses_review_question").fetchone()
            assert count == len(list(report21.questions(records))) > 0
            key, = conn.execute("SELECT id FROM odses_review_question LIMIT 1").fetchone()
            conn.execute("UPDATE odses_review_question SET status='answered',answer='Тест' WHERE id=?", (key,))
            report21.register_questions(conn, digest, records)
            assert conn.execute("SELECT count(*) FROM odses_review_question").fetchone() == (count,)
            assert conn.execute("SELECT status,answer FROM odses_review_question WHERE id=?",
                                (key,)).fetchone() == ("answered", "Тест")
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
        assert "image17.png" in cards["report25-b200-r5-c5.html"]["lab:searchText"]
        assert "LOQ" in cards["report25-b272-r1-c4.html"]["lab:title"]
        assert "Стебли" in cards["report25-b320-r10-c16.html"]["lab:title"]
        assert "НБ" in cards["report25-b320-r6-c2.html"]["lab:searchText"]
        assert "Ni · Обменные · НрП" in cards["report25-b386-r5-c2.html"]["lab:title"]
        assert "К · РП · Cu" in cards["report25-b380-r3-c3.html"]["lab:title"]
        assert "Справочные данные" in cards["report25-b412-r2-c2.html"]["lab:searchText"]
        print(sum(counts.values()), "адресов, повторный импорт проверен")
        with ZipFile(report) as archive:
            body = ET.fromstring(archive.read("word/document.xml")).find(report21.WORD + "body")
            grids = {b: list(report21.grid(body[b - 1])) for b in report2025.EXPECTED}
        page = report2025.publish(db, report, root / "remaining")
        register_html(db, page)
        with closing(pair.connect(db, True)) as conn, closing(load_workbook(page.with_suffix(".xlsx"))) as book:
            assert conn.execute("SELECT count(*) FROM odses_review_question").fetchone() == (count + 4,)
            address, = conn.execute("SELECT entity_id FROM odses_review_question WHERE question LIKE '%потенциала, мВ?'").fetchone()
            assert address.count("(4)") == 12
            objects = list(book.worksheets[1].values)[1:]
            assert Counter(row[0] for row in objects) == {"Диаграмма": 17, "Изображение": 44, "Формула": 5}
            assert len({row[2] for row in objects}) == 61
            counts.clear()
            expected_digest = pair.filehash(report)
            for number, block, n, col, kind, variant, group, indicator, value, note, uid, digest in list(book.active.values)[1:]:
                alias = f"report25-b{block}-r{n}-c{col}.html"
                data, = conn.execute("SELECT content FROM html_package WHERE filename=?", (alias,)).fetchone()
                card = read_package(data)
                obs, = card["lab:elementaryExperiment"]["lab:observations"]
                assert obs["lab:value"] == value == grids[block][n - 1][col - 1][0]
                assert digest == expected_digest
                if block == 1046 and col == 4:
                    assert value.endswith("±") and note
                if block == 926:
                    assert group == "Площадь, мкм2"
                counts[block] += 1
            assert counts == report2025.EXPECTED
            print(sum(counts.values()), "адресов и", len(objects), "объектов")

        page = report2025.publish(db, report, root / "charts", charts=True)
        report2025.publish(db, report, root / "charts-again", charts=True)
        with closing(pair.connect(db, True)) as conn, ZipFile(report) as archive, closing(
                load_workbook(page.with_suffix(".xlsx"))) as book:
            assert conn.execute("SELECT count(*) FROM odses_review_question").fetchone() == (count + 7,)
            address, = conn.execute("SELECT entity_id FROM odses_review_question WHERE question=?",
                                    (report2025.DUPLICATE,)).fetchone()
            assert "chart17.xml" in address and "chart18.xml" in address
            assert book.active.max_row == 73
            checked = Counter()
            fixtures = {}
            for name in ("2.1.xlsx", "2.3.xlsx"):
                fixture = Workbook()
                fixture.create_sheet("Sheet1")
                fixtures[name] = fixture
            for row in list(book.active.values)[1:]:
                number, block, idx, point = row[:4]
                member, digest, name, mode, cell, unit, plus, minus = row[12:20]
                xml = archive.read(member)
                assert report21.sha(xml) == digest
                series = list(ET.fromstring(xml).iter(CHART + "ser"))[idx]
                for path, expected in (("val", row[8]), ("cat", row[5]), ("errBars/plus", plus),
                                       ("errBars/minus", minus)):
                    field = series.find("/".join(CHART + part for part in path.split("/")))
                    assert field.findtext(f".//{CHART}pt[@idx='{point}']/{CHART}v") == expected
                alias = f"report25-b{block}-r{idx}-c{point}.html"
                data, = conn.execute("SELECT content FROM html_package WHERE filename=?", (alias,)).fetchone()
                obs, = read_package(data)["lab:elementaryExperiment"]["lab:observations"]
                assert obs["lab:role"] == "chart" and obs["lab:value"] == row[8]
                assert member in obs["lab:address"] and cell in obs["lab:address"]
                if mode == "External":
                    assert row[20] is None and row[28] == "Книга не выбрана"
                    assert row[28] in obs["lab:address"]
                    for address, value in zip((cell, *row[21:24]), (row[8], row[5], plus, minus)):
                        fixtures[name]["Sheet1"][address.split("!")[1]] = value
                    continue
                checked[name] += 1
                assert row[20] == report21.sha(archive.read("word/embeddings/" + name))
                assert row[20] in obs["lab:address"]
                assert row[21] == f"Sheet1!B{4 + point}"
                assert row[22] == row[23] == cell.replace("!C", "!D").replace("!H", "!I")
                assert row[24:] == (row[8], row[5], plus, minus, "Совпадает")
            assert len(checked) == 4 and set(checked.values()) == {8}
            print("72 точки сверены с XML, 32 со встроенными книгами, повторный выпуск проверен")

        paths = [root / name for name in fixtures]
        assert report2025.external_books(paths)["2.1.xlsx"] == "Файл недоступен"
        paths[0].write_bytes(b"broken")
        assert report2025.external_books(paths)["2.1.xlsx"] == "Не удалось прочитать Sheet1"
        for path in paths:
            fixtures[path.name].save(path)
            fixtures[path.name].close()
        verified = report2025.publish(db, report, root / "verified", charts=True, books=paths)
        with closing(load_workbook(verified.with_suffix(".xlsx"))) as book:
            for row in list(book.active.values)[1:]:
                assert row[28] == "Совпадает"
                if row[15] == "External":
                    assert row[20] == pair.filehash(root / row[14])
        with closing(load_workbook(paths[0])) as book:
            book["Sheet1"]["C19"] = 0
            book["Sheet1"]["D19"] = None
            book.save(paths[0])
        partial = report2025.publish(db, report, root / "partial", charts=True, books=paths[:1])
        with closing(load_workbook(partial.with_suffix(".xlsx"))) as book:
            statuses = Counter(row[28] for row in list(book.active.values)[1:])
            assert statuses == {"Совпадает": 63, "Расхождение": 1, "Книга не выбрана": 8}
        with closing(pair.connect(db, True)) as conn:
            assert conn.execute("SELECT count(*) FROM odses_review_question").fetchone() == (count + 8,)
            address, note = conn.execute("SELECT entity_id,question FROM odses_review_question "
                                         "WHERE question LIKE '%2.1.xlsx, Sheet1!C19%'").fetchone()
            assert "ряд 0 · точка 0" in address and "книга 0" in note and "нет значения" in note
        print("Проверены обе внешние книги на тестовых данных и частичный выпуск")

        data = {"Книга": "тест.xlsx", "Ячейка": "Лист!A2", "number": "2.3.13", "Часть DOCX": "test.xml"}
        notes = []
        report2025.compare_cells(data, {"Лист!A2": "0"}, [("Значение", "Лист!A2", "1"),
                                 ("Планка +", "Лист!B2", "0")], notes)
        assert data["Значение XLSX"] == "0" and data["Планка + XLSX"] is None
        with closing(pair.connect(db)) as conn, conn:
            record = [(data, 861, (0, 1, "chart", notes))]
            report21.register_questions(conn, expected_digest, record)
            address, note = conn.execute("SELECT entity_id,question FROM odses_review_question WHERE question=?",
                                         (notes[0],)).fetchone()
            assert "ряд 0 · точка 1" in address and "Лист!A2" in note and "нет значения" in note


if __name__ == "__main__":
    verify(Path(sys.argv[1]), Path(sys.argv[2]))
