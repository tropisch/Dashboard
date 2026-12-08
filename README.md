# Personal Dashboard (Docker / Portainer)

Widgets (einzeln ein-/ausblendbar): Wetter (DWD-Daten via Bright Sky), Fahrdauer mit Stau (TomTom), Aktienkurs, Depot, Kalender (ICS-Abos, z. B. mailbox.org).

## Portainer
1. Repo auf GitHub pushen (Dockerfile und docker-compose.yml im Hauptverzeichnis).
2. Portainer -> Stacks -> Add stack -> Repository -> URL, Compose path `docker-compose.yml`.
3. Environment variables: `TOMTOM_API_KEY` (developer.tomtom.com), optional `SECRET_KEY`.
4. Deploy -> http://SERVER:8080

Bei Updates: "Pull and redeploy" mit aktivierter Option "Re-build image".

## Hinweise
- Yahoo Finance kennt Tradegate nicht direkt; "Tradegate" nutzt deutsche Ticker (.DE) als Näherung.
- Der TomTom-Key braucht Zugriff auf Search/Geocoding und Routing.
