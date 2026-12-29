"""Сравнение испытанных вариантов ЮФУ в пределах одного опыта и срока."""
from collections import defaultdict
from statistics import mean
from typing import NamedTuple

from . import sfedu_factors as factors
from .sfedu_groups import percent

YIELD = "Урожайность"
VERSION = "Сценарии ЮФУ 28.12.2026 / 1"
MASS = "Сухой вес надземной части/корней"
LABELS = {"Х": "Хелатор", "НС": "Наносорбент", "НК": "Нанокомпозит",
          "НК+H2O2": "Нанокомпозит и пероксид водорода",
          "Бп": "Биочар порошковый", "Бг": "Биочар гранулированный", "БП": "Биопрепарат",
          "БП + Бп": "Биопрепарат и порошковый биочар", "БП + Бг": "Биопрепарат и гранулированный биочар"}
SUMMARY = ("Вариант", "Технология", "Результат", "Основание")
BACKGROUNDS = ("Опыт", "Фон", "Показатель", "Единица", "Мин.", "Макс.", "Нагрузка", "Ячейки фона")
DETAILS = ("Вариант", "Цель", "Показатель", "Объект", "Единица", "База", "Обработка", "Δ", "Δ, %",
           "Мин. базы", "Макс. базы", "Мин. обработки", "Макс. обработки", "Повторности", "Изменение")


class Trial(NamedTuple):
    sheet: str
    year: int | str
    base: str
    material: str
    pollutant: str
    unit: str

    @property
    def title(self):
        area = "Агроценоз · Зерноград" if self.base == "К" else "Восстановление · " + self.sheet
        return f"{area} · {self.year} · {self.material}"

    def goals(self):
        soil = ("Снижение нагрузки", self.sheet, self.pollutant, self.material, -1)
        if self.base == "К":
            return [soil, ("Продуктивность", "Растения", YIELD, "Зерно", 1),
                    ("Белок зерна", "Растения", "Белок", "Зерно", 1),
                    ("Крахмал зерна", "Растения", "Крахмал", "Зерно", 1)]
        micro = self.sheet.startswith("микрополевой")
        return [soil, ("Урожайность" if micro else "Биомасса", self.sheet, YIELD if micro else MASS,
                       "растение целиком" if micro else "надземная часть", 1),
                ("Снижение накопления", self.sheet, self.pollutant, "надземная часть", -1)]


def trials(records):
    choices = set()
    for r in records.values():
        name, _, unit, year, _, material, _, kind, _, sheet = r[:10]
        if kind.startswith("Зерноград") and sheet == "Почва" and name.endswith((" · подвижные", " · валовые")):
            base = "К"
        elif ("ЮФУ-28 /" in r[8] and not r[12] and material.lower() in ("почва", "ризосфера")
              and ("НчГРЭС" in sheet or "Батайского" in sheet or "Батайский" in sheet)
              and sheet.startswith(("Мод с почвой", "микрополевой")) and unit in ("нг/г", "мкг/кг")):
            base = "Ф1" if "НчГРЭС" in sheet else "Ф2"
        else:
            continue
        choices.add(Trial(sheet, year, base, material, name, unit))
    return sorted(choices, key=lambda t: (t.title, t.pollutant not in ("ДДТ", "Бенз(а)пирен", "Pb · подвижные"), t.pollutant))


def replicate_values(rows):
    if not rows or any(not factors.numeric(r[1]) or r[12] or r[1] < 0 for r in rows):
        return [], set(), "Нет первичных чисел"
    if len(rows) == 1 and "среднее трёх (n1)" in rows[0][7]:
        return [rows[0][1]], set(), "Только среднее n1"
    ids = {r[8] for r in rows if factors.unit_key(r)}
    if len(ids) != 3 or len(rows) != 3:
        return [], set(), "Нужны три разные единицы"
    flag = "Уточнить предел определения" if any("ноль источника" in r[7] for r in rows) else ""
    return [r[1] for r in rows], ids, flag


def compare(records, trial, priority, level=None):
    goals = trial.goals()
    if priority not in [g[0] for g in goals]:
        raise ValueError("Выберите цель для этого опыта.")
    if level is not None and (not factors.numeric(level) or level < 0):
        raise ValueError("Укажите конечное неотрицательное значение нагрузки.")
    lookup = {(s, n, m): title for title, s, n, m, _ in goals}
    groups, selected = defaultdict(list), {}
    for key, r in records.items():
        title = lookup.get((r[9], r[0], r[5]))
        if not title or r[3] != trial.year:
            continue
        if trial.base != "К" and r[4] != trial.base and not r[4].startswith(trial.base+"+"):
            continue
        groups[r[4], title].append(r)
        selected[key] = r
    base = trial.base
    variants = sorted({v for v, _ in groups if v != base})
    load = groups[base, goals[0][0]]
    reference, base_ids, _ = replicate_values(load)
    if not base_ids or any(r[2] != trial.unit for r in load) or not variants:
        raise ValueError("Нет сопоставимого фона с тремя повторностями или испытанных обработок.")
    outside = level is not None and not min(reference) <= level <= max(reference)
    notes = [("Опыт", trial.title), ("Приоритет", priority), ("Фон без обработки", base),
             ("Показатель нагрузки", trial.pollutant + ", " + trial.unit),
             ("Диапазон фона", f"{min(reference):.6g} – {max(reference):.6g}"),
             ("Заданная нагрузка", level if level is not None else "Обзор опыта без привязки к участку"),
             ("Область применения", "Вне диапазона фона. Нужен опыт при заданной нагрузке." if outside else
              "Сравнение с одновременным фоном. Исходное состояние до обработки требует отдельного измерения."),
             ("Разброс", "Минимум и максимум трёх наблюдений. Перекрытие диапазонов отмечено для приоритета. "
              "Это не доверительные интервалы."),
             ("Ограничение", "Нет независимого подтверждения эффекта. Нужен опыт с контролем на новом участке "
              "и анализ загрязнителей в продукции. Безопасность продукции не установлена.")]
    summary, details = [], []
    for variant in variants:
        code = variant.removeprefix(base+"+")
        issues, losses = [], []
        units = {}
        improved = separated = False
        for title, _, name, material, sign in goals:
            a, b = groups[base, title], groups[variant, title]
            scale = {r[2] for r in a+b}
            valid = len(scale) == 1 and not scale.intersection(("", "Уточнить", None))
            left, ids, err = replicate_values(a)
            right, others, err2 = replicate_values(b)
            reason = err or err2
            if not valid or (title == goals[0][0] and trial.unit not in scale):
                reason = "Несопоставимые единицы измерения"
                left, right = [], []
            if ids & others:
                reason = "Общие шифры фона и обработки"
            for v, current in ((base, ids), (variant, others)):
                if current and units.setdefault(v, current) != current:
                    reason = "Разные наборы сосудов или делянок"
            if reason:
                issues.append(title + " — " + reason)
            x, y = mean(left) if left else None, mean(right) if right else None
            delta = y-x if left and right else None
            direction = "Недостаточно данных"
            if delta is not None:
                direction = "Рост" if delta > 0 else "Снижение" if delta < 0 else "Без изменения"
                if sign*delta < 0:
                    losses.append(title)
                if title == priority:
                    improved = sign*delta > 0
                    separated = min(right) > max(left) if sign > 0 else max(right) < min(left)
            details.append((variant, title, name, material, next(iter(scale)) if valid else "", x, y, delta,
                            percent(y, x), min(left) if ids and left else None, max(left) if ids and left else None,
                            min(right) if others and right else None, max(right) if others and right else None,
                            reason or "3 и 3", direction))
        if outside:
            result, reason = "Перенос заблокирован", "Нагрузка вне диапазона фона"
        elif issues:
            result, reason = "Недостаточно данных", ". ".join(issues)
        elif not improved:
            result, reason = "Нет улучшения", priority
        elif losses:
            result, reason = "Компромисс", "Ухудшение по целям — " + ", ".join(losses)
        elif not separated:
            result, reason = "Нужны повторности", "Диапазоны по приоритету перекрываются"
        else:
            result, reason = "Кандидат для проверки", "Улучшен приоритет без ухудшения остальных средних"
        summary.append((variant, LABELS.get(code, code), result, reason))
    comparable = []
    for other in trials(records):
        if (other.pollutant, other.unit, other.material.lower(), other.base) != (
                trial.pollutant, trial.unit, trial.material.lower(), base):
            continue
        rows = [r for r in records.values() if r[9] == other.sheet and r[3] == other.year
                and r[4] == base and r[5] == other.material and r[0] == other.pollutant and r[2] == other.unit]
        values, ids, issue = replicate_values(rows)
        if ids:
            match = "Без фильтра" if level is None else "В диапазоне" if min(values) <= level <= max(values) else "Вне диапазона"
            comparable.append((other.title, base, trial.pollutant, trial.unit, min(values), max(values),
                               issue or match, ", ".join(r[10] for r in rows)))
    return selected, [("Итоги", ("Условие", "Значение"), notes),
                      ("Варианты", SUMMARY, summary), ("Показатели", DETAILS, details),
                      ("Сопоставимые фоны", BACKGROUNDS, comparable)]
