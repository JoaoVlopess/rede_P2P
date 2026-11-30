"""Representação gráfica da rede e reprodução do log de uma busca (docs/README.md §18).

A animação não executa a busca de novo: `replay` reconstrói o estado visual
de cada passo a partir do log de eventos do `SearchResult`. Retroceder é só
reconstruir um prefixo menor do log; o cache real da rede não é tocado.

Requer plotly (dependência opcional da interface, fora do núcleo).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import networkx as nx
import plotly.graph_objects as go

from p2p.metrics import Event, EventType
from p2p.models import SearchResult
from p2p.network import Network

# Paleta de referência (tema claro). Cada estado de nó tem cor e forma próprias.
EDGE = "#e1e0d9"
EDGE_TRAVERSED = "#9ec5f4"
QUERY = "#2a78d6"
RESPONSE = "#eb6834"
CURRENT = "#0b0b0b"
SURFACE = "#fcfcfb"
INK_2 = "#52514e"

NODE_STYLES = {
    # estado: (rótulo da legenda, cor, símbolo)
    "unvisited": ("Não visitado", "#c3c2b7", "circle"),
    "involved": ("Destinatário (ainda não processou)", "#86b6ef", "circle"),
    "processed": ("Processou a busca", "#2a78d6", "circle"),
    "cache_hit": ("Acerto de cache", "#eda100", "square"),
    "owner": ("Proprietário", "#1baf7a", "diamond"),
    "owner_remote": ("Proprietário (não visitado)", "#1baf7a", "diamond-open"),
    "origin": ("Solicitante", "#6250d6", "star"),
}


@dataclass(frozen=True)
class FrameState:
    """Estado visual após aplicar os eventos [0, step) do log."""

    step: int
    event: Event | None
    processed: frozenset[str] = frozenset()
    involved: frozenset[str] = frozenset()
    cache_hits: frozenset[str] = frozenset()
    owner_id: str | None = None
    traversed: tuple[tuple[str, str], ...] = ()
    current_query: tuple[str, str] | None = None
    responses: tuple[tuple[str, str], ...] = ()
    duplicates: int = 0
    messages: int = 0
    finished: bool = False
    description: str = "Estado inicial: nenhuma mensagem enviada."
    notes: tuple[str, ...] = field(default_factory=tuple)


def describe(event: Event) -> str:
    d = event.details
    match event.type:
        case EventType.SEARCH_STARTED:
            return f"{event.node_id} inicia a busca por {event.resource_id} (TTL {event.ttl}, {d.get('algo')})."
        case EventType.LOCAL_LOOKUP:
            found = "encontrou" if d.get("found") else "não possui"
            return f"{event.node_id} consulta seus recursos: {found} {event.resource_id}."
        case EventType.CACHE_HIT:
            return f"{event.node_id} encontra no cache: {event.resource_id} está em {d.get('owner_id')}."
        case EventType.QUERY_SENT:
            return f"{event.sender_id} envia QUERY para {event.recipient_id} (TTL {event.ttl})."
        case EventType.QUERY_RECEIVED:
            return f"{event.node_id} recebe QUERY de {event.sender_id} (TTL {event.ttl})."
        case EventType.DUPLICATE_DROPPED:
            return f"{event.node_id} descarta QUERY repetida vinda de {event.sender_id} (já contada)."
        case EventType.TTL_EXHAUSTED:
            why = "sem vizinhos" if d.get("reason") == "no_neighbors" else "TTL 0"
            return f"{event.node_id} não encaminha: {why}."
        case EventType.RESPONSE_SENT:
            return (
                f"{event.sender_id} envia RESPONSE direta para {event.recipient_id}: "
                f"{event.resource_id} está em {d.get('owner_id')} (via {d.get('found_via')})."
            )
        case EventType.RESPONSE_RECEIVED:
            return f"{event.node_id} recebe a RESPONSE de {event.sender_id}."
        case EventType.CACHE_UPDATED:
            return f"{event.node_id} aprende: {event.resource_id} -> {d.get('owner_id')}."
        case EventType.SEARCH_FINISHED:
            ok = "sucesso" if d.get("success") else "sem sucesso"
            return f"Busca encerrada ({d.get('reason')}, {ok}); {d.get('pending_at_stop')} mensagem(ns) pendente(s)."
    return event.type.value


def replay(result: SearchResult) -> list[FrameState]:
    """Um estado por prefixo do log: frames[0] é o estado inicial, frames[i] inclui o evento i."""
    frames = [FrameState(step=0, event=None, involved=frozenset({result.node_id}))]
    processed: set[str] = set()
    involved: set[str] = {result.node_id}
    cache_hits: set[str] = set()
    traversed: list[tuple[str, str]] = []
    responses: list[tuple[str, str]] = []
    owner_id = None
    duplicates = 0
    finished = False
    for i, event in enumerate(result.events, start=1):
        current_query = None
        match event.type:
            case EventType.LOCAL_LOOKUP:
                processed.add(event.node_id)
            case EventType.CACHE_HIT:
                cache_hits.add(event.node_id)
                owner_id = owner_id or event.details.get("owner_id")
            case EventType.QUERY_SENT:
                involved.update((event.sender_id, event.recipient_id))
                current_query = (event.sender_id, event.recipient_id)
                if current_query not in traversed:
                    traversed.append(current_query)
            case EventType.QUERY_RECEIVED:
                current_query = (event.sender_id, event.recipient_id)
            case EventType.DUPLICATE_DROPPED:
                duplicates += 1
            case EventType.RESPONSE_SENT:
                involved.update((event.sender_id, event.recipient_id))
                responses.append((event.sender_id, event.recipient_id))
                owner_id = owner_id or event.details.get("owner_id")
            case EventType.RESPONSE_RECEIVED:
                owner_id = event.details.get("owner_id")
            case EventType.SEARCH_FINISHED:
                finished = True
                owner_id = event.details.get("owner_id")
        frames.append(
            FrameState(
                step=i,
                event=event,
                processed=frozenset(processed),
                involved=frozenset(involved),
                cache_hits=frozenset(cache_hits),
                owner_id=owner_id,
                traversed=tuple(traversed),
                current_query=current_query,
                responses=tuple(responses),
                duplicates=duplicates,
                messages=event.total_messages,
                finished=finished,
                description=describe(event),
            )
        )
    return frames


def node_state(node_id: str, origin_id: str | None, frame: FrameState | None) -> str:
    if frame is None:
        return "unvisited"
    if node_id == origin_id:
        return "origin"
    if node_id == frame.owner_id:
        return "owner" if node_id in frame.involved else "owner_remote"
    if node_id in frame.cache_hits:
        return "cache_hit"
    if node_id in frame.processed:
        return "processed"
    if node_id in frame.involved:
        return "involved"
    return "unvisited"


def layout(network: Network, seed: int = 7) -> dict[str, tuple[float, float]]:
    """Posições fixas para a sessão: círculo para anéis, força dirigida para os demais grafos."""
    graph = network.graph
    if graph.number_of_nodes() > 2 and all(d == 2 for _, d in graph.degree):
        cycle = [u for u, _ in nx.find_cycle(graph, source=network.node_ids()[0])]
        pos = nx.circular_layout(cycle)
    else:
        pos = nx.spring_layout(graph, seed=seed)
    return {n: (float(x), float(y)) for n, (x, y) in pos.items()}


def _segments(pairs, pos):
    xs, ys = [], []
    for u, v in pairs:
        xs += [pos[u][0], pos[v][0], None]
        ys += [pos[u][1], pos[v][1], None]
    return xs, ys


def _arrow(u, v, pos, color, dash, name, width=3.5):
    """Segmento com ponta de seta parando antes do nó de destino."""
    (x0, y0), (x1, y1) = pos[u], pos[v]
    tx, ty = x0 + 0.88 * (x1 - x0), y0 + 0.88 * (y1 - y0)
    return go.Scatter(
        x=[x0, tx], y=[y0, ty], mode="lines+markers", name=name, showlegend=False, hoverinfo="skip",
        line={"color": color, "width": width, "dash": dash},
        marker={"symbol": ["circle", "arrow"], "size": [0, 14], "angleref": "previous", "color": color},
    )  # fmt: skip


def figure(
    network: Network,
    pos: dict[str, tuple[float, float]],
    frame: FrameState | None = None,
    origin_id: str | None = None,
    height: int = 560,
) -> go.Figure:
    """Desenha a rede; com `frame`, destaca o estado da busca naquele passo."""
    fig = go.Figure()
    ex, ey = _segments(network.graph.edges, pos)
    fig.add_trace(go.Scatter(x=ex, y=ey, mode="lines", line={"color": EDGE, "width": 1.5},
                             hoverinfo="skip", showlegend=False))  # fmt: skip

    if frame is not None:
        tx, ty = _segments(frame.traversed, pos)
        fig.add_trace(go.Scatter(x=tx, y=ty, mode="lines", line={"color": EDGE_TRAVERSED, "width": 3},
                                 name="Arestas já percorridas por QUERY", hoverinfo="skip"))  # fmt: skip
        for u, v in frame.responses:
            # RESPONSE direta: seta tracejada temporária, não é uma aresta do grafo.
            fig.add_trace(_arrow(u, v, pos, RESPONSE, "dash", "RESPONSE direta"))
        if frame.current_query:
            fig.add_trace(_arrow(*frame.current_query, pos, QUERY, "solid", "QUERY atual"))
        # Entradas de legenda para as setas (traços vazios).
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="lines", name="QUERY (aresta do grafo)",
                                 line={"color": QUERY, "width": 3}))  # fmt: skip
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="lines", name="RESPONSE direta (sem aresta)",
                                 line={"color": RESPONSE, "width": 3, "dash": "dash"}))  # fmt: skip

    show_labels = network.num_nodes <= 40
    groups: dict[str, list[str]] = {state: [] for state in NODE_STYLES}
    for node_id in network.node_ids():
        groups[node_state(node_id, origin_id, frame)].append(node_id)
    for state, (label, color, symbol) in NODE_STYLES.items():
        ids = groups[state]
        if frame is None and state != "unvisited":
            continue
        fig.add_trace(
            go.Scatter(
                x=[pos[n][0] for n in ids],
                y=[pos[n][1] for n in ids],
                mode="markers+text" if show_labels else "markers",
                name=label if frame is not None else "Nó",
                text=ids,
                textposition="middle center",
                textfont={"size": 10, "color": "#ffffff" if state in ("processed", "origin", "owner") else "#0b0b0b"},
                marker={"size": 30 if show_labels else 14, "color": color, "symbol": symbol,
                        "line": {"color": color if symbol.endswith("open") else SURFACE, "width": 2}},
                customdata=[_hover(network, n) for n in ids],
                hovertemplate="%{customdata}<extra></extra>",
                showlegend=frame is not None,
            )
        )  # fmt: skip

    if frame is not None and frame.event is not None and frame.event.node_id in pos:
        x, y = pos[frame.event.node_id]
        fig.add_trace(go.Scatter(x=[x], y=[y], mode="markers", hoverinfo="skip", name="Nó do evento atual",
                                 marker={"size": 44 if show_labels else 26, "symbol": "circle-open",
                                         "color": CURRENT, "line": {"width": 2.5}}))  # fmt: skip

    fig.update_layout(
        height=height,
        margin={"l": 10, "r": 10, "t": 10, "b": 10},
        plot_bgcolor=SURFACE,
        paper_bgcolor=SURFACE,
        xaxis={"visible": False},
        yaxis={"visible": False, "scaleanchor": "x", "scaleratio": 1},
        legend={"orientation": "h", "yanchor": "top", "y": -0.02, "x": 0, "font": {"size": 11, "color": INK_2}},
        hoverlabel={"bgcolor": "white"},
    )
    return fig


def _hover(network: Network, node_id: str) -> str:
    resources = ", ".join(sorted(network.resources_of(node_id)))
    neighbors = ", ".join(network.neighbors_of(node_id)) or "-"
    cache = ", ".join(f"{r}→{o}" for r, o in sorted(network.cache_of(node_id).items())) or "vazio"
    return f"<b>{node_id}</b><br>recursos: {resources}<br>vizinhos: {neighbors}<br>cache: {cache}"
