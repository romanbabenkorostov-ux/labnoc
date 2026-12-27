"""Передача результатов ODSES в книгу базовых параметров CCA."""
import argparse
import json
import math
import sqlite3
from contextlib import closing
from datetime import date
from io import BytesIO
from pathlib import Path
from uuid import UUID

from openpyxl import Workbook, load_workbook


from .result_value import describe_result


def measurement(raw):
    description = describe_result(raw)
    if description["result:kind"] == "numeric":
        return "=", raw
    if "result:limit" in description:
        return "<", description["result:limit"]
    raise ValueError("Требуется число или запись вида <0,50 с положительным пределом")


def observation_fields(document, binding, demo):
    receipt = document["prov:wasDerivedFrom"]
    if binding["receipt"] != receipt["id"]:
        raise ValueError("Привязка относится к другой квитанции")
    matches = [r for r in receipt["observations"] if r["result:plannedRow"]["id"] == binding["row"]]
    if len(matches) != 1:
        raise ValueError("Требуется одна измеренная строка с указанным ключом")
    row = matches[0]
    reg = "LN-" + str(UUID(binding["row"].removeprefix("urn:uuid:"))) + "-" + str(UUID(binding["receipt"].removeprefix("urn:uuid:")))
    return fields_for_row(row, binding, demo, reg)


def fields_for_row(row, binding, demo, reg):
    for key in ("analyte_code", "method_code", "project_code"):
        if not isinstance(binding.get(key), str) or not binding[key].strip():
            raise ValueError(f"В привязке требуется поле {key}")
    if any(row[key] != binding[key] for key in ("indicator", "unit", "result:method")):
        raise ValueError("Показатель, единица измерения или метод отличаются от согласованной привязки")
    qualifier, value = measurement(row["value"])
    allowed_origins = ("demo",) if demo else ("observed", "transcribed")
    if binding.get("origin") not in allowed_origins:
        raise ValueError("Допустимое происхождение для выбранного режима: " + ", ".join(allowed_origins))
    top, bottom = binding["depth_cm"]
    if (type(binding["plot_no"]) is not int or binding["plot_no"] < 1
            or not all(type(v) in (float, int) and math.isfinite(v) for v in (top, bottom))
            or not 0 <= top < bottom):
        raise ValueError("Проверьте номер делянки и границы слоя")
    return dict(reg_no=reg, plot_no=binding["plot_no"], sampled_on=date.fromisoformat(binding["date"]).isoformat(),
                  depth_top_cm=top, depth_bottom_cm=bottom, analyte_code=binding["analyte_code"],
                  value=value, unit=row["unit"], qualifier=qualifier, method=binding["method_code"],
                  data_origin=binding["origin"])


def reviewed_rows(database, bindings):
    from . import odses_receipt, odses_review

    digest = bindings[0]["receipt"].removeprefix("urn:sha256:")
    doc = odses_receipt.export(database, digest)
    observations = {r["result:row"]["id"]: r for r in doc["observations"]}
    rows = []
    for item in bindings:
        if item["receipt"] != doc["sources"][0]["id"] or item["row"] not in observations:
            raise ValueError("Ключ строки или квитанция не совпадает с выбранным возвратом")
        row = observations[item["row"]]
        if row.get("result:status") != "valid" or row["result:outcome"] != "expert_confirmed":
            raise ValueError("Для передачи в CCA требуется подтверждённое экспертом достоверное значение")
        review = row["result:reviews"][-1]
        version = review["result:version"]
        if (type(item.get("review_version")) is not int or item["review_version"] != version
                or review["author"] != "expert:" + odses_review.GROUP):
            raise ValueError("Проверьте версию и роль эксперта в последнем решении")
        key = str(UUID(item["row"].removeprefix("urn:uuid:")))
        fields = fields_for_row({**row, "result:method": doc["result:method"]}, item, False,
                                f"LN41-{key}-{digest}")
        fields["note"] = f"ODSES 4.1 · valid · expert_confirmed · версия {version} · {review['recordedAt']}"
        rows.append(fields)
    return rows


def write_observation(document, binding, template, output, *, demo=False, catalog=None, odses41=False):
    batch = isinstance(binding, list)
    bindings = binding if batch else [binding]
    if not bindings:
        raise ValueError("Ведомость требует хотя бы одну привязку")
    if odses41:
        if demo or catalog is None:
            raise ValueError("Для ODSES 4.1 нужен каталог CCA и рабочее происхождение")
        rows = reviewed_rows(document, bindings)
    else:
        rows = [observation_fields(document, item, demo) for item in bindings]
    if catalog is not None:
        with closing(sqlite3.connect(Path(catalog).resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            for item in bindings:
                analyte = db.execute("SELECT name_ru, unit FROM analyte WHERE analyte_code=?",
                                     (item["analyte_code"],)).fetchone()
                if analyte != (item["indicator"], item["unit"]):
                    raise ValueError("Код показателя, название или единица измерения расходятся со справочником CCA")
                method = db.execute("SELECT name FROM method WHERE method_code=?",
                                    (item["method_code"],)).fetchone()
                if method != (item["result:method"],):
                    raise ValueError("Код или название метода расходятся со справочником CCA")
    registrations = [fields["reg_no"] for fields in rows]
    if len(set(registrations)) != len(rows):
        raise ValueError("Повторная привязка строки в одной ведомости")
    with closing(load_workbook(template, read_only=True)) as src, closing(Workbook()) as dest:
        meta = src["_meta"]["A1"].value
        project = json.loads(meta)["project_code"]
        if any(item["project_code"] != project for item in bindings):
            raise ValueError("Шаблон относится к другому проекту")
        sheet = dest.active
        sheet.title = "Почва — анализы"
        labels, keys = list(src[sheet.title].iter_rows(max_row=2, values_only=True))
        if not rows[0].keys() <= set(keys):
            raise ValueError("В шаблоне отсутствуют обязательные поля почвенного анализа")
        sheet.append(labels)
        sheet.append(keys)
        for fields in rows:
            sheet.append([fields.get(key) for key in keys])
            for cell in sheet[sheet.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        dest.create_sheet("_meta")["A1"] = meta
        dest["_meta"].sheet_state = "hidden"
        stream = BytesIO()
        dest.save(stream)
    with output.open("xb") as target:
        target.write(stream.getvalue())
    return registrations if batch else registrations[0]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("document", "binding", "template", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--demo", action="store_true", help="Учебная ведомость для изолированной базы CCA")
    parser.add_argument("--catalog", type=Path, help="Сверить коды, названия и единицу измерения со снимком soil_lab SQLite")
    parser.add_argument("--odses41", action="store_true", help="Первый аргумент — SQLite ЛабНОЦ с журналом решений")
    args = parser.parse_args()
    document = args.document if args.odses41 else json.loads(args.document.read_bytes())
    print(write_observation(document, json.loads(args.binding.read_bytes()), args.template, args.output,
                            demo=args.demo, catalog=args.catalog, odses41=args.odses41))
