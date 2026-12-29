"""Паспорта из архива без регистрации условных проб мониторинга."""
from sqlite3 import Error

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel,
                               QPushButton, QTabWidget, QVBoxLayout)

from . import sfedu_scenarios as sc, soil_options as options, soil_recovery, project_files as files
from .sfedu_dialog import grid, item


def missing_repeats(records, trial):
    """Запрашиваем только явно обозначенные средние вместо трёх первичных чисел."""
    if not options.report_trial(trial):
        raise ValueError("Выберите опыт из отчёта ЮФУ.")
    from collections import defaultdict
    goals = {(name, material) for _, _, name, material, _ in trial.goals()}
    groups = defaultdict(list)
    for r in records.values():
        if (r[9] == trial.sheet and r[3] == trial.year and (r[0], r[5]) in goals
                and (r[4] == trial.base or r[4].startswith(trial.base + "+"))):
            groups[r[0], r[5], r[4]].append(r)
    missing = defaultdict(list)
    for (name, material, variant), rows in groups.items():
        if sc.replicate_values(rows)[2] == "Только среднее n1":
            r = rows[0]
            if r[2] and r[2] != "Уточнить":
                missing[name, material, r[2]].append((variant, r[1], r[10], r[11]))
    return dict(missing)


def request_fields(digest, trial, key, rows):
    name, material, unit = key
    variants = [r[0] for r in rows]
    return dict(project=f"Уточнение {trial.base} · {trial.sheet} · {trial.year}",
                goal="Сверить первичные значения n1–n3 с ранее переданными средними",
                indicator=name, unit=unit, axes="Обработка", variants="\n".join(variants),
                control=trial.base if trial.base in variants else "",
                environment=f"{trial.sheet} · {trial.year} · {material}",
                questions=("Пришлите результаты по исходным шифрам n1–n3 и номер протокола. "
                           "Новый опыт не требуется. Архив " + digest + ". "
                           + ", ".join(f"{r[0]} — {r[2]}" for r in rows)),
                plots=3, parallels=1)


class RepeatRequest(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.window = parent.desktop
        self.setWindowTitle("Уточнение повторностей · проверка перед выдачей")
        self.resize(990, 455)
        layout = QVBoxLayout(self)
        self.key = parent.gap.currentData()
        rows = parent.missing[self.key]
        self.fields = request_fields(parent.archive.currentData(), parent.trial.currentData(), self.key, rows)
        info = QLabel(self.fields["environment"] + " · " + " · ".join(self.key[::2]))
        info.setTextFormat(Qt.PlainText)
        layout.addWidget(info)
        table = grid("Недостающие повторности", ("Вариант", "Среднее n1", "Ячейка", "Книга", "Запросить"))
        for row in rows:
            item(table, (*row, "n1, n2, n3"))
        table.resizeColumnToContents(3)
        layout.addWidget(table)
        self.note = QLabel(f"Нужно {len(rows)*3} исходных значений. Сначала проверьте ССР. "
                           "Поиск сохранится в открытой базе. Выдача XLSX требует подтверждения.")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.check = QPushButton("Проверить ССР")
        self.issue = QPushButton("Подготовить задание ODSES…")
        self.issue.setEnabled(False)
        if parent.preview:
            self.check.setEnabled(False)
            self.note.setText("Учебный просмотр. Для выдачи откройте паспорт из главного меню и проверьте ССР.")
        self.check.clicked.connect(lambda: self.window.guard(self.search))
        self.issue.clicked.connect(lambda: self.window.guard(self.prepare))
        layout.addWidget(self.check)
        layout.addWidget(self.issue)
        if not parent.preview:
            review = QPushButton("Сверить возврат и пересчитать модели…")
            review.clicked.connect(lambda: self.window.guard(self.review))
            layout.addWidget(review)

    def review(self):
        from .soil_revision_dialog import Revision
        dialog = Revision(self)
        if dialog.exec() == QDialog.Accepted:
            self.note.setText("Сохранена выборка " + dialog.saved + ". Исходная ведомость и экспертный вывод сохранены.")
            self.parent().analyze(False, dialog.saved)

    def search(self):
        from . import odses_profiles as profiles
        profile = profiles.custom_profile(self.fields["axes"], self.fields["environment"], None)
        self.uid, matches = profiles.search(self.window.path, profile, self.fields["indicator"], primary_only=True)
        self.check.setEnabled(False)
        self.issue.setEnabled(True)
        self.note.setText(f"Первичных строк в поиске ССР — {len(matches)}. "
                          "Сверьте условия, шифры и протокол. Для уточнения укажите автора, исполнителя и методику.")
        if matches:
            table = grid("Результаты поиска ССР", ("Совпадение", "Код", "Вариант", "Класс", "Показатель",
                                                   "Значение", "Ед.", "Условия"))
            for row in matches:
                item(table, row[:8])
            self.layout().insertWidget(2, table)

    def prepare(self):
        from . import odses_dialog
        result = odses_dialog.issue_request(self.window, self.uid, initial=self.fields, clarification=True)
        if result:
            self.issue.setEnabled(False)
            self.note.setText(f"Сохранено задание {result}. Возврат примите в этой же базе через «Обмен».")


def passport(records, trial):
    if not options.report_trial(trial):
        raise ValueError("Опыт не входит в разделы 3.1 и 3.2.")
    selected, pages = sc.compare(records, trial, trial.goals()[0][0])
    summary, details = pages[1][2], pages[2][2]
    extra, recovery = soil_recovery.estimate(records, trial, summary, False)
    selected.update(extra)
    overview = []
    for variant, *_ in summary:
        for r in details:
            if r[0] == variant and r[1] != trial.goals()[1][0]:
                overview.append((variant, r[1], r[2], r[3], r[4], r[5], r[6], r[7], None, r[13]))
        for r in recovery[2]:
            if r[0] == variant:
                delta = r[7] - r[6] if None not in r[6:8] else None
                overview.append((*r[:5], r[6], r[7], delta, r[5], r[11] or r[12]))
    sources = [(r[4], r[0], r[5], r[1], r[2], r[6], r[7], r[8], r[10], r[9], r[11], r[12])
               for r in selected.values()]
    return [("Состояние", ("Вариант", "Критерий", "Показатель", "Материал", "Ед.", "Фон",
            "Обработка", "Δ к фону", "Контроль К", "Повторности / близость к К"), overview),
            pages[1], options.ranking(trial, summary, details), pages[2], recovery,
            ("Источники", ("Вариант", "Показатель", "Материал", "Значение", "Ед.", "Номер",
             "Вид записи", "Единица опыта", "Ячейка", "Лист", "Книга", "Замечание"), sources)]


class Experiments(QDialog):
    def __init__(self, parent, *, preview=False):
        super().__init__(parent)
        self.preview = preview
        self.path = parent.path
        self.desktop = parent if hasattr(parent, "guard") else parent.parent()
        self.setWindowTitle("Паспорта опытов Ф1 и Ф2 · ЮФУ")
        self.resize(1230, 680)
        layout = QVBoxLayout(self)
        self.archive, self.trial = QComboBox(), QComboBox()
        if not preview:
            button = QPushButton("Открыть папку опыта")
            button.clicked.connect(lambda: self.desktop.guard(self.open_files))
            layout.addWidget(button)
        self.status, self.tabs = QLabel(), QTabWidget()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        for widget in (self.archive, self.trial, self.status, self.tabs):
            layout.addWidget(widget)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.gap = QComboBox()
        self.gap.setAccessibleName("Средние, требующие первичных данных")
        self.request = QPushButton("Запросить повторности…")
        self.request.clicked.connect(lambda: RepeatRequest(self).exec())
        self.graph = QPushButton("Граф гипотез")
        self.selection = QPushButton("Выборка по опыту…")
        self.graph.clicked.connect(lambda: self.desktop.guard(lambda: self.analyze(True)))
        self.selection.clicked.connect(lambda: self.desktop.guard(lambda: self.analyze(False)))
        for widget in (self.graph, self.selection, self.gap, self.request):
            bar.addWidget(widget)
        self.archive.setAccessibleName("Редакция архива")
        self.trial.setAccessibleName("Опыт, год, материал и загрязнитель")
        for digest, name in options.archives(self.path):
            self.archive.addItem(f"{name} · {digest[:12]}", digest)
        self.archive.currentIndexChanged.connect(self.load)
        self.trial.currentIndexChanged.connect(self.show_trial)
        self.load()

    def open_files(self):
        trial = self.trial.currentData()
        if not trial:
            raise ValueError("Выберите опыт ЮФУ.")
        self.desktop.project_files(files.project(self.path, files.experiment(trial.sheet, trial.year)))

    def analyze(self, graph, focus=None):
        from .sfedu_dialog import ArchiveDialog
        from .sfedu_analysis_dialog import AnalysisDialog
        archive = ArchiveDialog(self.desktop, self, digest=self.archive.currentData())
        try:
            dialog = AnalysisDialog(archive)
            dialog.select_trial(self.trial.currentData(), graph)
            if focus:
                dialog.reload(focus)
            if dialog.exec() == QDialog.Accepted:
                archive.exec()
        finally:
            archive.deleteLater()

    def load(self):
        with QSignalBlocker(self.trial):
            self.trial.clear()
            self.clear()
            if not self.archive.currentData():
                self.status.setText("Загрузите ведомость ЮФУ от 28.12.2026.")
                return
            try:
                self.data, self.records = options.load(self.path, self.archive.currentData())
            except (ValueError, Error, OSError) as exc:
                self.status.setText(str(exc))
                return
            for t in sc.trials(self.records):
                if options.report_trial(t):
                    self.trial.addItem(f"{t.base} · {options.REPORT[t.sheet][1]} · {t.year} · "
                                       f"{t.material} · {t.pollutant}, {t.unit}", t)
        self.show_trial()

    def clear(self):
        self.missing = {}
        self.gap.clear()
        for button in (self.graph, self.selection, self.request):
            button.setEnabled(False)
        while self.tabs.count():
            widget = self.tabs.widget(0)
            self.tabs.removeTab(0)
            widget.deleteLater()

    def show_trial(self):
        self.clear()
        trial = self.trial.currentData()
        if not trial:
            self.status.setText("Нет данных по опытам отчёта.")
            return
        try:
            pages = passport(self.records, trial)
            self.missing = missing_repeats(self.records, trial)
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.graph.setEnabled(True)
        self.selection.setEnabled(True)
        for key in self.missing:
            self.gap.addItem(" · ".join(key), key)
        if not self.missing:
            self.gap.addItem("Нет одиночных средних по целям")
        self.request.setEnabled(bool(self.missing))
        self.status.setText("Приоритет — снижение нагрузки. Δ — разность средних с одновременным фоном. "
                            "Близость к К описывает средние. Это не прогноз на дату. "
                            "При сравнении кандидат уступает, если другой не хуже по всем трём целям "
                            "и лучше хотя бы по одной." if pages[2][2] else
                            "Нет кандидатов по снижению нагрузки. См. основания во вкладке «Варианты». "
                            "Δ — разность средних с одновременным фоном.")
        for title, headers, rows in pages:
            if not rows:
                continue
            table = grid(title, headers)
            self.tabs.addTab(table, title)
            for row in rows:
                item(table, [f"{v:.7g}" if isinstance(v, float) else v for v in row])
            for col in range(table.columnCount()):
                table.resizeColumnToContents(col)
