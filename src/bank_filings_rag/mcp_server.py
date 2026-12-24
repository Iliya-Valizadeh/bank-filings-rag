"""An MCP server, so an AI assistant can ask the reports and show the page.

MCP (Model Context Protocol) is a standard way to give an AI assistant tools. This server
offers three, all read-only:

  list_reports   which annual reports it can answer from
  ask_report     one question to one report, through the trusted router
  read_page      the text of one page, so a person or the assistant can check the answer

The assistant never gets a bare answer. Every reply carries a status (verified, unverified
or not_found), the pages and a note that says how far to trust it. Nothing here calls a
language model, so no page leaves the machine unless the assistant itself sends it.

Run it: `python -m bank_filings_rag.mcp_server` (talks over stdin and stdout).
How to connect it: docs/how-to/connect-an-ai-assistant.md
"""

from __future__ import annotations

from collections.abc import Callable
from threading import Lock
from typing import Any, Literal, Protocol

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from .router import RouteResult

Bank = Literal["rbc", "td", "bmo"]
Status = Literal["verified", "unverified", "not_found"]

STATUS: dict[str, Status] = {
    "verified": "verified",
    "unverified": "unverified",
    "abstain": "not_found",
}
NOTES: dict[Status, str] = {
    "verified": "A script found this quote on this page. Show the page with the answer.",
    "unverified": "No checked answer matched. These pages may hold it. Read them before answering.",
    "not_found": "The report doesn't seem to cover this. Say so and don't guess.",
}
INSTRUCTIONS = (
    "Answers questions about the 2024 annual reports of RBC, TD and BMO. Always give the page "
    "number. Say when an answer is unverified. If the status is not_found, tell the person the "
    "report doesn't cover it."
)
EXCERPT_CHARS = 600
READ_ONLY = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False)


class Report(BaseModel):
    bank: str
    title: str
    pages: int


class Excerpt(BaseModel):
    page: int
    text: str


class Answer(BaseModel):
    status: Status
    answer: str = Field(description="Empty when unverified: read the pages instead.")
    pages: list[int]
    quote: str | None = None
    excerpts: list[Excerpt] = []
    report: str
    note: str


class Page(BaseModel):
    report: str
    page: int
    text: str


class AsksQuestions(Protocol):
    def route(self, question: str, k: int = 5) -> RouteResult: ...


def to_answer(res: RouteResult, title: str) -> Answer:
    """Turn a router result into the reply an assistant sees."""
    status = STATUS[res.route]
    shown = res.hits if status == "unverified" else []
    return Answer(
        status=status,
        answer=res.answer,
        pages=res.pages,
        quote=res.quote,
        excerpts=[Excerpt(page=h["page"], text=h["text"][:EXCERPT_CHARS]) for h in shown],
        report=title,
        note=NOTES[status],
    )


def build_server(
    sources: dict[str, dict[str, Any]],
    get_router: Callable[[str], AsksQuestions],
    get_pages: Callable[[str], dict[int, str]],
) -> MCPServer:
    """The server. The router and the page texts are passed in, so tests need no models."""
    server = MCPServer(
        name="bank-reports", title="Bank reports", instructions=INSTRUCTIONS, log_level="WARNING"
    )

    @server.tool(title="List the reports", annotations=READ_ONLY)
    def list_reports() -> list[Report]:
        """List the annual reports this server can answer from."""
        return [Report(bank=b, title=s["title"], pages=s["pages"]) for b, s in sources.items()]

    @server.tool(title="Ask a report", annotations=READ_ONLY)
    def ask_report(bank: Bank, question: str) -> Answer:
        """Ask one question about one bank's 2024 annual report.

        Returns a status, the answer, the pages and a quote. Always show the page.
        """
        if not question.strip():
            raise ValueError("The question is empty.")
        return to_answer(get_router(bank).route(question), sources[bank]["title"])

    @server.tool(title="Read a page", annotations=READ_ONLY)
    def read_page(bank: Bank, page: int) -> Page:
        """Read the text of one page, to check an answer against the report itself."""
        texts = get_pages(bank)
        if page not in texts:
            raise ValueError(f"{sources[bank]['title']} has pages 1 to {max(texts)}.")
        return Page(report=sources[bank]["title"], page=page, text=texts[page])

    return server


def main() -> None:  # pragma: no cover - loads the real models and reports
    from eval import ask_trusted
    from eval import sources as reports

    found = reports.load_sources()
    make, routers, lock = ask_trusted.router_factory(), {}, Lock()

    def get_router(bank: str) -> AsksQuestions:
        with lock:  # the first question for a bank loads its index once
            if bank not in routers:
                routers[bank] = make(bank)
            return routers[bank]

    build_server(found, get_router, lambda b: reports.page_texts(b, found[b])).run("stdio")


if __name__ == "__main__":  # pragma: no cover
    main()
