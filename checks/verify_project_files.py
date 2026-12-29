"""Изолированная проверка рабочего каталога, выгрузок и копии пары."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from labnoc import desktop, lab_summaries, project_files as files, soil_course, workspace_pair as pair


class Storage(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_workspace(self):
        path = desktop.initialize(self.root)
        home = self.root / "ПочваКонтроль"
        self.assertEqual(path.parent, home / files.BASE)
        self.assertTrue(all((home / n).is_dir() for n in files.COMMON))
        self.assertEqual(path, desktop.initialize(self.root))
        legacy = pair.discover(self.root / "legacy")
        self.assertEqual(legacy, desktop.initialize(legacy.parent))
        self.assertEqual(files.experiment("Мод с почвой Батайского полигон", 2026), "Ф2_Батайск_2026")
        self.assertNotEqual(files.experiment("микрополевой Батайский полигон", 2026), "Ф2_Батайск_2026")
        self.assertEqual(files.project(path, "../CON").parent, home / "Опыты")
        with self.assertRaises(ValueError):
            files.project(path, "...")
        dest = files.backup(path, home / "Резервные_копии")
        self.assertEqual(pair.adopt(dest / path.name), dest / path.name)
        self.assertTrue((dest / path.with_suffix(".kmz").name).exists())

    def test_revisions(self):
        path, uid = soil_course.create(self.root, "Ф2")
        dest = files.order_folder(path, uid)
        self.assertEqual(len(list(dest.iterdir())), 10)
        issued = files.collect(path, uid)
        self.assertEqual(issued.parent.name, files.STEPS[2])
        for name in soil_course.SUMMARIES:
            lab_summaries.receive(path, uid, path.parent.parent / name)
        for name in soil_course.FILES[2:]:
            soil_course.accept(path, uid, path.parent.parent / name)
        files.collect(path, uid)
        files.collect(path, uid)
        self.assertEqual(len(list((dest / files.STEPS[3]).glob("*.xlsx"))), 2)
        self.assertEqual(len(list((dest / files.STEPS[4]).glob("*.xlsx"))), 2)
        original = issued.read_bytes()
        issued.write_bytes(b"edited")
        files.collect(path, uid)
        files.collect(path, uid)
        self.assertEqual(issued.read_bytes(), b"edited")
        self.assertEqual(issued.with_name(uid + "_02.xlsx").read_bytes(), original)
        self.assertEqual(len(list(issued.parent.iterdir())), 2)

    def test_view(self):
        from PySide6.QtWidgets import QApplication
        from labnoc.project_files_dialog import Files
        app = QApplication.instance() or QApplication([])
        desktop_window = desktop.Desktop()
        desktop_window.path = desktop.initialize(self.root)
        project = files.project(desktop_window.path, "Ф1_НчГРЭС_2026")
        view = Files(desktop_window, project)
        view.show()
        app.processEvents()
        self.assertEqual(view.current(), project)
        self.assertEqual(Path(view.model.rootPath()), project)
        view.close()
        desktop_window.close()
