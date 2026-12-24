"""Start the MCP server the way an AI assistant does and ask it a few real questions.

  python -m eval.mcp_check

It launches `python -m bank_filings_rag.mcp_server` as a separate process, talks to it
over stdin and stdout, and checks that each question comes back with the status it should.
The questions are here to show the three outcomes. They are not a score: that is
reports/router_test.md. The run is saved in reports/mcp_check.json.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time

from mcp import Client, StdioServerParameters

from bank_filings_rag.citations import figures_in
from bank_filings_rag.config import REPORTS

CASES = [
    ("rbc", "What was RBC's reported net income for fiscal 2024?", "verified"),
    ("rbc", "What was RBC's reported net income for fiscal 2019?", "not verified"),
    ("rbc", "What was TD's reported net income for fiscal 2024?", "not_found"),
]


def as_expected(status: str, expected: str) -> bool:
    return status != "verified" if expected == "not verified" else status == expected


async def run() -> int:
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "bank_filings_rag.mcp_server"],
        env={k: v for k, v in os.environ.items() if k.startswith("HF_")},
    )
    wrong, rows = 0, []
    async with Client(server) as client:
        print("Tools:", ", ".join(t.name for t in (await client.list_tools()).tools))
        for bank, question, expected in CASES:
            start = time.perf_counter()
            res = await client.call_tool("ask_report", {"bank": bank, "question": question})
            out = res.structured_content or {"status": "error", "answer": str(res.content)}
            ok = as_expected(out["status"], expected)
            wrong += not ok
            figures = [float(f.replace(",", "")) for f in figures_in(out["answer"])]
            row = {"report": bank, "question": question, "status": out["status"]}
            rows.append({**row, "pages": out.get("pages"), "figures": figures})
            print(f"\n[{bank}] {question}  ({time.perf_counter() - start:.1f}s)")
            print(f"  {'ok' if ok else 'WRONG'}  {out['status']}: {out['answer'] or '(no answer)'}")
            print(f"  pages {out.get('pages')}  quote {str(out.get('quote'))[:90]}")
    text = json.dumps({"tools_called": "ask_report", "runs": rows}, indent=1)
    (REPORTS / "mcp_check.json").write_text(text + "\n", encoding="utf-8")
    return wrong


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
