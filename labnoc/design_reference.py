"""Ссылки на дизайн КЕК и поля адресации CCA в редакции плана."""
import json
from pathlib import Path


def protocol(fields, internal=False):
    profile=json.loads(Path(__file__).with_name("kek-design.json").read_text("utf8"))
    code=fields.get("kek_group")
    result={}
    if code:
        group=next((g for g in profile["groups"] if g["code"]==code),None)
        if group is None:
            raise ValueError("Неизвестный код исследования КЕК")
        result["methodReference"]={k:group[k] for k in ("code","description","parameters","method","basis","instrument")}
        if internal:
            result["referenceSamples"]=group["samples"]
            result["referenceContributions"]=group["contributions"]
            result["sourceDocuments"]=profile["sources"]
    result["cca"]={k:fields[k] for k in ("project_code","site","sample","method_code","analyte_code","unit") if fields.get(k)}
    if internal and fields.get("kek_hypothesis"):
        h=next((row for row in profile["design"]["Гипотезы"] if row["Код"]==fields["kek_hypothesis"]),None)
        if h is None:
            raise ValueError("Неизвестный код гипотезы КЕК")
        result["referenceHypothesis"]=h
    return result
