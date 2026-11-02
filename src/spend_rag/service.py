"""Servizi applicativi condivisi da CLI e API."""

import csv
import io
from dataclasses import asdict

from spend_rag.embeddings import LlamaEmbeddings
from spend_rag.repository import Repository
from spend_rag.settings import Settings
from spend_rag.vectors import DisabledEncoder, EmbeddingSpec, VectorCache


def build_cache(settings: Settings, repository: Repository) -> VectorCache:
    encoder = (
        LlamaEmbeddings(settings.embedding_url, settings.dimensions, settings.embedding_model)
        if settings.enable_inference
        else DisabledEncoder()
    )
    return VectorCache(
        repository,
        EmbeddingSpec(settings.embedding_model, settings.embedding_revision, settings.dimensions),
        encoder,
    )


def export_records(repository: Repository, run_id: str) -> list[dict]:
    run = repository.run(run_id)
    nodes = {node["id"]: node for node in run["nodes"]}
    lines = {(line.order_id, line.line_id): line for line in repository.lines()}
    records = []
    for item in run["assignments"]:
        assignment = item["assignment"]
        line = lines[(assignment["order_id"], assignment["line_id"])]
        record = {
            "order_id": line.order_id,
            "line_id": line.line_id,
            "taxonomy_version": assignment["taxonomy_version"],
            "run_id": run_id,
            "status": assignment["status"],
        }
        for level in range(1, 4):
            node_id = assignment[f"l{level}_id"]
            record[f"l{level}_id"] = node_id
            record[f"l{level}_label"] = nodes[node_id]["label"] if node_id else None
        record.update(
            {
                "l4_description": line.description,
                "source_ref": line.source_ref,
                "supplier": line.supplier,
                "amount": str(line.amount) if line.amount is not None else None,
                "currency": line.currency,
                "evidence": assignment["evidence"],
                "revision": item["revision"],
                "review": item.get("review"),
            }
        )
        records.append(record)
    return records


def export_csv(repository: Repository, run_id: str) -> str:
    from spend_rag.repository import serialize

    records = export_records(repository, run_id)
    if not records:
        raise ValueError("Run privo di assegnazioni")
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(records[0]))
    writer.writeheader()
    for record in records:
        writer.writerow(
            {
                **record,
                "evidence": serialize(record["evidence"]),
                "review": serialize(record["review"]),
            }
        )
    return stream.getvalue()


def line_dict(line) -> dict:
    return {**asdict(line), "amount": str(line.amount) if line.amount is not None else None}
