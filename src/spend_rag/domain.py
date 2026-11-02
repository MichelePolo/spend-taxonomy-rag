"""Contratti di dominio indipendenti da modelli e librerie ML."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal


@dataclass(frozen=True)
class OrderLine:
    order_id: str
    line_id: str
    description: str
    source_ref: str
    supplier: str = ""
    amount: Decimal | None = None
    currency: str | None = "EUR"

    def __post_init__(self) -> None:
        for field in ("order_id", "line_id", "description", "source_ref"):
            if not getattr(self, field).strip():
                raise ValueError(f"Campo obbligatorio vuoto: {field}")
        if self.amount is not None and not self.amount.is_finite():
            raise ValueError("Importo non finito")
        if self.currency is not None and (
            len(self.currency) != 3 or not self.currency.isalpha() or not self.currency.isupper()
        ):
            raise ValueError("Valuta attesa come codice di tre lettere maiuscole")

    @property
    def embedding_text(self) -> str:
        # L4 conserva invece la descrizione originale, inclusi spazi e punteggiatura.
        return " ".join(self.description.split())


@dataclass(frozen=True)
class TaxonomyNode:
    id: str
    level: int
    label: str
    parent_id: str | None = None
    description: str = ""


def validate_taxonomy(nodes: list[TaxonomyNode]) -> None:
    """Il catalogo contiene L1-L3; le foglie L4 sono righe ordine, non etichette inventate."""
    index = {node.id: node for node in nodes}
    if len(index) != len(nodes):
        raise ValueError("ID tassonomia duplicati")
    for node in nodes:
        if not node.id.strip() or not node.label.strip() or node.level not in (1, 2, 3):
            raise ValueError("Nodo tassonomia non valido")
        if node.level == 1:
            if node.parent_id is not None:
                raise ValueError("L1 non può avere un padre")
        elif node.parent_id not in index or index[node.parent_id].level != node.level - 1:
            raise ValueError("Gerarchia deve rispettare L1 -> L2 -> L3")


@dataclass(frozen=True)
class Assignment:
    order_id: str
    line_id: str
    taxonomy_version: str
    l1_id: str | None = None
    l2_id: str | None = None
    l3_id: str | None = None
    status: Literal["unassigned", "proposed", "approved", "rejected"] = "unassigned"
    evidence: tuple[str, ...] = ()

    def validate(self, nodes: list[TaxonomyNode]) -> None:
        validate_taxonomy(nodes)
        if (
            not self.order_id.strip()
            or not self.line_id.strip()
            or not self.taxonomy_version.strip()
        ):
            raise ValueError("Identità riga e versione tassonomia obbligatorie")
        if self.status not in {"unassigned", "proposed", "approved", "rejected"}:
            raise ValueError("Stato assegnazione non valido")
        index = {node.id: node for node in nodes}
        previous = None
        for level, node_id in enumerate((self.l1_id, self.l2_id, self.l3_id), 1):
            if node_id is not None:
                node = index.get(node_id)
                if node is None or node.level != level or node.parent_id != previous:
                    raise ValueError("Percorso tassonomia non valido")
            previous = node_id
        if self.status == "approved" and (self.l3_id is None or not self.evidence):
            raise ValueError("Approvazione richiede percorso completo ed evidenze")
