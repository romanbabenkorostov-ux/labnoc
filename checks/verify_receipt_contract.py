"""Проверки расхождений, которые не видны по списку идентификаторов наблюдений."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rdflib import Graph, Literal, URIRef

from checks.verify_profile_exchange import check_contract
from checks.verify_receipt import SPEC, check_result_values


class ReceiptContract(unittest.TestCase):
    def test_contract(self):
        with TemporaryDirectory() as tmp:
            profile = Path(tmp)
            schema = json.loads((SPEC / "receipt.schema.json").read_bytes())
            rules = profile / "receipt.schema.json"
            rules.write_text(json.dumps(schema, sort_keys=True), encoding="utf8")
            vocabulary = (SPEC / "receipt.ttl").read_text("utf8")
            owl = profile / "receipt.ttl"
            owl.write_text("# test\n" + vocabulary, encoding="utf8")
            check_contract(profile)
            owl.write_text(vocabulary.replace("r:row a owl:ObjectProperty", "r:row a owl:DatatypeProperty"),
                           encoding="utf8")
            with self.assertRaisesRegex(ValueError, "receipt.ttl"):
                check_contract(profile)
            owl.write_text(vocabulary, encoding="utf8")
            schema["required"].remove("observations")
            rules.write_text(json.dumps(schema), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "receipt.schema.json"):
                check_contract(profile)

    def test_changed_values(self):
        doc = json.loads((SPEC / "receipt.example.jsonld").read_bytes())
        graph = Graph().parse(data=json.dumps(doc), format="json-ld")
        check_result_values(doc, graph)
        rows = {r["result:kind"]: r for r in doc["observations"]}
        for kind, field, replacement in (("numeric", "value", "0"), ("missing", "value", 0),
                                         ("missing", "reason", ""), ("upperBound", "result:limit", 5)):
            with self.subTest(kind=kind, field=field):
                row = rows[kind]
                prefix, _, name = field.rpartition(":")
                prop = URIRef(doc["@context"][prefix or "@vocab"] + name)
                changed = Graph() + graph
                changed.set((URIRef(row["id"]), prop, Literal(replacement)))
                with self.assertRaisesRegex(ValueError, row["locations"][0]["cell"] + " .*" + field):
                    check_result_values(doc, changed)
