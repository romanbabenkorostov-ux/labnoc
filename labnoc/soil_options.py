"""Сопоставление измерения участка с фоном одного опыта ЮФУ."""
from contextlib import closing
from typing import NamedTuple

from . import sfedu_analysis, sfedu_archive, sfedu_scenarios
from .soil_sites import GROUPS
from .workspace_pair import connect

# Названия листов ведомости ЮФУ. В § 3.2 две почвы одного опыта в Ботаническом саду.
REPORT = {
    "Мод с почвой НчГРЭС": ("Ф1", "3.1.1 · НчГРЭС"),
    "Мод с почвой Батайского полигон": ("Ф2", "3.1.2 · Батайский полигон"),
    "микрополевой НчГРЭС": ("Ф1", "3.2 · Ботанический сад ЮФУ · почва НчГРЭС"),
    "микрополевой Батайский полигон": ("Ф2", "3.2 · Ботанический сад ЮФУ · почва полигона"),
}


def report_trial(trial):
    return trial.sheet in REPORT and REPORT[trial.sheet][0] == trial.base


class Measurement(NamedTuple):
    site: str
    sample: str
    name: str
    soil: str
    purpose: str
    point: str
    top: float
    bottom: float
    day: str
    sampling: str
    indicator: str
    material: str
    unit: str
    assay: str
    value: float
    source: str

    @property
    def description(self):
        return (f"{self.name} · {self.soil} · {self.purpose}. Точка {self.point}, "
                f"{self.top:g}–{self.bottom:g} см, проба {self.sample} от {self.day}. "
                f"{self.indicator}, {self.material}, {self.value} {self.unit}. "
                f"Отбор — {self.sampling}, анализ — {self.assay}. Источник — {self.source}.")


def measurement(path, site, sample, fields):
    if not fields or fields[0] != GROUPS[0]:
        raise ValueError("Выберите измеренный показатель загрязнения в таблице диагностики.")
    with closing(connect(path, readonly=True)) as db:
        row = db.execute("""SELECT r.site,r.sample,t.name,t.soil,t.purpose,s.point,s.top_cm,s.bottom_cm,
                                   s.sampled,s.method,r.indicator,r.material,r.unit,r.assay,r.value,r.source
                            FROM soil_reading r JOIN soil_site t ON t.id=r.site
                            JOIN soil_sample s ON s.site=r.site AND s.code=r.sample
                            WHERE r.site=? AND r.sample=? AND r.category=? AND r.indicator=?
                            AND r.material=? AND r.unit=? AND r.assay=?""", (site, sample, *fields)).fetchone()
    if not row:
        raise ValueError("У выбранной пробы нет этого измерения. Значение исходной пробы не подставляется.")
    return Measurement(*row)


def mismatch(m, trial):
    if not report_trial(trial):
        return "Опыт не входит в разделы 3.1 и 3.2 итогового отчёта ЛабНОЦ."
    if m.indicator != trial.pollutant:
        return "Не совпадает показатель или форма вещества"
    if m.unit != trial.unit:
        return f"Единица опыта — {trial.unit}. Пересчёт не выполнен"
    if m.material.casefold() != trial.material.casefold():
        return f"Материал опыта — {trial.material}"
    return ""


def archives(path):
    with closing(connect(path, readonly=True)) as db:
        return db.execute("""SELECT digest,name FROM sfedu_archive
            WHERE instr(content,CAST('sfedu28' AS BLOB))>0 ORDER BY rowid DESC""").fetchall()


def load(path, digest):
    data = sfedu_archive.read(path, digest)
    if not data.updated:
        raise ValueError("Нужна ведомость ЮФУ от 28.12.2026 по опытам разделов 3.1 и 3.2.")
    with closing(connect(path, readonly=True)) as db:
        records = sfedu_analysis.rows(data, sfedu_archive.history(db, digest))
    return data, records


def compare_site(records, trial, goal, level, confirmed):
    from .soil_recovery import estimate
    if not report_trial(trial) or level is None:
        raise ValueError("Для прогноза нужны опыт из отчёта и измеренная нагрузка.")
    selected, pages = sfedu_scenarios.compare(records, trial, goal, level)
    extra, page = estimate(records, trial, pages[1][2], confirmed)
    selected.update(extra)
    pages.append(page)
    return selected, pages


RANK = ("Вариант", "Δ нагрузки", "Δ продуктивности", "Δ накопления", "Сравнение по Парето")


def ranking(trial, summary, details):
    """По одному опыту. Знаки целей задаются схемой опыта, веса не назначаются."""
    goals = trial.goals()
    values = {(r[0], r[1]): r[7] for r in details if r[13] == "3 и 3"}
    scores = {}
    rows = []
    for variant, _, status, _ in summary:
        if status != "Кандидат для проверки":
            continue
        delta = [values.get((variant, g[0])) for g in goals]
        if None not in delta:
            scores[variant] = tuple(x * g[-1] for x, g in zip(delta, goals))
    for variant, score in scores.items():
        better = [v for v, other in scores.items() if score != other
                  and all(a >= b for a, b in zip(other, score))]
        status = ("Уступает " + ", ".join(better) if better else
                  "Единственный кандидат" if len(scores) == 1 else "Нет доминирующего конкурента")
        rows.append((variant, *(values[variant, g[0]] for g in goals), status))
    headers = [RANK[0]]
    for label, goal in zip(RANK[1:], goals):
        unit = next((r[4] for r in details if r[1] == goal[0] and r[0] in scores), "")
        headers.append(f"{label}, {unit}" if unit else label)
    return "Сравнение кандидатов", (*headers, RANK[-1]), rows


def evaluate(records, m, trial, goal, confirmed=False):
    issue = mismatch(m, trial)
    if issue:
        raise ValueError(issue)
    return compare_site(records, trial, goal, m.value, confirmed)


def save(path, data, m, trial, goal, selected, author, basis):
    if not basis.strip():
        raise ValueError("Укажите основание сопоставимости условий.")
    fields = (GROUPS[0], m.indicator, m.material, m.unit, m.assay)
    if measurement(path, m.site, m.sample, fields) != m:
        raise ValueError("Паспорт изменился. Откройте подбор заново.")
    issue = mismatch(m, trial)
    if issue:
        raise ValueError(issue)
    return sfedu_analysis.save(path, data, f"Участок {m.name} · {m.sample} · {trial.title}", author,
                               f"{REPORT[trial.sheet][1]}. {m.description} Код участка {m.site}. Приоритет — {goal}. "
                               f"Основание сопоставимости — {basis.strip()}. Требуется опыт с контролем.",
                               selected, scenario=(trial, goal, m.value), site_recovery=m)
