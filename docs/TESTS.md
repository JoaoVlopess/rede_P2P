# Registro de testes

Resultado real da suíte automatizada (docs/README.md §16). Atualizar este arquivo sempre que a suíte mudar.

## Execução registrada

| Item | Valor |
|---|---|
| Data | 2026-11-30 |
| Sistema | Linux 7.0.11 |
| Python | 3.12.3 |
| networkx | 3.7 |
| pytest | 9.2.0 |
| pandas / matplotlib / numpy | 3.1.2 / 3.11.2 / 2.5.5 |
| streamlit / plotly | 1.67.0 / 7.2.0 |
| Comando | `python -m pytest -q` |
| Resultado | **346 passed** em ~15 s, 0 falhas, 0 ignorados, 0 avisos |

| Arquivo | Testes | Escopo |
|---|---:|---|
| `tests/test_config.py` | 53 | Leitura do JSON, quatro validações obrigatórias, validações complementares, fixtures de `configs/invalid/` |
| `tests/test_transport.py` | 19 | QUERY restrita a vizinhos, RESPONSE direta à origem, FIFO, encerramento, log |
| `tests/test_simulator.py` | 9 | Validação dos parâmetros de busca, limpeza do estado temporário |
| `tests/test_flooding.py` | 18 | Exemplo de referência, TTL, ciclos, duplicatas, respostas concorrentes |
| `tests/test_random_walk.py` | 38 | Percursos de referência, revisitas, seeds, limites da §11.4 |
| `tests/test_cache.py` | 65 | Variantes informadas: cache frio/quente/intermediário, isolamento, equivalência com os básicos |
| `tests/test_cli.py` | 31 | `validate`, `search`, `interactive`, JSON, códigos de saída |
| `tests/test_integration.py` | 80 | Invariantes da §16.1 em 8 topologias × 4 algoritmos |
| `tests/test_experiments.py` | 13 | Gerador de topologias, executor, gráficos e reprodutibilidade entre processos (C8) |
| `tests/test_visualization.py` | 18 | Reprodução do log, animação (ordem FIFO, trajeto das mensagens, RESPONSE direta), interface Streamlit via `AppTest` (C9) |
| `tests/test_package.py` | 2 | Instalação e importação |

## Rastreabilidade da tabela da §16

| Caso da especificação | Teste |
|---|---|
| Configuração válida de seis nós | `test_config.py::test_demo_6_loads` |
| Dois componentes desconectados | `test_config.py::test_rejects_disconnected_network` |
| Grau menor que o mínimo / maior que o máximo | `test_config.py::test_rejects_degree_below_min`, `test_rejects_degree_above_max` |
| Nó sem recurso | `test_config.py::test_rejects_node_without_resources` |
| Autoaresta | `test_config.py::test_rejects_self_loop` |
| Endpoint desconhecido, aresta duplicada, número divergente, JSON inválido | `test_config.py::test_rejects_unknown_endpoint`, `test_rejects_duplicate_edge_including_inverted`, `test_rejects_num_nodes_mismatch`, `test_rejects_malformed_json`, `test_rejects_duplicate_json_key` |
| Rede de um nó, limites zero | `test_config.py::test_single_node_network_is_valid`, `test_flooding.py::test_single_node_network`, `test_random_walk.py::test_single_node_network` |
| QUERY entre não vizinhos | `test_transport.py::test_query_between_non_neighbors_is_rejected` |
| RESPONSE para origem não vizinha | `test_transport.py::test_direct_response_to_non_neighbor_origin` |
| RESPONSE para destino diferente da origem | `test_transport.py::test_response_to_node_other_than_origin_is_rejected` |
| Cópias de uma QUERY em Flooding | `test_flooding.py::test_copies_keep_origin_and_have_independent_ttl` |
| Consulta com TTL 0 | `test_flooding.py::test_ttl_zero_*`, `test_random_walk.py::test_ttl_zero_*` |
| Flooding em ciclo | `test_flooding.py::test_cycle_duplicates_counted_as_sent`, `test_nonexistent_resource_is_finite_and_fails` |
| Flooding de referência (7 mensagens) | `test_flooding.py::test_reference_flooding_n1_r49_ttl3` |
| Flooding com TTL insuficiente | `test_flooding.py::test_insufficient_ttl` |
| Random Walk de referência (4 mensagens) | `test_random_walk.py::test_reference_walk_success` |
| Random Walk com revisita | `test_random_walk.py::test_reference_walk_with_revisit_fails` |
| Random Walk, seed igual | `test_random_walk.py::test_same_seed_same_walk`, `test_integration.py::test_random_walk_failure_can_happen_within_reach` |
| Recurso replicado | `test_flooding.py::test_replicated_resource_returns_a_valid_owner` |
| Recurso inexistente | `test_flooding.py::test_nonexistent_resource_is_finite_and_fails`, `test_simulator.py::test_unknown_resource_is_not_an_input_error` |
| Cache frio equivalente ao básico | `test_cache.py::test_cold_informed_flooding_matches_basic`, `test_cold_informed_random_walk_matches_basic_with_same_seed` |
| Cache quente na origem | `test_cache.py::test_warm_origin_answers_from_cache_with_ttl_zero` |
| Cache intermediário | `test_cache.py::test_intermediate_cache_answers_other_origin`, `test_intermediate_cache_shortens_informed_flooding` |
| Retorno direto: só o solicitante aprende | `test_cache.py::test_cold_informed_flooding_only_origin_learns`, `test_intermediates_never_learn` |
| Busca básica com cache quente | `test_cache.py::test_basic_algorithms_do_not_use_warm_cache`, `test_basic_flooding_ignores_intermediate_cache_and_does_not_learn` |
| Nova configuração ou reset | `test_cache.py::test_clear_caches_resets_learning`, `test_new_network_from_same_config_starts_cold`, `test_cli.py::test_interactive_load_new_config_starts_with_empty_cache` |
| Buscas sucessivas pelo mesmo recurso | `test_flooding.py::test_successive_searches_are_independent`, `test_cache.py::test_repeated_informed_searches_have_distinct_ids` |
| Resposta concorrente e fila pendente (§16.2) | `test_flooding.py::test_concurrent_responses_first_delivered_wins`, `test_cache.py::test_only_delivered_response_teaches` |
| CLI e exportação | `test_cli.py` (todos) |

## Invariantes da §16.1

`tests/test_integration.py::check_invariants` verifica cada busca contra as mensagens efetivamente aceitas pelo transporte (capturadas por um espião em `SearchContext`):

- `total_messages == query_messages + response_messages`, e os contadores batem com as mensagens capturadas;
- toda QUERY segue uma aresta; toda RESPONSE vai para a origem;
- `search_id`, `origin_id`, `resource_id` e algoritmo nunca mudam;
- TTL nunca negativo e decrementado exatamente uma vez por salto;
- `1 <= unique_nodes <= num_nodes`, igual ao conjunto de remetentes/destinatários mais a origem;
- sucesso aponta um proprietário verdadeiro; falha não tem RESPONSE;
- a operação termina uma única vez, nada é processado depois, `seen_queries` é limpo;
- a topologia não muda;
- Random Walk: `query_messages <= ttl`, `response_messages <= 1`, sem duplicatas;
- Flooding: cada nó processa no máximo uma QUERY inédita.

Topologias usadas: anel (10), caminho (7), estrela (8), completo (6), grade 3×4, árvore aleatória (12), small-world (15 e 25). Cada uma é testada com os quatro algoritmos, 3 origens, 4 categorias de recurso (local, mais distante, replicado, inexistente), TTL ∈ {0, 1, 2, 3, 6} e 10 seeds para os passeios.

Regressões adicionais derivadas das convenções:

- Flooding (frio) encontra o recurso **se e somente se** há proprietário a ≤ TTL saltos, e o proprietário retornado é o mais próximo;
- Flooding sem sucesso processa exatamente a bola de raio TTL e envia `grau(origem) + Σ(grau(v) − 1)` QUERYs, somando sobre os nós com 0 < distância < TTL;
- sessão aleatória de 150 buscas por topologia: o cache só muda na origem, só em busca informada com resposta entregue, e toda entrada aponta um proprietário real.

## Verificação por mutação

Para confirmar que a suíte detecta defeitos, quatro erros foram introduzidos manualmente, um por vez, e revertidos em seguida:

| Defeito introduzido | Detectado |
|---|---|
| Flooding reenvia ao remetente imediato | sim |
| Algoritmo básico também aprende no cache | sim |
| Flooding marca a busca como vista só após a consulta local | sim |
| Random Walk exclui o remetente do sorteio | sim |

## Limitações

- A suíte valida as convenções da §2.2. Se o professor orientar uma regra diferente, os testes correspondentes devem mudar junto com o código.
- As topologias aleatórias dos testes são fixas (seeds constantes). Os benchmarks do C8 usam topologias próprias (`configs/benchmark/`).
- A reprodutibilidade do pipeline de experimentos é verificada com `PYTHONHASHSEED` diferente em processos separados: um defeito real desse tipo (`nx.non_edges` com orientação dependente do hash) foi encontrado e corrigido no C8.
- A interface (C9) é testada com `streamlit.testing.v1.AppTest`, que executa o script sem navegador. A reprodução automática foi conferida no Chrome com Playwright (fora da suíte): a animação inicia sozinha após "Executar busca" e percorre as 7 mensagens do exemplo de referência sem erros de JavaScript.
