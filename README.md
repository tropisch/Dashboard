# Personal Dashboard (Docker / Portainer)

Widgets: Wetter (DWD), Fahrt mit Stau (TomTom), Aktien-Widgets, Depot, Kalender, Müllabfuhr Dechsendorf.

## Portainer
1. Repo auf GitHub pushen (Dockerfile + docker-compose.yml im Hauptverzeichnis).
2. Portainer -> Stacks -> Add stack -> Repository -> `docker-compose.yml`.
3. Environment variables: `TOMTOM_API_KEY`, optional `SECRET_KEY`.
4. Deploy -> http://SERVER:8080
5. Updates: "Pull and redeploy" mit "Re-build image".

## Müllabfuhr
Der Erlanger Abfallkalender ist bereits als Standard-ICS hinterlegt. Das Widget zeigt alle Termine der nächsten 3 Tage und bietet eine Diagnose bei Problemen.

## Widgets
Widgets werden per Maus am ⠿-Griff gezogen und beim Loslassen am nächstgelegenen Rasterplatz abgelegt. Die Reihenfolge wird gespeichert.
