"""Линейная экстраполяция по связанным отборам одной точки и слоя."""
from contextlib import closing
from datetime import date
from math import isfinite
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
