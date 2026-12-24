"""Два опыта, изменения вывода, перенос и автономные документы."""
from contextlib import closing
from base64 import b64decode, b64encode
import json
import re
import sqlite3
import subprocess
from unittest import TestCase
from zipfile import ZipFile
from xml.etree import ElementTree
from zlib import crc32

from openpyxl import load_workbook
from checks import verify_odses_team
from labnoc import odses_conclusion as conclusion, odses_exchange as ex, odses_team as team
from labnoc import research_release as release, workspace_pair as pair


def scenario(s):
    with closing(pair.connect(s.path, True)) as db:
        plan = team.order(db, s.uid)
    plan.update(project="K-04 · Учебный опыт 2", goal="Проверить наличие данных",
                method="Учебный метод 2", indicator="Фосфор")
    other = ex.issue_plan(s.path, plan, s.folder)
    s.fill(s.file, 303, 336)
    s.fill(other, 0, None)
    a, b = [ex.receive(s.path, path) for path in (s.file, other)]
    conclusion.register(s.path, a, 0, "поисковый опыт", "Различие двух вариантов", "Автор 1",
                        baseline="urn:uuid:" + s.keys[0])
    conclusion.register(s.path, b, 0, "поисковый опыт", "Нет второй пробы", "Автор 2")
    fields = dict(zip(release.FIELDS + release.APPLICATION, (
        "K-04 · Учебное исследование", "Учебная группа", "Сопоставить результаты измерений",
        "По калию разность 33 мг/кг. По фосфору сравнение невозможно.",
        "Два измерения не подтверждают эффект технологии.", "Учебный участок · запрос на оценку",
        "Оценить применимость до начала работ", "Нет описания участка и второй пробы",
        "Отложить выбор технологии до обследования", "Уточнить условия и получить вторую пробу",
        "Включение в регламент не подтверждено", "Работы не проводились",
        "Нет контрольного измерения", "Эффект не установлен")))
    return fields, [(a, 1), (b, 1)]


class Release(TestCase):
    def setUp(self):
        self.s = verify_odses_team.Team()
        self.s.setUp()
        self.addCleanup(self.s.doCleanups)
        self.fields, self.selected = scenario(self.s)

    def test_versions(self):
        s = self.s
        uid, raw = release.publish(s.path, self.fields, self.selected)
        hub = pair.discover(s.folder / "hub")
        self.assertTrue(release.accept(hub, raw))
        self.assertFalse(release.accept(hub, raw))
        with self.assertRaises(ValueError):
            release.accept(hub, raw.replace(b"build(", b"other("))
        data = release.unpack(raw)
        data["items"][0]["receipt"]["observations"][0]["value"] = 17
        with self.assertRaises(ValueError):
            release.accept(hub, release.render(data))
        a = self.selected[0][0]
        conclusion.register(s.path, a, 1, "поисковый опыт", "Исправленное обоснование", "Автор")
        with self.assertRaisesRegex(ValueError, "изменился"):
            release.publish(s.path, self.fields, self.selected, uid)
        self.selected[0] = (a, 2)
        _, revised = release.publish(s.path, self.fields, self.selected, uid)
        self.assertEqual(release.unpack(revised)["previous"], uid)
        self.assertNotIn("Исправленное", raw.decode())
        with closing(pair.connect(s.path)) as db:
            self.assertEqual(db.execute("SELECT html FROM research_release WHERE id=?", (uid,)).fetchone()[0], raw)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM research_release")
        self.assertGreater(pair.merge(hub, s.path), 0)
        with closing(pair.connect(hub)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM research_release").fetchone()[0], 2)

    def test_office(self):
        s = self.s
        self.fields[release.FIELDS[2]] = "=1+1 <script>"
        uid, raw = release.publish(s.path, self.fields, self.selected)
        script = re.search(r"<script>(.*?)</script>", raw.decode(), re.S)[1]
        js = """const document={body:{id:'test'}, createElement:()=>({click(){}})};
        const setTimeout=()=>{};""" + script + """
        for(const ext of ['docx','xlsx'])build(ext).arrayBuffer().then(
          data=>require('fs').writeFileSync('report.'+ext,new Uint8Array(data)));"""
        subprocess.run(["node", "-"], cwd=s.folder, input=js.encode(), check=True)
        with closing(load_workbook(s.folder / "report.xlsx")) as book:
            self.assertEqual(book["Опыт 1"]["B2"].value, 303)
            self.assertEqual(len(book["Опыт 1"]._charts), 1)
            self.assertIn("=B3-B2", [cell.value for cell in book["Опыт 1"]["B"]])
            self.assertEqual(book["Опыт 2"]["B2"].value, 0)
            self.assertIsNone(book["Опыт 2"]["B3"].value)
            self.assertEqual(book["Опыт 2"]["H3"].value, "Нет пробы")
            self.assertFalse(any(cell.data_type == "f" for cell in book["Выпуск"]["B"]))
        with ZipFile(s.folder / "report.docx") as archive:
            text = "".join(ElementTree.fromstring(archive.read("word/document.xml")).itertext())
            for expected in (uid, "Пропуск", "Нет пробы", "Эффект не установлен", "10,9", "=1+1 <script>"):
                self.assertIn(expected, text)

    def test_rollback(self):
        s = self.s
        _, raw = release.publish(s.path, self.fields, self.selected)
        hub = pair.discover(s.folder / "rollback")
        with closing(pair.connect(hub)) as db:
            db.execute("""CREATE TRIGGER stop AFTER INSERT ON research_release
                       BEGIN SELECT RAISE(ABORT,'stop'); END""")
            with self.assertRaises(sqlite3.IntegrityError):
                release.accept(hub, raw)
            self.assertFalse(db.execute("SELECT * FROM research_release").fetchall())

    def test_conflict(self):
        s = self.s
        s.fill(s.file, 303, 351)
        ex.receive(s.path, s.file)
        with self.assertRaisesRegex(ValueError, "Сверьте"):
            release.publish(s.path, self.fields, self.selected)
        with closing(pair.connect(s.path, True)) as db:
            self.assertFalse(db.execute("SELECT * FROM research_release").fetchall())

    def test_duplicate_input(self):
        with self.assertRaisesRegex(ValueError, "версию"):
            release.publish(self.s.path, self.fields, self.selected * 2)

    def test_equivalent_xml(self):
        uid, raw = release.publish(self.s.path, self.fields, self.selected)
        data = release.unpack(raw)
        page = raw.rpartition(release.portable_html.MARK)[0].decode()
        original = re.search(r"const office=(.*?);", page)[1]
        parts = json.loads(original)
        part = next(p for p in parts["xlsx"] if p[0] == "xl/worksheets/sheet2.xml")
        name, _, payload = part
        xml = b64decode(payload)
        self.assertIn(b">303<", xml)
        for value in (xml + b"\n", xml.replace(b">303<", b">301<")):
            part[:] = [name, crc32(value), b64encode(value).decode()]
            modified = release.package(data, page.replace(original, json.dumps(parts)))
            if value == xml + b"\n":
                self.assertEqual(release.unpack(modified)["id"], uid)
            else:
                with self.assertRaises(ValueError):
                    release.unpack(modified)
