"""Проверенная пара книг Зернограда от 28.12.2026. Номер повтора не задаёт делянку."""
from contextlib import closing
from hashlib import sha256
import sqlite3
from openpyxl.utils import get_column_letter

HASHES = {
    1: "7f218cf45b5d2880bb6c1ffec817614bfab5712cdf49a07ca2c4ad8970fced63",
    2: "221caadede1507f5aba4ef606a7060197e55a1f834228611ae6e6cd95228a907",
}
REPORTS = {
    3: "6451e05a8cae5cc85e2442de07f0b380949c739e39b7d63575d6045ad057728a",
    4: "ea21a942671cec570bc468ffa6ebde85c85dedd9ba9224419c602b4ffa195530",
}
VARIANTS = ("К", "Бп", "Бг", "БП", "БП + Бп", "БП + Бг")


def plot(variant, rep):
    """Код P по порядку CCA — рабочее соответствие, не геопривязка."""
    i = VARIANTS.index(variant)
    n = ("Повторность 1", "Повторность 2", "Повторность 3").index(rep) + 1
    return f"P{3*i+n:02}", f"Делянка · ZG-2026 / V{i} / n{n}"


def measurements(sources, cells):
    from .sfedu_archive import Archive
    if {k: sha256(v[1]).hexdigest() for k, v in sources.items()} not in (HASHES, HASHES | REPORTS):
        raise ValueError("Ожидаются две исходные книги Зернограда от 28.12.2026")
    for sid in HASHES:
        cells.update(Archive.book_cells(sid, sources[sid][1]))
    for sheet, last in (("Почва", 313), ("Растения", 169)):
        for i in range(2, last + 1):
            block, indicator, unit, phase, obj, variant = (
                cells[1, sheet, f"{c}{i}"][0] for c in "ABCDEF")
            if "Микроэлементы почва" in block:
                indicator += " · " + block.split(", ")[1].split(" (")[0]
            material = f"{phase} · {obj}" if sheet == "Почва" or obj != "Зерно" else obj
            for n, col in enumerate("GHI", 1):
                key = 1, sheet, f"{col}{i}"
                yield (*key, 2026, variant, material, f"Повторность {n}", indicator, unit, cells[key][0])
    sheet = "Повторности"
    for i in range(3, 130):
        if (2, sheet, f"B{i}") not in cells:
            continue
        title, label, phase = (cells[2, sheet, f"{c}{i}"][0] for c in "ABC")
        indicator, unit = title.rsplit(", ", 1)
        variant = label.split(". ", 1)[1]
        for n in range(1, 31):
            key = 2, sheet, f"{get_column_letter(3+n)}{i}"
            yield (*key, 2026, "К" if variant == "Контроль" else variant, phase,
                   f"П{n}", indicator, unit, cells[key][0])


def build(summary, biometrics):
    sources = {i: (p.name, p.read_bytes()) for i, p in enumerate((summary, biometrics), 1)}
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE sources(id INTEGER PRIMARY KEY,name TEXT,sha256 TEXT,original BLOB);
            CREATE TABLE questions(id TEXT PRIMARY KEY,topic TEXT,question TEXT);
            CREATE TABLE zg_values(source INTEGER REFERENCES sources,sheet TEXT,addr TEXT,
                year INTEGER,variant TEXT,material TEXT,rep TEXT,indicator TEXT,unit TEXT,
                value REAL NOT NULL, PRIMARY KEY(source,sheet,addr));
        """)
        db.executemany("INSERT INTO sources VALUES (?,?,?,?)",
                       [(i, name, HASHES[i], raw) for i, (name, raw) in sources.items()])
        db.executemany("INSERT INTO zg_values VALUES (?,?,?,?,?,?,?,?,?,?)", measurements(sources, {}))
        db.executemany("INSERT INTO questions VALUES (?,?,?)", [
            ("ZG-01", "Делянки", "Как соотносятся три повторности с планом P01–P18 сезона 2025?"),
            ("ZG-02", "Биометрия", "П1–П30 измерены или восстановлены? Как распределены по делянкам?"),
            ("ZG-03", "Варианты", "Подтвердите Бп, Бг, БП, дозы, общий фон и даты внесения."),
            ("ZG-04", "Уборка", "Укажите площадь, массу, влажность, методики и шифры проб зерна."),
        ])
        db.commit()
        return db.serialize()
