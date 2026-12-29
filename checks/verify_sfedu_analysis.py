"""Анализ изолирован от рабочей пары и старых редакций."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from openpyxl import load_workbook

from labnoc import sfedu_analysis as model, sfedu_archive as archive, workspace_pair as pair


class Analysis(unittest.TestCase):
    def test_transfer(self):
        from checks.verify_sfedu_factors import record
        from labnoc import sfedu_factors as factors, sfedu_models as models, sfedu_transfer as transfer
        digest = self.data.digest

        def sample(year, sheet, shift=0, unit="мг/кг"):
            uid = pair.uuid7()
            entries = []
            for i in range(9):
                variant = ("К", "А", "Б")[i//3]
                code = sheet+str(i)
                x = i + (year-2025)
                for name, value in (("X", x), ("Y", 3+2*x+shift)):
                    row = list(record(name, value, code, year, variant))
                    addr = name+str(i+1+10*(year-2025))
                    row[2], row[9], row[10] = unit, sheet, addr
                    entries.append(((1, sheet, addr), row))
            with closing(pair.connect(self.path)) as db, db:
                db.execute("INSERT INTO sfedu_analysis VALUES (?,?,?,?,?,?,?)",
                           (uid, digest, sheet, "Автор", "2026", "Тест", pair.dumps(entries)))
            return self.read()[0][uid]

        source = sample(2025, "Опыт")
        x, y = factors.series(model.snapshot(source))
        uid = models.save(self.path, digest, source, y, [x], True, "Автор", "Тест",
                          options=dict(phase="", nested=False))
        data = models.registry(self.path, digest)[uid]
        target = sample(2026, "Опыт")
        notes, rows, excluded = transfer.check(source, data, target)
        self.assertAlmostEqual(dict(notes)["MAE модели"], 0)
        self.assertEqual(dict(notes)["MAE прошлого Y"], 2)
        self.assertEqual(dict(notes)["Вне диапазона X"], 1)
        self.assertEqual(len(rows[0]), len(transfer.headers(data)))
        self.assertFalse(excluded)
        other, changed, _ = transfer.check(source, data, sample(2026, "Опыт", -10))
        self.assertEqual(dict(other)["Решение"], "Противоречит")
        self.assertEqual([r[4:7] for r in rows], [r[4:7] for r in changed])
        notes, rows, excluded = transfer.check(source, data, sample(2025, "Полигон"))
        self.assertEqual((len(rows), len(excluded)), (6, 3))
        self.assertIsNone(dict(notes)["MAE прошлого Y"])
        for bad in (source, sample(2024, "Опыт"), sample(2026, "Опыт", unit="г")):
            with self.assertRaises(ValueError):
                transfer.check(source, data, bad)
        args = (self.path, digest, uid, target.uid, "Автор")
        hypothesis = transfer.save(*args)
        self.assertEqual(transfer.save(*args), hypothesis)
        nodes, links = self.read()
        self.assertIn(uid, nodes[hypothesis].criteria)
        self.assertEqual(links[hypothesis, target.uid][0], "Поддерживает")
        self.assertEqual(links[hypothesis, source.uid][0], "Недостаточно данных")

    def test_model_registry(self):
        from labnoc import sfedu_factors as factors, sfedu_models as models
        from checks.verify_sfedu_factors import record
        entries = []
        for i in range(9):
            x, z = divmod(i, 3)
            for name, value in (("Y", 1+2*x+z), ("X", x), ("Z", z)):
                addr = name+str(i+1)
                row = list(record(name, value, i, variant=str(x)))
                row[10] = addr
                entries.append(((1, "Лист", addr), row))
        sample = pair.uuid7()
        digest = self.data.digest
        with closing(pair.connect(self.path)) as db, db:
            db.execute("INSERT INTO sfedu_analysis VALUES (?,?,?,?,?,?,?)",
                       (sample, digest, "Опыт", "Автор", "2026", "Тест", pair.dumps(entries)))
        hypothesis = model.save(self.path, self.data, "Вопрос", "Автор", "Условие")
        model.connect(self.path, digest, hypothesis, sample, "Недостаточно данных", [], "Автор", "Тест")
        node = self.read()[0][sample]
        y, x, z = factors.series(model.snapshot(node))
        def save(previous=None):
            return models.save(self.path, digest, node, y, (x, z), True, "Автор", "Тест", previous)
        with self.assertRaises(ValueError):
            save("нет")
        first = save()
        from labnoc import soil_revision
        revised = model.snapshot(node)
        key = 1, "Лист", "Y1"
        revised[key] = ("Y", 1.1, *revised[key][2:])
        preview = soil_revision.preview_models(self.path, digest, node,
                                              node._replace(selection=pair.dumps(list(revised.items()))))
        self.assertEqual(preview[0], (first, "Наблюдений", 9, 9))
        self.assertEqual(preview[-1][1], "Сравнение ограничено")
        self.assertNotEqual(preview[1][2], preview[1][3])
        second = save(first)
        one, two = [models.save(self.path, digest, node, y, keys, True, "Автор", "Проверка",
                                options=dict(nested=False, phase="")) for keys in ((x,), (x, z))]
        with closing(pair.connect(self.path)) as db:
            for sql in ("UPDATE sfedu_models SET author='А'", "DELETE FROM sfedu_models"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql)
        target = pair.discover(self.root / "copy")
        pair.merge(target, self.path)
        versions = models.registry(target, digest)
        a, b = versions[first], versions[second]
        self.assertEqual(len(versions), 4)
        self.assertEqual(b["previous"], first)
        self.assertEqual(a["hypotheses"][0][0], hypothesis)
        with closing(pair.connect(target, True)) as db:
            restored = model.graph(db, digest)[0][sample]
        models.reproduce(restored, a)
        models.reproduce(restored, versions[one])
        models.reproduce(restored, versions[two])
        self.assertGreater(models.compare(versions[one], versions[two])[0][1], 0)
        for mae in models.compare(a, b)[0][1:]:
            self.assertAlmostEqual(mae, 0)
        b["forecasts"][0][4] += 1e-14
        models.reproduce(restored, b)
        b["forecasts"][0][4] += 0.1
        with self.assertRaises(ValueError):
            models.reproduce(restored, b)
        for change in (dict(response=b["predictors"][0]), dict(nonnegative=False),
                       dict(cases=b["cases"][:-1])):
            with self.assertRaises(ValueError):
                models.compare(a, dict(b, **change))
        with self.assertRaises(ValueError):
            models.reproduce(restored, dict(a, forecasts=[]))

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = pair.discover(self.root / "work")
        self.key = (1, "Опыт", "A1")
        self.data = SimpleNamespace(
            digest=pair.digest(b"sample"), sources={1: ("Опыт.xlsx", b"")}, units={}, remarks={},
            samples={self.key: (2025, "Ф", "почва", "n1", "Пирен")},
            field={(1, "Опыт", "B2"): ("ПАУ", "К", "корни", "n1", "Пирен")},
            cells={self.key: (0, None), (1, "Опыт", "B2"): (None, "=SUM(A1:A2)")}, npk=[])
        with closing(pair.connect(self.path)) as db, db:
            db.execute("INSERT INTO sfedu_archive VALUES (?,?,?)", (self.data.digest, "demo", b"sample"))

    def read(self):
        with closing(pair.connect(self.path, True)) as db:
            return model.graph(db, self.data.digest)

    def test_merge_and_upgrade(self):
        old = self.root / "old.sqlite"
        pair.upgrade(old, "0024_sfedu_archive")
        with closing(pair.connect(old)) as db, db:
            db.execute("INSERT INTO sfedu_archive VALUES (?,?,?)", (self.data.digest, "demo", b"sample"))
        pair.adopt(old)
        hypothesis = model.save(old, self.data, "Вопрос", "Автор", "Условие")
        sample = model.save(old, self.data, "Проба", "Автор", "Состав", model.rows(self.data, {}))
        pair.merge(self.path, old)
        for path, decision in [(old, "Поддерживает"), (self.path, "Противоречит")]:
            model.connect(path, self.data.digest, hypothesis, sample, decision, [], "Автор", "Проверка")
        pair.merge(self.path, old)
        nodes, links = self.read()
        self.assertEqual(len(nodes), 2)
        state, seen = links[hypothesis, sample]
        self.assertEqual(state, model.CONFLICT)
        model.connect(self.path, self.data.digest, hypothesis, sample, "Недостаточно данных",
                      seen, "Автор", "Оба ответа")
        self.assertEqual(len(self.read()[1][hypothesis, sample][1]), 3)

    def test_graph(self):
        a, b, c = [model.save(self.path, self.data, t, "Автор", "Условие") for t in "АБВ"]
        def link(x, y, relation, seen=None):
            model.connect(self.path, self.data.digest, x, y, relation, seen or [], "Автор", "Протокол")
        link(a, b, "Уточняет")
        link(b, c, "Требует")
        for args in [(c, a, "Требует"), (a, a, "Уточняет"), (a, b, "Поддерживает"),
                     (a, b, "Исключает"), (b, "нет", "Требует")]:
            with self.assertRaises(ValueError):
                link(*args)
        _, links = self.read()
        link(a, b, model.REMOVE, links[a, b][1])
        link(c, a, "Требует")
        self.assertEqual(len(self.read()[1][a, b][1]), 2)
        with closing(pair.connect(self.path)) as db:
            self.assertEqual(model.graph(db, "другая редакция"), ({}, {}))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM sfedu_analysis")

    def test_snapshot(self):
        data = self.data
        rows = model.rows(data, {})
        self.assertEqual(list(model.select(rows, {0: ["Пирен"], 3: [2025]})), [self.key])
        self.assertEqual(len(model.select(rows, {3: [""]})), 1)
        self.assertIn("без числа 1", model.summary(rows))
        with self.assertRaises(ValueError):
            model.save(self.path, data, "Пусто", "Автор", "Проверка", {})
        uid = model.save(self.path, data, "=1+1", "Автор", "Проверка", rows)
        archive.review(self.path, data.digest, pair.dumps(self.key), [], "Автор", "Проба · 1", "Журнал")
        with self.assertRaises(ValueError):
            model.save(self.path, data, "Старая", "Автор", "Проверка", rows)
        node = self.read()[0][uid]
        self.assertEqual(model.snapshot(node), rows)
        file = self.root / "data.xlsx"
        model.export(file, data.digest, node)
        with self.assertRaises(FileExistsError):
            model.export(file, data.digest, node)
        with closing(load_workbook(file)) as book:
            self.assertEqual(book.active["B2"].value, 0)
            self.assertIsNone(book.active["B3"].value)
            self.assertEqual(book.active["M3"].data_type, "s")
            self.assertEqual(book["Паспорт"]["B1"].data_type, "s")

    @unittest.skipUnless(os.getenv("SFEDU_ARCHIVE"), "Нужна внутренняя копия ЮФУ")
    def test_window(self):
        from PySide6.QtCore import Qt, QSettings
        from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QFileDialog, QLineEdit, QPushButton
        from labnoc.sfedu_factors_dialog import FactorsDialog
        from labnoc.desktop import Desktop
        from labnoc.sfedu_dialog import ArchiveDialog
        from labnoc.sfedu_analysis_dialog import AnalysisDialog
        app = QApplication.instance() or QApplication([])
        window = Desktop()
        self.addCleanup(window.close)
        window.settings = QSettings(str(self.root / "test.ini"), QSettings.IniFormat)
        window.open_database(pair.discover(self.root / "ui"))
        parent = ArchiveDialog(window)
        self.addCleanup(parent.close)
        parent.load(Path(os.environ["SFEDU_ARCHIVE"]))
        dialog = AnalysisDialog(parent)
        dialog.show()
        app.processEvents()
        for i, value in [(0, "Пирен"), (3, 2025), (5, "ризосфера")]:
            group = dialog.filters.topLevelItem(model.FILTERS.index(i))
            next(group.child(j) for j in range(group.childCount())
                 if group.child(j).data(0, Qt.UserRole) == value).setCheckState(0, Qt.Checked)
        self.assertEqual(len(dialog.visible), 18)

        def answer(box):
            if box.windowTitle().startswith("Связь"):
                box.findChildren(QComboBox)[1].setCurrentText("Недостаточно данных")
            for edit, value in zip(box.findChildren(QLineEdit), ("Пирен", "Критерий", "Автор")):
                edit.setText(value)
            return QDialog.Accepted

        with patch.object(QDialog, "exec", answer):
            dialog.create(False)
            dialog.create(True)
            dialog.relate()
        dialog.close()
        reopened = AnalysisDialog(parent)
        self.addCleanup(reopened.close)
        self.assertEqual(len(reopened.links), 1)
        (source, target), (kind, _) = next(iter(reopened.links.items()))
        self.assertEqual(kind, "Недостаточно данных")
        self.assertFalse(reopened.nodes[source].selection)
        reopened.network.widget().findChild(QPushButton).click()
        self.assertEqual(reopened.saved.currentData(), target)
        self.assertEqual(reopened.preview.topLevelItemCount(), 18)
        factors = FactorsDialog(reopened, reopened.nodes[target])
        factors.axes[0].setCurrentText("Ф")
        self.assertEqual(len(factors.report.groups), 6)
        self.assertIn("Факторы", dict(factors.report.checks))
        path = self.root / "factors.xlsx"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            factors.export()
        with closing(load_workbook(path)) as book:
            self.assertEqual(book["Сочетания"].max_row, 7)
            self.assertEqual(book["Выборка"].max_row, 19)
            self.assertEqual(book["Достаточность"]["B3"].value, "Ф")
        factors.trace(factors.cells.topLevelItem(0), 0)
        self.assertEqual(parent.cells.currentItem().text(2), "Пирен")
