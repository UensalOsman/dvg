"""Bearbeitet die Serviceaufgaben des ShopEasy-Retourenprozesses in Camunda 8."""

import logging
from uuid import UUID

import grpc
import httpx

from shopeasy.generated import article_condition_service_pb2 as article


REGISTRATION_FIELDS = ("marketplace", "external_return_id", "order_id", "sku", "quantity", "reason")
log = logging.getLogger(__name__)


def process_job(job, rest, warehouse):
    operation = job["customHeaders"]["operation"]
    data = job["variables"]
    if operation == "register":
        registration = {key: data[key] for key in REGISTRATION_FIELDS if key != "marketplace"}
        registration["marketplace"] = "WEBSHOP" if data["channel"] == "WEBSHOP" else data["marketplace"]
        response = rest.post("/api/v1/returns", json=registration)
        response.raise_for_status()
        return response.json()

    return_id = str(UUID(data["return_id"]))
    path = f"/api/v1/returns/{return_id}"
    if operation == "load":
        response = rest.get(path)
        response.raise_for_status()
        return response.json()
    if operation == "receive":
        response = rest.patch(f"{path}/status", json={"status": "RECEIVED"})
        response.raise_for_status()
        return {"status": response.json()["status"]}
    if operation == "inspect":
        request = article.ConditionCheckRequest(
            return_id=return_id,
            sku=data["sku"],
            observed_condition=article.ObservedCondition.Value(data["observed_condition"]),
            tags_present=data.get("tags_present", False),
            original_packaging=data.get("original_packaging", False),
            inspector_note=data.get("inspector_note") or "",
        )
        result = warehouse.CheckCondition(request, timeout=5)
        decision = article.Decision.Name(result.decision)
        if decision not in ("ACCEPT", "REJECT", "MANUAL_REVIEW"):
            raise ValueError("Unbekannte Empfehlung des Bewertungsdienstes.")
        response = rest.patch(f"{path}/status", json={"status": "INSPECTED"})
        response.raise_for_status()
        return {
            "status": response.json()["status"],
            "decision": decision,
            "recommendation": decision,
            "decisionReason": result.reason,
            "confidence": result.confidence_score,
        }
    raise ValueError(f"Unbekannte Operation: {operation}")


def handle_job(job, engine, rest, warehouse):
    path = f"jobs/{job['jobKey']}"
    try:
        variables = process_job(job, rest, warehouse)
    except (httpx.HTTPError, grpc.RpcError, ValueError, KeyError, TypeError) as error:
        detail = error.details() if isinstance(error, grpc.RpcError) else str(error)
        retries = max(0, job["retries"] - 1)
        log.warning("%s fehlgeschlagen (%s Versuche übrig): %s", job["elementId"], retries, detail)
        response = engine.post(f"{path}/failure", json={
            "retries": retries, "retryBackOff": 5000, "errorMessage": detail,
        })
    else:
        response = engine.post(f"{path}/completion", json={"variables": variables})
    response.raise_for_status()


def main():
    from sprint4_camunda.soll_worker import main as run_soll_worker

    run_soll_worker()


if __name__ == "__main__":
    main()
