"""Линейная экстраполяция по связанным отборам одной точки и слоя."""
from contextlib import closing
from datetime import date, timedelta
from math import ceil, isfinite
from statistics import linear_regression
from typing import NamedTuple

from .soil_sites import GROUPS
from .workspace_pair import connect


class Observation(NamedTuple):
    code: str
    sampled: date
    method: str
    value: float | None
    available: date | None
    source: str | None


def confirm(path, site, sample, fields, available):
    with closing(connect(path)) as db, db:
        row = db.execute("SELECT sampled FROM soil_sample WHERE site=? AND code=?", (site, sample)).fetchone()
        if not row or not date.fromisoformat(row[0]) <= available <= date.today():
            raise ValueError("Дата получения должна быть между отбором и сегодняшним днём.")
        if not db.execute("""INSERT INTO soil_availability VALUES (?,?,?,?,?,?,?,?)
                              ON CONFLICT DO NOTHING""", (site, sample, *fields, available.isoformat())).rowcount:
            raise ValueError("Дата уже подтверждена.")


def series(path, site, sample, fields):
    if fields[0] != GROUPS[0]:
        raise ValueError("Выберите показатель загрязнения.")
    with closing(connect(path, readonly=True)) as db:
        rows = db.execute("""SELECT s.code,s.previous,s.point,s.top_cm,s.bottom_cm,
                                    s.sampled,s.method,r.value,a.available,r.source
                             FROM soil_sample s LEFT JOIN soil_reading r
                             ON r.site=s.site AND r.sample=s.code AND r.category=? AND r.indicator=?
                             AND r.material=? AND r.unit=? AND r.assay=?
                             LEFT JOIN soil_availability a USING(site,sample,category,indicator,material,unit,assay)
                             WHERE s.site=?""", (*fields, site)).fetchall()
    lookup = {r[0]: r for r in rows}
    history = []
    while sample is not None:
        row = lookup.pop(sample, None)
        if not row or (history and row[2:5] != location):
            raise ValueError("Нарушена связь проб по точке или слою.")
        location = row[2:5]
        sampled = date.fromisoformat(row[5])
        available = date.fromisoformat(row[8]) if row[8] else None
        if (history and sampled >= history[-1].sampled) or (available and not sampled <= available <= date.today()):
            raise ValueError("Проверьте даты отбора и получения результатов.")
        history.append(Observation(row[0], sampled, row[6], row[7], available, row[9]))
        sample = row[1]
    return history[::-1]


def calculate(history, cutoff, target):
    if cutoff > date.today() or target <= cutoff:
        raise ValueError("Дата расчёта не позднее сегодняшней. Срок прогноза должен быть позже даты расчёта.")
    known = [r for r in history if r.available and r.sampled <= r.available <= cutoff and r.value is not None]
    if len(known) < 3:
        raise ValueError("Нужны хотя бы три отбора с результатами, доступными на дату расчёта.")
    last = known[-1]
    if any(r.method != last.method for r in known):
        raise ValueError("Методика отбора менялась. Сопоставимость не подтверждена.")
    if any(not isfinite(r.value) or r.value < 0 for r in known):
        raise ValueError("Проверьте концентрации в ряду наблюдений.")
    days = [(r.sampled - last.sampled).days for r in known]
    horizon = (target - last.sampled).days
    if horizon > -days[0]:
        raise ValueError("Срок от последнего замера превышает длительность ряда.")
    try:
        slope, intercept = linear_regression(days, [r.value for r in known])
        prediction = intercept + slope * horizon
    except ArithmeticError:
        raise ValueError("Расчёт невозможен. Проверьте масштаб измерений.") from None
    if not isfinite(prediction) or prediction < 0:
        raise ValueError("Линейный прогноз вне допустимого диапазона концентраций.")
    actual = next((r for r in history if r.sampled == target and r.method == last.method
                   and r.available and r.value is not None and isfinite(r.value) and r.value >= 0), None)
    errors = None if actual is None else (abs(prediction - actual.value), abs(last.value - actual.value))
    return known, prediction, actual, errors


def sensitivity(known, cutoff, target):
    """Поочерёдно исключаем отбор, сохраняя ограничения основного прогноза."""
    estimates = []
    if len(known) >= 4:
        for i in range(len(known)):
            try:
                estimates.append(calculate(known[:i] + known[i+1:], cutoff, target)[1])
            except ValueError:
                continue
    return estimates


def goal_date(known, cutoff, target, goal):
    if not isfinite(goal) or goal < 0:
        raise ValueError("Цель должна быть неотрицательной.")
    valid, prediction, _, _ = calculate(known, cutoff, target)
    if valid[-1].value <= goal:
        return "Последний замер уже не выше цели."
    if prediction > goal:
        return "Снижение до цели к выбранному сроку не прогнозируется."
    days = [(r.sampled - cutoff).days for r in valid]
    slope, intercept = linear_regression(days, [r.value for r in valid])
    if intercept <= goal or slope >= 0:
        return "Тренд уже на уровне цели или ниже. Нужен замер."
    n = min((target - cutoff).days, ceil((intercept - goal) / -slope))
    return f"По тренду цель достижима к {cutoff + timedelta(days=n):%d.%m.%Y}."


def paired(path, site, known, fields, cutoff, target):
    """Только зарегистрированная пара, общие даты строго после внесения."""
    from .soil_monitoring import followup
    with closing(connect(path, True)) as db:
        treatments = db.execute("""SELECT s.sample,t.reference,t.applied,t.variant
            FROM soil_treatment t JOIN soil_scenario s ON t.analysis=s.analysis
            WHERE s.site=? AND t.applied<?""", (site, cutoff.isoformat())).fetchall()
    if not treatments:
        return ""
    history = series(path, site, known[-1].code, fields)
    codes = {r.code for r in history}
    pairs = [t for t in treatments if t[0] in codes]
    if not pairs:
        return ""
    if len(pairs) != 1:
        return "Несколько обработок в ряду. Парный прогноз исключён."
    origin, reference, applied, variant = pairs[0]
    end = known[-1].sampled.isoformat()
    with closing(connect(path, True)) as db:
        if followup(db, site, origin, end) != known[-1].code:
            raise ValueError("Проверьте связь с обработкой.")
        control = followup(db, site, reference, end)
    other = series(path, site, control, fields)
    by_day = {r.sampled: r for r in other if r.value is not None and r.available and r.available <= cutoff}
    left = [r for r in known if r.sampled > date.fromisoformat(applied) and r.sampled in by_day]
    right = [by_day[r.sampled] for r in left]
    if any(a.method != b.method for a, b in zip(left, right)):
        raise ValueError("Разные методики на точках.")
    a = calculate(left, cutoff, target)[1]
    b = calculate(right, cutoff, target)[1]
    return (f"После внесения {variant}, общих дат {len(left)}. Прогноз по обработанной точке {a:.6g}, "
            f"по контролю {reference} — {b:.6g}, разность {a-b:.6g} {fields[3]}. "
            "Различие трендов не доказывает эффект обработки.")
