"""Worker für die ausführbare DVG-Fassung des Soll-Prozesses."""

import argparse
import logging
import os
import time
from uuid import UUID

import grpc
import httpx

from shopeasy.generated.article_condition_service_pb2_grpc import ArticleConditionServiceStub
from shopeasy.storage import Store
from sprint4_camunda.worker import handle_job, process_job


HKA_CLUSTER = "https://bru-2.zeebe.camunda.io/487e2664-45fe-4a21-9e53-860eddc37e5e"
JOB_TYPE = "ws26-g2-shopeasy-soll-s4"
REST_START_MESSAGE = "WS26.G2.ShopEasy.Sprint4.REST"


class CamundaOAuth(httpx.Auth):
    def __init__(self):
        self.client_id = os.getenv("CAMUNDA_CLIENT_ID", "").strip()
        self.secret = os.getenv("CAMUNDA_CLIENT_SECRET", "")
        if not self.client_id or not self.secret.strip():
            raise ValueError("Für den HKA-Cluster CAMUNDA_CLIENT_ID und CAMUNDA_CLIENT_SECRET setzen.")
        self.token = None
        self.expires = 0

    def auth_flow(self, request):
        if time.monotonic() >= self.expires:
            response = httpx.post(
                os.getenv("CAMUNDA_OAUTH_URL", "https://login.cloud.camunda.io/oauth/token"),
                data={"grant_type": "client_credentials",
                      "audience": os.getenv("CAMUNDA_TOKEN_AUDIENCE", "zeebe.camunda.io"),
                      "client_id": self.client_id, "client_secret": self.secret}, timeout=15,
            )
            response.raise_for_status()
            result = response.json()
            self.token = result["access_token"]
            self.expires = time.monotonic() + max(0, int(result["expires_in"]) - 60)
        request.headers["Authorization"] = f"Bearer {self.token}"
        yield request


def connect():
    address = os.getenv("CAMUNDA_REST_ADDRESS", HKA_CLUSTER).rstrip("/")
    if address not in (HKA_CLUSTER, HKA_CLUSTER + "/v2"):
        raise ValueError(f"CAMUNDA_REST_ADDRESS muss auf den HKA AvG Cluster zeigen: {HKA_CLUSTER}")
    return httpx.Client(base_url=HKA_CLUSTER + "/v2/", auth=CamundaOAuth(), timeout=20)


def intake(job, engine, rest, store=None):
    data = job["variables"]
    operation = "load" if data["channel"] == "REST" else "register"
    if store is not None and operation == "load" and isinstance(data.get("return_id"), str):
        # Also acknowledge a successful start when its HTTP response was lost.
        store.confirm_workflow_start(data["return_id"], job["processInstanceKey"])
    try:
        variables = process_job({**job, "customHeaders": {"operation": operation}}, rest, None)
    except (KeyError, ValueError) as error:
        variables = {"dataClear": False, "dataIssue": f"Meldedaten prüfen: {error}"}
    except httpx.HTTPStatusError as error:
        if error.response.status_code in (404, 409, 422):
            variables = {"dataClear": False, "dataIssue": error.response.text[:1000]}
        else:
            raise
    else:
        variables.update(dataClear=True, dataIssue="")
    response = engine.post(f"jobs/{job['jobKey']}/completion", json={"variables": variables})
    response.raise_for_status()


def correlate_return(engine, return_id):
    response = engine.post("messages/correlation", json={
        "name": REST_START_MESSAGE,
        "correlationKey": return_id,
        "variables": {"return_id": return_id, "channel": "REST"},
    })
    response.raise_for_status()
    return response.json()["processInstanceKey"]


def dispatch_next_start(engine, store):
    return_id = store.claim_workflow_start()
    if return_id is None:
        return
    try:
        instance_key = correlate_return(engine, return_id)
    except httpx.HTTPError as error:
        logging.warning("Prozessstart für Retoure %s ausstehend: %s", return_id, error)
        return
    store.confirm_workflow_start(return_id, instance_key)
    logging.info("Retoure %s mit Prozessinstanz %s verbunden", return_id, instance_key)


def run_worker(engine, rest, store=None):
    activation = {"type": JOB_TYPE,
                  "worker": "dvg-sprint4", "maxJobsToActivate": 1,
                  "timeout": 45000, "requestTimeout": 5000}
    with grpc.insecure_channel(os.getenv("SHOPEASY_GRPC_TARGET", "127.0.0.1:50051")) as channel:
        warehouse = ArticleConditionServiceStub(channel)
        while True:
            if store is not None:
                dispatch_next_start(engine, store)
            try:
                response = engine.post("jobs/activation", json=activation)
                response.raise_for_status()
                for job in response.json()["jobs"]:
                    if job["customHeaders"]["operation"] != "intake":
                        handle_job(job, engine, rest, warehouse)
                        continue
                    try:
                        intake(job, engine, rest, store)
                    except httpx.HTTPError as error:
                        failure = engine.post(f"jobs/{job['jobKey']}/failure", json={
                            "retries": max(0, job["retries"] - 1), "retryBackOff": 5000,
                            "errorMessage": str(error),
                        })
                        failure.raise_for_status()
            except httpx.HTTPError as error:
                logging.warning("Camunda-Verbindung: %s", error)
                time.sleep(3)


def main():
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rest-start", type=UUID, help="Registrierte Sprint-2-Retoure in Camunda starten")
    args = parser.parse_args()
    database = os.getenv("SHOPEASY_WORKFLOW_DB")
    token = os.getenv("SHOPEASY_WORKER_TOKEN")
    with connect() as engine, httpx.Client(
        base_url=os.getenv("SHOPEASY_REST_URL", "http://127.0.0.1:8000"), timeout=6,
        headers={"X-ShopEasy-Worker-Token": token} if token else {},
    ) as rest:
        if args.rest_start:
            if database:
                parser.error("Im Cloud-Betrieb neue Retouren über POST /api/v1/returns anmelden. Der Worker startet sie automatisch.")
            return_id = str(args.rest_start)
            record = rest.get(f"/api/v1/returns/{return_id}")
            record.raise_for_status()
            response = engine.post("messages/publication", json={
                "name": REST_START_MESSAGE,
                "correlationKey": return_id,
                "messageId": "Sprint4-REST-" + return_id, "timeToLive": 300000,
                "variables": {"return_id": return_id, "channel": "REST"},
            })
            response.raise_for_status()
            print(response.json())
        else:
            run_worker(engine, rest, Store(database) if database else None)


if __name__ == "__main__":
    main()
