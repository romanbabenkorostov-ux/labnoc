"""Согласие на публикацию приборов, переносимые задания и результаты ИИ."""
from contextlib import closing
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QFileDialog, QLineEdit,
                               QListWidget, QLabel, QPushButton, QPlainTextEdit, QComboBox)
from labnoc import cooperation as catalog, cooperation_dialog as ui, cooperation_ai as ai
from labnoc import cooperation_ai_dialog as review, workspace_pair as pair, equipment
from labnoc.desktop import Desktop


class CooperationAI(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.window = Desktop()
        self.window.path = pair.discover(self.root)
        self.addCleanup(self.window.close)
        self.row = dict(ui.f2_card(), hypothesis="Не публиковать", parameters=["ДДТ в семенах"])

    def test_folder_prompt(self):
        path = self.root / "Реклама ЮФУ, Ф2.chm"
        with patch.object(ui.QMessageBox, "exec", side_effect=[ui.QMessageBox.No, ui.QMessageBox.Yes, ui.QMessageBox.Yes]), \
                patch.object(ui.QProcess, "startDetached", side_effect=[(True, 123), (False, 0)]) as start, \
                patch.object(ui.QDesktopServices, "openUrl") as fallback:
            ui.offer_folder(self.window, path)
            start.assert_not_called()
            ui.offer_folder(self.window, path)
            self.assertEqual(start.call_args.args[1], ["/select,", str(path.resolve())])
            fallback.assert_not_called()
            ui.offer_folder(self.window, path)
            self.assertEqual(Path(fallback.call_args.args[0].toLocalFile()), path.parent.resolve())

    def test_equipment(self):
        equipment.add_unit(self.window.path, "INV-SECRET", "Весы учебные", "Организация 1")
        equipment.add_unit(self.window.path, "PRIVATE", "Фотометр", "Организация 2")
        for mode in ("no", "yes", "undo"):
            def inspect(box):
                ask = box.findChild(QCheckBox, "publish_equipment")
                self.assertFalse(ask.isChecked())
                if mode != "no":
                    ask.click()
                    items = box.findChild(QListWidget)
                    self.assertEqual(items.count(), 2)
                    items.item(0).setCheckState(Qt.Checked)
                    if mode == "undo":
                        ask.click()
                return QDialog.Accepted
            target = self.root / (mode + ".json")
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")), \
                    patch.object(QDialog, "exec", inspect):
                ui.publish(self.window, [self.row])
            for file in (target, target.with_suffix(".ai.md")):
                data = file.read_text("utf8")
                self.assertEqual("Весы учебные" in data, mode == "yes")
                for private in ("Организация 1", "INV-SECRET", "Фотометр", "Не публиковать"):
                    self.assertNotIn(private, data)
            self.assertEqual("equipment" in catalog.read_catalog(target).get("profile", {}), mode == "yes")

    def test_proposal_prefill(self):
        doc = json.loads(catalog.payload([self.row]))
        def inspect(box):
            self.assertIn("Горчица", box.findChild(QPlainTextEdit).toPlainText())
            self.assertEqual(box.findChildren(QComboBox)[1].currentText(), "ДДТ в семенах")
            self.assertTrue(next(b for b in box.findChildren(QPushButton) if b.text()=="Взять в работу…").isEnabled())
            return QDialog.Rejected
        with patch.object(QDialog, "exec", inspect):
            self.assertFalse(ui.receive(self.window, proposal=(doc, self.row, "ДДТ в семенах")))

    def test_checks(self):
        path = self.root / "profile.json"
        old = json.loads(catalog.payload([self.row]))
        old.pop("guide")
        old["schema"] = "labnoc.cooperation/1"
        path.write_text(json.dumps(old), encoding="utf8")
        self.assertEqual(catalog.read_catalog(path)["experiments"], [self.row])
        corrupt = dict(old, schema="labnoc.cooperation/2", profile={"inventory_no":["123"]})
        path.write_text(json.dumps(corrupt), encoding="utf8")
        with self.assertRaises(ValueError):
            catalog.read_catalog(path)
        path.unlink()
        twin = path.with_suffix(".ai.md")
        twin.write_text("original")
        with self.assertRaises(FileExistsError):
            catalog.export(None, path, records=[self.row])
        self.assertFalse(path.exists())
        self.assertEqual(twin.read_text(), "original")

    def test_chm(self):
        seven = Path(os.environ["ProgramFiles"]) / "7-Zip/7z.exe"
        if not seven.exists() or not (Path(os.environ["ProgramFiles(x86)"]) / "HTML Help Workshop/hhc.exe").exists():
            self.skipTest("Требуются 7-Zip и HTML Help Workshop")
        path = self.root / "оба.chm"
        catalog.export(None, path, records=[self.row], publisher="Тест", contact="public@example.org",
                       profile={"equipment":["Весы"]})
        data = catalog.read_catalog(path)
        self.assertEqual(data, catalog.read_catalog(path.with_suffix(".json")))
        self.assertEqual(data["profile"]["equipment"], ["Весы"])
        for name in ("for-ai.txt", "catalog.json", "index.htm"):
            contents = subprocess.check_output([str(seven), "x", "-so", "-tchm", str(path), name])
            self.assertIn("Задача для ИИ", contents.decode())
            if name == "for-ai.txt":
                self.assertEqual(contents, path.with_suffix(".ai.md").read_bytes())
                self.assertNotIn("public@example.org", contents.decode())

    def test_response(self):
        metric = "ДДТ в семенах"
        first = json.loads(catalog.payload([self.row], publisher="А", profile={"needs":[metric]}))
        second = json.loads(catalog.payload([ui.f2_card(True)], publisher="Б", profile={"offers":[metric]}))
        docs = [first, second]
        self.assertIn("А → ДДТ в семенах → Б", ai.comparison(docs))
        entry = dict(sources=list(ai.sources(docs)), indicator=metric, hypothesis="Гипотеза",
                     plan="Контроль и обработка", questions="Метод?", letter="Уточните метод.")
        reply = json.dumps(dict(schema="labnoc.proposals/1", proposals=[entry]), ensure_ascii=False)
        self.assertEqual(ai.proposals(reply, docs)[0]["indicator"], metric)
        self.assertEqual(ai.proposals("Пояснение\n```json\n" + reply + "\n```", docs), ai.proposals(reply, docs))
        for text in (reply.replace("семенах", "воде"), reply.replace(self.row["uuid"], "unknown")):
            with self.assertRaises(ValueError):
                ai.proposals(text, docs)
        with self.assertRaises(ValueError):
            ai.proposals(reply, docs[:1])
        self.assertNotIn("А →", ai.comparison([first, dict(second, profile={"equipment":[metric]})]))

    @unittest.skipUnless(os.getenv("SFEDU_DEC25"), "Нужен архив ЮФУ")
    def test_graph(self):
        from labnoc import sfedu_archive, sfedu_analysis
        archive = sfedu_archive.receive(self.window.path, Path(os.environ["SFEDU_DEC25"]))
        proposal = dict(sources=[["А", self.row["uuid"]]], indicator="ДДТ в семенах",
                        hypothesis="Гипотеза", plan="Контроль", questions="Метод?", letter="Текст")
        def fill(box):
            box.findChild(QLineEdit).setText("Проверяющий")
            return QDialog.Accepted
        with patch.object(QDialog, "exec", fill):
            review.create(self.window, None, proposal, QLabel())
        with closing(pair.connect(self.window.path, True)) as db:
            nodes, edges = sfedu_analysis.graph(db, archive.digest)
            self.assertFalse(edges)
            self.assertEqual(len(nodes), 1)
            self.assertIn(self.row["uuid"], next(iter(nodes.values())).criteria)
