"""Научный каталог для внешней организации: только согласованное описание дизайна."""
import hashlib
from html import escape
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from tempfile import TemporaryDirectory, NamedTemporaryFile

from .experiment_identity import catalog

TITLE = "Межрегиональный научно-образовательный центр России ЛабНОЦ 21-01АБ / https://soil.sfedu.ru/"
FIELDS = ("entity","environment","description","basis","hypothesis","parameters")


# Проверенные формулировки для выпуска от 14.12.2026. Свободные примечания
# и основания в исходной книге могут содержать выводы других опытов.
PUBLIC_CONTEXT = {
    "1.5.1": ("Чернозём обыкновенный, модельный опыт", "Сопоставление размерных классов оксидов"),
    "1.5.2": ("Чернозём, модельный опыт", "Сравнение химических форм наночастиц"),
    "1.5.3": ("Чернозём, бурая лесная почва и серопески", "Различия в устойчивости почв"),
    "1.5.4": ("Чернозём, модельный опыт", "Сопоставление форм и размеров частиц меди"),
    "2025.big": ("Почва в ризосфере горчицы и вне её", "Подбор способов ремедиации"),
    "2025.small": ("Почва малого опыта ЛабНОЦ 2025 года", "Подбор дозы композита НК@АУ"),
}


def imported_profiles(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='odses_package'").fetchone():
        return
    from .odses_import import PILOT_DIGEST
    records = db.execute("""
        SELECT e.batch, e.id, i.uuid, e.code, e.title, e.purpose
        FROM odses_experiment e JOIN odses_identity i
          ON i.batch=e.batch AND i.experiment_id=e.id
        WHERE e.batch=? AND e.status='done' AND EXISTS (
            SELECT 1 FROM odses_observation o
            WHERE o.batch=e.batch AND o.experiment_id=e.id AND o.value IS NOT NULL)
    """, (PILOT_DIGEST,))
    for batch, key, uid, code, title, purpose in records:
        if code not in PUBLIC_CONTEXT:
            continue
        environment, basis = PUBLIC_CONTEXT[code]
        axes = db.execute("SELECT label_ru FROM odses_factor WHERE batch=? AND experiment_id=? ORDER BY ord,id",
                          (batch, key))
        hypothesis = db.execute("SELECT statement FROM odses_hypothesis WHERE batch=? AND experiment_id=? "
                                "AND kind='main' ORDER BY id", (batch, key)).fetchone()
        yield dict(uuid=uid, entity=title, description=purpose, environment=environment, basis=basis,
                   hypothesis=hypothesis[0] if hypothesis else None, parameters=[r[0] for r in axes])


def profiles(database):
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        records = db.execute("SELECT e.uuid,e.alias,h.id FROM experiment_identity e "
                             "JOIN html_package h ON h.filename=e.alias")
        accepted = {}
        for uid, alias, revision in records:
            entry = catalog().get(alias, {})
            if "cooperation" in entry and revision in entry.get("revisions", []):
                accepted[uid] = {"uuid": uid, **{k:entry["cooperation"][k] for k in FIELDS}}
        for uid, raw in db.execute("SELECT e.uuid,d.snapshot FROM design_revision d JOIN experiment_identity e "
                                   "ON e.alias='design:'||d.experiment WHERE EXISTS "
                                   "(SELECT 1 FROM work_order w JOIN order_return r ON r.order_id=w.id "
                                   "JOIN returned_row v ON v.receipt=r.id WHERE w.design=d.id AND v.value_json!='null') "
                                   "ORDER BY d.ordinal"):
            public = json.loads(raw).get("cooperation")
            if public:
                accepted[uid] = {"uuid":uid, **{k:public[k] for k in FIELDS}}
        for record in imported_profiles(db):
            accepted[record["uuid"]] = record
    return [accepted[k] for k in sorted(accepted)]


def payload(records):
    return json.dumps({"schema":"labnoc.cooperation/1","publisher":TITLE,"experiments":records},
                      ensure_ascii=False, sort_keys=True, indent=2).encode("utf8")


def compile_catalog(data, output):
    compiler = shutil.which("hhc.exe") or str(Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)"))
                                              / "HTML Help Workshop" / "hhc.exe")
    if not Path(compiler).is_file():
        raise ValueError("Для компиляции изменённого состава каталога установите Microsoft HTML Help Workshop.")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder/"catalog.json").write_bytes(data)
        parts = ['<!doctype html><meta charset="utf-8"><title>'+escape(TITLE)+'</title><h1>'+escape(TITLE)+'</h1>',
                 '<p><a href="catalog.json">Машиночитаемые описания опытов (UTF-8 JSON)</a></p>']
        for item in json.loads(data)["experiments"]:
            parts.append("<h2>"+escape(item["entity"])+"</h2><p>UUID "+escape(item["uuid"])+"</p><dl>")
            for label,key in (("Среда","environment"),("Описание","description"),("Основание","basis"),
                              ("Гипотеза","hypothesis"),("Параметры исследования","parameters")):
                value=item[key]
                if isinstance(value,list):
                    value=", ".join(value)
                parts.append("<dt>"+label+"</dt><dd>"+escape(value or "В исходном дизайне не указана")+"</dd>")
            parts.append("</dl>")
        (folder/"index.htm").write_text("".join(parts),"utf8")
        (folder/"book.hhp").write_text("[OPTIONS]\nCompatibility=1.1 or later\nCompiled file=book.chm\nDefault topic=index.htm\n"
            "Language=0x419 Russian\nTitle="+TITLE+"\n[FILES]\nindex.htm\ncatalog.json\n","cp1251")
        proc=subprocess.run([compiler,"book.hhp"],cwd=folder,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),timeout=120)
        result=folder/"book.chm"
        if not result.is_file() or result.read_bytes()[:4]!=b"ITSF":
            raise ValueError("Ошибка компиляции CHM: "+proc.stdout.decode("cp1251","replace")[-500:])
        shutil.copyfile(result,output)


def export(database, output, *, records=None):
    if records is None:
        records = profiles(database)
    if not records:
        raise ValueError("В этой базе пока нет проведённых опытов с подготовленным публичным описанием")
    data=payload(records)
    runtime=Path(getattr(sys,"_MEIPASS",Path(__file__).parent))
    supplied=runtime/"catalog"/"cooperation.chm"
    fingerprint=supplied.with_suffix(".sha256")
    with NamedTemporaryFile(dir=output.parent,suffix=".chm",delete=False) as tmp:
        stage=Path(tmp.name)
    try:
        if supplied.is_file() and fingerprint.is_file() and fingerprint.read_text("ascii")==hashlib.sha256(data).hexdigest():
            shutil.copyfile(supplied,stage)
        else:
            compile_catalog(data,stage)
        os.replace(stage,output)
    finally:
        stage.unlink(missing_ok=True)
    return len(records)
