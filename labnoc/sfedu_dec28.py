"""Ответы ЮФУ. Номер сосуда постоянен между сезонами, среднее не имеет номера."""
from collections import Counter
from contextlib import closing
from hashlib import sha256
import sqlite3

from . import sfedu_dec25 as layout

HASHES = {
    9: "ce0d83a34c914f7c64a735c115f96dcb0dad7e81dfe3164336c26b6352c30f38",
    10: layout.NOTE,
    13: "d34e9f883ba1722191f80d4d6aecbe93a28ece82753081bce832f07119ed5fa2",
}


def measurements(sources, cells):
    from .sfedu_archive import Archive
    if {i: sha256(v[1]).hexdigest() for i, v in sources.items()} != HASHES:
        raise ValueError("Требуются обе редакции ЮФУ 28.12 и записка 24.12")
    for sid in (9, 13):
        cells.update(Archive.book_cells(sid, sources[sid][1]))
    entries = list(layout.measurements(cells, sources, expected=HASHES[9]))
    counts = Counter((r[1], *r[3:6], r[7]) for r in entries)
    if len(entries) != 6587 or Counter(counts.values()) != {1: 2042, 3: 1515}:
        raise ValueError("Неполный комплект повторностей")
    controls, prepared = {}, []
    for _, sheet, addr, var, label, obj, rep, ind, unit, block, value, _ in entries:
        year = {"1 год": 2025, "2 год": 2026, None: "год не указан"}[label]
        avg = counts[sheet, var, label, obj, ind] == 1
        note = ["среднее трёх (n1)" if avg else "повторность"]
        sid = 9
        site = "НчГРЭС" if "НчГРЭС" in sheet else "Батайск"
        shared = label and var == "К" and obj in ("почва", "ризосфера")
        if shared and rep == "n1":
            # Первый файл указан авторами как источник n1 общего контроля.
            original = cells[13, sheet, addr][0]
            if value != original:
                sid, value = 13, original
                note.append("контроль из итерации 1")
        if shared:
            controls.setdefault((year, obj, ind, rep), set()).add(value)
        if block == 11 and ind.startswith("Высота"):
            unit = "см"
        if not label and block == 11:
            note.append("дубль органа" if obj == "надземная часть" else "один учёт на делянку")
            obj = "растение целиком"
        if label and block == 9 and var != "К" and value != cells[13, sheet, addr][0]:
            note.append("перестановка между итерациями")
        if not label and block == 7 and value == 0:
            note.append("ноль источника, уточнить предел")
        prepared.append((sid, sheet, addr, year, var, obj, rep, ind, unit, value, note,
                         (shared, avg, site, label)))
    for row in prepared:
        sid, sheet, addr, year, var, obj, rep, ind, unit, value, note, flags = row
        shared, avg, site, label = flags
        conflict = shared and len(controls[year, obj, ind, rep]) > 1
        if shared:
            note.append("расхождение общего контроля" if conflict else "общий контроль")
        identity = ""
        if not avg and not conflict and "дубль органа" not in note:
            scope = "Сосуд" if label else "Делянка"
            group = "общий" if shared else site
            identity = f"{scope} · ЮФУ-28 / {group} / {var} / {rep}"
        yield (*row[:10], " · ".join(note), identity)


def build(first, plus, note):
    sources = {i: (p.name, p.read_bytes()) for i, p in ((9, plus), (10, note), (13, first))}
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE sources(id INTEGER PRIMARY KEY,name TEXT,sha256 TEXT,original BLOB);
            CREATE TABLE questions(id TEXT PRIMARY KEY,topic TEXT,question TEXT);
            CREATE TABLE sfedu28(source INTEGER REFERENCES sources,sheet TEXT,addr TEXT,
                year,variant TEXT,material TEXT,rep TEXT,indicator TEXT,unit TEXT,value REAL NOT NULL,
                status TEXT,identity TEXT,PRIMARY KEY(source,sheet,addr));
        """)
        db.executemany("INSERT INTO sources VALUES (?,?,?,?)",
                       [(i, name, HASHES[i], raw) for i, (name, raw) in sources.items()])
        db.executemany("INSERT INTO sfedu28 VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", measurements(sources, {}))
        db.executemany("INSERT INTO questions VALUES (?,?,?)", [
            ("28-01", "Повторности", "ЮФУ подтвердил три независимых сосуда или делянки. Одиночный n1 — среднее трёх."),
            ("28-02", "Сроки", "Те же сосуды и нумерация в 2025 и 2026. Какой календарный год у микрополя?"),
            ("28-03", "Высота и длина", "ЮФУ подтвердил сантиметры. Числа оставлены без пересчёта."),
            ("28-04", "Контроль", "Контроль общий между моделями в пределах года и объекта. Какая серия верна при расхождении?"),
            ("28-05", "Разброс", "CF9, CF18, CF27 дают 1,03 ± 0,09 т/га по ЮФУ. Выборочное SD 0,09, SE 0,052. Уточнить ±."),
            ("28-06", "Батайск", "Подтвердите перестановку R11:AC15 и R16:AC20 в книге с плюсом."),
        ])
        db.commit()
        return db.serialize()
