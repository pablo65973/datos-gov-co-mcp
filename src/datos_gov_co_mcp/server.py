"""MCP server exposing datos.gov.co to any MCP-compatible AI client.

Run it with ``datos-gov-co-mcp`` (stdio transport), then register it in
Claude Desktop, Claude Code, Cursor, VS Code, etc.
"""

from __future__ import annotations

import os
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from . import __version__
from .client import MAX_ROWS, MAX_SEARCH_RESULTS, DatosGovCoClient, DatosGovCoError

INSTRUCTIONS = """\
Tools for Colombia's national open data portal (datos.gov.co, ~10k public datasets
from DANE, ministries, governorships and city halls). Data is mostly in Spanish.

Recommended workflow:
1. search_datasets with Spanish keywords (e.g. "desempleo Cúcuta", "Saber 11", "SECOP").
2. describe_dataset to learn the exact column field names and types.
3. distinct_values on columns like municipio/departamento to see how values are
   spelled (accents and capitalisation vary) before filtering.
4. query_dataset with SoQL ($select, $where, $group, $order) and aggregate on the
   server instead of downloading raw rows.
Always cite the dataset id and URL in your answer.
"""

_READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=True, idempotentHint=True)

mcp = MCPServer(
    name="datos-gov-co",
    title="datos.gov.co (Colombia Open Data)",
    instructions=INSTRUCTIONS,
    version=__version__,
    website_url="https://www.datos.gov.co",
)

_client: DatosGovCoClient | None = None


def get_client() -> DatosGovCoClient:
    """Lazily build one shared HTTP client (reads SOCRATA_APP_TOKEN if set)."""
    global _client
    if _client is None:
        _client = DatosGovCoClient(app_token=os.environ.get("SOCRATA_APP_TOKEN"))
    return _client


def set_client(client: DatosGovCoClient | None) -> None:
    """Swap the client (used by tests)."""
    global _client
    _client = client


async def _run(coro: Any) -> dict[str, Any]:
    try:
        return await coro
    except DatosGovCoError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool(annotations=_READ_ONLY)
async def search_datasets(
    query: Annotated[str, Field(description="Keywords, ideally in Spanish, e.g. 'desempleo Cúcuta'.")],
    limit: Annotated[int, Field(ge=1, le=MAX_SEARCH_RESULTS, description="Max datasets to return.")] = 10,
    category: Annotated[
        str | None, Field(description="Optional portal category, e.g. 'Educación', 'Salud y Protección Social'.")
    ] = None,
) -> dict[str, Any]:
    """Search the datos.gov.co catalog. Returns dataset ids, names, descriptions,
    categories, last update date and column names."""
    return await _run(get_client().search_datasets(query, limit=limit, category=category))


@mcp.tool(annotations=_READ_ONLY)
async def describe_dataset(
    dataset_id: Annotated[str, Field(description="Dataset id in 'xxxx-xxxx' form, from search_datasets.")],
) -> dict[str, Any]:
    """Get a dataset's metadata: publisher, last update and every column with its
    field_name (use this exact name in SoQL) and data type."""
    return await _run(get_client().describe_dataset(dataset_id))


@mcp.tool(annotations=_READ_ONLY)
async def query_dataset(
    dataset_id: Annotated[str, Field(description="Dataset id in 'xxxx-xxxx' form.")],
    select: Annotated[
        str | None, Field(description="SoQL $select, e.g. 'municipio, avg(punt_global) AS promedio'.")
    ] = None,
    where: Annotated[
        str | None, Field(description="SoQL $where, e.g. \"upper(municipio) = 'CÚCUTA' AND anio >= 2019\".")
    ] = None,
    group: Annotated[str | None, Field(description="SoQL $group, e.g. 'municipio'.")] = None,
    order: Annotated[str | None, Field(description="SoQL $order, e.g. 'promedio DESC'.")] = None,
    q: Annotated[str | None, Field(description="Full-text search across all columns.")] = None,
    limit: Annotated[int, Field(ge=1, le=MAX_ROWS, description="Max rows to return.")] = 100,
    offset: Annotated[int, Field(ge=0, description="Rows to skip, for paging.")] = 0,
) -> dict[str, Any]:
    """Query rows from a dataset using SoQL (Socrata's SQL-like language).
    Prefer aggregating with $select/$group over fetching raw rows."""
    return await _run(
        get_client().query_dataset(
            dataset_id,
            select=select,
            where=where,
            group=group,
            order=order,
            q=q,
            limit=limit,
            offset=offset,
        )
    )


@mcp.tool(annotations=_READ_ONLY)
async def distinct_values(
    dataset_id: Annotated[str, Field(description="Dataset id in 'xxxx-xxxx' form.")],
    column: Annotated[str, Field(description="Column field_name from describe_dataset.")],
    where: Annotated[str | None, Field(description="Optional SoQL $where to narrow the rows first.")] = None,
    limit: Annotated[int, Field(ge=1, le=MAX_ROWS, description="Max distinct values.")] = 50,
) -> dict[str, Any]:
    """List the most frequent values of a column with their counts. Use it to find
    the exact spelling of a municipality, year format or category before filtering."""
    return await _run(get_client().distinct_values(dataset_id, column, where=where, limit=limit))


@mcp.prompt(title="Analyze a Colombian municipality")
def analyze_municipality(
    municipality: Annotated[str, Field(description="Municipality name, e.g. 'Cúcuta'.")],
    topic: Annotated[str, Field(description="Topic, e.g. 'educación', 'empleo', 'salud'.")] = "empleo",
) -> str:
    """Guided, source-cited analysis of one municipality using datos.gov.co."""
    return (
        f"Analyze {topic} in {municipality}, Colombia, using only datos.gov.co.\n"
        f"1. Run search_datasets with Spanish keywords about '{topic}' (try '{topic} {municipality}' "
        "and a broader national query; national datasets usually have a municipio column).\n"
        "2. Pick the 1-3 most relevant, most recently updated datasets and call describe_dataset.\n"
        f"3. Use distinct_values on the municipality column to find how '{municipality}' is spelled.\n"
        "4. Use query_dataset with aggregations to get trends over time and a comparison with the "
        "national or departmental figure.\n"
        "5. Report findings in plain language with a short table, and cite every dataset id and URL. "
        "State clearly what the data cannot tell you."
    )


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
