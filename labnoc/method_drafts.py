"""Черновики методик из формы и книги для почвоведов."""
from contextlib import closing
from io import BytesIO
from zipfile import BadZipFile

from openpyxl import load_workbook

from . import workspace_pair as pair

SECTION = "ODSES · Черновики методик"
HEADERS = ("Методика", "Показатель", "Единица", "Документ", "Описание", "Класс оборудования", "Ключ", "Редакция")
FIELDS = (*HEADERS, "Подробности и условия", "Вопрос автору")
BLANK = ("Методика", "Показатель", "Документ на анализ", "Где применяли", "Основание для условий",
         "Оборудование", "Повторности", "Ответственные", "Вопрос автору")


def validate(values, address):
    for label, value in zip(FIELDS[:3], values[:3], strict=True):
        if not value.strip():
            raise ValueError(f"{address} — заполните поле «{label}».")
    if (values[6].casefold().startswith("demo:") or values[7].casefold() == "демоданные"
            or values[3].upper().startswith("ДЕМО-") or values[0] in
            ("Учебное определение нитратного азота", "Учебное определение влажности")):
        raise ValueError(f"{address} — учебная запись. Укажите свою методику.")
    if any(len(v) > 32767 for v in values):
        raise ValueError(f"{address} — поле слишком длинное для Excel.")


def read_book(path):
    data = path.read_bytes()
    try:
        book = load_workbook(BytesIO(data), read_only=True, keep_links=False)
    except (BadZipFile, KeyError) as exc:
        raise ValueError("Выберите неповреждённую книгу XLSX из раздела методик.") from exc

    def rows(name, start, width):
        sheet = book[name]
        sheet.reset_dimensions()
        for n, cells in enumerate(sheet.iter_rows(min_row=start), start):
            values = []
            for col, cell in enumerate(cells, 1):
                if cell.data_type in ("f", "e") or (col > width and cell.value is not None):
                    raise ValueError(f"{name}!{cell.coordinate} — проверьте столбец, формулу или ошибку Excel.")
                values.append("" if cell.value is None else str(cell.value).strip())
            yield n, (values + [""] * width)[:width]

    cards = []
    with closing(book):
        if "Справочник" not in book.sheetnames:
            raise ValueError("Нет листа «Справочник». Используйте XLSX из раздела «Описать методику».")
        register = rows("Справочник", 3, 8)
        if tuple(next(register, (0, []))[1]) != HEADERS:
            raise ValueError("Проверьте заголовки A3–H3 листа «Справочник».")
        for n, row in register:
            if n in (4, 5) and any(row) and row[6] != f"demo:{n - 3}":
                raise ValueError(f"Справочник!A{n} — перенесите свои методики в строки с 7-й.")
            if n == 6 and (any(row[1:]) or (row[0] and not row[0].startswith("Ваши методики"))):
                raise ValueError("Справочник!A6 — перенесите свои методики в строки с 7-й.")
            if n < 7 or not any(row):
                continue
            address = f"Справочник!A{n}:H{n}"
            validate(row, address)
            cards.append((address, [*row, "", ""]))
        if "Бланк" in book.sheetnames:
            blank = dict(rows("Бланк", 4, 4))
            if tuple(blank.get(i, [""])[0] for i in range(4, 13)) != BLANK:
                raise ValueError("Проверьте названия полей A4–A12 на листе «Бланк».")
            if blank.get(13) != ["Условие", "Обязательно", "План", "Факт и источник"]:
                raise ValueError("Проверьте заголовки A13–D13 листа «Бланк».")
            entries = [blank[i][3] for i in range(4, 13)]
            conditions = []
            for n, row in blank.items():
                if n < 14 or not any(row):
                    continue
                if not row[0] or row[1].casefold() not in ("да", "нет"):
                    raise ValueError(f"Бланк!A{n}:B{n} — укажите условие и обязательность «Да» или «Нет».")
                conditions.append(f"{row[0]} · обязательно — {row[1]} · план — {row[2]} · факт и источник — {row[3]}")
            if any(entries) or conditions:
                if len(cards) > 1:
                    raise ValueError("Подробный «Бланк» относится к одной методике. Сохраните отдельную книгу с одной строкой справочника.")
                if not cards:
                    cards.append(("", [entries[0], entries[1], "", entries[2], "", "", "", "", "", ""]))
                address, values = cards[0]
                details = [f"{k} — {v}" for k, v in zip(BLANK, entries) if v and k != "Вопрос автору"]
                values[8:] = ["\n".join(details + conditions), entries[-1]]
                cards[0] = ((address + " + " if address else "") + "Бланк!D4", values)
    if not cards:
        raise ValueError("Учебные строки не загружаются. Заполните «Справочник» со строки 7 или лист «Бланк».")
    return pair.digest(data), cards


def save(database, cards, source=None, digest=""):
    if source and pair.filehash(source) != digest:
        raise ValueError("Книга изменилась после проверки. Откройте её заново.")
    added = 0
    with closing(pair.connect(database)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        for address, values in cards:
            validate(values, address)
            uid = pair.digest(pair.dumps(values).encode())
            added += db.execute("""INSERT INTO method_draft VALUES (?,?,?,?,?,?,?,?,?,?,?)
                                   ON CONFLICT(id) DO NOTHING""", (uid, *values)).rowcount
            db.execute("INSERT INTO method_origin VALUES (?,?,?,?) ON CONFLICT DO NOTHING",
                       (uid, digest, source.name if source else "Ввод в программе", address))
            questions = [values[9]]
            for label, index in (("Методика", 0), ("Документ на анализ", 3)):
                prefix = label + " — "
                for line in values[8].splitlines():
                    if line.startswith(prefix) and line[len(prefix):] != values[index]:
                        questions.append(f"Поле «{label}» расходится с подробной карточкой. Что подтвердить?")
            if not values[3]:
                questions.append("Какой документ и редакция использованы для анализа?")
            if values[6]:
                refs = db.execute("""SELECT m.title,t.label_ru,m.unit FROM odses_method m
                    LEFT JOIN odses_ontology_term t ON t.id=m.result_term_id AND t.batch=m.batch
                    WHERE m.id=? AND (?='' OR m.batch=?)
                    UNION SELECT title,indicator,unit FROM method_draft WHERE method_key=? AND edition=? AND id<>?""",
                    (values[6], values[7], values[7], values[6], values[7], uid))
                if any(row != tuple(values[:3]) for row in refs):
                    questions.append(f"Для ключа {values[6]} расходятся название, показатель или единица измерения. Какую запись подтвердить?")
            for question in questions:
                if question:
                    db.execute("INSERT INTO method_question(draft,question) VALUES (?,?) ON CONFLICT DO NOTHING",
                               (uid, question))
    return added
