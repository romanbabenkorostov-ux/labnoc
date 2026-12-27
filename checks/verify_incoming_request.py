"""Входящая заявка после просмотра публичной карточки."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QPushButton, QWizard, QWidget

from labnoc import cooperation_dialog as ui, incoming_request, odses_exchange, odses_profiles
from labnoc import sfedu_lessons, workspace_pair as pair


class Request(unittest.TestCase):
    def test_reopen_draft(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = pair.discover(root)
            record = ui.f2_card()
            document = dict(publisher="Тестовая лаборатория", contact="lab@example.org")
            def create():
                return incoming_request.register(db, document, record, record["parameters"][1], "ЮФУ")
            uid = create()
            self.assertEqual(create(), uid)
            with closing(pair.connect(db, True)) as conn:
                row, = odses_profiles.history(conn)[1]
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM assignment_draft").fetchone()[0], 1)
            fields = odses_exchange.draft(db, row)
            self.assertEqual(fields["executor"], "ЮФУ")
            self.assertEqual(fields["indicator"], record["parameters"][1])
            self.assertIn(record["uuid"], fields["questions"])
            self.assertIn(document["contact"], fields["questions"])
            self.assertEqual(fields["method"], "")
            self.assertEqual(fields["unit"], "")
            with self.assertRaises(ValueError):
                incoming_request.register(db, {}, record, "ДДТ", "ЮФУ")

    def test_incoming_to_receipt(self):
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as tmp, patch("labnoc.desktop.app_folder", return_value=Path(tmp)), \
                patch.object(sfedu_lessons, "training_folder", return_value=Path(tmp)/"practice"), \
                patch.object(QFileDialog, "getOpenFileName", side_effect=lambda *a: (a[2], "")), \
                patch.object(QFileDialog, "getExistingDirectory", return_value=tmp):
            parent = QWidget()
            parent.settings = QSettings(str(Path(tmp)/"settings.ini"), QSettings.IniFormat)
            parent.path = Path(tmp)/"live.sqlite"
            parent.guard = lambda fn: fn()

            def wizard():
                dialog = app.activeModalWidget()
                if not isinstance(dialog, QWizard):
                    dialog.reject()
                    return
                for _ in range(3):
                    dialog.next()
                dialog.button(QWizard.FinishButton).click()

            def confirm():
                dialog = app.activeModalWidget()
                QTimer.singleShot(100, wizard)
                next(b for b in dialog.buttons() if b.text() == "Создать черновик").click()

            def choose():
                dialog = app.activeModalWidget()
                buttons = {b.text(): b for b in dialog.findChildren(QPushButton)}
                buttons["Учебный пример коллег · Рассвет"].click()
                QTimer.singleShot(0, confirm)
                buttons["Взять в работу…"].click()
                if dialog.isVisible():
                    dialog.reject()

            QTimer.singleShot(0, choose)
            order = ui.receive(parent, True)
            self.assertIsInstance(order, str)
            self.assertTrue((Path(tmp)/(order+"_education.xlsx")).exists())
            page = sfedu_lessons.Lesson(parent, "results", incoming=order)
            page.show()
            for i, step in enumerate(page.lesson):
                if step.answer:
                    page.skip_step()
                else:
                    page.perform(i)
            self.assertTrue(page.saved.get("opened"), page.message.text())
            with closing(pair.connect(page.data, True)) as conn:
                row, = odses_profiles.history(conn)[1]
                self.assertEqual(row[1], "Задание выдано")
                uid, facts = conn.execute("SELECT order_id,actual FROM odses_receipt").fetchone()
                self.assertEqual(uid, order)
                self.assertIn("Семена горчицы", facts)
            self.assertFalse(parent.path.exists())
            page.complete()
            parent.close()
            app.processEvents()
