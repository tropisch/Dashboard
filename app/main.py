import os
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests
import yfinance as yf
from flask import Flask, jsonify, render_template, request, session
from ics import Calendar

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")

DATA_DIR = Path("/app/data")
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "dashboard.db"

ORS_API_KEY = os.environ.get("ORS_API_KEY", "")
TOMTOM_API_KEY = os.environ.get("TOMTOM_API_KEY", "")

EXCHANGES = {
    "Tradegate": ".TG",  # Yahoo verwendet häufig deutsche Ticker mit .DE; Tradegate-Kurse sind nicht immer identisch verfügbar
    "Xetra": ".DE",
    "Frankfurt": ".F",
    "NASDAQ": "",
    "NYSE": "",
    "LSE": ".L",
}

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        CREATE TABLE IF NOT EXISTS holdings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            name TEXT,
            asset_type TEXT DEFAULT 'stock',
            exchange TEXT DEFAULT 'Tradegate',
            purchase_date TEXT NOT NULL,
            quantity REAL,
            purchase_value REAL,
            purchase_price REAL,
            currency TEXT DEFAULT 'EUR'
        );
        CREATE TABLE IF NOT EXISTS calendars (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            url TEXT NOT NULL
        );
        """)
        for key, default in {
            "widgets": "weather,route,stocks,portfolio,calendar",
            "weather_location": "Berlin, Deutschland",
            "weather_lat": "52.5200",
            "weather_lon": "13.4050",
            "route_from": "Berlin, Deutschland",
            "route_to": "Potsdam, Deutschland",
            "stock_symbol": "SAP",
            "stock_exchange": "Tradegate",
        }.items():
            con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (key, default))

init_db()

def get_setting(key, default=""):
    with db() as con:
        row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

def set_setting(key, value):
    with db() as con:
        con.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

@app.get("/")
def index():
    widgets = get_setting("widgets").split(",")
    return render_template("index.html", widgets=widgets)

@app.get("/api/settings")
def api_settings():
    with db() as con:
        rows = con.execute("SELECT key,value FROM settings").fetchall()
    return jsonify({r["key"]: r["value"] for r in rows})

@app.post("/api/settings")
def api_save_settings():
    data = request.get_json(force=True)
    allowed = {"widgets","weather_location","weather_lat","weather_lon","route_from","route_to","stock_symbol","stock_exchange"}
    for key, value in data.items():
        if key in allowed:
            set_setting(key, str(value))
    return jsonify({"ok": True})

@app.get("/api/weather")
def api_weather():
    lat = get_setting("weather_lat", "52.5200")
    lon = get_setting("weather_lon", "13.4050")
    try:
        r = requests.get(
            "https://api.brightsky.dev/current_weather",
            params={"lat": lat, "lon": lon},
            timeout=10,
        )
        r.raise_for_status()
        data = r.json()["weather"]
        return jsonify({
            "location": get_setting("weather_location"),
            "temperature": data["temperature"],
            "condition": data["condition"],
            "wind_speed": data["wind_speed"],
            "precipitation": data["precipitation"],
            "source": "DWD-Daten via Bright Sky",
        })
    except Exception as exc:
        return jsonify({"error": str(exc)}), 502

@app.get("/api/route")
def api_route():
    if not ORS_API_KEY:
        return jsonify({"error": "ORS_API_KEY fehlt. Bitte als Stack-Variable setzen."}), 400
    start = get_setting("route_from")
    end = get_setting("route_to")
    try:
        geo = lambda q: requests.get(
            "https://api.openrouteservice.org/geocode/search",
            params={"api_key": ORS_API_KEY, "text": q, "size": 1},
            timeout=10,
        ).json()["features"][0]["geometry"]["coordinates"]
        a, b = geo(start), geo(end)
        params = {"api_key": ORS_API_KEY, "start": f"{a[0]},{a[1]}", "end": f"{b[0]},{b[1]}"}
        r = requests.get("https://api.openrouteservice.org/v2/directions/driving-car", params=params, timeout=15)
        r.raise_for_status()
        summary = r.json()["routes"][0]["summary"]
        traffic = None
        if TOMTOM_API_KEY:
            # TomTom kann als Ergänzung für Verkehrsdaten angebunden werden.
            traffic = "TomTom-Key konfiguriert; detaillierte Stauauswertung optional erweiterbar."
        return jsonify({
            "from": start, "to": end,
            "distance_km": round(summary["distance"] / 1000, 1),
            "duration_min": round(summary["duration"] / 60),
            "traffic_note": traffic or "OpenRouteService-Routenzeit; live Stau requires a traffic provider.",
        })
    except Exception as exc:
        return jsonify({"error": str(exc)}), 502

def yahoo_symbol(symbol, exchange):
    suffix = EXCHANGES.get(exchange, "")
    if "." in symbol or suffix == "":
        return symbol
    return symbol + suffix

@app.get("/api/stock")
def api_stock():
    symbol = get_setting("stock_symbol", "SAP")
    exchange = get_setting("stock_exchange", "Tradegate")
    try:
        ticker = yf.Ticker(yahoo_symbol(symbol, exchange))
        info = ticker.fast_info
        price = info.last_price or info.previous_close
        return jsonify({
            "symbol": symbol, "exchange": exchange,
            "price": price, "currency": info.currency or "EUR",
            "previous_close": info.previous_close,
        })
    except Exception as exc:
        return jsonify({"error": f"Kurs konnte nicht geladen werden: {exc}"}), 502

@app.get("/api/portfolio")
def api_portfolio():
    with db() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM holdings ORDER BY purchase_date").fetchall()]
    result = []
    total_now = 0.0
    total_cost = 0.0
    for h in rows:
        try:
            ticker = yf.Ticker(yahoo_symbol(h["symbol"], h["exchange"]))
            info = ticker.fast_info
            current = info.last_price or info.previous_close or 0
            historical = None
            hist = ticker.history(start=h["purchase_date"], period="1d")
            if not hist.empty:
                historical = float(hist["Close"].iloc[0])
            quantity = h["quantity"]
            if not quantity and h["purchase_value"] and historical:
                quantity = h["purchase_value"] / historical
            current_value = (quantity or 0) * (current or 0)
            cost_basis = h["purchase_value"] or ((quantity or 0) * (h["purchase_price"] or historical or 0))
            total_now += current_value
            total_cost += cost_basis or 0
            result.append({**h, "quantity": quantity, "current_price": current,
                           "purchase_price_used": historical or h["purchase_price"],
                           "current_value": current_value, "cost_basis": cost_basis})
        except Exception as exc:
            result.append({**h, "error": str(exc)})
    profit = total_now - total_cost
    return jsonify({"holdings": result, "total_value": total_now, "total_cost": total_cost,
                    "profit": profit, "profit_percent": (profit / total_cost * 100) if total_cost else 0})

@app.post("/api/portfolio")
def api_add_holding():
    d = request.get_json(force=True)
    required = ["symbol", "purchase_date"]
    if not all(d.get(k) for k in required):
        return jsonify({"error": "symbol und purchase_date sind erforderlich"}), 400
    with db() as con:
        con.execute("""INSERT INTO holdings
            (symbol,name,asset_type,exchange,purchase_date,quantity,purchase_value,purchase_price,currency)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (d["symbol"], d.get("name"), d.get("asset_type","stock"), d.get("exchange","Tradegate"),
             d["purchase_date"], d.get("quantity"), d.get("purchase_value"), d.get("purchase_price"),
             d.get("currency","EUR")))
    return jsonify({"ok": True})

@app.delete("/api/portfolio/<int:holding_id>")
def api_delete_holding(holding_id):
    with db() as con:
        con.execute("DELETE FROM holdings WHERE id=?", (holding_id,))
    return jsonify({"ok": True})

@app.get("/api/calendar")
def api_calendar():
    today = date.today()
    events = []
    with db() as con:
        calendars = con.execute("SELECT * FROM calendars").fetchall()
    for cal in calendars:
        try:
            text = requests.get(cal["url"], timeout=15).text
            for event in Calendar(text).events:
                begin = event.begin.date()
                if begin == today:
                    events.append({
                        "calendar": cal["name"],
                        "title": event.name or "(Ohne Titel)",
                        "start": event.begin.isoformat(),
                        "end": event.end.isoformat() if event.end else None,
                        "location": event.location,
                    })
        except Exception as exc:
            events.append({"calendar": cal["name"], "error": str(exc)})
    events.sort(key=lambda e: e.get("start") or "")
    return jsonify({"date": today.isoformat(), "events": events})

@app.post("/api/calendar")
def api_add_calendar():
    d = request.get_json(force=True)
    if not d.get("name") or not d.get("url"):
        return jsonify({"error": "name und url erforderlich"}), 400
    parsed = urlparse(d["url"])
    if parsed.scheme not in {"http", "https"}:
        return jsonify({"error": "Nur http(s)-ICS-URLs erlaubt"}), 400
    with db() as con:
        con.execute("INSERT INTO calendars(name,url) VALUES(?,?)", (d["name"], d["url"]))
    return jsonify({"ok": True})

@app.get("/api/calendars")
def api_calendars():
    with db() as con:
        return jsonify([dict(r) for r in con.execute("SELECT * FROM calendars").fetchall()])

@app.delete("/api/calendar/<int:calendar_id>")
def api_delete_calendar(calendar_id):
    with db() as con:
        con.execute("DELETE FROM calendars WHERE id=?", (calendar_id,))
    return jsonify({"ok": True})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
