"""Навигация по файлам активной базы."""
from contextlib import closing
from pathlib import Path
import json
import os

from PySide6.QtCore import QProcess, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFileSystemModel, QHBoxLayout,
                               QInputDialog, QLabel, QPushButton, QTreeView, QVBoxLayout)

from . import project_files as files, workspace_pair as pair


def show(path):
    if path.is_file() and os.name == "nt":
        if QProcess.startDetached("explorer.exe", ["/select,", str(path.resolve())])[0]:
            return
    if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path if path.is_dir() else path.parent))):
        raise ValueError("Не удалось открыть папку.")


class Files(QDialog):
    def __init__(self, desktop, folder=None):
        super().__init__(desktop)
        self.path = desktop.path
        self.home = files.setup(self.path)
        self.resize(990, 550)
        self.setWindowTitle("Рабочие файлы и резервные копии")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"База · {self.path}"))
        self.folders = QComboBox()
        self.folders.setAccessibleName("Рабочая папка")
        layout.addWidget(self.folders)
        self.tree = QTreeView()
        self.model = QFileSystemModel(self)
        self.model.setReadOnly(True)
        self.tree.setModel(self.model)
        self.tree.setColumnWidth(0, 480)
        self.tree.setSortingEnabled(True)
        layout.addWidget(self.tree)
        self.folders.currentIndexChanged.connect(self.navigate)
        self.fill(folder or self.home)
        self.orders = QComboBox()
        self.orders.setAccessibleName("Задание для восстановления файлов из базы")
        with closing(pair.connect(self.path, True)) as db:
            for uid, raw in db.execute("SELECT id,plan FROM odses_order ORDER BY issued DESC"):
                self.orders.addItem(json.loads(raw)["project"] + " · " + uid, uid)
        layout.addWidget(self.orders)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        for text, action in (("Новый опыт…", self.new), ("Открыть папку опыта", lambda: show(self.current())),
                             ("Показать файл", self.reveal), ("Выгрузить задание и ответы", self.restore),
                             ("Копия SQLite и KMZ…", self.copy)):
            button = QPushButton(text)
            button.clicked.connect(lambda checked=False, fn=action: desktop.guard(fn))
            if action == self.restore:
                button.setEnabled(bool(self.orders.count()))
            bar.addWidget(button)
        self.note = QLabel("Выберите файл в дереве или задание в списке. Повторная выгрузка сохраняет прежние версии.")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)

    def fill(self, folder):
        self.folders.clear()
        for candidate in (self.home, *(self.home / name for name in files.COMMON),
                          *sorted((self.home / "Опыты").iterdir())):
            if candidate.is_dir() and candidate.resolve().is_relative_to(self.home.resolve()):
                self.folders.addItem(str(candidate), str(candidate))
        self.folders.setCurrentIndex(max(0, self.folders.findData(str(folder))))

    def current(self):
        return Path(self.folders.currentData())

    def navigate(self, index):
        if index >= 0:
            self.tree.setRootIndex(self.model.setRootPath(str(self.current())))

    def reveal(self):
        item = self.tree.currentIndex()
        if not item.isValid():
            raise ValueError("Выберите файл или папку.")
        show(Path(self.model.filePath(item)))

    def new(self):
        name, ok = QInputDialog.getText(self, "Папка опыта", "Название проекта, например Ф2_Батайск_2026")
        if ok:
            self.fill(files.project(self.path, name))

    def restore(self):
        path = files.collect(self.path, self.orders.currentData())
        self.fill(path.parent.parent)
        self.note.setText("Выгружены постановка задачи, план и книги. Последний файл · " + str(path))

    def copy(self):
        folder = QFileDialog.getExistingDirectory(self, "Куда сохранить копию пары", str(self.home / "Резервные_копии"))
        if folder:
            self.note.setText("Проверенная копия · " + str(files.backup(self.path, Path(folder))))
