"""Сверка научных агрегатов CCA на временной базе и вымышленных значениях."""
import argparse
from contextlib import chdir, closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from openpyxl import load_workbook


PROJECT = "PRJ-BIOCHAR-2026"
PHOSPHORUS = "available_p2o5_mg_kg"
DENSITY = "bulk_density_g_cm3"


def run(cca):
    sys.path.insert(0, str(cca.resolve()))
    with TemporaryDirectory() as tmp, chdir(tmp):
        from core.experiment import readiness
        from core.soil_lab import db, pits_report, report, summary, template

        with closing(db.connect(":memory:")) as conn:
            db.migrate(conn)
            path = Path(tmp) / "Учебная ведомость.xlsx"
            template.export(conn, PROJECT, path)
            conn.execute("INSERT INTO soil_pit(pit_code) VALUES ('TEST')")
            conn.execute("INSERT INTO project_soil_pit(project_code,pit_code,in_case) VALUES (?,'TEST',1)", (PROJECT,))
            with closing(load_workbook(path)) as book:
                tab = book["Почва — анализы"]
                for name in book.sheetnames:
                    if name not in (tab.title, "_meta"):
                        del book[name]
                keys = [cell.value for cell in tab[2]]
                tab.delete_rows(3, tab.max_row)

                def add(origin, phosphorus, density):
                    for code, value, unit in ((PHOSPHORUS, phosphorus, "мг/кг"), (DENSITY, density, "г/см³")):
                        row = dict(reg_no=origin, plot_no=1, sampled_on="2026-08-15", depth_top_cm=0,
                                   depth_bottom_cm=20, analyte_code=code, value=value,
                                   qualifier="=", unit=unit, data_origin=origin)
                        tab.append([row.get(k) for k in keys])

                def snapshot(count, expected=2):
                    book.save(path)
                    for _ in range(2):
                        template.import_file(conn, path)
                    assert conn.execute("SELECT COUNT(*) FROM measurement").fetchone()[0] == count * 2
                    actual = {r["analyte_code"]: r[summary.SUMMARY_COLUMNS[4]]
                              for r in summary.summary_rows(conn, PROJECT)}
                    assert actual == {PHOSPHORUS: expected, DENSITY: expected}, actual
                    data = report.collect(conn, PROJECT)
                    means = report.variant_means(data, PHOSPHORUS, 0, 20, 0)
                    interval = pits_report.collect(conn, PROJECT)["ahs"].get(PHOSPHORUS)
                    mass = readiness._mass_balance(conn, PROJECT)
                    print(count, "строк на показатель,", actual[PHOSPHORUS], "фактических",
                          means, interval, mass, flush=True)
                    return means, interval, mass

                fallback = readiness._mass_balance(conn, PROJECT)
                add("observed", 10, 1.0)
                add("transcribed", 30, 1.2)
                baseline = snapshot(2)
                assert list(baseline[0].values()) == [(20, 2)]
                assert baseline[1] == dict(mean=20, min=10, max=30, n=2)
                assert "1,1 г/см³" in baseline[2], baseline[2]
                add("demo", 80, 1.7)
                demo = snapshot(3)
                add("imputed", 120, 1.9)
                mixed = snapshot(4)
                origin_column = keys.index("data_origin") + 1
                for n in range(3, 7):
                    tab.cell(n, origin_column).value = "demo" if n < 5 else "imputed"
                excluded = snapshot(4, expected=0)
                if excluded != ({}, None, fallback) or demo != baseline or mixed != baseline:
                    raise SystemExit("CCA включила посторонние строки в научные агрегаты")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cca", type=Path)
    run(parser.parse_args().cca)
