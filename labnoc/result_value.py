"""Машинное представление исходной записи лабораторного возврата."""
import math
import re


def describe_result(raw):
    if raw is None:
        return {"result:kind": "missing"}
    if type(raw) in (float, int) and math.isfinite(raw):
        return {"result:kind": "numeric", "result:qualifier": "="}
    if isinstance(raw, str):
        token = raw.strip()
        if re.fullmatch(r"<\s*LOD", token, re.IGNORECASE):
            return {"result:kind": "belowLOD", "result:qualifier": "<"}
        if re.fullmatch(r"<\s*LOQ", token, re.IGNORECASE):
            return {"result:kind": "belowLOQ", "result:qualifier": "<"}
        match = re.fullmatch(r"<\s*([0-9]+(?:[.,][0-9]+)?)", token)
        if match:
            limit = float(match[1].replace(",", "."))
            if math.isfinite(limit) and limit > 0:
                return {"result:kind": "upperBound", "result:qualifier": "<", "result:limit": limit}
    return {"result:kind": "text"}
