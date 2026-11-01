"""Scheletro API: nessun job, modello o connessione al bootstrap."""

from fastapi import FastAPI

from spend_rag import __version__

app = FastAPI(title="Spend Taxonomy RAG", version=__version__)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "stage": "workspace", "inference_loaded": False}


@app.get("/capabilities")
def capabilities() -> dict:
    return {
        "csv_import": "cli",
        "taxonomy_generation": "planned",
        "semantic_search": "planned",
        "rag": "planned",
    }
