"""Проверка соответствия значений ИПБС в книге 1.5 и таблице 1.5.1 отчёта."""
import argparse
from contextlib import closing
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from openpyxl import load_workbook

from .inventory import WORD, write_json
from .report_index import CAPTION, text


def compare(workbook, report):
    with ZipFile(report) as archive:
        body = ET.fromstring(archive.read("word/document.xml")).find(WORD + "body")
    matching = []
    for pos, entry in enumerate(body):
        if entry.tag == WORD + "p":
            caption = CAPTION.match(text(entry))
            if caption and caption.groups() == ("Таблица", "1.5.1") and "ИПБС" in text(entry):
                matching.append(pos)
    if len(matching) != 1:
        raise ValueError("Требуется однозначная подпись таблицы 1.5.1 ИПБС")
    pos = matching[0] + 1
    while pos < len(body) and body[pos].tag == WORD + "p" and not text(body[pos]):
        pos += 1
    if pos >= len(body) or body[pos].tag != WORD + "tbl":
        raise ValueError("После подписи нет таблицы")
    table = [[text(cell) for cell in row.findall(WORD + "tc")] for row in body[pos].findall(WORD + "tr")]
    if table[1][1:4] != ["3", "10", "30"] or table[2] != ["микрочастицы/наночастицы"]:
        raise ValueError("Проверьте градации концентраций и порядок форм в отчёте")
    results = []
    with closing(load_workbook(workbook, data_only=True, read_only=True)) as book:
        sheet = book["ИПБС оксид и нанооксид"]
        for symbol, first in [("Cu", 3), ("Zn", 11), ("Ni", 19)]:
            matches = [(r, cells) for r, cells in enumerate(table, 1) if cells[0] == symbol + "O"]
            if len(matches) != 1:
                raise ValueError(f"Неоднозначная строка {symbol}O в отчёте")
            word_row, cells = matches[0]
            for form_number, prefix in enumerate(("оксид", "нанооксид")):
                base = first + 4 * form_number
                if str(sheet[f"A{base}"].value).replace(" ", "") != prefix + symbol:
                    raise ValueError(f"Проверьте обозначение вещества в A{base}")
                for offset, level in enumerate(("3 фона", "10 фонов", "30 фонов"), 1):
                    r = base + offset
                    if sheet[f"B{r}"].value != level:
                        raise ValueError(f"Изменилась концентрация в B{r}")
                    addr = f"C{r}"
                    pair = cells[offset].split("/")
                    if len(pair) != 2:
                        raise ValueError("Ожидалась пара значений микро/нано")
                    word_value = float(pair[form_number].replace(",", "."))
                    value = sheet[addr].value
                    results.append(dict(sheet=sheet.title, cell=addr, block=pos+1,
                                        table_row=word_row, table_column=offset+1,
                                        form=prefix, metal=symbol, level=level,
                                        excel=value, report=word_value, equal=value == word_value))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("workbook", "report", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    pairs = compare(args.workbook, args.report)
    write_json(args.output, pairs)
    matched = sum(p["equal"] for p in pairs)
    print(f"Совпало {matched} из {len(pairs)}")
    raise SystemExit(int(matched != len(pairs)))
