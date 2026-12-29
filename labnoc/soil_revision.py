"""Сверка возврата ODSES с неизменяемой выборкой ЮФУ."""
from contextlib import closing
from datetime import datetime, timezone
import json
from statistics import mean

from . import lab_summaries, odses_exchange, sfedu_analysis as analysis, sfedu_archive
from . import sfedu_factors as factors, sfedu_models as models, workspace_pair as pair


def returns(db, fields):
    for uid, raw in db.execute("SELECT id,plan FROM odses_order ORDER BY issued DESC"):
        plan = json.loads(raw)
        if not all(plan.get(k) == fields[k] for k in
                   ("questions", "variants", "indicator", "unit", "environment", "plots", "parallels", "control")):
            continue
        row = db.execute("""SELECT digest,filename,results,actual FROM odses_receipt
                            WHERE order_id=? ORDER BY received DESC,digest DESC LIMIT 1""", (uid,)).fetchone()
        if row:
            yield uid, plan, row


def revise(db, records, original, fields, uid, receipt):
    match = next((r for r in returns(db, fields) if r[0] == uid and r[2][0] == receipt), None)
    if not match:
        raise ValueError("Нет актуального возврата с указанными условиями. Откройте сверку заново.")
    _, plan, (_, filename, raw, actual) = match
    if not plan.get("method", "").strip():
        raise ValueError("В задании не указана методика.")
    _, groups = lab_summaries.design(db, uid)
    values = odses_exchange.row_values(json.loads(raw))
    result = dict(original)
    lines = []
    for key, r in original.items():
        if records.get(key) != r or r[8] == analysis.CONFLICT:
            raise ValueError("Исходная выборка изменилась или содержит конфликт. Проверьте связи.")
    for key, r in original.items():
        if (r[4] not in groups or r[0] != plan["indicator"] or r[2] != plan["unit"]
                or f"{r[9]} · {r[3]} · {r[5]}" != plan["environment"]
                or "среднее трёх (n1)" not in r[7]):
            continue
        if f"{r[4]} — {r[10]}" not in plan["questions"].split(". ")[-1].split(", "):
            raise ValueError("Адрес среднего не совпадает с заданием.")
        if set(groups[r[4]]) != {1, 2, 3} or not factors.numeric(r[1]):
            raise ValueError("Нужны три исходные повторности и числовое среднее.")
        del result[key]
        xs = []
        for n in range(1, 4):
            rep = f"n{n}"
            code = groups[r[4]][n]
            decision = db.execute("""SELECT status,check_outcome FROM odses_result_review
                WHERE receipt=? AND row_key=? ORDER BY version DESC LIMIT 1""", (receipt, code)).fetchone()
            x = values[code][0]
            if (decision and tuple(decision) != ("valid", "expert_confirmed")) or not factors.numeric(x) or x < 0:
                raise ValueError(f"{r[4]} / {rep}. Проверьте значение и решение эксперта.")
            units = {v[8] for v in records.values() if v[9] == r[9] and v[3:5] == r[3:5]
                     and v[6] == rep and factors.unit_key(v)}
            if len(units) != 1:
                raise ValueError(f"{r[4]} / {rep}. Не определён однозначный шифр сосуда или делянки.")
            unit, = units
            if any(v[0] == r[0] and v[3:6] == r[3:6] and v[8] == unit and v[9] == r[9] for v in result.values()):
                raise ValueError("Повторность уже присутствует в выборке.")
            addr = r[10] + "/" + rep
            result[key[0], key[1], addr] = (r[0], x, *r[2:6], rep, "Первичное · ODSES", unit,
                r[9], addr, r[11], "", f"ODSES · {receipt} · {code} · {filename}")
            xs.append(x)
        lines.append((r[4], r[10], r[1], *xs, round(mean(xs), 9), round(mean(xs)-r[1], 9)))
    if not lines:
        raise ValueError("В выборке нет соответствующих средних.")
    return result, lines, plan["method"], json.loads(actual)


def preview_models(path, digest, old, updated):
    rows = []
    for uid, saved in models.registry(path, digest).items():
        if saved["sample"] != old.uid:
            continue
        try:
            models.reproduce(old, saved)
            new = models.calculate(updated, tuple(saved["response"]), [tuple(p) for p in saved["predictors"]],
                                   saved["nonnegative"], saved.get("options"))
            before, after = dict(saved["notes"]), dict(new["notes"])
            rows.append((uid, "Наблюдений", len(saved["cases"]), len(new["cases"])))
            for name in ("MAE модели", "RMSE модели", "Решение"):
                rows.append((uid, name, before.get(name), after.get(name)))
            try:
                models.compare(saved, dict(json.loads(pair.dumps(new)), archive=digest))
            except ValueError as exc:
                rows.append((uid, "Сравнение ограничено", str(exc), "Ошибки напрямую не сравнивать"))
        except ValueError as exc:
            rows.append((uid, "Расчёт недоступен", str(exc), "Пересмотреть состав выборки"))
    return rows


def save(path, data, old, fields, uid, receipt, checked, author, reason):
    if not author.strip() or not reason.strip():
        raise ValueError("Укажите автора и основание сверки шифров и методики.")
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        nodes, _ = analysis.graph(db, data.digest)
        if nodes.get(old.uid) != old:
            raise ValueError("Исходная выборка недоступна.")
        records = analysis.rows(data, sfedu_archive.history(db, data.digest))
        result, _, method, _ = revise(db, records, analysis.snapshot(old), fields, uid, receipt)
        selection = pair.dumps(list(result.items()))
        if selection != checked:
            raise ValueError("Состав изменился после проверки.")
        prefix = f"Уточнение {old.uid} · задание {uid} · возврат {receipt} · "
        for node in nodes.values():
            if node.criteria.startswith(prefix) and node.selection == selection:
                return node.uid
        key = pair.uuid7()
        db.execute("INSERT INTO sfedu_analysis VALUES (?,?,?,?,?,?,?)", (
            key, data.digest, "Уточнение · " + old.title, author.strip(), datetime.now(timezone.utc).isoformat(),
            prefix + method + " · " + reason.strip(), selection))
        return key
