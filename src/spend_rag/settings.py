"""Configurazione senza effetti collaterali o connessioni al bootstrap."""

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path = Path("data")
    embedding_url: str = "http://embeddings:8080"
    embedding_model: str = "embeddinggemma-2"
    embedding_revision: str = "2188ac1deca4b77dffefd603c2776a9d76d9d74ec01841392982ebb840b09135"
    dimensions: int = 768
    enable_inference: bool = False

    @property
    def database(self) -> Path:
        return self.data_dir / "orders.sqlite3"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            data_dir=Path(os.environ.get("SPEND_DATA_DIR", "data")).resolve(),
            embedding_url=os.environ.get("EMBEDDING_BASE_URL", cls.embedding_url),
            embedding_model=os.environ.get("EMBEDDING_MODEL", cls.embedding_model),
            embedding_revision=os.environ.get("EMBEDDING_REVISION", cls.embedding_revision),
            dimensions=int(os.environ.get("EMBEDDING_DIMENSIONS", "768")),
            enable_inference=os.environ.get("ENABLE_INFERENCE", "false").lower() == "true",
        )
