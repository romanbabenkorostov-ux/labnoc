"""Сквозной обмен учебными результатами между labnoc и штатным приёмником CCA."""
import argparse
import hashlib
import json
import sys
from contextlib import chdir, closing
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import load_workbook

from labnoc import assignment, conclusion, design, search, work_order
from labnoc.cca_trace import trace
from labnoc.cca_observation import write_observation
from labnoc.order_return import receive
from labnoc.provenance import archive_writer


def run(cca, sources=None):
    sys.path.insert(0, str(cca.resolve()))
    from core import biochar_seed, db as project_db
    from core.twin import bundle
    from core.weather import db as weather_db
    from core.soil_lab import db, template
    if sources:
        sources = sources.resolve()
    with TemporaryDirectory() as tmp, chdir(tmp), closing(db.connect(str(Path(tmp) / "soil.sqlite"))) as receiver:
        root = Path(tmp)
        local = root / "lab.sqlite"
        with archive_writer(local):
            pass
        indicator = "Подвижный фосфор, P₂O₅"
        query = search.search(local, "Учебный вариант", "Почва", indicator)
        draft = assignment.create(local, query["id"])
        basis = root / "plan.txt"
        basis.write_text("Учебное согласование", encoding="utf-8")
        evidence = dict(file=basis.name, locator="строка 1")
        method = "ГОСТ 26205-91 (метод Мачигина)"
        measured = 17.25
        primary = None
        method_evidence = evidence
        if sources:
            from docx import Document
            primary, = sources.glob("ЛабНОЦ 2025*.xlsx")
            report, = sources.glob("ЛабНОЦ_2025*.docx")
            with closing(load_workbook(primary, read_only=True, data_only=True)) as original:
                sheet = original["Лист1"]
                assert sheet["D2"].value == "Подвижный фосфор, мг/кг"
                assert sheet["A3"].value == "К НрП"
                measured = sheet["D3"].value
                assert measured == 22.5
            passage, = [p.text for p in Document(report).paragraphs
                        if "подвижных фосфора и калия – по Мачигину ГОСТ 26205–91" in p.text]
            evidence = dict(file=str(primary.resolve()), locator="Лист1!D3")
            method_evidence = dict(file=str(report.resolve()), locator=passage)
        plan = dict(draft=draft, method=method, unit="мг/кг", approval=method_evidence,
                    variants=[dict(name="Контроль", repeats=2)])
        form = root / "design.json"
        form.write_text(json.dumps(dict(experiment="pilot", hypothesis="Учебная гипотеза",
                        description="Проверка передачи", assignments=[], evidence=evidence, work_plan=plan)), encoding="utf-8")
        rev = design.register(local, form, "методист", "испытание")
        issued = root / "issued.xlsx"
        work_order.issue(local, draft, rev, issued)
        with closing(load_workbook(issued)) as book:
            book["Результаты"]["D2"] = measured
            if primary:
                book["Результаты"]["E2"] = "Лист1!D3"
            book["Результаты"]["D3"] = "<0,50"
            book.save(issued)
        receipt = receive(local, issued)
        doc = conclusion.export(local, conclusion.register(local, receipt, "недостаточно данных", "Учебный ряд", "методист"))
        evidence = doc["prov:wasDerivedFrom"]
        obs, limited = sorted(evidence["observations"], key=lambda r: r["locations"][0]["cell"])
        binding = dict(receipt=evidence["id"], row=obs["result:plannedRow"]["id"], indicator=indicator,
                       unit="мг/кг", project_code="PRJ-BIOCHAR-2026", plot_no=1, depth_cm=[0, 20],
                       date="2026-08-15", origin="demo", analyte_code="available_p2o5_mg_kg",
                       method_code="gost_26205_91")
        binding["result:method"] = method
        db.migrate(receiver)
        base = root / "template.xlsx"
        template.export(receiver, binding["project_code"], base)
        out = root / "transfer.xlsx"
        for key, wrong in (("unit", "%"), ("receipt", "другая квитанция"), ("project_code", "другой проект")):
            try:
                write_observation(doc, dict(binding, **{key: wrong}), base, out, demo=True)
            except ValueError:
                assert not out.exists()
            else:
                raise AssertionError(f"Принята неверная привязка {key}")
        catalog = root / "soil.sqlite"
        for key, wrong in (("method_code", "typo"), ("analyte_code", "available_k2o_mg_kg"),
                           ("analyte_code", "typo")):
            try:
                write_observation(doc, dict(binding, **{key: wrong}), base, out, catalog=catalog, demo=True)
            except ValueError as exc:
                assert "справочником CCA" in str(exc) and not out.exists()
            else:
                raise AssertionError(f"Принят неверный код {wrong}")
        for origin in ("demo", "imputed", "unknown", ""):
            try:
                write_observation(doc, dict(binding, origin=origin), base, out)
            except ValueError as exc:
                assert "происхождение" in str(exc) and not out.exists()
            else:
                raise AssertionError(f"В рабочую ведомость передано {origin!r}")
        for origin in ("observed", "transcribed"):
            target = root / (origin + ".xlsx")
            write_observation(doc, dict(binding, origin=origin), base, target)
            with closing(load_workbook(target, read_only=True)) as wb:
                _, keys, values = list(wb["Почва — анализы"].values)
                assert dict(zip(keys, values))["data_origin"] == origin
        second = dict(binding, row=limited["result:plannedRow"]["id"], plot_no=2)
        for invalid in ([], [binding, binding], [binding, dict(second, project_code="other")]):
            try:
                write_observation(doc, invalid, base, out, demo=True)
            except ValueError:
                assert not out.exists()
            else:
                raise AssertionError("Принята неверная группа привязок")
        reg, reg2 = write_observation(doc, [binding, second], base, out, demo=True, catalog=catalog)
        statement = """SELECT m.value_num,m.raw_unit,m.method_code,m.analyte_code,m.data_origin,
            s.depth_top_cm,s.depth_bottom_cm FROM measurement m JOIN lab_sample s USING(lab_sample_id)
            WHERE s.reg_no=?"""
        template.import_file(receiver, out, dry_run=True)
        assert not receiver.execute(statement, (reg,)).fetchall()
        assert not receiver.execute(statement, (reg2,)).fetchall()
        # Проверяем правила приёмника на отдельной учебной копии ведомости.
        imputed = root / "imputed.xlsx"
        with closing(load_workbook(out)) as book:
            sheet = book["Почва — анализы"]
            column = next(c.column for c in sheet[2] if c.value == "data_origin")
            sheet.cell(3, column).value = "imputed"
            book.save(imputed)
        template.import_file(receiver, imputed)
        from labnoc.cca_trace import trace_origin
        note, stored = receiver.execute(
            "SELECT m.source_ref,m.data_origin FROM measurement m JOIN lab_sample s USING(lab_sample_id) "
            "WHERE s.reg_no=?", (reg,)).fetchone()
        assert trace_origin(note, stored, stored) == dict(
            template_origin="imputed", cca_origin="unknown", origin_allows_analysis=False)
        for _ in range(2):
            template.import_file(receiver, out)
            values = [tuple(r) for r in receiver.execute(statement, (reg,))]
            assert values == [(measured, "мг/кг", "gost_26205_91", "available_p2o5_mg_kg", "unknown", 0, 20)], values
            assert [tuple(r) for r in receiver.execute(
                "SELECT m.qualifier,m.value_num FROM measurement m JOIN lab_sample s USING(lab_sample_id) "
                "WHERE s.reg_no=?", (reg2,))] == [("<", 0.5)]
        with closing(project_db.connect(":memory:")) as project, closing(weather_db.connect(":memory:")) as weather:
            project_db.migrate(project)
            biochar_seed.seed(project)
            weather_db.migrate(weather)
            receiver.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
            manifest = bundle.export(project, binding["project_code"], root / "export",
                                     lab_conn=receiver, weather_conn=weather)
            directory = Path(manifest["dir"])
            shadow = json.loads((directory / "shadow.json").read_bytes())
            lab_rows = [r for r in shadow["observations"] if r["kind"] == "lab"]
            assert len(lab_rows) == 2, len(lab_rows)
            record, censored = sorted(lab_rows, key=lambda row: row["plot_no"])
            assert censored["qualifier"] == "<" and censored["value"] == 0.5
            assert record["value"] == measured and record["data_origin"] == "unknown", record
            claims = [json.loads(line) for line in (directory / "claims.jsonl").read_text(
                encoding="utf-8").splitlines()]
            claim, = [c for c in claims if c.get("observation") == record["iri"]]
            assert claim["data_origin"] == "unknown" and claim["value"] == measured
            limit_claim, = [c for c in claims if c.get("observation") == censored["iri"]]
            location = trace(directory, limit_claim["observation"], root / "soil.sqlite", local, issued)
            assert location["cell"] == "Результаты!D3" and location["source_value"] == "<0,50"
            assert (location["qualifier"], location["limit"], location["value"]) == ("<", 0.5, None)
            assert "qualifier" not in limit_claim  # Формат закреплённого экспортёра.
            locator = trace(directory, claim["observation"], root / "soil.sqlite", local, issued)
            assert locator["cell"] == "Результаты!D2" and locator["value"] == measured
            for item in (location, locator):
                assert item["template_origin"] == "demo" and item["cca_origin"] == "unknown"
                assert not item["origin_allows_analysis"]
            assert locator["sha256"] == evidence["sources"][0]["sha256"]
            assert locator["receipt"] == receipt and locator["filename"] == issued.name
            if primary:
                from labnoc.order_return import read_receipt
                received = read_receipt(local, locator["receipt"])
                result, = [r for r in received["results"] if r["key"] == locator["row"]]
                snapshot = design.read(local, received["design"])
                source = snapshot["evidence"]
                assert source["file"] == primary.name and source["locator"] == result["comment"]
                assert hashlib.sha256(primary.read_bytes()).hexdigest() == source["sha256"]
                approval = snapshot["work_plan"]["approval"]
                assert approval["file"] == report.name and approval["locator"] == passage
                assert hashlib.sha256(report.read_bytes()).hexdigest() == approval["sha256"]
                tab, addr = source["locator"].split("!")
                with closing(load_workbook(primary, read_only=True, data_only=True)) as original:
                    assert original[tab][addr].value == locator["value"]
                print("Подтверждены Лист1!D3 исходного XLSX, значение и метод из отчёта 2025 года.")
            try:
                trace(directory, record["iri"], root / "soil.sqlite", local, out)
            except ValueError as exc:
                assert "SHA-256" in str(exc)
            else:
                raise AssertionError("Принята посторонняя книга")
            try:
                trace(directory, record["iri"], local, local, issued)
            except ValueError as exc:
                assert "снимок soil_lab" in str(exc)
            else:
                raise AssertionError("Принята посторонняя база")
            print("По IRI утверждения подтверждены квитанция, SHA-256 исходного XLSX и Результаты!D2.")
            print(f"В учебном комплекте CCA подтверждено значение {measured}, data_origin=unknown.")
        print("Приняты две модельные строки. Два приёма дали два измерения. Происхождение demo в measurement записано как unknown.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cca", type=Path)
    parser.add_argument("--sources", type=Path, help="Каталог исходных материалов ЛабНОЦ")
    run(**vars(parser.parse_args()))
