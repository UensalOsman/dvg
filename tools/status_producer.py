"""Interactive AMQP client for producing return status updates."""

import sys
from uuid import UUID

from tools import rabbitmq_client


def main():
    print("ShopEasy Status-Producer. Leere Retouren-ID beendet den Client.", flush=True)
    print("Eine vorhandene Retoure und den passenden Marktplatz verwenden.", flush=True)
    try:
        while True:
            return_id = input("Retouren-ID: ").strip()
            if not return_id:
                return 0
            marketplace = input("Marktplatz (AMAZON/ZALANDO/WEBSHOP): ").strip().upper()
            status = input("Status (REGISTERED/RECEIVED/INSPECTED): ").strip().upper()
            try:
                UUID(return_id)
                if marketplace not in ("AMAZON", "ZALANDO", "WEBSHOP"):
                    raise ValueError("Marktplatz muss AMAZON, ZALANDO oder WEBSHOP sein.")
                if status not in ("REGISTERED", "RECEIVED", "INSPECTED"):
                    raise ValueError("Unbekannter Status.")
            except ValueError as error:
                print(f"Ungueltige Eingabe: {error}", flush=True)
                continue
            result = rabbitmq_client.main([
                *sys.argv[1:], "publish", return_id, marketplace, status,
            ])
            if result == 0:
                print("Statusnachricht vom Broker bestaetigt. Verarbeitung erfolgt beim Consumer.", flush=True)
            else:
                print("Senden fehlgeschlagen. Keine Broker-Bestaetigung erhalten.", flush=True)
    except (EOFError, KeyboardInterrupt):
        print("\nProducer beendet.", flush=True)
        return 0


if __name__ == "__main__":
    sys.exit(main())
