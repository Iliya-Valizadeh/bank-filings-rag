"""The MCP server, called through a real MCP client, with a scripted router and no models."""

import asyncio

import pytest
from mcp import Client

from bank_filings_rag.mcp_server import EXCERPT_CHARS, NOTES, build_server, to_answer
from bank_filings_rag.router import NOT_FOUND, RouteResult

SOURCES = {
    "rbc": {"title": "RBC 2024 Annual Report", "pages": 2},
    "td": {"title": "TD Bank Group 2024 Annual Report", "pages": 1},
    "bmo": {"title": "BMO 2024 Annual Report to Shareholders", "pages": 1},
}
PAGES = {1: "CET1 ratio of 13.2%", 2: "Net income 16,240"}
ROUTES = {
    "cet1": RouteResult("verified", "13.2%", pages=[1], quote="CET1 ratio of 13.2%"),
    "income": RouteResult("unverified", "", pages=[2], hits=[{"page": 2, "text": "x" * 900}]),
    "weather": RouteResult(
        "abstain", NOT_FOUND, reason="low confidence", hits=[{"page": 2, "text": "Net income"}]
    ),
}


class ScriptedRouter:
    def route(self, question, k=5):
        return ROUTES[question]


@pytest.fixture
def asked():
    return []


@pytest.fixture
def server(asked):
    def get_router(bank):
        asked.append(bank)
        return ScriptedRouter()

    return build_server(SOURCES, get_router, lambda bank: PAGES)


def call(server, tool, **arguments):
    async def go():
        async with Client(server) as client:
            return await client.call_tool(tool, arguments)

    return asyncio.run(go())


def test_the_three_tools_are_listed_and_read_only(server):
    async def go():
        async with Client(server) as client:
            return (await client.list_tools()).tools, client.instructions

    tools, instructions = asyncio.run(go())
    assert {t.name for t in tools} == {"list_reports", "ask_report", "read_page"}
    assert all(t.annotations.read_only_hint and t.description for t in tools)
    assert "page number" in instructions


def test_a_verified_answer_comes_with_its_page_and_quote(server, asked):
    out = call(server, "ask_report", bank="rbc", question="cet1").structured_content
    assert (out["status"], out["answer"], out["pages"]) == ("verified", "13.2%", [1])
    assert out["quote"] == "CET1 ratio of 13.2%" and out["report"] == SOURCES["rbc"]["title"]
    assert out["excerpts"] == [] and asked == ["rbc"]


def test_an_unverified_answer_says_so_and_shows_short_excerpts(server):
    out = call(server, "ask_report", bank="td", question="income").structured_content
    assert (out["status"], out["answer"], out["pages"]) == ("unverified", "", [2])
    assert len(out["excerpts"][0]["text"]) == EXCERPT_CHARS
    assert out["note"] == NOTES["unverified"]


def test_not_found_gives_the_assistant_no_page_to_guess_from(server):
    out = call(server, "ask_report", bank="bmo", question="weather").structured_content
    assert (out["status"], out["answer"], out["pages"]) == ("not_found", NOT_FOUND, [])
    assert out["excerpts"] == [] and "don't guess" in out["note"]


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("ask_report", {"bank": "cibc", "question": "cet1"}),
        ("ask_report", {"bank": "rbc", "question": "  "}),
        ("read_page", {"bank": "rbc", "page": 3}),
    ],
)
def test_bad_requests_come_back_as_errors(server, asked, tool, arguments):
    assert call(server, tool, **arguments).is_error
    assert asked == []


def test_reports_and_pages_can_be_read(server):
    reports = call(server, "list_reports").structured_content["result"]
    assert [r["bank"] for r in reports] == ["rbc", "td", "bmo"]
    page = call(server, "read_page", bank="rbc", page=2).structured_content
    assert page["text"] == PAGES[2] and page["page"] == 2


def test_every_route_has_a_status_and_a_note():
    for result in ROUTES.values():
        assert to_answer(result, "t").note == NOTES[to_answer(result, "t").status]
