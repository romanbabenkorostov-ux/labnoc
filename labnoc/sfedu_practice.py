"""Сквозной практикум Ф2. В учебной среде все изменения живут в памяти."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QSignalBlocker, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QRegion
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog,
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar,
    QPushButton, QScrollArea, QVBoxLayout, QWidget)

from . import sfedu_analysis as model, sfedu_archive as archive, sfedu_groups as groups
from . import workspace_pair as pair
from .sfedu_dialog import ARCHIVE_NAME, grid, item
from .sfedu_dec25 import LAYOUT
from . import education
from .training_cases import briefing, check_result

SHEET = "микрополевой Батайский полигон"
TITLE = "Ф2. Горчица и ДДТ, 2026"
QUESTION = "На Ф2 при внесении НК и H₂O₂ содержание ДДТ в ризосфере ниже, а урожайность выше"
CRITERION = "Оба отличия должны наблюдаться относительно необработанного фона Ф2."
# Текст правильных ответов используется и в списках, и в обеих инструкциях.
PICKS = {
    0: SHEET,
    1: "Содержание ДДТ, урожайность и СИД",
    4: "Фон Ф2 без обработки",
    6: "Урожайность близка к контролю, СИД ниже контроля",
    7: "Проверить семена и провести независимый полевой опыт",
}

STEPS = [
    ("Опыт", f"В списке «Выберите опыт» выберите «{PICKS[0]}».",
     "Здесь изучали пестициды и учитывали урожай горчицы в 2026 году.",
     "В модели нет урожая с делянки. Серия НчГРЭС относится к другому загрязнению."),
    ("Показатели", f"В списке «Выберите показатели» выберите «{PICKS[1]}».",
     "Рост урожайности сам по себе не доказывает восстановление микробного сообщества.",
     "СИД - субстрат-индуцированное дыхание. После внесения субстрата измеряют скорость выделения CO₂ почвенными микроорганизмами."),
    ("Исходные измерения", "Нажмите «Собрать выборку».",
     "Проверьте объекты и адреса. Значение урожая относится к делянке, даже когда указано у двух органов.",
     "Будут отобраны 54 ячейки. Это не число независимых делянок."),
    ("Групповые средние", "Нажмите «Сравнить варианты».",
     "ЛабНОЦ усреднит записи в пределах объекта и варианта. Для урожая повторные строки будут учтены один раз.",
     "Ожидайте пять строк. ДДТ измеряли в трёх объектах."),
    ("База сравнения", f"В списке «Выберите базу сравнения» выберите «{PICKS[4]}».",
     "В разделе «Проверка» видно, почему спорные значения контрольной почвы исключены.",
     "Выберите загрязнённую почву Ф2 без обработки. Контроль К нужен для других вопросов."),
    ("Прибавка урожая", "В поле «Прибавка, т/га · Enter» введите 0,31 и нажмите Enter. Вводите только число, без т/га и знака %.",
     "Из урожайности при обработке вычтите урожайность на фоне. Получится 1,68 - 1,37 = 0,31 т/га.",
     "Если на клавиатуре точка, введите 0.31 и нажмите Enter."),
    ("Научный вывод", f"В списке «Выберите научный вывод» выберите «{PICKS[6]}».",
     "Сравните оба показателя с контролем К. Они характеризуют разные стороны восстановления.",
     "Урожайность близка к контролю. СИД составляет 43,7 % от контрольного значения."),
    ("Решение для участка", f"В списке «Следующее действие» выберите «{PICKS[7]}».",
     "Опыт позволяет выделить перспективный вариант. По содержанию ДДТ в почве нельзя оценить безопасность семян.",
     "Проверьте семена и повторите опыт на независимом участке."),
    ("Автор расчёта", "В поле «Автор расчёта · Enter» введите «Учебный пример» без кавычек и нажмите Enter.",
     "Имя автора сохраняется вместе с расчётом и научным выводом.",
     "В учебной копии достаточно двух слов «Учебный пример». В рабочей базе указывайте своё имя."),
    ("Фиксация", "Нажмите «Сохранить в учебной копии». Рабочая база не изменится.",
     "Вместе с выборкой сохраняются результаты и связь с гипотезой «Поддерживает». Это описательная оценка.",
     "В рабочей среде потребуется отдельное подтверждение. Можно пропустить запись."),
    ("Отчёт", "Нажмите «Выгрузить XLSX…». Оставьте предложенную папку и имя книги и сохраните файл. Нажмите «Открыть книгу» или «Не сейчас». Начните с листа «Итоги» и переходите по ссылкам «Далее →». После просмотра вернитесь к тренажёру для выгрузки HTML.",
     "Вверху каждого листа указано, зачем он нужен, где смотреть данные и как использовать результат. На листе «Вывод Ф2» проверьте ограничения.",
     "Выгрузка включает данные ЮФУ. Выберите новое имя файла. «Назад» не удаляет экспортированные файлы."),
    ("Опыт в HTML", "Нажмите «Выгрузить HTML…». Сохраните HTML под предложенным именем. В браузере нажмите «Скачать XLSX».",
     "В автономный отчёт включены измерения, расчёт, вывод и книга Excel. Передавайте HTML и XLSX только тем, кому разрешён доступ к результатам.",
     "Чтобы поделиться только возможностями лаборатории, перейдите к научной рекламе."),
    ("Найти соавторов", "Нажмите «Научная реклама…». Сохраните CHM под предложенным именем. Оставьте оборудование выключенным. Проверьте контакт. Нажмите «Подтвердить и выпустить CHM», проверьте карточку и подтвердите ещё раз.",
     "Предложите коллегам, включая конкурирующие группы, совместное исследование. Карточка описывает возможности лаборатории и задачу без измерений и выводов. Делитесь только проверенной карточкой.",
     "Для тренировки оставьте https://soil.sfedu.ru/. Для реального обмена укажите согласованный контакт. Можно выбрать JSON. Для чата используйте соседний .ai.md с готовым заданием."),
    ("Ответ коллег", "Нажмите «Карточка коллег…» → «Выбрать файл коллег…». Откройте «Рассвет_education.json». Если ЮФУ готов выполнить запрос, нажмите «Взять в работу…» → «Создать черновик». Для одного просмотра нажмите «Завершить просмотр».",
     "Рассвет условно заказывает анализ у ЮФУ. В мастере проверьте участников, метод и семена горчицы. Оставьте 3 делянки и 1 параллель. Нажмите «Выпустить XLSX», выберите папку и перейдите к приёму шести строк.",
     "Кнопка «Учебный пример коллег · Рассвет» открывает образец сразу. Сверьте адрес rostov61@rosah.ru. Письмо отправлять не нужно."),
]


def text_label(text="", name=""):
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    return widget


def choice(title, *options):
    box = QComboBox()
    box.addItems((title, *options))
    box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(12)
    box.currentTextChanged.connect(box.setToolTip)
    return box


ROUTES = {"find": "Найти опыт", "plan": "Спланировать опыт",
          "results": "Принять результаты", "methods": "Описать методику",
          "xlsx": "11 · Экспорт XLSX", "html": "12 · Экспорт HTML",
          "ad": "13 · Научная реклама", "partner": "14 · Карточка коллег",
          "team": "Импорт опыта и роли"}
START_AT = {"xlsx": 10, "html": 11, "ad": 12, "partner": 13}


class Practice(QDialog):
    steps = STEPS
    topic = "find"

    def __init__(self, desktop, topic=None, *, course=None):
        if topic:
            self.topic = topic
        self.first = START_AT.get(self.topic, 0)
        super().__init__(desktop)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Золотой путь · Ф2 · " + ROUTES[self.topic])
        self.resize(1160, 715)
        self.desktop = desktop
        self.course = course
        self.settings = course.settings if course else desktop.settings
        self.path = desktop.path
        self.data = None
        self.saved = None
        self.skipped = []
        self.history = []
        self.step = 0
        self.work = False
        self.setStyleSheet("""
            QDialog {background:#f1f5f2}
            QLabel#heading {font:bold 15pt 'Segoe UI';color:#144f44}
            QLabel#caption {font:bold 10pt 'Segoe UI';color:#186654}
            QLabel#message {color:#853c14;font:bold 10pt 'Segoe UI'}
            QFrame#card {background:white;border-radius:10px}
            QComboBox,QLineEdit {background:white;padding:5px;border:1px solid #9eb9b1;border-radius:5px}
            *[active="true"] {border:2px solid #00886d;background:#e1fff1;color:#103e34}
            QProgressBar {border:0;background:#e3ede8;max-height:7px}
            QProgressBar::chunk {background:#127965}
            QTreeWidget {background:white;alternate-background-color:#eff6f2}
        """)
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        layout.addLayout(top)
        from . import menu_help
        self.routes = choice(*ROUTES.values())
        for i, key in enumerate(ROUTES):
            self.routes.setItemData(i, menu_help.training(key), Qt.ToolTipRole)
        self.routes.setAccessibleName("Маршрут Ф2")
        self.routes.setCurrentText(ROUTES[self.topic])
        self.routes.setMinimumWidth(210)
        self.routes.activated.connect(self.navigate)
        top.addWidget(self.routes, 1)
        self.environment = choice("Учебная копия", "Рабочая база")
        self.mode = choice("Обучение", "Сопровождение", "Самостоятельно")
        for box, name in ((self.environment, "Среда"), (self.mode, "Режим")):
            box.setAccessibleName(name)
            box.setMinimumWidth(178)
            top.addWidget(box)
        self.restart = QPushButton("Сначала")
        self.leave = QPushButton("На первый экран")
        top.addWidget(self.restart)
        top.addWidget(self.leave)
        self.banner = text_label()
        layout.addWidget(self.banner)
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        self.board = QFrame()
        self.board.setObjectName("card")
        body.addWidget(self.board, 2)
        form = QGridLayout(self.board)
        form.setColumnStretch(0, 1)
        form.setColumnStretch(1, 1)
        self.build_board(form)
        self.shade = QWidget(self.board)
        self.shade.setStyleSheet("background:rgba(15,35,34,132)")
        self.shade.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.coach = QScrollArea()
        self.coach.setFrameShape(QFrame.NoFrame)
        self.coach.setWidgetResizable(True)
        self.coach.setMinimumWidth(310)
        body.addWidget(self.coach, 1)
        card = QFrame()
        card.setObjectName("card")
        self.coach.setWidget(card)
        side = QVBoxLayout(card)
        side.setContentsMargins(17, 15, 17, 15)
        self.overview = QPushButton("Постановка задачи")
        self.overview.setCheckable(True)
        self.overview.setAccessibleName("Показать или скрыть постановку задачи")
        self.scenario = text_label()
        self.scenario.setTextFormat(Qt.RichText)
        self.scenario.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.scenario.setStyleSheet("font: 10pt 'Segoe UI'; color: #173d36; background: #f0f7f4; padding: 8px")
        self.start_walk = QPushButton("К шагам")
        self.start_walk.setObjectName("primary")
        self.start_walk.clicked.connect(lambda: self.overview.setChecked(False))
        self.overview.toggled.connect(self.toggle_overview)
        for w in (self.overview, self.scenario, self.start_walk):
            side.addWidget(w)
        self.count = text_label("", "caption")
        self.progress = QProgressBar()
        self.progress.setRange(0, len(self.steps))
        self.progress.setTextVisible(False)
        self.heading = text_label("", "heading")
        self.upcoming = text_label("", "caption")
        self.task = text_label()
        self.task.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.task.setStyleSheet("font: bold 11pt 'Segoe UI'; color:#144f44; background:#e8f6ef; padding:9px")
        self.why = text_label()
        self.result = text_label("", "caption")
        self.help = text_label()
        self.verify_result = text_label()
        self.verify_result.setTextFormat(Qt.RichText)
        for w in (self.count, self.progress, self.heading, self.task, text_label("Зачем", "caption"),
                  self.why, self.result, self.help, self.verify_result):
            side.addWidget(w)
        side.addStretch()
        side.addWidget(self.upcoming)
        self.message = text_label("", "message")
        layout.addWidget(self.message)
        bottom = QHBoxLayout()
        layout.addLayout(bottom)
        self.back = QPushButton("← Назад")
        self.back.setShortcut("Alt+Left")
        self.hint = QPushButton("Подсказка")
        self.skip = QPushButton("Пропустить")
        self.finish = QPushButton("Завершить")
        self.finish.setObjectName("primary")
        self.files = QPushButton("Папка этого шага")
        self.last_file = QPushButton("Показать файл")
        self.last_file.hide()
        self.last_file.clicked.connect(self.reveal_last)
        self.files.clicked.connect(lambda: education.show(self, self.file_topic))
        for b in (self.back, self.hint, self.files, self.last_file, self.skip, self.finish):
            bottom.addWidget(b)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self.board.installEventFilter(self)
        self.view.currentIndexChanged.connect(self.render)
        self.back.clicked.connect(self.undo)
        self.leave.clicked.connect(self.return_first)
        self.finish.clicked.connect(self.complete)
        self.hint.clicked.connect(lambda: self.help.setText(self.steps[self.step][3]))
        self.skip.clicked.connect(self.skip_step)
        self.restart.clicked.connect(self.reset)
        self.environment.currentIndexChanged.connect(self.switch)
        self.mode.currentIndexChanged.connect(self.refresh)
        for index, control in enumerate(self.targets):
            signal = (control.activated if isinstance(control, QComboBox) else
                      control.returnPressed if isinstance(control, QLineEdit) else control.clicked)
            signal.connect(lambda *_, i=index: self.attempt(i))
        if course:
            self.routes.setEnabled(False)
            self.environment.setEnabled(False)
            self.mode.setEnabled(False)
            self.setWindowTitle(f"Полный маршрут Ф2 · этап {course.index + 1} · {ROUTES[self.topic]}")
        self.begin()

    def return_first(self):
        self.close()
        if hasattr(self.desktop, "first_screen"):
            self.desktop.first_screen()

    def navigate(self, index):
        topic = list(ROUTES)[index]
        self.routes.setCurrentText(ROUTES[self.topic])
        if topic != self.topic:
            self.remember()
            def change():
                launch(self.desktop, topic)
                self.close()
            self.desktop.guard(change)

    def build_board(self, form):
        self.series = choice("Выберите опыт", *LAYOUT)
        self.metrics = choice("Выберите показатели", "Только урожайность", PICKS[1], "Только ДДТ")
        self.build = QPushButton("Собрать выборку")
        self.compare = QPushButton("Сравнить варианты")
        self.view = choice("Исходные ячейки", "Все варианты", "Проверка", "Группы")
        self.table = grid("Данные опыта Ф2", ())
        self.table.setMinimumHeight(108)
        self.base = choice("Выберите базу сравнения", "Контроль К", PICKS[4])
        self.delta = QLineEdit()
        self.delta.setPlaceholderText("Прибавка, т/га · Enter")
        self.answer = choice("Выберите научный вывод", "Почва полностью восстановлена",
                             PICKS[6],
                             "Можно прогнозировать результат для всех участков")
        self.decision = choice("Следующее действие", "Сразу рекомендовать обработку для всех полей",
                               PICKS[7])
        self.author = QLineEdit()
        self.author.setPlaceholderText("Автор расчёта · Enter")
        self.save = QPushButton("Сохранить расчёт и вывод")
        self.export = QPushButton("Выгрузить XLSX…")
        self.html = QPushButton("Выгрузить HTML…")
        self.advert = QPushButton("Научная реклама…")
        self.partner = QPushButton("Карточка коллег…")
        self.targets = [self.series, self.metrics, self.build, self.compare, self.base, self.delta,
                        self.answer, self.decision, self.author, self.save, self.export, self.html, self.advert, self.partner]
        for i, control in enumerate(self.targets):
            control.setAccessibleName(self.steps[i][0])
        for i, control in enumerate(self.targets[:4]):
            form.addWidget(control, i//2, i%2)
        form.addWidget(self.view, 2, 0, 1, 2)
        form.addWidget(self.table, 3, 0, 1, 2)
        form.setRowStretch(3, 1)
        form.addWidget(self.base, 4, 0)
        form.addWidget(self.delta, 4, 1)
        form.addWidget(self.answer, 5, 0, 1, 2)
        form.addWidget(self.decision, 6, 0, 1, 2)
        form.addWidget(self.author, 7, 0)
        form.addWidget(self.save, 7, 1)
        for i, button in enumerate(self.targets[10:]):
            form.addWidget(button, 8 + i//2, i%2)

    def begin(self):
        self.last_key = "practice/F2-last/" + pair.digest(str(self.path).encode())
        if self.first:
            self.environment.setEnabled(False)
            self.last_key += "/" + self.topic
        if self.first >= 12:
            from .cooperation_dialog import f2_card
            self.key = self.last_key + "/card"
            self.data = f2_card()
            self.banner.setText("Публичная карточка Ф2 · Архив измерений и рабочая база не используются.")
            for control in self.targets[:12]:
                control.hide()
            self.view.clear()
            self.view.addItem("Содержание учебной карточки")
            self.restore()
            return
        initial = 0 if self.course else int(self.settings.value(self.last_key, "demo") == "work")
        if initial:
            self.environment.setCurrentIndex(1)
        if self.data is None:
            self.switch(0)

    def switch(self, index):
        from .desktop import app_folder
        if self.data is not None:
            self.remember()
        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            if index:
                self.desktop.require_db()
                path = self.desktop.path
                with closing(pair.connect(path, True)) as db:
                    options = db.execute("SELECT digest FROM sfedu_archive ORDER BY rowid DESC").fetchall()
                    data = next((a for (key,) in options if (a := archive.read(path, key)).micro), None)
                    if data is None:
                        raise ValueError("Сначала примите архив ЮФУ от 25 декабря в рабочей базе.")
                    history = archive.history(db, data.digest)
            else:
                path = None
                local = app_folder() / "SFEDU" / ARCHIVE_NAME
                if not local.is_file():
                    raise ValueError("Учебный архив не найден. Поместите " + ARCHIVE_NAME +
                                     " в папку SFEDU рядом с программой или выберите рабочую базу.")
                with local.open("rb") as stream:
                    data = archive.Archive(stream.read(archive.MAX_SIZE + 1))
                history = {}
            rows = model.rows(data, history)
            records = {k: r for k, r in rows.items() if k[0] == 9 and k[1] == SHEET and
                       (r[0] in ("Урожайность", "ДДТ") or r[0].startswith("Субстрат-индуцированное дыхание"))}
            if len(records) != 54:
                raise ValueError("Для этого примера нужна полная серия Ф2 от 25 декабря.")
            pages = groups.calculate(records)
        except Exception as exc:
            with QSignalBlocker(self.environment):
                self.environment.setCurrentIndex(int(self.work))
            self.message.setText(str(exc))
            if self.data is None:
                self.board.setEnabled(False)
                self.skip.setEnabled(False)
                self.banner.setText("Выберите доступную среду.")
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.path, self.work, self.data = path, bool(index), data
        self.settings.setValue(self.last_key, "work" if self.work else "demo")
        self.records, self.pages = records, pages
        self.tables = {name: (headers, rows) for name, headers, rows in pages}
        rows = self.tables["Все варианты"][1]
        crop, = (r for r in rows if r[3] == "Урожайность")
        ddt, = (r for r in rows if r[2] == "ризосфера" and r[3] == "ДДТ")
        breath, = (r for r in rows if r[3].startswith("Субстрат-индуцированное"))
        self.gain = round(crop[11], 2)
        loss = f"{-ddt[12]:.1f}".replace(".", ",")
        gain = f"{self.gain:.2f}".replace(".", ",")
        self.reason = f"На Ф2 в 2026 г. ДДТ в ризосфере ниже на {loss} %, урожайность выше на {gain} т/га."
        self.levels = (f"От контроля К\nУрожайность {crop[13]:.1f} %\nСИД {breath[13]:.1f} %").replace(".", ",")
        self.banner.setText(("Рабочая база · " + str(path) + " · Запись только после подтверждения."
                             if self.work else "Учебная копия · Прогресс хранится в настройках. Рабочая база не изменяется."))
        self.board.setEnabled(True)
        self.key = "practice/F2-v1/" + data.digest + "/" + (pair.digest(str(path).encode()) if index else "demo")
        if self.first:
            self.key += "/" + self.topic
            self.banner.setText("Быстрый старт · Учебная выборка Ф2 подготовлена. Рабочая база не меняется.")
        self.restore()

    def remember(self):
        if self.data is None:
            return
        state = dict(step=self.step, history=self.history, mode=self.mode.currentIndex(), view=self.view.currentIndex(),
                     fields=[w.currentIndex() if isinstance(w, QComboBox) else w.text()
                             for w in self.targets if not isinstance(w, QPushButton)],
                     saved=self.saved, skipped=self.skipped)
        self.settings.setValue(self.key, json.dumps(state, ensure_ascii=False))
        self.settings.sync()

    def restore(self):
        try:
            state = json.loads(self.settings.value(self.key, "{}"))
            self.step = max(self.first, min(len(self.steps)-1, int(state.get("step", self.first))))
            self.saved = state.get("saved")
            self.history = state.get("history", [1] * self.first)[:self.step]
            self.skipped = state.get("skipped", [])
            fields = iter(state.get("fields", []))
            for w in self.targets:
                if isinstance(w, QComboBox):
                    w.setCurrentIndex(next(fields, 0))
                elif isinstance(w, QLineEdit):
                    w.setText(next(fields, ""))
            with QSignalBlocker(self.mode):
                self.mode.setCurrentIndex(state.get("mode", 0))
            if self.first in (10, 11) and not state:
                for i, value in PICKS.items():
                    self.targets[i].setCurrentText(value)
                self.delta.setText(f"{self.gain:.2f}".replace(".", ","))
                self.author.setText("Учебный пример")
            self.view.setCurrentIndex(state.get("view", 1 if self.first in (10, 11) else 0))
        except (ValueError, TypeError, AttributeError, OverflowError):
            self.settings.remove(self.key)
            self.restore()
            return
        self.refresh()

    def reset(self):
        if self.data is not None:
            self.settings.remove(self.key)
            self.restore()
            if self.work:
                self.message.setText("Начат новый проход. Прежние записи остаются в базе.")

    def done(self, code):
        if code != QDialog.Accepted:
            self.remember()
        super().done(code)

    def complete(self):
        if self.course:
            if not self.course_ready():
                self.return_first()
                return
            self.accept()
            self.course.advance()
            return
        if self.data is not None:
            self.settings.remove(self.key)
            self.settings.remove(self.last_key)
        self.accept()

    def course_ready(self):
        if not self.course or self.step != len(self.steps)-1:
            return False
        state = self.saved or {}
        if self.topic == "results":
            return bool(state.get("opened") and len(state.get("rows", [])) == 6)
        if self.topic == "team":
            return bool(state.get("done") and len(state.get("rows", [])) == 6)
        return self.topic in ("methods", "plan") and bool(state.get("status"))

    def eventFilter(self, obj, event):
        if obj is self.board and event.type() in (QEvent.Show, QEvent.Resize, QEvent.LayoutRequest):
            QTimer.singleShot(0, self, self.spotlight)
        return super().eventFilter(obj, event)

    def spotlight(self):
        if not hasattr(self, "shade"):
            return
        self.shade.setGeometry(self.board.rect())
        mask = QRegion(self.board.rect())
        exposed = [self.targets[self.step]]
        if self.step >= 3 or self.topic != "find":
            exposed.extend([self.view, self.table])
        for control in exposed:
            mask -= QRegion(control.geometry().adjusted(-3, -3, 3, 3))
        self.shade.setMask(mask)
        self.shade.raise_()
        self.shade.setVisible(self.mode.currentIndex() == 0)

    def toggle_overview(self, visible):
        self.scenario.setVisible(visible)
        self.start_walk.setVisible(visible)
        self.overview.setText("Скрыть постановку задачи" if visible else "Показать постановку задачи")
        self.coach.verticalScrollBar().setValue(0)
        if not visible and self.data is not None:
            self.targets[self.step].setFocus()

    def reveal_last(self):
        from .cooperation_dialog import reveal
        reveal(self, Path(self.last_file.property("path")))

    def refresh(self):
        if self.data is None:
            return
        title, action, why, _ = self.steps[self.step]
        mode = self.mode.currentIndex()
        self.coach.setVisible(mode != 2)
        self.coach.verticalScrollBar().setValue(0)
        case = self.topic
        if self.topic == "find" or self.first:
            case = next((k for k, i in START_AT.items() if i == self.step), self.topic)
        self.file_topic = "incoming" if getattr(self, "incoming", None) else case
        self.files.setVisible(not self.work)
        self.last_file.setVisible(not self.work and bool(self.last_file.property("path")))
        self.files.setToolTip("Открыть папку этого шага · " + education.FOLDERS[self.file_topic])
        self.scenario.setText(briefing(case))
        milestone = (self.topic == "find" and self.step == 9) or case in START_AT or self.step == len(self.steps)-1
        self.verify_result.setVisible(milestone)
        self.verify_result.setText(check_result(case) if milestone else "")
        self.start_walk.setText(f"Перейти к шагу {self.step+1}")
        with QSignalBlocker(self.overview):
            self.overview.setChecked(self.step == self.first and mode == 0)
        self.toggle_overview(self.overview.isChecked())
        self.count.setText(f"ШАГ {self.step+1} ИЗ {len(self.steps)}    /    Ф2")
        self.heading.setText(title)
        self.upcoming.setText("Далее · " + self.steps[self.step+1][0] if self.step+1 < len(self.steps)
                              else "Завершите занятие, чтобы сбросить прогресс.")
        self.progress.setValue(self.step+1)
        if self.work and self.step == 8:
            action = "В поле «Автор расчёта · Enter» введите свои фамилию и имя и нажмите Enter."
        if self.work and self.step == 9:
            action = ("Проверьте вывод и путь к базе. Если согласны, нажмите «Записать в базу…» "
                      "и подтвердите запись. Для продолжения без записи нажмите «Пропустить».")
        self.task.setText(action)
        self.why.setText(why)
        self.message.clear()
        self.help.clear()
        self.back.setEnabled(self.step > self.first)
        self.skip.setEnabled(self.step < len(self.steps)-1)
        self.hint.setVisible(mode != 2)
        self.skip.setVisible(mode != 2)
        self.finish.setText("Завершить" if self.step == len(self.steps)-1 else "Завершить досрочно")
        self.configure()
        if self.course:
            self.skip.hide()
            self.finish.setText("Зачесть этап и продолжить" if self.course_ready() else "Пауза и выход")
            self.upcoming.setText("Этап выполнен. Нажмите «Зачесть этап и продолжить»." if self.course_ready()
                                  else "Продолжайте по подсказке. Выход сохранит текущий шаг.")
            if self.topic == "find" and self.step == 12:
                self.task.setText("Нажмите «Научная реклама…». Сохраните предложенный JSON в учебной папке. "
                                  "Оставьте оборудование выключенным. Проверьте контакт, нажмите "
                                  "«Подтвердить и выпустить JSON», проверьте карточку и подтвердите ещё раз.")
            if self.topic == "find" and self.step == 13:
                self.task.setText("«Карточка коллег…» → «Выбрать файл коллег…» → «Рассвет_education.json» → «Взять в работу…» → "
                                  "«Создать черновик». Трижды нажмите «Далее →», затем «Выпустить XLSX».")
            if self.topic == "results" and self.step == 0:
                self.task.setText("В списке «Источник» выберите «Учебный возврат». Используем выданное в этом курсе задание.")
        for i, control in enumerate(self.targets):
            repeat = not self.course and (self.topic == "find" or self.first) and 10 <= i < self.step
            control.setEnabled(i >= self.first and (i == self.step or mode != 0 or repeat))
            control.setProperty("active", i == self.step and mode != 2)
            control.style().unpolish(control)
            control.style().polish(control)
        self.render()
        self.spotlight()
        if mode != 2:
            self.targets[self.step].setFocus()
        self.remember()

    def configure(self):
        if self.step == 13:
            self.upcoming.setText("Далее · В списке маршрутов выберите «Импорт опыта и роли».")
        if self.first >= 12:
            self.view.setEnabled(False)
            self.result.setText(self.summary())
            return
        self.view.setEnabled(self.step >= 4)
        self.save.setToolTip(QUESTION + ". " + self.reason)
        self.result.setText(self.summary())
        self.save.setText("Записать в базу…" if self.work else "Сохранить в учебной копии")

    def summary(self):
        if self.step >= 12:
            return "Для первого контакта отправляйте только CHM или JSON. Проверьте текст и право публикации."
        if self.step == 11:
            return "HTML открывается без сети и содержит те же данные, что и XLSX."
        if self.step == 10:
            if self.first:
                return "Готовы 54 исходных значения и расчёт Ф2. Записи в рабочей базе нет."
            if self.saved:
                return ("Расчёт и гипотеза связаны в рабочей базе." if self.work else
                        "Учебный вывод сохранён до завершения занятия.") + "\n" + self.reason
            return "Запись пропущена. Можно выгрузить расчёт без фиксации в базе."
        if self.step == 9:
            return QUESTION + ".\n\n" + self.reason + "\n" + self.levels
        if self.step >= 6:
            return self.reason + "\n\n" + self.levels
        if self.step >= 4:
            return "Получено пять строк. ДДТ в ризосфере сравните только с фоном.\nНК + H₂O₂ - нанокомпозит с пероксидом. Ф - загрязнённый фон. К - контроль."
        if self.step == 1:
            return "Выбрана почва Батайского полигона. Опыт 2026 года, горчица сарептская."
        if self.step == 2:
            return "Выбраны содержание ДДТ, урожайность и субстрат-индуцированное дыхание (СИД)."
        if self.step == 3:
            return f"В выборке {len(self.records)} исходных ячеек."
        return ""

    def render(self):
        if self.data is None:
            return
        self.table.clear()
        page = self.view.currentText()
        if self.first >= 12:
            from .cooperation_dialog import f2_card
            card = self.data if self.step == 12 else f2_card(True)
            self.view.setItemText(0, "Своя карточка" if self.step == 12 else "Пример карточки партнёра")
            headers = ("Поле", "Сведения без измерений")
            rows = [("Объект", card["entity"]), ("Среда", card["environment"]),
                    ("Показатели", ", ".join(card["parameters"])), ("Предложение", card["description"])]
        elif self.step < 3:
            headers, rows = ("Объект", "Вопрос исследования"), [
                ("Ризосфера", "Сколько ДДТ осталось у корней?"),
                ("Делянка", "Как изменился урожай горчицы?"),
                ("Почва", "Как изменилось СИД?")]
        elif self.step == 3 or page == "Исходные ячейки":
            headers = ("Ячейка", "Объект", "Вариант", "Показатель", "Значение", "Ед.")
            rows = [(r[10], r[5], r[4], r[0], r[1], r[2]) for r in self.records.values()]
        elif page == "Все варианты":
            headers = ("Показатель", "Объект", "Ф", "НК + H₂O₂", "К", "К фону, %")
            rows = [(r[3].split(",")[0].replace("Субстрат-индуцированное дыхание", "СИД") +
                     ", " + r[4], r[2], r[6], r[10], r[5], r[12])
                    for r in self.tables[page][1]]
        else:
            headers, rows = self.tables[page]
        self.table.setColumnCount(len(headers))
        self.table.setHeaderLabels(headers)
        for row in rows:
            entry = item(self.table, [f"{v:.2f}".replace(".", ",") if isinstance(v, float)
                                      else "нет оценки" if v is None else v for v in row])
            for i in range(len(row)):
                entry.setToolTip(i, entry.text(i))
        for i in range(len(headers)):
            self.table.resizeColumnToContents(i)
            if page == "Все варианты":
                self.table.setColumnWidth(i, self.table.columnWidth(i) + 6)
        self.table.horizontalScrollBar().setValue(0)
        if self.first < 12 and self.step >= 4 and page == "Все варианты":
            for i, row in enumerate(rows):
                if row[0].startswith("Урожайность" if self.step == 5 else "ДДТ") and row[1] not in ("корни", "надземная часть"):
                    self.table.setCurrentItem(self.table.topLevelItem(i))

    def undo(self):
        if self.step <= self.first:
            return
        self.step -= 1
        view = self.history.pop() if self.history else 0
        self.skipped = [i for i in self.skipped if i < self.step]
        for control in self.targets[self.step:]:
            if isinstance(control, QComboBox):
                control.setCurrentIndex(0)
            elif isinstance(control, QLineEdit):
                control.clear()
        self.view.setCurrentIndex(0 if self.first >= 12 else view)
        had_record = self.saved is not None
        if self.step < 10:
            self.saved = None
        self.refresh()
        if self.work and had_record and self.step < 10:
            self.message.setText("Ранее записанный результат сохранён. Новая запись создаст отдельную версию.")

    def skip_step(self):
        if self.step >= len(self.steps)-1:
            return
        self.history.append(self.view.currentIndex())
        control = self.targets[self.step]
        if isinstance(control, QComboBox):
            control.setCurrentIndex(self.expected()[self.step])
        if self.step in (5, 6, 7, 8, 9):
            self.skipped.append(self.step)
        if self.step == 3:
            self.view.setCurrentIndex(1)
        self.step += 1
        self.refresh()
        self.message.setText("Запись пропущена." if self.step == 10 else "Шаг пропущен. Для продолжения используется пример Ф2.")

    def expected(self):
        return {i: self.targets[i].findText(value) for i, value in PICKS.items()}

    def attempt(self, index):
        self.desktop.guard(lambda: self.perform(index))

    def perform(self, index):
        if index >= 10:
            self.share(index)
            return
        if index != self.step and self.mode.currentIndex() == 0:
            return
        if index in self.expected() and self.targets[index].currentIndex() != self.expected()[index]:
            self.message.setText(self.steps[index][3])
            if index < self.step:
                self.step = index
                self.history = self.history[:index]
                self.skipped = [j for j in self.skipped if j < index]
                self.saved = None
                self.refresh()
                self.message.setText(self.steps[index][3])
            return
        if index == 5 and not self.valid_gain():
            self.message.setText("Замените введённое значение на 0,31 и нажмите Enter. Это разность 1,68 - 1,37 в т/га.")
            return
        if index == 8 and not self.author.text().strip():
            self.message.setText(self.task.text())
            return
        if index in (2, 3) and (self.series.currentText() != SHEET or self.metrics.currentText() != PICKS[1]):
            self.message.setText("Для примера нужны микрополевой опыт Батайского полигона и три показателя.")
            return
        if index > self.step and index not in (2, 3, 9):
            self.message.setText("Ответ принят. Следующее действие · " + self.steps[self.step][0])
            return
        if index == 9 and not self.record():
            return
        self.history = self.history[:index] + [self.view.currentIndex()]
        if index in (3, 4):
            self.view.setCurrentIndex(1)
        if index < self.step and index != 9:
            self.skipped = [i for i in self.skipped if i < index]
            self.saved = None
        self.step = index + 1
        self.refresh()

    def valid_gain(self):
        try:
            return float(self.delta.text().strip().replace(",", ".")) == self.gain
        except ValueError:
            return False

    def record(self):
        if not self.valid_gain() or any(self.targets[i].currentIndex() != value for i, value in self.expected().items()):
            self.message.setText("Проверьте выбранные значения и научный вывод перед записью.")
            return False
        if self.skipped or not self.author.text().strip():
            self.message.setText("Для записи вернитесь к пропущенным шагам или пропустите фиксацию.")
            return False
        if self.work:
            if self.desktop.path != self.path:
                raise ValueError("Рабочая база переключена. Закройте практикум и откройте его заново.")
            if QMessageBox.question(self, "Запись в рабочую базу",
                    f"{self.path}\n\n{QUESTION}.\n{self.reason}\n\n"
                    "Создать новую выборку, гипотезу и связь «Поддерживает»? "
                    "Кнопка «Назад» не удалит их.", QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No) != QMessageBox.Yes:
                return False
            self.saved = model.save(self.path, self.data, TITLE, self.author.text(), CRITERION,
                                    self.records, grouped=True, finding=(QUESTION, self.reason))
        else:
            self.saved = {"uid": pair.uuid7(), "author": self.author.text().strip(),
                          "recorded": datetime.now(timezone.utc).isoformat(),
                          "hypothesis": QUESTION, "relation": "Поддерживает", "reason": self.reason}
        return True

    def share(self, index):
        from . import cooperation_dialog as partner
        if index > self.step:
            self.message.setText(self.task.text())
            return
        try:
            if index < 12:
                path = self.export_book(html=index == 11)
            elif index == 12:
                path = partner.publish(self, [partner.f2_card()])
            else:
                outcome = partner.receive(self, training=True)
                if isinstance(outcome, str):
                    from .sfedu_lessons import Lesson
                    if self.course:
                        self.settings.setValue("incoming", outcome)
                        self.settings.sync()
                        self.accept()
                        self.course.advance()
                        return
                    lesson = Lesson(self.desktop, "results", incoming=outcome)
                    lesson.show()
                    lesson.raise_()
                    lesson.activateWindow()
                    self.close()
                elif outcome and self.course:
                    self.message.setText("Просмотр не завершает этап. Возьмите запрос в работу и выпустите учебное задание.")
                elif outcome:
                    self.message.setText("Просмотр завершён. Для постановки опыта откройте карточку и нажмите «Взять в работу…».")
                return
        except (OSError, ValueError) as exc:
            self.message.setText(str(exc))
            return
        if not path:
            return
        if not self.work:
            education.remember(self, {10: "xlsx", 11: "html", 12: "ad"}[index], path)
        if index == self.step:
            self.history.append(self.view.currentIndex())
            self.step += 1
            self.refresh()
        self.message.setText("Сохранено · " + str(path))
        if index < 12:
            self.offer_open(path, "В браузере нажмите «Скачать XLSX». В файле есть результаты опыта." if index == 11
                            else "Начните с листа «Итоги». Ссылки «Далее →» ведут к следующим листам.")

    def export_book(self, html=False):
        suffix = ".html" if html else ".xlsx"
        topic = "html" if html else "xlsx"
        initial = ("Ф2 - горчица" + suffix if self.work else
                   str(education.target(education.folder(self, topic), "Ф2", suffix)))
        name, _ = QFileDialog.getSaveFileName(self, "Данные ЮФУ для внутренней работы",
                                               initial, "HTML (*.html)" if html else "Excel (*.xlsx)")
        if not name:
            return
        path = Path(name if name.lower().endswith(suffix) else name+suffix)
        if self.work and self.saved:
            with closing(pair.connect(self.path, True)) as db:
                node = model.graph(db, self.data.digest)[0][self.saved]
            pages = model.group_report(self.path, self.saved)[1]
        else:
            trial = self.saved or {}
            node = model.Node(trial.get("uid", ""), TITLE, trial.get("author", self.author.text().strip()),
                              trial.get("recorded", datetime.now(timezone.utc).isoformat()), CRITERION,
                              pair.dumps(list(self.records.items())))
            pages = self.pages
        notes = [("Среда", "Рабочая база" if self.work else "Учебная копия"),
                 ("Гипотеза", QUESTION), ("Наблюдение", self.reason), ("Контроль", self.levels),
                 ("Связь", "Поддерживает" if self.saved else "Не зафиксирована"),
                 ("Ограничение", "Нужны анализ семян и проверка на независимом участке.")]
        try:
            model.export(path, self.data.digest, node,
                         [*pages, ("Вывод Ф2", ("Раздел", "Текст"), notes)], guided=True)
        except FileExistsError:
            self.message.setText("Файл уже существует. Выберите новое имя.")
            return
        return path

    def offer_open(self, path, details):
        prompt = QMessageBox(self)
        html = path.suffix.lower() == ".html"
        prompt.setWindowTitle("Отчёт Ф2 сохранён" if html else "Книга Ф2 сохранена")
        prompt.setTextFormat(Qt.PlainText)
        prompt.setText(f"Открыть файл?\n{path}")
        prompt.setInformativeText(details)
        prompt.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        prompt.button(QMessageBox.Yes).setText("Открыть HTML" if html else "Открыть книгу")
        prompt.button(QMessageBox.No).setText("Не сейчас")
        folder_button = prompt.addButton("Показать в Проводнике", QMessageBox.ActionRole)
        prompt.setDefaultButton(QMessageBox.Yes)
        if prompt.exec() == QMessageBox.Yes and not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.resolve()))):
            self.message.setText(f"Файл сохранён. Откройте его вручную · {path}")
        if prompt.clickedButton() is folder_button:
            from .cooperation_dialog import reveal
            reveal(self, path)


def launch(desktop, topic="find"):
    window = next((w for w in desktop.findChildren(Practice) if not w.course and w.topic == topic and w.isVisible()), None)
    if window is None:
        if topic == "find" or topic in START_AT:
            window = Practice(desktop, topic)
        else:
            from .sfedu_lessons import Lesson
            window = Lesson(desktop, topic)
    window.showNormal()
    window.raise_()
    window.activateWindow()
