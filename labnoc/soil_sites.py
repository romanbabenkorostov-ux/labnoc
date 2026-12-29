"""Регистрация фактического отбора. Шифры точек и проб локальны для участка."""
from contextlib import closing
from datetime import date
from decimal import Decimal
from math import isfinite

from .workspace_pair import connect, uuid7

GROUPS = ("Загрязнение", "Биологическая активность", "Продуктивность")


def required(*values):
    if not all(v.strip() for v in values):
        raise ValueError("Заполните все поля.")
    return tuple(v.strip() for v in values)


def create_site(path, name, soil, purpose):
    site = uuid7()
    with closing(connect(path)) as db, db:
        db.execute("INSERT INTO soil_site VALUES (?,?,?,?)", (site, *required(name, soil, purpose)))
    return site


def add_point(path, site, code, location):
    code, location = required(code, location)
    with closing(connect(path)) as db, db:
        if not db.execute("INSERT INTO soil_point VALUES (?,?,?) ON CONFLICT(site,code) DO NOTHING",
                          (site, code, location)).rowcount:
            raise ValueError("Такая точка уже зарегистрирована на участке.")
    return code


def add_sample(path, site, point, code, sampled, method, collector, top, bottom, *, repeat=None):
    code, method, collector = required(code, method, collector)
    if date.fromisoformat(sampled).isoformat() != sampled or sampled > date.today().isoformat():
        raise ValueError("Укажите фактическую дату отбора.")
    if not (0 <= top < bottom and isfinite(bottom)):
        raise ValueError("Проверьте границы слоя в сантиметрах.")
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if repeat is not None:
            row = db.execute("""SELECT point,top_cm,bottom_cm,sampled FROM soil_sample
                                WHERE site=? AND code=?""", (site, repeat)).fetchone()
            if not row or row[:3] != (point, top, bottom) or sampled <= row[3]:
                raise ValueError("Для повторного отбора сохраните точку и слой и укажите более позднюю дату.")
        if not db.execute("""INSERT INTO soil_sample VALUES (?,?,?,?,?,?,?,?,?)
                              ON CONFLICT(site,code) DO NOTHING""",
                          (site, code, point, top, bottom, sampled, method, collector, repeat)).rowcount:
            raise ValueError("Шифр пробы уже использован на этом участке.")


def history(path, site, point):
    with closing(connect(path, readonly=True)) as db:
        return db.execute("""SELECT sampled,code,top_cm,bottom_cm,method,collector,previous FROM soil_sample
                             WHERE site=? AND point=? ORDER BY top_cm,bottom_cm,sampled,code""",
                          (site, point)).fetchall()


def record(path, site, sample, category, indicator, material, unit, assay, value, source):
    fields = required(indicator, material, unit, assay, source)
    if category not in GROUPS:
        raise ValueError("Выберите группу показателей.")
    try:
        raw = value.strip().replace(",", ".")
        number = float(raw)
        if not isfinite(number) or "_" in raw or (number == 0 and Decimal(raw) != 0):
            raise ValueError
    except ValueError:
        raise ValueError("Введите число. Если измерения нет, не добавляйте запись.") from None
    with closing(connect(path)) as db, db:
        if not db.execute("""INSERT INTO soil_reading VALUES (?,?,?,?,?,?,?,?,?)
                              ON CONFLICT DO NOTHING""",
                          (site, sample, category, *fields[:4], number, fields[4])).rowcount:
            raise ValueError("Такое измерение уже зарегистрировано для этой пробы.")


def diagnosis(path, site, sample):
    """Сравниваем только явно связанные пробы и одинаковые определения показателя."""
    with closing(connect(path, readonly=True)) as db:
        row = db.execute("""SELECT s.previous,s.method,p.method,s.point,s.top_cm,s.bottom_cm,
                                   p.point,p.top_cm,p.bottom_cm,s.sampled,p.sampled
                            FROM soil_sample s LEFT JOIN soil_sample p
                            ON p.site=s.site AND p.code=s.previous WHERE s.site=? AND s.code=?""",
                         (site, sample)).fetchone()
        if not row:
            raise ValueError("Проба не найдена.")
        previous = row[0]
        if previous and (row[3:6] != row[6:9] or row[9] <= row[10]):
            raise ValueError("Проверьте точку, слой и даты связанных проб.")
        readings = {}
        for code, *key, value, source in db.execute(
                """SELECT sample,category,indicator,material,unit,assay,value,source
                   FROM soil_reading WHERE site=? AND sample IN (?,?)""", (site, sample, previous)):
            readings.setdefault(tuple(key), {})[code] = (value, source)
    results = []
    for group in GROUPS:
        keys = sorted(k for k in readings if k[0] == group)
        for key in keys or [(group, None, None, None, None)]:
            pair = readings.get(key, {})
            old, origin = pair.get(previous, (None, None))
            new, source = pair.get(sample, (None, None))
            change = None
            if old is not None and new is not None and row[1] == row[2]:
                change = Decimal(str(new)) - Decimal(str(old))
            results.append((*key, old, new, change, origin, source))
    return previous, bool(previous and row[1] != row[2]), results
