"""Внутренняя выгрузка локальной шкалы и архивных нормативов одной редакции."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from . import workspace_pair as pair


def bounds(row):
    def flag(edge):
        value = row[edge + "_inclusive"]
        if value is None:
            return None
        if value not in (0, 1) or row[edge] is None:
            raise ValueError(f"{row['id']} — проверьте включение границы {edge}")
        return bool(value)

    return dict(lower=row["lower"], upper=row["upper"],
                lowerInclusive=flag("lower"), upperInclusive=flag("upper"))


def export(path, batch, scale):
    context = json.loads(Path(__file__).with_name("odses-context.jsonld").read_bytes())
    with closing(pair.connect(path, readonly=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        args = (batch, scale)
        record = db.execute("SELECT title,unit FROM odses_scale WHERE batch=? AND id=?", args).fetchone()
        if not record or not record["title"] or not record["unit"]:
            raise ValueError("Проверьте редакцию, код шкалы, название и единицу измерения")
        steps = {s["id"]: dict(type="ScaleStep", key=s["id"], position=s["ord"], label=s["label"],
                               **bounds(s), thresholds=[]) for s in db.execute(
            "SELECT * FROM odses_scale_step WHERE batch=? AND scale_id=? ORDER BY ord", args)}
        if not steps:
            raise ValueError("У шкалы нет ступеней")
        for r in db.execute("""
            SELECT r.*,e.code,soil.label_ru AS soil,t.label_ru AS indicator,d.path,d.checksum_sha256
            FROM odses_derived_result r
            JOIN odses_scale_step s ON s.batch=r.batch AND s.id=r.scale_step_id
            JOIN odses_experiment e ON e.batch=r.batch AND e.id=r.experiment_id
            LEFT JOIN odses_ontology_term soil ON soil.batch=r.batch AND soil.id=r.soil_term_id
            LEFT JOIN odses_ontology_term t ON t.batch=r.batch AND t.id=r.response_term_id
            LEFT JOIN odses_data_file d ON d.batch=r.batch AND d.id=r.data_file_id
            WHERE r.batch=? AND s.scale_id=? AND r.kind='threshold' ORDER BY r.id""", args):
            sheet, _, cell = (r["cell_ref"] or "").rpartition("!")
            if (not sheet or not cell or r["needs_review"] not in (0, 1) or
                    not all(r[k] for k in ("path", "checksum_sha256", "soil", "subject_label",
                                           "indicator", "class_label", "unit", "code"))):
                raise ValueError(f"{r['id']} — неполные реквизиты норматива или источника")
            steps[r["scale_step_id"]]["thresholds"].append(dict(
                type="ArchiveThreshold", key=r["id"], experiment=r["code"], substance=r["subject_label"],
                environment=r["soil"], indicator=r["indicator"], classLabel=r["class_label"],
                unit=r["unit"], **bounds(r), background=r["background_value"],
                needsReview=bool(r["needs_review"]), reviewNote=r["review_note"],
                filename=Path(r["path"]).name, sha256=r["checksum_sha256"], sheet=sheet, cell=cell))
    return dict(context, type="LocalScale", packageDigest=batch, key=scale, label=record["title"],
                unit=record["unit"], steps=list(steps.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("batch", help="SHA-256 пакета ODSES")
    parser.add_argument("scale", help="Код шкалы в выбранной редакции")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        data = export(args.database, args.batch, args.scale)
        text = json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2)
        with args.output.open("x", encoding="utf8") as stream:
            stream.write(text)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))
