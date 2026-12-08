# Personal Dashboard (Docker / Portainer)

Widgets: Wetter (DWD, Vorhersage + Warnungen), Fahrt mit Stau (TomTom), mehrere Aktien-Widgets mit 7-Tage-Chart, Depot mit Gewinn seit Kauf und Gesamtverlauf, Kalender (ICS).

## Portainer
1. Repo auf GitHub pushen (Dockerfile + docker-compose.yml im Hauptverzeichnis).
2. Portainer -> Stacks -> Add stack -> Repository -> `docker-compose.yml`.
3. Environment variables: `TOMTOM_API_KEY`, optional `SECRET_KEY`.
4. Deploy -> http://SERVER:8080
5. Updates: "Pull and redeploy" mit "Re-build image".

## Bedienung
- Widgets auf dem Hauptbildschirm sind mit der Maus an der unteren rechten Ecke in Breite und Höhe skalierbar.
- Alle Beträge werden in Euro angezeigt.
- Depot zeigt 7-Tage-Verlauf und Gesamtgewinn seit dem ersten Kauf als Linienchart.
