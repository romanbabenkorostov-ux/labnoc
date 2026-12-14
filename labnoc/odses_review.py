"""Проверка полномочий и журнал решений по конкретным строкам возврата ODSES."""
import ctypes
import json
import os
from contextlib import closing
from datetime import datetime, timezone

from . import workspace_pair as pair

HISTORY = "ODSES · Решения экспертов"
GROUP = "LabnocExperts"
STATUSES = {"valid": "Достоверно", "suspect": "Сомнительно", "invalid": "Недостоверно",
            "not_measured": "Не измерено"}
OUTCOMES = {"expert_confirmed": "Подтверждено экспертом", "rejected": "Отклонено"}
HEADERS = ("Статус значения", "Итог проверки", "Роль", "Основание", "Дата UTC", "Версия")


def require_expert():
    """Проверяем активное членство в локальной группе по токену Windows."""
    if os.name == "nt":
        api = ctypes.WinDLL("advapi32")
        sid = ctypes.create_string_buffer(68)
        size = ctypes.c_uint(len(sid))
        domain = ctypes.create_unicode_buffer(256)
        length = ctypes.c_uint(len(domain))
        kind = ctypes.c_uint()
        member = ctypes.c_int()
        host = ctypes.create_unicode_buffer(256)
        if (ctypes.WinDLL("kernel32").GetComputerNameW(host, ctypes.byref(ctypes.c_uint(len(host))))
                and api.LookupAccountNameW(None, host.value + "\\" + GROUP, sid, ctypes.byref(size),
                                           domain, ctypes.byref(length), ctypes.byref(kind))
                and kind.value == 4 and api.CheckTokenMembership(None, sid, ctypes.byref(member))
                and member.value):
            return
    raise PermissionError(f"Для решения эксперта требуется членство в локальной группе Windows {GROUP}.")


def decide(path, receipt, key, version, status, outcome, reason):
    require_expert()
    if status not in STATUSES or outcome not in OUTCOMES or not reason.strip():
        raise ValueError("Укажите статус значения, итог проверки и основание решения.")
    if len(reason.strip()) > 32767:
        raise ValueError("Основание превышает вместимость ячейки Excel.")
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        book = db.execute("SELECT results FROM odses_receipt WHERE digest=?", (receipt,)).fetchone()
        row = next((r for r in json.loads(book[0]) if r["key"] == key), None) if book else None
        if row is None:
            raise ValueError("Строка не найдена в указанной квитанции.")
        if json.loads(row["value"]) is None and status != "not_measured":
            raise ValueError("Для пропуска доступен только статус «Не измерено».")
        latest, = db.execute("""SELECT coalesce(max(version),0) FROM odses_result_review
                                WHERE receipt=? AND row_key=?""", (receipt, key)).fetchone()
        if latest != version:
            raise ValueError("Решение уже изменено. Обновите список возвратов.")
        db.execute("INSERT INTO odses_result_review VALUES (?,?,?,?,?,?,?,?)",
                   (receipt, key, latest + 1, status, outcome, "expert:" + GROUP, reason.strip(),
                    datetime.now(timezone.utc).isoformat()))


def history(db, *, target=None):
    sql = """SELECT status,check_outcome,status_by,reason,recorded,version,row_key,receipt
             FROM odses_result_review"""
    if target is None:
        rows = db.execute(sql + " ORDER BY recorded DESC,version DESC")
    else:
        rows = db.execute(sql + " WHERE receipt=? AND row_key=? ORDER BY version DESC", target)
    return (*HEADERS, "Ключ строки", "Квитанция"), list(rows)
