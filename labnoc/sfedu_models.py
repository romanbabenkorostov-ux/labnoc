"""Паспорта регрессий на неизменяемых выборках ЮФУ."""
from contextlib import closing
from datetime import datetime, timezone
import json
from math import isclose

from . import sfedu_analysis as analysis, sfedu_factors as factors, workspace_pair as pair

METHOD = "МНК · два фактора · исключение варианта · v1"


def calculate(node, response, predictors, nonnegative):
    groups = factors.series(analysis.snapshot(node))
    if any(key not in groups for key in (response, *predictors)):
        raise ValueError("Показатель отсутствует в сохранённой выборке")
    notes, cases, forecasts = factors.evaluate(groups, response, predictors, nonnegative=nonnegative)
    if not forecasts:
        raise ValueError(dict(notes)["Проверка недоступна"])
    return dict(method=METHOD, selection=pair.digest(node.selection.encode()),
                response=response, predictors=predictors, nonnegative=nonnegative,
                notes=notes, cases=cases, forecasts=forecasts)


def save(path, digest, node, response, predictors, nonnegative, author, assumptions, previous=None):
    if not author.strip() or not assumptions.strip():
        raise ValueError("Укажите автора, методики или ограничения исходных данных")
    result = calculate(node, response, predictors, nonnegative)
    uid = pair.uuid7()
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        nodes, links = analysis.graph(db, digest)
        if nodes.get(node.uid) != node:
            raise ValueError("Выборка не соответствует архиву")
        if previous and not db.execute("SELECT 1 FROM sfedu_models WHERE id=? AND sample=?",
                                       (previous, node.uid)).fetchone():
            raise ValueError("Предыдущая версия из другой выборки")
        hypotheses = [(src, nodes[src].title, kind) for (src, dst), (kind, _) in links.items()
                      if dst == node.uid and kind != analysis.REMOVE]
        result.update(archive=digest, hypotheses=hypotheses, assumptions=assumptions.strip())
        db.execute("INSERT INTO sfedu_models VALUES (?,?,?,?,?,?)",
                   (uid, node.uid, previous, author.strip(), datetime.now(timezone.utc).isoformat(),
                    pair.dumps(result)))
    return uid


def registry(path, digest):
    with closing(pair.connect(path, True)) as db:
        rows = db.execute("""SELECT m.id,m.sample,m.previous,m.author,m.recorded,m.passport
                             FROM sfedu_models m JOIN sfedu_analysis a ON a.id=m.sample
                             WHERE a.archive=? ORDER BY m.recorded DESC,m.id DESC""", (digest,))
        result = {}
        for uid, sample, previous, author, recorded, raw in rows:
            data = json.loads(raw)
            if data["archive"] != digest:
                raise ValueError("Паспорт относится к другому архиву")
            result[uid] = dict(data, uid=uid, sample=sample, previous=previous,
                               author=author, recorded=recorded)
        return result


def reproduce(node, data):
    if data["sample"] != node.uid or data["method"] != METHOD:
        raise ValueError("Другая выборка или версия алгоритма")
    current = calculate(node, tuple(data["response"]), [tuple(p) for p in data["predictors"]],
                        data["nonnegative"])
    # Версии Python по-разному округляют корреляции в последних разрядах.
    for key in ("notes", "forecasts"):
        expected, saved = current.pop(key), data[key]
        if len(expected) != len(saved):
            raise ValueError("Изменилось число строк расчёта")
        for row, original in zip(expected, saved):
            if len(row) != len(original) or any(
                    not isclose(a, b, rel_tol=1e-12, abs_tol=1e-12)
                    if isinstance(a, float) and isinstance(b, float) else a != b
                    for a, b in zip(row, original)):
                raise ValueError("Расчёт расходится с сохранённой версией")
    if any(json.loads(pair.dumps(value)) != data[key] for key, value in current.items()):
        raise ValueError("Изменились исходные данные модели")


def compare(first, second):
    if first["archive"] != second["archive"] or first["response"] != second["response"]:
        raise ValueError("Разные архивы, отклики или единицы измерения")
    if first["method"] != second["method"] or first["nonnegative"] != second["nonnegative"]:
        raise ValueError("Разные правила проверки модели")
    def control(data):
        return sorted((r[0], r[1], r[2], r[3], r[6]) for r in data["cases"])
    if control(first) != control(second):
        raise ValueError("Не совпадают единицы опыта, варианты, годы или исходные значения Y")
    a, b = dict(first["notes"]), dict(second["notes"])
    return [(key, a[key], b[key]) for key in ("MAE модели", "RMSE модели", "MAE среднего",
                                             "Отрицательных прогнозов", "Решение")]
