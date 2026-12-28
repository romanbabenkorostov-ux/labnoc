"""Сверка Зернограда с оригиналом проекта CCA без изменения обеих баз."""
from contextlib import closing
import json
from uuid import UUID

from . import sfedu_zg, workspace_pair as pair


def verify(path, records):
    observed = {}
    for r in records.values():
        if not r[7].startswith("Зерноград") or r[3] != 2026:
            continue
        code, identity = sfedu_zg.plot(r[4], r[6])
        if identity != r[8]:
            raise ValueError(f"Изменён шифр ЛабНОЦ для {code}")
        observed[r[4], int(r[6].split()[-1])] = (code, identity)
    if len(observed) != 18:
        raise ValueError("Для сверки необходимы все 18 делянок ZG-2026.")
    with closing(pair.connect(path, True)) as db:
        db.execute("BEGIN")
        rows = db.execute("""SELECT p.project_uuid,f.field_experiment_uuid,f.field_plot_uuid,
                             f.code,v.variant_code,r.payload
            FROM project p JOIN project_link l USING(project_uuid)
            JOIN field_plot f ON f.field_plot_uuid=l.entity_uuid
            JOIN experiment_variant v ON v.experiment_variant_uuid=f.experiment_variant_uuid
                AND v.field_experiment_uuid=f.field_experiment_uuid
            JOIN yufu_record r ON r.project_code=p.code AND r.module='plot' AND r.key=f.code
            WHERE p.code='ZG-2026' AND l.entity_table='field_plot' AND r.deleted=0
              AND r.revision=(SELECT max(revision) FROM yufu_record WHERE project_code=p.code
                              AND module='plot' AND key=f.code)
              AND EXISTS(SELECT 1 FROM project_link e WHERE e.project_uuid=p.project_uuid
                         AND e.entity_table='field_experiment' AND e.entity_uuid=f.field_experiment_uuid)
            ORDER BY f.code""").fetchall()
    if (len(rows) != 18 or len({r[:2] for r in rows}) != 1
            or len({UUID(r[2]) for r in rows}) != 18 or len({r[3] for r in rows}) != 18):
        raise ValueError("CCA должна содержать один опыт ZG-2026 и 18 уникальных делянок.")
    links = []
    for project, trial, uid, code, variant, raw in rows:
        payload = json.loads(raw)
        name, rep = payload["variant"], payload["repeat"]
        if (type(rep) is not int or (name, rep) not in observed
                or variant != f"V{sfedu_zg.VARIANTS.index(name)}"):
            raise ValueError(f"Несовпадение варианта или повторности CCA для {code}")
        old, identity = observed.pop((name, rep))
        links.append((str(UUID(project)), str(UUID(trial)), str(UUID(uid)), code, variant, name, rep, old, identity))
    return links
