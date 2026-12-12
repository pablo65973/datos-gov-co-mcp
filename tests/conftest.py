"""Shared fixtures: a fake datos.gov.co built on httpx.MockTransport (no network)."""

from __future__ import annotations

import json

import httpx
import pytest

from datos_gov_co_mcp import server
from datos_gov_co_mcp.client import DatosGovCoClient

CATALOG = {
    "resultSetSize": 1,
    "results": [
        {
            "resource": {
                "id": "abcd-1234",
                "name": "Resultados Saber 11",
                "description": "Resultados   de las pruebas\nSaber 11 por estudiante.",
                "updatedAt": "2026-10-01T12:00:00.000Z",
                "columns_field_name": ["periodo", "cole_mcpio_ubicacion", "punt_global"],
                "page_views": {"page_views_total": 5000},
            },
            "classification": {"domain_category": "Educación"},
            "permalink": "https://www.datos.gov.co/d/abcd-1234",
        }
    ],
}

VIEW = {
    "id": "abcd-1234",
    "name": "Resultados Saber 11",
    "description": "Resultados de las pruebas Saber 11.",
    "category": "Educación",
    "attribution": "ICFES",
    "rowsUpdatedAt": 1767225600,  # 2026-01-01
    "columns": [
        {"fieldName": ":id", "name": "id", "dataTypeName": "meta_data"},
        {"fieldName": "periodo", "name": "Periodo", "dataTypeName": "text"},
        {"fieldName": "cole_mcpio_ubicacion", "name": "Municipio", "dataTypeName": "text"},
        {"fieldName": "punt_global", "name": "Puntaje global", "dataTypeName": "number"},
    ],
}


def handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    params = request.url.params
    if path == "/api/catalog/v1":
        return httpx.Response(200, json=CATALOG)
    if path == "/api/views/abcd-1234.json":
        return httpx.Response(200, json=VIEW)
    if path == "/api/views/zzzz-9999.json":
        return httpx.Response(404, json={"message": "not found"})
    if path == "/resource/abcd-1234.json":
        if "bad" in (params.get("$where") or ""):
            return httpx.Response(400, json={"message": "Query coordinator error: could not parse"})
        if params.get("$group") == "cole_mcpio_ubicacion":
            return httpx.Response(
                200,
                json=[
                    {"cole_mcpio_ubicacion": "CÚCUTA", "n": "1200"},
                    {"cole_mcpio_ubicacion": "CUCUTA", "n": "35"},
                ],
            )
        return httpx.Response(
            200,
            json=[{"periodo": "20241", "cole_mcpio_ubicacion": "CÚCUTA", "punt_global": "260"}],
        )
    return httpx.Response(500, text="unexpected path " + path)


class Recorder:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return handler(request)


@pytest.fixture
def recorder() -> Recorder:
    return Recorder()


@pytest.fixture
async def client(recorder: Recorder):
    c = DatosGovCoClient(app_token="test-token", transport=httpx.MockTransport(recorder))
    yield c
    await c.aclose()


@pytest.fixture
async def mcp_server(client: DatosGovCoClient):
    server.set_client(client)
    yield server.mcp
    server.set_client(None)


def dump(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False)
