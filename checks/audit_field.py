"""Inspect the public artifact, including database pages, PE strings and every XLSX member."""
import json
import re
import sqlite3
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from contextlib import closing

folder = Path(sys.argv[1])
names = {"FieldLab.exe","empty.sqlite","demo.sqlite","template.xlsx","example-demo.xlsx","example-demo.html","start.html"}
if {f.name for f in folder.iterdir()} != names:
    raise ValueError("Unexpected public payload")
def scan(data):
    for encoding in ("utf-8", "utf-16le", "cp1251"):
        for shift in range(2 if encoding == "utf-16le" else 1):
            text = data[shift:].decode(encoding, "ignore")
            if re.search(r"(?i)[a-z]:[\\/](?:users|code|labnoc|объекты|windows|temp)|\\users\\|\.pdb\b|\.cs\b|ЮФУ|Балт[иы]ка|персонал|инн организации|rq:|gh[pousr]_|github_pat_|BEGIN PRIVATE|password=|api[_-]?key=|@(?:mail|gmail)\.", text):
                raise ValueError("Review private marker in "+file.name)
for file in folder.iterdir():
    data=file.read_bytes()
    scan(data)
    if file.suffix == ".sqlite":
        with closing(sqlite3.connect(file.as_uri()+"?mode=ro", uri=True)) as db:
            assert db.execute("PRAGMA integrity_check").fetchall()==[("ok",)]
            assert db.execute("PRAGMA freelist_count").fetchone()==(0,)
            assert db.execute("PRAGMA foreign_key_check").fetchall()==[]
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            assert tables==set("library result_kind project organization researcher site soil horizon crop unit indicator method instrument experiment variant plot activity protocol instrument_use sample document measurement conclusion".split())
            assert db.execute("SELECT version,demo FROM library").fetchall()==[(2,int(file.stem=="demo"))]
            assert db.execute("SELECT count(*) FROM result_kind").fetchone()==(5,)
            for table in tables-{"library","result_kind"}:
                count=db.execute("SELECT count(*) FROM "+table).fetchone()[0]
                if file.stem=="empty":
                    assert count==0
                else:
                    assert count>0
            if file.stem=="demo":
                assert db.execute("SELECT count(*),count(distinct project) FROM experiment").fetchone()==(3,2)
                assert db.execute("SELECT distinct kind FROM measurement ORDER BY kind").fetchall()==[("демо",),("пропуск",)]
                assert db.execute("SELECT count(distinct method) FROM protocol").fetchone()==(1,)
    elif file.suffix==".xlsx":
        with zipfile.ZipFile(file) as z:
            assert sorted(z.namelist())==sorted(["[Content_Types].xml","_rels/.rels","xl/workbook.xml","xl/_rels/workbook.xml.rels","xl/worksheets/sheet1.xml"])
            for name in z.namelist():
                body=z.read(name)
                scan(body)
                ET.fromstring(body)
            assert ("ДЕМО" in body.decode()) == ("demo" in file.name)
    elif file.suffix==".html":
        assert "синтетические" in data.decode()
    else:
        assert data[:2]==b"MZ" and not zipfile.is_zipfile(file)
import subprocess
work=folder.parent/"field-test"
subprocess.run([str(folder/"FieldLab.exe"),"--reopen",str(work)],check=True,timeout=60)
one,two,without=(json.loads((work/(name+".json")).read_bytes())["rows"] for name in ("one","two","without"))
assert len(one["experiment"])==1 and len(two["experiment"])==2 and len(two["method"])==1
assert len(one["measurement"])==2 and len(one["instrument_use"])==2
assert not any(without[k] for k in ("measurement","conclusion","document"))
assert all(without[k]==one[k] for k in one if k not in ("measurement","conclusion","document"))
with closing(sqlite3.connect((work/"research.sqlite").as_uri()+"?mode=ro",uri=True)) as db:
    assert db.execute("SELECT count(*) FROM experiment").fetchone()==(3,)
    for table in one:
        selected={r["id"] for r in one[table]}
        other={r[0] for r in db.execute("SELECT id FROM "+table)}-selected
        assert not any(uid in json.dumps(one) for uid in other)
    assert "Учебный опыт 2" not in json.dumps(one,ensure_ascii=False)
with closing(sqlite3.connect((work/"backup.sqlite").as_uri()+"?mode=ro",uri=True)) as db:
    assert db.execute("PRAGMA integrity_check").fetchall()==[("ok",)]
    assert not db.execute("PRAGMA foreign_key_check").fetchall()
    assert db.execute("SELECT count(*) FROM experiment").fetchone()==(1,)
print("LabNOC Field 2: 17 acceptance points, partial export, conflict and backup checked")
