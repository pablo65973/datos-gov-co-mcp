# datos-gov-co-mcp

![CI](https://github.com/pablo65973/datos-gov-co-mcp/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

**An MCP server that lets AI assistants search, inspect and query Colombia's national open data portal, [datos.gov.co](https://www.datos.gov.co).**

Colombia publishes thousands of public datasets: labor-market surveys, Saber 11 test scores, public procurement (SECOP), health records and municipal budgets. They are open but hard to use. Each one has its own column names, inconsistent spellings ("CÚCUTA", "CUCUTA", "San José de Cúcuta") and a query language (SoQL) most people never learn.

This server exposes the portal through the [Model Context Protocol](https://modelcontextprotocol.io). Any MCP client (Claude, Cursor, VS Code, custom agents) can then answer questions like:

> *"How have Saber 11 scores in Cúcuta compared with the national average since 2019?"*

The answers are built from real data and **cite the exact dataset they came from**.

---

## Tools

| Tool | What it does |
|---|---|
| `search_datasets` | Full-text search of the catalog (Discovery API). Returns ids, descriptions, category, last update and column names. |
| `describe_dataset` | Schema and metadata: publisher, last update, and each column's `field_name` and type. |
| `query_dataset` | Runs SoQL (`$select`, `$where`, `$group`, `$order`, `$q`) against the SODA API. Aggregation happens server-side. |
| `distinct_values` | Most frequent values of a column, with counts. Agents use it to find how a municipality or category is spelled before filtering. |

It also provides a **prompt**, `analyze_municipality(municipality, topic)`, with a guided, source-cited workflow for analyzing one municipality.

All tools are annotated `readOnlyHint` and work on public data only.

## Quickstart

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

**Claude Desktop**: add this to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "datos-gov-co": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/pablo65973/datos-gov-co-mcp", "datos-gov-co-mcp"]
    }
  }
}
```

**Claude Code**:

```bash
claude mcp add datos-gov-co -- uvx --from git+https://github.com/pablo65973/datos-gov-co-mcp datos-gov-co-mcp
```

**Optional:** set `SOCRATA_APP_TOKEN` (free, from datos.gov.co → Developer settings) for higher rate limits.

### Try asking

- *"Find datasets about unemployment in Norte de Santander and summarize the most recent one."*
- *"Using Saber 11 results, compare the average global score of public vs private schools in Cúcuta over the last 5 years."*
- *"Which entities in Cúcuta signed the most direct-award contracts in SECOP this year?"*

## Design decisions

- **The client is separate from the protocol.** `client.py` is a plain async `httpx` client that doesn't depend on MCP, so it can be reused in notebooks or other services. `server.py` is a thin MCP layer on top.
- **Built to fit an LLM's context.** Results are compacted: long descriptions are trimmed, system columns are hidden, and rows are capped at 1,000 per call. Each response carries `may_have_more` and a `source` URL.
- **Errors the model can act on.** Bad SoQL, unknown ids and rate limits come back as tool errors with a hint ("check column names with `describe_dataset`"), not as stack traces.
- **Input validation.** Dataset ids and column names are checked against strict patterns before any request is made.
- **Workflow guidance.** The server ships `instructions` that teach the model the search → describe → distinct values → aggregate loop.

## Development

```bash
git clone https://github.com/pablo65973/datos-gov-co-mcp && cd datos-gov-co-mcp
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest          # 21 tests, no network needed (httpx.MockTransport)
ruff check . && ruff format --check .
```

The tests cover the HTTP client and the full MCP round trip, using an in-process MCP client (`mcp.Client`).

Debug interactively with the MCP Inspector:

```bash
npx @modelcontextprotocol/inspector datos-gov-co-mcp
```

## Roadmap

- [ ] **Evaluation suite:** a set of questions about Colombian data with verified answers, to measure how accurately LLM agents answer through this server (and how often they hallucinate).
- [ ] **"Analista de Cúcuta":** a web app (FastAPI + Angular) where anyone can ask questions about Cúcuta in Spanish and get charts with sources.
- [ ] Streamable HTTP transport for remote deployment.
- [ ] Caching of catalog and metadata calls.

---

### En español

Servidor MCP que permite a asistentes de IA (Claude, Cursor, etc.) **buscar, entender y consultar los datos abiertos de Colombia** en datos.gov.co, citando siempre la fuente. Nació de una pregunta personal: *¿qué dicen los datos públicos sobre Cúcuta, mi ciudad?*

## License

MIT © Pablo Galvis Centurion
