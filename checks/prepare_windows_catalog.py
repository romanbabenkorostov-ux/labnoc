"""Подготовка каталога ЛабНОЦ для автономной поставки Windows."""
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from labnoc import portable_html, workspace_pair as pairs


def prepare(source, destination):
    from labnoc.catalog_files import current_path
    paths = sorted(p for p in source.glob("*.html") if p.name != "index.html")
    required = {"labnoc-complete.html", "case-element-large25.html", "case-element-small25.html"}
    if not all(current_path(source, name).is_file() for name in required):
        raise ValueError(f"В каталоге {source} отсутствуют обязательные комплекты ЛабНОЦ")
    destination.mkdir(parents=True, exist_ok=False)
    database = destination / "labnoc.sqlite"
    pairs.upgrade(database, pairs.HEAD)
    # Сначала раскрываем комплекты, затем сверяем каждый файл каталога.
    from labnoc.experiment_identity import catalog
    aliases = ["labnoc-complete.html", *(a for a in catalog() if a.startswith("case-"))]
    for path in [current_path(source, a) for a in aliases]:
        portable_html.register_html(database, path)
    with closing(sqlite3.connect(database)) as conn:
        for path in paths:
            raw = path.read_bytes()
            uid = portable_html.read_package(raw)["id"]
            found = conn.execute("SELECT content FROM html_package WHERE id=?", (uid,)).fetchone()
            if found is None:
                portable_html.register_html(database, path)
            elif found[0] != raw:
                raise ValueError(f"Расхождение с файлом {path.name}")
    import json
    history = Path(__file__).resolve().parents[1] / "spec" / "catalog-history.json"
    revisions = json.loads(history.read_text("utf8"))
    from tempfile import TemporaryDirectory
    with ZipFile(history.with_suffix(".zip")) as archive, TemporaryDirectory() as tmp:
        for entry in revisions:
            name = entry["uuid"] + ".html"
            historical = Path(tmp) / name
            historical.write_bytes(archive.read(entry["revision"].split(":")[-1]+"/"+name))
            if portable_html.register_html(database, historical) != entry["revision"]:
                raise ValueError(f"Изменилась редакция {name}")
    from labnoc import equipment
    equipment.seed(database, Path("local/ОборудованиеЮФУ.xlsx"))
    pairs.adopt(database)
    from labnoc import cooperation
    import hashlib
    public = cooperation.payload(cooperation.profiles(database))
    cooperation.compile_catalog(public, destination/"cooperation.chm")
    (destination/"cooperation.sha256").write_text(hashlib.sha256(public).hexdigest(),"ascii")
    with closing(sqlite3.connect(database)) as conn, ZipFile(database.with_suffix(".kmz")) as kmz:
        count, = conn.execute("SELECT count(*) FROM html_package").fetchone()
        figures = sum(name.startswith("images/") for name in kmz.namelist())
        if count < 622 or figures < 253 or kmz.testzip():
            raise ValueError("Проверьте иллюстрации комплекта")
        print(f"Исходных HTML: {len(paths)}, пакетов в базе: {count}, файлов иллюстраций: {figures}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    prepare(args.source, args.destination)
