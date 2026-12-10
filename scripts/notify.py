"""Phone notifications through ntfy (https://ntfy.sh) - free, no account needed.

Settings live in notify.json at the top of the repository:
  ntfy_topic      the private topic name you subscribe to in the ntfy app (empty = notifications off)
  my_places       atoll/area codes to watch, e.g. ["K"] for Kaafu/Malé (codes are listed in PLACES below)
  min_level       lowest forecast level that notifies: 1 White, 2 Yellow, 3 Orange, 4 Red
  official_alerts notify when the Maldives Met Service alert for your places changes (from data/mms.json)
  imd_updates     notify on each new IMD cyclone advisory while a storm is active
  gust_alert_mph  notify when an airport near your places measures gusts at or above this

Called by update_data.py on every data-job run. Remembers what it already sent in data/notify_state.json.
"""
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from math import asin, cos, radians, sin, sqrt

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
APP_URL = "https://nighttask.github.io/weather-alerts/"
NAMES = ["No alert", "White", "Yellow", "Orange", "Red"]
MV = timedelta(hours=5)

# code: (name, lat, lon) - same places as the app
PLACES = {
    "HA": ("Haa Alif", 6.887, 73.114), "HDh": ("Haa Dhaalu", 6.622, 73.070), "Sh": ("Shaviyani", 6.149, 73.290),
    "N": ("Noonu", 5.766, 73.379), "R": ("Raa", 5.668, 73.030), "Lh": ("Lhaviyani", 5.444, 73.366),
    "B": ("Baa", 5.103, 73.070), "AA": ("Alif Alif", 4.263, 72.991), "K": ("Malé (Kaafu)", 4.175, 73.509),
    "ADh": ("Alif Dhaal", 3.757, 72.969), "V": ("Vaavu", 3.471, 73.547), "F": ("Faafu", 3.057, 72.890),
    "M": ("Meemu", 2.922, 73.579), "Dh": ("Dhaalu", 2.671, 72.894), "Th": ("Thaa", 2.188, 73.095),
    "L": ("Laamu", 1.833, 73.503), "GA": ("Gaafu Alif", 0.759, 73.434), "GDh": ("Gaafu Dhaalu", 0.530, 72.996),
    "Gn": ("Gnaviyani", -0.299, 73.424), "S": ("Addu", -0.615, 73.087),
}
MODELS = ["ecmwf_ifs025", "gfs_seamless", "icon_seamless"]
RANK = {"green": 0, "white": 1, "yellow": 2, "orange": 3, "red": 4}


def km(a, b, c, d):
    r = radians
    x = sin(r(c - a) / 2) ** 2 + cos(r(a)) * cos(r(c)) * sin(r(d - b) / 2) ** 2
    return 2 * 6371 * asin(sqrt(x))


def mvtime(iso):
    t = datetime.fromisoformat(iso.replace("Z", "+00:00")) if isinstance(iso, str) else iso
    return (t.astimezone(timezone.utc) + MV).strftime("%a %H:%M")


def load(path, default):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "maldives-weather-alerts"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read())


def send(topic, title, message, priority=3, tags=None):
    body = json.dumps({"topic": topic, "title": title, "message": message, "priority": priority,
                       "tags": tags or ["warning"], "click": APP_URL}).encode()
    req = urllib.request.Request("https://ntfy.sh/", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        r.read()
    print("ntfy sent:", title)


# ---------- forecast levels (same thresholds as the app) ----------
def lvl(v, t):
    return 4 if v >= t[3] else 3 if v >= t[2] else 2 if v >= t[1] else 1 if v >= t[0] else 0


INF = float("inf")


def evaluate(times, p, w, g, c, waves):
    """Return (level, first hazard name, its time) for the next 72 hours of one model."""
    now = datetime.now(timezone.utc)
    T = [datetime.fromisoformat(t + "+00:00") for t in times]
    idx = [i for i, t in enumerate(T) if now - timedelta(hours=1) <= t <= now + timedelta(hours=72)]
    if not idx:
        return 0, None, None
    p = [x or 0 for x in p]
    best = []

    def peak(arr, th, name, shift=0):
        for i in idx:
            v = arr[i] if arr[i] is not None else 0
            lv = lvl(v, th)
            if lv:
                best.append((lv, name, T[max(idx[0], i - shift)]))

    roll = lambda k: [sum(p[max(0, i - k + 1): i + 1]) for i in range(len(p))]
    peak(w, [23, 30, 40, 55], "strong winds")
    peak(g, [INF, 45, 58, 75], "wind gusts")
    peak(p, [INF, 30, 50, INF], "torrential rain")
    peak(roll(6), [INF, INF, 80, INF], "heavy rain", 5)
    peak(roll(24), [50, 80, 120, 200], "heavy rain", 23)
    peak([2 if (x or 0) >= 96 else 1 if x == 95 else 0 for x in c], [1, 2, INF, INF], "thunderstorms")
    if waves:
        for t, v in waves:
            if v is not None and now - timedelta(hours=1) <= t <= now + timedelta(hours=72):
                lv = lvl(v, [2, 2.5, 3.5, 4.5])
                if lv:
                    best.append((lv, "rough seas", t))
    if not best:
        return 0, None, None
    top = max(b[0] for b in best)
    first = min((b for b in best if b[0] == top), key=lambda b: b[2])
    return top, first[1], first[2]


def forecast_levels(codes):
    lat = ",".join(str(PLACES[c][1]) for c in codes)
    lon = ",".join(str(PLACES[c][2]) for c in codes)
    f = get_json("https://api.open-meteo.com/v1/forecast?latitude=" + lat + "&longitude=" + lon +
                 "&hourly=precipitation,wind_speed_10m,wind_gusts_10m,weather_code&models=" + ",".join(MODELS) +
                 "&wind_speed_unit=mph&timezone=GMT&forecast_days=4")
    try:
        m = get_json("https://marine-api.open-meteo.com/v1/marine?latitude=" + lat + "&longitude=" + lon +
                     "&hourly=wave_height&timezone=GMT&forecast_days=4")
    except Exception:
        m = None
    f = f if isinstance(f, list) else [f]
    m = (m if isinstance(m, list) else [m]) if m else [None] * len(codes)
    out = {}
    for k, code in enumerate(codes):
        h = f[k]["hourly"]
        mh = m[k] and m[k].get("hourly")
        waves = [(datetime.fromisoformat(t + "+00:00"), v) for t, v in zip(mh["time"], mh["wave_height"])] if mh else None
        runs = []
        for mod in MODELS:
            p = h.get("precipitation_" + mod)
            if not p or all(v is None for v in p):
                continue
            runs.append(evaluate(h["time"], p, h.get("wind_speed_10m_" + mod) or [],
                                 h.get("wind_gusts_10m_" + mod) or h.get("wind_speed_10m_" + mod) or [],
                                 h.get("weather_code_" + mod) or [], waves))
        if not runs:
            continue
        runs.sort(key=lambda r: -r[0])
        cons = runs[1] if len(runs) > 1 else runs[0]  # the level at least two models reach
        agree = sum(1 for r in runs if r[0] >= cons[0])
        out[code] = {"level": cons[0], "hazard": cons[1], "t": cons[2], "agree": agree, "n": len(runs)}
    return out


def run(data_dir):
    cfg = load(os.path.join(ROOT, "notify.json"), {})
    topic = (cfg.get("ntfy_topic") or "").strip()
    if not topic:
        print("notify: no ntfy_topic set, skipping")
        return
    codes = [c for c in cfg.get("my_places", ["K"]) if c in PLACES] or ["K"]
    min_level = int(cfg.get("min_level", 2))
    state_path = os.path.join(data_dir, "notify_state.json")
    state = load(state_path, {})
    now = datetime.now(timezone.utc)

    # 1) forecast level rises
    try:
        levels = forecast_levels(codes)
        prev = state.get("levels", {})
        for code, r in levels.items():
            if r["level"] >= min_level and r["level"] > prev.get(code, 0):
                send(topic, f"{NAMES[r['level']]} forecast for {PLACES[code][0]}",
                     f"{r['hazard'].capitalize()} from {mvtime(r['t'])} Maldives time "
                     f"({r['agree']} of {r['n']} forecast models). Forecast-based, not an official warning.",
                     priority=[3, 3, 3, 4, 5][r["level"]], tags=["warning"])
        state["levels"] = {c: r["level"] for c, r in levels.items()}
    except Exception as e:
        print("notify: forecast step failed:", e, file=sys.stderr)

    # 2) official Maldives Met Service alerts (data/mms.json, saved by the hourly Claude check)
    if cfg.get("official_alerts", True):
        mms = load(os.path.join(data_dir, "mms.json"), None)
        if mms is not None:
            mine = [a for a in mms.get("alerts", []) if set(a.get("atolls", [])) & set(codes)]
            sig = json.dumps(sorted((str(a.get("level")), str(a.get("hazard")), str(a.get("until"))) for a in mine))
            prev = state.get("mms_sig")
            if sig != prev:
                if mine:
                    rank = lambda a: RANK.get(str(a.get("level", "")).lower(), 0)
                    top = max(mine, key=rank)
                    lvname = str(top.get("level", "")).capitalize()
                    where = ", ".join(PLACES[c][0] for c in codes if c in top.get("atolls", []))
                    send(topic, f"Official MMS {lvname} alert",
                         f"{top.get('hazard') or 'Weather alert'} for {where}"
                         f"{' until ' + str(top['until']) if top.get('until') else ''}. Source: Maldives Meteorological Service.",
                         priority={"Red": 5, "Orange": 5, "Yellow": 4}.get(lvname, 3), tags=["rotating_light"])
                elif prev not in (None, "[]"):
                    send(topic, "Official MMS alert ended",
                         "The Maldives Met Service alert for your places is no longer in force.", priority=3, tags=["white_check_mark"])
                state["mms_sig"] = sig

    # 3) new IMD cyclone advisory
    if cfg.get("imd_updates", True):
        imd = load(os.path.join(data_dir, "imd.json"), {})
        adv, track = imd.get("advisory") or {}, imd.get("track") or []
        if track and adv.get("no") and adv.get("no") != state.get("imd_no"):
            home = PLACES[codes[0]]
            best = min(track, key=lambda p: km(home[1], home[2], p["lat"], p["lon"]))
            a = track[0]
            send(topic, f"{adv.get('name') or 'Cyclone'} - IMD advisory {adv['no']}",
                 f"{a['cat']}, winds {a['wmin']}-{a['wmax']} km/h gusting {a['gust']}, "
                 f"{round(km(home[1], home[2], a['lat'], a['lon']) / 10) * 10} km from {home[0]}. "
                 f"Closest forecast approach about {round(km(home[1], home[2], best['lat'], best['lon']) / 10) * 10} km "
                 f"around {mvtime(best['t'])}.", priority=4, tags=["cyclone"])
            state["imd_no"] = adv["no"]

    # 4) strong gusts measured at a nearby airport
    gmin = cfg.get("gust_alert_mph", 45)
    if gmin:
        obs = load(os.path.join(data_dir, "obs.json"), {}).get("stations", [])
        sent = state.setdefault("gusts", {})
        for s in obs:
            if s.get("lat") is None or not s.get("time"):
                continue
            near = [c for c in codes if km(PLACES[c][1], PLACES[c][2], s["lat"], s["lon"]) < 80]
            g = s.get("wgst_mph") or 0
            last = sent.get(s["id"])
            if near and g >= gmin and (not last or datetime.fromisoformat(last.replace("Z", "+00:00")) < now - timedelta(hours=3)):
                send(topic, f"Gusts of {round(g)} mph at {s['name']}",
                     f"Measured {mvtime(s['time'])} Maldives time, mean wind {round(s.get('wspd_mph') or 0)} mph.",
                     priority=4, tags=["dash"])
                sent[s["id"]] = now.strftime("%Y-%m-%dT%H:%MZ")

    with open(state_path, "w") as fh:
        json.dump(state, fh, indent=1)
