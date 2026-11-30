"""Métricas e registro de eventos de uma operação de busca (docs/README.md §13)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from p2p.models import Message, QueryMessage


class EventType(StrEnum):
    SEARCH_STARTED = "SEARCH_STARTED"
    LOCAL_LOOKUP = "LOCAL_LOOKUP"
    CACHE_HIT = "CACHE_HIT"
    QUERY_SENT = "QUERY_SENT"
    QUERY_RECEIVED = "QUERY_RECEIVED"
    DUPLICATE_DROPPED = "DUPLICATE_DROPPED"
    TTL_EXHAUSTED = "TTL_EXHAUSTED"
    RESPONSE_SENT = "RESPONSE_SENT"
    RESPONSE_RECEIVED = "RESPONSE_RECEIVED"
    CACHE_UPDATED = "CACHE_UPDATED"
    SEARCH_FINISHED = "SEARCH_FINISHED"


@dataclass
class SearchMetrics:
    """Contadores de uma única operação; começam do zero a cada busca."""

    origin_id: str
    query_messages: int = 0
    response_messages: int = 0
    cache_hits: int = 0
    duplicate_queries: int = 0
    processed_query_events: int = 0
    involved_node_ids: set[str] = field(default_factory=set)
    processed_node_ids: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.involved_node_ids.add(self.origin_id)

    @property
    def total_messages(self) -> int:
        return self.query_messages + self.response_messages

    @property
    def unique_nodes(self) -> int:
        return len(self.involved_node_ids)

    def record_send(self, message: Message) -> None:
        if isinstance(message, QueryMessage):
            self.query_messages += 1
        else:
            self.response_messages += 1
        self.involved_node_ids.add(message.sender_id)
        self.involved_node_ids.add(message.recipient_id)


@dataclass(frozen=True)
class Event:
    sequence: int
    search_id: str
    type: EventType
    node_id: str
    resource_id: str
    sender_id: str | None = None
    recipient_id: str | None = None
    ttl: int | None = None
    details: dict[str, Any] = field(default_factory=dict)
    query_messages: int = 0
    response_messages: int = 0
    total_messages: int = 0


class EventLog:
    """Log ordenado de eventos. Desativado, não altera comportamento nem contagens."""

    def __init__(self, search_id: str, resource_id: str, metrics: SearchMetrics, enabled: bool = True):
        self.search_id = search_id
        self.resource_id = resource_id
        self.metrics = metrics
        self.enabled = enabled
        self.events: list[Event] = []

    def record(
        self,
        type: EventType,
        node_id: str,
        *,
        sender_id: str | None = None,
        recipient_id: str | None = None,
        ttl: int | None = None,
        **details: Any,
    ) -> None:
        if not self.enabled:
            return
        self.events.append(
            Event(
                sequence=len(self.events) + 1,
                search_id=self.search_id,
                type=type,
                node_id=node_id,
                resource_id=self.resource_id,
                sender_id=sender_id,
                recipient_id=recipient_id,
                ttl=ttl,
                details=details,
                query_messages=self.metrics.query_messages,
                response_messages=self.metrics.response_messages,
                total_messages=self.metrics.total_messages,
            )
        )
