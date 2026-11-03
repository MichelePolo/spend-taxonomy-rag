"""API locale: import, scoperta, revisione ed export. Nessuna inferenza al bootstrap."""

import threading
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from spend_rag import __version__
from spend_rag.catalogue import Catalogue
from spend_rag.discovery import DiscoveryConfig, discover
from spend_rag.domain import Assignment, TaxonomyNode
from spend_rag.http_models import (
    CSVRequest,
    DiscoverRequest,
    ManualNodeRequest,
    ReviewRequest,
    SearchRequest,
    TaxonomyRequest,
)
from spend_rag.ingestion import parse_csv
from spend_rag.repository import ConflictError, NotFoundError, Repository
from spend_rag.service import build_cache, export_csv, export_records, line_dict
from spend_rag.settings import Settings
from spend_rag.source_bundle import source_reports
from spend_rag.storage import import_lines
from spend_rag.vectors import VectorCache, evidence_answer


def create_app(settings: Settings | None = None, cache: VectorCache | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    repository = Repository(settings.database)
    cache = cache or build_cache(settings, repository)
    app = FastAPI(title="Spend Taxonomy RAG", version=__version__)
    catalogue = Catalogue(repository)
    static = Path(__file__).parent / "static"
    app.mount("/static", StaticFiles(directory=static), name="static")
    lock = threading.Lock()

    @contextmanager
    def exclusive_job():
        if not lock.acquire(blocking=False):
            raise ConflictError("Un job di indicizzazione o scoperta è già in corso")
        try:
            yield
        finally:
            lock.release()

    @app.exception_handler(ValueError)
    async def invalid_request(request, exc):
        status = (
            404
            if isinstance(exc, NotFoundError)
            else (409 if isinstance(exc, ConflictError) else 422)
        )
        return JSONResponse(status_code=status, content={"detail": str(exc)})

    @app.exception_handler(RuntimeError)
    async def unavailable(request, exc):
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @app.exception_handler(OSError)
    async def io_failure(request, exc):
        # I messaggi del backend possono includere percorsi o dati: non esporli via HTTP.
        return JSONResponse(
            status_code=503, content={"detail": "Servizio o storage non disponibile"}
        )

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "stage": "implementation",
            "inference_loaded": False,
            "inference_enabled": settings.enable_inference,
        }

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(
            static / "index.html",
            headers={
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; "
                "style-src 'self'; object-src 'none'; frame-ancestors 'none'",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.get("/catalogues")
    def catalogues():
        return catalogue.list()

    @app.get("/catalogues/{catalogue_id}")
    def catalogue_info(catalogue_id: str):
        return catalogue.info(catalogue_id)

    @app.get("/catalogues/{catalogue_id}/search")
    def catalogue_search(
        catalogue_id: str,
        q: str = Query("", max_length=2000),
        l1_id: str | None = None,
        l2_id: str | None = None,
        l3_id: str | None = None,
        entity_id: str | None = None,
        offset: int = Query(0, ge=0),
        limit: int = Query(25, ge=1, le=200),
    ):
        return catalogue.search(
            catalogue_id,
            q,
            l1_id=l1_id,
            l2_id=l2_id,
            l3_id=l3_id,
            entity_id=entity_id,
            offset=offset,
            limit=limit,
        )

    @app.get("/catalogues/{catalogue_id}/possible")
    def catalogue_possible(
        catalogue_id: str,
        q: str = Query(min_length=1, max_length=2000),
        l1_id: str | None = None,
        l2_id: str | None = None,
        l3_id: str | None = None,
        entity_id: str | None = None,
        limit: int = Query(10, ge=1, le=100),
    ):
        return catalogue.possible(
            catalogue_id,
            q,
            cache,
            l1_id=l1_id,
            l2_id=l2_id,
            l3_id=l3_id,
            entity_id=entity_id,
            limit=limit,
        )

    @app.get("/capabilities")
    def capabilities() -> dict:
        return {
            "catalogue_navigation": "available_after_build_catalogue",
            "catalogue_text_search": "sqlite_fts5_without_inference",
            "csv_import": "available",
            "xlsx_source_bundle": "via_cli_import_sources",
            "taxonomy_generation": "requires_embeddings_and_analytics",
            "semantic_search": "requires_index",
            "rag": "extractive",
            "generative_answers": "not_configured",
            "background_jobs": False,
        }

    @app.post("/imports/preview")
    def preview(request: CSVRequest) -> dict:
        lines = parse_csv(request.csv)
        return {
            "lines": len(lines),
            "orders": len({line.order_id for line in lines}),
            "preview": [line_dict(line) for line in lines[:10]],
        }

    @app.post("/imports/csv")
    def ingest(request: CSVRequest) -> dict:
        lines = parse_csv(request.csv)
        return {"lines": len(lines), "inserted": import_lines(repository.path, lines)}

    @app.get("/orders")
    def orders(offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=1000)) -> dict:
        lines = repository.lines()
        return {
            "total": len(lines),
            "items": [line_dict(line) for line in lines[offset : offset + limit]],
        }

    @app.get("/sources/reports")
    def reports() -> list[dict]:
        return source_reports(repository.path)

    @app.get("/sources/provenance")
    def provenance(order_id: str, line_id: str) -> dict:
        return repository.provenance(order_id, line_id)

    @app.post("/taxonomies")
    def taxonomy(request: TaxonomyRequest) -> dict:
        created = repository.save_taxonomy(
            request.version, [TaxonomyNode(**node.model_dump()) for node in request.nodes]
        )
        return {"version": request.version, "created": created}

    @app.get("/taxonomies")
    def taxonomies() -> list[dict]:
        return repository.versions()

    @app.get("/taxonomies/{version}")
    def get_taxonomy(version: str) -> dict:
        return {
            "version": version,
            "nodes": [asdict(node) for node in repository.taxonomy(version)],
        }

    @app.get("/index")
    def coverage() -> dict:
        return cache.coverage()

    @app.post("/index")
    def index() -> dict:
        with exclusive_job():
            return cache.index()

    @app.post("/search")
    def search(request: SearchRequest) -> dict:
        return {
            "hits": cache.search(request.query, top_k=request.top_k, min_score=request.min_score)
        }

    @app.post("/answers")
    def answer(request: SearchRequest) -> dict:
        return evidence_answer(cache, request.query, request.top_k, request.min_score)

    @app.post("/runs")
    def run(request: DiscoverRequest) -> dict:
        with exclusive_job():
            return discover(
                repository,
                cache,
                request.version,
                DiscoveryConfig(**request.model_dump(exclude={"version"})),
            )

    @app.get("/runs")
    def runs() -> list[dict]:
        return repository.runs()

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> dict:
        return repository.run(run_id)

    @app.post("/runs/{run_id}/nodes")
    def node(run_id: str, request: ManualNodeRequest) -> dict:
        repository.add_node(
            run_id, TaxonomyNode(**request.node.model_dump()), request.reviewer, request.reason
        )
        return {"id": request.node.id}

    @app.post("/runs/{run_id}/reviews")
    def review(run_id: str, request: ReviewRequest) -> dict:
        assignment = Assignment(
            **request.model_dump(exclude={"reviewer", "reason", "expected_revision"})
        )
        revision = repository.review(
            run_id, assignment, request.reviewer, request.reason, request.expected_revision
        )
        return {"revision": revision}

    @app.get("/runs/{run_id}/audit")
    def audit(run_id: str) -> list[dict]:
        return repository.audit(run_id)

    @app.get("/runs/{run_id}/export")
    def export(run_id: str, format: str = Query("json", pattern="^(json|csv)$")):
        if format == "json":
            return export_records(repository, run_id)
        return Response(
            export_csv(repository, run_id),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="taxonomy.csv"'},
        )

    return app


app = create_app()
