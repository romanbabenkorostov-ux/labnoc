"""Проверка допуска результатов ODSES 4.1 в изолированном приёмнике CCA."""
from contextlib import chdir, closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openpyxl import load_workbook

from labnoc import odses_exchange as exchange, odses_profiles, odses_review, workspace_pair as pair
from labnoc.cca_observation import write_observation


def verify(cca):
    sys.path.insert(0, str(cca.resolve()))
    from core.soil_lab import db, template

    with TemporaryDirectory() as tmp, chdir(tmp):
        root = Path(tmp)
        local = pair.discover(root / "lab")
        catalog = root / "soil.sqlite"
        target = root / "to-cca.xlsx"
        base = root / "template.xlsx"
        project = "PRJ-BIOCHAR-2026"
        with closing(db.connect(str(catalog))) as receiver:
            db.migrate(receiver)
            template.export(receiver, project, base)
        indicator = "Подвижный фосфор, P₂O₅"
        method = "ГОСТ 26205-91 (метод Мачигина)"
        ref = odses_profiles.custom_profile("Доза", "Почва", None)
        uid, _ = odses_profiles.search(local, ref, indicator)
        with closing(pair.connect(local, True)) as conn:
            fields = exchange.draft(local, odses_profiles.history(conn)[1][0])
        fields.update(project=project, author="А", executor="Б", goal="Тест", method=method,
                      unit="мг/кг", plots=2, parallels=1, indicator=indicator)
        out = exchange.issue(local, uid, fields, root)
        with closing(load_workbook(out)) as book:
            book[exchange.ENVIRONMENT]["C2"] = "Почва"
            sheet = book[exchange.REACTION]
            sheet["D2"], sheet["D3"] = 0, "<0,50"
            keys = [sheet["A2"].value, sheet["A3"].value]
            book.save(out)
        digest = exchange.receive(local, out)
        items = [dict(receipt="urn:sha256:" + digest, row="urn:uuid:" + key, review_version=1,
                      indicator=indicator, unit="мг/кг", project_code=project, plot_no=i,
                      depth_cm=[0, 20], date="2026-08-15", origin=origin,
                      analyte_code="available_p2o5_mg_kg", method_code="gost_26205_91",
                      **{"result:method": method}) for i, (key, origin) in
                 enumerate(zip(keys, ("observed", "transcribed")), 1)]

        def reject(bindings):
            try:
                write_observation(local, bindings, base, target, catalog=catalog, odses41=True)
            except ValueError:
                assert not target.exists()
            else:
                raise AssertionError("Передано неподтверждённое значение")

        reject(items)
        with patch.object(odses_review, "require_expert"):
            odses_review.decide(local, digest, keys[0], 0, "valid", "expert_confirmed", "Служебное основание")
            for version, (status, outcome) in enumerate((
                    ("suspect", "expert_confirmed"), ("invalid", "expert_confirmed"),
                    ("valid", "rejected"), ("valid", "expert_confirmed"))):
                odses_review.decide(local, digest, keys[1], version, status, outcome, "Протокол")
                if version < 3:
                    items[1]["review_version"] = version + 1
                    reject(items)
        reject(items)
        items[1]["review_version"] = 4
        for origin in ("demo", "imputed", "unknown"):
            reject(dict(items[0], origin=origin))
        registrations = write_observation(local, items, base, target, catalog=catalog, odses41=True)
        with closing(load_workbook(target, read_only=True)) as book:
            _, columns, first, last = list(book["Почва — анализы"].values)
            assert "версия 4" in last[columns.index("note")]
            assert "Служебное основание" not in str(first)
        with closing(db.connect(str(catalog))) as receiver:
            for _ in range(2):
                template.import_file(receiver, target)
                rows = list(receiver.execute("""SELECT s.reg_no,m.value_num,m.qualifier,m.status,m.data_origin
                    FROM measurement m JOIN lab_sample s USING(lab_sample_id) ORDER BY s.reg_no"""))
                assert [tuple(row) for row in rows] == sorted([
                    (registrations[0], 0, "=", "valid", "observed"),
                    (registrations[1], 0.5, "<", "valid", "transcribed")])
            from core import biochar_seed, db as project_db
            from core.twin import bundle
            from core.weather import db as weather_db
            from labnoc.cca_trace import trace
            import json
            with closing(project_db.connect(":memory:")) as project_db_conn, closing(weather_db.connect(":memory:")) as weather:
                project_db.migrate(project_db_conn)
                biochar_seed.seed(project_db_conn)
                weather_db.migrate(weather)
                receiver.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
                manifest = bundle.export(project_db_conn, project, root / "export",
                                         lab_conn=receiver, weather_conn=weather)
                directory = Path(manifest["dir"])
                shadow = json.loads((directory / "shadow.json").read_bytes())
                labs = sorted((r for r in shadow["observations"] if r["kind"] == "lab"), key=lambda r: r["plot_no"])
                assert len(labs) == 2
                for i, record in enumerate(labs):
                    location = trace(directory, record["iri"], catalog, local, out)
                    assert location["cell"] == f"Реакция-эффекты!D{i+2}"
                    assert location["sha256"] == digest and location["row"] == keys[i]
                    assert location["template_origin"] == location["cca_origin"] == items[i]["origin"]
                    assert location["origin_allows_analysis"]
                    assert location["current_review_version"] == items[i]["review_version"]
                    assert location["current_outcome"] == "expert_confirmed"
                with patch.object(odses_review, "require_expert"):
                    odses_review.decide(local, digest, keys[0], 1, "invalid", "rejected", "Исправление")
                assert trace(directory, labs[0]["iri"], catalog, local)["current_outcome"] == "rejected"
                print("Проверены две обратные ссылки CCA и более позднее отклонение строки")
        print("CCA: 2 строки после двух приёмов, 0 и <0,50, observed и transcribed")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
