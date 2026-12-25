"""Сопоставление вариантов проверенной редакции ЮФУ от 25 декабря."""
from collections import defaultdict
from statistics import mean

from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import coordinate_from_string

from .sfedu_dec25 import LAYOUT, summary_only
from .sfedu_factors import numeric

VERSION = "ЮФУ 25.12.2026 / 1"
COMBO = "НК+H2O2"
VARIANTS = ("К", "Ф", "Х", "НС", "НК", COMBO)
SOIL = ("почва", "ризосфера")
COLUMNS = ("Серия", "Год", "Объект", "Показатель", "Единица")
COMPARE = ("База", "НК + H₂O₂", "Δ", "Δ, %", "База n1", "Сочетание n1",
           "По n1, %", "Диапазоны", "Направление")
TOPICS = {5: "ПАУ", 6: "Металлы", 7: "Пестициды", 8: "Свойства почвы",
          9: "Биология", 10: "Питание", 11: "Растения", 12: "Структура"}


def columns():
    for sheet, (_, fields, start, blocks) in LAYOUT.items():
        for table, count in blocks:
            for i in range(count):
                yield (sheet, get_column_letter(start+i)), (len(fields) == 3, table, i)
            start += count


PROFILE = dict(columns())


def percent(value, base):
    if value is not None and base:
        return 100 * (value - base) / base


def compare(values, base, scale):
    a, b = mean(values), mean(base)
    delta = a - b
    limits = "Только средние"
    direction = "Недостаточно записей"
    if len(values) == len(base) == 3:
        limits = ("Ниже" if max(values) < min(base) else
                  "Выше" if min(values) > max(base) else "Перекрытие")
        direction = "Смена знака" if delta * (values[0] - base[0]) < 0 else "Совпадает"
        if not delta or values[0] == base[0]:
            direction = "Есть равенство"
    return (b, a, delta, percent(a, b) if scale else None, base[0], values[0],
            percent(values[0], base[0]) if scale else None, limits, direction)


def collect(records):
    groups = defaultdict(lambda: defaultdict(dict))
    labels = {}
    skipped = 0
    for (sid, sheet, addr), row in records.items():
        if sid != 9:
            continue
        col, _ = coordinate_from_string(addr)
        if (sheet, col) not in PROFILE or not numeric(row[1]):
            raise ValueError(f"Проверьте показатель и число в {sheet} {addr}")
        micro, table, _ = PROFILE[sheet, col]
        obj = row[5].lower()
        crop = micro and table == 11
        if crop:
            obj = "растения / делянка"
        key = sheet, 2026 if micro else row[3], obj, col
        variant = row[4].partition("+")[2] or ("К" if row[4] == "К" else "Ф")
        rep = row[6]
        group = groups[key][variant]
        if variant not in VARIANTS or rep not in ("n1", "n2", "n3"):
            raise ValueError(f"Неизвестный вариант или повторность в {sheet} {addr}")
        if rep in group:
            other = group[rep]
            if not crop or other[1] != row[1] or other[5] == row[5]:
                raise ValueError(f"Неоднозначная повторность в {sheet} {addr}")
            skipped += 1
            if row[5].lower() != "корни":
                continue
        group[rep] = row
        labels[key] = (row[0].replace("КОК", "КОЕ"), "см" if row[0].startswith("Высота") else row[2])
    if not groups:
        raise ValueError("Выберите данные четырёх серий ЮФУ от 25 декабря")
    return groups, labels, skipped


def sample_values(variants, prefix, sheet, table, index, micro, raw, issues):
    obj = prefix[2]
    samples = {}
    for variant, group in sorted(variants.items()):
        values = tuple(group[r][1] for r in sorted(group))
        excluded = (micro and table == 7 and index in (1, 2)
                    and variant == "К" and obj == "ризосфера")
        if excluded:
            note = "Спорный контроль исключён"
        elif len(group) != (1 if summary_only(sheet, table) else 3) or "n1" not in group:
            note = "Неполная группа исключена"
        else:
            samples[variant] = values
            note = "Среднее ЮФУ" if len(values) == 1 else "Три записи"
            if len(values) == 3 and abs(2*values[0]-values[1]-values[2]) < 1e-8:
                note = "n1 равно среднему трёх"
        if variant not in samples:
            issues.append((*prefix, variant, note))
        raw.append((*prefix, variant, *(group[r][1] if r in group else None
                                        for r in ("n1", "n2", "n3")),
                    mean(values) if variant in samples else None, note,
                    ", ".join(group[r][10] for r in sorted(group)), sheet))
    return samples


def summarize(records, skipped, variants, raw, changes, issues, pollutants, field):
    overview = [
        ("Методика", VERSION),
        ("Сочетания / группы", f"{len(variants)} / {len(raw)}"),
        ("Повторные записи урожая и морфометрии", f"Исключено {skipped}"),
        ("Вне профиля 25 декабря", str(sum(k[0] != 9 for k in records))),
        ("Смена знака относительно фона", str(len(changes))),
        ("Исключения и пропуски", str(len(issues))),
    ]
    if pollutants:
        low = sum(r[7] < r[5] for r in pollutants)
        overview.append(("Загрязнители почвы", f"Ниже фона в {low} из {len(pollutants)} сравнений"))
    for series in sorted({r[0] for r in pollutants}):
        rows = [r for r in pollutants if r[0] == series]
        for j, caption in [(5, "фона"), (6, "НК")]:
            pairs = [r for r in rows if r[j] is not None]
            if pairs:
                low = sum(r[7] < r[j] for r in pairs)
                overview.append((series, f"Ниже {caption} в {low} из {len(pairs)} сравнений отдельных веществ в почве"))
    for row in field:
        if row[3].startswith("Урожайность"):
            overview.append((row[0], f"Урожайность к фону {row[7]:+.3g} {row[4]}"))
    for row in variants:
        trait = row[3].startswith(("Урожайность", "Субстрат-индуцированное дыхание"))
        if row[0].startswith("Микрополе") and trait and row[13] is not None:
            overview.append((row[0], f"{row[3].split(',')[0]} при НК + H₂O₂ составляет {row[13]:.1f} % от контроля"))
    for row in pollutants:
        if row[7] > row[5]:
            overview.append((row[0], f"{row[1]}, {row[2]}, {row[3]} выше фона ({row[7]:.5g} против {row[5]:.5g})"))
    return overview


def calculate(records):
    groups, labels, skipped = collect(records)
    raw, variants, field, model, changes, pollutants, issues = [], [], [], [], [], [], []
    treatments = []
    topics = defaultdict(list)
    effects = defaultdict(dict)
    triples = 0
    for key in sorted(groups):
        sheet, year, obj, col = key
        micro, table, index = PROFILE[sheet, col]
        name, unit = labels[key]
        title = ("Микрополе" if micro else "Модель") + (" Ф1" if "НчГРЭС" in sheet else " Ф2")
        prefix = title, year, "вне ризосферы" if obj == "почва" else obj, name, unit
        scale = name.strip().lower() not in ("рн", "ph")
        samples = sample_values(groups[key], prefix, sheet, table, index, micro, raw, issues)
        means = {v: mean(nums) for v, nums in samples.items()}
        result = means.get(COMBO)
        base = means.get("Ф")
        control = means.get("К")
        line = (*prefix, *(means.get(v) for v in VARIANTS),
                result-base if base is not None and result is not None else None,
                percent(result, base) if scale else None,
                100*result/control if scale and control and result is not None else None)
        variants.append(line)
        topics[TOPICS[table]].append(line)
        if base is not None:
            for v in VARIANTS[2:]:
                if v in samples:
                    treatments.append((*prefix, v, *compare(samples[v], samples["Ф"], scale)))
        if result is None or base is None:
            issues.append((*prefix, "Ф / сочетание", "Нужны фон и сочетание"))
            continue
        diff = compare(samples[COMBO], samples["Ф"], scale)
        triples += len(samples[COMBO]) == len(samples["Ф"]) == 3
        if diff[-1] == "Смена знака":
            changes.append((*prefix, *diff))
        nk = compare(samples[COMBO], samples["НК"], scale) if "НК" in samples else None
        if micro:
            field.append((*prefix, *diff))
        elif nk:
            model.append((*prefix, *nk))
        if obj in SOIL:
            if not micro:
                effects[title, col, name, unit][year, obj] = diff[2]
            if table == 7 or (table == 5 and index < 15):
                pollutants.append((*prefix, base, means.get("НК"), result, diff[3],
                                   diff[7], nk[3] if nk else None, nk[7] if nk else None))
    years = []
    for (title, col, name, unit), group in effects.items():
        if len(group) == 4:
            a, b, c, d = (group[y, m] for y in (2025, 2026) for m in SOIL)
            years.append((title, name, unit, a, b, c, d, b-a, d-c, (d-c)-(b-a), d-b))
    overview = summarize(records, skipped, variants, raw, changes, issues, pollutants, field)
    overview.insert(5, ("Пар с тремя записями в обоих вариантах", str(triples)))
    notes = [
        ("Фон", "Необработанная почва той же серии, года и объекта. К - контроль. НК - нанокомпозит."),
        ("Сравнение", "НК + H₂O₂ минус база. Процент от базы не определён для pH и нулевой базы."),
        ("Обозначения", "Х - хелатор, НС - наносорбент. Подвижные фосфор и калий выражены как P₂O₅ и K₂O."),
        ("Объекты", "Микрополе - 2026 г. Одинаковые показатели делянки учтены один раз. Высота в см."),
        ("Повторности", "Одиночное n1 в источнике - среднее ЮФУ. Три записи усреднены описательно."),
        ("Смена знака", "Направление разности с фоном по n1 противоположно разности средних."),
        ("Достаточность", "Диапазоны наблюдений не являются доверительными интервалами. Независимость не установлена."),
        ("Загрязнители", "Только отдельные ПАУ и пестициды в почве. Сравнения не являются независимыми опытами."),
        ("Год и зона", "Δ к фону. Зоны - ризосфера минус остальная почва. Годы - 2026 минус 2025."),
    ]
    wide = COLUMNS + (*VARIANTS, "Δ к фону", "Δ к фону, %", "Сочетание / К, %")
    return [
        ("Итоги", ("Показатель", "Результат"), overview),
        ("Все варианты", wide, variants),
        ("Способы обработки", COLUMNS + ("Вариант", "Фон", "Среднее", "Δ", "Δ, %", "Фон n1",
                                         "Вариант n1", "По n1, %", "Диапазоны", "Направление"), treatments),
        ("Микрополе", COLUMNS + COMPARE, field),
        ("НК и сочетание", COLUMNS + COMPARE, model),
        ("Смена знака", COLUMNS + COMPARE, changes),
        ("Загрязнители", COLUMNS + ("Фон", "НК", "Сочетание", "К фону, %", "К фону", "К НК, %", "К НК"), pollutants),
        ("Год и зона", ("Серия", "Показатель", "Единица", "Вне 2025", "Ризо 2025", "Вне 2026",
                       "Ризо 2026", "Зоны 2025", "Зоны 2026", "Смена контраста", "Годы в ризосфере"), years),
        ("Группы", COLUMNS + ("Вариант", "n1", "n2", "n3", "Среднее", "Статус", "Ячейки", "Лист"), raw),
        ("Проверка", COLUMNS + ("Вариант", "Причина"), issues),
        *((title, wide, rows) for title, rows in sorted(topics.items())),
        ("Методика", ("Раздел", "Правило"), notes),
    ]
