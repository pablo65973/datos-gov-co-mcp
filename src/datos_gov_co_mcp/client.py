"""Async client for Colombia's open data portal (datos.gov.co).

datos.gov.co runs on the Socrata platform, so it exposes three APIs we rely on:

* Discovery (catalog) API  -> ``/api/catalog/v1``      search datasets
* Views (metadata) API     -> ``/api/views/{id}.json``  columns, publisher, dates
* SODA (data) API          -> ``/resource/{id}.json``   query rows with SoQL

This module knows nothing about MCP: it only talks HTTP and returns plain,
compact dictionaries so it can be reused (and tested) on its own.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import httpx

from . import __version__

DEFAULT_BASE_URL = "https://www.datos.gov.co"
DOMAIN = "www.datos.gov.co"

MAX_ROWS = 1000
"""Hard cap on rows per query, so a single tool call can't flood an LLM context."""

MAX_SEARCH_RESULTS = 50
DESCRIPTION_CHARS = 400

_DATASET_ID = re.compile(r"^[a-z0-9]{4}-[a-z0-9]{4}$")
_COLUMN_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class DatosGovCoError(Exception):
    """Raised for invalid input or when the portal returns an error."""


def validate_dataset_id(dataset_id: str) -> str:
    """Socrata ids are two 4-char alphanumeric blocks, e.g. ``gt2j-8ykr``."""
    cleaned = dataset_id.strip().lower()
    if not _DATASET_ID.match(cleaned):
        raise DatosGovCoError(
            f"Invalid dataset id {dataset_id!r}. Expected the 'xxxx-xxxx' form, e.g. 'gt2j-8ykr'. "
            "Use search_datasets to find ids."
        )
    return cleaned


def validate_column(column: str) -> str:
    cleaned = column.strip()
    if not _COLUMN_NAME.match(cleaned):
        raise DatosGovCoError(f"Invalid column name {column!r}. Use the field_name returned by describe_dataset.")
    return cleaned


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _truncate(text: str | None, limit: int = DESCRIPTION_CHARS) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _epoch_to_iso(value: Any) -> str | None:
    if isinstance(value, int | float):
        return datetime.fromtimestamp(value, tz=UTC).date().isoformat()
    return None


class DatosGovCoClient:
    """Thin async wrapper around the datos.gov.co Socrata APIs."""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        app_token: str | None = None,
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        headers = {
            "Accept": "application/json",
            "User-Agent": f"datos-gov-co-mcp/{__version__}",
        }
        if app_token:
            # Optional: an app token raises Socrata's rate limits.
            headers["X-App-Token"] = app_token
        self._http = httpx.AsyncClient(base_url=base_url, headers=headers, timeout=timeout, transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> DatosGovCoClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    # ------------------------------------------------------------------ http

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        clean = {k: v for k, v in (params or {}).items() if v not in (None, "")}
        try:
            response = await self._http.get(path, params=clean)
        except httpx.TimeoutException as exc:
            raise DatosGovCoError(
                "datos.gov.co took too long to answer. Try a narrower query (add a $where filter or lower the limit)."
            ) from exc
        except httpx.HTTPError as exc:
            raise DatosGovCoError(f"Could not reach datos.gov.co: {exc}") from exc

        if response.status_code == 404:
            raise DatosGovCoError("Dataset not found on datos.gov.co (check the id).")
        if response.status_code >= 400:
            raise DatosGovCoError(self._error_message(response))
        try:
            return response.json()
        except ValueError as exc:
            raise DatosGovCoError("datos.gov.co returned a non-JSON response.") from exc

    @staticmethod
    def _error_message(response: httpx.Response) -> str:
        detail = ""
        try:
            body = response.json()
            if isinstance(body, dict):
                detail = body.get("message") or body.get("error") or ""
                if isinstance(detail, dict):
                    detail = detail.get("message", "")
        except ValueError:
            detail = response.text[:200]
        hint = ""
        if response.status_code == 400:
            hint = " Check SoQL syntax and that column names match describe_dataset."
        elif response.status_code == 429:
            hint = " Rate limited: set SOCRATA_APP_TOKEN or wait a moment."
        return f"datos.gov.co error {response.status_code}: {detail or response.reason_phrase}.{hint}"

    # --------------------------------------------------------------- catalog

    async def search_datasets(self, query: str, limit: int = 10, category: str | None = None) -> dict[str, Any]:
        """Full-text search over the datos.gov.co catalog (datasets only)."""
        if not query.strip():
            raise DatosGovCoError("query must not be empty.")
        limit = _clamp(limit, 1, MAX_SEARCH_RESULTS)
        data = await self._get(
            "/api/catalog/v1",
            {
                "q": query.strip(),
                "domains": DOMAIN,
                "search_context": DOMAIN,
                "only": "dataset",
                "categories": category,
                "limit": limit,
            },
        )
        results = [self._summarize(item) for item in data.get("results", [])]
        return {
            "query": query,
            "total_matches": data.get("resultSetSize", len(results)),
            "returned": len(results),
            "datasets": results,
        }

    @staticmethod
    def _summarize(item: dict[str, Any]) -> dict[str, Any]:
        resource = item.get("resource", {})
        classification = item.get("classification", {})
        columns = resource.get("columns_field_name") or []
        page_views = resource.get("page_views") or {}
        return {
            "id": resource.get("id"),
            "name": resource.get("name"),
            "description": _truncate(resource.get("description")),
            "category": classification.get("domain_category"),
            "updated_at": (resource.get("data_updated_at") or resource.get("updatedAt") or "")[:10] or None,
            "publisher": (resource.get("attribution") or None),
            "columns": columns[:40],
            "page_views": page_views.get("page_views_total"),
            "url": item.get("permalink") or item.get("link"),
        }

    # -------------------------------------------------------------- metadata

    async def describe_dataset(self, dataset_id: str) -> dict[str, Any]:
        """Column schema and metadata for one dataset."""
        dataset_id = validate_dataset_id(dataset_id)
        meta = await self._get(f"/api/views/{dataset_id}.json")
        columns = [
            {
                "field_name": col.get("fieldName"),
                "label": col.get("name"),
                "type": col.get("dataTypeName"),
                "description": _truncate(col.get("description"), 200) or None,
            }
            for col in meta.get("columns", [])
            if col.get("fieldName") and not col["fieldName"].startswith(":")
        ]
        return {
            "id": dataset_id,
            "name": meta.get("name"),
            "description": _truncate(meta.get("description"), 1200),
            "category": meta.get("category"),
            "publisher": meta.get("attribution"),
            "rows_updated_at": _epoch_to_iso(meta.get("rowsUpdatedAt")),
            "columns": columns,
            "url": f"{DEFAULT_BASE_URL}/d/{dataset_id}",
            "api_endpoint": f"{DEFAULT_BASE_URL}/resource/{dataset_id}.json",
        }

    # ------------------------------------------------------------------ data

    async def query_dataset(
        self,
        dataset_id: str,
        select: str | None = None,
        where: str | None = None,
        group: str | None = None,
        order: str | None = None,
        q: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Run a SoQL query against a dataset and return the rows."""
        dataset_id = validate_dataset_id(dataset_id)
        limit = _clamp(limit, 1, MAX_ROWS)
        offset = max(0, offset)
        params = {
            "$select": select,
            "$where": where,
            "$group": group,
            "$order": order,
            "$q": q,
            "$limit": limit,
            "$offset": offset or None,
        }
        rows = await self._get(f"/resource/{dataset_id}.json", params)
        if not isinstance(rows, list):
            raise DatosGovCoError("Unexpected response shape from the data API.")
        return {
            "dataset_id": dataset_id,
            "soql": {k: v for k, v in params.items() if v not in (None, "")},
            "row_count": len(rows),
            "may_have_more": len(rows) == limit,
            "rows": rows,
            "source": f"{DEFAULT_BASE_URL}/d/{dataset_id}",
        }

    async def distinct_values(
        self, dataset_id: str, column: str, where: str | None = None, limit: int = 50
    ) -> dict[str, Any]:
        """Most frequent values of a column, with counts.

        Very useful before filtering: Colombian datasets spell the same place many
        ways ("CÚCUTA", "CUCUTA", "San José de Cúcuta"), so look first, then filter.
        """
        column = validate_column(column)
        result = await self.query_dataset(
            dataset_id,
            select=f"{column}, count(*) AS n",
            where=where,
            group=column,
            order="n DESC",
            limit=_clamp(limit, 1, MAX_ROWS),
        )
        values = [{"value": row.get(column), "count": int(row.get("n", 0))} for row in result["rows"]]
        return {
            "dataset_id": result["dataset_id"],
            "column": column,
            "where": where,
            "values": values,
            "may_have_more": result["may_have_more"],
        }
