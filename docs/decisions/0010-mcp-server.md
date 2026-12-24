# 0010: An MCP server with a status on every answer

Date: 2026-12-24. Status: accepted.

## Context

People ask questions in the assistant they already use, not in a new command line. An
assistant that reads a wrong page can still sound sure. So the server also has to
pass on how far each answer can be trusted.

## Decision

1. The server uses the official Python library for [MCP](../glossary.md#mcp) and has three
   tools that only read: list the reports, ask one, and read a page.
2. Each answer carries a status, the pages and a short note. "Not found" comes back with no
   pages, so the assistant has nothing to guess from.
3. The router is passed in to the server. The tests call it through a real client with a
   scripted router, so they run in CI with no models.
4. The models load before the server starts. The first question is then quick, and the
   start takes about half a minute.
5. A question with the same words as a checked one now skips the meaning check. The real
   run showed why: the model scored a question against itself just under the limit, so a
   checked question came back unverified.

## Consequences

The published test results do not change. The scoring code does not use the shortcut in
point 5, and no test question has the same words as a checked question it was tested
against. Two practice questions do. They were made by changing one word of a checked
question, and that turned them into another checked question.

I have run the server with a small script, not with many people or many assistants. An
assistant can still ignore the note, so a person should open the page.
