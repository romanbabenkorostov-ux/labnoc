"""Адресная сверка остальных листов книги 1.5 по отчёту 2024 года."""
import argparse
import hashlib
import re
from contextlib import closing
from pathlib import Path
from statistics import mean
from xml.etree import ElementTree
from zipfile import ZipFile

from openpyxl import load_workbook

from .check_ipbs import compare
from .inventory import WORD, write_json
from .report_index import text


def reduction_ratios(body, original):
    captions = [i for i, element in enumerate(body) if element.tag == WORD + "p"
                and re.match(r"^Таблица\s+1\.5\.2(?:\s|$)", text(element))]
    if len(captions) != 1:
        raise ValueError("Требуется одна подпись таблицы 1.5.2")
    pos = captions[0] + 1
    while pos < len(body) and body[pos].tag == WORD + "p" and not text(body[pos]):
        pos += 1
    if pos >= len(body) or body[pos].tag != WORD + "tbl":
        raise ValueError("Проверьте адрес таблицы коэффициентов")
    table = [[text(c) for c in r.findall(WORD + "tc")] for r in body[pos].findall(WORD + "tr")]
    if table[0][-3:] != ["3 фона", "10 фонов", "30 фонов"]:
        raise ValueError("Изменились заголовки таблицы коэффициентов")
    ratios = []
    micros = {(p["metal"], p["level"]): p for p in original if p["form"] == "оксид"}
    for nano in (p for p in original if p["form"] == "нанооксид"):
        micro = micros[nano["metal"], nano["level"]]
        row, = [i for i, cells in enumerate(table) if cells[0] == nano["metal"] + "O"]
        col = table[0].index(nano["level"])
        if micro["excel"] == 100:
            raise ValueError("Снижение для микрочастиц равно нулю")
        ratio = (100 - nano["excel"]) / (100 - micro["excel"])
        published = float(table[row][col].replace(",", "."))
        ratios.append(dict(metal=nano["metal"], level=nano["level"],
            sheet=micro["sheet"], micro_cell=micro["cell"], nano_cell=nano["cell"], calculated=ratio,
            report_block=pos+1, report_row=row+1, report_column=col+1, reported=published,
            equal_rounded=round(ratio, 1) == published))
    return ratios


def scan(workbook, report):
    original = compare(workbook, report)
    confirmed = [p for p in original if p["form"] == "нанооксид"]
    with ZipFile(report) as archive:
        body = ElementTree.fromstring(archive.read("word/document.xml")).find(WORD + "body")
    passage = text(body[451])
    pattern = (r"70 нм концентрации\s*1[.,]5, 2, 3, 5 и 10 ф\..*?сферической формы на "
               r"([\d, и]+) % от контроля, а для рваной формы на ([\d, и]+) % от контроля")
    match = re.search(pattern, passage)
    if not match:
        raise ValueError("Проверьте текст блока 452 о двух формах Cu 70 нм")
    sources = {}
    for path in (workbook, report):
        with path.open("rb") as stream:
            sources[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    results = {"sources": sources, "report_aliases": [], "workbook_pairs": [],
               "catalase_summary": [], "cu70_comparison": []}
    results["reduction_ratios"] = reduction_ratios(body, original)
    with closing(load_workbook(workbook, data_only=True)) as book:
        mixed = book["наночастицы мет.формы и оксидов"]
        soils = book["ИПБС нано 3 типа почвы"]
        for p in confirmed:
            row = mixed[p["cell"]].row
            label = mixed.cell(row - ("3 фона", "10 фонов", "30 фонов").index(p["level"]) - 1, 1).value
            if label.replace(" ", "") != "нанооксид" + p["metal"] or mixed[f"B{row}"].value != p["level"]:
                raise ValueError(f"Изменилась разметка {mixed.title}, строка {row}")
            value = mixed[p["cell"]].value
            results["report_aliases"].append(dict(p, additional_sheet=mixed.title,
                                                  additional_value=value, equal=p["equal"] and value == p["report"]))
        for index, metal in enumerate(("Cu", "Zn", "Ni")):
            base = 3 + 8 * index
            soil_base = 3 + 4 * index
            if (mixed[f"A{base}"].value.split() != ["нано", metal] or soils[f"B{soil_base}"].value != metal
                    or soils["A3"].value != "чернозем обыкновенный"):
                raise ValueError("Изменились обозначения серий металлической формы")
            for offset in range(1, 4):
                a, b = base + offset, soil_base + offset
                level = mixed[f"B{a}"].value
                v1, v2 = mixed[f"C{a}"].value, soils[f"D{b}"].value
                results["workbook_pairs"].append(dict(metal=metal, level=level, sheet1=mixed.title,
                    cell1=f"C{a}", value1=v1, sheet2=soils.title, cell2=f"D{b}", value2=v2,
                    equal=level == soils[f"C{b}"].value and v1 == v2))

        indicators = next(s for s in book if s.title.strip() == "показатели оксид и нанооксид")
        paragraph = text(body[399])
        groups = re.search(r"снижение на (\d+) и (\d+)%.*?снижение составляет (\d+) и (\d+)%", paragraph)
        if not groups or indicators["A2"].value != "активность каталазы":
            raise ValueError("Проверьте показатель и сводку в блоке 400")
        for first, percent in zip((9, 17, 5, 13), map(int, groups.groups()), strict=True):
            addresses = [f"C{r}" for r in range(first, first + 3)]
            reduction = 100 - mean(indicators[cell].value for cell in addresses)
            results["catalase_summary"].append(dict(sheet=indicators.title, cells=addresses,
                substance=indicators[f"A{first-1}"].value, calculated_reduction=reduction,
                report_block=400, reported_reduction=percent, equal_rounded=round(reduction) == percent))

        copper = book["ИПБС Cu разной формы и размеров"]
        for base, numbers, marker in zip((3, 21), match.groups(), ("сферической", "рванной"), strict=True):
            substance = copper[f"A{base}"].value
            if marker not in substance or "70 нм" not in substance:
                raise ValueError("Проверьте форму и размер частиц Cu")
            for offset, (level, reduction) in enumerate(zip(("1,5 фона", "2 фона", "3 фона", "5 фонов", "10 фонов"),
                                                           map(int, re.findall(r"\d+", numbers)), strict=True), 1):
                row = base + offset
                if copper[f"B{row}"].value != level:
                    raise ValueError(f"Проверьте уровень в B{row}")
                value = copper[f"C{row}"].value
                results["cu70_comparison"].append(dict(sheet=copper.title, cell=f"C{row}", substance=substance,
                    level=level, workbook_percent=value, report_block=452, report_reduction=reduction,
                    report_percent=100-reduction, equal_rounded=round(value) == 100-reduction))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("workbook", "report", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    write_json(args.output, scan(args.workbook, args.report))
