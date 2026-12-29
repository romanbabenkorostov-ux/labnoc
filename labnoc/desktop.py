"""Оконная поставка ПочваКонтроля."""
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
import traceback
from zipfile import BadZipFile

from PySide6.QtCore import QSettings, QThread, Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QProgressDialog, QInputDialog, QFileDialog, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget, QStackedWidget)

from labnoc import equipment, equipment_dialog, odses_trace, journey, odses_review, menu_help, project_files as files
from labnoc import bundled_catalog, user_guide, odses_profiles, odses_exchange, odses_dialog, odses_team_dialog
from labnoc import experiment_store, ipbs_card, order_return, workspace_pair as pairs
from labnoc.pilot_records import PRIMARY, SUMMARIES, THRESHOLDS, QUESTIONS, SECTIONS, records, save_book


class CatalogImport(QThread):
    def __init__(self, path, folder, parent):
        super().__init__(parent)
        self.path,self.folder=path,folder
        self.error=None

    def run(self):
        try:
            experiment_store.import_directory(self.path,self.folder)
        except Exception as exc:
            self.error=str(exc)


class Desktop(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ПочваКонтроль — " + user_guide.CENTER)
        self.settings = QSettings("ЛабНОЦ", "ПочваКонтроль")
        self.path = None
        self.rows = []
        self.visible = []
        self.setObjectName("desktop")
        self.setStyleSheet(journey.STYLE)
        self.resize(1100, 690)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 12, 18, 10)
        layout.setSpacing(10)
        menu_bar = menu_help.MenuBar(self)
        layout.setMenuBar(menu_bar)
        files = menu_bar.addMenu("Данные")
        field = app_folder() / "field" / "FieldLab.exe"
        if field.is_file():
            from PySide6.QtCore import QProcess
            files.addAction("Полевые опыты…", lambda: QProcess.startDetached(str(field), []))
        for label, fn in (("Открыть базу…", self.choose), ("Загрузить каталог HTML…", self.load_catalog),
                          ("Файлы опыта…", self.project_files),
                          ("Архив ЮФУ 2026…", self.sfedu_archive),
                          ("Паспорта участков…", self.soil_sites),
                          ("Золотой путь Ф1 и Ф2…", self.soil_course),
                          ("Объединить пару…", self.merge_pair), ("Версии", self.versions),
                          ("Рисунки", self.view_picture), ("Добавить рисунок…", self.picture),
                          ("Проверить KMZ", self.map_file)):
            files.addAction(label).triggered.connect(lambda checked=False, action=fn: self.guard(action))
        exchange = menu_bar.addMenu("Обмен")
        for label, fn in (("Проверить книгу…", self.check_book), ("Принять XLSX…", self.receive),
                          ("Сводки лаборатории…", self.lab_summaries),
                          ("Экспорт научной рекламы в CHM…", self.cooperation_file),
                          ("Принять от коллег научную рекламу", self.colleague_file),
                          ("Импорт опыта ODSES…", lambda: self.check_book(guided=True)),
                          ("Подготовить материалы для ИИ…", lambda: self.cooperation_ai("packet")),
                          ("Сопоставить предложения лабораторий…", lambda: self.cooperation_ai("compare")),
                          ("Импортировать предложения ИИ…", lambda: self.cooperation_ai("import")),
                          ("Диаграммы отчёта 2025 года…", self.publish_charts),
                          ("Ведомости CCA…", self.cca_sheets),
                          ("Запрос другой лаборатории…", self.research_request)):
            exchange.addAction(label).triggered.connect(lambda checked=False, action=fn: self.guard(action))
        menu_bar.addAction("О программе").triggered.connect(lambda: menu_help.about(self))
        for action in menu_bar.actions():
            menu_help.command(action)
            menu = action.menu()
            if menu:
                menu.setToolTipsVisible(True)
                for entry in menu.actions():
                    menu_help.command(entry)
        nav = QHBoxLayout()
        layout.addLayout(nav)
        nav.addWidget(journey.text("ПочваКонтроль", "brand"))
        nav.addStretch()
        self.first = QPushButton("На первый экран")
        self.first.setShortcut("Alt+Home")
        self.first.setToolTip("Открыть начало программы и список этапов полного учебного маршрута Ф2.")
        self.first.clicked.connect(self.first_screen)
        nav.addWidget(self.first)
        self.back = QPushButton("← Назад")
        self.back.clicked.connect(self.go_back)
        self.back.setShortcut("Alt+Left")
        menu_help.command(self.back)
        nav.addWidget(self.back)
        for label, action in (("К задачам", self.home), ("Все разделы", self.workspace),
                              ("Золотой путь и философия программы", lambda: user_guide.show(self))):
            button = QPushButton(label)
            button.clicked.connect(action)
            menu_help.command(button)
            nav.addWidget(button)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        self.questions = journey.Questions(self)
        self.pages.addWidget(self.questions)
        self.work = QWidget()
        self.pages.addWidget(self.work)
        layout = QVBoxLayout(self.work)
        layout.setContentsMargins(0, 4, 0, 0)
        self.next_step = journey.text("", "hint")
        layout.addWidget(self.next_step)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.section = QComboBox()
        self.section.setAccessibleName("Раздел данных")
        self.section.addItems(["Опыты", *SECTIONS, "Принятые результаты"])
        menu_help.sections(self.section)
        actions.addWidget(self.section, 1)
        self.publish_button = QPushButton("Экспорт HTML")
        self.publish_button.clicked.connect(lambda: self.guard(self.publish))
        actions.addWidget(self.publish_button)
        save = QPushButton("Сохранить выборку XLSX")
        save.clicked.connect(lambda: self.guard(self.save))
        actions.addWidget(save)
        self.compare_button = QPushButton("Поиск ССР по выбранной ячейке…")
        self.compare_button.hide()
        self.compare_button.clicked.connect(lambda: self.guard(self.compare_ssr))
        search_actions = QHBoxLayout()
        layout.addLayout(search_actions)
        search_actions.addWidget(self.compare_button)
        custom = QPushButton("Поиск ССР по условиям…")
        custom.clicked.connect(lambda: self.guard(lambda: odses_dialog.search(self)))
        search_actions.addWidget(custom)
        self.issue_button = QPushButton("Задание по выбранной строке…")
        self.issue_button.setObjectName("primary")
        self.issue_button.hide()
        self.issue_button.clicked.connect(lambda: self.guard(lambda: odses_dialog.issue(self)))
        search_actions.addWidget(self.issue_button)
        self.team_button = QPushButton("Участники и сверка…")
        self.team_button.hide()
        self.team_button.clicked.connect(lambda: self.guard(lambda: odses_team_dialog.show(self)))
        search_actions.addWidget(self.team_button)
        from labnoc import odses_matrix_dialog
        self.matrix_button = QPushButton("Матрица опыта…")
        self.matrix_button.hide()
        self.matrix_button.clicked.connect(lambda: self.guard(lambda: odses_matrix_dialog.show(self)))
        search_actions.addWidget(self.matrix_button)
        self.reply_button = QPushButton("История и ответ автора…")
        self.reply_button.setObjectName("primary")
        self.reply_button.hide()
        self.reply_button.clicked.connect(lambda: self.guard(lambda: odses_dialog.reply(self)))
        search_actions.addWidget(self.reply_button)
        self.review_button = QPushButton("Проверить строку…")
        self.review_button.setObjectName("primary")
        self.review_button.hide()
        self.review_button.clicked.connect(lambda: self.guard(lambda: odses_dialog.review(self)))
        search_actions.addWidget(self.review_button)
        self.conclusion_button = QPushButton("Вывод и отчёт…")
        self.conclusion_button.setObjectName("primary")
        self.conclusion_button.clicked.connect(lambda: self.guard(lambda: odses_dialog.conclusion(self)))
        search_actions.addWidget(self.conclusion_button)
        self.receipt_button = QPushButton("Вся квитанция в JSON-LD…")
        self.receipt_button.hide()
        self.receipt_button.clicked.connect(lambda: self.guard(lambda: odses_dialog.export_receipt(self)))
        search_actions.addWidget(self.receipt_button)
        self.equipment_button = QPushButton("Оборудование опыта…")
        self.equipment_button.clicked.connect(lambda: self.guard(lambda: equipment_dialog.edit(self)))
        search_actions.addWidget(self.equipment_button)
        self.trace_button = QPushButton("Связи и источники…")
        self.trace_button.hide()
        self.trace_button.clicked.connect(lambda: self.guard(lambda: odses_dialog.trace(self)))
        search_actions.addWidget(self.trace_button)
        self.results_button = QPushButton("Результаты задания")
        self.results_button.setObjectName("primary")
        self.results_button.clicked.connect(lambda: self.guard(self.show_results))
        search_actions.addWidget(self.results_button)
        scope = QHBoxLayout()
        self.result_scope = QComboBox()
        self.result_scope.setObjectName("result_scope")
        self.result_scope.setAccessibleName("Задание или принятая книга")
        self.result_scope.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.pending = QCheckBox("Только без решения")
        self.pending.setObjectName("pending")
        scope.addWidget(self.result_scope, 1)
        scope.addWidget(self.pending)
        from labnoc import research_dialog
        self.research_button = QPushButton("Исследования и выпуски…")
        self.research_button.clicked.connect(lambda: self.guard(lambda: research_dialog.show(self)))
        scope.addWidget(self.research_button)
        layout.addLayout(scope)
        for button in self.work.findChildren(QPushButton):
            menu_help.command(button)
        menu_help.command(self.pending)
        self.result_scope.setToolTip(menu_help.tip("Ограничить просмотр одним заданием или книгой.",
                                                  "Показать только возврат от выбранного исполнителя.",
                                      "Одно задание может вернуться несколькими книгами. Начните с номера задания, затем выберите файл, если хотите проверить ответ конкретной группы. Фильтр изменяет только состав видимых строк."))
        self.query = QLineEdit()
        self.query.setObjectName("filter")
        self.query.setAccessibleName("Поиск по текущему разделу")
        self.query.setClearButtonEnabled(True)
        self.query.setPlaceholderText("Поиск по текущему разделу")
        layout.addWidget(self.query)
        self.table = QTableWidget()
        self.table.setObjectName("data")
        self.table.setTabKeyNavigation(False)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.table)
        self.status = QLabel("Откройте рабочую базу SQLite")
        self.status.setObjectName("status")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.layout().addWidget(self.status)
        self.refresh()
        self.section.currentTextChanged.connect(lambda: self.guard(self.change_section))
        self.query.textChanged.connect(self.filter)
        self.result_scope.currentIndexChanged.connect(self.filter)
        self.pending.toggled.connect(self.filter)

        from labnoc.course import Start
        self.start = Start(self)
        self.pages.addWidget(self.start)
        self.first_screen()

    def show_startup_page(self):
        if self.start.tasks_first.isChecked():
            self.home()

    def first_screen(self):
        self.start.redraw()
        self.pages.setCurrentWidget(self.start)
        self.start.verticalScrollBar().setValue(0)
        self.back.hide()
        self.first.hide()
        self.start.run.setFocus()
        self.home_status()

    def course_start(self):
        self.first_screen()
        self.guard(self.start.begin)

    def home(self):
        self.first.show()
        self.pages.setCurrentWidget(self.questions)
        self.questions.show_topic("home")
        self.home_status()

    def home_status(self):
        self.status.setText("Рабочая база подключена" if self.path else "Выберите «Данные → Открыть базу»")
        self.status.setToolTip(str(self.path or ""))

    def go_back(self):
        if self.pages.currentWidget() == self.work:
            self.pages.setCurrentWidget(self.questions)
            self.questions.show_topic(self.questions.topic)
            self.home_status()
        elif self.questions.topic == "home":
            self.first_screen()
        elif self.questions.topic == "archive":
            self.questions.show_topic("find")
        else:
            self.home()

    def workspace(self):
        if self.pages.currentWidget() == self.questions and self.path:
            self.status.setText(f"Строк в выборке — {len(self.visible)}")
        self.first.show()
        self.pages.setCurrentWidget(self.work)
        self.back.show()
        self.query.setFocus()

    def show_results(self):
        uid = odses_dialog.selected_id(self)
        self.browse(odses_exchange.RETURNS)
        self.select_scope(uid)

    def select_scope(self, uid):
        index = self.result_scope.findData(uid)
        if index < 0:
            raise ValueError("Задание или книга отсутствует в текущей базе.")
        self.result_scope.setCurrentIndex(index)
        if self.visible:
            self.table.selectRow(0)
            self.table.setFocus()

    def reset_scope(self):
        self.result_scope.blockSignals(True)
        self.result_scope.clear()
        self.result_scope.blockSignals(False)
        self.pending.blockSignals(True)
        self.pending.setChecked(False)
        self.pending.blockSignals(False)

    def browse(self, section):
        self.require_db()
        self.query.clear()
        self.workspace()
        if self.section.currentText() == section:
            self.reset_scope()
            self.refresh()
        else:
            self.section.setCurrentText(section)

    def guard(self, action):
        try:
            action()
        except Exception as exc:
            QMessageBox.warning(self, "ПочваКонтроль", str(exc))

    def open_database(self, path):
        if not path.is_file():
            raise ValueError("Файл базы отсутствует")
        self.path = pairs.adopt(path)
        self.reset_scope()
        self.refresh()
        if self.pages.currentWidget() != self.work:
            self.home_status()
        self.settings.setValue("database", str(self.path.resolve()))
        self.settings.setValue("installation", str(app_folder().resolve()))

    def choose(self):
        name, _ = QFileDialog.getOpenFileName(self, "Рабочая база", "", "Пара (*.sqlite *.db *.sqlite3 *.kmz)")
        if name:
            self.open_database(Path(name))

    def compare_ssr(self):
        self.require_db()
        index = self.table.currentRow()
        if index < 0:
            raise ValueError("Выберите ячейку плана для сравнения")
        cell, batch = self.visible[index][-2:]
        indicator, accepted = QInputDialog.getText(self, "Поиск ССР", "Название показателя или его часть")
        if not accepted:
            return
        self.show_search(*odses_profiles.search(self.path, (batch, cell), indicator))

    def show_search(self, uid, rows):
        self.query.clear()
        if self.section.currentText() == odses_profiles.HISTORY:
            self.refresh()
        else:
            self.section.setCurrentText(odses_profiles.HISTORY)
        self.query.setText(uid)
        self.workspace()
        if self.visible:
            self.table.selectRow(0)
            self.table.setFocus()
        self.next_step.setText(
            "Нашлись наблюдения. Сверьте отличия и выберите строку для задания." if rows else
            "Совпадений нет. Черновик уже выбран. Подготовьте задание или задайте другие условия.")
        if not rows:
            self.issue_button.setFocus()
        self.status.setText(f"Найдено строк — {len(rows)}" if rows else "Запрос сохранён. Создан черновик задания.")

    def change_section(self):
        self.reset_scope()
        self.query.blockSignals(True)
        self.query.clear()
        self.query.blockSignals(False)
        self.refresh()

    def refresh(self):
        section = self.section.currentText()
        self.table.setAccessibleName(section)
        self.publish_button.setVisible(section in ("Опыты", SECTIONS[0], equipment.PASSPORTS,
                                                   equipment.HISTORY, odses_exchange.ORDERS, odses_exchange.RETURNS))
        self.team_button.setVisible(section == odses_exchange.ORDERS)
        self.matrix_button.setVisible(section == odses_exchange.ORDERS)
        self.results_button.setVisible(section == odses_exchange.ORDERS)
        self.result_scope.setVisible(section == odses_exchange.RETURNS)
        self.pending.setVisible(section == odses_exchange.RETURNS)
        self.research_button.setVisible(section == odses_exchange.RETURNS)
        self.reply_button.setVisible(section == QUESTIONS)
        self.section_hint = {
            PRIMARY: "Только первичные значения. Для просмотра адресов выберите строку и нажмите «Связи и источники…».",
            SUMMARIES: "В сводках приведены расчёты из отчётов. Для просмотра исходных наблюдений откройте «Связи и источники…».",
            THRESHOLDS: "Границы взяты из архивных отчётов. Перед применением проверьте документ и область действия.",
            QUESTIONS: "Выберите вопрос. Откройте историю, чтобы прочитать ответы или записать новый со ссылкой на источник.",
            "Опыты": "Введите тему, например «маленький фосфор». Выберите карточку и нажмите «Экспорт HTML».",
            equipment.PASSPORTS: "Выберите опыт. Можно посмотреть источники или указать приборы и организацию на дату опыта.",
            odses_profiles.SECTION: "Выберите вариант. Проверьте расчёт класса или сравните условия по выбранной ячейке.",
            odses_profiles.HISTORY: "Выберите совпадение или черновик. Затем нажмите «Задание по выбранной строке…».",
            odses_exchange.ORDERS: "«Участники и сверка…» — выдача строк и согласование версий. «Экспорт HTML» — план с книгой.",
            odses_exchange.RETURNS: "Выберите строку. «Проверить строку…» открывает оценку измерения. «Вывод и отчёт…» относится ко всей книге.",
            "ODSES · Черновики методик": "Одна строка на источник. Сохраните выборку XLSX для согласования с автором.",
            "ODSES · Методики": "Найдите показатель и сверьте название, единицу измерения и документ. Бланк доступен в «Описать методику».",
        }.get(section, "Введите часть названия или кода. Выборку можно сохранить в Excel.")
        self.next_step.setText(self.section_hint)
        self.equipment_button.setVisible(section in ("Опыты", equipment.PASSPORTS, equipment.REGISTRY))
        self.equipment_button.setText("Добавить прибор…" if section == equipment.REGISTRY else "Оборудование опыта…")
        self.trace_button.setVisible(section in odses_trace.SECTIONS or section == odses_profiles.SECTION)
        self.trace_button.setText("Расчёт класса…" if section == odses_profiles.SECTION else "Связи и источники…")
        menu_help.command(self.equipment_button)
        menu_help.command(self.trace_button)
        self.compare_button.setVisible(self.section.currentText() == odses_profiles.SECTION)
        self.review_button.setVisible(section == odses_exchange.RETURNS)
        self.conclusion_button.setVisible(section == odses_exchange.RETURNS)
        self.receipt_button.setVisible(section == odses_exchange.RETURNS)
        self.issue_button.setVisible(self.section.currentText() == odses_profiles.HISTORY)
        if not self.path:
            return
        if self.section.currentText()=="Опыты":
            self.headers=("Название","Вид","Файл","Редакция")
            with closing(sqlite3.connect(self.path)) as db:
                self.identities = dict(db.execute("SELECT alias,uuid FROM experiment_identity"))
            self.archive_entries=[(row, text+" "+self.identities[row[2]]) for row,text in experiment_store.entries(self.path)]
            self.rows=[row for row,_ in self.archive_entries]
        elif self.section.currentText() in SECTIONS:
            self.headers, self.rows = records(self.path, self.section.currentText())
            if section == odses_exchange.RETURNS:
                books = {}
                for row in self.rows:
                    books.setdefault(row[0], {})[row[-1]] = row[-3]
                combo = self.result_scope
                current = combo.currentData()
                orders = records(self.path, odses_exchange.ORDERS)[1]
                combo.blockSignals(True)
                combo.clear()
                combo.addItem("Все задания и книги")
                combo.setItemData(0, menu_help.tip("Снять ограничение по заданию.",
                                                  "Сравнить ответы разных лабораторий.",
                                      "Используйте общий список, если забыли номер задания. Найдите знакомую пробу и проверьте, к какому плану она относится. Для разбора ответов одного исполнителя затем выберите его книгу."), Qt.ToolTipRole)
                for order in orders:
                    uid = order[-1]
                    combo.addItem(f"{order[1]} · {order[6]} · {order[0][:10]} · {uid[-8:]}", uid)
                    combo.setItemData(combo.count()-1, menu_help.tip("Показать возвраты одного задания.",
                                      "Сверить ответы по показателю «" + str(order[6]) + "».",
                                      "В списке останутся книги, связанные с этим планом. Сопоставьте шифры поступивших проб со списком выданных. Для проверки одного ответа выберите файл внутри задания."), Qt.ToolTipRole)
                    for digest, name in books.get(uid, {}).items():
                        combo.addItem(f"    Книга · {digest[:10]} · {name}", digest)
                        combo.setItemData(combo.count()-1, menu_help.tip("Выбрать одну книгу исполнителя.",
                                          f"Проверить строки файла «{name}».",
                                      "Используйте, если на одно задание пришло несколько ответов. Проверьте строки выбранного файла, затем вернитесь к заданию, чтобы сопоставить результаты с другими книгами."), Qt.ToolTipRole)
                combo.setCurrentIndex(max(0, combo.findData(current)))
                combo.blockSignals(False)
        else:
            with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                self.headers = ("Книга", "Ячейка", "Значение", "Квитанция")
                self.rows = [(name, f"D{pos}", json.loads(value), receipt) for name, pos, value, receipt in
                             db.execute("SELECT r.filename,v.row_number,v.value_json,r.id FROM order_return r "
                                        "JOIN returned_row v ON r.id=v.receipt ORDER BY r.recorded,v.row_number")]
        self.filter()

    def filter(self):
        if not self.path:
            return
        self.next_step.setText(self.section_hint)
        query = self.query.text().strip()
        labels = {}
        if self.section.currentText() == odses_exchange.RETURNS:
            labels = {self.headers.index("Статус значения"): {None: "Не назначен", **odses_review.STATUSES},
                      self.headers.index("Итог проверки"): {"not_checked": "Без решения", **odses_review.OUTCOMES},
                      self.headers.index("Значение"): {None: "Пропуск"}}
        if self.section.currentText() == "Опыты":
            terms = experiment_store.normalize(query).split()
            self.visible = [row for row, details in self.archive_entries
                            if all(term in details for term in terms)]
        else:
            text = query.casefold()
            self.visible = [row for row in self.rows if not text
                            or any(text in str(v).casefold() for v in row)
                            or any(text in mapping.get(row[i], "").casefold() for i, mapping in labels.items())]
        if self.section.currentText() == odses_exchange.RETURNS:
            uid = self.result_scope.currentData()
            if uid:
                self.visible = [r for r in self.visible if uid in (r[0], r[-1])]
            total = len(self.visible)
            version = self.headers.index("Версия")
            pending = [r for r in self.visible if r[version] == 0]
            if self.pending.isChecked():
                self.visible = pending
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        self.table.setColumnCount(len(self.headers))
        columns = list(range(len(self.headers)))
        if self.section.currentText() == odses_exchange.RETURNS:
            first = ("Показатель", "Значение", "Единица", "Вариант", "Проба", "Параллель",
                     "Статус значения", "Итог проверки", "Версия")
            front = [self.headers.index(name) for name in first]
            columns = front + [i for i in columns if i not in front]
            for i, width in enumerate((140, 105, 175, 125, 75, 96, 148, 195, 72)):
                self.table.setColumnWidth(i, width)
        self.table.setHorizontalHeaderLabels([
            "Единица измерения" if self.headers[i] == "Единица" else self.headers[i] for i in columns
        ])
        self.table.setRowCount(len(self.visible))
        for i, row in enumerate(self.visible):
            for j, column in enumerate(columns):
                value = row[column]
                if column in labels:
                    value = labels[column].get(value, value)
                if self.section.currentText()=="Опыты" and j==2:
                    value=self.identities[value]+".html"
                self.table.setItem(i, j, QTableWidgetItem("" if value is None else str(value)))
        if self.section.currentText()=="Опыты":
            self.table.setColumnWidth(0,460)
            self.table.setColumnWidth(2,220)
        if self.section.currentText() in (odses_profiles.SECTION, odses_profiles.HISTORY):
            for column in range(len(self.headers)):
                self.table.setColumnWidth(column, 300 if column in (0, 1, 6, 7, 8) else 125)
            self.table.resizeRowsToContents()
        if self.section.currentText() == odses_exchange.RETURNS:
            if total:
                self.status.setText(f"Строк в выборке — {total} · без решения — {len(pending)} · показано — {len(self.visible)}")
            elif query:
                self.status.setText("Совпадений нет. Измените запрос или выберите другое задание.")
            else:
                self.status.setText("Нет принятых результатов. Выберите «Принять результаты» → «В заполненном XLSX».")
        elif self.visible:
            self.status.setText(f"Строк в выборке — {len(self.visible)}")
        elif query:
            self.status.setText("Совпадений нет. Сократите запрос или выберите «Поиск ССР по условиям…».")
        else:
            self.status.setText("Раздел пока пуст. Вернитесь к задачам или откройте другую базу через меню «Данные».")

    def require_db(self):
        if not self.path:
            raise ValueError("Сначала откройте рабочую базу SQLite")

    def project_files(self, folder=None):
        from labnoc.project_files_dialog import Files
        self.require_db()
        Files(self, folder).exec()

    def lab_summaries(self):
        from labnoc.soil_course_dialog import Summaries
        self.require_db()
        Summaries(self, self.path).exec()

    def soil_course(self):
        from labnoc.soil_course_dialog import Course
        Course(self).exec()

    def soil_sites(self):
        from labnoc.soil_site_dialog import Sites
        self.require_db()
        Sites(self).exec()

    def sfedu_archive(self):
        from labnoc.sfedu_dialog import ArchiveDialog
        self.require_db()
        ArchiveDialog(self).exec()

    def check_book(self, guided=False):
        if guided:
            self.require_db()
        from labnoc.measurement_book import check_file
        name, _ = QFileDialog.getOpenFileName(self, "Книга опыта", str(files.setup(self.path) / "Опыты") if self.path else "", "Excel и HTML ODSES (*.xlsx *.xlsm *.xls *.html)")
        while name:
            if Path(name).suffix.lower() == ".html":
                return odses_team_dialog.import_card(self, Path(name), guided)
            try:
                differences = []
                preview = odses_exchange.check(self.path, Path(name), summary=differences) if self.path else None
            except (ValueError, OSError, BadZipFile) as exc:
                if isinstance(exc, BadZipFile):
                    exc = ValueError("Не удалось прочитать книгу. Сохраните её в формате XLSX.")
                if not guided:
                    raise exc
                if odses_dialog.corrections(self, Path(name), [str(exc)]):
                    continue
                return
            if preview is not None:
                counts, issues, fingerprint = preview
                if guided and issues:
                    if odses_dialog.corrections(self, Path(name), issues):
                        continue
                    return
                status = f"Замечаний — {len(issues)}" if issues else "Книга готова к приёму"
                summary = " · ".join(f"{kind} — {n}" for kind, n in counts.items())
                summary = "\n".join([summary, *differences])
                self.status.setText(f"{status} · Записи в базу не было")
                message = QMessageBox(self)
                message.setWindowTitle("Проверка возврата ODSES 4.1")
                message.setTextFormat(Qt.TextFormat.PlainText)
                message.setText(status)
                message.setInformativeText("\n".join(filter(None, [summary, *issues[:5]])))
                if len(issues) > 5:
                    message.setDetailedText("\n".join(issues))
                if guided and not issues:
                    accept = message.addButton("Принять в базу", QMessageBox.ButtonRole.AcceptRole)
                    cancel = message.addButton("Вернуться", QMessageBox.ButtonRole.RejectRole)
                    message.setDefaultButton(cancel)
                    message.setInformativeText(f"{Path(name).name}\n{summary}\nЗаписи в базу пока не было.")
                    message.exec()
                    if message.clickedButton() is accept:
                        self.accept_book(Path(name), fingerprint)
                else:
                    message.exec()
                return
            if guided:
                raise ValueError("Нужна четырёхлистовая книга ODSES. Для задания с листом «Результаты» выберите соответствующий пункт.")
            count = check_file(Path(name))
            self.status.setText(f"Структура книги проверена · записей реакции: {count}")
            return

    def receive_legacy(self):
        self.require_db()
        name, _ = QFileDialog.getOpenFileName(self, "Книга с листом «Результаты»", "", "Excel (*.xlsx)")
        if name and QMessageBox.question(self, "Приём результатов", f"Принять книгу {Path(name).name} в базу?",
                                         QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self.accept_legacy(Path(name))

    def cca_sheets(self):
        from labnoc.cca_dialog import CcaDialog
        self.require_db()
        CcaDialog(self).exec()

    def lesson_action(self, step, topic=None):
        from labnoc.sfedu_practice import Practice
        for page in self.findChildren(Practice):
            if (page.isVisible() and not page.work and page.step == step
                    and (page.topic == topic if topic else page.topic == "find" or page.first)):
                page.raise_()
                page.targets[step].click()
                return True
        return False

    def receive(self):
        if self.lesson_action(1, "results"):
            return
        self.require_db()
        name, _ = QFileDialog.getOpenFileName(self, "Заполненное задание", str(files.setup(self.path) / "Опыты"), "Excel (*.xlsx)")
        if name:
            self.accept_book(Path(name))

    def accept_book(self, name, expected_digest=None):
        receipt = odses_exchange.receive(self.path, name, expected_digest=expected_digest)
        if receipt:
            self.browse(odses_exchange.RETURNS)
            self.select_scope(receipt)
            if self.visible:
                self.review_button.setFocus()
            self.status.setText(f"Принят возврат ODSES · строк {len(self.visible)} · {receipt}")
            try:
                target = files.receipt(self.path, receipt)
                self.status.setText(f"Возврат принят · {target}")
            except (OSError, ValueError, sqlite3.Error) as exc:
                QMessageBox.warning(self, "Возврат принят в базу", f"Копия не создана. Повторите выгрузку через «Файлы опыта…». {exc}")
            return
        self.accept_legacy(name)

    def accept_legacy(self, name):
        receipt = order_return.receive(self.path, name)
        self.workspace()
        self.section.setCurrentText("Принятые результаты")
        self.query.clear()
        self.refresh()
        summary = order_return.read_receipt(self.path, receipt).get("replication", {})
        details = [f"{name}: опытных единиц с результатом {info['received']['experimental_units']}, "
                   f"определений {info['received']['determinations']} из {info['planned']['determinations']}"
                   for name, info in summary.items()]
        self.status.setText(" · ".join([f"Принят возврат · {receipt}", *details]))

    def load_catalog(self):
        self.require_db()
        name=QFileDialog.getExistingDirectory(self,"Каталог HTML опытов",str(app_folder()/"sample"/"catalog"))
        if not name:
            return
        self.loader=CatalogImport(self.path,Path(name),self)
        self.progress=QProgressDialog("Проверка HTML и загрузка опытов в рабочую базу…", "",0,0,self)
        self.progress.setCancelButton(None)
        self.progress.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.progress.setWindowFlag(Qt.WindowType.WindowCloseButtonHint,False)
        self.progress.show()
        self.loader.finished.connect(self.import_finished)
        self.loader.start()

    def import_finished(self):
        self.workspace()
        self.progress.close()
        self.progress.deleteLater()
        error=self.loader.error
        self.loader.deleteLater()
        self.loader=None
        self.query.clear()
        self.section.setCurrentText("Опыты")
        self.guard(self.refresh)
        if error:
            QMessageBox.warning(self,"Загрузка каталога",error)
        else:
            self.status.setText(f"Каталог загружен · записей в базе: {len(self.rows)}")

    def closeEvent(self,event):
        loader=getattr(self,"loader",None)
        if loader and loader.isRunning():
            event.ignore()
        else:
            super().closeEvent(event)

    def publish_charts(self):
        from datetime import datetime
        from labnoc import report2025

        self.require_db()
        title = "Диаграммы отчёта 2025 года"
        name, _ = QFileDialog.getOpenFileName(self, "Отчёт ЛабНОЦ за 2025 год", "", "Word (*.docx)")
        if not name:
            return
        choices = ["Без внешних книг", "Выбрать 2.1.xlsx и/или 2.3.xlsx"]
        choice, accepted = QInputDialog.getItem(self, title, "Сверка с внешними книгами", choices, 0, False)
        if not accepted:
            return
        books = []
        if choice == choices[1]:
            books, _ = QFileDialog.getOpenFileNames(self, choices[1], str(Path(name).parent), "Excel (*.xlsx)")
            if not books:
                return
        folder = QFileDialog.getExistingDirectory(self, "Где создать папку выпуска HTML и XLSX?")
        if not folder:
            return
        directory = Path(folder) / datetime.now().strftime("charts-2025-%Y%m%d-%H%M%S-%f")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            page = report2025.publish(self.path, Path(name), directory, charts=True, books=list(map(Path, books)))
            if self.section.currentText() == "Опыты":
                self.refresh()
            else:
                self.section.setCurrentText("Опыты")
            self.workspace()
            self.query.setText(page.stem)
        finally:
            QApplication.restoreOverrideCursor()
        self.status.setText(f"Каталог HTML и книга XLSX сохранены в {directory}")
        QMessageBox.information(self, title, f"Выпущены 72 точки. Результаты сверки см. в столбце AC книги XLSX.\n{directory}")

    def cooperation_file(self):
        if self.lesson_action(12):
            return
        from labnoc import cooperation, cooperation_dialog
        self.require_db()
        records = cooperation.profiles(self.path)
        path = cooperation_dialog.publish(self, records)
        if path:
            self.status.setText(f"Карточек · {len(records) or 1} · {path} · Для чата · {path.with_suffix('.ai.md').name}")

    def cooperation_ai(self, mode):
        from labnoc.cooperation_ai_dialog import show
        show(self, mode)

    def colleague_file(self):
        if self.lesson_action(13):
            return
        from labnoc.cooperation_dialog import receive
        receive(self)

    def research_request(self):
        from labnoc.request_dialog import show
        show(self)

    def publish(self):
        if self.lesson_action(11):
            return
        self.require_db()
        i = self.table.currentRow()
        if self.section.currentText()=="Опыты":
            if i<0:
                raise ValueError("Выберите опыт или карточку в результатах поиска")
            _,_,filename,uid=self.visible[i]
            folder=QFileDialog.getExistingDirectory(self,"Папка для HTML выбранной редакции",
                str(files.project(self.path, self.identities[filename]) / files.STEPS[9]))
            if folder:
                path=files.version(Path(folder)/(self.identities[filename]+".html"))
                experiment_store.export_selected(self.path,uid,path)
                annex = equipment_dialog.export(self, folder)
                self.status.setText(f"Экспорт завершён · {path}" + (f" · {annex.name}" if annex else ""))
            return
        if self.section.currentText() == odses_exchange.ORDERS:
            odses_dialog.export_plan(self)
            return
        if self.section.currentText() == odses_exchange.RETURNS:
            odses_team_dialog.export_return(self)
            return
        if self.section.currentText() in (equipment.PASSPORTS, equipment.HISTORY):
            folder = QFileDialog.getExistingDirectory(self, "Папка для HTML оборудования опыта", str(files.setup(self.path) / "Оборудование"))
            if folder:
                path = equipment_dialog.export(self, folder)
                if not path:
                    raise ValueError("Для этой редакции пока не выбран набор оборудования.")
                self.status.setText(str(path))
            return
        if self.section.currentText() != SECTIONS[0] or i < 0:
            raise ValueError("Выберите строку в разделе ИПБС 2024")
        from labnoc.experiment_identity import catalog
        folder=QFileDialog.getExistingDirectory(self,"Папка для карточки ИПБС", str(files.setup(self.path) / "Нормативы"))
        if folder:
            path=files.version(Path(folder)/(catalog()["ipbs.html"]["uuid"]+".html"))
            ipbs_card.export(self.path, self.visible[i][-1], path)
            self.status.setText(str(path))

    def save(self):
        self.require_db()
        section = self.section.currentText().lower()
        group = next((title for word, title in (("метод", "Методики"), ("прибор", "Оборудование"),
                      ("оборуд", "Оборудование"), ("норматив", "Нормативы"), ("порог", "Нормативы"))
                      if word in section), "Опыты")
        name, _ = QFileDialog.getSaveFileName(self, "Сохранить выборку",
            str(files.version(files.setup(self.path) / group / "selection.xlsx")), "Excel (*.xlsx)")
        if name:
            if Path(name).suffix.lower() != ".xlsx":
                raise ValueError("Выберите файл .xlsx")
            save_book(Path(name), self.headers, self.visible)

    def map_file(self):
        self.require_db()
        pairs.finish(self.path)
        self.status.setText(f"Архив карты доступен · {self.path.with_suffix('.kmz')}")

    def picture(self):
        self.require_db()
        name,_ = QFileDialog.getOpenFileName(self,"Добавить рисунок","","Рисунки (*.png *.jpg *.jpeg *.svg *.gif *.webp)")
        if name:
            pairs.add_picture(self.path,Path(name))
            self.map_file()

    def view_picture(self):
        from labnoc.gallery import Gallery
        self.require_db()
        Gallery(self.path, self).exec()

    def merge_pair(self):
        self.require_db()
        name,_ = QFileDialog.getOpenFileName(self,"Принять другую группу","","Пара (*.sqlite *.sqlite3 *.db *.kmz)")
        if name:
            added = pairs.merge(self.path,Path(name))
            self.refresh()
            self.status.setText(f"Принято новых версий: {added}. Просмотр расхождений — «Версии».")

    def versions(self):
        self.require_db()
        rows = pairs.conflicts(self.path)
        title = "Версии данных и рисунков"
        help_text = ("Здесь видны расхождения в записях и вложениях. Например, две группы изменили одну запись "
                     "или добавили разные схемы под одним именем. Программа сохраняет обе редакции. "
                     "Действующая редакция используется в таблицах или в архиве KMZ.")
        if not rows:
            QMessageBox.information(self, title, "Расхождений нет. Выбирать версию не требуется.\n\n" + help_text +
                                    "\n\nДля просмотра действующих иллюстраций откройте «Данные → Рисунки».")
            return
        labels = [f"{'✓ ' if active else ''}{'Вложение' if t == '@media' else t} · {k} · {h[:12]}"
                  for t,k,h,origin,active in rows]
        picker = QInputDialog(self)
        picker.setWindowTitle(title)
        picker.setLabelText(help_text +
            "\n\n✓ отмечает действующую редакцию. Последние 12 знаков в строке отличают версии. "
            "Если отметки нет у всей группы, запись не удалось применить.\n"
            "Выберите строку для просмотра. Изменение потребует отдельного подтверждения.")
        picker.setComboBoxItems(labels)
        picker.setOption(QInputDialog.UseListViewForComboBoxItems)
        picker.setOkButtonText("Просмотреть")
        picker.setCancelButtonText("Закрыть")
        picker.findChild(QLabel).setWordWrap(True)
        picker.resize(740, 460)
        if picker.exec() and picker.textValue() in labels:
            t,k,h,origin,active = rows[labels.index(picker.textValue())]
            detail = pairs.describe(self.path,t,k,h) + "\n\nИсточник · " + origin
            dialog = QMessageBox(self)
            dialog.setTextFormat(Qt.PlainText)
            dialog.setText(detail)
            if t == "@media":
                from zipfile import ZipFile
                from PySide6.QtGui import QPixmap
                with ZipFile(self.path.with_suffix(".kmz")) as archive:
                    data = archive.read(pairs.PREFIX + "assets/" + h)
                if pairs.digest(data) != h:
                    raise ValueError("Не удалось проверить содержимое вложения")
                image = QPixmap()
                if image.loadFromData(data):
                    dialog.setIconPixmap(image.scaled(320, 260, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            if active:
                dialog.setWindowTitle("Эта версия уже действует")
                dialog.exec()
                return
            dialog.setWindowTitle("Сделать версию действующей?")
            dialog.setInformativeText("Применить эту редакцию в рабочей базе? Другие версии останутся доступны.")
            dialog.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
            dialog.setDefaultButton(QMessageBox.No)
            if dialog.exec() == QMessageBox.Yes:
                pairs.choose(self.path,t,k,h)
                self.refresh()
                self.status.setText("Выбранная редакция теперь действует. Остальные сохранены в «Версиях».")


def app_folder():
    return Path(sys.executable).parent if getattr(sys,"frozen",False) else Path.cwd()


def initialize(folder=None, saved=None):
    folder=folder or app_folder()
    config=folder/"workspace.json"
    if saved is not None:
        database = pairs.adopt(saved)
    elif config.is_file():
        database=Path(json.loads(config.read_text("utf-8-sig"))["database"])
        if not database.is_absolute() or not database.is_file():
            raise ValueError("Рабочая база из workspace.json недоступна")
        database = pairs.adopt(database)
    else:
        legacy = folder.exists() and any(p.suffix.lower() in (".sqlite", ".sqlite3", ".db", ".kmz")
                                         for p in folder.iterdir())
        database = pairs.discover(folder if legacy else folder / "ПочваКонтроль" / files.BASE)
    if database.parent.name == files.BASE:
        files.setup(database)
    # В разнесённой установке помощник запущен непосредственно с диска среды Qt.
    runtime = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else folder/"_internal"
    seed = runtime/"catalog"/"labnoc.sqlite"
    return bundled_catalog.install(database, seed) if seed.is_file() else database


def main():
    if len(sys.argv) in (4, 5) and sys.argv[1] == "--sfedu-report":
        from labnoc.sfedu_publication import publish
        publish(*map(Path, sys.argv[2:]))
        return
    if len(sys.argv) == 4 and sys.argv[1] == "--export-cooperation":
        from labnoc import cooperation
        cooperation.export(Path(sys.argv[2]), Path(sys.argv[3]))
        return
    if len(sys.argv) == 3 and sys.argv[1] == "--check-workbook":
        from labnoc.measurement_book import check_file
        try:
            check_file(Path(sys.argv[2]))
        except (ValueError, OSError):
            sys.exit(1)
        return
    if sys.argv[1:2] == ["--init-workspace"]:
        try:
            folder=Path(sys.argv[2]) if len(sys.argv)==3 else app_folder()
            initialize(folder)
        except Exception:
            (folder/"init-error.txt").write_text(traceback.format_exc(),"utf8")
            sys.exit(1)
        return
    app = QApplication(sys.argv)
    window = Desktop()
    if len(sys.argv) == 3 and sys.argv[1] in ("--verify-package", "--verify-restart"):
        from checks.desktop_smoke import run
        window.settings = QSettings(str(Path(sys.argv[2]) / "settings.ini"), QSettings.Format.IniFormat)
        window.show()
        app.processEvents()
        run(window, sys.argv[2], sys.argv[1] == "--verify-restart")
        return
    if len(sys.argv) == 4 and sys.argv[1] == "--verify-charts":
        from checks.desktop_smoke import verify_charts
        verify_charts(window, Path(sys.argv[2]), Path(sys.argv[3]))
        return
    if len(sys.argv)==6 and sys.argv[1]=="--verify-experiment":
        from checks.desktop_smoke import export_experiment
        output=Path(sys.argv[5])
        window.settings=QSettings(str(output.parent/"test-settings.ini"),QSettings.Format.IniFormat)
        window.show()
        app.processEvents()
        export_experiment(window,Path(sys.argv[2]),sys.argv[3],sys.argv[4],output)
        return
    saved = window.settings.value("database")
    def startup():
        if len(sys.argv)>1:
            window.open_database(Path(sys.argv[1]))
        elif saved and Path(saved).is_file() and window.settings.value("installation") == str(app_folder().resolve()):
            window.open_database(initialize(saved=Path(saved)))
        else:
            window.open_database(initialize())
    window.guard(startup)
    window.show_startup_page()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
