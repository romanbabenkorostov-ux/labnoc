"""Рабочее окно почвоведа для просмотра базы испытаний и выгрузки выборки."""
import json
import sqlite3
import sys
import tkinter as tk
from contextlib import closing
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from openpyxl import Workbook

SECTIONS = ("ИПБС 2024", "Диаграммы 2025", "Сотрудники КЕК")


def records(path, section):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if section == SECTIONS[0]:
            return ("Металл", "Форма", "Уровень", "ИПБС, %", "Лист", "Ячейка", "Блок Word", "Редакция"), list(
                db.execute("SELECT metal,form,level,value,sheet,cell,block,revision FROM observation ORDER BY revision,row_num,col_num,component"))
        if section == SECTIONS[1]:
            rows = []
            for source, payload in db.execute("SELECT source,payload FROM chart_point_2025 ORDER BY source,part,series,point_index"):
                r = json.loads(payload)
                rows.append((r["figure"], r["variant"], r["indicator"], r["series"], float(r["chart_raw"]),
                             r["sheet"], ", ".join(r["cells"]), source))
            return ("Рисунок", "Вариант", "Показатель", "Ряд", "Значение диаграммы", "Лист", "Ячейки", "Источник"), rows
        rows = []
        for uid, name, payload, source in db.execute("SELECT uuid,name,payload,source FROM kek_person ORDER BY name,source"):
            p = json.loads(payload)
            org = ", ".join(dict.fromkeys(c["Организация / подразделение"] for c in p["contributions"]))
            rows.append((name, uid, org, p["code"], p["status"], len(p["contributions"]), p["row"], source))
        return ("ФИО", "UUID7", "Подразделение", "Код", "Статус источника", "Строк вклада", "Строка wel-card", "Источник"), rows


def save_book(path, headers, rows):
    book = Workbook()
    sheet = book.active
    sheet.title = "Выборка"
    for row in (headers, *rows):
        sheet.append(row)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    book.save(path)


class Window:
    def __init__(self, root, path=None):
        self.root, self.path = root, path
        root.title("ПочваКонтроль")
        root.geometry("1000x570")
        bar = ttk.Frame(root, padding=8)
        bar.pack(fill="x")
        ttk.Button(bar, text="Открыть базу", command=self.choose).pack(side="left")
        self.section = tk.StringVar(value=SECTIONS[0])
        box = ttk.Combobox(bar, textvariable=self.section, values=SECTIONS, state="readonly")
        box.pack(side="left", padx=8)
        box.bind("<<ComboboxSelected>>", lambda _: self.refresh())
        ttk.Label(bar, text="Поиск").pack(side="left")
        self.query = tk.StringVar()
        ttk.Entry(bar, textvariable=self.query).pack(side="left", fill="x", expand=True, padx=6)
        self.button = ttk.Button(bar, text="Сохранить в Excel", command=self.save)
        self.button.pack(side="left")
        frame = ttk.Frame(root)
        frame.pack(fill="both", expand=True)
        self.table = ttk.Treeview(frame, show="headings")
        self.table.grid(row=0, column=0, sticky="nsew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        for direction, cmd, pos, sticky in (("vertical", self.table.yview, (0, 1), "ns"),
                                             ("horizontal", self.table.xview, (1, 0), "ew")):
            scroll = ttk.Scrollbar(frame, orient=direction, command=cmd)
            scroll.grid(row=pos[0], column=pos[1], sticky=sticky)
            self.table.configure(**{("y" if direction == "vertical" else "x") + "scrollcommand": scroll.set})
        self.status = tk.StringVar()
        ttk.Label(root, textvariable=self.status, padding=6).pack(anchor="w")
        self.query.trace_add("write", lambda *_: self.filter())
        self.refresh()

    def choose(self):
        name = filedialog.askopenfilename(filetypes=[("База SQLite", "*.sqlite *.db"), ("Все файлы", "*.*")])
        if name:
            self.path = Path(name)
            self.refresh()

    def refresh(self):
        self.headers, self.rows = (), []
        if self.path:
            try:
                self.headers, self.rows = records(self.path, self.section.get())
            except (OSError, sqlite3.Error, ValueError, KeyError) as exc:
                messagebox.showerror("Ошибка чтения базы", str(exc))
        self.table.configure(columns=self.headers)
        for header in self.headers:
            self.table.heading(header, text=header)
            self.table.column(header, width=145, stretch=False)
        self.filter()

    def filter(self):
        needle = self.query.get().strip().casefold()
        self.visible = [r for r in self.rows if any(needle in str(v).casefold() for v in r)]
        self.table.delete(*self.table.get_children())
        for row in self.visible:
            self.table.insert("", "end", values=row)
        self.button.state(["!disabled" if self.visible else "disabled"])
        self.status.set(f"{self.path}   Строк: {len(self.visible)} из {len(self.rows)}" if self.path else "Откройте базу испытаний.")

    def save(self):
        name = filedialog.asksaveasfilename(defaultextension=".xlsx", filetypes=[("Книга Excel", "*.xlsx")])
        if name:
            if Path(name).suffix.lower() != ".xlsx" or Path(name).resolve() == self.path.resolve():
                messagebox.showerror("Сохранение", "Выберите отдельный файл .xlsx")
                return
            try:
                save_book(Path(name), self.headers, self.visible)
            except OSError as exc:
                messagebox.showerror("Ошибка сохранения", str(exc))


if __name__ == "__main__":
    root = tk.Tk()
    Window(root, Path(sys.argv[1]) if len(sys.argv) > 1 else None)
    root.mainloop()
