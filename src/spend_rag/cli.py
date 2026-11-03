"""CLI del prodotto; inferenza sempre esplicita attraverso ENABLE_INFERENCE."""

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

from spend_rag.catalogue import Catalogue
from spend_rag.catalogue import build as build_catalogue
from spend_rag.catalogue import propose as propose_catalogue
from spend_rag.discovery import DiscoveryConfig, discover
from spend_rag.domain import Assignment, TaxonomyNode
from spend_rag.ingestion import load_csv
from spend_rag.repository import Repository
from spend_rag.service import build_cache, export_csv, export_records
from spend_rag.settings import Settings
from spend_rag.source_bundle import import_bundle, source_reports
from spend_rag.storage import import_lines
from spend_rag.vectors import evidence_answer


def main() -> int:
    parser = argparse.ArgumentParser(description="Tassonomia acquisti L1-L4 e ricerca locale")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="Capacità, senza contattare servizi")
    command = commands.add_parser("index", help="Calcola i soli embedding mancanti")
    command.add_argument("--task", choices=("document", "clustering"), default="document")
    commands.add_parser("index-status", help="Copertura dell'indice senza inferenza")
    commands.add_parser("runs", help="Elenca le proposte persistite")
    commands.add_parser("taxonomies", help="Elenca versioni L1")
    commands.add_parser("catalogues", help="Elenca cataloghi navigabili")
    command = commands.add_parser(
        "build-catalogue", help="Crea proposta e indice da definizioni locali"
    )
    command.add_argument("path", type=Path)
    command.add_argument("--run-id", help="Usa un run esistente invece di generare una proposta")
    commands.add_parser(
        "import-sources", help="Importa il pacchetto XLSX e testo completo"
    ).add_argument("path", type=Path)
    commands.add_parser("source-report", help="Qualità e provenienza dei pacchetti importati")
    command = commands.add_parser("provenance", help="Celle originali e provenienza della riga")
    command.add_argument("order_id")
    command.add_argument("line_id")
    for name in ("validate-csv", "import-csv", "import-taxonomy"):
        commands.add_parser(name).add_argument("path", type=Path)
    for name in ("search", "answer"):
        command = commands.add_parser(name)
        command.add_argument("query")
        command.add_argument("--top-k", type=int, default=5)
        command.add_argument("--min-score", type=float, default=0.7)
    command = commands.add_parser("discover")
    command.add_argument("version")
    command.add_argument("--min-l1-score", type=float, default=0.7)
    command.add_argument("--min-l1-margin", type=float, default=0.03)
    command.add_argument("--min-cluster-size", type=int, default=5)
    command.add_argument("--l2-min-cluster-size", type=int)
    command.add_argument("--min-samples", type=int, default=2)
    command.add_argument("--seed", type=int, default=42)
    for name in ("show-run", "export", "audit", "review", "add-node"):
        command = commands.add_parser(name)
        command.add_argument("run_id")
        if name == "export":
            command.add_argument("--format", choices=("json", "csv"), default="json")
            command.add_argument("--output", type=Path)
        if name in ("review", "add-node"):
            command.add_argument("path", type=Path, help="File JSON con i dati della revisione")
    for command in commands.choices.values():
        command.add_argument(
            "--db", type=Path, help="Database SQLite; default SPEND_DATA_DIR/orders.sqlite3"
        )
    args = parser.parse_args()
    try:
        settings = Settings.from_env()
        repository = Repository(args.db or settings.database)
        if args.db:
            settings = replace(settings, data_dir=args.db.parent)
        cache = build_cache(settings, repository)
        if args.command == "doctor":
            result = {
                "stage": "implementation",
                "inference_started": False,
                "inference_enabled": settings.enable_inference,
                "implemented": [
                    "csv_import",
                    "xlsx_source_bundle",
                    "l1_versions",
                    "vector_cache",
                    "semantic_search",
                    "hierarchical_discovery",
                    "review_audit",
                    "export",
                    "extractive_answers",
                ],
                "pending": [
                    "pdf_docx_extraction",
                    "generative_answers",
                    "semantic_quality_evaluation",
                ],
            }
        elif args.command in ("validate-csv", "import-csv"):
            lines = load_csv(args.path)
            result = {"lines": len(lines), "orders": len({line.order_id for line in lines})}
            if args.command == "import-csv":
                result["inserted"] = import_lines(repository.path, lines)
        elif args.command == "import-taxonomy":
            payload = json.loads(args.path.read_text(encoding="utf-8"))
            result = {
                "created": repository.save_taxonomy(
                    payload["version"], [TaxonomyNode(**node) for node in payload["nodes"]]
                )
            }
        elif args.command == "taxonomies":
            result = repository.versions()
        elif args.command == "catalogues":
            result = Catalogue(repository).list()
        elif args.command == "build-catalogue":
            definition = json.loads(args.path.read_text(encoding="utf-8"))
            run_id = args.run_id or propose_catalogue(repository, definition)
            result = build_catalogue(repository, run_id, definition)
        elif args.command == "import-sources":
            result = import_bundle(args.path, repository.path)
        elif args.command == "source-report":
            result = source_reports(repository.path)
        elif args.command == "provenance":
            result = repository.provenance(args.order_id, args.line_id)
        elif args.command == "index":
            result = cache.index(
                args.task, lambda progress: print(json.dumps(progress), file=sys.stderr, flush=True)
            )
        elif args.command == "index-status":
            result = cache.coverage()
        elif args.command == "search":
            result = cache.search(args.query, top_k=args.top_k, min_score=args.min_score)
        elif args.command == "answer":
            result = evidence_answer(cache, args.query, args.top_k, args.min_score)
        elif args.command == "discover":
            result = discover(
                repository,
                cache,
                args.version,
                DiscoveryConfig(
                    args.min_l1_score,
                    args.min_l1_margin,
                    args.min_cluster_size,
                    args.min_samples,
                    args.seed,
                    args.l2_min_cluster_size,
                ),
            )
        elif args.command == "runs":
            result = repository.runs()
        elif args.command == "show-run":
            result = repository.run(args.run_id)
        elif args.command == "audit":
            result = repository.audit(args.run_id)
        elif args.command == "add-node":
            payload = json.loads(args.path.read_text(encoding="utf-8"))
            repository.add_node(
                args.run_id, TaxonomyNode(**payload["node"]), payload["reviewer"], payload["reason"]
            )
            result = {"id": payload["node"]["id"]}
        elif args.command == "review":
            payload = json.loads(args.path.read_text(encoding="utf-8"))
            result = {
                "revision": repository.review(
                    args.run_id,
                    Assignment(**payload["assignment"]),
                    payload["reviewer"],
                    payload["reason"],
                    payload["expected_revision"],
                )
            }
        else:
            output = (
                export_csv(repository, args.run_id)
                if args.format == "csv"
                else json.dumps(
                    export_records(repository, args.run_id), ensure_ascii=False, indent=2
                )
                + "\n"
            )
            if args.output:
                # Non sovrascrivere accidentalmente dati o export precedenti.
                with args.output.open("x", encoding="utf-8", newline="") as stream:
                    stream.write(output)
            else:
                print(output, end="")
            return 0
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (ValueError, OSError, RuntimeError, TypeError, KeyError) as exc:
        print(f"Errore: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
