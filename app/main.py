import os
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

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
ORS_API_KEY = os.environ.get("ORS_API_KEY", "")
TOMTOM_API_KEY = os.environ.get("TOMTOM_API_KEY", "")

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


def geocode_ors(q):
    r = requests.get("https://api.openrouteservice.org/geocode/search",
                     params={"api_key": ORS_API_KEY, "text": q, "size": 1}, timeout=10)
    r.raise_for_status()
    return r.json()["features"][0]["geometry"]["coordinates"]


@app.get("/api/route")
def api_route():
    if not ORS_API_KEY:
        return jsonify({"error": "ORS_API_KEY fehlt (Stack-Variable setzen)."}), 400
    start, end = get_setting("route_from"), get_setting("route_to")
    try:
        a, b = geocode_ors(start), geocode_ors(end)
        r = requests.post("https://api.openrouteservice.org/v2/directions/driving-car",
                          headers={"Authorization": ORS_API_KEY},
                          json={"coordinates": [a, b]}, timeout=20)
        r.raise_for_status()
        s = r.json()["routes"][0]["summary"]
        out = {"from": start, "to": end, "distance_km": round(s["distance"] / 1000, 1),
               "duration_min": round(s["duration"] / 60), "traffic_min": None, "incidents": None}
        if TOMTOM_API_KEY:
            try:
                loc = f"{a[1]},{a[0]}:{b[1]},{b[0]}"
                t = requests.get(
                    f"https://api.tomtom.com/routing/1/calculateRoute/{loc}/json",
                    params={"key": TOMTOM_API_KEY, "traffic": "true", "travelMode": "car"}, timeout=20)
                t.raise_for_status()
                ts = t.json()["routes"][0]["summary"]
                out["traffic_min"] = round(ts["travelTimeInSeconds"] / 60)
                out["incidents"] = round(ts.get("trafficDelayInSeconds", 0) / 60)
            except Exception as e:
                out["traffic_error"] = str(e)
        return jsonify(out)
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
