"""Оконная форма запроса для другой лаборатории."""
from pathlib import Path
from PySide6.QtWidgets import QDialog,QDialogButtonBox,QFileDialog,QFormLayout,QLineEdit,QLabel,QComboBox
from . import lab_request


def show(window):
    window.require_db()
    dialog=QDialog(window)
    dialog.setWindowTitle("Условия запроса другой лаборатории")
    form=QFormLayout(dialog)
    form.addRow(QLabel("Поисковый запрос: " + window.query.text(),dialog))
    fields={}
    for key,label in (("entity","Сущность / вещество *"),("environment","Среда / почва *"),
                      ("indicator","Исследуемый показатель *"),("description","Описание задачи"),
                      ("basis","Обоснование"),("hypothesis","Проверяемая гипотеза"),("unit","Единица измерения"),
                      ("method","Метод или прибор"),("sample","Проба или серия"),("control","Контроль"),
                      ("site","Участок / точка"),("investigator","Требуемая роль исполнителя"),
                      ("project_code","Проект CCA"),("method_code","Код метода CCA"),("analyte_code","Код показателя CCA")):
        fields[key]=QLineEdit(dialog)
        form.addRow(label,fields[key])
    import json
    groups=json.loads(Path(__file__).with_name("kek-design.json").read_text("utf8"))["groups"]
    presets=QComboBox(dialog)
    presets.addItem("Собственный дизайн")
    for group in groups:
        presets.addItem(group["code"]+" · "+group["description"])
    def apply_preset(index):
        if index:
            group=groups[index-1]
            for key,source in (("indicator","parameters"),("description","description"),("method","method"),("basis","basis")):
                fields[key].setText(str(group.get(source) or ""))
            fields["entity"].setText("Пивоваренный кек (отработанный кизельгур)")
    presets.activated.connect(apply_preset)
    form.insertRow(1,"Пример метода КЕК",presets)
    buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    if dialog.exec()!=QDialog.DialogCode.Accepted:
        return
    directory=QFileDialog.getExistingDirectory(window,"Папка для файла-запроса")
    if directory:
        values={k:e.text() for k,e in fields.items()}
        if presets.currentIndex():
            values["kek_group"]=groups[presets.currentIndex()-1]["code"]
        path=lab_request.write(window.path,Path(directory),values)
        window.status.setText(f"Запрос для передачи лаборатории сохранён · {path}")
