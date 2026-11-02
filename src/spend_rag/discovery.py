"""Proposte L1-L3 guidate dal corpus; nessuna approvazione automatica."""

import hashlib
import math
import re
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as package_version

from spend_rag.domain import Assignment, TaxonomyNode
from spend_rag.embeddings import PREFIXES
from spend_rag.repository import Repository, serialize
from spend_rag.vectors import VectorCache, cosine

STOPWORDS = set(
    "di del della delle dei da per con in su il lo la le gli un una e a "
    "the of for and to as from come presso mese anno servizio servizi".split()
)


@dataclass(frozen=True)
class DiscoveryConfig:
    min_l1_score: float = 0.7
    min_l1_margin: float = 0.03
    min_cluster_size: int = 5
    min_samples: int = 2
    seed: int = 42
    l2_min_cluster_size: int | None = None

    def __post_init__(self):
        if not -1 <= self.min_l1_score <= 1 or not 0 <= self.min_l1_margin <= 2:
            raise ValueError("Soglie L1 non valide")
        if self.min_cluster_size < 2 or self.min_samples < 1:
            raise ValueError("Parametri clustering non validi")
        if self.l2_min_cluster_size is not None and self.l2_min_cluster_size < 2:
            raise ValueError("Dimensione minima L2 non valida")


def density_clusters(vectors: list[list[float]], config: DiscoveryConfig) -> list[int]:
    if len(vectors) < 2 * config.min_cluster_size:
        return [-1] * len(vectors)
    try:
        import hdbscan
        import numpy as np
        import umap
    except ImportError as exc:
        raise RuntimeError(
            "Clustering richiede l'extra analytics; nessun fallback simulato"
        ) from exc
    reduced = umap.UMAP(
        n_neighbors=min(10, len(vectors) - 1),
        n_components=min(5, len(vectors) - 2),
        metric="cosine",
        min_dist=0.0,
        random_state=config.seed,
        n_jobs=1,
        init="random",  # Valido anche per piccoli gruppi senza eigensolver sovradimensionato.
    ).fit_transform(np.asarray(vectors, dtype=np.float32))
    labels = hdbscan.HDBSCAN(
        min_cluster_size=config.min_cluster_size,
        min_samples=config.min_samples,
        metric="euclidean",
        core_dist_n_jobs=1,
    ).fit_predict(reduced)
    return [int(label) for label in labels]


def terms(text: str) -> set[str]:
    return {word for word in re.findall(r"[^\W\d_]{3,}", text.lower()) if word not in STOPWORDS}


def cluster_label(texts: list[str], corpus: list[str]) -> str:
    local = Counter(word for text in texts for word in terms(text))
    global_counts = Counter(word for text in corpus for word in terms(text))
    ranked = sorted(
        local,
        key=lambda word: (
            -(local[word] * (1 + math.log((1 + len(corpus)) / (1 + global_counts[word])))),
            word,
        ),
    )
    return " / ".join(ranked[:3]) or "Gruppo da denominare"


def discover(
    repository: Repository,
    cache: VectorCache,
    version: str,
    config: DiscoveryConfig | None = None,
    clusterer: Callable = density_clusters,
) -> dict:
    config = config or DiscoveryConfig()
    baseline = repository.taxonomy(version)
    lines = repository.lines()
    if not lines:
        raise ValueError("Importare righe ordine prima della scoperta")
    known_l1 = repository.source_l1(version)
    needs_classification = any((line.order_id, line.line_id) not in known_l1 for line in lines)
    category_vectors = (
        [
            cache.get(f"{node.label}. {node.description}".strip(), "classification")
            for node in baseline
        ]
        if needs_classification
        else []
    )
    nodes = list(baseline)
    proposals = []
    groups = defaultdict(list)
    for index, line in enumerate(lines):
        source_l1 = known_l1.get((line.order_id, line.line_id))
        if source_l1 is not None:
            if source_l1 not in {node.id for node in baseline}:
                raise ValueError("L1 sorgente non presente nella baseline selezionata")
            proposals.append(
                {
                    "assignment": asdict(
                        Assignment(
                            line.order_id,
                            line.line_id,
                            version,
                            l1_id=source_l1,
                            status="proposed",
                            evidence=(line.source_ref,),
                        )
                    ),
                    "l1_score": None,
                    "l1_margin": None,
                    "candidates": [],
                    "l1_origin": "source_baseline_mapping",
                    "reason": "l1_from_source",
                }
            )
            groups[source_l1].append(index)
            continue
        vector = cache.get(line.embedding_text, "classification")
        ranking = sorted(
            [
                (cosine(vector, candidate), node.id)
                for candidate, node in zip(category_vectors, baseline, strict=True)
            ],
            key=lambda item: (-item[0], item[1]),
        )
        score, l1_id = ranking[0]
        margin = score - ranking[1][0] if len(ranking) > 1 else None
        accepted = score >= config.min_l1_score and (
            margin is None or margin >= config.min_l1_margin
        )
        assignment = Assignment(
            line.order_id,
            line.line_id,
            version,
            l1_id=l1_id if accepted else None,
            status="proposed" if accepted else "unassigned",
            evidence=(line.source_ref,),
        )
        proposals.append(
            {
                "assignment": asdict(assignment),
                "l1_score": score,
                "l1_margin": margin,
                "candidates": [
                    {"l1_id": node_id, "cosine": value} for value, node_id in ranking[:3]
                ],
                "reason": "l1_proposed" if accepted else "l1_ambiguous",
            }
        )
        if accepted:
            groups[l1_id].append(index)

    corpus = [line.embedding_text for line in lines]

    def split(indices: list[int], parent: str, level: int) -> dict[str, list[int]]:
        level_config = (
            replace(config, min_cluster_size=config.l2_min_cluster_size)
            if (level == 2 and config.l2_min_cluster_size is not None)
            else config
        )
        if len(indices) < 2 * level_config.min_cluster_size:
            for index in indices:
                proposals[index]["reason"] = f"l{level}_insufficient_samples"
            return {}
        vectors = [cache.get(corpus[index], "clustering") for index in indices]
        labels = clusterer(vectors, level_config)
        if len(labels) != len(indices) or any(
            type(label) is not int or label < -1 for label in labels
        ):
            raise ValueError("Output clustering non valido")
        buckets = defaultdict(list)
        for index, label in zip(indices, labels, strict=True):
            if label == -1:
                proposals[index]["reason"] = f"l{level}_outlier"
            else:
                buckets[label].append(index)
        result = {}
        for members in buckets.values():
            if len(members) < level_config.min_cluster_size:
                raise ValueError("Cluster più piccolo del minimo configurato")
            identity = serialize([parent, [(lines[i].order_id, lines[i].line_id) for i in members]])
            node_id = f"L{level}-" + hashlib.sha256(identity.encode()).hexdigest()[:16]
            label = cluster_label([corpus[i] for i in members], corpus)
            nodes.append(
                TaxonomyNode(node_id, level, label, parent, "Etichetta estrattiva da revisionare")
            )
            for index in members:
                proposals[index]["assignment"][f"l{level}_id"] = node_id
                proposals[index]["reason"] = "complete_proposal" if level == 3 else "l2_proposed"
            result[node_id] = members
        return result

    for l1_id, indices in groups.items():
        for l2_id, members in split(indices, l1_id, 2).items():
            split(members, l2_id, 3)
    versions = {}
    for package in ("numpy", "umap-learn", "hdbscan"):
        try:
            versions[package] = package_version(package)
        except PackageNotFoundError:
            versions[package] = None
    manifest = {
        "algorithm": "hierarchical-umap-hdbscan-extractive-labels-v2",
        "embedding": asdict(cache.spec),
        "embedding_prompts": PREFIXES,
        "analytics_versions": versions,
        "clusterer": f"{clusterer.__module__}.{clusterer.__qualname__}",
        "config": asdict(config),
        "corpus_sha256": hashlib.sha256(
            serialize(
                [
                    {
                        **asdict(line),
                        "amount": str(line.amount) if line.amount is not None else None,
                    }
                    for line in lines
                ]
            ).encode()
        ).hexdigest(),
        "thresholds_calibrated": False,
        "source_l1_preserved": len(known_l1),
        "auto_approved": 0,
        "summary": {
            "lines": len(lines),
            "l1_proposed": sum(item["assignment"]["l1_id"] is not None for item in proposals),
            "complete_paths": sum(item["assignment"]["l3_id"] is not None for item in proposals),
        },
        "l1_review_candidates": [
            {
                "order_id": item["assignment"]["order_id"],
                "line_id": item["assignment"]["line_id"],
                "candidates": item["candidates"],
            }
            for item in proposals
            if item["reason"] == "l1_ambiguous"
        ],
    }
    run_id = uuid.uuid4().hex
    repository.save_run(run_id, version, manifest, nodes, proposals)
    return repository.run(run_id)
