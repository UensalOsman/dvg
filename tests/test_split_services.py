"""Run via stdin inside each image; uses temporary storage and a private queue."""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from shopeasy.runtime import Application, port_open, wait_until


def client(module, *arguments, success=True):
    result = subprocess.run(
        [sys.executable, "-m", module, *arguments],
        capture_output=True, text=True, timeout=15,
    )
    if success and result.returncode != 0:
        raise AssertionError(result.stderr)
    if not success:
        assert result.returncode != 0, result.stdout
        return result.stderr
    return json.loads(result.stdout)


class SplitServicesTest(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("shopeasy.rest_api"), "REST image only")
    def test_rest_and_rabbitmq_clients(self):
        from shopeasy import messaging
        from tools import rabbitmq_client
        from tools import status_producer

        self.assertIsNone(importlib.util.find_spec("shopeasy.grpc_service"))
        queue = "shopeasy.test." + uuid4().hex
        with tempfile.TemporaryDirectory() as directory, patch.object(messaging, "QUEUE", queue), patch.object(rabbitmq_client, "QUEUE", queue):
            app = Application(
                directory, service="rest", rest_port=18000, grpc_port=15051,
                broker_host="broker", broker_username=os.environ["SHOPEASY_BROKER_USER"],
                broker_password=os.environ["SHOPEASY_BROKER_PASSWORD"],
            )
            record = app.store.list_returns()[0]
            connection = app.messaging.connection()
            channel = connection.channel()
            consumer = None

            def rabbit(*arguments):
                output = io.StringIO()
                with patch.object(sys, "argv", ["rabbitmq_client", *arguments]), contextlib.redirect_stdout(output):
                    self.assertEqual(rabbitmq_client.main(), 0)
                return output.getvalue()

            try:
                output = io.StringIO()
                with patch.object(sys, "argv", ["status_producer"]), patch("builtins.input", side_effect=[
                    "ungueltig", "AMAZON", "RECEIVED",
                    record["return_id"], record["marketplace"], "RECEIVED", "",
                ]), contextlib.redirect_stdout(output):
                    self.assertEqual(status_producer.main(), 0)
                event = json.loads(rabbit("get"))
                self.assertIn("Ungueltige Eingabe:", output.getvalue())
                self.assertIn("Statusnachricht vom Broker bestaetigt", output.getvalue())
                self.assertIn(event["event_id"], output.getvalue())
                self.assertEqual(channel.queue_declare(queue=queue, passive=True).method.message_count, 1)
                app.start()
                self.assertFalse(app.messaging.consumer_connected)
                consumer = subprocess.Popen([
                    sys.executable, "-c",
                    "import sys; from shopeasy import messaging; from tools import rabbitmq_client; "
                    f"messaging.QUEUE = rabbitmq_client.QUEUE = {queue!r}; "
                    "sys.exit(rabbitmq_client.main())",
                    "consume", "--data-dir", directory,
                ], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                self.assertIsNone(app.grpc_server)
                self.assertFalse(port_open(15051))
                wait_until(lambda: app.store.get(record["return_id"])["status"] == "RECEIVED")
                url = "http://127.0.0.1:18000"
                listing = client("tools.rest_client", "--url", url, "list")
                self.assertEqual(len(listing["data"]), 2)
                result = client("tools.rest_client", "--url", url, "get", record["return_id"])
                self.assertEqual(result["status"], "RECEIVED")
                result = client("tools.rest_client", "--url", url, "status", record["return_id"], "INSPECTED")
                self.assertEqual(result["status"], "INSPECTED")
                wait_until(lambda: len(app.store.events(record["return_id"])) == 2)
                error = client("tools.rest_client", "--url", url, "status", record["return_id"], "REGISTERED", success=False)
                self.assertIn("409", error)
            finally:
                if consumer is not None:
                    consumer.terminate()
                    consumer_output, _ = consumer.communicate(timeout=10)
                app.stop()
                channel.queue_delete(queue=queue)
                connection.close()
            self.assertIn("Nachricht empfangen:", consumer_output)
            self.assertIn(event["event_id"], consumer_output)
            self.assertIn('"status": "RECEIVED"', consumer_output)
            self.assertIn('"status": "INSPECTED"', consumer_output)
            self.assertIn("Nachricht bestaetigt (ACK):", consumer_output)

    @unittest.skipUnless(importlib.util.find_spec("shopeasy.grpc_service"), "gRPC image only")
    def test_grpc_client_and_persistence(self):
        self.assertIsNone(importlib.util.find_spec("shopeasy.rest_api"))
        self.assertIsNone(importlib.util.find_spec("shopeasy.messaging"))
        with tempfile.TemporaryDirectory() as directory:
            app = Application(directory, service="grpc", rest_port=18000, grpc_port=15051)
            try:
                app.start()
                self.assertIsNone(app.messaging)
                self.assertFalse(port_open(18000))
                target = "127.0.0.1:15051"
                result = client("tools.warehouse_client", "--target", target, "check", "RET-TEST", "SKU-1", "AS_NEW", "--tags-present", "--original-packaging")
                self.assertEqual(result["decision"], "ACCEPT")
                batch = Path(directory) / "batch.json"
                batch.write_text(json.dumps({"items": [{"return_id": "RET-BATCH", "sku": "SKU-2", "observed_condition": "DAMAGED"}]}))
                result = client("tools.warehouse_client", "--target", target, "batch", str(batch))
                self.assertEqual(result["results"][0]["decision"], "REJECT")
                error = client("tools.warehouse_client", "--target", target, "result", "MISSING", "SKU-1", success=False)
                self.assertIn("NOT_FOUND", error)
                app.stop()
                app = Application(directory, service="grpc", rest_port=18000, grpc_port=15051)
                app.start()
                result = client("tools.warehouse_client", "--target", target, "result", "RET-TEST", "SKU-1")
                self.assertEqual(result["decision"], "ACCEPT")
            finally:
                app.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
