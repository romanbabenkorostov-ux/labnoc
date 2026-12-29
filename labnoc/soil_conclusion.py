"""Заключение по одному сохранённому сценарию и текущему состоянию журнала."""
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal
from html import escape

from . import soil_monitoring as monitor
from .soil_recovery import TITLE, HEADERS
from .soil_sites import GROUPS
from .workspace_pair import connect


def decision(rows, measured, retrospective):
    reasons = []
    missing = [g for g in GROUPS if not any(r[0] == g and r[10] is not None for r in rows)]
    if missing:
        reasons.append("Нет полного сравнения до и после по группам — " + ", ".join(missing) + ".")
    if any(r[10] is None for r in rows):
        reasons.append("Проверьте пропуски и совпадение материала, единиц и методов в таблице расчёта.")
    targets = {(name, material.casefold(), unit) for name, material, unit in measured}
    if not any(r[0] == GROUPS[0] and r[10] is not None and
               (r[1], r[2].casefold(), r[3]) in targets for r in rows):
        reasons.append("Нет полного ряда для загрязнителя, по которому выбрана технология.")
    if retrospective:
        reasons.append("Сценарий сохранён в день обработки или позже. Проверка прогноза задним числом исключена.")
    if not any(r[12] is not None for r in rows):
        reasons.append("Отклонение от прогноза не определено.")
    adverse = [f"{r[1]} ({r[2]})" for r in rows if r[10] is not None and
               ((r[0] == GROUPS[0] and r[10] > 0) or (r[0] == GROUPS[2] and r[10] < 0))]
    if adverse:
        reasons.insert(0, "После поправки на контроль выросло загрязнение или снизилась продуктивность — "
                       + ", ".join(adverse) + ". Проверьте измерения, дозу и условия внесения.")
        return "Проверить необходимость корректировки технологии", reasons
    if reasons:
        return "Дополнить обследование", reasons
    return "Продолжить контроль на независимых повторностях", [
        "Сопоставьте динамику биологических показателей с контрольным уровнем. "
        "Направление изменения активности фермента само по себе не определяет восстановление."]


def coverage(rows):
    for group in GROUPS:
        subset = [r for r in rows if r[0] == group]
        complete = [r[10] for r in subset if r[10] is not None]
        yield (group, len(subset), len(complete), len(subset) - len(complete),
               sum(v < 0 for v in complete), sum(v == 0 for v in complete),
               sum(v > 0 for v in complete), sum(r[12] is not None for r in subset))


def text(value):
    if value is None:
        return "—"
    if isinstance(value, (float, Decimal)):
        return format(value, ".8g").replace(".", ",")
    return escape(str(value))


def table(headers, rows):
    head = "".join(f"<th>{text(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{text(v)}</td>" for v in row) + "</tr>" for row in rows)
    return f"<div><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def render(path, uid):
    with closing(connect(path, True)) as db:
        db.execute("BEGIN")
        site, sample, recorded, pages, candidates, _ = monitor.context(db, uid)
        name, soil, purpose, author, timestamp, criteria, archive, title = db.execute(
            """SELECT s.name,s.soil,s.purpose,a.author,a.recorded,a.criteria,a.archive,a.title
               FROM soil_site s JOIN sfedu_analysis a ON a.id=? WHERE s.id=?""", (uid, site)).fetchone()
        treatment = db.execute("""SELECT variant,reference,applied,target,dose,technique,operator
                                  FROM soil_treatment WHERE analysis=?""", (uid,)).fetchone()
        codes, rows, forecasts = (sample,), [], []
        if not treatment:
            action = "Подготовить контрольный опыт" if candidates else "Уточнить условия подбора"
            reasons = ["Обработка не зарегистрирована. Оценить фактическое изменение пока нельзя."]
        else:
            variant, reference, applied, target, dose, technique, operator = treatment
            codes = (sample, reference)
            forecasts = [r for r in pages[TITLE] if r[0] == variant]
            measured = {tuple(r[2:5]) for r in pages.get("Показатели", [])
                        if r[0] == variant and r[1] == "Снижение нагрузки"}
            if date.fromisoformat(target) > date.today():
                action, reasons = "Дождаться срока контроля", ["Запланирован повторный отбор в обеих точках."]
            else:
                try:
                    codes, rows = monitor.compare(db, uid)
                except ValueError as exc:
                    action, reasons = "Проверить связь проб", [str(exc)]
                else:
                    action, reasons = decision(rows, measured, recorded >= date.fromisoformat(applied))
        samples = []
        readings = []
        roles = ("Обработка до", "Контроль до", "Обработка после", "Контроль после")
        for role, code in zip(roles, codes):
            info = db.execute("""SELECT s.code,s.point,p.location,s.sampled,s.top_cm,s.bottom_cm,
                                 s.method,s.collector,s.previous FROM soil_sample s JOIN soil_point p
                                 ON p.site=s.site AND p.code=s.point WHERE s.site=? AND s.code=?""",
                              (site, code)).fetchone()
            samples.append((role if treatment else "Исходная", *info))
            readings.extend(db.execute("""SELECT sample,category,indicator,material,value,unit,assay,source
                FROM soil_reading WHERE site=? AND sample=? ORDER BY category,indicator,material""", (site, code)))
    parts = ["""<!doctype html><html lang="ru"><meta charset="utf-8"><title>Заключение по участку</title>
<style>body{font:16px/1.5 'Segoe UI',sans-serif;color:#183636;margin:3%}h1,h2,a{color:#155a4f}
div{overflow:auto}table{border-collapse:collapse;font-size:14px}td,th{padding:.45em;border:1px solid #acc9c2}
th{background:#e2eeeb}p{overflow-wrap:anywhere}nav a{margin-right:1em}
@media print{@page{size:A4 landscape;margin:10mm}nav{display:none}div{overflow:visible}
table{width:100%;font-size:8pt;overflow-wrap:anywhere}tr{break-inside:avoid}h2{break-after:avoid}}</style>""",
        f"<h1>Заключение по участку «{text(name)}»</h1>",
        f"<p>{text(soil)} · {text(purpose)} · Сформировано {datetime.now():%d.%m.%Y %H:%M}</p>",
        '<nav><a href="#calc">Расчёт</a><a href="#samples">Пробы</a><a href="#source">Сценарий ЮФУ</a></nav>',
        f"<h2>{action}</h2>", *[f"<p>{text(r)}</p>" for r in reasons],
        "<p>Одна пара точек не подтверждает причинный эффект, безопасность продукции или допустимость новой дозы. "
        "Экспериментальные пороги ИПБС требуют отдельной проверки формы и дополнительной массы вещества.</p>"]
    if treatment:
        parts.extend(["<h2>Технологическая карта выполненной обработки</h2>",
                      f"<p>Исходная проба {text(sample)}, контроль без обработки {text(reference)}. "
                      "Доза и способ внесения приведены по журналу участка. "
                      "Для нового применения требуется утверждённый регламент.</p>"])
        parts.append(table(("Вариант", "Технология", "Внесение", "Срок контроля", "Доза", "Способ", "Исполнитель"),
                           [(variant, candidates.get(variant), applied, target, dose, technique, operator)]))
    parts.append('<h2 id="calc">Сопоставление с контролем</h2>')
    if rows:
        groups = {r[0] for r in rows if r[10] is not None}
        parts.extend(["<h3>Полнота контроля по группам</h3>",
                      f"<p>Есть полный ряд хотя бы для одного показателя в {len(groups)} из {len(GROUPS)} групп. "
                      "Это оценка полноты, а не балл здоровья почвы.</p>",
                      table(("Группа", "Показателей с учётом методик", "Полных рядов", "Неполных",
                             "Δ < 0", "Δ = 0", "Δ > 0", "Сверено с прогнозом"), coverage(rows)),
                      "<p>Знак Δ показывает направление разности изменений по полным рядам. "
                      "Ноль показателей означает отсутствие данных. Рост биологической активности "
                      "сам по себе не доказывает восстановление.</p>"])
        parts.extend(["<p>Разность после — обработка минус контроль. Разность изменений учитывает также исходную "
                      "разность. Отклонение от прогноза рассчитывается по разности после обработки. "
                      "Прочерк означает отсутствие оценки.</p>", table(monitor.HEADERS[:-1], [r[:-1] for r in rows])])
    else:
        parts.append("<p>Нет результатов для расчёта.</p>")
    parts.extend(['<h2 id="samples">Пробы и измерения</h2>',
        table(("Роль", "Шифр", "Точка", "Место", "Дата", "От, см", "До, см", "Метод отбора", "Исполнитель", "Предыдущая"), samples),
        table(("Проба", "Группа", "Показатель", "Материал", "Значение", "Ед.", "Метод", "Источник"), readings),
        '<h2 id="source">Основание выбора</h2>', f"<h3>{text(title)}</h3><p>{text(criteria)}</p>",
        f"<p>Автор сценария — {text(author)}. Запись от {text(timestamp)}. Участок {text(site)}. "
        f"Сценарий {text(uid)}. Архив ЮФУ SHA-256 {text(archive)}.</p>",
        table(("Условие", "Значение"), pages.get("Итоги", [])),
        table(("Вариант", "Технология", "Решение", "Основание"), pages["Варианты"])])
    if forecasts:
        parts.extend(["<h2>Оценки по аналогии с опытом ЮФУ</h2>", table(HEADERS, forecasts)])
    return "".join(parts) + "</html>"
