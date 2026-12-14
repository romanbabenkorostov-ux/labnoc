import json
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

import jsonschema
from openpyxl import load_workbook
from rdflib import Graph, Namespace, RDF, URIRef

from checks.verify_receipt import verify as verify_receipt
from labnoc.odses_receipt import export as receipt_document
from labnoc import odses_exchange as exchange, odses_profiles as profiles, odses_review as reviews, workspace_pair as pair
from labnoc.pilot_records import records, save_book


class Exchange(unittest.TestCase):
    def test_roundtrip(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = pair.discover(root)
            ref = profiles.custom_profile("Доза", "Почва", None)
            uid, rows = profiles.search(path, ref, "Фосфор")
            self.assertEqual(rows, [])
            with closing(pair.connect(path)) as db:
                row = profiles.history(db)[1][0]
            fields = exchange.draft(path, row)
            fields.update(project="Тест", author="А", executor="Б", goal="Поисковый",
                          method="Метод 1", unit="мг/кг", plots=3, parallels=3)
            output = exchange.issue(path, uid, fields, root)
            before = path.read_bytes()
            counts, issues, initial_digest = exchange.check(path, output)
            self.assertEqual(initial_digest, pair.filehash(output))
            self.assertFalse(counts)
            self.assertEqual(len(issues), 10)
            self.assertIn("Среда-окружение!C2", issues[0])
            self.assertIn("Реакция-эффекты!D10", issues[-1])
            broken = root / "Без паспорта.xlsx"
            with closing(load_workbook(output)) as book:
                del book[exchange.PASSPORT]
                book.save(broken)
            for action in (exchange.check, exchange.receive):
                with self.assertRaisesRegex(ValueError, "Нет листа «Паспорт и роли»"):
                    action(path, broken)
            self.assertEqual(path.read_bytes(), before)
            with self.assertRaises(ValueError):
                exchange.receive(path, output)
            with closing(load_workbook(output)) as book:
                self.assertEqual(tuple(book.sheetnames), exchange.SHEETS)
                book[exchange.ENVIRONMENT]["C2"] = "Чернозём"
                sheet = book[exchange.REACTION]
                data = list(sheet.values)[1:]
                sheet.delete_rows(2, len(data))
                for i, original in enumerate(reversed(data)):
                    values = list(original)
                    values[3] = i
                    sheet.append(values)
                for n, value in enumerate(("<0,50", "<LOD", "<LOQ", "следы", None), 3):
                    sheet.cell(n, 4).value = value
                sheet["E7"] = "Нет пробы"
                book.save(output)
                counts, issues, checked_digest = exchange.check(path, output)
                with self.assertRaisesRegex(ValueError, "изменилась"):
                    exchange.receive(path, output, expected_digest=initial_digest)
                self.assertEqual(checked_digest, pair.filehash(output))
                self.assertEqual(issues, [])
                self.assertEqual(counts, {"Число": 4, "Верхняя граница": 1, "Ниже LOD": 1,
                                          "Ниже LOQ": 1, "Текст": 1, "Пропуск": 1})
                self.assertEqual(path.read_bytes(), before)
                digest = exchange.receive(path, output)
                self.assertEqual(exchange.receive(path, output), digest)
                with closing(pair.connect(path)) as db:
                    headers, rows = exchange.receipts(db)
                    self.assertEqual(len(rows), 9)
                    self.assertEqual(rows[0][2:5], (3, "1-3", 3))
                    self.assertEqual(rows[0][6], 0)
                    self.assertEqual(rows[1][10:14], ("Реакция-эффекты!D3", "Верхняя граница", "<", 0.5))
                    self.assertEqual(rows[2][11:14], ("Ниже LOD", "<", None))
                    self.assertEqual(rows[5][11:14], ("Пропуск", None, None))
                    self.assertEqual(rows[0][-4:], ("Метод 1", output.name, data[-1][0], digest))
                export = root / "export.xlsx"
                save_book(export, headers, rows)
                with closing(load_workbook(export)) as saved:
                    self.assertEqual(list(saved.active.values), [headers, *rows])
                    self.assertEqual(saved.active["M2"].data_type, "s")
                key = data[-1][0]
                with patch.object(reviews, "require_expert", side_effect=PermissionError):
                    with self.assertRaises(PermissionError):
                        reviews.decide(path, digest, key, 0, "valid", "expert_confirmed", "Тест")
                with patch.object(reviews, "require_expert"):
                    for bad_key, status, reason in (("x", "valid", "Тест"), (key, "bad", "Тест"),
                                                    (key, "valid", " "), (rows[5][-2], "valid", "Тест")):
                        with self.assertRaises(ValueError):
                            reviews.decide(path, digest, bad_key, 0, status, "expert_confirmed", reason)
                    reviews.decide(path, digest, key, 0, "suspect", "rejected", "Проверить ноль")
                    with self.assertRaisesRegex(ValueError, "уже изменено"):
                        reviews.decide(path, digest, key, 0, "valid", "expert_confirmed", "Опоздание")
                    reviews.decide(path, digest, key, 1, "valid", "expert_confirmed", "Проверен протокол")
                with closing(pair.connect(path, True)) as db:
                    history = reviews.history(db)[1]
                    self.assertEqual([r[5] for r in history], [2, 1])
                    self.assertEqual(history[1][:4], ("suspect", "rejected", "expert:LabnocExperts", "Проверить ноль"))
                    reviewed = exchange.receipts(db)[1]
                    self.assertEqual(reviewed[0][14:20], history[0][:6])
                    self.assertEqual(reviewed[5][14:16], ("not_measured", "not_checked"))
                with closing(pair.connect(path)) as db:
                    for command in ("DELETE FROM odses_result_review",
                                    "UPDATE odses_result_review SET reason='замена'"):
                        with self.assertRaises(sqlite3.IntegrityError):
                            db.execute(command)
                history_headers, decisions = records(path, reviews.HISTORY)
                self.assertEqual(decisions, history)
                journal = root / "history.xlsx"
                save_book(journal, history_headers, decisions)
                with closing(load_workbook(journal)) as saved:
                    self.assertEqual(list(saved.active.values), [history_headers, *history])
                hub = pair.discover(root / "hub")
                with patch.object(reviews, "require_expert", side_effect=PermissionError):
                    with self.assertRaises(PermissionError):
                        pair.merge(hub, path)
                with closing(pair.connect(hub, True)) as db:
                    self.assertFalse(reviews.history(db)[1])
                with patch.object(reviews, "require_expert"):
                    self.assertGreater(pair.merge(hub, path), 0)
                    self.assertEqual(pair.merge(hub, path), 0)
                with closing(pair.connect(hub, True)) as db:
                    self.assertEqual(reviews.history(db)[1], history)
                original = receipt_document(path, digest)
                self.assertEqual(verify_receipt(original, workbook=output), 9)
                with patch.dict(original["result:conditions"][0], {"result:actual": "Другая почва"}):
                    with self.assertRaisesRegex(ValueError, "Условие 1"):
                        verify_receipt(original, workbook=output)
                with patch.dict(original["observations"][0], {"result:parallel": 7}):
                    with self.assertRaisesRegex(ValueError, "D2"):
                        verify_receipt(original, workbook=output)
                with patch.dict(original["observations"][0], {"value": 42}):
                    with self.assertRaisesRegex(ValueError, "D2"):
                        verify_receipt(original, workbook=output)
                with patch.dict(original["observations"][5], {"reason": " "}):
                    with self.assertRaisesRegex(ValueError, "причина пропуска"):
                        verify_receipt(original)
                with patch.dict(original["observations"][1], {"@context": "invalid"}):
                    with self.assertRaises(jsonschema.ValidationError):
                        verify_receipt(original)
                with patch.dict(original, {"observations": original["observations"][:-1]}):
                    with self.assertRaisesRegex(ValueError, "пропущены"):
                        verify_receipt(original, workbook=output)
                sheet["D2"] = 42
                book.save(output)
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    verify_receipt(original, workbook=output)
                with self.assertRaisesRegex(ValueError, "изменилась"):
                    exchange.receive(path, output, expected_digest=digest)
                second = exchange.receive(path, output)
                self.assertNotEqual(second, digest)
                sheet["A2"] = sheet["A3"].value
                book.save(output)
                with self.assertRaises(ValueError):
                    exchange.receive(path, output)
                with closing(pair.connect(path, True)) as db:
                    versions = exchange.receipts(db)[1]
                    self.assertEqual(len(versions), 18)
                    self.assertEqual(reviews.history(db, target=(digest, key))[1], history)
                    self.assertFalse(reviews.history(db, target=(second, key))[1])
                    self.assertFalse(reviews.history(db, target=(digest, data[0][0]))[1])
                    self.assertEqual({r[-1]: r[15] for r in versions if r[-2] == key},
                                     {digest: "expert_confirmed", second: "not_checked"})
                    self.assertEqual({r[-1]: r[6] for r in versions if r[-2] == data[-1][0]},
                                     {digest: 0, second: 42})
                self.check_documents(path, digest, second)

    def check_documents(self, path, digest, second):
        doc = receipt_document(path, digest)
        contract = Path(__file__).resolve().parents[1] / "spec"
        schema = json.loads((contract / "receipt.schema.json").read_bytes())
        self.assertEqual(verify_receipt(doc, path), 9)
        self.assertEqual(verify_receipt(json.loads((contract / "receipt.example.jsonld").read_bytes())), 6)
        for field, value in (("id", "urn:sha256:wrong"), ("result:outcome", "rejected"),
                             ("result:status", "invalid")):
            with self.subTest(field=field), patch.dict(doc["observations"][0], {field: value}):
                with self.assertRaises(ValueError):
                    verify_receipt(doc)
        with patch.dict(doc["observations"][1], {"result:limit": 1.0}):
            with self.assertRaisesRegex(ValueError, "предел"):
                verify_receipt(doc)
        with patch.dict(doc["observations"][0], {"value": 42}):
            with self.assertRaisesRegex(ValueError, "текущей выгрузки"):
                verify_receipt(doc, path)
        with patch.dict(doc["observations"][0]["locations"][0], {"cell": "D3"}):
            with self.assertRaisesRegex(ValueError, "повтор"):
                verify_receipt(doc)
        with patch.object(pair, "digest", return_value="0" * 64):
            with self.assertRaisesRegex(ValueError, "Контрольная сумма"):
                receipt_document(path, digest)
        graph = Graph().parse(data=json.dumps(doc), format="json-ld")
        result = Namespace("urn:labnoc:result:v1:")
        ontology = Graph().parse(contract / "receipt.ttl", format="turtle")
        for predicate in set(graph.predicates()):
            if str(predicate).startswith(str(result)):
                self.assertIn((predicate, RDF.type, None), ontology)
        entries = doc["observations"]
        self.assertEqual(len(entries), 9)
        self.assertEqual(entries[0]["value"], 0)
        self.assertEqual(entries[0]["result:status"], "valid")
        self.assertEqual([x["result:status"] for x in entries[0]["result:reviews"]], ["suspect", "valid"])
        self.assertEqual(entries[1]["locations"][0]["cell"], "D3")
        self.assertEqual(entries[1]["result:limit"], 0.5)
        self.assertEqual(entries[1]["value"], "<0,50")
        self.assertEqual({str(x) for x in graph.objects(None, result.kind)}, set(exchange.KINDS))
        self.assertEqual(str(graph.value(URIRef(entries[5]["id"]), result.status)), "not_measured")
        changed = receipt_document(path, second)["observations"][0]
        self.assertEqual(changed["value"], 42)
        self.assertNotEqual(entries[0]["id"], changed["id"])
        self.assertEqual(changed["result:reviews"], [])
        self.assertEqual(changed["result:outcome"], "not_checked")
        with self.assertRaises(ValueError):
            receipt_document(path, "0" * 64)
        entries[2]["result:limit"] = 0
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(doc, schema)
