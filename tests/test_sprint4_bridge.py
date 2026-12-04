import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

import httpx
from fastapi.testclient import TestClient

from shopeasy.rest_api import create_app
from shopeasy.storage import Store
from sprint4_camunda.soll_worker import HKA_CLUSTER, JOB_TYPE, connect, dispatch_next_start, intake


ROOT = Path(__file__).resolve().parents[1]


class CloudWorkerConfigTest(unittest.TestCase):
    def test_only_hka_cluster_is_accepted(self):
        credentials = {"CAMUNDA_CLIENT_ID": "test", "CAMUNDA_CLIENT_SECRET": "test"}
        with patch.dict(os.environ, credentials, clear=True):
            with connect() as engine:
                self.assertEqual(str(engine.base_url), HKA_CLUSTER + "/v2/")
            for url in (HKA_CLUSTER, HKA_CLUSTER + "/v2/"):
                with self.subTest(url=url), patch.dict(os.environ, {"CAMUNDA_REST_ADDRESS": url}), connect() as engine:
                    self.assertEqual(str(engine.base_url), HKA_CLUSTER + "/v2/")
            for url in ("http://camunda:8080/v2", "http://127.0.0.1:8088", HKA_CLUSTER + "-other"):
                with self.subTest(url=url), patch.dict(os.environ, {"CAMUNDA_REST_ADDRESS": url}):
                    with self.assertRaisesRegex(ValueError, "HKA AvG Cluster"):
                        connect()

    def test_missing_credentials_stop_startup(self):
        for env in ({}, {"CAMUNDA_CLIENT_ID": "test"}, {"CAMUNDA_CLIENT_SECRET": "test"}):
            with self.subTest(keys=list(env)), patch.dict(os.environ, env, clear=True):
                with self.assertRaisesRegex(ValueError, "CAMUNDA_CLIENT_ID und CAMUNDA_CLIENT_SECRET"):
                    connect()


class Sprint4BridgeTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = Store(Path(directory.name) / "returns.sqlite3")
        self.payload = json.loads((ROOT / "examples/amazon-return.json").read_text())
        env = patch.dict(os.environ, {"SHOPEASY_START_WORKFLOW_FROM_REST": "1", "SHOPEASY_WORKER_TOKEN": "test"})
        env.start()
        self.addCleanup(env.stop)
        self.rest = TestClient(create_app(self.store, None))
        self.addCleanup(self.rest.close)

    def engine(self, handler):
        client = httpx.Client(base_url="https://cluster.test/v2/", transport=httpx.MockTransport(handler))
        self.addCleanup(client.close)
        return client

    def test_post_starts_matching_bpmn_and_worker_loads_same_return(self):
        model = ElementTree.parse(ROOT / "sprint4_camunda/cloud/WS26-G2/Soll Prozess - Sprint 4.bpmn")
        self.assertEqual({task.attrib["type"] for task in model.findall(".//{*}serviceTask/{*}extensionElements/{*}taskDefinition")}, {JOB_TYPE})
        start = model.find(".//{*}startEvent[@id='Soll_Market']/{*}messageEventDefinition")
        message = model.find(f".//{{*}}message[@id='{start.attrib['messageRef']}']")
        record = self.rest.post("/api/v1/returns", json=self.payload)
        self.assertEqual(record.status_code, 200)
        return_id = record.json()["return_id"]
        second = self.rest.post("/api/v1/returns", json=self.payload)
        self.assertEqual(record.json(), second.json())
        conflict = self.rest.post("/api/v1/returns", json={**self.payload, "quantity": 3})
        self.assertEqual(conflict.status_code, 409)
        requests = []

        def respond(request):
            requests.append((request.url.path, json.loads(request.content)))
            return httpx.Response(200, json={"processInstanceKey": "910"})

        engine = self.engine(respond)
        dispatch_next_start(engine, self.store)
        dispatch_next_start(engine, self.store)
        variables = {"return_id": return_id, "channel": "REST"}
        self.assertEqual(requests, [("/v2/messages/correlation", {
            "name": message.attrib["name"], "correlationKey": return_id, "variables": variables,
        })])
        intake({"jobKey": "911", "processInstanceKey": "910", "variables": variables},
               engine, self.rest, self.store)
        self.assertEqual(requests[1][0], "/v2/jobs/911/completion")
        result = requests[1][1]["variables"]
        self.assertTrue(result["dataClear"])
        self.assertEqual(result["return_id"], return_id)
        self.assertEqual(result["sku"], self.payload["sku"])

    def test_mail_registration_does_not_start_second_process(self):
        self.rest.headers["X-ShopEasy-Worker-Token"] = "wrong"
        self.assertEqual(self.rest.post("/api/v1/returns", json=self.payload).status_code, 403)
        self.rest.headers["X-ShopEasy-Worker-Token"] = "test"
        engine = self.engine(lambda request: httpx.Response(200))
        for channel in ("MAIL", "WEBSHOP"):
            intake({"jobKey": "23", "variables": {**self.payload, "channel": channel}},
                   engine, self.rest, self.store)
        self.assertEqual(len(self.store.list_returns()), 2)
        self.assertIsNone(self.store.claim_workflow_start())

    def test_outage_and_missing_response(self):
        return_id = self.rest.post("/api/v1/returns", json=self.payload).json()["return_id"]
        engine = self.engine(lambda request: httpx.Response(503))
        with self.assertLogs(level="WARNING"):
            dispatch_next_start(engine, self.store)
        with self.store.connection() as conn:
            row = conn.execute("SELECT * FROM workflow_starts").fetchone()
            self.assertIsNone(row["process_instance_key"])
            self.assertGreater(row["next_attempt"], 0)
            conn.execute("UPDATE workflow_starts SET next_attempt = 0")
        restarted = Store(self.store.database)

        def lose_response(request):
            raise httpx.ReadTimeout("Lost response", request=request)

        with self.assertLogs(level="WARNING"):
            dispatch_next_start(self.engine(lose_response), restarted)
        job = {"jobKey": "912", "processInstanceKey": "913", "variables": {"return_id": return_id, "channel": "REST"}}
        intake(job, self.engine(lambda request: httpx.Response(200)), self.rest, restarted)
        with restarted.connection() as conn:
            self.assertEqual(conn.execute("SELECT process_instance_key FROM workflow_starts").fetchone()[0], "913")

    def test_ordinary_sprint2_and_seed_data_do_not_start_workflows(self):
        self.store.seed_examples(ROOT / "examples")
        self.assertIsNone(self.store.claim_workflow_start())
        with patch.dict(os.environ, {"SHOPEASY_START_WORKFLOW_FROM_REST": "0"}):
            with TestClient(create_app(self.store, None)) as rest:
                data = {**self.payload, "external_return_id": "new-standalone-return"}
                self.assertEqual(rest.post("/api/v1/returns", json=data).status_code, 200)
        self.assertIsNone(self.store.claim_workflow_start())
