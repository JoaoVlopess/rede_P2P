"""Reprodução do log e interface gráfica (docs/README.md §18)."""

from pathlib import Path

import pytest
from helpers import ScriptedRng

from p2p.network import Network
from p2p.simulator import Simulator

pytest.importorskip("plotly")
from p2p.visualization import animation_figure, animation_html, figure, layout, node_state, replay  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def test_replay_final_frame_matches_result(demo_network):
    result = Simulator(demo_network).search("n1", "r49", 3, "flooding")
    frames = replay(result)
    assert len(frames) == len(result.events) + 1
    final = frames[-1]
    assert final.finished
    assert set(final.involved) == set(result.involved_node_ids)
    assert set(final.processed) == set(result.processed_node_ids)
    assert final.owner_id == "n6"
    assert final.messages == result.total_messages == 7
    assert final.duplicates == 1
    assert final.responses == (("n6", "n1"),)
    assert len(final.traversed) == result.query_messages


def test_replay_prefix_is_monotonic(demo_network):
    result = Simulator(demo_network).search("n1", "r999", 5, "flooding")
    frames = replay(result)
    assert frames[0].messages == 0 and frames[0].processed == frozenset()
    for prev, cur in zip(frames, frames[1:]):
        assert prev.processed <= cur.processed
        assert prev.involved <= cur.involved
        assert prev.messages <= cur.messages


def test_replay_does_not_touch_network(demo_network):
    sim = Simulator(demo_network)
    result = sim.search("n1", "r49", 3, "informed_flooding")
    caches = {n: demo_network.cache_of(n) for n in demo_network.node_ids()}
    edges = demo_network.edge_set()
    for frame in replay(result):
        figure(demo_network, layout(demo_network), frame, "n1")
    assert {n: demo_network.cache_of(n) for n in demo_network.node_ids()} == caches
    assert demo_network.edge_set() == edges


def test_owner_known_by_cache_is_marked_not_visited(demo_network):
    sim = Simulator(demo_network)
    sim.search("n1", "r49", 3, "informed_flooding")
    result = sim.search("n2", "r49", 1, "informed_random_walk", rng=ScriptedRng(["n1"]))
    final = replay(result)[-1]
    assert node_state("n6", "n2", final) == "owner_remote"
    assert node_state("n1", "n2", final) == "cache_hit"
    assert node_state("n2", "n2", final) == "origin"
    assert node_state("n4", "n2", final) == "unvisited"
    assert final.responses == (("n1", "n2"),)


def test_local_hit_has_no_arrows(demo_network):
    result = Simulator(demo_network).search("n1", "r1", 3, "flooding")
    final = replay(result)[-1]
    assert final.responses == () and final.traversed == () and final.messages == 0
    assert node_state("n1", "n1", final) == "origin"


def test_figure_draws_response_as_dashed_arrow(demo_network):
    result = Simulator(demo_network).search("n1", "r49", 3, "flooding")
    fig = figure(demo_network, layout(demo_network), replay(result)[-1], "n1")
    dashed = [t for t in fig.data if t.line and t.line.dash == "dash" and t.x and t.x[0] is not None]
    assert len(dashed) == 1
    assert list(dashed[0].marker.symbol) == ["circle", "arrow"]


def test_ring_uses_circular_layout(demo_network):
    pos = layout(demo_network)
    radii = {round((x * x + y * y) ** 0.5, 6) for x, y in pos.values()}
    assert len(radii) == 1


def test_static_network_figure(demo_network):
    fig = figure(demo_network, layout(demo_network))
    nodes = [t for t in fig.data if t.mode and "markers" in t.mode]
    assert sum(len(t.x) for t in nodes) == 6


# --- Animação no navegador -----------------------------------------------------------------


def _titles(fig):
    """Títulos distintos na ordem em que aparecem (quadros de pausa repetem o título da chegada)."""
    return list(dict.fromkeys(f.layout.title.text.split("<br>")[0] for f in fig.frames))


def test_animation_follows_fifo_delivery_order(demo_network):
    result = Simulator(demo_network).search("n1", "r49", 3, "flooding")
    fig = animation_figure(demo_network, layout(demo_network), result)
    arrivals = [t for t in _titles(fig) if t.startswith("Mensagem") and "→ encaminha" in t or "possui" in t
                or "descarta" in t or "recebe a RESPONSE" in t]
    assert arrivals == [
        "Mensagem 1/7: n2 não tem r49 → encaminha QUERY para n4 (TTL 1).",
        "Mensagem 2/7: n3 não tem r49 → encaminha QUERY para n5 (TTL 1).",
        "Mensagem 3/7: n4 não tem r49 → encaminha QUERY para n6 (TTL 0).",
        "Mensagem 4/7: n5 não tem r49 → encaminha QUERY para n6 (TTL 0).",
        "Mensagem 5/7: n6 possui r49 → envia RESPONSE direta a n1.",
        "Mensagem 6/7: n6 já processou esta busca: descarta a QUERY repetida (mas ela já contou).",
        "Mensagem 7/7: n1 recebe a RESPONSE de n6: r49 está em n6.",
    ]
    assert _titles(fig)[0] == "Início: n1 não tem r49 → encaminha QUERY para n2, n3 (TTL 2)."
    assert _titles(fig)[-1].startswith("Fim: encontrado em n6")


def test_animation_packet_moves_along_edge(demo_network):
    pos = layout(demo_network)
    result = Simulator(demo_network).search("n1", "r49", 3, "flooding")
    fig = animation_figure(demo_network, pos, result)
    travel = [f for f in fig.frames if "n1 → n2 (QUERY)" in f.layout.title.text]
    xs = [f.data[4].x[0] for f in travel]
    x1, x2 = pos["n1"][0], pos["n2"][0]
    assert len(travel) == 4
    assert all(min(x1, x2) < x < max(x1, x2) for x in xs)  # sempre no meio da aresta, nunca sobre o nó
    assert xs == sorted(xs, reverse=x2 < x1)  # avança de n1 para n2 a cada quadro


def test_animation_response_travels_on_direct_dashed_line(demo_network):
    result = Simulator(demo_network).search("n1", "r49", 3, "flooding")
    fig = animation_figure(demo_network, layout(demo_network), result)
    moving = [f for f in fig.frames if "n6 → n1 (RESPONSE)" in f.layout.title.text]
    # frame.data segue `traces=[1..5]`: [0] QUERYs entregues, [1] QUERYs em trânsito, [2] respostas, [3] nós, [4] bolinhas
    assert moving and all(len(f.data[1].x or ()) == 0 for f in moving)  # nenhuma QUERY anda junto
    assert all(len(f.data[2].x) == 3 for f in moving)  # uma linha tracejada direta n6 -> n1 (sem aresta)


def test_animation_local_hit_has_only_intro_and_end(demo_network):
    result = Simulator(demo_network).search("n1", "r1", 3, "flooding")
    fig = animation_figure(demo_network, layout(demo_network), result)
    assert _titles(fig) == ["Início: n1 já possui r1: termina sem enviar mensagens.",
                            "Fim: encontrado em n1 (respondeu n1) · 0 mensagens · 1 nós envolvidos · 0 pendente(s) no término"]


def test_animation_large_search_is_batched():
    network = Network.from_file(ROOT / "configs" / "benchmark" / "dense_100_s1.json")
    result = Simulator(network).search("n1", "r_missing", 16, "flooding")
    fig = animation_figure(network, layout(network), result, max_steps=100)
    assert len(fig.layout.sliders[0].steps) <= 100 + 2  # passos = lotes de entregas + início + fim
    assert any("mensagens a caminho" in t for t in _titles(fig))


def test_animation_html_is_offline_and_autoplays(demo_network):
    result = Simulator(demo_network).search("n1", "r49", 3, "flooding")
    html = animation_html(demo_network, layout(demo_network), result)
    assert "<script src=" not in html  # plotly.js embutido: funciona sem internet
    assert "Plotly.animate" in html


# --- Interface Streamlit -------------------------------------------------------------------


@pytest.fixture
def app():
    testing = pytest.importorskip("streamlit.testing.v1")
    return testing.AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()


def click(at, label, sidebar=False):
    buttons = at.sidebar.button if sidebar else at.button
    next(b for b in buttons if b.label == label).click().run()


def test_app_runs_reference_search(app):
    assert not app.exception
    click(app, "Executar busca", sidebar=True)
    assert not app.exception
    metrics = {m.label: m.value for m in app.metric}
    assert metrics["Total de mensagens"] == "7"
    assert metrics["Nós envolvidos"] == "6"
    assert any("Passo 23/23" in m.value for m in app.markdown)


def test_app_embeds_autoplay_animation_and_step_inspector(app):
    click(app, "Executar busca", sidebar=True)
    assert app.session_state.anim_html and "Plotly.animate" in app.session_state.anim_html
    app.slider[0].set_value(1).run()
    assert any("Passo 1/23" in m.value for m in app.markdown)
    app.slider[0].set_value(19).run()
    assert any("RESPONSE direta" in m.value for m in app.markdown)


def test_app_keeps_network_on_invalid_config(app):
    app.sidebar.selectbox[0].select("configs/invalid/self_loop.json").run()
    click(app, "Carregar configuração", sidebar=True)
    assert any("inválida" in e.value for e in app.sidebar.error)
    assert app.session_state.source == "configs/demo_6.json"


def test_app_informed_cache_persists_between_searches(app):
    app.sidebar.selectbox[2].select("informed_flooding").run()
    click(app, "Executar busca", sidebar=True)
    app.sidebar.number_input[0].set_value(0).run()
    click(app, "Executar busca", sidebar=True)
    metrics = {m.label: m.value for m in app.metric}
    assert metrics["Total de mensagens"] == "0"
    assert app.session_state.network.cache_of("n1") == {"r49": "n6"}
