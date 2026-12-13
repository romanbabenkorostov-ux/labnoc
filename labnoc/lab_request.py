"""Межлабораторный запрос на исследование, связанный с локальным заданием."""
from contextlib import closing
from tempfile import TemporaryDirectory
from pathlib import Path
from . import experiment_store
from openpyxl import load_workbook
import json
from . import assignment, search, workspace_pair


def write(database, directory, fields):
    keys = ("entity","environment","indicator","description","basis","hypothesis","unit","method",
            "sample","control","site","investigator","project_code","method_code","analyte_code","kek_group")
    values = {k:str(fields.get(k,"")).strip() for k in keys}
    if not all(values[k] for k in ("entity","environment","indicator")):
        raise ValueError("Заполните сущность, среду и исследуемый показатель")
    terms=experiment_store.normalize(" ".join(values[k] for k in ("entity","environment","indicator"))).split()
    if any(all(term in details for term in terms) for row,details in experiment_store.entries(database)):
        raise ValueError("В архиве есть совпадение по указанным условиям. Проверьте раздел «Опыты».")
    query=search.search(database,values["entity"],values["environment"],values["indicator"])
    draft=assignment.create(database,query["id"])
    uid=workspace_pair.uuid7()
    output=directory/(uid+".xlsx")
    with TemporaryDirectory(dir=directory) as tmp:
        stage=Path(tmp)/output.name
        assignment.workbook(assignment.read(database,draft),stage)
        with closing(load_workbook(stage)) as book:
            sheet=book.create_sheet("Условия запроса")
            labels=("Сущность","Среда","Показатель","Описание задачи","Обоснование","Гипотеза",
                    "Единица","Метод","Проба","Вариант контроля","Участок или точка","Роль исполнителя",
                    "Проект CCA","Код метода CCA","Код показателя CCA","Код исследования КЕК")
            sheet.append(("UUID запроса",uid))
            for key,label in zip(keys,labels):
                sheet.append((label,values[key]))
                sheet.cell(sheet.max_row,2).data_type="s"
            book["Сущность-варианты"].append((values["entity"],))
            if values["control"]:
                book["Сущность-варианты"].append((values["control"],))
            from .design_reference import protocol
            reference=protocol(values)
            profile=book.create_sheet("ODSES")
            profile.append(("labnoc.cooperation-request/1",))
            profile.append((json.dumps({"@context":{**json.loads(Path(__file__).with_name("odses-context.jsonld").read_text("utf8"))["@context"],"lab":"urn:labnoc:odses:"},"@type":"lab:ResearchRequest",
                          "@id":"urn:uuid:"+uid,"lab:draft":draft,"lab:protocol":{"@value":reference,"@type":"@json"},
                          **{"lab:"+k:v for k,v in values.items() if v}},ensure_ascii=False),))
            book.save(stage)
        stage.replace(output)
    return output
