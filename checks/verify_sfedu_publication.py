"""Проверка воспроизводимости выпуска и контроля подмены делянок CCA."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from labnoc import sfedu_cca, sfedu_publication as pub, sfedu_zg


class Publication(unittest.TestCase):
    def test_plots(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"cca.db"
            records = {}
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript("""
                    CREATE TABLE project(project_uuid, code);
                    CREATE TABLE project_link(project_uuid, entity_uuid, entity_table);
                    CREATE TABLE field_plot(field_plot_uuid, field_experiment_uuid, experiment_variant_uuid, code);
                    CREATE TABLE experiment_variant(experiment_variant_uuid, field_experiment_uuid, variant_code);
                    CREATE TABLE yufu_record(project_code, module, key, revision, deleted, payload);
                """)
                project, trial = str(uuid4()), str(uuid4())
                db.execute("INSERT INTO project VALUES (?, 'ZG-2026')", (project,))
                db.execute("INSERT INTO project_link VALUES (?, ?, 'field_experiment')", (project, trial))
                for i, name in enumerate(sfedu_zg.VARIANTS):
                    db.execute("INSERT INTO experiment_variant VALUES (?,?,?)", (i, trial, f"V{i}"))
                    for j in range(1, 4):
                        rep = f"Повторность {j}"
                        code, identity = sfedu_zg.plot(name, rep)
                        records[code] = (None, None, None, 2026, name, "", rep, "Зерноград", identity)
                        uid, key = str(uuid4()), f"Д-{3*i+j:02}"
                        db.execute("INSERT INTO project_link VALUES (?, ?, 'field_plot')", (project, uid))
                        db.execute("INSERT INTO field_plot VALUES (?,?,?,?)", (uid, trial, i, key))
                        db.execute("INSERT INTO yufu_record VALUES ('ZG-2026','plot',?,1,0,?)",
                                   (key, json.dumps(dict(variant=name, repeat=j))))
            self.assertEqual(len(sfedu_cca.verify(path, records)), 18)
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("UPDATE yufu_record SET payload=? WHERE key='Д-01'",
                           (json.dumps(dict(variant="К", repeat=2)),))
            with self.assertRaises(ValueError):
                sfedu_cca.verify(path, records)

    @unittest.skipUnless(os.getenv("SFEDU_REGISTRY"), "Укажите рабочую копию с моделями ЮФУ")
    def test_all_formats(self):
        from docx import Document
        from openpyxl import load_workbook
        from pptx import Presentation
        from html import unescape
        db = Path(os.environ["SFEDU_REGISTRY"])
        pages, sources, _ = pub.collect(db)
        with TemporaryDirectory() as tmp:
            target = Path(tmp)/"report"
            pub.publish(db, target)
            with self.assertRaises(FileExistsError):
                pub.publish(db, target)
            doc = Document(target/"report-3.4.docx")
            deck = Presentation(target/"report-3.4.pptx")
            html = unescape((target/"report-3.4.html").read_text("utf8"))
            book = load_workbook(target/"sources.xlsx", read_only=True)
            self.assertEqual(book.active.max_row, len(sources)+1)
            book.close()
            self.assertEqual(len(deck.slides), len(pages)+1)
            self.assertEqual(len(doc.tables), len(pages))
            for i, page in enumerate(pages):
                table = next(s.table for s in deck.slides[i+1].shapes if s.has_table)
                expected = [list(r) for r in [page.columns, *page.rows]]
                for actual in (table, doc.tables[i]):
                    self.assertEqual([[c.text for c in r.cells] for r in actual.rows], expected)
                for row in expected[1:]:
                    self.assertIn("".join(f"<td>{v}</td>" for v in row), html)
            self.assertIn("Не рекомендована", html)
            for kind in ("М", "С"):
                item = next(row for row in sources if row[0].startswith(kind))
                one, references, _ = pub.collect(db, only=item[4] or item[3])
                self.assertEqual((len(one),len(references)), (1,1))
