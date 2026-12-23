"""Выборочная выдача, перенос и источники результатов серии."""
from contextlib import closing
from unittest import TestCase

from openpyxl import load_workbook
from checks import verify_odses_team
from labnoc import odses_conclusion, odses_exchange as ex, odses_matrix as matrix, odses_receipt
from labnoc import odses_team as team, odses_transfer as transfer, workspace_pair as pair


class Matrix(TestCase):
    def setUp(self):
        self.sample = s = verify_odses_team.Team()
        s.setUp()
        self.addCleanup(s.doCleanups)
        with closing(pair.connect(s.path, True)) as db:
            self.plan = team.order(db, s.uid)
        self.series = pair.uuid7()

    def operation(self, term, indicator, selected):
        return dict(self.plan, indicator=indicator, environment="Почва\n" + matrix.TERM + term,
                    matrix=dict(series=self.series, term=term, template="<Опыт> " + matrix.DEFAULT),
                    selection=[list(ex.slots(self.plan))[i] for i in selected])

    def test_roundtrip(self):
        from checks.verify_receipt import verify
        s = self.sample
        hub = pair.discover(s.folder / "hub")
        for term, indicator, slots, values in (("День 1", "Калий", [0, 1], [0, None]),
                                               ("День 7", "Фосфор", [1], [2.5])):
            plan = self.operation(term, indicator, slots)
            if len(slots) == 1:
                plan["matrix"]["template"] = "Новая редакция · " + plan["matrix"]["template"]
                plan["method"] = "Метод 2"
            path = ex.issue_plan(s.path, plan, s.folder)
            with self.assertRaisesRegex(ValueError, "уже выданы"):
                ex.issue_plan(s.path, plan, s.folder)
            s.fill(path, *values)
            with closing(load_workbook(path)) as book:
                book[ex.ENVIRONMENT]["C3"] = term
                book.save(path)
            digest = ex.receive(s.path, path)
            self.assertEqual(verify(odses_receipt.export(s.path, digest), workbook=path), len(slots))
            page = odses_conclusion.report(s.path, digest).page
            self.assertIn("&lt;Опыт&gt;", page)
            card = path.with_suffix(".html")
            card.write_bytes(transfer.export(s.path, digest))
            for _ in range(2):
                transfer.accept(hub, card, pair.filehash(card))
        with closing(pair.connect(hub, True)) as db:
            rows = list(matrix.overview(db, self.series))
        self.assertEqual(len(rows), 3)
        self.assertIn("0 мг/кг", rows[0][7])
        self.assertNotIn("Новая редакция", rows[0][7])
        self.assertIn("Новая редакция", rows[2][7])
        self.assertIn("Нет пробы", rows[1][7])
        self.assertIn("2,5 мг/кг", rows[2][7])
        self.assertIn(digest, rows[2][8])
        self.assertEqual(rows[2][10], "День 7")
        self.assertEqual(rows[2][5], "2-1")

    def test_assignment(self):
        s = self.sample
        plan = self.operation("День 1", "Калий", [1])
        uid = ex.issue_plan(s.path, plan, s.folder).stem
        key = ex.plan_rows(uid, plan)[0][0]
        child = team.assign(s.path, uid, [key], "Ира", s.person, "Аналитик", s.folder)
        data = transfer.unpack(ex.order_card(s.path, child.stem))[0]
        team.check_assignment(uid, plan, data["plan"])
        self.assertEqual(data["plan"]["assignment"]["rows"][0][3], "2-1")

    def test_invalid(self):
        plan = self.operation("День 1", "Калий", [0])
        for rows in ([], plan["selection"] * 2, [["Фон", 1, "2-1", 1]]):
            with self.assertRaises(ValueError):
                matrix.validate(dict(plan, selection=rows))
        plan["matrix"]["template"] += "{значение.real}"
        with self.assertRaises(ValueError):
            matrix.validate(plan)

    def test_reverse_import(self):
        s = self.sample
        hub = pair.discover(s.folder / "hub")
        self.series = s.uid
        plan = self.operation("День 3", "Калий", [0])
        uid = ex.issue_plan(s.path, plan, s.folder).stem
        card = s.folder / "order.html"
        for key in (uid, s.uid):
            card.write_bytes(ex.order_card(s.path, key))
            transfer.accept(hub, card, pair.filehash(card))
        with closing(pair.connect(hub, True)) as db:
            self.assertEqual(len(list(matrix.overview(db, s.uid))), 3)
            self.assertEqual(team.order(db, s.uid), self.plan)
        plan["goal"] = "Другая цель"
        with self.assertRaisesRegex(ValueError, "условия"):
            ex.issue_plan(hub, plan, s.folder)
