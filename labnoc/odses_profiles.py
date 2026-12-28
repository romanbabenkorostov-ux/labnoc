"""Расчёт по снимку ODSES без перезаписи исходных классов и значений."""
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3

from . import workspace_pair as pair
from .experiment_store import normalize

SECTION = "ODSES · Профили среды"
HEADERS = ("Код", "Вариант", "Класс", "Полнота, %", "Неизвестно", "Не контролируется",
           "Основания и вопросы", "Условия", "Оси", "Хеш среды", "Набор методик", "Обязательных",
           "Зачтено", "Исходный профиль", "Сверка с пакетом", "Ячейка", "Редакция")
RESULTS = ("Совпадение", "Код", "Вариант", "Класс", "Показатель", "Значение", "Единица",
           "Отличия и вопросы", "Эффект и основания", "Адрес", "Ячейка", "Редакция", "Вид значения")
VALUE_KIND = """CASE o.value_kind WHEN 'raw' THEN 'Первичное' WHEN 'derived' THEN 'Расчётное'
                    WHEN 'normalized_to_control' THEN 'Нормировано к контролю'
                    WHEN 'mean_parallel' THEN 'Среднее по параллелям'
                    WHEN 'mean_plot' THEN 'Среднее по делянкам' ELSE 'Не указан' END"""


def grade(required, filled, unknown, uncontrolled):
    if not required:
        return "C", None
    percentage = round(100 * len(required & filled) / len(required), 2)
    if unknown or required - filled:
        return "C", percentage
    return ("B" if uncontrolled else "A"), percentage


def conditions(db):
    return db.execute("""
        SELECT DISTINCT c.*, v.value_num,v.value_text,v.value_term_id,v.range_lo,v.range_hi,
               v.range_lo_incl,v.range_hi_incl,v.unit AS value_unit, t.unit AS standard_unit,
               t.value_type, t.label_ru, category.label_ru AS category,
               coalesce(c.design_cell_id,p.design_cell_id) AS target
        FROM odses_experiment_condition c
        JOIN odses_ontology_term t ON t.batch=c.batch AND t.id=c.term_id
        LEFT JOIN odses_term_value v ON v.batch=c.batch AND v.id=c.term_value_id
        LEFT JOIN odses_ontology_term category ON category.batch=c.batch AND category.id=v.value_term_id
        LEFT JOIN odses_measurement_condition mc ON mc.batch=c.batch AND mc.condition_id=c.id
        LEFT JOIN odses_measurement m ON m.batch=c.batch AND m.id=mc.measurement_id
        LEFT JOIN odses_sample s ON s.batch=c.batch AND s.id=coalesce(c.sample_id,m.sample_id)
        LEFT JOIN odses_plot p ON p.batch=c.batch AND p.id=coalesce(c.plot_id,s.plot_id)
    """)


def environment(rows, required, axes, issues):
    replaced = {r["planned_condition_id"] for r in rows if r["source_kind"] == "measured"}
    filled, unknown, uncontrolled, values = set(), set(), set(), set()
    for r in rows:
        if r["id"] in replaced:
            continue
        term, mode = r["term_id"], r["control_mode"]
        label = r["label_ru"] or term
        units = {u for u in (r["unit"], r["value_unit"], r["standard_unit"]) if u}
        unit = r["unit"] or r["value_unit"] or ""
        if not r["source_kind"] or (r["value_type"] in ("quantity", "interval") and not unit):
            issues.add("R1 · источник или единица измерения — " + label)
        if len(units) > 1:
            issues.add("R8 · разные единицы измерения — " + label)
        if mode == "varied":
            if r["factor_id"] not in axes:
                issues.add("R2 · нет оси — " + label)
            continue
        if mode == "fixed" and term in axes.values():
            issues.add("R3 · постоянное условие и ось — " + label)
        if mode == "uncontrolled":
            uncontrolled.add(term)
            continue
        value = next((r[k] for k in ("value_num", "value_text", "value_term_id")
                      if r[k] is not None and r[k] != ""), None)
        if value is None and (r["range_lo"] is not None or r["range_hi"] is not None):
            value = pair.dumps([r[k] for k in ("range_lo", "range_hi", "range_lo_incl", "range_hi_incl")])
        if (r["value_type"] in ("quantity", "interval") and not unit) or mode == "unknown" or value is None or (
                term in required and r["source_kind"] not in ("set", "measured")):
            unknown.add(term)
            continue
        filled.add(term)
        context = " · ".join(str(r[k]) for k in ("scope", "phase", "method_id", "start_at", "end_at") if r[k])
        display = f"{r['category']} [{value}]" if r["category"] else value
        values.add(f"{label} [{term}] = {display} {unit} ({context})")
    if not required:
        issues.add("R6 · нет перечня обязательных условий")
    filled.difference_update(unknown | uncontrolled)
    unknown.update(required - filled - uncontrolled)
    for term in unknown:
        issues.add("R6 · неизвестно " + term)
    for term in uncontrolled:
        issues.add("Без контроля " + term)
    grade_code, percent = grade(required, filled, unknown, uncontrolled)
    return grade_code, percent, len(unknown), len(uncontrolled), sorted(values), sorted(required & filled)


def profiles(db):
    db.row_factory = sqlite3.Row
    required = defaultdict(set)
    for r in db.execute("SELECT * FROM odses_method_set_item WHERE required=1"):
        required[r["batch"], r["method_set_id"]].add(r["term_id"])
    grouped = defaultdict(list)
    for r in conditions(db):
        if r["scope"] == "experiment" or r["target"]:
            grouped[r["batch"], r["experiment_id"], r["target"]].append(r)
    axes = defaultdict(dict)
    warnings = defaultdict(set)
    for r in db.execute("""
        SELECT f.*,count(l.id) AS levels FROM odses_factor f
        LEFT JOIN odses_factor_level l ON l.batch=f.batch AND l.factor_id=f.id
        GROUP BY f.batch,f.id
    """):
        key = r["batch"], r["experiment_id"]
        if r["levels"] < 2:
            warnings[key].add("R2 · менее двух плановых уровней — " + r["id"])
        else:
            axes[key][r["id"]] = r["term_id"]
        if r["levels_count"] is not None and r["levels_count"] != r["levels"]:
            warnings[key].add("R2 · число уровней отличается от плана — " + r["id"])
        if not r["is_exploratory"] and not (r["intent_response_term_id"] and r["intent_direction"]):
            warnings[key].add("R4 · отсутствует цель — " + r["id"])
    for r in db.execute("""
        SELECT f.batch,f.experiment_id,f.id FROM odses_factor f
        JOIN odses_factor_relation rel ON rel.batch=f.batch AND f.id IN (rel.factor_a,rel.factor_b)
        WHERE rel.relation IN ('confounded_with','aliased')
    """):
        warnings[r["batch"], r["experiment_id"]].add("R7 · смешение факторов — " + r["id"])
    for r in db.execute("""
        SELECT a.*, EXISTS(SELECT 1 FROM odses_attainment_observation l
            JOIN odses_observation o ON o.batch=l.batch AND o.id=l.observation_id
            WHERE l.batch=a.batch AND l.attainment_id=a.id AND o.experiment_id=a.experiment_id
              AND o.value IS NOT NULL) AS supported,
            EXISTS(SELECT 1 FROM odses_factor_relation f WHERE f.batch=a.batch
              AND a.factor_id IN (f.factor_a,f.factor_b)
              AND f.relation IN ('confounded_with','aliased')) AS mixed
        FROM odses_attainment a WHERE a.status<>'undetermined'
    """):
        issues = warnings[r["batch"], r["experiment_id"]]
        if not r["supported"]:
            issues.add("R5 · эффект без наблюдения — " + r["id"])
        if r["mixed"]:
            issues.add("R7 · смешение факторов — " + r["id"])
    levels = defaultdict(list)
    for r in db.execute("""
        SELECT l.batch,l.design_cell_id,f.term_id,f.label_ru,v.code,v.value_num,v.value_unit
        FROM odses_design_cell_level l
        JOIN odses_factor f ON f.batch=l.batch AND f.id=l.factor_id
        JOIN odses_factor_level v ON v.batch=l.batch AND v.id=l.level_id
        ORDER BY f.term_id,v.code
    """):
        value = r["code"]
        if r["value_num"] is not None:
            value = f"{value} ({r['value_num']:g} {r['value_unit'] or ''})"
        levels[r["batch"], r["design_cell_id"]].append(f"{r['label_ru']} [{r['term_id']}] = {value}")
    cell_issues = defaultdict(set)
    for r in db.execute("""
        SELECT DISTINCT o.batch,o.design_cell_id,o.response_term_id FROM odses_observation o
        JOIN odses_ontology_term t ON t.batch=o.batch AND t.id=o.response_term_id
        LEFT JOIN odses_factor f ON f.batch=o.batch AND f.experiment_id=o.experiment_id
            AND f.intent_response_term_id=o.response_term_id
        WHERE (t.unit IS NOT NULL AND o.unit IS NOT t.unit)
           OR (f.intent_unit IS NOT NULL AND o.unit IS NOT f.intent_unit)
    """):
        cell_issues[r["batch"], r["design_cell_id"]].add("R8 · единица измерения " + r["response_term_id"])
    results = {}
    for c in db.execute("""
        SELECT c.*,e.code AS experiment,e.method_set_id FROM odses_design_cell c
        JOIN odses_experiment e ON e.batch=c.batch AND e.id=c.experiment_id
        ORDER BY e.code,c.variant_no
    """):
        exp = c["batch"], c["experiment_id"]
        cell = c["batch"], c["id"]
        issues = warnings[exp] | cell_issues[cell]
        rows = grouped[(*exp, None)] + grouped[(*exp, c["id"])]
        checklist = required[c["batch"], c["method_set_id"]]
        cls, percent, unknown, uncontrolled, values, covered = environment(rows, checklist, axes[exp], issues)
        fingerprint = pair.digest(pair.dumps(values).encode()) if values else None
        results[cell] = dict(code=c["experiment"], variant=c["source_label"] or c["code"],
                             cls=cls, percent=percent, unknown=unknown, uncontrolled=uncontrolled,
                             issues=sorted(issues), values=values, axes=levels[cell],
                             experiment_id=c["experiment_id"], required_count=len(checklist) or None,
                             filled_count=len(covered) if checklist else None, covered=covered,
                             control=c["is_control"], methods=c["method_set_id"], fingerprint=fingerprint)
    return results


def audit(db):
    supplied = defaultdict(list)
    for batch, cell, source, cls, count, uncontrolled in db.execute("""
        SELECT batch,design_cell_id,id,reproducibility_class,unknown_count,uncontrolled_count
        FROM odses_environment_profile ORDER BY batch,id"""):
        supplied[batch, cell].append((source, cls, count, uncontrolled))
    for (batch, cell), profile in profiles(db).items():
        sources = supplied[batch, cell]
        differences = []
        for source, cls, unknown, uncontrolled in sources:
            for label, value, field in (("Класс", cls, "cls"), ("Неизвестно", unknown, "unknown"),
                                        ("Без контроля", uncontrolled, "uncontrolled")):
                if value is not None and value != profile[field]:
                    differences.append(f"{label} — в пакете {value}, по условиям {profile[field]}")
        yield batch, cell, profile, sources, differences


def overview(db):
    rows = []
    for batch, cell, r, sources, differences in audit(db):
        origin = " / ".join(f"{key} · {cls or '—'}" for key, cls, _, _ in sources)
        check = " / ".join(differences) or ("Нет расхождений в указанных полях" if sources else "Нет профиля в пакете")
        rows.append((r["code"], r["variant"], r["cls"], r["percent"], r["unknown"],
                     r["uncontrolled"], " · ".join(r["issues"]), " / ".join(r["values"]),
                     " / ".join(r["axes"]), r["fingerprint"], r["methods"], r["required_count"],
                     r["filled_count"], origin, check, cell, batch))
    return HEADERS, rows


def register_questions(db, batch):
    """Один вопрос каждого вида на опыт и редакцию. Ответы остаются неизменными."""
    grouped = defaultdict(list)
    previous = db.row_factory
    try:
        for version, cell, r, sources, differences in audit(db):
            if version != batch:
                continue
            if not r["required_count"]:
                grouped[r["experiment_id"], "methods"].append(cell)
            if differences:
                grouped[r["experiment_id"], "profile"].append(cell + " · " + " / ".join(differences))
    finally:
        db.row_factory = previous
    for (experiment, kind), entries in grouped.items():
        if kind == "methods":
            question = (f"Для {len(entries)} ячеек нет перечня обязательных условий. "
                        "Укажите редакцию методики, обязательные условия, единицы измерения и основание для каждого этапа.")
        else:
            question = "Какие условия следует учитывать в исходном профиле? " + " | ".join(sorted(entries))
        db.execute("""INSERT INTO odses_review_question
            (batch,id,experiment_id,entity_table,entity_id,question,addressee_role)
            VALUES (?,?,?,'experiment',?,?,'автор') ON CONFLICT(batch,id) DO NOTHING""",
                   (batch, f"repro:{kind}:{experiment}", experiment, experiment, question))


def details(path, batch, cell):
    with closing(pair.connect(path, True)) as db:
        db.execute("BEGIN")
        profile = profiles(db).get((batch, cell))
        if profile is None:
            raise ValueError("Ячейка не найдена в указанной редакции.")
        items = db.execute("""SELECT t.label_ru,i.term_id,t.unit,m.title,m.standard_ref,i.required
            FROM odses_method_set_item i JOIN odses_ontology_term t ON t.batch=i.batch AND t.id=i.term_id
            LEFT JOIN odses_method m ON m.batch=i.batch AND m.id=i.method_id
            WHERE i.batch=? AND i.method_set_id=? ORDER BY i.required DESC,t.label_ru""",
                           (batch, profile["methods"]))
        checklist = [(label, term, unit, method, ref, "Да" if required else "Нет",
                      ("Да" if term in profile["covered"] else "Нет") if required else None, cell, batch)
                     for label, term, unit, method, ref, required in items]
        facts = [(r["label_ru"], r["control_mode"], r["source_kind"], r["phase"], r["scope"],
                  r["value_num"], r["category"] or r["value_text"], r["range_lo"], r["range_hi"],
                  r["unit"] or r["value_unit"], r["gap_reason"], r["term_id"], r["id"],
                  r["planned_condition_id"], cell, batch)
                 for r in conditions(db) if r["batch"] == batch and r["experiment_id"] == profile["experiment_id"]
                 and (r["target"] == cell or (r["scope"] == "experiment" and r["target"] is None))]
    total = profile["required_count"]
    explanation = (f"Заполнено {profile['filled_count']} из {total} обязательных условий."
                   if total else "Нет перечня обязательных условий. Полнота не вычисляется.")
    title = f"{profile['code']} · {profile['variant']} · класс {profile['cls']}"
    return title, explanation, {
        "Перечень методики": (("Условие", "Термин", "Единица", "Методика", "Документ", "Обязательно",
                               "Зачтено", "Ячейка", "Редакция"), checklist),
        "Условия из пакета": (("Условие", "Режим", "Источник", "Фаза", "Область", "Число", "Текст или категория",
                               "От", "До", "Единица", "Пояснение", "Термин", "Запись", "План", "Ячейка", "Редакция"), facts),
        "Основания": (("Замечание", "Ячейка", "Редакция"), [(i, cell, batch) for i in profile["issues"]]),
    }


def compare(reference, candidate):
    wanted, known = set(reference["values"]), set(candidate["values"])
    differences = ["Нет совпадения — " + v for v in sorted(wanted - known)]
    if reference["axes"] != candidate["axes"]:
        differences.append("Оси и уровни варианта — " + (", ".join(candidate["axes"]) or "не указаны"))
    if reference["control"] != candidate["control"]:
        differences.append("Различается контроль")
    if reference["cls"] != "A":
        differences.append("Неполная исходная среда")
    if reference.get("methods") != candidate.get("methods"):
        differences.append("Различаются наборы методик")
    partial = bool(differences or reference["cls"] != "A" or candidate["cls"] != "A"
                   or reference["issues"] or candidate["issues"])
    differences.extend("Дополнительно — " + v for v in sorted(known - wanted))
    if partial:
        return "Частичное", differences + candidate["issues"]
    return ("Совместимое" if differences else "Точное"), differences


def custom_profile(axes, environment, control):
    values = [v.strip() for v in environment.splitlines() if v.strip()]
    levels = [v.strip() for v in axes.splitlines() if v.strip()]
    if not values and not levels:
        raise ValueError("Укажите хотя бы одну ось или условие среды")
    return dict(code="Запрос", variant=", ".join(levels) or "Уточнить вариант", axes=levels,
                values=values, control=control, cls=None, issues=[], custom=True)


def fragments(wanted, options):
    def tokens(text):
        return {word.strip(".,()[]") for word in normalize(text).split()}

    known = [tokens(option) for option in options]
    return [value for value in wanted if not any(tokens(value) <= option for option in known)]


def compare_custom(reference, candidate):
    notes = ["Уточнить условие — " + v for v in fragments(reference["values"], candidate["values"])]
    notes.extend("Уточнить ось — " + v for v in fragments(reference["axes"], candidate["axes"]))
    if reference["control"] is not None and reference["control"] != candidate["control"]:
        notes.append("Различается контроль")
    score = len(notes)
    if candidate["cls"] != "A" or candidate["issues"]:
        notes.extend(candidate["issues"] or ["Неполная среда"])
    if notes:
        return "Частичное", notes, score
    match, differences = compare(dict(reference, cls="A"), candidate)
    if match != "Точное":
        return "Совместимое", candidate["values"] + candidate["axes"], score
    return match, differences, score


def search(path, reference, indicator, *, primary_only=False):
    if not indicator.strip():
        raise ValueError("Укажите показатель")
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN")
        cells = profiles(db)
        custom = isinstance(reference, dict)
        selected = reference if custom else cells[reference]
        scores = {}
        rows = []
        for r in db.execute(f"""
            SELECT o.*,t.label_ru,a.status,a.reason,a.do_not_repeat_if,{VALUE_KIND} AS kind_label
            FROM odses_observation o JOIN odses_ontology_term t
              ON t.batch=o.batch AND t.id=o.response_term_id
            LEFT JOIN odses_attainment_observation l ON l.batch=o.batch AND l.observation_id=o.id
            LEFT JOIN odses_attainment a ON a.batch=l.batch AND a.id=l.attainment_id
            WHERE o.value IS NOT NULL AND (?=0 OR o.value_kind='raw')
        """, (primary_only,)):
            if normalize(indicator.strip()) not in normalize(r["label_ru"] or r["response_term_id"]):
                continue
            key = r["batch"], r["design_cell_id"]
            candidate = cells[key]
            if custom:
                match, notes, scores[key] = compare_custom(selected, candidate)
            else:
                match, notes = compare(selected, candidate)
            effect = " · ".join(v for v in (r["status"], r["reason"], r["do_not_repeat_if"]) if v)
            if r["needs_review"]:
                notes.append("Наблюдение требует проверки")
                match = "Частичное"
            rows.append((match, candidate["code"], candidate["variant"], candidate["cls"],
                         r["label_ru"], r["value"], r["unit"], " / ".join(notes), effect,
                         r["cell_ref"], key[1], key[0], r["kind_label"]))
        rows.sort(key=lambda r: (("Точное", "Совместимое", "Частичное").index(r[0]),
                                 scores.get((r[-2], r[-3]), 0), r[1], r[2]))
        criteria = dict(primary_only=primary_only, substance=selected["variant"], environment=" / ".join(selected["values"])
                        or "Требует уточнения", indicator=indicator, reference=reference)
        snapshot = dict(scope="odses", observations=rows, sources=[], missing=[], profile=selected)
        uid = pair.uuid7()
        db.execute("INSERT INTO observation_search VALUES (?,?,?,?,?)",
                   (uid, datetime.now(timezone.utc).isoformat(), None, pair.dumps(criteria), pair.dumps(snapshot)))
        if not rows or selected.get("incoming"):
            db.execute("INSERT INTO assignment_draft(id,search_id,created) VALUES (?,?,?)",
                       (pair.uuid7(), uid, datetime.now(timezone.utc).isoformat()))
    return uid, rows


HISTORY = "ODSES · Поиск ССР"


def history(db):
    result = []
    for uid, criteria, snapshot in db.execute("""
        SELECT id,criteria,matches FROM observation_search
        WHERE json_extract(matches,'$.scope')='odses' ORDER BY recorded DESC
    """):
        data = json.loads(snapshot)
        request = json.loads(criteria)
        label = f"{data['profile']['code']} · {request['substance']} · {request['indicator']}"
        if request.get("primary_only"):
            label = "Только первичные · " + label
        rows = data["observations"] or [["Нет данных · черновик"] + [""] * (len(RESULTS)-1)]
        if data["profile"].get("incoming"):
            issued = db.execute("SELECT id FROM odses_order WHERE search_id=? LIMIT 1", (uid,)).fetchone()
            status = "Задание выдано" if issued else "Входящий запрос · черновик"
            rows = [[status] + [""] * (len(RESULTS)-1)] + data["observations"]
        for row in rows:
            if len(row) == len(RESULTS) - 1:
                row.append("Не указан")
            result.append((label, *row, uid))
    return ("Запрос", *RESULTS, "ID запроса"), result
