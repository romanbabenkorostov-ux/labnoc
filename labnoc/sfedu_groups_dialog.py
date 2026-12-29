"""Просмотр, фиксация и экспорт результатов группового анализа."""
from pathlib import Path

from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout,
                               QHBoxLayout, QLineEdit, QProgressBar, QVBoxLayout, QWidget)

from . import sfedu_analysis as model, sfedu_groups as groups, workspace_pair as pair
from .sfedu_analysis_dialog import accept, label
from .sfedu_dialog import navigation, grid, item


class GroupsDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.source = parent
        self.setWindowTitle("Групповой анализ ЮФУ")
        self.resize(1160, 720)
        self.records = parent.visible
        uid = parent.saved.currentData()
        self.node = parent.nodes[uid] if uid else model.Node(
            "", "Групповой анализ", "", "", parent.criteria, pair.dumps(list(self.records.items())))
        saved = model.group_report(parent.path, uid) if uid else None
        self.pages = saved[1] if saved else groups.calculate(self.records)
        layout = QVBoxLayout(self)
        navigation(self, layout, "Групповой анализ")
        self.status = label(("Сохранённый расчёт · " + saved[0] if saved else "Расчёт · " + groups.VERSION)
                            + " · " + self.node.title)
        layout.addWidget(self.status)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.page = QComboBox()
        self.page.setAccessibleName("Раздел группового анализа")
        for name, headers, rows in self.pages:
            self.page.addItem(f"{name} · {len(rows)}")
        bar.addWidget(self.page)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по строкам раздела")
        self.search.setAccessibleName("Фильтр строк на экране")
        bar.addWidget(self.search, 1)
        button = parent.archive.button
        self.save_button = button(bar, "Зафиксировать расчёт…", self.save)
        self.save_button.setEnabled(not saved)
        button(bar, "Экспорт всех разделов XLSX…", self.export)
        button(bar, "HTML…", lambda: self.export(html=True))
        if saved:
            from .sfedu_scenarios import VERSION
            if saved[0] == VERSION:
                button(bar, "Раздел 3.4 и PPTX…", lambda: parent.publish(uid))
        self.table = grid("Результаты", ())
        layout.addWidget(self.table, 1)
        self.chart = QWidget()
        bars = QHBoxLayout(self.chart)
        self.bars = []
        for name in groups.VARIANTS:
            progress = QProgressBar()
            progress.setRange(0, 1000)
            progress.setAccessibleName(name)
            bars.addWidget(progress)
            self.bars.append(progress)
        layout.addWidget(self.chart)
        layout.addWidget(label("Полосы показывают средние относительно максимума в выбранной строке. "
                               "Пустое поле означает отсутствие оценки. Двойной щелчок в «Группах» открывает исходную ячейку. "
                               "Сравнения описательные, независимость повторностей требует проверки."))
        self.page.currentIndexChanged.connect(self.render)
        self.search.textChanged.connect(self.filter_rows)
        self.table.currentItemChanged.connect(self.plot)
        self.table.itemDoubleClicked.connect(self.locate)
        self.render()

    def render(self):
        title, headers, rows = self.pages[self.page.currentIndex()]
        self.table.clear()
        self.table.setColumnCount(len(headers))
        self.table.setHeaderLabels(headers)
        for i, header in enumerate(headers):
            width = 300 if header in ("Показатель", "Статус", "Лист", "Причина") else 132
            self.table.setColumnWidth(i, 760 if len(headers) == 2 and i else width)
        for i, row in enumerate(rows):
            item(self.table, [f"{v:.6g}" if isinstance(v, float) else v for v in row], i)
        self.search.clear()
        self.filter_rows()

    def filter_rows(self):
        text = self.search.text().casefold().strip()
        first = None
        for i in range(self.table.topLevelItemCount()):
            entry = self.table.topLevelItem(i)
            visible = not text or any(text in entry.text(j).casefold() for j in range(self.table.columnCount()))
            entry.setHidden(not visible)
            if visible and first is None:
                first = entry
        self.table.setCurrentItem(first)
        self.plot(first)

    def plot(self, entry):
        _, headers, rows = self.pages[self.page.currentIndex()]
        self.chart.hide()
        if entry is None or tuple(headers[5:11]) != groups.VARIANTS:
            return
        values = rows[self.table.indexOfTopLevelItem(entry)][5:11]
        numbers = [x for x in values if x is not None]
        if not numbers or min(numbers) < 0 or max(numbers) == 0:
            return
        for bar, name, value in zip(self.bars, groups.VARIANTS, values):
            bar.setFormat(f"{name} {value:.5g}" if value is not None else f"{name} · нет")
            bar.setValue(round(1000 * (value or 0) / max(numbers)))
        self.chart.show()

    def locate(self, entry):
        title, _, rows = self.pages[self.page.currentIndex()]
        if title == "Группы":
            row = rows[self.table.indexOfTopLevelItem(entry)]
            self.source.archive.open_cells(9, row[-1], row[-2].split(",")[0])
            self.accept()
            self.source.accept()

    def save(self):
        box = QDialog(self)
        box.setWindowTitle("Сохранить результаты и состав выборки")
        form = QFormLayout(box)
        title, author = QLineEdit(self.node.title), QLineEdit(self.node.author)
        form.addRow("Название", title)
        form.addRow("Автор", author)
        if not accept(box, form):
            return
        parent = self.source
        uid = model.save(parent.path, parent.data, title.text(), author.text(),
                         self.node.criteria, self.records, grouped=True)
        parent.reload(uid)
        self.node = parent.nodes[uid]
        self.status.setText("Сохранено · " + self.node.title + " · " + groups.VERSION)
        self.save_button.setEnabled(False)

    def export(self, *, html=False):
        suffix = ".html" if html else ".xlsx"
        from .project_files import version
        name, _ = QFileDialog.getSaveFileName(self, "Групповой анализ с результатами", str(version(self.source.folder(6) / ("Группы" + suffix))),
                                              "HTML (*.html)" if html else "Excel (*.xlsx)")
        if name:
            path = Path(name if name.lower().endswith(suffix) else name + suffix)
            model.export(path, self.source.data.digest, self.node, self.pages)
            self.status.setText(f"Сохранено · {path}")
