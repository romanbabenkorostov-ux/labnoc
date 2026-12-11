"""Приёмка закреплённой схемы; минимальный синтетический канон не содержит полевых данных."""
from copy import deepcopy
import unittest

from labnoc.cca_shadow import check


class Contract14(unittest.TestCase):
    def test_structure_and_version(self):
        doc = dict(format="ssa-digital-shadow", version="1.4.0",
                   project=dict(iri="https://cca.ekcelo.ru/id/test/Project/test", code="test", title="Тест"),
                   organizations=[], site={}, field={}, experiment=dict(iri="urn:test:experiment",
                   hypotheses=[], endpoints=[], factors=[], matrix=[], analysis_plans=[], protocol_status="proposed"),
                   variants=[], plots=[dict(iri="https://cca.ekcelo.ru/id/test/Plot/1", code="1", plot_no=1,
                   variant=None, geometry=dict(type="Polygon", coordinates=[]),
                   harvest_area=dict(iri="urn:test:area", area_m2=None, side_buffer_m=None), levels=[])],
                   sampling_points=[], management_events=[], observations=[], environment=dict(weather_point=None,
                   daily=[], terrain=[], ndvi=[]), soil=dict(pits=[], map_contours=[], survey_fields=[]),
                   economics={}, readiness=dict(verdict="NOT READY", counts={}, checks=[], hash=""), passport={})
        self.assertEqual(check(doc), [])
        bad = deepcopy(doc)
        bad["organizations"] = [dict(iri="urn:test:org", role_key="lab", email="test@example.invalid")]
        bad["version"] = "2.0.0"
        bad.pop("plots")
        errors = check(bad)
        self.assertTrue(any("organizations" in error for error in errors))
        self.assertTrue(any("plots" in error for error in errors))
        self.assertTrue(any("$.version" in error for error in errors))
