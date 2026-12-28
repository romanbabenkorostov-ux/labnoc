"""Описательный факторный анализ зафиксированных выборок ЮФУ."""
from collections import Counter, defaultdict
from itertools import product
from math import fsum, isfinite
from statistics import correlation, mean, stdev
from typing import NamedTuple

from . import sfedu_analysis as model

AXES = (4, 3, 5)  # вариант, год, материал
HEADERS = ("Вариант", "Год", "Материал", "Чисел", "Шифров единиц", "Среднее", "SD записей",
           "Δ к базовому варианту", "Δ, %", "Вариант × год", "Вариант × материал",
           "Год × материал", "Вариант × год × материал", "Адреса")
COVERAGE = ("Показатель", "Лист", "Единица", "Чисел", "Без шифра единицы",
            "Неоднозначных ключей", "Совпадений с откликом")


class Report(NamedTuple):
    title: str
    reference: tuple
    groups: list
    checks: list
    coverage: list
    keys: list


def numeric(value):
    return type(value) in (float, int) and isfinite(value)


def series(records):
    groups = defaultdict(dict)
    for key, row in records.items():
        groups[row[11], row[9], row[0], row[2]][key] = row
    return groups


def levels(rows):
    return [sorted({r[i] for r in rows.values()}, key=str) for i in AXES]


def unit_key(row):
    # Один и тот же n1 встречается в независимых опытах.
    if "среднее трёх (n1)" in row[7] or "расхождение общего контроля" in row[7]:
        return None
    if not row[8].startswith(("Делянка · ", "Сосуд · ")) or not row[13]:
        return None
    return row[8], row[3], row[4]


def coverage(groups, response):
    counts = {}
    for key, rows in groups.items():
        counts[key] = Counter(unit_key(r) for r in rows.values() if numeric(r[1]))
    def unique(key):
        return {k for k, n in counts[key].items() if k and k[1] and k[2] and n == 1}
    base = unique(response)
    return [(key[2], key[1], key[3], sum(c.values()), c[None],
             sum(n > 1 for k, n in c.items() if k), len(base & unique(key)))
            for key, c in counts.items()]


def matched_rows(groups, series_keys):
    matched = []
    notes = []
    for key in series_keys:
        candidates = defaultdict(list)
        for r in groups[key].values():
            if unit_key(r) and r[3] and r[4]:
                candidates[unit_key(r)].append(r)
        valid = {k: rs[0] for k, rs in candidates.items() if len(rs) == 1 and numeric(rs[0][1])
                 and not rs[0][12] and "NPK" not in rs[0][7]}
        matched.append(valid)
        notes.append((key[2] + " · " + key[1], f"{len(valid)} однозначных записей из {len(groups[key])}"))
    common = sorted(set(matched[0]).intersection(*matched[1:]))
    cases = [(*k, *(m[k][1] for m in matched), *(m[k][10] for m in matched)) for k in common]
    notes.append(("Полных совпадений", len(cases)))
    return notes, cases, matched, common


def regression(groups, response, predictors):
    """Расчёт паспортов первой версии."""
    series_keys = (response, *predictors)
    if len(predictors) != 2 or len(set(series_keys)) != 3:
        return [("Выбор", "Выберите два разных показателя, отличных от отклика.")], []
    notes, cases, matched, common = matched_rows(groups, series_keys)
    if len(cases) <= 3:
        notes.append(("Расчёт недоступен", "Для трёх параметров нужна хотя бы одна остаточная степень свободы. "
                      "Проверьте шифры, годы, варианты и отберите по одному материалу на показатель."))
        return notes, cases
    issue = sample_issue(matched, common)
    if issue:
        return notes + [issue], cases
    if any(key[3] in ("", "Уточнить", None) for key in series_keys):
        notes.append(("Единицы измерения", "Есть неподтверждённые единицы измерения. Коэффициенты приведены в шкалах источников."))
    return notes + _fit(cases), cases


def sample_issue(matched, common):
    if len({k[0] for k in common}) != len(common):
        return "Повторные наблюдения", "Оставьте один срок и вариант на каждую единицу."
    if len({k[0].split(" · ")[0] for k in common}) > 1:
        return "Разный масштаб", "Отберите сосуды или делянки отдельно."
    if any(len({m[k][5] for k in common}) != 1 for m in matched):
        return "Разные материалы", "Выберите один материал для каждого показателя."


def _fit(cases):
    y, x1, x2 = ([row[i] for row in cases] for i in (3, 4, 5))
    if any(not stdev(col) for col in (y, x1, x2)):
        return [("Нет изменчивости", "Отклик или фактор постоянен. Проверьте диапазон значений.")]
    r = correlation(x1, x2)
    denom = 1 - r*r
    if denom < 1e-10:
        return [("Зависимые факторы", "Выберите показатели без линейной зависимости.")]
    a, b = correlation(y, x1), correlation(y, x2)
    b1 = (a - r*b) / denom * stdev(y) / stdev(x1)
    b2 = (b - r*a) / denom * stdev(y) / stdev(x2)
    y_mean = mean(y)
    b0 = y_mean - b1*mean(x1) - b2*mean(x2)
    sse = fsum((v - (b0 + b1*u + b2*w))**2 for v, u, w in zip(y, x1, x2))
    r2 = 1 - sse / fsum((v - y_mean)**2 for v in y)
    return [("Свободный член", b0), ("Коэффициент X1", b1), ("Коэффициент X2", b2),
            ("R² внутри выборки", r2), ("Корреляция X1 и X2", r),
            ("Остаточные степени свободы", len(cases) - 3),
            ("Интерпретация", "Описательная связь в исходных шкалах. Проверьте единицы измерения, методы и "
             "независимость. R² не оценивает точность на новом участке.")]


def evaluate(groups, response, predictors, *, nonnegative):
    """Проверка с исключением целых вариантов на тех же полных тройках."""
    notes, cases = regression(groups, response, predictors)

    def unavailable(reason):
        return notes + [("Проверка недоступна", reason)], cases, []

    if "R² внутри выборки" not in dict(notes):
        return unavailable(notes[-1][1])
    if len({r[1] for r in cases}) != 1:
        return unavailable("Оставьте один год.")
    variants = sorted({r[2] for r in cases})
    if len(variants) < 2:
        return unavailable("Нужны разные варианты опыта.")
    results = []
    for variant in variants:
        train = [r for r in cases if r[2] != variant]
        if len(train) <= 3:
            return unavailable(f"Без варианта «{variant}» осталось менее четырёх единиц.")
        fit = dict(_fit(train))
        if "Свободный член" not in fit:
            return unavailable(f"Без варианта «{variant}» — {next(iter(fit))}.")
        baseline = mean(r[3] for r in train)
        for code, year, v, y, x1, x2, *_ in cases:
            if v == variant:
                pred = fit["Свободный член"] + fit["Коэффициент X1"]*x1 + fit["Коэффициент X2"]*x2
                results.append((code, year, v, y, pred, baseline, abs(y-pred), abs(y-baseline)))
    return validation_report(notes, cases, results, nonnegative)


def validation_report(notes, cases, results, nonnegative):
    mae, base = (mean(r[i] for r in results) for i in (6, 7))
    rmse, base_rmse = (mean(r[i]**2 for r in results)**0.5 for i in (6, 7))
    negative = sum(r[4] < 0 for r in results)
    reasons = []
    if mae >= base:
        reasons.append("MAE не ниже ошибки среднего")
    if nonnegative and negative:
        reasons.append("Есть недопустимые отрицательные прогнозы")
    verdict = "Не рекомендована. " + ". ".join(reasons) if reasons else "Кандидат для независимой проверки"
    notes.extend([("Решение", verdict), ("Исключено по очереди вариантов", len({r[2] for r in results})),
                  ("MAE модели", mae), ("MAE среднего", base),
                  ("RMSE модели", rmse), ("RMSE среднего", base_rmse),
                  ("Требуется Y ≥ 0", "да" if nonnegative else "нет"),
                  ("Отрицательных прогнозов", negative)])
    return notes, cases, results


def contrast(means, point, reference, axes):
    """Смешанная разность только при наличии всех углов сравнения."""
    if any(point[i] == reference[i] for i in axes):
        return None
    terms = []
    for flags in product((0, 1), repeat=len(axes)):
        corner = list(point)
        for i, flag in zip(axes, flags):
            if flag:
                corner[i] = reference[i]
        value = means.get(tuple(corner))
        if value is None:
            return None
        terms.append((-1) ** sum(flags) * value)
    return fsum(terms)


def analyze(records, response, reference, changed=0):
    groups = series(records)
    rows = groups[response]
    axes = levels(rows)
    if len(reference) != len(AXES) or any(v not in choices for v, choices in zip(reference, axes)):
        raise ValueError("Базовые уровни отсутствуют в выборке")
    buckets = defaultdict(list)
    for key, row in rows.items():
        buckets[tuple(row[i] for i in AXES)].append(key)
    values = {p: [rows[k][1] for k in keys if numeric(rows[k][1])] for p, keys in buckets.items()}
    means = {p: mean(v) for p, v in values.items() if v}
    result, sources, checks = [], [], []
    missing = sparse = repeated = zero = 0
    used = Counter()
    for point in product(*axes):
        keys = buckets.get(point, [])
        nums = values.get(point, [])
        ids = [rows[k][8] for k in keys if numeric(rows[k][1]) and unit_key(rows[k])]
        used.update(set(ids))
        missing += not nums
        sparse += bool(nums) and len(set(ids)) < 2
        repeated += len(ids) - len(set(ids))
        base = means.get((reference[0], *point[1:]))
        delta = contrast(means, point, reference, (0,))
        zero += delta is not None and base == 0
        pct = 100 * delta / base if delta is not None and base else None
        interactions = [contrast(means, point, reference, indices)
                        for indices in ((0, 1), (0, 2), (1, 2), (0, 1, 2))]
        result.append((*point, len(nums), len(set(ids)), means.get(point),
                       stdev(nums) if len(nums) > 1 else None, delta, pct, *interactions,
                       ", ".join(k[2] for k in keys)))
        sources.append(keys)
    varying = [model.COLUMNS[i] for i, choices in zip(AXES, axes)
               if len([v for v in choices if v != ""]) > 1]
    checks.append(("Покрытие", f"{len(means)} из {len(result)} сочетаний с числом. "
                   "Учитываются только уровни, присутствующие в отборе."))
    if len(varying) < 2:
        checks.append(("Факторы", "Для взаимодействия добавьте второй изменяющийся фактор в выборку."))
    else:
        for i, required in enumerate(((0, 1), (0, 2), (1, 2), (0, 1, 2)), 9):
            eligible = [r for r in result if all(r[j] != reference[j] for j in required)]
            if eligible:
                count = sum(r[i] is not None for r in eligible)
                checks.append((HEADERS[i], f"Доступно сравнений: {count} из {len(eligible)}. " +
                               ("Проверьте пропуски и базовые уровни." if count < len(eligible) else "")))
    if missing:
        checks.append(("Пустые сочетания", f"{missing}. Проверьте план и строки без чисел в таблице."))
    if zero:
        checks.append(("Нулевая база", f"Для {zero} сравнений доступна только абсолютная разность."))
    if response[3] in ("", "Уточнить", None):
        checks.append(("Единица измерения", "Подтвердите единицу измерения и основу пересчёта. Средние даны в шкале книги."))
    if "" in axes[1]:
        checks.append(("Срок", "Уточните год отбора. Недатированные записи не относятся автоматически к 2026 году."))
    if "" in axes[2]:
        checks.append(("Объект", "Материал не выделен отдельно. Уточните объект анализа по первоисточнику."))
    invalid = len(rows) - sum(map(len, values.values()))
    if invalid:
        checks.append(("Без числа", f"{invalid} записей исключено из расчёта. Нули сохранены."))
    if any(r[12] or "NPK" in r[7] for r in rows.values()):
        checks.append(("Происхождение", "Есть формулы или сводки. Не учитывайте их как независимые измерения."))
    if any("Расхождение" in r[7] for r in rows.values()):
        checks.append(("NPK", "Есть расхождения с Word. Показаны значения Excel, проверьте адреса."))
    if any("повтор показателя" in r[7] for r in rows.values()):
        checks.append(("Урожай и рост", "Значения повторены у корней и надземной части. "
                       "Не складывайте их и не считайте органы независимыми повторами."))
    if any("только n1" in r[7] for r in rows.values()):
        checks.append(("Уровень данных", "Заполнено только n1. Уточните, это отдельная проба, смесь или среднее."))
    unlinked = sum(numeric(r[1]) and not unit_key(r) for r in rows.values())
    if unlinked:
        checks.append(("Журнал", f"Для {unlinked} значений нет шифра сосуда или делянки. Уточните в матрице."))
    if repeated or any(n > 1 for n in used.values()):
        checks.append(("Повторы", f"Повторов шифра внутри групп: {repeated}. Шифров в нескольких группах: "
                       f"{sum(n > 1 for n in used.values())}. Проверьте зависимость наблюдений."))
    if sparse:
        checks.append(("Повторность", f"В {sparse} заполненных группах меньше двух разных шифров единиц. "
                       "Нельзя оценить разброс независимых единиц в каждой группе."))
    if changed:
        checks.append(("Редакция", f"В выборке изменились соответствия ({changed}). Расчёт по сохранённой версии."))
    checks.append(("Границы вывода", "Разности описывают записи. Независимость, мощность и перенос на другой участок "
                   "требуют проверки плана, целевого эффекта и независимых опытов."))
    return Report(" · ".join(response), tuple(reference), result, checks, coverage(groups, response), sources)
