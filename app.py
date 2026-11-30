"""Interface gráfica do simulador (docs/README.md §18).

    streamlit run app.py

Usa o mesmo núcleo da CLI: carrega e valida um JSON, mostra a rede, executa
buscas com o `Simulator` e anima o log de eventos registrado. A animação roda
no navegador e só reproduz o log; não executa a busca novamente.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from p2p.config import ConfigError, config_from_json, load_config
from p2p.models import Algorithm
from p2p.network import Network
from p2p.simulator import SearchInputError, Simulator
from p2p.visualization import animation_html, figure, layout, replay

ROOT = Path(__file__).resolve().parent
CONFIG_DIRS = [ROOT / "configs", ROOT / "configs" / "benchmark", ROOT / "configs" / "invalid"]
ANIM_HEIGHT = 560


def natural(node_id: str):
    head = node_id.rstrip("0123456789")
    tail = node_id[len(head) :]
    return (head, int(tail) if tail else -1)


def available_configs() -> list[str]:
    files = []
    for folder in CONFIG_DIRS:
        files += sorted(str(p.relative_to(ROOT)) for p in folder.glob("*.json") if p.name != "manifest.json")
    return files


def load_network(source: str, text: str | None = None) -> None:
    """Carrega e valida; em caso de erro mantém a rede atual e guarda a mensagem."""
    try:
        config = config_from_json(text, source=source) if text is not None else load_config(ROOT / source)
    except ConfigError as exc:
        st.session_state.load_error = exc
        return
    network = Network(config)
    st.session_state.update(
        network=network,
        source=source,
        pos=layout(network),
        result=None,
        frames=None,
        anim_html=None,
        load_error=None,
    )


def init_state() -> None:
    if "network" not in st.session_state:
        st.session_state.update(load_error=None)
        load_network("configs/demo_6.json")


# --- Página -------------------------------------------------------------------------------

st.set_page_config(page_title="Busca em redes P2P", layout="wide")
init_state()
state = st.session_state

with st.sidebar:
    st.header("Rede")
    configs = available_configs()
    choice = st.selectbox("Configuração", configs, index=configs.index(state.source) if state.source in configs else 0)
    if st.button("Carregar configuração", width="stretch"):
        load_network(choice)
    uploaded = st.file_uploader("…ou envie um JSON", type="json")
    if uploaded is not None and st.button("Carregar arquivo enviado", width="stretch"):
        load_network(uploaded.name, uploaded.getvalue().decode("utf-8"))

    if state.load_error is not None:
        st.error(f"**{state.load_error.source}** é inválida; a rede atual foi mantida.")
        for issue in state.load_error.issues:
            st.caption(f"• `{issue.code}` {issue.message}")

    network: Network = state.network
    cfg = network.config
    st.success(f"**{state.source}** válida")
    st.caption(
        f"{network.num_nodes} nós · {network.graph.number_of_edges()} arestas · "
        f"vizinhos permitidos {cfg.min_neighbors}–{cfg.max_neighbors}"
    )

    st.header("Busca")
    nodes = sorted(network.node_ids(), key=natural)
    resources = sorted({r for n in nodes for r in network.resources_of(n)}, key=natural)
    origin = st.selectbox("Origem (node_id)", nodes)
    resource = st.text_input("Recurso (resource_id)", value="r49" if "r49" in resources else resources[-1],
                             help=f"Pode ser inexistente. Existentes: {', '.join(resources[:30])}"
                                  + (" …" if len(resources) > 30 else ""))  # fmt: skip
    ttl = st.number_input("TTL", min_value=0, max_value=1000, value=3, step=1)
    algo = st.selectbox("Algoritmo", [a.value for a in Algorithm])
    seed_text = st.text_input("Seed (opcional, só para random walk)", value="")

    run = st.button("Executar busca", type="primary", width="stretch")
    col1, col2 = st.columns(2)
    if col1.button("Limpar cache", width="stretch"):
        network.clear_caches()
        st.toast("Caches de todos os nós esvaziados.")
    if col2.button("Reiniciar rede", width="stretch", help="Recarrega a configuração: caches vazios"):
        load_network(state.source)
        st.rerun()

if run:
    try:
        seed = int(seed_text) if seed_text.strip() else None
        result = Simulator(network).search(origin, resource, int(ttl), algo, seed)
    except (SearchInputError, ValueError) as exc:
        st.sidebar.error(f"Parâmetro inválido: {exc}")
    else:
        # O HTML da animação é gerado uma vez por busca; a reprodução acontece no navegador.
        state.update(
            result=result,
            frames=replay(result),
            anim_html=animation_html(network, state.pos, result, height=ANIM_HEIGHT),
        )

st.title("Busca em redes P2P não estruturadas")
result = state.result

if result is None:
    st.caption("Passe o mouse sobre um nó para ver recursos, vizinhos e cache. Execute uma busca na barra lateral.")
    st.plotly_chart(figure(network, state.pos), width="stretch")
else:
    found = f"sim, em **{result.owner_id}** (respondeu {result.responder_id}, via {result.found_via.value})" \
        if result.success else "não"  # fmt: skip
    seed_info = f" · seed {result.seed}" if result.seed is not None else ""
    st.markdown(
        f"**{result.algo.value}** · {result.node_id} busca {result.resource_id} · TTL {result.ttl}{seed_info} — "
        f"encontrado: {found} · término: `{result.termination_reason.value}`"
    )
    m = st.columns(5)
    m[0].metric("Mensagens QUERY", result.query_messages)
    m[1].metric("Mensagens RESPONSE", result.response_messages)
    m[2].metric("Total de mensagens", result.total_messages)
    m[3].metric("Nós envolvidos", result.unique_nodes)
    m[4].metric("Duplicatas / cache hits", f"{result.duplicate_queries} / {result.cache_hits}")

    frames = state.frames
    st.caption(
        "A animação começa sozinha: cada bolinha é uma mensagem andando pela rede, na ordem em que foi entregue "
        "(azul = QUERY pela aresta; laranja = RESPONSE direta). Use ▶ / ⏸ e o slider abaixo do gráfico."
    )
    components.html(state.anim_html, height=ANIM_HEIGHT + 150)

    with st.expander("Inspecionar evento a evento"):
        last = len(frames) - 1
        step = st.slider("Passo do log", 0, last, value=last)
        frame = frames[step]
        st.markdown(f"**Passo {step}/{last}** · mensagens enviadas até aqui: **{frame.messages}** — "
                    f"{frame.description}")  # fmt: skip
        st.plotly_chart(figure(network, state.pos, frame, result.node_id, height=480), width="stretch")

    with st.expander("Log de eventos"):
        st.dataframe(
            pd.DataFrame(
                [
                    {"passo": e.sequence, "evento": e.type.value, "nó": e.node_id, "de": e.sender_id,
                     "para": e.recipient_id, "ttl": e.ttl, "mensagens": e.total_messages,
                     "descrição": frames[e.sequence].description}  # fmt: skip
                    for e in result.events
                ]
            ),
            hide_index=True,
            width="stretch",
        )

with st.expander("Nós, vizinhos, recursos e cache"):
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "nó": n,
                    "vizinhos": ", ".join(network.neighbors_of(n)),
                    "recursos": ", ".join(sorted(network.resources_of(n), key=natural)),
                    "cache": ", ".join(f"{r}→{o}" for r, o in sorted(network.cache_of(n).items())) or "",
                }
                for n in sorted(network.node_ids(), key=natural)
            ]
        ),
        hide_index=True,
        width="stretch",
    )
