"""Проверка зафиксированных коэффициентов на другой выборке того же архива."""
from contextlib import closing
from datetime import datetime, timezone
from math import sqrt
from statistics import mean

from . import sfedu_analysis as analysis, sfedu_archive as archive, sfedu_factors as factors
from . import sfedu_models as models, workspace_pair as pair

HEADERS = ("Единица", "Год", "Вариант", "Факт", "Прогноз", "Среднее обучения", "Прошлый Y",
           "|Ошибка модели|", "|Ошибка среднего|", "|Ошибка прошлого Y|", "X вне диапазона")


def check(source, data, target):
    if source.uid == target.uid or not target.selection:
        raise ValueError("Выберите другую сохранённую выборку.")
    models.reproduce(source, data)
    stats = dict(data["notes"])
    size = stats.get("Факторов в итоговой модели", len(data["predictors"]))
    keys = [tuple(k) for k in (data["response"], *data["predictors"][:size])]
    old = factors.series(analysis.snapshot(source))
    new = factors.series(analysis.snapshot(target))
    training = data["cases"]
    prior = {r[0]: r for r in training}
    target_keys = []
    for key in keys:
        materials = {r[5] for r in old[key].values() if r[8] in prior}
        choices = [k for k in new if k[2:] == key[2:] and {r[5] for r in new[k].values()} == materials]
        if len(choices) != 1 or len(materials) != 1 or key[3] in ("", "Уточнить", None):
            raise ValueError(f"Проверьте показатель, материал и единицы измерения — {key[2]}.")
        target_keys.append(choices[0])
    if len(set(target_keys)) != len(keys):
        raise ValueError("Одно измерение соответствует нескольким переменным.")
    _, cases, matched, common = factors.matched_rows(new, target_keys)
    if not cases:
        raise ValueError("Нет полных наблюдений в проверочной выборке.")
    issue = factors.sample_issue(matched, common)
    if issue:
        raise ValueError(issue[1])
    if len({r[1] for r in cases}) != 1 or cases[0][0].split(" · ")[0] != training[0][0].split(" · ")[0]:
        raise ValueError("Нужен один сезон и тот же тип единицы опыта.")
    start, end = training[0][1], cases[0][1]
    same = [a[:2] == b[:2] for a, b in zip(keys, target_keys)]
    seasonal = all(same)
    complete = len(cases)
    excluded = []
    if seasonal:
        if not (type(start) is int and type(end) is int and end > start):
            raise ValueError("Для того же опыта нужен более поздний известный год.")
        if any(r[0] not in prior or prior[r[0]][2] != r[2] for r in cases):
            raise ValueError("Не совпадают шифры физических единиц или варианты обработки.")
        if any(set(old[k]).intersection(new[k]) for k in keys):
            raise ValueError("В двух сезонах использованы одни и те же исходные ячейки.")
        mode = f"Повторные измерения · {start} → {end}"
    else:
        if any(same):
            raise ValueError("Совпадает только часть исходных листов. Проверьте происхождение измерений.")
        if type(start) is int and type(end) is int and end < start:
            raise ValueError("Нельзя проверять перенос на более раннем сезоне.")
        controls = {tuple(r[3:4+size]) for r in training if r[2] == "К"}
        common_control = any(r[2] == "К" and r[3:4+size] in controls for r in cases)
        kept = []
        for r in cases:
            if r[0] in prior or (r[2] == "К" and common_control):
                excluded.append((*r[:4], "Общий шифр или пересечение контрольных измерений"))
            else:
                kept.append(r)
        cases = kept
        mode = f"Другой опыт · {keys[0][1]} → {target_keys[0][1]}"
    if not cases:
        raise ValueError("После исключения пересечений не осталось наблюдений.")
    baseline = mean(r[3] for r in training)
    bounds = [(min(col), max(col)) for col in zip(*(r[4:4+size] for r in training))]
    predictions = []
    for row in cases:
        code, year, variant, y = row[:4]
        prev = prior[code][3] if seasonal else None
        xs = row[4:4+size]
        pred = stats["Свободный член"] + sum(stats[f"Коэффициент X{i}"]*x for i, x in enumerate(xs, 1))
        outside = ", ".join(f"X{i}" for i, (x, (lo, hi)) in enumerate(zip(xs, bounds), 1) if not lo <= x <= hi)
        predictions.append((code, year, variant, y, pred, baseline, prev, abs(y-pred), abs(y-baseline),
                            abs(y-prev) if seasonal else None, outside, *row[4:]))
    mae, base = (mean(r[i] for r in predictions) for i in (7, 8))
    persistence = mean(r[9] for r in predictions) if seasonal else None
    negatives = sum(r[4] < 0 for r in predictions)
    variants = len({r[2] for r in predictions})
    decision = "Поддерживает"
    if variants < 2:
        decision = "Недостаточно данных"
    elif mae >= base or (seasonal and mae >= persistence) or (data["nonnegative"] and negatives):
        decision = "Противоречит"
    criterion = "MAE ниже ошибки среднего обучения"
    if seasonal:
        criterion += " и ошибки прошлого Y той же единицы"
    if data["nonnegative"]:
        criterion += ", все прогнозы неотрицательны"
    notes = [("Проверка", mode), ("ID модели", data["uid"]), ("Архив", data["archive"]),
             ("Обучение", source.title), ("ID обучения", source.uid), ("Проверка на выборке", target.title),
             ("ID проверки", target.uid), ("Отклик", " · ".join(keys[0][2:])),
             ("Критерий", criterion), ("Решение", decision), ("Исходная проверка", stats["Решение"]),
             ("Единиц обучения", len(training)), ("Строк Y до отбора", len(new[target_keys[0]])),
             ("Полных записей", complete),
             ("Проверено", len(cases)), ("Вариантов", variants), ("Исключено пересечений", len(excluded)),
             ("MAE модели", mae), ("MAE среднего", base), ("MAE прошлого Y", persistence),
             ("RMSE модели", sqrt(mean(r[7]**2 for r in predictions))), ("Отрицательных прогнозов", negatives),
             ("Вне диапазона X", sum(bool(r[10]) for r in predictions)),
             ("Ограничение", "Повторные измерения не подтверждают перенос на новый участок." if seasonal else
              f"Годы: {start} → {end}. Разные листы и шифры не гарантируют независимости опытов.")]
    notes.append(("Свободный член", stats["Свободный член"]))
    for i, key in enumerate(keys[1:], 1):
        notes.extend([(f"X{i}", " · ".join(key[2:])), (f"Коэффициент X{i}", stats[f"Коэффициент X{i}"])])
    return notes, predictions, excluded


def headers(data):
    count = dict(data["notes"]).get("Факторов в итоговой модели", len(data["predictors"]))
    names = [f"X{i+1}" for i in range(count)]
    return (*HEADERS, *names, "Адрес Y", *("Адрес "+name for name in names))


def export(path, data, target, report):
    notes, predictions, excluded = report
    analysis.export(path, data["archive"], target, [
        ("Итоги", ("Проверка переноса", "Значение"), notes),
        ("Прогнозы", headers(data), predictions),
        ("Исключения", (*HEADERS[:4], "Причина"), excluded)])


def save(path, digest, uid, target_id, author):
    data = models.registry(path, digest)[uid]
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        nodes, links = analysis.graph(db, digest)
        source, target = nodes[data["sample"]], nodes[target_id]
        notes, _, _ = check(source, data, target)
        info = dict(notes)
        title = f"Перенос · {info['Отклик']} · {info['Проверка']} · {uid[-8:]}"
        criteria = f"{info['Критерий']}. Модель {uid}. {info['Ограничение']}"
        for node in nodes.values():
            if (not node.selection and node.criteria == criteria and node.author == author.strip()
                    and (node.uid, target_id) in links):
                return node.uid
        hypothesis = pair.uuid7()
        db.execute("INSERT INTO sfedu_analysis VALUES (?,?,?,?,?,?,NULL)",
                   (hypothesis, digest, title, author.strip(), datetime.now(timezone.utc).isoformat(), criteria))
        for node, decision, reason in (
                (source, "Недостаточно данных", "Обучающая выборка сама по себе не проверяет перенос."),
                (target, info["Решение"], "\n".join(f"{k} — {v}" for k, v in notes if v is not None))):
            archive.record_review(db, digest, pair.dumps(["Граф", hypothesis, node.uid]), [], author, decision, reason)
    return hypothesis
