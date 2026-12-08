import os
import sqlite3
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

EXCHANGES = {"Tradegate": ".DE", "Xetra": ".DE", "Frankfurt": ".F",
             "NASDAQ": "", "NYSE": "", "LSE": ".L"}


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS holdings (
            id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, name TEXT,
            asset_type TEXT DEFAULT 'stock', exchange TEXT DEFAULT 'Tradegate',
            purchase_date TEXT NOT NULL, quantity REAL, purchase_value REAL);
        CREATE TABLE IF NOT EXISTS calendars (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, url TEXT NOT NULL);
        """)
        defaults = {
            "widgets": "weather,route,stocks,portfolio,calendar",
            "weather_location": "Berlin", "weather_lat": "52.52", "weather_lon": "13.405",
            "route_from": "Berlin", "route_to": "Potsdam",
            "stock_symbol": "SAP", "stock_exchange": "Tradegate"}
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


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/settings")
def api_settings():
    with db() as con:
        rows = con.execute("SELECT key,value FROM settings").fetchall()
    return jsonify({r["key"]: r["value"] for r in rows})


@app.post("/api/settings")
def api_save_settings():
    data = request.get_json(force=True)
    allowed = {"widgets", "weather_location", "weather_lat", "weather_lon",
               "route_from", "route_to", "stock_symbol", "stock_exchange"}
    for k, v in data.items():
        if k in allowed:
            set_setting(k, ",".join(v) if isinstance(v, list) else str(v))
    return jsonify({"ok": True})


@app.get("/api/geocode")
def api_geocode():
    q = request.args.get("q", "")
    try:
        r = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                         params={"name": q, "count": 5, "language": "de"}, timeout=10)
        return jsonify(r.json().get("results", []))
    except Exception as e:
        return jsonify({"error": str(e)}), 502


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
                     params={"key": TOMTOM_API_KEY, "limit": 1, "countrySet": "DE,AT,CH,NL,FR,PL,CZ,DK,BE,LU,IT"},
                     timeout=10)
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
        return jsonify({
            "from": start, "to": end,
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
    symbol, ex = get_setting("stock_symbol"), get_setting("stock_exchange")
    try:
        fi = yf.Ticker(ysym(symbol, ex)).fast_info
        return jsonify({"symbol": symbol, "exchange": ex, "price": fi["last_price"],
                        "previous_close": fi["previous_close"], "currency": fi["currency"]})
    except Exception as e:
        return jsonify({"error": f"Kurs nicht verfügbar: {e}"}), 502


@app.get("/api/portfolio")
def api_portfolio():
    with db() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM holdings ORDER BY purchase_date")]
    res, tv, tc = [], 0.0, 0.0
    for h in rows:
        try:
            t = yf.Ticker(ysym(h["symbol"], h["exchange"]))
            cur = float(t.fast_info["last_price"])
            d0 = datetime.strptime(h["purchase_date"], "%Y-%m-%d").date()
            hist = t.history(start=d0.isoformat(), end=(d0 + timedelta(days=7)).isoformat())
            hp = float(hist["Close"].iloc[0]) if not hist.empty else None
            qty = h["quantity"]
            if not qty and h["purchase_value"] and hp:
                qty = h["purchase_value"] / hp
            qty = qty or 0
            cost = h["purchase_value"] or (qty * hp if hp else 0)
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


@app.post("/api/portfolio")
def api_add_holding():
    d = request.get_json(force=True)
    if not d.get("symbol") or not d.get("purchase_date"):
        return jsonify({"error": "symbol und purchase_date erforderlich"}), 400
    if not d.get("quantity") and not d.get("purchase_value"):
        return jsonify({"error": "Anzahl oder Kaufwert erforderlich"}), 400
    with db() as con:
        con.execute("INSERT INTO holdings(symbol,name,asset_type,exchange,purchase_date,quantity,purchase_value)"
                    " VALUES(?,?,?,?,?,?,?)",
                    (d["symbol"].strip(), d.get("name"), d.get("asset_type", "stock"),
                     d.get("exchange", "Tradegate"), d["purchase_date"],
                     d.get("quantity"), d.get("purchase_value")))
    return jsonify({"ok": True})


@app.delete("/api/portfolio/<int:i>")
def api_del_holding(i):
    with db() as con:
        con.execute("DELETE FROM holdings WHERE id=?", (i,))
    return jsonify({"ok": True})


@app.get("/api/calendar")
def api_calendar():
    today = date.today()
    events = []
    with db() as con:
        cals = [dict(r) for r in con.execute("SELECT * FROM calendars")]
    for cal in cals:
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
    return jsonify({"date": today.isoformat(), "events": events, "calendars": cals})


@app.post("/api/calendar")
def api_add_cal():
    d = request.get_json(force=True)
    url = (d.get("url") or "").replace("webcal://", "https://")
    if not d.get("name") or urlparse(url).scheme not in {"http", "https"}:
        return jsonify({"error": "Name und http(s)/webcal-URL erforderlich"}), 400
    with db() as con:
        con.execute("INSERT INTO calendars(name,url) VALUES(?,?)", (d["name"], url))
    return jsonify({"ok": True})


@app.delete("/api/calendar/<int:i>")
def api_del_cal(i):
    with db() as con:
        con.execute("DELETE FROM calendars WHERE id=?", (i,))
    return jsonify({"ok": True})
