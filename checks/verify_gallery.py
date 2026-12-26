"""Проверки просмотра иллюстраций и выбора редакций."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox, QListView
from PySide6.QtGui import QPixmap

from labnoc import workspace_pair as pairs
from labnoc.desktop import Desktop
from labnoc.gallery import Gallery, captions


class Pictures(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = pairs.discover(Path(tmp.name) / "data")
        self.photo = self.path.parent / "Участок 17.png"

    def add(self, color):
        image = QPixmap(740, 410)
        image.fill(color)
        self.assertTrue(image.save(str(self.photo)))
        pairs.add_picture(self.path, self.photo)

    def test_gallery(self):
        empty = Gallery(self.path)
        self.assertFalse(empty.save.isEnabled())
        self.add("red")
        original = self.photo.read_bytes()
        self.add("green")
        gallery = Gallery(self.path)
        self.assertEqual(len(gallery.rows), 1)
        gallery.search.setText("нет такого файла")
        self.assertFalse(gallery.copy.isEnabled())
        self.assertFalse(gallery.save.isEnabled())
        gallery.search.setText("17 УЧАСТОК " + self.path.stem[:9])
        self.assertTrue(gallery.copy.isEnabled())
        with patch.object(QApplication, "clipboard") as clipboard:
            gallery.copy.click()
            pixmap = clipboard.return_value.setPixmap.call_args.args[0]
            self.assertEqual(pixmap.width(), 740)
        target = self.photo.parent / "copy.png"
        with patch("labnoc.gallery.QFileDialog.getSaveFileName", return_value=(str(target), "")):
            gallery.save.click()
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(len(pairs.conflicts(self.path)), 2)

    def test_caption(self):
        data = '<img src="data:image/jpeg;base64,YQ=="><p id="b1">Рисунок 1.2.1 – Схема</p>'
        self.assertEqual(captions(data.encode()), {1: "Рисунок 1.2.1 – Схема"})

    def test_versions(self):
        window = Desktop()
        self.addCleanup(window.close)
        window.path = self.path
        with patch.object(QMessageBox, "information") as info:
            window.versions()
            self.assertIn("Расхождений нет", info.call_args.args[2])
        self.add("red")
        self.add("green")

        def select(dialog):
            view = dialog.findChild(QListView)
            index = next(i for i, label in enumerate(dialog.comboBoxItems()) if not label.startswith("✓"))
            view.setCurrentIndex(view.model().index(index, 0))
            dialog.accept()
            return dialog.result()

        with patch.object(QInputDialog, "exec", select), patch.object(window, "refresh"), \
                patch.object(QMessageBox, "exec", side_effect=[QMessageBox.No, QMessageBox.Yes]):
            before = pairs.conflicts(self.path)
            window.versions()
            self.assertEqual(before, pairs.conflicts(self.path))
            window.versions()
            self.assertNotEqual(before, pairs.conflicts(self.path))