"""Final assembly of the independent LabNOC Field ZIP. Run after build_field.ps1."""
from pathlib import Path
import shutil
import sys
import re
import zipfile
from xml.etree import ElementTree as ET

stage, slides = map(Path, sys.argv[1:])
root = stage / "field"
source = Path(__file__).resolve().parent
assert slides.is_file()
shutil.copyfile(slides, root / "LabNOC-Field.pptx")
shutil.copyfile(source / "Guide.md", root / "Guide.md")
expected = {"FieldLab.exe","empty.sqlite","demo.sqlite","template.xlsx","example-demo.xlsx",
            "example-demo.html","start.html","LabNOC-Field.pptx","Guide.md"}
assert {p.name for p in root.iterdir()} == expected
assert all(p.is_file() and not p.is_symlink() for p in root.iterdir())
with zipfile.ZipFile(stage / "labnoc-public-x64.zip") as base:
    assert set(base.namelist()) == expected - {"Guide.md","LabNOC-Field.pptx"}
    for n in base.namelist():
        assert base.read(n)==(root/n).read_bytes()
with zipfile.ZipFile(root / "LabNOC-Field.pptx") as deck:
    assert not deck.testzip()
    assert len([n for n in deck.namelist() if re.fullmatch("ppt/slides/slide[0-9]+[.]xml",n)])==9
    for name in deck.namelist():
        body=deck.read(name)
        assert not name.endswith((".bin",".exe",".zip",".xls",".xlsx")) and "embeddings/" not in name
        if name.endswith((".rels",".xml")):
            ET.fromstring(body)
            assert b'TargetMode="External"' not in body
            assert not re.search(r"(?i)[a-z]:[\\/](users|code|labnoc|temp)|gh[pousr]_|github_pat_|password=|ЮФУ|персонал",body.decode())
    assert "Одна база исследований объединяет множество полевых опытов, общие справочники, методики, оборудование и результаты наблюдений. Каждый опыт можно передать отдельно." in deck.read("ppt/slides/slide1.xml").decode()
assert not re.search(r"(?i)[a-z]:[\\/](users|code|labnoc|temp)|gh[pousr]_|github_pat_|password=|ЮФУ", (root/"Guide.md").read_text("utf-8"))
out=stage/"labnoc-field-2.0.0-x64.zip"
with zipfile.ZipFile(out,"x",compression=zipfile.ZIP_DEFLATED) as z:
    for name in sorted(expected):
        z.write(root/name,name)
with zipfile.ZipFile(out) as z:
    assert z.testzip() is None and set(z.namelist())==expected
    for name in expected:
        assert z.read(name)==(root/name).read_bytes()
print("Verified independent LabNOC Field public archive:",out)
