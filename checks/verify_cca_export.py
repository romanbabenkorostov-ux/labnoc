"""Проверка каталога от штатного экспортёра CCA на его демонстрационном опыте."""
import argparse
import csv
from collections import Counter
import json
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from rdflib import Graph

from labnoc.cca_shadow import check_directory


def run(cca, output):
    sys.path.insert(0, str(cca.resolve()))
    from core import biochar_seed, db
    from core.soil_lab import db as soil, demo_seed
    from core.twin import bundle
    from core.weather import db as weather

    code = "PRJ-BIOCHAR-2026"
    with closing(db.connect(":memory:")) as main, closing(soil.connect(":memory:")) as lab, closing(weather.connect(":memory:")) as meteo:
        db.migrate(main)
        biochar_seed.seed(main)
        soil.migrate(lab)
        demo_seed.seed_if_empty(lab)
        weather.migrate(meteo)
        with TemporaryDirectory() as repeat:
            manifests = []
            for folder in (output, Path(repeat)):
                manifest = bundle.export(main, code, folder, lab_conn=lab, weather_conn=meteo)
                directory = Path(manifest["dir"])
                errors = bundle.verify(directory) + check_directory(directory)
                if errors:
                    raise ValueError(errors)
                manifests.append(manifest)
            if manifests[0]["files"] != manifests[1]["files"] or manifests[0]["content_sha256"] != manifests[1]["content_sha256"]:
                raise ValueError("Различается содержимое двух выпусков")
    directory = Path(manifests[0]["dir"])
    doc = json.loads((directory / "shadow.json").read_bytes())
    origins = Counter(row["data_origin"] for row in doc["observations"])
    if len(doc["plots"]) != 18 or origins != {"observed": 1219, "planned": 13}:
        raise ValueError(f"Состав эталонного опыта отличается: {origins}")
    tables = json.loads((directory / "feature_contract.json").read_bytes())["tables"]
    for table in ("features_plot_season", "features_plot_date"):
        with (directory / (table + ".csv")).open(encoding="utf-8-sig", newline="") as stream:
            if next(csv.reader(stream)) != [column["name"] for column in tables[table]]:
                raise ValueError(f"Заголовок {table} отличается от контракта признаков")
    triples = {name: len(Graph().parse(directory / name, format="turtle"))
               for name in ("ontology.ttl", "shadow.ttl")}
    if not all(triples.values()):
        raise ValueError("Пустой RDF-граф")
    return dict(project=code, version=doc["version"], plots=len(doc["plots"]),
                observations=len(doc["observations"]), origins=dict(origins), triples=triples,
                files=len(manifests[0]["files"]),
                content_sha256=manifests[0]["content_sha256"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cca", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.cca, args.output), ensure_ascii=False, indent=2))
