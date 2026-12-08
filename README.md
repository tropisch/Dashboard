# Personal Dashboard (Docker / Portainer)

Ein selbst gehostetes Dashboard mit auswählbaren Widgets:

- **Wetter** (DWD-Daten via Bright Sky API), Ort frei wählbar
- **Fahrzeit** zwischen zwei Orten inkl. Routeninfo (OpenRouteService; API-Key erforderlich)
- **Aktienkurse** (Yahoo Finance Daten, Börse wählbar, Standard: Tradegate-Symbol)
- **Depot** mit Käufen (Aktien/ETF/Fonds), Anzahl oder Kaufwert, historischem und aktuellem Wert
- **Kalender**: abonnierbare ICS-URLs (z. B. mailbox.org), heutige Termine als Agenda
- Widgets können im Interface ein-/ausgeblendet werden

## Schnellstart mit Portainer

1. Dieses Repository auf GitHub hochladen.
2. In Portainer: **Stacks -> Add stack -> Repository**.
3. Repository-URL eingeben, Compose-Datei `docker-compose.yml` wählen.
4. Vor dem Deploy unter *Environment variables* mindestens setzen:
   - `ORS_API_KEY` = OpenRouteService-API-Key (kostenlos: https://openrouteservice.org/)
   - Optional: `SECRET_KEY` für Sessions.
5. Deploy. Die Website ist anschließend auf Port `8080` erreichbar.

## Lokal testen

```bash
cp .env.example .env
# .env ausfüllen
docker compose up -d --build
```

Danach: http://localhost:8080

## Wichtige Hinweise

- **Staumeldungen:** OpenRouteService liefert Routen und Fahrzeiten; verlässliche Echtzeit-Stauinformationen benötigen meist einen kommerziellen Anbieter (z. B. TomTom, Google, HERE). Das Widget zeigt die Routenzeit und kann bei Konfiguration eines TomTom-Keys Verkehrsdaten nutzen.
- **Börsenkurse:** Yahoo Finance ist für private/dashboard-Nutzung praktisch, aber nicht als offizielle, garantierte Börsenschnittstelle gedacht. Für verbindliche Depotwerte bitte Kursdaten eines Brokers/Marktdatenanbieters prüfen.
- Die Einstellungen werden in einer SQLite-Datenbank im Docker-Volume gespeichert.
