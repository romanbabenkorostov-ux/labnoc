"""Сверка контракта digital_shadow с листом «Выборка» без повторной регистрации проб."""
import json
from math import isclose, isfinite
from uuid import UUID

from openpyxl import load_workbook


def compare_selection(selection, stream):
    remaining = {}
    for row in selection:
        key = row[9], row[10]
        if key in remaining or not all(key):
            raise ValueError(f"Неоднозначная исходная ячейка {key}")
        remaining[key] = row
    seen, groups, plots, hashes = set(), set(), {}, {}
    trial = None
    for line in stream:
        r = json.loads(line)
        if not isinstance(r, dict):
            raise ValueError("Ожидается объект JSONL")
        key = r["sheet"], r["cell"]
        original = remaining.pop(key, None)
        if not original:
            raise ValueError(f"Повтор или посторонняя строка {key}")
        name, value, unit, year, variant, material, repeat = original[:7]
        normalized = name.replace(" · валовые", " · валовое содержание").replace(" · подвижные", " · подвижная форма")
        plant = r["plant_no"]
        expected = f"П{plant}" if plant is not None else f'Повторность {r["repeat_no"]}'
        context = (r["layer"] or "").replace("–","-").removesuffix(" см")
        expected_material = " · ".join(filter(None, (r["timing"],context)))
        uid = UUID(r["observation"])
        subject = UUID(r["subject"])
        scope = (UUID(r["project"]), UUID(r["trial"]))
        if trial is None:
            trial = scope
        plot = variant,r["repeat_no"]
        digest = r["file_sha256"]
        if (scope != trial or uid in seen or uid.version != 7 or subject.version != 7
                or r["predicate"] != normalized or r["unit"] != unit or r["variant"] != variant
                or expected != repeat or expected_material != material
                or not isfinite(r["value"]) or not isclose(value,r["value"],rel_tol=0,abs_tol=1e-10)
                or r["data_origin"] != "transcribed" or r["value_origin"] != "primary"
                or r["repeat_no"] not in (1,2,3) or (plant is not None and (plant-1)//10+1 != r["repeat_no"])
                or (r["time"] and r["time"][:4] != str(year))
                or plots.setdefault(plot,(subject,r["plot"])) != (subject,r["plot"])
                or len(bytes.fromhex(digest)) != 32 or hashes.setdefault(original[11],digest) != digest
                or r["source_ref"] != f"{original[11]} · {key[0]}!{key[1]}"):
            raise ValueError(f"Расхождение CCA и ЛабНОЦ в {key}")
        seen.add(uid)
        if r["timing"] and r["sheet"] in ("Почва","Растения"):
            groups.add((plot,r["timing"],r["sheet"]))
    if not seen or remaining or any(len({v[i] for v in plots.values()})!=len(plots) for i in (0,1)):
        raise ValueError("Неполная выборка или неоднозначный код делянки")
    soil = {(p,t) for p,t,s in groups if s=="Почва"}
    plants = {(p,t) for p,t,s in groups if s=="Растения"}
    return len(seen),len(plots),len(soil & plants)


def compare_files(book_path, claims_path):
    book = load_workbook(book_path, read_only=True, data_only=True)
    try:
        with open(claims_path,encoding="utf-8-sig") as stream:
            return compare_selection(book["Выборка"].iter_rows(min_row=2,values_only=True),stream)
    except (KeyError,IndexError,TypeError,AttributeError) as exc:
        raise ValueError("Нужны лист «Выборка» ЛабНОЦ и JSONL полевых измерений CCA") from exc
    finally:
        book.close()
