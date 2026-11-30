"""Interface de linha de comando (docs/README.md §14).

    python -m p2p.cli validate --config configs/demo_6.json
    python -m p2p.cli search --config configs/demo_6.json --node-id n1 --resource-id r49 --ttl 3 --algo flooding
    python -m p2p.cli interactive --config configs/demo_6.json

Códigos de saída: 0 operação concluída (inclusive busca sem sucesso),
1 configuração inválida, 2 parâmetros de busca inválidos.
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from collections.abc import Callable

from p2p.config import ConfigError, load_config
from p2p.metrics import Event, EventType
from p2p.models import Algorithm, SearchResult, TerminationReason
from p2p.network import Network
from p2p.simulator import SearchInputError, Simulator

EXIT_OK = 0
EXIT_CONFIG = 1
EXIT_INPUT = 2

ALGORITHMS = [a.value for a in Algorithm]


# --- Formatação ---------------------------------------------------------------------


def format_result(result: SearchResult) -> str:
    header = f"Solicitante: {result.node_id} | Recurso: {result.resource_id} | TTL: {result.ttl}"
    if result.seed is not None:
        header += f" | Seed: {result.seed}"
    if result.success:
        found = (
            f"Encontrado: sim | Proprietário: {result.owner_id} | Respondente: {result.responder_id}"
            f" | Via: {result.found_via.value}"
        )
    else:
        found = "Encontrado: não"
    lines = [
        f"Algoritmo: {result.algo.value}",
        header,
        found,
        f"Mensagens de busca: {result.query_messages}",
        f"Mensagens de resposta: {result.response_messages}",
        f"Total de mensagens: {result.total_messages}",
        f"Total de nós envolvidos: {result.unique_nodes} ({', '.join(result.involved_node_ids)})",
        f"Duplicatas descartadas: {result.duplicate_queries}",
        f"Mensagens pendentes no término: {result.pending_at_stop}",
    ]
    if result.algo.informed:
        lines.append(f"Acertos de cache: {result.cache_hits}")
        if result.termination_reason == TerminationReason.RESPONSE_RECEIVED:
            lines.append(f"Cache atualizado: {result.node_id} aprendeu {result.resource_id} -> {result.owner_id}")
    lines.append(f"Motivo do término: {result.termination_reason.value}")
    return "\n".join(lines)


def format_event(event: Event) -> str:
    text = f"{event.sequence:>4}  {event.type.value:<18} {event.node_id:<6}"
    if event.type in (EventType.QUERY_SENT, EventType.QUERY_RECEIVED):
        text += f" {event.sender_id} -> {event.recipient_id}  ttl={event.ttl}"
    elif event.type in (EventType.RESPONSE_SENT, EventType.RESPONSE_RECEIVED):
        text += f" {event.sender_id} => {event.recipient_id}  (direta)"
    elif event.ttl is not None:
        text += f" ttl={event.ttl}"
    details = " ".join(f"{k}={v}" for k, v in event.details.items())
    if details:
        text += f"  {details}"
    return f"{text}  [msgs={event.total_messages}]"


def format_trace(result: SearchResult) -> str:
    return "\n".join(format_event(e) for e in result.events)


def format_network(network: Network, source: str) -> str:
    graph = network.graph
    degrees = [d for _, d in graph.degree]
    cfg = network.config
    lines = [
        f"Configuração válida: {source}",
        f"Nós: {network.num_nodes} | Arestas: {graph.number_of_edges()} | "
        f"Vizinhos permitidos: {cfg.min_neighbors}–{cfg.max_neighbors}",
        f"Grau observado: mín {min(degrees)}, máx {max(degrees)}, médio {sum(degrees) / len(degrees):.2f}",
    ]
    return "\n".join(lines)


def format_nodes(network: Network) -> str:
    lines = []
    for node_id in network.node_ids():
        neighbors = ", ".join(network.neighbors_of(node_id)) or "-"
        resources = ", ".join(sorted(network.resources_of(node_id)))
        lines.append(f"{node_id:<6} vizinhos: {neighbors:<24} recursos: {resources}")
    return "\n".join(lines)


def format_caches(network: Network, node_id: str | None = None) -> str:
    node_ids = [node_id] if node_id else network.node_ids()
    lines = []
    for nid in node_ids:
        cache = network.cache_of(nid)
        if cache or node_id:
            entries = ", ".join(f"{r} -> {o}" for r, o in sorted(cache.items())) or "(vazio)"
            lines.append(f"{nid:<6} {entries}")
    return "\n".join(lines) if lines else "Todos os caches estão vazios."


# --- Subcomandos --------------------------------------------------------------------


def cmd_validate(args: argparse.Namespace) -> int:
    try:
        network = Network(load_config(args.config))
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return EXIT_CONFIG
    print(format_network(network, args.config))
    return EXIT_OK


def cmd_search(args: argparse.Namespace) -> int:
    try:
        network = Network(load_config(args.config))
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return EXIT_CONFIG
    code, result = run_search(
        Simulator(network), args.node_id, args.resource_id, args.ttl, args.algo, args.seed, err=sys.stderr
    )
    if result is None:
        return code
    if args.json:
        print(json.dumps(result.to_dict(include_events=args.trace), ensure_ascii=False, indent=2))
    else:
        if args.trace:
            print(format_trace(result))
            print()
        print(format_result(result))
    return EXIT_OK


def run_search(simulator, node_id, resource_id, ttl, algo, seed, *, err) -> tuple[int, SearchResult | None]:
    """Executa a busca convertendo erros de entrada em mensagens legíveis."""
    try:
        return EXIT_OK, simulator.search(node_id, resource_id, ttl, algo, seed)
    except SearchInputError as exc:
        print(f"Parâmetro inválido: {exc}", file=err)
        return EXIT_INPUT, None


def cmd_interactive(args: argparse.Namespace) -> int:
    try:
        network = Network(load_config(args.config))
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return EXIT_CONFIG
    InteractiveSession(network, args.config).run()
    return EXIT_OK


# --- Sessão interativa ----------------------------------------------------------------

HELP = """Comandos:
  buscar [origem recurso ttl algoritmo [seed]]   executa uma busca (pergunta o que faltar)
  trace                                          mostra o log de eventos da última busca
  rede                                           lista nós, vizinhos e recursos
  cache [nó]                                     mostra os caches (todos não vazios ou de um nó)
  limpar-cache                                   esvazia os caches de todos os nós
  carregar <arquivo>                             carrega e valida outra configuração
  ajuda                                          mostra esta ajuda
  sair                                           encerra a sessão"""


class InteractiveSession:
    """Mantém a rede (e seus caches) carregada entre buscas."""

    def __init__(
        self,
        network: Network,
        source: str,
        *,
        input_fn: Callable[[str], str] = input,
        out=None,
    ):
        self.network = network
        self.source = source
        self.simulator = Simulator(network)
        self.last_result: SearchResult | None = None
        self._input = input_fn
        self._out = out or sys.stdout

    def say(self, text: str = "") -> None:
        print(text, file=self._out)

    def run(self) -> None:
        self.say(format_network(self.network, self.source))
        self.say(f"Algoritmos: {', '.join(ALGORITHMS)}")
        self.say("Digite 'ajuda' para ver os comandos.")
        while True:
            try:
                line = self._input("\np2p> ").strip()
            except (EOFError, KeyboardInterrupt):
                self.say()
                break
            if not line:
                continue
            try:
                command, *rest = shlex.split(line)
            except ValueError as exc:
                self.say(f"Comando inválido: {exc}")
                continue
            if command in ("sair", "exit", "quit"):
                break
            handler = self._commands().get(command)
            if handler is None:
                self.say(f"Comando desconhecido: {command}. Digite 'ajuda'.")
                continue
            try:
                handler(rest)
            except (EOFError, KeyboardInterrupt):
                self.say("\nOperação cancelada.")

    def _commands(self) -> dict[str, Callable[[list[str]], None]]:
        return {
            "buscar": self.do_search,
            "trace": self.do_trace,
            "rede": lambda _: self.say(format_nodes(self.network)),
            "cache": self.do_cache,
            "limpar-cache": self.do_clear_cache,
            "carregar": self.do_load,
            "ajuda": lambda _: self.say(HELP),
        }

    def do_search(self, args: list[str]) -> None:
        if len(args) > 5:
            self.say("Uso: buscar [origem recurso ttl algoritmo [seed]]")
            return
        prompts = ["Origem", "Recurso", "TTL", f"Algoritmo ({'/'.join(ALGORITHMS)})"]
        values = list(args) + [self._input(f"{p}: ").strip() for p in prompts[len(args) :]]
        if len(args) < 4:
            values.append(self._input("Seed (vazio = aleatória): ").strip())
        node_id, resource_id, ttl_text, algo, *seed_part = values
        seed_text = seed_part[0] if seed_part else ""

        try:
            ttl = int(ttl_text)
            seed = int(seed_text) if seed_text else None
        except ValueError:
            self.say("Parâmetro inválido: TTL e seed devem ser inteiros.")
            return
        _, result = run_search(self.simulator, node_id, resource_id, ttl, algo, seed, err=self._out)
        if result is not None:
            self.last_result = result
            self.say(format_result(result))

    def do_trace(self, _: list[str]) -> None:
        if self.last_result is None:
            self.say("Nenhuma busca executada nesta sessão.")
        else:
            self.say(format_trace(self.last_result))

    def do_cache(self, args: list[str]) -> None:
        if args and not self.network.has_node(args[0]):
            self.say(f"Nó inexistente: {args[0]}")
            return
        self.say(format_caches(self.network, args[0] if args else None))

    def do_clear_cache(self, _: list[str]) -> None:
        self.network.clear_caches()
        self.say("Caches esvaziados.")

    def do_load(self, args: list[str]) -> None:
        if len(args) != 1:
            self.say("Uso: carregar <arquivo>")
            return
        try:
            network = Network(load_config(args[0]))
        except ConfigError as exc:
            self.say(str(exc))
            self.say(f"Configuração atual mantida: {self.source}")
            return
        self.network, self.source = network, args[0]
        self.simulator = Simulator(network)
        self.last_result = None
        self.say(format_network(network, args[0]))


# --- Entrada ------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="p2p", description="Simulador de busca em redes P2P não estruturadas")
    sub = parser.add_subparsers(dest="command", required=True)

    validate = sub.add_parser("validate", help="valida um arquivo de configuração")
    validate.add_argument("--config", required=True, help="arquivo JSON da rede")
    validate.set_defaults(handler=cmd_validate)

    search = sub.add_parser("search", help="executa uma busca em uma rede nova (caches vazios)")
    search.add_argument("--config", required=True, help="arquivo JSON da rede")
    search.add_argument("--node-id", required=True, help="nó que inicia a busca")
    search.add_argument("--resource-id", required=True, help="recurso buscado (pode não existir)")
    search.add_argument("--ttl", required=True, type=int, help="TTL inicial (inteiro >= 0)")
    search.add_argument("--algo", required=True, choices=ALGORITHMS, help="algoritmo de busca")
    search.add_argument("--seed", type=int, default=None, help="seed do sorteio (random walk)")
    search.add_argument("--json", action="store_true", help="saída estruturada em JSON")
    search.add_argument("--trace", action="store_true", help="exibe o log de eventos")
    search.set_defaults(handler=cmd_search)

    interactive = sub.add_parser("interactive", help="sessão com rede e caches persistentes")
    interactive.add_argument("--config", required=True, help="arquivo JSON da rede")
    interactive.set_defaults(handler=cmd_interactive)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
