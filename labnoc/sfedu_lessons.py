"""Дополнительные маршруты Ф2. Задания, возвраты и карточки хранятся отдельно."""
from contextlib import closing
from io import BytesIO
from zipfile import BadZipFile
from pathlib import Path
from typing import NamedTuple

from openpyxl import Workbook, load_workbook
from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtWidgets import QComboBox, QFileDialog, QLineEdit, QPushButton, QMessageBox

from . import education, method_drafts, odses_exchange as exchange, odses_profiles, workspace_pair as pair
from . import odses_team as team, odses_transfer as transfer
from .sfedu_dialog import grid, item
from .sfedu_practice import Practice, ROUTES, choice


class Step(NamedTuple):
    title: str
    action: str
    why: str
    hint: str
    answer: str = ""
    other: str = ""


def select(title, value, other, why):
    return Step(title, f"В списке «{title}» выберите «{value}».", why,
                f"Нужен пункт «{value}».", value, other)


def enter(title, value, why):
    return Step(title, f"В поле «{title}» введите {value} и нажмите Enter.", why,
                f"Введите только число {value}, без единиц измерения.", value)


PROJECT = "Учебный проект Ф2 · проверка на новом участке"
OBJECT = "Ризосфера горчицы"
METHOD = "Определение ДДТ в ризосфере"
VARIANTS = "Ф2 без обработки\nФ2 + НК + H₂O₂"
SIMULATED = (330, 340, 335, 155, 165, 160)
LESSONS = {
    "team": [
        select("Кто ставит задачу?", "Постановщик", "Исполнитель",
               "Анна формулирует вопрос о ДДТ в ризосфере и заказывает измерения. В паспорте задания она указана как постановщик."),
        select("Кто определяет схему?", "Руководитель дизайна", "Нормоконтроль",
               "Борис задаёт фон и обработку, по три делянки, одну параллель, единицы измерения и контроль. Параллель не заменяет полевую повторность."),
        select("Роль в задании", "Исполнитель", "Постановщик",
               "Вера получает шесть строк. В «Участники и сверка…» выберите «Новый участник», укажите ФИО и роль. Для нового человека оставьте UUIDv7 пустым. При повторном назначении выберите прежний UUID."),
        select("Кто проверяет оформление?", "Нормоконтроль", "Исполнитель",
               "Глеб сверяет метод, единицы измерения, условия и номера проб. Роли обозначают ответственность. Сами по себе они не ограничивают доступ к файлу."),
        Step("Выдать задание HTML", "Нажмите «Выдать задание HTML» и выберите папку для учебного обмена.",
             "Копия А. Постановщик выдаёт план. Из шести строк создаём подзадание Вере и карточку HTML ODSES со встроенной книгой. В реальной программе выберите подзадание и «Экспорт HTML».",
             "Папка занятия содержит XLSX и HTML. Передайте исполнителю файл «Задание_…_education.html»."),
        Step("Импортировать опыт", "Нажмите «Импортировать опыт». Откройте предложенный файл «Задание_…_education.html», проверьте паспорт и нажмите «Принять в базу».",
             "Копия Б. В обычной программе откройте «Принять результаты» → «В XLSX или HTML ODSES». Здесь в отдельную учебную базу переносится план с ключами строк. Измерений пока нет.",
             "Нужна карточка задания ODSES. Отчёт шага 12, научная реклама и одноимённая книга XLSX не заменяют её."),
        Step("Подготовить возврат", "Нажмите «Подготовить возврат». Сверьте шесть условных чисел в таблице.",
             "Копия Б. Исполнитель заполняет факт в «Среда-окружение» C2 и значения в «Реакция-эффекты» D2-D7. Тренажёр заполняет копию, проверяет и принимает её, затем выгружает HTML возврата.",
             "В рабочей программе примите заполненный XLSX у исполнителя и выберите «Экспорт HTML» в «ODSES · Возвраты»."),
        Step("Проверить и принять возврат", "Нажмите «Проверить и принять возврат». Выберите «Возврат_…_education.html». После сверки нажмите «Принять в базу», затем «Завершить».",
             "Копия А. Нормоконтроль сверяет исполнителя, роль, единицы измерения, шесть проб и условия. При расхождении вернитесь к исполнителю. Приём не подтверждает научную гипотезу.",
             "Учебные значения в мкг/кг по порядку проб: 330, 340, 335, 155, 165, 160. Для проверки используйте «Показать подробности»."),
    ],
    "plan": [
        select("Основание", "Ф2 · Батайский полигон", "Ф1 · НчГРЭС",
               "Здесь планируем анализ почвы у корней. Для входящего запроса на семена выберите маршрут «14 · Карточка коллег» → «Взять в работу…»."),
        select("Объект", OBJECT, "Семена горчицы",
               "Сравниваем ДДТ в почве у корней. Определение в семенах требует отдельного задания."),
        select("Показатель", "ДДТ, мкг/кг", "Урожайность, т/га",
               "Одна книга ODSES соответствует одному показателю. Для урожайности и субстрат-индуцированного дыхания нужны отдельные книги."),
        select("Варианты", "Ф2 без обработки и Ф2 + НК + H₂O₂", "Только Ф2 + НК + H₂O₂",
               "Необработанный загрязнённый фон позволяет оценить различие при внесении нанокомпозита и пероксида."),
        enter("Делянок на вариант", "3", "Это учебная схема с тремя отдельными делянками на каждый вариант. Достаточность повторностей проверяют отдельно."),
        enter("Параллелей на пробу", "1", "Две обработки × три делянки × одна параллель дают шесть строк. Параллель не заменяет независимую делянку."),
        Step("Выдать задание XLSX", "Нажмите «Выдать задание XLSX» и выберите папку для новой книги.",
             "Проверьте шесть строк плана. В книге ODSES будут паспорт, условия, схема и пустой лист результатов. Методика требует согласования.",
             "Имя файла содержит идентификатор задания. Не редактируйте ключи строк."),
        Step("К возврату", "Нажмите «К возврату», чтобы открыть «Принять результаты».",
             "В учебной базе сохранено задание. Для ручного заполнения сделайте копию XLSX, укажите факт в «Среда-окружение» C2 и числа в «Реакция-эффекты» D2-D7.",
             "Можно оставить книгу пустой и выбрать готовый учебный возврат в следующем маршруте."),
    ],
    "results": [
        select("Источник", "Учебный возврат", "Моя заполненная книга",
               "Для тренировки программа создаст заполненную копию последнего учебного задания. При первом запуске доступен готовый план. Числа условные."),
        Step("Загрузить возврат", "Нажмите «Загрузить возврат». Проверьте номер предложенной книги и нажмите «Открыть».",
             "Проверьте шифр задания и шесть проб. При выборе своей книги укажите заполненный XLSX из учебного маршрута планирования.",
             "Рабочие книги ЮФУ принимайте в обычном разделе программы."),
        select("Лист с измерениями", exchange.REACTION, exchange.DESIGN,
               "Лист со схемой задаёт ключи строк. Измеренные значения записывают в D2-D7 на листе реакции."),
        enter("Строк измерений", "6", "В каждом из двух вариантов по три делянки. Пересчитайте строки без заголовка."),
        Step("Проверить книгу", "Нажмите «Проверить книгу».",
             "Проверяются идентификатор задания, неизменность схемы, заполнение условий и значений. Замечания нужно исправить до приёма.",
             "Если есть ошибки, исправьте файл и нажмите «Проверить книгу» ещё раз. Для смены файла вернитесь к загрузке."),
        Step("Принять в учебную базу", "Нажмите «Принять в учебную базу».",
             "Принимается только проверенная версия файла. Повторная проверка защитит от изменений после просмотра.",
             "Учебные значения не попадут в рабочие измерения."),
        Step("Открыть квитанцию", "Нажмите «Открыть квитанцию», сверьте шесть строк и нажмите «Завершить».",
             "Квитанция связывает файл с заданием. Условные числа служат для проверки обмена и не подтверждают научную гипотезу.",
             "Проверьте идентификатор и количество принятых строк."),
    ],
    "methods": [
        select("Объект определения ДДТ", OBJECT, "Надземная часть",
               "Для Ф2 различают три объекта. В этой карточке описывается определение ДДТ в почве у корней."),
        select("Единица измерения содержания ДДТ", "мкг/кг", "мг/кг", "Сверьте единицу измерения с протоколом. 1 мг/кг соответствует 1000 мкг/кг."),
        select("Единица измерения урожайности", "т/га", "мкг/кг", "Урожай учитывают на делянке один раз. Данные разных органов не суммируют."),
        select("Единица измерения СИД", "мкг CO₂/г/ч", "т/га", "СИД показывает, сколько микрограммов CO₂ выделяют микроорганизмы в расчёте на грамм почвы за час после добавления субстрата."),
        select("Документ и редакция", "Запросить у ЮФУ", "Считать согласованными",
               "Одного названия показателя недостаточно. Потребуются протокол, редакция метода и условия определения."),
        Step("Сохранить три черновика", "Нажмите «Сохранить три черновика».",
             "В учебной базе будут созданы карточки и вопросы автору. Они не заменяют утверждённые лабораторные методики.",
             "Проверьте название, единицы измерения и объект каждой строки."),
        Step("Выгрузить справочник", "Нажмите «Выгрузить справочник», выберите папку и сохраните XLSX.",
             "Карточки находятся на листе «Справочник» в строках 7-9. Вопросы для согласования вынесены на отдельный лист.",
             "После сохранения можно перейти к планированию."),
        Step("К планированию", "Нажмите «К планированию», чтобы подготовить задание по ДДТ.",
             "В новом задании будет указана учебная карточка ДДТ. До полевого применения уточните методику.",
             "Можно закончить занятие, нажав «Завершить»."),
    ],
}


def training_folder():
    return Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)) / "F2-practice-v1"


def cards():
    items = [
        (METHOD, "ДДТ", "мкг/кг", OBJECT, "Каковы предел обнаружения и основа пересчёта массы?"),
        ("Учёт урожайности горчицы", "Урожайность", "т/га", "Делянка", "Каковы учётная площадь, вид продукции и влажность при пересчёте урожайности?"),
        ("Определение субстрат-индуцированного дыхания почвенных микроорганизмов", "Субстрат-индуцированное дыхание", "мкг CO₂/г/ч",
         "Почва ризосферы", "Какой субстрат и в какой дозе внесли? Уточните температуру, влажность, время инкубации и способ пересчёта на массу почвы."),
    ]
    return [(f"Ф2 · {i}", [name, metric, unit, "", "Учебный черновик Ф2 · " + obj,
                           "", "", "", obj, question])
            for i, (name, metric, unit, obj, question) in enumerate(items, 1)]


def issue(database, folder, author="Учебный пример"):
    with closing(pair.connect(database, True)) as db:
        draft = db.execute("SELECT title FROM method_draft WHERE title=? AND indicator='ДДТ'", (METHOD,)).fetchone()
    fields = dict(project=PROJECT, author=author, executor="Учебная лаборатория",
                  hypothesis="На Ф2 после обработки содержание ДДТ в ризосфере ниже, чем на фоне.",
                  goal="Проверка различия на независимом участке", indicator="ДДТ", unit="мкг/кг",
                  method=(draft[0] + " · учебный черновик" if draft else METHOD + " · запросить протокол"),
                  axes="Обработка", variants=VARIANTS, control="Ф2 без обработки", environment=OBJECT,
                  questions="Уточните метод, предел обнаружения, дату и глубину отбора.",
                  plots=3, parallels=1)
    profile = odses_profiles.custom_profile(fields["axes"], OBJECT, False)
    search, _ = odses_profiles.search(database, profile, fields["indicator"])
    return exchange.issue(database, search, fields, folder)


def example_return(database, folder, uid=None):
    with closing(pair.connect(database, True)) as db:
        if uid:
            row = db.execute("SELECT workbook FROM odses_order WHERE id=?", (uid,)).fetchone()
            if not row:
                raise ValueError("Повторите импорт задания в копию Б.")
        else:
            row = db.execute("SELECT workbook FROM odses_order ORDER BY issued DESC LIMIT 1").fetchone()
    if not row:
        row = (education.named_order(issue(database, folder)).read_bytes(),)
    with closing(load_workbook(BytesIO(row[0]))) as book:
        book[exchange.ENVIRONMENT]["C2"] = book[exchange.ENVIRONMENT]["B2"].value
        for i, value in enumerate(SIMULATED, 2):
            book[exchange.REACTION][f"D{i}"] = value
            book[exchange.REACTION][f"E{i}"] = "Условное число для обучения"
        target = education.target(folder, "Возврат " + exchange.order_id(book), ".xlsx")
        with target.open('xb') as stream:
            book.save(stream)
    return target


def export_cards(path):
    with closing(Workbook()) as book:
        sheet = book.active
        sheet.title = "Справочник"
        sheet.append(["Учебные черновики Ф2. Требуется согласование с ЮФУ."])
        sheet.append([])
        sheet.append(method_drafts.HEADERS)
        sheet.cell(6, 1, "Ваши методики")
        questions = book.create_sheet("Вопросы")
        questions.append(["Показатель", "Объект", "Вопрос автору"])
        for _, fields in cards():
            sheet.append(fields[:8])
            questions.append([fields[1], *fields[8:]])
        for tab in book:
            tab.freeze_panes = "A4" if tab == sheet else "A2"
            for col in tab.columns:
                tab.column_dimensions[col[0].column_letter].width = max(len(str(c.value or "")) for c in col) + 6
        with path.open("xb") as stream:
            book.save(stream)


class Lesson(Practice):
    def __init__(self, desktop, topic, *, incoming=None, course=None):
        self.incoming = incoming
        self.topic = topic
        self.lesson = LESSONS[topic]
        if incoming:
            self.lesson = list(self.lesson)
            self.lesson[0] = self.lesson[0]._replace(why="ЮФУ выполняет учебный запрос из Рассвета. Получите шесть условных значений ДДТ в семенах горчицы для выданного задания.")
        self.steps = [s[:4] for s in self.lesson]
        super().__init__(desktop, course=course)

    def build_board(self, form):
        self.targets = []
        for i, spec in enumerate(self.lesson):
            if spec.other:
                widget = choice(spec.title, spec.other, spec.answer)
            elif spec.answer:
                widget = QLineEdit()
                widget.setPlaceholderText(spec.title + " · Enter")
            else:
                widget = QPushButton(spec.title)
            widget.setAccessibleName(spec.title)
            self.targets.append(widget)
            form.addWidget(widget, i//2, i%2, 1, 2 if i%2 == 0 and i+1 == len(self.lesson) else 1)
        self.view = choice("Предпросмотр Ф2")
        self.view.setEnabled(False)
        form.addWidget(self.view, 4, 0, 1, 2)
        self.table = grid("Ф2", ("Показатель", "Единица измерения", "Объект") if self.topic == "methods"
                          else ("Вариант", "Проба", "ДДТ, мкг/кг"))
        form.addWidget(self.table, 5, 0, 1, 2)
        form.setRowStretch(5, 1)

    def begin(self):
        self.environment.setEnabled(False)
        self.environment.setItemText(0, "Учебная база Ф2")
        folder = self.course.folder if self.course else training_folder()
        if self.incoming:
            self.data = pair.discover(folder / "incoming")
        elif self.topic == "team":
            self.data = pair.discover(folder / "office")
            self.partner_db = pair.discover(folder / "performer")
        else:
            self.data = pair.discover(folder)
        self.key = "practice/F2-extra-v1/" + self.topic
        if self.incoming:
            self.key += "/" + self.incoming
        self.last_key = self.key + "/last"
        self.restore()

    def configure(self):
        self.saved = self.saved or {}
        self.skip.setEnabled(bool(self.lesson[self.step].answer))
        self.view.setToolTip("Текущая таблица")
        self.result.setText(self.saved.get("status", ""))
        if self.topic == "results" and self.step >= 2:
            self.banner.setText("Учебная база Ф2 · " + ("Своя книга" if self.saved.get("manual") else "Условные числа")
                                + " · " + Path(self.saved["path"]).name)
        else:
            self.banner.setText("Отдельная учебная база Ф2. «Назад» меняет шаг. Выданные файлы и записи сохраняются.")
        if self.topic == "team":
            self.banner.setText("Две учебные копии «ПочваКонтроль» · А выдаёт и сверяет, Б выполняет. Рабочая база не меняется.")
            if self.step == 7 and not self.saved.get("done"):
                self.finish.setText("Завершить досрочно")
                self.upcoming.setText("Далее · Сверьте шесть строк квитанции.")
            if self.saved.get("done"):
                self.task.setText("Сверьте шесть строк квитанции и нажмите «Завершить».")
                self.targets[7].setText("Завершить")
            else:
                self.targets[7].setText(self.lesson[7].title)
        if self.incoming:
            self.banner.setText("Рассвет → ЮФУ · Учебный запрос · ДДТ в семенах горчицы · Задание " + self.incoming)
            if self.step == 0:
                self.result.setText("Задание выдано. Выберите «Учебный возврат» для проверки именно этой книги.")
        if self.topic == "results" and self.step == 0:
            self.task.setText(self.task.text() + " Для своего задания Ф2 выберите «Моя заполненная книга».")

    def render(self):
        self.table.clear()
        title = "Квитанция · ДДТ в семенах" if self.incoming else "Квитанция · ДДТ в ризосфере"
        self.view.setItemText(0, title if (self.saved or {}).get("opened")
                              else "Предпросмотр Ф2")
        if self.topic == "methods":
            rows = [(f[1], f[2], f[8]) for _, f in cards()]
        elif self.topic == "team" and not self.saved.get("rows"):
            rows = [(name, f"{i}-{j}", "Ожидается") for i, name in enumerate(VARIANTS.splitlines(), 1)
                    for j in range(1, 4)]
        elif self.topic == "plan":
            rows = [(name, f"{i}-{j}", "Заполнит лаборатория")
                    for i, name in enumerate(VARIANTS.splitlines(), 1) for j in range(1, 4)]
        else:
            rows = (self.saved or {}).get("rows", [])
        for row in rows:
            item(self.table, row)
        for col in range(2):
            self.table.resizeColumnToContents(col)

    def undo(self):
        saved = self.saved
        if self.topic == "team" and self.step >= 6:
            self.step -= 1
            for key in ("reply", "reply_hash", "rows", "done"):
                saved.pop(key, None)
            saved["status"] = "Предыдущие файлы и подтверждённые записи сохранены."
            self.refresh()
            return
        if self.topic == "results" and self.step >= 3:
            self.step -= 1
            if isinstance(self.targets[self.step], QLineEdit):
                self.targets[self.step].clear()
            elif isinstance(self.targets[self.step], QComboBox):
                self.targets[self.step].setCurrentIndex(0)
        else:
            super().undo()
            return
        if self.step <= 4:
            saved.pop("digest", None)
            saved["status"] = "Требуется проверка книги."
        if self.step <= 5:
            saved.pop("receipt", None)
            saved.pop("opened", None)
            if self.step == 5:
                saved["status"] = "Книга проверена. Предыдущая квитанция остаётся в учебной базе."
        self.saved = saved
        self.refresh()
    def skip_step(self):
        spec = self.lesson[self.step]
        if spec.answer:
            w = self.targets[self.step]
            if spec.other:
                w.setCurrentText(spec.answer)
            else:
                w.setText(spec.answer)
            self.perform(self.step)
            self.message.setText("Подставлен учебный ответ · " + spec.answer)

    def perform(self, index):
        if self.course and self.topic == "results" and index == 0 and self.targets[0].currentIndex() == 1:
            self.targets[0].setCurrentIndex(0)
            self.message.setText("Для полного курса выберите «Учебный возврат».")
            return
        if index != self.step:
            self.restore()
            self.message.setText("Для изменения ответа нажмите «Назад». " + self.task.text())
            return
        for i, spec in enumerate(self.lesson[:index+1]):
            if spec.answer:
                w = self.targets[i]
                value = w.currentText() if spec.other else w.text().strip()
                if value != spec.answer and not (self.topic == "results" and i == 0 and value == spec.other):
                    self.message.setText(spec.hint)
                    return
        try:
            if not self.lesson[index].answer and not self.action(index):
                return
        except (ValueError, OSError, KeyError, BadZipFile) as exc:
            self.message.setText(str(exc))
            return
        if index < len(self.lesson)-1:
            self.step += 1
        self.refresh()

    def team_step(self, index):
        state = self.saved
        if index == 4:
            folder = QFileDialog.getExistingDirectory(self, "Папка для учебного обмена", str(education.folder(self, "team")))
            if not folder:
                return False
            folder = Path(folder)
            original = issue(self.data, folder, author="Анна · учебный постановщик")
            root = original.stem
            education.named_order(original)
            with closing(pair.connect(self.data, True)) as db:
                plan = team.order(db, root)
                keys = [r[0] for r in exchange.plan_rows(root, plan)]
                people = team.participants(db)
            name = "Вера · учебная лаборатория"
            person = next((uid for uid, who in people.items() if who == name), pair.uuid7())
            task = team.assign(self.data, root, keys, name, person, self.targets[2].currentText(), folder)
            education.named_order(task)
            card = folder / f"Задание_{task.stem}_education.html"
            raw = exchange.order_card(self.data, task.stem)
            with card.open("xb") as stream:
                stream.write(raw)
            education.remember(self, "team", card)
            self.saved = dict(order=task.stem, card=str(card), card_hash=pair.digest(raw),
                              status=f"Копия А · Вера · Исполнитель · 6 проб. Файл задания · {card}")
            return True

        uid = state["order"]
        if index == 6:
            folder = Path(state["card"]).parent
            source = example_return(self.partner_db, folder, uid)
            counts, issues, digest = exchange.check(self.partner_db, source)
            if issues or counts["Число"] != 6:
                raise ValueError("Проверьте шесть проб в учебном возврате.")
            receipt = exchange.receive(self.partner_db, source, expected_digest=digest)
            raw = transfer.export(self.partner_db, receipt)
            result = folder / f"Возврат_{pair.uuid7()}_education.html"
            with result.open("xb") as stream:
                stream.write(raw)
            education.remember(self, "team", result)
            state.update(reply=str(result), reply_hash=pair.digest(raw),
                         status=f"Копия Б · Учебная книга проверена и принята. Файл возврата · {result}")
            with closing(pair.connect(self.partner_db, True)) as db:
                state["rows"] = [[r[1], r[3], r[6]] for r in exchange.receipts(db)[1] if r[-1] == receipt]
            return True

        returning = index == 7
        key = "reply" if returning else "card"
        name, _ = QFileDialog.getOpenFileName(self, "Учебная карточка ODSES", state[key], "HTML ODSES (*.html)")
        if not name:
            return False
        path = Path(name)
        digest = state[key + "_hash"]
        if pair.filehash(path) != digest:
            raise ValueError("Файл изменён или относится к другому шагу. Выберите " + Path(state[key]).name)
        packet, _, _, facts, rows = transfer.unpack(path.read_bytes())
        plan = packet["plan"]
        if packet["order"] != uid or bool(rows) != returning:
            raise ValueError("Проверьте номер задания и вид пакета.")
        dialog = QMessageBox(self)
        dialog.setTextFormat(Qt.PlainText)
        dialog.setWindowTitle("Проверка HTML ODSES")
        dialog.setText("Копия А · Возврат" if returning else "Копия Б · Задание")
        dialog.setInformativeText(
            f"{plan['project']}\n{plan['author']} → {plan['executor']} · {plan['assignment']['role']}\n"
            f"{plan['method']} · {plan['unit']}\n{uid}\n" +
            ("Факт · " + str(facts) + "\n" + ", ".join(r["value"] for r in rows) if rows else
             "Шесть проб без измерений. Проверьте исполнителя и методику."))
        dialog.setDetailedText("\n".join(f"{r[1]} · {r[3]} · {r[0]}" for r in exchange.plan_rows(uid, plan)))
        accept = dialog.addButton("Принять в базу", QMessageBox.AcceptRole)
        dialog.setDefaultButton(dialog.addButton("Вернуться", QMessageBox.RejectRole))
        dialog.exec()
        if dialog.clickedButton() is not accept:
            return False
        receipt = transfer.accept(self.data if returning else self.partner_db, path, digest)
        if returning:
            with closing(pair.connect(self.data, True)) as db:
                state["rows"] = [[r[1], r[3], r[6]] for r in exchange.receipts(db)[1] if r[-1] == receipt]
            state["status"] = f"Копия А · Принято строк: {len(state['rows'])}. Квитанция · {receipt}"
            state["done"] = True
        else:
            state["status"] = "Копия Б · Импортировано задание и шесть проб без результатов. " + uid
        return True

    def action(self, index):
        if self.topic == "team":
            if self.saved.get("done"):
                self.complete()
                return False
            return self.team_step(index)
        if self.topic == "results":
            return self.receive_step(index)
        if index == 7:
            if self.course:
                self.complete()
                return False
            self.navigate(list(ROUTES).index("results" if self.topic == "plan" else "plan"))
            return False
        if self.topic == "plan":
            folder = QFileDialog.getExistingDirectory(self, "Папка задания Ф2", str(education.folder(self, "plan")))
            if not folder:
                return False
            path = issue(self.data, Path(folder))
            self.settings.setValue("plan_order", path.stem)
            path = education.named_order(path)
            self.settings.remove("education/results")
            details = "Сохраните копию для заполнения. Укажите факт в C2 листа «Среда-окружение» и числа в D2-D7 листа «Реакция-эффекты»."
            self.settings.remove("practice/F2-extra-v1/results")
            for page in self.desktop.findChildren(Lesson):
                if page.course is self.course and page.topic == "results" and page.isVisible():
                    page.reset()
                    page.message.setText("Выдано новое задание Ф2. Выберите источник возврата.")
        elif index == 5:
            method_drafts.save(self.data, cards())
            self.saved["status"] = "Три учебные карточки сохранены. Протоколы требуют уточнения."
            return True
        else:
            name, _ = QFileDialog.getSaveFileName(self, "Справочник Ф2", str(education.target(education.folder(self, "methods"), "Методики Ф2", ".xlsx")), "Excel (*.xlsx)")
            if not name:
                return False
            path = Path(name)
            if path.suffix.lower() != ".xlsx":
                path = Path(name + ".xlsx")
            export_cards(path)
            details = "На листе «Справочник» проверьте строки 7-9, затем откройте лист «Вопросы»."
        self.saved["status"] = "Сохранено · " + str(path)
        education.remember(self, self.topic, path)
        self.offer_open(path, details)
        return True

    def return_file(self):
        topic = "incoming" if self.incoming else "results"
        folder = education.folder(self, topic)
        if self.targets[0].currentIndex() == 1:
            previous = self.settings.value("education/" + topic)
            if previous and Path(previous).is_file() and Path(previous).parent == folder:
                return Path(previous)
            plan = self.settings.value("education/plan")
            if not self.incoming and plan and Path(plan).is_file():
                return education.target(folder, "Для заполнения", ".xlsx", content=Path(plan).read_bytes())
            return folder
        order = self.incoming or self.settings.value("plan_order")
        key = self.key + "/prepared"
        prepared = Path(self.settings.value(key) or ".")
        if prepared.parent == folder and prepared.is_file():
            return prepared
        path = example_return(self.data, folder, order)
        self.settings.setValue(key, str(path))
        return path

    def receive_step(self, index):
        state = self.saved
        if index == 1:
            path = self.return_file()
            name, _ = QFileDialog.getOpenFileName(self, "Заполненное учебное задание", str(path), "Excel (*.xlsx)")
            if not name:
                return False
            path = Path(name)
            state["path"] = str(path)
            state["manual"] = self.targets[0].currentIndex() == 1
        path = Path(state["path"])
        if index in (1, 4):
            content = path.read_bytes()
            with closing(load_workbook(BytesIO(content), read_only=True)) as book:
                uid = exchange.order_id(book)
                if self.incoming and uid != self.incoming:
                    raise ValueError("Это книга другого задания. Выберите книгу по запросу из Рассвета.")
                expected = self.settings.value("plan_order")
                if not self.incoming and expected and uid != expected:
                    raise ValueError("Выберите возврат по заданию текущего занятия.")
                education.remember(self, "incoming" if self.incoming else "results", path)
                rows = [[str(r[1]), str(r[5]), str(r[3] if r[3] is not None else "")]
                        for r in book[exchange.REACTION].iter_rows(min_row=2, max_row=7, max_col=6, values_only=True)]
            state.update(rows=rows, status="Задание · " + str(uid))
            self.render()
            if index == 4:
                counts, issues, digest = exchange.check(self.data, path)
                if issues or counts["Число"] != 6 or digest != pair.digest(content):
                    raise ValueError(str(issues[0]) if issues else "Проверьте D2-D7. Требуется шесть чисел в одной версии книги.")
                state.update(digest=digest, status="Проверено шесть чисел. Сверьте таблицу перед приёмом.")
        elif index == 5:
            try:
                receipt = exchange.receive(self.data, path, expected_digest=state["digest"])
            except (ValueError, OSError):
                self.undo()
                raise
            state.update(receipt=receipt, status="Принято шесть измерений в учебную базу.")
        else:
            with closing(pair.connect(self.data, True)) as db:
                rows = [r for r in exchange.receipts(db)[1] if r[-1] == state["receipt"]]
            if not rows:
                raise ValueError("Квитанция не найдена. Повторите проверку.")
            state.update(rows=[[r[1], r[3], r[6]] for r in rows],
                         status=f"Квитанция {state['receipt']} · {len(rows)} строк. Задание {rows[0][0]}")
            state["opened"] = True
        return True
