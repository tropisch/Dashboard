# Personal Dashboard (Docker / Portainer)

Widgets: Wetter mit Tagesvorhersage und DWD-Warnungen, Fahrt mit Stau (TomTom), mehrere Aktien-Widgets mit 7-Tage-Trend, Depot mit Gewinn pro Position und 7-Tage-Verlauf, Kalender (ICS).

## Portainer
1. Repo auf GitHub pushen (Dockerfile + docker-compose.yml im Hauptverzeichnis).
2. Portainer -> Stacks -> Add stack -> Repository -> `docker-compose.yml`.
3. Environment variables: `TOMTOM_API_KEY`, optional `SECRET_KEY`.
4. Deploy -> http://SERVER:8080
5. Updates: "Pull and redeploy" mit "Re-build image".
