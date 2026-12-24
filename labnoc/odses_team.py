"""Подзадания и сверка версий по исходным ключам ODSES."""
from contextlib import closing
from datetime import datetime, timezone
import json

from . import odses_exchange as exchange, workspace_pair as pair
from .experiment_identity import is_uuid7


def participant(name, uid):
    if not name.strip() or len(name) > 32767 or not is_uuid7(uid):
        raise ValueError("Укажите участника и его UUIDv7.")
    return uid


def participants(db):
    return dict(db.execute("""SELECT json_extract(plan,'$.assignment.person'),json_extract(plan,'$.executor')
        FROM odses_order WHERE json_type(plan,'$.assignment') IS NOT NULL
        UNION SELECT author_id,author FROM odses_resolution"""))


def identify(db, name, uid):
    uid = participant(name, uid)
    if participants(db).get(uid, name) != name:
        raise ValueError("Этот UUID уже принадлежит другому участнику.")
    return uid


def order(db, uid):
    row = db.execute("SELECT plan FROM odses_order WHERE id=?", (uid,)).fetchone()
    if not row:
        raise ValueError("Задание не найдено.")
    return json.loads(row[0])


def assign(path, root, keys, name, person, role, folder):
    with closing(pair.connect(path, True)) as db:
        plan = order(db, root)
        person = identify(db, name.strip(), person)
    if "assignment" in plan or not role.strip() or len(role) > 32767:
        raise ValueError("Выберите общее задание и укажите роль.")
    rows = [r for r in exchange.plan_rows(root, plan) if r[0] in keys]
    if not rows or len(rows) != len(keys):
        raise ValueError("Отметьте строки общего задания.")
    variants = dict.fromkeys(r[1] for r in rows)
    plan.pop("selection", None)
    plan.update(executor=name.strip(), variants="\n".join(variants),
                control=plan["control"] if plan["control"] in variants else "",
                assignment=dict(root=root, rows=rows, person=person, role=role.strip()))
    return exchange.issue_plan(path, plan, folder)


def check_assignment(root, plan, child):
    part = child["assignment"]
    if "assignment" in plan or part["root"] != root or any(
            child.get(k) != plan.get(k) for k in set(plan) | set(child)
            if k not in ("assignment", "variants", "executor", "control", "selection")):
        raise ValueError("Условия подзадания расходятся с общим заданием.")
    expected = {r[0]: r for r in exchange.plan_rows(root, plan)}
    if any(expected.get(r[0]) != r for r in part["rows"]):
        raise ValueError("Подзадание расходится с исходными строками.")


def version_id(row, facts):
    def number(x):
        return int(x) if isinstance(x, float) and x.is_integer() else x
    conditions = [(k, *map(number, values)) for k, values in sorted(facts.items())]
    return pair.digest(pair.dumps([number(json.loads(row["value"])), row["note"], conditions]).encode())


def preview(db, uid, plan, facts, rows):
    root = plan.get("assignment", {}).get("root", uid)
    if not db.execute("SELECT 1 FROM odses_order WHERE id=?", (root,)).fetchone():
        root = uid
    known = {}
    for raw, data in db.execute("""SELECT r.actual,r.results FROM odses_receipt r
            JOIN odses_order o ON o.id=r.order_id
            WHERE o.id=? OR json_extract(o.plan,'$.assignment.root')=?""", (root, root)):
        conditions = json.loads(raw)
        for row in json.loads(data):
            known.setdefault(row["key"], set()).add(version_id(row, conditions))
    added = same = changed = 0
    for row in rows:
        if row["key"] not in known:
            added += 1
        elif version_id(row, facts) in known[row["key"]]:
            same += 1
        else:
            changed += 1
    return f"Новых строк — {added}. Совпадает — {same}. На сверку — {changed}."


def state(db, root):
    plan = order(db, root)
    if "assignment" in plan:
        raise ValueError("Откройте общее задание для сверки.")
    result = {r[0]: dict(row=r, assigned=[], versions={}, history=[])
              for r in exchange.plan_rows(root, plan)}
    for uid, raw, issued in db.execute("""SELECT id,plan,issued FROM odses_order
            WHERE id=? OR json_extract(plan,'$.assignment.root')=? ORDER BY id""", (root, root)):
        child = json.loads(raw)
        if uid != root:
            check_assignment(root, plan, child)
            for row in child["assignment"]["rows"]:
                part = child["assignment"]
                result[row[0]]["assigned"].append((child["executor"], part["role"], part["person"], issued, uid))
        for digest, actual, rows, received, filename in db.execute(
                "SELECT digest,actual,results,received,filename FROM odses_receipt WHERE order_id=? ORDER BY digest",
                (uid,)):
            facts = json.loads(actual)
            for r in json.loads(rows):
                value = json.loads(r["value"])
                token = version_id(r, facts)
                version = result[r["key"]]["versions"].setdefault(token, [])
                version.append(dict(value=value, note=r["note"], facts=facts, receipt=digest, cell=f"D{r['n']}",
                                    name=child["executor"], assignment=child.get("assignment"),
                                    received=received, filename=filename))
    for row in db.execute("""SELECT row_key,id,candidates,chosen,author,reason,recorded,previous,author_id
                            FROM odses_resolution WHERE root=? ORDER BY recorded,id""", (root,)):
        result[row[0]]["history"].append(row[1:])
    for item in result.values():
        versions = item["versions"]
        history = item["history"]
        superseded = {uid for r in history for uid in json.loads(r[6])}
        heads = [r for r in history if r[0] not in superseded]
        item["heads"] = sorted(r[0] for r in heads)
        item["candidates"] = sorted(versions)
        item["selected"] = next(iter(versions)) if len(versions) == 1 else None
        if len(heads) == 1 and json.loads(heads[0][1]) == item["candidates"]:
            item["selected"] = heads[0][2]
    return result


def resolve(path, root, key, seen, chosen, author, person, reason):
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        person = identify(db, author.strip(), person)
        current = state(db, root)[key]
        if any(seen[field] != current[field] for field in ("candidates", "heads")):
            raise ValueError("Состав версий изменился. Откройте сверку снова.")
        if len(current["versions"]) < 2 or chosen not in current["versions"] or not reason.strip():
            raise ValueError("Выберите версию и укажите основание решения.")
        db.execute("INSERT INTO odses_resolution VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (pair.uuid7(), root, key, pair.dumps(current["candidates"]), chosen,
                    person, author.strip(), reason.strip(), datetime.now(timezone.utc).isoformat(),
                    pair.dumps(current["heads"])))
