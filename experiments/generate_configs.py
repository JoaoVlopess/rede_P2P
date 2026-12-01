"""Gera as configurações de benchmark e suas listas de consultas (docs/README.md §17.1–§17.2).

    python -m experiments.generate_configs --output configs --seed 2026

Escreve `<output>/benchmark/<nome>.json` (configurações completas, validadas
pelo mesmo validador do programa) e `<output>/benchmark/manifest.json` com os
metadados de cada rede, as consultas da fase fria e o workload da fase quente.

Construção das topologias:
- anel: n1-n2-...-nN-n1 (grau 2);
- esparsa: anel sobre uma permutação aleatória dos nós + arestas aleatórias,
  sem exceder o grau máximo, até grau médio 3;
- densa: anel + segundo vizinho circular (grau 4) sobre uma permutação
  aleatória + arestas aleatórias até grau médio 6.
O anel inicial garante a conectividade. Distâncias são calculadas aqui,
offline, apenas para classificar as consultas; nunca guiam a busca.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from dataclasses import dataclass
from pathlib import Path

import networkx as nx

from p2p.config import config_from_dict

SIZES = (12, 30, 100)


@dataclass(frozen=True)
class TopologySpec:
    min_neighbors: int
    max_neighbors: int
    target_avg_degree: int
    seeds: int  # configurações independentes por tamanho


TOPOLOGIES = {
    "ring": TopologySpec(2, 2, 2, 1),
    "sparse": TopologySpec(2, 4, 3, 3),
    "dense": TopologySpec(4, 8, 6, 3),
}

REPLICATED_RESOURCE = "r_rep"
MISSING_RESOURCE = "r_missing"
COLD_ORIGINS = 5
WARM_HOT_UNIQUE = 2  # recursos únicos "populares" + o replicado
WARM_WARMUP_ORIGINS = 4  # origens de aquecimento por recurso popular
WARM_REPEATED_ORIGINS = 2  # origens de medição que também aqueceram
WARM_NEW_ORIGINS = 3  # origens de medição novas
WARMUP_TTL = 16
MAX_ATTEMPTS = 50


def derive_seed(*parts: object) -> int:
    """Seed estável (independente de PYTHONHASHSEED) derivada de um esquema fixo."""
    digest = hashlib.sha256("|".join(map(str, parts)).encode()).digest()
    return int.from_bytes(digest[:4], "big")


def node_name(i: int) -> str:
    return f"n{i + 1}"


def build_graph(topology: str, n: int, seed: int) -> tuple[nx.Graph, int]:
    """Constrói o grafo; retorna (grafo, tentativas). Reinicia de forma determinística se não atingir a meta."""
    spec = TOPOLOGIES[topology]
    # Define a quantidade de arestas
    target_edges = n * spec.target_avg_degree // 2
    for attempt in range(1, MAX_ATTEMPTS + 1):
        rng = random.Random(derive_seed(seed, "attempt", attempt))
        order = [node_name(i) for i in range(n)]
        if topology != "ring":
            rng.shuffle(order)
        graph = nx.Graph()
        graph.add_nodes_from(node_name(i) for i in range(n))
        for i in range(n):
            graph.add_edge(order[i], order[(i + 1) % n])
            if topology == "dense":
                graph.add_edge(order[i], order[(i + 2) % n])

        # nx.non_edges devolve pares em ordem/orientação que dependem do hash de strings
        # (varia entre processos); normalizar antes de sortear mantém a geração reprodutível.
        candidates = sorted(tuple(sorted(e, key=lambda x: int(x[1:]))) for e in nx.non_edges(graph))
        rng.shuffle(candidates)
        for u, v in candidates:
            if graph.number_of_edges() >= target_edges:
                break
            if graph.degree(u) < spec.max_neighbors and graph.degree(v) < spec.max_neighbors:
                graph.add_edge(u, v)
        if graph.number_of_edges() == target_edges:
            return graph, attempt
    raise RuntimeError(f"não foi possível gerar {topology} com {n} nós após {MAX_ATTEMPTS} tentativas")


def build_resources(graph: nx.Graph, rng: random.Random) -> tuple[dict[str, list[str]], list[str]]:
    """Recurso único r<i> por nó + `r_rep` replicado em max(2, n // 10) nós sorteados. Distribuição segundo a numeração do nó"""
    nodes = sorted(graph.nodes, key=lambda x: int(x[1:]))
    resources = {node: [f"r{node[1:]}"] for node in nodes}
    holders = sorted(rng.sample(nodes, max(2, len(nodes) // 10)), key=lambda x: int(x[1:]))
    for node in holders:
        resources[node].append(REPLICATED_RESOURCE)
    return resources, holders


def owner_distance(dist: dict[str, int], resources: dict[str, list[str]], resource_id: str) -> int | None:
    found = [dist[n] for n, items in resources.items() if resource_id in items]
    return min(found) if found else None


def cold_queries(graph, resources, holders, rng) -> list[dict]:
    """Por origem: recurso local, próximo (distância 2, ou 1), mais distante, replicado e inexistente."""
    candidates = sorted((n for n in graph.nodes if n not in holders), key=lambda x: int(x[1:]))
    origins = sorted(rng.sample(candidates, min(COLD_ORIGINS, len(candidates))), key=lambda x: int(x[1:]))
    queries = []
    for origin in origins:
        dist = nx.single_source_shortest_path_length(graph, origin) # calcula a menor distância entre o solicitante e todos os outros nós.
        by_distance = lambda d: sorted((n for n, x in dist.items() if x == d), key=lambda x: int(x[1:]))  # noqa: E731
        near = by_distance(2) or by_distance(1)
        farthest = by_distance(max(dist.values()))
        picks = [
            ("local", f"r{origin[1:]}"), # Recurso com o solicitante
            ("near", f"r{rng.choice(near)[1:]}"), # Recurso com ate 2 saltos de distancia do solicitante
            ("far", f"r{rng.choice(farthest)[1:]}"), # recurso com um dos nós mais distantes
            ("replicated", REPLICATED_RESOURCE), # Recursos com vários proprietarios
            ("nonexistent", MISSING_RESOURCE), # Recurso inexistente
        ]
        for category, resource_id in picks:
            queries.append(
                {
                    "origin": origin,
                    "resource": resource_id,
                    "category": category,
                    "nearest_owner_distance": owner_distance(dist, resources, resource_id),
                }
            )
    return queries


def warm_workload(graph, resources, holders, rng) -> dict:
    """Sequência de aquecimento e de medição para o experimento de cache quente.

    Recursos populares: `r_rep` e dois recursos únicos sorteados. O aquecimento
    consulta cada um a partir de várias origens (TTL 16). A medição repete
    algumas dessas origens (consultas repetidas pela mesma origem) e inclui
    origens novas (que podem alcançar nós já informados).
    """
    nodes = sorted(graph.nodes, key=lambda x: int(x[1:]))
    unique_owners = rng.sample([n for n in nodes if n not in holders], WARM_HOT_UNIQUE)
    hot = [(f"r{o[1:]}", "remote") for o in sorted(unique_owners, key=lambda x: int(x[1:]))]
    hot.append((REPLICATED_RESOURCE, "replicated"))

    owners_of = {r: {n for n, items in resources.items() if r in items} for r, _ in hot}
    all_owners = set().union(*owners_of.values())
    eligible = [n for n in nodes if n not in all_owners]

    warmup_origins = sorted(rng.sample(eligible, WARM_WARMUP_ORIGINS), key=lambda x: int(x[1:]))
    repeated = warmup_origins[:WARM_REPEATED_ORIGINS]
    fresh = sorted(
        rng.sample([n for n in eligible if n not in warmup_origins], WARM_NEW_ORIGINS), key=lambda x: int(x[1:])
    )

    def entry(origin, resource_id, category):
        dist = nx.single_source_shortest_path_length(graph, origin)
        return {
            "origin": origin,
            "resource": resource_id,
            "category": category,
            "nearest_owner_distance": owner_distance(dist, resources, resource_id),
        }

    warmup = [entry(o, r, c) for r, c in hot for o in warmup_origins]
    measurement = [entry(o, r, c) for r, c in hot for o in repeated + fresh]
    return {
        "hot_resources": [r for r, _ in hot],
        "warmup_ttl": WARMUP_TTL,
        "warmup": warmup,
        "repeated_origins": repeated,
        "new_origins": fresh,
        "measurement": measurement,
    }


def generate(output: Path, base_seed: int, sizes=SIZES, topologies=None) -> dict:
    bench_dir = output / "benchmark"
    bench_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    for topology in topologies or TOPOLOGIES:
        spec = TOPOLOGIES[topology]
        for n in sizes:
            for rep in range(spec.seeds):
                network_seed = derive_seed(base_seed, topology, n, rep)
                graph, attempts = build_graph(topology, n, network_seed)
                rng = random.Random(derive_seed(network_seed, "workload"))
                resources, holders = build_resources(graph, rng)
                edges = sorted(
                    (sorted(e, key=lambda x: int(x[1:])) for e in graph.edges),
                    key=lambda e: (int(e[0][1:]), int(e[1][1:])),
                )
                config = {
                    "num_nodes": n,
                    "min_neighbors": spec.min_neighbors,
                    "max_neighbors": spec.max_neighbors,
                    "resources": resources,
                    "edges": edges,
                }
                config_from_dict(config)  # mesmo validador do programa; falha aqui se algo estiver errado

                name = f"{topology}_{n}" + (f"_s{rep + 1}" if spec.seeds > 1 else "")
                path = bench_dir / f"{name}.json"
                path.write_text(_dump_config(config), encoding="utf-8")
                degrees = [d for _, d in graph.degree]
                entries.append(
                    {
                        "name": name,
                        "file": path.name,
                        "topology": topology,
                        "num_nodes": n,
                        "min_neighbors": spec.min_neighbors,
                        "max_neighbors": spec.max_neighbors,
                        "target_avg_degree": spec.target_avg_degree,
                        "num_edges": graph.number_of_edges(),
                        "avg_degree": round(sum(degrees) / n, 3),
                        "min_degree": min(degrees),
                        "max_degree": max(degrees),
                        "diameter": nx.diameter(graph),
                        "network_seed": network_seed,
                        "attempts": attempts,
                        "replicated_resource": REPLICATED_RESOURCE,
                        "replica_holders": holders,
                        "missing_resource": MISSING_RESOURCE,
                        "cold_queries": cold_queries(graph, resources, holders, rng),
                        "warm_workload": warm_workload(graph, resources, holders, rng),
                    }
                )
    manifest = {
        "generator": "experiments.generate_configs",
        "base_seed": base_seed,
        "sizes": list(sizes),
        "topologies": {t: TOPOLOGIES[t].__dict__ for t in (topologies or TOPOLOGIES)},
        "configs": entries,
    }
    (bench_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def _dump_config(config: dict) -> str:
    """JSON legível: uma linha por nó em `resources` e várias arestas por linha."""
    lines = ["{"]
    for key in ("num_nodes", "min_neighbors", "max_neighbors"):
        lines.append(f'  "{key}": {config[key]},')
    lines.append('  "resources": {')
    items = list(config["resources"].items())
    for i, (node, res) in enumerate(items):
        comma = "," if i < len(items) - 1 else ""
        lines.append(f"    {json.dumps(node)}: {json.dumps(res)}{comma}")
    lines.append("  },")
    lines.append('  "edges": [')
    edges = [json.dumps(e) for e in config["edges"]]
    rows = [", ".join(edges[i : i + 6]) for i in range(0, len(edges), 6)]
    for i, row in enumerate(rows):
        lines.append(f"    {row}{',' if i < len(rows) - 1 else ''}")
    lines.append("  ]")
    lines.append("}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gera configurações de benchmark")
    parser.add_argument("--output", default="configs", help="diretório base (cria <output>/benchmark)")
    parser.add_argument("--seed", type=int, default=2026, help="seed base do gerador")
    args = parser.parse_args(argv)

    manifest = generate(Path(args.output), args.seed)
    for c in manifest["configs"]:
        print(
            f"{c['name']:<14} nós={c['num_nodes']:<4} arestas={c['num_edges']:<4} "
            f"grau médio={c['avg_degree']:<5} grau=[{c['min_degree']},{c['max_degree']}] diâmetro={c['diameter']}"
        )
    print(f"{len(manifest['configs'])} configurações em {Path(args.output) / 'benchmark'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
