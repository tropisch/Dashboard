import json
import os
import re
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
ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
           "Accept": "text/calendar, application/json, */*"}
EXCHANGES = {"Tradegate": ".DE", "Xetra": ".DE", "Frankfurt": ".F",
             "NASDAQ": "", "NYSE": "", "LSE": ".L"}
WASTE_ICS = ("webcal://erlangen.mein-abfallkalender.online/ical.ics?sid=7879&cd=inline&ft=6&fu=webcal_other"
             "&fp=next_30&wids=150,153,152,151,149&uid=219387&pwid=34f0403ce7&cid=24")
RANGES = {"7": 7, "30": 30, "90": 90, "180": 180, "365": 365}


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.executescript("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        defaults = {"widgets": "weather,route,stocks,portfolio,calendar,waste",
                    "widget_order": "weather,route,stocks,portfolio,calendar,waste",
                    "weather_location": "Berlin", "weather_lat": "52.52", "weather_lon": "13.405",
                    "route_from": "Berlin", "route_to": "Potsdam",
                    "route_text": "Fahrt zur Arbeit",
                    "stock_widgets": "[]", "holdings": "[]", "calendars": "[]",
                    "waste_ics_url": WASTE_ICS}
        for k, v in defaults.items():
            con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))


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


def migrate_db():
    widgets = get_setting("widgets", "")
    if "waste" not in widgets.split(","):
        widgets = (widgets + ",waste").strip(",")
        set_setting("widgets", widgets)
    order = get_setting("widget_order", "")
    if "waste" not in order.split(","):
        order = (order + ",waste").strip(",")
        set_setting("widget_order", order)
    if not get_setting("waste_ics_url"):
        set_setting("waste_ics_url", WASTE_ICS)


init_db()
migrate_db()


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/settings")
def api_settings():
    return jsonify({"widgets": get_setting("widgets"),
                    "widget_order": get_setting("widget_order"),
                    "weather_location": get_setting("weather_location"),
                    "weather_lat": get_setting("weather_lat"), "weather_lon": get_setting("weather_lon"),
                    "route_from": get_setting("route_from"), "route_to": get_setting("route_to"),
                    "route_text": get_setting("route_text"),
                    "stock_widgets": get_json_setting("stock_widgets", []),
                    "holdings": get_json_setting("holdings", []),
                    "calendars": get_json_setting("calendars", []),
                    "waste_ics_url": get_setting("waste_ics_url")})


@app.post("/api/settings")
def api_save_settings():
    d = request.get_json(force=True)
    simple = {"widgets", "widget_order", "weather_location", "weather_lat", "weather_lon",
              "route_from", "route_to", "route_text", "waste_ics_url"}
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
    lat, lon = get_setting("weather_lat"), get_setting("weather_lon")
    try:
        cur = requests.get("https://api.brightsky.dev/current_weather",
                           params={"lat": lat, "lon": lon, "units": "dwd"}, timeout=10).json()["weather"]
        today = date.today()
        fc = requests.get("https://api.brightsky.dev/weather",
                          params={"lat": lat, "lon": lon, "date": today.isoformat(),
                                  "last_date": today.isoformat(), "tz": "Europe/Berlin",
                                  "units": "dwd"}, timeout=15).json()
        hours = fc.get("weather", [])
        temps = [h["temperature"] for h in hours if h.get("temperature") is not None]
        precip = sum(h.get("precipitation") or 0 for h in hours)
        wind = max((h.get("wind_speed_10") or 0) for h in hours)
        forecast = {"max_temperature": max(temps) if temps else None,
                    "min_temperature": min(temps) if temps else None,
                    "precipitation_sum": round(precip, 1), "max_wind_speed": wind,
                    "hourly": [{"time": h.get("timestamp"), "temperature": h.get("temperature"),
                                "condition": h.get("condition"), "precipitation": h.get("precipitation")}
                               for h in hours]}
        warnings = []
        try:
            d = 0.15
            bbox = f"{float(lon)-d},{float(lat)-d},{float(lon)+d},{float(lat)+d}"
            r = requests.get("https://maps.dwd.de/geoserver/dwd/ows",
                             params={"service": "WFS", "version": "2.0.0", "request": "GetFeature",
                                     "typeName": "dwd:Warnungen_Gemeinden",
                                     "outputFormat": "application/json", "bbox": bbox},
                             headers=HEADERS, timeout=15)
            r.raise_for_status()
            for f in r.json().get("features", []):
                p = f.get("properties", {})
                warnings.append({"event": p.get("EVENT") or p.get("event"),
                                 "severity": p.get("SEVERITY") or p.get("severity"),
                                 "headline": p.get("HEADLINE") or p.get("headline"),
                                 "description": p.get("DESCRIPTION") or p.get("description"),
                                 "effective": p.get("EFFECTIVE") or p.get("effective"),
                                 "expires": p.get("EXPIRES") or p.get("expires")})
        except Exception as e:
            warnings = [{"error": f"DWD-Warnungen nicht verfügbar: {e}"}]
        cond = (cur.get("condition") or "").lower()
        icon = "🌤️"
        if "snow" in cond or "sleet" in cond: icon = "❄️"
        elif "thunder" in cond: icon = "⛈️"
        elif "rain" in cond or "drizzle" in cond or "shower" in cond: icon = "🌧️"
        elif "fog" in cond or "mist" in cond or "haze" in cond: icon = "🌫️"
        elif "clear" in cond or "sunny" in cond or "sun" in cond: icon = "☀️"
        elif "cloud" in cond or "overcast" in cond or "partly" in cond: icon = "☁️"
        return jsonify({"location": get_setting("weather_location"),
                        "icon": icon,
                        "current": {"temperature": cur.get("temperature"), "condition": cur.get("condition"),
                                    "wind_speed": cur.get("wind_speed_10"),
                                    "humidity": cur.get("relative_humidity"),
                                    "precipitation": cur.get("precipitation"),
                                    "timestamp": cur.get("timestamp")},
                        "forecast": forecast, "warnings": warnings,
                        "source": "Deutscher Wetterdienst (via Bright Sky und DWD GeoServer)"})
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
        return jsonify({"from": start, "to": end, "text": get_setting("route_text", "Fahrt"),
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


def history_series(ticker, days=7):
    period_map = {7: "8d", 30: "1mo", 90: "3mo", 180: "6mo", 365: "1y", 0: "max"}
    period = period_map.get(days, "8d")
    hist = ticker.history(period=period)
    if hist.empty:
        return []
    return [{"date": idx.strftime("%Y-%m-%d"), "value": float(row["Close"])}
            for idx, row in hist.iterrows()]


def trend_percent(series):
    if len(series) < 2 or not series[0]["value"]:
        return None
    return (series[-1]["value"] / series[0]["value"] - 1) * 100


@app.get("/api/stock")
def api_stock():
    wid = request.args.get("id")
    days = int(request.args.get("days", "7"))
    if days not in RANGES and days != 0:
        days = 7
    widgets = get_json_setting("stock_widgets", [])
    w = next((x for x in widgets if x.get("id") == wid), None)
    if not w:
        return jsonify({"error": "Widget nicht gefunden"}), 404
    symbol, ex = w["symbol"], w.get("exchange", "Tradegate")
    try:
        t = yf.Ticker(ysym(symbol, ex))
        fi = t.fast_info
        hist = history_series(t, days)
        return jsonify({"id": wid, "symbol": symbol, "name": w.get("name") or symbol, "exchange": ex,
                        "price": fi["last_price"], "previous_close": fi["previous_close"],
                        "currency": "EUR", "trend_7d": trend_percent(hist), "history": hist,
                        "days": days})
    except Exception as e:
        return jsonify({"error": f"Kurs nicht verfügbar: {e}"}), 502


@app.get("/api/portfolio")
def api_portfolio():
    days = int(request.args.get("days", "7"))
    if days not in RANGES and days != 0:
        days = 7
    holdings = get_json_setting("holdings", [])
    res, tv, tc = [], 0.0, 0.0
    daily = {}
    profit_history = {}
    first_purchase = None
    for h in holdings:
        try:
            t = yf.Ticker(ysym(h["symbol"], h.get("exchange", "Tradegate")))
            cur = float(t.fast_info["last_price"])
            d0 = datetime.strptime(h["purchase_date"], "%Y-%m-%d").date()
            if not first_purchase or d0 < first_purchase:
                first_purchase = d0
            hist = t.history(start=d0.isoformat(), end=(d0 + timedelta(days=7)).isoformat())
            hp = float(hist["Close"].iloc[0]) if not hist.empty else None
            qty = h.get("quantity")
            if not qty and h.get("purchase_value") and hp:
                qty = h["purchase_value"] / hp
            qty = qty or 0
            cost = h.get("purchase_value") or (qty * hp if hp else 0)
            val = qty * cur
            profit = val - cost
            pct = (profit / cost * 100) if cost else None
            tv += val
            tc += cost
            hist7 = history_series(t, 7)
            for x in hist7:
                daily[x["date"]] = daily.get(x["date"], 0) + qty * x["value"]
            full = t.history(start=first_purchase.isoformat(), period="max") if first_purchase else t.history(period="1mo")
            for idx, row in full.iterrows():
                d = idx.strftime("%Y-%m-%d")
                profit_history[d] = profit_history.get(d, 0) + qty * float(row["Close"])
            res.append({**h, "quantity": qty, "current_price": cur, "purchase_price": hp,
                        "current_value": val, "cost": cost, "profit": profit, "profit_percent": pct,
                        "history": hist7})
        except Exception as e:
            res.append({**h, "error": str(e)})
    profit = tv - tc
    if days == 0:
        start_date = first_purchase or date.today()
    else:
        start_date = date.today() - timedelta(days=days)
    history = [{"date": d, "value": v} for d, v in sorted(daily.items()) if d >= start_date.isoformat()]
    profit_series = [{"date": d, "value": v - tc} for d, v in sorted(profit_history.items())
                     if first_purchase and d >= max(start_date, first_purchase).isoformat()]
    return jsonify({"holdings": res, "total_value": tv, "total_cost": tc, "profit": profit,
                    "profit_percent": profit / tc * 100 if tc else 0,
                    "history": history, "profit_history": profit_series, "days": days})


@app.get("/api/calendar")
def api_calendar():
    today = date.today()
    events = []
    for cal in get_json_setting("calendars", []):
        try:
            resp = requests.get(cal["url"], timeout=15)
            resp.raise_for_status()
            parsed = icalendar.Calendar.from_ical(resp.content)
            now = datetime.now().astimezone()
            for ev in recurring_ical_events.of(parsed).at(today):
                s = ev.get("DTSTART").dt
                allday = not isinstance(s, datetime)
                if allday:
                    remaining = None
                    start_iso = None
                else:
                    start = s if s.tzinfo else s.replace(tzinfo=now.tzinfo)
                    delta = start - now
                    remaining = max(0, int(delta.total_seconds() // 60))
                    start_iso = start.isoformat()
                events.append({"calendar": cal["name"], "title": str(ev.get("SUMMARY", "(ohne Titel)")),
                               "time": "ganztägig" if allday else s.strftime("%H:%M"),
                               "sort": "00:00" if allday else s.strftime("%H:%M"),
                               "all_day": allday, "start": start_iso, "remaining_minutes": remaining,
                               "location": str(ev.get("LOCATION", "")) or None})
        except Exception as e:
            events.append({"calendar": cal["name"], "title": "Fehler: " + str(e), "time": "", "sort": "99"})
    events.sort(key=lambda e: e["sort"])
    return jsonify({"date": today.isoformat(), "events": events, "calendars": get_json_setting("calendars", [])})


@app.get("/api/waste")
def api_waste():
    raw_url = get_setting("waste_ics_url").strip()
    if not raw_url:
        return jsonify({"error": "Keine ICS-URL konfiguriert."}), 400
    candidates = [raw_url.replace("webcal://", "https://")]
    if raw_url.startswith("http://"):
        candidates.append(raw_url.replace("http://", "https://"))
    today = date.today()
    out, debug = [], {"attempts": [], "days_checked": []}
    last_error = None
    for url in candidates:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=20, allow_redirects=True)
            attempt = {"url_host": urlparse(url).netloc, "status": resp.status_code,
                       "content_type": resp.headers.get("Content-Type", ""),
                       "bytes": len(resp.content or b"")}
            debug["attempts"].append(attempt)
            resp.raise_for_status()
            text = resp.content.decode(resp.encoding or "utf-8", errors="replace")
            attempt["is_ical"] = text.lstrip().upper().startswith("BEGIN:VCALENDAR")
            parsed = icalendar.Calendar.from_ical(resp.content)
            calendar = recurring_ical_events.of(parsed)
            for offset in range(3):
                day = today + timedelta(days=offset)
                day_events = calendar.at(day)
                debug["days_checked"].append({"date": day.isoformat(), "events": len(day_events)})
                for ev in day_events:
                    dt = ev.get("DTSTART").dt
                    event_date = dt.date() if isinstance(dt, datetime) else dt
                    out.append({"date": event_date.isoformat(),
                                "weekday": ["Montag", "Dienstag", "Mittwoch", "Donnerstag",
                                            "Freitag", "Samstag", "Sonntag"][event_date.weekday()],
                                "title": str(ev.get("SUMMARY", "Abfuhr")),
                                "location": str(ev.get("LOCATION", "")) or None})
            out.sort(key=lambda x: (x["date"], x["title"]))
            return jsonify({"location": "Dechsendorf", "days": 3, "collections": out,
                            "debug": debug,
                            "source": "Persönlicher Abfallkalender der Stadt Erlangen"})
        except Exception as e:
            last_error = str(e)
            debug["attempts"][-1]["error"] = last_error
    return jsonify({"error": f"ICS konnte nicht abgerufen oder verarbeitet werden: {last_error}",
                    "debug": debug}), 502
