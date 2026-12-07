# ShopEasy – Sprint 2

In Sprint 2 habe ich mit KI-Unterstützung die Bausteine für die Integration eines
simulierten Retourenprozesses umgesetzt: eine Mock-REST-API, einen gRPC-Service
zur Artikelbewertung und Statusnachrichten über RabbitMQ.

## Sprint 4 – Systemarchitektur

[ARCHITEKTUR.md](sprint4_camunda/ARCHITEKTUR.md) zeigt den Aufbau des
Retourenworkflows mit Camunda, den Sprint-2-Diensten und dem ERP-Simulator.

## Sprint 4 – Retourenmeldung per Mail

In Tasklist unter **Prozesse** den **ShopEasy · Soll-Prozess Sprint 4** starten.
Den folgenden Text in **„Eingegangene Retourenmail (Übungsdaten)“** einfügen.

```text
Betreff: Retoure zu meiner Bestellung ORD-2026-510502

Guten Tag,

ich möchte ein T-Shirt aus dem ShopEasy-Webshop zurückgeben, weil es mir zu groß ist.
Bestellnummer: ORD-2026-510502
Retourennummer: RET-2026-51502
Artikelnummer (SKU): SH-TSH-010-L
Menge: 1

Viele Grüße
```

In **„Retourenmail manuell erfassen“** den Verkaufskanal **ShopEasy-Webshop** wählen.
Die Retourennummer als **Externe Meldenummer** eintragen, die übrigen Angaben übernehmen
und die Aufgabe abschließen. Danach folgt **„Retourenlabel bereitstellen“**.

## Sprint 4 – gRPC-Client und Consumer

Diese Befehle gehören jeweils zu **Request 2** der Demo-Ordner mit `sprint4DemoRun=51`.

### Annahme – Neuwertige Winterjacke

```powershell
$retoureId = '12cce349-5b65-5d64-82fd-890393da4d74'
docker exec ws26-g2-shopeasy-grpc-1 python -m tools.warehouse_client result $retoureId SH-JKT-150-L
docker logs ws26-g2-shopeasy-consumer-1 2>&1 | Select-String -SimpleMatch $retoureId -Context 6,8
```

### Ablehnung – Deutlich getragene Jeans

```powershell
$retoureId = '1355bd23-2862-59b8-8aad-cab6814f7861'
docker exec ws26-g2-shopeasy-grpc-1 python -m tools.warehouse_client result $retoureId SH-JNS-201-32
docker logs ws26-g2-shopeasy-consumer-1 2>&1 | Select-String -SimpleMatch $retoureId -Context 6,8
```

### Manuelle Überprüfung – Sommerkleid ohne Etikett

```powershell
$retoureId = '44590fd3-2d16-5b31-be4e-0068415dfb7d'
docker exec ws26-g2-shopeasy-grpc-1 python -m tools.warehouse_client result $retoureId SH-DRS-077-S
docker logs ws26-g2-shopeasy-consumer-1 2>&1 | Select-String -SimpleMatch $retoureId -Context 6,8
```

### Service nicht erreichbar – Badeanzug nach Wiederanlauf

```powershell
$retoureId = 'a0c60530-239f-5edc-9c0b-eb3667ecbdc9'
docker exec ws26-g2-shopeasy-grpc-1 python -m tools.warehouse_client result $retoureId SH-SWM-033-M
docker logs ws26-g2-shopeasy-consumer-1 2>&1 | Select-String -SimpleMatch $retoureId -Context 6,8
```

## Umsetzung und KI-Unterstützung

### 1. Mock-REST-API

Ich habe mit KI-Unterstützung eine Mock-REST-API für Retouren von Amazon und Zalando
umgesetzt. Die KI hat bei offenen Fragen zu FastAPI, bei der Erstellung und
Überarbeitung des Codes sowie bei der Eingabevalidierung unterstützt.

Die API bietet:

- eine Liste aller Retouren mit Filtern nach Marktplatz und Status,
- die Abfrage einer einzelnen Retoure über ihre `return_id`,
- die Abfrage der zu einer `order_id` gehörenden simulierten Retourendaten,
- die Aktualisierung des Retourenstatus.

Die Beispieldaten liegen in `examples/` und werden beim Start bereitgestellt.
Das Datenmodell ist gegenüber dem JSON-Beispiel der Aufgabenstellung vereinfacht.
Die Bestellabfrage liefert die zugehörigen Retouren mit Artikelkennung und Menge.

### 2. REST-Client

Ich habe mit KI-Unterstützung einen Kommandozeilenclient umgesetzt, mit dem ich
Listen, Filter, Einzel- und Bestellabfragen sowie Statusänderungen aufrufen kann.
Die KI hat bei der Codeerstellung, den HTTP-Aufrufen und der Behandlung von
Verbindungs- und HTTP-Fehlern unterstützt.

Datei: `tools/rest_client.py`.

### 3. gRPC-Service zur Artikelbewertung

Ich habe mit KI-Unterstützung den Artikelbewertungsservice auf Basis des vorhandenen
vorgegebenen Vertrags `proto/article_condition_service.proto` umgesetzt.
Die KI hat bei Fragen zu gRPC und Protobuf, der Erstellung und Überarbeitung der
Serviceimplementierung sowie der Einbindung der generierten Stubs unterstützt.
Der Vertrag wurde bei der Überarbeitung nicht verändert.

Der Service bietet:

- `CheckCondition`: einen Artikel bewerten,
- `CheckConditionBatch`: mehrere Artikel in einem Stapel bewerten,
- `GetCheckResult`: ein gespeichertes Ergebnis erneut abrufen.

Ich habe die simulierten Bewertungsregeln mit KI-Unterstützung umgesetzt:

| Befund | Empfehlung |
|---|---|
| Neuwertig, Etiketten und Originalverpackung vorhanden | `ACCEPT` |
| Beschädigt oder deutlich getragen | `REJECT` |
| Übrige Fälle | `MANUAL_REVIEW` |

Der `confidence_score` ist ein fester Simulationswert: 0.95 bei Annahme/Ablehnung
und 0.6 bei manueller Prüfung. Bild-URLs werden gespeichert, aber nicht automatisch
ausgewertet. Der Service führt noch keine Erstattung oder spätere Workflow-Schritte aus.

### 4. gRPC-Client und Fehlerbehandlung

Ich habe mit KI-Unterstützung einen Client für Einzelprüfungen, Stapelprüfungen und
Ergebnisabfragen umgesetzt. Die KI hat bei der Codeerstellung, der Umwandlung von
JSON in Protobuf-Nachrichten und der Behandlung von gRPC-Fehlern unterstützt.

Identische Prüfungen liefern das gespeicherte Ergebnis. Abweichende Befunde für
dieselbe Retouren-ID und SKU liefern `ALREADY_EXISTS`. Ungültige Eingaben liefern
`INVALID_ARGUMENT`, fehlende Ergebnisse `NOT_FOUND`. Ein Stapel enthält 1 bis 100
Artikel; bei ungültigen Eingaben oder Konflikten bleiben keine neuen Teilergebnisse
zurück. Die KI hat auch bei der Implementierung dieser Prüfungen unterstützt.

Datei: `tools/warehouse_client.py`.

### 5. Statusnachrichten mit RabbitMQ

Ich habe mit KI-Unterstützung einen Producer und einen Consumer für Statusupdates
umgesetzt. Die KI hat bei Fragen zu AMQP, der Erstellung und Überarbeitung der
RabbitMQ-Anbindung und der Definition des Nachrichtenformats unterstützt.

Die Statusfolge lautet:

```text
REGISTERED → RECEIVED → INSPECTED
```

Eine tatsächliche Statusänderung erzeugt ein Ereignis `return.status_updated`.
Der Producer sendet die Nachricht an die Queue `shopeasy.return.status.v1`.
Der Consumer speichert das Ereignis und kann den Retourenstatus vorwärts aktualisieren.
Ältere Ereignisse setzen einen fortgeschrittenen Status nicht zurück.
Auch beim Consumer sind nur aufeinanderfolgende Statusänderungen erlaubt:
`REGISTERED → RECEIVED → INSPECTED`. Ein Sprung von `REGISTERED` direkt auf
`INSPECTED` wird ohne Speicherung und ohne erneute Zustellung abgewiesen.
Doppelte und verspätete Ereignisse bleiben sicher verarbeitbar und setzen keinen
Status zurück. Die Broker-Bestätigung beim Producer bestätigt nur die Zustellung
an die Queue; eine fachliche Ablehnung erscheint im Consumer-Log.

Ich habe mit KI-Unterstützung die Fehlerbehandlung umgesetzt:

- Ausstehende Nachrichten bleiben bei Verbindungsproblemen in der SQLite-Outbox.
- Der Producer markiert eine Nachricht erst nach bestätigter Veröffentlichung als versendet.
- Der Consumer bestätigt Nachrichten erst nach erfolgreicher Speicherung.
- Doppelte Ereignisse werden über ihre `event_id` erkannt.
- Ungültige Nachrichten werden ohne erneute Zustellung abgewiesen.
- Vorübergehende Speicherfehler führen zur erneuten Zustellung.

### 6. Speicherung und Ausführungsumgebung

Ich habe mit KI-Unterstützung SQLite für Retouren, Bewertungsergebnisse, ausstehende
und empfangene Nachrichten eingebunden. Außerdem habe ich mit KI-Unterstützung die
Docker-Konfiguration umgesetzt. Die KI hat dabei Code und Konfiguration erstellt
und überarbeitet sowie offene Fragen zu Transaktionen, Volumes und Dienststart geklärt.

REST und gRPC laufen in getrennten Images und Containern (`rest` und `grpc`).
Jedes Image enthält nur den jeweiligen Servercode und Protokollclient. RabbitMQ
läuft im Container `broker`. Der Producer gehört zum REST-Dienst; der Consumer
läuft als eigenständiger AMQP-Client im Container `consumer`.
REST, gRPC und Consumer verwenden weiterhin das vorhandene SQLite-Volume `app-data`, damit
Retouren und bisherige Prüfergebnisse erhalten bleiben. SQLite koordiniert die
Zugriffe über Transaktionen und WAL. Python, SQLite und Docker sind technische Entscheidungen dieser Umsetzung.
RabbitMQ ist eine der in der Aufgabe erlaubten Broker-Optionen.

### 7. Funktionsprüfung und Dokumentation

Ich habe die Umsetzung mit KI-Unterstützung gegen die Aufgabenstellung abgleichen
und durch einmalige Funktionsprüfungen überprüfen lassen. Die KI hat die Prüfabläufe
erstellt und ausgeführt, Fehler untersucht und die README erstellt und überarbeitet.

Am 02.11.2026 waren 84 Funktionsprüfungen erfolgreich. Geprüft wurden REST und gRPC
mit ihren Clients, Bewertungs- und Fehlerfälle, Stapelverarbeitung, RabbitMQ-Zustellung,
Duplikate, ungültige Nachrichten, erneute Zustellung nach Speicherfehlern sowie
Verbindungsunterbrechung und Wiederverbindung. Auch der Datenerhalt nach Neustart
und der vollständige Docker-Build und Start wurden geprüft.
Die Prüfungen verwendeten temporäre Daten und eine eigene Queue. Ein separater
Testcontainer und pytest gehören nicht zum aktuellen Projekt.

Für die Trennung der Images gibt es zusätzlich `tests/test_split_services.py`.
Die Integrationstests prüfen REST- und gRPC-Clients, RabbitMQ-Publish/Get,
asynchrone Statusverarbeitung durch einen separaten Consumer-Prozess, Fehlerfälle und gespeicherte gRPC-Ergebnisse nach
einem Neustart. Jeder Test verwendet temporäre Daten; der RabbitMQ-Test legt eine
eigene Queue an und entfernt sie anschließend. Die Tests prüfen auch, dass das
jeweils andere Servermodul fehlt und dessen Port nicht geöffnet wird.

Bei laufendem Broker und gebauten Images aus PowerShell ausführen:

```powershell
Get-Content -Raw tests/test_split_services.py | docker compose run --rm -T --no-deps rest python -
Get-Content -Raw tests/test_split_services.py | docker compose run --rm -T --no-deps grpc python -
```

Pro Image läuft der passende Integrationstest; der Test für das andere Image wird
übersprungen. Beide Integrationstests waren am 03.11.2026 erfolgreich.

## Starten

Voraussetzungen: Docker Desktop mit Linux-Engine läuft; die Hostports 8000, 50051,
5672 und 15672 sind frei. Der erste Build benötigt Internet.

Im Projektordner:

```powershell
docker compose up --build -d --wait rest grpc producer consumer
docker compose ps
```

| Oberfläche / Verbindung | Adresse |
|---|---|
| REST-Dokumentation | http://localhost:8000/docs |
| REST-Bereitschaft | http://localhost:8000/health |
| gRPC | localhost:50051 |
| RabbitMQ-Verwaltung | http://localhost:15672 |
| AMQP | localhost:5672 |

Der REST-Healthcheck prüft den Producer. Der separate Consumer verbindet sich
unabhängig und versucht bei Verbindungsfehlern automatisch eine neue Verbindung.
`docker compose logs consumer` zeigt den Clientstart und Verarbeitungsfehler.

RabbitMQ-Anmeldung für die lokale Demo: `osman` / `passwort`.

Falls noch der frühere gemeinsame `app`-Container läuft, ersetzt dieser
Startbefehl ihn durch die beiden getrennten Dienste:

```powershell
docker compose up --build -d --wait --remove-orphans rest grpc producer consumer
```

## REST vorführen

```powershell
docker compose exec rest python -m tools.rest_client list
docker compose exec rest python -m tools.rest_client list --marketplace AMAZON --status REGISTERED
docker compose exec rest python -m tools.rest_client order BESTELLUNG-DEMO-001
```

Eine `return_id` aus der Liste übernehmen:

```powershell
$retoureId = "HIER_RETURN_ID_EINFUEGEN"
docker compose exec rest python -m tools.rest_client get $retoureId
docker compose exec rest python -m tools.rest_client status $retoureId RECEIVED
docker compose exec rest python -m tools.rest_client status $retoureId INSPECTED
```

Die Statusfolge muss eingehalten werden. Sprünge und Rückschritte liefern HTTP 409,
unbekannte Retouren HTTP 404. Bereits gespeicherte Statusänderungen bleiben nach
einem Neustart erhalten; für die Vorführung den aktuellen Status aus der Liste beachten.

## Messaging vorführen

Nach einer Statusänderung die vom Consumer empfangenen Ereignisse anzeigen:

```powershell
Invoke-RestMethod "http://localhost:8000/api/v1/status-updates?return_id=$retoureId" | ConvertTo-Json -Depth 10
```

Die Verarbeitung ist asynchron und kann kurz dauern. Eine leere RabbitMQ-Queue ist
normal, wenn der Consumer alle Nachrichten bereits verarbeitet hat.

Für die Vorführung verzögert Docker Compose die Consumer-Bestätigung standardmäßig
um 20 Sekunden. In der RabbitMQ-Verwaltung unter **Queues and Streams** die Queue
`shopeasy.return.status.v1` öffnen: Nach einer tatsächlichen REST-Statusänderung ist
die Nachricht vorübergehend als **Unacked** sichtbar. Anschließend bestätigt der
Consumer sie und RabbitMQ entfernt sie aus der Queue. Der Inhalt bereits zugestellter
Nachrichten ist dort nicht über **Get messages** abrufbar; die empfangenen Inhalte
zeigt weiterhin `/api/v1/status-updates`.

Die Verzögerung dient nur der Sichtbarkeit in der Demo und ist keine Sprint-Anforderung.
`SHOPEASY_ACK_DELAY_SECONDS` steuert die Wartezeit; mit `0` bestätigt der Consumer
wieder direkt nach erfolgreicher Speicherung. Während der Wartezeit werden AMQP-
Heartbeats weiter verarbeitet. Beim Beenden bleibt eine noch nicht bestätigte
Nachricht für die erneute Zustellung verfügbar; die Ereigniskennung verhindert eine
doppelte Speicherung. Da der Consumer nur eine unbestätigte Nachricht gleichzeitig
anfordert, bleiben weitere Nachrichten während der Wartezeit als **Ready** in der Queue.

### Status-Producer als eigener Client

`tools/status_producer.py` ist ein interaktiver AMQP-Client im eigenen Docker-Dienst
`producer`. Er benötigt keinen REST-Aufruf und keinen Zugriff auf die Datenbank.

Bei laufenden Diensten im Terminal verbinden:

```powershell
docker attach --sig-proxy=false shopeasy-sprint2-rabbitmq-producer-1
```

Retouren-ID, passenden Marktplatz und gewünschten Status eingeben. Beim Verbinden
kann der bereits ausgegebene erste Prompt fehlen; dann direkt die Retouren-ID
eingeben und mit Enter bestätigen.
Der Client zeigt die gesendete JSON-Nachricht und die Broker-Bestätigung an.
Eine leere Retouren-ID beendet den Client. Mit Strg+P, danach Strg+Q wird nur das
Terminal getrennt; der Client läuft weiter.

Alternativ direkt einen interaktiven Producer-Container starten:

```powershell
docker compose run --rm producer
```

In einem zweiten Terminal `docker compose logs -f consumer` öffnen. Eine vorhandene
Retouren-ID und den Marktplatz zuvor über Postman mit `GET /api/v1/returns` abfragen.
Nach dem Senden zeigt der Consumer die Nachricht und aktualisiert den Status; den
neuen Status anschließend wieder über Postman abrufen. Die Broker-Bestätigung
allein bestätigt noch keine erfolgreiche Verarbeitung durch den Consumer.

### RabbitMQ-Client

Empfangene Nachrichten direkt beim Consumer anzeigen:

```powershell
docker compose logs -f consumer
```

Alternativ in Docker Desktop den Container `consumer` öffnen und **Logs** wählen.
Der Client zeigt den vollständigen JSON-Inhalt, die Speicherung beziehungsweise
Duplikaterkennung und nach der Wartezeit die Bestätigung (`ACK`). Während diese
Ansicht geöffnet ist, in Postman den Retourenstatus ändern.

Docker Compose startet den Consumer automatisch als eigenen Dienst. Für einen
manuellen Start im Vordergrund zuerst den laufenden Consumer stoppen:

```powershell
docker compose stop consumer
docker compose run --rm --no-deps consumer
```

Mit Strg+C beenden. Anschließend `docker compose up -d consumer` ausführen.
Lokal: `python -m tools.rabbitmq_client consume --data-dir <Datenverzeichnis>`.
Das Verzeichnis muss die SQLite-Datei des lokal laufenden REST-Dienstes enthalten.


`tools/rabbitmq_client.py` verbindet sich direkt über AMQP mit RabbitMQ. Der Client
sendet persistente Statusereignisse mit Publisher-Bestätigung, liest eine
wartende Nachricht oder verarbeitet mit `consume` fortlaufend Statusereignisse.
Der Consumer speichert Ereignisse und bestätigt sie erst danach. Er verwendet
dasselbe Datenverzeichnis wie der REST-Dienst.

Eine vorhandene `return_id` und den zugehörigen Marktplatz aus der REST-Liste übernehmen:

```powershell
docker compose exec rest python -m tools.rabbitmq_client publish $retoureId AMAZON RECEIVED
docker compose exec rest python -m tools.rabbitmq_client get
```

`publish` sendet direkt an den Broker. Der separate Consumer-Client prüft die Nachricht und
aktualisiert den Status nur vorwärts. Eine Broker-Bestätigung bestätigt die
Zustellung an die Queue; die Verarbeitung zeigt `/api/v1/status-updates`.
`get` zeigt nur wartende Nachrichten; bereits vom Consumer abgeholte Nachrichten
sind damit nicht sichtbar. Der Aufruf entfernt keine Nachricht dauerhaft.

Bei lokalem Python-Aufruf lassen sich `--host`, `--port`, `--username`, `--password`
und `--vhost` vor dem Unterbefehl angeben. Im REST-Container übernimmt der Client
die vorhandenen `SHOPEASY_BROKER_*`-Umgebungsvariablen für Host und Anmeldung.

## gRPC vorführen

```powershell
docker compose exec grpc python -m tools.warehouse_client check RET-PROF-001 SKU-001 AS_NEW --tags-present --original-packaging
docker compose exec grpc python -m tools.warehouse_client check RET-PROF-002 SKU-001 DAMAGED
docker compose exec grpc python -m tools.warehouse_client check RET-PROF-003 SKU-001 MINOR_WEAR
docker compose exec grpc python -m tools.warehouse_client result RET-PROF-001 SKU-001
```

Die ersten drei Aufrufe liefern `ACCEPT`, `REJECT` und `MANUAL_REVIEW`.
Die Retouren-ID darf hier gemäß Vertrag eine freie Zeichenfolge sein und muss
nicht vorher in der Mock-REST-API angelegt worden sein.

Für eine Stapelprüfung eine JSON-Datei mit `items` gemäß `ConditionCheckBatchRequest`
verwenden. Die Datei muss im Container erreichbar sein:

```powershell
docker compose cp meine-pruefungen.json grpc:/tmp/pruefungen.json
docker compose exec grpc python -m tools.warehouse_client batch /tmp/pruefungen.json
```

## Beenden

```powershell
docker compose down
```

Die Datenvolumes bleiben erhalten.

## Quellcode

| Datei | Aufgabe |
|---|---|
| `shopeasy/rest_api.py` | Mock-REST-API |
| `shopeasy/article_condition_service.py` | Artikelbewertung |
| `shopeasy/grpc_service.py` | gRPC-Serverstart |
| `shopeasy/messaging.py` | RabbitMQ-Producer und Consumer |
| `shopeasy/storage.py` | Speicherung, Mock-Daten, Outbox und Deduplizierung |
| `shopeasy/runtime.py`, `shopeasy/__main__.py` | Getrennter Start mit `--service rest` oder `--service grpc` |
| `tools/rest_client.py` | REST-Client |
| `tools/warehouse_client.py` | gRPC-Client |
| `tools/status_producer.py` | Interaktiver Status-Producer im eigenen Container |
| `tools/rabbitmq_client.py` | RabbitMQ-Client mit `publish`, `get` und eigenständigem `consume` |
| `tools/generate_proto.py` | Generierung der gRPC-Stubs |
| `compose.yaml`, `Dockerfile`, `requirements*.txt` | Ausführungsumgebung |

## Verantwortung und Abgabe

Ich habe KI als Unterstützung bei der Projektbearbeitung und zur Klärung offener
Fragen genutzt. Die konkreten Bereiche einschließlich der Codeerstellung sind oben
aufgeführt. Die Verantwortung für die fachliche Prüfung, das Verständnis des Codes
und die Erklärung im Review liegt bei mir. Eine vollständige historische Liste
aller Prompts wurde nicht aufgezeichnet.

Die Funktionsprüfung bestätigt den getesteten Zustand. Vor der Abgabe müssen der
aktuelle Code auf GitHub und der zugehörige Link in ILIAS bereitgestellt werden.
