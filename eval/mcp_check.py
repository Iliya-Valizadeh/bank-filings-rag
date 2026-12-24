"""Start the MCP server the way an AI assistant does and ask it a few real questions.

  python -m eval.mcp_check

It launches `python -m bank_filings_rag.mcp_server` as a separate process, talks to it
over stdin and stdout, and checks that each question comes back with the status it should.
The questions are here to show the three outcomes. They are not a score: that is
reports/router_test.md.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time

from mcp import Client, StdioServerParameters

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
    wrong = 0
    async with Client(server) as client:
        print("Tools:", ", ".join(t.name for t in (await client.list_tools()).tools))
        for bank, question, expected in CASES:
            start = time.perf_counter()
            res = await client.call_tool("ask_report", {"bank": bank, "question": question})
            out = res.structured_content or {"status": "error", "answer": str(res.content)}
            ok = as_expected(out["status"], expected)
            wrong += not ok
            print(f"\n[{bank}] {question}  ({time.perf_counter() - start:.1f}s)")
            print(f"  {'ok' if ok else 'WRONG'}  {out['status']}: {out['answer'] or '(no answer)'}")
            print(f"  pages {out.get('pages')}  quote {str(out.get('quote'))[:90]}")
    return wrong


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
