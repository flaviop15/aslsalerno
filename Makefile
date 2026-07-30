# Il progetto Python vive sotto Desktop/repo/backend: i target ci entrano da soli.
BACKEND := Desktop/repo/backend

# Controlli limitati al codice annotato. Il resto del backend è preesistente e
# non ancora sistemato: allargare qui senza sistemarlo prima farebbe solo rumore.
CHECKED := src/ingestion tests

.PHONY: help install format lint typecheck test check pre-commit-install clean

help:  ## Elenca i target disponibili
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  %-20s %s\n", $$1, $$2}'

install:  ## Installa le dipendenze, gruppo dev compreso
	cd $(BACKEND) && uv sync --all-groups

format:  ## Formatta e sistema gli import
	cd $(BACKEND) && uv run ruff format $(CHECKED) && uv run ruff check --fix $(CHECKED)

lint:  ## Analisi statica
	cd $(BACKEND) && uv run ruff check $(CHECKED)

typecheck:  ## Controllo dei tipi (mypy strict su src/ingestion)
	cd $(BACKEND) && uv run mypy

test:  ## Suite di test
	cd $(BACKEND) && uv run pytest

check: lint typecheck test  ## Tutto quanto sopra: da far passare prima di ogni push

pre-commit-install:  ## Installa gli hook di pre-commit
	cd $(BACKEND) && uv run --with pre-commit pre-commit install

clean:  ## Rimuove cache e artefatti
	find . -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
	rm -rf $(BACKEND)/.pytest_cache $(BACKEND)/.mypy_cache $(BACKEND)/.ruff_cache
