"""Контроль факторных контрастов, достаточности и парных ключей."""
from itertools import product
from unittest import TestCase

from labnoc import sfedu_factors as factors
from labnoc import sfedu_regression as regression


def record(name, value, code, year=2025, variant="К", material="почва"):
    return (name, value, "мг/кг", year, variant, material, "n1", "Модель",
            "Сосуд · " + str(code), "Лист", "A1", "Книга", "", "решение")


class Factors(TestCase):
    def test_constructor(self):
        data = {}
        for i in range(18):
            x, z, w = i%5, i%3, i%7
            for name, value in (("Y", 7+2*x-z+4*w), ("X", x), ("Z", z), ("W", w)):
                addr = name+str(i+1)
                row = list(record(name, value, i, variant=str(i//3), material="Колошение · 0-20"))
                row[10] = addr
                data[1, "Лист", addr] = row
        groups = factors.series(data)
        y, x, z, w = groups

        def check(*keys, nested=False, phase=""):
            notes, _, rows = regression.evaluate(groups, y, keys, nonnegative=True, nested=nested, phase=phase)
            return dict(notes), rows

        self.assertEqual(len(check(x)[1]), 18)
        metrics, rows = check(x, z, w)
        self.assertEqual((metrics["Ранг с константой"], metrics["Остаточные степени свободы"]), (4, 14))
        self.assertAlmostEqual(metrics["Коэффициент X3"], 4)
        self.assertAlmostEqual(metrics["MAE модели"], 0)
        self.assertEqual(len(rows), 18)
        self.assertFalse(check(y, x)[1])
        self.assertIn("позже", check(x, phase="Кущение")[0]["Проверка недоступна"])
        self.assertFalse(check(x, x)[1])
        # Изменение Y исключённого варианта не влияет на подбор и прогноз для него.
        original, before = check(x, z, w, nested=True)
        for r in groups[y].values():
            if r[4] == "0":
                r[1] += 100
        after, revised = check(x, z, w, nested=True)
        key = "Без варианта «0» · первых факторов"
        self.assertEqual(original[key], after[key])
        self.assertEqual([r[4:6] for r in before[:3]], [r[4:6] for r in revised[:3]])
        for i, r in enumerate(groups[w].values()):
            r[1] = 2*(i%5)
        self.assertIn("зависимые", check(x, w)[0]["Проверка недоступна"])
        for r in groups[x].values():
            r[12] = "=Y1*2"
        self.assertFalse(check(x)[1])

    def test_variant_validation(self):
        data = {}
        for i in range(9):
            x, z = divmod(i, 3)
            for name, value in (("Y", 1+2*x+z), ("X", x), ("Z", z)):
                data[1, "Лист", name+str(i)] = record(name, value, i, variant=str(x))
        groups = factors.series(data)
        y, x, z = groups

        def check(nonnegative=True):
            notes, _, rows = factors.evaluate(groups, y, (x, z), nonnegative=nonnegative)
            return dict(notes), rows

        metrics, rows = check()
        self.assertEqual(len(rows), 9)
        for row in rows:
            self.assertEqual(row[5], [5, 4, 3][int(row[2])])
            self.assertAlmostEqual(row[3], row[4])
        self.assertAlmostEqual(metrics["RMSE модели"], 0)
        self.assertTrue(metrics["Решение"].startswith("Кандидат"))
        for i in range(9):
            groups[y][1, "Лист", "Y"+str(i)] = record("Y", (0, 1, 3)[i//3], i, variant=str(i//3))
        metrics, rows = check()
        self.assertEqual(metrics["Отрицательных прогнозов"], 3)
        self.assertLess(metrics["MAE модели"], metrics["MAE среднего"])
        self.assertTrue(metrics["Решение"].startswith("Не рекомендована"))
        self.assertTrue(check(False)[0]["Решение"].startswith("Кандидат"))
        for i in range(9):
            groups[y][1, "Лист", "Y"+str(i)] = record("Y", (0, 3, 0)[i//3], i, variant=str(i//3))
        metrics, rows = check(False)
        self.assertIn("Нет изменчивости", metrics["Проверка недоступна"])
        self.assertFalse(rows)
        for i in range(9):
            groups[y][1, "Лист", "Y"+str(i)] = record("Y", (0, 3, 1)[i//3], i, variant=str(i//3))
        metrics, rows = check(False)
        self.assertGreater(metrics["MAE модели"], metrics["MAE среднего"])
        self.assertTrue(metrics["Решение"].startswith("Не рекомендована"))
        for i in range(6):
            groups[z][1, "Лист", "Z"+str(i)] = record("Z", i//3, i, variant=str(i//3))
        metrics, rows = check()
        self.assertEqual(rows, [])
        self.assertIn("Зависимые факторы", metrics["Проверка недоступна"])
        self.assertNotIn("MAE модели", metrics)

    def test_interactions(self):
        records = {}
        for i, j, k in product(range(2), repeat=3):
            y = 2*i + 3*j + 5*k + 7*i*j + 11*i*k + 13*j*k + 17*i*j*k
            key = (1, "Лист", f"A{len(records)+1}")
            records[key] = record("Y", y, i, 2025+j, ("К", "Ф")[i], ("почва", "ризосфера")[k])
        response, = factors.series(records)
        ref = ("К", 2025, "почва")
        report = factors.analyze(records, response, ref)
        self.assertEqual(len(report.groups), 8)
        self.assertEqual(report.groups[0][5], 0)
        self.assertIsNone(report.groups[4][8])
        self.assertEqual(report.groups[4][7], 2)
        self.assertEqual(report.groups[-1][9:13], (24, 28, 30, 17))
        self.assertIn("Повторы", dict(report.checks))
        records.pop((1, "Лист", "A2"))
        report = factors.analyze(records, response, ref)
        self.assertIn("Пустые сочетания", dict(report.checks))
        self.assertIsNone(report.groups[-1][12])
        self.assertEqual(report.groups[-1][10], 28)

    def test_missing_and_repeats(self):
        rows = {(1, "Лист", f"B{i}"): record("Y", v, i) for i, v in enumerate([0, 4, None])}
        key, = factors.series(rows)
        report = factors.analyze(rows, key, ("К", 2025, "почва"), 1)
        self.assertEqual(report.groups[0][3:6], (2, 2, 2))
        self.assertIn("Без числа", dict(report.checks))
        self.assertIn("Редакция", dict(report.checks))
        self.assertIn("Факторы", dict(report.checks))

    def test_quantitative(self):
        data = {}
        for i, (x, z) in enumerate([(0, 0), (1, 0), (0, 2), (1, 3), (2, 2)]):
            for name, value in (("Y", 3+2*x-4*z), ("X", x), ("Z", z)):
                data[1, "Лист", name+str(i)] = record(name, value, i)
        groups = factors.series(data)
        y, x, z = groups
        notes, cases = factors.regression(groups, y, (x, z))
        self.assertEqual(len(cases), 5)
        for label, expected in (("Свободный член", 3), ("Коэффициент X1", 2),
                                ("Коэффициент X2", -4), ("R² внутри выборки", 1)):
            self.assertAlmostEqual(dict(notes)[label], expected)
        data[1, "Лист", "X5"] = record("X", 0, 0)
        data[1, "Лист", "Z1"] = record("Z", 1, 1, year=2026)
        notes, cases = factors.regression(factors.series(data), y, (x, z))
        self.assertEqual(len(cases), 3)
        self.assertIn("Расчёт недоступен", dict(notes))
        groups[z] = groups[x]
        self.assertIn("Зависимые факторы", dict(factors.regression(groups, y, (x, z))[0]))
