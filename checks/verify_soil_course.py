"""Воспроизводимый маршрут от пустой книги до двух редакций."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from openpyxl import load_workbook

from labnoc import soil_course as c


class Training(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_roundtrip(self):
        for base, delta in (("Ф1", -120), ("Ф2", -175)):
            path, uid = c.create(self.root, base)
            self.assertEqual((path, uid), c.create(self.root, base))
            blank, error, first, final = [path.parent.parent / f for f in c.FILES]
            with closing(load_workbook(blank)) as book:
                for i, sheet in enumerate(book):
                    self.assertEqual(sheet.cell(1, sheet.max_column).hyperlink.location,
                                     f"'{book.sheetnames[(i+1)%4]}'!A1")
                    self.assertEqual(sheet.cell(1, sheet.max_column-1).hyperlink.location,
                                     f"'{book.sheetnames[i-1]}'!A1")
                self.assertIsNone(book[c.ex.REACTION]["D6"].value)
            with self.assertRaisesRegex(ValueError, "D4"):
                c.accept(path, uid, error)
            c.accept(path, uid, first, preview=True)
            self.assertFalse(c.summary(path, uid))
            c.accept(path, uid, first)
            with closing(load_workbook(first)) as book:
                copy = self.root / "resaved.xlsx"
                book.save(copy)
                self.assertIn("Повтор", c.accept(path, uid, copy))
                sheet = book[c.ex.REACTION]
                sheet["D6"] = 1
                book.save(copy)
                with self.assertRaisesRegex(ValueError, "E6"):
                    c.accept(path, uid, copy)
                sheet["I6"] = "кг"
                book.save(copy)
                with self.assertRaisesRegex(ValueError, "план"):
                    c.accept(path, uid, copy)
            self.assertIn("D6", c.accept(path, uid, final))
            self.assertIn("Повтор", c.accept(path, uid, first))
            rows = c.summary(path, uid)
            self.assertEqual([r[3] for r in rows], [delta+10, delta])
            self.assertIn(c.REASON, c.report(path, uid))
            self.assertIn("согласуется", c.report(path, uid))
        with self.assertRaisesRegex(ValueError, "того же задания"):
            c.accept(path, uid, self.root / "Занятие_Ф1" / c.FILES[2])

    def test_accumulation(self):
        lab = c.lab_summaries
        for base in c.CASES:
            path, uid = c.create(self.root, base)
            root = path.parent.parent
            for name in c.SUMMARIES:
                lab.receive(path, uid, root / name)
                self.assertIn("Повтор", lab.receive(path, uid, root / name))
            self.assertFalse(c.summary(path, uid))
            self.assertEqual(len(lab.reconcile(path, uid)), 4)
            for book in c.FILES[2:]:
                c.accept(path, uid, root / book)
            rows = lab.reconcile(path, uid)
            self.assertEqual(len(rows), 8)
            self.assertIn("SE отличается", rows[5][-1])
            self.assertEqual(rows[7][3:6], (5, "SD · SE 2.887", 3))
            self.assertIn("С2 — совпадает", rows[7][-1])
            source = root / "sd.xlsx"
            with closing(load_workbook(root / c.SUMMARIES[1])) as book:
                sheet = book["Сводка"]
                sheet["F3"] = None
                sheet["F4"], sheet["E4"] = "SD", 5
                book.save(source)
                lab.receive(path, uid, source)
                rows = lab.reconcile(path, uid)
                self.assertIn("± не проверено", rows[-2][-1])
                self.assertIn("С3 — совпадает", rows[-1][-1])
                sheet["E4"] = -1
                book.save(source)
                with self.assertRaisesRegex(ValueError, "E4"):
                    lab.receive(path, uid, source)
                self.assertEqual(len(lab.reconcile(path, uid)), 10)
            target = c.pair.discover(root / "merged")
            c.pair.merge(target, path)
            self.assertEqual(lab.reconcile(path, uid), lab.reconcile(target, uid))

    def test_wizard(self):
        from PySide6.QtWidgets import QApplication, QWidget
        from labnoc.soil_course_dialog import Course
        app = QApplication.instance() or QApplication([])
        parent = QWidget()
        parent.guard = lambda fn: fn()
        w = Course(parent)
        w.begin(self.root)
        for step in range(1, 9):
            w.next.click()
            if 2 <= step <= 7:
                w.action.click()
            if step == 4:
                self.assertIn("D4", w.status.text())
        self.assertEqual(w.table.topLevelItemCount(), 2)
        w.back.click()
        self.assertEqual(w.index, 7)
        w.base.setCurrentIndex(1)
        self.assertFalse(w.next.isEnabled())
        w.close()
