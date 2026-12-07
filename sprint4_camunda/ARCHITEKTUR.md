# ShopEasy – Systemarchitektur für Sprint 4

Gruppe WS26-G2 · DvG · Wintersemester 2026/27

Camunda Cloud führt den Soll-Retourenprozess aus. Der Sprint-4-Worker verbindet die Workflow-Engine mit den ShopEasy-Diensten aus Sprint 2. Die manuelle Erfassung einer Retourenmail und die Bestandsbuchung im ERP sind eigene Aufgaben in Tasklist.

## Komponenten und Verbindungen

```mermaid
flowchart LR
    Postman["Postman / REST-Client"]
    Staff["Sachbearbeitung und Lager"]
    ERP["ERP-Simulator im Browser"]

    subgraph ShopEasy["ShopEasy · Docker auf dem Demo-Rechner"]
        REST["REST-API · FastAPI"]
        Worker["Sprint-4-Worker · soll-worker"]
        Grpc["gRPC-Dienst · Artikelbewertung"]
        Broker["RabbitMQ · Statusmeldungen"]
        Consumer["AMQP-Consumer"]
        DB[("SQLite · gemeinsames app-data-Volume")]
    end

    subgraph Cloud["HKA · Camunda Cloud · AvG-Cluster"]
        Engine["Zeebe · Workflow-Engine"]
        Tasklist["Tasklist · Formulare und Aufgaben"]
        Operate["Operate · Instanzen und Incidents"]
    end

    Postman -->|"HTTP · localhost:8001"| REST
    REST -->|"Retouren, ausstehende Starts, Status-Outbox"| DB
    Worker -->|"Startaufträge lesen, Instanz-ID speichern"| DB
    Worker -->|"HTTPS REST · OAuth 2.0"| Engine
    Worker -->|"HTTP · rest:8000"| REST
    Worker -->|"gRPC · grpc:50051"| Grpc
    Grpc -->|"Prüfergebnisse speichern"| DB
    REST -->|"AMQP · return.status_updated"| Broker
    Broker -->|"Queue shopeasy.return.status.v1"| Consumer
    Consumer -->|"Ereignisse und Status speichern"| DB

    Staff -->|"Mail erfassen, Aufgaben bearbeiten"| Tasklist
    Staff -->|"Bestand buchen"| ERP
    Staff -->|"Belegnummer nach der Buchung eintragen"| Tasklist
    Tasklist -->|"Prozess starten, Aufgaben abschließen"| Engine
    Engine -->|"Prozesszustand und Incidents"| Operate
```

| Komponente | Verantwortung |
| --- | --- |
| Camunda Cloud | Zeebe führt das BPMN-Modell aus, verwaltet Prozesszustände und wählt die modellierten Pfade. Tasklist zeigt menschliche Aufgaben, Operate zeigt Abläufe und technische Fehler. |
| Sprint-4-Worker | Korrelierte REST-Starts an Camunda melden, Camunda-Jobs abholen und die ShopEasy-Dienste aufrufen. Der Worker meldet Job-Ergebnisse und Fehler an die Engine zurück. |
| REST-API | Retouren anlegen, Meldedaten bereitstellen und Status speichern. Der REST-Producer veröffentlicht gespeicherte Statusereignisse über RabbitMQ. |
| gRPC-Dienst | Zustand und Prüfmerkmale bewerten. Der Dienst liefert `ACCEPT`, `REJECT` oder `MANUAL_REVIEW` samt Begründung und speichert das Ergebnis. |
| RabbitMQ und Consumer | Statusereignisse asynchron bereitstellen, prüfen und anhand ihrer Ereignis-ID deduplizieren. Der Consumer bestätigt gültige Nachrichten nach der Speicherung. |
| SQLite | Retouren, Prüfergebnisse, Statusereignisse und ausstehende Camunda-Starts speichern. Die Prozessinstanz selbst liegt in Camunda. |
| ERP-Simulator | Eine Person bucht Bestand über das [ERP-Webformular](https://anhe0003.github.io/this-and-that/ERP_Bestandsbuchung.html) und dokumentiert den Beleg in Tasklist. |

## Ablauf eines Retourenfalls

1. **Start über REST.** Postman meldet die Retoure über `POST /api/v1/returns` an. Die API speichert die Retoure und den Startauftrag gemeinsam in SQLite. Der Worker liest den Auftrag und startet Camunda mit der internen `return_id` als Korrelationsschlüssel. Er speichert die zurückgegebene Camunda-Instanz-ID zur Zuordnung.
2. **Start über Mail.** Eine Person öffnet in Tasklist das Startformular für eine eingegangene Retourenmail. Sie erfasst die Angaben manuell. Der Worker legt die Retoure per REST für die bereits laufende Instanz an. Die Mailerfassung wird laut Aufgabenstellung in Sprint 5 weiter automatisiert.
3. **Wareneingang und Prüfung.** Nach Label und Transportmeldung bestätigt das Lager den Wareneingang und erfasst die Prüfmerkmale in Tasklist. Der Worker meldet `RECEIVED` an die REST-API, ruft den gRPC-Prüfdienst auf und meldet anschließend `INSPECTED`. Statusänderungen erzeugen RabbitMQ-Ereignisse.
4. **Entscheidung und Abschluss.** Die Sachbearbeitung bewertet mögliche Missbrauchshinweise. Bei `MANUAL_REVIEW` oder einem entsprechenden Hinweis wartet Camunda auf eine menschliche Entscheidung. Eine Annahme führt zur ERP-Buchung. Eine Ablehnung führt zur alternativen Warenbehandlung. Danach dokumentiert die Sachbearbeitung den Erstattungsweg und die Kundeninformation.

Die interne `return_id` ist eine UUID für REST und Camunda. Für die ERP-Buchung verwendet die Sachbearbeitung die externe Retourennummer `RET-JJJJ-NNNNN`, die Bestellnummer `ORD-JJJJ-NNNNNN` und die SKU. Die ERP-Belegnummer wird als `erpReference` in der Prozessinstanz dokumentiert.

## Fehlerbehandlung und Wiederanlauf

| Situation | Verhalten und sichtbarer Nachweis |
| --- | --- |
| gRPC-Prüfdienst ausgefallen | Der Worker meldet den fehlgeschlagenen Job an Camunda. Sind die drei hinterlegten Versuche verbraucht, zeigt Operate am Prüfschritt einen Incident. Nach Wiederanlauf des Dienstes setzt **Retry** dieselbe Instanz am fehlgeschlagenen Prüfschritt fort. |
| Camunda beim REST-Start nicht erreichbar | Der Startauftrag bleibt in SQLite ausstehend und der Worker versucht die Übermittlung später erneut. `200 OK` bestätigt die ShopEasy-Anmeldung. Die gespeicherte Camunda-Instanz-ID bestätigt den Prozessstart. |
| RabbitMQ vorübergehend nicht erreichbar | Die Statusänderung und das Ereignis sind gemeinsam in SQLite gespeichert. Der REST-Producer versucht die Veröffentlichung erneut. Der Consumer behandelt wiederholte Ereignis-IDs als Duplikate. |
| Dieselbe Retourenmeldung erneut gesendet | Bei identischen Daten liefert REST den vorhandenen Datensatz zurück. Geänderte Daten zur gleichen externen Nummer im gleichen Verkaufskanal führen zu HTTP `409`. |

## Betrieb der Demo

ShopEasy und der Worker laufen lokal in Docker. Die Postman-Demo erreicht ShopEasy über `http://localhost:8001`. REST, gRPC, RabbitMQ und SQLite sind innerhalb des Stacks verbunden. Der Worker baut die Verbindung zum AvG-Cluster ausgehend per HTTPS auf. Zugangsdaten kommen über Umgebungsvariablen. Das BPMN-Modell und seine gebundenen Formulare werden gemeinsam in Camunda bereitgestellt.

Die Demo verbindet Postman, Tasklist und Operate. Die Testfälle in der [Postman-Collection](../ShopEasy.postman_collection.json) enthalten die Eingaben für Annahme, Ablehnung, manuelle Prüfung und Serviceausfall. Bei der Vorführung lässt sich die REST-Meldung über dieselbe `return_id` in Camunda wiederfinden.

## Implementierungsreferenzen

- [Ausführbares BPMN-Modell](cloud/WS26-G2/Soll%20Prozess%20-%20Sprint%204.bpmn) und [zugehörige Formulare](cloud/WS26-G2)
- [Docker-Compose-Grundkonfiguration](../compose.yaml) und [Sprint-4-Erweiterung](cloud/compose.yaml)
- [Camunda-Verbindung und Prozessstart](soll_worker.py) sowie [Verarbeitung der Serviceaufgaben](worker.py)
- [Persistenz und ausstehende Ereignisse](../shopeasy/storage.py) sowie [RabbitMQ-Verarbeitung](../shopeasy/messaging.py)
