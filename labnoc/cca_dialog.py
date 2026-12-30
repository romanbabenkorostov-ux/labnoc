"""Ведомости CCA в меню «Обмен»."""
from pathlib import Path

from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from . import cca_exchange as exchange


class CcaDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.database = parent.path
        self.setWindowTitle("Ведомости CCA")
        self.resize(990, 550)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Выберите исходное задание координатора и заполненную копию. "
                                "Окончательная проверка редакции и экспертиза проходят в CCA.", wordWrap=True))
        self.receive = QPushButton("Сверить и принять XLSX…")
        self.receive.clicked.connect(lambda: parent.guard(self.import_pair))
        layout.addWidget(self.receive)
        compare = QPushButton("Сверить выборку с JSONL кейса…")
        compare.setToolTip("Выберите XLSX анализа ЛабНОЦ и JSONL из раздела «Почва и растения по фазам» CCA.")
        compare.clicked.connect(lambda: parent.guard(self.compare_field))
        layout.addWidget(compare)
        self.tickets = QComboBox()
        layout.addWidget(self.tickets)
        self.summary = QLabel(wordWrap=True)
        layout.addWidget(self.summary)
        self.table = QTableWidget()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.columns = {"sheet":"Лист","cell":"Ячейка","variant":"Вариант","plot":"Делянка",
                        "sample":"Проба","property_name":"Показатель","value":"Значение","unit":"Ед.",
                        "data_origin":"Происхождение","source_ref":"Источник","method":"Метод",
                        "time":"Дата","layer":"Слой","instrument_repeat":"Повтор прибора","n":"Число проб",
                        "sd":"SD","se":"SE","basis_mean":"Среднее","signed_deviation":"Отклонение",
                        "calculation":"Расчёт","operation":"Операция","machine":"Машина","material":"Материал",
                        "assigned":"Назначен UUID","performer":"Выполнил UUID","file_sha256":"SHA-256"}
        self.table.setColumnCount(len(self.columns))
        self.table.setHorizontalHeaderLabels(list(self.columns.values()))
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.answer = QPushButton("Вернуть в CCA · XLSX…")
        self.trace = QPushButton("Происхождение · JSONL…")
        for button, trace in ((self.answer,False),(self.trace,True)):
            buttons.addWidget(button)
            button.clicked.connect(lambda _, t=trace: parent.guard(lambda: self.save(t)))
        self.message = QLabel(wordWrap=True)
        layout.addWidget(self.message)
        self.tickets.currentIndexChanged.connect(lambda: parent.guard(self.display))
        self.refresh()

    def compare_field(self):
        from .cca_selection import compare_files
        book, _ = QFileDialog.getOpenFileName(self, "Выборка ЛабНОЦ", "", "Excel (*.xlsx)")
        if not book:
            return
        claims, _ = QFileDialog.getOpenFileName(self, "Измерения CCA", "", "JSONL (*.jsonl)")
        if claims:
            n, plots, pairs = compare_files(book, claims)
            QMessageBox.information(self, "Сверка с CCA",
                f"Совпало измерений {n}, делянок {plots}, пар почвы и растений по фазам {pairs}. База не изменена.")

    def refresh(self, selected=None):
        self.tickets.blockSignals(True)
        try:
            self.tickets.clear()
            for ticket, code, count, date in exchange.entries(self.database):
                self.tickets.addItem(f"{code} · {date} UTC · строк {count} · {ticket}", ticket)
            if selected:
                self.tickets.setCurrentIndex(self.tickets.findData(selected))
        finally:
            self.tickets.blockSignals(False)
        self.display()

    def display(self):
        ticket = self.tickets.currentData()
        self.answer.setEnabled(False)
        self.trace.setEnabled(False)
        self.table.setRowCount(0)
        self.message.clear()
        self.summary.setText("Нет принятых ведомостей")
        if not ticket:
            return
        _, rows = exchange.read(self.database, ticket)
        first = rows[0]
        self.summary.setText(f"Редакция {first['protocol_revision']} · {first['protocol_status']} · "
                             f"показателей и расходов {len(rows)} · требуется экспертиза CCA")
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, key in enumerate(self.columns):
                value = row.get(key) if key != "property_name" else row.get(key, row["predicate"])
                if key == "property_name" and row["sheet"] == "Ресурсы":
                    value = {"machine_hours":"Машино-часы","fuel":"Топливо","material":"Материал"}[value]
                if key == "data_origin":
                    value = {"transcribed":"Из ведомости","calculated":"Расчёт"}[value]
                self.table.setItem(i,j,QTableWidgetItem("" if value is None else str(value)))
        self.table.resizeColumnsToContents()
        self.answer.setEnabled(True)
        self.trace.setEnabled(True)

    def import_pair(self):
        paths = []
        for title in ("Исходное задание CCA от координатора", "Заполненная ведомость CCA"):
            path, _ = QFileDialog.getOpenFileName(self,title,"","Excel (*.xlsx)")
            if not path:
                return
            paths.append(exchange._blob(path))
        ticket, project, _, claims, count = exchange.prepare(*paths)
        if QMessageBox.question(self,"Проверка задания",
                f"{project} · {ticket}\n{claims[0]['protocol_status']}\nСтрок {count}. "
                "Сохранить обе книги с данными исполнителей в текущей базе?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        ticket, created = exchange.receive(self.database,*paths)
        self.refresh(ticket)
        self.message.setText("Ведомость принята" if created else "Уже принято, новых строк нет")

    def save(self, trace):
        ticket = self.tickets.currentData()
        ext = ".jsonl" if trace else ".xlsx"
        name, _ = QFileDialog.getSaveFileName(self,"Сохранить в новый файл",ticket+ext,f"CCA (*{ext})")
        if name:
            path = Path(name if name.lower().endswith(ext) else name+ext)
            exchange.export(self.database,ticket,path,trace=trace)
            self.message.setText(str(path))
