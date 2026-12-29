"""Выдача подзаданий и согласование версий без изменения первичных строк."""
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QFileDialog, QFormLayout,
                               QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from . import odses_exchange as exchange, odses_team as team, odses_transfer as transfer, workspace_pair as pair
from .odses_dialog import selected_id
from . import project_files as files


def export_return(window):
    digest = selected_id(window)
    if QMessageBox.question(window, "Внутренний обмен",
            "В HTML войдут исходная книга целиком, участники и все строки. Сохранить для передачи?") != QMessageBox.Yes:
        return
    folder = QFileDialog.getExistingDirectory(window, "Папка для HTML возврата", str(files.receipt(window.path, digest).parent))
    if folder:
        data = transfer.export(window.path, digest)
        path = files.version(Path(folder) / (digest + ".html"))
        with path.open("xb") as stream:
            stream.write(data)
        window.status.setText(f"Возврат для переноса · {path}")


def import_card(window, path, guided):
    window.require_db()
    raw = path.read_bytes()
    from . import portable_html, research_dialog
    if portable_html.read_package(raw).get("lab:transfer", {}).get("kind") == "research":
        return research_dialog.receive(window, raw, guided)
    data, filename, _, facts, rows = transfer.unpack(raw)
    plan = data["plan"]
    with closing(pair.connect(window.path, True)) as db:
        summary = team.preview(db, data["order"], plan, facts, rows) if rows else "Без результатов."
    info = QMessageBox(window)
    info.setTextFormat(Qt.PlainText)
    info.setWindowTitle("Проверка HTML ODSES")
    info.setText(("Возврат" if rows else "Задание") + " · " + plan["project"])
    info.setInformativeText(f"{filename}\n{plan['executor']} · {plan['indicator']} · {plan['unit']}\n"
                            f"Строк задания · {len(exchange.plan_rows(data['order'], plan))}\n"
                            f"{summary}\nАвторство требует проверки. Записи в базу пока не было.")
    labels = {r[0]: r[1] for r in exchange.plan_rows(data["order"], plan)}
    info.setDetailedText("\n".join(f"{labels[r['key']]} · {r['value'] if r['value'] != 'null' else 'Пропуск'}"
                                   f" · {r['note'] or ''}" for r in rows) or plan["variants"])
    if not guided:
        info.exec()
        return
    accept = info.addButton("Принять в базу", QMessageBox.AcceptRole)
    info.setDefaultButton(info.addButton("Вернуться", QMessageBox.RejectRole))
    info.exec()
    if info.clickedButton() is accept:
        key = transfer.accept(window.path, path, pair.digest(raw))
        window.browse(exchange.RETURNS if rows else exchange.ORDERS)
        if rows:
            window.select_scope(key)
        else:
            window.query.setText(key)
        window.status.setText("Принят HTML · " + key)
        try:
            files.collect(window.path, data["order"])
        except (ValueError, OSError) as exc:
            QMessageBox.warning(window, "Принято в базу", f"Копия не создана. {exc}")


def show(window):
    root = selected_id(window)
    with closing(pair.connect(window.path, True)) as db:
        root = team.order(db, root).get("assignment", {}).get("root", root)
        if not db.execute("SELECT 1 FROM odses_order WHERE id=?", (root,)).fetchone():
            raise ValueError("Для общей сверки нужен HTML общего задания. Подзадание можно заполнить отдельно.")
        states = team.state(db, root)
        plan = team.order(db, root)
        people = team.participants(db)
        deliveries = {}
        for digest, stamp, filename in db.execute("""SELECT d.receipt,d.received,d.filename FROM odses_delivery d
                JOIN odses_receipt r ON r.digest=d.receipt JOIN odses_order o ON o.id=r.order_id
                WHERE o.id=? OR json_extract(o.plan,'$.assignment.root')=? ORDER BY d.received""", (root, root)):
            deliveries.setdefault(digest, []).append(f"Получено {stamp} · {filename}")
    dialog = QDialog(window)
    dialog.setWindowTitle("Участники и сверка · " + root)
    dialog.resize(870, 680)
    layout = QVBoxLayout(dialog)
    hint = QLabel(f"{plan['indicator']} · {plan['unit']}. Отметьте строки для выдачи или выберите строку для сверки.")
    hint.setTextFormat(Qt.PlainText)
    hint.setWordWrap(True)
    layout.addWidget(hint)
    grid = QTableWidget(len(states), 4)
    grid.setHorizontalHeaderLabels(["Вариант / проба / параллель", "Назначено", "Состояние", "Значение"])
    grid.setSelectionBehavior(QAbstractItemView.SelectRows)
    grid.setSelectionMode(QAbstractItemView.SingleSelection)
    grid.setEditTriggers(QAbstractItemView.NoEditTriggers)
    keys = list(states)
    for i, item in enumerate(states.values()):
        _, variant, _, sample, parallel = item["row"]
        selected = item["selected"]
        status = "Нет ответа" if not item["versions"] else "Расхождение"
        value = ""
        if selected:
            status = "Согласовано" if item["history"] else "Получено"
            v = item["versions"][selected][0]
            value = str(v["value"]) if v["value"] is not None else "Пропуск · " + v["note"]
        names = ", ".join(a[0] for a in item["assigned"])
        for j, text in enumerate((f"{variant} / {sample} / {parallel}", names, status, value)):
            cell = QTableWidgetItem(text)
            if j == 0:
                cell.setCheckState(Qt.Unchecked)
            grid.setItem(i, j, cell)
    grid.resizeColumnsToContents()
    layout.addWidget(grid)
    details = QPlainTextEdit()
    details.setReadOnly(True)
    details.setAccessibleName("Источники и решения")
    layout.addWidget(details)
    form = QFormLayout()
    layout.addLayout(form)
    actor = QComboBox()
    actor.addItem("Новый участник")
    for uid, name in people.items():
        actor.addItem(name + " · " + uid, uid)
    form.addRow("Исполнитель или автор решения", actor)
    name, person, role = QLineEdit(), QLineEdit(), QLineEdit("Исполнитель")
    person.setPlaceholderText("Укажите известный UUIDv7 или оставьте пустым для нового участника")
    form.addRow("ФИО", name)
    form.addRow("UUIDv7", person)
    form.addRow("Роль в задании", role)
    issue = QPushButton("Выдать отмеченные строки в XLSX…")
    form.addRow(issue)
    choice, reason = QComboBox(), QLineEdit()
    form.addRow("Версия для согласования", choice)
    form.addRow("Основание решения", reason)
    save = QPushButton("Записать решение по выбранной строке")
    form.addRow(save)

    def select_person():
        uid = actor.currentData()
        name.setText(people.get(uid, ""))
        person.setText(uid or "")
        for field in (name, person):
            field.setReadOnly(bool(uid))

    def select_row(i, *_):
        if i < 0:
            return
        item = states[keys[i]]
        lines = [f"Выдано {stamp} · {actor} · {role} · {uid}\nЗадание {book}"
                 for actor, role, uid, stamp, book in item["assigned"]]
        choice.clear()
        reason.clear()
        for token in item["candidates"]:
            for v in item["versions"][token]:
                part = v["assignment"] or {}
                conditions = []
                for n, label in enumerate(plan["environment"].splitlines(), 1):
                    actual, note = v["facts"][str(n)]
                    conditions.append(f"{label} → {actual if actual is not None else 'Пропуск'} {note or ''}")
                lines.append(f"{token[:12]} · {v['value'] if v['value'] is not None else 'Пропуск'} · "
                             f"{v['note'] or ''} · {v['name']} {part.get('role','')} {part.get('person','')}\n"
                             f"{v['filename']} · {exchange.REACTION}!{v['cell']} · {v['received']}\n"
                             f"{' / '.join(conditions)}\nКвитанция {v['receipt']}")
                lines.extend(deliveries.get(v["receipt"], []))
            choice.addItem(f"{token[:12]} · {v['value'] if v['value'] is not None else 'Пропуск'} · {v['name']}", token)
        for _, _, chosen, author, explanation, stamp, _, uid in item["history"]:
            lines.append(f"{stamp} · {author} · {uid} → {chosen[:12]} · {explanation}")
        details.setPlainText("\n\n".join(lines) or "Ожидается возврат.")
        choice.setCurrentIndex(-1)
        save.setEnabled(choice.count() > 1)

    def assign():
        checked = {k for i, k in enumerate(keys) if grid.item(i, 0).checkState() == Qt.Checked}
        folder = QFileDialog.getExistingDirectory(dialog, "Папка для подзадания", str(files.order_folder(window.path, root) / files.STEPS[2]))
        if folder:
            target = team.assign(window.path, root, checked, name.text(), person.text() or pair.uuid7(),
                                 role.text(), Path(folder))
            dialog.accept()
            window.refresh()
            window.status.setText(f"Подзадание сохранено · {target}")
            files.collect_after_issue(window, target)

    def resolve():
        key = keys[grid.currentRow()]
        team.resolve(window.path, root, key, states[key], choice.currentData(),
                     name.text(), person.text() or pair.uuid7(), reason.text())
        dialog.accept()
        window.status.setText("Версия выбрана. Все поступления сохранены.")

    actor.currentIndexChanged.connect(select_person)
    grid.currentCellChanged.connect(select_row)
    issue.clicked.connect(lambda: window.guard(assign))
    save.clicked.connect(lambda: window.guard(resolve))
    grid.setCurrentCell(0, 0)
    dialog.exec()
