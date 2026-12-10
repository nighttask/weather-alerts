"""Fetch airport weather reports (METAR) and active tropical cyclones (GDACS)
for the Maldives / Sri Lanka region and save them as JSON next to the app.

Run by the GitHub Actions workflow every 30 minutes. Uses only the standard library.
"""
import io
import json
import os
import re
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


def parse_metar(m):
    t = m.get("obsTime") or m.get("reportTime")
    wspd, wgst = num(m.get("wspd")), num(m.get("wgst"))
    return {
        "_t": t if isinstance(t, (int, float)) else 0,
        "id": m.get("icaoId"),
        "name": (m.get("name") or m.get("icaoId") or "").split(",")[0],
        "lat": num(m.get("lat")),
        "lon": num(m.get("lon")),
        "time": iso(t),
        "temp": num(m.get("temp")),
        "wdir": m.get("wdir"),
        "wspd_mph": round(wspd * KT_TO_MPH, 1) if wspd is not None else None,
        "wgst_mph": round(wgst * KT_TO_MPH, 1) if wgst is not None else None,
        "pres": num(m.get("altim")),
        "wx": m.get("wxString"),
        "vis": m.get("visib"),
        "raw": m.get("rawOb"),
    }


def metars():
    """Return (latest report per station, every report from the last 48 hours)."""
    ids = ",".join(STATIONS)
    data = None
    for base in ("https://aviationweather.gov/api/data/metar", "https://aviationweather.gov/api/site/metar"):
        try:
            data = get_json(f"{base}?ids={ids}&format=json&hours=48")
            break
        except Exception as e:  # try the other path
            print("METAR fetch failed:", base, e, file=sys.stderr)
    rows = [parse_metar(m) for m in (data or []) if m.get("icaoId")]
    latest = {}
    for r in rows:
        if r["id"] not in latest or r["_t"] > latest[r["id"]]["_t"]:
            latest[r["id"]] = r
    out = []
    for sid in STATIONS:
        if sid in latest and latest[sid]["lat"] is not None:
            out.append({k: v for k, v in latest[sid].items() if k != "_t"})
    return out, rows


def merge_history(rows, keep_hours=48):
    """Keep a rolling 48-hour record of wind, gusts and pressure per station in data/obs_history.json."""
    path = os.path.join(OUT, "obs_history.json")
    try:
        with open(path) as fh:
            hist = json.load(fh).get("stations", {})
    except (OSError, ValueError):
        hist = {}
    cutoff = datetime.now(timezone.utc) - timedelta(hours=keep_hours)
    for r in rows:
        if not r.get("time"):
            continue
        st = hist.setdefault(r["id"], {"name": r["name"], "points": []})
        st["name"] = r["name"] or st.get("name")
        if not any(p["t"] == r["time"] for p in st["points"]):
            st["points"].append({"t": r["time"], "w": r["wspd_mph"], "g": r["wgst_mph"], "p": r["pres"]})
    for sid in list(hist):
        pts = [p for p in hist[sid]["points"] if datetime.fromisoformat(p["t"].replace("Z", "+00:00")) >= cutoff]
        pts.sort(key=lambda p: p["t"])
        if pts:
            hist[sid]["points"] = pts
        else:
            del hist[sid]
    return hist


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


IMD_LIST = "https://mausam.imd.gov.in/responsive/cyclone_bulletin_archive.php?id=1"
CATS = ("Super Cyclonic Storm|Extremely Severe Cyclonic Storm|Very Severe Cyclonic Storm|Severe Cyclonic Storm|"
        "Cyclonic Storm|Deep Depression|Depression|Well Marked Low Pressure Area|Low Pressure Area")
ROW = re.compile(r"(\d{2})\.(\d{2})\.(\d{2})\s*/\s*(\d{2})(\d{2})\s+(-?\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s+"
                 r"(\d+)\s*-\s*(\d+)\s+gusting\s+to\s+(\d+)\s+(" + CATS.replace(" ", r"\s+") + r")", re.I)


BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
           "Accept": "text/html,application/pdf,*/*", "Accept-Language": "en-IN,en;q=0.9", "Referer": "https://mausam.imd.gov.in/"}


def get_bytes(url, tries=3):
    import time
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers=BROWSER)
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(5 * (k + 1))


def parse_imd_text(text):
    """Pull the forecast track table and headline facts out of an RSMC New Delhi advisory."""
    flat = re.sub(r"[ \t]+", " ", text)
    track, last = [], None
    for m in ROW.finditer(flat):
        dd, mo, yy, hh, mi = (int(x) for x in m.group(1, 2, 3, 4, 5))
        t = datetime(2000 + yy, mo, dd, hh, mi, tzinfo=timezone.utc)
        if last and t <= last:  # IMD tables sometimes repeat a time by mistake; assume the next 12-hour step
            t = last + timedelta(hours=12)
        last = t
        track.append({"t": t.strftime("%Y-%m-%dT%H:%MZ"), "lat": float(m.group(6)), "lon": float(m.group(7)),
                      "wmin": int(m.group(8)), "wmax": int(m.group(9)), "gust": int(m.group(10)),
                      "cat": " ".join(w.capitalize() for w in m.group(11).split())})
    name = re.search(r"(?:Storm|Depression)\s*[\"“”']?\s*([A-Z][A-Za-z]+)\s*[\"“”']?\s*\(\s*Pronounced", flat)
    no = re.search(r"ADVISORY\s+NO\.?\s*(\d+)", flat, re.I)
    based = re.search(r"BASED ON\s+(\d{4})\s*UTC\s+OF\s+(\d{2})\.(\d{2})\.(\d{4})", flat, re.I)
    return {
        "name": name.group(1).upper() if name else None,
        "no": int(no.group(1)) if no else None,
        "based": f"{based.group(4)}-{based.group(3)}-{based.group(2)}T{based.group(1)[:2]}:{based.group(1)[2:]}Z" if based else None,
        "track": track,
    }


def imd():
    html = get_bytes(IMD_LIST).decode("utf-8", "replace")
    links = re.findall(r'href=["\']([^"\']*cyclone_pdf/[^"\']+\.pdf)["\']', html, re.I)
    if not links:
        return {"advisory": None, "track": [], "note": "No advisories listed"}
    url = links[0] if links[0].startswith("http") else "https://mausam.imd.gov.in/" + links[0].lstrip("/")
    from pypdf import PdfReader  # installed by the workflow
    reader = PdfReader(io.BytesIO(get_bytes(url)))
    text = "\n".join((pg.extract_text() or "") for pg in reader.pages[:6])
    info = parse_imd_text(text)
    track = info.pop("track")
    # an advisory whose last forecast point is already in the past is about a finished system
    if track and datetime.fromisoformat(track[-1]["t"].replace("Z", "+00:00")) < datetime.now(timezone.utc):
        track = []
    return {"advisory": {**info, "url": url}, "track": track}


def write(name, payload):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), "w") as fh:
        json.dump(payload, fh, indent=1, ensure_ascii=False)


def main():
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    try:
        latest, rows = metars()
        write("obs.json", {"updated": now, "stations": latest})
        write("obs_history.json", {"updated": now, "stations": merge_history(rows)})
    except Exception as e:
        print("METAR step failed:", e, file=sys.stderr)
    try:
        write("storms.json", {"updated": now, "events": storms()})
    except Exception as e:
        print("GDACS step failed:", e, file=sys.stderr)
    try:
        write("imd.json", {"updated": now, **imd()})
    except Exception as e:  # keep a record so the app (and you) can see why
        print("IMD step failed:", e, file=sys.stderr)
        write("imd.json", {"updated": now, "advisory": None, "track": [], "error": f"{type(e).__name__}: {e}"[:300]})
    try:
        import notify  # sends phone notifications through ntfy, if notify.json has a topic
        notify.run(OUT)
    except Exception as e:
        print("Notify step failed:", e, file=sys.stderr)


if __name__ == "__main__":
    main()
