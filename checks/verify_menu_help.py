"""Подсказки меню, пути к задачам и контакты поддержки."""
import unittest
from unittest.mock import patch

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QHelpEvent
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMenuBar, QPushButton, QToolTip

from labnoc.desktop import Desktop
from labnoc import menu_help


class MenuHelp(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.window = Desktop()
        self.addCleanup(self.window.close)
        self.window.show()
        self.app.processEvents()

    def test_context(self):
        for entries in (menu_help.COMMANDS, menu_help.SECTIONS, menu_help.CHOICES):
            for label, fields in entries.items():
                with self.subTest(label=label):
                    self.assertGreater(len(fields[-1].split()), 15)
        self.assertIn("&lt;проба&gt;", menu_help.tip("Выбор", "<проба>", "Проверка"))

    def test_hover(self):
        def hover(menu, action):
            pos = menu.actionGeometry(action).center()
            self.app.sendEvent(menu, QHelpEvent(QEvent.ToolTip, pos, menu.mapToGlobal(pos)))
            self.assertIn("<p>", action.toolTip(), action.text())
            self.assertIn("Пример", action.toolTip(), action.text())
            self.assertEqual(QToolTip.text(), action.toolTip())
        bar = self.window.findChild(QMenuBar)
        for action in bar.actions():
            hover(bar, action)
            menu = action.menu()
            if menu:
                self.assertTrue(menu.toolTipsVisible())
                menu.show()
                self.app.processEvents()
                for item in menu.actions():
                    hover(menu, item)
                menu.hide()
        QToolTip.hideText()

    def test_tasks_and_sections(self):
        page = self.window.questions
        for key in page.routes:
            page.show_topic(key)
            for button in page.widget().findChildren(QPushButton):
                self.assertIn("Пример", button.toolTip(), button.accessibleName())
        for button in self.window.work.findChildren(QPushButton):
            self.assertIn("Пример", button.toolTip(), button.text())
        box = self.window.section
        for i in range(box.count()):
            self.assertIn("Пример", box.itemData(i, Qt.ToolTipRole), box.itemText(i))

    def test_support(self):
        action = next(a for a in self.window.findChild(QMenuBar).actions() if a.text() == "О программе")
        seen = []
        def check(dialog):
            info = dialog.findChild(QLabel)
            seen.append((info.text(), info.openExternalLinks()))
            dialog.close()
        with patch.object(QDialog, "exec", check):
            action.trigger()
        (content, links), = seen
        self.assertTrue(links)
        self.assertIn("Бабенко Р.В.", content)
        self.assertIn('href="mailto:babenko@yandex.ru"', content)
        self.assertIn('href="https://github.com/romanbabenkorostov-ux/digital_shadow"', content)
