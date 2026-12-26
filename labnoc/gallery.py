"""Действующие иллюстрации рабочей пары SQLite и KMZ."""
import json
import re
from collections import defaultdict
from contextlib import closing
from html import unescape
from pathlib import Path
from zipfile import ZipFile, BadZipFile

from PySide6.QtCore import Qt, QSaveFile, QIODevice
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QMessageBox, QPlainTextEdit,
                               QPushButton, QSizePolicy, QVBoxLayout)

from . import workspace_pair as pairs
from .experiment_store import normalize


def captions(content):
    result = {}
    for i, tag in enumerate(pairs.EMBEDDED.finditer(content), 1):
        after = content[tag.end():tag.end()+2048].decode("utf8", "ignore")
        text = unescape(re.sub("<[^>]+>", "", after.partition(">")[2].split("</p>", 1)[0])).strip()
        if re.match(r"^(?:рисунок|рис\.?|схема|фото|график)\s*№?\s*\d", text, re.I):
            result[i] = " ".join(text.split())[:400]
    return result


def catalog(path):
    groups = defaultdict(list)
    records = {}
    by_origin = defaultdict(list)
    with closing(pairs.connect(path, True)) as db:
        for uid, name, raw in db.execute(
                "SELECT id,filename,manifest FROM html_package WHERE filename!='labnoc-complete.html' "
                "AND json_extract(manifest,'$.type')='lab:CatalogPackage'"):
            doc = json.loads(raw)
            for member in doc["lab:members"]:
                if member.get("lab:cardId"):
                    groups[member["lab:cardId"]].append(f'{doc["lab:title"]} ({name}, {uid})')
        for name, digest, origin in db.execute(
                "SELECT k,h,origin FROM pair_choice JOIN pair_origin USING(t,k,h) "
                "WHERE t='@media' ORDER BY origin,k"):
            if Path(name).suffix.lower() not in (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"):
                continue
            title, details = records.setdefault((name, digest), ([], []))
            details.append(f"Источник · {origin}")
            by_origin[origin].append((name, title, details))
        for uid, name, raw, data in db.execute(
                "SELECT id,filename,manifest,content FROM html_package WHERE id IN "
                "(SELECT origin FROM pair_choice JOIN pair_origin USING(t,k,h) WHERE t='@media')"):
            doc = json.loads(raw)
            labels = captions(data)
            info = [f'Карточка · {doc["lab:title"]} ({name})']
            info.extend("Опыт · " + group for group in groups[uid])
            info.extend("Документ · " + s["filename"] for s in doc["sources"])
            for key, titles, details in by_origin[uid]:
                match = re.search(r"/figure-(\d+)\.", key)
                label = labels.get(int(match[1])) if match else None
                titles.append(label or doc["lab:title"])
                details[:0] = info
    for (name, digest), (titles, details) in sorted(records.items()):
        title = " / ".join(dict.fromkeys(titles)) or Path(name).name
        if not titles:
            details.insert(0, "Связь с карточкой не указана. Файл добавлен отдельно или получен вместе с архивом.")
        info = "\n".join(dict.fromkeys([title, name, *details, "SHA-256 · " + digest]))
        yield name, digest, title, info


class Gallery(QDialog):
    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.archive = path.with_suffix(".kmz")
        self.setWindowTitle("Рисунки и графики")
        self.resize(1040, 710)
        layout = QVBoxLayout(self)
        help_text = QLabel(
            "Здесь можно найти схему участка, фотографию или график для проверки опыта и вставки в отчёт. "
            "Программа извлекает иллюстрации из загруженных HTML-карточек и хранит их в архиве KMZ рядом с базой. "
            "Сюда также попадают файлы из «Добавить рисунок…» и объединённых баз. "
            "Показаны действующие редакции. Другие редакции доступны через «Данные → Версии».")
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Часть подписи, номер, опыт, карточка, документ, файл, UUID источника или SHA-256")
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        self.count = QLabel()
        self.count.setTextFormat(Qt.PlainText)
        layout.addWidget(self.count)
        row = QHBoxLayout()
        layout.addLayout(row, 1)
        self.items = QListWidget()
        self.items.setWordWrap(True)
        self.items.setSpacing(3)
        row.addWidget(self.items, 2)
        right = QVBoxLayout()
        row.addLayout(right, 3)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(200, 150)
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        right.addWidget(self.preview, 1)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(155)
        right.addWidget(self.details)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.copy = QPushButton("Копировать рисунок")
        self.copy.setToolTip("Вставьте изображение в отчёт сочетанием Ctrl+V. Для сохранения исходного файла выберите «Сохранить как…».")
        self.save = QPushButton("Сохранить как…")
        self.save.setToolTip("Сохранить исходный файл без уменьшения и изменения формата. Архив базы останется прежним.")
        close = QPushButton("Закрыть")
        for button in (self.copy, self.save, close):
            button.setAutoDefault(False)
            buttons.addWidget(button)
        close.clicked.connect(self.reject)
        self.copy.clicked.connect(self.copy_image)
        self.save.clicked.connect(self.save_image)
        self.rows = list(catalog(path))
        for name, _, title, info in self.rows:
            self.items.addItem(title + "\n" + name)
            self.items.item(self.items.count()-1).setData(Qt.UserRole, normalize(info))
        self.search.textChanged.connect(self.filter)
        self.items.currentRowChanged.connect(self.select)
        self.filter("")

    def filter(self, text):
        terms = normalize(text).split()
        found = []
        for i in range(self.items.count()):
            item = self.items.item(i)
            key = item.data(Qt.UserRole)
            item.setHidden(not all(term in key for term in terms))
            if not item.isHidden():
                found.append(i)
        self.count.setText(f"Найдено {len(found)} из {len(self.rows)}" if self.rows else
                           "Рисунков пока нет. Загрузите каталог HTML с иллюстрациями или добавьте рисунок через меню «Данные».")
        self.items.setCurrentRow(found[0] if found else -1)
        if not found:
            self.select(-1)

    def select(self, index):
        self.copy.setEnabled(False)
        self.save.setEnabled(False)
        self.image = QPixmap()
        self.data = b""
        self.preview.clear()
        self.details.clear()
        if index < 0:
            return
        name, digest, _, info = self.rows[index]
        self.details.setPlainText(info)
        try:
            with ZipFile(self.archive) as z:
                data = z.read(name)
            if pairs.digest(data) != digest:
                raise ValueError("Версия изменилась. Откройте «Рисунки» заново.")
        except (BadZipFile, OSError, KeyError, ValueError, RuntimeError) as error:
            self.details.appendPlainText(str(error))
            return
        self.data = data
        self.save.setEnabled(True)
        if self.image.loadFromData(data):
            self.copy.setEnabled(True)
            self.fit()
        else:
            self.preview.setText("Просмотр недоступен. Можно сохранить оригинал.")

    def fit(self):
        if not self.image.isNull():
            self.preview.setPixmap(self.image.scaled(self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def copy_image(self):
        QApplication.clipboard().setPixmap(self.image)
        self.count.setText("Рисунок скопирован. Для вставки в документ нажмите Ctrl+V.")

    def save_image(self):
        name = Path(self.rows[self.items.currentRow()][0])
        target, _ = QFileDialog.getSaveFileName(self, "Сохранить оригинал", name.name,
                                               f"Исходный формат (*{name.suffix})")
        if not target:
            return
        if Path(target).suffix.lower() != name.suffix.lower():
            QMessageBox.warning(self, "Формат", f"Сохраните файл с расширением {name.suffix}")
            return
        output = QSaveFile(target)
        if (not output.open(QIODevice.WriteOnly) or output.write(self.data) != len(self.data)
                or not output.commit()):
            QMessageBox.warning(self, "Сохранение", output.errorString())
            return
        self.count.setText("Оригинал сохранён · " + Path(target).name)