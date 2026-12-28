"""Подбор испытанных вариантов по цели и диапазону фона."""
from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QLineEdit, QTabWidget, QVBoxLayout, QWidget

from . import sfedu_analysis as model, sfedu_scenarios as scenarios
from .sfedu_analysis_dialog import label
from .sfedu_dialog import grid, item


class Scenarios(QWidget):
    def __init__(self, source):
        super().__init__(source)
        self.source = source
        self.trials = scenarios.trials(source.records)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.trial, self.pollutant, self.goal = QComboBox(), QComboBox(), QComboBox()
        self.level = QLineEdit()
        self.level.setPlaceholderText("Оставьте пустым для обзора испытанных вариантов")
        form.addRow("Назначение, опыт и объект", self.trial)
        form.addRow("Показатель нагрузки", self.pollutant)
        form.addRow("Значение на участке в тех же единицах", self.level)
        form.addRow("Приоритет", self.goal)
        self.status = label()
        layout.addWidget(self.status)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        self.tables = []
        for title, headers in (("Варианты", scenarios.SUMMARY), ("Показатели", scenarios.DETAILS),
                               ("Условия и ограничения", ("Условие", "Значение")),
                               ("Сопоставимые фоны", scenarios.BACKGROUNDS)):
            table = grid(title, headers)
            table.setWordWrap(True)
            table.setUniformRowHeights(False)
            tabs.addTab(table, title)
            self.tables.append(table)
        for i, width in enumerate((140, 250, 220)):
            self.tables[0].setColumnWidth(i, width)
        self.tables[2].setColumnWidth(0, 250)
        self.tables[3].setColumnWidth(0, 425)
        layout.addWidget(label("Сравнение средних с фоном того же опыта. Кандидат требует независимой проверки. "
                               "Безопасность продукции по этим данным не установлена."))
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.author = QLineEdit()
        self.author.setPlaceholderText("Автор сценария")
        bar.addWidget(self.author)
        self.save = source.archive.button(bar, "Сохранить в БД и открыть выборку", self.store)
        self.trial.addItems(list(dict.fromkeys(t.title for t in self.trials)))
        self.trial.currentIndexChanged.connect(self.choose_trial)
        self.pollutant.currentIndexChanged.connect(self.change_indicator)
        self.goal.currentIndexChanged.connect(self.calculate)
        self.level.textChanged.connect(self.calculate)
        self.choose_trial()

    def choose_trial(self):
        self.options = [t for t in self.trials if t.title == self.trial.currentText()]
        with QSignalBlocker(self.pollutant), QSignalBlocker(self.goal):
            self.pollutant.clear()
            self.goal.clear()
            for trial in self.options:
                self.pollutant.addItem(f"{trial.pollutant}, {trial.unit}")
            if self.options:
                self.goal.addItems([g[0] for g in self.options[0].goals()])
        self.change_indicator()

    def change_indicator(self):
        with QSignalBlocker(self.level):
            self.level.clear()
        self.calculate()

    def calculate(self):
        self.save.setEnabled(False)
        for table in self.tables:
            table.clear()
        if not self.options:
            self.status.setText("Нет данных со схемой опыта и подтверждёнными шифрами единиц.")
            return
        trial = self.options[self.pollutant.currentIndex()]
        text = self.level.text().strip().replace(",", ".")
        try:
            level = float(text) if text else None
        except ValueError:
            self.status.setText("Введите число в единицах выбранного показателя.")
            return
        self.settings = trial, self.goal.currentText(), level
        try:
            self.records, pages = scenarios.compare(self.source.records, *self.settings)
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        notes = dict(pages[0][2])
        self.status.setText(f"Фон {trial.base} · {notes['Диапазон фона']} {trial.unit}. {notes['Область применения']}")
        for table, page in zip(self.tables, (pages[1], pages[2], pages[0], pages[3])):
            for row in page[2]:
                item(table, [f"{v:.6g}" if isinstance(v, float) else v for v in row])
        self.save.setEnabled(True)

    def store(self):
        trial, priority, level = self.settings
        title = f"Сценарий · {trial.pollutant} · {trial.title}"
        criteria = f"{priority}. Фон {trial.base}. " + ("Обзор опыта" if level is None else f"Нагрузка {level} {trial.unit}")
        parent = self.source
        uid = model.save(parent.path, parent.data, title, self.author.text(), criteria, self.records,
                         scenario=self.settings)
        parent.reload(uid)
        parent.tabs.setCurrentIndex(1)
        self.save.setEnabled(False)
