"""Синтетические проверки журнала без внесения измерений в архив ЮФУ."""
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from labnoc import soil_monitoring as monitor, soil_sites as sites, workspace_pair as pair
from labnoc.soil_recovery import PRODUCTION, TITLE
from labnoc.soil_conclusion import render, decision


class Monitoring(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = pair.discover(self.root / "source")
        self.site = sites.create_site(self.path, "Тест", "Чернозём", "Проверка")
        for point in ("О", "К"):
            sites.add_point(self.path, self.site, point, "Точка " + point)
            sites.add_sample(self.path, self.site, point, point+"0", "2024-01-01", "М", "А", 0, 20)
        forecast = ["Ф1+НК", PRODUCTION, "Сухая масса", "Побеги", "г", 1, 0.6, 0.9, 0.3]
        pages = [("Варианты", [], [["Ф1+НК", "Нанокомпозит", "Кандидат для проверки", ""]]),
                 (TITLE, [], [forecast])]
        with closing(pair.connect(self.path)) as db, db:
            db.execute("INSERT INTO sfedu_archive VALUES ('d','test',X'00')")
            for uid, year in (("a", "2024"), ("b", "2025")):
                db.execute("INSERT INTO sfedu_analysis VALUES (?,'d','test','QA',?,'test',NULL)",
                           (uid, year+"-01-05T05:00:00+00:00"))
                db.execute("INSERT INTO sfedu_groups VALUES (?,'test',?)", (uid, pair.dumps(pages)))
                db.execute("INSERT INTO soil_scenario VALUES (?,?,?)", (uid, self.site, "О0"))

    def apply(self, uid="a", control="К0"):
        monitor.register(self.path, uid, "Ф1+НК", control, date(2024, 2, 1), date(2024, 6, 1),
                         "1 г/кг", "тест", "А")

    def test_paired_forecast(self):
        from labnoc import soil_forecast as model
        self.apply()
        fields = (sites.GROUPS[0], "ДДТ", "почва", "мкг/кг", "М")
        for n in range(1, 5):
            day = date(2024, 3, n)
            for point, value in (("О", 20-n), ("К", 20)):
                code = point + str(n)
                sites.add_sample(self.path, self.site, point, code, day.isoformat(), "М", "А",
                                 0, 20, repeat=point + str(n-1))
                sites.record(self.path, self.site, code, *fields, str(value), "Протокол")
                model.confirm(self.path, self.site, code, fields, date(2024, 3, 5)
                              if n == 4 and point == "К" else day)
        history = model.series(self.path, self.site, "О4", fields)
        text = model.paired(self.path, self.site, history, fields, date(2024, 3, 4), date(2024, 3, 5))
        self.assertIn("общих дат 3", text)
        self.assertIn("разность -5 мкг/кг", text)
        with self.assertRaises(ValueError):
            model.paired(self.path, self.site, history, fields, date(2024, 3, 4), date(2024, 3, 6))

    def test_comparison(self):
        self.apply()
        self.apply("b")
        for point in ("К", "О"):
            sites.add_sample(self.path, self.site, point, point+"1", "2024-06-01", "М", "А", 0, 20,
                             repeat=point+"0")
        for code, value in zip(("О0", "К0", "О1", "К1"), ("0,4", "0,3", "0,9", "0,5")):
            sites.record(self.path, self.site, code, sites.GROUPS[2], "Сухая масса", "Побеги", "г", "М", value, "QA")
        target = pair.discover(self.root / "target")
        pair.merge(target, self.path)
        codes, rows = monitor.check(target, "a")
        self.assertEqual(codes, ("О0", "К0", "О1", "К1"))
        self.assertEqual(rows[0][9:13], (Decimal("0.4"), Decimal("0.3"), 0.3, Decimal("0.1")))
        self.assertIsNone(monitor.check(target, "b")[1][0][12])
        report = render(target, "a")
        self.assertIn("Полнота контроля по группам", report)
        self.assertIn("<td>Продуктивность</td><td>1</td><td>1</td><td>0</td>", report)
        for expected in ("Дополнить обследование", "0,1", "О1", "К1", "Нанокомпозит", 'id="samples"'):
            self.assertIn(expected, report)
        self.assertIn("задним числом", render(target, "b"))

    def test_incomplete(self):
        self.assertIn("Подготовить контрольный опыт", render(self.path, "a"))
        self.apply()
        self.assertIn("Проверить связь проб", render(self.path, "a"))
        monitor.register(self.path, "b", "Ф1+НК", "К0", date(2024, 2, 1),
                         date.today() + timedelta(days=1), "1 г", "<script>test</script>", "QA")
        report = render(self.path, "b")
        self.assertIn("Дождаться срока контроля", report)
        self.assertIn("&lt;script&gt;", report)
        self.assertNotIn("<script>", report)

    def test_decision(self):
        rows = [(g, "Показатель", "Материал", "г", "М", 1, 1, 1, 1, 0, 0, None, None)
                for g in sites.GROUPS]
        rows[2] = (*rows[2][:11], 0.1, -0.1)
        measured = {rows[0][1:4]}
        self.assertIn("Продолжить контроль", decision(rows, measured, False)[0])
        self.assertIn("Продолжить контроль", decision(rows, {("Показатель", "материал", "г")}, False)[0])
        self.assertIn("Дополнить", decision(rows, {("Показатель", "материал", "мг")}, False)[0])
        self.assertIn("Дополнить", decision(rows, set(), False)[0])
        rows[0] = (*rows[0][:10], 0.5, None, None)
        self.assertIn("корректировки", decision(rows, measured, False)[0])

    def test_blocking(self):
        with self.assertRaises(ValueError):
            self.apply(control="О0")
        self.apply()
        with self.assertRaises(ValueError):
            self.apply()
        with self.assertRaisesRegex(ValueError, "Нет связанной"):
            monitor.check(self.path, "a")
        for code in ("П1", "П2"):
            sites.add_sample(self.path, self.site, "О", code, "2024-06-01", "М", "А", 0, 20, repeat="О0")
        with self.assertRaisesRegex(ValueError, "Несколько"):
            monitor.check(self.path, "a")
