"""Agrega os resultados e gera tabelas e gráficos (docs/README.md §17.6).

    python -m experiments.plot --input results/raw/searches.csv --output results

Tabelas (CSV em <output>/tables/) são agregadas por operação de busca: cada
linha do CSV bruto pesa igual. "N/A" indica média condicionada ao sucesso sem
nenhum sucesso, ou desvio padrão com uma única observação.

Gráficos (PNG em <output>/charts/) usam as categorias remotas com recurso
existente (near, far, replicated): o recurso local custa 0 mensagens em todos
os algoritmos e o inexistente nunca tem sucesso; ambos estão nas tabelas.
Faixas e barras de erro: intervalo de confiança de 95% da média
(1,96 · desvio / √n; para taxas, 1,96 · √(p(1−p)/n)).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator, NullLocator  # noqa: E402
import pandas as pd  # noqa: E402

REMOTE = ["near", "far", "replicated"]
TOPOLOGY_ORDER = ["ring", "sparse", "dense"]
TOPOLOGY_LABEL = {"ring": "Anel (grau 2)", "sparse": "Esparsa (grau médio 3)", "dense": "Densa (grau médio 6)"}
ALGO_ORDER = ["flooding", "informed_flooding", "random_walk", "informed_random_walk"]
ALGO_LABEL = {
    "flooding": "Flooding",
    "informed_flooding": "Informed Flooding",
    "random_walk": "Random Walk",
    "informed_random_walk": "Informed Random Walk",
}
FOCUS_TTL = 8

# Paleta de referência (tema claro), validada: slots categóricos 1–4 por algoritmo
# (a cor segue a entidade em todos os gráficos) e rampa ordinal azul para densidade.
COLORS = {
    "flooding": "#2a78d6",
    "informed_flooding": "#eb6834",
    "random_walk": "#1baf7a",
    "informed_random_walk": "#eda100",
}
MARKERS = {"flooding": "o", "informed_flooding": "s", "random_walk": "^", "informed_random_walk": "D"}
DENSITY_COLORS = {"ring": "#86b6ef", "sparse": "#2a78d6", "dense": "#104281"}
DENSITY_MARKERS = {"ring": "o", "sparse": "s", "dense": "D"}
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"


# --- Agregação ------------------------------------------------------------------------


def _ci(std: pd.Series, n: pd.Series) -> pd.Series:
    return 1.96 * std / np.sqrt(n)


def aggregate(df: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    grouped = df.groupby(by, sort=False)
    out = grouped.agg(
        n_ops=("total_messages", "size"),
        success_rate=("success", "mean"),
        mean_total_messages=("total_messages", "mean"),
        std_total_messages=("total_messages", "std"),
        mean_query_messages=("query_messages", "mean"),
        mean_response_messages=("response_messages", "mean"),
        mean_unique_nodes=("unique_nodes", "mean"),
        std_unique_nodes=("unique_nodes", "std"),
        mean_duplicate_queries=("duplicate_queries", "mean"),
        mean_pending_at_stop=("pending_at_stop", "mean"),
        mean_cache_hits=("cache_hits", "mean"),
    )
    success_only = df[df["success"]].groupby(by, sort=False)["total_messages"].mean()
    out["mean_messages_when_success"] = success_only.reindex(out.index)
    out["ci95_total_messages"] = _ci(out["std_total_messages"], out["n_ops"])
    out["ci95_unique_nodes"] = _ci(out["std_unique_nodes"], out["n_ops"])
    p = out["success_rate"]
    out["ci95_success_rate"] = 1.96 * np.sqrt(p * (1 - p) / out["n_ops"])
    return out.reset_index()


def _sort(df: pd.DataFrame) -> pd.DataFrame:
    keys = []
    if "topology" in df:
        df = df.assign(_t=df["topology"].map(TOPOLOGY_ORDER.index))
        keys.append("_t")
    for col in ("num_nodes", "algorithm", "ttl", "measurement_ttl", "resource_category"):
        if col in df:
            if col == "algorithm":
                df = df.assign(_a=df["algorithm"].map(ALGO_ORDER.index))
                keys.append("_a")
            else:
                keys.append(col)
    return df.sort_values(keys).drop(columns=[k for k in ("_t", "_a") if k in df])


def build_tables(df: pd.DataFrame, out: Path) -> dict[str, pd.DataFrame]:
    out.mkdir(parents=True, exist_ok=True)
    cold = df[df["experiment_id"] == "E1_cold"]
    warm = df[df["experiment_id"] == "E2_warm"]
    measure = warm[warm["phase"] == "measurement"]
    tables = {
        "cold_by_category": aggregate(cold, ["topology", "num_nodes", "algorithm", "ttl", "resource_category"]),
        "cold_remote_by_size": aggregate(
            cold[cold["resource_category"].isin(REMOTE)], ["topology", "num_nodes", "algorithm", "ttl"]
        ),
        "cold_remote_by_topology": aggregate(cold[cold["resource_category"].isin(REMOTE)], ["topology", "algorithm", "ttl"]),
        "cold_nonexistent_cost": aggregate(
            cold[cold["resource_category"] == "nonexistent"], ["topology", "num_nodes", "algorithm", "ttl"]
        ),
        "warm_measurement": aggregate(measure, ["topology", "num_nodes", "algorithm", "measurement_ttl"]),
        "warm_measurement_by_topology": aggregate(measure, ["topology", "algorithm", "measurement_ttl"]),
        "warm_warmup_cost": aggregate(warm[warm["phase"] == "warmup"], ["topology", "num_nodes", "algorithm"]),
    }
    for name, table in tables.items():
        tables[name] = _sort(table)
        tables[name].round(4).to_csv(out / f"{name}.csv", index=False, na_rep="N/A")

    # Tabela resumida para slides: TTL de foco, frio vs workload quente, por topologia.
    cold_focus = tables["cold_remote_by_topology"].query("ttl == @FOCUS_TTL")
    warm_focus = tables["warm_measurement_by_topology"].query("measurement_ttl == @FOCUS_TTL")
    rows = []
    for _, r in cold_focus.iterrows():
        rows.append(_slide_row("frio (E1)", r))
    for _, r in warm_focus.iterrows():
        rows.append(_slide_row("workload quente (E2)", r))
    slide = pd.DataFrame(rows)
    slide.to_csv(out / f"slide_overview_ttl{FOCUS_TTL}.csv", index=False, na_rep="N/A")
    tables["slide_overview"] = slide
    return tables


def _slide_row(experiment: str, r: pd.Series) -> dict:
    return {
        "experimento": experiment,
        "topologia": r["topology"],
        "algoritmo": r["algorithm"],
        "buscas": int(r["n_ops"]),
        "taxa_sucesso_%": round(100 * r["success_rate"], 1),
        "mensagens_media": round(r["mean_total_messages"], 2),
        "mensagens_media_com_sucesso": round(r["mean_messages_when_success"], 2)
        if pd.notna(r["mean_messages_when_success"])
        else None,
        "nos_envolvidos_media": round(r["mean_unique_nodes"], 2),
        "acertos_cache_media": round(r["mean_cache_hits"], 2),
    }


# --- Estilo ---------------------------------------------------------------------------


def apply_style() -> None:
    plt.rcParams.update(
        {
            "figure.facecolor": SURFACE,
            "axes.facecolor": SURFACE,
            "savefig.facecolor": SURFACE,
            "font.family": "sans-serif",
            "font.size": 10,
            "text.color": INK,
            "axes.labelcolor": INK_2,
            "axes.titlecolor": INK,
            "axes.titlesize": 11,
            "axes.titleweight": "bold",
            "axes.edgecolor": AXIS,
            "axes.linewidth": 1,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "axes.axisbelow": True,
            "grid.color": GRID,
            "grid.linewidth": 0.8,
            "grid.linestyle": "-",
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "xtick.labelcolor": INK_2,
            "ytick.labelcolor": INK_2,
            "legend.frameon": False,
            "lines.linewidth": 2,
            "lines.solid_capstyle": "round",
            "lines.solid_joinstyle": "round",
        }
    )


def _line(ax, x, y, ci, color, marker, label):
    ax.fill_between(x, np.maximum(y - ci, 1e-9), y + ci, color=color, alpha=0.12, linewidth=0)
    ax.plot(x, y, color=color, marker=marker, markersize=7, markeredgecolor=SURFACE, markeredgewidth=1.5, label=label)


def _finish(fig, title: str, subtitle: str, path: Path, handles=None, labels=None, ncol=4) -> None:
    # Cabeçalho em faixa fixa (polegadas a partir do topo): título, subtítulo, legenda.
    h = fig.get_size_inches()[1]
    fig.text(0.01, 1 - 0.12 / h, title, ha="left", va="top", fontsize=14, fontweight="bold", color=INK)
    fig.text(0.01, 1 - 0.48 / h, subtitle, ha="left", va="top", fontsize=9.5, color=INK_2)
    if handles:
        fig.legend(
            handles, labels, loc="upper left", bbox_to_anchor=(0.005, 1 - 0.95 / h), ncol=ncol, fontsize=9.5,
            handlelength=2.2, columnspacing=1.6,
        )  # fmt: skip
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


HEADER_IN = 1.55


def _grid(rows: int, cols: int, height: float = 2.6, width: float = 3.6, **kw):
    fig_h = height * rows + HEADER_IN
    fig, axes = plt.subplots(rows, cols, figsize=(width * cols, fig_h), squeeze=False, **kw)
    fig.subplots_adjust(top=1 - HEADER_IN / fig_h, hspace=0.45, wspace=0.22)
    return fig, axes


def _log_ticks(ax) -> None:
    """Eixo log com rótulos legíveis (1, 2, 5, 10, 20, 50, ...) em vez de potências de 10."""
    ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1, 2, 5)))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.yaxis.set_minor_locator(NullLocator())


def _present(values, order):
    return [v for v in order if v in set(values)]


# --- Gráficos ---------------------------------------------------------------------------


def chart_by_ttl(table: pd.DataFrame, metric: str, path: Path, title: str, ylabel: str, log: bool) -> None:
    """Small multiples (linha = tamanho, coluna = topologia) com Flooding × Random Walk por TTL."""
    algos = ["flooding", "random_walk"]
    topologies = _present(table["topology"], TOPOLOGY_ORDER)
    sizes = sorted(table["num_nodes"].unique())
    fig, axes = _grid(len(sizes), len(topologies), sharex=True, sharey=True)
    ci_col = {"mean_total_messages": "ci95_total_messages", "success_rate": "ci95_success_rate",
              "mean_unique_nodes": "ci95_unique_nodes"}[metric]  # fmt: skip
    for i, n in enumerate(sizes):
        for j, topo in enumerate(topologies):
            ax = axes[i][j]
            for algo in algos:
                d = table[(table.num_nodes == n) & (table.topology == topo) & (table.algorithm == algo)]
                if d.empty:
                    continue
                y, ci = d[metric].to_numpy(), d[ci_col].fillna(0).to_numpy()
                if metric == "success_rate":
                    y, ci = 100 * y, 100 * ci
                _line(ax, d["ttl"].to_numpy(), y, ci, COLORS[algo], MARKERS[algo], ALGO_LABEL[algo])
            ax.set_xscale("log", base=2)
            ttls = sorted(table["ttl"].unique())
            ax.set_xticks(ttls, [str(t) for t in ttls])
            ax.minorticks_off()
            if log:
                ax.set_yscale("log")
                _log_ticks(ax)
            if metric == "success_rate":
                ax.set_ylim(0, 105)
            if i == 0:
                ax.set_title(TOPOLOGY_LABEL[topo])
            if j == 0:
                ax.set_ylabel(f"{n} nós\n{ylabel}")
            if i == len(sizes) - 1:
                ax.set_xlabel("TTL")
    handles, labels = axes[0][0].get_legend_handles_labels()
    subtitle = (
        "Cache frio (E1), recursos remotos existentes (near, far, replicated). Faixa: IC 95% da média.\n"
        "As variantes informadas com cache frio produzem resultados idênticos às básicas (verificado) e são omitidas."
    )
    _finish(fig, title, subtitle, path, handles, labels, ncol=2)


def chart_size_density(table: pd.DataFrame, path: Path) -> None:
    """Efeito de tamanho e densidade no TTL de foco: mensagens e sucesso, por algoritmo."""
    d0 = table[table.ttl == FOCUS_TTL]
    algos = ["flooding", "random_walk"]
    fig, axes = _grid(2, 2, height=2.8, width=4.4)
    sizes = sorted(d0["num_nodes"].unique())
    for j, algo in enumerate(algos):
        for i, (metric, ci_col, ylabel) in enumerate(
            [("mean_total_messages", "ci95_total_messages", "Mensagens por busca"),
             ("success_rate", "ci95_success_rate", "Taxa de sucesso (%)")]
        ):  # fmt: skip
            ax = axes[i][j]
            for topo in _present(d0["topology"], TOPOLOGY_ORDER):
                d = d0[(d0.algorithm == algo) & (d0.topology == topo)].sort_values("num_nodes")
                y, ci = d[metric].to_numpy(), d[ci_col].fillna(0).to_numpy()
                if metric == "success_rate":
                    y, ci = 100 * y, 100 * ci
                _line(ax, d["num_nodes"].to_numpy(), y, ci, DENSITY_COLORS[topo], DENSITY_MARKERS[topo],
                      TOPOLOGY_LABEL[topo])  # fmt: skip
            ax.set_xscale("log")
            ax.set_xticks(sizes, [str(s) for s in sizes])
            ax.minorticks_off()
            if metric == "success_rate":
                ax.set_ylim(0, 105)
            else:
                ax.set_ylim(bottom=0)
            if i == 0:
                ax.set_title(ALGO_LABEL[algo])
            else:
                ax.set_xlabel("Número de nós")
            if j == 0:
                ax.set_ylabel(ylabel)
    handles, labels = axes[0][0].get_legend_handles_labels()
    subtitle = (
        f"Cache frio (E1), TTL {FOCUS_TTL}, recursos remotos existentes. Cor: densidade (anel < esparsa < densa). "
        "Faixa: IC 95% da média."
    )
    _finish(fig, "Impacto do tamanho e da densidade da rede", subtitle, path, handles, labels, ncol=3)


def chart_cache(table: pd.DataFrame, path: Path) -> None:
    """Workload quente: algoritmo básico (sem cache) × variante informada (cache aquecido)."""
    d0 = table[table.measurement_ttl == FOCUS_TTL]
    topologies = _present(d0["topology"], TOPOLOGY_ORDER)
    families = [("flooding", "informed_flooding"), ("random_walk", "informed_random_walk")]
    fig, axes = _grid(2, 2, height=2.9, width=4.6)
    x = np.arange(len(topologies))
    width = 0.22  # barras finas: o resto da faixa fica como respiro
    for j, family in enumerate(families):
        for i, (metric, ci_col, ylabel) in enumerate(
            [("mean_total_messages", "ci95_total_messages", "Mensagens por busca"),
             ("success_rate", "ci95_success_rate", "Taxa de sucesso (%)")]
        ):  # fmt: skip
            ax = axes[i][j]
            ax.grid(axis="x", visible=False)
            for k, algo in enumerate(family):
                d = d0[d0.algorithm == algo].set_index("topology").reindex(topologies)
                y, ci = d[metric].to_numpy(), d[ci_col].fillna(0).to_numpy()
                if metric == "success_rate":
                    y, ci = 100 * y, 100 * ci
                pos = x + (k - 0.5) * (width + 0.06)
                ax.bar(pos, y, width, color=COLORS[algo], edgecolor=SURFACE, linewidth=2, label=ALGO_LABEL[algo],
                       yerr=ci, error_kw={"ecolor": INK_2, "elinewidth": 1, "capsize": 3})  # fmt: skip
                for px, py, pc in zip(pos, y, ci):
                    label = f"{py:.0f}" if metric == "success_rate" else f"{py:.1f}"
                    ax.text(px, py + pc, label, ha="center", va="bottom", fontsize=8, color=INK_2)
            ax.set_xticks(x, [TOPOLOGY_LABEL[t].split(" (")[0] for t in topologies])
            if metric == "success_rate":
                ax.set_ylim(0, 112)
            else:
                ax.set_ylim(0, ax.get_ylim()[1] * 1.12)
            if i == 0:
                ax.set_title(f"{ALGO_LABEL[family[0]]} × {ALGO_LABEL[family[1]]}")
            if j == 0:
                ax.set_ylabel(ylabel)
    handles, labels = [], []
    for ax in axes[0]:
        h, lab = ax.get_legend_handles_labels()
        handles += h
        labels += lab
    subtitle = (
        f"Workload quente (E2), fase de medição, TTL {FOCUS_TTL}; todas as redes e tamanhos. Mesma sequência de "
        "consultas para os quatro algoritmos;\nos básicos não usam cache. Barra de erro: IC 95%."
    )
    _finish(fig, "Efeito do cache: algoritmo básico × variante informada", subtitle, path, handles, labels)


def build_charts(tables: dict[str, pd.DataFrame], out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    apply_style()
    by_size = tables["cold_remote_by_size"]
    paths = [
        out / "1_mensagens_por_ttl.png",
        out / "2_sucesso_por_ttl.png",
        out / "3_nos_envolvidos_por_ttl.png",
        out / "4_tamanho_e_densidade.png",
        out / "5_cache_basico_vs_informado.png",
    ]
    chart_by_ttl(by_size, "mean_total_messages", paths[0], "Mensagens por busca × TTL", "Mensagens (log)", log=True)
    chart_by_ttl(by_size, "success_rate", paths[1], "Taxa de sucesso × TTL", "Sucesso (%)", log=False)
    chart_by_ttl(by_size, "mean_unique_nodes", paths[2], "Nós envolvidos por busca × TTL", "Nós (log)", log=True)
    chart_size_density(by_size, paths[3])
    chart_cache(tables["warm_measurement_by_topology"], paths[4])
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gera tabelas e gráficos dos experimentos")
    parser.add_argument("--input", default="results/raw/searches.csv")
    parser.add_argument("--output", default="results")
    args = parser.parse_args(argv)

    df = pd.read_csv(args.input)
    df["success"] = df["success"].astype(bool)
    out = Path(args.output)
    tables = build_tables(df, out / "tables")
    paths = build_charts(tables, out / "charts")
    for name in sorted(p.name for p in (out / "tables").glob("*.csv")):
        print(f"tabela  {out / 'tables' / name}")
    for p in paths:
        print(f"gráfico {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
