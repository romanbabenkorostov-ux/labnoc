"""Регистрация фактического отбора. Шифры точек и проб локальны для участка."""
from contextlib import closing
from datetime import date
from math import isfinite

from .workspace_pair import connect, uuid7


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
