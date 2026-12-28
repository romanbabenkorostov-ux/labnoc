"""Ввод методики и проверка карточек перед сохранением."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QVBoxLayout, QWizard, QWizardPage)

from . import method_drafts as drafts


def edit(window, initial):
    wizard = QWizard(window)
    wizard.setWindowTitle("Описать методику")
    wizard.setWizardStyle(QWizard.WizardStyle.ClassicStyle)
    wizard.resize(800, 530)
    wizard.setOption(QWizard.WizardOption.NoBackButtonOnStartPage)
    for role, name in ((QWizard.NextButton, "Далее →"), (QWizard.BackButton, "← Назад"),
                       (QWizard.CancelButton, "Отмена"), (QWizard.FinishButton, "Проверить карточку")):
        wizard.setButtonText(role, name)
        if role in (QWizard.NextButton, QWizard.FinishButton):
            wizard.button(role).setStyleSheet("QPushButton:enabled {background:#105848;color:white}")
    fields = []

    class Start(QWizardPage):
        def isComplete(self):
            return all(widget.text().strip() for widget in fields[:3])

    steps = [
        ("Что определяете?", "Укажите название методики, показатель и единицу измерения отдельно. Все три поля обязательны.", range(3)),
        ("На что ссылаетесь?", "Укажите документ, редакцию и пункт. Без документа появится вопрос автору. Ключ и редакцию пакета можно оставить пустыми.", range(3, 8)),
        ("Как проводили опыт?", "Запишите объект, этап и условия. Отделите план от факта. Если источники расходятся, укажите оба и задайте вопрос.", range(8, 10))]
    for n, (title, hint, indices) in enumerate(steps, 1):
        page = Start() if n == 1 else QWizardPage()
        page.setTitle(f'<span style="font-size:15pt;color:#145545">{n} из 3　{title}</span>')
        page.setSubTitle(hint)
        layout = QFormLayout(page)
        layout.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        layout.setVerticalSpacing(12)
        for i in indices:
            label = drafts.FIELDS[i]
            if i in (4, 8, 9):
                field = QPlainTextEdit(initial[i])
                field.setFixedHeight(170 if i == 8 else 80)
                field.setTabChangesFocus(True)
            else:
                field = QLineEdit()
            if i < 3:
                field.textChanged.connect(page.completeChanged)
                field.setPlaceholderText(("Полное название", "Например, нитратный азот", "Например, мг/кг")[i])
            if isinstance(field, QLineEdit):
                field.setText(initial[i])
            field.setAccessibleName(label)
            layout.addRow(label, field)
            fields.append(field)
        wizard.addPage(page)
    if wizard.exec() != QDialog.Accepted:
        return None
    return [(f.toPlainText() if isinstance(f, QPlainTextEdit) else f.text()).strip() for f in fields]


def collect(window, from_book=False):
    window.require_db()
    source = None
    digest = ""
    if from_book:
        name, _ = QFileDialog.getOpenFileName(window, "Заполненный справочник методик", "", "Excel (*.xlsx)")
        if not name:
            return
        source = Path(name)
        digest, cards = drafts.read_book(source)
    else:
        cards = [("Карточка", [""] * len(drafts.FIELDS))]
    manual = not source or cards[0][0] == "Бланк!D4"
    if manual:
        address, initial = cards[0]
        values = edit(window, initial)
        if values is None:
            return
        cards = [(address, values)]
    lines = []
    for address, values in cards:
        drafts.validate(values, address)
        lines.append(address)
        lines.extend(f"{label} — {v}" for label, v in zip(drafts.FIELDS, values) if v)
        if not values[3]:
            lines.append("Документ не указан. Будет создан вопрос автору.")
        lines.append("")
    dialog = QDialog(window)
    dialog.setWindowTitle("Проверка методик")
    dialog.resize(780, 510)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(f"Карточек — {len(cards)}. Сохранить как черновики? Исходный пакет ODSES останется без изменений."))
    preview = QPlainTextEdit("\n".join(lines))
    preview.setReadOnly(True)
    preview.setAccessibleName("Карточки перед сохранением")
    layout.addWidget(preview)
    buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Save).setText("Сохранить черновики")
    buttons.button(QDialogButtonBox.Cancel).setText("Отмена")
    buttons.rejected.connect(dialog.reject)
    buttons.accepted.connect(dialog.accept)
    layout.addWidget(buttons)
    if dialog.exec() == QDialog.Accepted:
        added = drafts.save(window.path, cards, source, digest)
        window.browse(drafts.SECTION)
        window.refresh()
        window.status.setText(f"Новых карточек — {added}. Повторов — {len(cards) - added}. Вопросы доступны в «ODSES · Вопросы авторам».")
