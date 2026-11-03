"""Cache float32 su SQLite e ricerca esatta, senza caricare librerie ML."""

import hashlib
import json
import math
import struct
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Protocol

from spend_rag.embeddings import PREFIXES, Task
from spend_rag.repository import Repository, connect, serialize, timestamp


class Encoder(Protocol):
    def encode(self, texts: list[str], *, task: Task) -> list[list[float]]: ...


class InferenceDisabledError(RuntimeError):
    pass


class IndexNotReadyError(ValueError):
    pass


class DisabledEncoder:
    def encode(self, texts: list[str], *, task: Task) -> list[list[float]]:
        raise InferenceDisabledError(
            "Embedding non in cache. Abilitare ENABLE_INFERENCE=true solo quando il server è pronto"
        )


@dataclass(frozen=True)
class EmbeddingSpec:
    model: str
    revision: str
    dimensions: int
    normalization: str = "l2-float32-v1"

    def __post_init__(self):
        if not self.model.strip() or not self.revision.strip() or self.dimensions < 1:
            raise ValueError("Manifest embedding non valido")


def normalize(vector: list[float], dimensions: int) -> list[float]:
    if len(vector) != dimensions or any(
        type(value) not in (int, float) or not math.isfinite(value) for value in vector
    ):
        raise ValueError("Dimensione o valori embedding non validi")
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0 or not math.isfinite(norm):
        raise ValueError("Norma embedding non valida")
    return [value / norm for value in vector]


def cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        raise ValueError("Spazi vettoriali incompatibili")
    return max(-1.0, min(1.0, sum(a * b for a, b in zip(left, right, strict=True))))


class VectorCache:
    def __init__(self, repository: Repository, spec: EmbeddingSpec, encoder: Encoder):
        self.repository = repository
        self.spec = spec
        self.encoder = encoder

    def manifest(self, text: str, task: Task) -> dict:
        return {
            **asdict(self.spec),
            "task": task,
            "prefix": PREFIXES[task],
            "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
        }

    def get(self, text: str, task: Task, *, compute: bool = True) -> list[float] | None:
        if not text.strip():
            raise ValueError("Testo embedding vuoto")
        manifest = serialize(self.manifest(text, task))
        key = hashlib.sha256(manifest.encode()).hexdigest()
        with connect(self.repository.path) as db:
            cached = self._read_cached(db, manifest, key)
            if cached is not None:
                return cached
            if not compute:
                return None
            vectors = self.encoder.encode([text], task=task)
            if len(vectors) != 1:
                raise ValueError("Numero embedding inatteso")
            vector = normalize(vectors[0], self.spec.dimensions)
            packed = struct.pack(f"<{self.spec.dimensions}f", *vector)
            # Ogni riga riuscita è un checkpoint, anche se il server fallisce in seguito.
            with db:
                db.execute(
                    "INSERT OR IGNORE INTO vector_cache VALUES (?,?,?,?,?)",
                    (key, manifest, self.spec.dimensions, packed, timestamp()),
                )
            return vector

    def _read_cached(self, db, manifest: str, key: str) -> list[float] | None:
        row = db.execute("SELECT * FROM vector_cache WHERE cache_key=?", (key,)).fetchone()
        if row is None:
            return None
        if row["manifest"] != manifest or row["dimensions"] != self.spec.dimensions:
            raise ValueError("Manifest cache incoerente")
        if len(row["vector"]) != self.spec.dimensions * 4:
            raise ValueError("Vettore cache corrotto")
        values = struct.unpack(f"<{self.spec.dimensions}f", row["vector"])
        return normalize(list(values), self.spec.dimensions)

    def _documents(self, lines):
        # Una connessione per scansione: niente migliaia di aperture SQLite per query.
        # Non mantiene un insieme di vettori in RAM né una transazione di scrittura.
        with connect(self.repository.path) as db:
            for line in lines:
                manifest = serialize(self.manifest(line.embedding_text, "document"))
                key = hashlib.sha256(manifest.encode()).hexdigest()
                yield line, self._read_cached(db, manifest, key)

    def index(self, task: Task = "document", progress: Callable | None = None) -> dict:
        lines = self.repository.lines()
        cached = 0
        for number, line in enumerate(lines, 1):
            if self.get(line.embedding_text, task, compute=False) is not None:
                cached += 1
            else:
                self.get(line.embedding_text, task)
            if progress is not None and (number % 100 == 0 or number == len(lines)):
                progress({"task": task, "processed": number, "total": len(lines), "cached": cached})
        return {"lines": len(lines), "cached": cached, "computed": len(lines) - cached}

    def coverage(self) -> dict:
        lines = self.repository.lines()
        indexed = sum(vector is not None for _, vector in self._documents(lines))
        return {
            "lines": len(lines),
            "indexed": indexed,
            "missing": len(lines) - indexed,
            "embedding": asdict(self.spec),
        }

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        min_score: float = -1.0,
        allowed_keys: set[tuple[str, str]] | None = None,
    ) -> list[dict]:
        if not query.strip() or not 1 <= top_k <= 100 or not -1 <= min_score <= 1:
            raise ValueError("Query o parametri di ricerca non validi")
        lines = self.repository.lines()
        if allowed_keys is not None:
            lines = [line for line in lines if (line.order_id, line.line_id) in allowed_keys]
        if not lines:
            return []
        vector = None
        hits = []
        for line, document in self._documents(lines):
            if document is None:
                raise IndexNotReadyError("Indice incompleto: eseguire index prima della ricerca")
            if vector is None:
                vector = self.get(query, "query")
            score = cosine(vector, document)
            if score >= min_score:
                hits.append(
                    {
                        "order_id": line.order_id,
                        "line_id": line.line_id,
                        "description": line.description,
                        "source_ref": line.source_ref,
                        "score": score,
                        "score_kind": "cosine_not_probability",
                    }
                )
            # Mantiene solo i candidati migliori; la memoria non cresce con i vettori del corpus.
            if len(hits) > 2 * top_k:
                hits = sorted(
                    hits, key=lambda hit: (-hit["score"], hit["order_id"], hit["line_id"])
                )[:top_k]
        return sorted(hits, key=lambda hit: (-hit["score"], hit["order_id"], hit["line_id"]))[
            :top_k
        ]


def evidence_answer(
    cache: VectorCache, question: str, top_k: int = 5, min_score: float = 0.7
) -> dict:
    """Risposta estrattiva: nessuna sintesi generativa inventata o LLM implicito."""
    hits = cache.search(question, top_k=top_k, min_score=min_score)
    citations = [{"id": f"S{index}", **hit} for index, hit in enumerate(hits, 1)]
    return {
        "mode": "extractive",
        "question": question,
        "abstained": not bool(hits),
        "answer": "\n".join(f"[{hit['id']}] {hit['description']}" for hit in citations)
        if hits
        else "Nessuna evidenza trovata sopra la soglia configurata.",
        "citations": citations,
        "context": json.dumps(citations, ensure_ascii=False),
        "note": "Estratti pertinenti; non una risposta sintetizzata. Soglia da calibrare.",
    }
