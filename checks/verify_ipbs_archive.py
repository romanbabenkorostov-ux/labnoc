from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from zipfile import ZipFile
from xml.etree import ElementTree as ET
import argparse,json,sqlite3
from contextlib import closing
from rdflib import Graph,Namespace,RDF,URIRef
from openpyxl import load_workbook
from jsonschema import validate
from sqlalchemy.exc import IntegrityError
from labnoc.inventory import WORD,write_json
from labnoc.provenance import register,export_revision
from labnoc import ratios, ipbs_card, search
from checks.verify_ipbs_card import CardTable


def verify_ratio_history(db, first, second, report, changed_book, changed_report, directory):
    with ThreadPoolExecutor(max_workers=2) as pool:
        counts = list(pool.map(lambda _: ratios.register(db, first, report), range(2)))
    assert counts == [9, 9]
    baseline = ratios.export(db, first)
    assert baseline["coefficients"][0]["calculated"] == 1.8
    for document in (report, changed_report):
        try:
            ratios.register(db, second, document)
        except ValueError:
            pass
        else:
            raise AssertionError("Ожидался отказ при другом хеше или расхождении коэффициента")
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM reduction_ratio WHERE revision=?", (second,)).fetchone() == (0,)
    corrected = directory / "corrected-ratio.docx"
    with ZipFile(changed_report) as original, ZipFile(corrected, "w") as updated:
        for entry in original.infolist():
            content = original.read(entry)
            if entry.filename == "word/document.xml":
                tree = ET.fromstring(content)
                cell = tree.find(WORD+"body")[428].findall(WORD+"tr")[1].findall(WORD+"tc")[1]
                nodes = list(cell.iter(WORD+"t"))
                assert "".join(n.text or "" for n in nodes).strip() == "1,8"
                for node in nodes:
                    node.text = ""
                nodes[0].text = "1,7"
                content = ET.tostring(tree, encoding="utf-8")
            updated.writestr(entry, content)
    query = dict(substance=" cu ", environment="Чернозём  обыкновенный", indicator="ипбс",
                 form="оксид", level="3 фона")
    original_search = search.search(db, **query, revision=first)
    assert [r["value"] for r in original_search["observations"]] == [85]
    empty = search.search(db, **dict(query, environment="Бурая лесная почва"))
    assert not empty["observations"] and search.read(db, empty["id"]) == empty
    third = register(db, changed_book, corrected, "Проверка", "Сверка исправленного коэффициента", second)
    assert ratios.register(db, third, corrected) == 9
    latest = search.search(db, **query)
    assert latest["revision"] == third and [r["value"] for r in latest["observations"]] == [84]
    assert search.read(db, original_search["id"]) == original_search
    assert len(latest["observations"][0]["locations"]) == 2
    new = ratios.export(db, third)["coefficients"][0]
    assert (new["micro_value"], new["nano_value"], new["calculated"], new["reported"]) == (84, 73, 27/16, 1.7)
    assert ratios.export(db, first) == baseline
    for revision, expected in ((first, "1.8"), (second, None), (third, "1.6875")):
        card = directory / "revision.html"
        ipbs_card.export(db, revision, card)
        table = CardTable()
        table.feed(card.read_text(encoding="utf-8"))
        if expected is None:
            assert len(table.rows) == 19
        else:
            assert len(table.rows) == 29 and table.rows[20][7] == expected


def verify_interrupted_revision(db, first, book, report):
    baseline = export_revision(db, first)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("""CREATE TRIGGER interrupt_revision BEFORE INSERT ON observation
                        WHEN (SELECT count(*) FROM observation WHERE revision=NEW.revision)=9
                        BEGIN SELECT RAISE(ABORT, 'stop at observation 10'); END""")
        try:
            register(db, book, report, "Проверка", "Прерывание записи", first)
        except IntegrityError as exc:
            assert str(exc.orig) == "stop at observation 10"
        else:
            raise AssertionError("Ожидалось прерывание записи на десятой строке")
        conn.execute("DROP TRIGGER interrupt_revision")
        assert conn.execute("""SELECT (SELECT count(*) FROM source), (SELECT count(*) FROM revision),
                                      (SELECT count(*) FROM observation)""").fetchone() == (2, 1, 18)
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    assert export_revision(db, first) == baseline


def verify(args, tmp_root):
    p=Path(args.sources);w=next(p.glob('данные 1*.xlsx'));d=next(p.glob('*226-312.docx'));root=Path(args.profile)
    schema=json.loads((root/'provenance.schema.json').read_text(encoding='utf8'))
    schema_context=json.loads((root/'context.jsonld').read_text(encoding='utf8'))
    assert schema_context==json.loads(Path('labnoc/odses-context.jsonld').read_text(encoding='utf8'))
    owl=Graph().parse(root/'provenance.ttl',format='turtle')
    def check_doc(doc,n):
     validate(doc,schema)
     graph=Graph().parse(data=json.dumps(doc),format='json-ld');o=Namespace(doc['@context']['@vocab'])
     assert len(set(graph.subjects(RDF.type,o.Observation)))==n
     for s,pred,v in graph:
      for term in (s,pred,v):
       if isinstance(term,URIRef) and term.startswith(o):assert (term,RDF.type,None) in owl
     return len(graph)
    check_doc(json.loads((root/'example.jsonld').read_text(encoding='utf8')),1)
    db=tmp_root/'archive.sqlite'
    rev=register(db,w,d,'Импорт архива ЛабНОЦ','Сверка таблицы 1.5.1 с книгой показателей')
    doc=export_revision(db,rev);print('RDF triples',check_doc(doc,18));assert len(doc['observations'])==18
    with TemporaryDirectory() as temp:
     t=Path(temp);db=t/'test.sqlite'
     def ingest(_):return register(db,w,d,'Проверка','Исходная редакция')
     with ThreadPoolExecutor(max_workers=2) as pool:a,b=pool.map(ingest,[1,2])
     assert a==b
     wb=load_workbook(w);wb['ИПБС оксид и нанооксид']['C4']=84;w2=t/'changed.xlsx';wb.save(w2);wb.close()
     try:register(db,w2,d,'Проверка','Несовпадение',a);raise AssertionError()
     except ValueError:pass
     d2=t/'changed.docx'
     with ZipFile(d) as zin, ZipFile(d2,'w') as zout:
      for item in zin.infolist():
       data=zin.read(item)
       if item.filename=='word/document.xml':
        tree=ET.fromstring(data);table=tree.find(WORD+'body')[423];cell=table.findall(WORD+'tr')[3].findall(WORD+'tc')[1]
        nodes=list(cell.iter(WORD+'t'));assert ''.join(k.text or '' for k in nodes).strip()=='85/73'
        for k in nodes:k.text=''
        nodes[0].text='84/73';data=ET.tostring(tree,encoding='utf-8')
       zout.writestr(item,data)
     try:register(db,w2,d2,'Проверка','Нет предшественника');raise AssertionError()
     except ValueError:pass
     verify_interrupted_revision(db, a, w2, d2)
     b=register(db,w2,d2,'Проверка','Учебное исправление',a)
     first,second=(export_revision(db,k) for k in (a,b))
     assert second['previous']==a and b!=a
     assert (second['author'], second['reason']) == ('Проверка', 'Учебное исправление')
     assert first['observations'][0]['value']==85 and second['observations'][0]['value']==84
     assert register(db,w,d,'Повтор','Проверка')==a
     check_doc(second,18)
     with closing(sqlite3.connect(db)) as conn:
      for query in ('DELETE FROM observation','UPDATE revision SET reason=reason'):
       try:conn.execute(query);raise AssertionError()
       except sqlite3.IntegrityError:pass
      assert conn.execute('select count(*) from revision').fetchone()==(2,)
     verify_ratio_history(db,a,b,d,w2,d2,t)
    print('OK: 18 значений, 36 адресов, две одновременные загрузки, исправление, защита ранее зарегистрированных значений, JSON Schema и RDF',rev)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Сверка архива ИПБС и публичного профиля ODSES")
    parser.add_argument("sources")
    parser.add_argument("profile")
    with TemporaryDirectory() as work:
        verify(parser.parse_args(), Path(work))
