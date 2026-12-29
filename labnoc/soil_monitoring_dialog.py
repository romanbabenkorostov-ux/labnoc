"""Журнал обработки и контроль по связанным повторным пробам."""
from contextlib import closing
from sqlite3 import Error

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QTextBrowser, QVBoxLayout)

from . import soil_monitoring as model
from .sfedu_dialog import grid, item
from .soil_forecast_dialog import calendar
from .workspace_pair import connect


class Monitoring(QDialog):
    def __init__(self, parent, site):
        super().__init__(parent)
        self.path = parent.path
        self.site = site
        self.setWindowTitle("Контроль обработки участка")
        self.resize(1100, 680)
        layout = QVBoxLayout(self)
        self.scenario = QComboBox()
        self.scenario.setAccessibleName("Сохранённый сценарий участка")
        for uid, title, recorded, sample in model.scenarios(self.path, site):
            self.scenario.addItem(f"{title} · {recorded[:16]} UTC · {uid[-8:]}", uid)
        if not self.scenario.count():
            raise ValueError("Сохраните новый сценарий через «Подбор технологии по измерению». "
                             "У прежних расчётов нет идентификатора исходной пробы.")
        layout.addWidget(self.scenario)
        form = QFormLayout()
        layout.addLayout(form)
        self.variant, self.reference = QComboBox(), QComboBox()
        self.applied = calendar(QDate.currentDate())
        self.applied.setMaximumDate(QDate.currentDate())
        self.target = calendar(QDate.currentDate().addDays(1))
        self.dose, self.technique, self.operator = QLineEdit(), QLineEdit(), QLineEdit()
        self.fields = (self.variant, self.reference, self.applied, self.target,
                       self.dose, self.technique, self.operator)
        for label, field in zip(("Вариант", "Исходная проба без обработки", "Дата обработки", "Срок контроля",
                                "Фактическая доза с единицей", "Способ внесения", "Исполнитель"), self.fields):
            form.addRow(label, field)
        self.confirm = QCheckBox("Контрольная точка оставлена без обработки. Условия сопоставимы.")
        layout.addWidget(self.confirm)
        self.save = QPushButton("Зарегистрировать обработку")
        layout.addWidget(self.save)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.table = grid("Контроль обработки", model.HEADERS)
        layout.addWidget(self.table)
        conclusion = QPushButton("Заключение по участку…")
        conclusion.clicked.connect(self.conclusion)
        layout.addWidget(conclusion)
        self.scenario.currentIndexChanged.connect(self.load)
        self.save.clicked.connect(self.register)
        self.load()

    def conclusion(self):
        from .soil_conclusion import render
        uid = self.scenario.currentData()
        try:
            html = render(self.path, uid)
        except (ValueError, Error) as exc:
            QMessageBox.warning(self, "Заключение", str(exc))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Заключение по участку")
        dialog.resize(1080, 710)
        layout = QVBoxLayout(dialog)
        view = QTextBrowser()
        view.setHtml(html)
        layout.addWidget(view)
        save = QPushButton("Сохранить HTML…")
        layout.addWidget(save)

        def export():
            from . import project_files as files
            try:
                folder = files.project(self.path, "Участок_" + self.site) / files.STEPS[8]
            except (OSError, ValueError) as exc:
                QMessageBox.warning(dialog, "Заключение", str(exc))
                return
            path, _ = QFileDialog.getSaveFileName(dialog, "Заключение по участку",
                                                  str(files.version(folder / f"Заключение-{uid[-8:]}.html")), "HTML (*.html)")
            if not path:
                return
            try:
                with open(path, "x", encoding="utf-8") as stream:
                    stream.write(html)
            except FileExistsError:
                QMessageBox.warning(dialog, "Заключение", "Выберите новое имя для сохранения этой редакции.")
            except OSError as exc:
                QMessageBox.warning(dialog, "Заключение", str(exc))
            else:
                dialog.accept()

        save.clicked.connect(export)
        dialog.exec()

    def load(self):
        uid = self.scenario.currentData()
        self.table.clear()
        self.variant.clear()
        self.reference.clear()
        self.confirm.setChecked(False)
        self.save.setEnabled(False)
        try:
            with closing(connect(self.path, True)) as db:
                _, sample, _, _, candidates, refs = model.context(db, uid)
                saved = db.execute("""SELECT variant,reference,applied,target,dose,technique,operator
                                      FROM soil_treatment WHERE analysis=?""", (uid,)).fetchone()
            for code, label in candidates.items():
                self.variant.addItem(f"{code} · {label}", code)
            for code, point in refs.items():
                self.reference.addItem(f"{point} · {code}", code)
            for field in (*self.fields, self.confirm):
                field.setEnabled(not saved)
            self.save.setEnabled(bool(not saved and candidates and refs))
            if not saved:
                for field in self.fields[4:]:
                    field.clear()
                self.applied.setDate(QDate.currentDate())
                self.target.setDate(QDate.currentDate().addDays(1))
                self.status.setText("Нет кандидатов для проверки." if not candidates else
                    f"Для пробы {sample} нужна другая точка с той же датой, слоем и методикой." if not refs else
                    "Для сравнения зарегистрируйте повторные пробы обеих точек на дату контроля.")
                return
            self.confirm.setChecked(True)
            for combo, code in zip(self.fields[:2], saved[:2]):
                combo.setCurrentIndex(combo.findData(code))
            for field, day in zip(self.fields[2:4], saved[2:4]):
                field.setDate(QDate.fromString(day, "yyyy-MM-dd"))
            for field, value in zip(self.fields[4:], saved[4:]):
                field.setText(value)
            codes, rows = model.check(self.path, uid)
            self.status.setText("Обработка и контроль до, затем после — " + " / ".join(codes) +
                                ". Факт для сравнения с прогнозом — разность после обработки.")
            for row in rows:
                item(self.table, [f"{v:.8g}" if isinstance(v, (float, model.Decimal)) else v for v in row])
            if not rows:
                self.status.setText("Для связанных проб пока нет измерений.")
            for i in range(len(model.HEADERS)):
                self.table.resizeColumnToContents(i)
        except (ValueError, Error) as exc:
            self.status.setText(str(exc))

    def register(self):
        if not self.confirm.isChecked():
            QMessageBox.warning(self, "Контроль", "Подтвердите условия контрольной точки.")
            return
        if QMessageBox.question(self, "Регистрация", "Записать обработку? Для сценария доступна одна запись.",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            model.register(self.path, self.scenario.currentData(), self.variant.currentData(),
                           self.reference.currentData(), self.applied.date().toPython(), self.target.date().toPython(),
                           self.dose.text(), self.technique.text(), self.operator.text())
            self.load()
        except (ValueError, Error) as exc:
            QMessageBox.warning(self, "Контроль обработки", str(exc))
