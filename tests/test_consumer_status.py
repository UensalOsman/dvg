"""Consumer transitions must preserve the documented return status sequence."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from uuid import uuid4

from shopeasy.messaging import Messaging
from shopeasy.storage import DomainError, Store, now


class ConsumerStatusTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = Store(Path(self.directory.name) / "returns.sqlite3")
        self.store.seed_examples(Path(__file__).resolve().parents[1] / "examples")
        self.record = self.store.list_returns()[0]

    def event(self, status):
        return {
            "schema_version": 1, "event_id": str(uuid4()),
            "event_type": "return.status_updated", "occurred_at": now(),
            "return_id": self.record["return_id"],
            "correlation_id": self.record["return_id"],
            "marketplace": self.record["marketplace"], "status": status,
        }

    def test_status_jump_is_rejected_without_saving_event(self):
        with self.assertRaises(DomainError) as caught:
            self.store.consume(self.event("INSPECTED"))
        self.assertEqual(caught.exception.kind, "CONFLICT")
        self.assertEqual(self.store.get(self.record["return_id"])["status"], "REGISTERED")
        self.assertEqual(self.store.events(), [])

    def test_valid_steps_are_accepted(self):
        for status in ("RECEIVED", "INSPECTED"):
            self.assertTrue(self.store.consume(self.event(status)))
            self.assertEqual(self.store.get(self.record["return_id"])["status"], status)

    def test_duplicate_does_not_reset_status(self):
        event = self.event("RECEIVED")
        self.store.consume(event)
        self.store.consume(self.event("INSPECTED"))
        self.assertFalse(self.store.consume(event))
        self.assertEqual(len(self.store.events()), 2)
        self.assertEqual(self.store.get(self.record["return_id"])["status"], "INSPECTED")

    def test_late_event_does_not_reset_status(self):
        self.store.consume(self.event("RECEIVED"))
        self.store.consume(self.event("INSPECTED"))
        self.assertTrue(self.store.consume(self.event("RECEIVED")))
        self.assertEqual(self.store.get(self.record["return_id"])["status"], "INSPECTED")

    def test_event_for_status_already_changed_by_rest_is_accepted(self):
        self.store.update_status(self.record["return_id"], "RECEIVED")
        self.assertTrue(self.store.consume(self.event("RECEIVED")))
        self.assertEqual(len(self.store.events()), 1)

    def test_consumer_rejects_jump_without_requeue_and_continues(self):
        consumer = Messaging(self.store)
        channel = Mock()
        method = Mock(delivery_tag=7)
        with self.assertLogs("shopeasy.messaging", level="ERROR"):
            consumer.on_message(channel, method, None, json.dumps(self.event("INSPECTED")))
        channel.basic_nack.assert_called_once_with(delivery_tag=7, requeue=False)
        channel.basic_ack.assert_not_called()
        channel.reset_mock()
        consumer.on_message(channel, method, None, json.dumps(self.event("RECEIVED")))
        channel.basic_ack.assert_called_once_with(delivery_tag=7)
        channel.basic_nack.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
