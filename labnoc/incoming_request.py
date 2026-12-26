"""Входящая публичная карточка -> сохранённый запрос и задание ODSES."""
from contextlib import closing
import json
from . import odses_profiles as profiles, workspace_pair as pair


def register(path, document, card, indicator, executor, *, training=False):
    indicator, executor = indicator.strip(), executor.strip()
    if not indicator or not executor or not card.get("uuid") or not card.get("entity"):
        raise ValueError("Укажите исполнителя, показатель и карточку с объектом и UUID.")
    if not document.get("contact"):
        raise ValueError("В карточке нет контакта. Запросите актуальную карточку у отправителя.")
    request = dict(card=card, contact=document["contact"], publisher=document["publisher"],
                   executor=executor, indicator=indicator, training=training)
    key = pair.digest(pair.dumps(request).encode("utf8"))
    with closing(pair.connect(path, True)) as db:
        prior = db.execute("""SELECT id FROM observation_search
            WHERE json_extract(criteria,'$.reference.request_key')=? LIMIT 1""", (key,)).fetchone()
    if prior:
        return prior[0]
    profile = profiles.custom_profile("Вариант опыта", card["environment"] or card["entity"], None)
    profile.update(code="Входящий · " + ("Рассвет" if training else card["entity"]),
                   incoming=request, request_key=key)
    return profiles.search(path, profile, indicator)[0]


def load(path, search):
    with closing(pair.connect(path, True)) as db:
        raw, = db.execute("SELECT criteria FROM observation_search WHERE id=?", (search,)).fetchone()
    return fields(json.loads(raw)["reference"]["incoming"])


def fields(request):
    card = request["card"]
    source = f"Карточка {card['uuid']} · {request['publisher']} · {request['contact']}"
    data = dict(project="Входящий запрос · " + card["entity"], author=request["publisher"],
                executor=request["executor"], indicator=request["indicator"], unit="", method="",
                environment=card["environment"] or card["entity"], goal=card["description"] or "",
                hypothesis=card["hypothesis"] or "", axes="", variants="", control="",
                questions=source + "\nСогласовать метод, предел обнаружения, объём проб, сроки и права на результаты.")
    if request["training"]:
        data.update(project="Учебный запрос · Рассвет → ЮФУ · Ф2",
                    author="Рассвет · условный постановщик",
                    goal="Сравнить содержание ДДТ в семенах горчицы двух вариантов Ф2.",
                    unit="мкг/кг", method="Учебный пример · протокол согласовать до измерений",
                    axes="Обработка", variants="Ф2 без обработки\nФ2 + НК + H₂O₂",
                    control="Ф2 без обработки", plots=3, parallels=1)
    return data
