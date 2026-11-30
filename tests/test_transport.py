import pytest

from p2p.metrics import EventType
from p2p.models import Algorithm, FoundVia, QueryMessage, ResponseMessage, TerminationReason
from p2p.simulator import SearchContext, TransportError


@pytest.fixture
def ctx(demo_network):
    """Operação ativa: n1 busca r49 com TTL 3."""
    return SearchContext(
        demo_network,
        search_id="search-001",
        origin_id="n1",
        resource_id="r49",
        ttl=3,
        algo=Algorithm.FLOODING,
    )


def query(sender, recipient, ttl=2, **overrides):
    fields = dict(
        search_id="search-001",
        origin_id="n1",
        sender_id=sender,
        recipient_id=recipient,
        resource_id="r49",
        ttl=ttl,
        algo=Algorithm.FLOODING,
    )
    fields.update(overrides)
    return QueryMessage(**fields)


def response(sender="n6", recipient="n1", **overrides):
    fields = dict(
        search_id="search-001",
        origin_id="n1",
        sender_id=sender,
        recipient_id=recipient,
        resource_id="r49",
        owner_id="n6",
        found_via=FoundVia.LOCAL,
    )
    fields.update(overrides)
    return ResponseMessage(**fields)


def assert_no_send(ctx):
    assert ctx.metrics.total_messages == 0
    assert ctx.metrics.involved_node_ids == {"n1"}
    assert not ctx.has_pending()


# --- Critério do C2: RESPONSE direta funciona, QUERY entre não vizinhos não --------


def test_direct_response_to_non_neighbor_origin(demo_network, ctx):
    edges_before = demo_network.edge_set()
    assert not demo_network.are_neighbors("n6", "n1")

    ctx.send_response("n6", "n1", response())
    assert ctx.metrics.response_messages == 1
    assert ctx.metrics.total_messages == 1
    assert ctx.metrics.involved_node_ids == {"n1", "n6"}

    ctx.deliver_next()
    assert ctx.success and ctx.owner_id == "n6" and ctx.responder_id == "n6"
    assert ctx.termination_reason == TerminationReason.RESPONSE_RECEIVED
    assert ctx.metrics.total_messages == 1  # entrega não recontabiliza

    assert demo_network.edge_set() == edges_before
    assert demo_network.neighbors_of("n1") == ("n2", "n3")
    assert demo_network.neighbors_of("n6") == ("n4", "n5")


def test_query_between_non_neighbors_is_rejected(ctx):
    with pytest.raises(TransportError, match="não são vizinhos"):
        ctx.send_query("n6", "n1", query("n6", "n1"))
    assert_no_send(ctx)


def test_query_between_neighbors_is_accepted(ctx):
    ctx.send_query("n1", "n2", query("n1", "n2"))
    assert ctx.metrics.query_messages == 1
    assert ctx.metrics.involved_node_ids == {"n1", "n2"}
    assert ctx.pending == (query("n1", "n2"),)


def test_response_to_node_other_than_origin_is_rejected(ctx):
    with pytest.raises(TransportError, match="origem"):
        ctx.send_response("n6", "n2", response(recipient="n2"))
    with pytest.raises(TransportError, match="origem"):
        ctx.send_response("n6", "n2", response())
    assert_no_send(ctx)


def test_origin_cannot_respond_to_itself(ctx):
    with pytest.raises(TransportError):
        ctx.send_response("n1", "n1", response(sender="n1", owner_id="n1"))
    assert_no_send(ctx)


@pytest.mark.parametrize(
    "overrides",
    [
        {"search_id": "outra-busca"},
        {"origin_id": "n2"},
        {"resource_id": "r1"},
        {"algo": Algorithm.RANDOM_WALK},
        {"ttl": -1},
        {"ttl": 3},  # não pode chegar com TTL maior ou igual ao inicial
    ],
)
def test_query_inconsistent_with_operation_is_rejected(ctx, overrides):
    with pytest.raises(TransportError):
        ctx.send_query("n1", "n2", query("n1", "n2", **overrides))
    assert_no_send(ctx)


def test_query_sender_must_match_message(ctx):
    with pytest.raises(TransportError):
        ctx.send_query("n1", "n2", query("n2", "n1"))
    assert_no_send(ctx)


def test_message_type_is_checked(ctx):
    with pytest.raises(TransportError):
        ctx.send_query("n6", "n1", response())
    with pytest.raises(TransportError):
        ctx.send_response("n1", "n1", query("n1", "n2"))
    assert_no_send(ctx)


def test_unknown_node_is_rejected(ctx):
    with pytest.raises(TransportError):
        ctx.send_response("n99", "n1", response(sender="n99"))
    with pytest.raises(TransportError):
        ctx.send_response("n6", "n1", response(owner_id="n99"))
    assert_no_send(ctx)


def test_queue_is_fifo(ctx):
    first, second = query("n1", "n2"), query("n1", "n3")
    ctx.send_query("n1", "n2", first)
    ctx.send_query("n1", "n3", second)
    ctx.send_response("n6", "n1", response())
    assert ctx.pending == (first, second, response())


def test_finish_discards_pending_and_blocks_new_sends(ctx):
    ctx.send_query("n1", "n2", query("n1", "n2"))
    ctx.send_response("n6", "n1", response())
    ctx.finish(TerminationReason.EXHAUSTED)

    assert ctx.pending_at_stop == 2
    assert not ctx.has_pending()
    assert ctx.metrics.total_messages == 2
    with pytest.raises(TransportError, match="encerrada"):
        ctx.send_query("n1", "n3", query("n1", "n3"))
    assert ctx.metrics.total_messages == 2


def test_first_response_wins(ctx):
    ctx.send_response("n6", "n1", response())
    ctx.send_response("n2", "n1", response(sender="n2", owner_id="n6", found_via=FoundVia.CACHE))
    ctx.deliver_next()
    assert ctx.responder_id == "n6"
    assert ctx.pending_at_stop == 1
    assert ctx.metrics.response_messages == 2


def test_events_carry_cumulative_counters(ctx):
    ctx.send_query("n1", "n2", query("n1", "n2"))
    ctx.send_response("n6", "n1", response())
    ctx.finish(TerminationReason.EXHAUSTED)

    types = [e.type for e in ctx.log.events]
    assert types == [EventType.QUERY_SENT, EventType.RESPONSE_SENT, EventType.SEARCH_FINISHED]
    assert [e.total_messages for e in ctx.log.events] == [1, 2, 2]
    assert [e.sequence for e in ctx.log.events] == [1, 2, 3]
    assert ctx.log.events[0].ttl == 2


def test_disabled_log_keeps_counters(demo_network):
    ctx = SearchContext(
        demo_network, search_id="s", origin_id="n1", resource_id="r49", ttl=3,
        algo=Algorithm.FLOODING, log_enabled=False,
    )
    ctx.send_response("n6", "n1", response(search_id="s"))
    ctx.deliver_next()
    assert ctx.log.events == []
    assert ctx.metrics.total_messages == 1 and ctx.success
