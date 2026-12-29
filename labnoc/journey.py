"""Вход по задаче почвоведа и переходы к рабочим разделам."""
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from . import equipment, odses_dialog, odses_exchange as exchange, odses_profiles as profiles, user_guide
from . import method_dialog, method_drafts, pilot_records, menu_help


STYLE = """
QWidget#desktop, QWidget#page {background:#f5f6ef}
QWidget#page QLabel, QWidget#desktop > QLabel {color:#193d35}
QMenuBar {color:#214e41;background:#f5f6ef}
QMenuBar::item:selected {background:#d6e7dc}
QLabel#brand {font: bold 15pt 'Segoe UI'; color:#114d41}
QLabel#title {font: bold 23pt 'Segoe UI';color:#153d34}
QLabel#hint {color:#485f58;font-size:11pt}
QLabel#step {font:bold 10pt 'Segoe UI';color:#306756}
QLabel#status {color:#36594e;padding:4px}
QPushButton {background:white;color:#163f35;border:1px solid #becdc3;border-radius:7px;
             padding:7px 12px;font:10pt 'Segoe UI'}
QPushButton#primary {background:#105848;color:white;border:1px solid #105848}
QPushButton#answer {background:white;border:1px solid #cad7cc;border-radius:14px;padding:0}
QPushButton:hover, QPushButton#answer:hover {background:#e5f2e7;border-color:#33755d}
QPushButton#primary:hover {background:#19725c}
QWizard, QWizardPage {background:#f5f6ef;color:#173c34}
QWizard QLabel {color:#173c34;font:11pt 'Segoe UI'}
QComboBox#result_scope {font:11pt 'Segoe UI';color:#173c34;background:white;padding:6px;border:1px solid #8da49a;border-radius:6px}
QComboBox#result_scope:focus {border:2px solid #196249}
QCheckBox#pending {font:11pt 'Segoe UI';color:#173c34;padding:6px}
QWizard QGroupBox {font:bold 10pt 'Segoe UI';color:#173c34}
QWizard QRadioButton {font:10.5pt 'Segoe UI';color:#173c34;padding:2px 6px;border:2px solid transparent;border-radius:6px}
QWizard QRadioButton:checked {background:#d9ecda;color:#114538;border-color:#196249}
QWizard QRadioButton:focus {border-color:#bd671c}
QWizard QLineEdit, QWizard QComboBox, QWizard QSpinBox, QWizard QPlainTextEdit {
    background:white;color:#193e34;font:11pt 'Segoe UI';border:1px solid #8da49a;border-radius:6px;padding:6px}
QWizard QSpinBox QLineEdit, QWizard QComboBox QLineEdit {border:none;padding:0}
QWizard QLineEdit:focus, QWizard QComboBox:focus, QWizard QPlainTextEdit:focus, QWizard QSpinBox:focus {
    border:2px solid #196249}
QWizard QListWidget {background:white;color:#193e34;border:1px solid #becdc3;border-radius:6px;font:11pt 'Segoe UI'}
QWizard QListWidget::item {padding:6px}
QWizard QListWidget::item:selected {background:#165f50;color:white}
QWizard QLabel#count {background:#d9ecda;padding:12px;border-radius:6px;color:#114538;font:bold 12pt 'Segoe UI'}
QPushButton:focus, QPushButton#answer:focus, QPushButton#primary:focus {border:3px solid #bd671c}
QPushButton:pressed, QPushButton#answer:pressed {background:#d3e6da}
QPushButton:disabled {background:#edece9;color:#626964}
QLabel#choice {font:bold 13pt 'Segoe UI'}
QLabel#detail {font:10.5pt 'Segoe UI';color:#486458}
QLabel#arrow {font:18pt 'Segoe UI';color:#28644e}
QLineEdit#filter {border:1px solid #8da49a;background:white;color:#153d34;border-radius:7px;padding:9px;font:11pt 'Segoe UI'}
QLineEdit#filter:focus {border:2px solid #287559}
QTableWidget#data {background:white;color:#18342d;alternate-background-color:#eff5f1;
    selection-background-color:#165f50;selection-color:white;border:1px solid #c9d6cc;font:10pt 'Segoe UI'}
QTableWidget#data QHeaderView::section {background:#e3ece5;color:#204b40;padding:6px;border:0;text-align:left}
"""

# Небольшие векторные иллюстрации для экранов с разной плотностью пикселей.
FIELD = """
<circle cx="221" cy="50" r="36" fill="#efb95e"/>
<path fill="#bdd5bb" d="M5 108 Q72 58 146 86 T312 65 V120 H5Z"/>
<path fill="#709e76" d="M31 117 Q124 102 177 81 T323 87 Q264 77 176 120Z"/>
<path fill="#326e59" d="M18 121 Q115 82 206 103 T322 104 Q247 147 18 121Z"/>
<path fill="none" stroke="#dae6bb" stroke-width="2" d="M59 122 Q136 97 209 110 M96 127 Q155 103 249 122 M164 128 Q199 119 226 130"/>
<path fill="#175343" d="M136 101 Q93 90 76 41 Q126 40 136 101 M137 74 Q145 20 195 19 Q178 66 137 74"/>
<path stroke="#194f41" stroke-width="4" fill="none" d="M136 111 Q132 44 117 17"/>
<path stroke="#c4d99e" stroke-width="2" fill="none" d="M132 96 L88 51 M140 70 L180 31"/>
<path fill="#588961" d="M123 39 Q88 32 91 5 Q120 7 123 39"/>
"""
ICONS = {
    "archive": '<path d="M2 4H22V9H2Z M4 9V21H20V9 M9 13H15"/>',
    "find": '<circle cx="10" cy="10" r="7"/><path d="M15 15 L22 22"/>',
    "plan": '<path d="M8 3 H16 M10 3 V9 L3 20 Q3 22 5 22 H19 Q21 22 21 20 L14 9 V3 M7 14 H17"/>',
    "results": '<path d="M20 11 V3 H4 V21 H12 M8 8 H16 M8 12 H12 M13 18 L16 21 L22 14"/>',
    "methods": '<path d="M12 6 Q7 3 2 4 V19 Q7 18 12 21 Q17 18 22 19 V4 Q17 3 12 6 V21"/>',
}


def drawing(svg, width, height):
    label = QLabel()
    pixmap = QPixmap(width * 2, height * 2)
    pixmap.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}">{svg}</svg>'.encode())
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    label.setPixmap(pixmap)
    return label


def text(value, role):
    label = QLabel(value)
    label.setObjectName(role)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def answer(title, detail, topic, run):
    button = QPushButton()
    button.setObjectName("answer")
    button.setAccessibleName(title)
    example, context = menu_help.CHOICES[title]
    button.setAccessibleDescription(detail + " " + context + " Пример · " + example)
    button.setToolTip(menu_help.tip(detail, example, context))
    button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
    button.setMinimumHeight(116)
    row = QHBoxLayout(button)
    row.setContentsMargins(20, 16, 20, 16)
    row.setSpacing(16)
    icon = drawing('<g transform="translate(2 2)" fill="none" stroke="#175f4c" stroke-width="1.8" '
                   'stroke-linecap="round" stroke-linejoin="round">' + ICONS.get(topic, ICONS["archive"]) + '</g>', 28, 28)
    row.addWidget(icon)
    copy = QVBoxLayout()
    copy.setSpacing(2)
    copy.addStretch()
    copy.addWidget(text(title, "choice"))
    copy.addWidget(text(detail, "detail"))
    copy.addStretch()
    row.addLayout(copy, 1)
    row.addWidget(text("→", "arrow"))
    for label in button.findChildren(QLabel):
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    button.clicked.connect(run)
    return button


def routes(w):
    def open_section(name):
        return lambda: w.browse(name)

    def search():
        odses_dialog.search(w)

    def experiments():
        from .soil_experiments import Experiments
        w.require_db()
        Experiments(w).exec()

    passport = ("Паспорта Ф1 и Ф2", "Открыть опыт, выделить выборку или запросить повторности.", experiments)
    sample = ("Паспорт участка", "Выбрать точку, пробу и измеренный показатель.", lambda: w.soil_sites())
    aggregate = ("Сводки лаборатории", "Сопоставить среднее, разброс и версии по делянкам.", lambda: w.lab_summaries())
    return {
        "home": ("С чего начнём?", "От научного вопроса до проверки технологии. Можно начать с любой задачи.", [
            ("Найти опыт", "Посмотреть, что уже изучали, и сверить источники.", "find"),
            ("Описать методику", "Сверить метод, единицу и оборудование.", "methods"),
            ("Спланировать опыт", "Подобрать условия и выдать задание в Excel.", "plan"),
            ("Принять результаты", "Проверить возврат и уточнения лаборатории.", "results"),
            ("Проверить гипотезу", "Сопоставить доказательства и источники.", "hypothesis"),
            ("Построить модель и прогноз", "Проверить достаточность выборки или временного ряда.", "model"),
            ("Выбрать технологию", "Сравнить обработки при заданной нагрузке.", "technology"),
            ("Проверить эффективность", "Сопоставить обработку с контролем до и после.", "monitor")]),
        "hypothesis": ("Чем подтверждается гипотеза?", "В паспорте выберите опыт и нажмите «Граф гипотез».", [
            passport, ("Архив и связи", "Выбрать редакцию → Гипотезы и выборки → Граф гипотез.", lambda: w.sfedu_archive()),
            aggregate]),
        "model": ("Какие данные доступны?", "В выборке проверьте фильтры, зафиксируйте её и откройте «Факторы и достаточность…».", [
            passport, ("Прогноз на дату", "Выбрать последнюю пробу, загрязнитель и даты получения.", lambda: w.soil_sites())]),
        "technology": ("Что можно применить на участке?", "В паспорте участка выберите измерение и откройте подбор технологии.", [
            passport, sample]),
        "monitor": ("Как проверить результат?", "В паспорте участка откройте «Контроль обработки…» и выберите сохранённый сценарий.", [
            sample, aggregate]),
        "find": ("Что вы знаете об опыте?", "Выберите самый удобный способ поиска.", [
            passport,
            ("Тему или название", "Искать по словам в архиве и сохранить карточку HTML.", open_section("Опыты")),
            ("Показатель и условия", "Сравнить измерения и увидеть отличия условий.", search),
            ("Код опыта", "Открыть паспорт, связи и адреса результатов.", open_section(equipment.PASSPORTS)),
            ("Вариант опыта", "Проверить полноту условий и найти похожий вариант.", open_section(profiles.SECTION)),
            ("Измерения, сводки и нормативы", "Выбрать вид данных из архива ODSES и сохранить выборку в Excel.", "archive")]),
        "archive": ("Какие данные нужны?", "Выберите источник, затем найдите показатель или введите код опыта.", [
            ("Первичные измерения", "Значения, отмеченные в источнике как первичные.", open_section(pilot_records.PRIMARY)),
            ("Все наблюдения", "Включая расчёты и значения, нормированные к контролю.", open_section("ODSES · Наблюдения")),
            ("Сводки", "Средние и индексы с формулами и ссылками на исходные данные.", open_section(pilot_records.SUMMARIES)),
            ("Архивные нормативы", "Интервалы и границы классов из отчётов.", open_section(pilot_records.THRESHOLDS))]),
        "plan": ("На чём основан новый опыт?", "Перед выдачей задания можно проверить, есть ли подходящие измерения.", [
            passport,
            ("У меня свой вопрос", "Указать показатель и условия. Если данных нет, останется черновик.", search),
            ("На предыдущем опыте", "Выбрать вариант и сравнить его с другими опытами.", open_section(profiles.SECTION)),
            ("Есть сохранённый поиск", "Продолжить работу с запросом или черновиком.", open_section(profiles.HISTORY)),
            ("Задание уже выдано", "Открыть результаты задания или сохранить план с книгой.", open_section(exchange.ORDERS)),
            ("Запрос от коллег", "Открыть карточку, выбрать показатель и взять согласованный запрос в работу.", lambda: w.colleague_file())]),
        "results": ("Где сейчас результаты?", "Для возврата используйте базу, в которой выдали задание.", [
            aggregate,
            ("В XLSX или HTML ODSES", "Проверить задание или возврат. Для записи потребуется подтверждение.", lambda: w.check_book(guided=True)),
            ("Уже в базе", "Открыть результаты, записать вывод или сохранить отчёт HTML.", open_section(exchange.RETURNS)),
            ("В книге «Результаты»", "Принять задание с отдельным листом «Результаты».", w.receive_legacy),
            ("В архиве принятых книг", "Посмотреть ранее принятые строки листа «Результаты».", open_section("Принятые результаты"))]),
        "methods": ("Что нужно для методики?", "Новые записи сохраняются как черновики. Пример и бланк доступны без базы.", [
            ("Ввести методику", "Ответить на три вопроса и проверить карточку перед записью.", lambda: method_dialog.collect(w)),
            ("Загрузить из Excel", "Проверить заполненный справочник или подробный бланк.", lambda: method_dialog.collect(w, True)),
            ("Посмотреть пример", "Сохранить HTML с демоданными и встроенной книгой.", lambda: user_guide.export_demo(w, QUrl("demo:html"))),
            ("Заполнить бланк", "Сохранить XLSX. На листе «Справочник» начните со строки 7.", lambda: user_guide.export_demo(w, QUrl("demo:xlsx"))),
            ("Найти методику", "Сверить название, показатель, документ и единицу измерения.", open_section("ODSES · Методики")),
            ("Мои черновики", "Просмотреть записи и выгрузить выборку для согласования.", open_section(method_drafts.SECTION)),
            ("Подобрать приборы", "Открыть опыты и указать организацию на дату измерений.", open_section(equipment.PASSPORTS)),
            ("Вопросы авторам", "Сверить недостающие сведения и разночтения.", open_section("ODSES · Вопросы авторам"))]),
    }


class Questions(QScrollArea):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.routes = routes(window)
        self.show_topic("home")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.art.setVisible(self.width() >= 920 and self.topic != "methods")

    def show_topic(self, topic):
        title, hint, choices = self.routes[topic]
        self.topic = topic
        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 4, 24, 6)
        layout.setSpacing(3)
        layout.addStretch()
        header = QHBoxLayout()
        intro = QVBoxLayout()
        intro.setSpacing(3)
        step = {"home": "ШАГ 1   /   ЗАДАЧИ ПОЧВОВЕДА", "archive": "ШАГ 3   /   ВИД ДАННЫХ"}
        intro.addWidget(text(step.get(topic, "ШАГ 2   /   УТОЧНЕНИЕ"), "step"))
        intro.addWidget(text(title, "title"))
        intro.addWidget(text(hint, "hint"))
        if topic == "home":
            train = QPushButton("Золотой путь Ф1 и Ф2…")
            train.setObjectName("primary")
            menu_help.command(train)
            train.clicked.connect(lambda: self.window.guard(self.window.soil_course))
            intro.addWidget(train, 0, Qt.AlignLeft)
        if topic in ("find", "plan", "results", "methods"):
            from .sfedu_practice import ROUTES, launch
            train = QPushButton("Тренажёр Ф2 · " + ROUTES[topic])
            train.setObjectName("primary")
            train.setToolTip(menu_help.training(topic))
            train.clicked.connect(lambda: self.window.guard(lambda: launch(self.window, topic)))
            intro.addWidget(train, 0, Qt.AlignLeft)
        header.addLayout(intro, 1)
        self.art = drawing(FIELD, 260, 112)
        self.art.setVisible(self.width() >= 920 and topic != "methods")
        header.addWidget(self.art)
        layout.addLayout(header)
        layout.addSpacing(6)
        grid = QGridLayout()
        grid.setSpacing(9)
        for i, (name, note, target) in enumerate(choices):
            def run(checked=False, target=target):
                if isinstance(target, str):
                    self.show_topic(target)
                else:
                    self.window.guard(target)
            button = answer(name, note, target if isinstance(target, str) else topic, run)
            if topic in ("methods", "find", "home", "plan"):
                button.setMinimumHeight(68)
                button.layout().setContentsMargins(12, 4, 12, 4)
            grid.addWidget(button, i // 2, i % 2, 1, 2 if i == len(choices) - 1 and not i % 2 else 1)
        layout.addLayout(grid)
        layout.addStretch()
        active = self.window.isActiveWindow()
        previous = self.takeWidget()
        if previous:
            previous.deleteLater()
        self.setWidget(page)
        if active:
            self.window.activateWindow()
        grid.itemAt(0).widget().setFocus()
        self.window.back.show()
