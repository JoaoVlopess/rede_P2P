import pytest

from p2p.config import config_from_dict
from p2p.metrics import EventType
from p2p.models import Algorithm, FoundVia, TerminationReason
from p2p.network import Network
from p2p.simulator import Simulator


def flood(network, node_id, resource_id, ttl):
    return Simulator(network).search(node_id, resource_id, ttl, "flooding")


def sends(result):
    """(tipo, remetente, destinatário, ttl) de cada envio, em ordem."""
    return [
        ("QUERY" if e.type == EventType.QUERY_SENT else "RESPONSE", e.sender_id, e.recipient_id, e.ttl)
        for e in result.events
        if e.type in (EventType.QUERY_SENT, EventType.RESPONSE_SENT)
    ]


def assert_invariants(network, result):
    assert result.total_messages == result.query_messages + result.response_messages
    assert 1 <= result.unique_nodes <= network.num_nodes
    assert result.unique_nodes == len(result.involved_node_ids)
    assert result.node_id in result.involved_node_ids
    for kind, sender, recipient, ttl in sends(result):
        if kind == "QUERY":
            assert network.are_neighbors(sender, recipient)
            assert 0 <= ttl < result.ttl
        else:
            assert recipient == result.node_id
    if result.success:
        assert result.resource_id in network.resources_of(result.owner_id)
    else:
        assert result.owner_id is None and result.response_messages == 0
    # Cada nó processa no máximo uma QUERY inédita por operação.
    lookups = [e.node_id for e in result.events if e.type == EventType.LOCAL_LOOKUP]
    assert len(lookups) == len(set(lookups))


# --- §15.2: exemplo de referência ---------------------------------------------------


def test_reference_flooding_n1_r49_ttl3(demo_network):
    result = flood(demo_network, "n1", "r49", 3)

    assert sends(result) == [
        ("QUERY", "n1", "n2", 2),
        ("QUERY", "n1", "n3", 2),
        ("QUERY", "n2", "n4", 1),
        ("QUERY", "n3", "n5", 1),
        ("QUERY", "n4", "n6", 0),
        ("QUERY", "n5", "n6", 0),
        ("RESPONSE", "n6", "n1", None),
    ]
    assert result.success
    assert result.owner_id == "n6" and result.responder_id == "n6"
    assert result.found_via == FoundVia.LOCAL
    assert result.query_messages == 6
    assert result.response_messages == 1
    assert result.total_messages == 7
    assert result.unique_nodes == 6
    assert result.duplicate_queries == 1
    assert result.termination_reason == TerminationReason.RESPONSE_RECEIVED
    assert result.pending_at_stop == 0
    assert_invariants(demo_network, result)


def test_reference_duplicate_delivered_before_response(demo_network):
    result = flood(demo_network, "n1", "r49", 3)
    tail = [(e.type, e.node_id) for e in result.events][-4:]
    assert tail == [
        (EventType.QUERY_RECEIVED, "n6"),
        (EventType.DUPLICATE_DROPPED, "n6"),
        (EventType.RESPONSE_RECEIVED, "n1"),
        (EventType.SEARCH_FINISHED, "n1"),
    ]


# --- §15.4: casos de TTL ------------------------------------------------------------


def test_insufficient_ttl(demo_network):
    result = flood(demo_network, "n1", "r49", 2)
    assert not result.success
    assert result.query_messages == 4
    assert result.response_messages == 0
    assert result.total_messages == 4
    assert result.unique_nodes == 5
    assert result.termination_reason == TerminationReason.EXHAUSTED
    assert_invariants(demo_network, result)


def test_ttl_zero_local_hit(demo_network):
    result = flood(demo_network, "n1", "r1", 0)
    assert result.success and result.owner_id == "n1" and result.responder_id == "n1"
    assert result.total_messages == 0
    assert result.unique_nodes == 1
    assert result.termination_reason == TerminationReason.LOCAL_HIT


def test_local_hit_ignores_ttl(demo_network):
    result = flood(demo_network, "n1", "r1", 5)
    assert result.success and result.total_messages == 0
    assert result.termination_reason == TerminationReason.LOCAL_HIT


def test_ttl_zero_remote_resource_fails(demo_network):
    result = flood(demo_network, "n1", "r49", 0)
    assert not result.success
    assert result.total_messages == 0
    assert result.unique_nodes == 1
    assert result.termination_reason == TerminationReason.EXHAUSTED


def test_ttl_zero_receiver_looks_up_but_does_not_forward(demo_network):
    # Com TTL 1, n2 e n3 chegam com TTL 0: consultam localmente e não retransmitem.
    result = flood(demo_network, "n1", "r3", 1)
    assert result.success and result.owner_id == "n2"
    assert result.query_messages == 2 and result.response_messages == 1

    result = flood(demo_network, "n1", "r5", 1)
    assert not result.success
    assert result.query_messages == 2
    exhausted = {e.node_id for e in result.events if e.type == EventType.TTL_EXHAUSTED}
    assert exhausted == {"n2", "n3"}


def test_copies_keep_origin_and_have_independent_ttl(demo_network):
    result = flood(demo_network, "n1", "r49", 3)
    queries = [e for e in result.events if e.type == EventType.QUERY_SENT]
    assert {e.search_id for e in queries} == {result.search_id}
    first_hop = [(e.recipient_id, e.ttl) for e in queries if e.sender_id == "n1"]
    assert first_hop == [("n2", 2), ("n3", 2)]


def test_does_not_send_back_to_immediate_sender(demo_network):
    result = flood(demo_network, "n1", "r49", 3)
    pairs = [(s, r) for kind, s, r, _ in sends(result) if kind == "QUERY"]
    for sender, recipient in pairs:
        assert (recipient, sender) not in pairs[: pairs.index((sender, recipient))]


# --- Recursos inexistentes, ciclos e replicação --------------------------------------


def test_nonexistent_resource_is_finite_and_fails(demo_network):
    result = flood(demo_network, "n1", "r999", 50)
    assert not result.success
    assert result.termination_reason == TerminationReason.EXHAUSTED
    assert result.processed_node_ids == ("n1", "n2", "n3", "n4", "n5", "n6")
    # n6 recebe de n4 e encaminha a n5, que já processou a busca; n6 recebe também de n5.
    assert result.query_messages == 7
    assert result.duplicate_queries == 2
    assert_invariants(demo_network, result)


def test_cycle_duplicates_counted_as_sent(demo_network):
    result = flood(demo_network, "n1", "r999", 50)
    dropped = [e for e in result.events if e.type == EventType.DUPLICATE_DROPPED]
    assert len(dropped) == result.duplicate_queries
    assert result.processed_query_events == result.query_messages


@pytest.fixture
def competition_network():
    """o tem dois proprietários de rx na primeira camada (a, b) e um ramo extra (c -> d, e)."""
    return Network(
        config_from_dict(
            {
                "num_nodes": 6,
                "min_neighbors": 1,
                "max_neighbors": 3,
                "resources": {
                    "o": ["r0"],
                    "a": ["rx"],
                    "b": ["rx"],
                    "c": ["r3"],
                    "d": ["r4"],
                    "e": ["r5"],
                },
                "edges": [["o", "a"], ["o", "b"], ["o", "c"], ["c", "d"], ["c", "e"]],
            }
        )
    )


def test_concurrent_responses_first_delivered_wins(competition_network):
    result = flood(competition_network, "o", "rx", 3)

    assert sends(result) == [
        ("QUERY", "o", "a", 2),
        ("QUERY", "o", "b", 2),
        ("QUERY", "o", "c", 2),
        ("RESPONSE", "a", "o", None),
        ("RESPONSE", "b", "o", None),
        ("QUERY", "c", "d", 1),
        ("QUERY", "c", "e", 1),
    ]
    types = [e.type for e in result.events]
    assert types.count(EventType.RESPONSE_SENT) == 2
    assert types.count(EventType.RESPONSE_RECEIVED) == 1

    assert result.owner_id == "a" and result.responder_id == "a"
    assert result.query_messages == 5
    assert result.response_messages == 2
    assert result.total_messages == 7
    assert result.pending_at_stop == 3  # RESPONSE de b e QUERYs para d, e
    assert result.unique_nodes == 6  # d e e são destinatários de envios já feitos
    assert "d" not in result.processed_node_ids

    finished = next(e for e in result.events if e.type == EventType.SEARCH_FINISHED)
    assert finished.total_messages == 7
    assert result.events[-1] is finished  # nada é processado após o encerramento
    assert_invariants(competition_network, result)


def test_replicated_resource_returns_a_valid_owner(competition_network):
    result = flood(competition_network, "c", "rx", 2)
    assert result.success and result.owner_id in {"a", "b"}


# --- Isolamento entre operações ------------------------------------------------------


def test_successive_searches_are_independent(demo_network):
    sim = Simulator(demo_network)
    first = sim.search("n1", "r49", 3, "flooding")
    second = sim.search("n1", "r49", 3, "flooding")
    assert first.search_id != second.search_id
    assert first.to_dict() | {"search_id": None, "events": None} == second.to_dict() | {
        "search_id": None,
        "events": None,
    }


def test_topology_unchanged_after_search(demo_network):
    before = demo_network.edge_set()
    flood(demo_network, "n1", "r49", 3)
    assert demo_network.edge_set() == before


def test_disabled_log_gives_same_metrics(demo_network):
    logged = flood(demo_network, "n1", "r49", 3)
    silent = Simulator(demo_network, log_events=False).search("n1", "r49", 3, "flooding")
    assert silent.events == ()
    for field in ("query_messages", "response_messages", "unique_nodes", "duplicate_queries", "owner_id"):
        assert getattr(silent, field) == getattr(logged, field)


def test_flooding_is_not_stochastic(demo_network):
    result = Simulator(demo_network).search("n1", "r49", 3, Algorithm.FLOODING, seed=42)
    assert result.seed is None


def test_single_node_network():
    network = Network(
        config_from_dict(
            {"num_nodes": 1, "min_neighbors": 0, "max_neighbors": 0, "resources": {"n1": ["r1"]}, "edges": []}
        )
    )
    hit = flood(network, "n1", "r1", 3)
    miss = flood(network, "n1", "r2", 3)
    assert hit.success and hit.total_messages == 0 and hit.unique_nodes == 1
    assert not miss.success and miss.total_messages == 0 and miss.unique_nodes == 1
