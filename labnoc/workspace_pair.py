"""Рабочая пара SQLite/KMZ. Все версии объединяемых записей сохраняются в SQLite."""
import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from functools import lru_cache
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZipFile
from xml.etree import ElementTree as ET

from alembic import command
from alembic.config import Config
from .provenance import HERE, database

HEAD = "0031_soil_availability"
FORMAT = "labnoc.pair/1"
PREFIX = "_soilcontrol/"
KML = b'<kml xmlns="http://www.opengis.net/kml/2.2"><Document/></kml>'
META = {
    "pair_priority": "CREATE TABLE pair_priority(t TEXT,k TEXT,n INTEGER NOT NULL,PRIMARY KEY(t,k))",
    "pair_block": "CREATE TABLE pair_block(t TEXT,k TEXT,reason TEXT NOT NULL,PRIMARY KEY(t,k))",
    "pair_state": "CREATE TABLE pair_state(uid TEXT PRIMARY KEY, format TEXT NOT NULL, kmz TEXT NOT NULL)",
    "pair_value": "CREATE TABLE pair_value(t TEXT,k TEXT,h TEXT,payload TEXT NOT NULL,PRIMARY KEY(t,k,h))",
    "pair_origin": "CREATE TABLE pair_origin(t TEXT,k TEXT,h TEXT,origin TEXT,PRIMARY KEY(t,k,h,origin))",
    "pair_choice": "CREATE TABLE pair_choice(t TEXT,k TEXT,h TEXT NOT NULL,PRIMARY KEY(t,k))",
}
NATURAL = {"revision": ("series","ordinal"), "design_revision": ("experiment","ordinal"),
           "order_return": ("order_id","ordinal"), "conclusion": ("receipt","ordinal"),
           "assignment_draft": ("search_id",), "work_order": ("draft","design")}


def uuid7():
    return str(UUID(int=((time.time_ns()//1000000)<<80) | (7<<76) | (secrets.randbits(12)<<64)
                    | (2<<62) | secrets.randbits(62)))


def dumps(data):
    return json.dumps(data, ensure_ascii=False, separators=(",",":"), allow_nan=False)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def filehash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def ident(name):
    return '"' + name.replace('"','""') + '"'


def upgrade(path, revision):
    engine = database(path)
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            cfg = Config()
            cfg.set_main_option("script_location",str(HERE/"migrations").replace("%","%%"))
            cfg.attributes["connection"] = conn
            command.upgrade(cfg,revision)
    finally:
        engine.dispose()


def ddl(db):
    return {name: sql for name,sql in db.execute("SELECT name,sql FROM sqlite_master WHERE sql IS NOT NULL "
                                                 "AND name NOT LIKE 'sqlite_%'")}


@lru_cache(maxsize=16)
def reference(revision):
    if revision not in {p.stem for p in (HERE/"migrations"/"versions").glob("*.py")}:
        raise ValueError(f"Неизвестная редакция схемы: {revision}")
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"ref.sqlite"
        upgrade(path, revision)
        with closing(sqlite3.connect(path)) as db:
            return ddl(db)


def connect(path, readonly=False):
    mode = "ro" if readonly else "rw"
    db = sqlite3.connect(path.resolve().as_uri()+"?mode="+mode, uri=True, timeout=30)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    return db


def contract(db):
    if db.execute("PRAGMA quick_check").fetchone()!=("ok",):
        raise ValueError("Повреждена SQLite")
    schema = ddl(db)
    if "alembic_version" not in schema:
        raise ValueError("База не содержит контракт ПочваКонтроля")
    versions = db.execute("SELECT version_num FROM alembic_version").fetchall()
    if len(versions)!=1:
        raise ValueError("Неоднозначная редакция схемы")
    rev = versions[0][0]
    expected = reference(rev)
    paired = "pair_state" in schema
    if schema != (expected | META if paired else expected):
        raise ValueError("Структура таблиц, ограничений или триггеров отличается от контракта")
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Нарушена ссылочная целостность")
    return rev,paired


def paths(path):
    path = Path(path).resolve()
    if path.suffix.lower()==".kmz":
        options = [p for p in path.parent.iterdir() if p.stem.casefold()==path.stem.casefold()
                   and p.suffix.lower() in (".sqlite",".db",".sqlite3")]
        if len(options)!=1:
            raise ValueError("Для KMZ требуется одна соседняя SQLite с тем же именем")
        path = options[0]
    if path.suffix.lower() not in (".sqlite",".db",".sqlite3") or not path.is_file():
        raise ValueError("Рабочая SQLite отсутствует")
    return path,path.with_suffix(".kmz")


def safe_member(name):
    p = PurePosixPath(name)
    if not name or p.is_absolute() or ".." in p.parts or "\\" in name or ":" in name or str(p)!=name:
        raise ValueError(f"Недопустимый путь KMZ: {name}")
    return name


def artwork(kmz, uid=None):
    """Прочитать активные файлы или коллекцию версий, без распаковки путей."""
    with ZipFile(kmz) as z:
        names = [safe_member(i.filename) for i in z.infolist() if not i.is_dir()]
        if len(set(names)) != len(names):
            raise ValueError("Повторяющийся путь в KMZ")
        kml = [n for n in names if n.lower().endswith(".kml") and not n.startswith(PREFIX)]
        if not kml:
            raise ValueError("В KMZ отсутствует KML")
        for n in kml:
            if ET.fromstring(z.read(n)).tag.split("}")[-1]!="kml":
                raise ValueError("Некорректный KML")
        if uid is not None:
            marker = json.loads(z.read(PREFIX+"pair.json"))
            if marker != {"format":FORMAT,"uid":uid}:
                raise ValueError("UUID базы и KMZ различаются")
            blobs = {n[len(PREFIX+"assets/"):]: z.read(n) for n in names if n.startswith(PREFIX+"assets/")}
            if any(digest(data)!=h for h,data in blobs.items()):
                raise ValueError("Ошибка SHA-256 рисунка")
            return blobs
        if any(n.startswith(PREFIX) for n in names):
            raise ValueError("Парный KMZ требует соответствующую базу")
        return {name:z.read(name) for name in names}


def recover(db, kmz):
    uid,fmt,h = db.execute("SELECT uid,format,kmz FROM pair_state").fetchone()
    if fmt!=FORMAT:
        raise ValueError("Неизвестная версия пары")
    pending=kmz.with_suffix(".kmz.pending")
    if not kmz.exists() or filehash(kmz)!=h:
        if not pending.exists() or filehash(pending)!=h:
            raise ValueError("Отсутствует соответствующий KMZ или его SHA-256 отличается")
        os.replace(pending,kmz)
    with ZipFile(kmz) as archive:
        if json.loads(archive.read(PREFIX+"pair.json")) != {"format":FORMAT,"uid":uid}:
            raise ValueError("UUID базы и KMZ различаются")
    return uid


def add(db,t,k,h,data,origin):
    count = db.execute("INSERT OR IGNORE INTO pair_value VALUES (?,?,?,?)",(t,k,h,data)).rowcount
    db.execute("INSERT OR IGNORE INTO pair_origin VALUES (?,?,?,?)",(t,k,h,origin))
    db.execute("INSERT OR IGNORE INTO pair_choice VALUES (?,?,?)",(t,k,h))
    return count


def asset(db, name, data, origin):
    safe_member(name)
    if name.startswith(PREFIX):
        raise ValueError("Служебное имя KMZ")
    h=digest(data)
    return add(db,"@media",name,h,dumps(h),origin)


def stage_media(db,kmz,uid,blobs):
    pending=kmz.with_suffix(".kmz.pending")
    with ZipFile(pending,"w",ZIP_DEFLATED) as z:
        z.writestr(PREFIX+"pair.json",dumps({"format":FORMAT,"uid":uid}))
        for h, in db.execute("SELECT DISTINCT h FROM pair_value WHERE t='@media'"):
            data=blobs[h]
            if digest(data)!=h:
                raise ValueError("Ошибка SHA-256 вложения")
            z.writestr(PREFIX+"assets/"+h,data)
        for k,h in db.execute("SELECT k,h FROM pair_choice WHERE t='@media'"):
            z.writestr(safe_member(k),blobs[h])
    db.execute("UPDATE pair_state SET kmz=?",(filehash(pending),))


def finish(path):
    _,kmz=paths(path)
    with closing(connect(path)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        recover(db,kmz)


EMBEDDED = re.compile(rb'<img\b[^>]*?src="data:image/(png|jpeg|gif|webp|svg\+xml);base64,([^"]+)"', re.I)


def sync_embedded(path):
    """Перенести доступные рисунки из принятых автономных карточек в рабочий KMZ."""
    path,kmz=paths(path)
    with closing(connect(path)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        if "pair_state" not in ddl(db):
            return
        uid=recover(db,kmz)
        images={}
        cards=db.execute("SELECT id,filename,content FROM html_package "
                         "WHERE json_extract(manifest,'$.type')='lab:ExperimentCard' AND NOT EXISTS "
                         "(SELECT 1 FROM pair_origin WHERE origin=html_package.id AND t='@media')")
        for identifier,filename,content in cards:
            stem=re.sub(r"[^a-zA-Z0-9_-]","_",Path(filename).stem)
            tags = EMBEDDED.finditer(content)
            for i,tag in enumerate(tags,1):
                ext=tag[1].decode().lower().replace("svg+xml","svg")
                data=base64.b64decode(tag[2],validate=True)
                name=f"images/{stem}/figure-{i}.{ext}"
                if asset(db,name,data,identifier):
                    images[digest(data)]=data
        if images:
            images.update(artwork(kmz,uid))
            stage_media(db,kmz,uid,images)
    finish(path)


def adopt(path):
    path,kmz=paths(path)
    with closing(connect(path,True)) as db:
        rev,paired=contract(db)
    if paired:
        if rev != HEAD:
            upgrade(path, HEAD)
        sync_embedded(path)
        return path
    old = artwork(kmz) if kmz.exists() else {"doc.kml":KML}
    if rev!=HEAD:
        upgrade(path,HEAD)
    with closing(connect(path)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        _,paired=contract(db)
        if paired:
            recover(db,kmz)
            return path
        try:
            candidate=UUID(path.stem)
        except ValueError:
            candidate=None
        uid=str(candidate) if candidate and candidate.version==7 else uuid7()
        for sql in META.values():
            db.execute(sql)
        db.execute("INSERT INTO pair_state VALUES (?,?,?)",(uid,FORMAT,""))
        for name,data in old.items():
            asset(db,name,data,uid)
        stage_media(db,kmz,uid,{digest(v):v for v in old.values()})
    finish(path)
    sync_embedded(path)
    return path


def discover(folder):
    folder=Path(folder)
    folder.mkdir(exist_ok=True,parents=True)
    # Отдельная блокировка инициализации каталога защищает одновременный первый запуск.
    with closing(sqlite3.connect(folder/"startup.lock",timeout=30)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        candidates=[p for p in folder.iterdir() if p.suffix.lower() in (".sqlite",".db",".sqlite3")]
        if len(candidates)>1:
            raise ValueError("В папке несколько баз. Выберите рабочую пару через «Открыть базу».")
        if candidates:
            return adopt(candidates[0])
        archives=list(folder.glob("*.kmz"))
        if len(archives)>1:
            raise ValueError("В папке несколько KMZ. Укажите рабочую пару.")
        if archives:
            # Простой KMZ может начать новый опыт. Маркированный архив требует исходной базы.
            artwork(archives[0])
            path=archives[0].with_suffix(".sqlite")
        else:
            path=folder/(uuid7()+".sqlite")
        upgrade(path,HEAD)
        return adopt(path)


def tables(db):
    return [t for t, in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY rowid")
            if t not in META and t!="alembic_version" and not t.startswith("sqlite_")]


def encoded(v):
    return {"blob":base64.b64encode(v).decode()} if isinstance(v,bytes) else v


def unpack(payload):
    return tuple(base64.b64decode(v["blob"],validate=True) if isinstance(v,dict) else v for v in json.loads(payload))


def native_rows(db):
    for t in tables(db):
        cols=list(db.execute("PRAGMA table_info("+ident(t)+")"))
        names=[c[1] for c in cols]
        keys=NATURAL.get(t) or [c[1] for c in sorted(cols,key=lambda c:c[5]) if c[5]]
        positions=[names.index(k) for k in keys]
        for row in db.execute("SELECT * FROM "+ident(t)):
            payload=dumps([encoded(v) for v in row])
            yield t,dumps([row[i] for i in positions]),digest(payload.encode()),payload


def sync(db,uid):
    for t,k,h,data in native_rows(db):
        if not db.execute("SELECT 1 FROM pair_value WHERE t=? AND k=? AND h=?",(t,k,h)).fetchone():
            add(db,t,k,h,data,uid)


def project(db):
    """Собрать действующий слой, проверяя UNIQUE и ссылки на выбранные редакции."""
    triggers=list(db.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger'"))
    names=tables(db)
    for name,_ in triggers:
        db.execute("DROP TRIGGER "+ident(name))
    db.execute("PRAGMA defer_foreign_keys=ON")
    previous={(t,k,h) for t,k,h,_ in native_rows(db)}
    db.execute("DELETE FROM pair_block")
    for t in reversed(names):
        db.execute("DELETE FROM "+ident(t))
    for t in names:
        refs = {}
        for group, seq, parent, child_col, parent_col, *_ in db.execute("PRAGMA foreign_key_list("+ident(t)+")"):
            refs.setdefault((group,parent),[]).append((child_col,parent_col))
        cols=[c[1] for c in db.execute("PRAGMA table_info("+ident(t)+")")]
        lookups=[("SELECT 1 FROM "+ident(parent)+" WHERE "+" AND ".join(ident(p)+"=?" for _,p in fields),
                  [cols.index(c) for c,_ in fields]) for (_,parent),fields in refs.items()]
        records=[(k, unpack(data), n, (t,k,h) in previous) for k,h,data,n in db.execute(
            "SELECT k,h,payload,coalesce(n,0) FROM pair_value JOIN pair_choice USING(t,k,h) "
            "LEFT JOIN pair_priority USING(t,k) WHERE t=? ORDER BY k",(t,))]
        records.sort(key=lambda r:(r[2],r[3]),reverse=True)
        while records:
            waiting=[]
            for item in records:
                k,row,_,_=item
                if any(all(row[i] is not None for i in indices) and
                       not db.execute(sql,tuple(row[i] for i in indices)).fetchone() for sql,indices in lookups):
                    waiting.append(item)
                    continue
                try:
                    db.execute("INSERT INTO "+ident(t)+" VALUES ("+",".join("?" for _ in row)+")",row)
                except sqlite3.IntegrityError as exc:
                    if exc.sqlite_errorname not in ("SQLITE_CONSTRAINT_UNIQUE","SQLITE_CONSTRAINT_PRIMARYKEY"):
                        raise
                    db.execute("INSERT INTO pair_block VALUES (?,?,?)",(t,k,str(exc)))
            if len(waiting)==len(records):
                db.executemany("INSERT INTO pair_block VALUES (?,?,?)",
                               [(t,item[0],"Требуется действующая родительская редакция") for item in waiting])
                break
            records=waiting
    for _,sql in triggers:
        db.execute(sql)
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Выбранные редакции нарушают связи между записями")


def merge(target,source):
    target=adopt(target)
    source,src_kmz=paths(source)
    if source.samefile(target):
        return 0
    with closing(connect(source,True)) as src:
        src.execute("BEGIN")
        rev,paired=contract(src)
        if rev!=HEAD:
            # Обновляем временную копию, сохраняя исходную лабораторную базу.
            with TemporaryDirectory() as tmp:
                import shutil
                copy=Path(tmp)/source.name
                with closing(sqlite3.connect(copy)) as dest:
                    src.backup(dest)
                if src_kmz.exists():
                    shutil.copyfile(src_kmz,copy.with_suffix(".kmz"))
                upgrade(copy,HEAD)
                return merge(target,copy)
        if not src_kmz.is_file():
            raise ValueError("Для объединения требуется соседний KMZ")
        if paired:
            uid,fmt,expected=src.execute("SELECT uid,format,kmz FROM pair_state").fetchone()
            if fmt!=FORMAT or filehash(src_kmz)!=expected:
                raise ValueError("KMZ не соответствует исходной базе")
            blobs=artwork(src_kmz,uid)
        else:
            legacy=artwork(src_kmz)
            # Одинаковая старая пара имеет устойчивую метку происхождения.
            uid="legacy-"+filehash(source)+"-"+filehash(src_kmz)
            blobs={digest(v):v for v in legacy.values()}
        with closing(connect(target)) as dst,dst:
            dst.execute("BEGIN IMMEDIATE")
            kmz=target.with_suffix(".kmz")
            owner=recover(dst,kmz)
            sync(dst,owner)
            changes=0
            media=False
            decisions_added = False
            if paired:
                query = ("SELECT v.t,v.k,v.h,v.payload,o.origin FROM pair_value v "
                         "JOIN pair_origin o ON (v.t,v.k,v.h)=(o.t,o.k,o.h) "
                         "JOIN pair_choice c ON (v.t,v.k)=(c.t,c.k) ORDER BY (v.h=c.h) DESC")
                valid_tables=set(tables(dst))
                for t,k,h,data,origin in src.execute(query):
                    if t=="@media":
                        safe_member(k)
                        if k.startswith(PREFIX) or json.loads(data)!=h or h not in blobs:
                            raise ValueError("Несогласованная запись KMZ")
                    elif t not in valid_tables or digest(data.encode())!=h:
                        raise ValueError("Неизвестная запись коллекции")
                    added=add(dst,t,k,h,data,origin)
                    changes+=added
                    decisions_added |= bool(added and t=="odses_result_review")
                    media |= bool(added and t=="@media")
            else:
                for k,v in legacy.items():
                    added=asset(dst,k,v,uid)
                    changes+=added
                    media |= bool(added)
            for t,k,h,data in native_rows(src):
                if paired and src.execute("SELECT 1 FROM pair_value WHERE t=? AND k=? AND h=?",(t,k,h)).fetchone():
                    continue
                added=add(dst,t,k,h,data,uid)
                changes+=added
                decisions_added |= bool(added and t=="odses_result_review")
            if decisions_added:
                from .odses_review import require_expert
                require_expert()
            if changes:
                project(dst)
            if media:
                blobs.update(artwork(kmz,owner))
                stage_media(dst,kmz,owner,blobs)
    finish(target)
    sync_embedded(target)
    return changes


def conflicts(path):
    with closing(connect(path,True)) as db:
        return list(db.execute("SELECT v.t,v.k,v.h,group_concat(o.origin),v.h=c.h AND b.reason IS NULL FROM pair_value v "
                   "JOIN pair_origin o USING(t,k,h) JOIN pair_choice c USING(t,k) LEFT JOIN pair_block b USING(t,k) WHERE b.reason IS NOT NULL OR EXISTS(SELECT 1 FROM pair_value a "
                   "WHERE a.t=v.t AND a.k=v.k AND a.h<>v.h) GROUP BY v.t,v.k,v.h ORDER BY v.t,v.k,v.h"))


def choose(path,t,k,h):
    if t == "odses_result_review":
        from .odses_review import require_expert
        require_expert()
    path,kmz=paths(path)
    with closing(connect(path)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        uid=recover(db,kmz)
        sync(db,uid)
        if not db.execute("SELECT 1 FROM pair_value WHERE t=? AND k=? AND h=?",(t,k,h)).fetchone():
            raise ValueError("Версия отсутствует")
        db.execute("UPDATE pair_choice SET h=? WHERE t=? AND k=?",(h,t,k))
        if t=="@media":
            stage_media(db,kmz,uid,artwork(kmz,uid))
        else:
            db.execute("INSERT OR REPLACE INTO pair_priority SELECT ?,?,coalesce(max(n),0)+1 FROM pair_priority",(t,k))
            project(db)
            blocked=db.execute("SELECT reason FROM pair_block WHERE t=? AND k=?",(t,k)).fetchone()
            if blocked:
                raise ValueError(blocked[0])
    finish(path)


def add_picture(path,picture):
    path,kmz=paths(path)
    data=Path(picture).read_bytes()
    with closing(connect(path)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        uid=recover(db,kmz)
        blobs=artwork(kmz,uid)
        if asset(db,"images/"+Path(picture).name,data,uid):
            blobs[digest(data)]=data
            stage_media(db,kmz,uid,blobs)
    finish(path)


def describe(path,t,k,h):
    with closing(connect(path,True)) as db:
        data, = db.execute("SELECT payload FROM pair_value WHERE t=? AND k=? AND h=?",(t,k,h)).fetchone()
        if t=="@media":
            return f"Файл {k} · SHA-256 {h}"
        columns = [c[1] for c in db.execute("PRAGMA table_info("+ident(t)+")")]
        return "\n".join(f"{c}: {str(v)[:320]}" for c,v in zip(columns,json.loads(data),strict=True))
