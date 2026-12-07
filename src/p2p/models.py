"""Modelos de domínio (docs/README.md §7)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from enum import StrEnum
from typing import Any, ClassVar


class Algorithm(StrEnum):
    """Os dois algoritmos de busca implementados (o professor dispensou as variantes informadas)."""

    FLOODING = "flooding"
    RANDOM_WALK = "random_walk"


class TerminationReason(StrEnum):
    LOCAL_HIT = "local_hit"
    RESPONSE_RECEIVED = "response_received"
    EXHAUSTED = "exhausted"


@dataclass
class Node:
    """Estado local de um nó da rede P2P.

    Topologia e recursos são fixos durante a sessão; apenas `seen_queries`
    muda. Cada instância possui coleções próprias.
    """

    node_id: str
    resources: frozenset[str]
    neighbors: tuple[str, ...]
    seen_queries: set[str] = field(default_factory=set)

    def has_resource(self, resource_id: str) -> bool:
        return resource_id in self.resources

    def has_seen(self, search_id: str) -> bool:
        return search_id in self.seen_queries

    def mark_seen(self, search_id: str) -> None:
        self.seen_queries.add(search_id)


@dataclass(frozen=True)
class QueryMessage:
    """Mensagem de busca `ttl` é o número de saltos restantes na chegada.

    `sender_id` é None apenas no contexto inicial da origem, que não é uma
    mensagem de rede e nunca passa pelo transporte.
    """

    type: ClassVar[str] = "QUERY"

    search_id: str
    origin_id: str
    sender_id: str | None
    recipient_id: str
    resource_id: str
    ttl: int
    algo: Algorithm

    def forward(self, sender_id: str, recipient_id: str) -> QueryMessage:
        """Nova cópia para o próximo salto, com TTL decrementado uma vez."""
        return replace(self, sender_id=sender_id, recipient_id=recipient_id, ttl=self.ttl - 1)


@dataclass(frozen=True)
class ResponseMessage:
    """Resposta direta ao solicitante original. Não possui TTL."""

    type: ClassVar[str] = "RESPONSE"

    search_id: str
    origin_id: str
    sender_id: str
    recipient_id: str
    resource_id: str
    owner_id: str


Message = QueryMessage | ResponseMessage


@dataclass(frozen=True)
class SearchResult:
    """Resultado de uma operação de busca."""

    search_id: str
    node_id: str
    resource_id: str
    algo: Algorithm
    ttl: int
    seed: int | None
    success: bool
    owner_id: str | None
    responder_id: str | None
    query_messages: int
    response_messages: int
    total_messages: int
    unique_nodes: int
    involved_node_ids: tuple[str, ...]
    processed_node_ids: tuple[str, ...]
    termination_reason: TerminationReason
    duplicate_queries: int
    processed_query_events: int
    pending_at_stop: int
    events: tuple[Any, ...] = ()

    def to_dict(self, include_events: bool = False) -> dict[str, Any]:
        data = asdict(self)
        data["events"] = [asdict(e) for e in self.events] if include_events else None
        if not include_events:
            del data["events"]
        return data
