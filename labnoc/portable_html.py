"""Автономные HTML-пакеты ЛабНОЦ с локальным контекстом ODSES."""
import argparse
import base64
import hashlib
import json
import mimetypes
import re
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .inventory import WORD
from .report_index import text
from .provenance import archive_writer

MARK = b'<script type="application/ld+json" id="odses">'
TAIL = b'</script></body></html>'
CONTEXT = json.loads(Path(__file__).with_name("odses-context.jsonld").read_bytes())["@context"]
LAB = "urn:labnoc:html:1:"
FORMAT = "labnoc.html/1"
SOURCE_URL = re.compile(r'https?://[^\s<>"«»]+', re.I)
DOI = re.compile(r'\b10\.\d{4,9}/[-._;()/:A-Z0-9]+', re.I)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def uri(data, mime):
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).replace("<", "\\u003c").encode()


class Tables(HTMLParser):
    """Порядок таблиц, строк и ячеек соответствует отображаемому документу."""
    def __init__(self):
        super().__init__()
        self.words = []
        self.hidden = False
        self.tables = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag in ("script","style"):
            self.hidden=True
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self.row = []
            self.tables[-1].append(self.row)
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.words.append(data.strip())
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("script","style"):
            self.hidden=False
        if tag in ("td", "th") and self.cell is not None:
            self.row.append("".join(self.cell))
            self.cell = None
        elif tag == "tr":
            self.row = None


def pack(body, name, title, sources, references, members=(), *, elementary=None, transfer=None):
    prefix = body.encode()
    manifest = {"@context": {**CONTEXT, "lab": LAB}, "type": "lab:CatalogPackage" if members else "lab:ExperimentCard",
                "lab:format": FORMAT, "lab:filename": name, "lab:title": title, "sources": sources,
                "lab:references": references, "lab:members": list(members), "lab:htmlSha256": sha(prefix)}
    if elementary is not None:
        manifest["lab:elementaryExperiment"] = elementary
    if transfer is not None:
        manifest["lab:transfer"] = transfer
    if not members:
        parser = Tables()
        parser.feed(body)
        manifest["lab:searchText"] = " ".join(parser.words)
        manifest["lab:tables"] = [{"lab:ordinal": n, "lab:rows": [
            {"lab:ordinal": i, "lab:values": {"@list": cells}} for i, cells in enumerate(table, 1)]}
            for n, table in enumerate(parser.tables, 1)]
    manifest["id"] = "urn:sha256:" + sha(json_bytes(manifest))
    return prefix + MARK + json_bytes(manifest) + TAIL


def bibliography(path):
    with ZipFile(path) as archive:
        body = ET.fromstring(archive.read("word/document.xml")).find(WORD+"body")
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(archive.read("word/_rels/document.xml.rels"))
                if r.get("TargetMode") == "External" and r.get("Target","").startswith(("https://","http://"))}
    start = next(i for i, n in enumerate(body) if text(n).upper() == "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ")
    result = {}
    for block, node in enumerate(list(body)[start+1:], start+2):
        label = text(node)
        if node.tag != WORD+"p" or not label:
            continue
        urls = [rels[r] for h in node.iter(WORD+"hyperlink") for r in h.attrib.values() if r in rels]
        urls += [u.rstrip(".,;") for u in SOURCE_URL.findall(label)]
        urls += ["https://doi.org/"+d.rstrip(".,;") for d in DOI.findall(label)]
        result[len(result)+1] = {"lab:citation": label, "lab:block": block,
                                 "lab:url": list(dict.fromkeys(urls))}
    return result


def references(html, entries):
    numbers = set()
    for seq in re.findall(r"\[([\d\s,;–—-]+)\]", unescape(re.sub(r"<[^>]*>", "", html))):
        for token in re.split("[,;]", seq):
            match = re.fullmatch(r"\s*(\d+)(?:\s*[-–—]\s*(\d+))?\s*", token)
            if match:
                lo, hi = int(match[1]), int(match[2] or match[1])
                numbers.update(n for n in entries if lo <= n <= hi)
    return [{"lab:number": n, **entries[n]} for n in sorted(numbers)]


def read_package(raw):
    body, sep, end = raw.rpartition(MARK)
    if not sep or not end.endswith(TAIL):
        raise ValueError("Отсутствует паспорт ODSES")
    doc = json.loads(end[:-len(TAIL)])
    uid = doc.pop("id")
    if (doc.get("lab:format") != FORMAT or doc.get("@context") != {**CONTEXT, "lab": LAB}
            or uid != "urn:sha256:" + sha(json_bytes(doc)) or sha(body) != doc["lab:htmlSha256"]):
        raise ValueError("Паспорт или содержимое HTML отличается от контрольной суммы")
    doc["id"] = uid
    return doc


def publish(directory, groups, books, reports, report25):
    from .catalog_files import download_name
    files = [*books, *reports, report25]
    sources = {}
    for path in files:
        digest = sha(path.read_bytes())
        sources[path] = {"type":"SourceFile","id":"urn:sha256:"+digest,"filename":path.name,"sha256":digest}
    biblios = {2024:bibliography(reports[-1]), 2025:bibliography(report25)}
    titles = dict(item for _, pages in groups for item in pages)
    finished = set()

    def convert(name):
        if name in finished:
            return
        path = directory/name
        html = path.read_text("utf8")
        years = {2024:books[0],2025:books[1],2026:books[2]}
        if "-part-" in name:
            primary = reports[int(name.split("-")[2])-1]
        elif "-report-" in name:
            primary = report25
        elif "-sheet-" in name:
            primary = years[int(name[:4])]
        else:
            primary = {"2025-large.html":books[1],"2025-small.html":books[1],"ipbs.html":books[0],
                       "cu70.html":books[0],"thresholds-2026.html":books[2]}[name]
        used = [primary]
        if name in ("ipbs.html","cu70.html"):
            used.append(reports[2])
        refs = references(html, biblios[2025 if primary == report25 else 2024]) if primary.suffix==".docx" else []
        if refs and primary in reports and primary != reports[-1]:
            used.append(reports[-1])
        def replace(m):
            attr, address = m.groups()
            addr = unquote(unescape(address))
            if addr.startswith(("data:","#","http://","https://")):
                return m[0]
            target = (directory/addr).resolve()
            if addr == "index.html":
                return 'href="#sources"'
            if target in sources:
                return 'href="#sources"'
            if addr in titles:
                convert(addr)
                return f'download="{escape(download_name(addr),quote=True)}" href="{uri(target.read_bytes(), "text/html")}"'
            if not target.is_relative_to(directory.resolve()) or not target.is_file():
                raise ValueError(f"Недоступное вложение {addr}")
            return f'{attr}="{uri(target.read_bytes(), mimetypes.guess_type(addr)[0] or "application/octet-stream")}"'
        html = re.sub(r'(src|href)="([^"]+)"',replace,html)
        html = re.sub(r"</(?:html|body)>\s*", "", html, flags=re.I)
        html = html.replace('href="#sources">Опытные данные ЛабНОЦ','href="#sources">Источники')
        section = ['<section id="sources"><h2>Источники информации</h2><ul>']
        for src in used:
            section.append(f"<li>{escape(src.name)} · SHA-256 {sources[src]['sha256']}</li>")
        for ref in refs:
            links = " ".join(f'<a href="{escape(u,quote=True)}">{escape(u)}</a>' for u in ref["lab:url"])
            section.append(f'<li>[{ref["lab:number"]}] {escape(ref["lab:citation"])} {links}</li>')
        section.append("</ul></section>")
        path.write_bytes(pack(html+"".join(section), name,titles[name],[sources[p] for p in used],refs))
        finished.add(name)

    for name in titles:
        convert(name)
    def bundle(filename, heading, selection, originals):
        full = directory/filename
        parts = ['<!doctype html><html lang="ru"><meta charset="utf-8"><title>Архив ЛабНОЦ</title><body>'
                 f'<h1>{escape(heading)}</h1><p>Сохраните выбранную карточку или первоисточник по ссылке.</p>']
        members = []
        def attachment(name, label, data, mime, kind):
            if kind == "card":
                name = download_name(name)
            digest = sha(data)
            parts.append(f'<p><a download="{escape(name,quote=True)}" data-member="{digest}" href="{uri(data,mime)}">{escape(label)}</a></p>')
            member={"filename":name,"sha256":digest,"lab:kind":kind}
            if kind=="card":
                member["lab:cardId"]=read_package(data)["id"]
            members.append(member)
        for group, pages in selection:
            parts.append(f"<h2>{escape(group)}</h2>")
            for name, title in pages:
                attachment(name,title,(directory/name).read_bytes(),"text/html","card")
        parts.append("<h2>Исходные файлы</h2>")
        for i, path in enumerate(originals,1):
            attachment(f"source-{i}{path.suffix}",path.name,path.read_bytes(),"application/octet-stream","original")
        full.write_bytes(pack("".join(parts),full.name,heading,[sources[p] for p in originals],[],members))
        return full
    for slug, lo, hi in (("large",68,650),("small",772,963)):
        selection = [(n,t) for n,t in titles.items() if n.startswith("2025-report-b")
                     and lo <= int(n.split("-b")[1].split(".")[0]) < hi]
        case = f"2025-{slug}.html"
        bundle(f"case-2025-{slug}.html", titles[case], [(titles[case],[(case,titles[case]),*selection])],
               [books[1], report25])
    return bundle("labnoc-complete.html","Опыты ЛабНОЦ",groups,files)


def register_html(database, path):
    raw = path.read_bytes()
    doc = read_package(raw)
    with archive_writer(database) as db:
        def save(data, record):
            from .experiment_identity import ensure
            ensure(db.connection.driver_connection, record["lab:filename"], path.stem if record["id"] == doc["id"] else None)
            inserted = db.exec_driver_sql("INSERT INTO html_package(id,filename,manifest,content) VALUES (?,?,?,?) "
                               "ON CONFLICT(id) DO NOTHING",(record["id"],record["lab:filename"],
                               json_bytes(record).decode(),data))
            if inserted.rowcount:
                rows = [(record["id"], tab["lab:ordinal"], row["lab:ordinal"],
                         json.dumps(row["lab:values"]["@list"],ensure_ascii=False))
                        for tab in record.get("lab:tables", []) for row in tab["lab:rows"]]
                if rows:
                    db.exec_driver_sql("INSERT INTO html_table_row VALUES (?,?,?,?)", rows)
        members = doc["lab:members"]
        if members:
            pattern = rb'<a download="([^"]+)" data-member="([0-9a-f]{64})" href="data:[^;"]+;base64,([^"]+)">'
            for match, member in zip(re.finditer(pattern,raw),members,strict=True):
                data = base64.b64decode(match[3],validate=True)
                if (match[1].decode()!=member["filename"] or sha(data)!=member["sha256"]
                        or match[2].decode()!=member["sha256"]):
                    raise ValueError("Нарушена целостность вложения")
                if member["lab:kind"] == "card":
                    save(data,read_package(data))
                elif member["lab:kind"] != "original" or member["sha256"] not in {s["sha256"] for s in doc["sources"]}:
                    raise ValueError("Неизвестный источник")
        save(raw,doc)
        paired = db.exec_driver_sql("SELECT 1 FROM sqlite_master WHERE name='pair_state'").first()
    if paired:
        from .workspace_pair import sync_embedded
        sync_embedded(database)
    return doc["id"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Импорт автономного HTML в архив SQLite")
    parser.add_argument("database", type=Path)
    parser.add_argument("html", type=Path)
    args = parser.parse_args()
    print(register_html(args.database,args.html))
