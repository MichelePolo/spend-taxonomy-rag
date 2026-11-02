"""Double espliciti dei servizi esterni, esclusivamente per test di integrazione logica."""

from pathlib import Path

from spend_rag.domain import OrderLine, TaxonomyNode
from spend_rag.repository import Repository
from spend_rag.storage import import_lines
from spend_rag.vectors import EmbeddingSpec, VectorCache


class TestEncoder:
    def __init__(self):
        self.calls = []
        self.fail_after = None

    def encode(self, texts, *, task):
        if self.fail_after is not None and len(self.calls) >= self.fail_after:
            raise ConnectionError("server spento durante il batch")
        self.calls.append((texts, task))
        result = []
        for text in texts:
            text = text.lower()
            result.append(
                [0.0, 1.0, 0.0]
                if "hardware" in text or "server" in text
                else (
                    [1.0, 0.0, 0.0] if "software" in text or "licenza" in text else [1.0, 1.0, 0.0]
                )
            )
        return result


def setup_repository(path: Path, count: int = 16):
    repository = Repository(path)
    lines = [
        OrderLine(
            f"PO-{index:03}",
            "01",
            f"  Licenza sviluppo\n gruppo {index}  ",
            f"demo://orders/{index}#line=01",
        )
        for index in range(count)
    ]
    import_lines(path, lines)
    repository.save_taxonomy(
        "company-v1",
        [
            TaxonomyNode("SW", 1, "Software", description="Licenze e sviluppo"),
            TaxonomyNode("HW", 1, "Hardware", description="Server e apparati"),
        ],
    )
    encoder = TestEncoder()
    cache = VectorCache(repository, EmbeddingSpec("test-only", "test-revision", 3), encoder)
    return repository, cache, encoder


def split_in_half(vectors, config):
    half = len(vectors) // 2
    return [0] * half + [1] * (len(vectors) - half)
