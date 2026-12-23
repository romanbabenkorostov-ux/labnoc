"""Подзадания, повторный приём и независимые редакции."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from openpyxl import load_workbook

from labnoc import odses_exchange as ex, odses_team as team, odses_transfer as transfer
from labnoc import odses_profiles, workspace_pair as pair


class Team(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.path = pair.discover(self.folder / "work")
        ref = odses_profiles.custom_profile("Обработка", "Почва", None)
        search, _ = odses_profiles.search(self.path, ref, "Калий")
        fields = dict(project="Опыт", author="А", executor="Б", goal="Сравнить",
                      indicator="Калий", unit="мг/кг", method="Метод 1", axes="Обработка",
                      variants="Фон\nНК", environment="Почва", plots=1, parallels=1)
        self.file = ex.issue(self.path, search, fields, self.folder)
        self.uid = self.file.stem
        self.keys = list(self.state())
        self.person = pair.uuid7()

    def state(self, path=None):
        with closing(pair.connect(path or self.path, True)) as db:
            return team.state(db, self.uid)

    def fill(self, path, *values):
        with closing(load_workbook(path)) as book:
            book[ex.ENVIRONMENT]["C2"] = "Почва"
            for i, value in enumerate(values, 2):
                book[ex.REACTION][f"D{i}"] = value
                book[ex.REACTION][f"E{i}"] = None if value is not None else "Нет пробы"
            book.save(path)

    def test_partial(self):
        a, b = self.keys
        first = team.assign(self.path, self.uid, [a], "Ира", self.person, "Аналитик", self.folder)
        other = team.assign(self.path, self.uid, [b], "Яна", pair.uuid7(), "Лаборант", self.folder)
        with closing(load_workbook(first)) as book:
            self.assertEqual(tuple(book.sheetnames), ex.SHEETS)
            self.assertEqual(book[ex.REACTION]["A2"].value, a)
            self.assertEqual(book[ex.DESIGN].max_row, 2)
        self.fill(first, 0)
        self.fill(other, None)
        ex.receive(self.path, first)
        self.assertFalse(self.state()[b]["versions"])
        ex.receive(self.path, other)
        seen = self.state()
        self.assertEqual([r["versions"][r["selected"]][0]["value"] for r in seen.values()], [0, None])
        self.assertEqual(seen[b]["versions"][seen[b]["selected"]][0]["note"], "Нет пробы")
        with self.assertRaises(ValueError):
            team.assign(self.path, self.uid, [b], "Яна", self.person, "Аналитик", self.folder)

    def test_parallel(self):
        a, b = self.keys
        for value in (5, 6, 5):
            self.fill(self.file, value, 0)
            ex.receive(self.path, self.file)
        state = self.state()
        self.assertIsNone(state[a]["selected"])
        self.assertEqual(len(state[b]["versions"]), 1)
        chosen = state[a]["candidates"][0]
        args = (self.path, self.uid, a, state[a], chosen, "Ира", self.person, "Журнал")
        team.resolve(*args)
        with self.assertRaisesRegex(ValueError, "изменился"):
            team.resolve(*args)
        self.assertEqual(self.state()[a]["selected"], chosen)
        self.fill(self.file, 7, 0)
        ex.receive(self.path, self.file)
        self.assertIsNone(self.state()[a]["selected"])
        self.assertEqual(len(self.state()[a]["history"]), 1)
        hub = pair.discover(self.folder / "hub")
        pair.merge(hub, self.path)
        self.assertEqual(pair.merge(hub, self.path), 0)
        self.assertEqual(self.state(hub), self.state())

    def test_decisions_from_independent_groups(self):
        key = self.keys[0]
        for value in (8, 11):
            self.fill(self.file, value, 0)
            ex.receive(self.path, self.file)
        hub = pair.discover(self.folder / "coord")
        for n in range(2):
            group = pair.discover(self.folder / f"lab{n}")
            pair.merge(group, self.path)
            item = self.state(group)[key]
            team.resolve(group, self.uid, key, item, item["candidates"][n], str(n), pair.uuid7(), "Протокол")
            pair.merge(hub, group)
        item = self.state(hub)[key]
        self.assertIsNone(item["selected"])
        self.assertEqual(len(item["heads"]), 2)
        team.resolve(hub, self.uid, key, item, item["candidates"][0], "Автор", self.person, "Сверка")
        self.assertEqual(self.state(hub)[key]["selected"], item["candidates"][0])

    def test_part_across_labs(self):
        key, other = self.keys
        book = team.assign(self.path, self.uid, [other], "Ира", self.person, "Аналитик", self.folder)
        lab = pair.discover(self.folder / "lab")
        card = self.folder / "team.html"
        card.write_bytes(ex.order_card(self.path, book.stem))
        transfer.accept(lab, card, pair.filehash(card))
        self.fill(book, 18)
        digest = ex.receive(lab, book)
        card.write_bytes(transfer.export(lab, digest))
        self.assertEqual(transfer.accept(self.path, card, pair.filehash(card)), digest)
        self.assertTrue(self.state()[other]["selected"])
        self.assertFalse(self.state()[key]["selected"])
        original = self.folder / "original.html"
        original.write_bytes(ex.order_card(self.path, self.uid))
        for i, sequence in enumerate(((original, card), (card, original))):
            folder = pair.discover(self.folder / f"group{i}")
            for f in sequence:
                transfer.accept(folder, f, pair.filehash(f))
            self.assertEqual(self.state(folder)[other]["selected"], self.state()[other]["selected"])
        self.fill(self.file, 10, 19)
        summary = []
        ex.check(self.path, self.file, summary=summary)
        self.assertIn("Новых строк — 1. Совпадает — 0. На сверку — 1.", summary)

    def test_channels(self):
        card = self.folder / "plan.html"
        card.write_bytes(ex.order_card(self.path, self.uid))
        self.fill(self.file, 303, 336)
        result = self.folder / "return.html"
        digest = ex.receive(self.path, self.file)
        result.write_bytes(transfer.export(self.path, digest))
        with closing(load_workbook(self.file)) as book:
            for sheet in (ex.DESIGN, ex.REACTION):
                rows = list(book[sheet].values)[1:]
                book[sheet].delete_rows(2, 2)
                for row in reversed(rows):
                    book[sheet].append(row)
            book.save(self.file)
        for index in (0, 1):
            path = pair.discover(self.folder / str(index))
            if index:
                transfer.accept(path, card, pair.filehash(card))
                initial = ex.receive(path, self.file)
            else:
                initial = transfer.accept(path, result, pair.filehash(result))
            self.assertEqual(ex.receive(path, self.file), initial)
            self.assertEqual(transfer.accept(path, result, pair.filehash(result)), initial)
            self.assertEqual([r["selected"] for r in self.state(path).values()],
                             [r["selected"] for r in self.state().values()])
            with closing(pair.connect(path, True)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM odses_receipt").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT count(*) FROM odses_delivery").fetchone()[0], 3)
                self.assertEqual(len(ex.receipts(db)[1]), 2)
        old = pair.filehash(result)
        result.write_bytes(result.read_bytes().replace(b"<body>", b"<body>!"))
        with self.assertRaises(ValueError):
            transfer.accept(path, result, old)
        with self.assertRaises(ValueError):
            transfer.accept(path, result, pair.filehash(result))

    def test_rollback(self):
        self.fill(self.file, 1, 2)
        with closing(pair.connect(self.path)) as db:
            db.execute("""CREATE TRIGGER stop_delivery BEFORE INSERT ON odses_delivery
                          BEGIN SELECT RAISE(ABORT,'stop'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            ex.receive(self.path, self.file)
        self.assertFalse(self.state()[self.keys[0]]["versions"])
