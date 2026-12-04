import argparse
import json
import logging
import os
import signal
import sys
from pathlib import Path
from uuid import UUID, uuid4

import pika

from shopeasy.messaging import Messaging, QUEUE
from shopeasy.storage import Store, now


def consume(options):
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s: %(message)s")
    logging.getLogger("shopeasy.messaging").setLevel(logging.INFO)
    store = Store(Path(options.data_dir) / "returns.sqlite3")
    messaging = Messaging(store, options.port, options.host, options.username,
                          options.password, options.vhost,
                          ack_delay_seconds=options.ack_delay_seconds)
    previous_handlers = {}
    try:
        for number in (signal.SIGINT, signal.SIGTERM):
            previous_handlers[number] = signal.signal(number, lambda received, frame: messaging.stopping.set())
        print(f"Consumer gestartet: Queue {QUEUE}. Beenden mit Strg+C.", flush=True)
        messaging.consume_loop()
    finally:
        messaging.stop()
        for number, handler in previous_handlers.items():
            signal.signal(number, handler)


def main(argv=None):
    parser = argparse.ArgumentParser(description="RabbitMQ-Client fuer ShopEasy-Statusnachrichten")
    parser.add_argument("--host", default=os.environ.get("SHOPEASY_BROKER_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=5672)
    parser.add_argument("--username", default=os.environ.get("SHOPEASY_BROKER_USER", "osman"))
    parser.add_argument("--password", default=os.environ.get("SHOPEASY_BROKER_PASSWORD", "passwort"))
    parser.add_argument("--vhost", default=os.environ.get("SHOPEASY_BROKER_VHOST", "/"))
    commands = parser.add_subparsers(dest="command", required=True)
    publish = commands.add_parser("publish", help="Statusnachricht mit Zustellbestaetigung senden")
    publish.add_argument("return_id", type=UUID)
    publish.add_argument("marketplace", choices=["AMAZON", "ZALANDO", "WEBSHOP"])
    publish.add_argument("status", choices=["REGISTERED", "RECEIVED", "INSPECTED"])
    commands.add_parser("get", help="Eine wartende Nachricht anzeigen und wieder einreihen")
    consumer = commands.add_parser("consume", help="Statusnachrichten fortlaufend verarbeiten und bestaetigen")
    consumer.add_argument("--data-dir", default=os.environ.get("SHOPEASY_DATA_DIR", "data"),
                          help="Datenverzeichnis des REST-Dienstes")
    consumer.add_argument("--ack-delay-seconds", type=float,
                          default=os.environ.get("SHOPEASY_ACK_DELAY_SECONDS", "0"))
    options = parser.parse_args(argv)
    messaging = Messaging(None, options.port, options.host, options.username, options.password, options.vhost)
    try:
        if options.command == "consume":
            consume(options)
            return 0
        with messaging.connection() as connection:
            channel = connection.channel()
            channel.queue_declare(queue=QUEUE, durable=True)
            if options.command == "publish":
                return_id = str(options.return_id)
                event = {
                    "schema_version": 1, "event_id": str(uuid4()),
                    "event_type": "return.status_updated", "occurred_at": now(),
                    "return_id": return_id, "correlation_id": return_id,
                    "marketplace": options.marketplace, "status": options.status,
                }
                channel.confirm_delivery()
                messaging.publish(channel, json.dumps(event, ensure_ascii=False))
                print(json.dumps(event, ensure_ascii=False, indent=2))
            else:
                method, properties, body = channel.basic_get(queue=QUEUE, auto_ack=False)
                if method is None:
                    print("Keine wartende Nachricht vorhanden.")
                else:
                    try:
                        print(body.decode("utf-8"))
                    finally:
                        channel.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
    except (pika.exceptions.AMQPError, OSError, ValueError) as error:
        print(f"RabbitMQ: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
