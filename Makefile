.DEFAULT_GOAL := help
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
export PYTHONPATH := src
export PYTHONDONTWRITEBYTECODE := 1
export OMP_NUM_THREADS := 1
export OPENBLAS_NUM_THREADS := 1
export NUMBA_NUM_THREADS := 1

.PHONY: help test check demo doctor
help:
	@echo "make check   Test offline e validazione Compose; nessun container o modello"
	@echo "make demo    Valida solo il CSV sintetico"
	@echo "make doctor  Mostra lo stato dello scaffold senza rete"
test:
	$(PYTHON) -m unittest discover -s tests -v
check: test
	docker compose --profile dev --profile test --profile inference config --quiet
	docker compose -f compose.yaml -f compose.host-embeddings.yaml --profile inference config --quiet
	docker compose -f compose.yaml -f compose.local-data.yaml --profile dev config --quiet
demo:
	$(PYTHON) -m spend_rag.cli validate-csv fixtures/orders.synthetic.csv
doctor:
	$(PYTHON) -m spend_rag.cli doctor
