"""Сопоставление вариантов и диагностика состава сохранённой выборки."""
from pathlib import Path
from . import project_files as files

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                               QLineEdit, QPushButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget)

from . import sfedu_analysis as model, sfedu_factors as factors, sfedu_models as models
from . import sfedu_regression, sfedu_transfer
from .sfedu_analysis_dialog import accept, label
from .sfedu_dialog import navigation, grid, item

def case_headers(count):
    variables = ["Y", *(f"X{i+1}" for i in range(count))]
    return ["Шифр", "Год", "Вариант", *variables, *("Адрес "+v for v in variables)]


PREDICTIONS = ("Шифр", "Год", "Исключённый вариант", "Факт", "Прогноз", "Среднее обучения",
               "|Ошибка модели|", "|Ошибка среднего|")


def fill(table, rows):
    table.clear()
    for row in rows:
        entry = item(table, [f"{v:.7g}" if isinstance(v, float) else v for v in row])
        for i, value in enumerate(row):
            if value is not None:
                entry.setToolTip(i, str(value))


class FactorsDialog(QDialog):
    def __init__(self, parent, node):
        super().__init__(parent)
        self.analysis = parent
        self.node = node
        self.records = model.snapshot(node)
        self.groups = factors.series(self.records)
        self.changed = sum(parent.records.get(k) != row for k, row in self.records.items()
                           if row[7] != "Первичное · ODSES")
        self.setWindowTitle("Факторы и достаточность · " + node.title)
        self.resize(1170, 735)
        layout = QVBoxLayout(self)
        navigation(self, layout, "Факторы и достаточность")
        self.response = QComboBox()
        self.response.setAccessibleName("Отклик Y")
        layout.addWidget(self.response)
        bar = QHBoxLayout()
        self.axes = []
        for i in factors.AXES:
            box = QComboBox()
            box.setAccessibleName(model.COLUMNS[i])
            box.currentIndexChanged.connect(self.calculate)
            self.axes.append(box)
            bar.addWidget(label("База · " + model.COLUMNS[i]))
            bar.addWidget(box, 1)
        layout.addLayout(bar)
        self.summary = label()
        layout.addWidget(self.summary)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.checks = grid("Достаточность", ["Проверка", "Наблюдения и необходимые действия"])
        self.checks.setColumnWidth(0, 210)
        self.checks.setUniformRowHeights(False)
        self.checks.setWordWrap(True)
        self.tabs.addTab(self.checks, "Достаточность")
        self.cells = grid("Факторные сочетания", factors.HEADERS)
        self.tabs.addTab(self.cells, "Сочетания и взаимодействия")
        self.cells.itemDoubleClicked.connect(self.trace)
        self.coverage = grid("Сопоставимость", factors.COVERAGE)
        self.tabs.addTab(self.coverage, "Совместные измерения")
        regression = QWidget()
        panel = QVBoxLayout(regression)
        for key in sorted(self.groups):
            book, sheet, indicator, unit = key
            self.response.addItem(f"{indicator} · {unit} · {sheet} · {book}", key)
        controls = QHBoxLayout()
        panel.addLayout(controls)
        self.phase = QComboBox()
        self.phase.setAccessibleName("Фаза прогноза")
        self.phase.addItem("Фаза по отклику", "")
        for phase in sfedu_regression.PHASES:
            self.phase.addItem(phase, phase)
        self.phase.currentIndexChanged.connect(self.fit)
        self.nested = QCheckBox("Подбирать число первых факторов по MAE")
        self.nested.toggled.connect(self.fit)
        controls.addWidget(self.phase)
        controls.addWidget(self.nested)
        self.predictors = []
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(QWidget())
        self.inputs = QFormLayout(scroll.widget())
        panel.addWidget(scroll)
        self.add = QPushButton("Добавить X")
        self.remove = QPushButton("Убрать последний X")
        controls.addWidget(self.add)
        controls.addWidget(self.remove)
        self.add.clicked.connect(lambda: self.resize_inputs(len(self.predictors)+1))
        self.remove.clicked.connect(lambda: self.resize_inputs(len(self.predictors)-1))
        self.resize_inputs(min(2, max(1, len(self.groups)-1)))
        self.coefficients = grid("Модель", ["Параметр", "Результат"])
        self.coefficients.setColumnWidth(0, 365)
        self.coefficients.setUniformRowHeights(False)
        self.coefficients.setWordWrap(True)
        panel.addWidget(self.coefficients)
        self.cases = grid("Полные записи", case_headers(0))
        panel.addWidget(self.cases)
        self.tabs.addTab(regression, "Конструктор модели")
        validation = QWidget()
        panel = QVBoxLayout(validation)
        self.nonnegative = QCheckBox("Отрицательные значения отклика физически невозможны")
        panel.addWidget(self.nonnegative)
        self.verdict = label()
        panel.addWidget(self.verdict)
        self.predictions = grid("Прогнозы по исключённым вариантам", PREDICTIONS)
        panel.addWidget(self.predictions)
        self.tabs.addTab(validation, "Проверка модели")
        self.nonnegative.toggled.connect(self.fit)
        self.store_model = QPushButton("Сохранить версию модели в БД…")
        self.store_model.clicked.connect(lambda: parent.archive.window.guard(self.save_model))
        panel.addWidget(self.store_model)
        registry = QWidget()
        panel = QVBoxLayout(registry)
        form = QFormLayout()
        panel.addLayout(form)
        self.version, self.other = QComboBox(), QComboBox()
        for title, box in (("Паспорт", self.version), ("Сравнить с", self.other)):
            form.addRow(title, box)
            box.currentIndexChanged.connect(self.show_model)
        self.comparison = label()
        panel.addWidget(self.comparison)
        self.passport = grid("Сохранённая версия", ["Параметр", "Значение", "Вторая версия"])
        self.passport.setColumnWidth(0, 245)
        self.passport.setColumnWidth(1, 485)
        panel.addWidget(self.passport)
        self.restore = QPushButton("Подставить факторы этой версии в текущую выборку")
        self.restore.clicked.connect(self.restore_model)
        panel.addWidget(self.restore)
        self.download = QPushButton("Выгрузить выбранный паспорт и прогнозы в XLSX…")
        self.download.clicked.connect(lambda: parent.archive.window.guard(self.export_model))
        panel.addWidget(self.download)
        self.publication = QPushButton("Раздел 3.4 и PPTX по выбранной модели…")
        self.publication.clicked.connect(lambda: parent.archive.window.guard(
            lambda: parent.publish(self.version.currentData())))
        panel.addWidget(self.publication)
        self.transfer = QPushButton("Проверить перенос на другой сезон или опыт…")
        self.transfer.clicked.connect(lambda: parent.archive.window.guard(self.open_transfer))
        panel.addWidget(self.transfer)
        self.tabs.addTab(registry, "Реестр моделей")
        self.refresh_models()
        self.hint = label()
        layout.addWidget(self.hint)
        self.tabs.currentChanged.connect(self.explain)
        self.explain()
        save = QPushButton("Сохранить расчёт и выборку в XLSX…")
        self.tabs.currentChanged.connect(lambda: save.setVisible(self.tabs.currentWidget() is not registry))
        save.clicked.connect(lambda: parent.archive.window.guard(self.export))
        layout.addWidget(save)
        self.response.currentIndexChanged.connect(self.reset)
        self.reset()

    def explain(self):
        self.hint.setText((
            "Проверка структуры, а не статистической мощности. Разные шифры не гарантируют независимость.",
            "Δ = среднее минус база в том же году и материале. Взаимодействия — разности разностей. "
            "Прочерк означает, что сравнение не определено. Двойной щелчок откроет первую ячейку группы.",
            "Совпадение требует общего шифра сосуда или делянки, года и варианта. "
            "Повторяющиеся ключи исключаются. Для расчёта нужны совпадения сразу по всем факторам.",
            "Расположите факторы в порядке приоритета. Вложенная проверка сравнит X1, X1 + X2 и далее "
            "на обучающих вариантах. Для всех наборов используются одни и те же полные записи.",
            "Укажите факторы на предыдущей вкладке. Каждый вариант целиком исключается из обучения. "
            "MAE — средняя абсолютная ошибка, RMSE — корень из средней квадратичной ошибки. "
            "Для переноса на новый участок нужна независимая проверка.",
            "Реестр охватывает текущую редакцию архива. Здесь показаны сохранённые результаты. "
            "Изменение факторов в окне не меняет паспорт."
        )[self.tabs.currentIndex()])

    def reset(self):
        self.nonnegative.blockSignals(True)
        self.nonnegative.setChecked(self.response.currentData()[2] in (
            "ДДТ", "Урожайность", "Азот", "Сухой вес надземной части/корней"))
        self.nonnegative.blockSignals(False)
        for box, choices in zip(self.axes, factors.levels(self.groups[self.response.currentData()])):
            box.blockSignals(True)
            box.clear()
            for value in choices:
                box.addItem(str(value or "Без указания"), value)
            box.blockSignals(False)
        self.calculate()

    def calculate(self):
        self.report = factors.analyze(self.records, self.response.currentData(),
                                      tuple(b.currentData() for b in self.axes), self.changed)
        fill(self.checks, self.report.checks)
        fill(self.cells, self.report.groups)
        fill(self.coverage, self.report.coverage)
        self.summary.setText(self.report.checks[0][1] + " " + model.summary(self.groups[self.response.currentData()]))
        self.fit()

    def resize_inputs(self, count):
        while len(self.predictors) < count:
            box = QComboBox()
            box.addItem("Выберите количественный фактор")
            for i in range(self.response.count()):
                box.addItem(self.response.itemText(i), self.response.itemData(i))
            self.predictors.append(box)
            self.inputs.addRow(f"X{len(self.predictors)}", box)
            box.currentIndexChanged.connect(self.fit)
        while len(self.predictors) > count:
            self.inputs.removeRow(self.predictors.pop())
        self.add.setEnabled(count < len(self.groups)-1)
        self.remove.setEnabled(count > 1)
        if hasattr(self, "cases"):
            self.fit()

    def options(self):
        return dict(nested=self.nested.isChecked(), phase=self.phase.currentData())

    def fit(self):
        self.predictor_keys = [b.currentData() for b in self.predictors]
        if not all(self.predictor_keys):
            self.predictor_keys = []
        headers = case_headers(len(self.predictor_keys))
        self.cases.setColumnCount(len(headers))
        self.cases.setHeaderLabels(headers)
        self.notes, self.complete, self.forecasts = sfedu_regression.evaluate(
            self.groups, self.response.currentData(), self.predictor_keys,
            nonnegative=self.nonnegative.isChecked(), **self.options())
        metrics = dict(self.notes)
        if self.forecasts:
            self.verdict.setText(f"{metrics['Решение']} · MAE модели {metrics['MAE модели']:.5g}, "
                                 f"среднего {metrics['MAE среднего']:.5g} · "
                                 f"RMSE модели {metrics['RMSE модели']:.5g}, среднего {metrics['RMSE среднего']:.5g} · "
                                 f"отрицательных прогнозов {metrics['Отрицательных прогнозов']}")
        else:
            self.verdict.setText(metrics["Проверка недоступна"])
        fill(self.predictions, self.forecasts)
        self.store_model.setEnabled(bool(self.forecasts))
        fill(self.coefficients, self.notes)
        fill(self.cases, self.complete)

    def refresh_models(self):
        self.models = models.registry(self.analysis.path, self.analysis.data.digest)
        for box in (self.version, self.other):
            box.blockSignals(True)
            box.clear()
            if box is self.other:
                box.addItem("Без сравнения")
            for uid, data in self.models.items():
                title = self.analysis.nodes[data["sample"]].title
                mode = "подбор" if data.get("options", {}).get("nested") else "задано"
                box.addItem(f"{title} · {mode} X: {len(data['predictors'])} · {data['response'][2]} · "
                            f"{data['recorded'][:16]} · {uid[-8:]}", uid)
            box.blockSignals(False)
        self.download.setEnabled(bool(self.models))
        self.publication.setEnabled(bool(self.models))
        self.show_model()

    def save_model(self):
        box = QDialog(self)
        box.setWindowTitle("Новая версия модели")
        form = QFormLayout(box)
        author, assumptions, previous = QLineEdit(), QLineEdit(self.node.criteria), QComboBox()
        previous.addItem("Новая модель")
        for i, (uid, data) in enumerate(self.models.items()):
            if data["sample"] == self.node.uid:
                previous.addItem(self.version.itemText(i), uid)
        form.addRow("Автор", author)
        form.addRow("Методики и допущения", assumptions)
        audit = QCheckBox("Все X доступны к моменту прогноза и не вычислены из Y")
        form.addRow(audit)
        form.addRow("Продолжить версию", previous)
        if accept(box, form):
            if not audit.isChecked():
                raise ValueError("Проверьте происхождение и сроки получения каждого фактора.")
            uid = models.save(self.analysis.path, self.analysis.data.digest, self.node,
                              self.response.currentData(), self.predictor_keys, self.nonnegative.isChecked(),
                              author.text(), assumptions.text(), previous.currentData(), options=self.options())
            self.refresh_models()
            self.version.setCurrentIndex(self.version.findData(uid))
            self.tabs.setCurrentIndex(self.tabs.count()-1)

    def restore_model(self):
        data = self.models[self.version.currentData()]
        self.resize_inputs(len(data["predictors"]))
        options = data.get("options", {})
        self.nested.setChecked(options.get("nested", False))
        self.phase.setCurrentIndex(self.phase.findData(options.get("phase", "")))
        for box, key in zip((self.response, *self.predictors), (data["response"], *data["predictors"])):
            box.setCurrentIndex(next(i for i in range(box.count()) if box.itemData(i) == tuple(key)))
        self.nonnegative.setChecked(data["nonnegative"])
        self.tabs.setCurrentIndex(self.tabs.indexOf(self.store_model.parentWidget()))

    def show_model(self):
        self.restore.setEnabled(False)
        self.transfer.setEnabled(False)
        if not self.models:
            self.comparison.setText("Сохраните расчёт на вкладке «Проверка модели».")
            return
        data = self.models[self.version.currentData()]
        node = self.analysis.nodes[data["sample"]]
        self.details = [("ID модели", data["uid"]), ("Предыдущая версия", data["previous"]),
                        ("Автор", data["author"]), ("Время UTC", data["recorded"]),
                        ("Выборка", node.title), ("ID выборки", node.uid), ("SHA-256 архива", data["archive"]),
                        ("SHA-256 состава", data["selection"]), ("Метод", data["method"]),
                        ("Методики и допущения", data["assumptions"])]
        self.details.extend(("Гипотеза", " · ".join(h)) for h in data["hypotheses"])
        self.details.append(("Y", " · ".join(data["response"])))
        self.details.extend((f"X{i}", " · ".join(key)) for i, key in enumerate(data["predictors"], 1))
        comparison = []
        try:
            models.reproduce(node, data)
            self.transfer.setEnabled(True)
            self.restore.setEnabled(node.uid == self.node.uid)
            status = "Расчёт воспроизведён по сохранённой выборке."
            if self.other.currentData():
                other = self.models[self.other.currentData()]
                models.reproduce(self.analysis.nodes[other["sample"]], other)
                comparison = models.compare(data, other)
                status = "Обе версии воспроизведены. Сравнение на одинаковых наблюдениях."
        except ValueError as exc:
            status = str(exc)
        self.comparison.setText(status)
        fill(self.passport, comparison + self.details + data["notes"])

    def open_transfer(self):
        data = self.models[self.version.currentData()]
        source = self.analysis.nodes[data["sample"]]
        box = QDialog(self)
        box.setWindowTitle("Проверка переноса · " + source.title)
        box.resize(1100, 680)
        panel = QVBoxLayout(box)
        panel.addWidget(label("Коэффициенты зафиксированы. Выберите другую выборку того же архива. "
                              "Проверьте сопоставимость методик и сроки доступности X. "
                              "Вывод касается только ошибки прогноза на выбранных наблюдениях."))
        target = QComboBox()
        target.setAccessibleName("Выборка для проверки")
        target.addItem("Выберите сезон или опыт")
        for uid, node in self.analysis.nodes.items():
            if node.selection and uid != source.uid:
                target.addItem(node.title + " · " + uid[-8:], uid)
        panel.addWidget(target)
        status = label()
        panel.addWidget(status)
        tabs = QTabWidget()
        panel.addWidget(tabs)
        tables = []
        for title, columns in (("Итоги", ("Показатель", "Значение")),
                               ("Прогнозы", sfedu_transfer.headers(data)),
                               ("Исключения", (*sfedu_transfer.HEADERS[:4], "Причина"))):
            table = grid(title, columns)
            tabs.addTab(table, title)
            tables.append(table)
        tables[0].setColumnWidth(0, 240)
        author = QLineEdit()
        author.setPlaceholderText("Автор проверки для графа гипотез")
        panel.addWidget(author)
        save = QPushButton("Записать критерий и результат в граф гипотез")
        download = QPushButton("Выгрузить проверку в XLSX…")
        panel.addWidget(save)
        panel.addWidget(download)
        report = None

        def update():
            nonlocal report
            report = None
            for table in tables:
                table.clear()
            status.clear()
            save.setEnabled(False)
            download.setEnabled(False)
            if not target.currentData():
                return
            try:
                report = sfedu_transfer.check(source, data, self.analysis.nodes[target.currentData()])
            except ValueError as exc:
                status.setText(str(exc))
                return
            for table, rows in zip(tables, report):
                fill(table, rows)
            info = dict(report[0])
            status.setText(f"{info['Решение']} · {info['Критерий']}. Вне диапазона X — "
                           f"{info['Вне диапазона X']} из {info['Проверено']}. {info['Ограничение']}")
            save.setEnabled(True)
            download.setEnabled(True)

        def record():
            uid = sfedu_transfer.save(self.analysis.path, data["archive"], data["uid"],
                                      target.currentData(), author.text())
            self.analysis.reload(uid)
            save.setEnabled(False)
            status.setText("Результат записан в граф гипотез · " + uid)

        def export():
            name, _ = QFileDialog.getSaveFileName(box, "Проверка переноса", str(files.version(self.analysis.folder(6) / "Перенос.xlsx")), "Excel (*.xlsx)")
            if name:
                path = Path(name if name.lower().endswith(".xlsx") else name+".xlsx")
                sfedu_transfer.export(path, data, self.analysis.nodes[target.currentData()], report)

        target.currentIndexChanged.connect(update)
        save.clicked.connect(lambda: self.analysis.archive.window.guard(record))
        download.clicked.connect(lambda: self.analysis.archive.window.guard(export))
        update()
        box.exec()

    def export_model(self):
        data = self.models[self.version.currentData()]
        node = self.analysis.nodes[data["sample"]]
        target = files.version(files.selection(self.analysis.path, node) / files.STEPS[6] / (data["uid"] + ".xlsx"))
        name, _ = QFileDialog.getSaveFileName(self, "Паспорт модели", str(target), "Excel (*.xlsx)")
        if name:
            model.export(Path(name if name.lower().endswith(".xlsx") else name+".xlsx"), data["archive"], node, [
                ("Модель", ("Параметр", "Значение"), self.details + data["notes"]),
                ("Полные записи", case_headers(len(data["predictors"])), data["cases"]),
                ("Проверка модели", PREDICTIONS, data["forecasts"])])

    def trace(self, entry, column):
        keys = self.report.keys[self.cells.indexOfTopLevelItem(entry)]
        if keys:
            self.analysis.archive.open_cells(*keys[0])
            self.accept()
            self.analysis.accept()

    def export(self):
        name, _ = QFileDialog.getSaveFileName(self, "Расчёт ЮФУ", str(files.version(self.analysis.folder(6) / "Факторы.xlsx")), "Excel (*.xlsx)")
        if not name:
            return
        path = Path(name)
        if path.suffix.lower() != ".xlsx":
            path = Path(name + ".xlsx")
        settings = [("Отклик Y", self.report.title)]
        settings.extend(("База · " + model.COLUMNS[i], v) for i, v in zip(factors.AXES, self.report.reference))
        settings.extend((f"X{i}", " · ".join(key)) for i, key in enumerate(self.predictor_keys, 1))
        settings.extend([("Δ", "Среднее минус базовый вариант при том же годе и материале. "
                         "Δ, % = 100 × Δ / среднее базы, если оно не равно нулю."),
                         ("Взаимодействия", "Разности разностей относительно выбранных уровней. "
                          "Пусто при отсутствии сравнения. SD — выборочное стандартное отклонение записей."),
                         ("Совпадение", "Один шифр сосуда или делянки, год и вариант. "
                          "Число совместных пар может превышать число полных записей.")])
        model.export(path, self.analysis.data.digest, self.node, [
            ("Достаточность", ("Проверка", "Результат"), settings + self.report.checks),
            ("Сочетания", factors.HEADERS, self.report.groups),
            ("Совместные измерения", factors.COVERAGE, self.report.coverage),
            ("Модель", ("Параметр", "Значение"), self.notes),
            ("Полные записи", case_headers(len(self.predictor_keys)), self.complete),
            ("Проверка модели", PREDICTIONS, self.forecasts)])
        self.summary.setText(f"Сохранено · {path}")
