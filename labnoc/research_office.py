"""Содержимое частей Office Open XML. Браузер собирает архив без сети."""
from base64 import b64decode, b64encode
from html import escape
from io import BytesIO
import json
import re
from xml.etree import ElementTree
from zipfile import ZipFile
from zlib import crc32

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter


def word(paragraphs):
    body = []
    for title, text in paragraphs:
        style = '<w:b/><w:color w:val="146050"/><w:sz w:val="30"/>' if title else ""
        value = escape(str(text)).replace("\n", "</w:t><w:br/><w:t>")
        body.append(f'<w:p><w:r><w:rPr>{style}</w:rPr><w:t>{value}</w:t></w:r></w:p>')
    return {
        "[Content_Types].xml": b"""<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
          <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
          <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>""",
        "_rels/.rels": b"""<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
          <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>""",
        "word/document.xml": ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                              '<w:body>' + "".join(body) + '</w:body></w:document>').encode()
    }


def append(sheet, row):
    for value in row:
        if isinstance(value, str) and len(value) > 32767:
            raise ValueError("Текст превышает вместимость ячейки Excel.")
    sheet.append(row)
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        if cell.row == 1:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="146050")


def excel(passport, sections):
    book = Workbook()
    summary = book.active
    summary.title = "Выпуск"
    for row in [("Поле", "Содержание"), *passport]:
        append(summary, row)
    summary.column_dimensions["A"].width = 32
    summary.column_dimensions["B"].width = 90
    for i, (details, headers, rows, baseline) in enumerate(sections, 1):
        sheet = book.create_sheet(f"Опыт {i}")
        mixed = any(isinstance(row[1], str) for row in rows)
        append(sheet, (*headers, "Числа для диаграммы") if mixed else headers)
        for row in rows:
            append(sheet, (*row, None if isinstance(row[1], str) else row[1]) if mixed else row)
        last = sheet.max_row
        sheet.auto_filter.ref = sheet.dimensions
        sheet.freeze_panes = "B2"
        for col in range(1, len(headers)+1):
            sheet.column_dimensions[get_column_letter(col)].width = 28
        for row in details:
            append(sheet, row)
            sheet.merge_cells(start_row=sheet.max_row, end_row=sheet.max_row,
                              start_column=2, end_column=7)
            sheet.row_dimensions[sheet.max_row].height = 48
        if baseline:
            other = 5 - baseline
            append(sheet, ["Разность", None])
            sheet.cell(sheet.max_row, 2, f"=B{other}-B{baseline}")
            if sheet.cell(baseline, 2).value > 0:
                append(sheet, ["Относительное различие, %", None])
                sheet.cell(sheet.max_row, 2, f"=ABS(B{other}-B{baseline})/B{baseline}*100")
        if any(type(r[1]) in (float, int) for r in rows):
            chart = BarChart()
            chart.title = rows[0][2] + " · " + rows[0][3]
            chart.legend = None
            chart.add_data(Reference(sheet, min_col=len(headers)+1 if mixed else 2, min_row=2, max_row=last))
            chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=last))
            chart.display_blanks = "gap"
            sheet.add_chart(chart, f"H{last+2}")
    stream = BytesIO()
    book.save(stream)
    with ZipFile(stream) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    # Дата документа задана в паспорте. Служебное время openpyxl меняется при каждой сборке.
    parts["docProps/core.xml"] = re.sub(rb'<dcterms:(created|modified).*?</dcterms:\1>', b'', parts["docProps/core.xml"])
    return parts


def comparable(raw):
    """Сравниваем XML с учётом разной сериализации openpyxl с lxml и без него."""
    prefix, _, tail = raw.partition(b"<script>const office=")
    encoded, separator, suffix = tail.partition(b";")
    parts = json.loads(encoded)
    if set(parts) != {"docx", "xlsx"} or json.dumps(parts).encode() != encoded:
        raise ValueError("Повреждён блок документов.")
    normalized = []
    for ext in ("docx", "xlsx"):
        for name, crc, payload in parts[ext]:
            xml = b64decode(payload, validate=True)
            if (not re.fullmatch(r"[a-zA-Z0-9_./\[\]-]+", name) or type(crc) is not int
                    or crc32(xml) != crc or b"<!" in xml or b"<?" in xml.removeprefix(b'<?xml version="1.0"?>')):
                raise ValueError("Проверьте содержимое документов.")
            normalized.append((ext, name, ElementTree.canonicalize(xml, rewrite_prefixes=True)))
    return prefix, separator, normalized, suffix


def buttons(passport, sections, paragraphs):
    formats = {"docx": word(paragraphs), "xlsx": excel(passport, sections)}
    data = {ext: [[name, crc32(content), b64encode(content).decode()] for name, content in parts.items()]
            for ext, parts in formats.items()}
    return """<button onclick="build('docx')">Сформировать DOCX</button>
    <button onclick="build('xlsx')">Сформировать XLSX</button>
    <script>const office=""" + json.dumps(data) + """;
    function build(ext) {
      const files=[], index=[];
      let offset=0, size=0;
      const u16=n=>new Uint8Array([n,n>>>8]);
      const u32=n=>new Uint8Array([n,n>>>8,n>>>16,n>>>24]);
      for(const [name,crc,encoded] of office[ext]) {
        const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
        const header=[u16(20),u16(0),u16(0),u16(0),u16(33),u32(crc),
                      u32(bytes.length),u32(bytes.length),u16(name.length),u16(0)];
        files.push(u32(0x04034b50),...header,name,bytes);
        index.push(u32(0x02014b50),u16(20),...header,u16(0),u16(0),u16(0),u32(0),u32(offset),name);
        offset+=30+name.length+bytes.length;
        size+=46+name.length;
      }
      const count=u16(office[ext].length);
      const blob=new Blob([...files,...index,u32(0x06054b50),u16(0),u16(0),count,count,
                           u32(size),u32(offset),u16(0)]);
      const a=document.createElement('a');
      a.href=URL.createObjectURL(blob);
      a.download='LabNOC-'+document.body.id+'.'+ext;
      a.click();
      setTimeout(()=>URL.revokeObjectURL(a.href),30000);
      return blob;
    }</script>"""
