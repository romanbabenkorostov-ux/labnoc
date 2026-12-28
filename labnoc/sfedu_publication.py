"""Один набор чисел для раздела 3.4, веб-отчёта и презентации."""
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple
import json

from . import sfedu_analysis as model, sfedu_archive, sfedu_cca, sfedu_models, sfedu_scenarios
from . import sfedu_transfer, workspace_pair as pair


class Page(NamedTuple):
    topic: str
    title: str
    lead: str
    columns: tuple
    rows: list
    note: str
    refs: str


def number(x):
    if x is None:
        return "—"
    return format(x, ".4g").replace(".", ",")


def scenario(report, ref):
    pages = {name: rows for name, _, rows in report}
    info = dict(pages["Итоги"])
    details = pages["Показатели"]
    priority = info["Приоритет"]
    focus = [r for r in details if r[1] == priority]
    best = (min if priority.startswith("Снижение") else max)(
        (r for r in focus if r[6] is not None), key=lambda r: r[6], default=None)
    title = info["Опыт"].replace("Восстановление · ", "").replace("Мод с почвой Батайского полигон",
            "Батайск · модельный опыт").replace("Мод с почвой НчГРЭС", "НчГРЭС · модельный опыт")
    title = title.replace("микрополевой Батайский полигон", "Батайск · микрополе").replace(
        "микрополевой НчГРЭС", "НчГРЭС · микрополе").replace("Агроценоз · ", "")
    base = info["Фон без обработки"]
    lead = f"Приоритет — {priority.lower()}. Сравнение с фоном {base}."
    if best and best[5] is not None:
        lead += (f" {'Минимум' if priority.startswith('Снижение') else 'Максимум'} среди обработок у {best[0]} "
                 f"({number(best[6])} против {number(best[5])} {best[4]} на фоне).")
    goals = [r for r in details if r[0] == focus[0][0]]
    labels = {"Снижение нагрузки": "В почве", "Снижение накопления": "В побегах", "Продуктивность": "Урожайность"}
    columns = ["Вариант"] + [labels.get(r[1], r[1]) + ", " + r[4] for r in goals] + ["Вывод"]
    if "ризосфер" in title.lower():
        columns[1] = "В ризосфере, " + goals[0][4]
    rows = [(base, *(number(r[5]) for r in goals), "Фон")]
    for code, _, status, _ in pages["Варианты"]:
        rows.append((code, *(number(r[6]) for r in details if r[0] == code), status))
    note = " ".join(dict.fromkeys(r[3] + "." for r in pages["Варианты"] if r[2] == "Недостаточно данных"))
    if any(r[2] == "Перенос заблокирован" for r in pages["Варианты"]):
        note = info["Область применения"]
    if not note and best:
        note = next(r[3] for r in pages["Варианты"] if r[0] == best[0])
        note += ". Нужна проверка на новом участке и анализ продукции."
    if not note:
        note = ("Измерение в почве не устанавливает безопасность зерна. Компромисс означает ухудшение хотя бы одного среднего."
                if base == "К" else "Для переноса на участок нужен независимый опыт с контролем и анализ продукции.")
    if best and best[8] is not None:
        lead += f" Разница {number(best[8])} %."
    if base == "К":
        title += " см"
    return Page("Сценарии  /  "+info["Показатель нагрузки"], title, lead, tuple(columns), rows, note, ref)


def model_pages(entries):
    groups = defaultdict(list)
    for node, data, ref in entries:
        groups[tuple(data["response"][2:])].append((node, data, ref))
    for (outcome, unit), group in groups.items():
        for offset in range(0, len(group), 5):
            part = group[offset:offset+5]
            rows, refs = [], []
            for node, data, ref in part:
                stats = dict(data["notes"])
                count = stats.get("Факторов в итоговой модели", len(data["predictors"]))
                size = str(count) + ("*" if data.get("options", {}).get("nested") else "")
                title = node.title.removeprefix("Регрессия · ").removeprefix("Модель · ").replace(
                    "Мод с почвой ", "").replace("Зерноград · NPK · ", "").replace(" · один сезон", "")
                verdict = stats["Решение"].split(".")[0].replace("Кандидат для независимой проверки", "Кандидат")
                rows.append((ref+" · "+title, size, number(stats["R² внутри выборки"]), number(stats["MAE модели"]),
                             number(stats["MAE среднего"]), verdict))
                refs.append(ref)
            rejected = sum(r[-1] != "Кандидат" for r in rows)
            note = (f"Не рекомендовано моделей в таблице — {rejected} из {len(rows)}. "
                    "Кандидаты требуют независимой проверки. Сравнение допустимо на одинаковых наблюдениях.")
            if outcome == "ДДТ" and rejected:
                note = "Для ДДТ отрицательные прогнозы физически невозможны. Сравните MAE с ошибкой среднего, даже если R² высокий."
            if len(part) == 1:
                note = "Факторы — " + ", ".join(k[2] for k in data["predictors"][:count]) + ". " + stats["Решение"]
            yield Page("Модели  /  проверка по вариантам", f"{outcome}, {unit}",
                       "Каждый вариант исключали целиком. MAE — средняя абсолютная ошибка в единицах отклика. "
                       "R² описывает подгонку. Звёздочкой отмечен вложенный подбор числа факторов.",
                       ("Выборка", "Число X", "R²", "MAE", "База", "Решение"), rows, note, " · ".join(refs))


def collect(path, cca=None, only=None):
    pages, entries, sources, plots = [], [], [], []
    with closing(pair.connect(path, True)) as db:
        db.execute("BEGIN")
        for digest, in db.execute("SELECT DISTINCT archive FROM sfedu_analysis ORDER BY archive"):
            nodes, links = model.graph(db, digest)
            versions = sfedu_models.registry(path, digest)
            for node in nodes.values():
                if only and only != node.uid:
                    continue
                saved = db.execute("SELECT results FROM sfedu_groups WHERE sample=? AND method=?",
                                   (node.uid, sfedu_scenarios.VERSION)).fetchone()
                if not saved:
                    continue
                report = json.loads(saved[0])
                ref = f"С{len(pages)+1}"
                pages.append(scenario(report, ref))
                sources.append((ref, node.title, digest, node.uid, "", node.criteria))
                if cca and dict(report[0][2])["Фон без обработки"] == "К":
                    plots = sfedu_cca.verify(cca, model.snapshot(node))
            for uid, data in versions.items():
                if only and only != uid:
                    continue
                node = nodes[data["sample"]]
                sfedu_models.reproduce(node, data)
                ref = f"М{len(entries)+1}"
                entries.append((node, data, ref))
                sources.append((ref, node.title, digest, node.uid, uid,
                                " / ".join(k[2] for k in data["predictors"]) + " · " + data["assumptions"]))
            if only:
                continue
            for (hypothesis, sample), (kind, history) in links.items():
                if kind in (model.REMOVE, model.CONFLICT) or not nodes[hypothesis].title.startswith("Перенос ·"):
                    continue
                reason = sfedu_archive.current(history)[0][5]
                fields = dict(line.split(" — ", 1) for line in reason.splitlines() if " — " in line)
                if "ID модели" not in fields:
                    continue
                data = versions[fields["ID модели"]]
                notes, _, _ = sfedu_transfer.check(nodes[data["sample"]], data, nodes[sample])
                info = dict(notes)
                if kind != info["Решение"] or fields["ID проверки"] != sample:
                    raise ValueError("Пересмотрите расхождение решения по переносу с сохранённой проверкой.")
                ref = "П" + hypothesis[-6:]
                rows = [(k, number(info[k])) for k in ("MAE модели", "MAE среднего", "MAE прошлого Y",
                        "RMSE модели", "Вне диапазона X") if info[k] is not None]
                title = info["Проверка"].replace("микрополевой ", "").replace("Батайский полигон", "Батайск")
                if title.startswith("Повторные"):
                    title = data["response"][1].removeprefix("Мод с почвой ").replace("Батайского полигон", "Батайск")+" · "+title
                result = {"Поддерживает": "Критерий выполнен", "Противоречит": "Критерий не выполнен",
                          "Недостаточно данных": "Недостаточно данных"}[kind]
                pages.append(Page("Перенос  /  "+info["Отклик"], title,
                    f"Проверено единиц — {info['Проверено']}, исключено пересечений — {info['Исключено пересечений']}. "
                    f"Критерий — {info['Критерий']}.", ("Показатель", "Значение"), rows,
                    f"{result}. {info['Ограничение']} Исходная проверка — {info['Исходная проверка']}.", ref))
                sources.append((ref, nodes[hypothesis].title, digest, sample, data["uid"], hypothesis))
    if not pages and not entries:
        raise ValueError("В базе нет сохранённых сценариев или проверенных паспортов моделей.")
    if cca and not plots:
        raise ValueError("Для сверки с CCA нужен сохранённый сценарий Зернограда.")
    pages.sort(key=lambda p: p.topic.startswith("Перенос"))
    pages.extend(model_pages(entries))
    return pages, sources, plots


def publish(path, destination, cca=None, only=None):
    from .sfedu_publication_formats import render
    pages, sources, plots = collect(path, cca, only)
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError("Папка отчёта уже существует. Выберите новое имя.")
    with TemporaryDirectory(dir=destination.parent) as tmp:
        folder = Path(tmp)/"report"
        folder.mkdir()
        render(folder, pages, sources, plots)
        folder.rename(destination)
