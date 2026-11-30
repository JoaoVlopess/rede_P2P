"""Integração e regressão: invariantes da §16.1 em várias topologias.

A verdade global (distâncias, proprietários) é calculada aqui apenas para
verificar os resultados; o simulador nunca a consulta.
"""

import random

import networkx as nx
import pytest

from p2p.config import config_from_dict
from p2p.metrics import EventType
from p2p.models import Algorithm, QueryMessage, ResponseMessage, TerminationReason
from p2p.network import Network
from p2p.simulator import SearchContext, Simulator

TTLS = [0, 1, 2, 3, 6]
WALK_SEEDS = range(10)


def make_network(graph: nx.Graph) -> Network:
    """Rede válida a partir de um grafo: recurso único por nó e `rep` replicado a cada 4 nós."""
    graph = nx.convert_node_labels_to_integers(graph, ordering="sorted")
    name = {v: f"n{v + 1}" for v in graph}
    degrees = [d for _, d in graph.degree]
    return Network(
        config_from_dict(
            {
                "num_nodes": graph.number_of_nodes(),
                "min_neighbors": min(degrees),
                "max_neighbors": max(degrees),
                "resources": {name[v]: [f"r{v + 1}"] + (["rep"] if v % 4 == 0 else []) for v in graph},
                "edges": [[name[u], name[v]] for u, v in graph.edges],
            }
        )
    )


TOPOLOGIES = {
    "ring_10": lambda: nx.cycle_graph(10),
    "path_7": lambda: nx.path_graph(7),
    "star_8": lambda: nx.star_graph(7),
    "complete_6": lambda: nx.complete_graph(6),
    "grid_3x4": lambda: nx.grid_2d_graph(3, 4),
    "tree_12": lambda: nx.random_labeled_tree(12, seed=3),
    "small_world_15": lambda: nx.connected_watts_strogatz_graph(15, 4, 0.3, seed=1),
    "small_world_25": lambda: nx.connected_watts_strogatz_graph(25, 4, 0.5, seed=2),
}


@pytest.fixture(params=sorted(TOPOLOGIES))
def topology(request):
    return make_network(TOPOLOGIES[request.param]())


@pytest.fixture
def sent(monkeypatch):
    """Captura todas as mensagens aceitas pelo transporte (após validação)."""
    messages = []
    send_query, send_response = SearchContext.send_query, SearchContext.send_response

    def spy_query(self, sender_id, recipient_id, query):
        send_query(self, sender_id, recipient_id, query)
        messages.append(query)

    def spy_response(self, sender_id, origin_id, response):
        send_response(self, sender_id, origin_id, response)
        messages.append(response)

    monkeypatch.setattr(SearchContext, "send_query", spy_query)
    monkeypatch.setattr(SearchContext, "send_response", spy_response)
    return messages


# --- Verdade global (somente para os testes) -------------------------------------------


def owners(network, resource_id):
    return {n for n in network.node_ids() if resource_id in network.resources_of(n)}


def nearest_owner_distance(network, origin, resource_id):
    dist = nx.single_source_shortest_path_length(network.graph, origin)
    found = [dist[o] for o in owners(network, resource_id)]
    return min(found) if found else None


def queries_for(network, origin):
    """Origens: primeiro, meio, último nó. Recursos: local, mais distante, replicado, inexistente."""
    ids = network.node_ids()
    for origin_id in dict.fromkeys([ids[0], ids[len(ids) // 2], ids[-1]]):
        dist = nx.single_source_shortest_path_length(network.graph, origin_id)
        farthest = max(sorted(dist), key=dist.get)
        local = sorted(network.resources_of(origin_id))[0]
        far = sorted(network.resources_of(farthest))[0]
        for resource_id in dict.fromkeys([local, far, "rep", "inexistente"]):
            yield origin_id, resource_id


# --- Invariantes ------------------------------------------------------------------------


def check_invariants(network, result, messages, edges_before):
    origin, ttl = result.node_id, result.ttl
    queries = [m for m in messages if isinstance(m, QueryMessage)]
    responses = [m for m in messages if isinstance(m, ResponseMessage)]

    # Contagem
    assert result.query_messages == len(queries)
    assert result.response_messages == len(responses)
    assert result.total_messages == result.query_messages + result.response_messages

    # Nós envolvidos = origem + remetentes/destinatários de envios efetivos
    involved = {origin} | {m.sender_id for m in messages} | {m.recipient_id for m in messages}
    assert set(result.involved_node_ids) == involved
    assert 1 <= result.unique_nodes == len(involved) <= network.num_nodes

    # Rotas: QUERY só por arestas, RESPONSE sempre para a origem
    for q in queries:
        assert network.are_neighbors(q.sender_id, q.recipient_id)
        assert 0 <= q.ttl < ttl
    for r in responses:
        assert r.recipient_id == origin and r.sender_id != origin

    # Campos invariáveis da operação
    for m in messages:
        assert m.search_id == result.search_id
        assert m.origin_id == origin
        assert m.resource_id == result.resource_id
    assert all(q.algo == result.algo for q in queries)

    # TTL decrementado exatamente uma vez por salto: cada envio vem do último recebimento do remetente
    last_ttl = {origin: ttl}
    for event in result.events:
        if event.type == EventType.QUERY_RECEIVED:
            last_ttl[event.node_id] = event.ttl
        elif event.type == EventType.QUERY_SENT:
            assert event.ttl == last_ttl[event.sender_id] - 1

    # Sucesso informa um proprietário verdadeiro; falha implica nenhuma resposta
    if result.success:
        assert result.owner_id in owners(network, result.resource_id)
        if result.total_messages == 0:
            assert result.termination_reason in (TerminationReason.LOCAL_HIT, TerminationReason.LOCAL_CACHE_HIT)
        else:
            assert result.termination_reason == TerminationReason.RESPONSE_RECEIVED
    else:
        assert result.owner_id is None and result.responder_id is None
        assert result.response_messages == 0
        assert result.termination_reason == TerminationReason.EXHAUSTED

    # Encerramento: nada após SEARCH_FINISHED; estado temporário descartado
    assert result.events[-1].type == EventType.SEARCH_FINISHED
    assert sum(e.type == EventType.SEARCH_FINISHED for e in result.events) == 1
    assert all(not network._resolve(n).seen_queries for n in network.node_ids())

    # A topologia nunca muda
    assert network.edge_set() == edges_before

    # Específicos de cada algoritmo
    lookups = [e.node_id for e in result.events if e.type == EventType.LOCAL_LOOKUP]
    if result.algo in (Algorithm.RANDOM_WALK, Algorithm.INFORMED_RANDOM_WALK):
        assert result.query_messages <= ttl
        assert result.response_messages <= 1
        assert result.unique_nodes <= min(network.num_nodes, ttl + 1)
        assert result.duplicate_queries == 0
    else:
        assert len(lookups) == len(set(lookups))  # uma QUERY inédita processada por nó


# --- Testes por topologia ------------------------------------------------------------


@pytest.mark.parametrize("algo", [a.value for a in Algorithm])
def test_invariants_on_cold_network(topology, algo, sent):
    for origin, resource_id in queries_for(topology, None):
        for ttl in TTLS:
            seeds = WALK_SEEDS if "random_walk" in algo else [None]
            for seed in seeds:
                network = Network(topology.config)  # cache frio a cada execução
                edges_before = network.edge_set()
                sent.clear()
                result = Simulator(network).search(origin, resource_id, ttl, algo, seed)
                check_invariants(network, result, list(sent), edges_before)


@pytest.mark.parametrize("algo", ["flooding", "informed_flooding"])
def test_flooding_finds_iff_owner_within_ttl(topology, algo):
    """Flooding com cache frio encontra o recurso exatamente quando há proprietário a <= TTL saltos."""
    for origin, resource_id in queries_for(topology, None):
        distance = nearest_owner_distance(topology, origin, resource_id)
        for ttl in TTLS:
            result = Simulator(Network(topology.config)).search(origin, resource_id, ttl, algo)
            assert result.success == (distance is not None and distance <= ttl)
            if result.success:
                dist = nx.single_source_shortest_path_length(topology.graph, origin)
                assert dist[result.owner_id] == distance  # FIFO: chega primeiro o mais próximo


def test_flooding_failure_reaches_exactly_ttl_ball(topology):
    """Sem sucesso, o Flooding processa todos os nós a <= TTL saltos e envia um número exato de QUERYs."""
    for origin in topology.node_ids():
        dist = nx.single_source_shortest_path_length(topology.graph, origin)
        for ttl in TTLS:
            result = Simulator(topology).search(origin, "inexistente", ttl, "flooding")
            ball = {v for v, d in dist.items() if d <= ttl}
            assert set(result.processed_node_ids) == ball
            # A origem envia a todos os vizinhos; os demais nós com TTL restante, a todos menos o remetente.
            expected = 0 if ttl == 0 else topology.graph.degree(origin) + sum(
                topology.graph.degree(v) - 1 for v, d in dist.items() if 0 < d < ttl
            )
            assert result.query_messages == expected
            assert result.processed_query_events == result.query_messages


def test_random_walk_failure_can_happen_within_reach(topology):
    """O passeio pode não encontrar recursos alcançáveis (§11.4); mas a mesma seed reproduz o resultado."""
    for origin, resource_id in queries_for(topology, None):
        for seed in WALK_SEEDS:
            a = Simulator(Network(topology.config)).search(origin, resource_id, 6, "random_walk", seed)
            b = Simulator(Network(topology.config)).search(origin, resource_id, 6, "random_walk", seed)
            assert (a.success, a.owner_id, a.total_messages, a.involved_node_ids) == (
                b.success,
                b.owner_id,
                b.total_messages,
                b.involved_node_ids,
            )


def test_flooding_is_deterministic(topology):
    sim = Simulator(topology)
    for origin, resource_id in queries_for(topology, None):
        a = sim.search(origin, resource_id, 3, "flooding")
        b = sim.search(origin, resource_id, 3, "flooding")
        strip = lambda r: [(e.type, e.node_id, e.sender_id, e.recipient_id, e.ttl) for e in r.events]  # noqa: E731
        assert strip(a) == strip(b)


def test_cache_session_invariants(topology):
    """Sessão longa e aleatória: cache só muda na origem, só em busca informada com resposta, e é sempre correto."""
    rng = random.Random(2026)
    sim = Simulator(topology)
    ids = topology.node_ids()
    resources = sorted({r for n in ids for r in topology.resources_of(n)}) + ["inexistente"]

    for _ in range(150):
        origin = rng.choice(ids)
        resource_id = rng.choice(resources)
        algo = rng.choice(list(Algorithm))
        ttl = rng.choice(TTLS)
        before = {n: topology.cache_of(n) for n in ids}

        result = sim.search(origin, resource_id, ttl, algo, seed=rng.randrange(1000))

        after = {n: topology.cache_of(n) for n in ids}
        for n in ids:
            if n != origin:
                assert after[n] == before[n]
        learned = algo.informed and result.termination_reason == TerminationReason.RESPONSE_RECEIVED
        if learned:
            assert after[origin] == before[origin] | {resource_id: result.owner_id}
        else:
            assert after[origin] == before[origin]
        if not algo.informed:
            assert result.cache_hits == 0
        if result.termination_reason == TerminationReason.LOCAL_CACHE_HIT:
            assert result.total_messages == 0 and result.unique_nodes == 1

        for n in ids:
            for cached_resource, owner in after[n].items():
                assert cached_resource in topology.resources_of(owner)
                assert owner != n
