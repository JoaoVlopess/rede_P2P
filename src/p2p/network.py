"""Topologia e registro interno de nós (docs/README.md §3.2 e §8).

O dicionário `_nodes` é infraestrutura do simulador: serve para entregar
mensagens por ID. As políticas de busca nunca recebem a `Network`, apenas o
próprio nó e o contexto da operação, e por isso não podem consultá-lo para
descobrir onde os recursos estão.
"""

from __future__ import annotations

from pathlib import Path

import networkx as nx

from p2p.config import NetworkConfig, build_nodes, load_config
from p2p.models import Node


class Network:
    def __init__(self, config: NetworkConfig):
        self.config = config
        self._graph = config.graph.copy()
        # Dicionário de nós para entrega das mensagens
        self._nodes: dict[str, Node] = build_nodes(config)

    @classmethod
    def from_file(cls, path: str | Path) -> Network:
        return cls(load_config(path))

    # --- Topologia ---------------------------------------------------------------

    @property
    def num_nodes(self) -> int:
        return len(self._nodes)

    @property
    def graph(self) -> nx.Graph:
        """Visão somente leitura do grafo (layout e visualização)."""
        return self._graph.copy(as_view=True)

    def node_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._nodes))

    def has_node(self, node_id: str) -> bool:
        return node_id in self._nodes

    def neighbors_of(self, node_id: str) -> tuple[str, ...]:
        return self._resolve(node_id).neighbors

    def are_neighbors(self, a: str, b: str) -> bool:
        return self._graph.has_edge(a, b)

    def edge_set(self) -> frozenset[frozenset[str]]:
        return frozenset(frozenset(e) for e in self._graph.edges)

    # --- Inspeção para CLI, interface e testes (não usar nas políticas) ----------

    def resources_of(self, node_id: str) -> frozenset[str]:
        return self._resolve(node_id).resources

    def cache_of(self, node_id: str) -> dict[str, str]:
        return dict(self._resolve(node_id).cache)

    def clear_caches(self) -> None:
        for node in self._nodes.values():
            node.cache.clear()

    def clear_search_state(self) -> None:
        """Descarta o controle temporário de duplicatas ao fim de cada operação."""
        for node in self._nodes.values():
            node.seen_queries.clear()

    # --- Infraestrutura de entrega -----------------------------------------------

    def _resolve(self, node_id: str) -> Node:
        try:
            return self._nodes[node_id]
        except KeyError:
            raise KeyError(f"nó desconhecido: {node_id!r}") from None
