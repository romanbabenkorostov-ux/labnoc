"""Просмотр первоисточников и согласование архива ЮФУ."""
from collections import defaultdict
from contextlib import closing
import json
import re
from pathlib import Path

from openpyxl.utils.cell import coordinate_from_string
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog,
    QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
    QMessageBox, QPushButton, QSplitter, QTabWidget, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget)

from . import sfedu_archive as archive, workspace_pair as pair, project_files as files


ARCHIVE_NAME = "SFEDU-2026-12-25-reports.sqlite"


def navigation(dialog, layout, title):
    row = QHBoxLayout()
    layout.addLayout(row)
    dialog.back = QPushButton("← Назад")
    dialog.back.setShortcut("Alt+Left")
    dialog.back.setAutoDefault(False)
    dialog.back.clicked.connect(dialog.reject)
    row.addWidget(dialog.back)
    row.addWidget(QLabel(title))
    row.addStretch()
    return row


def grid(title, headers):
    table = QTreeWidget()
    table.setAccessibleName(title)
    table.setHeaderLabels(headers)
    table.setRootIsDecorated(False)
    table.setUniformRowHeights(True)
    table.setAlternatingRowColors(True)
    for i, header in enumerate(headers):
        table.setColumnWidth(i, 230 if header in ("Книга", "Лист", "Показатель", "Обозначение") else 125)
    return table


def item(parent, fields, key=None):
    entry = QTreeWidgetItem(parent, [str(f) if f is not None else "—" for f in fields])
    entry.setData(0, Qt.UserRole, key)
    return entry


def selected(table):
    row = table.currentItem()
    if not row or row.isHidden():
        raise ValueError("Выберите строку")
    return row.data(0, Qt.UserRole)


class ArchiveDialog(QDialog):
    def __init__(self, window, parent=None, *, digest=None):
        super().__init__(parent or window)
        self.window = window
        self.path = window.path
        self.setWindowTitle("Архив ЮФУ 2026")
        self.resize(1170, 740)
        layout = QVBoxLayout(self)
        nav = navigation(self, layout, "Архив ЮФУ 2026")
        from .desktop import app_folder
        self.local = app_folder() / "SFEDU" / ARCHIVE_NAME
        if not self.local.is_file():
            self.local = files.root(self.path) / "SFEDU" / ARCHIVE_NAME
        self.quick = self.button(nav, "Принять архив ЮФУ от 25.12.2026", lambda: self.receive(self.local))
        self.quick.setVisible(self.local.is_file())
        self.quick.setToolTip(str(self.local))
        self.example = self.button(nav, "Пример Ф2", lambda: self.analyze(example=True))
        self.example.setToolTip("Выборка из Золотого пути. Содержание ДДТ, урожайность и субстрат-индуцированное дыхание (СИД)")
        self.example.hide()
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.versions = QComboBox()
        self.versions.setPlaceholderText("Нет принятого архива")
        self.versions.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.versions.setMinimumContentsLength(12)
        self.versions.setAccessibleName("Редакция архива")
        bar.addWidget(self.versions, 1)
        self.button(bar, "Выбрать файл архива…", self.receive)
        self.analysis = self.button(bar, "Гипотезы и выборки…", self.analyze)
        self.analysis.setEnabled(False)
        self.save_source = self.button(bar, "Сохранить исходник…", self.export)
        self.save_source.setEnabled(False)
        self.info = QLabel("Для четырёх серий опытов выберите " + ARCHIVE_NAME +
                           ". Рабочая база и учебный пример demo.sqlite для приёма не подходят.")
        self.info.setTextFormat(Qt.PlainText)
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.tabs.setEnabled(False)
        page = QWidget()
        self.tabs.addTab(page, "Дерево опытов")
        body = QVBoxLayout(page)
        split = QSplitter()
        body.addWidget(split)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabel("Книга → лист → год или блок → вариант")
        split.addWidget(self.tree)
        self.cells = grid("Ячейки", ["Адрес", "Значение", "Показатель", "Объект учёта", "Формула XLSX"])
        split.addWidget(self.cells)
        split.setSizes([365, 765])
        self.button(body, "Указать соответствие выбранной ячейки…", lambda: self.edit(True))
        self.npk = grid("Сверка", ["Разность", "Word", "Excel", "Адрес", "Год", "Вариант", "Показатель",
                                  "Единица измерения", "Рисунок", "Диаграмма", "Лист", "Книга", "Отчёт"])
        self.tabs.addTab(self.npk, "Сверка NPK · двойной щелчок к ячейке")
        self.terms = grid("Словарь", ["Обозначение", "Решение", "Источник", "Значение или вопрос"])
        self.terms.setColumnWidth(2, 275)
        self.tabs.addTab(self.terms, "Словарь и вопросы")
        self.matrix = grid("Матрица", ["Объект учёта"])
        self.tabs.addTab(self.matrix, "Матрица соответствий")
        self.matrix.itemDoubleClicked.connect(lambda entry, col: window.guard(lambda: self.follow(entry, col)))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по текущей таблице")
        self.search.setAccessibleName("Поиск по таблице")
        layout.addWidget(self.search)
        self.details = QLabel()
        self.details.setTextFormat(Qt.PlainText)
        self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.details)
        self.agree = self.button(layout, "Согласовать термин или ответить на вопрос…", lambda: self.edit(False))
        self.agree.hide()
        self.tree.currentItemChanged.connect(self.display)
        self.npk.itemDoubleClicked.connect(lambda *_: window.guard(self.locate))
        self.terms.itemDoubleClicked.connect(lambda *_: window.guard(lambda: self.edit(False)))
        self.tabs.currentChanged.connect(self.changed)
        self.search.textChanged.connect(self.filter)
        for table in (self.cells, self.npk, self.terms, self.matrix):
            table.currentItemChanged.connect(self.describe)
        with closing(pair.connect(self.path, True)) as db:
            for uid, name in db.execute("SELECT digest,name FROM sfedu_archive ORDER BY rowid DESC"):
                self.versions.addItem(name + " · " + uid[:12], uid)
        self.versions.activated.connect(lambda *_: self.try_load())
        if digest:
            index = self.versions.findData(digest)
            if index < 0:
                raise ValueError("Редакция больше не доступна. Откройте паспорт заново.")
            self.versions.setCurrentIndex(index)
            self.load()
        elif self.versions.count():
            self.versions.setCurrentIndex(0)
            self.try_load()

    def button(self, layout, label, action):
        button = QPushButton(label)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: self.window.guard(action))
        layout.addWidget(button)
        return button

    def analyze(self, example=False):
        from .sfedu_analysis_dialog import AnalysisDialog
        dialog = AnalysisDialog(self)
        if example:
            dialog.select_example()
        dialog.exec()

    def receive(self, source=None):
        if source is None:
            start = str(self.local) if self.local.is_file() else str(files.setup(self.path) / "SFEDU")
            filename, _ = QFileDialog.getOpenFileName(
                self, "Выберите архив опытов ЮФУ", start,
                "Архивы ЮФУ (SFEDU*.sqlite);;Все базы SQLite (*.sqlite)")
            if not filename:
                return
            source = Path(filename)
        self.try_load(source)

    def try_load(self, source=None):
        previous = getattr(self, "data", None)
        try:
            self.load(source, ask=True)
        except Exception as exc:
            if previous is not None:
                self.versions.setCurrentIndex(self.versions.findData(previous.digest))
                if self.data is not previous:
                    self.data = previous
                    self.populate()
            elif hasattr(self, "data"):
                del self.data
                self.example.hide()
                self.tabs.setEnabled(False)
                self.analysis.setEnabled(False)
                self.save_source.setEnabled(False)
                self.agree.setEnabled(False)
            name = source.name if source else "Сохранённая редакция"
            action = ("Нажмите «Принять архив ЮФУ от 25.12.2026»" if not self.quick.isHidden()
                      else "Выберите " + ARCHIVE_NAME)
            self.info.setText(f"{name}. {exc} {action} или вернитесь кнопкой «Назад»." +
                              (" Предыдущая редакция остаётся открытой." if previous else ""))

    def confirm(self, source):
        QApplication.restoreOverrideCursor()
        try:
            return QMessageBox.question(
                self, "Приём архива ЮФУ",
                f"Сохранить {source.name} в рабочей базе?\n"
                "Вложения, отчёты и комментарии перейдут получателю при объединении баз.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes
        finally:
            QApplication.setOverrideCursor(Qt.WaitCursor)

    def load(self, source=None, ask=False):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            if source:
                confirm = (lambda: self.confirm(source)) if ask else None
                data = archive.receive(self.path, source, confirm)
                if data is None:
                    return
            else:
                data = archive.read(self.path, self.versions.currentData())
            self.data = data
            if self.versions.findData(data.digest) < 0:
                self.versions.insertItem(0, source.name + " · " + data.digest[:12], data.digest)
            self.versions.setCurrentIndex(self.versions.findData(data.digest))
            self.populate()
            if source:
                try:
                    files.archive_copy(self.path, data.digest)
                except (ValueError, OSError) as exc:
                    QMessageBox.warning(self, "Архив принят в базу", f"Отдельная копия не создана. {exc}")
            self.quick.setVisible(self.local.is_file() and
                                  self.versions.findText(ARCHIVE_NAME + " · ", Qt.MatchStartsWith) < 0)
        finally:
            QApplication.restoreOverrideCursor()

    def populate(self):
        self.example.setVisible(bool(self.data.micro))
        self.tabs.setEnabled(True)
        self.analysis.setEnabled(True)
        self.save_source.setEnabled(True)
        self.agree.setEnabled(True)
        self.tree.clear()
        self.npk.clear()
        self.nodes = {}
        self.groups = defaultdict(list)
        for sid, (name, _) in self.data.sources.items():
            self.nodes[sid,] = item(self.tree, [f"{sid} · {name}"], (sid,))
        self.labels = dict(self.data.samples)
        self.labels.update(self.data.updated)
        self.labels.update(self.data.zernograd)
        self.labels.update(self.data.field)
        for doc, chart, figure, year, variant, indicator, unit, word, excel, delta, sid, sheet, addr in self.data.npk:
            self.labels[sid, sheet, addr] = year, variant, f"{indicator}, {unit}"
            item(self.npk, [delta, word, excel, addr, year, variant, indicator, unit, figure, chart, sheet,
                            self.data.sources[sid][0], self.data.sources[doc][0]], (sid, sheet, addr))
        for key in self.data.cells:
            sid, sheet, addr = key
            sample = self.labels.get(key)
            branch = (sid, sheet, *sample[:-1]) if sample else (sid, sheet)
            for i in range(2, len(branch)+1):
                prefix = branch[:i]
                if prefix not in self.nodes:
                    self.nodes[prefix] = item(self.nodes[prefix[:-1]], [prefix[-1]], prefix)
                self.groups[prefix].append(key)
        errors = sum(r[9] != 0 for r in self.data.npk)
        self.info.setText(f"NPK · 40 диаграмм · {len(self.data.npk)} точек · расхождений {errors}   |   "
                          f"Модельных ячеек {len(self.data.samples)}, полевых {len(self.data.field)}. "
                          "Значения формул сохранены Excel.")
        self.tabs.setCurrentIndex(0)
        self.search.clear()
        self.refresh()
        self.tree.expandToDepth(0)
        if self.data.zernograd:
            status = ("18 делянок · 4 фазы · П1–П30 отдельно" if self.data.identities
                      else "делянки не подтверждены")
            self.info.setText(f"Зерноград 2026 · {len(self.data.zernograd)} значений · {status}")
        if self.data.updated:
            self.info.setText(f"ЮФУ 28.12 · {len(self.data.updated)} значений · одиночный n1 — среднее трёх · длины в см")
        self.tabs.setTabEnabled(self.tabs.indexOf(self.npk), bool(self.data.npk))
        self.tree.setCurrentItem(self.nodes[next(iter(self.labels))[:2]])

    def refresh(self):
        with closing(pair.connect(self.path, True)) as db:
            self.history = archive.history(db, self.data.digest)
            terms = list(db.execute("SELECT label_ru,unit,id,label_status FROM odses_ontology_term ORDER BY id"))
        self.terms.clear()
        glossary = json.loads(Path(__file__).with_name("sfedu-terms.json").read_text("utf8"))
        entries = [(topic, uid, text) for uid, topic, text in self.data.questions]
        entries += [(t, source, value) for t, value, source in glossary]
        entries += [(label, uid, f"ODSES · {status} · {unit or 'без единицы'}") for label, unit, uid, status in terms]
        for label, source, text in entries:
            subject = pair.dumps(["Термин", label, source, text])
            # Журнал согласования связан с исходной формулировкой. Уточняем только отображение.
            if label == "БД / СИД":
                text = ("Базальное дыхание (БД) определяют по скорости выделения CO₂ почвенными "
                        "микроорганизмами без добавления субстрата. Субстрат-индуцированное дыхание "
                        "(СИД) измеряют после внесения питательного субстрата.")
                source = ("«модельный_микробиология» B1, F1. Уточнить состав и дозу субстрата, "
                          "время инкубации, единицу измерения и основу пересчёта массы почвы.")
            elif [label, text, source] in glossary:
                text, source = (re.sub(r"\bединиц(?:у|ы|а$)\b(?! измерения)", r"\g<0> измерения", s)
                                for s in (text, source))
            elif text.endswith("без единицы"):
                text += " измерения"
            item(self.terms, [label, self.decision(subject), source, text], subject)
        groups = defaultdict(lambda: defaultdict(list))
        pending = defaultdict(list)
        conflicts = defaultdict(list)
        self.links = {}
        for sid, sheet, addr in self.data.cells:
            subject = pair.dumps([sid, sheet, addr])
            decision = self.decision(subject) if self.history.get(subject) else self.data.identities.get((sid, sheet, addr), "")
            if decision:
                self.links[sid, sheet, addr] = decision
            if decision == "Конфликт":
                conflicts[sid, sheet].append(addr)
            elif decision and decision != "Связь снята":
                groups[decision][sid, sheet].append(addr)
            else:
                pending[sid, sheet].append(addr)
        self.matrix.clear()
        self.sheets = list(dict.fromkeys(key[:2] for key in self.data.cells))
        self.matrix.setHeaderLabels(["Объект учёта"] + [f"{s} · {sid}" for sid, s in self.sheets])
        self.matrix.setColumnWidth(0, 270)
        for i, (sid, sheet) in enumerate(self.sheets, 1):
            self.matrix.headerItem().setToolTip(i, self.data.sources[sid][0] + " · " + sheet)
            self.matrix.setColumnWidth(i, 185)
        for title, index in (("Без связи (включая заголовки)", pending), ("Конфликт", conflicts)):
            if index:
                item(self.matrix, [title] + [len(index[k]) for k in self.sheets], title)
        self.indices = {"Без связи (включая заголовки)": pending, "Конфликт": conflicts, **groups}
        for decision, cells in sorted(groups.items()):
            item(self.matrix, [decision] + [", ".join(cells.get(k, [])) or "?" for k in self.sheets], decision)
        self.display()
        self.filter()

    def decision(self, subject):
        latest = archive.current(self.history.get(subject, []))
        if len(latest) > 1:
            return "Конфликт"
        return latest[0][4] if latest else ""

    def display(self):
        self.cells.clear()
        node = self.tree.currentItem()
        if not node:
            return
        self.search.clear()
        for key in self.groups[node.data(0, Qt.UserRole)]:
            value, formula = self.data.cells[key]
            sample = self.labels.get(key)
            item(self.cells, [key[2], value, sample[-1] if sample else "", self.links.get(key, ""), formula or ""], key)
        self.describe()

    def changed(self):
        self.agree.setVisible(self.tabs.currentWidget() == self.terms)
        self.save_source.setVisible(self.tabs.currentIndex() in (0, 1))
        self.search.clear()
        self.describe()

    def table(self):
        return self.cells if self.tabs.currentIndex() == 0 else self.tabs.currentWidget()

    def filter(self):
        table = self.table()
        query = self.search.text().casefold()
        for i in range(table.topLevelItemCount()):
            entry = table.topLevelItem(i)
            entry.setHidden(bool(query) and not any(query in entry.text(j).casefold() for j in range(entry.columnCount())))
        self.describe()

    def describe(self):
        table = self.table()
        entry = table.currentItem()
        if table == self.matrix:
            text = "Двойной щелчок по столбцу листа откроет ячейки. ? — связь не установлена."
        elif table == self.cells:
            text = "Выберите лист или ветвь. Указывайте общую пробу только по документам."
        else:
            text = "Выберите строку для просмотра."
        if entry and not entry.isHidden() and table != self.matrix:
            text = " · ".join(entry.text(i) for i in range(entry.columnCount()) if entry.text(i) not in ("", "?"))
            if table == self.cells:
                sid, sheet, addr = entry.data(0, Qt.UserRole)
                n = coordinate_from_string(addr)[1]
                fields = self.data.rows[sid, sheet, n]
                context = "  ".join(f"{c}={self.data.cells[sid, sheet, c][0]}" for c in fields[:9])
                unit = self.data.units.get((sid, sheet, addr))
                if unit:
                    text += f" · {unit}"
                    if self.data.updated or self.data.zernograd:
                        text += " · " + self.data.remarks.get((sid, sheet, addr), "")
                    else:
                        text += " (единица измерения по пояснительной записке)"
                text += f"\n{sheet} · строка {n} · {context}"
        self.details.setText(text[:650])

    def follow(self, entry, col):
        if col:
            sid, sheet = self.sheets[col - 1]
            addresses = self.indices[entry.data(0, Qt.UserRole)].get((sid, sheet))
            if addresses:
                self.open_cells(sid, sheet, addresses[0])

    def locate(self):
        sid, sheet, addr = selected(self.npk)
        self.open_cells(sid, sheet, addr)

    def open_cells(self, sid, sheet, addr):
        self.tabs.setCurrentIndex(0)
        self.tree.setCurrentItem(self.nodes[sid, sheet])
        self.search.clear()
        self.cells.setCurrentItem(self.cells.findItems(addr, Qt.MatchExactly)[0])
        self.cells.scrollToItem(self.cells.currentItem())

    def export(self):
        if not self.tabs.isEnabled():
            raise ValueError("Сначала откройте архив")
        sid = selected(self.npk)[0] if self.tabs.currentWidget() == self.npk else selected(self.tree)[0]
        name = self.data.sources[sid][0]
        folder = QFileDialog.getExistingDirectory(self, "Сохранить без замены · " + name, str(files.setup(self.path) / "SFEDU"))
        if folder:
            target = self.data.export(sid, Path(folder))
            QMessageBox.information(self, "Сохранено", str(target))

    def edit(self, link):
        table = self.cells if link else self.terms
        key = selected(table)
        subject = pair.dumps(key) if link else key
        records = self.history[subject]
        box = QDialog(self)
        box.setWindowTitle("Соответствие по журналу" if link else "Решение автора")
        form = QFormLayout(box)
        info = QLabel()
        info.setTextFormat(Qt.PlainText)
        info.setWordWrap(True)
        info.setText((self.data.sources[key[0]][0] + " · " + key[1] + "!" + key[2] + "\n" if link else "") +
                     self.details.text())
        form.addRow(info)
        if records:
            log = QPlainTextEdit()
            log.setReadOnly(True)
            log.setPlainText("\n".join(f"{r[2]} · {r[3]} · {r[4]} · {r[5]}" for r in records))
            form.addRow("История", log)
        decision, reason, author = QLineEdit(), QLineEdit(), QLineEdit()
        if link:
            scope = QComboBox()
            scope.addItems(["Проба", "Делянка", "Сосуд", "Вариант", "Снять связь"])
            form.addRow("Уровень", scope)
            decision.setPlaceholderText("Опыт / сезон / шифр из журнала")
        form.addRow("Общий шифр" if link else "Согласованное значение", decision)
        form.addRow("Основание и область действия", reason)
        form.addRow("Автор", author)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(box.accept)
        buttons.rejected.connect(box.reject)
        form.addRow(buttons)
        box.resize(620, box.sizeHint().height())
        if box.exec() != QDialog.Accepted:
            return
        value = decision.text().strip()
        if link:
            if scope.currentText() == "Снять связь":
                value = "Связь снята"
            elif value:
                value = scope.currentText() + " · " + value
        archive.review(self.path, self.data.digest, subject, records, author.text(), value, reason.text())
        index = table.indexOfTopLevelItem(table.currentItem())
        query = self.search.text()
        self.refresh()
        self.search.setText(query)
        table.setCurrentItem(table.topLevelItem(index))
