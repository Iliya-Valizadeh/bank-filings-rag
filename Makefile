# One command for each step. CI runs the same targets.
# Every target runs inside the uv environment, so no global installs are needed.

PKG := bank_filings_rag
RUN := uv run
DOCS := README.md CLAIMS.md CHANGELOG.md $(wildcard MODEL_CARD.md DATASHEET.md) docs

.PHONY: setup lint test eval demo check-docs verify-questions all

setup:
	uv sync

lint:
	$(RUN) ruff check .
	$(RUN) ruff format --check .
	$(RUN) mypy

test:
	$(RUN) pytest

eval:
	@test -f data/raw/rbc_2024.pdf || { \
		echo "Missing data/raw/rbc_2024.pdf. See data/README.md for how to get it."; \
		exit 1; \
	}
	$(RUN) --extra embed python -m eval.evaluate --pdf data/raw/rbc_2024.pdf
	$(RUN) python -m eval.summarize

verify-questions:
	$(RUN) python -m eval.sources fetch
	$(RUN) python -m eval.verified check

demo:
	$(RUN) python -m $(PKG).demo

check-docs:
	$(RUN) python tools/writing_style_check.py $(DOCS)
	$(RUN) python tools/claims_check.py $(DOCS)
	$(RUN) python tools/readability_check.py --glossary docs/glossary.md $(DOCS)
	$(RUN) python tools/links_check.py $(DOCS)
	$(RUN) python tools/readme_sections.py check README.md
	$(RUN) python tools/readme_sections.py repo-map README.md --check

all: setup lint test eval demo check-docs
