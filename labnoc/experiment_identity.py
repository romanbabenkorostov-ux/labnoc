"""Реестр устойчивых UUIDv7 опытов и связь с неизменяемыми редакциями."""
import json
from functools import lru_cache
from pathlib import Path
from uuid import UUID

from .workspace_pair import uuid7


@lru_cache(maxsize=1)
def catalog():
    return json.loads(Path(__file__).with_name("catalog-designs.json").read_text("utf8"))


def is_uuid7(value):
    try:
        uid = UUID(value)
        return uid.version == 7 and str(uid) == value
    except (ValueError, TypeError, AttributeError):
        return False


def ensure(db, name, external=None):
    known = catalog().get(name, {})
    candidate = known.get("uuid") or (external if is_uuid7(external) else None)
    if not candidate and is_uuid7(Path(name).stem):
        candidate = Path(name).stem
    current = db.execute("SELECT uuid FROM experiment_identity WHERE alias=?", (name,)).fetchone()
    if current:
        return current[0]
    value = candidate or uuid7()
    db.execute("INSERT INTO experiment_identity(alias,uuid) VALUES (?,?)", (name,value))
    return value


def synchronize(db):
    for (name,) in db.execute("SELECT DISTINCT filename FROM html_package WHERE filename NOT IN "
                              "(SELECT alias FROM experiment_identity)").fetchall():
        ensure(db, name)
