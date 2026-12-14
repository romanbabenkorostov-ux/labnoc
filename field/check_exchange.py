"""Optional offline check with trusted, read-only LabNOC and ODSES sources."""
import sys
from pathlib import Path
from subprocess import run
import json
work, public = map(Path, sys.argv[1:])
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from labnoc.design import export_files

doc=json.loads((work/"design.jsonld").read_bytes())
rows=json.loads((work/"one.json").read_bytes())["rows"]
exp,=rows["experiment"]
snapshot=dict(id=doc["id"].split(":")[-1], experiment=exp["id"], description=exp["name"],
              previous=None,files=[dict(file=r["name"],description=r["description"],sha256=r["digest"],
                                        bytes=int(r["bytes"])) for r in rows["document"]])
assert doc==export_files(snapshot)
run([sys.executable,"-B",public/"scripts/check_design_files.py",work/"design.jsonld"],check=True)
print("Same synthetic metadata in LabNOC Field, LabNOC and public ODSES")
