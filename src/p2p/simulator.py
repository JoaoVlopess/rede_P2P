"""Motor de simulação: contexto da operação, transporte e ciclo de vida (docs/README.md §8 e §9).

Cada busca usa uma fila FIFO de entregas lógicas. Um envio é validado,
contabilizado e enfileirado; a entrega não volta a contar a mensagem. A
operação termina na primeira RESPONSE entregue à origem ou quando a fila
esvazia; mensagens ainda pendentes nesse instante já foram contadas e são
descartadas sem processamento.
"""

from __future__ import annotations

import random
import uuid
from collections import deque

from p2p.algorithms import get_policy
from p2p.algorithms.base import SearchPolicy
from p2p.metrics import EventLog, EventType, SearchMetrics
from p2p.models import (
    Algorithm,
    FoundVia,
    Message,
    Node,
    QueryMessage,
    ResponseMessage,
    SearchResult,
    TerminationReason,
)
from p2p.network import Network


class SearchInputError(ValueError):
    """Parâmetros de busca inválidos (erro do usuário, não falha da busca)."""


class TransportError(RuntimeError):
    """Envio que viola os contratos do transporte (erro de implementação da política)."""


class SearchContext:
    """Estado de uma única operação de busca e transporte de suas mensagens."""

    def __init__(
        self,
        network: Network,
        *,
        search_id: str,
        origin_id: str,
        resource_id: str,
        ttl: int,
        algo: Algorithm,
        policy: SearchPolicy | None = None,
        rng: random.Random | None = None,
        log_enabled: bool = True,
    ):
        self._network = network
        self._policy = policy
        self._queue: deque[Message] = deque()
        self.search_id = search_id
        self.origin_id = origin_id
        self.resource_id = resource_id
        self.ttl = ttl
        self.algo = algo
        self.rng = rng
        self.metrics = SearchMetrics(origin_id)
        self.log = EventLog(search_id, resource_id, self.metrics, enabled=log_enabled)
        self.active = True
        self.termination_reason: TerminationReason | None = None
        self.owner_id: str | None = None
        self.responder_id: str | None = None
        self.found_via: FoundVia | None = None
        self.pending_at_stop = 0

    @property
    def informed(self) -> bool:
        return self.algo.informed

    @property
    def success(self) -> bool:
        return self.owner_id is not None

    @property
    def pending(self) -> tuple[Message, ...]:
        return tuple(self._queue)

    def has_pending(self) -> bool:
        return bool(self._queue)

    # --- Transporte ----------------------------------------------------------------

    def send_query(self, sender_id: str, recipient_id: str, query: QueryMessage) -> None:
        """Envia QUERY somente por uma aresta existente do grafo."""
        self._check_active()
        if not isinstance(query, QueryMessage):
            raise TransportError(f"send_query recebeu {type(query).__name__}")
        if query.sender_id != sender_id or query.recipient_id != recipient_id:
            raise TransportError("remetente/destinatário divergem da mensagem")
        self._check_operation(query)
        if query.algo != self.algo:
            raise TransportError("algoritmo da QUERY diverge da operação")
        for node_id in (sender_id, recipient_id):
            if not self._network.has_node(node_id):
                raise TransportError(f"nó desconhecido: {node_id!r}")
        if not self._network.are_neighbors(sender_id, recipient_id):
            raise TransportError(f"QUERY {sender_id} -> {recipient_id} rejeitada: os nós não são vizinhos")
        if not 0 <= query.ttl < self.ttl:
            raise TransportError(f"TTL inválido na QUERY: {query.ttl}")

        self.metrics.record_send(query)
        self.log.record(EventType.QUERY_SENT, sender_id, sender_id=sender_id, recipient_id=recipient_id, ttl=query.ttl)
        self._queue.append(query)

    def send_response(self, sender_id: str, origin_id: str, response: ResponseMessage) -> None:
        """Envia RESPONSE diretamente ao solicitante original, sem exigir aresta."""
        self._check_active()
        if not isinstance(response, ResponseMessage):
            raise TransportError(f"send_response recebeu {type(response).__name__}")
        if response.sender_id != sender_id:
            raise TransportError("remetente diverge da mensagem")
        self._check_operation(response)
        if origin_id != self.origin_id or response.recipient_id != self.origin_id:
            raise TransportError(f"RESPONSE deve ser endereçada à origem {self.origin_id!r}")
        if sender_id == self.origin_id:
            raise TransportError("a origem não envia RESPONSE para si mesma")
        for node_id in (sender_id, response.owner_id):
            if not self._network.has_node(node_id):
                raise TransportError(f"nó desconhecido: {node_id!r}")

        self.metrics.record_send(response)
        self.log.record(
            EventType.RESPONSE_SENT,
            sender_id,
            sender_id=sender_id,
            recipient_id=response.recipient_id,
            owner_id=response.owner_id,
            found_via=response.found_via.value,
        )
        self._queue.append(response)

    def deliver_next(self) -> None:
        """Entrega o evento mais antigo da fila. Não altera a contagem de mensagens."""
        self._check_active()
        message = self._queue.popleft()
        recipient = self._network._resolve(message.recipient_id)
        if isinstance(message, QueryMessage):
            self.metrics.processed_query_events += 1
            self.log.record(
                EventType.QUERY_RECEIVED,
                recipient.node_id,
                sender_id=message.sender_id,
                recipient_id=recipient.node_id,
                ttl=message.ttl,
            )
            if self._policy is None:
                raise TransportError("contexto sem política para processar QUERY")
            self._policy.handle_query(recipient, message, self)
        else:
            self._receive_response(recipient, message)

    # --- Operações locais usadas pelas políticas -----------------------------------

    def answer_if_known(self, node: Node, query: QueryMessage) -> bool:
        """Consulta local do nó. Se localizar o recurso, conclui ou responde à origem.

        Ordem: recursos próprios; depois, só nas variantes informadas, o
        cache local. O cache não é verificado contra a verdade global.
        """
        self.metrics.processed_node_ids.add(node.node_id)
        owner_id, found_via = None, None
        if node.has_resource(self.resource_id):
            owner_id, found_via = node.node_id, FoundVia.LOCAL
        self.log.record(EventType.LOCAL_LOOKUP, node.node_id, ttl=query.ttl, found=owner_id is not None)
        # Analisa se a opção informado esta marcada e se o recurso não foi encontrado localmente, para consultar o cache. 
        if owner_id is None and self.informed:
            cached = node.lookup_cache(self.resource_id)
            if cached is not None:
                owner_id, found_via = cached, FoundVia.CACHE
                self.metrics.cache_hits += 1
                self.log.record(EventType.CACHE_HIT, node.node_id, ttl=query.ttl, owner_id=cached)
        if owner_id is None:
            return False

        if node.node_id == self.origin_id:
            self._conclude(owner_id, node.node_id, found_via)
            reason = TerminationReason.LOCAL_HIT if found_via == FoundVia.LOCAL else TerminationReason.LOCAL_CACHE_HIT
            self.finish(reason)
        else:
            response = ResponseMessage(
                search_id=self.search_id,
                origin_id=self.origin_id,
                sender_id=node.node_id,
                recipient_id=self.origin_id,
                resource_id=self.resource_id,
                owner_id=owner_id,
                found_via=found_via,
            )
            self.send_response(node.node_id, self.origin_id, response)
        return True

    def drop_duplicate(self, node: Node, query: QueryMessage) -> None:
        self.metrics.duplicate_queries += 1
        self.log.record(EventType.DUPLICATE_DROPPED, node.node_id, sender_id=query.sender_id, ttl=query.ttl)

    def ttl_exhausted(self, node: Node, query: QueryMessage, **details) -> None:
        self.log.record(EventType.TTL_EXHAUSTED, node.node_id, ttl=query.ttl, **details)

    # --- Ciclo de vida ---------------------------------------------------------------

    def finish(self, reason: TerminationReason) -> None:
        if not self.active:
            return
        self.active = False
        self.termination_reason = reason
        self.pending_at_stop = len(self._queue)
        self._queue.clear()
        self.log.record(
            EventType.SEARCH_FINISHED,
            self.origin_id,
            reason=reason.value,
            success=self.success,
            owner_id=self.owner_id,
            pending_at_stop=self.pending_at_stop,
        )

    def _receive_response(self, origin: Node, response: ResponseMessage) -> None:
        self.log.record(
            EventType.RESPONSE_RECEIVED,
            origin.node_id,
            sender_id=response.sender_id,
            recipient_id=origin.node_id,
            owner_id=response.owner_id,
            found_via=response.found_via.value,
        )
        self._conclude(response.owner_id, response.sender_id, response.found_via)
        # Só o solicitante aprende, e só com a resposta efetivamente entregue (§12.2).
        if self.informed:
            origin.learn(response.resource_id, response.owner_id)
            self.log.record(EventType.CACHE_UPDATED, origin.node_id, owner_id=response.owner_id)
        self.finish(TerminationReason.RESPONSE_RECEIVED)

    def _conclude(self, owner_id: str, responder_id: str, found_via: FoundVia) -> None:
        self.owner_id = owner_id
        self.responder_id = responder_id
        self.found_via = found_via

    def _check_active(self) -> None:
        if not self.active:
            raise TransportError(f"operação {self.search_id} já encerrada")

    def _check_operation(self, message: Message) -> None:
        if message.search_id != self.search_id:
            raise TransportError(f"search_id {message.search_id!r} não pertence à operação ativa")
        if message.origin_id != self.origin_id:
            raise TransportError("origin_id não pode mudar durante a busca")
        if message.resource_id != self.resource_id:
            raise TransportError("resource_id não pode mudar durante a busca")


class Simulator:
    """Executa uma busca por vez sobre uma `Network`, preservando caches entre operações."""

    def __init__(self, network: Network, *, log_events: bool = True):
        self.network = network
        self.log_events = log_events

    def search(
        self,
        node_id: str,
        resource_id: str,
        ttl: int,
        algo: str | Algorithm,
        seed: int | None = None,
        *,
        rng: random.Random | None = None,
    ) -> SearchResult:
        """Executa uma operação. `rng` permite injetar sorteios controlados nos testes."""
        algo = self._validate(node_id, resource_id, ttl, algo, seed)
        policy = get_policy(algo)

        if policy.stochastic:
            if rng is None:
                if seed is None:
                    seed = random.SystemRandom().randrange(2**32)
                rng = random.Random(seed)
        else:
            seed, rng = None, None

        ctx = SearchContext(
            self.network,
            search_id=f"search-{uuid.uuid4().hex[:12]}",
            origin_id=node_id,
            resource_id=resource_id,
            ttl=ttl,
            algo=algo,
            policy=policy,
            rng=rng,
            log_enabled=self.log_events,
        )
        try:
            self._run(ctx, policy)
        finally:
            self.network.clear_search_state()
        return self._result(ctx, seed)

    def _run(self, ctx: SearchContext, policy: SearchPolicy) -> None:
        ctx.log.record(EventType.SEARCH_STARTED, ctx.origin_id, ttl=ctx.ttl, algo=ctx.algo.value)
        # A origem é processada localmente, por um contexto inicial que não é mensagem de rede.
        initial = QueryMessage(
            search_id=ctx.search_id,
            origin_id=ctx.origin_id,
            sender_id=None,
            recipient_id=ctx.origin_id,
            resource_id=ctx.resource_id,
            ttl=ctx.ttl,
            algo=ctx.algo,
        )
        policy.handle_query(self.network._resolve(ctx.origin_id), initial, ctx)
        while ctx.active and ctx.has_pending():
            ctx.deliver_next()
        ctx.finish(TerminationReason.EXHAUSTED)

    def _validate(self, node_id, resource_id, ttl, algo, seed) -> Algorithm:
        if not isinstance(node_id, str) or not self.network.has_node(node_id):
            raise SearchInputError(f"nó de origem inexistente: {node_id!r}")
        if not isinstance(resource_id, str) or not resource_id.strip():
            raise SearchInputError(f"resource_id inválido: {resource_id!r}")
        if not isinstance(ttl, int) or isinstance(ttl, bool) or ttl < 0:
            raise SearchInputError(f"ttl deve ser inteiro não negativo, recebido {ttl!r}")
        if seed is not None and (not isinstance(seed, int) or isinstance(seed, bool)):
            raise SearchInputError(f"seed deve ser inteiro, recebido {seed!r}")
        try:
            return Algorithm(algo)
        except ValueError:
            valid = ", ".join(a.value for a in Algorithm)
            raise SearchInputError(f"algoritmo inválido: {algo!r} (valores possíveis: {valid})") from None

    @staticmethod
    def _result(ctx: SearchContext, seed: int | None) -> SearchResult:
        m = ctx.metrics
        return SearchResult(
            search_id=ctx.search_id,
            node_id=ctx.origin_id,
            resource_id=ctx.resource_id,
            algo=ctx.algo,
            ttl=ctx.ttl,
            seed=seed,
            success=ctx.success,
            owner_id=ctx.owner_id,
            responder_id=ctx.responder_id,
            found_via=ctx.found_via,
            query_messages=m.query_messages,
            response_messages=m.response_messages,
            total_messages=m.total_messages,
            unique_nodes=m.unique_nodes,
            involved_node_ids=tuple(sorted(m.involved_node_ids)),
            processed_node_ids=tuple(sorted(m.processed_node_ids)),
            termination_reason=ctx.termination_reason,
            cache_hits=m.cache_hits,
            duplicate_queries=m.duplicate_queries,
            processed_query_events=m.processed_query_events,
            pending_at_stop=ctx.pending_at_stop,
            events=tuple(ctx.log.events),
        )
