"""При первом запуске и обновлении комплект дополняет независимую пару."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from labnoc import bundled_catalog, portable_html, workspace_pair as pairs


class BundledCatalog(unittest.TestCase):
    def test_existing_laboratory_and_retry(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed = pairs.discover(root / "catalog")
            target = pairs.discover(root / "laboratory")
            def add(path, name, body):
                file = root / name
                file.write_bytes(portable_html.pack(body, name, name, [], []))
                return portable_html.register_html(path, file)
            local = add(target, "local.html", "<body>Данные группы")
            shared = add(seed, "shared.html", '<img src="data:image/png;base64,Y2F0YWxvZw==">')
            seed_hash = pairs.filehash(seed.with_suffix(".kmz"))
            for _ in range(2):
                bundled_catalog.install(target, seed)
                with closing(sqlite3.connect(target)) as db:
                    ids = {r[0] for r in db.execute("SELECT id FROM html_package")}
                    self.assertEqual(ids, {local, shared})
                    uid, = db.execute("SELECT uid FROM pair_state").fetchone()
                    self.assertEqual(uid, target.stem)
                with ZipFile(target.with_suffix(".kmz")) as images:
                    self.assertEqual(images.read("images/shared/figure-1.png"), b"catalog")
            self.assertEqual(pairs.filehash(seed.with_suffix(".kmz")), seed_hash)
