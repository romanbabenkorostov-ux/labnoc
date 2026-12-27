"""Рабочие папки учебных вопросов. Образцы рядом с EXE остаются неизменными."""
from pathlib import Path
from PySide6.QtWidgets import QFileDialog, QMessageBox

FOLDERS = dict(methods="01_methods", plan="02_plan", results="03_results", team="04_team",
               find="05_find", xlsx="05_find/11_xlsx", html="05_find/12_html",
               ad="05_find/13_ad", partner="05_find/14_partner", incoming="06_incoming", ai="07_ai")


def templates():
    import sys
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "sample" / "education"
    return Path(__file__).resolve().parents[1] / "delivery" / "2026-12-26" / "sample" / "education"


def example(directory, topic, title, suffix):
    source = templates() / FOLDERS[topic] / (title + "_education" + suffix)
    if not source.is_file():
        raise ValueError(f"Восстановите файл из комплекта ЛабНОЦ: {source}")
    return target(directory, title, suffix, content=source.read_bytes())


def root(parent):
    from .sfedu_lessons import training_folder
    course = getattr(parent, "course", None)
    return course.folder if course else training_folder()


def folder(parent, topic, base=None):
    base = base or root(parent)
    settings = getattr(parent, "settings", None)
    key = "educationRoot/" + base.name
    home = Path(settings.value(key) or base / "education") if settings is not None else base / "education"
    path = home / FOLDERS[topic]
    try:
        path.mkdir(parents=True, exist_ok=True)
        from tempfile import TemporaryFile
        with TemporaryFile(dir=path):
            pass
    except OSError:
        other = QFileDialog.getExistingDirectory(parent, "Нет доступа. Выберите папку занятия")
        if not other:
            raise ValueError("Папка занятия не выбрана.")
        path = Path(other) / FOLDERS[topic]
        path.mkdir(parents=True, exist_ok=True)
        if settings is not None:
            settings.setValue(key, other)
    return path


def target(directory, title, suffix, *, content=None):
    for i in range(1, 10001):
        stem = title.replace(" ", "_") + (f"_{i:02}" if i > 1 else "") + "_education"
        path = directory / (stem + suffix)
        if content is None:
            if not any((directory / (stem + ext)).exists() for ext in
                       ((".json", ".chm", ".ai.md") if suffix in (".chm", ".json") else (suffix,))):
                return path
        elif not path.exists():
            with path.open("xb") as f:
                f.write(content)
            return path
        elif path.stat().st_size == len(content) and path.read_bytes() == content:
            return path
    raise ValueError("Выберите новую папку занятия.")


def named_order(path):
    # Внутренний UUID книги остаётся исходным. Меняем только имя нового учебного файла.
    dest = path.with_name(path.stem.replace(" ", "_") + "_education.xlsx")
    if dest.exists():
        raise FileExistsError(str(dest))
    return path.rename(dest)


def remember(page, topic, path):
    page.settings.setValue("education/" + topic, str(path))
    if hasattr(page, "last_file"):
        page.last_file.setProperty("path", str(path))
        page.last_file.setToolTip(str(path))
        page.last_file.show()


def show(page, topic):
    from .cooperation_dialog import reveal
    try:
        directory = folder(page, topic)
        last = page.settings.value("education/" + topic)
        if topic in ("incoming", "results") and page.step <= 1:
            reveal(page, page.return_file())
            return
        if last and Path(last).is_file():
            reveal(page, Path(last))
            return
        if topic == "partner":
            from .cooperation_dialog import training_catalog
            reveal(page, training_catalog(directory))
            return
        source = templates() / FOLDERS[topic]
        if not source.is_dir():
            raise ValueError(f"Восстановите учебные примеры из поставки: {source}")
        for src in source.glob("*_education.*"):
            if not src.is_file():
                continue
            # Пример выгрузки не занимает имя первого результата пользователя.
            name = "Образец_" + src.name if topic in ("xlsx", "html") else src.name
            dst = directory / name
            if not dst.exists():
                with dst.open("xb") as stream:
                    stream.write(src.read_bytes())
        reveal(page, directory / "methods_education.xlsx" if topic == "methods" else directory)
    except (OSError, ValueError) as exc:
        QMessageBox.warning(page, "Папка занятия", str(exc))
