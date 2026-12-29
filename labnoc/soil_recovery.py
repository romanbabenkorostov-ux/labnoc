"""Оценка отклика по аналогии с опытом ЮФУ для одного срока и материала."""
from collections import defaultdict
from statistics import mean

from .sfedu_scenarios import replicate_values

TITLE = "Восстановление функций"
HEADERS = ("Вариант", "Функция", "Показатель", "Материал", "Единица", "Контроль К",
           "Фон", "Обработка", "Ожидаемая Δ", "Мин. разность", "Макс. разность",
           "Среднее относительно К", "Основание", "Ячейки К / фона / обработки")
BIO = ("Базальное дыхание", "Субстрат-индуцированное дыхание", "Актуальная дегидрогеназа",
       "Потенциальная дегидрогеназа", "Пероксидаза", "Полифенолоксидаза", "Фосфатаза ",
       "Уреаза ", "Общая численность", "Плесневые грибы", "Аэробные спорообразующие бактерии")
BIOLOGY = "Биологическая"
PRODUCTION = "Продукционная"


def estimate(records, trial, summary, confirmed):
    """Переносим разность средних только для отобранного варианта с теми же повторностями."""
    _, _, product, organ, _ = trial.goals()[1]
    groups = defaultdict(list)
    indicators = {(PRODUCTION, product, organ)}
    selected = {}
    variants = {"К", trial.base, *(v[0] for v in summary)}
    for key, r in records.items():
        name, _, _, year, variant, material = r[:6]
        if r[9] != trial.sheet or year != trial.year or variant not in variants:
            continue
        if material == trial.material and name.startswith(BIO):
            indicators.add((BIOLOGY, name, material))
        elif (name, material) not in ((product, organ), (trial.pollutant, trial.material)):
            continue
        groups[variant, name, material].append(r)
        selected[key] = r

    rows = []
    for variant, _, status, _ in summary:
        if len(indicators) == 1:
            rows.append((variant, BIOLOGY, "Нет измерений", trial.material, *([None] * 8),
                         "В ведомости нет биологических показателей для этого материала", None))
        codes = ("К", trial.base, variant)
        exposure = [replicate_values(groups[v, trial.pollutant, trial.material])[1] for v in codes[1:]]
        for function, name, material in sorted(indicators):
            sets = [groups[v, name, material] for v in codes]
            units = {r[2] for group in sets for r in group}
            unit = next(iter(units)) if len(units) == 1 else None
            values = [replicate_values(group) for group in sets]
            control, base, treated = [mean(xs) if xs else None for xs, _, _ in values]
            reason = next((f"{code} — {err}" for code, (_, _, err) in zip(codes, values) if err), "")
            proximity = None
            ids = [keys for _, keys, _ in values]
            if not unit or unit == "Уточнить":
                reason = "Проверьте единицы измерения"
                control = base = treated = None
            else:
                if not reason and (ids[1:] != exposure or len(set.union(*ids)) != 9):
                    reason = "Наборы повторностей не совпадают или пересекаются"
                if all(xs and err in ("", "Только среднее n1") for xs, _, err in values):
                    before, after = abs(base - control), abs(treated - control)
                    proximity = "Ближе" if after < before else "Дальше" if after > before else "Без изменения"
            if status == "Перенос заблокирован":
                reason = "Нагрузка вне диапазона фона"
            elif not reason and status != "Кандидат для проверки":
                reason = status
            elif not reason and not confirmed:
                reason = "Сопоставимость условий не подтверждена"
            delta = low = high = None
            if not reason:
                left, right = values[1][0], values[2][0]
                delta = treated - base
                low, high = min(right) - max(left), max(right) - min(left)
                reason = "По аналогии с опытом. Разброс разностей без оценки вероятности"
            cells = " / ".join(", ".join(r[10] for r in group) or "—" for group in sets)
            rows.append((variant, function, name, material, unit, control, base, treated,
                         delta, low, high, proximity, reason, cells))
    return selected, (TITLE, HEADERS, rows)
