"""Испытания независимых лабораторных групп и выбора редакций."""
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID
from zipfile import ZipFile

from labnoc import workspace_pair as pair


class GroupPairs(unittest.TestCase):
    def test_collection(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            a,b,hub,next_hub=[pair.discover(root/n) for n in ("a","b","hub","next")]
            self.assertEqual(UUID(a.stem).version,7)
            self.assertEqual(pair.adopt(a.with_suffix(".kmz")),a)
            for db,label in ((a,"A"),(b,"B")):
                with closing(pair.connect(db)) as conn,conn:
                    conn.execute("INSERT INTO pilot_source VALUES (?,?,?)",("common","laboratory",label))
                    conn.execute("INSERT INTO pilot_source VALUES (?,?,?)",(label,"laboratory",label))
                picture=db.parent/"plot.png"
                picture.write_bytes(label.encode())
                pair.add_picture(db,picture)
            for path in (a,b):
                self.assertGreater(pair.merge(hub,path.with_suffix(".kmz")),0)
                self.assertEqual(pair.merge(hub,path),0)
            rows=pair.conflicts(hub)
            self.assertEqual(len(rows),4)
            self.assertEqual({r[3] for r in rows if r[0]=="pilot_source"},
                             {pair_id(a),pair_id(b)})
            for t,k,h,origin,active in rows:
                if origin==pair_id(b):
                    pair.choose(hub,t,k,h)
            with closing(pair.connect(hub)) as conn:
                self.assertEqual(conn.execute("SELECT id,sources FROM pilot_source ORDER BY id").fetchall(),
                                 [("A","A"),("B","B"),("common","B")])
            with ZipFile(hub.with_suffix(".kmz")) as z:
                self.assertEqual(z.read("images/plot.png"),b"B")
            self.assertGreater(pair.merge(next_hub,hub),0)
            self.assertEqual(pair.merge(next_hub,hub),0)
            self.assertEqual(pair.conflicts(next_hub),pair.conflicts(hub))
            self.assertEqual(pair.discover(hub.parent),hub)

    def test_two_group_orders_and_revisions(self):
        from checks.verify_work_order import example
        from openpyxl import load_workbook
        from labnoc.order_return import receive,read_receipt
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            hub=pair.discover(root/"collection")
            receipts=[]
            for i in (0,1):
                group=root/f"group{i}"
                group.mkdir()
                book=group/"results.xlsx"
                db,_,design,_=example(group, book,hypothesis=f"Гипотеза {i}")
                pair.adopt(db)
                with closing(load_workbook(book)) as wb:
                    for n in range(2,7):
                        wb["Результаты"].cell(n,4).value=n+i
                    wb.save(book)
                receipts.append(receive(db,book))
                pair.merge(hub,db)
                self.assertEqual(pair.merge(hub,db),0)
            rows=pair.conflicts(hub)
            versions=[r for r in rows if r[0]=="design_revision"]
            self.assertEqual(len(versions),2)
            self.assertEqual(read_receipt(hub,receipts[0])["results"][0]["value"],2)
            for i in (1,0):
                chosen=next(r for r in versions if bool(r[-1])==(i==0))
                pair.choose(hub,*chosen[:3])
                self.assertEqual(read_receipt(hub,receipts[i])["results"][0]["value"],2+i)
                with closing(pair.connect(hub)) as db:
                    self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())

    def test_kmz_and_html_figures(self):
        from labnoc.portable_html import pack,register_html
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            with ZipFile(root/"survey.kmz","w") as archive:
                archive.writestr("doc.kml",pair.KML)
            db=pair.discover(root)
            self.assertEqual(db.name,"survey.sqlite")
            card=root/"report.html"
            card.write_bytes(pack('<body><img src="data:image/png;base64,cGl4ZWxz">',card.name,"Опыт",[],[]))
            register_html(db,card)
            original=pair.filehash(db.with_suffix(".kmz"))
            register_html(db,card)
            self.assertEqual(original,pair.filehash(db.with_suffix(".kmz")))
            with ZipFile(db.with_suffix(".kmz")) as z:
                self.assertEqual(z.read("images/report/figure-1.png"),b"pixels")

    def test_contract_and_recovery(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=pair.discover(root)
            kmz=path.with_suffix(".kmz")
            kmz.rename(path.with_suffix(".kmz.pending"))
            self.assertEqual(pair.adopt(path),path)
            self.assertTrue(kmz.exists())
            foreign=root/"other.sqlite"
            with closing(sqlite3.connect(foreign)) as db:
                db.execute("CREATE TABLE unrelated(n)")
            old=foreign.read_bytes()
            with self.assertRaises(ValueError):
                pair.adopt(foreign)
            self.assertEqual(old,foreign.read_bytes())
            with self.assertRaises(ValueError):
                pair.discover(root)
            kmz.write_bytes(b"damaged")
            with self.assertRaises(ValueError):
                pair.adopt(path)


def pair_id(path):
    with closing(pair.connect(path)) as db:
        return db.execute("SELECT uid FROM pair_state").fetchone()[0]
