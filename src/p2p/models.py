"""Modelos de domínio (docs/README.md §7)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Node:
    """Estado local de um nó da rede P2P.

    Topologia e recursos são fixos durante a sessão; apenas `cache` e
    `seen_queries` mudam. Cada instância possui coleções próprias.
    """

    node_id: str
    resources: frozenset[str]
    neighbors: tuple[str, ...]
    cache: dict[str, str] = field(default_factory=dict)
    seen_queries: set[str] = field(default_factory=set)

    def has_resource(self, resource_id: str) -> bool:
        return resource_id in self.resources

    def lookup_cache(self, resource_id: str) -> str | None:
        """Retorna o proprietário conhecido de `resource_id`, se houver."""
        return self.cache.get(resource_id)

    def learn(self, resource_id: str, owner_id: str) -> None:
        self.cache[resource_id] = owner_id

    def has_seen(self, search_id: str) -> bool:
        return search_id in self.seen_queries

    def mark_seen(self, search_id: str) -> None:
        self.seen_queries.add(search_id)
