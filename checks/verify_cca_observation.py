"""Сквозной обмен одной учебной повторностью между labnoc и штатным приёмником CCA."""
import json
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import load_workbook

from labnoc import assignment, conclusion, design, search, work_order
from labnoc.cca_observation import write_observation
from labnoc.order_return import receive
from labnoc.provenance import archive_writer


def run(cca):
    sys.path.insert(0, str(cca.resolve()))
    from core.soil_lab import db, template
    with TemporaryDirectory() as tmp, closing(db.connect(":memory:")) as receiver:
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
        plan = dict(draft=draft, method=method, unit="мг/кг", approval=evidence,
                    variants=[dict(name="Контроль", repeats=1)])
        form = root / "design.json"
        form.write_text(json.dumps(dict(experiment="pilot", hypothesis="Учебная гипотеза",
                        description="Проверка передачи", assignments=[], evidence=evidence, work_plan=plan)), encoding="utf-8")
        rev = design.register(local, form, "методист", "испытание")
        issued = root / "issued.xlsx"
        work_order.issue(local, draft, rev, issued)
        with closing(load_workbook(issued)) as book:
            book["Результаты"]["D2"] = 17.25
            book.save(issued)
        receipt = receive(local, issued)
        doc = conclusion.export(local, conclusion.register(local, receipt, "недостаточно данных", "Учебный ряд", "методист"))
        evidence = doc["prov:wasDerivedFrom"]
        obs, = evidence["observations"]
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
                write_observation(doc, dict(binding, **{key: wrong}), base, out)
            except ValueError:
                assert not out.exists()
            else:
                raise AssertionError(f"Принята неверная привязка {key}")
        reg = write_observation(doc, binding, base, out)
        statement = """SELECT m.value_num,m.raw_unit,m.method_code,m.analyte_code,m.data_origin,
            s.depth_top_cm,s.depth_bottom_cm FROM measurement m JOIN lab_sample s USING(lab_sample_id)
            WHERE s.reg_no=?"""
        template.import_file(receiver, out, dry_run=True)
        assert not receiver.execute(statement, (reg,)).fetchall()
        for _ in range(2):
            template.import_file(receiver, out)
            values = [tuple(r) for r in receiver.execute(statement, (reg,))]
            assert values == [(17.25, "мг/кг", "gost_26205_91", "available_p2o5_mg_kg", "unknown", 0, 20)], values
        print("Принята одна модельная строка. Два приёма дали одно измерение; demo в measurement записано как unknown.")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
