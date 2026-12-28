# -*- coding: utf-8 -*-
"""LRE | AIRQ SATELLITE ALBANIA | V6.1
CAMS Europe / Open-Meteo. Vlera te modeluara, jo matje ne terren.
Ruaj ciklin e fundit (72 ore) dhe historikun e vlerave aktuale pa dublime.
Pa biblioteka shtese. Funksionon ne Windows dhe GitHub Actions.
"""
import csv
import json
import math
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
KEYS = ["pm2_5", "pm10", "nitrogen_dioxide", "sulphur_dioxide", "carbon_monoxide", "ozone"]
LABELS = ["PM2.5", "PM10", "NO2", "SO2", "CO", "O3"]
CITIES = [
    ("TIRANA", "Tiranë", 41.3275, 19.8187),
    ("DURRES", "Durrës", 41.323, 19.441),
    ("SHKODER", "Shkodër", 42.068, 19.512),
    ("ELBASAN", "Elbasan", 41.112, 20.082),
    ("KORCE", "Korçë", 40.618, 20.780),
    ("VLORE", "Vlorë", 40.466, 19.491),
    ("FIER", "Fier", 40.723, 19.556),
    ("PATOS", "Patos", 40.684, 19.619),
    ("BULQIZE", "Bulqizë", 41.491, 20.221),
    ("GJIROKASTER", "Gjirokastër", 40.075, 20.138),
    ("KUKES", "Kukës", 42.077, 20.421),
    ("BERAT", "Berat", 40.705, 19.952),
    ("BALLSH", "Ballsh", 40.599, 19.735),
    ("FUSHE-KRUJE", "Fushë-Krujë", 41.478, 19.718),
    ("THETH", "Theth", 42.395, 19.774),
]
HEADER = ["Model_Time_UTC", "Model_Time_Local", "Collected_UTC", "City_ID", "City",
          "Requested_Latitude", "Requested_Longitude", "API_Latitude", "API_Longitude"] + [
          label + "_ug_m3" for label in LABELS]

def numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)

def model_times(d):
    t = datetime.fromisoformat(d["current"]["time"])
    if t.tzinfo is None:
        offset = d["utc_offset_seconds"]
        if not isinstance(offset, int) or abs(offset) > 14 * 3600:
            raise ValueError("UTC offset i pavlefshem")
        t = t.replace(tzinfo=timezone(timedelta(seconds=offset)))
    return t.astimezone(timezone.utc).isoformat(timespec="minutes"), t.isoformat(timespec="minutes")

def normalize(d):
    current, hourly = d["current"], d["hourly"]
    model_times(d)
    times = hourly["time"]
    if not isinstance(times, list) or not times:
        raise ValueError("Seria orare mungon")
    for t in times:
        datetime.fromisoformat(t)
    for key in KEYS:
        if key not in current or not numeric(current[key]):
            raise ValueError("Vlera aktuale mungon: " + key)
        if not isinstance(hourly[key], list) or len(hourly[key]) != len(times):
            raise ValueError("Seri jo e plote: " + key)
        if not all(v is None or numeric(v) for v in hourly[key]):
            raise ValueError("Vlere orare e pavlefshme: " + key)
        if not any(numeric(v) for v in hourly[key]):
            raise ValueError("Seria orare eshte bosh: " + key)
    for coord in ("latitude", "longitude"):
        if not numeric(d[coord]):
            raise ValueError("Koordinate e pavlefshme")
    keep = ("latitude", "longitude", "utc_offset_seconds", "timezone", "timezone_abbreviation",
            "current_units", "hourly_units", "current", "hourly")
    return {key: d[key] for key in keep if key in d}

def fetch():
    fields = ",".join(KEYS)
    params = {
        "latitude": ",".join(str(c[2]) for c in CITIES),
        "longitude": ",".join(str(c[3]) for c in CITIES),
        "current": fields, "hourly": fields,
        "domains": "cams_europe", "timezone": "Europe/Tirane", "forecast_days": 3
    }
    url = "https://air-quality-api.open-meteo.com/v1/air-quality?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "LRE-AIRQ-Satellite-Albania/6.1"})
    with urllib.request.urlopen(req, timeout=60) as response:
        rows = json.load(response)
    if not isinstance(rows, list) or len(rows) != len(CITIES):
        raise ValueError("API nuk ktheu 15 pikat e pritshme")
    # Sipas API, pergjigjet jane ne rendin e koordinatave te kerkuara.
    results = {}
    for (code, name, _, _), raw in zip(CITIES, rows):
        results[code] = normalize(raw)
        print(f"{code:14} API OK | {raw['current']['time']} | PM2.5: {raw['current']['pm2_5']}",
              flush=True)
    return results

def atomic_text(path, contents, encoding="utf-8"):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(contents, encoding=encoding)
    temp.replace(path)

def append_history(results, collected):
    grouped = {}
    for code, name, lat, lon in CITIES:
        d = results[code]
        utc, local = model_times(d)
        day = local[:10]
        row = [utc, local, collected, code, name, lat, lon, d["latitude"], d["longitude"]]
        row.extend(d["current"][key] for key in KEYS)
        grouped.setdefault(day, []).append(row)
    added = 0
    for day, new_rows in grouped.items():
        path = DATA / "history" / (day + ".csv")
        old = []
        if path.exists():
            with path.open(encoding="utf-8-sig", newline="") as f:
                reader = csv.reader(f)
                if next(reader, None) != HEADER:
                    raise ValueError("Header CSV i papritur: " + str(path))
                old = list(reader)
            if any(len(row) != len(HEADER) for row in old):
                raise ValueError("Rresht CSV jo i plote: " + str(path))
        known = {(row[0], row[3]) for row in old}
        fresh = [row for row in new_rows if (row[0], row[3]) not in known]
        if not fresh:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".csv.tmp")
        with temp.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(HEADER)
            writer.writerows(old)
            writer.writerows(fresh)
        temp.replace(path)
        print("CSV:", path, "| rreshta te rinj:", len(fresh), flush=True)
        added += len(fresh)
    return added

def save_latest(results, now):
    path = DATA / "latest.json"
    if path.exists():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
            if old.get("results") == results:
                print("Cikli i fundit identik; JSON nuk u rishkrua.")
                return
        except (OSError, ValueError):
            pass
    offset = timezone(timedelta(seconds=results["TIRANA"]["utc_offset_seconds"]))
    local_now = now.astimezone(offset)
    stamp = local_now.isoformat(timespec="seconds")
    dataset = {
        "id": "V61_" + now.strftime("%Y%m%d_%H%M%SZ"),
        "collected": stamp + " (Tirane)",
        "savedAt": int(now.timestamp() * 1000),
        "results": results, "failed": [],
        "source": "CAMS Europe / Open-Meteo",
        "kind": "modeled_air_quality",
    }
    atomic_text(path, json.dumps(dataset, ensure_ascii=False, allow_nan=False, separators=(",", ":")))
    print("JSON:", path, flush=True)

def main():
    print("=" * 60)
    print("AIRQ SATELLITE ALBANIA | CAMS COLLECTOR V6.1 | LRE")
    print("15 pika / 6 parametra / arkiv historik")
    print("=" * 60)
    results = fetch()
    now = datetime.now(timezone.utc)
    added = append_history(results, now.isoformat(timespec="seconds"))
    save_latest(results, now)
    total = sum(len(d["hourly"]["time"]) for d in results.values()) * len(KEYS)
    print("PIKA OK:", len(results), "/ 15")
    print("Vlera orare te ciklit:", total)
    print("Rreshta historike te rinj:", added)
    print("ARKIVIMI: OK")
    print("Dosja:", DATA)

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("GABIM:", e, file=sys.stderr)
        sys.exit(1)
