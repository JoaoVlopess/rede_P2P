"""Contrato comum das políticas de busca."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from p2p.models import Node, QueryMessage
    from p2p.simulator import SearchContext


class SearchPolicy(Protocol):
    """Decide, a partir do estado local do nó, se responde, descarta ou encaminha.

    A política recebe somente o próprio nó e o contexto da operação; envios
    passam obrigatoriamente pelo transporte do contexto.
    """

    stochastic: bool

    def handle_query(self, node: Node, query: QueryMessage, ctx: SearchContext) -> None: ...
