"""Flooding (docs/README.md §10).

Cada nó processa uma QUERY inédita por operação: consulta seus dados locais e,
se não localizar o recurso e o TTL permitir, encaminha uma cópia a cada
vizinho, exceto ao remetente imediato. Cópias repetidas recebidas por causa
de ciclos são descartadas pelo próprio receptor (o envio já foi contado).
A variante informada usa esta mesma política; a diferença está na consulta
local feita pelo contexto.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from p2p.models import Node, QueryMessage
    from p2p.simulator import SearchContext


class FloodingPolicy:
    stochastic = False

    def handle_query(self, node: Node, query: QueryMessage, ctx: SearchContext) -> None:
        if node.has_seen(query.search_id):
            ctx.drop_duplicate(node, query)
            return
        node.mark_seen(query.search_id)

        # consultar os recursos
        if ctx.answer_if_known(node, query):
            return

        if query.ttl == 0:
            ctx.ttl_exhausted(node, query)
            return

        # ENvia para todos os vizinhos menos o remetente imediato
        for neighbor in node.neighbors:
            if neighbor != query.sender_id:
                ctx.send_query(node.node_id, neighbor, query.forward(node.node_id, neighbor))
