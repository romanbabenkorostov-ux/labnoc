"""Просмотр публичных карточек без исполнения содержимого чужого CHM."""
import os
from pathlib import Path
from uuid import uuid5, NAMESPACE_URL

from PySide6.QtCore import Qt, QProcess, QSortFilterProxyModel, QStandardPaths, QUrl
from PySide6.QtGui import QDesktopServices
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
                             if partner else "Сопоставляем содержание ДДТ в почве, урожайность и субстрат-индуцированное дыхание почвенных микроорганизмов. "
                             "Ищем партнёра для независимого анализа семян."),
                basis=("Контакты филиала · 346735, Ростовская область, Аксайский район, "
                       "пос. Рассвет, ул. Институтская, д. 2 · +7 (86350) 37-1-29 · https://rosah.ru/contacts/"
                       if partner else "Совместное исследование почвы и растений"),
                hypothesis=None,
                parameters=["ДДТ в семенах"] if partner else ["ДДТ в ризосфере", "Урожайность", "Субстрат-индуцированное дыхание (СИД)"])


def training_catalog(directory=None):
    from .desktop import app_folder
    from .sfedu_lessons import training_folder
    data = catalog.payload([f2_card(True)], CONTACT, "ЛабНОЦ · Учебный пример · пос. Рассвет")
    if directory is not None:
        from .education import target
        return target(directory, "Рассвет", ".json", content=data)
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


def offer_folder(parent, path):
    path = path.resolve()
    box = QMessageBox(parent)
    box.setWindowTitle("Научная реклама сохранена")
    box.setTextFormat(Qt.PlainText)
    box.setText(f"Открыть папку в Проводнике?\n{path.parent}")
    box.setInformativeText(f"Выделим {path.name}. Рядом находятся каталог {path.with_suffix('.json').name} "
                           f"и файл для ИИ {path.with_suffix('.ai.md').name}.")
    box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    box.button(QMessageBox.Yes).setText("Открыть папку")
    box.button(QMessageBox.No).setText("Не сейчас")
    box.setDefaultButton(QMessageBox.Yes)
    if box.exec() != QMessageBox.Yes:
        return
    reveal(parent, path)


def reveal(parent, path):
    path = path.resolve()
    if path.is_dir():
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.warning(parent, "Папка занятия", str(path))
        return
    explorer = Path(os.environ.get("SystemRoot", "C:/Windows")) / "explorer.exe"
    started, _ = QProcess.startDetached(str(explorer), ["/select,", str(path)])
    if not started and not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent))):
        QMessageBox.warning(parent, "Файлы сохранены", f"Откройте папку вручную.\n{path.parent}")


def publish(parent, records):
    from contextlib import closing
    from . import workspace_pair as pair, cooperation_ai as ai
    from PySide6.QtWidgets import QCheckBox, QTabWidget, QWidget, QListWidget, QListWidgetItem

    course = getattr(parent, "course", None)
    from . import education
    default = "cooperation.json" if course else "cooperation.chm"
    if not getattr(parent, "work", True):
        default = str(education.target(education.folder(parent, "ad"), "cooperation", Path(default).suffix))
    name, selected = QFileDialog.getSaveFileName(
        parent, "Научная реклама для кооперации", default,
        "Каталог JSON (*.json)" if course else "Справка Windows (*.chm);;Каталог JSON (*.json)")
    if not name:
        return
    path = Path(name)
    if "*.json" in selected or path.suffix.lower() not in (".chm", ".json"):
        path = path.with_suffix(".json" if "*.json" in selected else ".chm")
    for target in (path, path.with_suffix(".json"), path.with_suffix(".ai.md")):
        if target.exists():
            raise ValueError(f"Файл {target.name} уже существует. Выберите новое имя.")
    dialog = QDialog(parent)
    dialog.setWindowTitle("Проверка научной рекламы перед выпуском")
    layout = QVBoxLayout(dialog)
    layout.addWidget(label("Публикуйте только открытые сведения. Проверьте текст, названия приборов и контакт. "
                           "Рядом сохранятся каталог JSON и задание для ИИ .ai.md без отдельного поля контакта."))
    form = QFormLayout()
    publisher = QLineEdit(catalog.TITLE)
    contact = QLineEdit(catalog.DEFAULT_CONTACT)
    contact.setAccessibleName("Контакт для сотрудничества")
    form.addRow("Издатель", publisher)
    form.addRow("Публичный контакт", contact)
    layout.addLayout(form)
    include = QCheckBox("Включить список оборудования? Да, только отмеченные названия")
    include.setObjectName("publish_equipment")
    layout.addWidget(include)
    tabs = QTabWidget()
    layout.addWidget(tabs)
    profile = QWidget()
    fields = QFormLayout(profile)
    controls = {}
    manual = not records
    if manual:
        title = QLineEdit()
        title.setPlaceholderText("Например, лаборатория агрохимии")
        fields.addRow("Новая карточка", title)
    for key, text in ai.LABELS.items():
        if key != "equipment":
            controls[key] = QLineEdit()
            controls[key].setObjectName(key)
            fields.addRow(text, controls[key])
    fields.addRow(label("Разделяйте позиции точкой с запятой. Для сопоставления пишите один и тот же "
                        "показатель одинаково. Наличие прибора само по себе не подтверждает компетенцию."))
    tabs.addTab(profile, "Возможности и запросы")
    equipment_page = QWidget()
    equipment_layout = QVBoxLayout(equipment_page)
    equipment_layout.addWidget(label("Выберите только разрешённые к публикации приборы своей лаборатории. "
                                     "Организация показана для сверки. В файл попадут только названия."))
    equipment = QListWidget()
    equipment_layout.addWidget(equipment)
    other = QLineEdit()
    other.setPlaceholderText("Другие публичные названия через точку с запятой")
    equipment_layout.addWidget(other)
    tabs.addTab(equipment_page, "Оборудование")
    tabs.setTabEnabled(1, False)

    def toggle(checked):
        tabs.setTabEnabled(1, checked)
        if checked:
            owner = None if getattr(parent, "course", None) else getattr(parent, "desktop", parent)
            db_path = getattr(owner, "path", None)
            if db_path and not equipment.count():
                with closing(pair.connect(db_path, True)) as db:
                    for org, name in db.execute("SELECT DISTINCT o.name,u.name FROM equipment_unit u "
                                                "JOIN organization o ON o.id=u.listed_org ORDER BY 1,2"):
                        item = QListWidgetItem(f"{org} · {name}", equipment)
                        item.setData(Qt.UserRole, name)
                        item.setCheckState(Qt.Unchecked)
        tabs.setCurrentIndex(1 if checked else 0)

    include.toggled.connect(toggle)
    release_hypothesis = QCheckBox("Разрешаю публикацию гипотез из карточек")
    release_hypothesis.setVisible(any(r.get("hypothesis") for r in records))
    layout.addWidget(release_hypothesis)
    preview = QPlainTextEdit()
    preview.setReadOnly(True)
    tabs.addTab(preview, f"Проверить карточки ({len(records) or 1})")
    warning = label("")
    layout.addWidget(warning)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText("Подтвердить и выпустить " + path.suffix[1:].upper())
    buttons.button(QDialogButtonBox.Cancel).setText("Отмена")

    def values(field):
        return [v.strip() for v in field.text().split(";") if v.strip()]

    def project():
        info = {k: values(field) for k, field in controls.items() if field.text().strip()}
        if include.isChecked():
            selected = [equipment.item(i).data(Qt.UserRole) for i in range(equipment.count())
                        if equipment.item(i).checkState() == Qt.Checked]
            info["equipment"] = list(dict.fromkeys(selected + values(other)))
        public = [dict(r, hypothesis=r["hypothesis"] if release_hypothesis.isChecked() else None) for r in records]
        if manual:
            uid = uuid5(NAMESPACE_URL, publisher.text().strip() + "/" + title.text().strip())
            public.append(dict(uuid=str(uid), entity=title.text().strip(), environment=None, basis=None,
                               description="Публичная карточка лаборатории", hypothesis=None,
                               parameters=info.get("needs") or info.get("offers", [])))
        return public, info

    def refresh():
        public, info = project()
        preview.setPlainText(publisher.text() + "\n" + contact.text() + "\n" +
                             ai.profile_text({"profile": info}) + "\n\n" + describe(public))

    def confirm():
        public, info = project()
        try:
            catalog.checked_contact(contact.text())
            if not publisher.text().strip():
                raise ValueError("Укажите лабораторию.")
            if manual and (not public[0]["entity"] or not public[0]["parameters"]):
                raise ValueError("Укажите название новой карточки и хотя бы одну возможность или потребность.")
            if include.isChecked() and not info["equipment"]:
                raise ValueError("Отметьте приборы или снимите флажок включения оборудования.")
        except ValueError as exc:
            warning.setText(str(exc))
            return
        if tabs.currentIndex() != 2:
            tabs.setCurrentIndex(2)
            warning.setText("Проверьте все сведения. Для выпуска нажмите кнопку подтверждения ещё раз.")
            return
        dialog.accept()

    tabs.currentChanged.connect(refresh)
    release_hypothesis.toggled.connect(refresh)
    contact.textChanged.connect(refresh)
    publisher.textChanged.connect(refresh)
    refresh()
    buttons.accepted.connect(confirm)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.resize(870, 690)
    if dialog.exec() == QDialog.Accepted:
        public, info = project()
        catalog.export(None, path, records=public, contact=contact.text(), publisher=publisher.text().strip(), profile=info)
        if path.suffix.lower() == ".chm":
            offer_folder(parent, path)
        return path


def receive(parent, training=False, *, proposal=None):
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
            from . import education
            initial = training_catalog(education.folder(parent, "partner"))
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
        from .cooperation_ai import profile_text
        indicator.addItems(list(dict.fromkeys(document.get("profile", {}).get("needs", []) + card["parameters"])))
        preview.setPlainText(profile_text(document) + "\n" + describe([card]))
        example = card["uuid"] == f2_card(True)["uuid"]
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
            course = getattr(parent, "course", None)
            dialog.path = pair.discover((course.folder if course else training_folder()) / "incoming")
            dialog.lesson_folder = education.folder(parent, "incoming")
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
            if hasattr(parent, "settings"):
                education.remember(parent, "incoming", education.named_order(path))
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

    selected.currentIndexChanged.connect(select_card)
    if proposal:
        doc, card, metric = proposal
        display(dict(doc, experiments=[card]))
        indicator.setCurrentText(metric)
        load.hide()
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
    if not training and not proposal:
        prepare = QPushButton("Подготовить карточку для ИИ…")
        def open_ai():
            from .cooperation_ai_dialog import show
            if selected.currentIndex() >= 0:
                show(parent, initial=document)
            else:
                help_text.setText("Сначала выберите файл коллег.")
        prepare.clicked.connect(open_ai)
        layout.addWidget(prepare)
    layout.addWidget(take)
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
