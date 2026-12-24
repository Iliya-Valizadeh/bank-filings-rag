# How to connect an AI assistant

Let an AI assistant ask the bank reports and show you the page. This uses
[MCP](../glossary.md#mcp), so it works with any assistant that supports it.

## Set it up

```bash
uv sync --extra embed --extra mcp
uv run python -m eval.sources fetch
uv run python -m eval.mcp_check
```

The second command downloads the three reports from the banks' own sites. The third one
starts the server, asks it three questions and prints what came back.

## Connect it

Most assistants read a settings file like this one. Put in the path to your own copy.

```json
{
  "mcpServers": {
    "bank-reports": {
      "command": "uv",
      "args": ["--directory", "/path/to/bank-filings-rag", "run", "--extra", "embed",
               "--extra", "mcp", "python", "-m", "bank_filings_rag.mcp_server"]
    }
  }
}
```

It takes about half a minute to start, because it loads the search models first.

## What the assistant can do

| Tool | What it does |
|---|---|
| `list_reports` | Lists the reports it can answer from |
| `ask_report` | Asks one question about one bank's report |
| `read_page` | Reads one page, so the answer can be checked |

Every answer says if it is verified, unverified or not found, and which pages it came from.
All three tools only read. They can't change or send anything.

## Before you use it

The server itself sends nothing out. But your assistant reads the pages it gets back, so
they go wherever your assistant sends its text. These reports are public. Don't do this with
private files unless your company has approved the assistant.
