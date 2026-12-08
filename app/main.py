import json
import os
import re
import sqlite3
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlparse

import icalendar
import recurring_ical_events
import requests
import yfinance as yf
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret")
DATA_DIR = Path(os.environ.get("DATA_DIR", "/app/data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "dashboard.db"
TOMTOM_API_KEY = os.environ.get("TOMTOM_API_KEY", "").strip()
ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
           "Accept": "application/json"}
EXCHANGES = {"Tradegate": ".DE", "Xetra": ".DE", "Frankfurt": ".F",
             "NASDAQ": "", "NYSE": "", "LSE": ".L"}


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.executescript("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        defaults = {"widgets": "weather,route,stocks,portfolio,calendar",
                    "weather_location": "Berlin", "weather_lat": "52.52", "weather_lon": "13.405",
                    "route_from": "Berlin", "route_to": "Potsdam",
                    "stock_widgets": "[]", "holdings": "[]", "calendars": "[]"}
        for k, v in defaults.items():
            con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))


init_db()


def get_setting(key, default=""):
    with db() as con:
        r = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def set_setting(key, value):
    with db() as con:
        con.execute("INSERT INTO settings(key,value) VALUES(?,?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def get_json_setting(key, default):
    try:
        return json.loads(get_setting(key, json.dumps(default)))
    except Exception:
        return default


def set_json_setting(key, value):
    set_setting(key, json.dumps(value, ensure_ascii=False))


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/settings")
def api_settings():
    return jsonify({"widgets": get_setting("widgets"),
                    "weather_location": get_setting("weather_location"),
                    "weather_lat": get_setting("weather_lat"), "weather_lon": get_setting("weather_lon"),
                    "route_from": get_setting("route_from"), "route_to": get_setting("route_to"),
                    "stock_widgets": get_json_setting("stock_widgets", []),
                    "holdings": get_json_setting("holdings", []),
                    "calendars": get_json_setting("calendars", [])})


@app.post("/api/settings")
def api_save_settings():
    d = request.get_json(force=True)
    simple = {"widgets", "weather_location", "weather_lat", "weather_lon", "route_from", "route_to"}
    for k, v in d.items():
        if k in simple:
            set_setting(k, ",".join(v) if isinstance(v, list) else str(v))
        elif k in {"stock_widgets", "holdings", "calendars"} and isinstance(v, list):
            set_json_setting(k, v)
    return jsonify({"ok": True})


def yahoo_search(q):
    last_error = None
    for host in ("query2.finance.yahoo.com", "query1.finance.yahoo.com"):
        try:
            r = requests.get(f"https://{host}/v1/finance/search",
                             params={"q": q, "quotesCount": 10, "newsCount": 0,
                                     "lang": "de", "region": "DE"},
                             headers=HEADERS, timeout=12)
            r.raise_for_status()
            quotes = r.json().get("quotes", [])
            if quotes:
                return quotes
            last_error = "Keine Treffer"
        except Exception as e:
            last_error = str(e)
    raise ValueError(last_error or "Suche fehlgeschlagen")


@app.get("/api/resolve")
def api_resolve():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify([])
    try:
        quotes = yahoo_search(q)
        out = []
        for x in quotes:
            if x.get("symbol"):
                out.append({"symbol": x["symbol"],
                            "name": x.get("shortname") or x.get("longname") or x["symbol"],
                            "exchange": x.get("exchDisp") or x.get("exchange") or "",
                            "type": x.get("quoteType") or "",
                            "isin": q.upper() if ISIN_RE.match(q.upper()) else None})
        return jsonify(out)
    except Exception as e:
        return jsonify({"error": f"Suche fehlgeschlagen: {e}"}), 502


@app.get("/api/weather")
def api_weather():
    try:
        r = requests.get("https://api.brightsky.dev/current_weather",
                         params={"lat": get_setting("weather_lat"), "lon": get_setting("weather_lon"),
                                 "units": "dwd"}, timeout=10)
        r.raise_for_status()
        w = r.json()["weather"]
        return jsonify({"location": get_setting("weather_location"),
                        "temperature": w.get("temperature"), "condition": w.get("condition"),
                        "wind_speed": w.get("wind_speed_10"), "humidity": w.get("relative_humidity"),
                        "source": "Deutscher Wetterdienst (via Bright Sky)"})
    except Exception as e:
        return jsonify({"error": str(e)}), 502


def tomtom_geocode(q):
    r = requests.get(f"https://api.tomtom.com/search/2/geocode/{quote(q)}.json",
                     params={"key": TOMTOM_API_KEY, "limit": 1,
                             "countrySet": "DE,AT,CH,NL,FR,PL,CZ,DK,BE,LU,IT"}, timeout=10)
    r.raise_for_status()
    res = r.json().get("results", [])
    if not res:
        raise ValueError(f"Ort nicht gefunden: {q}")
    p = res[0]["position"]
    return p["lat"], p["lon"]


@app.get("/api/route")
def api_route():
    if not TOMTOM_API_KEY:
        return jsonify({"error": "TOMTOM_API_KEY fehlt (Stack-Variable setzen)."}), 400
    start, end = get_setting("route_from"), get_setting("route_to")
    try:
        a, b = tomtom_geocode(start), tomtom_geocode(end)
        loc = f"{a[0]},{a[1]}:{b[0]},{b[1]}"
        r = requests.get(f"https://api.tomtom.com/routing/1/calculateRoute/{loc}/json",
                         params={"key": TOMTOM_API_KEY, "traffic": "true", "travelMode": "car",
                                 "computeTravelTimeFor": "all"}, timeout=20)
        r.raise_for_status()
        s = r.json()["routes"][0]["summary"]
        free = s.get("noTrafficTravelTimeInSeconds")
        return jsonify({"from": start, "to": end,
                        "distance_km": round(s["lengthInMeters"] / 1000, 1),
                        "duration_min": round(s["travelTimeInSeconds"] / 60),
                        "free_flow_min": round(free / 60) if free else None,
                        "delay_min": round(s.get("trafficDelayInSeconds", 0) / 60),
                        "arrival": s.get("arrivalTime")})
    except requests.HTTPError as e:
        return jsonify({"error": f"TomTom-Fehler {e.response.status_code}: {e.response.text[:200]}"}), 502
    except Exception as e:
        return jsonify({"error": str(e)}), 502


def ysym(symbol, exchange):
    if "." in symbol:
        return symbol
    return symbol + EXCHANGES.get(exchange, "")


@app.get("/api/stock")
def api_stock():
    wid = request.args.get("id")
    widgets = get_json_setting("stock_widgets", [])
    w = next((x for x in widgets if x.get("id") == wid), None)
    if not w:
        return jsonify({"error": "Widget nicht gefunden"}), 404
    symbol, ex = w["symbol"], w.get("exchange", "Tradegate")
    try:
        fi = yf.Ticker(ysym(symbol, ex)).fast_info
        return jsonify({"id": wid, "symbol": symbol, "name": w.get("name") or symbol, "exchange": ex,
                        "price": fi["last_price"], "previous_close": fi["previous_close"],
                        "currency": fi["currency"]})
    except Exception as e:
        return jsonify({"error": f"Kurs nicht verfügbar: {e}"}), 502


@app.get("/api/portfolio")
def api_portfolio():
    holdings = get_json_setting("holdings", [])
    res, tv, tc = [], 0.0, 0.0
    for h in holdings:
        try:
            t = yf.Ticker(ysym(h["symbol"], h.get("exchange", "Tradegate")))
            cur = float(t.fast_info["last_price"])
            d0 = datetime.strptime(h["purchase_date"], "%Y-%m-%d").date()
            hist = t.history(start=d0.isoformat(), end=(d0 + timedelta(days=7)).isoformat())
            hp = float(hist["Close"].iloc[0]) if not hist.empty else None
            qty = h.get("quantity")
            if not qty and h.get("purchase_value") and hp:
                qty = h["purchase_value"] / hp
            qty = qty or 0
            cost = h.get("purchase_value") or (qty * hp if hp else 0)
            val = qty * cur
            tv += val
            tc += cost
            res.append({**h, "quantity": qty, "current_price": cur, "purchase_price": hp,
                        "current_value": val, "cost": cost})
        except Exception as e:
            res.append({**h, "error": str(e)})
    p = tv - tc
    return jsonify({"holdings": res, "total_value": tv, "total_cost": tc, "profit": p,
                    "profit_percent": p / tc * 100 if tc else 0})


@app.get("/api/calendar")
def api_calendar():
    today = date.today()
    events = []
    for cal in get_json_setting("calendars", []):
        try:
            resp = requests.get(cal["url"], timeout=15)
            resp.raise_for_status()
            parsed = icalendar.Calendar.from_ical(resp.content)
            for ev in recurring_ical_events.of(parsed).at(today):
                s = ev.get("DTSTART").dt
                allday = not isinstance(s, datetime)
                events.append({"calendar": cal["name"], "title": str(ev.get("SUMMARY", "(ohne Titel)")),
                               "time": "ganztägig" if allday else s.strftime("%H:%M"),
                               "sort": "00:00" if allday else s.strftime("%H:%M"),
                               "location": str(ev.get("LOCATION", "")) or None})
        except Exception as e:
            events.append({"calendar": cal["name"], "title": "Fehler: " + str(e), "time": "", "sort": "99"})
    events.sort(key=lambda e: e["sort"])
    return jsonify({"date": today.isoformat(), "events": events, "calendars": get_json_setting("calendars", [])})
