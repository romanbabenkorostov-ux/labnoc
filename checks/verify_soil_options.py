"""Допуск только опытов разделов 3.1 и 3.2 по измерению выбранной пробы."""
from unittest import TestCase

from labnoc import soil_options as options
from labnoc.sfedu_scenarios import Trial


class SiteOptions(TestCase):
    def setUp(self):
        self.m = options.Measurement("id", "А", "Участок", "Чернозём", "Пашня", "Т", 0, 20,
                                     "2026-01-01", "Отбор", "ДДТ", "почва", "мкг/кг", "М", 270, "Протокол")
        self.trial = Trial("Мод с почвой Батайского полигон", 2026, "Ф2", "почва", "ДДТ", "мкг/кг")

    def test_ranking(self):
        variants = {"А": (-3, 1, -2), "Б": (-2, 1, -2), "В": (-1, 2, -2),
                    "Г": (-3, 1, -2), "Д": (-9, 9, -9)}
        summary = [(v, "", "Кандидат для проверки" if v != "Д" else "Недостаточно данных", "")
                   for v in variants]
        details = [(v, g[0], "", "", "г", 0, 0, value, *([None]*5), "3 и 3")
                   for v, xs in variants.items() for g, value in zip(self.trial.goals(), xs)]
        rows = options.ranking(self.trial, summary, details)[2]
        self.assertEqual([r[0] for r in rows], list("АБВГ"))
        self.assertEqual(rows[1][-1], "Уступает А, Г")
        self.assertTrue(all(rows[i][-1].startswith("Нет") for i in (0, 2, 3)))

    def test_scope(self):
        for sheet, (base, _) in options.REPORT.items():
            self.assertTrue(options.report_trial(self.trial._replace(sheet=sheet, base=base)))
        for trial in (self.trial._replace(sheet="Почва", base="К"),
                      self.trial._replace(base="Ф1"), self.trial._replace(sheet="Неизвестный опыт")):
            with self.assertRaisesRegex(ValueError, "итогового отчёта"):
                options.evaluate({}, self.m, trial, "Снижение нагрузки")

    def test_matching(self):
        self.assertFalse(options.mismatch(self.m, self.trial))
        for key, value in (("unit", "мг/кг"), ("material", "ризосфера"), ("indicator", "ДДЭ")):
            self.assertTrue(options.mismatch(self.m._replace(**{key: value}), self.trial))
