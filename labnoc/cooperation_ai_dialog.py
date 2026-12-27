"""Ручная проверка внешних предложений без сетевых вызовов."""
from contextlib import closing
from pathlib import Path
import json
import sqlite3

from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                               QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout)
from . import education, cooperation, cooperation_ai as ai, cooperation_dialog as ui, workspace_pair as pair


def source_text(row):
    return "\n".join(f"{lab} · {uid}" for lab, uid in row["sources"])


def exercise():
    from .cooperation_dialog import f2_card
    metric = "ДДТ в семенах"
    a = f2_card()
    b = dict(a, uuid="0151c219-72f6-50ea-8fa9-3cbf67216baf", entity="Учебный анализ семян",
             environment="Семена горчицы", description="Можем принять пробы после согласования метода.",
             parameters=[metric])
    docs = [dict(publisher="Учебная группа А", experiments=[a], profile={"needs": [metric]}),
            dict(publisher="Учебная группа Б", experiments=[b],
                 profile={"offers": [metric], "equipment": ["Газовый хроматограф · пример"]})]
    proposal = dict(sources=list(ai.sources(docs)), indicator=metric,
                    hypothesis="В варианте с обработкой содержание ДДТ в семенах ниже, чем на фоне Ф2.",
                    plan="Сравнить независимые делянки двух вариантов при одинаковой зрелости семян. "
                         "Согласовать повторность и критерий различия до измерений.",
                    questions="Уточнить метод, предел обнаружения, массу и срок передачи пробы.",
                    letter="Коллеги, готовы ли вы провести независимое исследование семян?")
    return docs, json.dumps(dict(schema="labnoc.proposals/1", proposals=[proposal]), ensure_ascii=False, indent=2)


def show(parent, mode="packet", initial=None, *, training=None):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Научная кооперация · Проверка предложений")
    layout = QVBoxLayout(dialog)
    instructions = ui.label(
        "1. Выберите публичные CHM или JSON участников. Проверяйте свободный текст и разрешение "
        "на передачу данных. Программа не отправляет их в сеть.\n"
        "2. Передайте чату один файл .ai.md целиком. Если чат не начал анализ, напишите "
        "«Выполни задание из файла».\n"
        "3. Для импорта выберите те же каталоги, вставьте JSON из ответа и проверьте источники. "
        "Ответ ИИ не подтверждает возможность анализа и не заменяет согласование.")
    layout.addWidget(instructions)
    docs = []
    top = QHBoxLayout()
    layout.addLayout(top)
    choose = QPushButton("Выбрать каталоги…")
    save = QPushButton("Сохранить для ИИ…")
    export = QPushButton("Сопоставить предложения")
    for button in (choose, save, export):
        top.addWidget(button)
    view = QPlainTextEdit()
    view.setReadOnly(True)
    layout.addWidget(view, 2)
    reply = QPlainTextEdit()
    reply.setPlaceholderText("Вставьте JSON или ответ чата с одним блоком JSON. Можно открыть файл.")
    reply.setMaximumHeight(100)
    layout.addWidget(reply)
    row = QHBoxLayout()
    layout.addLayout(row)
    file_button = QPushButton("Открыть ответ…")
    check = QPushButton("Проверить JSON")
    choices = QComboBox()
    choices.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    row.addWidget(file_button)
    row.addWidget(check)
    row.addWidget(choices, 1)
    status = ui.label("Начните с выбора каталогов.")
    layout.addWidget(status)
    bottom = QHBoxLayout()
    layout.addLayout(bottom)
    graph = QPushButton("Создать гипотезу…")
    take = QPushButton("Взять в работу…")
    close = QPushButton("Закрыть")
    for button in (graph, take, close):
        bottom.addWidget(button)
        button.setAutoDefault(False)

    def guard(fn):
        def run():
            try:
                fn()
            except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
                status.setText(str(exc))
        return run

    def reset():
        if choices.count():
            view.clear()
            status.setText("Ответ изменён. Повторите проверку.")
        choices.clear()
        graph.setEnabled(False)
        take.setEnabled(False)

    def show_docs():
        reset()
        save.setEnabled(bool(docs))
        export.setEnabled(bool(docs))
        view.setPlainText((ai.comparison(docs) if mode == "compare" else ai.packet(docs)) if docs else "")
        if docs:
            status.setText(f"Каталогов · {len(docs)}. Проверьте перечень и текст перед передачей.")

    def load_docs():
        paths, _ = QFileDialog.getOpenFileNames(dialog, "Публичные каталоги", str(directory) if training else "", "ЛабНОЦ (*.json *.chm)")
        if not paths:
            return
        if training and {Path(name).resolve() for name in paths} != set(examples):
            raise ValueError("Выберите вместе учебные каталоги A и B из папки 07_ai.")
        docs.clear()
        show_docs()
        if len(paths) > 30:
            raise ValueError("Выберите до 30 каталогов за один раз.")
        batch = []
        size = 0
        for path in paths:
            doc = cooperation.read_catalog(Path(path))
            size += len(ai.packet([doc]).encode("utf-8"))
            if size > 8 * 1024 * 1024:
                raise ValueError("Выберите меньше карточек. Суммарный размер превышает 8 МБ.")
            batch.append(doc)
        ai.sources(batch)
        docs.extend(batch)
        show_docs()

    def save_packet():
        preview = ai.packet(docs)
        if training:
            name, _ = QFileDialog.getSaveFileName(dialog, "Задание для ИИ",
                str(education.target(directory, "Ф2", ".ai.md")), "Markdown (*.md)")
            if not name:
                return
            target = Path(name)
            with target.open("xb") as f:
                f.write(preview.encode("utf8"))
            folder_button.setProperty("file", str(target))
            view.setPlainText(preview)
            status.setText(f"Файл для чата сохранён · {target}. Нажмите «Учебный ответ ИИ».")
            file_button.setEnabled(True)
            save.setEnabled(False)
            return
        if view.toPlainText() != preview:
            reset()
            view.setPlainText(preview)
            status.setText("Проверьте текст. Нажмите «Сохранить для ИИ…» повторно.")
            return
        name, _ = QFileDialog.getSaveFileName(dialog, "Публичные материалы", "ЛабНОЦ.ai.md", "Markdown (*.md)")
        if name:
            with Path(name).open("x", encoding="utf-8") as f:
                f.write(preview)
            status.setText("Готово · " + name)

    def load_answer():
        if training:
            name, _ = QFileDialog.getOpenFileName(dialog, "Учебный ответ", str(answer_path), "JSON (*.json)")
            if not name:
                return
            if Path(name).stat().st_size != len(example.encode("utf8")) or Path(name).read_bytes() != example.encode("utf8"):
                raise ValueError(f"Выберите учебный ответ {answer_path.name} для текущего задания.")
            reply.setPlainText(example)
            check.setEnabled(True)
            status.setText("Это имитация ответа. Нажмите «Проверить JSON» и сверьте показатель и UUID.")
            return
        name, _ = QFileDialog.getOpenFileName(dialog, "Ответ ИИ", "", "Ответ (*.json *.txt)")
        if name:
            reply.clear()
            with Path(name).open(encoding="utf-8-sig") as f:
                text = f.read(100001)
            if len(text) > 100000:
                raise ValueError("Ответ слишком длинный.")
            reply.setPlainText(text)
            validate()

    def validate():
        reset()
        if not docs:
            raise ValueError("Для сверки UUID укажите исходные каталоги.")
        rows = ai.proposals(reply.toPlainText(), docs)
        for i, proposal in enumerate(rows, 1):
            choices.addItem(f"{i} · {proposal['indicator']}", proposal)
        status.setText(f"Проверено предложений · {len(rows)}. Сверены только источники и показатель.")
        if training:
            status.setText("Прочитайте план. Нажмите «Создать гипотезу…» и укажите автора «Учебный пример».")

    def selected():
        proposal = choices.currentData()
        graph.setEnabled(bool(proposal))
        take.setEnabled(bool(proposal))
        if proposal:
            view.setPlainText(source_text(proposal) + "\n\n" + "\n\n".join(
                f"{title}\n{proposal[key]}" for title, key in [
                    ("Гипотеза", "hypothesis"), ("План", "plan"), ("Вопросы", "questions"), ("Письмо", "letter")]))
            view.verticalScrollBar().setValue(0)

    def accept():
        proposal = choices.currentData()
        doc, card = ai.sources(docs)[tuple(proposal["sources"][0])]
        if card["uuid"] == ui.f2_card(True)["uuid"]:
            raise ValueError("Учебный запрос открывайте через тренажёр.")
        card = dict(card, hypothesis=proposal["hypothesis"],
                    description=(card.get("description") or "") + "\nПроект ИИ · " + proposal["plan"] +
                    "\nСогласовать · " + proposal["questions"] + "\n" + source_text(proposal))
        ui.receive(parent, proposal=(doc, card, proposal["indicator"]))

    def compare():
        reset()
        view.setPlainText(ai.comparison(docs))
        status.setText("Сравнение по точным названиям. Возможности приборов и условия подтвердите у коллег.")

        if training:
            save.setEnabled(True)
            export.setEnabled(False)
            status.setText("А ищет партнёра, Б предлагает анализ. Проверьте совпадение и нажмите «Сохранить для ИИ…».")

    def record():
        if not training:
            create(parent, dialog, choices.currentData(), status)
            return
        from . import sfedu_archive
        from .desktop import app_folder
        from .sfedu_dialog import ARCHIVE_NAME
        path = pair.discover(training / "graph")
        sfedu_archive.receive(path, app_folder() / "SFEDU" / ARCHIVE_NAME)
        if create(parent, dialog, choices.currentData(), status, training_path=path):
            dialog.accept()

    choose.clicked.connect(guard(load_docs))
    save.clicked.connect(guard(save_packet))
    export.clicked.connect(compare)
    reply.textChanged.connect(reset)
    file_button.clicked.connect(guard(load_answer))
    check.clicked.connect(guard(validate))
    choices.currentIndexChanged.connect(selected)
    graph.clicked.connect(guard(record))
    take.clicked.connect(guard(accept))
    close.clicked.connect(dialog.reject)
    if initial:
        docs.append(initial)
    if training:
        docs, example = exercise()
        directory = education.folder(parent, "ai", training)
        examples = []
        for letter, doc in zip("AB", docs):
            raw = cooperation.payload(doc["experiments"], publisher=doc["publisher"], profile=doc["profile"])
            examples.append(education.target(directory, letter, ".json", content=raw).resolve())
        answer_path = education.target(directory, "Ответ", ".json", content=example.encode("utf8"))
        folder_button = QPushButton("Папка этого шага")
        folder_button.clicked.connect(lambda: ui.reveal(dialog, Path(folder_button.property("file") or directory)))
        bottom.addWidget(folder_button)
    show_docs()
    if training:
        dialog.setWindowTitle("Полный маршрут Ф2 · этап 7 · Учебная гипотеза")
        instructions.setText("Почему измерений почвы недостаточно для вывода о семенах? Найдите партнёра для анализа. "
                             "Участники и ответ ИИ вымышлены. Файлы остаются в учебной папке. "
                             "Заключительный шаг сохранит только гипотезу, без доказательств.")
        view.setPlainText(ai.comparison(docs).split("\n", 2)[-1])
        choose.setText("Открыть карточки A и B…")
        take.hide()
        take.setDisabled(True)
        reply.setReadOnly(True)
        file_button.setText("Учебный ответ ИИ")
        close.setText("На первый экран")
        for button in (save, file_button, check):
            button.setEnabled(False)
        status.setText("Прочитайте возможности групп и нажмите «Сопоставить предложения».")
    if mode == "import":
        reply.setFocus()
    dialog.resize(930, 760)
    return dialog.exec() == QDialog.Accepted


def create(parent, dialog, proposal, status, *, training_path=None):
    from . import sfedu_analysis, sfedu_archive
    if training_path is None:
        parent.require_db()
    path = training_path or parent.path
    with closing(pair.connect(path, True)) as db:
        archives = db.execute("SELECT digest,name FROM sfedu_archive ORDER BY name").fetchall()
    if not archives:
        raise ValueError("Сначала примите архив через «Данные → Архив ЮФУ 2026…».")
    box = QDialog(dialog)
    box.setWindowTitle("Гипотеза для проверки · граф ЮФУ")
    form = QFormLayout(box)
    versions = QComboBox()
    for digest, name in archives:
        versions.addItem(name + " · " + digest[:12], digest)
    author = QLineEdit()
    if training_path:
        box.setWindowTitle("Учебный граф Ф2 · рабочая база не изменится")
        author.setPlaceholderText("Учебный пример")
    title = QPlainTextEdit(proposal["hypothesis"])
    plan = QPlainTextEdit(proposal["plan"] + "\n" + proposal["questions"])
    form.addRow("Редакция", versions)
    form.addRow("Кто проверил", author)
    form.addRow("Гипотеза", title)
    form.addRow("Условия проверки", plan)
    form.addRow(ui.label(source_text(proposal)))
    confirm = QPushButton("Сохранить в граф без доказательных связей")
    form.addRow(confirm)
    confirm.clicked.connect(box.accept)
    box.resize(720, 480)
    if box.exec() == QDialog.Accepted:
        data = sfedu_archive.read(path, versions.currentData())
        if not plan.toPlainText().strip():
            raise ValueError("Укажите условия проверки.")
        uid = sfedu_analysis.save(path, data, title.toPlainText(), author.text(),
                                  plan.toPlainText() + "\nПредложение ИИ · " + source_text(proposal))
        status.setText("В графе сохранена гипотеза для проверки · " + uid)
        return uid
