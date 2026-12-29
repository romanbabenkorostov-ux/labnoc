"""Подтверждение соответствия шифров при уточнении опыта."""
from contextlib import closing

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QLineEdit, QPushButton, QVBoxLayout

from . import sfedu_analysis as analysis, soil_revision as revision, workspace_pair as pair
from .sfedu_analysis_dialog import label
from .sfedu_dialog import grid, item


class Revision(QDialog):
    def __init__(self, request):
        super().__init__(request)
        parent = request.parent()
        self.path, self.data, self.records = parent.path, parent.data, parent.records
        self.fields = request.fields
        self.setWindowTitle("Уточнение выборки · исходная ведомость сохраняется")
        self.resize(1060, 620)
        layout = QVBoxLayout(self)
        self.receipts, self.samples = QComboBox(), QComboBox()
        with closing(pair.connect(self.path, True)) as db:
            self.nodes, _ = analysis.graph(db, self.data.digest)
            for uid, plan, (digest, filename, _, _) in revision.returns(db, self.fields):
                self.receipts.addItem(f"{plan['executor']} · {plan['method']} · {filename} · {digest[:12]}", (uid, digest))
        if not self.receipts.count():
            raise ValueError("Нет принятого возврата по этому запросу. Сначала примите исходную книгу задания через «Обмен».")
        keys = {(r[0], r[2]) for r in parent.missing[request.key]}
        for uid, node in self.nodes.items():
            if node.selection and any((r[4], r[10]) in keys and r[9] == parent.trial.currentData().sheet
                                      for r in analysis.snapshot(node).values()):
                self.samples.addItem(node.title + " · " + uid[-6:], uid)
        if not self.samples.count():
            raise ValueError("Сначала зафиксируйте выборку со средними по нужному показателю в этой редакции архива.")
        self.info = label()
        self.values = grid("Сверка", ("Вариант", "Ячейка", "Среднее ЮФУ", "n1", "n2", "n3", "Среднее", "Разность"))
        self.models = grid("Проверка моделей", ("Модель", "Показатель", "До", "После"))
        self.message = label()
        self.confirm = QCheckBox("По протоколу подтверждаю методику, соответствие делянок и сосудов n1–n3, проверку расхождений")
        self.author, self.reason = QLineEdit(), QLineEdit()
        self.author.setPlaceholderText("Автор сверки")
        self.reason.setPlaceholderText("Протокол, основание соответствия шифров и объяснение расхождений")
        self.save = QPushButton("Сохранить новую выборку и открыть для проверки")
        for w in (label(self.fields["environment"] + " · " + self.fields["indicator"] + ", " + self.fields["unit"]),
                  self.receipts, self.samples, self.info, self.values, self.models, self.message,
                  self.confirm, self.author, self.reason, self.save):
            layout.addWidget(w)
        self.save.clicked.connect(lambda: request.window.guard(self.commit))
        self.confirm.toggled.connect(self.save.setEnabled)
        for combo in (self.receipts, self.samples):
            combo.currentIndexChanged.connect(lambda: request.window.guard(self.refresh))
        self.refresh()

    def refresh(self):
        self.confirm.setChecked(False)
        self.save.setEnabled(False)
        self.confirm.setEnabled(False)
        self.reason.clear()
        self.values.clear()
        self.models.clear()
        self.info.clear()
        self.message.clear()
        old = self.nodes[self.samples.currentData()]
        with closing(pair.connect(self.path, True)) as db:
            result, lines, method, actual = revision.revise(db, self.records, analysis.snapshot(old),
                                                          self.fields, *self.receipts.currentData())
        self.checked = pair.dumps(list(result.items()))
        self.info.setText(f"Методика: {method}. Фактические условия: " +
                          " · ".join(str(s) for row in actual.values() for s in row if s))
        for row in lines:
            item(self.values, row)
        comparisons = revision.preview_models(self.path, self.data.digest, old, old._replace(selection=self.checked))
        for uid, *rest in comparisons:
            item(self.models, (uid[-8:], *rest))
        for col in range(3):
            self.models.resizeColumnToContents(col)
        self.message.setText(("Проверьте необходимость пересмотра вывода. Предыдущие модели сохраняются."
                              if comparisons else "Нет моделей этой выборки. После сохранения проверьте факторы и достаточность."))
        self.confirm.setEnabled(True)

    def commit(self):
        if not self.confirm.isChecked():
            raise ValueError("Подтвердите сверку протокола.")
        self.saved = revision.save(self.path, self.data, self.nodes[self.samples.currentData()], self.fields,
                                   *self.receipts.currentData(), self.checked, self.author.text(), self.reason.text())
        self.accept()
