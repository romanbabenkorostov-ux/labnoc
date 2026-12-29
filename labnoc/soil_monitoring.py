"""Контроль одной обработки по зафиксированному сценарию участка."""
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal
import json

from .soil_recovery import TITLE, PRODUCTION
from .soil_sites import GROUPS, required
from .workspace_pair import connect

HEADERS = ("Группа", "Показатель", "Материал", "Ед.", "Метод анализа", "До обработки",
           "Контроль до", "После обработки", "Контроль после", "Разность после",
           "Разность изменений", "Прогноз", "Факт − прогноз", "Проверка", "Источники")


def scenarios(path, site):
    with closing(connect(path, True)) as db:
        return db.execute("""SELECT a.id,a.title,a.recorded,s.sample FROM soil_scenario s
            JOIN sfedu_analysis a ON a.id=s.analysis WHERE s.site=? ORDER BY a.recorded DESC""",
                          (site,)).fetchall()


def context(db, uid):
    row = db.execute("""SELECT s.site,s.sample,a.recorded,g.results FROM soil_scenario s
        JOIN sfedu_analysis a ON a.id=s.analysis JOIN sfedu_groups g ON g.sample=a.id
        WHERE s.analysis=?""", (uid,)).fetchone()
    if not row:
        raise ValueError("Нет связанного расчёта. Сохраните сценарий из паспорта участка.")
    site, sample, recorded, raw = row
    pages = {name: rows for name, _, rows in json.loads(raw)}
    candidates = {v: label for v, label, status, _ in pages["Варианты"] if status == "Кандидат для проверки"}
    references = dict(db.execute("""SELECT b.code,b.point FROM soil_sample a JOIN soil_sample b
        ON a.site=b.site AND a.point<>b.point AND a.sampled=b.sampled AND a.top_cm=b.top_cm
        AND a.bottom_cm=b.bottom_cm AND a.method=b.method WHERE a.site=? AND a.code=?""", (site, sample)))
    return site, sample, datetime.fromisoformat(recorded).astimezone().date(), pages, candidates, references


def register(path, uid, variant, reference, applied, target, dose, technique, operator):
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        site, sample, _, _, candidates, references = context(db, uid)
        if variant not in candidates or reference not in references:
            raise ValueError("Нужны отобранный вариант и другая контрольная точка того же срока, слоя и методики.")
        start, = db.execute("SELECT sampled FROM soil_sample WHERE site=? AND code=?", (site, sample)).fetchone()
        if not date.fromisoformat(start) < applied <= date.today() or target <= applied:
            raise ValueError("Обработка должна быть после исходного отбора и не позднее сегодня. Контроль — после обработки.")
        if not db.execute("""INSERT INTO soil_treatment VALUES (?,?,?,?,?,?,?,?,?)
            ON CONFLICT(analysis) DO NOTHING""", (uid, site, variant, reference, applied.isoformat(),
            target.isoformat(), *required(dose, technique, operator))).rowcount:
            raise ValueError("Обработка уже зарегистрирована.")


def followup(db, site, initial, target):
    rows = db.execute("""WITH RECURSIVE chain(code,sampled,point,top_cm,bottom_cm,method) AS (
        SELECT code,sampled,point,top_cm,bottom_cm,method FROM soil_sample WHERE site=? AND code=?
        UNION ALL SELECT s.code,s.sampled,s.point,s.top_cm,s.bottom_cm,s.method FROM soil_sample s
        JOIN chain c ON s.previous=c.code AND s.point=c.point AND s.top_cm=c.top_cm
        AND s.bottom_cm=c.bottom_cm AND s.method=c.method AND s.sampled>c.sampled
        WHERE s.site=? AND s.sampled<=?) SELECT code FROM chain WHERE sampled=?""",
        (site, initial, site, target, target)).fetchall()
    if len(rows) != 1:
        raise ValueError(f"Проба {initial}, срок {target}. " + ("Несколько повторных проб." if rows else
                         "Нет связанной повторной пробы с тем же слоем и методикой."))
    return rows[0][0]


def check(path, uid):
    with closing(connect(path, True)) as db:
        db.execute("BEGIN")
        return compare(db, uid)


def compare(db, uid):
    site, sample, recorded, pages, candidates, references = context(db, uid)
    row = db.execute("SELECT variant,reference,applied,target FROM soil_treatment WHERE analysis=?", (uid,)).fetchone()
    if not row:
        raise ValueError("Сначала зарегистрируйте обработку.")
    variant, reference, applied, target = row
    if reference not in references or variant not in candidates:
        raise ValueError("Проверьте контроль и версию сценария.")
    codes = (sample, reference, followup(db, site, sample, target), followup(db, site, reference, target))
    values = {}
    for i, code in enumerate(codes):
        for *key, value, source in db.execute("""SELECT category,indicator,material,unit,assay,value,source
            FROM soil_reading WHERE site=? AND sample=?""", (site, code)):
            values.setdefault(tuple(key), [None]*4)[i] = (Decimal(str(value)), source)
    forecasts = {(GROUPS[2] if r[1] == PRODUCTION else GROUPS[1], *r[2:5]): r[8]
                 for r in pages[TITLE] if r[0] == variant and r[8] is not None}
    result = []
    for key, entries in sorted(values.items()):
        numbers = [r[0] if r else None for r in entries]
        sources = " / ".join(r[1] if r else "—" for r in entries)
        a, b, x, y = numbers
        predicted = forecasts.get(key[:4])
        diff = change = error = None
        if x is None or y is None:
            reason = "Нет сопоставимой пары на срок проверки"
        else:
            diff = x - y
            if a is not None and b is not None:
                change = diff - (a - b)
            if predicted is None:
                reason = "Нет прогноза по этому показателю"
            elif recorded >= date.fromisoformat(applied):
                reason = "Сценарий не подтверждён до дня обработки. Только ретроспективное сравнение"
            else:
                error = diff - Decimal(str(predicted))
                reason = "Одна пара точек. Требуется независимая проверка"
            if change is None:
                reason += ". Нет исходной пары"
        result.append((*key, *numbers, diff, change, predicted, error, reason, sources))
    for key, predicted in forecasts.items():
        if not any(k[:4] == key for k in values):
            result.append((*key, None, *([None]*6), predicted, None, "Измерения отсутствуют", None))
    return codes, result
