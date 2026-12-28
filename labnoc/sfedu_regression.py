"""МНК с проверкой на вариантах опыта и вложенным выбором числа факторов."""
import numpy as np

from . import sfedu_factors as factors

METHOD = "МНК · исключение варианта · v2"
PHASES = ("Кущение", "Выход в трубку", "Колошение", "Полная спелость")


def _phase(material):
    name = material.split(" · ")[0]
    if name == "Зерно":
        name = "Полная спелость"
    return PHASES.index(name) if name in PHASES else None


def _fit(x, y, notes=None):
    center, scale = x.mean(axis=0), x.std(axis=0)
    design = np.column_stack((np.ones(len(y)), (x-center)/np.where(scale, scale, 1)))
    coef, _, rank, _ = np.linalg.lstsq(design, y, rcond=1e-10)
    if notes is not None:
        notes.extend([("Ранг с константой", int(rank)), ("Остаточные степени свободы", int(len(y)-rank))])
    if len(y) <= design.shape[1]:
        raise ValueError(f"Недостаточно данных. Нужно хотя бы {design.shape[1]+1} единиц, есть {len(y)}.")
    if rank != design.shape[1]:
        raise ValueError("Есть постоянные или линейно зависимые факторы.")
    if np.ptp(y) == 0:
        raise ValueError("Отклик постоянен.")
    slopes = coef[1:]/scale
    return coef[0]-center @ slopes, slopes


def _select(x, y, variants, nested):
    if not nested:
        return x.shape[1]
    scores = []
    for size in range(1, x.shape[1]+1):
        errors = []
        for variant in np.unique(variants):
            test = variants == variant
            try:
                intercept, slopes = _fit(x[~test, :size], y[~test])
            except ValueError:
                break
            errors.extend(abs(y[test] - (intercept + x[test, :size] @ slopes)))
        else:
            scores.append((float(np.mean(errors)), size))
    if not scores:
        raise ValueError("Во внутренней проверке нет допустимого набора факторов.")
    return min(scores)[1]


def evaluate(groups, response, predictors, *, nonnegative, nested=False, phase=""):
    keys = (response, *predictors)
    notes, cases = [], []

    def stop(message):
        return notes + [("Проверка недоступна", message)], cases, []

    if not predictors or len(set(keys)) != len(keys):
        return stop("Выберите разные факторы, отличные от отклика.")
    notes, cases, matched, common = factors.matched_rows(groups, keys)
    if not cases:
        return stop("Нет полных наблюдений. Проверьте шифры, фазу, материал и пропуски.")
    issue = factors.sample_issue(matched, common)
    if issue:
        return stop(issue[1])
    if len({r[1] for r in cases}) != 1:
        return stop("Оставьте один год.")
    if any(key[3] in ("", "Уточнить", None) for key in keys):
        notes.append(("Единицы измерения", "Требуют уточнения. Проверьте шкалы исходных измерений."))
    if phase and phase not in PHASES:
        return stop("Неизвестная фаза прогноза.")
    materials = [m[common[0]][5] for m in matched]
    limit = _phase(materials[0])
    if phase:
        if limit is not None and _phase(phase) > limit:
            return stop("Выбранная фаза прогноза позже измерения отклика.")
        limit = _phase(phase)
    notes.extend([("Фаза прогноза", phase or "По отклику и подтверждению автора"),
                  ("Подбор", "Вложенный · первые k факторов по MAE" if nested else "Заданный состав"),
                  ("Единиц опыта", len(common)), ("Материал Y", materials[0])])
    for i, key in enumerate(predictors, 1):
        notes.append((f"Материал X{i}", materials[i]))
        when = _phase(materials[i])
        if when is not None and limit is not None and when > limit:
            return stop(f"X{i} получен позже момента прогноза.")
        if (key[2].casefold() == response[2].casefold() and materials[i] == materials[0]
                or all(r[3+i] == r[3] for r in cases)
                or any(matched[i][k][9:12] == matched[0][k][9:12] for k in common)):
            return stop(f"X{i} совпадает с откликом или его источником.")
    variants = np.array([r[2] for r in cases])
    if len(np.unique(variants)) < (3 if nested else 2):
        return stop("Нужно минимум три варианта для вложенной проверки." if nested else "Нужны разные варианты.")
    values = np.array([r[3:3+len(keys)] for r in cases], dtype=float)
    y, x = values[:, 0], values[:, 1:]
    results = []
    context = "Вся выборка"
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            size = _select(x, y, variants, nested)
            intercept, slopes = _fit(x[:, :size], y, notes)
            residuals = y - (intercept + x[:, :size] @ slopes)
            r2 = 1 - residuals @ residuals / np.sum((y-y.mean())**2)
            notes.extend([("Факторов в итоговой модели", size), ("Свободный член", float(intercept))])
            notes.extend((f"Коэффициент X{i}", float(b)) for i, b in enumerate(slopes, 1))
            notes.append(("R² внутри выборки", float(r2)))
            for variant in np.unique(variants):
                context = f"Без варианта «{variant}»"
                test = variants == variant
                size = _select(x[~test], y[~test], variants[~test], nested)
                intercept, slopes = _fit(x[~test, :size], y[~test])
                if nested:
                    notes.append((context + " · первых факторов", size))
                baseline = float(y[~test].mean())
                for j in np.flatnonzero(test):
                    pred = float(intercept + x[j, :size] @ slopes)
                    results.append((*cases[j][:4], pred, baseline, abs(float(y[j])-pred), abs(float(y[j])-baseline)))
    except (ValueError, FloatingPointError, np.linalg.LinAlgError) as exc:
        return stop(f"{context}. {exc}")
    return factors.validation_report(notes, cases, results, nonnegative)
