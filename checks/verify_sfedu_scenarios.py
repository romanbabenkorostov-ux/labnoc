"""Контрольный фон, цели и ограничения сценариев ЮФУ."""
from unittest import TestCase

from labnoc import sfedu_scenarios as sc
from labnoc.soil_options import compare_site


class Scenarios(TestCase):
    def setUp(self):
        self.trial = sc.Trial("Мод с почвой НчГРЭС", 2026, "Ф1", "почва", "Пирен", "нг/г")
        self.goal = self.trial.goals()[0][0]
        self.records = {}
        for variant in ("К", "Ф1", "Ф1+НС"):
            for j, (_, sheet, name, material, sign) in enumerate(self.trial.goals()):
                for i in range(3):
                    addr = f"A{len(self.records)+1}"
                    value = 0 if variant == "К" else 10+i+(5*sign if variant == "Ф1+НС" else 0)
                    self.records[1, sheet, addr] = [
                        name, value, "г" if j == 1 else "нг/г", 2026, variant, material, f"n{i+1}",
                        "Модель", f"Сосуд · ЮФУ-28 / {variant} / {i}", sheet, addr, "Книга", "", "связь"]

    def test_recovery(self):
        for key, r in list(self.records.items()):
            if r[0] == sc.MASS:
                clone = r.copy()
                clone[0], clone[5], clone[10] = "Базальное дыхание", "почва", "B" + r[10][1:]
                self.records[1, r[9], clone[10]] = clone
        selected, pages = compare_site(self.records, self.trial, self.goal, 11, True)
        bio, mass = pages[-1][2]
        self.assertEqual(len(bio), len(pages[-1][1]))
        self.assertEqual(bio[8:11], (5, 3, 7))
        self.assertEqual(mass[8:11], (5, 3, 7))
        self.assertTrue(any(r[4] == "К" for r in selected.values()))
        for level, confirmed in ((11, False), (20, True)):
            _, pages = compare_site(self.records, self.trial, self.goal, level, confirmed)
            self.assertTrue(all(r[8] is None for r in pages[-1][2]))
        for r in self.records.values():
            if r[0] == "Базальное дыхание" and r[4] == "Ф1":
                r[8] += " иной сосуд"
        _, pages = compare_site(self.records, self.trial, self.goal, 11, True)
        self.assertIsNone(pages[-1][2][0][8])
        self.assertIn("повторностей", pages[-1][2][0][12])

    def test_control_and_limits(self):
        self.assertIn(self.trial, sc.trials(self.records))
        selected, pages = sc.compare(self.records, self.trial, self.goal, 10)
        self.assertEqual(len(selected), 18)
        self.assertEqual(pages[1][2][0][2], "Кандидат для проверки")
        self.assertEqual(pages[2][2][0][5:8], (11, 6, -5))
        self.assertEqual(pages[3][2][0][6], "В диапазоне")
        self.assertEqual(sc.compare(self.records, self.trial, self.goal, 13)[1][1][2][0][2],
                         "Перенос заблокирован")
        for level in (-1, float("nan")):
            with self.assertRaises(ValueError):
                sc.compare(self.records, self.trial, self.goal, level)
        with self.assertRaises(ValueError):
            sc.compare({k:r for k,r in self.records.items() if r[4] != "Ф1"}, self.trial, self.goal)

    def test_conflicting_objectives_and_aggregates(self):
        biomass = [r for r in self.records.values() if r[4] == "Ф1+НС" and r[0] == sc.MASS]
        for r in biomass:
            r[1] = 4
        self.assertEqual(sc.compare(self.records, self.trial, self.goal)[1][1][2][0][2], "Компромисс")
        biomass[0][8] = biomass[1][8]
        self.assertEqual(sc.compare(self.records, self.trial, self.goal)[1][1][2][0][2], "Недостаточно данных")
        biomass[0][7] = "среднее трёх (n1)"
        for r in biomass[1:]:
            del self.records[1, r[9], r[10]]
        _, pages = sc.compare(self.records, self.trial, self.goal)
        self.assertEqual(pages[1][2][0][2], "Недостаточно данных")
        self.assertEqual(pages[2][2][1][11:14], (None, None, "Только среднее n1"))
        _, pages = compare_site(self.records, self.trial, self.goal, 11, True)
        bio, mass = pages[-1][2]
        self.assertIn("Нет измерений", bio)
        self.assertIsNone(mass[8])
        self.assertIn("Только среднее n1", mass[12])
