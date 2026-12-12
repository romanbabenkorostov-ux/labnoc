"""Выпуск карточки ИПБС и автономное чтение её книги в Microsoft Edge."""
import argparse
import base64
import hashlib
import json
import shutil
import subprocess
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import load_workbook

from checks.verify_ipbs_card import CardTable
from labnoc import ipbs_card
from labnoc.provenance import export_revision


def verify(browser, database, revision, output):
    document = export_revision(database, revision)
    ipbs_card.export(database, revision, output)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        page = root / "Карточка опыта.html"
        shutil.copyfile(output, page)
        # Отдельный профиль и недоступный прокси для внешних HTTP(S)-ресурсов.
        result = subprocess.run(
            [str(browser), "--headless", "--disable-gpu", "--no-first-run",
             "--disable-background-networking", "--proxy-server=127.0.0.1:0",
             f"--user-data-dir={root / 'profile'}", "--dump-dom", page.as_uri()],
            capture_output=True, check=True, timeout=90)
        dom = result.stdout.decode("utf-8")
    table = CardTable()
    table.feed(dom)
    (filename, href), = table.files
    assert filename == "ipbs-1.5.1.xlsx"
    prefix, data = href.split(",", 1)
    assert prefix == "data:application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;base64"
    payload = base64.b64decode(data, validate=True)
    with closing(load_workbook(BytesIO(payload), read_only=True)) as wb:
        passport = dict(wb["Паспорт"].values)
        assert passport["Редакция ряда"] == revision and revision in dom
        for label, src in zip(("Excel", "Word"), document["sources"], strict=True):
            assert passport[f"SHA-256 {label}"] == src["sha256"] and src["sha256"] in dom
        headers, *rows = wb["Наблюдения"].values
        assert list(headers) == table.rows[0]
        for obs, row, displayed in zip(document["observations"], rows, table.rows[1:1+len(rows)], strict=True):
            excel, word = obs["locations"]
            assert row == (obs["substance"], obs["form"], obs["level"], obs["value"], excel["sheet"],
                           excel["cell"], word["block"], word["row"], word["column"], word["component"])
            assert displayed[:3] + displayed[4:] == [str(v) for v in row[:3] + row[4:]]
            assert float(displayed[3]) == row[3]
    return dict(revision=revision, observations=len(rows), html_sha256=hashlib.sha256(output.read_bytes()).hexdigest(),
                xlsx_sha256=hashlib.sha256(payload).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser", type=Path)
    parser.add_argument("database", type=Path)
    parser.add_argument("revision")
    parser.add_argument("output", type=Path)
    print(json.dumps(verify(**vars(parser.parse_args())), ensure_ascii=False, indent=2))
