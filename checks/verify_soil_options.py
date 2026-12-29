"""Допуск только опытов разделов 3.1 и 3.2 по измерению выбранной пробы."""
from unittest import TestCase

from labnoc import soil_options as options
from labnoc.sfedu_scenarios import Trial


class SiteOptions(TestCase):
    def setUp(self):
        self.m = options.Measurement("id", "А", "Участок", "Чернозём", "Пашня", "Т", 0, 20,
                                     "2026-01-01", "Отбор", "ДДТ", "почва", "мкг/кг", "М", 270, "Протокол")
        self.trial = Trial("Мод с почвой Батайского полигон", 2026, "Ф2", "почва", "ДДТ", "мкг/кг")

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
