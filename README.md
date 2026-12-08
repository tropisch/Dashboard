# Personal Dashboard (Docker / Portainer)

Widgets: Wetter (DWD via Bright Sky), Fahrt mit Stau (TomTom), mehrere Aktien-Widgets, Depot, Kalender (ICS).

## Portainer
1. Repo auf GitHub pushen (Dockerfile + docker-compose.yml im Hauptverzeichnis).
2. Portainer -> Stacks -> Add stack -> Repository -> `docker-compose.yml`.
3. Environment variables: `TOMTOM_API_KEY`, optional `SECRET_KEY`.
4. Deploy -> http://SERVER:8080
5. Updates: "Pull and redeploy" mit "Re-build image".

## Wichtig
- Jede Änderung an Aktien-Widgets, Depotpositionen und Kalendern wird sofort gespeichert.
- Funktioniert auch beim Zugriff über http://IP:8080 (kein HTTPS erforderlich).
- ISIN-Suche: z. B. IE00B4L5Y983 -> iShares Core MSCI World UCITS ETF (IWDA.AS / IWDA.L).
