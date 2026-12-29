"""Поиск по условиям и выпуск книги из выбранной строки истории."""
from contextlib import closing
from pathlib import Path
from . import workspace_pair as pair
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QLabel, QPushButton, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QLineEdit, QPlainTextEdit, QSpinBox)
from . import odses_exchange as exchange, odses_profiles, project_files as files


def corrections(window, path, issues):
    from PySide6.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout

    dialog = QDialog(window)
    dialog.setWindowTitle("Что исправить в книге?")
    dialog.resize(740, 410)
    layout = QVBoxLayout(dialog)
    status = f"Замечаний — {len(issues)} · Записи в базу не было"
    window.status.setText(status)
    layout.addWidget(QLabel(status))
    location = QLabel()
    location.setTextFormat(Qt.TextFormat.PlainText)
    location.setText(str(path))
    location.setWordWrap(True)
    location.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    layout.addWidget(location)
    report = QPlainTextEdit()
    report.setAccessibleName("Все замечания к книге")
    report.setReadOnly(True)
    report.setTabChangesFocus(True)
    report.setPlainText("\n\n".join(issues))
    layout.addWidget(report)
    hint = QLabel("Исправьте книгу в Excel, сохраните её под тем же именем и проверьте снова.")
    hint.setWordWrap(True)
    layout.addWidget(hint)
    actions = QHBoxLayout()
    layout.addLayout(actions)
    copy = QPushButton("Скопировать замечания")
    actions.addWidget(copy)

    def copy_report():
        QApplication.clipboard().setText(report.toPlainText())
        hint.setText("Замечания скопированы. Сохраните исправления в Excel и проверьте книгу снова.")

    copy.clicked.connect(copy_report)
    actions.addStretch()
    cancel = QPushButton("Вернуться")
    cancel.clicked.connect(dialog.reject)
    actions.addWidget(cancel)
    retry = QPushButton("Проверить снова")
    retry.setObjectName("primary")
    retry.clicked.connect(dialog.accept)
    actions.addWidget(retry)
    report.setFocus()
    return dialog.exec() == QDialog.Accepted


def condition(parent, field, planning):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Условия опыта")
    dialog.setMinimumWidth(530)
    layout = QFormLayout(dialog)
    name = QComboBox()
    name.setEditable(True)
    name.addItems(["", "Тип почвы", "Глубина отбора", "Влажность почвы", "Температура"])
    name.lineEdit().setPlaceholderText("Выберите или впишите своё условие")
    layout.addRow("Что важно?", name)
    mode = QComboBox()
    mode.addItems(["Задать значение", "Измерить в ходе опыта"] if planning else
                  ["Искать по значению", "Искать только по названию"])
    layout.addRow("Что сделать?", mode)
    value = QLineEdit()
    value.setPlaceholderText("Например, 0–20 см")
    layout.addRow("Значение с единицей измерения", value)
    stage = QLineEdit()
    stage.setPlaceholderText("Например, до посева")
    layout.addRow("Когда (необязательно)", stage)
    preview = QLabel()
    preview.setTextFormat(Qt.TextFormat.PlainText)
    preview.setWordWrap(True)
    layout.addRow("Строка условия", preview)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    add = buttons.button(QDialogButtonBox.Ok)
    add.setText("Добавить условие")
    buttons.button(QDialogButtonBox.Cancel).setText("Отмена")
    layout.addRow(buttons)

    def update():
        value.setEnabled(mode.currentIndex() == 0)
        term = name.currentText().strip()
        detail = value.text().strip() if value.isEnabled() else ("измерить" if planning else "")
        line = ", ".join(filter(None, (term, detail, stage.text().strip())))
        duplicate = line in {s.strip() for s in field.toPlainText().splitlines()}
        valid = term and (detail or not value.isEnabled())
        preview.setText(("Уже добавлено" if duplicate else line) if valid else "Заполните обязательные поля")
        add.setEnabled(bool(valid and not duplicate))

    name.currentTextChanged.connect(update)
    mode.currentIndexChanged.connect(update)
    value.textChanged.connect(update)
    stage.textChanged.connect(update)
    update()
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    if dialog.exec() == QDialog.Accepted and add.isEnabled():
        field.appendPlainText(preview.text())
        field.setFocus()


def reply(window):
    from . import pilot_records

    index = window.table.currentRow()
    if index < 0:
        raise ValueError("Выберите вопрос в таблице.")
    row = window.visible[index]
    with closing(pair.connect(window.path, True)) as db:
        history = pilot_records.replies(db, row)
    dialog = QDialog(window)
    dialog.setWindowTitle("Что сообщил автор?")
    dialog.resize(640, 470)
    layout = QFormLayout(dialog)
    log = QPlainTextEdit()
    log.setReadOnly(True)
    entries = [f"{row[0] or ''} · {row[1] or ''}\n{row[2]}"]
    if row[5]:
        entries.append("Исходный ответ\n" + row[5])
    entries.extend(f"{stamp} UTC · {source}\n{text}" for stamp, source, text, _ in history)
    log.setPlainText("\n\n".join(entries))
    log.setAccessibleName("Вопрос и история ответов")
    layout.addRow(log)
    source = QLineEdit()
    source.setPlaceholderText("Кто ответил, документ или дата письма")
    layout.addRow("Источник", source)
    answer = QPlainTextEdit()
    answer.setTabChangesFocus(True)
    layout.addRow("Ответ автора", answer)
    layout.addRow(QLabel("Ответ дополнит историю. Статус вопроса и данные опыта сохранятся."))
    buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
    save = buttons.button(QDialogButtonBox.Save)
    save.setText("Добавить ответ")
    buttons.button(QDialogButtonBox.Cancel).setText("Закрыть")
    save.setEnabled(False)

    def validate():
        save.setEnabled(bool(source.text().strip() and answer.toPlainText().strip()))

    source.textChanged.connect(validate)
    answer.textChanged.connect(validate)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addRow(buttons)
    if dialog.exec() == QDialog.Accepted:
        pilot_records.add_reply(window.path, row, history, source.text(), answer.toPlainText())
        window.refresh()
        window.status.setText("Ответ добавлен в историю вопроса.")


def wizard(window, title, action):
    from PySide6.QtWidgets import QWizard

    dialog = QWizard(window)
    dialog.setWizardStyle(QWizard.WizardStyle.ClassicStyle)
    dialog.setWindowTitle(title)
    dialog.resize(810, 535)
    dialog.setOption(QWizard.WizardOption.NoBackButtonOnStartPage)
    dialog.setOption(QWizard.WizardOption.NoDefaultButton, False)
    for role, name in ((QWizard.WizardButton.NextButton, "Далее →"),
                       (QWizard.WizardButton.BackButton, "← Назад"),
                       (QWizard.WizardButton.CancelButton, "Отмена"),
                       (QWizard.WizardButton.FinishButton, action)):
        dialog.setButtonText(role, name)
        if role in (QWizard.WizardButton.NextButton, QWizard.WizardButton.FinishButton):
            dialog.button(role).setStyleSheet(
                "QPushButton:enabled {background:#105848;color:white} QPushButton:enabled:hover {background:#19725c}")

    return dialog


def method_picker(window, fields):
    with closing(pair.connect(window.path, True)) as db:
        choices = db.execute("""SELECT m.title,t.label_ru,m.unit,m.standard_ref,'Пакет ODSES'
            FROM odses_method m JOIN odses_ontology_term t
            ON t.batch=m.batch AND t.id=m.result_term_id
            UNION SELECT title,indicator,unit,document,'Черновик' FROM method_draft
            ORDER BY 1,2""").fetchall()
    if choices:
        methods = QComboBox()
        methods.setAccessibleName("Заполнить по методике")
        methods.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        methods.addItem("Выбрать методику для заполнения трёх полей…")
        for name, indicator, unit, doc, origin in choices:
            methods.addItem(f"{origin} · {name} · {indicator} · {unit} · {doc or 'нет документа'}")

        def apply_method(index):
            if index:
                for k, value in zip(("method", "indicator", "unit"), choices[index - 1][:3]):
                    fields[k].setText(value or "")
                methods.setCurrentIndex(0)

        methods.activated.connect(apply_method)
        return methods


def equipment_picker(window):
    sets = QComboBox()
    sets.setAccessibleName("Оборудование опыта")
    sets.addItem("Без набора оборудования", None)
    with closing(pair.connect(window.path, True)) as db:
        for uid, name, used, recorded in db.execute(
                "SELECT id,title,used_on,recorded FROM equipment_set ORDER BY recorded DESC"):
            sets.addItem(f"{used} · {name[:65]} · {recorded[:19]} · {uid}", uid)
    sets.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    return sets


def form(window, title, labels, initial, action):
    from PySide6.QtWidgets import QWizardPage, QListWidget

    dialog = wizard(window, title, action)
    if initial:
        steps = [
            ("Кто участвует в опыте?", "Укажите проект и тех, кто ставит и выполняет задание.",
             ("project", "author", "executor")),
            ("Что нужно выяснить?", "Гипотезу можно пропустить. Для поискового опыта опишите цель.",
             ("goal", "hypothesis", "indicator", "unit", "method")),
            ("Что будем сравнивать?", "Каждый вариант и каждое условие запишите с новой строки.",
             ("axes", "variants", "control", "environment")),
            ("Сколько измерений нужно?", "На каждой делянке предусмотрена одна проба. Проверьте число строк перед выпуском.",
             ("questions",))]
    else:
        steps = [
            ("Какой показатель вас интересует?", "Укажите название или часть названия. Например, «фосфор».",
             ("indicator",)),
            ("Какие условия важны?", "Укажите хотя бы один фактор или условие. Поиск сохранится в базе. Если совпадений нет, появится черновик.",
             ("axes", "environment"))]
    examples = {"axes": "Например, доза удобрения", "environment": "Например, чернозём, слой 0–20 см",
                "variants": "Без удобрения\nДоза 1", "unit": "Например, мг/кг",
                "method": "Название из справочника или документа"}
    fields = {}

    class Step(QWizardPage):
        def isComplete(self):
            if not initial and "axes" in self.keys:
                return bool(value("axes").strip() or value("environment").strip())
            return all(value(k).strip() for k in self.keys if k not in ("questions", "control", "hypothesis"))

    for i, (question, hint, keys) in enumerate(steps, 1):
        page = Step()
        page.keys = keys
        page.setTitle(f'<span style="font-size:15pt;color:#145545">{i} из {len(steps)}　{question}</span>')
        page.setSubTitle(hint)
        layout = QFormLayout(page)
        layout.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        layout.setVerticalSpacing(13)
        layout.setContentsMargins(18, 18, 18, 10)
        dialog.addPage(page)
        for key in keys:
            label = {"axes": "Что меняется в опыте", "variants": "Варианты", "environment": "Условия опыта",
                     "goal": "Цель опыта"}.get(key, labels[key])
            if key in ("axes", "environment", "questions", "variants"):
                widget = QPlainTextEdit(initial.get(key, ""))
                widget.setFixedHeight(68)
                widget.setTabChangesFocus(True)
            else:
                widget = QLineEdit(initial.get(key, ""))
            widget.setPlaceholderText(examples.get(key, ""))
            widget.setAccessibleName(label)
            optional = key in ("questions", "control", "hypothesis")
            layout.addRow(label + (" (необязательно)" if optional else ""), widget)
            layout.labelForField(widget).setBuddy(widget)
            fields[key] = widget
            widget.textChanged.connect(page.completeChanged)

        if "environment" in keys:
            add = QPushButton("Добавить условие по подсказкам…")
            add.clicked.connect(lambda: condition(dialog, fields["environment"], bool(initial)))
            layout.addRow("", add)

        if initial and "method" in keys:
            methods = method_picker(window, fields)
            if methods:
                layout.insertRow(2, "Метод, показатель и единица измерения", methods)

        if not initial and i == 1:
            with closing(pair.connect(window.path, True)) as db:
                names = [name for name, in db.execute("""
                    SELECT DISTINCT t.label_ru FROM odses_observation o
                    JOIN odses_ontology_term t ON t.batch=o.batch AND t.id=o.response_term_id
                    WHERE o.value IS NOT NULL AND t.label_ru <> '' ORDER BY t.label_ru""")]
            if names:
                suggestions = QListWidget()
                suggestions.setAccessibleName("Измеренные показатели")
                suggestions.addItems(names)
                suggestions.itemClicked.connect(lambda item: fields["indicator"].setText(item.text()))
                suggestions.itemActivated.connect(lambda item: fields["indicator"].setText(item.text()))
                layout.addRow(QLabel("Выберите измеренный показатель или введите свой выше."))
                layout.addRow(suggestions)
            else:
                layout.addRow(QLabel("В этой базе пока нет измерений ODSES. Можно подготовить новое задание."))

    if initial:
        sets = equipment_picker(window)
        sets.setCurrentIndex(max(0, sets.findData(initial.get("equipment_set"))))
        layout.addRow("Оборудование опыта", sets)
        total = QLabel()
        total.setObjectName("count")

        def recount():
            variants = len([v for v in fields["variants"].toPlainText().splitlines() if v.strip()])
            count = variants * fields["plots"].value() * fields["parallels"].value()
            total.setText(f"Вариантов — {variants}     Строк для результатов — {count}")

        for key, label in (("plots", "Делянок на вариант"), ("parallels", "Параллелей на пробу")):
            widget = QSpinBox()
            widget.setAccessibleName(label)
            widget.setRange(1, 100)
            widget.setValue(initial.get(key, 1))
            layout.addRow(label, widget)
            fields[key] = widget
            widget.valueChanged.connect(recount)
        fields["variants"].textChanged.connect(recount)
        layout.addRow(total)
        from PySide6.QtWidgets import QCheckBox
        matrix = QCheckBox("Выбрать срок и пробы в матрице опыта")
        matrix.setChecked(initial.get("use_matrix", False))
        layout.addRow(matrix)
        recount()
    else:
        from PySide6.QtWidgets import QCheckBox
        primary = QCheckBox("Только первичные измерения")
        layout.addRow(primary)
        control = QComboBox()
        control.setAccessibleName("Контроль")
        control.addItems(["Любой вариант", "Контроль", "Опытный вариант"])
        layout.addRow("Контроль", control)

    def value(key):
        widget = fields[key]
        if isinstance(widget, QPlainTextEdit):
            return widget.toPlainText()
        if isinstance(widget, QSpinBox):
            return widget.value()
        return widget.text()

    if dialog.exec() != QDialog.Accepted:
        return
    result = {key: value(key) for key in fields}
    if initial:
        result["use_matrix"] = matrix.isChecked()
        result["equipment_set"] = sets.currentData()
    else:
        result["control"] = (None, 1, 0)[control.currentIndex()]
        result["primary_only"] = primary.isChecked()
    return result


def search(window):
    window.require_db()
    fields = form(window, "Поиск ССР по условиям",
                  dict(indicator="Показатель", axes="Оси или уровни по строкам",
                       environment="Условия по строкам"), {}, "Найти")
    if fields:
        indicator = fields.pop("indicator")
        primary = fields.pop("primary_only")
        reference = odses_profiles.custom_profile(**fields)
        window.show_search(*odses_profiles.search(window.path, reference, indicator, primary_only=primary))


def selected_id(window):
    window.require_db()
    selected = window.table.selectionModel().selectedRows()
    ids = {window.visible[index.row()][-1] for index in selected}
    if len(ids) != 1:
        raise ValueError("Выберите строки одной квитанции или одного задания.")
    return ids.pop()


def export_receipt(window):
    from . import odses_receipt
    digest = selected_id(window)
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Неверный номер квитанции")
    target = files.version(files.receipt(window.path, digest).parent / (digest + ".jsonld"))
    name, _ = QFileDialog.getSaveFileName(window, "Вся квитанция для внутреннего обмена",
                                          str(target), "JSON-LD (*.jsonld)",
                                          options=QFileDialog.Option.DontConfirmOverwrite)
    if name:
        target = Path(name)
        if target.suffix.lower() != ".jsonld":
            target = Path(name + ".jsonld")
        odses_receipt.save(window.path, digest, target)
        window.status.setText(f"Выгружена вся квитанция · {target}")


def export_plan(window):
    from uuid import UUID
    uid = str(UUID(selected_id(window)))
    folder = QFileDialog.getExistingDirectory(window, "Папка для плана с исходным заданием XLSX",
                                              str(files.order_folder(window.path, uid) / files.STEPS[1]))
    if folder:
        path = files.version(Path(folder) / (uid + ".html"))
        content = exchange.order_card(window.path, uid)
        try:
            with path.open("xb") as stream:
                stream.write(content)
        except FileExistsError as exc:
            raise ValueError("План уже существует. Выберите другую папку.") from exc
        window.status.setText(f"План опыта с заданием XLSX · {path}")


def trace(window):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel, QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QPushButton
    from . import odses_trace, pilot_records

    window.require_db()
    selected = window.table.selectionModel().selectedRows()
    if len(selected) != 1:
        raise ValueError("Выберите одну строку.")
    row = window.visible[selected[0].row()]
    section = window.section.currentText()
    if section == odses_profiles.SECTION:
        heading, explanation, pages = odses_profiles.details(window.path, row[-1], row[-2])
    else:
        code, note, pages = odses_trace.read(window.path, section, row)
        heading = f"Связи и источники · {code}"
        explanation = (f"Опыт {code} · {note or 'Примечание об источнике отсутствует'}\n"
                       "Показаны прямые связи из пакета. Пустая вкладка означает, что ссылки не указаны.")
    dialog = QDialog(window)
    dialog.setWindowTitle(heading)
    dialog.resize(1140, 620)
    layout = QVBoxLayout(dialog)
    label = QLabel()
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    label.setText(explanation)
    layout.addWidget(label)
    tabs = QTabWidget()
    layout.addWidget(tabs)
    for title, (headers, rows) in pages.items():
        table = QTableWidget(len(rows), len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        for i, values in enumerate(rows):
            for j, value in enumerate(values):
                table.setItem(i, j, QTableWidgetItem("" if value is None else str(value)))
        table.horizontalHeader().setMaximumSectionSize(340)
        table.resizeColumnsToContents()
        table.resizeRowsToContents()
        tabs.addTab(table, f"{title} · {len(rows)}")
    for index in range(tabs.count()):
        if tabs.widget(index).rowCount():
            tabs.setCurrentIndex(index)
            break
    save = QPushButton("Сохранить вкладку XLSX…")
    layout.addWidget(save)

    def save_page():
        title = list(pages)[tabs.currentIndex()]
        name, _ = QFileDialog.getSaveFileName(dialog, "Сохранить вкладку", title + ".xlsx", "Excel (*.xlsx)")
        if name:
            path = Path(name)
            if path.suffix.lower() != ".xlsx":
                raise ValueError("Выберите файл .xlsx")
            pilot_records.save_book(path, *pages[title])

    save.clicked.connect(lambda: window.guard(save_page))
    tabs.currentChanged.connect(lambda _: save.setEnabled(bool(tabs.currentWidget().rowCount())))
    save.setEnabled(bool(tabs.currentWidget().rowCount()))
    dialog.exec()


def conclusion(window):
    from PySide6.QtWidgets import QTextBrowser, QVBoxLayout, QHBoxLayout, QWidget
    from . import odses_conclusion as research

    digest = selected_id(window)
    snapshot = research.report(window.path, digest)
    dialog = QDialog(window)
    dialog.setWindowTitle("Какой вывод следует из результатов опыта?")
    dialog.resize(900, 690)
    layout = QVBoxLayout(dialog)
    hint = QLabel("Сверьте гипотезу и все строки принятой книги, включая скрытые фильтром.")
    hint.setWordWrap(True)
    layout.addWidget(hint)
    preview = QTextBrowser()
    preview.setAccessibleName("Опыт, результаты и выводы исследователя")
    preview.setOpenLinks(False)
    preview.anchorClicked.connect(lambda url: preview.scrollToAnchor(url.fragment()))
    preview.setHtml(snapshot.page)
    layout.addWidget(preview, 1)
    editor = QWidget()
    form = QFormLayout(editor)
    baseline = QComboBox()
    baseline.addItem("Без сравнения", "")
    for key, row in snapshot.options.items():
        baseline.addItem(row["result:variant"], key)
    baseline.setCurrentIndex(baseline.findData(snapshot.baseline))
    if snapshot.options:
        form.addRow("С чем сравниваем?", baseline)
    else:
        hint.setText("Сравнение доступно для двух вариантов с одним числом на каждый. "
                     "Сверьте все строки книги и причины пропусков.")
    outcome = QComboBox()
    outcome.addItems(snapshot.outcomes)
    outcome.setCurrentIndex(0 if len(snapshot.outcomes) == 1 else -1)
    outcome.setPlaceholderText("Выберите вывод")
    form.addRow("Итог исследования", outcome)
    explanation = QPlainTextEdit()
    explanation.setTabChangesFocus(True)
    explanation.setFixedHeight(85)
    explanation.setPlaceholderText("Объясните, какие результаты подтверждают ваш вывод и что осталось неясным.")
    form.addRow("Обоснование", explanation)
    author = QLineEdit()
    form.addRow("Автор вывода", author)
    layout.addWidget(editor)
    actions = QHBoxLayout()
    layout.addLayout(actions)
    edit = QPushButton("Добавить новую версию")
    save = QPushButton("Записать вывод")
    export = QPushButton("Сохранить отчёт HTML…")
    close = QPushButton("Закрыть")
    for button in (edit, save, export, close):
        actions.addWidget(button)
        button.setAutoDefault(False)
    save.setObjectName("primary")
    export.setObjectName("primary")

    def editing(active):
        editor.setVisible(active)
        save.setVisible(active)
        edit.setVisible(not active)
        export.setVisible(not active)
        if active:
            if snapshot.options:
                baseline.setFocus()
                show_comparison()
            else:
                outcome.setFocus()
        else:
            export.setFocus()

    def validate():
        save.setEnabled(bool(outcome.currentText() and explanation.toPlainText().strip() and author.text().strip()))

    def show_comparison():
        key = baseline.currentData()
        draft = ""
        if key:
            _, text = research.compare(snapshot.options, key)
            draft = "<h2>Черновик сравнения</h2>" + research.comparison_html(snapshot.options, key, text)
        preview.setHtml(snapshot.page.replace("<body>", "<body>" + draft, 1))

    def record():
        nonlocal snapshot
        research.register(window.path, digest, snapshot.version, outcome.currentText(),
                          explanation.toPlainText(), author.text(), baseline=baseline.currentData())
        snapshot = research.report(window.path, digest)
        preview.setHtml(snapshot.page)
        hint.setText("Вывод записан. HTML содержит результаты всей книги и историю выводов.")
        editing(False)

    def download():
        name, _ = QFileDialog.getSaveFileName(dialog, "Отчёт по опыту",
            f"Опыт-{digest[:12]}-v{snapshot.version}.html", "HTML (*.html)",
            options=QFileDialog.Option.DontConfirmOverwrite)
        if name:
            path = Path(name if name.lower().endswith(".html") else name + ".html")
            research.save(path, snapshot)
            hint.setText("Отчёт сохранён · " + str(path))

    def revise():
        hint.setText("Предыдущий вывод останется в истории. Укажите новое обоснование.")
        explanation.clear()
        author.clear()
        if outcome.count() > 1:
            outcome.setCurrentIndex(-1)
        editing(True)

    hint.setTextFormat(Qt.TextFormat.PlainText)
    baseline.currentIndexChanged.connect(show_comparison)
    outcome.currentIndexChanged.connect(validate)
    explanation.textChanged.connect(validate)
    author.textChanged.connect(validate)
    validate()
    edit.clicked.connect(revise)
    save.clicked.connect(lambda: window.guard(record))
    export.clicked.connect(lambda: window.guard(download))
    close.clicked.connect(dialog.reject)
    editing(not snapshot.version)
    dialog.exec()


def review(window):
    from PySide6.QtWidgets import QWizardPage, QVBoxLayout, QHBoxLayout, QGroupBox, QRadioButton
    from . import odses_review as reviews

    selected = window.table.selectionModel().selectedRows()
    if len(selected) != 1:
        raise ValueError("Выберите одну строку возврата.")
    index = selected[0].row()
    row = dict(zip(window.headers, window.visible[index]))
    with closing(pair.connect(window.path, True)) as db:
        _, history = reviews.history(db, target=(row["Квитанция"], row["Ключ строки"]))
    if (history[0][5] if history else 0) != row["Версия"]:
        window.refresh()
        raise ValueError("Решение изменилось. Список обновлён. Выберите строку заново.")
    try:
        reviews.require_expert()
    except PermissionError:
        expert = False
    else:
        expert = True

    dialog = wizard(window, "Проверка результата", "Записать решение" if expert else "Закрыть")
    source = QWizardPage()
    prefix = "1 из 3　" if expert else ""
    source.setTitle(f'<span style="font-size:15pt;color:#145545">{prefix}Что сообщил исполнитель?</span>')
    source.setSubTitle("Сверьте значение, условия и комментарий. Исходная запись сохранится без изменений."
                       if expert else f"Только просмотр. Для записи решения нужна группа Windows {reviews.GROUP}.")
    dialog.addPage(source)
    raw = row["Значение"]
    result = "Пропуск" if raw is None else f'{raw} {row["Единица"]}'
    identity = f'{row["Показатель"]} — {result}\n{row["Вариант"]} · делянка {row["Делянка"]} · проба {row["Проба"]} · параллель {row["Параллель"]}'
    details = QPlainTextEdit()
    details.setAccessibleName("Исходный результат и история решений")
    details.setReadOnly(True)
    details.setTabChangesFocus(True)
    lines = [identity, f'{row["Файл"]} · {row["Адрес"]}', "", f'Вид записи — {row["Вид записи"]}',
             f'Комментарий исполнителя — {row["Комментарий"] or "нет"}',
             f'Методика — {row["Методика"]}', f'План и факт — {row["План и факт"]}', ""]
    for status_code, outcome_code, role, basis, stamp, version, *_ in history:
        title = "Последнее решение" if version == row["Версия"] else "Ранее"
        date = stamp[:19].replace("T", " ")
        lines += [f"{title} · версия {version} · {date} UTC · {role}",
                  f"{reviews.STATUSES[status_code]} · {reviews.OUTCOMES[outcome_code]}",
                  f"Основание — {basis}", ""]
    if not history:
        lines.append("Решения эксперта пока нет.")
    details.setPlainText("\n".join(lines))
    QVBoxLayout(source).addWidget(details)
    if not expert:
        dialog.setOption(dialog.WizardOption.NoCancelButton)
        dialog.exec()
        return

    class Assessment(QWizardPage):
        def isComplete(self):
            return bool(choice(status) and choice(outcome) and reason.toPlainText().strip())

    page = Assessment()
    page.setTitle('<span style="font-size:15pt;color:#145545">2 из 3　Как вы оцениваете запись?</span>')
    page.setSubTitle("Выберите статус и итог. Для пропуска доступно только «Не измерено»."
                     if raw is None else "Оцените значение и отдельно укажите итог проверки этой записи.")
    layout = QVBoxLayout(page)
    context = QPlainTextEdit()
    context.setReadOnly(True)
    context.setAccessibleName("Оцениваемая запись")
    context.setTabChangesFocus(True)
    context.setFixedHeight(64)
    context.setPlainText(identity)
    layout.addWidget(context)
    groups = QHBoxLayout()
    layout.addLayout(groups)

    def options(title, choices):
        box = QGroupBox(title)
        groups.addWidget(box)
        column = QVBoxLayout(box)
        buttons = {}
        for code, text in choices.items():
            button = QRadioButton(text)
            button.setObjectName(code)
            column.addWidget(button)
            buttons[code] = button
            button.toggled.connect(page.completeChanged)
        column.addStretch()
        return buttons

    def choice(buttons):
        return next((code for code, button in buttons.items() if button.isChecked()), None)

    status = options("Статус значения", reviews.STATUSES if raw is not None else
                     {"not_measured": reviews.STATUSES["not_measured"]})
    outcome = options("Итог проверки", reviews.OUTCOMES)
    reason = QPlainTextEdit()
    reason.setTabChangesFocus(True)
    reason.setAccessibleName("Основание решения")
    reason.setPlaceholderText("Укажите, на чём основано решение. Например, на сверке с журналом измерений.")
    reason.textChanged.connect(page.completeChanged)
    layout.addWidget(QLabel("Основание решения"))
    layout.addWidget(reason)
    dialog.addPage(page)

    class Confirmation(QWizardPage):
        def initializePage(self):
            summary.setPlainText("\n".join([identity, f'{row["Файл"]} · {row["Адрес"]}', "",
                reviews.STATUSES[choice(status)], reviews.OUTCOMES[choice(outcome)], "",
                reason.toPlainText().strip()]))

    confirm = Confirmation()
    confirm.setTitle('<span style="font-size:15pt;color:#145545">3 из 3　Всё верно?</span>')
    confirm.setSubTitle(f'Будет записана версия {row["Версия"] + 1}. Для исправлений вернитесь назад.')
    summary = QPlainTextEdit()
    summary.setReadOnly(True)
    summary.setTabChangesFocus(True)
    summary.setAccessibleName("Решение перед записью")
    QVBoxLayout(confirm).addWidget(summary)
    dialog.addPage(confirm)
    if dialog.exec() != QDialog.Accepted:
        return
    reviews.decide(window.path, row["Квитанция"], row["Ключ строки"], row["Версия"],
                   choice(status), choice(outcome), reason.toPlainText())
    window.refresh()
    for i, values in enumerate(window.visible):
        if values[-1] == row["Квитанция"] and values[window.headers.index("Версия")] == 0:
            window.table.selectRow(i)
            window.review_button.setFocus()
            window.status.setText("Решение записано. Выбрана первая непроверенная строка этой книги в выборке.")
            break
    else:
        window.status.setText("Решение записано. В выборке по этой книге больше нет непроверенных строк.")


def issue(window):
    index = window.table.currentRow()
    if index < 0:
        raise ValueError("Выберите строку поиска")
    row = window.visible[index]
    return issue_request(window, row[-1], initial=exchange.draft(window.path, row))


def issue_request(window, search_id, *, initial, training=False, clarification=False):
    from PySide6.QtWidgets import QMessageBox
    template = initial
    while True:
        fields = form(window, "Задание ODSES 4.1", exchange.FIELDS, initial, "Выпустить XLSX")
        if not fields:
            return
        try:
            plan = exchange.prepare(window.path, search_id, fields)
            if clarification and (fields["use_matrix"] or any(fields[k] != template[k] for k in
                    ("indicator", "unit", "environment", "variants", "plots", "parallels", "questions", "control"))):
                QMessageBox.warning(window, "Уточнение", "Сохраните условия, варианты, шифры и вопросы исходного запроса. Матрицу не включайте.")
                continue
            if training and (fields["use_matrix"] or any(plan[k] != template[k] for k in
                             ("indicator", "unit", "environment", "variants", "plots", "parallels"))):
                QMessageBox.warning(window, "Учебный опыт", "Оставьте два варианта, три делянки, одну параллель и заданные показатель, объект и единицу измерения. Матрицу не включайте.")
                continue
            if fields["use_matrix"]:
                from .odses_matrix_dialog import show
                if show(window, plan):
                    return
                initial = fields
                continue
            else:
                default = getattr(window, "lesson_folder", "") if training else files.order(window.path, plan) / files.STEPS[2]
                folder = QFileDialog.getExistingDirectory(window, "Папка для задания", str(default))
                if not folder:
                    return
                path = exchange.issue_plan(window.path, plan, Path(folder))
                if not training:
                    files.collect_after_issue(window, path)
        except ValueError as exc:
            QMessageBox.warning(window, "Проверка задания", str(exc))
            initial = fields
            continue
        if training or clarification:
            return path
        window.query.clear()
        window.section.setCurrentText(exchange.ORDERS)
        window.query.setText(path.stem)
        window.table.selectRow(0)
        window.status.setText(f"Задание сохранено · {path}. Для плана с книгой нажмите «Экспорт HTML».")
        return
