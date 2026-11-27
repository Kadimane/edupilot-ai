"""Tests for request-local correlation ID behavior."""

import asyncio
import json
import logging

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from edupilot_api.logging_config import JsonFormatter, RequestIdFilter, request_id_context
from edupilot_api.middleware.request_id import RequestIdMiddleware


def test_request_id_is_returned_and_scoped_to_the_request() -> None:
    application = FastAPI()

    @application.get("/")
    def current_request_id() -> dict[str, str]:
        return {"request_id": request_id_context.get()}

    application.add_middleware(RequestIdMiddleware)
    with TestClient(application) as client:
        response = client.get("/", headers={"X-Request-ID": "test.request-1"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "test.request-1"
    assert response.json() == {"request_id": "test.request-1"}
    assert request_id_context.get() == "-"


def test_structured_log_record_includes_the_current_request_id() -> None:
    token = request_id_context.set("log-correlation-id")
    try:
        record = logging.LogRecord(
            "edupilot_api",
            logging.INFO,
            __file__,
            1,
            "health check complete",
            (),
            None,
        )
        RequestIdFilter().filter(record)
        payload = json.loads(JsonFormatter().format(record))
    finally:
        request_id_context.reset(token)

    assert payload["request_id"] == "log-correlation-id"
    assert payload["message"] == "health check complete"


def test_invalid_or_missing_request_id_is_generated() -> None:
    application = FastAPI()
    application.add_middleware(RequestIdMiddleware)
    with TestClient(application) as client:
        missing = client.get("/health/live")
        invalid = client.get("/health/live", headers={"X-Request-ID": "bad value\r\n"})

    for response in (missing, invalid):
        returned_id = response.headers["X-Request-ID"]
        assert len(returned_id) == 36
        assert response.status_code == 404


def test_concurrent_requests_keep_request_ids_isolated() -> None:
    async def run_concurrent_requests() -> tuple[list[httpx.Response], list[str]]:
        application = FastAPI()
        entered = {"first": asyncio.Event(), "second": asyncio.Event()}
        release = asyncio.Event()
        request_records: list[str] = []

        class RequestIdCaptureHandler(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                request_records.append(str(getattr(record, "request_id", "-")))

        capture_handler = RequestIdCaptureHandler()
        capture_handler.addFilter(RequestIdFilter())
        logger = logging.getLogger("request-id-test")
        logger.addHandler(capture_handler)

        @application.get("/{name}")
        async def concurrent_endpoint(name: str) -> dict[str, str]:
            entered[name].set()
            await release.wait()
            logger.info("request handled")
            return {"request_id": request_id_context.get()}

        application.add_middleware(RequestIdMiddleware)
        transport = httpx.ASGITransport(app=application)
        try:
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                first = asyncio.create_task(
                    client.get("/first", headers={"X-Request-ID": "correlation-first"})
                )
                second = asyncio.create_task(
                    client.get("/second", headers={"X-Request-ID": "correlation-second"})
                )
                await asyncio.gather(entered["first"].wait(), entered["second"].wait())
                release.set()
                responses = list(await asyncio.gather(first, second))
        finally:
            logger.removeHandler(capture_handler)
        return responses, request_records

    responses, request_records = asyncio.run(run_concurrent_requests())

    assert [response.json() for response in responses] == [
        {"request_id": "correlation-first"},
        {"request_id": "correlation-second"},
    ]
    assert sorted(request_records) == ["correlation-first", "correlation-second"]
