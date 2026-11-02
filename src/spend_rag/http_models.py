"""Validazione delle richieste API; nessun percorso filesystem controllabile dal client."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CSVRequest(RequestModel):
    csv: str = Field(min_length=1, max_length=5_000_000)


class NodeRequest(RequestModel):
    id: str = Field(min_length=1, max_length=200)
    level: int = Field(ge=1, le=3)
    label: str = Field(min_length=1, max_length=500)
    parent_id: str | None = None
    description: str = Field(default="", max_length=10_000)


class TaxonomyRequest(RequestModel):
    version: str = Field(min_length=1, max_length=200)
    nodes: list[NodeRequest] = Field(min_length=1, max_length=5000)


class ManualNodeRequest(RequestModel):
    node: NodeRequest
    reviewer: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class DiscoverRequest(RequestModel):
    version: str
    min_l1_score: float = Field(default=0.7, ge=-1, le=1)
    min_l1_margin: float = Field(default=0.03, ge=0, le=2)
    min_cluster_size: int = Field(default=5, ge=2)
    l2_min_cluster_size: int | None = Field(default=None, ge=2)
    min_samples: int = Field(default=2, ge=1)
    seed: int = Field(default=42, ge=0)


class SearchRequest(RequestModel):
    query: str = Field(min_length=1, max_length=20_000)
    top_k: int = Field(default=5, ge=1, le=100)
    min_score: float = Field(default=0.7, ge=-1, le=1)


class ReviewRequest(RequestModel):
    order_id: str
    line_id: str
    taxonomy_version: str
    l1_id: str | None = None
    l2_id: str | None = None
    l3_id: str | None = None
    status: Literal["unassigned", "proposed", "approved", "rejected"]
    evidence: list[str] = Field(default_factory=list)
    reviewer: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    expected_revision: int = Field(ge=0)
