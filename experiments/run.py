"""Executa os experimentos comparativos (docs/README.md §17.3–§17.5).

    python -m experiments.run --configs configs --output results/raw --trials 30

Lê somente as configurações listadas em `<configs>/benchmark/manifest.json`
(nunca `invalid/` ou redes de demonstração) e grava:
- `<output>/searches.csv`: uma linha por busca, inclusive falhas;
- `<output>/manifest.json`: parâmetros, seeds, versões e configurações usadas.

Para cada consulta fixa, TTL e algoritmo, uma rede nova. Flooding roda uma
vez (determinístico); Random Walk roda `--trials` vezes, com seeds diferentes.

Seeds dos passeios: derive_seed(seed base, "E1", configuração, consulta, TTL,
repetição). "E1" é só um rótulo fixo do esquema, mantido para que as seeds
continuem as mesmas das execuções anteriores.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import multiprocessing
import os
import platform
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

from experiments.generate_configs import derive_seed
from p2p.config import load_config
from p2p.models import Algorithm, SearchResult
from p2p.network import Network
from p2p.simulator import Simulator

TTLS = (2, 4, 8, 16)
ALGORITHMS = (Algorithm.FLOODING, Algorithm.RANDOM_WALK)
STOCHASTIC = {Algorithm.RANDOM_WALK}

FIELDS = [
    "trial", "config", "topology", "network_seed", "num_nodes", "num_edges", "min_neighbors",
    "max_neighbors", "origin", "resource", "resource_category", "nearest_owner_distance", "ttl",
    "algorithm", "walk_seed", "success", "owner", "responder", "query_messages",
    "response_messages", "total_messages", "unique_nodes", "duplicate_queries",
    "pending_at_stop", "termination_reason",
]  # fmt: skip


def run_config(entry: dict, configs_dir: Path, trials: int, base_seed: int, ttls: tuple[int, ...]) -> list[dict]:
    config = load_config(configs_dir / entry["file"])
    base = {
        "config": entry["name"],
        "topology": entry["topology"],
        "network_seed": entry["network_seed"],
        "num_nodes": entry["num_nodes"],
        "num_edges": entry["num_edges"],
        "min_neighbors": entry["min_neighbors"],
        "max_neighbors": entry["max_neighbors"],
    }
    rows: list[dict] = []

    def record(result: SearchResult, query: dict, trial: int) -> None:
        rows.append(
            base
            | {
                "trial": trial,
                "origin": result.node_id,
                "resource": result.resource_id,
                "resource_category": query["category"],
                "nearest_owner_distance": query["nearest_owner_distance"],
                "ttl": result.ttl,
                "algorithm": result.algo.value,
                "walk_seed": result.seed,
                "success": result.success,
                "owner": result.owner_id,
                "responder": result.responder_id,
                "query_messages": result.query_messages,
                "response_messages": result.response_messages,
                "total_messages": result.total_messages,
                "unique_nodes": result.unique_nodes,
                "duplicate_queries": result.duplicate_queries,
                "pending_at_stop": result.pending_at_stop,
                "termination_reason": result.termination_reason.value,
            }
        )

    # Rede independente por execução.
    for qi, query in enumerate(entry["queries"]):
        for ttl in ttls:
            for algo in ALGORITHMS:
                for trial in range(trials) if algo in STOCHASTIC else [0]:
                    seed = derive_seed(base_seed, "E1", entry["name"], qi, ttl, trial) if algo in STOCHASTIC else None
                    sim = Simulator(Network(config), log_events=False)
                    result = sim.search(query["origin"], query["resource"], ttl, algo, seed)
                    record(result, query, trial)
    return rows


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Executa os experimentos de busca P2P")
    parser.add_argument("--configs", default="configs", help="diretório base com benchmark/manifest.json")
    parser.add_argument("--output", default="results/raw", help="diretório dos dados brutos")
    parser.add_argument("--trials", type=int, default=30, help="seeds por cenário estocástico (>= 30 recomendado)")
    parser.add_argument("--seed", type=int, default=2026, help="seed base das seeds dos passeios")
    parser.add_argument("--ttls", type=int, nargs="+", default=list(TTLS), help="TTLs de medição")
    parser.add_argument("--only", nargs="+", help="executa somente estas configurações (pelo nome)")
    parser.add_argument("--workers", type=int, default=os.cpu_count(), help="processos em paralelo")
    args = parser.parse_args(argv)

    configs_dir = Path(args.configs) / "benchmark"
    bench = json.loads((configs_dir / "manifest.json").read_text(encoding="utf-8"))
    entries = [c for c in bench["configs"] if not args.only or c["name"] in args.only]
    if not entries:
        print("Nenhuma configuração selecionada.", file=sys.stderr)
        return 1
    ttls = tuple(args.ttls)

    started = time.perf_counter()
    # spawn: evita fork() em processo com threads (ex.: chamado de dentro de outra aplicação).
    with ProcessPoolExecutor(max_workers=args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        futures = [pool.submit(run_config, e, configs_dir, args.trials, args.seed, ttls) for e in entries]
        results = []
        for entry, future in zip(entries, futures):
            rows = future.result()
            results.append(rows)
            print(f"{entry['name']:<14} {len(rows):>7} buscas")
    elapsed = time.perf_counter() - started

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    csv_path = output / "searches.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        for rows in results:
            writer.writerows(rows)

    total = sum(len(r) for r in results)

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "command": " ".join(["python -m experiments.run", *(argv if argv is not None else sys.argv[1:])]),
        "elapsed_seconds": round(elapsed, 1),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "networkx": version("networkx"),
            "p2p-search-simulator": version("p2p-search-simulator"),
        },
        "parameters": {
            "trials": args.trials,
            "base_seed": args.seed,
            "ttls": list(ttls),
            "algorithms": [a.value for a in ALGORITHMS],
            "stochastic_algorithms": sorted(a.value for a in STOCHASTIC),
            "walk_seed_scheme": "derive_seed(base_seed, 'E1', configuração, consulta, TTL, repetição)",
            "generator_base_seed": bench["base_seed"],
        },
        "protocol": "rede nova a cada busca; consultas fixas por configuração "
        "(local, near, far, replicated, nonexistent); flooding 1x, random_walk `trials`x",
        "rows": total,
        "outputs": {"searches_csv": str(csv_path), "searches_sha256": sha256(csv_path)},
        "configs": [
            {
                "name": e["name"],
                "file": str(configs_dir / e["file"]),
                "sha256": sha256(configs_dir / e["file"]),
                "topology": e["topology"],
                "num_nodes": e["num_nodes"],
                "num_edges": e["num_edges"],
                "avg_degree": e["avg_degree"],
                "diameter": e["diameter"],
                "network_seed": e["network_seed"],
            }
            for e in entries
        ],
    }
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{total} buscas em {elapsed:.1f}s -> {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
