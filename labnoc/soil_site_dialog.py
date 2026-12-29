"""Паспорт участка и повторный отбор."""
from contextlib import closing
from sqlite3 import Error

from PySide6.QtCore import QDate, QSignalBlocker, Qt
from PySide6.QtWidgets import (QComboBox, QDateEdit, QDialog, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout)

from . import soil_sites as sites
from . import soil_thresholds
from .sfedu_dialog import grid, item, selected
from .workspace_pair import connect


class Sites(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.path = window.path
        self.setWindowTitle("Паспорта участков")
        self.resize(1100, 670)
        layout = QVBoxLayout(self)
        self.site, self.point = QComboBox(), QComboBox()
        for combo, title, action in ((self.site, "Участок", self.new_site),
                                     (self.point, "Точка", self.new_point)):
            row = QHBoxLayout()
            layout.addLayout(row)
            combo.setAccessibleName(title)
            row.addWidget(QLabel(title))
            row.addWidget(combo, 1)
            button = QPushButton("Добавить…")
            button.setAccessibleName("Добавить участок" if combo is self.site else "Добавить точку")
            button.clicked.connect(action)
            row.addWidget(button)
            if combo is self.point:
                self.add_point = button
            else:
                experiments = QPushButton("Опыты Ф1 и Ф2…")
                experiments.clicked.connect(lambda: window.guard(self.experiments))
                row.addWidget(experiments)
                folder = QPushButton("Файлы участка…")
                folder.clicked.connect(lambda: window.guard(self.open_files))
                row.addWidget(folder)
        self.table = grid("История проб по слоям", ("Дата", "Проба", "От, см", "До, см",
                                                     "Методика", "Исполнитель", "Исходная проба"))
        self.table.setSortingEnabled(False)
        layout.addWidget(self.table)
        self.status = QLabel()
        layout.addWidget(self.status)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.add = QPushButton("Новая проба…")
        self.repeat = QPushButton("Повторить отбор по выбранной пробе…")
        self.add.clicked.connect(lambda: self.sample(False))
        self.repeat.clicked.connect(lambda: self.sample(True))
        self.measure = QPushButton("Добавить показатель…")
        self.measure.clicked.connect(self.reading)
        self.thresholds = QPushButton("Нагрузка и ИПБС…")
        self.thresholds.clicked.connect(lambda: window.guard(self.threshold_dialog))
        for button in (self.add, self.repeat, self.measure, self.thresholds):
            row.addWidget(button)
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.PlainText)
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.results = grid("Диагностика", ("Группа", "Показатель", "Материал", "Ед.", "Метод анализа",
                                            "Исходная", "Выбранная", "Разность", "Источник исходной",
                                            "Источник выбранной"))
        layout.addWidget(self.results)
        forecast = QPushButton("Прогноз по выбранному показателю загрязнения…")
        forecast.clicked.connect(lambda: window.guard(self.forecast))
        actions = QHBoxLayout()
        layout.addLayout(actions)
        actions.addWidget(forecast)
        options = QPushButton("Подбор технологии по измерению…")
        options.clicked.connect(lambda: window.guard(self.options()))
        actions.addWidget(options)
        self.control = QPushButton("Контроль обработки…")
        self.control.clicked.connect(lambda: window.guard(self.monitoring))
        actions.addWidget(self.control)
        self.table.itemSelectionChanged.connect(lambda: window.guard(self.diagnose))
        self.site.currentIndexChanged.connect(lambda: window.guard(self.points))
        self.point.currentIndexChanged.connect(lambda: window.guard(self.refresh))
        self.reload()

    def open_files(self):
        from . import project_files as files
        if not self.site.currentData():
            raise ValueError("Выберите участок.")
        self.parent().project_files(files.project(self.path, "Участок_" + self.site.currentData()))

    def experiments(self):
        from .soil_experiments import Experiments
        Experiments(self).exec()

    def reload(self, current=None):
        with closing(connect(self.path, readonly=True)) as db, QSignalBlocker(self.site):
            self.site.clear()
            for uid, name, soil, purpose in db.execute("SELECT * FROM soil_site ORDER BY name,id"):
                self.site.addItem(f"{name} · {soil} · {purpose} · {uid[-8:]}", uid)
            if current:
                self.site.setCurrentIndex(self.site.findData(current))
        self.points()

    def points(self, current=None):
        site = self.site.currentData()
        self.add_point.setEnabled(bool(site))
        self.thresholds.setEnabled(bool(site))
        self.control.setEnabled(bool(site))
        with closing(connect(self.path, readonly=True)) as db, QSignalBlocker(self.point):
            self.point.clear()
            for code, location in db.execute("SELECT code,location FROM soil_point WHERE site=? ORDER BY code", (site,)):
                self.point.addItem(f"{code} · {location}", code)
            if current:
                self.point.setCurrentIndex(self.point.findData(current))
        self.refresh()

    def threshold_dialog(self):
        soil, groups = soil_thresholds.scales(self.path, self.site.currentData())
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Раздел 3.3 · {soil}")
        dialog.resize(970, 470)
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        layout.addLayout(form)
        substance, dose = QComboBox(), QLineEdit()
        substance.addItem("Форма или размер неизвестны")
        substance.addItems(sorted(groups))
        form.addRow("Вещество и форма частиц", substance)
        form.addRow("Добавка элемента, мг/кг почвы", dose)
        layout.addWidget(QLabel("Для оксида укажите массу элемента. Не прибавляйте фон и не вводите валовое содержание."))
        table = grid("Источники 3.3", ("Снижение ИПБС", "От", "До", "Ед.", "Лист и ячейка", "Проверка", "Книга", "Редакция"))
        layout.addWidget(table)
        result = QLabel()
        result.setTextFormat(Qt.PlainText)
        result.setWordWrap(True)
        result.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(result)
        layout.addWidget(QLabel("Шкала опыта ЮФУ. Принадлежность к классу не подтверждает безопасность применения."))

        def update():
            rows = groups.get(substance.currentText(), [])
            if not rows:
                result.setText("Уточните форму и размер частиц. Оценка приостановлена.")
                return
            warnings = []
            if any(r[12] == soil_thresholds.OXIDES + "!C9" and r[14] for r in rows):
                warnings.append("NiO, C9. В архиве < 10, в таблице 3.3.2 отчёта < 102 мг/кг. Требуется сверка.")
            if "«рваные»" in substance.currentText():
                warnings.append("Порог 10 % получен экстраполяцией ниже минимальной ненулевой дозы 45 мг/кг.")
            try:
                band, limit = soil_thresholds.assess(rows, dose.text())
                message = f"Снижение ИПБС относительно контроля {band}. Порог снижения на 10 % — {limit:g} мг/кг."
            except ValueError as exc:
                message = str(exc)
            result.setText("\n".join([message, *warnings]))

        def populate():
            table.clear()
            for r in groups.get(substance.currentText(), []):
                item(table, (*r[5:9], r[12], r[15] or ("Проверить" if r[14] else ""), r[13], r[17]))
            for i in range(5):
                table.resizeColumnToContents(i)
            dose.clear()
            update()

        substance.currentIndexChanged.connect(populate)
        dose.textChanged.connect(update)
        populate()
        dialog.exec()

    def refresh(self):
        self.table.clear()
        self.diagnose()
        site, point = self.site.currentData(), self.point.currentData()
        self.add.setEnabled(bool(point))
        for row in sites.history(self.path, site, point):
            item(self.table, (QDate.fromString(row[0], "yyyy-MM-dd").toString("dd.MM.yyyy"), *row[1:]), row)
        self.status.setText("Добавьте участок." if not site else "Добавьте точку отбора." if not point
                            else "Пробы сгруппированы по слоям. Для повторного отбора выберите исходную строку.")

    def diagnose(self):
        self.results.clear()
        self.summary.setText("Для диагностики выберите пробу в истории.")
        active = bool(self.table.selectedItems())
        self.repeat.setEnabled(active)
        self.measure.setEnabled(active)
        if not active:
            return
        code = selected(self.table)[1]
        previous, changed, rows = sites.diagnosis(self.path, self.site.currentData(), code)
        heading = (f"Исходная проба {previous}, выбранная {code}." if previous
                   else f"Выбрана проба {code} без связи с исходной.")
        if changed:
            heading += " Методика отбора изменилась. Разность не рассчитана."
        measured = {r[0] for r in rows if r[6] is not None}
        gaps = [g for g in sites.GROUPS if g not in measured]
        heading += f" Охват групп показателей {len(measured)} из {len(sites.GROUPS)}."
        if gaps:
            heading += " Нет измерений — " + ", ".join(gaps) + "."
        self.summary.setText(heading + " Сравнение по совпадающим показателю, материалу, единице и методу анализа.")
        def number(value):
            return "Нет данных" if value is None else str(value).replace(".", ",")

        for *fields, old, new, change, origin, source in rows:
            difference = None if change is None else format(change, ".12g").replace(".", ",")
            item(self.results, (*fields, number(old) if previous else None, number(new), difference, origin, source),
                 fields if fields[1] else None)
        for column in range(8):
            self.results.resizeColumnToContents(column)

    def monitoring(self):
        from .soil_monitoring_dialog import Monitoring
        Monitoring(self, self.site.currentData()).exec()

    def options(self):
        from .soil_options_dialog import Options
        Options(self, self.site.currentData(), selected(self.table)[1], selected(self.results)).exec()

    def forecast(self):
        from .soil_forecast_dialog import Forecast
        fields = selected(self.results)
        if not fields or fields[0] != sites.GROUPS[0]:
            raise ValueError("Выберите строку с показателем загрязнения в таблице диагностики.")
        Forecast(self, self.site.currentData(), selected(self.table)[1], fields).exec()

    def reading(self):
        code = selected(self.table)[1]
        category = QComboBox()
        category.addItems(sites.GROUPS)
        labels = ("Показатель и форма вещества", "Материал и фаза", "Единица измерения",
                  "Метод анализа", "Измеренное значение", "Источник (протокол, строка)")
        fields = [QLineEdit() for _ in labels]
        fields[4].setPlaceholderText("Число, включая 0")
        if self.results.selectedItems():
            definition = selected(self.results)
            if definition:
                category.setCurrentText(definition[0])
                for field, text in zip(fields, definition[1:]):
                    field.setText(text)

        def save():
            sites.record(self.path, self.site.currentData(), code, category.currentText(),
                         *(field.text() for field in fields))
            self.diagnose()

        self.form(f"Диагностика · проба {code}", [("Группа", category), *zip(labels, fields)], save)

    def form(self, title, fields, save):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        layout = QFormLayout(dialog)
        for label, field in fields:
            layout.addRow(label, field)
        submit = QPushButton("Сохранить")
        layout.addRow(submit)

        def accept():
            try:
                save()
            except (ValueError, Error) as exc:
                QMessageBox.warning(dialog, title, str(exc))
                return
            dialog.accept()

        submit.clicked.connect(accept)
        dialog.exec()

    def new_site(self):
        name, soil, purpose = QLineEdit(), QLineEdit(), QLineEdit()
        self.form("Новый участок", [("Название", name), ("Тип почвы", soil), ("Назначение", purpose)],
                  lambda: self.reload(sites.create_site(self.path, name.text(), soil.text(), purpose.text())))

    def new_point(self):
        code, location = QLineEdit(), QLineEdit()
        self.form("Точка отбора", [("Шифр точки", code), ("Ориентир или координаты", location)],
                  lambda: self.points(sites.add_point(self.path, self.site.currentData(), code.text(), location.text())))

    def sample(self, repeat):
        origin = selected(self.table) if repeat else None
        code, method, collector = QLineEdit(), QLineEdit(), QLineEdit()
        day = QDateEdit(QDate.currentDate())
        day.setDisplayFormat("dd.MM.yyyy")
        day.setMaximumDate(QDate.currentDate())
        day.setCalendarPopup(True)
        top, bottom = QDoubleSpinBox(), QDoubleSpinBox()
        for index, field in enumerate((top, bottom), 2):
            field.setRange(0, 100000)
            if origin:
                field.setValue(origin[index])
                field.setReadOnly(True)
        if origin:
            method.setText(origin[4])

        def save():
            sites.add_sample(self.path, self.site.currentData(), self.point.currentData(), code.text(),
                             day.date().toString("yyyy-MM-dd"), method.text(), collector.text(),
                             top.value(), bottom.value(), repeat=origin[1] if origin else None)
            self.refresh()

        self.form(f"Повторный отбор по пробе {origin[1]}" if origin else "Новая проба",
                  [("Шифр пробы", code), ("Дата", day), ("Верх слоя, см", top), ("Низ слоя, см", bottom),
                   ("Методика отбора", method), ("Исполнитель", collector)], save)
