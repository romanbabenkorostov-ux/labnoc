"""Места наблюдения для карточек опытов 2025 года."""
import json
from html import escape
from pathlib import Path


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


def render_sites(places):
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
    return heading + "<ul>" + "".join(items) + "</ul>"
