"""Каталоги рядом с рабочей парой. Принятые книги восстанавливаются из БД."""
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory

from . import workspace_pair as pair

BASE = "База_данных"
STEPS = ("01_Постановка_задачи", "02_Дизайн_опыта", "03_Задания", "04_Полученные_данные",
         "05_Уточнения", "06_Гипотезы", "07_Модели", "08_Технологии", "09_Мониторинг", "10_Отчеты")
COMMON = ("Методики", "Оборудование", "Нормативы", "Опыты", "Обучение", "Резервные_копии", "SFEDU")


def root(path):
    if path.parent.name == BASE:
        return path.parent.parent
    return directory(path.parent, "ПочваКонтроль_" + path.stem)


def directory(parent, name):
    child = parent / name
    if child.resolve().parent != parent.resolve():
        raise ValueError("Каталог выходит за пределы рабочей папки.")
    child.mkdir(parents=True, exist_ok=True)
    return child


def setup(path):
    home = root(path)
    for name in COMMON:
        directory(home, name)
    return home


def safe(name):
    original = str(name).strip()
    value = re.sub(r"[^\w+-]+", "_", original).strip("_")
    if not value:
        raise ValueError("Введите название опыта.")
    if len(value) > 65 or re.fullmatch(r"CON|PRN|AUX|NUL|COM\d|LPT\d", value, re.I) or re.search(r'[<>:"/\\|?*]', original):
        value = value[:54] + "_" + pair.digest(original.encode())[:10]
    return value


def project(path, name):
    base = directory(directory(root(path), "Опыты"), safe(name))
    for step in STEPS:
        directory(base, step)
    return base


def experiment(sheet, year):
    from .soil_options import REPORT
    if sheet not in REPORT:
        return None
    base = REPORT[sheet][0]
    site = "НчГРЭС" if base == "Ф1" else "Батайск"
    kind = "_Микрополе" if sheet.startswith("микрополевой") else ""
    return safe(f"{base}_{site}_{year}{kind}")


def selection(path, node):
    from .sfedu_analysis import snapshot
    names = {experiment(r[9], r[3]) for r in snapshot(node).values()}
    name = next(iter(names)) if len(names) == 1 else None
    return project(path, name or "Выборка_" + node.uid)


def order(path, plan):
    name = plan["project"]
    parts = name.split(" · ")
    if len(parts) == 3 and parts[0] in ("Уточнение Ф1", "Уточнение Ф2"):
        name = experiment(parts[1], parts[2]) or name
    return project(path, name)


def order_folder(path, uid):
    with closing(pair.connect(path, True)) as db:
        row = db.execute("SELECT plan FROM odses_order WHERE id=?", (uid,)).fetchone()
    if not row:
        raise ValueError("Задание не найдено.")
    return order(path, json.loads(row[0]))


def candidates(path):
    yield path
    suffix = "" if path.is_dir() else path.suffix
    stem = path.stem if suffix else path.name
    for i in range(2, 10001):
        yield path.with_name(f"{stem}_{i:02}{suffix}")
    raise ValueError("Выберите другое имя файла.")


def version(path):
    return next(candidate for candidate in candidates(path) if not candidate.exists() and not candidate.is_symlink())


def store(target, content):
    for candidate in candidates(target):
        try:
            with candidate.open("xb") as stream:
                stream.write(content)
        except FileExistsError:
            if candidate.is_symlink() or not candidate.is_file() or candidate.read_bytes() != content:
                continue
        return candidate


def collect(path, uid):
    folder = order_folder(path, uid)
    stem = safe(uid)
    with closing(pair.connect(path, True)) as db:
        plan, book = db.execute("SELECT plan,workbook FROM odses_order WHERE id=?", (uid,)).fetchone()
        info = json.loads(plan)
        task = "\n".join(f"{key}: {info.get(field, '')}" for key, field in (
            ("Проект", "project"), ("Цель", "goal"), ("Гипотеза", "hypothesis"), ("Вопросы", "questions")))
        store(folder / STEPS[0] / (stem + ".txt"), task.encode("utf-8-sig"))
        store(folder / STEPS[1] / (stem + ".json"), json.dumps(info, ensure_ascii=False, indent=2).encode())
        last = store(folder / STEPS[2] / (stem + ".xlsx"), book)
        for table, tag in (("odses_summary", "Сводка"), ("odses_receipt", "Измерения")):
            rows = db.execute(f"SELECT workbook,digest FROM {table} WHERE order_id=? ORDER BY received,digest", (uid,))
            for i, (book, digest) in enumerate(rows, 1):
                name = f"{stem}_{tag}_{i:02}_{safe(digest)[:12]}.xlsx"
                last = store(folder / STEPS[3 if i == 1 else 4] / name, book)
    return last


def receipt(path, digest):
    with closing(pair.connect(path, True)) as db:
        uid, = db.execute("SELECT order_id FROM odses_receipt WHERE digest=?", (digest,)).fetchone()
    return collect(path, uid)


def collect_after_issue(window, target):
    from PySide6.QtWidgets import QMessageBox
    try:
        collect(window.path, target.stem)
    except (OSError, ValueError, sqlite3.Error) as exc:
        QMessageBox.warning(window, "Задание выдано", f"Сохранено в {target}. Для повторной выгрузки откройте «Файлы опыта…». {exc}")


def archive_copy(path, digest):
    with closing(pair.connect(path, True)) as db:
        name, raw = db.execute("SELECT name,content FROM sfedu_archive WHERE digest=?", (digest,)).fetchone()
    if pair.digest(raw) != digest:
        raise ValueError("Повреждён исходный архив ЮФУ.")
    if Path(name).name != name or ":" in name or Path(name).is_reserved() or not name.lower().endswith(".sqlite"):
        name = "ЮФУ_" + digest[:12] + ".sqlite"
    return store(directory(root(path), "SFEDU") / name, raw)


def backup(path, folder):
    pair.finish(path)
    target = version(folder / datetime.now().strftime("Копия_%Y%m%d_%H%M%S"))
    with TemporaryDirectory(dir=folder) as temp:
        stage = Path(temp) / "Пара"
        stage.mkdir()
        copy = stage / path.name
        with closing(pair.connect(path, True)) as db, closing(sqlite3.connect(copy)) as dest:
            db.backup(dest)
            expected, = dest.execute("SELECT kmz FROM pair_state").fetchone()
            if dest.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise ValueError("Ошибка проверки копии SQLite.")
        kmz = shutil.copyfile(path.with_suffix(".kmz"), copy.with_suffix(".kmz"))
        if pair.filehash(kmz) != expected:
            raise ValueError("Карта изменилась во время копирования. Повторите копирование.")
        stage.rename(target)
    return target
