"""Экспериментальные шкалы раздела 3.3 для дополнительной дозы элемента."""
from collections import defaultdict
from contextlib import closing
from decimal import Decimal, InvalidOperation

from .pilot_records import ODSES, THRESHOLDS
from .thresholds33 import BANDS, COPPER, NANO, OXIDES, SOILS
from .workspace_pair import connect


def normal(text):
    return " ".join(text.lower().replace("ё", "е").split())


def form(sheet, subject):
    if not subject:
        return None
    if sheet == COPPER and subject in {
        f"Cu {kind} {size} нм" for kind in ("сферические", "«рваные»") for size in (70, 100)
    }:
        return subject
    if sheet == OXIDES and subject in ("CuO микрочастицы", "ZnO микрочастицы", "NiO микрочастицы"):
        return subject
    if sheet == OXIDES and subject.endswith(" наночастицы"):
        subject = subject.removesuffix(" наночастицы")
    elif sheet not in (NANO, SOILS):
        return None
    if subject in ("Cu", "Ni", "Zn", "CuO", "NiO", "ZnO"):
        return subject + " · сферические наночастицы 20–30 нм"


def scales(path, site):
    with closing(connect(path, readonly=True)) as db:
        soil, = db.execute("SELECT soil FROM soil_site WHERE id=?", (site,)).fetchone()
        rows = db.execute(ODSES[THRESHOLDS][1]).fetchall()
    if not rows:
        raise ValueError("В этой базе нет архивных нормативов раздела 3.3.")
    groups = defaultdict(list)
    for row in rows:
        if (row[0] != "3.3" or not row[1] or normal(row[1]) != normal(soil)
                or row[4] != "Снижение ИПБС" or not row[12]):
            continue
        label = form(row[12].partition("!")[0], row[2])
        if label:
            groups[label].append(row)
    if not groups:
        raise ValueError(f"Для типа почвы «{soil}» нет сопоставимой шкалы 3.3. Проверьте полное название.")
    return soil, groups


def assess(rows, value):
    try:
        dose = Decimal(value.strip().replace(",", "."))
        if not dose.is_finite() or dose <= 0 or "_" in value:
            raise InvalidOperation
    except InvalidOperation:
        raise ValueError("Введите положительную дополнительную дозу элемента в мг/кг.") from None
    if not rows:
        raise ValueError("Укажите известную форму вещества.")
    scales_by_source = defaultdict(dict)
    for r in rows:
        source = (r[17], r[13], r[12].partition("!")[0])
        band = r[5].replace(" ", "")
        if r[8] != "мг/кг" or band in scales_by_source[source]:
            raise ValueError("Проверьте единицы или повторяющиеся градации шкалы.")
        scales_by_source[source][band] = r
    matches = []
    for scale in scales_by_source.values():
        if set(scale) != {b.replace(" ", "") for b in BANDS}:
            raise ValueError("Шкала неполна. Проверьте источник.")
        ordered = [scale[b.replace(" ", "")] for b in BANDS]
        if ordered[0][6] is not None or ordered[-1][7] is not None:
            raise ValueError("Проверьте крайние интервалы шкалы.")
        for i, r in enumerate(ordered):
            lo, hi = r[6:8]
            if (i and lo is None) or (i < 3 and hi is None) or (lo is not None and hi is not None and lo >= hi):
                raise ValueError("Проверьте границы интервалов.")
            if dose in (lo, hi):
                raise ValueError("Доза на границе классов. Включение границы не определено.")
        if ordered[1][7] != ordered[2][6] or ordered[1][14] or ordered[2][14]:
            raise ValueError("Требуется проверка порога снижения ИПБС на 10 %.")
        if ordered[0][12] == OXIDES + "!C9" and ordered[0][7] == 10 and dose < 102:
            raise ValueError("Оценка приостановлена до уточнения границы C9 для NiO.")
        matched = [r for r in ordered if (r[6] is None or dose > r[6]) and (r[7] is None or dose < r[7])]
        if len(matched) != 1 or matched[0][14]:
            raise ValueError("Интервал отсутствует, пересекается с другим или требует проверки.")
        matches.append((matched[0][5], ordered[2][6]))
    if len(set(matches)) != 1:
        raise ValueError("Редакции шкалы расходятся. Сверьте источники.")
    return matches[0]
