"""Подбор шкалы и отказ при неоднозначности."""
from unittest import TestCase

from labnoc.soil_thresholds import assess, form, normal, NANO, SOILS, OXIDES, COPPER


def scale(sheet=NANO, name="NiO", first=102):
    edges = [None, first, 150, 482, None]
    return [("3.3", "Чернозём обыкновенный", name, "ИПБС", "Снижение ИПБС", band,
             edges[i], edges[i+1], "мг/кг", None, None, 83, sheet+"!"+col+"9", "книга", 0, None, i, "v1")
            for i, (band, col) in enumerate(zip(("<5 %", "5–10 %", "10–25 %", ">25 %"), "CDEF"))]


class SoilThresholds(TestCase):
    def test_conditions(self):
        self.assertEqual(normal("Чернозём  обыкновенный"), normal("чернозем обыкновенный"))
        self.assertEqual(form(SOILS, "Cu"), form(NANO, "Cu"))
        self.assertNotEqual(form(SOILS, "Cu"), form(COPPER, "Cu сферические 70 нм"))
        self.assertIsNone(form(COPPER, "Cu"))
        self.assertEqual(form(OXIDES, "NiO наночастицы"), form(NANO, "NiO"))
        self.assertNotEqual(form(OXIDES, "NiO микрочастицы"), form(NANO, "NiO"))

    def test_limits(self):
        for value in ("", "NaN", "inf", "-1", "0", "102", "150", "482"):
            with self.assertRaises(ValueError):
                assess(scale(), value)
        with self.assertRaises(ValueError):
            assess(scale()[:-1], "50")
        self.assertEqual(assess(scale(), "150,1"), ("10–25 %", 150))
        self.assertEqual(assess(scale(), "483"), (">25 %", 150))

    def test_conflict(self):
        both = scale() + scale(OXIDES, "NiO наночастицы", 10)
        for dose in ("1", "10", "50", "102"):
            with self.assertRaises(ValueError):
                assess(both, dose)
        self.assertEqual(assess(both, "110"), ("5–10 %", 150))
        with self.assertRaisesRegex(ValueError, "расходятся"):
            assess(scale() + scale(OXIDES, "NiO наночастицы", 100), "101")
