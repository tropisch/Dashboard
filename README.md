# Personal Dashboard (Docker / Portainer)

Widgets: Wetter (DWD via Bright Sky), Fahrt mit Stau (TomTom), mehrere Aktien-Widgets, Depot, Kalender (ICS).

## Portainer
1. Repo auf GitHub pushen (Dockerfile + docker-compose.yml im Hauptverzeichnis).
2. Portainer -> Stacks -> Add stack -> Repository -> `docker-compose.yml`.
3. Environment variables: `TOMTOM_API_KEY`, optional `SECRET_KEY`.
4. Deploy -> http://SERVER:8080
5. Updates: "Pull and redeploy" mit "Re-build image".

## Funktionen
- Depot und Kalender werden in den Einstellungen verwaltet.
- Aktien-Widgets: beliebig viele hinzufügen/entfernen, Symbol oder ISIN, Börse wählbar (Standard Tradegate).
- ISIN wird über die Yahoo-Suche in ein Tickersymbol aufgelöst.
