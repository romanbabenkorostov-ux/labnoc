"""Приёмочный маршрут для отдельной копии примера Windows-поставки."""
import json
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QFileDialog
from openpyxl import load_workbook


def check_demo(window, root):
    import base64
    from contextlib import closing
    from PySide6.QtCore import QUrl
    from PySide6.QtWidgets import QDialog, QMessageBox, QPushButton, QTextBrowser
    from labnoc.pilot_records import ODSES

    def inspect(dialog):
        browser = dialog.findChild(QTextBrowser)
        assert not browser.openLinks() and "Демоданные" in browser.toPlainText()
        for ext in ("xlsx", "html"):
            url = QUrl("demo:" + ext)
            assert f'href="{url.toString()}"' in browser.toHtml()
            target = root / ("Демо." + ext)
            with patch.object(QFileDialog, "getSaveFileName", side_effect=[
                    ("", ""), (str(target.with_suffix("")), ""), (str(target), "")]), \
                    patch.object(QMessageBox, "warning") as warning:
                browser.anchorClicked.emit(url)
                assert not target.exists()
                browser.anchorClicked.emit(url)
                assert target.is_file()
                browser.anchorClicked.emit(url)
                warning.assert_called_once()
        return QDialog.Accepted

    with patch.object(QDialog, "exec", inspect):
        next(b for b in window.findChildren(QPushButton) if b.text().startswith("Золотой путь")).click()
    html = (root / "Демо.html").read_bytes()
    assert "Демоданные" in html.decode()
    assert base64.b64decode(html.split(b";base64,", 1)[1].split(b'"', 1)[0]) == (root / "Демо.xlsx").read_bytes()
    with closing(load_workbook(root / "Демо.xlsx")) as book:
        sheet = book["Справочник"]
        assert tuple(c.value for c in sheet[3]) == ODSES["ODSES · Методики"][0]
        assert sheet["H4"].value == "Демоданные" and sheet["G5"].value == "demo:2"
        assert not any(c.value for c in sheet[7]) and book["Бланк"]["D4"].value is None


def check_methods(window, root):
    from contextlib import closing
    from PySide6.QtWidgets import QDialog, QLineEdit, QMessageBox, QPushButton, QWizard
    from labnoc import method_drafts, pilot_records

    def choose(label):
        next(b for b in window.questions.widget().findChildren(QPushButton)
             if b.accessibleName() == label).click()

    def fill(dialog):
        dialog.restart()
        page = dialog.currentPage()
        assert not page.isComplete()
        for field, value in zip(page.findChildren(QLineEdit), ("Метод А", "Азот", "мг/кг"), strict=True):
            field.setText(value)
        assert page.isComplete()
        dialog.next()
        dialog.back()
        assert dialog.currentPage().isComplete()
        dialog.next()
        dialog.next()
        return QDialog.Accepted

    choose("Описать методику")
    with patch.object(QMessageBox, "warning") as warn, patch.object(QWizard, "exec", fill):
        with patch.object(QDialog, "exec", return_value=QDialog.Rejected):
            choose("Ввести методику")
        assert not pilot_records.records(window.path, method_drafts.SECTION)[1]
        with patch.object(QDialog, "exec", return_value=QDialog.Accepted):
            choose("Ввести методику")
            warn.assert_not_called()
            assert window.section.currentText() == method_drafts.SECTION and len(window.visible) == 1
            path = root / "Карточки.xlsx"
            with closing(load_workbook(root / "Демо.xlsx")) as book:
                sheet = book["Справочник"]
                sheet["A7"], sheet["B7"], sheet["C7"] = "Метод Б", "Калий", "мг/кг"
                book["Бланк"]["D12"] = "Каков срок?"
                book.save(path)
            for _ in range(2):
                window.back.click()
                with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
                    choose("Загрузить из Excel")
                warn.assert_not_called()
                assert {r[0] for r in window.visible} == {"Метод А", "Метод Б"}
            assert "Повторов — 1" in window.status.text()
    from PySide6.QtWidgets import QPlainTextEdit, QDialogButtonBox
    window.browse(pilot_records.QUESTIONS)
    window.query.setText("Каков срок?")
    assert len(window.visible) == 1

    def write(dialog):
        save = dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Save)
        assert not save.isEnabled()
        dialog.findChild(QLineEdit).setText("Учебное письмо")
        assert not save.isEnabled()
        next(w for w in dialog.findChildren(QPlainTextEdit) if not w.isReadOnly()).setPlainText("Два дня")
        assert save.isEnabled()
        return QDialog.Accepted

    with patch.object(QMessageBox, "warning") as warn:
        window.table.selectRow(0)
        with patch.object(QDialog, "exec", return_value=QDialog.Rejected):
            window.reply_button.click()
        assert window.visible[0][6] == 0
        with patch.object(QDialog, "exec", write):
            window.reply_button.click()
        warn.assert_not_called()
        assert window.visible[0][6] == 1 and not window.visible[0][5]
    window.home()


def check_journey(window, root):
    from contextlib import closing
    from PySide6.QtWidgets import (QComboBox, QDialog, QLineEdit, QMessageBox, QPlainTextEdit,
                                   QPushButton, QSpinBox, QWizard)
    from labnoc import odses_exchange as exchange, odses_profiles as profiles

    def choose(label):
        next(b for b in window.questions.widget().findChildren(QPushButton)
             if b.accessibleName() == label).click()

    def fill(dialog):
        dialog.restart()
        for i in dialog.pageIds():
            assert dialog.currentId() == i
            page = dialog.currentPage()
            if i == 0:
                assert not page.isComplete()
            if len(dialog.pageIds()) == 4 and i == 1:
                methods = page.findChild(QComboBox)
                assert "Черновик" in methods.itemText(1)
                methods.activated.emit(1)
            for widget in page.findChildren(QLineEdit):
                if widget.accessibleName() and not widget.text():
                    widget.setText("Учебный пример")
            for widget in page.findChildren(QPlainTextEdit):
                if widget.accessibleName() == "Варианты":
                    widget.setPlainText("Контроль\nДоза 1")
                elif not widget.toPlainText():
                    widget.setPlainText("Почва")
            if "environment" in page.keys and len(dialog.pageIds()) == 2:
                from PySide6.QtWidgets import QCheckBox
                primary = page.findChild(QCheckBox)
                assert not primary.isChecked()
                primary.click()
            if "environment" in page.keys:
                def describe(box):
                    term, mode = box.findChildren(QComboBox)
                    term.setEditText("Влажность")
                    mode.setCurrentIndex(1)
                    return QDialog.Accepted

                with patch.object(QDialog, "exec", describe):
                    page.findChild(QPushButton).click()
            for widget in page.findChildren(QSpinBox):
                widget.setValue(2)
            assert page.isComplete()
            if i == 1:
                dialog.back()
                assert dialog.currentId() == 0
                dialog.next()
                assert dialog.currentPage() == page and page.isComplete()
            if i != dialog.pageIds()[-1]:
                dialog.next()
        return QDialog.Accepted

    assert window.pages.currentWidget() == window.questions
    choose("Найти опыт")
    choose("Измерения, сводки и нормативы")
    from labnoc import pilot_records
    for name, section in (("Первичные измерения", pilot_records.PRIMARY),
                          ("Все наблюдения", "ODSES · Наблюдения"),
                          ("Сводки", pilot_records.SUMMARIES),
                          ("Архивные нормативы", pilot_records.THRESHOLDS)):
        choose(name)
        assert window.section.currentText() == section and not window.trace_button.isHidden()
        window.back.click()
        assert window.questions.topic == "archive"
    window.back.click()
    assert window.questions.topic == "find"
    choose("Тему или название")
    assert window.pages.currentWidget() == window.work
    window.back.click()
    assert window.questions.topic == "find"
    window.back.click()
    assert window.questions.topic == "home"
    choose("Спланировать опыт")
    with patch.object(QWizard, "exec", fill), patch.object(QMessageBox, "warning") as warn, \
            patch.object(QFileDialog, "getExistingDirectory", return_value=str(root)):
        choose("У меня свой вопрос")
        assert window.section.currentText() == profiles.HISTORY
        assert window.table.currentRow() == 0 and "черновик" in window.visible[0][1]
        assert window.visible[0][0].startswith("Только первичные")
        window.issue_button.click()
        warn.assert_not_called()
        assert window.section.currentText() == exchange.ORDERS
        with closing(load_workbook(root / (window.query.text() + ".xlsx"))) as book:
            assert book[exchange.REACTION].max_row == 9
            assert list(book[exchange.ENVIRONMENT].values)[1:] == [
                ("1", "Почва", None, None), ("2", "Влажность", None, None),
                ("3", "Влажность, измерить", None, None)]
            assert book[exchange.REACTION]["H2"].value == "Азот"
            assert book[exchange.REACTION]["I2"].value == "мг/кг"
            assert dict(book[exchange.PASSPORT].values)["Методика"] == "Метод А"
    window.home()


def check_preview(window, root):
    from contextlib import closing
    from PySide6.QtWidgets import QMessageBox
    from labnoc import odses_exchange as exchange, odses_profiles as profiles, workspace_pair as pair

    path = window.path
    uid, _ = profiles.search(path, profiles.custom_profile("Доза", "Почва", None), "Фосфор")
    with closing(pair.connect(path, True)) as db:
        row, = [r for r in profiles.history(db)[1] if r[-1] == uid]
    fields = exchange.draft(path, row)
    fields.update(project="Тест", author="А", executor="Б", goal="Проверка",
                  method="Метод 1", unit="мг/кг", plots=2, parallels=3)
    import base64
    from labnoc.portable_html import read_package
    fields["hypothesis"] = "Доза < 5 & эффект"
    output = exchange.issue(path, uid, fields, root)
    window.section.setCurrentText(exchange.ORDERS)
    window.refresh()
    window.query.setText(output.stem)
    assert window.receipt_button.isHidden()
    window.table.selectRow(0)
    folder = root / "Планы"
    folder.mkdir()
    with patch.object(QFileDialog, "getExistingDirectory", return_value=str(folder)):
        window.publish()
    card = (folder / (output.stem + ".html")).read_bytes()
    assert fields["hypothesis"] in read_package(card)["lab:searchText"]
    assert base64.b64decode(card.split(b";base64,", 1)[1].split(b'"', 1)[0]) == output.read_bytes()
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(output), "")), \
            patch.object(QMessageBox, "exec", autospec=True):
        window.check_book()
        assert "Замечаний — 7" in window.status.text()
        from PySide6.QtWidgets import QDialog, QPlainTextEdit, QPushButton

        def correct(dialog):
            report = dialog.findChild(QPlainTextEdit)
            assert report.isReadOnly() and report.tabChangesFocus()
            assert "Среда-окружение!C2" in report.toPlainText()
            assert "Реакция-эффекты!D7" in report.toPlainText()
            with closing(load_workbook(output)) as book:
                book[exchange.ENVIRONMENT]["C2"] = "Почва"
                for n, value in enumerate((0, "следы", "<0,5", "<LOD", "<LOQ"), 2):
                    book[exchange.REACTION].cell(n, 4).value = value
                book[exchange.REACTION]["E7"] = "Нет пробы"
                book.save(output)
            next(b for b in dialog.findChildren(QPushButton) if b.text() == "Проверить снова").click()
            return dialog.result()

        with patch.object(QDialog, "exec", return_value=QDialog.Rejected):
            window.check_book(guided=True)
        assert window.section.currentText() == exchange.ORDERS
        with patch.object(QDialog, "exec", correct), patch.object(
                QFileDialog, "getOpenFileName", return_value=(str(output), "")) as pick:
            window.check_book(guided=True)
            pick.assert_called_once()
        assert "готова к приёму" in window.status.text()
        assert window.section.currentText() == exchange.ORDERS
        window.check_book()
        assert "готова к приёму" in window.status.text()
        window.check_book(guided=True)
        assert window.section.currentText() == exchange.ORDERS
        with patch.object(QMessageBox, "clickedButton", lambda box: next(
                b for b in box.buttons() if b.text() == "Принять в базу")):
            window.check_book(guided=True)
        assert window.section.currentText() == exchange.RETURNS
        assert {r[11] for r in window.visible} == set(exchange.KINDS.values())
    assert not window.receipt_button.isHidden()
    assert window.result_scope.currentData() == window.visible[0][-1]
    assert window.table.currentRow() == 0
    window.query.setText("!D5")
    assert len(window.visible) == 1
    window.table.selectRow(0)
    target = root / "Квитанция.jsonld"
    with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")), \
            patch.object(QMessageBox, "warning") as warning:
        window.receipt_button.click()
        warning.assert_not_called()
        doc = json.loads(target.read_bytes())
        assert len(doc["observations"]) == 6
        assert doc["sources"][0]["sha256"] == window.visible[0][-1]
        window.receipt_button.click()
        warning.assert_called_once()
    window.query.clear()


def check_conclusion(window, root, restart=False):
    from contextlib import closing
    from PySide6.QtWidgets import (QComboBox, QDialog, QLineEdit, QMessageBox, QPlainTextEdit,
                                   QPushButton, QTextBrowser)
    from labnoc import odses_exchange as exchange
    from labnoc.portable_html import read_package

    issued, = root.glob("????????-????-????-????-????????????.xlsx")
    target = root / "Вывод.html"
    if restart:
        window.browse(exchange.ORDERS)
        window.query.setText(issued.stem)
        window.table.selectRow(0)
        window.show_results()
    else:
        with closing(load_workbook(issued)) as book:
            for n in range(2, 5):
                book[exchange.ENVIRONMENT].cell(n, 3).value = "Учебное условие"
            for n in range(2, 9):
                book[exchange.REACTION].cell(n, 4).value = n - 2
            book[exchange.REACTION]["E9"] = "Нет пробы <пример>"
            book.save(issued)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(issued), "")), \
                patch.object(QMessageBox, "exec", autospec=True), \
                patch.object(QMessageBox, "clickedButton", lambda box: next(
                    b for b in box.buttons() if b.text() == "Принять в базу")):
            window.check_book(guided=True)
    assert len(window.visible) == 8
    assert window.visible[0][6] == 0 and window.visible[-1][6] is None
    window.query.setText("!D2")
    window.table.selectRow(0)
    assert len(window.visible) == 1
    digest = window.visible[0][-1]

    def inspect(dialog):
        def button(label):
            return next(b for b in dialog.findChildren(QPushButton) if b.text() == label)

        browser = dialog.findChild(QTextBrowser)
        assert "Нет пробы <пример>" in browser.toPlainText()
        if not restart:
            outcome = dialog.findChild(QComboBox)
            assert outcome.currentIndex() == -1
            outcome.setCurrentText("недостаточно данных")
            text = next(t for t in dialog.findChildren(QPlainTextEdit) if not t.isReadOnly())
            text.setPlainText("Нужен повтор <контроль>")
            assert not button("Записать вывод").isEnabled()
            dialog.findChild(QLineEdit).setText("Учебный автор")
            button("Записать вывод").click()
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")):
                button("Сохранить отчёт HTML…").click()
        assert "Нужен повтор <контроль>" in browser.toPlainText()
        assert "Учебный автор" in browser.toPlainText()
        return QDialog.Rejected

    with patch.object(QMessageBox, "warning") as warn, patch.object(QDialog, "exec", inspect):
        window.conclusion_button.click()
        warn.assert_not_called()
    report = read_package(target.read_bytes())
    assert report["sources"][0]["sha256"] == digest
    assert "Пропуск" in report["lab:searchText"] and "Нет пробы" in report["lab:searchText"]
    assert "Нужен повтор &lt;контроль&gt;" in target.read_text("utf8")
    window.query.clear()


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
        demo = root / "Методики"
        demo.mkdir()
        check_demo(window, demo)
        window.open_database(db)
        assert window.pages.currentWidget() == window.start
        window.start.tasks.click()
        check_methods(window, demo)
        check_journey(window, demo)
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
        check_preview(window, root)
    check_conclusion(window, root / "Методики", restart)
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(root / "demo.kmz"), "")):
        window.map_file()
    assert "Архив карты доступен" in window.status.text()
    window.settings.sync()
    (root / ("restart.json" if restart else "check.json")).write_text(
        json.dumps({"database": str(db), "received_rows": 5, "kmz": True}, ensure_ascii=False), "utf8")

def verify_charts(window, report, folder):
    from contextlib import closing
    from tempfile import TemporaryDirectory
    from PySide6.QtCore import QSettings
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QInputDialog, QMessageBox
    from openpyxl import Workbook
    from labnoc import workspace_pair as pair

    with TemporaryDirectory(dir=folder) as tmp:
        root = Path(tmp)
        window.settings = QSettings(str(root / "test.ini"), QSettings.Format.IniFormat)
        database = pair.discover(root)
        window.open_database(database)
        action, = [a for a in window.findChildren(QAction) if a.text().startswith("Диаграммы отчёта")]
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(report), "")), \
                patch.object(QInputDialog, "getItem") as choice, \
                patch.object(QFileDialog, "getOpenFileNames", return_value=([], "")) as books, \
                patch.object(QFileDialog, "getExistingDirectory", return_value="") as destination, \
                patch.object(QMessageBox, "information") as done, patch.object(QMessageBox, "warning") as warn:
            choice.return_value = ("", False)
            action.trigger()
            options = choice.call_args.args[3]
            choice.return_value = (options[1], True)
            action.trigger()
            books.assert_called_once()
            destination.assert_not_called()
            choice.return_value = (options[0], True)
            action.trigger()
            destination.assert_called_once()
            assert not list(root.glob("charts-*"))
            with closing(pair.connect(database, True)) as conn:
                assert conn.execute("SELECT count(*) FROM html_package").fetchone() == (0,)
            destination.return_value = str(root)
            action.trigger()
            warn.assert_not_called()
            done.assert_called_once()
            page, = root.glob("charts-*/*.html")
            assert window.query.text() == page.stem and window.visible
            with closing(load_workbook(page.with_suffix(".xlsx"))) as book:
                rows = list(book.active.values)[1:]
                assert sum(r[28] == "Книга не выбрана" for r in rows) == 40
            paths = []
            for name in ("2.1.xlsx", "2.3.xlsx"):
                path = root / name
                with closing(Workbook()) as fixture:
                    fixture.active.title = "Sheet1"
                    for row in rows:
                        if row[14] == name:
                            for address, value in zip((row[16], *row[21:24]), (row[8], row[5], row[18], row[19])):
                                fixture.active[address.split("!")[1]] = value
                    fixture.save(path)
                paths.append(str(path))
            books.return_value = (paths, "")
            choice.return_value = (options[1], True)
            action.trigger()
            warn.assert_not_called()
            assert done.call_count == 2
            updated, = set(root.glob("charts-*/*.xlsx")) - {page.with_suffix(".xlsx")}
            with closing(load_workbook(updated)) as book:
                assert [r[28] for r in list(book.active.values)[1:]] == ["Совпадает"] * 72
            window.settings.sync()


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
