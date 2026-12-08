# Personal Dashboard (Docker / Portainer)

Widgets: Wetter (DWD), Fahrt mit Stau (TomTom), Aktien-Widgets mit Zeitraum-Auswahl, Depot, Kalender, Müllabfuhr Dechsendorf.

## Portainer
1. Repo auf GitHub pushen (Dockerfile + docker-compose.yml im Hauptverzeichnis).
2. Portainer -> Stacks -> Add stack -> Repository -> `docker-compose.yml`.
3. Environment variables: `TOMTOM_API_KEY`, optional `SECRET_KEY`.
4. Deploy -> http://SERVER:8080
5. Updates: "Pull and redeploy" mit "Re-build image".

## Bedienung
- Aktien-Widgets: Zeitraum 7 Tage, 1 Monat, 3 Monate, 6 Monate oder 1 Jahr wählbar.
- Depot: Zeitraum für den Wertverlauf wählbar; Gesamtgewinn seit erstem Kauf bleibt separat.
- Widgets: Am ⠿-Griff mit der Maus ziehen und loslassen; Reihenfolge wird gespeichert.
