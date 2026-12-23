"""Состав исследования и архив выпусков ЮФУ."""
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QPlainTextEdit, QTabWidget, QVBoxLayout, QWidget)

from . import odses_team, research_changes, research_release as release, workspace_pair as pair


def receive(window, raw, guided):
    data = release.unpack(raw)
    box = QMessageBox(window)
    box.setTextFormat(Qt.PlainText)
    box.setWindowTitle("Выпуск исследования ЮФУ")
    box.setText(data["fields"][release.FIELDS[0]] + " · " + data["id"])
    lines = []
    with closing(pair.connect(window.path, True)) as db:
        known = db.execute("SELECT digest FROM research_release WHERE id=?", (data["id"],)).fetchone()
        if known and known[0] != pair.digest(raw):
            raise ValueError("Этот выпуск уже есть в архиве с другим содержимым.")
        for item in data["items"]:
            doc = item["receipt"]
            uid = doc["result:order"]["id"].removeprefix("urn:uuid:")
            facts = {str(i): [r["result:actual"], r["reason"]] for i, r in enumerate(doc["result:conditions"], 1)}
            rows = [dict(key=r["result:row"]["id"].removeprefix("urn:uuid:"),
                         value=pair.dumps(r["value"]), note=r["reason"]) for r in doc["observations"]]
            lines.append(item["filename"] + " · " + odses_team.preview(db, uid, item["plan"], facts, rows))
    box.setInformativeText(("Уже в архиве." if known else "Новый выпуск.") +
                           "\nАвторство требует проверки. Рабочие измерения останутся без изменений.\n" +
                           "\n".join(lines))
    box.setDetailedText("\n".join(f"{k} · {v}" for k, v in data["fields"].items()))
    if known or not guided:
        box.exec()
        return
    save = box.addButton("Принять в архив", QMessageBox.AcceptRole)
    box.setDefaultButton(box.addButton("Отмена", QMessageBox.RejectRole))
    box.exec()
    if box.clickedButton() is save:
        release.accept(window.path, raw)
        window.status.setText("В архиве исследований · " + data["id"])


def show(window):
    window.require_db()
    dialog = QDialog(window)
    dialog.resize(940, 720)
    dialog.setWindowTitle("Исследования ЮФУ")
    layout = QVBoxLayout(dialog)
    previous = QComboBox()
    previous.setAccessibleName("Архив и предыдущий выпуск")
    previous.addItem("Новое исследование")
    layout.addWidget(previous)
    export = QPushButton("Сохранить выбранный выпуск из архива…")
    layout.addWidget(export)
    restore = QPushButton("Проверить возвраты и заполнить по выпуску…")
    layout.addWidget(restore)
    tabs = QTabWidget()
    layout.addWidget(tabs)
    experiments = QListWidget()
    experiments.setAccessibleName("Квитанции с выводами")
    tabs.addTab(experiments, "Выберите опыты")
    with closing(pair.connect(window.path, True)) as db:
        for uid, title, recorded in db.execute("SELECT id,title,recorded FROM research_release ORDER BY recorded DESC"):
            previous.addItem(f"{recorded[:19]} · {title} · {uid}", uid)
        for digest, version, name, project, indicator, outcome, reason, author in db.execute("""
            SELECT receipt,version,filename,json_extract(plan,'$.project'),json_extract(plan,'$.indicator'),
                   outcome,explanation,author FROM odses_conclusion c JOIN odses_receipt r ON r.digest=c.receipt
            JOIN odses_order o ON o.id=r.order_id
            WHERE version=(SELECT max(version) FROM odses_conclusion WHERE receipt=c.receipt)
            ORDER BY recorded DESC"""):
            item = QListWidgetItem(f"{project} · {indicator} · {name} · v{version} · {author}\n"
                                   f"{outcome} · {reason}\n{digest}", experiments)
            item.setData(Qt.UserRole, (digest, version))
            item.setCheckState(Qt.Unchecked)
    if not experiments.count():
        tabs.setTabText(0, "Сначала запишите вывод по квитанции")
    fields = {}
    application = QCheckBox("Включить применение по задаче 3.4")
    for title, labels in (("Паспорт и синтез", release.FIELDS), ("Задача 3.4", release.APPLICATION)):
        page = QWidget()
        form = QFormLayout(page)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        if labels == release.APPLICATION:
            form.addRow(application)
            form.addRow(QLabel("При отсутствии подтверждения укажите, чего не хватает для проверки."))
        for label in labels:
            field = QLineEdit()
            field.setAccessibleName(label)
            fields[label] = field
            form.addRow(label, field)
        tabs.addTab(page, title)
    layout.addWidget(QLabel("Только для внутреннего обмена. В выпуск войдут исходные книги целиком."))
    publish = QPushButton("Зафиксировать выпуск и сохранить HTML…")
    layout.addWidget(publish)

    def review(title, text, action):
        box = QDialog(dialog)
        box.setWindowTitle(title)
        box.resize(860, 620)
        panel = QVBoxLayout(box)
        preview = QPlainTextEdit()
        preview.setReadOnly(True)
        preview.setAccessibleName(title)
        preview.setPlainText(text)
        panel.addWidget(preview)
        back = QPushButton("Вернуться")
        back.clicked.connect(box.reject)
        panel.addWidget(back)
        confirm = QPushButton(action)
        confirm.clicked.connect(box.accept)
        panel.addWidget(confirm)
        return box.exec() == QDialog.Accepted

    def restore_fields():
        with closing(pair.connect(window.path, True)) as db:
            _, old = release.archive(db, previous.currentData())
            issues = research_changes.pending(db, old)
        text = (issues or "Исходные строки выпуска согласованы.") + (
            "\n\nЗаменить поля и отметки в форме данными выпуска? Будут отмечены доступные "
            "квитанции с последними выводами. После сверки выберите исправленные книги вручную.")
        if not review("Рабочие возвраты", text, "Заполнить по выпуску"):
            return
        for label, field in fields.items():
            field.setText(old["fields"].get(label, ""))
        application.setChecked(release.APPLICATION[0] in old["fields"])
        digests = {item["receipt"]["sources"][0]["sha256"] for item in old["items"]}
        for i in range(experiments.count()):
            item = experiments.item(i)
            item.setCheckState(Qt.Checked if item.data(Qt.UserRole)[0] in digests else Qt.Unchecked)
        tabs.setCurrentIndex(0)

    def save(archived):
        reviewed = None
        with closing(pair.connect(window.path, True)) as db:
            if archived:
                uid = previous.currentData()
                raw, _ = release.archive(db, uid)
            else:
                selected = [experiments.item(i).data(Qt.UserRole) for i in range(experiments.count())
                            if experiments.item(i).checkState() == Qt.Checked]
                labels = release.FIELDS + (release.APPLICATION if application.isChecked() else ())
                values = {k: fields[k].text().strip() for k in labels}
                if not selected or not all(values.values()):
                    raise ValueError("Выберите выводы и заполните поля паспорта и включённых разделов.")
                if previous.currentData():
                    db.execute("BEGIN")
                    _, old = release.archive(db, previous.currentData())
                    project = release.prepare(db, window.path, values, selected, previous.currentData())
                    reviewed = release.revision_token(project)
                    changes = research_changes.describe(old, project)
        if reviewed and not review("Проверка новой редакции",
                changes + "\n\nПроверьте синтез и ограничения. Текст автора сохраняется без автоматических правок.",
                "Согласовать новую редакцию"):
            return
        folder = QFileDialog.getExistingDirectory(dialog, "Папка для внутреннего выпуска")
        if not folder:
            return
        if not archived:
            uid, raw = release.publish(window.path, values, selected, previous.currentData(), reviewed=reviewed)
            previous.addItem(values[release.FIELDS[0]] + " · " + uid, uid)
            previous.setCurrentIndex(previous.count()-1)
        path = Path(folder) / (uid + ".html")
        with path.open("xb") as stream:
            stream.write(raw)
        window.status.setText(f"Выпуск сохранён · {path}")
        dialog.accept()

    export.setEnabled(False)
    restore.setEnabled(False)
    restore.clicked.connect(lambda: window.guard(restore_fields))
    previous.currentIndexChanged.connect(lambda index: restore.setEnabled(index > 0))
    previous.currentIndexChanged.connect(lambda index: export.setEnabled(index > 0))
    export.clicked.connect(lambda: window.guard(lambda: save(True)))
    publish.clicked.connect(lambda: window.guard(lambda: save(False)))
    dialog.exec()
