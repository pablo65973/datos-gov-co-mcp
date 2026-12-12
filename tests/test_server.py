"""End-to-end tests through a real MCP client connected in-process."""

import json

from mcp import Client


async def test_lists_tools_and_prompt(mcp_server):
    async with Client(mcp_server) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
        assert set(tools) == {"search_datasets", "describe_dataset", "query_dataset", "distinct_values"}
        assert all(t.annotations and t.annotations.read_only_hint for t in tools.values())
        prompts = [p.name for p in (await c.list_prompts()).prompts]
        assert prompts == ["analyze_municipality"]


async def test_call_search_tool(mcp_server):
    async with Client(mcp_server) as c:
        result = await c.call_tool("search_datasets", {"query": "saber 11"})
        assert not result.is_error
        payload = result.structured_content or json.loads(result.content[0].text)
        assert payload["datasets"][0]["id"] == "abcd-1234"


async def test_tool_errors_are_reported_not_raised(mcp_server):
    async with Client(mcp_server) as c:
        result = await c.call_tool("describe_dataset", {"dataset_id": "not-an-id"})
        assert result.is_error
        assert "xxxx-xxxx" in result.content[0].text


async def test_prompt_mentions_municipality(mcp_server):
    async with Client(mcp_server) as c:
        prompt = await c.get_prompt("analyze_municipality", {"municipality": "Cúcuta", "topic": "educación"})
        text = prompt.messages[0].content.text
        assert "Cúcuta" in text and "distinct_values" in text
