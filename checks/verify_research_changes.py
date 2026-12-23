"""Исправление одной исходной строки учебного выпуска K-04."""
from contextlib import closing
from unittest import TestCase

from checks import verify_odses_team
from checks.verify_research_release import scenario
from labnoc import odses_conclusion as conclusion, odses_exchange as exchange, odses_team as team
from labnoc import research_changes as changes, research_release as release, workspace_pair as pair


def correct(sample, value=351, digest=None):
    if not digest:
        sample.fill(sample.file, 303, value)
        digest = exchange.receive(sample.path, sample.file)
    key = sample.keys[1]
    row = sample.state()[key]
    chosen = next(k for k, records in row["versions"].items() if records[0]["receipt"] == digest)
    team.resolve(sample.path, sample.uid, key, row, chosen, "Координатор", sample.person, "Сверено с журналом")
    conclusion.register(sample.path, digest, 0, "поисковый опыт", "Уточнено по журналу", "Автор 1",
                        baseline="urn:uuid:" + sample.keys[0] if value is not None else "")
    return digest


class Changes(TestCase):
    def setUp(self):
        self.s = verify_odses_team.Team()
        self.s.setUp()
        self.addCleanup(self.s.doCleanups)
        self.fields, self.selected = scenario(self.s)
        self.uid, self.raw = release.publish(self.s.path, self.fields, self.selected)
        self.old = release.unpack(self.raw)

    def project(self):
        with closing(pair.connect(self.s.path, True)) as db:
            return release.prepare(db, self.s.path, self.fields, self.selected, self.uid)

    def test_correct(self):
        s = self.s
        self.assertIn("измерений, выводов и паспорта нет", changes.describe(self.old, self.project()))
        with closing(pair.connect(s.path, True)) as db:
            self.assertFalse(changes.pending(db, self.old))
            s.fill(s.file, 303, 351)
            digest = exchange.receive(s.path, s.file)
            warning = changes.pending(db, self.old)
            self.assertIn("Нужна сверка", warning)
            self.assertIn("351", warning)
            self.assertNotIn("D2", warning)
        with self.assertRaisesRegex(ValueError, "Сверьте"):
            self.project()
        self.selected[0] = (correct(s, digest=digest), 1)
        project = self.project()
        text = changes.describe(self.old, project)
        for word in ("336", "351", "диаграммы", "10,9", "15,8", "Различие двух вариантов", "Уточнено"):
            self.assertIn(word, text)
        self.assertNotIn(s.keys[0], text)
        self.assertNotIn("Учебный опыт 2", text)
        self.assertIn("Проверьте прежний текст синтеза", text)
        self.assertNotIn("Нет второй пробы", text)
        token = release.revision_token(project)
        self.fields["Синтез результатов"] = "Новая авторская формулировка"
        with self.assertRaisesRegex(ValueError, "После просмотра"):
            release.publish(s.path, self.fields, self.selected, self.uid, reviewed=token)
        _, raw = release.publish(s.path, self.fields, self.selected, self.uid,
                                 reviewed=release.revision_token(self.project()))
        self.assertEqual(release.unpack(raw)["previous"], self.uid)
        with closing(pair.connect(s.path, True)) as db:
            self.assertEqual(release.archive(db, self.uid)[0], self.raw)
            self.assertEqual(db.execute("SELECT count(*) FROM research_release").fetchone()[0], 2)

    def test_zero_and_missing(self):
        self.selected[0] = (correct(self.s, None), 1)
        text = changes.describe(self.old, self.project())
        for part in ("Пропуск", "Нет пробы", "без сравнения"):
            self.assertIn(part, text)
        project = self.project()
        row = project["items"][1]["receipt"]["observations"][0]
        self.assertEqual(row["value"], 0)
        row["reason"] = "Проверено"
        explanation = changes.describe(self.old, dict(project, items=[self.old["items"][0], project["items"][1]]))
        self.assertIn("Проверено", explanation)
        self.assertNotIn("диаграммы", explanation)
        self.assertNotIn("Сравнение и формулы", explanation)
