"""Просмотр публичных карточек без исполнения содержимого чужого CHM."""
from pathlib import Path
from uuid import uuid5, NAMESPACE_URL

from PySide6.QtCore import Qt, QSortFilterProxyModel, QStandardPaths
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QLabel, QLineEdit,
                               QComboBox, QFormLayout, QMessageBox,
                               QPlainTextEdit, QVBoxLayout, QPushButton)
from . import cooperation as catalog


SAMPLE_NAME = "Рассвет - учебная карточка.json"
BRANCH = "Испытательная лаборатория Ростовского филиала ФГБУ «РосАгрохимслужба»"
CONTACT = "rostov61@rosah.ru"


def f2_card(partner=False):
    return dict(uuid=str(uuid5(NAMESPACE_URL, "labnoc:training:f2:" + str(partner))),
                entity=BRANCH if partner else "Горчица сарептская · Пример Ф2",
                environment="Семена горчицы" if partner else "Микрополевой опыт, почва ризосферы",
                description=("Учебный запрос ЛабНОЦ. Можно ли определить ДДТ в семенах горчицы из опыта Ф2? "
                             "Уточнить метод, предел обнаружения, массу пробы и условия передачи. "
                             "Это не предложение филиала. Возможность такого анализа нужно подтвердить."
                             if partner else "Сопоставляем содержание ДДТ в почве, урожайность и дыхание почвы. "
                             "Ищем партнёра для независимого анализа семян."),
                basis=("Контакты филиала · 346735, Ростовская область, Аксайский район, "
                       "пос. Рассвет, ул. Институтская, д. 2 · +7 (86350) 37-1-29 · https://rosah.ru/contacts/"
                       if partner else "Совместное исследование почвы и растений"),
                hypothesis=None,
                parameters=["ДДТ в семенах"] if partner else ["ДДТ в ризосфере", "Урожайность", "Дыхание почвы"])


def training_catalog():
    from .desktop import app_folder
    from .sfedu_lessons import training_folder
    data = catalog.payload([f2_card(True)], CONTACT, "ЛабНОЦ · Учебный пример · пос. Рассвет")
    for folder in (app_folder() / "Обучение", training_folder() / "Карточки коллег"):
        path = folder / SAMPLE_NAME
        try:
            if path.exists():
                if path.stat().st_size == len(data) and path.read_bytes() == data:
                    return path
                continue
            folder.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
            return path
        except OSError:
            continue
    raise ValueError("Не удалось подготовить учебную карточку. Проверьте папку «Обучение».")


class CatalogFilter(QSortFilterProxyModel):
    def filterAcceptsRow(self, row, parent):
        model = self.sourceModel()
        return model.fileName(model.index(row, 0, parent)).casefold() != "workspace.json"


def choose_catalog(parent, initial):
    picker = QFileDialog(parent, "Каталог коллег")
    picker.setOption(QFileDialog.DontUseNativeDialog)
    picker.setFileMode(QFileDialog.ExistingFile)
    picker.setNameFilter("Научная реклама (*.chm *.json)")
    picker.setProxyModel(CatalogFilter(picker))
    picker.setDirectory(str(initial.parent if initial else
                            QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)))
    if initial:
        picker.selectFile(initial.name)
    if picker.exec() == QDialog.Accepted:
        return Path(picker.selectedFiles()[0])


def describe(rows):
    lines = []
    for row in rows:
        lines.extend([row["entity"] or "Без названия", "Среда · " + (row["environment"] or "Не указана"),
                      "Задача · " + (row["description"] or "Не указана"),
                      "Основание · " + (row["basis"] or "Не указано"),
                      "Гипотеза · " + (row["hypothesis"] or "Не указана"),
                      "Параметры · " + ", ".join(row["parameters"]), "UUID · " + str(row["uuid"]), ""])
    return "\n".join(lines)


def label(text):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    widget.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return widget


def publish(parent, records):
    if not records:
        raise ValueError("Нет подготовленных публичных карточек опытов.")
    name, selected = QFileDialog.getSaveFileName(parent, "Научная реклама для кооперации", "cooperation.chm",
                                                 "Справка Windows (*.chm);;Каталог JSON (*.json)")
    if not name:
        return
    path = Path(name)
    if "*.json" in selected and path.suffix.lower() == ".chm":
        path = path.with_suffix(".json")
    if path.suffix.lower() not in (".chm", ".json"):
        path = path.with_suffix(".json" if "*.json" in selected else ".chm")
    if path.exists():
        raise ValueError("Файл уже существует. Выберите новое имя.")
    dialog = QDialog(parent)
    dialog.setWindowTitle("Проверка научной рекламы перед выпуском")
    layout = QVBoxLayout(dialog)
    layout.addWidget(label(f"Издатель · {catalog.TITLE}\nПубличных карточек · {len(records)}. "
                           "Сверьте каждую формулировку. Не передавайте результаты, закрытые методы или личные данные. "
                           "Укажите разрешённый для публикации e-mail или HTTPS-страницу лаборатории."))
    contact = QLineEdit(catalog.DEFAULT_CONTACT)
    contact.setAccessibleName("Контакт для сотрудничества")
    layout.addWidget(contact)
    preview = QPlainTextEdit()
    preview.setReadOnly(True)
    preview.setPlainText(describe(records))
    layout.addWidget(preview)
    warning = label("")
    layout.addWidget(warning)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText("Подтвердить и выпустить " + path.suffix[1:].upper())
    buttons.button(QDialogButtonBox.Cancel).setText("Отмена")

    def confirm():
        try:
            catalog.checked_contact(contact.text())
        except ValueError as exc:
            warning.setText(str(exc))
            contact.setFocus()
            return
        dialog.accept()

    buttons.accepted.connect(confirm)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.resize(780, 530)
    if dialog.exec() == QDialog.Accepted:
        catalog.export(None, path, records=records, contact=contact.text())
        return path


def receive(parent, training=False):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Научная реклама коллег · Оценка запроса")
    layout = QVBoxLayout(dialog)
    layout.addWidget(label("Сверьте компетенции и контакт с отправителем. Читаем только описание из catalog.json. "
                           "Страницы CHM не запускаются. Измерения в базу не добавляются."))
    load = QPushButton("Выбрать файл коллег…")
    layout.addWidget(load)
    initial = None
    status = label("Выберите каталог научной рекламы CHM или JSON.")
    if training:
        try:
            initial = training_catalog()
            status.setText(f"Шаг 14 · Выберите «{initial.name}». Контакт филиала настоящий, запрос учебный.")
        except ValueError as exc:
            status.setText(str(exc))
    preview = QPlainTextEdit()
    preview.setReadOnly(True)
    done = QPushButton("Завершить просмотр")
    done.setEnabled(False)

    document = {}
    issued = None
    selected = QComboBox()
    selected.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    indicator = QComboBox()
    indicator.setEditable(not training)
    executor = QLineEdit("ЮФУ · учебная лаборатория" if training else "")
    executor.setReadOnly(training)
    executor.setPlaceholderText("Укажите лабораторию и ответственного исполнителя")
    take = QPushButton("Взять в работу…")
    take.setObjectName("primary")
    take.setEnabled(False)
    help_text = label("Выберите карточку и показатель, который ваша лаборатория готова исследовать.")

    def select_card(index):
        indicator.clear()
        if index < 0:
            take.setEnabled(False)
            return
        card = selected.currentData()
        indicator.addItems(card["parameters"])
        preview.setPlainText(describe([card]))
        example = card == f2_card(True)
        take.setEnabled(example if training else not example)
        if training:
            help_text.setText("Рассвет → ЮФУ · Учебный запрос на ДДТ в семенах. Сверьте контакт, затем нажмите «Взять в работу…». "
                              "Данные сохранятся только в учебной базе." if example else
                              "Для этого упражнения откройте «Учебный пример коллег · Рассвет». Реальные заявки принимайте через меню «Обмен».")
        elif example:
            help_text.setText("Образец не записывается в рабочую базу. Для упражнения откройте «Золотой путь» → «14 · Карточка коллег».")
        else:
            help_text.setText("Сначала согласуйте задание с отправителем. Карточка сама по себе не является заказом.")

    def take_request():
        from . import incoming_request, odses_dialog, workspace_pair as pair
        from .sfedu_lessons import training_folder
        from contextlib import closing
        nonlocal issued
        card = selected.currentData()
        metric = indicator.currentText().strip()
        if not metric or not executor.text().strip() or not document.get("contact"):
            help_text.setText("Нужны показатель, исполнитель и контакт. Если адрес отсутствует, запросите уточнённую карточку.")
            return
        if not training:
            parent.require_db()
        box = QMessageBox(dialog)
        box.setWindowTitle("Входящий запрос · ЮФУ")
        box.setTextFormat(Qt.PlainText)
        box.setText(f"{card['entity']}\n{document['contact']}\n{metric} · {executor.text().strip()}")
        box.setInformativeText(
            "Учебная база. Предположим, что ЮФУ подтвердил возможность анализа. "
            "Проверьте четыре страницы мастера. Нажмите «Далее →» три раза, оставьте три делянки и одну параллель. "
            "Нажмите «Выпустить XLSX» и выберите папку. Матрицу не включайте."
            if training else
            "Подтвердите, что запрос согласован, а лаборатория может выполнить работу. "
            "В рабочей базе сохранится черновик с контактом и номером карточки. "
            "Проверьте методику, полномочия, сроки и условия передачи результатов. Для выдачи потребуется отдельное действие.")
        confirm = box.addButton("Создать черновик", QMessageBox.AcceptRole)
        box.setDefaultButton(box.addButton("Вернуться", QMessageBox.RejectRole))
        box.exec()
        if box.clickedButton() is not confirm:
            return
        if training:
            dialog.path = pair.discover(training_folder() / "incoming")
        host = dialog if training else parent
        search = incoming_request.register(host.path, document, card, metric, executor.text(), training=training)
        with closing(pair.connect(host.path, True)) as db:
            prior = db.execute("SELECT id FROM odses_order WHERE search_id=? ORDER BY issued LIMIT 1", (search,)).fetchone()
        if prior:
            if training:
                issued = prior[0]
                dialog.accept()
            else:
                from .odses_exchange import ORDERS
                parent.browse(ORDERS)
                parent.query.setText(prior[0])
                parent.status.setText("Этот запрос уже принят. Открыто задание · " + prior[0])
                dialog.accept()
            return
        if not training:
            parent.show_search(search, [])
            parent.status.setText("Входящий запрос сохранён · " + search)
            parent.next_step.setText("Выберите входящий запрос и нажмите «Задание по выбранной строке…».")
            dialog.accept()
        else:
            help_text.setText("Черновик сохранён. Чтобы продолжить, нажмите «Взять в работу…».")
        path = odses_dialog.issue_request(host, search, initial=incoming_request.load(host.path, search), training=training)
        if training and path:
            issued = path.stem
            dialog.accept()

    def display(doc):
        nonlocal document
        document = doc
        selected.clear()
        for i, card in enumerate(doc["experiments"], 1):
            selected.addItem(f"{i} · {card['entity']}", card)
        status.setText("Издатель · " + doc["publisher"] + "\nДля связи · " +
                       doc.get("contact", "Контакт не указан. Запросите у отправителя.") +
                       "\nКарточек · " + str(len(doc["experiments"])))
        done.setEnabled(True)

    def open_file(path):
        if not path:
            return
        try:
            display(catalog.read_catalog(path))
        except (ValueError, OSError) as exc:
            done.setEnabled(False)
            selected.clear()
            status.setText(str(exc))
            preview.clear()

    load.clicked.connect(lambda: open_file(choose_catalog(dialog, initial)))
    if training:
        sample = QPushButton("Учебный пример коллег · Рассвет")
        sample.clicked.connect(lambda: open_file(initial) if initial else display(dict(
            publisher="ЛабНОЦ · Учебный пример · пос. Рассвет", contact=CONTACT, experiments=[f2_card(True)])))
        layout.addWidget(sample)
    layout.addWidget(status)
    form = QFormLayout()
    form.addRow("Карточка", selected)
    form.addRow("Показатель", indicator)
    form.addRow("Исполнитель", executor)
    layout.addLayout(form)
    layout.addWidget(preview)
    layout.addWidget(help_text)
    layout.addWidget(take)
    selected.currentIndexChanged.connect(select_card)
    def submit():
        try:
            take_request()
        except (ValueError, OSError, RuntimeError) as exc:
            help_text.setText(str(exc))
    take.clicked.connect(submit)
    layout.addWidget(done)
    done.clicked.connect(dialog.accept)
    back = QPushButton("Назад")
    back.clicked.connect(dialog.reject)
    layout.addWidget(back)
    dialog.resize(820, 670)
    if dialog.exec() == QDialog.Accepted:
        return issued or True
    return False
