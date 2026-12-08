# Personal Dashboard (Docker / Portainer)

Widgets (einzeln ein-/ausblendbar): Wetter (DWD-Daten via Bright Sky), Fahrdauer (OpenRouteService, optional TomTom-Stau), Aktienkurs, Depot, Kalender (ICS-Abos, z. B. mailbox.org).

## Portainer
1. Repo auf GitHub pushen.
2. Portainer -> Stacks -> Add stack -> Repository -> URL, Compose path `docker-compose.yml`.
3. Environment variables: `ORS_API_KEY` (openrouteservice.org, kostenlos), optional `TOMTOM_API_KEY`, `SECRET_KEY`.
4. Deploy -> http://SERVER:8080

Bei Updates: "Pull and redeploy" mit aktivierter Option "Re-build image".

## Hinweise
- Yahoo Finance kennt Tradegate nicht direkt; "Tradegate" nutzt deutsche Ticker (.DE) als Näherung. Kurse nicht für verbindliche Bewertung nutzen.
- Echte Staudaten: TomTom-Key setzen; dann wird die Verzögerung durch Verkehr angezeigt.
