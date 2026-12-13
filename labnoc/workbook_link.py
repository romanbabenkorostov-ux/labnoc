"""Автономная ссылка для сохранения книги из HTML."""
import base64
from html import escape
from io import BytesIO


def workbook_link(workbook, filename):
    from .measurement_book import validate
    from .catalog_files import download_name
    filename = download_name(filename)
    validate(workbook)
    stream = BytesIO()
    workbook.save(stream)
    payload = base64.b64encode(stream.getvalue()).decode("ascii")
    mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return (f'<p><a download="{escape(filename)}" href="data:{mime};base64,{payload}">'
            'Скачать данные опыта в Excel</a></p>')
