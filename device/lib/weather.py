# Weather helpers: icon choice and the "bad weather ahead" warning. The warning is
# computed by Home Assistant itself (sensor.weather_warning, homeassistant-config
# packages/weather_warning.yaml, from the hourly forecast with the thresholds that used
# to live here): we read one small state instead of the whole forecast (~9 KB, which
# ran the heap out of memory, 2026-12-20).
import time

import config
import tz

LABELS = {
    "sunny": "Сонячно", "clear-night": "Ясно", "partlycloudy": "Хмарно з проясн.",
    "cloudy": "Хмарно", "fog": "Туман", "rainy": "Дощ", "pouring": "Злива",
    "snowy": "Сніг", "snowy-rainy": "Мокрий сніг", "hail": "Град",
    "lightning": "Гроза", "lightning-rainy": "Гроза", "windy": "Вітер",
    "windy-variant": "Вітер", "exceptional": "Небезпечно",
}
ICONS = set(LABELS) | {"partlycloudy-night"}


def parse_iso_utc(s):
    """'2026-10-17T09:00:00+00:00' -> UTC epoch seconds (offset honoured)."""
    t = time.mktime((int(s[0:4]), int(s[5:7]), int(s[8:10]), int(s[11:13]), int(s[14:16]), 0, 0, 0, 0))
    if len(s) >= 25 and s[19] in "+-":
        off = int(s[20:22]) * 3600 + int(s[23:25]) * 60
        t -= off if s[19] == "+" else -off
    return t


def icon_for(condition, night=False):
    if condition == "partlycloudy" and night:
        return "partlycloudy-night"
    if condition == "sunny" and night:
        return "clear-night"
    return condition if condition in ICONS else "cloudy"


def is_night(utc, sun):
    """sun: dict with next_rising / next_setting ISO strings (sun.sun attributes)."""
    try:
        rise = parse_iso_utc(sun["next_rising"]) % 86400
        sett = parse_iso_utc(sun["next_setting"]) % 86400
    except (KeyError, TypeError, ValueError):
        h = tz.localtime(utc)[3]
        return h < 7 or h >= 19
    t = utc % 86400
    return not (rise <= t < sett) if rise < sett else (sett <= t < rise)


WARNING_SENSOR = "sensor.weather_warning"


def warning_from(st):
    """sensor.weather_warning state object -> {"icon", "title", "detail", "at"} or None."""
    if not st or st.get("state") in (None, "немає", "unavailable", "unknown"):
        return None
    a = st.get("attributes") or {}
    try:
        at = parse_iso_utc(a["at"])
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    return {"icon": a.get("icon_name") or "exceptional", "title": st["state"],
            "detail": a.get("detail") or "", "at": at}


def current_warning(w, now_utc):
    """The warning as the right slot shows it now ("зараз" / "о 15:00"), None once its hour is over."""
    if not w or w["at"] + 3600 <= now_utc:
        return None
    when = "зараз" if w["at"] <= now_utc else "о %02d:00" % tz.localtime(w["at"])[3]
    return {"icon": w["icon"], "title": w["title"], "detail": w["detail"], "when": when}
