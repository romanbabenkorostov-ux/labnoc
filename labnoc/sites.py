"""Места наблюдения для карточек опытов 2025 года."""
import base64
import json
from html import escape
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile


def load_sites(path: Path | None, workbook_sha256: str):
    if path is None:
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if data["workbook_sha256"] != workbook_sha256:
        raise ValueError("Описание точек относится к другой версии книги")
    sites = data["sites"]
    if not isinstance(sites, dict) or set(sites) - {"large", "small"}:
        raise ValueError("Укажите точки для large или small")
    for places in sites.values():
        if not isinstance(places, list):
            raise ValueError("Для каждого опыта требуется список точек")
        for place in places:
            for field in ("name", "role", "source"):
                if not isinstance(place.get(field), str) or not place[field].strip():
                    raise ValueError(f"В описании точки требуется {field}")
            if place.get("status") not in ("по источнику", "условная"):
                raise ValueError("Укажите статус координат")
            for key, limit in (("lat", 90), ("lon", 180)):
                value = place.get(key)
                if type(value) not in (int, float) or not -limit <= value <= limit:
                    raise ValueError(f"Недопустимая координата {key}")
    return sites


def site_map_link(places, slug, title, workbook_sha256):
    root = ET.Element("kml", xmlns="http://www.opengis.net/kml/2.2")
    document = ET.SubElement(root, "Document")
    ET.SubElement(document, "name").text = f"{title} — ЛабНОЦ 2025"
    for place in places:
        mark = ET.SubElement(document, "Placemark")
        ET.SubElement(mark, "name").text = f"{place['name']} ({place['status']})"
        ET.SubElement(mark, "description").text = escape(place["role"]) + ". " + escape(place["source"])
        fields = ET.SubElement(mark, "ExtendedData")
        values = {key: place[key] for key in ("name", "role", "status", "source")}
        values.update(experiment=f"labnoc-2025-{slug}", workbook_sha256=workbook_sha256)
        for key, value in values.items():
            ET.SubElement(ET.SubElement(fields, "Data", name=key), "value").text = value
        point = ET.SubElement(mark, "Point")
        ET.SubElement(point, "coordinates").text = f"{place['lon']},{place['lat']}"
    with BytesIO() as stream:
        with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
            archive.writestr("doc.kml", ET.tostring(root, encoding="utf-8", xml_declaration=True))
        payload = base64.b64encode(stream.getvalue()).decode("ascii")
    return (f'<p><a download="2025-{slug}-sites.kmz" '
            f'href="data:application/vnd.google-earth.kmz;base64,{payload}">'
            'Скачать точки опыта для карты (KMZ)</a></p>')


def render_sites(places, slug, title, workbook_sha256):
    heading = "<h2>Место наблюдения</h2>"
    if not places:
        return heading + "<p>Координаты для этой карточки не представлены.</p>"
    items = []
    for place in places:
        lat, lon = place["lat"], place["lon"]
        url = f"https://www.openstreetmap.org/?mlat={lat}&amp;mlon={lon}#map=16/{lat}/{lon}"
        items.append(f"<li><b>{escape(place['name'])}</b> · {escape(place['role'])}. "
                     f"WGS 84 ({lat}, {lon}), {escape(place['status'])}. "
                     f"Источник — {escape(place['source'])}. "
                     f'<a href="{url}">Открыть точку на карте</a></li>')
    return heading + "<ul>" + "".join(items) + "</ul>" + site_map_link(places, slug, title, workbook_sha256)
