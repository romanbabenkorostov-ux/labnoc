"""Сверка ведомости, назначений, автономной выгрузки и повторного импорта."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from openpyxl import load_workbook
from labnoc import bundled_catalog, equipment as eq, odses_exchange as exchange, odses_profiles
from labnoc import pilot_records, portable_html, workspace_pair as pair


class Equipment(unittest.TestCase):
    def test_equipment(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed = pair.discover(root / "seed")
            inventory = Path("local/ОборудованиеЮФУ.xlsx")
            self.assertEqual(eq.seed(seed, inventory), 1454)
            self.assertEqual(eq.seed(seed, inventory), 0)
            path = pair.discover(root / "work")
            for _ in range(2):
                bundled_catalog.install(path, seed)
            headers, units = pilot_records.records(path, eq.REGISTRY)
            self.assertEqual(len(units), 1454)
            xlsx = root / "equipment.xlsx"
            pilot_records.save_book(xlsx, headers, units)
            with closing(load_workbook(xlsx, read_only=True)) as book:
                self.assertEqual(list(book.active.values), [headers, *units])
            self.assertEqual(len({r[4] for r in units}), 1454)
            self.assertEqual(len({r[0] for r in units}), 1454)
            self.assertEqual(len({r[1] for r in units}), 1262)
            self.assertTrue(all(isinstance(r[0], str) and r[2] == "ЮФУ" for r in units))
            self.assertEqual(min(r[3] for r in units), "1978-01-01")
            self.assertEqual(max(r[3] for r in units), "2026-02-18")
            a = units[0][4]
            b = eq.add_unit(path, units[0][0], "Прибор <Б>", "Партнёр")
            uid = pair.uuid7()
            with closing(pair.connect(path)) as db, db:
                db.execute("INSERT INTO odses_package VALUES ('test','2026-12-14',X'00')")
                db.execute("""INSERT INTO odses_experiment(batch,id,kind,code,title)
                              VALUES ('test','e','elementary','1','Проверка')""")
                db.execute("INSERT INTO odses_identity VALUES ('test','e',?)", (uid,))
                self.assertEqual(db.execute("SELECT count(*) FROM equipment_affiliation").fetchone()[0], 0)
            items = [(a, "ЮФУ", "", "", "Акт 1", "Анализ", "М", "1", "А"),
                     (b, "Партнёр", "2025-03-03", "2025-03-04", "Акт 2", "", "", "", "")]
            first = eq.save(path, uid, "test", "2025-03-01", list(reversed(items)))
            with self.assertRaises(ValueError):
                eq.save(path, uid, "test", "2025-03-01", items)
            with self.assertRaises(ValueError):
                eq.save(path, uid, "test", "2025-03-01", [items[0], (b, "В", "", "", "", "", "", "", "")], first)
            later = [(a, "Партнёр", "", "", "Акт 3", "", "", "", "")]
            second = eq.save(path, uid, "test", "2026-01-01", later, first)
            with closing(pair.connect(path, True)) as db:
                self.assertEqual(len(eq.contents(db, first)), 2)
                self.assertEqual(db.execute("SELECT count(*) FROM odses_equipment_use").fetchone()[0], 3)
                original = {r[12]: r for r in eq.contents(db, first)}
                self.assertEqual(original[a][4:7], ("ЮФУ", "2025-03-01", "2025-03-01"))
                self.assertEqual(original[b][4:7], ("Партнёр", "2025-03-03", "2025-03-04"))
                self.assertEqual(eq.contents(db, second)[0][4], "Партнёр")
                self.assertEqual(db.execute("SELECT count(*) FROM equipment_question").fetchone()[0], 0)
                data = eq.html(db, first)
                self.assertIn(b"&lt;", data)
                self.assertIn(a, portable_html.read_package(data)["lab:searchText"])
            eq.save(path, uid, "test", "2025-03-01", later, second)
            self.assertEqual(len(pilot_records.records(path, "ODSES · Вопросы авторам")[1]), 1)
            hub = pair.discover(root / "hub")
            self.assertGreater(pair.merge(hub, path), 0)
            self.assertEqual(pair.merge(hub, path), 0)
            history = pilot_records.records(path, eq.HISTORY)
            self.assertEqual(pilot_records.records(hub, eq.HISTORY), history)
            with closing(pair.connect(path, True)) as db:
                self.assertEqual([r for r in history[1] if r[16] == first], eq.contents(db, first))
            self.assertEqual([r[12] for r in history[1] if r[16] == first], sorted([a, b]))
            ref = odses_profiles.custom_profile("Доза", "Почва", None)
            search, _ = odses_profiles.search(path, ref, "Фосфор")
            with closing(pair.connect(path)) as db:
                fields = exchange.draft(path, odses_profiles.history(db)[1][0])
            fields.update(project="Тест", author="А", executor="Б", goal="Проверка", method="Метод",
                          unit="мг/кг", plots=1, parallels=1, equipment_set=first)
            out = exchange.issue(path, search, fields, root)
            orders = pilot_records.records(path, exchange.ORDERS)[1]
            self.assertEqual(orders[0][-2:], (2, out.stem))
            card = portable_html.read_package(exchange.order_card(path, out.stem))
            from labnoc import odses_transfer
            packet, _, _, _, _ = odses_transfer.unpack(exchange.order_card(path, out.stem))
            self.assertEqual(len(packet["plan"]["equipment"]), 2)
            self.assertEqual(card["sources"][0]["sha256"], pair.digest(out.read_bytes()))
            for term in (a, b, "ЮФУ", "Партнёр", "2025-03-03", "2025-03-04"):
                self.assertIn(term, card["lab:searchText"])
            with closing(load_workbook(out)) as book:
                self.assertEqual(tuple(book.sheetnames), exchange.SHEETS)
                sheet = book[exchange.PASSPORT]
                self.assertEqual({sheet.cell(i, 14).value for i in (sheet.max_row - 1, sheet.max_row)}, {a, b})
                book[exchange.ENVIRONMENT]["C2"] = "Почва"
                book[exchange.REACTION]["D2"] = 0
                book.save(out)
                digest = exchange.receive(path, out)
                from labnoc.odses_receipt import export
                from checks.verify_receipt import verify
                document = export(path, digest)
                self.assertEqual(verify(document, path, workbook=out), 1)
                with patch.dict(document["result:plannedEquipment"][0], {"result:to": "2027-01-01"}):
                    with self.assertRaisesRegex(ValueError, "даты"):
                        verify(document, workbook=out)
                devices = document["result:plannedEquipment"]
                devices.append(devices[0])
                with self.assertRaisesRegex(ValueError, "Повтор прибора"):
                    verify(document)
                devices.pop()
                self.assertEqual({d["result:instrument"]["id"] for d in devices}, {"urn:uuid:" + a, "urn:uuid:" + b})
                self.assertEqual({d["result:from"] for d in devices}, {"2025-03-01", "2025-03-03"})
                self.assertEqual(len({d["result:organization"]["id"] for d in devices}), 2)
                sheet.cell(sheet.max_row, 6).value = "Другая организация"
                book.save(out)
                with self.assertRaises(ValueError):
                    exchange.receive(path, out)
