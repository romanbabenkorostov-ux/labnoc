"""Передача одной числовой повторности ODSES в книгу базовых параметров CCA."""
import argparse
import json
import math
from contextlib import closing
from datetime import date
from io import BytesIO
from pathlib import Path
from uuid import UUID

from openpyxl import Workbook, load_workbook


def write_observation(document, binding, template, output, *, demo=False):
    receipt = document["prov:wasDerivedFrom"]
    if binding["receipt"] != receipt["id"]:
        raise ValueError("Привязка относится к другой квитанции")
    matches = [r for r in receipt["observations"] if r["result:plannedRow"]["id"] == binding["row"]]
    if len(matches) != 1:
        raise ValueError("Требуется одна измеренная строка с указанным ключом")
    row = matches[0]
    for key in ("analyte_code", "method_code", "project_code"):
        if not isinstance(binding.get(key), str) or not binding[key].strip():
            raise ValueError(f"В привязке требуется поле {key}")
    if any(row[key] != binding[key] for key in ("indicator", "unit", "result:method")):
        raise ValueError("Показатель, единица или метод отличаются от согласованной привязки")
    if type(row["value"]) not in (int, float) or not math.isfinite(row["value"]):
        raise ValueError("Требуется числовой результат")
    allowed_origins = ("demo",) if demo else ("observed", "transcribed")
    if binding.get("origin") not in allowed_origins:
        raise ValueError("Допустимое происхождение для выбранного режима: " + ", ".join(allowed_origins))
    top, bottom = binding["depth_cm"]
    if (type(binding["plot_no"]) is not int or binding["plot_no"] < 1
            or not all(type(v) in (float, int) and math.isfinite(v) for v in (top, bottom))
            or not 0 <= top < bottom):
        raise ValueError("Проверьте номер делянки и границы слоя")
    reg = "LN-" + str(UUID(binding["row"].removeprefix("urn:uuid:"))) + "-" + str(UUID(binding["receipt"].removeprefix("urn:uuid:")))
    fields = dict(reg_no=reg, plot_no=binding["plot_no"], sampled_on=date.fromisoformat(binding["date"]).isoformat(),
                  depth_top_cm=top, depth_bottom_cm=bottom, analyte_code=binding["analyte_code"],
                  value=row["value"], unit=row["unit"], qualifier="=", method=binding["method_code"],
                  data_origin=binding["origin"])
    with closing(load_workbook(template, read_only=True)) as src, closing(Workbook()) as dest:
        meta = src["_meta"]["A1"].value
        if json.loads(meta)["project_code"] != binding["project_code"]:
            raise ValueError("Шаблон относится к другому проекту")
        sheet = dest.active
        sheet.title = "Почва — анализы"
        labels, keys = list(src[sheet.title].iter_rows(max_row=2, values_only=True))
        if not fields.keys() <= set(keys):
            raise ValueError("В шаблоне отсутствуют обязательные поля почвенного анализа")
        sheet.append(labels)
        sheet.append(keys)
        sheet.append([fields.get(key) for key in keys])
        for cell in sheet[3]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
        dest.create_sheet("_meta")["A1"] = meta
        dest["_meta"].sheet_state = "hidden"
        stream = BytesIO()
        dest.save(stream)
    with output.open("xb") as target:
        target.write(stream.getvalue())
    return reg


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("document", "binding", "template", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--demo", action="store_true", help="Учебная ведомость для изолированной базы CCA")
    args = parser.parse_args()
    print(write_observation(json.loads(args.document.read_bytes()), json.loads(args.binding.read_bytes()),
                            args.template, args.output, demo=args.demo))
