"""Сопоставление зафиксированного выпуска и проекта по исходным ключам ODSES."""
from . import odses_conclusion, odses_matrix, odses_review, odses_team
from .result_value import describe_result


def inputs(data):
    return {row["result:row"]["id"]: (item, row)
            for item in data["items"] for row in item["receipt"]["observations"]}


def source(item, row):
    return (f"{item['filename']} · {row['locations'][0]['cell']} · "
            f"{item['receipt']['sources'][0]['sha256']}")


def value(row):
    if row["value"] is None:
        return "Пропуск"
    return f"{row['value']} {row['unit']}"


def author(item):
    version, outcome, text, name, stamp = item["conclusion"][:5]
    return f"v{version} · {name} · {stamp} · {outcome}\n{text}"


def describe(old, new):
    before, after = inputs(old), inputs(new)
    lines = []
    compared = set()
    for key in dict.fromkeys([*before, *after]):
        item, row = before.get(key) or after[key]
        title = (f"{item['plan']['project']} · {row['indicator']} · {row['result:variant']} · "
                 f"проба {row['result:sample']} · параллель {row['result:parallel']}\n{key}")
        if key not in before or key not in after:
            action = "Добавлена" if key in after else "Исключена"
            lines.append(f"{action} строка · {title}\n{value(row)} · {row['reason'] or ''}\n"
                         f"{source(item, row)}\nВывод · {author(item)}")
            continue
        other, current = after[key]
        a, b = tuple(item["conclusion"]), tuple(other["conclusion"])
        changes = []
        if row["value"] != current["value"] or row["unit"] != current["unit"]:
            changes.append(f"Измерение · {value(row)} → {value(current)}")
            if "numeric" in (row["result:kind"], current["result:kind"]):
                changes.append("Проверьте точку диаграммы и подпись измерения.")
            for label, entry, obs in (("Было", item, row), ("Проект", other, current)):
                if "matrix" in entry["plan"] and obs["result:kind"] == "numeric":
                    changes.append(label + " · " + odses_matrix.phrase(
                        entry["plan"], obs["result:variant"], obs["value"]))
        if row["reason"] != current["reason"]:
            changes.append(f"Пояснение · {row['reason'] or '—'} → {current['reason'] or '—'}")
        if row["result:reviews"] != current["result:reviews"]:
            for label, r in (("Было", row), ("Проект", current)):
                review = r["result:reviews"]
                text = "нет решения"
                if review:
                    last = review[-1]
                    text = (f"v{last['result:version']} · {odses_review.STATUSES[last['result:status']]} · "
                            f"{odses_review.OUTCOMES[last['result:outcome']]} · {last['reason']}")
                changes.append(f"Оценка эксперта · {label} · {text}")
        group = (item["receipt"]["sources"][0]["sha256"], other["receipt"]["sources"][0]["sha256"])
        if changes:
            lines.append("\n".join([title, *changes, "Было · " + source(item, row),
                                    "Проект · " + source(other, current)]))
        if group in compared:
            continue
        compared.add(group)
        details = []
        before_facts, after_facts = ({r["environment"]: r for r in e["receipt"]["result:conditions"]}
                                     for e in (item, other))
        for label, facts, opposite in (("Было", before_facts, after_facts), ("Проект", after_facts, before_facts)):
            for name, fact in facts.items():
                if fact != opposite.get(name):
                    actual = fact["result:actual"]
                    details.append(f"{label} · {fact['environment']} · {actual if actual is not None else 'пропуск'}"
                                   f" · {fact['reason'] or ''}")
        if a[5:] != b[5:]:
            details.extend(["Сравнение и формулы", "Было · " + (a[6] or "без сравнения"),
                            "Проект · " + (b[6] or "без сравнения")])
            options = odses_conclusion.comparison_rows(other["receipt"])
            if a[5] in options and a[5] != b[5] and options.keys() == odses_conclusion.comparison_rows(item["receipt"]).keys():
                details.append("При прежней базе · " + odses_conclusion.compare(options, a[5])[1])
        if details or a != b or group[0] != group[1]:
            details.extend(["Вывод в выпуске · " + author(item), "Вывод в проекте · " + author(other)])
            lines.append("\n".join([f"{item['plan']['project']} · {row['indicator']} · {item['filename']}",
                                    *details]))
    synthesis = "Синтез результатов"
    if lines and old["fields"][synthesis] == new["fields"][synthesis]:
        lines.append("Проверьте прежний текст синтеза · " + old["fields"][synthesis])
    for field in dict.fromkeys([*old["fields"], *new["fields"]]):
        left, right = old["fields"].get(field), new["fields"].get(field)
        if left != right:
            lines.append(f"{field}\nБыло · {left or '—'}\nПроект · {right or '—'}")
    return "\n\n".join(lines) or "Изменений измерений, выводов и паспорта нет."


def pending(db, old):
    """Проверяем прежние строки до появления нового вывода."""
    lines = []
    states = {}
    for item in old["items"]:
        doc = item["receipt"]
        rows = []
        changed = False
        complete = True
        uid = doc["result:order"]["id"].removeprefix("urn:uuid:")
        root = item["plan"].get("assignment", {}).get("root", uid)
        if not db.execute("SELECT 1 FROM odses_order WHERE id=?", (root,)).fetchone():
            lines.append(f"{item['filename']} · В рабочей базе нет общего задания.")
            continue
        if root not in states:
            states[root] = odses_team.state(db, root)
        for row in doc["observations"]:
            key = row["result:row"]["id"].removeprefix("urn:uuid:")
            state = states[root].get(key)
            label = f"{item['filename']} · {row['locations'][0]['cell']} · {row['result:variant']}"
            if not state or not state["versions"]:
                lines.append(label + " · Нет рабочего возврата.")
                complete = False
                continue
            chosen = state["selected"]
            if chosen:
                actual = state["versions"][chosen][0]["value"]
                changed |= actual != row["value"] and (row["result:kind"] == "numeric" or type(actual) in (float, int))
                rows.append({**row, "value": actual, **describe_result(actual)})
            else:
                complete = False
            if any(r["receipt"] == doc["sources"][0]["sha256"] for r in state["versions"].get(chosen, [])):
                continue
            lines.append(f"{label} · В выпуске {value(row)} · " +
                         ("Выбрана другая версия" if chosen else "Нужна сверка"))
            for token, versions in state["versions"].items():
                if chosen and token != chosen:
                    continue
                for r in versions:
                    text = r["value"] if r["value"] is not None else "Пропуск"
                    lines.append(f"{text} · {r['note'] or '—'} · {r['filename']} · {r['cell']} · {r['receipt']}")
        if changed:
            lines.append("Проверьте диаграмму и вывод · " + author(item))
            baseline, statement = item["conclusion"][5:]
            if baseline:
                lines.append("Прежнее сравнение · " + statement)
                options = odses_conclusion.comparison_rows({"observations": rows})
                if complete and baseline in options:
                    lines.append("Предварительно по согласованным строкам · " +
                                 odses_conclusion.compare(options, baseline)[1])
                else:
                    lines.append("Для нового сравнения недостаточно согласованных чисел.")
    return "\n".join(lines)
