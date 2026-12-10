"""Saved map locations: validation and storage access outside HTTP routes."""
from __future__ import annotations

import math

SUEZ_BBOX = [31.832933259, 28.946099521, 32.853332288, 30.271140259]
CATEGORIES = frozenset({"إدارة", "خدمة", "معلم", "أخرى"})
MAX_LOCATIONS = 1000

# Only the address is confirmed. Exact coordinates must be selected by the user.
INITIAL_LOCATION = {
    "id": "suez-security-forces-nasser",
    "name": "إدارة قوات الأمن",
    "address": "شارع ناصر، السويس",
    "category": "إدارة",
    "lat": None,
    "lon": None,
    "verification": "address_only",
}


def locations(data):
    """Missing key means initial suggestion; an explicit empty list means it was deleted."""
    return data["map_locations"] if "map_locations" in data else [dict(INITIAL_LOCATION)]


def mutable_locations(data):
    if "map_locations" not in data:
        data["map_locations"] = [dict(INITIAL_LOCATION)]
    return data["map_locations"]


def _clean_text(value, limit):
    if not isinstance(value, str):
        return None
    text = " ".join(value.split()).strip()
    if len(text) > limit or any(ord(ch) < 32 for ch in text):
        return None
    return text


def _point(value, key):
    raw = value.get(key)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
        return None
    return float(raw)


def validate(payload, previous=None):
    name = _clean_text(payload.get("name", previous.get("name") if previous else None), 120)
    address = _clean_text(payload.get("address", previous.get("address") if previous else ""), 300)
    category = payload.get("category", previous.get("category") if previous else "معلم")
    if not name:
        return None, "اسم الموقع مطلوب (حتى 120 حرفًا)."
    if address is None:
        return None, "العنوان غير صالح (حتى 300 حرف)."
    if category not in CATEGORIES:
        return None, "تصنيف الموقع غير صالح."
    lat = _point(payload, "lat") if "lat" in payload else (previous.get("lat") if previous else None)
    lon = _point(payload, "lon") if "lon" in payload else (previous.get("lon") if previous else None)
    if lat is None or lon is None:
        if previous is None or previous.get("id") != INITIAL_LOCATION["id"] or "lat" in payload or "lon" in payload:
            return None, "اختر نقطة الموقع على الخريطة أولًا."
        verification = "address_only"
    elif not (SUEZ_BBOX[0] <= lon <= SUEZ_BBOX[2] and SUEZ_BBOX[1] <= lat <= SUEZ_BBOX[3]):
        return None, "النقطة خارج نطاق خريطة السويس المحلية."
    else:
        verification = "user_set" if "lat" in payload or "lon" in payload else (
            previous.get("verification", "user_set") if previous else "user_set"
        )
    return {"name": name, "address": address, "category": category,
            "lat": lat, "lon": lon, "verification": verification}, None
