"""Подбор испытанных технологий по результату обследования."""
from sqlite3 import Error

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QTabWidget, QVBoxLayout)

from . import sfedu_scenarios as scenarios, soil_options as options, soil_recovery
from .sfedu_dialog import grid, item


class Options(QDialog):
    def __init__(self, parent, site, sample, fields):
        super().__init__(parent)
        self.path = parent.path
        self.m = options.measurement(self.path, site, sample, fields)
        self.setWindowTitle("Участок · подбор технологии для проверочного опыта")
        self.resize(1060, 690)
        layout = QVBoxLayout(self)
        self.status = QLabel()
        for label in (QLabel(self.m.description), self.status):
            label.setWordWrap(True)
            label.setTextFormat(Qt.PlainText)
            layout.addWidget(label)
        form = QFormLayout()
        layout.addLayout(form)
        self.archive, self.trial, self.goal = QComboBox(), QComboBox(), QComboBox()
        form.addRow("Редакция архива ЮФУ", self.archive)
        form.addRow("Опыт и материал", self.trial)
        form.addRow("Приоритет", self.goal)
        self.archive.addItem("Выберите архив с повторностями")
        for digest, name in options.archives(self.path):
            self.archive.addItem(f"{name} · {digest[:12]}", digest)
        if self.archive.count() == 1:
            raise ValueError("Загрузите архив ЮФУ от 28.12.2026 с данными НчГРЭС и Батайского полигона.")
        self.confirm = QCheckBox("Подтверждаю сопоставимость почвы, назначения, культуры, слоя и методик с опытом")
        layout.addWidget(self.confirm)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.tables = []
        for title, headers in (("Варианты", scenarios.SUMMARY), ("Показатели", scenarios.DETAILS),
                               ("Фон и источники", scenarios.BACKGROUNDS),
                               (soil_recovery.TITLE, soil_recovery.HEADERS),
                               ("Сравнение кандидатов", options.RANK)):
            table = grid(title, headers)
            self.tabs.addTab(table, title)
            self.tables.append(table)
        note = QLabel("Δ — ожидаемая разность с фоном по аналогии с опытом. Пределы показывают разброс "
                      "наблюдаемых разностей. Эффект на участке и безопасность продукции не установлены.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.basis, self.author = QLineEdit(), QLineEdit()
        self.basis.setPlaceholderText("Чем подтверждена сопоставимость условий? Укажите источник.")
        self.author.setPlaceholderText("Автор проверки")
        layout.addWidget(self.basis)
        layout.addWidget(self.author)
        self.store = QPushButton("Сохранить сценарий в аналитические выборки ЮФУ")
        layout.addWidget(self.store)
        self.follow = QPushButton("Контроль сохранённого сценария…")
        self.follow.hide()
        self.follow.clicked.connect(self.monitor)
        layout.addWidget(self.follow)
        self.archive.currentIndexChanged.connect(self.load)
        self.trial.currentIndexChanged.connect(self.choose)
        self.goal.currentIndexChanged.connect(self.calculate)
        self.confirm.toggled.connect(self.calculate)
        self.store.clicked.connect(self.save)
        self.choose()

    def load(self):
        with QSignalBlocker(self.trial):
            self.trial.clear()
            self.choose()
            digest = self.archive.currentData()
            if not digest:
                return
            try:
                self.data, self.records = options.load(self.path, digest)
            except (ValueError, Error, OSError) as exc:
                self.status.setText(str(exc))
                return
            trials = [t for t in scenarios.trials(self.records) if options.report_trial(t)]
            matches = [t for t in trials if t.pollutant == self.m.indicator]
            for t in sorted(matches, key=lambda t: bool(options.mismatch(self.m, t))):
                self.trial.addItem(f"{options.REPORT[t.sheet][1]} · {t.year} · {t.material} · {t.pollutant}, {t.unit}", t)
            if not matches:
                names = sorted({t.pollutant for t in trials})
                self.status.setText("Нет точного совпадения показателя. В архиве есть " + ", ".join(names)
                                    if names else "В редакции нет подходящих схем опыта.")
                return
        self.choose()

    def choose(self):
        with QSignalBlocker(self.goal), QSignalBlocker(self.confirm):
            self.confirm.setChecked(False)
            self.basis.clear()
            self.goal.clear()
            trial = self.trial.currentData()
            if trial:
                self.goal.addItems([g[0] for g in trial.goals()])
        self.calculate()

    def calculate(self):
        self.follow.hide()
        self.saved_id = None
        self.store.setEnabled(False)
        self.tabs.setTabEnabled(4, False)
        for table in self.tables:
            table.clear()
        trial = self.trial.currentData()
        self.confirm.setEnabled(bool(trial and not options.mismatch(self.m, trial)))
        if not trial:
            self.status.setText("Выберите редакцию с данными обследуемого показателя.")
            return
        try:
            self.selection, pages = options.evaluate(self.records, self.m, trial, self.goal.currentText(),
                                                     self.confirm.isChecked())
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        notes = dict(pages[0][2])
        text = f"Фон {trial.base} · {notes['Диапазон фона']} {trial.unit}. {notes['Область применения']}"
        if not self.confirm.isChecked():
            text += " Перенос на участок не подтверждён."
        else:
            pages.append(options.ranking(trial, pages[1][2], pages[2][2]))
        self.status.setText(text)
        for table, page in zip(self.tables, pages[1:]):
            if table is self.tables[4]:
                table.setHeaderLabels(page[1])
                self.tabs.setTabEnabled(4, bool(page[2]))
            for row in page[2]:
                if table is self.tables[0] and not self.confirm.isChecked() and row[2] == "Кандидат для проверки":
                    row = (*row[:2], "Требуется сверка", "Сопоставимость условий участка не подтверждена")
                item(table, [f"{v:.6g}" if isinstance(v, float) else v for v in row])
            for i in range(table.columnCount()):
                table.resizeColumnToContents(i)
        self.store.setEnabled(self.confirm.isChecked())

    def save(self):
        try:
            self.saved_id = options.save(self.path, self.data, self.m, self.trial.currentData(), self.goal.currentText(),
                                         self.selection, self.author.text(), self.basis.text())
        except (ValueError, Error) as exc:
            QMessageBox.warning(self, "Подбор технологии", str(exc))
            return
        self.store.setEnabled(False)
        self.follow.show()
        self.status.setText("Сценарий сохранён в аналитических выборках выбранной редакции ЮФУ.")
        from . import project_files as files
        try:
            folder = files.project(self.path, "Участок_" + self.m.site) / files.STEPS[7]
            trial = self.trial.currentData()
            text = "\n".join((self.saved_id, self.m.description, trial.title, self.goal.currentText(),
                              self.author.text(), self.basis.text(), self.data.digest))
            files.store(folder / (self.saved_id + ".txt"), text.encode("utf-8-sig"))
        except (ValueError, OSError) as exc:
            self.status.setText(f"Сценарий сохранён в базе. Файл не создан. {exc}")

    def monitor(self):
        from .soil_monitoring_dialog import Monitoring
        try:
            dialog = Monitoring(self, self.m.site)
            index = dialog.scenario.findData(self.saved_id)
            if index < 0:
                raise ValueError("Сохранённый сценарий не найден.")
            dialog.scenario.setCurrentIndex(index)
            dialog.exec()
        except (Error, ValueError) as exc:
            QMessageBox.warning(self, "Контроль обработки", str(exc))
