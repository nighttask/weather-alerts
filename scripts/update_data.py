"""Fetch airport weather reports (METAR) and active tropical cyclones (GDACS)
for the Maldives / Sri Lanka region and save them as JSON next to the app.

Run by the GitHub Actions workflow every 30 minutes. Uses only the standard library.
"""
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

# Maldives and Sri Lanka airports. Stations that do not publish METARs are simply skipped.
STATIONS = [
    "VRMM",  # Velana International, Malé
    "VRMH",  # Hanimaadhoo
    "VRMG",  # Gan, Addu
    "VRMK",  # Kadhdhoo, Laamu
    "VRMO",  # Kooddoo, Gaafu Alif
    "VRMV",  # Villa International Maamigili
    "VRMD",  # Dharavandhoo, Baa
    "VRMT",  # Thimarafushi, Thaa
    "VRMR",  # Ifuru, Raa
    "VRMF",  # Fuvahmulah
    "VRMU",  # Maafaru, Noonu
    "VCBI",  # Colombo Bandaranaike
    "VCCC",  # Colombo Ratmalana
    "VCRI",  # Mattala (Hambantota)
    "VCCJ",  # Jaffna
    "VCCT",  # Trincomalee China Bay
    "VCCB",  # Batticaloa
]
KT_TO_MPH = 1.15078
UA = {"User-Agent": "maldives-weather-alerts (github pages data job)"}
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")


def get_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=40) as r:
        body = r.read()
    return json.loads(body) if body.strip() else []


def iso(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v, tz=timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    s = str(v).replace(" ", "T")
    return s if s.endswith("Z") else s + "Z"


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def metars():
    ids = ",".join(STATIONS)
    data = None
    for base in ("https://aviationweather.gov/api/data/metar", "https://aviationweather.gov/api/site/metar"):
        try:
            data = get_json(f"{base}?ids={ids}&format=json&hours=3")
            break
        except Exception as e:  # try the other path
            print("METAR fetch failed:", base, e, file=sys.stderr)
    latest = {}
    for m in data or []:
        sid = m.get("icaoId")
        t = m.get("obsTime") or m.get("reportTime")
        if not sid or (sid in latest and (latest[sid]["_t"] or 0) >= (t if isinstance(t, (int, float)) else 0)):
            continue
        wspd, wgst = num(m.get("wspd")), num(m.get("wgst"))
        latest[sid] = {
            "_t": t if isinstance(t, (int, float)) else 0,
            "id": sid,
            "name": (m.get("name") or sid).split(",")[0],
            "lat": num(m.get("lat")),
            "lon": num(m.get("lon")),
            "time": iso(t),
            "temp": num(m.get("temp")),
            "wdir": m.get("wdir"),
            "wspd_mph": round(wspd * KT_TO_MPH, 1) if wspd is not None else None,
            "wgst_mph": round(wgst * KT_TO_MPH, 1) if wgst is not None else None,
            "wx": m.get("wxString"),
            "vis": m.get("visib"),
            "raw": m.get("rawOb"),
        }
    out = []
    for sid in STATIONS:
        if sid in latest and latest[sid]["lat"] is not None:
            s = latest[sid]
            s.pop("_t", None)
            out.append(s)
    return out


def storms():
    today = datetime.now(timezone.utc).date()
    url = ("https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH?eventlist=TC"
           f"&fromdate={today - timedelta(days=14)}&todate={today + timedelta(days=1)}")
    data = get_json(url)
    events = []
    for f in (data or {}).get("features", []):
        p = f.get("properties", {})
        coords = (f.get("geometry") or {}).get("coordinates") or [None, None]
        lon, lat = num(coords[0]), num(coords[1])
        if lat is None or lon is None or not (-25 <= lat <= 30 and 40 <= lon <= 110):
            continue
        to = p.get("todate") or ""
        try:
            if datetime.fromisoformat(to[:19]).replace(tzinfo=timezone.utc) < datetime.now(timezone.utc) - timedelta(days=2):
                continue
        except ValueError:
            pass
        sev = p.get("severitydata") or {}
        url_field = p.get("url")
        events.append({
            "name": p.get("eventname") or p.get("name"),
            "alertlevel": p.get("alertlevel"),
            "lat": lat,
            "lon": lon,
            "from": p.get("fromdate"),
            "to": to[:16].replace("T", " "),
            "severity": sev.get("severitytext"),
            "url": url_field.get("report") if isinstance(url_field, dict) else url_field,
        })
    return events


def write(name, payload):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), "w") as fh:
        json.dump(payload, fh, indent=1, ensure_ascii=False)


def main():
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    try:
        write("obs.json", {"updated": now, "stations": metars()})
    except Exception as e:
        print("METAR step failed:", e, file=sys.stderr)
    try:
        write("storms.json", {"updated": now, "events": storms()})
    except Exception as e:
        print("GDACS step failed:", e, file=sys.stderr)


if __name__ == "__main__":
    main()
