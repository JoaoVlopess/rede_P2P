"""Reprodução do log e interface gráfica (docs/README.md §18)."""

from pathlib import Path

import pytest
from helpers import ScriptedRng

from p2p.network import Network
from p2p.simulator import Simulator

pytest.importorskip("plotly")
from p2p.visualization import figure, layout, node_state, replay  # noqa: E402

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
    assert "Passo 23/23" in app.markdown[1].value


def test_app_navigation_replays_log(app):
    click(app, "Executar busca", sidebar=True)
    click(app, "⏮ Início")
    assert "Passo 0/23" in app.markdown[1].value
    click(app, "Avançar ▶")
    assert "Passo 1/23" in app.markdown[1].value
    click(app, "Fim ⏭")
    click(app, "◀ Voltar")
    assert "Passo 22/23" in app.markdown[1].value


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
