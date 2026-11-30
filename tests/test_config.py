import copy
import json
from pathlib import Path

import pytest

from p2p.config import ConfigError, build_nodes, config_from_dict, config_from_json, load_config

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "configs" / "demo_6.json"
INVALID = ROOT / "configs" / "invalid"


@pytest.fixture
def demo_data():
    return json.loads(DEMO.read_text(encoding="utf-8"))


def rejected_codes(data):
    with pytest.raises(ConfigError) as exc:
        config_from_dict(data)
    return exc.value.codes


# --- Configuração de referência -------------------------------------------------


def test_demo_6_loads():
    config = load_config(DEMO)
    assert config.num_nodes == 6
    assert config.graph.number_of_nodes() == 6
    assert config.graph.number_of_edges() == 6
    assert all(config.graph.degree(n) == 2 for n in config.graph.nodes)
    assert config.resources["n6"] == frozenset({"r49", "r72"})


def test_build_nodes_from_demo():
    nodes = build_nodes(load_config(DEMO))
    assert set(nodes) == {"n1", "n2", "n3", "n4", "n5", "n6"}
    assert nodes["n1"].neighbors == ("n2", "n3")
    assert nodes["n6"].neighbors == ("n4", "n5")
    assert nodes["n1"].has_resource("r1")
    assert not nodes["n1"].has_resource("r49")
    assert all(node.cache == {} and node.seen_queries == set() for node in nodes.values())


def test_nodes_have_independent_state():
    nodes = build_nodes(load_config(DEMO))
    nodes["n1"].learn("r49", "n6")
    nodes["n1"].mark_seen("search-1")
    assert nodes["n1"].lookup_cache("r49") == "n6"
    assert nodes["n1"].has_seen("search-1")
    for other in ("n2", "n3", "n4", "n5", "n6"):
        assert nodes[other].lookup_cache("r49") is None
        assert not nodes[other].has_seen("search-1")


def test_rebuilding_nodes_starts_with_empty_cache():
    config = load_config(DEMO)
    first = build_nodes(config)
    first["n1"].learn("r49", "n6")
    assert build_nodes(config)["n1"].cache == {}


# --- Quatro validações obrigatórias (PDF p. 8) -----------------------------------


def test_rejects_disconnected_network(demo_data):
    data = copy.deepcopy(demo_data)
    # Dois triângulos isolados: graus válidos, mas rede particionada.
    data["max_neighbors"] = 2
    data["edges"] = [["n1", "n2"], ["n2", "n3"], ["n3", "n1"], ["n4", "n5"], ["n5", "n6"], ["n6", "n4"]]
    assert rejected_codes(data) == {"disconnected"}


def test_rejects_degree_below_min(demo_data):
    data = copy.deepcopy(demo_data)
    data["edges"].remove(["n5", "n6"])  # caminho n5-n3-n1-n2-n4-n6: extremos com grau 1
    assert rejected_codes(data) == {"degree_below_min"}


def test_rejects_degree_above_max(demo_data):
    data = copy.deepcopy(demo_data)
    data["max_neighbors"] = 2
    data["edges"].append(["n1", "n6"])
    assert rejected_codes(data) == {"degree_above_max"}


def test_rejects_node_without_resources(demo_data):
    data = copy.deepcopy(demo_data)
    data["resources"]["n4"] = []
    assert rejected_codes(data) == {"empty_resources"}


def test_rejects_self_loop(demo_data):
    data = copy.deepcopy(demo_data)
    data["edges"].append(["n3", "n3"])
    assert rejected_codes(data) == {"self_loop"}


# --- Validações complementares ---------------------------------------------------


def test_rejects_unknown_endpoint(demo_data):
    data = copy.deepcopy(demo_data)
    data["edges"].append(["n1", "n99"])
    assert rejected_codes(data) == {"unknown_endpoint"}


@pytest.mark.parametrize("extra", [["n1", "n2"], ["n2", "n1"]])
def test_rejects_duplicate_edge_including_inverted(demo_data, extra):
    data = copy.deepcopy(demo_data)
    data["edges"].append(extra)
    assert rejected_codes(data) == {"duplicate_edge"}


def test_rejects_num_nodes_mismatch(demo_data):
    data = copy.deepcopy(demo_data)
    data["num_nodes"] = 7
    assert rejected_codes(data) == {"num_nodes_mismatch"}


@pytest.mark.parametrize("field", ["num_nodes", "min_neighbors", "max_neighbors", "resources", "edges"])
def test_rejects_missing_field(demo_data, field):
    data = copy.deepcopy(demo_data)
    del data[field]
    assert rejected_codes(data) == {"missing_field"}


@pytest.mark.parametrize("value", [True, 6.0, "6", None])
def test_rejects_non_integer_num_nodes(demo_data, value):
    data = copy.deepcopy(demo_data)
    data["num_nodes"] = value
    assert "invalid_type" in rejected_codes(data)


@pytest.mark.parametrize(
    "min_n, max_n",
    [(-1, 3), (3, 2), (2, 6)],  # negativo, min > max, max > num_nodes - 1
)
def test_rejects_invalid_neighbor_limits(demo_data, min_n, max_n):
    data = copy.deepcopy(demo_data)
    data["min_neighbors"] = min_n
    data["max_neighbors"] = max_n
    assert "invalid_value" in rejected_codes(data)


def test_rejects_duplicate_resource_in_same_node(demo_data):
    data = copy.deepcopy(demo_data)
    data["resources"]["n1"] = ["r1", "r1"]
    assert rejected_codes(data) == {"duplicate_resource"}


@pytest.mark.parametrize("bad", ["", "   ", 7, None])
def test_rejects_invalid_resource_id(demo_data, bad):
    data = copy.deepcopy(demo_data)
    data["resources"]["n1"] = ["r1", bad]
    assert rejected_codes(data) == {"invalid_value"}


def test_accepts_resource_replicated_across_nodes(demo_data):
    data = copy.deepcopy(demo_data)
    data["resources"]["n2"] = ["r3", "r49"]
    config = config_from_dict(data)
    assert "r49" in config.resources["n2"] and "r49" in config.resources["n6"]


@pytest.mark.parametrize("bad_edge", [["n1"], ["n1", "n2", "n3"], "n1, n2", ["n1", 2]])
def test_rejects_malformed_edge(demo_data, bad_edge):
    data = copy.deepcopy(demo_data)
    data["edges"].append(bad_edge)
    assert rejected_codes(data) == {"invalid_type"}


def test_rejects_non_object_root():
    with pytest.raises(ConfigError) as exc:
        config_from_json("[1, 2, 3]")
    assert exc.value.codes == {"invalid_type"}


def test_rejects_malformed_json():
    with pytest.raises(ConfigError) as exc:
        config_from_json('{"num_nodes": 6,')
    assert exc.value.codes == {"invalid_json"}


def test_rejects_duplicate_json_key():
    text = '{"num_nodes": 1, "min_neighbors": 0, "max_neighbors": 0, "resources": {"n1": ["r1"], "n1": ["r2"]}, "edges": []}'
    with pytest.raises(ConfigError) as exc:
        config_from_json(text)
    assert exc.value.codes == {"duplicate_key"}


def test_rejects_missing_file(tmp_path):
    with pytest.raises(ConfigError) as exc:
        load_config(tmp_path / "nao_existe.json")
    assert exc.value.codes == {"file_not_found"}


def test_reports_all_issues_together(demo_data):
    data = copy.deepcopy(demo_data)
    data["resources"]["n4"] = []
    data["edges"].append(["n3", "n3"])
    assert rejected_codes(data) == {"empty_resources", "self_loop"}


def test_error_message_is_readable(demo_data):
    data = copy.deepcopy(demo_data)
    data["edges"].append(["n3", "n3"])
    with pytest.raises(ConfigError) as exc:
        config_from_dict(data, source="teste.json")
    assert "teste.json" in str(exc.value)
    assert "n3" in str(exc.value)


# --- Caso especial: rede de um nó -------------------------------------------------


def test_single_node_network_is_valid():
    config = config_from_dict(
        {"num_nodes": 1, "min_neighbors": 0, "max_neighbors": 0, "resources": {"n1": ["r1"]}, "edges": []}
    )
    nodes = build_nodes(config)
    assert nodes["n1"].neighbors == ()


# --- Fixtures em configs/invalid/ --------------------------------------------------

EXPECTED_INVALID = {
    "disconnected.json": {"disconnected"},
    "degree_below_min.json": {"degree_below_min"},
    "degree_above_max.json": {"degree_above_max"},
    "empty_resources.json": {"empty_resources"},
    "self_loop.json": {"self_loop"},
    "unknown_endpoint.json": {"unknown_endpoint"},
    "duplicate_edge.json": {"duplicate_edge"},
    "num_nodes_mismatch.json": {"num_nodes_mismatch"},
    "duplicate_key.json": {"duplicate_key"},
    "malformed.json": {"invalid_json"},
}


def test_every_invalid_fixture_is_covered():
    assert {p.name for p in INVALID.glob("*.json")} == set(EXPECTED_INVALID)


@pytest.mark.parametrize("name, codes", sorted(EXPECTED_INVALID.items()))
def test_invalid_fixture_rejected(name, codes):
    with pytest.raises(ConfigError) as exc:
        load_config(INVALID / name)
    assert exc.value.codes == codes
