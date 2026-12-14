"""Найти первичный XLSX по IRI лабораторного наблюдения в проверенном комплекте CCA."""
import argparse
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from io import BytesIO
from pathlib import Path
from uuid import UUID

from openpyxl import load_workbook

from .cca_observation import measurement
from .cca_shadow import check_directory
from .order_return import read_receipt


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def trace_origin(source_ref, stored, published):
    """Формат _import_soil в CCA 7d64b6e. Иная подпись не подтверждает происхождение."""
    if not stored or stored != published:
        raise ValueError("Происхождение в снимке soil_lab и shadow.json различается")
    match = re.fullmatch(r"шаблон: «Почва — анализы», строка [1-9][0-9]*; происхождение "
                         r"(observed|transcribed|demo|imputed|derived|unknown)", source_ref or "")
    original = match[1] if match else None
    if original:
        expected = original if original in ("observed", "transcribed") else "unknown"
        if stored != expected:
            raise ValueError("Происхождение в source_ref противоречит журналу измерений CCA")
    return dict(template_origin=original, cca_origin=stored,
                origin_allows_analysis=original in ("observed", "transcribed"))


def trace(directory, iri, soil, archive, workbook=None):
    errors = check_directory(directory)
    if errors:
        raise ValueError("; ".join(errors))
    manifest = json.loads((directory / "manifest.json").read_bytes())
    source = manifest.get("sources", {}).get("soil_lab")
    if not source or digest(soil) != source.get("sha256"):
        raise ValueError("Требуется архивный снимок soil_lab с SHA-256 из манифеста")
    shadow = json.loads((directory / "shadow.json").read_bytes())
    rows = [r for r in shadow["observations"] if r["iri"] == iri and r["kind"] == "lab"]
    if len(rows) != 1:
        raise ValueError("Требуется IRI одного лабораторного наблюдения")
    row = rows[0]
    # Имена полей фиксированы по SELECT экспортёра core/twin/build.py версии 1.4.0.
    fields = {"campaign_code": "campaign_code", "sampled_on": "date", "plot_no": "plot_no",
              "analyte_code": "property", "variant_code": "variant_code", "point_code": "point_code",
              "depth_top_cm": "depth_top_cm", "depth_bottom_cm": "depth_bottom_cm", "unit": "unit",
              "method_code": "method_code", "fraction_code": "fraction_code", "qualifier": "qualifier",
              "status": "status", "value_num": "value", "doc_no": "source"}
    conditions = " AND ".join(f"v.{key} IS ?" for key in fields)
    params = [shadow["project"]["code"], *(row[key] for key in fields.values())]
    with closing(sqlite3.connect(soil.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        candidates = db.execute("SELECT s.reg_no,m.source_ref,m.data_origin FROM v_measurement_long v JOIN measurement m "
                                "USING(measurement_id) JOIN lab_sample s USING(lab_sample_id) "
                                "WHERE v.project_code=? AND " + conditions, params).fetchall()
    if len(candidates) != 1:
        raise ValueError(f"В снимке CCA найдено совпадающих измерений: {len(candidates)}")
    registration, source_ref, stored = candidates[0]
    registration = registration or ""
    origin = trace_origin(source_ref, stored, row.get("data_origin"))
    current = {}
    reviewed = re.fullmatch(r"LN41-([0-9a-f-]{36})-([0-9a-f]{64})", registration)
    if reviewed:
        from .odses_receipt import export
        key, receipt_id = reviewed.groups()
        doc = export(archive, receipt_id)
        matches = [r for r in doc["observations"] if r["result:row"]["id"] == "urn:uuid:" + key]
        if len(matches) != 1:
            raise ValueError("Не найден ключ строки ODSES 4.1")
        entry = matches[0]
        address, = entry["locations"]
        receipt = dict(digest=receipt_id, results=[dict(key=key, value=entry["value"],
                       cell=address["sheet"] + "!" + address["cell"])])
        current = dict(current_status=entry.get("result:status"), current_outcome=entry["result:outcome"],
                       current_review_version=len(entry["result:reviews"]))
    else:
        match = re.fullmatch(r"LN-([0-9a-f-]{36})-([0-9a-f-]{36})", registration)
        if not match:
            raise ValueError("У пробы нет лабораторного ключа LN или LN41")
        key, receipt_id = (str(UUID(s)) for s in match.groups())
        receipt = read_receipt(archive, receipt_id)
    results = [r for r in receipt["results"] if r["key"] == key]
    if len(results) != 1 or measurement(results[0]["value"]) != (row["qualifier"], row["value"]):
        raise ValueError("Строка или значение квитанции отличается от измерения")
    if workbook is not None:
        content = workbook.read_bytes()
        if hashlib.sha256(content).hexdigest() != receipt["digest"]:
            raise ValueError("SHA-256 представленной книги отличается от квитанции")
        sheet, address = results[0]["cell"].rsplit("!", 1)
        with closing(load_workbook(BytesIO(content), read_only=True, data_only=True)) as book:
            cell = book[sheet][address]
            if cell.value != results[0]["value"] or book[sheet].cell(cell.row, 1).value != key:
                raise ValueError("Значение или ключ строки XLSX отличается от квитанции")
    return dict(**origin, observation=iri, receipt=receipt_id, row=key, filename=receipt.get("filename"), **current,
                sha256=receipt["digest"], cell=results[0]["cell"], value=row["value"] if row["qualifier"] == "=" else None,
                qualifier=row["qualifier"], limit=row["value"] if row["qualifier"] == "<" else None,
                source_value=results[0]["value"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("iri")
    parser.add_argument("soil", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--workbook", type=Path)
    args = parser.parse_args()
    print(json.dumps(trace(**vars(args)), ensure_ascii=False, indent=2))
