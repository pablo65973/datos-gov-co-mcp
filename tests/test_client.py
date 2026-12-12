import pytest

from datos_gov_co_mcp.client import (
    DatosGovCoError,
    validate_column,
    validate_dataset_id,
)


def test_validate_dataset_id_normalizes():
    assert validate_dataset_id("  ABCD-1234 ") == "abcd-1234"


@pytest.mark.parametrize("bad", ["abcd1234", "abc-1234", "../etc/passwd", "abcd-1234.json", ""])
def test_validate_dataset_id_rejects(bad):
    with pytest.raises(DatosGovCoError):
        validate_dataset_id(bad)


@pytest.mark.parametrize("bad", ["municipio; drop", "1col", "a b", "x)"])
def test_validate_column_rejects(bad):
    with pytest.raises(DatosGovCoError):
        validate_column(bad)


async def test_search_datasets(client, recorder):
    result = await client.search_datasets("saber 11", limit=500)
    ds = result["datasets"][0]
    assert ds["id"] == "abcd-1234"
    assert ds["category"] == "Educación"
    assert ds["description"] == "Resultados de las pruebas Saber 11 por estudiante."
    assert ds["updated_at"] == "2026-10-01"
    req = recorder.requests[0]
    assert req.url.params["domains"] == "www.datos.gov.co"
    assert req.url.params["only"] == "dataset"
    assert req.url.params["limit"] == "50"  # clamped
    assert "categories" not in req.url.params  # None params dropped
    assert req.headers["X-App-Token"] == "test-token"


async def test_search_rejects_empty_query(client):
    with pytest.raises(DatosGovCoError):
        await client.search_datasets("   ")


async def test_describe_dataset_hides_system_columns(client):
    result = await client.describe_dataset("abcd-1234")
    names = [c["field_name"] for c in result["columns"]]
    assert names == ["periodo", "cole_mcpio_ubicacion", "punt_global"]
    assert result["publisher"] == "ICFES"
    assert result["rows_updated_at"] == "2026-01-01"


async def test_describe_missing_dataset(client):
    with pytest.raises(DatosGovCoError, match="not found"):
        await client.describe_dataset("zzzz-9999")


async def test_query_dataset_builds_soql(client, recorder):
    result = await client.query_dataset(
        "abcd-1234", select="periodo, punt_global", where="punt_global > 200", limit=5000
    )
    params = recorder.requests[0].url.params
    assert params["$select"] == "periodo, punt_global"
    assert params["$where"] == "punt_global > 200"
    assert params["$limit"] == "1000"  # clamped
    assert "$offset" not in params
    assert result["row_count"] == 1
    assert result["source"].endswith("/d/abcd-1234")


async def test_query_dataset_surfaces_soql_errors(client):
    with pytest.raises(DatosGovCoError, match="400.*could not parse.*SoQL"):
        await client.query_dataset("abcd-1234", where="bad syntax")


async def test_distinct_values(client, recorder):
    result = await client.distinct_values("abcd-1234", "cole_mcpio_ubicacion")
    params = recorder.requests[0].url.params
    assert params["$group"] == "cole_mcpio_ubicacion"
    assert params["$order"] == "n DESC"
    assert result["values"][0] == {"value": "CÚCUTA", "count": 1200}
