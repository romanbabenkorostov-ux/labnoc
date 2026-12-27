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
    def test_rassvet_file_picker(self):
        from labnoc import cooperation_dialog as ui
        from PySide6.QtWidgets import QPushButton, QLabel, QPlainTextEdit
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as tmp, patch("labnoc.desktop.app_folder", return_value=Path(tmp)), \
                patch("labnoc.sfedu_lessons.training_folder", return_value=Path(tmp)/"fallback"):
            directory = Path(tmp)/"fallback"/"education"/"05_find"/"14_partner"
            directory.mkdir(parents=True)
            path = ui.training_catalog(directory)
            self.assertEqual(path, directory/"Рассвет_education.json")
            self.assertEqual(path, ui.training_catalog(directory))
            self.assertEqual(cooperation.read_catalog(path)["contact"], "rostov61@rosah.ru")
            service = path.with_name("workspace.json")
            service.write_text("{}", "utf8")
            with self.assertRaisesRegex(ValueError, "рабочей базе"):
                cooperation.read_catalog(service)
            observed = []
            def choose():
                picker = app.activeModalWidget()
                try:
                    proxy = picker.proxyModel()
                    model = proxy.sourceModel()
                    source = model.index(str(path.parent))
                    names = [proxy.index(i, 0, proxy.mapFromSource(source)).data()
                             for i in range(proxy.rowCount(proxy.mapFromSource(source)))]
                    observed.append((Path(picker.selectedFiles()[0]), names))
                    picker.accept()
                except Exception:
                    picker.reject()
            def browse():
                dialog = app.activeModalWidget()
                try:
                    buttons = {b.text(): b for b in dialog.findChildren(QPushButton)}
                    QTimer.singleShot(400, choose)
                    buttons["Выбрать файл коллег…"].click()
                    observed.append(dialog.findChild(QPlainTextEdit).toPlainText())
                    observed.append(" ".join(l.text() for l in dialog.findChildren(QLabel)))
                    buttons["Завершить просмотр"].click()
                finally:
                    if dialog.isVisible():
                        dialog.reject()
            QTimer.singleShot(0, browse)
            self.assertTrue(ui.receive(None, training=True), observed)
            self.assertTrue(observed[0][0].samefile(path))
            self.assertEqual(observed[0][1], [path.name])
            self.assertIn("РосАгрохимслужба", observed[1])
            self.assertIn("ДДТ в семенах", observed[1])
            self.assertIn(ui.CONTACT, observed[2])

    def test_public_exchange(self):
        from labnoc.cooperation_dialog import f2_card
        with TemporaryDirectory() as folder:
            target = Path(folder) / "public.json"
            record = dict(f2_card(), results=[123.45], private_note="НИКОМУ")
            cooperation.export(None, target, records=[record], contact="lab@example.org")
            data = cooperation.read_catalog(target)
            self.assertEqual(data["contact"], "lab@example.org")
            self.assertEqual(data["experiments"], [f2_card()])
            with self.assertRaises(FileExistsError):
                cooperation.export(None, target, records=[record])
            with self.assertRaises(ValueError):
                cooperation.payload([record], "адрес неизвестен")
            data["experiments"][0]["results"] = [42]
            target.write_text(json.dumps(data), "utf8")
            with self.assertRaises(ValueError):
                cooperation.read_catalog(target)
            target.write_text("invalid", "utf8")
            with self.assertRaises(ValueError):
                cooperation.read_catalog(target)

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
                 patch.object(cooperation, "compile_catalog") as compiler, \
                 patch("labnoc.cooperation_dialog.offer_folder") as offer:
                QTimer.singleShot(0, lambda: app.activeModalWidget().accept())
                export.trigger()
                offer.assert_called_once_with(window, output)
                document = json.loads(compiler.call_args.args[0])
            self.assertEqual(document["experiments"], [record])
            self.assertEqual(document["publisher"], cooperation.TITLE)
            self.assertEqual(document["contact"], cooperation.DEFAULT_CONTACT)
            with patch("labnoc.cooperation_dialog.receive") as receive:
                actions["Принять от коллег научную рекламу"].trigger()
                receive.assert_called_once_with(window)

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
