"""Random Walk (docs/README.md §11).

Há no máximo uma QUERY ativa por vez. Se o nó não localiza o recurso e o TTL
permite, sorteia uniformemente um vizinho (lista ordenada por ID, para
reprodutibilidade) e encaminha uma única mensagem. Revisitas e retorno ao
remetente são permitidos; o TTL limita o número de passos. Não usa o controle
de duplicatas do Flooding.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from p2p.models import Node, QueryMessage
    from p2p.simulator import SearchContext


class RandomWalkPolicy:
    stochastic = True

    def handle_query(self, node: Node, query: QueryMessage, ctx: SearchContext) -> None:
        if ctx.answer_if_known(node, query):
            return

        if query.ttl == 0:
            ctx.ttl_exhausted(node, query)
            return
        if not node.neighbors:
            ctx.ttl_exhausted(node, query, reason="no_neighbors")
            return

        neighbor = ctx.rng.choice(node.neighbors)
        ctx.send_query(node.node_id, neighbor, query.forward(node.node_id, neighbor))
