"""Контроль классов воспроизводимости и отбора по среде."""
import unittest
from labnoc.odses_profiles import grade, compare


class Profiles(unittest.TestCase):
    def test_priority(self):
        self.assertEqual(grade(set(), set(), set(), set()), ("C", None))
        self.assertEqual(grade({1, 2}, {1}, {2}, {3}), ("C", 50))
        self.assertEqual(grade({1}, {1}, set(), {2}), ("B", 100))
        self.assertEqual(grade({1}, {1}, set(), set()), ("A", 100))

    def test_compare(self):
        ref = dict(cls="A", axes=["доза"], values=["почва"], control=1, issues=[])
        self.assertEqual(compare(ref, ref)[0], "Точное")
        self.assertEqual(compare(ref, dict(ref, values=["почва", "срок"]))[0], "Совместимое")
        for change in (dict(cls="C"), dict(axes=[]), dict(values=[]), dict(control=0)):
            self.assertEqual(compare(ref, dict(ref, **change))[0], "Частичное")
