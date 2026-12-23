"""Серия четырёхлистовых заданий с явным выбором проб."""
import json
import re
from collections import Counter

from . import odses_team as team
from .experiment_identity import is_uuid7

DEFAULT = "Вариант «{вариант}». {показатель} — {значение} {единица}."
TOKEN = re.compile(r"{(вариант|показатель|значение|единица)}")
TERM = "Срок наблюдения · "


def phrase(plan, variant, value):
    values = dict(вариант=variant, показатель=plan["indicator"], единица=plan["unit"],
                  значение=str(value).replace(".", ","))
    return TOKEN.sub(lambda match: values[match[1]], plan["matrix"]["template"])


def base(plan):
    fields = plan.copy()
    fields.pop("selection", None)
    if fields.pop("matrix", None):
        fields["environment"] = fields["environment"].rsplit("\n", 1)[0]
    return fields


def validate(plan):
    meta = plan.get("matrix")
    if (not isinstance(meta, dict) or set(meta) != {"series", "term", "template"}
            or not is_uuid7(meta["series"])):
        raise ValueError("Проверьте серию опыта.")
    term, template = meta["term"], meta["template"]
    if (not isinstance(term, str) or not term.strip() or term.splitlines() != [term.strip()]
            or not plan["environment"].endswith("\n" + TERM + term)):
        raise ValueError("Укажите срок наблюдения одной строкой.")
    if (not isinstance(template, str) or len(template) > 32767
            or Counter(TOKEN.findall(template)) != Counter(TOKEN.findall(DEFAULT))
            or set(TOKEN.sub("", template)) & set("{}")):
        raise ValueError("Сохраните по одному полю {вариант}, {показатель}, {значение}, {единица}.")
    if "assignment" in plan:
        if "selection" in plan:
            raise ValueError("Подзадание содержит лишние строки.")
        return
    selected = plan.get("selection")
    if not isinstance(selected, list) or not selected:
        raise ValueError("Отметьте пробы для этого задания.")
    variants = {v: i for i, v in enumerate(plan["variants"].splitlines(), 1)}
    seen = set()
    for variant, plot, sample, parallel in selected:
        if (type(plot) is not int or type(parallel) is not int
                or not 1 <= plot <= plan["plots"] or not 1 <= parallel <= plan["parallels"]
                or variant not in variants or sample != f"{variants[variant]}-{plot}"
                or (sample, parallel) in seen):
            raise ValueError("Проверьте пробы и повторения в задании.")
        seen.add((sample, parallel))


def orders(db, series):
    for uid, raw in db.execute("""SELECT id,plan FROM odses_order
            WHERE (id=? OR json_extract(plan,'$.matrix.series')=?)
            AND json_type(plan,'$.assignment') IS NULL ORDER BY issued,id""", (series, series)):
        yield uid, json.loads(raw)


def check_new(db, plan, uid):
    if "matrix" in plan:
        validate(plan)
    series = plan.get("matrix", {}).get("series", uid)
    common = ("search_id", "project", "author", "goal", "hypothesis", "axes", "variants",
              "control", "environment", "plots", "parallels")
    current = base(plan)
    selected = set(map(tuple, plan.get("selection", [])))
    for _, old in orders(db, series):
        previous = base(old)
        if (old.get("matrix", {}).get("series", series) != series
                or any(previous[k] != current[k] for k in common)):
            raise ValueError("Общие условия серии расходятся.")
        if ("matrix" in plan and old.get("matrix", {}).get("term") == plan["matrix"]["term"]
                and all(old[k] == plan[k] for k in ("indicator", "method", "unit"))
                and selected.intersection(map(tuple, old["selection"]))):
            raise ValueError("Эти пробы уже выданы для того же срока, показателя и метода.")


def overview(db, series):
    for uid, plan in orders(db, series):
        for item in team.state(db, uid).values():
            _, variant, plot, sample, parallel = item["row"]
            result = "Нужна сверка" if item["versions"] else "Ожидается"
            sources = ""
            actual = ""
            if item["selected"]:
                records = item["versions"][item["selected"]]
                first = records[0]
                if "matrix" in plan:
                    fact = first["facts"][str(len(plan["environment"].splitlines()))]
                    actual = " · ".join(str(v) for v in fact if v is not None)
                value = first["value"]
                if value is None:
                    result = "Пропуск · " + first["note"]
                elif isinstance(value, str):
                    result = value
                elif "matrix" in plan:
                    result = phrase(plan, variant, value)
                else:
                    result = f"{value} {plan['unit']}"
                sources = "\n".join(f"{r['filename']} · {r['cell']} · {r['receipt']}" for r in records)
            yield (plan.get("matrix", {}).get("term", "Не указан"), plan["indicator"], plan["method"],
                   variant, plot, sample, parallel, result, sources, uid, actual)
