"""Имена файлов выдачи и адреса восстановимых исторических редакций."""
import os
from pathlib import Path
from .experiment_identity import catalog


def download_name(name):
    key = Path(name).with_suffix(".html").name
    key = {"ipbs-1.5.1.html":"ipbs.html", "cu70-check.html":"cu70.html",
           "thresholds-3.3.html":"thresholds-2026.html", "cu70-text.html":"cu70.html"}.get(key,key)
    entry = catalog().get(key)
    return entry["uuid"] + Path(name).suffix if entry else name


def current_path(directory, alias):
    item = catalog().get(str(Path(alias).with_suffix(".html")))
    if item:
        canonical = directory / (item["uuid"] + Path(alias).suffix)
        if canonical.is_file():
            return canonical
    return directory / alias


def finalize(directory):
    index = directory / "index.html"
    text = index.read_text("utf8") if index.exists() else ""
    for alias, item in catalog().items():
        for suffix in (".html", ".xlsx"):
            old = Path(alias).with_suffix(suffix).name
            new = item["uuid"] + suffix
            source = directory / old
            if source.is_file() and source.name != new:
                os.replace(source, directory / new)
            text = text.replace('href="' + old + '"', 'href="' + new + '"')
    text_table = directory/"cu70-text.xlsx"
    if text_table.exists():
        os.replace(text_table, directory/download_name(text_table.name))
    if index.exists():
        index.write_text(text, "utf8")
