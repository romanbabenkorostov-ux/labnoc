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
            assert db.execute("SELECT name FROM sqlite_master").fetchall()==[("field_project",)]
            (flag,raw),=db.execute("SELECT demo,document FROM field_project")
            p=json.loads(raw)
            assert bool(flag)==p["demo"]==(file.stem=="demo")
            assert p["profile"]=="labnoc.field/1"
            if flag:
                assert p["title"]=="Учебный участок" and [r[4] for r in p["results"]]==["демо","пропуск"]
                assert len(p["equipment"])==len(p["methods"])==1
            else:
                assert not any(v for k,v in p.items() if k!="profile")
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
print("Public package: seven files, clean schema, demo isolated, XLSX parts checked")
