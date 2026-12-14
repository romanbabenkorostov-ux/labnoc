"""Публичные поля проведённого исследования и запрос из меню почвоведа."""
from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from openpyxl import load_workbook
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QLineEdit, QMenu

from checks.verify_work_order import example
from labnoc import cooperation, design, order_return, work_order
from labnoc.desktop import Desktop
from labnoc.experiment_identity import is_uuid7
from labnoc.measurement_book import check_file


class Cooperation(unittest.TestCase):
    def test_completed_design_projection_and_menu(self):
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db, draft, first, _ = example(root, root / "initial.xlsx")
            form = root / "design.json"
            data = json.loads(form.read_text("utf8"))
            public = dict(entity="Субстрат", environment="Лизиметр", description="Опыт",
                          basis="План", hypothesis=None, parameters=["Влажность"])
            data.update(cooperation=public, protocol={"sample": "INTERNAL-SAMPLE"})
            form.write_text(json.dumps(data), "utf8")
            revision = design.register(db, form, "INTERNAL-AUTHOR", "Согласование", first)
            order = root / "order.xlsx"
            work_order.issue(db, draft, revision, order)
            self.assertEqual(cooperation.profiles(db), [])
            with closing(load_workbook(order)) as book:
                for row in list(book["Результаты"].rows)[1:]:
                    row[3].value = 987654
                book.save(order)
            order_return.receive(db, order)
            record, = cooperation.profiles(db)
            self.assertTrue(is_uuid7(record["uuid"]))
            self.assertEqual(record, {"uuid": record["uuid"], **public})

            window = Desktop()
            window.settings = QSettings(str(root / "test.ini"), QSettings.Format.IniFormat)
            window.open_database(db)
            menu, = [menu for menu in window.findChildren(QMenu) if menu.title() == "Обмен"]
            actions = {action.text(): action for action in menu.actions()}
            export = actions["Экспорт научной рекламы в CHM…"]
            request = actions["Запрос другой лаборатории…"]
            output = root / "public.chm"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(output), "")), \
                 patch.object(cooperation, "compile_catalog") as compiler:
                QTimer.singleShot(0, lambda: app.activeModalWidget().accept())
                export.trigger()
                document = json.loads(compiler.call_args.args[0])
            self.assertEqual(document["experiments"], [record])
            self.assertEqual(document["publisher"], cooperation.TITLE)

            def fill_request():
                dialog = app.activeModalWidget()
                edits = dialog.findChildren(QLineEdit)
                for edit, value in zip(edits, ("Проба L-17", "Песок", "Влагоёмкость")):
                    edit.setText(value)
                dialog.accept()

            QTimer.singleShot(0, fill_request)
            with patch.object(QFileDialog, "getExistingDirectory", return_value=str(root)):
                request.trigger()
            issued, = [path for path in root.glob("*.xlsx") if is_uuid7(path.stem)]
            self.assertEqual(check_file(issued), 0)
            with closing(load_workbook(issued)) as book:
                profile = json.loads(book["ODSES"]["A2"].value)
                self.assertEqual(profile["@id"], "urn:uuid:" + issued.stem)
                self.assertEqual(profile["lab:indicator"], "Влагоёмкость")
            window.close()
