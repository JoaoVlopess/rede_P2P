"""Leitura e validação do arquivo de configuração (docs/README.md §5 e §6).

A validação é feita antes de construir o grafo para que o NetworkX não crie
vértices implícitos nem colapse arestas duplicadas. A topologia nunca é
corrigida automaticamente: qualquer erro impede o uso da configuração.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import networkx as nx

from p2p.models import Node

REQUIRED_FIELDS = ("num_nodes", "min_neighbors", "max_neighbors", "resources", "edges")


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str

    def __str__(self) -> str:
        return f"[{self.code}] {self.message}"


class ConfigError(Exception):
    """Configuração inválida. `issues` lista todos os problemas encontrados."""

    def __init__(self, issues: list[ValidationIssue], source: str | None = None):
        self.issues = issues
        self.source = source
        header = f"Configuração inválida ({source})" if source else "Configuração inválida"
        super().__init__(header + ":\n" + "\n".join(f"  - {i}" for i in issues))

    @property
    def codes(self) -> set[str]:
        return {i.code for i in self.issues}


@dataclass(frozen=True)
class NetworkConfig:
    """Configuração validada. `graph` contém exatamente os nós e arestas declarados."""

    num_nodes: int
    min_neighbors: int
    max_neighbors: int
    resources: dict[str, frozenset[str]]
    edges: tuple[tuple[str, str], ...]
    graph: nx.Graph


def load_config(path: str | Path) -> NetworkConfig:
    path = Path(path)
    if not path.is_file():
        raise ConfigError([ValidationIssue("file_not_found", f"arquivo não encontrado: {path}")], str(path))
    return config_from_json(path.read_text(encoding="utf-8"), source=str(path))


def config_from_json(text: str, source: str | None = None) -> NetworkConfig:
    try:
        data = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    except _DuplicateKeyError as exc:
        raise ConfigError([ValidationIssue("duplicate_key", f"chave duplicada no JSON: {exc.key!r}")], source) from None
    except json.JSONDecodeError as exc:
        raise ConfigError([ValidationIssue("invalid_json", f"JSON malformado: {exc}")], source) from None
    return config_from_dict(data, source=source)


def config_from_dict(data: Any, source: str | None = None) -> NetworkConfig:
    issues: list[ValidationIssue] = []

    def fail(code: str, message: str) -> None:
        issues.append(ValidationIssue(code, message))

    # Estrutura raiz e campos obrigatórios: sem eles não há o que validar.
    if not isinstance(data, dict):
        raise ConfigError([ValidationIssue("invalid_type", "a raiz do JSON deve ser um objeto")], source)
    missing = [f for f in REQUIRED_FIELDS if f not in data]
    if missing:
        raise ConfigError([ValidationIssue("missing_field", f"campo obrigatório ausente: {f}") for f in missing], source)

    # Parâmetros inteiros (bool é subclasse de int em Python e deve ser rejeitado).
    ints_ok = True
    for name in ("num_nodes", "min_neighbors", "max_neighbors"):
        if not _is_int(data[name]):
            fail("invalid_type", f"{name} deve ser inteiro, recebido {data[name]!r}")
            ints_ok = False
    num_nodes = data["num_nodes"]
    min_n = data["min_neighbors"]
    max_n = data["max_neighbors"]
    if ints_ok:
        if num_nodes < 1:
            fail("invalid_value", f"num_nodes deve ser >= 1, recebido {num_nodes}")
        if not 0 <= min_n <= max_n <= num_nodes - 1:
            fail(
                "invalid_value",
                "limites de vizinhos devem obedecer 0 <= min_neighbors <= max_neighbors <= num_nodes - 1 "
                f"(recebido min={min_n}, max={max_n}, num_nodes={num_nodes})",
            )

    # Recursos: declaram os nós da rede.
    resources: dict[str, frozenset[str]] = {}
    nodes_ok = True
    raw_resources = data["resources"]
    if not isinstance(raw_resources, dict):
        fail("invalid_type", "resources deve ser um objeto ID do nó -> lista de recursos")
        nodes_ok = False
        raw_resources = {}
    for node_id, items in raw_resources.items():
        if not _is_id(node_id):
            fail("invalid_value", f"ID de nó inválido: {node_id!r}")
            nodes_ok = False
            continue
        if not isinstance(items, list):
            fail("invalid_type", f"recursos de {node_id} devem ser uma lista, recebido {items!r}")
            continue
        # validação nós sem recursos
        if not items:
            fail("empty_resources", f"nó {node_id} não possui recursos")
            continue
        invalid = [r for r in items if not _is_id(r)]
        if invalid:
            fail("invalid_value", f"recursos inválidos em {node_id}: {invalid!r}")
            continue
        duplicated = sorted({r for r in items if items.count(r) > 1})
        if duplicated:
            fail("duplicate_resource", f"recurso repetido na lista de {node_id}: {', '.join(duplicated)}")
            continue
        resources[node_id] = frozenset(items)

    if ints_ok and nodes_ok and num_nodes != len(raw_resources):
        fail("num_nodes_mismatch", f"num_nodes={num_nodes}, mas {len(raw_resources)} nós foram declarados em resources")

    # Arestas: validadas antes da inserção no grafo.
    edges: list[tuple[str, str]] = []
    edges_ok = True
    seen_edges: set[frozenset[str]] = set()
    raw_edges = data["edges"]
    if not isinstance(raw_edges, list):
        fail("invalid_type", "edges deve ser uma lista de pares [origem, destino]")
        edges_ok = False
        raw_edges = []
    for index, edge in enumerate(raw_edges):
        if not (isinstance(edge, list) and len(edge) == 2 and all(isinstance(e, str) for e in edge)):
            fail("invalid_type", f"aresta #{index} deve ser um par de IDs, recebido {edge!r}")
            edges_ok = False
            continue
        u, v = edge
        unknown = [e for e in (u, v) if e not in raw_resources]
        if unknown:
            fail("unknown_endpoint", f"aresta {u}-{v} referencia nó não declarado: {', '.join(unknown)}")
            edges_ok = False
            continue
        # validação nó ligado a si mesmo
        if u == v:
            fail("self_loop", f"aresta de {u} para ele mesmo")
            edges_ok = False
            continue
        key = frozenset((u, v))
        if key in seen_edges:
            fail("duplicate_edge", f"aresta {u}-{v} duplicada")
            edges_ok = False
            continue
        seen_edges.add(key)
        edges.append((u, v))

    # Conectividade e grau só fazem sentido sobre um grafo estruturalmente válido.
    graph = nx.Graph()
    if nodes_ok and edges_ok:
        graph.add_nodes_from(raw_resources)
        graph.add_edges_from(edges)
        # validação rede conectada
        if graph.number_of_nodes() > 0 and not nx.is_connected(graph):
            components = sorted(sorted(c) for c in nx.connected_components(graph))
            # validalção limite de vizinhos
            fail("disconnected", f"rede particionada em {len(components)} componentes: {components}")
        if ints_ok:
            for node_id in raw_resources:
                degree = graph.degree(node_id)
                if degree < min_n:
                    fail("degree_below_min", f"nó {node_id} tem {degree} vizinho(s), mínimo é {min_n}")
                elif degree > max_n:
                    fail("degree_above_max", f"nó {node_id} tem {degree} vizinho(s), máximo é {max_n}")

    if issues:
        raise ConfigError(issues, source)

    return NetworkConfig(
        num_nodes=num_nodes,
        min_neighbors=min_n,
        max_neighbors=max_n,
        resources=resources,
        edges=tuple(edges),
        graph=graph,
    )


def build_nodes(config: NetworkConfig) -> dict[str, Node]:
    """Cria nós com vizinhos ordenados por ID e caches vazios e independentes."""
    return {
        node_id: Node(
            node_id=node_id,
            resources=resources,
            neighbors=tuple(sorted(config.graph.neighbors(node_id))),
        )
        for node_id, resources in config.resources.items()
    }


class _DuplicateKeyError(ValueError):
    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKeyError(key)
        result[key] = value
    return result


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_id(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != ""
