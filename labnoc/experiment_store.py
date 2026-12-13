"""Поиск в принятых карточках и точная выгрузка выбранной редакции."""
import hashlib
import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

from labnoc.portable_html import Tables, read_package, register_html


def normalize(value):
    return re.sub(r"(?<=\d),(?=\d)", ".", str(value).casefold().replace("ё","е"))


def entries(database):
    """Текст разделов и входящих в каждый опыт карточек, включая ранние выпуски."""
    records = []
    by_id = {}
    by_name = {}
    with closing(sqlite3.connect(database.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        for uid, name, raw in db.execute("SELECT id,filename,manifest FROM html_package ORDER BY filename,id"):
            doc = json.loads(raw)
            members = [m for m in doc["lab:members"] if m["lab:kind"]=="card"]
            title = doc["lab:title"]
            details = doc.get("lab:searchText")
            if details is None and not members:
                parser = Tables()
                content, = db.execute("SELECT content FROM html_package WHERE id=?",(uid,)).fetchone()
                parser.feed(content.rpartition(b'<script type="application/ld+json" id="odses">')[0].decode())
                details = " ".join(parser.words)
            sources = " ".join(s["filename"] for s in doc["sources"])
            haystack = normalize(" ".join((title,name,sources,details or "")))
            by_id[uid] = haystack
            by_name.setdefault(name,[]).append(uid)
            kind = "Архив" if name=="labnoc-complete.html" else "Опыт" if members else "Карточка"
            records.append(((title,kind,name,uid),haystack,members))
        result = []
        for row, haystack, members in records:
            if row[1]=="Опыт":
                for m in members:
                    child = m.get("lab:cardId")
                    if not child:
                        candidates = by_name.get(m["filename"],[])
                        if len(candidates)==1:
                            child=candidates[0]
                        else:
                            for candidate in candidates:
                                data,=db.execute("SELECT content FROM html_package WHERE id=?",(candidate,)).fetchone()
                                if hashlib.sha256(data).hexdigest()==m["sha256"]:
                                    child=candidate
                                    break
                    haystack += " "+by_id.get(child,"")
            result.append((row,haystack))
    return sorted(result,key=lambda item: ({"Опыт":0,"Карточка":1,"Архив":2}[item[0][1]], item[0][0],item[0][3]))


def import_directory(database, folder):
    from .catalog_files import current_path
    from .experiment_identity import catalog
    complete = current_path(folder, "labnoc-complete.html")
    if complete.is_file():
        paths = [complete, *(p for a in catalog() if a.startswith("case-") and (p := current_path(folder, a)).is_file()),
                 *sorted((folder / "history").glob("*/*.html"))]
    else:
        paths = [p for p in sorted(folder.glob("*.html")) if p.name!="index.html"]
    if not paths:
        raise ValueError("В выбранной папке нет карточек ODSES")
    for path in paths:
        register_html(database,path)
    return len(paths)


def export_selected(database, uid, output):
    if output.suffix.lower()!=".html" or output.resolve()==database.resolve():
        raise ValueError("Выберите отдельный файл .html")
    with closing(sqlite3.connect(database.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        record=db.execute("SELECT content FROM html_package WHERE id=?",(uid,)).fetchone()
    if not record or read_package(record[0])["id"]!=uid:
        raise ValueError("Выбранная редакция отсутствует или повреждена")
    with NamedTemporaryFile(dir=output.parent,delete=False) as tmp:
        staged=Path(tmp.name)
        try:
            tmp.write(record[0])
            tmp.close()
            os.replace(staged, output)
        finally:
            tmp.close()
            staged.unlink(missing_ok=True)
