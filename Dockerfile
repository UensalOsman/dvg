FROM python:3.12-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.lock.txt requirements.txt ./
RUN pip install --no-cache-dir -r requirements.lock.txt
COPY shopeasy/__init__.py shopeasy/__main__.py shopeasy/runtime.py shopeasy/storage.py ./shopeasy/
COPY examples ./examples
RUN mkdir -p /data && chown -R 10001:10001 /data /app
USER 10001:10001

FROM base AS grpc
COPY --chown=10001:10001 shopeasy/grpc_service.py shopeasy/article_condition_service.py ./shopeasy/
COPY --chown=10001:10001 shopeasy/generated ./shopeasy/generated
COPY --chown=10001:10001 tools/warehouse_client.py tools/generate_proto.py ./tools/
COPY --chown=10001:10001 proto ./proto
RUN python -m tools.generate_proto
EXPOSE 50051
CMD ["python","-m","shopeasy","--service","grpc"]

FROM grpc AS workflow-worker
COPY --chown=10001:10001 sprint4_camunda/worker.py sprint4_camunda/soll_worker.py ./sprint4_camunda/
CMD ["python","-m","sprint4_camunda.soll_worker"]

FROM base AS rest
COPY --chown=10001:10001 shopeasy/rest_api.py shopeasy/messaging.py ./shopeasy/
COPY --chown=10001:10001 tools/rest_client.py tools/rabbitmq_client.py tools/status_producer.py ./tools/
EXPOSE 8000
CMD ["python","-m","shopeasy","--service","rest"]
