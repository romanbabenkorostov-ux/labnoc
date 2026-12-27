"""Временные пары. Для приёмки с материалами ЮФУ укажите SFEDU_ARCHIVE."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from labnoc import sfedu_archive as archive, workspace_pair as pair


class ArchiveChecks(unittest.TestCase):
    @unittest.skipUnless(os.getenv("SFEDU_DEC25"), "Нужна внутренняя редакция 25.12")
    def test_dec25(self):
        from labnoc import sfedu_analysis as model
        data = archive.receive(self.path, Path(os.environ["SFEDU_DEC25"]))
        rows = model.rows(data, {})
        self.assertEqual((len(data.samples), len(data.field), len(data.npk)), (6614, 1245, 392))
        self.assertEqual(sum(r[1] == 0 for k, r in rows.items() if k[0] == 9), 162)
        self.assertEqual(sum(bool(r[12]) for k, r in rows.items() if k[0] == 9), 315)
        self.assertEqual(rows[9, "Мод с почвой НчГРЭС", "S12"][2:5], ("нг/г", 2026, "Ф"))
        y = rows[9, "микрополевой НчГРЭС", "CF9"]
        self.assertEqual(y[:4], ("Урожайность", 1.03, "т/га", ""))
        self.assertIn("повтор показателя", y[7])
        if 12 in data.sources:
            self.assertIn("см (отчёт)", rows[9, "микрополевой НчГРЭС", "CB9"][2])
            self.assertIn("н/о", rows[9, "микрополевой Батайский полигон", "J5"][7])
        self.assertFalse(any(r[8] for r in rows.values()))
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(Path(os.environ["SFEDU_DEC25"]).read_bytes())
            db.execute("UPDATE measurement_units SET unit='г' WHERE addr='CF9'")
            db.commit()
            with self.assertRaisesRegex(ValueError, "CF9"):
                archive.Archive(db.serialize())

    @unittest.skipUnless(os.getenv("SFEDU_DEC25"), "Нужна редакция ЮФУ 25.12")
    def test_guide_archive_navigation(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QPushButton
        from labnoc import user_guide
        from labnoc.desktop import Desktop
        from labnoc.sfedu_dialog import ArchiveDialog, ARCHIVE_NAME

        app = QApplication.instance() or QApplication([])
        window = Desktop()
        self.addCleanup(window.close)
        window.settings = QSettings(str(self.root / "nav.ini"), QSettings.IniFormat)
        window.open_database(self.path)
        local = self.root / "SFEDU" / ARCHIVE_NAME
        local.parent.mkdir()
        local.write_bytes(Path(os.environ["SFEDU_DEC25"]).read_bytes())
        demo = self.root / "demo.sqlite"
        with closing(sqlite3.connect(demo)) as db:
            db.execute("CREATE TABLE example(id INTEGER)")

        visited = []

        def inspect(dialog):
            dialog.show()
            app.processEvents()
            visited.append(dialog)
            if isinstance(dialog, ArchiveDialog):
                dialog.back.click()
            else:
                next(b for b in dialog.findChildren(QPushButton) if b.text() == "Открыть архив ЮФУ…").click()
            return QDialog.Rejected

        with patch("labnoc.desktop.app_folder", return_value=self.root), \
                patch.object(QDialog, "exec", inspect), patch.object(QMessageBox, "warning") as warn:
            user_guide.show(window)
            warn.assert_not_called()
        guide, dialog = visited
        self.assertIs(dialog.parent(), guide)
        self.assertFalse(dialog.isVisible())
        self.assertTrue(guide.isVisible())
        dialog.show()
        self.assertTrue(dialog.quick.isVisible())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No) as ask:
            dialog.receive(demo)
            self.assertIn("demo.sqlite", dialog.info.text())
            dialog.receive(self.path)
            self.assertIn("текущая рабочая база", dialog.info.text())
            ask.assert_not_called()
            dialog.quick.click()
            ask.assert_called_once()
            self.assertEqual(dialog.versions.count(), 0)
            with closing(pair.connect(self.path, True)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM sfedu_archive").fetchone()[0], 0)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            dialog.quick.click()
        self.assertTrue(dialog.quick.isHidden())
        self.assertEqual(len(dialog.data.micro), 1245)
        self.assertTrue(dialog.example.isVisible())
        from labnoc.sfedu_groups import calculate
        with patch.object(QDialog, "exec", return_value=QDialog.Rejected) as opened, \
                patch.object(QMessageBox, "warning") as warn:
            dialog.example.click()
            opened.assert_called_once()
            warn.assert_not_called()
        from labnoc.sfedu_analysis_dialog import AnalysisDialog
        example = dialog.findChild(AnalysisDialog)
        self.assertEqual(example.tabs.currentIndex(), 1)
        self.assertEqual(len(example.visible), 54)
        tables = {name: rows for name, _, rows in calculate(example.visible)}
        self.assertEqual(len(tables["Все варианты"]), 5)
        rows = {r[3].split(",")[0]: r for r in tables["Все варианты"] if r[2] == "ризосфера"}
        self.assertIsNone(rows["ДДТ"][5])
        self.assertAlmostEqual(rows["ДДТ"][12], -52.4, places=1)
        self.assertAlmostEqual(rows["Субстрат-индуцированное дыхание"][13], 43.7, places=1)
        crop, = (r for r in tables["Все варианты"] if r[3] == "Урожайность")
        self.assertAlmostEqual(crop[11], 0.31)
        self.assertAlmostEqual(crop[13], 92.3, places=1)
        previous = dialog.data
        dialog.receive(demo)
        self.assertIs(dialog.data, previous)
        self.assertTrue(dialog.analysis.isEnabled())
        self.assertTrue(dialog.tabs.isEnabled())
        self.assertIn("Предыдущая редакция", dialog.info.text())
        dialog.back.click()
        self.assertFalse(dialog.isVisible())
        next(b for b in guide.findChildren(QPushButton) if b.text() == "← Назад").click()
        self.assertFalse(guide.isVisible())

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = pair.discover(self.root / "work")

    def test_bad_input_and_upgrade(self):
        old = self.root / "old.sqlite"
        pair.upgrade(old, "0023_research_release")
        pair.adopt(old)
        with self.assertRaises(ValueError):
            archive.receive(old, self.path)
        with closing(pair.connect(old, True)) as db:
            self.assertEqual(pair.contract(db), (pair.HEAD, True))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sfedu_archive").fetchone(), (0,))

    def test_independent_reviews(self):
        second = pair.discover(self.root / "second")
        digest = pair.digest(b"test")
        for path in (self.path, second):
            with closing(pair.connect(path)) as db, db:
                db.execute("INSERT INTO sfedu_archive VALUES (?,?,?)", (digest, "test", b"test"))
            archive.review(path, digest, "НС", [], "Автор", path.stem, "Протокол")
        pair.merge(self.path, second)
        with closing(pair.connect(self.path, True)) as db:
            records = archive.history(db, digest)["НС"]
        self.assertEqual(len(archive.current(records)), 2)
        with self.assertRaises(ValueError):
            archive.review(self.path, digest, "НС", [], "Автор", "Принято", "Журнал")
        with self.assertRaises(ValueError):
            archive.review(self.path, digest, "НС", records, "", "Принято", "Журнал")
        archive.review(self.path, digest, "НС", records, "Автор", "Принято", "Журнал")
        with closing(pair.connect(self.path)) as db:
            rows = archive.history(db, digest)["НС"]
            self.assertEqual(len(rows), 3)
            self.assertEqual([r[4] for r in archive.current(rows)], ["Принято"])
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM sfedu_review")

    @unittest.skipUnless(os.getenv("SFEDU_ARCHIVE"), "Нужна внутренняя копия ЮФУ")
    def test_revision_and_tamper(self):
        source = self.root / "version.sqlite"
        source.write_bytes(Path(os.environ["SFEDU_ARCHIVE"]).read_bytes())
        first = archive.receive(self.path, source)
        with closing(sqlite3.connect(source)) as db, db:
            db.execute("UPDATE npk_links SET addr=CASE addr WHEN 'AO52' THEN 'AO53' ELSE 'AO52' END "
                       "WHERE source=8 AND sheet='Модельник 1' AND addr IN ('AO52','AO53')")
        second = archive.receive(self.path, source)
        self.assertNotEqual(first.digest, second.digest)
        self.assertEqual(sum(r[9] != 0 for r in second.npk), 2)
        with closing(sqlite3.connect(source)) as db, db:
            db.execute("UPDATE sources SET original=X'00' WHERE id=1")
        with self.assertRaisesRegex(ValueError, "Повреждён"):
            archive.receive(self.path, source)
        with closing(pair.connect(self.path, True)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sfedu_archive").fetchone(), (2,))
        self.assertEqual(archive.read(self.path, first.digest).npk, first.npk)

    @unittest.skipUnless(os.getenv("SFEDU_ARCHIVE"), "Нужна внутренняя копия ЮФУ")
    def test_window(self):
        from PySide6.QtCore import QSettings, Qt
        from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QLineEdit, QMessageBox
        from labnoc.desktop import Desktop
        from labnoc.sfedu_dialog import ArchiveDialog
        app = QApplication.instance() or QApplication([])
        window = Desktop()
        self.addCleanup(window.close)
        window.settings = QSettings(str(self.root / "settings.ini"), QSettings.IniFormat)
        window.open_database(self.path)
        source = self.root / "snapshot.sqlite"
        source.write_bytes(Path(os.environ["SFEDU_ARCHIVE"]).read_bytes())
        dialog = ArchiveDialog(window)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(source), "")), \
                patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            dialog.receive()
            dialog.receive()
        self.assertEqual(dialog.versions.count(), 1)
        self.assertEqual(dialog.npk.topLevelItemCount(), 392)
        self.assertEqual(len(dialog.data.cells), 17945)
        self.assertEqual(len(dialog.data.samples), 2904)
        field = "ПАУ_пестициды_полевой"
        self.assertEqual(dialog.labels[5, field, "E5"][-1], "Нафталин")
        self.assertEqual(dialog.labels[5, field, "E37"][-1], "γ-ГХЦГ")
        self.assertNotIn((5, field, "L37"), dialog.labels)
        self.assertTrue(all(r[9] == 0 for r in dialog.data.npk))
        self.assertEqual(sum(f is not None for k, (v, f) in dialog.data.cells.items()
                             if k in dialog.data.samples), 144)
        self.assertTrue(any(v == 0 for v, f in dialog.data.cells.values()))
        dialog.show()
        app.processEvents()
        dialog.tree.setCurrentItem(dialog.nodes[5, "Модельный ПАУ", 2025, "К", "почва", "n1"])
        self.assertEqual(dialog.cells.topLevelItemCount(), 16)
        dialog.tabs.setCurrentWidget(dialog.npk)
        dialog.npk.setCurrentItem(dialog.npk.topLevelItem(0))
        dialog.locate()
        self.assertEqual(dialog.cells.currentItem().text(0), "AO52")
        sid = dialog.cells.currentItem().data(0, Qt.UserRole)[0]
        exported = dialog.data.export(sid, self.root)
        self.assertEqual(pair.filehash(exported), pair.digest(dialog.data.sources[sid][1]))
        with self.assertRaises(FileExistsError):
            dialog.data.export(sid, self.root)

        def answer(box):
            for field, value in zip(box.findChildren(QLineEdit), ("2026 / проба 7", "Журнал", "Автор")):
                field.setText(value)
            return QDialog.Accepted

        with patch.object(QDialog, "exec", answer):
            for key in [(5, "Модельный ПАУ", "P24"), (5, "морфометрия_полевой", "H4")]:
                dialog.open_cells(*key)
                dialog.edit(True)
            dialog.tabs.setCurrentWidget(dialog.terms)
            respiration, = dialog.terms.findItems("БД / СИД", Qt.MatchExactly)
            self.assertIn("без добавления субстрата", respiration.text(3))
            self.assertIn("после внесения", respiration.text(3))
            self.assertIn("Предложено", respiration.data(0, Qt.UserRole))
            dialog.terms.setCurrentItem(dialog.terms.topLevelItem(0))
            dialog.edit(False)
        dialog.close()
        source.unlink()
        new = ArchiveDialog(window)
        self.addCleanup(new.close)
        self.assertEqual(new.terms.topLevelItem(0).text(1), "2026 / проба 7")
        linked = new.matrix.topLevelItem(1)
        self.assertEqual(linked.text(0), "Проба · 2026 / проба 7")
        col = new.sheets.index((5, "морфометрия_полевой")) + 1
        self.assertEqual(linked.text(col), "H4")
        new.follow(linked, col)
        self.assertEqual(new.cells.currentItem().text(0), "H4")
        with closing(pair.connect(self.path, True)) as db:
            self.assertEqual(pair.contract(db), (pair.HEAD, True))
            self.assertEqual(db.execute("SELECT count(*) FROM odses_observation").fetchone(), (0,))
