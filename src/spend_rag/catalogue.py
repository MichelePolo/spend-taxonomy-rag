"""Cataloghi locali versionati: entità, evidenze e ricerca testuale su tutti i livelli."""

import hashlib
import json
import re
import unicodedata
from collections import Counter
from dataclasses import asdict
from difflib import SequenceMatcher

from spend_rag.domain import Assignment, TaxonomyNode, validate_taxonomy
from spend_rag.repository import NotFoundError, Repository, connect, serialize, timestamp

UNASSIGNED = "__unassigned__"
QUERY_STOP = set(
    "di del della delle dei da per con in su il lo la le gli un una e a the of for and".split()
)


def normalized(text: str) -> str:
    text = "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c)
    )
    return " ".join(re.findall(r"[^\W_]+", text))


def contains(text: str, phrase: str) -> bool:
    return f" {normalized(phrase)} " in f" {text} "


def digest(value) -> str:
    return hashlib.sha256(serialize(value).encode()).hexdigest()


def propose(repository: Repository, definition: dict) -> str:
    """Regole dichiarate nel file di proposta; nessuna categoria aziendale nel codice."""
    validate_entities(definition.get("entities", []))
    baseline = repository.taxonomy(definition["baseline_version"])
    known = repository.source_l1(definition["baseline_version"])
    families = definition["families"]
    nodes = list(baseline)
    labels = set()
    for family in families:
        for level, node, parent in [
            (2, family, family["parent_id"]),
            *[(3, child, family["id"]) for child in family.get("children", [])],
        ]:
            key = (parent, normalized(node["label"]))
            if key in labels:
                raise ValueError("Etichette sorelle duplicate nella proposta")
            labels.add(key)
            if not node.get("description", "").strip() or not node.get("terms"):
                raise ValueError("Definizioni e termini di evidenza obbligatori")
            nodes.append(
                TaxonomyNode(node["id"], level, node["label"], parent, node["description"])
            )
    validate_taxonomy(nodes)
    lines = repository.lines()
    proposals = []
    for line in lines:
        text = normalized(line.description)
        l1 = known.get((line.order_id, line.line_id))
        candidates = []
        for family in families:
            if family["parent_id"] != l1:
                continue
            matches = [term for term in family["terms"] if contains(text, term)]
            if not matches or any(contains(text, term) for term in family.get("exclude", [])):
                continue
            children = []
            for child in family.get("children", []):
                evidence = [term for term in child["terms"] if contains(text, term)]
                if evidence and not any(contains(text, t) for t in child.get("exclude", [])):
                    children.append({"l3_id": child["id"], "terms": evidence})
            candidates.append({"l2_id": family["id"], "terms": matches, "children": children})
        # Co-occorrenze non sono automaticamente una gerarchia: resta una scelta da revisionare.
        selected = candidates[0] if len(candidates) == 1 else None
        l2 = selected["l2_id"] if selected else None
        l3 = (
            selected["children"][0]["l3_id"]
            if selected and len(selected["children"]) == 1
            else None
        )
        proposals.append(
            {
                "assignment": asdict(
                    Assignment(
                        line.order_id,
                        line.line_id,
                        definition["baseline_version"],
                        l1,
                        l2,
                        l3,
                        "proposed" if l1 else "unassigned",
                        (line.source_ref,),
                    )
                ),
                "reason": "complete_proposal"
                if l3
                else (
                    "multiple_activity_candidates" if len(candidates) > 1 else "partial_proposal"
                ),
                "candidate_paths": candidates,
                "assignment_method": "explicit_corpus_terms_not_probability",
            }
        )
    manifest = {
        "algorithm": "corpus-concept-proposal-v1",
        "definition_sha256": digest(definition),
        "origin": definition.get("origin", "local_proposal"),
        "auto_approved": 0,
        "corpus_sha256": digest(
            [(line.order_id, line.line_id, line.description) for line in lines]
        ),
        "summary": {
            "lines": len(lines),
            "l1_proposed": sum(p["assignment"]["l1_id"] is not None for p in proposals),
            "complete_paths": sum(p["assignment"]["l3_id"] is not None for p in proposals),
        },
    }
    run_id = "concept-" + digest(manifest)[:24]
    if any(run["id"] == run_id for run in repository.runs()):
        return run_id
    repository.save_run(run_id, definition["baseline_version"], manifest, nodes, proposals)
    return run_id


def validate_entities(entities: list[dict]) -> dict:
    ids = {entity["id"] for entity in entities}
    if len(ids) != len(entities):
        raise ValueError("ID entità duplicati")
    aliases = {}
    for entity in entities:
        if not entity["label"].strip() or entity.get("kind") not in {
            "product",
            "technology",
            "platform",
            "family",
        }:
            raise ValueError("Entità non valida")
        if entity.get("parent_id") and entity["parent_id"] not in ids:
            raise ValueError("Famiglia entità inesistente")
        for alias in [entity["label"], *entity.get("aliases", []), *entity.get("references", [])]:
            key = normalized(alias)
            if len(key.replace(" ", "")) < 3:
                raise ValueError("Alias troppo corto o ambiguo")
            if key in aliases and aliases[key] != entity["id"]:
                raise ValueError("Alias condiviso da entità diverse")
            aliases[key] = entity["id"]
    by_id = {e["id"]: e for e in entities}
    for entity in entities:
        seen = {entity["id"]}
        parent = entity.get("parent_id")
        while parent:
            if parent in seen:
                raise ValueError("Ciclo tra famiglie entità")
            seen.add(parent)
            parent = by_id[parent].get("parent_id")
    return aliases


def build(repository: Repository, run_id: str, definition: dict) -> dict:
    run = repository.run(run_id)
    if definition["baseline_version"] != run["baseline_version"]:
        raise ValueError("Baseline della definizione diversa dal run")
    nodes = {node["id"]: node for node in run["nodes"]}
    entities = definition.get("entities", [])
    aliases = validate_entities(entities)
    entity_map = {e["id"]: e for e in entities}
    references = {normalized(term) for e in entities for term in e.get("references", [])}
    node_metadata = {
        n["id"]: n
        for family in definition.get("families", [])
        for n in [family, *family.get("children", [])]
    }
    algorithm = "catalogue-fts-v3"
    identity = digest({"run": run, "definition": definition, "algorithm": algorithm})
    catalogue_id = "catalog-" + identity[:24]
    lines = {(line.order_id, line.line_id): line for line in repository.lines()}
    counts = Counter()
    with connect(repository.path) as db, db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute(
            "SELECT manifest FROM catalogues WHERE id=?", (catalogue_id,)
        ).fetchone()
        if previous:
            return json.loads(previous[0])
        db.execute(
            "INSERT INTO catalogues VALUES (?,?,?,?,?)",
            (
                catalogue_id,
                run_id,
                serialize({**definition, "_nodes": run["nodes"]}),
                "{}",
                timestamp(),
            ),
        )
        for entity in entities:
            db.execute(
                "INSERT INTO catalog_entities VALUES (?,?,?)",
                (catalogue_id, entity["id"], serialize(entity)),
            )
        for item in run["assignments"]:
            assignment = item["assignment"]
            line = lines[assignment["order_id"], assignment["line_id"]]
            text = normalized(line.description)
            mentions = {}
            for alias, entity_id in aliases.items():
                if contains(text, alias):
                    mentions.setdefault(
                        entity_id,
                        {
                            "alias": alias,
                            "field": "original_l4",
                            "source_ref": line.source_ref,
                            "relation": "technical_reference"
                            if alias in references
                            else "literal_mention",
                        },
                    )
            for entity_id, evidence in list(mentions.items()):
                parent = entity_map[entity_id].get("parent_id")
                while parent:
                    mentions.setdefault(
                        parent, {**evidence, "relation": "family_of_mentioned_variant"}
                    )
                    parent = entity_map[parent].get("parent_id")
            path = [
                nodes[assignment[f"l{level}_id"]]
                for level in (1, 2, 3)
                if assignment[f"l{level}_id"]
            ]
            taxonomy_text = []
            links = {node["id"]: "primary" for node in path}
            candidates = [] if item.get("review") else item.get("candidate_paths", [])
            for candidate in candidates:
                links.setdefault(candidate["l2_id"], "candidate")
                for child in candidate["children"]:
                    links.setdefault(child["l3_id"], "candidate")
            for node_id in links:
                node = nodes[node_id]
                taxonomy_text.extend(
                    [
                        node["label"],
                        node.get("description", ""),
                        *node_metadata.get(node["id"], {}).get("aliases", []),
                    ]
                )
            # Anche i percorsi alternativi sono ricercabili, con stato ed evidenze espliciti.
            payload = {
                "order_id": line.order_id,
                "line_id": line.line_id,
                "description": line.description,
                "source_ref": line.source_ref,
                "supplier": line.supplier,
                "path": path,
                "assignment": assignment,
                "revision": item["revision"],
                "candidate_paths": candidates,
                "review": item.get("review"),
                "category_links": [
                    {**nodes[key], "relation": value} for key, value in links.items()
                ],
                "entities": [
                    {**entity_map[e], "evidence": evidence} for e, evidence in mentions.items()
                ],
            }
            cursor = db.execute(
                "INSERT INTO catalog_documents"
                "(catalogue_id,order_id,line_id,l1_id,l2_id,l3_id,payload) "
                "VALUES (?,?,?,?,?,?,?)",
                (
                    catalogue_id,
                    line.order_id,
                    line.line_id,
                    assignment["l1_id"],
                    assignment["l2_id"],
                    assignment["l3_id"],
                    serialize(payload),
                ),
            )
            row_id = cursor.lastrowid
            db.executemany(
                "INSERT INTO catalog_node_links VALUES (?,?,?,?,?)",
                [
                    (row_id, key, nodes[key]["level"], value, nodes[key]["parent_id"])
                    for key, value in links.items()
                ],
            )
            db.executemany(
                "INSERT INTO catalog_mentions VALUES (?,?,?)",
                [(row_id, e, serialize(v)) for e, v in mentions.items()],
            )
            entity_text = " ".join(
                term
                for e in mentions
                for term in [entity_map[e]["label"], *entity_map[e].get("aliases", [])]
            )
            db.execute(
                "INSERT INTO catalog_fts(rowid,original,taxonomy,entities,supplier,identifiers) "
                "VALUES (?,?,?,?,?,?)",
                (
                    row_id,
                    text,
                    normalized(" ".join(taxonomy_text)),
                    normalized(entity_text),
                    normalized(line.supplier),
                    normalized(line.order_id + " " + line.line_id),
                ),
            )
            counts.update(
                {
                    "rows": 1,
                    "complete": int(assignment["l3_id"] is not None),
                    "with_entity": int(bool(mentions)),
                }
            )
        manifest = {
            "id": catalogue_id,
            "run_id": run_id,
            "algorithm": algorithm,
            "definition_sha256": digest(definition),
            "counts": dict(counts),
            "entities": len(entities),
            "status": "proposed",
            "notes": "Le entità sono menzioni nel testo, non attestazioni di licenze acquistate.",
        }
        db.execute(
            "UPDATE catalogues SET manifest=? WHERE id=?", (serialize(manifest), catalogue_id)
        )
    return manifest


class Catalogue:
    def __init__(self, repository: Repository):
        self.repository = repository

    def list(self) -> list[dict]:
        with connect(self.repository.path) as db:
            return [
                {**json.loads(row["manifest"]), "created_at": row["created_at"]}
                for row in db.execute("SELECT * FROM catalogues ORDER BY created_at DESC,id")
            ]

    def info(self, catalogue_id: str) -> dict:
        with connect(self.repository.path) as db:
            row = db.execute("SELECT * FROM catalogues WHERE id=?", (catalogue_id,)).fetchone()
        if row is None:
            raise NotFoundError("Catalogo inesistente")
        definition = json.loads(row["definition"])
        metadata = {
            n["id"]: n for f in definition.get("families", []) for n in [f, *f.get("children", [])]
        }
        return {
            **json.loads(row["manifest"]),
            "nodes": [
                {**n, "aliases": metadata.get(n["id"], {}).get("aliases", [])}
                for n in definition["_nodes"]
            ],
            "entities": definition.get("entities", []),
        }

    def _where(self, catalogue_id, query, l1_id, l2_id, l3_id, entity_id):
        conditions = ["d.catalogue_id=?"]
        params = [catalogue_id]
        for column, value in [("l1_id", l1_id), ("l2_id", l2_id), ("l3_id", l3_id)]:
            if value == UNASSIGNED:
                parent = l1_id if column == "l2_id" else l2_id if column == "l3_id" else None
                parent_scope = " AND n.parent_id=?" if parent and parent != UNASSIGNED else ""
                conditions.append(
                    "NOT EXISTS (SELECT 1 FROM catalog_node_links n "
                    "WHERE n.document_id=d.id AND n.level=?" + parent_scope + ")"
                )
                params.append(int(column[1]))
                if parent_scope:
                    params.append(parent)
            elif value:
                conditions.append(
                    "EXISTS (SELECT 1 FROM catalog_node_links n "
                    "WHERE n.document_id=d.id AND n.node_id=?)"
                )
                params.append(value)
        if entity_id:
            conditions.append(
                "EXISTS (SELECT 1 FROM catalog_mentions m "
                "WHERE m.document_id=d.id AND m.entity_id=?)"
            )
            params.append(entity_id)
        tokens = [t for t in normalized(query).split() if t not in QUERY_STOP]
        if tokens:
            conditions.append("d.id IN (SELECT rowid FROM catalog_fts WHERE catalog_fts MATCH ?)")
            params.append(" AND ".join('"' + token + '"' for token in tokens))
        elif query.strip():
            conditions.append("0")
        return " AND ".join(conditions), params

    def search(
        self,
        catalogue_id: str,
        query: str = "",
        *,
        l1_id=None,
        l2_id=None,
        l3_id=None,
        entity_id=None,
        offset=0,
        limit=25,
    ) -> dict:
        if not 0 <= offset or not 1 <= limit <= 200 or len(query) > 2000:
            raise ValueError("Parametri ricerca catalogo non validi")
        info = self.info(catalogue_id)
        by_id = {n["id"]: n for n in info["nodes"]}
        chosen = [(1, l1_id), (2, l2_id), (3, l3_id)]
        for level, value in chosen:
            if (
                value
                and value != UNASSIGNED
                and (value not in by_id or by_id[value]["level"] != level)
            ):
                raise ValueError("Filtro tassonomia non valido")
        for parent, child in [(l1_id, l2_id), (l2_id, l3_id)]:
            if parent and child and child != UNASSIGNED:
                if parent == UNASSIGNED or by_id[child]["parent_id"] != parent:
                    raise ValueError("Filtri appartenenti a rami diversi")
        if l1_id and l3_id and l3_id != UNASSIGNED:
            if by_id[by_id[l3_id]["parent_id"]]["parent_id"] != l1_id:
                raise ValueError("Filtri appartenenti a rami diversi")
        if entity_id and entity_id not in {e["id"] for e in info["entities"]}:
            raise ValueError("Filtro prodotto non valido")
        where, params = self._where(catalogue_id, query, l1_id, l2_id, l3_id, entity_id)
        with connect(self.repository.path) as db:
            total = db.execute(
                "SELECT COUNT(*) FROM catalog_documents d WHERE " + where, params
            ).fetchone()[0]
            rows = db.execute(
                "SELECT d.id,d.payload FROM catalog_documents d WHERE "
                + where
                + " ORDER BY d.order_id,d.line_id LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()
            facets = {}
            # Conteggi con i filtri superiori, mai con la combo stessa o i discendenti.
            for level in (1, 2, 3):
                scope, args = self._where(
                    catalogue_id,
                    query,
                    l1_id if level > 1 else None,
                    l2_id if level > 2 else None,
                    None,
                    entity_id,
                )
                parent_filter = l1_id if level == 2 else l2_id if level == 3 else None
                parent_scope = ""
                if parent_filter and parent_filter != UNASSIGNED:
                    parent_scope = " AND n.parent_id=?"
                    args = [parent_filter, *args]
                facets[f"l{level}"] = [
                    dict(r)
                    for r in db.execute(
                        "SELECT n.node_id AS id,COUNT(*) AS count FROM catalog_documents d "
                        "LEFT JOIN catalog_node_links n ON n.document_id=d.id "
                        f"AND n.level={level}"
                        + parent_scope
                        + " WHERE "
                        + scope
                        + " GROUP BY n.node_id",
                        args,
                    )
                ]
            scope, args = self._where(catalogue_id, query, l1_id, l2_id, l3_id, None)
            facets["entities"] = [
                dict(r)
                for r in db.execute(
                    "SELECT m.entity_id AS id,COUNT(*) AS count FROM catalog_mentions m "
                    "JOIN catalog_documents d ON d.id=m.document_id WHERE "
                    + scope
                    + " GROUP BY m.entity_id",
                    args,
                )
            ]
            items = []
            query_tokens = [t for t in normalized(query).split() if t not in QUERY_STOP]
            for row in rows:
                item = json.loads(row["payload"])
                fields = db.execute(
                    "SELECT original,taxonomy,entities,supplier,identifiers "
                    "FROM catalog_fts WHERE rowid=?",
                    (row["id"],),
                ).fetchone()
                item["match_fields"] = [
                    name
                    for name in fields.keys()
                    if any(contains(fields[name], t) for t in query_tokens)
                ]
                items.append(item)
        suggestions = []
        if total == 0 and query.strip():
            terms = {
                normalized(term): e["label"]
                for e in info["entities"]
                for term in [e["label"], *e.get("aliases", [])]
            }
            for token in normalized(query).split():
                if len(token) < 4 or token in terms:
                    continue
                ranked = sorted(
                    [
                        (SequenceMatcher(None, token, t).ratio(), t, label)
                        for t, label in terms.items()
                        if " " not in t
                    ],
                    reverse=True,
                )
                if ranked and ranked[0][0] >= 0.8:
                    _, candidate, label = ranked[0]
                    suggestions.append(
                        {
                            "query": " ".join(
                                candidate if t == token else t for t in normalized(query).split()
                            ),
                            "label": label,
                            "kind": "spelling_suggestion",
                        }
                    )
        node_matches = [
            n
            for n in info["nodes"]
            if query.strip()
            and any(
                contains(normalized(term), query) or contains(normalized(query), term)
                for term in [n["label"], *n.get("aliases", [])]
            )
        ]
        return {
            "catalogue_id": catalogue_id,
            "query": query,
            "total": total,
            "offset": offset,
            "limit": limit,
            "items": items,
            "facets": facets,
            "suggestions": suggestions[:5],
            "matched_nodes": node_matches[:20],
            "coverage_note": "Tutte le corrispondenze testuali e di catalogo. "
            "Le associazioni di categoria restano proposte finché non revisionate.",
        }

    def possible(self, catalogue_id, query, cache, *, limit=10, **filters):
        if not query.strip() or not 1 <= limit <= 100:
            raise ValueError("Query e limite candidati non validi")
        # Risultati semantici distinti, senza nascondere match esatti dietro un limite top-k.
        self.search(catalogue_id, query, limit=1, **filters)
        exact_where, exact_args = self._where(
            catalogue_id,
            query,
            filters.get("l1_id"),
            filters.get("l2_id"),
            filters.get("l3_id"),
            filters.get("entity_id"),
        )
        scope, args = self._where(
            catalogue_id,
            "",
            filters.get("l1_id"),
            filters.get("l2_id"),
            filters.get("l3_id"),
            filters.get("entity_id"),
        )
        with connect(self.repository.path) as db:
            excluded = {
                (r[0], r[1])
                for r in db.execute(
                    "SELECT d.order_id,d.line_id FROM catalog_documents d WHERE " + exact_where,
                    exact_args,
                )
            }
            allowed = {
                (r[0], r[1])
                for r in db.execute(
                    "SELECT d.order_id,d.line_id FROM catalog_documents d WHERE " + scope, args
                )
            }
        hits = cache.search(query, top_k=limit, min_score=-1, allowed_keys=allowed - excluded)
        with connect(self.repository.path) as db:
            items = []
            for hit in hits:
                payload = db.execute(
                    "SELECT payload FROM catalog_documents "
                    "WHERE catalogue_id=? AND order_id=? AND line_id=?",
                    (catalogue_id, hit["order_id"], hit["line_id"]),
                ).fetchone()[0]
                items.append({**json.loads(payload), **hit})
        return {"items": items, "status": "possible_not_verified", "exhaustive": False}
