"""Adattatore llama-server; costruirlo non apre connessioni e non carica modelli."""

import json
import math
import urllib.request
from collections.abc import Callable
from typing import Literal

Task = Literal["document", "query", "clustering", "classification"]
PREFIXES: dict[Task, str] = {
    "document": "title: none | text: ",
    "query": "task: search result | query: ",
    "clustering": "task: clustering | query: ",
    "classification": "task: classification | query: ",
}


class LlamaEmbeddings:
    def __init__(
        self,
        base_url: str = "http://embeddings:8080",
        dimensions: int = 768,
        model: str = "embeddinggemma-2",
        *,
        opener: Callable = urllib.request.urlopen,
        max_tokens: int = 2000,
    ):
        if dimensions not in (128, 256, 512, 768):
            raise ValueError("Dimensione MRL non supportata")
        self.base_url = base_url.rstrip("/")
        self.dimensions = dimensions
        self.model = model
        self.opener = opener
        if max_tokens < 1:
            raise ValueError("Budget token non valido")
        self.max_tokens = max_tokens

    def _validate_length(self, text: str) -> None:
        request = urllib.request.Request(
            self.base_url + "/tokenize",
            data=json.dumps({"content": text, "add_special": True}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.opener(request, timeout=30) as response:
            payload = json.load(response)
        tokens = payload.get("tokens") if isinstance(payload, dict) else None
        if not isinstance(tokens, list) or any(type(token) is not int for token in tokens):
            raise ValueError("Risposta tokenizer non valida")
        if len(tokens) > self.max_tokens:
            raise ValueError(
                f"Testo oltre il budget di {self.max_tokens} token: nessun troncamento eseguito"
            )

    def encode(self, texts: list[str], *, task: Task) -> list[list[float]]:
        if task not in PREFIXES:
            raise ValueError("Task embedding non supportato")
        if not texts:
            return []
        if any(not text.strip() for text in texts):
            raise ValueError("Testo embedding vuoto")
        vectors: list[list[float]] = []
        # Una riga alla volta: budget piccolo e ripartenza futura per riga.
        for text in texts:
            self._validate_length(PREFIXES[task] + text)
            request = urllib.request.Request(
                self.base_url + "/v1/embeddings",
                data=json.dumps(
                    {
                        "model": self.model,
                        "input": [PREFIXES[task] + text],
                        "encoding_format": "float",
                    }
                ).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.opener(request, timeout=60) as response:
                payload = json.load(response)
            items = payload.get("data", []) if isinstance(payload, dict) else []
            if (
                not isinstance(items, list)
                or len(items) != 1
                or not isinstance(items[0], dict)
                or items[0].get("index") != 0
            ):
                raise ValueError("Risposta embedding non valida")
            raw = items[0].get("embedding", [])
            if (
                not isinstance(raw, list)
                or len(raw) != 768
                or any(type(x) not in (float, int) or not math.isfinite(x) for x in raw)
            ):
                raise ValueError("Atteso vettore nativo finito di 768 dimensioni")
            vector = raw[: self.dimensions]
            norm = math.sqrt(sum(x * x for x in vector))
            if not math.isfinite(norm) or norm == 0:
                raise ValueError("Norma embedding non valida")
            vectors.append([x / norm for x in vector])
        return vectors
