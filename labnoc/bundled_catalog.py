"""Дополнение рабочей пары штатным каталогом опытов, в том числе при обновлении."""
from contextlib import closing
from pathlib import Path

from . import workspace_pair as pairs


def install(target, seed):
    if target.resolve() == seed.resolve():
        return target
    kmz = target.with_suffix(".kmz")
    with closing(pairs.connect(target)) as db, db:
        db.execute("ATTACH DATABASE ? AS catalog", (seed.resolve().as_uri() + "?mode=ro",))
        db.execute("BEGIN IMMEDIATE")
        owner = pairs.recover(db, kmz)
        uid, fmt, expected = db.execute("SELECT uid,format,kmz FROM catalog.pair_state").fetchone()
        if fmt != pairs.FORMAT or pairs.filehash(seed.with_suffix(".kmz")) != expected:
            raise ValueError("Нарушена целостность KMZ каталога поставки")
        db.execute("INSERT INTO main.html_package SELECT s.* FROM catalog.html_package s "
                   "WHERE NOT EXISTS (SELECT 1 FROM main.html_package t WHERE t.id=s.id)")
        db.execute("INSERT OR IGNORE INTO main.html_table_row SELECT * FROM catalog.html_table_row")
        for table in ("organization", "equipment_source", "equipment_unit"):
            db.execute(f"INSERT INTO main.{table} SELECT * FROM catalog.{table} WHERE true ON CONFLICT DO NOTHING")
            if db.execute(f"SELECT * FROM catalog.{table} EXCEPT SELECT * FROM main.{table} LIMIT 1").fetchone():
                raise ValueError(f"Конфликт записей каталога оборудования в {table}")
        from .experiment_identity import synchronize
        synchronize(db)
        additions = db.execute(
            "SELECT o.k,o.h,o.origin FROM catalog.pair_origin o "
            "JOIN catalog.pair_choice c USING(t,k) WHERE o.t='@media' AND NOT EXISTS "
            "(SELECT 1 FROM main.pair_origin m WHERE (m.t,m.k,m.h,m.origin)=(o.t,o.k,o.h,o.origin)) "
            "ORDER BY (o.h=c.h) DESC").fetchall()
        if additions:
            images = pairs.artwork(seed.with_suffix(".kmz"), uid)
            changed = False
            for key, digest, origin in additions:
                changed |= bool(pairs.asset(db, key, images[digest], origin))
            if changed:
                images.update(pairs.artwork(kmz, owner))
                pairs.stage_media(db, kmz, owner, images)
    pairs.finish(target)
    return target
