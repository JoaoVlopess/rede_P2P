import io
import json
import subprocess
import sys

import pytest
from conftest import CONFIGS

from p2p.cli import InteractiveSession, main
from p2p.network import Network

DEMO = str(CONFIGS / "demo_6.json")
SELF_LOOP = str(CONFIGS / "invalid" / "self_loop.json")


def search_args(*extra, node="n1", resource="r49", ttl="3", algo="flooding", config=DEMO):
    return ["search", "--config", config, "--node-id", node, "--resource-id", resource, "--ttl", ttl, "--algo", algo, *extra]


# --- validate -------------------------------------------------------------------------


def test_validate_valid_config(capsys):
    assert main(["validate", "--config", DEMO]) == 0
    out = capsys.readouterr().out
    assert "Configuração válida" in out
    assert "Nós: 6 | Arestas: 6" in out


def test_validate_invalid_config(capsys):
    assert main(["validate", "--config", SELF_LOOP]) == 1
    captured = capsys.readouterr()
    assert "[self_loop]" in captured.err
    assert captured.out == ""


def test_validate_missing_file(capsys, tmp_path):
    assert main(["validate", "--config", str(tmp_path / "x.json")]) == 1
    assert "file_not_found" in capsys.readouterr().err


# --- search -------------------------------------------------------------------------------


def test_search_reference_output(capsys):
    assert main(search_args()) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Algoritmo: flooding"
    assert lines[1] == "Solicitante: n1 | Recurso: r49 | TTL: 3"
    assert lines[2].startswith("Encontrado: sim | Proprietário: n6 | Respondente: n6")
    assert "Mensagens de busca: 6" in lines
    assert "Mensagens de resposta: 1" in lines
    assert "Total de mensagens: 7" in lines
    assert any(line.startswith("Total de nós envolvidos: 6") for line in lines)
    assert "Motivo do término: response_received" in lines


def test_search_without_success_exits_zero(capsys):
    assert main(search_args(resource="r999")) == 0
    assert "Encontrado: não" in capsys.readouterr().out


def test_search_random_walk_with_seed_is_reproducible(capsys):
    main(search_args("--seed", "7", algo="random_walk", ttl="6"))
    first = capsys.readouterr().out
    main(search_args("--seed", "7", algo="random_walk", ttl="6"))
    assert capsys.readouterr().out == first
    assert "Seed: 7" in first


def test_search_json(capsys):
    assert main(search_args("--json")) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["success"] is True
    assert data["owner_id"] == "n6"
    assert data["total_messages"] == 7
    assert data["algo"] == "flooding"
    assert "events" not in data


def test_search_json_with_trace(capsys):
    main(search_args("--json", "--trace"))
    data = json.loads(capsys.readouterr().out)
    assert [e["type"] for e in data["events"]].count("QUERY_SENT") == 6


def test_search_trace(capsys):
    main(search_args("--trace"))
    out = capsys.readouterr().out
    assert "QUERY_SENT" in out and "DUPLICATE_DROPPED" in out
    assert "n6 => n1" in out  # RESPONSE direta


@pytest.mark.parametrize(
    "kwargs",
    [{"node": "n99"}, {"ttl": "-1"}, {"resource": " "}],
)
def test_search_invalid_parameters(capsys, kwargs):
    assert main(search_args(**kwargs)) == 2
    captured = capsys.readouterr()
    assert "Parâmetro inválido" in captured.err
    assert captured.out == ""


@pytest.mark.parametrize("extra", [["--algo", "bfs"], ["--ttl", "três"]])
def test_search_rejected_by_argparse(extra):
    args = search_args()
    flag = extra[0]
    args[args.index(flag) + 1] = extra[1]
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2


def test_search_invalid_config(capsys):
    assert main(search_args(config=SELF_LOOP)) == 1
    assert "[self_loop]" in capsys.readouterr().err


@pytest.mark.parametrize("algo", ["flooding", "random_walk"])
def test_both_algorithms_run(capsys, algo):
    assert main(search_args("--seed", "1", algo=algo)) == 0
    assert f"Algoritmo: {algo}" in capsys.readouterr().out


@pytest.mark.parametrize("removed", ["informed_flooding", "informed_random_walk"])
def test_informed_variants_are_not_offered(removed):
    with pytest.raises(SystemExit) as exc:
        main(search_args(algo=removed))
    assert exc.value.code == 2


def test_module_entry_point():
    proc = subprocess.run(
        [sys.executable, "-m", "p2p.cli", *search_args()], capture_output=True, text=True, check=False
    )
    assert proc.returncode == 0
    assert "Total de mensagens: 7" in proc.stdout


# --- interactive ----------------------------------------------------------------------


def run_session(lines, network=None):
    inputs = iter(lines)
    out = io.StringIO()

    def fake_input(prompt):
        try:
            return next(inputs)
        except StopIteration:
            raise EOFError from None

    session = InteractiveSession(network or Network.from_file(DEMO), DEMO, input_fn=fake_input, out=out)
    session.run()
    return session, out.getvalue()


def test_interactive_search_one_line():
    session, out = run_session(["buscar n1 r49 3 flooding", "sair"])
    assert "Total de mensagens: 7" in out
    assert session.last_result.owner_id == "n6"


def test_interactive_search_with_prompts():
    session, out = run_session(["buscar", "n1", "r49", "3", "random_walk", "42", "sair"])
    assert session.last_result.seed == 42
    assert "Seed: 42" in out


def test_interactive_keeps_network_between_searches():
    network = Network.from_file(DEMO)
    session, out = run_session(["buscar n1 r49 3 flooding", "buscar n1 r49 3 flooding"], network)
    assert session.network is network
    assert out.count("Total de mensagens: 7") == 2  # buscas sucessivas independentes


def test_interactive_cache_commands_were_removed():
    _, out = run_session(["cache", "limpar-cache"])
    assert out.count("Comando desconhecido") == 2


def test_interactive_invalid_inputs_do_not_end_session():
    session, out = run_session(
        ["buscar n99 r49 3 flooding", "buscar n1 r49 x flooding", "buscar n1 r49 3 bfs", "comando", "buscar n1 r49 3 flooding"]
    )
    assert "nó de origem inexistente" in out
    assert "TTL e seed devem ser inteiros" in out
    assert "algoritmo inválido" in out
    assert "Comando desconhecido" in out
    assert session.last_result.total_messages == 7


def test_interactive_load_invalid_keeps_current_network():
    network = Network.from_file(DEMO)
    session, out = run_session([f"carregar {SELF_LOOP}"], network)
    assert "[self_loop]" in out
    assert "Configuração atual mantida" in out
    assert session.network is network


def test_interactive_load_new_config_replaces_network():
    network = Network.from_file(DEMO)
    session, out = run_session([f"carregar {DEMO}"], network)
    assert session.network is not network
    assert "Configuração válida" in out


def test_interactive_trace_and_network_listing():
    _, out = run_session(["trace", "rede", "buscar n1 r49 3 flooding", "trace"])
    assert "Nenhuma busca executada" in out
    assert "n6     vizinhos: n4, n5" in out
    assert "RESPONSE_RECEIVED" in out


def test_interactive_ends_on_eof():
    session, _ = run_session([])
    assert session.last_result is None
