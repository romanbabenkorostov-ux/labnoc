"""Подготовить локальную переносимую копию рабочей пары без workspace.json."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

from labnoc import project_files as files, workspace_pair as pair, soil_options, sfedu_scenarios


def prepare(app, source):
    dest = app / "ПочваКонтроль"
    if not (app / "soilcontrol.exe").is_file() or (app / "workspace.json").exists() or dest.exists():
        raise ValueError("Нужна новая папка программы без рабочей базы и workspace.json.")
    if any(p.suffix.lower() in (".sqlite", ".sqlite3", ".db", ".kmz") for p in app.iterdir()):
        raise ValueError("В папке программы уже есть рабочая пара.")
    with TemporaryDirectory(dir=app) as temp:
        staging = Path(temp)
        copied = files.backup(source, staging)
        copied.rename(staging / files.BASE)
        database = staging / files.BASE / source.name
        files.setup(database)
        with closing(pair.connect(database, True)) as db:
            archives = db.execute("SELECT digest,name FROM sfedu_archive").fetchall()
        for digest, name in archives:
            if name in ("SFEDU-2026-12-25-reports.sqlite", "ЮФУ-2026-12-28.sqlite"):
                files.archive_copy(database, digest)
            if name == "ЮФУ-2026-12-28.sqlite":
                _, records = soil_options.load(database, digest)
                for trial in sfedu_scenarios.trials(records):
                    if soil_options.report_trial(trial):
                        files.project(database, files.experiment(trial.sheet, trial.year))
        pair.finish(database)
        staging.rename(dest)
    return dest / files.BASE / source.name


if __name__ == "__main__":
    print(prepare(Path(sys.argv[1]), Path(sys.argv[2])))
