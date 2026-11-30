import pytest

from p2p.simulator import SearchInputError, Simulator


@pytest.mark.parametrize(
    "node_id, resource_id, ttl, algo",
    [
        ("n99", "r49", 3, "flooding"),  # origem inexistente
        ("n1", "", 3, "flooding"),
        ("n1", "   ", 3, "flooding"),
        ("n1", "r49", -1, "flooding"),
        ("n1", "r49", True, "flooding"),
        ("n1", "r49", "3", "flooding"),
        ("n1", "r49", 3, "bfs"),
    ],
)
def test_invalid_search_parameters(demo_network, node_id, resource_id, ttl, algo):
    with pytest.raises(SearchInputError):
        Simulator(demo_network).search(node_id, resource_id, ttl, algo)


def test_unknown_resource_is_not_an_input_error(demo_network):
    result = Simulator(demo_network).search("n1", "nao-existe", 3, "flooding")
    assert not result.success


def test_search_state_cleared_after_operation(demo_network):
    Simulator(demo_network).search("n1", "r49", 3, "flooding")
    for node_id in demo_network.node_ids():
        assert demo_network._resolve(node_id).seen_queries == set()
