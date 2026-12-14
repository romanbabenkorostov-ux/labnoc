"""Границы локальной шкалы сохраняют неопределённость исходного документа."""
import unittest

from labnoc.odses_scale import bounds


class Scale(unittest.TestCase):
    def test_inclusion(self):
        row = dict(id="demo", lower=0, upper=10, lower_inclusive=1, upper_inclusive=0)
        self.assertEqual(bounds(row), dict(lower=0, upper=10, lowerInclusive=True, upperInclusive=False))
        self.assertIsNone(bounds(dict(row, lower_inclusive=None))["lowerInclusive"])
        for bad in (dict(row, lower=None), dict(row, upper_inclusive=2)):
            with self.assertRaisesRegex(ValueError, "demo"):
                bounds(bad)
