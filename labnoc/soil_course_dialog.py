"""Пошаговое занятие. Для сохранения результатов используется только папка занятия."""
import json
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout)

from . import lab_summaries, soil_course as course, project_files as files
from .sfedu_dialog import grid, item


class Course(QDialog):
    def __init__(self, desktop):
        super().__init__(desktop)
        self.desktop = desktop
        self.setWindowTitle("Золотой путь Ф1 и Ф2 · учебные данные")
        self.resize(1020, 540)
        outer = QVBoxLayout(self)
        self.base = QComboBox()
        for code, (place, name, unit, _) in course.CASES.items():
            self.base.addItem(f"{code} · {place} · {name}, {unit}", code)
        self.base.setAccessibleName("Фон опыта")
        outer.addWidget(self.base)
        self.title, self.help, self.status = QLabel(), QLabel(), QLabel()
        self.title.setStyleSheet("font-size:21px;font-weight:bold;color:#08645d")
        for label in (self.title, self.help, self.status):
            label.setWordWrap(True)
            label.setTextFormat(Qt.PlainText)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        outer.addWidget(self.title)
        outer.addWidget(self.help)
        self.table = grid("Данные шага", ("Поле", "Значение"))
        outer.addWidget(self.table)
        self.status.setStyleSheet("background:#e2f2ef;color:#143938;padding:10px")
        outer.addWidget(self.status)
        row = QHBoxLayout()
        outer.addLayout(row)
        for key, text, action in (
                ("back", "← Назад", lambda: self.move(-1)),
                ("open", "Открыть папку", self.folder),
                ("history", "Сверка сводок", self.compare),
                ("browse", "Свой XLSX…", self.browse_file),
                ("action", "", self.perform),
                ("next", "Далее →", lambda: self.move(1))):
            button = QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(lambda checked=False, fn=action: desktop.guard(fn))
            row.addWidget(button)
            setattr(self, key, button)
        self.base.currentIndexChanged.connect(self.reset)
        self.reset()

    def reset(self):
        self.db = self.source = self.primary = None
        self.index = 0
        self.render()

    def move(self, offset):
        self.index += offset
        self.source = self.primary if self.index in (5, 6) else None
        self.render()

    def folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.db.parent.parent)))

    def compare(self):
        dialog = Summaries(self, self.db, self.uid)
        dialog.exec()

    def begin(self, folder):
        self.db, self.uid = course.create(folder, self.base.currentData())
        self.primary = None
        self.render()
        self.status.setText("Задание готово. " + str(self.db.parent.parent))

    def browse_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите возврат", str(self.db.parent.parent), "Excel (*.xlsx)")
        if path:
            self.source = Path(path)
            self.render()

    def render(self):
        base = self.base.currentData()
        place, name, unit, values = course.CASES[base]
        task = course.task(base)
        i = self.index
        steps = [
            ("Постановка задачи", "Сравните фон и обработку нанокомпозитом с пероксидом водорода. "
             "Выберите папку для учебной базы и книг. Та же папка продолжает занятие.",
             "Выдать задание…"),
            ("Дизайн и передача", "Передайте исполнителю 01_Задание.xlsx и 01в_Бланк_сводки.xlsx. "
             "В задании нажимайте «Далее» и «Назад». В C2 на листе среды внесите «Ризосфера горчицы». "
             "Числа D2:D7 вносите только по первичным измерениям.",
             "Открыть бланк"),
            ("Лаборатория прислала среднее", "Примите 01а_Среднее.xlsx. По каждому варианту прислано одно среднее. "
             "Число делянок n известно. Индивидуальных результатов пока нет.", "Принять среднее"),
            ("Уточнение разброса", "Примите 01б_Среднее_и_ошибка.xlsx. В столбце E величина после ±, в F указан тип SE. "
             "SD означает стандартное отклонение. Если тип неизвестен, выберите «Не указан».", "Принять сводку"),
            ("Проверка пропуска", "Проверьте 02_Пропуск.xlsx без записи. Для учебного расчёта обязательны все шесть чисел. "
             f"В копии файла восстановите D4 по протоколу — {values[2]}. Готовый пример на следующем шаге.",
             "Проверить"),
            ("Первичный возврат", "Примите 03_Первичный.xlsx или выберите заполненную копию через «Свой XLSX…». "
             "Откройте «Сверка сводок». Проверьте, где пересчёт расходится со средним и SE.", "Принять результаты"),
            ("Повторная доставка", "Снова примите ту же книгу. Сравните число версий и средние. "
             "Неизменённые значения и пояснения не создают новую версию.", "Принять повторно"),
            ("Уточнение по протоколу", f"В примере D6 содержит {values[4]+30} вместо {values[4]}. Внесите верное число "
             "и новое основание в E6. Сохраните копию или примите готовый файл 04_Уточнение.xlsx.", "Принять уточнение"),
            ("Вывод и границы применения", "Откройте «Сверка сводок». Разность равна среднему при обработке минус среднее фона. "
             "Сохраните HTML с измерениями по делянкам. Один срок не даёт временного прогноза.", "Сохранить HTML…"),
            ("От учебной задачи к опыту ЮФУ", "Откройте § 3.2 для выбранного фона. Сверьте материал и единицы. "
             "В паспорте изучите варианты, источники и восстановление функций. Для участка откройте «Данные → "
             "Паспорта участков…» и зарегистрируйте фактические отборы.", "Открыть паспорт ЮФУ"),
            ("От паспорта к проверке гипотезы", "Модельный опыт, 2026 г., почва. Откройте «Выборка по опыту…», "
             "сверьте фильтры, вернитесь к паспорту и откройте «Граф гипотез». " +
             ("По сухой массе есть первичные данные. Проверьте сопоставимость с фоном и достаточность сроков."
              if base == "Ф1" else "«Запросить повторности…» показывает четыре средних. Вне занятия после приёма XLSX выберите «Сверить возврат и пересчитать модели…»."),
             "Открыть модельный опыт")]
        title, hint, action = steps[i]
        self.title.setText(f"{i+1} / {len(steps)}     {title}")
        self.help.setText(hint)
        self.action.setText(action)
        self.open.setEnabled(bool(self.db))
        self.history.setEnabled(bool(self.db))
        self.browse.setVisible(2 <= i <= 7)
        self.back.setEnabled(i > 0)
        self.next.setVisible(i < len(steps)-1)
        self.table.clear()
        history = course.summary(self.db, self.uid) if self.db else []
        self.next.setEnabled(bool(self.db) and (i < 5 or bool(history)))
        self.status.setText("Учебные значения. Рабочая база не изменяется.")
        if i == 0 or i >= 9:
            headers = ("Поле", "Значение")
            rows = [("Проект", task["project"]), ("Гипотеза", task["hypothesis"]), ("Цель", task["goal"]),
                    ("Среда", course.MATERIAL), ("Дизайн", "Два варианта × три независимые делянки, один срок"),
                    ("Метод", task["method"]), ("Показатель", f"{name}, {unit}")]
            if i >= 9:
                self.status.setText("Далее — архив рабочей базы. Запрос доступен для просмотра. Изменения в аналитике сохраняются в рабочей базе.")
                rows = [("Фон", base), ("Опыт", "Микрополевой" if i == 9 else "Модельный"),
                        ("Материал", "Ризосфера" if i == 9 else "Почва"), ("Показатель", course.CASES[base][1])]
        elif i in (2, 3):
            headers = lab_summaries.HEADERS
            rows = lab_summaries.reconcile(self.db, self.uid)
        elif i in (1, 4):
            headers = ("Ячейка", "Вариант", "Делянка", "Шифр пробы", f"Протокол, {unit}")
            rows = [(f"D{j+2}", task["variants"].splitlines()[j//3], j%3+1, f"{j//3+1}-{j%3+1}", v)
                    for j, v in enumerate(values)]
        else:
            headers = ("Версия", "Фон", "Обработка", f"Разность, {unit}", "Квитанция")
            rows = history
            if history:
                self.status.setText(f"Текущая версия {len(history)}. Шесть измерений. "
                                    f"Разность средних {history[-1][3]:.6g} {unit}. "
                                    + course.interpretation(history[-1][3]))
        if 1 <= i <= 7:
            if not self.source:
                files = (None, course.FILES[0], *course.SUMMARIES, course.FILES[1], course.FILES[2],
                         course.FILES[2], course.FILES[3])
                self.source = self.db.parent.parent / files[i]
            self.status.setText("Учебная книга · " + self.source.name)
        self.table.setColumnCount(len(headers))
        self.table.setHeaderLabels(headers)
        for row in rows:
            item(self.table, row)
        for j in range(len(headers)):
            self.table.resizeColumnToContents(j)

    def perform(self):
        if self.index == 0:
            home = files.setup(self.desktop.path) / "Обучение" if self.desktop.path else ""
            folder = QFileDialog.getExistingDirectory(self, "Папка занятия", str(home))
            if folder:
                self.begin(Path(folder))
        elif self.index == 1:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.source)))
        elif self.index <= 7:
            try:
                if self.index in (2, 3):
                    result = lab_summaries.receive(self.db, self.uid, self.source)
                else:
                    result = course.accept(self.db, self.uid, self.source, preview=self.index == 4)
            except ValueError as exc:
                self.status.setText(f"Не принято. {exc}")
                return
            if self.index == 5:
                self.primary = self.source
            self.render()
            self.status.setText(self.source.name + " · " + result)
        elif self.index == 8:
            target, _ = QFileDialog.getSaveFileName(self, "Заключение",
                str(files.version(self.db.parent.parent / "Итог.html")), "HTML (*.html)")
            if target:
                Path(target).write_text(course.report(self.db, self.uid), encoding="utf-8")
                self.status.setText("Сохранено · " + target)
        else:
            from .soil_experiments import Experiments
            self.desktop.require_db()
            dialog = Experiments(self.desktop, preview=True)
            for i in range(dialog.trial.count()):
                trial = dialog.trial.itemData(i)
                if trial.base != self.base.currentData() or trial.pollutant != course.CASES[trial.base][1]:
                    continue
                if (self.index == 9 and trial.sheet.startswith("микрополевой") and trial.material.lower() == "ризосфера"
                        or self.index == 10 and trial.sheet.startswith("Мод") and trial.year == 2026
                        and trial.material.lower() == "почва"):
                    dialog.trial.setCurrentIndex(i)
                    dialog.exec()
                    return
            raise ValueError("Для перехода нужен архив ЮФУ от 28.12.2026 в открытой рабочей базе.")


class Summaries(QDialog):
    def __init__(self, parent, path, uid=None):
        from contextlib import closing
        super().__init__(parent)
        self.path = path
        self.training = isinstance(parent, Course)
        self.setWindowTitle("Сводки лаборатории и первичные измерения")
        self.resize(1210, 515)
        layout = QVBoxLayout(self)
        self.orders = QComboBox()
        self.orders.setAccessibleName("Выданное задание ODSES")
        with closing(course.pair.connect(path, True)) as db:
            for key, raw in db.execute("SELECT id,plan FROM odses_order ORDER BY issued DESC"):
                if uid is None or uid == key:
                    plan = json.loads(raw)
                    self.orders.addItem(f"{plan['project']} · {plan['indicator']}, {plan['unit']} · {key}", key)
        layout.addWidget(self.orders)
        hint = QLabel("С — сообщение лаборатории. П — версия первичных данных. Сводки не увеличивают число делянок. "
                      "Для П указаны выборочное SD и ошибка среднего SE = SD / √n. Допуск сверки 0,005. "
                      "При неизвестном типе ± сверяется только среднее и заявленное n.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.table = grid("История сообщений", lab_summaries.HEADERS)
        layout.addWidget(self.table)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        for label, fn in (("Выдать бланк сводки…", self.blank), ("Принять сводку…", self.receive)):
            button = QPushButton(label)
            button.setEnabled(bool(self.orders.count()))
            button.clicked.connect(lambda checked=False, action=fn: self.run(action))
            buttons.addWidget(button)
        self.orders.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def run(self, action):
        try:
            action()
        except Exception as exc:
            self.status.setText(str(exc))

    def refresh(self):
        self.table.clear()
        if not self.orders.count():
            self.status.setText("Сначала выдайте задание ODSES.")
            return
        self.status.setText("Для первичных данных используйте исходную книгу задания. При расхождении сверьте протокол.")
        self.run(self.populate)

    def populate(self):
        for row in lab_summaries.reconcile(self.path, self.orders.currentData()):
            item(self.table, row)
        for i in range(self.table.columnCount()):
            self.table.resizeColumnToContents(i)

    def folder(self, step):
        if self.training:
            return self.path.parent.parent
        return files.order_folder(self.path, self.orders.currentData()) / files.STEPS[step]

    def blank(self):
        target, _ = QFileDialog.getSaveFileName(self, "Новый файл", str(files.version(self.folder(2) / "Сводка.xlsx")), "Excel (*.xlsx)")
        if target:
            lab_summaries.template(self.path, self.orders.currentData(), Path(target))
            self.status.setText("Бланк сохранён. Передайте его вместе с книгой задания.")

    def receive(self):
        source, _ = QFileDialog.getOpenFileName(self, "Сводка по вариантам", str(self.folder(3)), "Excel (*.xlsx)")
        if source:
            msg = lab_summaries.receive(self.path, self.orders.currentData(), Path(source))
            self.refresh()
            if not self.training:
                try:
                    files.collect(self.path, self.orders.currentData())
                except (ValueError, OSError) as exc:
                    msg += f" Копия не создана. Повторите выгрузку через «Файлы опыта…». {exc}"
            self.status.setText(msg)
