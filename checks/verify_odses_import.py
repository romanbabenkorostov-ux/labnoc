"""Приёмка импорта на копии пакета ЛабНОЦ от 14 декабря 2026 года."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

from labnoc import cooperation, odses_import, workspace_pair as pair


def verify(package, sources, plan):
    raw = package.read_bytes()
    assert pair.digest(raw) == odses_import.PILOT_DIGEST
    with TemporaryDirectory() as tmp:
        first = pair.discover(Path(tmp) / "first")
        second = pair.discover(Path(tmp) / "second")
        bad = json.loads(raw)
        bad["seed"]["observation"][0]["design_cell_id"] = bad["seed"]["design_cell"][-1]["id"]
        invalid = Path(tmp) / "invalid.json"
        invalid.write_text(json.dumps(bad), "utf8")
        try:
            odses_import.import_package(first, invalid, sources, plan)
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError("Принята ячейка другого опыта")
        with closing(pair.connect(first, True)) as db:
            assert not db.execute("SELECT 1 FROM odses_package").fetchone()
        assert odses_import.import_package(first, package, sources, plan) == 1940
        assert odses_import.import_package(first, package, sources, plan) == 0
        assert pair.merge(second, first) > 0
        assert pair.merge(second, first) == 0
        with closing(pair.connect(second, True)) as db:
            assert not db.execute("SELECT 1 FROM pair_block").fetchone()
            assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            for table, rows in json.loads(raw)["seed"].items():
                assert db.execute(f"SELECT count(*) FROM odses_{table}").fetchone()[0] == len(rows), table
            assert db.execute("SELECT count(*) FROM odses_identity").fetchone()[0] == 19
            assert db.execute("SELECT count(checksum_sha256) FROM odses_data_file").fetchone()[0] == 5
        records = cooperation.profiles(second)
        assert len(records) == 6 and records == cooperation.profiles(first)
        assert all(set(r) == {"uuid", *cooperation.FIELDS} for r in records)
        public = cooperation.payload(records).decode()
        for private in ("наиболее токсичный", "assumed_plot", "needs_review", "Лист1!", "16.2"):
            assert private not in public
        print("Проверены откат, повторная загрузка, слияние, внешние ключи и публичные карточки.")


if __name__ == "__main__":
    verify(*map(Path, sys.argv[1:]))
