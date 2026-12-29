"""Граф гипотез и конструктор выборок в окне архива."""
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox,
    QFileDialog, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QPushButton, QScrollArea, QSplitter, QTabWidget,
    QTreeWidget, QVBoxLayout, QWidget)

from . import sfedu_analysis as model, sfedu_archive, workspace_pair as pair, project_files as files
from .sfedu_dialog import navigation, grid, item, selected


def label(text=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    return widget


def accept(box, form):
    buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
    buttons.accepted.connect(box.accept)
    buttons.rejected.connect(box.reject)
    form.addRow(buttons)
    box.resize(600, box.sizeHint().height())
    return box.exec() == QDialog.Accepted


class AnalysisDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.archive = parent
        self.path, self.data = parent.path, parent.data
        self.setWindowTitle("Научные гипотезы и выборки · " + self.data.digest[:12])
        self.resize(1150, 720)
        layout = QVBoxLayout(self)
        navigation(self, layout, "Гипотезы и выборки")
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        graph, builder = QWidget(), QWidget()
        self.tabs.addTab(graph, "Граф гипотез")
        self.tabs.addTab(builder, "Аналитические выборки")
        page = QVBoxLayout(graph)
        bar = QHBoxLayout()
        page.addLayout(bar)
        self.hypothesis = QComboBox()
        self.hypothesis.setAccessibleName("Выбранная гипотеза")
        self.hypothesis.setMinimumContentsLength(25)
        self.hypothesis.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        bar.addWidget(self.hypothesis, 1)
        parent.button(bar, "Новая гипотеза…", lambda: self.create(False))
        parent.button(bar, "Связать или пересмотреть…", self.relate)
        parent.button(bar, "Раздел 3.4 и PPTX…", self.publish)
        self.statement = label()
        page.addWidget(self.statement)
        self.network = QScrollArea()
        self.network.setWidgetResizable(True)
        page.addWidget(self.network)
        self.hypothesis.currentIndexChanged.connect(self.draw)
        layout = QVBoxLayout(builder)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.saved = QComboBox()
        self.saved.setAccessibleName("Выборка")
        bar.addWidget(self.saved, 1)
        self.freeze = parent.button(bar, "Зафиксировать выборку…", lambda: self.create(True))
        self.groups = parent.button(bar, "Групповой анализ…", self.group_analysis)
        self.factors = parent.button(bar, "Факторы и достаточность…", self.analyze)
        self.download = parent.button(bar, "Экспорт XLSX…", self.export)
        self.html = parent.button(bar, "HTML…", lambda: self.export(html=True))
        self.html.setToolTip("Выборка с результатами и встроенной книгой XLSX")
        self.description = label()
        layout.addWidget(self.description)
        split = QSplitter()
        layout.addWidget(split)
        self.filters = QTreeWidget()
        self.filters.setHeaderLabel("Фильтры · без отметок — все")
        self.filters.setAccessibleName("Фильтры выборки")
        split.addWidget(self.filters)
        self.preview = grid("Состав выборки", model.COLUMNS)
        split.addWidget(self.preview)
        split.setSizes([280, 820])
        self.summary = label()
        layout.addWidget(self.summary)
        with closing(pair.connect(self.path, True)) as db:
            self.records = model.rows(self.data, sfedu_archive.history(db, self.data.digest))
        for i in model.FILTERS:
            group = item(self.filters, [model.COLUMNS[i]], i)
            for value in sorted({r[i] for r in self.records.values()}, key=str):
                child = item(group, [value or "Без указания"], value)
                child.setCheckState(0, Qt.Unchecked)
        self.filters.topLevelItem(0).setExpanded(True)
        self.filters.itemChanged.connect(self.show_rows)
        self.saved.currentIndexChanged.connect(self.show_rows)
        self.preview.itemDoubleClicked.connect(lambda *_: self.locate())
        if getattr(self.data, "updated", None) or getattr(self.data, "zernograd", None):
            from .sfedu_scenario_dialog import Scenarios
            self.scenarios = Scenarios(self)
            self.tabs.addTab(self.scenarios, "Сценарии восстановления")
        self.reload()

    def select_trial(self, trial, graph=False):
        self.trial = trial
        criteria = {0: trial.pollutant, 2: trial.unit, 3: trial.year, 5: trial.material, 9: trial.sheet}
        with QSignalBlocker(self.filters), QSignalBlocker(self.saved):
            self.saved.setCurrentIndex(0)
            for i in range(self.filters.topLevelItemCount()):
                group = self.filters.topLevelItem(i)
                column = group.data(0, Qt.UserRole)
                found = False
                for j in range(group.childCount()):
                    child = group.child(j)
                    checked = column in criteria and child.data(0, Qt.UserRole) == criteria[column]
                    child.setCheckState(0, Qt.Checked if checked else Qt.Unchecked)
                    found |= checked
                if column in criteria and not found:
                    raise ValueError("Условия паспорта не найдены в редакции. Обновите паспорт.")
                group.setExpanded(False)
        self.show_rows()
        if not self.visible:
            raise ValueError("Нет измерений для выбранных условий.")
        self.tabs.setCurrentIndex(0 if graph else 1)
        self.description.setText(f"{trial.base} · {trial.title} · {trial.pollutant}, {trial.unit}. "
                                 "Проверьте строки и зафиксируйте выборку для оценки достаточности.")

    def select_example(self):
        """Используем те же фильтры, что и при ручном отборе."""
        self.tabs.setCurrentIndex(1)
        with QSignalBlocker(self.filters):
            for i in range(self.filters.topLevelItemCount()):
                group = self.filters.topLevelItem(i)
                column = group.data(0, Qt.UserRole)
                if column not in (0, 9):
                    continue
                group.setExpanded(True)
                for j in range(group.childCount()):
                    child = group.child(j)
                    value = child.data(0, Qt.UserRole)
                    if column == 9:
                        match = value == "микрополевой Батайский полигон"
                    else:
                        match = value in ("ДДТ", "Урожайность") or value.startswith("Субстрат-индуцированное дыхание")
                    if match:
                        child.setCheckState(0, Qt.Checked)
        self.show_rows()
        self.description.setText("Пример Ф2 · Горчица, 2026. Откройте «Групповой анализ…» и выберите "
                                 "«Все варианты · 5». Для ДДТ выберите строку «ризосфера».")

    def reload(self, focus=None):
        with closing(pair.connect(self.path, True)) as db:
            self.nodes, self.links = model.graph(db, self.data.digest)
        for combo in (self.hypothesis, self.saved):
            old = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            if combo == self.saved:
                combo.addItem("Новая выборка")
            for uid, node in self.nodes.items():
                if bool(node.selection) == (combo == self.saved):
                    combo.addItem(node.title + " · " + uid[-6:], uid)
            index = combo.findData(focus) if focus else -1
            combo.setCurrentIndex(max(0, index if index >= 0 else combo.findData(old)))
            combo.blockSignals(False)
        self.draw()
        self.show_rows()

    def show_rows(self):
        uid = self.saved.currentData()
        self.filters.setVisible(not uid)
        self.freeze.setEnabled(not uid)
        self.factors.setEnabled(bool(uid))
        self.download.setEnabled(bool(uid))
        self.html.setEnabled(bool(uid))
        if uid:
            node = self.nodes[uid]
            self.visible = model.snapshot(node)
            changed = sum(self.records.get(k) != row for k, row in self.visible.items() if row[7] != "Первичное · ODSES")
            self.description.setText(f"{node.author} · {node.recorded[:10]} · "
                                     f"Изменений после сохранения: {changed} · {node.criteria[:240]}")
            self.description.setToolTip(node.criteria)
        else:
            criteria = {}
            for n in range(self.filters.topLevelItemCount()):
                group = self.filters.topLevelItem(n)
                choices = [group.child(i) for i in range(group.childCount())]
                criteria[group.data(0, Qt.UserRole)] = [c.data(0, Qt.UserRole) for c in choices
                                                       if c.checkState(0) == Qt.Checked]
            self.visible = model.select(self.records, criteria)
            self.criteria = " · ".join(model.COLUMNS[i] + " — " + ", ".join(str(x or "без указания") for x in vs)
                                       for i, vs in criteria.items() if vs) or "Все размеченные ячейки"
            self.description.setToolTip("")
            self.description.setText("Внутри группы достаточно одного совпадения. Между группами нужны все. "
                                     "Двойной щелчок открывает источник. Число ячеек не равно объёму выборки опытов.")
        saved_report = model.group_report(self.path, uid) if uid else None
        self.groups.setEnabled(bool(saved_report) or bool(self.data.micro) and any(k[0] == 9 for k in self.visible))
        self.groups.setText("Открыть расчёт…" if saved_report else "Групповой анализ…")
        self.preview.clear()
        for key, row in self.visible.items():
            item(self.preview, row, key)
        self.summary.setText(model.summary(self.visible))

    def locate(self):
        sid, sheet, address = selected(self.preview)
        if self.visible[sid, sheet, address][7] == "Первичное · ODSES":
            address = address.split("/")[0]
        self.archive.open_cells(sid, sheet, address)
        self.accept()

    def create(self, sample):
        box = QDialog(self)
        box.setWindowTitle("Зафиксировать выборку" if sample else "Новая научная гипотеза")
        form = QFormLayout(box)
        title, author, criteria = QLineEdit(), QLineEdit(), QLineEdit()
        if sample:
            form.addRow(label(self.criteria[:320] + "\n" + model.summary(self.visible)))
        else:
            source = QComboBox()
            source.addItem("Своя формулировка")
            with closing(pair.connect(self.path, True)) as db:
                for batch, code, statement in db.execute("SELECT batch,id,statement FROM odses_hypothesis ORDER BY id"):
                    source.addItem(f"ODSES · {code} · {batch[:8]}", statement)
            source.activated.connect(lambda *_: title.setText(source.currentData() or ""))
            form.addRow("Взять за основу", source)
        form.addRow("Название" if sample else "Гипотеза", title)
        form.addRow("Цель отбора" if sample else "Условия и критерий проверки", criteria)
        form.addRow("Автор", author)
        if accept(box, form):
            text = criteria.text().strip()
            if sample and text:
                text += " · " + self.criteria
            uid = model.save(self.path, self.data, title.text(), author.text(), text,
                             self.visible if sample else None)
            self.reload(uid)
            if not sample:
                try:
                    files.store(self.folder(5) / (uid + ".txt"),
                                "\n".join((title.text(), text, author.text(), self.data.digest)).encode("utf-8-sig"))
                except (OSError, ValueError) as exc:
                    self.statement.setText(f"Гипотеза сохранена в базе. Файл не создан. {exc}")

    def folder(self, step):
        trial = getattr(self, "trial", None)
        if self.saved.currentData():
            folder = files.selection(self.path, self.nodes[self.saved.currentData()])
        elif trial:
            folder = files.project(self.path, files.experiment(trial.sheet, trial.year))
        else:
            folder = files.project(self.path, "Архив_" + self.data.digest[:12])
        return folder / files.STEPS[step]

    def draw(self):
        uid = self.hypothesis.currentData()
        canvas = QWidget()
        layout = QGridLayout(canvas)
        layout.setAlignment(Qt.AlignTop)
        self.network.setWidget(canvas)
        if not uid:
            self.statement.setText("Создайте гипотезу с проверяемым критерием. "
                                   "На второй вкладке можно собрать и сохранить выборку.")
            return
        node = self.nodes[uid]
        self.statement.setText(f"{node.title}\n{node.author} · {node.criteria}")
        incoming, outgoing = [], []
        for (src, dst), (kind, records) in self.links.items():
            if uid not in (src, dst) or kind == model.REMOVE:
                continue
            other = self.nodes[dst if uid == src else src]
            button = QPushButton(("Выборка" if other.selection else "Гипотеза") +
                                 " · " + other.title[:27] + " · " + other.uid[-6:])
            button.setToolTip(other.title + "\n" + other.criteria)
            button.clicked.connect(lambda checked=False, target=other: self.follow(target))
            note = kind + ("\n" + records[0][3] + " · " + records[0][5] if kind != model.CONFLICT else "")
            if other.selection or dst == uid:
                incoming.append((button, label(note + " →")))
            else:
                outgoing.append((label("→ " + note), button))
        size = max(len(incoming), len(outgoing), 1)
        center = label("Гипотеза\n" + node.title)
        center.setAlignment(Qt.AlignCenter)
        center.setStyleSheet("background:#144d46;color:white;padding:14px;border-radius:8px;")
        layout.addWidget(center, 0, 2, size, 1)
        for col, entries in ((0, incoming), (3, outgoing)):
            for row, (left, right) in enumerate(entries):
                layout.addWidget(left, row, col)
                layout.addWidget(right, row, col + 1)
        if not incoming and not outgoing:
            layout.addWidget(label("Пока нет связей. Добавьте вторую гипотезу или выборку, затем укажите связь."), 0, 3)

    def follow(self, node):
        if node.selection:
            self.saved.setCurrentIndex(self.saved.findData(node.uid))
            self.tabs.setCurrentIndex(1)
        else:
            self.hypothesis.setCurrentIndex(self.hypothesis.findData(node.uid))

    def relate(self):
        uid = self.hypothesis.currentData()
        if not uid or len(self.nodes) < 2:
            raise ValueError("Нужны гипотеза и ещё одна гипотеза или сохранённая выборка")
        box = QDialog(self)
        box.setWindowTitle("Связь и её основание")
        form = QFormLayout(box)
        form.addRow(label(self.nodes[uid].title))
        target, kind = QComboBox(), QComboBox()
        for key, node in self.nodes.items():
            if key != uid:
                target.addItem(("Выборка" if node.selection else "Гипотеза") + " · " + node.title + " · " + key[-6:], key)
        log = QPlainTextEdit()
        log.setReadOnly(True)
        author, reason = QLineEdit(), QLineEdit()
        form.addRow("Связанный объект", target)
        direction = label()
        form.addRow(direction)
        form.addRow("Связь", kind)
        form.addRow("История", log)
        form.addRow("Обоснование", reason)
        form.addRow("Автор", author)

        def update():
            key = target.currentData()
            sample = self.nodes[key].selection
            direction.setText("Выборка → выбранная гипотеза" if sample else "Выбранная гипотеза → другая гипотеза")
            current, records = self.links.get((uid, key), ("", []))
            kind.clear()
            kind.addItem("Выберите решение")
            kind.addItems(model.EVIDENCE if sample else model.RELATIONS)
            if records:
                kind.addItem(model.REMOVE)
            log.setPlainText(current + "\n" + "\n".join(f"{r[2]} · {r[3]} · {r[4]} · {r[5]}" for r in records))
        target.currentIndexChanged.connect(update)
        update()
        if accept(box, form):
            key = target.currentData()
            seen = self.links.get((uid, key), ("", []))[1]
            model.connect(self.path, self.data.digest, uid, key, kind.currentText(), seen, author.text(), reason.text())
            self.reload(uid)

    def publish(self, only=None):
        from .sfedu_publication import publish
        cca = None
        if not only:
            box = QDialog(self)
            box.setWindowTitle("Раздел 3.4 по всей рабочей базе")
            form = QFormLayout(box)
            form.addRow(label("Все сохранённые сценарии, проверки переноса и модели ЮФУ войдут в отчёт. "
                              "Для сверки Зернограда можно выбрать базу CCA."))
            field = QLineEdit()
            field.setPlaceholderText("Без сверки CCA")
            browse = QPushButton("Выбрать cca.db…")
            browse.clicked.connect(lambda: field.setText(QFileDialog.getOpenFileName(
                box, "Проект ZG-2026", "", "База CCA (*.db)")[0]))
            form.addRow(browse, field)
            if not accept(box, form):
                return
            if field.text().strip():
                cca = Path(field.text().strip())
        default = self.folder(9) if only else files.project(self.path, "Сводный_отчёт_ЮФУ") / files.STEPS[9]
        folder = QFileDialog.getExistingDirectory(self, "Куда поместить новую папку отчёта", str(default))
        if folder:
            target = files.version(Path(folder)/("ЮФУ 3.4" if not only else "ЮФУ 3.4 "+only[-8:]))
            publish(self.path, target, cca, only)
            self.summary.setText(f"Сохранено · {target}")
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self, "Отчёт ЮФУ", f"DOCX, HTML, PPTX и реестр источников сохранены в {target}")

    def group_analysis(self):
        from .sfedu_groups_dialog import GroupsDialog
        GroupsDialog(self).exec()

    def analyze(self):
        from .sfedu_factors_dialog import FactorsDialog
        FactorsDialog(self, self.nodes[self.saved.currentData()]).exec()

    def export(self, *, html=False):
        node = self.nodes[self.saved.currentData()]
        folder = QFileDialog.getExistingDirectory(self, "Куда сохранить внутреннюю выборку", str(self.folder(5)))
        if folder:
            target = files.version(Path(folder) / (node.uid + (".html" if html else ".xlsx")))
            report = model.group_report(self.path, node.uid)
            model.export(target, self.data.digest, node, report[1] if report else ())
            self.summary.setText(f"Сохранено · {target}")
