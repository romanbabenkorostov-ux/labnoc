"""Поиск по зарегистрированному ряду ИПБС с сохранением результата."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .provenance import SERIES, archive_writer, database, export_revision


def normalize(value):
    return " ".join(value.casefold().replace("ё", "е").split())


def search(path, substance, environment, indicator, *, form=None, level=None, revision=None):
    if not path.is_file():
        raise FileNotFoundError(path)
    criteria = dict(substance=substance, environment=environment, indicator=indicator)
    criteria.update({key: value for key, value in (("form", form), ("level", level)) if value is not None})
    if any(not isinstance(value, str) or not value.strip() for value in criteria.values()):
        raise ValueError("Укажите непустое значение каждого условия")
    expected = {key: normalize(value) for key, value in criteria.items()}
    with archive_writer(path) as conn:
        if revision is None:
            revision = conn.exec_driver_sql("SELECT id FROM revision WHERE series=? ORDER BY ordinal DESC LIMIT 1",
                                            (SERIES,)).scalar_one_or_none()
        elif not conn.exec_driver_sql("SELECT 1 FROM revision WHERE series=? AND id=?",
                                      (SERIES, revision)).first():
            raise ValueError("Неизвестная редакция ряда ИПБС")
        matches = []
        sources = []
        if revision:
            document = export_revision(path, revision)
            sources = document["sources"]
            matches = [obs for obs in document["observations"]
                       if all(normalize(obs[key]) == value for key, value in expected.items())]
        result = dict(id=str(uuid4()), recorded=datetime.now(timezone.utc).isoformat(), series=SERIES,
                      revision=revision, criteria=criteria, sources=sources, observations=matches)
        conn.exec_driver_sql("INSERT INTO observation_search VALUES (?,?,?,?,?)",
                             (result["id"], result["recorded"], revision, json.dumps(criteria, ensure_ascii=False),
                              json.dumps({"sources": sources, "observations": matches}, ensure_ascii=False)))
    return result


def read(path, identifier):
    if not path.is_file():
        raise FileNotFoundError(path)
    engine = database(path)
    try:
        with engine.connect() as conn:
            row = conn.exec_driver_sql("SELECT * FROM observation_search WHERE id=?", (identifier,)).mappings().one()
            return dict(id=row["id"], recorded=row["recorded"], series=SERIES, revision=row["revision"],
                        criteria=json.loads(row["criteria"]), **json.loads(row["matches"]))
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    find = commands.add_parser("find")
    find.add_argument("database", type=Path)
    for field in ("substance", "environment", "indicator"):
        find.add_argument("--" + field, required=True)
    for field in ("form", "level", "revision"):
        find.add_argument("--" + field)
    show = commands.add_parser("show")
    show.add_argument("database", type=Path)
    show.add_argument("identifier")
    args = vars(parser.parse_args())
    action, path = args.pop("action"), args.pop("database")
    result = search(path, **args) if action == "find" else read(path, args["identifier"])
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
