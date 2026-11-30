import pytest
from helpers import ScriptedRng, sends

from p2p.config import config_from_dict
from p2p.metrics import EventType
from p2p.models import FoundVia, TerminationReason
from p2p.network import Network
from p2p.simulator import Simulator


def all_caches(network):
    return {n: network.cache_of(n) for n in network.node_ids()}


def empty_caches_except(network, **expected):
    return all_caches(network) == {n: expected.get(n, {}) for n in network.node_ids()}


@pytest.fixture
def sim(demo_network):
    return Simulator(demo_network)


@pytest.fixture
def warmed(demo_network, sim):
    """Sessão em que n1 já aprendeu r49 -> n6 com uma busca informada real."""
    sim.search("n1", "r49", 3, "informed_flooding")
    assert demo_network.cache_of("n1") == {"r49": "n6"}
    return demo_network


# --- §15.4: sequência fria -> quente -> intermediário --------------------------------


def test_cold_informed_flooding_only_origin_learns(demo_network, sim):
    result = sim.search("n1", "r49", 3, "informed_flooding")

    assert result.success and result.owner_id == "n6" and result.found_via == FoundVia.LOCAL
    assert result.total_messages == 7
    assert result.cache_hits == 0
    assert empty_caches_except(demo_network, n1={"r49": "n6"})
    updates = [e for e in result.events if e.type == EventType.CACHE_UPDATED]
    assert [(e.node_id, e.details["owner_id"]) for e in updates] == [("n1", "n6")]


def test_warm_origin_answers_from_cache_with_ttl_zero(warmed, sim):
    result = sim.search("n1", "r49", 0, "informed_flooding")

    assert result.success
    assert result.owner_id == "n6" and result.responder_id == "n1"
    assert result.found_via == FoundVia.CACHE
    assert result.total_messages == 0
    assert result.unique_nodes == 1
    assert result.involved_node_ids == ("n1",)  # o proprietário não participou
    assert result.cache_hits == 1
    assert result.termination_reason == TerminationReason.LOCAL_CACHE_HIT


def test_intermediate_cache_answers_other_origin(warmed, sim):
    result = sim.search("n2", "r49", 1, "informed_random_walk", rng=ScriptedRng(["n1"]))

    assert sends(result) == [
        ("QUERY", "n2", "n1", 0),
        ("RESPONSE", "n1", "n2", None),
    ]
    assert result.success
    assert result.owner_id == "n6" and result.responder_id == "n1"
    assert result.found_via == FoundVia.CACHE
    assert result.total_messages == 2
    assert result.unique_nodes == 2
    assert "n6" not in result.involved_node_ids
    assert result.cache_hits == 1
    assert empty_caches_except(warmed, n1={"r49": "n6"}, n2={"r49": "n6"})


def test_intermediate_cache_shortens_informed_flooding(warmed, sim):
    basic = Simulator(Network(warmed.config)).search("n3", "r49", 3, "flooding")
    informed = sim.search("n3", "r49", 3, "informed_flooding")

    assert informed.responder_id == "n1" and informed.owner_id == "n6"
    assert informed.found_via == FoundVia.CACHE
    # n3 -> n1, n3 -> n5, RESPONSE n1 -> n3 e n5 -> n6 (já enviada, pendente no término).
    assert informed.query_messages == 3 and informed.response_messages == 1
    assert informed.pending_at_stop == 1
    assert informed.total_messages < basic.total_messages
    assert warmed.cache_of("n3") == {"r49": "n6"}


# --- Isolamento: aprendizagem não é global --------------------------------------------


def test_intermediates_never_learn(demo_network, sim):
    for origin, resource in [("n1", "r49"), ("n6", "r1"), ("n3", "r5")]:
        sim.search(origin, resource, 5, "informed_flooding")
    for node_id in demo_network.node_ids():
        learned = set(demo_network.cache_of(node_id))
        assert learned <= {"r49", "r1", "r5"}
    assert set(demo_network.cache_of("n2")) == set()
    assert set(demo_network.cache_of("n4")) == set()
    assert set(demo_network.cache_of("n5")) == set()


def test_only_delivered_response_teaches():
    network = Network(
        config_from_dict(
            {
                "num_nodes": 6,
                "min_neighbors": 1,
                "max_neighbors": 3,
                "resources": {"o": ["r0"], "a": ["rx"], "b": ["rx"], "c": ["r3"], "d": ["r4"], "e": ["r5"]},
                "edges": [["o", "a"], ["o", "b"], ["o", "c"], ["c", "d"], ["c", "e"]],
            }
        )
    )
    result = Simulator(network).search("o", "rx", 3, "informed_flooding")
    assert result.response_messages == 2  # a e b responderam
    assert network.cache_of("o") == {"rx": "a"}  # só a primeira entregue ensina
    assert all(network.cache_of(n) == {} for n in "abcde")


def test_failures_are_not_cached(demo_network, sim):
    sim.search("n1", "r999", 5, "informed_flooding")
    sim.search("n1", "r49", 2, "informed_flooding")  # TTL insuficiente
    assert empty_caches_except(demo_network)


def test_local_hit_does_not_create_cache_entry(demo_network, sim):
    sim.search("n6", "r49", 3, "informed_flooding")
    assert empty_caches_except(demo_network)


# --- Algoritmos básicos ignoram o cache -----------------------------------------------


@pytest.mark.parametrize("algo", ["flooding", "random_walk"])
def test_basic_algorithms_do_not_use_warm_cache(warmed, sim, algo):
    result = sim.search("n1", "r49", 0, algo, seed=1)
    assert not result.success and result.cache_hits == 0
    assert all(e.type != EventType.CACHE_HIT for e in result.events)


def test_basic_flooding_ignores_intermediate_cache_and_does_not_learn(warmed, sim):
    result = sim.search("n2", "r49", 3, "flooding")
    assert result.responder_id == "n6"  # n1 tinha a informação, mas não foi consultada
    assert result.found_via == FoundVia.LOCAL
    assert empty_caches_except(warmed, n1={"r49": "n6"})  # nada apagado, nada aprendido


# --- Cache frio equivale ao algoritmo básico -----------------------------------------


@pytest.mark.parametrize("resource_id", ["r1", "r3", "r49", "r999"])
@pytest.mark.parametrize("ttl", [0, 1, 2, 3, 6])
def test_cold_informed_flooding_matches_basic(demo_network, resource_id, ttl):
    basic = Simulator(Network(demo_network.config)).search("n1", resource_id, ttl, "flooding")
    informed = Simulator(Network(demo_network.config)).search("n1", resource_id, ttl, "informed_flooding")
    assert sends(informed) == sends(basic)
    assert (informed.success, informed.owner_id, informed.unique_nodes) == (
        basic.success,
        basic.owner_id,
        basic.unique_nodes,
    )


@pytest.mark.parametrize("seed", range(30))
def test_cold_informed_random_walk_matches_basic_with_same_seed(demo_network, seed):
    basic = Simulator(Network(demo_network.config)).search("n1", "r49", 6, "random_walk", seed=seed)
    informed = Simulator(Network(demo_network.config)).search("n1", "r49", 6, "informed_random_walk", seed=seed)
    assert sends(informed) == sends(basic)
    assert informed.success == basic.success


# --- Persistência e reinicialização --------------------------------------------------


def test_cache_persists_across_simulators_on_same_network(warmed):
    result = Simulator(warmed).search("n1", "r49", 0, "informed_random_walk", seed=0)
    assert result.success and result.termination_reason == TerminationReason.LOCAL_CACHE_HIT


def test_clear_caches_resets_learning(warmed, sim):
    warmed.clear_caches()
    assert empty_caches_except(warmed)
    assert not sim.search("n1", "r49", 0, "informed_flooding").success


def test_new_network_from_same_config_starts_cold(warmed):
    assert empty_caches_except(Network(warmed.config))


def test_repeated_informed_searches_have_distinct_ids(warmed, sim):
    a = sim.search("n1", "r49", 0, "informed_flooding")
    b = sim.search("n1", "r49", 0, "informed_flooding")
    assert a.search_id != b.search_id and a.success and b.success
