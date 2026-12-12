"""Приёмочный маршрут для отдельной копии примера Windows-поставки."""
import json
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QFileDialog
from openpyxl import load_workbook


def run(window, directory, restart):
    from labnoc.desktop import SECTIONS
    from labnoc.pilot_records import records
    root = Path(directory).resolve()
    db = root / "demo.sqlite"
    if restart:
        saved = Path(window.settings.value("database"))
        assert saved == db
        window.open_database(saved)
        window.section.setCurrentText("Принятые результаты")
        assert window.table.rowCount() == 5
    else:
        window.open_database(db)
        window.query.setText("Cu")
        assert window.table.rowCount() == 6
        window.table.selectRow(0)
        card = root / "Карточка.html"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(card), "")):
            window.publish()
        assert "data:application/vnd.openxmlformats" in card.read_text("utf8")
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(root / "Выборка.xlsx"), "")):
            window.save()
        wb = load_workbook(root / "Выборка.xlsx", read_only=True)
        try:
            assert len(list(wb.active.values)) == 7
        finally:
            wb.close()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(root / "Возврат.xlsx"), "")):
            window.receive()
        assert window.table.rowCount() == 5
        assert len(records(db, SECTIONS[1])[1]) == 128
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(root / "Карта.kmz"), "")):
        window.map_file()
    assert "Архив карты доступен" in window.status.text()
    window.settings.sync()
    (root / ("перезапуск.json" if restart else "проверка.json")).write_text(
        json.dumps({"database": str(db), "received_rows": 5, "kmz": True}, ensure_ascii=False), "utf8")
