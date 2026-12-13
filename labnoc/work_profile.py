"""Встроенный JSON-LD локального профиля планируемого опыта."""
import json
from pathlib import Path

SHEET = "ODSES"
FORMAT = "labnoc.work-order/1"
CHUNK = 12000


def document(identifier, draft, snapshot, rows):
    context = json.loads(Path(__file__).with_name("odses-context.jsonld").read_bytes())["@context"]
    context["lab"] = "urn:labnoc:work-order:v1:"
    plan = snapshot["work_plan"]
    approval = plan["approval"]
    profiles = {v["name"]: v.get("determinations") for v in plan["variants"]}
    return {
        "@context": context, "id": "urn:uuid:" + identifier, "type": "lab:WorkOrder",
        "lab:profile": FORMAT, "lab:draft": {"id": "urn:uuid:" + draft["id"]},
        "lab:search": {"id": "urn:uuid:" + draft["search_id"]},
        "lab:design": {"id": "urn:sha256:" + snapshot["id"]},
        "lab:experiment": snapshot["experiment"], "lab:description": snapshot["description"],
        **draft["criteria"], "unit": plan["unit"], "lab:method": plan["method"],
        "sources": [{"id": "urn:sha256:" + approval["sha256"], "type": "SourceFile",
                     "filename": approval["file"], "sha256": approval["sha256"]}],
        "lab:approvalLocator": approval["locator"],
        "lab:rows": [{"id": "urn:uuid:" + key, "type": "lab:PlannedRow",
                      "lab:variant": name, "lab:repeat": repeat,
                      **({"lab:determination": {"lab:" + k: v for k, v in profiles[name][repeat - 1].items()}}
                         if profiles[name] else {})} for key, name, repeat in rows]
    }


def chunks(data):
    encoded = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    for offset in range(0, len(encoded), CHUNK):
        yield encoded[offset:offset+CHUNK]


def write(book, data):
    sheet = book.create_sheet(SHEET)
    sheet.sheet_state = "hidden"
    sheet["A1"] = FORMAT
    for row, chunk in enumerate(chunks(data), 2):
        cell = sheet.cell(row, 1, chunk)
        cell.data_type = "s"


def read(book):
    """Прочитать встроенный JSON-LD в стороннем или локальном XLSX версии 1."""
    if SHEET not in book.sheetnames or book[SHEET]["A1"].value != FORMAT:
        raise ValueError("ODSES!A1: неизвестный или отсутствующий профиль")
    sheet = book[SHEET]
    parts = []
    for (cell,) in sheet.iter_rows(min_row=2, max_col=1):
        if cell.data_type != "s" or not isinstance(cell.value, str):
            raise ValueError(f"ODSES!{cell.coordinate}: требуется текст JSON-LD")
        parts.append(cell.value)
    data = json.loads("".join(parts))
    if not isinstance(data, dict) or data.get("lab:profile") != FORMAT:
        raise ValueError("ODSES!A2: неизвестный профиль JSON-LD")
    return data


def verify(book, data):
    if SHEET not in book.sheetnames:
        raise ValueError("ODSES!A1: отсутствует описание выданного задания")
    sheet = book[SHEET]
    if sheet["A1"].value != FORMAT:
        raise ValueError("ODSES!A1: неизвестный формат описания")
    last = 1
    for last, expected in enumerate(chunks(data), 2):
        cell = sheet.cell(last, 1)
        if cell.data_type != "s" or cell.value != expected:
            raise ValueError(f"ODSES!A{last}: описание отличается от выданного задания")
    if any(cell.value is not None for row in sheet.iter_rows(min_row=last+1, max_col=1) for cell in row):
        raise ValueError(f"ODSES!A{last+1}: лишние данные описания")
