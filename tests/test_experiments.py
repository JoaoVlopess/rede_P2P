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


def test_cold_query_categories_match_true_distances(small_bench):
    out, manifest = small_bench
    for entry in manifest["configs"]:
        config = load_config(out / "benchmark" / entry["file"])
        for q in entry["cold_queries"]:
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


def test_warm_workload_shape(small_bench):
    _, manifest = small_bench
    for entry in manifest["configs"]:
        w = entry["warm_workload"]
        assert len(w["hot_resources"]) == 3 and REPLICATED_RESOURCE in w["hot_resources"]
        assert set(w["repeated_origins"]) <= {q["origin"] for q in w["warmup"]}
        assert not set(w["new_origins"]) & {q["origin"] for q in w["warmup"]}
        assert all(q["nearest_owner_distance"] >= 1 for q in w["warmup"] + w["measurement"])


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
    runs_per_scenario = 1 + 1 + 3 + 3  # flooding, informed_flooding, 3 seeds × 2 passeios
    cold = [r for r in rows if r["experiment_id"] == "E1_cold"]
    assert len(cold) == len(entry["cold_queries"]) * 2 * runs_per_scenario
    w = entry["warm_workload"]
    warm = [r for r in rows if r["experiment_id"] == "E2_warm"]
    assert len(warm) == 2 * runs_per_scenario * (len(w["warmup"]) + len(w["measurement"]))
    assert all(set(r) == set(run.FIELDS) for r in rows)


def test_cold_informed_equals_basic_and_seeds_shared(small_rows):
    _, rows = small_rows
    cold = [r for r in rows if r["experiment_id"] == "E1_cold"]

    def index(algo):
        return {
            (r["origin"], r["resource"], r["ttl"], r["trial"]): r
            for r in cold
            if r["algorithm"] == algo
        }

    for basic, informed in [("flooding", "informed_flooding"), ("random_walk", "informed_random_walk")]:
        a, b = index(basic), index(informed)
        assert a.keys() == b.keys()
        for key in a:
            for field in ("success", "owner", "total_messages", "unique_nodes", "walk_seed"):
                assert a[key][field] == b[key][field]
    assert all(r["walk_seed"] is None for r in cold if "flooding" in r["algorithm"])


def test_warm_basic_never_hits_cache(small_rows):
    _, rows = small_rows
    warm = [r for r in rows if r["experiment_id"] == "E2_warm"]
    assert all(r["cache_hits"] == 0 for r in warm if not r["algorithm"].startswith("informed"))
    assert any(r["cache_hits"] > 0 for r in warm if r["algorithm"] == "informed_flooding")
    assert all(r["ttl"] == 16 for r in warm if r["phase"] == "warmup")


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
        assert sum(1 for _ in reader) == manifest["rows"]["total"]

    assert plot.main(["--input", str(raw / "searches.csv"), "--output", str(tmp_path)]) == 0
    charts = sorted(p.name for p in (tmp_path / "charts").glob("*.png"))
    assert len(charts) == 5
    tables = {p.name for p in (tmp_path / "tables").glob("*.csv")}
    assert {"cold_by_category.csv", "warm_measurement.csv", "slide_overview_ttl8.csv"} <= tables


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
            "cache_hits": [0, 0],
        }
    )
    table = plot.aggregate(df, ["topology", "algorithm"])
    assert pd.isna(table.loc[0, "mean_messages_when_success"])
    assert table.loc[0, "success_rate"] == 0
    table.to_csv(tmp_path / "t.csv", index=False, na_rep="N/A")
    assert "N/A" in (tmp_path / "t.csv").read_text()
