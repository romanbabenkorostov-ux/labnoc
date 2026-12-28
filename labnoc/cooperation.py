"""Научный каталог для внешней организации: только согласованное описание дизайна."""
import hashlib
import re
from threading import Timer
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
from . import cooperation_ai as ai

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



DEFAULT_CONTACT = "https://soil.sfedu.ru/"
LIMIT = 4 * 1024 * 1024


def checked_contact(value):
    value = value.strip()
    if len(value) > 200 or not re.fullmatch(
            r"(?:[\w.+-]+@|https://)[\w-]+(?:\.[\w-]+)+(?:/[\w./~-]*)?", value, re.I):
        raise ValueError("Укажите открытый e-mail или HTTPS-страницу лаборатории.")
    if "@" in value and "/" in value:
        raise ValueError("Проверьте адрес электронной почты.")
    return value


def payload(records, contact=DEFAULT_CONTACT, publisher=TITLE, *, profile=None):
    public = [{k: row[k] for k in ("uuid", *FIELDS)} for row in records]
    ai.validate_profile(profile or {})
    doc = dict(schema="labnoc.cooperation/2", guide=ai.GUIDE, publisher=publisher,
               contact=checked_contact(contact), experiments=public)
    if profile:
        doc["profile"] = profile
    raw = json.dumps(doc, ensure_ascii=False, indent=2).encode("utf8")
    if len(raw) > LIMIT or not 1 <= len(public) <= 2000:
        raise ValueError("Разделите каталог на части до 2000 карточек и 4 МБ.")
    return raw


def read_catalog(path):
    """Из чужого CHM читаем только catalog.json. Страницы справки не открываем."""
    if path.name.casefold() == "workspace.json":
        raise ValueError("workspace.json хранит путь к рабочей базе. Выберите карточку научной рекламы CHM или JSON.")
    if path.suffix.lower() == ".chm":
        exe = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "7-Zip" / "7z.exe"
        if not exe.is_file():
            raise ValueError("Для чтения CHM нужен 7-Zip. Можно запросить у коллег файл catalog.json.")
        if path.stat().st_size > 32 * 1024 * 1024:
            raise ValueError("Слишком большой CHM. Запросите только catalog.json.")
        with subprocess.Popen([str(exe), "x", "-tchm", "-so", "-y", "--", str(path.resolve()), "catalog.json"],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
            timer = Timer(15, proc.kill)
            timer.start()
            try:
                raw = proc.stdout.read(LIMIT+1)
                if len(raw) > LIMIT:
                    proc.kill()
                if proc.wait() or not raw:
                    raise ValueError("Не удалось прочитать catalog.json из CHM. Запросите JSON у коллег.")
            finally:
                timer.cancel()
    elif path.suffix.lower() == ".json":
        with path.open("rb") as stream:
            raw = stream.read(LIMIT+1)
    else:
        raise ValueError("Выберите каталог ЛабНОЦ в формате CHM или JSON.")
    if len(raw) > LIMIT:
        raise ValueError("Каталог превышает 4 МБ.")
    try:
        doc = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(doc, dict) or doc.get("schema") not in ("labnoc.cooperation/1", "labnoc.cooperation/2"):
            raise ValueError("Неизвестный формат каталога.")
        if doc["schema"] == "labnoc.cooperation/2":
            # Чужие инструкции не переносим в материалы для ИИ.
            doc.pop("guide", None)
            ai.validate_profile(doc.get("profile", {}))
        elif "profile" in doc:
            raise ValueError("Для дополнительных сведений нужен новый формат каталога.")
        if doc.keys() - {"schema","publisher","contact","experiments","profile"}:
            raise ValueError("В каталоге есть поля вне публичной карточки.")
        rows = doc["experiments"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= 2000 or not isinstance(doc["publisher"], str):
            raise ValueError("Проверьте издателя и список карточек.")
        if "contact" in doc:
            doc["contact"] = checked_contact(doc["contact"])
        for row in rows:
            if not isinstance(row, dict) or set(row) != {"uuid", *FIELDS}:
                raise ValueError("Состав карточки не соответствует публичному каталогу.")
            if not all(isinstance(row[k], str) and row[k].strip() for k in ("entity", "uuid")):
                raise ValueError("Проверьте название и UUID карточки.")
            if not isinstance(row["parameters"], list) or not all(isinstance(v, str) for v in row["parameters"]):
                raise ValueError("Ожидается список названий параметров.")
            if any(v is not None and not isinstance(v, str) for k,v in row.items() if k != "parameters"):
                raise ValueError("В карточке ожидаются текстовые описания.")
        return doc
    except (UnicodeError, RecursionError, json.JSONDecodeError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Повреждён каталог научной рекламы.") from exc


def compile_catalog(data, output):
    compiler = shutil.which("hhc.exe") or str(Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)"))
                                              / "HTML Help Workshop" / "hhc.exe")
    if not Path(compiler).is_file():
        raise ValueError("Для CHM нужен Microsoft HTML Help Workshop. Выберите «Каталог JSON» для экспорта вместе с .ai.md.")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder/"catalog.json").write_bytes(data)
        document = json.loads(data)
        (folder/"for-ai.txt").write_bytes(ai.packet([document]).encode("utf8"))
        parts = ['<!doctype html><meta http-equiv="Content-Type" content="text/html; charset=utf-8"><title>' + escape(document["publisher"])+'</title><h1>'+escape(document["publisher"])+'</h1>',
                 '<p><a href="catalog.json">Машиночитаемые описания опытов (UTF-8 JSON)</a></p>']
        parts.append('<p><a href="for-ai.txt">Для ИИ · задание и карточки</a> · '
                     'Если чат не читает CHM, загрузите соседний файл .ai.md целиком.</p>')
        parts.append("<p>" + escape(ai.profile_text(document)).replace("\n","<br>") + "</p>")
        parts.append("<p>Для связи и совместных исследований: " + escape(document["contact"]) + "</p>")
        for item in document["experiments"]:
            parts.append("<h2>"+escape(item["entity"])+"</h2><p>UUID "+escape(item["uuid"])+"</p><dl>")
            for label,key in (("Среда","environment"),("Описание","description"),("Основание","basis"),
                              ("Гипотеза","hypothesis"),("Параметры исследования","parameters")):
                value=item[key]
                if isinstance(value,list):
                    value=", ".join(value)
                parts.append("<dt>"+label+"</dt><dd>"+escape(value or "В исходном дизайне не указана")+"</dd>")
            parts.append("</dl>")
        parts.append("<h2>Инструкция для анализа ИИ</h2><p>" + escape(ai.GUIDE).replace("\n","<br>") + "</p>")
        (folder/"index.htm").write_text("".join(parts),"utf8")
        (folder/"book.hhp").write_text("[OPTIONS]\nCompatibility=1.1 or later\nCompiled file=book.chm\nDefault topic=index.htm\n"
            "Language=0x419 Russian\nTitle=ЛабНОЦ · Научная кооперация\n[FILES]\nindex.htm\ncatalog.json\nfor-ai.txt\n","cp1251")
        proc=subprocess.run([compiler,"book.hhp"],cwd=folder,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),timeout=120)
        result=folder/"book.chm"
        if not result.is_file() or result.read_bytes()[:4]!=b"ITSF":
            raise ValueError("Ошибка компиляции CHM: "+proc.stdout.decode("cp1251","replace")[-500:])
        shutil.copyfile(result,output)


def export(database, output, *, records=None, contact=DEFAULT_CONTACT, publisher=TITLE, profile=None):
    if records is None:
        records = profiles(database)
    if not records:
        raise ValueError("В этой базе пока нет проведённых опытов с подготовленным публичным описанием")
    data = payload(records, contact, publisher, profile=profile)
    created = []
    try:
        if output.suffix.lower() == ".chm":
            write_chm(data, output)
            created.append(output)
        json_path = output if output.suffix.lower() == ".json" else output.with_suffix(".json")
        for target, content in ((json_path, data),
                                (output.with_suffix(".ai.md"), ai.packet([json.loads(data)]).encode("utf8"))):
            with target.open("xb") as stream:
                created.append(target)
                stream.write(content)
    except Exception:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return len(records)


def write_chm(data, output):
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
        if os.name == "nt":
            stage.rename(output)
        else:
            os.link(stage, output)
    finally:
        stage.unlink(missing_ok=True)
