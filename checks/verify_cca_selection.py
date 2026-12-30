import json
from pathlib import Path
import tempfile
import unittest

from labnoc import workspace_pair as pair
from labnoc.cca_selection import compare_selection


class SelectionTest(unittest.TestCase):
    def test_both_upgrade_paths(self):
        for base in ("0026_sfedu_groups","0026_cca_sheet"):
            with tempfile.TemporaryDirectory() as d:
                p=Path(d)/"db"
                pair.upgrade(p,base)
                pair.upgrade(p,pair.HEAD)
                db=pair.connect(p,True)
                try:
                    self.assertEqual(pair.ddl(db),pair.reference(pair.HEAD))
                finally:
                    db.close()

    def test_selection(self):
        source=["Азот",3,"мг/кг",2026,"К","Кущение · 0-20","Повторность 1",None,None,"Почва","G2","book.xlsx"]
        uid="01900001-1234-7000-8000-012345678901"
        row=dict(project=uid,trial=uid,observation=uid,subject=uid,plot="Д-01",variant="К",
                 file_sha256="ab"*32,sheet="Почва",cell="G2",time="2026-05-14",layer="0–20 см",
                 data_origin="transcribed",value_origin="primary",source_ref="book.xlsx · Почва!G2",
                 timing="Кущение",repeat_no=1,plant_no=None,predicate="Азот",value=3,unit="мг/кг")
        text=json.dumps(row)
        self.assertEqual(compare_selection([source],[text]),(1,1,0))
        for lines in ([],[text,text],[json.dumps(dict(row,value=4))],[json.dumps(dict(row,repeat_no=2))]):
            with self.assertRaises(ValueError):
                compare_selection([source],lines)


if __name__=="__main__":
    unittest.main()
