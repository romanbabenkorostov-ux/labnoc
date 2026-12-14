"""Явные связи и происхождение результатов выбранной редакции ODSES."""
from contextlib import closing

from . import equipment, pilot_records, workspace_pair as pair

OBSERVATIONS = "ODSES · Наблюдения"
SECTIONS = (equipment.PASSPORTS, OBSERVATIONS, pilot_records.PRIMARY, pilot_records.THRESHOLDS, pilot_records.SUMMARIES)

LINKS = """
WITH links(src,dst,relation,author,note) AS (
    SELECT id,parent_id,'Входит в',NULL,NULL FROM odses_experiment
        WHERE batch=:batch AND parent_id IS NOT NULL
    UNION ALL
    SELECT l.from_id,l.to_id,
        CASE l.relation WHEN 'based_on' THEN 'Основан на' WHEN 'continues' THEN 'Продолжает'
            WHEN 'repeats' THEN 'Повторяет' WHEN 'refutes' THEN 'Опровергает'
            WHEN 'compared_with' THEN 'Сопоставлен с' END, p.full_name,l.comment
        FROM odses_experiment_link l LEFT JOIN odses_participant p
            ON p.batch=l.batch AND p.id=l.declared_by WHERE l.batch=:batch
)
SELECT a.code,l.relation,b.code,a.title,b.title,l.author,l.note,ia.uuid,ib.uuid,a.batch
FROM links l JOIN odses_experiment a ON a.batch=:batch AND a.id=l.src
JOIN odses_experiment b ON b.batch=:batch AND b.id=l.dst
JOIN odses_identity ia ON ia.batch=a.batch AND ia.experiment_id=a.id
JOIN odses_identity ib ON ib.batch=b.batch AND ib.experiment_id=b.id
WHERE :experiment IN (l.src,l.dst) ORDER BY a.code,l.relation,b.code
"""

RESULTS = """
WITH results(kind,id,term,value,unit,formula,cell,file_id,lo,hi) AS (
    SELECT 'Наблюдение',id,response_term_id,value,unit,derived_formula,cell_ref,data_file_id,NULL,NULL
    FROM odses_observation WHERE batch=:batch AND experiment_id=:experiment
        AND (:scope='all' OR (:scope='obs' AND id=:key))
    UNION ALL
    SELECT CASE kind WHEN 'threshold' THEN 'Архивный норматив' ELSE 'Сводка' END,
           id,response_term_id,value,unit,formula,cell_ref,data_file_id,lower,upper
    FROM odses_derived_result WHERE batch=:batch AND experiment_id=:experiment
        AND (:scope='all' OR (:scope='derived' AND id=:key))
)
SELECT :code,r.kind,r.id,t.label_ru,r.value,r.unit,r.cell,f.path,r.formula,r.lo,r.hi,f.checksum_sha256,:batch
FROM results r LEFT JOIN odses_data_file f ON f.batch=:batch AND f.id=r.file_id
LEFT JOIN odses_ontology_term t ON t.batch=:batch AND t.id=r.term ORDER BY r.kind,r.id
"""

INPUTS = """
WITH inputs(scope,output,source,role) AS (
    SELECT 'derived',s.derived_result_id,s.observation_id,'Сводка или норматив'
    FROM odses_derived_result_source s JOIN odses_derived_result r
        ON r.batch=s.batch AND r.id=s.derived_result_id WHERE s.batch=:batch AND r.experiment_id=:experiment
    UNION ALL
    SELECT 'obs',s.observation_id,s.source_observation_id,'Расчёт'
    FROM odses_observation_source s JOIN odses_observation r
        ON r.batch=s.batch AND r.id=s.observation_id WHERE s.batch=:batch AND r.experiment_id=:experiment
    UNION ALL
    SELECT 'obs',id,control_ref_id,'Контроль' FROM odses_observation
        WHERE batch=:batch AND experiment_id=:experiment AND control_ref_id IS NOT NULL
)
SELECT :code,i.output,i.role,e.code,o.id,o.value,o.unit,o.cell_ref,f.path,f.checksum_sha256,:batch
FROM inputs i JOIN odses_observation o ON o.batch=:batch AND o.id=i.source
JOIN odses_experiment e ON e.batch=o.batch AND e.id=o.experiment_id
LEFT JOIN odses_data_file f ON f.batch=o.batch AND f.id=o.data_file_id
WHERE :scope='all' OR (i.scope=:scope AND i.output=:key) ORDER BY i.output,i.role,o.id
"""


def read(path, section, row):
    key, batch = row[-2:]
    if section == equipment.PASSPORTS:
        scope, table, column = "all", "odses_identity", "uuid"
    elif section in (OBSERVATIONS, pilot_records.PRIMARY):
        scope, table, column = "obs", "odses_observation", "id"
    elif section in (pilot_records.THRESHOLDS, pilot_records.SUMMARIES):
        scope, table, column = "derived", "odses_derived_result", "id"
    else:
        raise ValueError("Выберите опыт или результат ODSES.")
    with closing(pair.connect(path, True)) as db:
        db.execute("BEGIN")
        record = db.execute(f"""SELECT e.id,e.code,e.source_note FROM {table} r JOIN odses_experiment e
            ON e.batch=r.batch AND e.id=r.experiment_id WHERE r.batch=? AND r.{column}=?""",
                            (batch, key)).fetchone()
        if not record:
            raise ValueError("Редакция или результат отсутствует. Обновите таблицу.")
        experiment, code, note = record
        args = dict(experiment=experiment, code=code, scope=scope, key=key, batch=batch)
        pages = {
            "Адреса результатов": (
                ("Опыт", "Вид", "Ключ", "Показатель", "Значение", "Единица", "Ячейка", "Источник",
                 "Формула", "От", "До", "SHA-256 файла", "Редакция"), db.execute(RESULTS, args).fetchall()),
            "Исходные наблюдения": (
                ("Опыт", "Ключ результата", "Связь", "Опыт источника", "Ключ наблюдения", "Значение",
                 "Единица", "Ячейка", "Источник", "SHA-256 файла", "Редакция"), db.execute(INPUTS, args).fetchall()),
            "Связи опыта": (
                ("От опыта", "Связь", "К опыту", "Название первого", "Название второго", "Заявил",
                 "Комментарий", "UUID первого", "UUID второго", "Редакция"), db.execute(LINKS, args).fetchall()),
        }
    return code, note, pages
