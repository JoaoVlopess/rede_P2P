"""Gerador de topologias, executor e gráficos dos experimentos (docs/README.md §17)."""

import csv
import json

import networkx as nx
import pytest

from experiments import generate_configs, plot, run
from experiments.generate_configs import MISSING_RESOURCE, REPLICATED_RESOURCE, TOPOLOGIES, generate
from p2p.config import load_config


@pytest.fixture(scope="module")
def small_bench(tmp_path_factory):
    out = tmp_path_factory.mktemp("configs")
    manifest = generate(out, 2026, sizes=(12, 30))
    return out, manifest


# --- Gerador -----------------------------------------------------------------------------


def test_generated_configs_pass_program_validator(small_bench):
    out, manifest = small_bench
    assert len(manifest["configs"]) == 2 * sum(spec.seeds for spec in TOPOLOGIES.values())
    for entry in manifest["configs"]:
        config = load_config(out / "benchmark" / entry["file"])
        spec = TOPOLOGIES[entry["topology"]]
        degrees = [config.graph.degree(n) for n in config.graph]
        assert spec.min_neighbors <= min(degrees) and max(degrees) <= spec.max_neighbors
        assert config.graph.number_of_edges() == entry["num_nodes"] * spec.target_avg_degree // 2
        assert entry["num_edges"] == config.graph.number_of_edges()


def test_resources_unique_replicated_and_missing(small_bench):
    out, manifest = small_bench
    for entry in manifest["configs"]:
        config = load_config(out / "benchmark" / entry["file"])
        holders = sorted(n for n, r in config.resources.items() if REPLICATED_RESOURCE in r)
        assert holders == sorted(entry["replica_holders"])
        assert len(holders) == max(2, entry["num_nodes"] // 10)
        assert all(f"r{n[1:]}" in r for n, r in config.resources.items())
        assert all(MISSING_RESOURCE not in r for r in config.resources.values())


def test_query_categories_match_true_distances(small_bench):
    out, manifest = small_bench
    for entry in manifest["configs"]:
        config = load_config(out / "benchmark" / entry["file"])
        for q in entry["queries"]:
            dist = nx.single_source_shortest_path_length(config.graph, q["origin"])
            owners = [n for n, r in config.resources.items() if q["resource"] in r]
            expected = min((dist[o] for o in owners), default=None)
            assert q["nearest_owner_distance"] == expected
            assert q["origin"] not in entry["replica_holders"]
            match q["category"]:
                case "local":
                    assert expected == 0
                case "near":
                    assert expected in (1, 2)
                case "far":
                    assert expected == max(dist.values())
                case "replicated":
                    assert q["resource"] == REPLICATED_RESOURCE and expected >= 1
                case "nonexistent":
                    assert expected is None


def test_generation_is_deterministic(tmp_path):
    a = generate(tmp_path / "a", 7, sizes=(12,))
    b = generate(tmp_path / "b", 7, sizes=(12,))
    assert a == b
    for entry in a["configs"]:
        assert (tmp_path / "a/benchmark" / entry["file"]).read_bytes() == (
            tmp_path / "b/benchmark" / entry["file"]
        ).read_bytes()
    c = generate(tmp_path / "c", 8, sizes=(12,))
    assert [e["network_seed"] for e in c["configs"]] != [e["network_seed"] for e in a["configs"]]


@pytest.mark.parametrize("hash_seeds", [("1", "2")])
def test_pipeline_reproducible_across_processes(tmp_path, hash_seeds):
    """Mesma entrada => mesmos arquivos e mesmo CSV, mesmo com hash de strings diferente por processo."""
    import os
    import subprocess
    import sys

    outputs = []
    for h in hash_seeds:
        base = tmp_path / f"h{h}"
        env = os.environ | {"PYTHONHASHSEED": h}
        common = {"env": env, "check": True, "capture_output": True}
        subprocess.run(
            [sys.executable, "-m", "experiments.generate_configs", "--output", str(base / "configs"), "--seed", "5"],
            **common,
        )
        subprocess.run(
            [sys.executable, "-m", "experiments.run", "--configs", str(base / "configs"), "--output",
             str(base / "raw"), "--trials", "2", "--ttls", "4", "--only", "sparse_30_s1", "dense_12_s2",
             "--workers", "1"],
            **common,
        )  # fmt: skip
        outputs.append(base)
    a, b = outputs
    for f in sorted((a / "configs/benchmark").iterdir()):
        assert f.read_bytes() == (b / "configs/benchmark" / f.name).read_bytes(), f.name
    assert (a / "raw/searches.csv").read_bytes() == (b / "raw/searches.csv").read_bytes()


def test_derive_seed_is_stable():
    assert generate_configs.derive_seed(2026, "E1", "ring_12", 0, 2, 0) == generate_configs.derive_seed(
        2026, "E1", "ring_12", 0, 2, 0
    )
    assert generate_configs.derive_seed(1, "x") != generate_configs.derive_seed(2, "x")


# --- Executor ----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def small_rows(small_bench):
    out, manifest = small_bench
    entry = next(e for e in manifest["configs"] if e["name"] == "sparse_12_s1")
    return entry, run.run_config(entry, out / "benchmark", trials=3, base_seed=2026, ttls=(2, 4))


def test_row_counts(small_rows):
    entry, rows = small_rows
    runs_per_scenario = 1 + 3  # flooding 1x + random_walk com 3 seeds
    assert len(rows) == len(entry["queries"]) * 2 * runs_per_scenario
    assert all(set(r) == set(run.FIELDS) for r in rows)
    assert {r["algorithm"] for r in rows} == {"flooding", "random_walk"}


def test_flooding_has_no_seed_and_walks_use_distinct_seeds(small_rows):
    _, rows = small_rows
    assert all(r["walk_seed"] is None for r in rows if r["algorithm"] == "flooding")
    seeds = {r["walk_seed"] for r in rows if r["algorithm"] == "random_walk"}
    assert len(seeds) == sum(1 for r in rows if r["algorithm"] == "random_walk")


def test_run_is_reproducible(small_bench, small_rows):
    out, _ = small_bench
    entry, rows = small_rows
    again = run.run_config(entry, out / "benchmark", trials=3, base_seed=2026, ttls=(2, 4))
    assert again == rows


def test_end_to_end_cli(small_bench, tmp_path, capsys):
    out, _ = small_bench
    raw = tmp_path / "raw"
    code = run.main(
        ["--configs", str(out), "--output", str(raw), "--trials", "2", "--ttls", "2", "8",
         "--only", "ring_12", "sparse_30_s1", "dense_12_s1", "--workers", "1"]
    )  # fmt: skip
    assert code == 0
    manifest = json.loads((raw / "manifest.json").read_text())
    assert [c["name"] for c in manifest["configs"]] == ["ring_12", "sparse_30_s1", "dense_12_s1"]
    with (raw / "searches.csv").open() as fh:
        reader = csv.DictReader(fh)
        assert reader.fieldnames == run.FIELDS
        assert sum(1 for _ in reader) == manifest["rows"]

    assert plot.main(["--input", str(raw / "searches.csv"), "--output", str(tmp_path)]) == 0
    charts = sorted(p.name for p in (tmp_path / "charts").glob("*.png"))
    assert len(charts) == 4
    tables = {p.name for p in (tmp_path / "tables").glob("*.csv")}
    assert tables == {
        "by_category.csv", "remote_by_size.csv", "remote_by_topology.csv",
        "nonexistent_cost.csv", "slide_overview_ttl8.csv",
    }  # fmt: skip


def test_success_conditioned_mean_is_na_without_success(tmp_path):
    import pandas as pd

    df = pd.DataFrame(
        {
            "topology": ["ring", "ring"],
            "algorithm": ["flooding", "flooding"],
            "success": [False, False],
            "total_messages": [4, 6],
            "query_messages": [4, 6],
            "response_messages": [0, 0],
            "unique_nodes": [3, 4],
            "duplicate_queries": [0, 0],
            "pending_at_stop": [0, 0],
        }
    )
    table = plot.aggregate(df, ["topology", "algorithm"])
    assert pd.isna(table.loc[0, "mean_messages_when_success"])
    assert table.loc[0, "success_rate"] == 0
    table.to_csv(tmp_path / "t.csv", index=False, na_rep="N/A")
    assert "N/A" in (tmp_path / "t.csv").read_text()
