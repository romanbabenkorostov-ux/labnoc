"""Первый экран и последовательное прохождение учебных задач Ф2."""
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from . import workspace_pair as pair


STAGES = (
    ("methods", "Методики", "Сверить единицы измерения и выгрузить три карточки методов."),
    ("plan", "План опыта", "Выдать задание XLSX на два варианта по три делянки."),
    ("results", "Возврат", "Проверить шесть учебных значений и открыть квитанцию."),
    ("team", "Импорт опыта и роли", "Передать задание и принять ответ между копиями А и Б."),
    ("find", "Опыт Ф2 · шаги 1–14", "Отобрать данные, рассчитать прибавку, сохранить XLSX и HTML, обменяться карточками и взять запрос."),
    ("incoming", "Заявка из Рассвета", "Проверить ответ по заданию на ДДТ в семенах и открыть квитанцию."),
    ("ai", "Партнёр и гипотеза", "Сопоставить две лаборатории, подготовить файл для ИИ и проверить учебный ответ без отправки в сеть."),
)


class Start(QScrollArea):
    def __init__(self, desktop):
        super().__init__()
        self.desktop = desktop
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        page = QWidget()
        page.setObjectName("page")
        self.setWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 6, 24, 6)
        layout.setSpacing(3)
        title = QLabel("Золотой путь · от вопроса до совместного опыта")
        title.setObjectName("title")
        title.setWordWrap(True)
        layout.addWidget(title)
        intro = QLabel("Вы исследуете, как восстановить загрязнённую почву под горчицей. "
                       "Пройдите весь цикл в учебных базах. Для работы со своими данными выберите «С чего начнём?».")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.tasks_first = QCheckBox("При запуске сразу переходить к задачам")
        self.tasks_first.clicked.connect(self.save_startup)
        layout.addWidget(self.tasks_first)
        hint = QLabel("Чтобы продолжить обучение или снять галочку, нажмите «На первый экран» (Alt+Home).")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.progress = QLabel()
        self.progress.setObjectName("step")
        layout.addWidget(self.progress)
        self.labels = []
        for _, name, goal in STAGES:
            label = QLabel()
            label.setWordWrap(True)
            self.labels.append(label)
            layout.addWidget(label)
        layout.addStretch()
        self.note = QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        buttons = QHBoxLayout()
        self.run = QPushButton()
        self.run.setObjectName("primary")
        self.run.clicked.connect(lambda: desktop.guard(self.begin))
        self.tasks = QPushButton("С чего начнём?")
        self.tasks.clicked.connect(desktop.home)
        for button in (self.run, self.tasks):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.redraw()

    def save_startup(self, checked):
        self.desktop.settings.setValue("startup/tasks", checked)
        self.desktop.settings.sync()

    def redraw(self):
        self.tasks_first.setChecked(self.desktop.settings.value("startup/tasks", False, type=bool))
        self.index = self.desktop.settings.value("course/stage", 0, type=int)
        if not 0 <= self.index <= len(STAGES):
            self.index = 0
        self.progress.setText(f"Полный учебный маршрут Ф2 · завершено {self.index} из {len(STAGES)}")
        for i, (label, (_, name, goal)) in enumerate(zip(self.labels, STAGES)):
            sign = "✓" if i < self.index else "▶" if i == self.index else "○"
            label.setText(f"{sign}  <b>{i+1}. {name}</b> · {goal}")
            label.setStyleSheet("background:#dcefe4;color:#123e31;padding:4px" if i == self.index else "padding:2px")
        if self.index == len(STAGES):
            self.run.setText("Пройти заново")
            self.note.setText("Все этапы пройдены. Файлы и записи останутся в учебных папках.")
        else:
            self.run.setText(f"Продолжить · {self.index+1}. {STAGES[self.index][1]}" if self.index or
                             self.desktop.settings.value("course/id") else "Начать полный учебный маршрут")
            self.note.setText("«На первый экран» сохраняет место остановки. Отдельные упражнения доступны через "
                              "«Золотой путь и философия программы». Они не меняют прогресс полного маршрута.")

    def begin(self):
        from .sfedu_lessons import Lesson, training_folder
        from .sfedu_practice import Practice
        for window in self.desktop.findChildren(Practice):
            if window.isVisible() and window.course is self:
                window.showNormal()
                window.raise_()
                window.activateWindow()
                return
        prefs = self.desktop.settings
        if self.index == len(STAGES) or not prefs.value("course/id"):
            prefs.setValue("course/id", pair.uuid7())
            prefs.setValue("course/stage", 0)
        self.redraw()
        self.folder = training_folder() / "courses" / prefs.value("course/id")
        self.folder.mkdir(parents=True, exist_ok=True)
        self.settings = QSettings(str(self.folder / "progress.ini"), QSettings.IniFormat)
        topic = STAGES[self.index][0]
        if topic == "ai":
            from .cooperation_ai_dialog import show
            if show(self.desktop, training=self.folder):
                self.advance()
            return
        if topic == "find":
            window = Practice(self.desktop, course=self)
        elif topic == "incoming":
            window = Lesson(self.desktop, "results", incoming=self.settings.value("incoming"), course=self)
        else:
            window = Lesson(self.desktop, topic, course=self)
        window.setWindowModality(Qt.WindowModal)
        window.show()

    def advance(self):
        self.desktop.settings.setValue("course/stage", self.index + 1)
        self.desktop.settings.sync()
        self.desktop.first_screen()
