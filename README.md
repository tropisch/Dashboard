# Personal Dashboard (Docker / Portainer)

Widgets: Wetter (DWD, Vorhersage + Warnungen), Fahrt mit Stau (TomTom), Aktien-Widgets mit beschrifteten Charts, Depot mit Gesamtgewinnverlauf, Kalender, Müllabfuhr Dechsendorf.

## Portainer
1. Repo auf GitHub pushen (Dockerfile + docker-compose.yml im Hauptverzeichnis).
2. Portainer -> Stacks -> Add stack -> Repository -> `docker-compose.yml`.
3. Environment variables: `TOMTOM_API_KEY`, optional `SECRET_KEY`.
4. Deploy -> http://SERVER:8080
5. Updates: "Pull and redeploy" mit "Re-build image".

## Widgets
- Widgets sind per Drag & Drop im Raster verschiebbar; die Reihenfolge wird gespeichert.
- Charts sind mit Titel, Wertebereich und Zeitraum beschriftet.
- Müllabfuhr: persönliche ICS-URL aus dem Erlanger Abfallkalender in den Einstellungen hinterlegen. Das Widget zeigt Abholungen der nächsten 3 Tage.
