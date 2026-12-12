import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from openpyxl import load_workbook

from checks.verify_work_order import example
from labnoc import assignment, conclusion, search
from labnoc.order_return import preview, read_receipt, receive


class WorkbookReturn(unittest.TestCase):
    def test_reordered_rows_keep_identity_and_return_address(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "sorted.xlsx"
            db, draft_id, _, _ = example(root, out)
            with closing(load_workbook(out)) as book:
                sheet = book["Результаты"]
                plan = list(sheet.values)[1:]
                for dest, row in enumerate(reversed(plan), 2):
                    for col, value in enumerate(row[:3], 1):
                        sheet.cell(dest, col).value = value
                    sheet.cell(dest, 4).value = dest
                book.save(out)
            receipt = read_receipt(db, receive(db, out))
            self.assertEqual([(r["key"], r["cell"], r["value"]) for r in receipt["results"]],
                             [(row[0], f"Результаты!D{pos}", pos)
                              for pos, row in enumerate(reversed(plan), 2)])
            result = search.search(db, **assignment.read(db, draft_id)["criteria"])
            self.assertCountEqual([(r["variant"], r["repeat"], r["value"], r["locations"][0]["cell"])
                                   for r in result["observations"]],
                                  [(row[1], row[2], pos, f"D{pos}")
                                   for pos, row in enumerate(reversed(plan), 2)])

    def test_export_result_kinds(self):
        from rdflib import Graph, Literal, Namespace

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "results.xlsx"
            db, _, _, _ = example(root, out, hypothesis="Учебная гипотеза")
            with closing(load_workbook(out)) as book:
                sheet = book["Результаты"]
                for n, value in enumerate((0, "не определялось", "<0,50", "<LOQ"), 2):
                    sheet.cell(n, 4).value = value
                sheet["E6"] = "Нет пробы"
                book.save(out)
            receipt = receive(db, out)
            identifier = conclusion.register(db, receipt, "недостаточно данных", "Учебный ряд", "методист")
            doc = conclusion.export(db, identifier)
            evidence = doc["prov:wasDerivedFrom"]
            rows = evidence["observations"] + evidence["result:missing"]
            self.assertEqual([(r["locations"][0]["cell"], r.get("value"), r["result:kind"]) for r in rows],
                             [("D2", 0, "numeric"), ("D3", "не определялось", "text"),
                              ("D4", "<0,50", "upperBound"), ("D5", "<LOQ", "belowLOQ"),
                              ("D6", None, "missing")])
            self.assertEqual([r.get("result:qualifier") for r in rows], ["=", None, "<", "<", None])
            graph = Graph().parse(data=json.dumps(doc), format="json-ld")
            terms = Namespace("urn:labnoc:result:v1:")
            self.assertEqual({str(v) for v in graph.objects(None, terms.kind)}, {r["result:kind"] for r in rows})
            node, = graph.subjects(terms.kind, Literal("upperBound"))
            self.assertEqual(list(graph.objects(node, terms.limit)), list(graph.objects(None, terms.limit)))
            self.assertEqual([v.toPython() for v in graph.objects(node, terms.limit)], [0.5])

    def test_detection_and_quantification_limits(self):
        from labnoc.result_value import describe_result
        from labnoc.cca_observation import measurement
        for raw, kind in (("<LOD", "belowLOD"), ("< lod", "belowLOD"), ("<LOQ", "belowLOQ")):
            self.assertEqual(describe_result(raw), {"result:kind": kind, "result:qualifier": "<"})
            with self.assertRaises(ValueError):
                measurement(raw)

    def test_preview_keeps_archive_unchanged(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "filled.xlsx"
            db, _, design, order = example(root, out)
            before = db.read_bytes()
            with self.assertRaisesRegex(ValueError, "Результаты!D2"):
                preview(db, out)
            self.assertEqual(db.read_bytes(), before)
            with closing(load_workbook(out)) as book:
                for n in range(2, 6):
                    book["Результаты"].cell(n, 4).value = n - 2
                book["Результаты"]["E6"] = "Нет пробы"
                book.save(out)
            result = preview(db, out)
            self.assertEqual((result["order"], result["design"], result["rows"], result["missing"]),
                             (order, design, 5, 1))
            self.assertEqual(db.read_bytes(), before)
            receipt = read_receipt(db, receive(db, out))
            self.assertEqual(receipt["digest"], result["sha256"])
            accepted = db.read_bytes()
            self.assertEqual(preview(db, out), result)
            self.assertEqual(db.read_bytes(), accepted)

    def test_receive_and_correct(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "filled.xlsx"
            db, draft_id, design, order = example(root, out)
            draft = assignment.read(db, draft_id)
            criteria = draft["criteria"]
            initial = search.read(db, draft["search_id"])
            self.assertEqual(initial["observations"], [])
            with self.assertRaisesRegex(ValueError, "Результаты!D2"):
                receive(db, out)
            with closing(load_workbook(out)) as book:
                sheet = book["Результаты"]
                for n, value in enumerate((0, -1.5, "ниже предела", None, 4), 2):
                    sheet[f"D{n}"] = value
                sheet["E5"] = "Проба отсутствует"
                book.save(out)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    ids = list(pool.map(lambda _: receive(db, out), range(2)))
                first = read_receipt(db, ids[0])
                self.assertEqual(ids[0], ids[1])
                self.assertEqual(first["design"], design)
                self.assertEqual([r["value"] for r in first["results"]], [0, -1.5, "ниже предела", None, 4])
                self.assertEqual(first["results"][3]["cell"], "Результаты!D5")
                saved = search.search(db, **criteria)
                found = saved["observations"]
                self.assertEqual([r["value"] for r in found], [0, -1.5, "ниже предела", 4])
                self.assertEqual([(r["variant"], r["repeat"]) for r in found],
                                 [("Контроль", 1), ("Контроль", 2), ("Вариант А", 1), ("Вариант А", 3)])
                self.assertEqual([r["locations"][0]["cell"] for r in found], ["D2", "D3", "D4", "D6"])
                self.assertEqual({r["order"] for r in found}, {order})
                self.assertEqual({r["design"] for r in found}, {design})
                self.assertEqual({r["receipt"] for r in found}, {ids[0]})
                self.assertEqual({r["locations"][0]["file"] for r in found}, {saved["sources"][0]["id"]})
                self.assertEqual(saved["sources"][0]["sha256"], first["digest"])
                self.assertEqual(saved["missing"][0]["comment"], "Проба отсутствует")
                self.assertEqual(saved["missing"][0]["locations"][0]["cell"], "D5")
                other = search.search(db, **criteria, level="другой уровень")
                self.assertEqual((other["observations"], other["missing"]), ([], []))
                bad = root / "bad.xlsx"
                for tab, cell, replacement in (("Задание", "B12", "другая среда"),
                                              ("Результаты", "A6", sheet["A2"].value),
                                              ("Результаты", "D6", "=1+2")):
                    target = book[tab][cell]
                    before = target.value
                    target.value = replacement
                    book.save(bad)
                    with self.assertRaisesRegex(ValueError, f"{tab}!{cell}"):
                        receive(db, bad, ids[0])
                    target.value = before
                sheet["D6"] = 5
                book.save(bad)
                with self.assertRaisesRegex(ValueError, "previous"):
                    receive(db, bad)
                second = read_receipt(db, receive(db, bad, ids[0]))
                self.assertEqual(second["ordinal"], 2)
                self.assertEqual(second["previous"], ids[0])
                self.assertEqual(second["results"][-1]["value"], 5)
                self.assertEqual(read_receipt(db, ids[0]), first)
                after = search.search(db, **criteria)
                self.assertEqual([r["value"] for r in after["observations"]], [0, -1.5, "ниже предела", 5])
                self.assertEqual({r["receipt"] for r in after["observations"]}, {second["id"]})
                self.assertEqual(search.read(db, saved["id"]), saved)
                self.assertEqual(search.read(db, initial["id"]), initial)


if __name__ == "__main__":
    unittest.main()
