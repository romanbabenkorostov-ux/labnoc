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
        window.section.setCurrentText(SECTIONS[0])
        window.query.setText("Cu")
        assert window.table.rowCount() == 6
        window.table.selectRow(0)
        from labnoc.experiment_identity import catalog
        card = root / (catalog()["ipbs.html"]["uuid"]+".html")
        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(root)):
            window.publish()
        assert "data:application/vnd.openxmlformats" in card.read_text("utf8")
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(root / "selection.xlsx"), "")):
            window.save()
        wb = load_workbook(root / "selection.xlsx", read_only=True)
        try:
            assert len(list(wb.active.values)) == 7
        finally:
            wb.close()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(root / "results.xlsx"), "")):
            window.receive()
        assert window.table.rowCount() == 5
        assert len(records(db, SECTIONS[1])[1]) == 128
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(root / "demo.kmz"), "")):
        window.map_file()
    assert "Архив карты доступен" in window.status.text()
    window.settings.sync()
    (root / ("restart.json" if restart else "check.json")).write_text(
        json.dumps({"database": str(db), "received_rows": 5, "kmz": True}, ensure_ascii=False), "utf8")

def export_experiment(window,database,query,filename,output):
    from labnoc.portable_html import read_package
    window.open_database(database)
    window.section.setCurrentText("Опыты")
    window.query.setText(query)
    matches=[i for i,row in enumerate(window.visible) if row[2]==filename]
    assert len(matches)==1, (query,filename,len(matches))
    index,=matches
    uid=window.visible[index][-1]
    window.table.selectRow(index)
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as tmp, patch.object(QFileDialog,"getExistingDirectory",return_value=tmp):
        window.publish()
        artifact, = Path(tmp).glob("*.html")
        from labnoc.experiment_identity import is_uuid7
        assert is_uuid7(artifact.stem)
        output.write_bytes(artifact.read_bytes())
    assert read_package(output.read_bytes())["id"]==uid
