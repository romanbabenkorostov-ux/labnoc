"""Проверка происхождения строк шаблона CCA 7d64b6e."""
import unittest

from labnoc.cca_trace import trace_origin


class Origin(unittest.TestCase):
    prefix = "шаблон: «Почва — анализы», строка 3; происхождение "

    def test_origins(self):
        for origin in ("observed", "transcribed", "demo", "imputed", "derived", "unknown"):
            permitted = origin in ("observed", "transcribed")
            stored = origin if permitted else "unknown"
            self.assertEqual(trace_origin(self.prefix + origin, stored, stored),
                             dict(template_origin=origin, cca_origin=stored, origin_allows_analysis=permitted))

    def test_no_inference(self):
        for note in (None, "demo", "происхождение observed", self.prefix + "observed extra"):
            result = trace_origin(note, "unknown", "unknown")
            self.assertIsNone(result["template_origin"])
            self.assertFalse(result["origin_allows_analysis"])
        self.assertFalse(trace_origin(None, "observed", "observed")["origin_allows_analysis"])

    def test_conflict(self):
        with self.assertRaisesRegex(ValueError, "shadow.json"):
            trace_origin(self.prefix + "demo", "unknown", "observed")
        with self.assertRaisesRegex(ValueError, "source_ref"):
            trace_origin(self.prefix + "imputed", "observed", "observed")
