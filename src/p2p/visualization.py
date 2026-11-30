"""Representação gráfica da rede e reprodução do log de uma busca (docs/README.md §18).

A animação não executa a busca de novo: `replay` reconstrói o estado visual
de cada passo a partir do log de eventos do `SearchResult`. Retroceder é só
reconstruir um prefixo menor do log; o cache real da rede não é tocado.

Requer plotly (dependência opcional da interface, fora do núcleo).
"""

from __future__ import annotations

import math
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


# --- Animação no navegador ------------------------------------------------------------------
#
# Cada mensagem entregue vira uma "bolinha" que anda do remetente ao destinatário,
# na ordem FIFO do log. Os quadros são calculados aqui a partir do log e
# reproduzidos pelo próprio Plotly no navegador (sem reexecutar a busca).

FRAME_MS = 150  # duração de cada quadro na velocidade 1×
HOLD_FRAMES = 2  # quadros extras parados em cada chegada

PACKET_COLORS = {EventType.QUERY_RECEIVED: QUERY, EventType.RESPONSE_RECEIVED: RESPONSE}
_DELIVERIES = (EventType.QUERY_RECEIVED, EventType.RESPONSE_RECEIVED)


def summarize(events: list[Event], node_id: str, origin_id: str) -> str:
    """Resumo, em uma frase, do que um nó fez ao processar uma entrega (ou a origem, no início)."""
    types = {e.type for e in events}
    by_type = {e.type: e for e in events}
    resource = events[0].resource_id if events else ""
    if EventType.RESPONSE_RECEIVED in types:
        e = by_type[EventType.RESPONSE_RECEIVED]
        learned = " e guarda no cache" if EventType.CACHE_UPDATED in types else ""
        return f"{node_id} recebe a RESPONSE de {e.sender_id}: {resource} está em {e.details.get('owner_id')}{learned}."
    if EventType.DUPLICATE_DROPPED in types:
        return f"{node_id} já processou esta busca: descarta a QUERY repetida (mas ela já contou)."
    if EventType.CACHE_HIT in types:
        owner = by_type[EventType.CACHE_HIT].details.get("owner_id")
        if node_id == origin_id:
            return f"{node_id} já sabe pelo cache que {resource} está em {owner}: termina sem enviar mensagens."
        return f"{node_id} sabe pelo cache que {resource} está em {owner} → responde direto a {origin_id}."
    lookup = by_type.get(EventType.LOCAL_LOOKUP)
    if lookup is not None and lookup.details.get("found"):
        if node_id == origin_id:
            return f"{node_id} já possui {resource}: termina sem enviar mensagens."
        return f"{node_id} possui {resource} → envia RESPONSE direta a {origin_id}."
    sends = [e for e in events if e.type == EventType.QUERY_SENT]
    if sends:
        targets = ", ".join(e.recipient_id for e in sends)
        return f"{node_id} não tem {resource} → encaminha QUERY para {targets} (TTL {sends[0].ttl})."
    if EventType.TTL_EXHAUSTED in types:
        return f"{node_id} não tem {resource} e não pode encaminhar (TTL esgotado)."
    return f"{node_id} processa a mensagem."


def _node_arrays(network: Network, frame: FrameState, origin_id: str):
    colors, symbols, lines, texts = [], [], [], []
    for node_id in network.node_ids():
        _, color, symbol = NODE_STYLES[node_state(node_id, origin_id, frame)]
        colors.append(color)
        symbols.append(symbol)
        lines.append(color if symbol.endswith("open") else SURFACE)
        texts.append("#ffffff" if color in ("#2a78d6", "#6250d6", "#1baf7a") and not symbol.endswith("open") else "#0b0b0b")
    return colors, symbols, lines, texts


def _response_segments(pairs, pos):
    """Linhas tracejadas diretas com ponta de seta (um ponto invisível + uma seta por resposta)."""
    xs, ys, symbols, sizes = [], [], [], []
    for u, v in pairs:
        (x0, y0), (x1, y1) = pos[u], pos[v]
        xs += [x0, x0 + 0.88 * (x1 - x0), None]
        ys += [y0, y0 + 0.88 * (y1 - y0), None]
        symbols += ["circle", "arrow", "circle"]
        sizes += [0, 14, 0]
    return xs, ys, symbols, sizes


def animation_figure(
    network: Network,
    pos: dict[str, tuple[float, float]],
    result: SearchResult,
    height: int = 620,
    max_steps: int = 300,
    frame_ms: int = FRAME_MS,
) -> go.Figure:
    """Figura com quadros: as mensagens percorrem a rede na ordem do log.

    Com muitas entregas, mensagens consecutivas são agrupadas (no máximo
    `max_steps` passos) e andam juntas, para manter a figura leve.
    """
    states = replay(result)
    events = result.events
    origin = result.node_id
    deliveries = [i for i, e in enumerate(events, start=1) if e.type in _DELIVERIES]
    order = {event_index: k for k, event_index in enumerate(deliveries, start=1)}  # nº da entrega
    queue_len = [0]  # mensagens enviadas e ainda não entregues após os eventos [0, i)
    for e in events:
        sent = e.type in (EventType.QUERY_SENT, EventType.RESPONSE_SENT)
        queue_len.append(queue_len[-1] + (1 if sent else -1 if e.type in _DELIVERIES else 0))
    batch = max(1, math.ceil(len(deliveries) / max_steps))
    batches = [deliveries[k : k + batch] for k in range(0, len(deliveries), batch)]
    substeps = 4 if len(batches) <= 40 else 2 if len(batches) <= 150 else 1
    total = len(deliveries)

    fig = figure(network, pos, states[0], origin, height=height)
    # Mantém só as arestas da topologia e as entradas de legenda; o resto vira traços dinâmicos.
    base = [fig.data[0]]
    legend = [go.Scatter(x=[None], y=[None], mode="markers", name=label,
                         marker={"color": color, "symbol": symbol, "size": 12,
                                 "line": {"color": color if symbol.endswith("open") else SURFACE, "width": 2}})
              for label, color, symbol in NODE_STYLES.values()]  # fmt: skip
    legend += [
        go.Scatter(x=[None], y=[None], mode="lines+markers", name="QUERY (segue a aresta)",
                   line={"color": QUERY, "width": 3}, marker={"size": 10, "color": QUERY}),
        go.Scatter(x=[None], y=[None], mode="lines+markers", name="RESPONSE direta (sem aresta)",
                   line={"color": RESPONSE, "width": 3, "dash": "dash"}, marker={"size": 10, "color": RESPONSE}),
    ]  # fmt: skip

    node_ids = network.node_ids()
    show_labels = network.num_nodes <= 40
    nodes_trace = go.Scatter(
        x=[pos[n][0] for n in node_ids], y=[pos[n][1] for n in node_ids],
        mode="markers+text" if show_labels else "markers", text=node_ids, textposition="middle center",
        marker={"size": 30 if show_labels else 14}, textfont={"size": 10},
        customdata=[_hover(network, n) for n in node_ids], hovertemplate="%{customdata}<extra></extra>",
        showlegend=False,
    )  # fmt: skip

    def dynamic(state: FrameState, done_queries, responses, moving, t: float, title: str) -> go.Frame:
        colors, symbols, lines, texts = _node_arrays(network, state, origin)
        dx, dy = _segments(done_queries, pos)
        moving_q = [(u, v) for u, v, kind in moving if kind == EventType.QUERY_RECEIVED]
        mx, my = _segments(moving_q, pos)
        rx, ry, rsym, rsize = _response_segments(responses, pos)
        px = [pos[u][0] + t * (pos[v][0] - pos[u][0]) for u, v, _ in moving]
        py = [pos[u][1] + t * (pos[v][1] - pos[u][1]) for u, v, _ in moving]
        pc = [PACKET_COLORS[kind] for _, _, kind in moving]
        pending = queue_len[state.step] - len(moving)  # as que estão andando já saíram da fila
        return go.Frame(
            data=[
                go.Scatter(x=dx, y=dy),
                go.Scatter(x=mx, y=my),
                go.Scatter(x=rx, y=ry, marker={"symbol": rsym, "size": rsize}),
                go.Scatter(marker={"color": colors, "symbol": symbols, "line": {"color": lines, "width": 2}},
                           textfont={"color": texts}),
                go.Scatter(x=px, y=py, marker={"color": pc}),
            ],
            traces=[1, 2, 3, 4, 5],
            layout={"title": {"text": f"{title}<br><sup>Mensagens enviadas até aqui: {state.messages}"
                                      f" · aguardando na fila: {max(0, pending)}</sup>"}},
        )  # fmt: skip

    frames: list[go.Frame] = []
    slider_frames: list[tuple[str, str]] = []

    def add(frame: go.Frame, label: str | None = None) -> None:
        frame.name = f"q{len(frames)}"
        frames.append(frame)
        if label is not None:
            slider_frames.append((frame.name, label))

    done_queries: list[tuple[str, str]] = []
    responses: list[tuple[str, str]] = []
    first = deliveries[0] if deliveries else len(events) + 1
    intro = summarize(events[: first - 1], origin, origin)
    add(dynamic(states[first - 1], [], [], [], 0, f"Início: {intro}"), "0")

    for b, group in enumerate(batches):
        moving = [(events[i - 1].sender_id, events[i - 1].recipient_id, events[i - 1].type) for i in group]
        before = states[group[0] - 1]
        travelling_responses = responses + [(u, v) for u, v, k in moving if k == EventType.RESPONSE_RECEIVED]
        label = (f"Mensagem {order[group[0]]}/{total}: " if len(group) == 1
                 else f"Mensagens {order[group[0]]}–{order[group[-1]]}/{total}: ")  # fmt: skip
        kind = "RESPONSE" if moving[0][2] == EventType.RESPONSE_RECEIVED else "QUERY"
        travel = (f"{moving[0][0]} → {moving[0][1]} ({kind})" if len(group) == 1
                  else f"{len(group)} mensagens a caminho")  # fmt: skip
        for s in range(substeps):
            # Posições estritamente entre os nós, para a bolinha não cobrir o rótulo do nó.
            t = (s + 1) / (substeps + 1)
            add(dynamic(before, done_queries, travelling_responses, moving, t, label + travel))

        done_queries += [(u, v) for u, v, k in moving if k == EventType.QUERY_RECEIVED]
        responses = travelling_responses
        nxt = batches[b + 1][0] if b + 1 < len(batches) else len(events) + 1
        after = states[nxt - 1]
        last_i = group[-1]
        what = summarize(events[last_i - 1 : nxt - 1], events[last_i - 1].recipient_id, origin)
        arrived = dynamic(after, done_queries, responses, [], 1, label + what)
        add(arrived, str(order[last_i]))
        for _ in range(HOLD_FRAMES):  # pausa curta na chegada, para dar tempo de ler o título
            add(go.Frame(data=arrived.data, traces=arrived.traces, layout=arrived.layout))

    final = states[-1]
    outcome = (f"encontrado em {result.owner_id} (respondeu {result.responder_id})" if result.success
               else "recurso não encontrado")  # fmt: skip
    add(
        dynamic(final, done_queries, responses, [], 1,
                f"Fim: {outcome} · {result.total_messages} mensagens · {result.unique_nodes} nós envolvidos"
                f" · {result.pending_at_stop} pendente(s) no término"),
        "fim",
    )  # fmt: skip

    # Traços na mesma ordem que `traces=[1..5]` dos quadros.
    first_frame = frames[0]
    data = [
        base[0],
        go.Scatter(x=first_frame.data[0].x, y=first_frame.data[0].y, mode="lines", hoverinfo="skip",
                   line={"color": EDGE_TRAVERSED, "width": 3}, showlegend=False),
        go.Scatter(x=[], y=[], mode="lines", hoverinfo="skip", line={"color": QUERY, "width": 4}, showlegend=False),
        go.Scatter(x=[], y=[], mode="lines+markers", hoverinfo="skip", showlegend=False,
                   line={"color": RESPONSE, "width": 3, "dash": "dash"},
                   marker={"color": RESPONSE, "angleref": "previous", "size": []}),
        nodes_trace,
        go.Scatter(x=[], y=[], mode="markers", hoverinfo="skip", showlegend=False,
                   marker={"size": 16, "line": {"color": SURFACE, "width": 2}}),
        *legend,
    ]  # fmt: skip
    anim = go.Figure(data=data, frames=frames)
    for trace, frame_trace in zip(anim.data[1:6], first_frame.data):
        trace.update(frame_trace)

    play = lambda ms: {"frame": {"duration": ms, "redraw": True}, "transition": {"duration": 0},  # noqa: E731
                       "fromcurrent": True, "mode": "immediate"}  # fmt: skip
    anim.update_layout(
        fig.layout,
        title={"text": first_frame.layout.title.text, "x": 0.01, "xanchor": "left", "y": 0.98,
               "font": {"size": 15, "color": "#0b0b0b"}},
        margin={"l": 10, "r": 10, "t": 80, "b": 10},
        updatemenus=[{
            "type": "buttons", "direction": "left", "x": 0, "y": -0.13, "xanchor": "left", "yanchor": "top",
            "pad": {"t": 4, "r": 8}, "showactive": False,
            "buttons": [
                {"label": "▶ 0,5×", "method": "animate", "args": [None, play(frame_ms * 2)]},
                {"label": "▶ 1×", "method": "animate", "args": [None, play(frame_ms)]},
                {"label": "▶ 2×", "method": "animate", "args": [None, play(frame_ms // 2)]},
                {"label": "⏸ Pausar", "method": "animate",
                 "args": [[None], {"frame": {"duration": 0, "redraw": False}, "mode": "immediate"}]},
                {"label": "⟲ Início", "method": "animate",
                 "args": [[frames[0].name], {"frame": {"duration": 0, "redraw": True}, "mode": "immediate"}]},
            ],
        }],
        sliders=[{
            "x": 0.4, "len": 0.6, "y": -0.11, "yanchor": "top", "pad": {"t": 0},
            "currentvalue": {"prefix": "Mensagens entregues: ", "font": {"size": 12}},
            "font": {"color": "rgba(0,0,0,0)"}, "ticklen": 0,
            "steps": [{"label": label, "method": "animate",
                       "args": [[name], {"frame": {"duration": 0, "redraw": True}, "mode": "immediate"}]}
                      for name, label in slider_frames],
        }],
        legend={"orientation": "h", "yanchor": "top", "y": -0.24, "x": 0, "font": {"size": 11, "color": INK_2}},
        height=height + 120,
    )  # fmt: skip
    return anim


def animation_html(network: Network, pos, result: SearchResult, height: int = 620) -> str:
    """HTML autônomo (plotly.js embutido, funciona offline) que começa a animação ao abrir."""
    fig = animation_figure(network, pos, result, height=height)
    return fig.to_html(
        include_plotlyjs=True,
        full_html=True,
        auto_play=True,
        animation_opts={"frame": {"duration": FRAME_MS, "redraw": True}, "transition": {"duration": 0}},
        default_height=f"{height + 120}px",
        config={"displayModeBar": False},
    )
