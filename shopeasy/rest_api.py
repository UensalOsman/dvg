import os
import secrets
from typing import Literal

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from .storage import DomainError


Marketplace = Literal["AMAZON", "ZALANDO", "WEBSHOP"]


class ReturnView(BaseModel):
    return_id: str
    marketplace: Marketplace
    external_return_id: str
    order_id: str
    sku: str
    quantity: int
    reason: str
    status: Literal["REGISTERED", "RECEIVED", "INSPECTED"]
    created_at: str


class StatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["REGISTERED", "RECEIVED", "INSPECTED"]


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    marketplace: Marketplace
    external_return_id: str = Field(min_length=1, max_length=100)
    order_id: str = Field(min_length=1, max_length=100)
    sku: str = Field(min_length=1, max_length=100)
    quantity: int = Field(gt=0, strict=True)
    reason: str = Field(min_length=1, max_length=500)


def create_app(store, messaging):
    start_workflow = os.getenv("SHOPEASY_START_WORKFLOW_FROM_REST") == "1"
    worker_token = os.getenv("SHOPEASY_WORKER_TOKEN")
    if start_workflow and not worker_token:
        raise ValueError("Für automatische Prozessstarts muss SHOPEASY_WORKER_TOKEN gesetzt sein.")
    app = FastAPI(title="ShopEasy Sprint 2 - Mock Retouren-API",version="1.0.0",description="Simulierte Amazon-/Zalando-Retouren. Keine Verbindung zu echten Marktplatzkonten.")

    def translate(error):
        return HTTPException({"NOT_FOUND":404,"CONFLICT":409,"INVALID_ARGUMENT":422}[error.kind], detail=str(error))

    @app.get("/",include_in_schema=False)
    def index():
        return RedirectResponse("/docs")

    @app.get("/health")
    def health():
        return {"service":"shopeasy-sprint2","broker_connected":messaging.publisher_connected,"pending_events":store.pending_count()}

    @app.get("/api/v1/returns")
    def list_returns(status: Literal["REGISTERED", "RECEIVED", "INSPECTED"] | None = None, marketplace: Marketplace | None = None):
        return {"data": store.list_returns(status, marketplace)}

    @app.post("/api/v1/returns", response_model=ReturnView)
    def register_return(payload: Registration, x_shopeasy_worker_token: str | None = Header(default=None, include_in_schema=False)):
        from_worker = x_shopeasy_worker_token is not None
        if from_worker and not (worker_token and secrets.compare_digest(x_shopeasy_worker_token.encode(), worker_token.encode())):
            raise HTTPException(403, detail="Ungültiger Worker-Token.")
        try:
            return store.register_return(payload.model_dump(), enqueue_workflow=start_workflow and not from_worker)
        except DomainError as error:
            raise translate(error) from error

    @app.get("/api/v1/orders/{order_id}")
    def get_order(order_id: str):
        try:
            return store.order(order_id)
        except DomainError as error:
            raise translate(error) from error

    @app.patch("/api/v1/returns/{return_id}/status",response_model=ReturnView)
    def update_status(return_id: str, payload: StatusUpdate):
        try:
            return store.update_status(return_id, payload.status)
        except DomainError as error:
            raise translate(error) from error

    @app.get("/api/v1/returns/{return_id}",response_model=ReturnView)
    def get_return(return_id: str):
        try:
            return store.get(return_id)
        except DomainError as error:
            raise translate(error) from error

    @app.get("/api/v1/status-updates")
    def status_updates(return_id: str | None = None):
        if return_id:
            try:
                store.get(return_id)
            except DomainError as error:
                raise translate(error) from error
        return {"transport":"RabbitMQ/AMQP 0-9-1","events":store.events(return_id)}

    return app
