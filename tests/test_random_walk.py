import itertools

import pytest
from helpers import ScriptedRng, sends

from p2p.config import config_from_dict
from p2p.metrics import EventType
from p2p.models import FoundVia, TerminationReason
from p2p.network import Network
from p2p.simulator import Simulator


def walk(network, node_id, resource_id, ttl, *, picks=None, seed=None):
    rng = ScriptedRng(picks) if picks is not None else None
    return Simulator(network).search(node_id, resource_id, ttl, "random_walk", seed=seed, rng=rng)


# --- §15.3: percursos de referência com sorteio controlado ----------------------------


def test_reference_walk_success(demo_network):
    result = walk(demo_network, "n1", "r49", 3, picks=["n2", "n4", "n6"])

    assert sends(result) == [
        ("QUERY", "n1", "n2", 2),
        ("QUERY", "n2", "n4", 1),
        ("QUERY", "n4", "n6", 0),
        ("RESPONSE", "n6", "n1", None),
    ]
    assert result.success
    assert result.owner_id == "n6" and result.responder_id == "n6"
    assert result.found_via == FoundVia.LOCAL
    assert result.query_messages == 3
    assert result.response_messages == 1
    assert result.total_messages == 4
    assert result.unique_nodes == 4
    assert result.involved_node_ids == ("n1", "n2", "n4", "n6")
    assert result.termination_reason == TerminationReason.RESPONSE_RECEIVED


def test_reference_walk_with_revisit_fails(demo_network):
    result = walk(demo_network, "n1", "r49", 3, picks=["n2", "n1", "n3"])

    assert sends(result) == [
        ("QUERY", "n1", "n2", 2),
        ("QUERY", "n2", "n1", 1),
        ("QUERY", "n1", "n3", 0),
    ]
    assert not result.success
    assert result.query_messages == 3
    assert result.response_messages == 0
    assert result.total_messages == 3
    assert result.unique_nodes == 3
    assert result.termination_reason == TerminationReason.EXHAUSTED


def test_revisit_is_processed_normally(demo_network):
    # Sem controle de duplicatas: n1 é consultado de novo ao ser revisitado.
    result = walk(demo_network, "n1", "r49", 3, picks=["n2", "n1", "n3"])
    lookups = [e.node_id for e in result.events if e.type == EventType.LOCAL_LOOKUP]
    assert lookups == ["n1", "n2", "n1", "n3"]
    assert result.duplicate_queries == 0


def test_returning_to_origin_is_not_success(demo_network):
    result = walk(demo_network, "n1", "r49", 2, picks=["n2", "n1"])
    assert not result.success
    assert result.query_messages == 2
    assert result.unique_nodes == 2


def test_choice_offered_sorted_neighbors(demo_network):
    rng = ScriptedRng(["n3", "n5", "n6"])
    Simulator(demo_network).search("n1", "r49", 3, "random_walk", rng=rng)
    assert rng.offered == [("n2", "n3"), ("n1", "n5"), ("n3", "n6")]


# --- TTL --------------------------------------------------------------------------------


def test_ttl_zero_local_hit(demo_network):
    result = walk(demo_network, "n1", "r1", 0)
    assert result.success and result.total_messages == 0 and result.unique_nodes == 1
    assert result.termination_reason == TerminationReason.LOCAL_HIT


def test_ttl_zero_remote_resource_fails(demo_network):
    result = walk(demo_network, "n1", "r49", 0)
    assert not result.success and result.total_messages == 0 and result.unique_nodes == 1


def test_last_hop_with_ttl_zero_still_looks_up(demo_network):
    result = walk(demo_network, "n1", "r3", 1, picks=["n2"])
    assert result.success and result.owner_id == "n2" and result.total_messages == 2


# --- Reprodutibilidade --------------------------------------------------------------


def test_same_seed_same_walk(demo_network):
    a = walk(demo_network, "n1", "r999", 8, seed=42)
    b = walk(Network(demo_network.config), "n1", "r999", 8, seed=42)
    assert sends(a) == sends(b)
    assert a.seed == b.seed == 42
    assert (a.query_messages, a.unique_nodes) == (b.query_messages, b.unique_nodes)


def test_different_seeds_produce_different_walks(demo_network):
    paths = {tuple(sends(walk(demo_network, "n1", "r999", 6, seed=s))) for s in range(20)}
    assert len(paths) > 1


def test_effective_seed_is_recorded_and_replayable(demo_network):
    first = walk(demo_network, "n1", "r999", 8)
    assert isinstance(first.seed, int)
    replay = walk(demo_network, "n1", "r999", 8, seed=first.seed)
    assert sends(replay) == sends(first)


# --- Limites da §11.4 em muitas execuções -------------------------------------------


@pytest.mark.parametrize("ttl", [0, 1, 2, 3, 5, 8])
@pytest.mark.parametrize("resource_id", ["r1", "r3", "r49", "r999"])
def test_walk_bounds(demo_network, ttl, resource_id):
    for seed in range(50):
        result = walk(demo_network, "n1", resource_id, ttl, seed=seed)
        assert result.query_messages <= ttl
        assert result.response_messages <= 1
        assert result.total_messages == result.query_messages + result.response_messages
        assert result.total_messages <= ttl + 1
        assert result.unique_nodes <= min(demo_network.num_nodes, ttl + 1)
        for kind, sender, recipient, msg_ttl in sends(result):
            if kind == "QUERY":
                assert demo_network.are_neighbors(sender, recipient)
            else:
                assert recipient == "n1"
        if result.success:
            assert resource_id in demo_network.resources_of(result.owner_id)
        else:
            assert result.response_messages == 0


def test_walk_steps_follow_ttl_and_chain(demo_network):
    result = walk(demo_network, "n1", "r999", 5, seed=7)
    queries = [(s, r, t) for kind, s, r, t in sends(result) if kind == "QUERY"]
    assert [t for _, _, t in queries] == [4, 3, 2, 1, 0]
    for (_, prev_recipient, _), (sender, _, _) in itertools.pairwise(queries):
        assert sender == prev_recipient  # uma única QUERY ativa por vez


def test_single_node_network():
    network = Network(
        config_from_dict(
            {"num_nodes": 1, "min_neighbors": 0, "max_neighbors": 0, "resources": {"n1": ["r1"]}, "edges": []}
        )
    )
    assert walk(network, "n1", "r1", 3).success
    miss = walk(network, "n1", "r2", 3)
    assert not miss.success and miss.total_messages == 0 and miss.unique_nodes == 1


def test_topology_unchanged_after_walk(demo_network):
    before = demo_network.edge_set()
    walk(demo_network, "n1", "r49", 3, picks=["n2", "n4", "n6"])
    assert demo_network.edge_set() == before
