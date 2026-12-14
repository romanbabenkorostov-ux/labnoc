"""Приёмка импорта на копии пакета ЛабНОЦ от 14 декабря 2026 года."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

from labnoc import cooperation, odses_import, pilot_records, workspace_pair as pair


def check_methods(root, raw, sources, plan):
    from labnoc import odses_profiles as profiles
    data = json.loads(raw)
    seed = data["seed"]
    experiment = next(r for r in seed["experiment"] if r["code"] == "1.5.1")
    uid = experiment["id"]
    experiment["method_set_id"] = "training"
    seed["method_set"] = [dict(id="training", title="Учебный перечень", ontology_id=experiment["ontology_id"])]
    seed["method_set_item"] = [dict(method_set_id="training", term_id=term, required=required)
                                for term, required in (("t:incubation_temp", True), ("t:soil_moisture", 1),
                                                       ("t:weather", False))]
    cells = [r["id"] for r in seed["design_cell"] if r["experiment_id"] == uid]
    conditions = seed["experiment_condition"]
    temp = next(r for r in conditions if r["experiment_id"] == uid and r["term_id"] == "t:incubation_temp")
    moisture = next(r for r in conditions if r["experiment_id"] == uid and r["term_id"] == "t:soil_moisture")
    seed["experiment_condition"] = [r for r in conditions if r["experiment_id"] != uid] + [temp]
    for i, source in enumerate(("set", "measured", "taken_from_literature", "assumed")):
        seed["experiment_condition"].append(dict(moisture, id=f"test:{i}", scope="design_cell",
                                                  design_cell_id=cells[i], source_kind=source))
    seed["experiment_condition"].append(dict(temp, id="duplicate", source_kind="measured"))
    seed["experiment_condition"].append(dict(id="weather", scope="design_cell", experiment_id=uid,
        design_cell_id=cells[1], control_mode="uncontrolled", term_id="t:weather"))
    package = root / "training.json"
    package.write_text(json.dumps(data), "utf8")
    path = pair.discover(root / "training")
    assert odses_import.import_package(path, package, sources, plan) > 0
    batch = pair.filehash(package)
    with closing(pair.connect(path, True)) as db:
        records = profiles.profiles(db)
        for cell, cls, percent in zip(cells[:5], "ABCCC", [100, 100, 50, 50, 50], strict=True):
            r = records[batch, cell]
            assert (r["cls"], r["percent"], r["required_count"]) == (cls, percent, 2), r
    pages = profiles.details(path, batch, cells[4])[2]
    assert len(pages["Перечень методики"][1]) == 3
    assert sum(r[6] == "Да" for r in pages["Перечень методики"][1]) == 1
    print("Учебный пакет — A, B, C, неполный перечень и повтор термина")


def verify(package, sources, plan):
    raw = package.read_bytes()
    assert pair.digest(raw) == odses_import.PILOT_DIGEST
    with TemporaryDirectory() as tmp:
        first = pair.discover(Path(tmp) / "first")
        second = pair.discover(Path(tmp) / "second")
        bad = json.loads(raw)
        bad["seed"]["observation"][0]["design_cell_id"] = bad["seed"]["design_cell"][-1]["id"]
        invalid = Path(tmp) / "invalid.json"
        invalid.write_text(json.dumps(bad), "utf8")
        try:
            odses_import.import_package(first, invalid, sources, plan)
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError("Принята ячейка другого опыта")
        with closing(pair.connect(first, True)) as db:
            assert not db.execute("SELECT 1 FROM odses_package").fetchone()
        assert odses_import.import_package(first, package, sources, plan) == 1940
        assert odses_import.import_package(first, package, sources, plan) == 0
        changed = Path(tmp) / plan.name
        changed.write_bytes(b"changed")
        try:
            odses_import.import_package(first, package, sources, changed)
        except ValueError as exc:
            assert changed.name in str(exc)
        else:
            raise AssertionError("Принят изменённый источник при повторной загрузке")
        with closing(pair.connect(first, True)) as db:
            assert db.execute("SELECT checksum_sha256 FROM odses_data_file WHERE batch=? AND id='df:plan3y'",
                              (pair.digest(raw),)).fetchone()[0] == pair.filehash(plan)
        assert odses_import.import_package(first, package, sources, plan) == 0
        assert pair.merge(second, first) > 0
        assert pair.merge(second, first) == 0
        with closing(pair.connect(second, True)) as db:
            assert not db.execute("SELECT 1 FROM pair_block").fetchone()
            assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            for table, rows in json.loads(raw)["seed"].items():
                extra = 13 if table == "review_question" else 0
                assert db.execute(f"SELECT count(*) FROM odses_{table}").fetchone()[0] == len(rows) + extra, table
            assert db.execute("SELECT count(*) FROM odses_review_question WHERE id LIKE 'repro:methods:%'").fetchone()[0] == 11
            assert db.execute("SELECT count(*) FROM odses_review_question WHERE id LIKE 'repro:profile:%'").fetchone()[0] == 2
            assert db.execute("SELECT count(*) FROM odses_identity").fetchone()[0] == 19
            assert db.execute("SELECT count(checksum_sha256) FROM odses_data_file").fetchone()[0] == 5
        from labnoc import odses_profiles
        headers, profiles = pilot_records.records(second, odses_profiles.SECTION)
        assert len(profiles) == 195 and all(len(r) == len(headers) and r[2:4] == ("C", None) for r in profiles)
        assert sum(not r[13] for r in profiles) == 59
        assert sum("Без контроля" in r[14] for r in profiles) == 16
        assert len(pilot_records.records(second, "ODSES · Методики")[1]) == 6
        check_methods(Path(tmp), raw, sources, plan)
        from collections import Counter
        from math import isclose
        from openpyxl import load_workbook
        observations = pilot_records.records(second, "ODSES · Наблюдения")[1]
        assert Counter(r[-4] for r in observations) == {
            "Первичное": 240, "Расчётное": 48, "Нормировано к контролю": 234}
        assert sum(r[-3] == "Неизвестен" for r in observations) == 282
        primary_headers, primary = pilot_records.records(second, pilot_records.PRIMARY)
        assert primary == [r for r in observations if r[-4] == "Первичное"]
        raw_book = Path(tmp) / "Первичные.xlsx"
        pilot_records.save_book(raw_book, primary_headers, primary)
        with closing(load_workbook(raw_book, read_only=True)) as book:
            saved = list(book["Выборка"].values)
            assert saved[0] == primary_headers and len(saved) == 241
            assert [r[-4:] for r in saved[1:]] == [r[-4:] for r in primary]
        seed = json.loads(raw)["seed"]
        kinds = {r["id"]: r["value_kind"] for r in seed["observation"]}
        assert all(kinds[s["observation_id"]] == "normalized_to_control" for s in seed["derived_result_source"])
        values = {(r[-1], r[-2]): r[3] for r in observations}
        for section in (pilot_records.THRESHOLDS, pilot_records.SUMMARIES):
            headers, rows = pilot_records.records(second, section)
            assert all(len(r) == len(headers) for r in rows)
            if section == pilot_records.THRESHOLDS:
                assert len(rows) == len({row[12] for row in rows}) == 100
                assert sum(row[14] for row in rows) == 1
            else:
                assert len(rows) == 9
                for row in rows:
                    keys = [line.split(" · ")[0] for line in row[10].splitlines()]
                    assert len(set(keys)) == len(keys) == 3
                    assert isclose(sum(values[row[-1], k] for k in keys) / 3, row[5])
            out = Path(tmp) / (section + ".xlsx")
            pilot_records.save_book(out, headers, rows)
            with closing(load_workbook(out, read_only=True)) as book:
                saved = list(book["Выборка"].values)
                assert saved[0] == headers and len(saved) == len(rows) + 1
                assert [r[-2:] for r in saved[1:]] == [r[-2:] for r in rows]
        print("522 наблюдения, 100 интервалов, 9 средних, 27 исходных ссылок, три выгрузки XLSX")
        from labnoc import odses_scale
        with closing(pair.connect(second, True)) as db:
            assert db.execute("SELECT count(*) FROM odses_review_question WHERE id='rq:7'").fetchone() == (1,)
        scale = odses_scale.export(second, pair.digest(raw), "s:ipbs_drop")
        assert scale["unit"] == "%" and len(scale["steps"]) == 4
        expected = {r["id"]: r for r in seed["derived_result"] if r["kind"] == "threshold"}
        originals = {s["id"]: s for s in seed["scale_step"]}
        for step in scale["steps"]:
            original = originals[step["key"]]
            assert (step["label"], step["lower"], step["upper"]) == (
                original["label"], original["lower"], original["upper"])
            assert len(step["thresholds"]) == 25
            assert step["lowerInclusive"] is None and step["upperInclusive"] is None
            for item in step["thresholds"]:
                source = expected.pop(item["key"])
                assert source["scale_step_id"] == step["key"]
                assert item["unit"] == "мг/кг" and item["classLabel"] == source["class_label"]
                assert (item["lower"], item["upper"]) == (source["lower"], source["upper"])
                assert item["lowerInclusive"] is None and item["upperInclusive"] is None
                assert item["sheet"] + "!" + item["cell"] == source["cell_ref"]
                assert item["reviewNote"] == source["review_note"] and item["needsReview"] == source["needs_review"]
                if item["needsReview"]:
                    assert item["upper"] == 10 and item["cell"] == "C9"
        assert not expected
        print("Локальная шкала и 100 нормативов сверены с исходным пакетом, вопрос rq:7 сохранён")
        from labnoc import odses_trace, odses_profiles
        assert odses_trace.read(second, pilot_records.PRIMARY, primary[0]) == odses_trace.read(
            second, odses_trace.OBSERVATIONS, primary[0])
        ref = odses_profiles.custom_profile("Доза", "Почва", None)
        indicator = "азот"
        _, all_rows = odses_profiles.search(second, ref, indicator)
        uid, raw_rows = odses_profiles.search(second, ref, indicator, primary_only=True)
        assert 0 < len(raw_rows) < len(all_rows)
        assert raw_rows == [r for r in all_rows if r[-1] == "Первичное"]
        print("Поиск по азоту —", len(all_rows), "строк, первичных —", len(raw_rows))
        headers, history = pilot_records.records(second, odses_profiles.HISTORY)
        assert all(len(r) == len(headers) for r in history)
        assert [r[1:-1] for r in history if r[-1] == uid] == raw_rows
        passports = pilot_records.records(second, "ODSES · Опыты")[1]
        links = set()
        totals = Counter()
        for passport in passports:
            code, _, pages = odses_trace.read(second, "ODSES · Опыты", passport)
            assert code == passport[0]
            for title, (headers, rows) in pages.items():
                assert all(len(r) == len(headers) and r[-1] == passport[-1] for r in rows)
                totals[title] += len(rows)
            links.update(pages["Связи опыта"][1])
            assert all(r[6] and r[7] and len(r[-2]) == 64 for r in pages["Адреса результатов"][1])
        assert totals == {"Связи опыта": 36, "Адреса результатов": 631, "Исходные наблюдения": 27}
        assert len(links) == 18 and all(r[1] == "Входит в" for r in links)
        for row in pilot_records.records(second, pilot_records.SUMMARIES)[1]:
            _, _, pages = odses_trace.read(second, pilot_records.SUMMARIES, row)
            assert len(pages["Адреса результатов"][1]) == 1
            inputs = pages["Исходные наблюдения"][1]
            assert len(inputs) == 3 and all(r[1] == row[-2] for r in inputs)
            assert isclose(sum(r[5] for r in inputs) / 3, row[5])
        _, _, pages = odses_trace.read(second, odses_trace.OBSERVATIONS, observations[0])
        assert [r[2] for r in pages["Адреса результатов"][1]] == [observations[0][-2]]
        try:
            odses_trace.read(second, odses_trace.OBSERVATIONS, (*observations[0][:-1], "wrong"))
        except ValueError:
            pass
        else:
            raise AssertionError("Принята неверная редакция")
        print("Проверены 18 связей, 631 адрес и 27 исходных наблюдений.")
        records = cooperation.profiles(second)
        assert len(records) == 6 and records == cooperation.profiles(first)
        assert all(set(r) == {"uuid", *cooperation.FIELDS} for r in records)
        public = cooperation.payload(records).decode()
        for private in ("наиболее токсичный", "assumed_plot", "needs_review", "Лист1!", "16.2"):
            assert private not in public
        # Учебная связь только во временной базе. Её направление одинаково в обоих паспортах.
        with closing(pair.connect(second)) as db, db:
            db.execute("""INSERT INTO odses_experiment_link(batch,from_id,to_id,relation,comment)
                SELECT a.batch,a.id,b.id,'continues','Учебная связь'
                FROM odses_experiment a JOIN odses_experiment b ON a.batch=b.batch
                WHERE a.code='1.5.2' AND b.code='1.5.3'""")
        for passport in passports:
            _, _, pages = odses_trace.read(second, "ODSES · Опыты", passport)
            declared = [r[:3] for r in pages["Связи опыта"][1] if r[6] == "Учебная связь"]
            expected = [("1.5.2", "Продолжает", "1.5.3")] if passport[0] in ("1.5.2", "1.5.3") else []
            assert declared == expected
        print("Проверены откат, повторная загрузка, слияние, внешние ключи и публичные карточки.")


if __name__ == "__main__":
    verify(*map(Path, sys.argv[1:]))
