# Simulador de Busca em Redes P2P

Trabalho 7 — Computação Distribuída (UNIFOR), Prof. Nabor C. Mendonça.

Simulador de uma rede P2P não estruturada: lê uma configuração JSON, valida a rede e executa buscas por recursos com dois algoritmos — `flooding` e `random_walk` —, informando o total de mensagens trocadas e o total de nós envolvidos. Inclui interface gráfica com animação das mensagens e um pipeline de experimentos comparativos.

- Especificação de implementação (contrato do projeto): [docs/README.md](docs/README.md)
- Registro da suíte de testes: [docs/TESTS.md](docs/TESTS.md)
- Roteiro da apresentação: [docs/presentation_outline.md](docs/presentation_outline.md)
- Enunciado: [docs/Trabalho 7 – Implementação de Algoritmos de Busca em Sistemas P2P.pdf](docs/)

## Instalação

Requer Python 3.11 ou superior (testado com 3.12.3 no Linux).

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
python -m pip install -r requirements.txt
python -m pytest -q          # 245 passed
```

Em cada terminal novo, ative o ambiente antes de rodar qualquer comando: `source .venv/bin/activate`.

## Uso

### Validar uma configuração

```bash
python -m p2p.cli validate --config configs/demo_6.json
python -m p2p.cli validate --config configs/invalid/disconnected.json   # rejeitada (código de saída 1)
```

### Executar uma busca

```bash
python -m p2p.cli search --config configs/demo_6.json --node-id n1 --resource-id r49 --ttl 3 --algo flooding
```

```text
Algoritmo: flooding
Solicitante: n1 | Recurso: r49 | TTL: 3
Encontrado: sim | Proprietário: n6 | Respondente: n6
Mensagens de busca: 6
Mensagens de resposta: 1
Total de mensagens: 7
Total de nós envolvidos: 6 (n1, n2, n3, n4, n5, n6)
Duplicatas descartadas: 1
Mensagens pendentes no término: 0
Motivo do término: response_received
```

| Opção | Efeito |
|---|---|
| `--algo` | `flooding` ou `random_walk` |
| `--seed N` | Torna o Random Walk reproduzível (sem seed, uma é sorteada e mostrada) |
| `--trace` | Mostra o log de eventos, mensagem por mensagem |
| `--json` | Saída estruturada (com `--trace`, inclui os eventos) |

Cada `search` usa uma rede nova. Códigos de saída: `0` busca executada (com ou sem sucesso), `1` configuração inválida, `2` parâmetro inválido. Um recurso inexistente não é erro: a busca roda e termina com `Encontrado: não`.

### Sessão interativa (várias buscas sem recarregar a rede)

```bash
python -m p2p.cli interactive --config configs/demo_6.json
```

```text
p2p> buscar n1 r49 3 flooding          # 7 mensagens, encontrado em n6
p2p> buscar n1 r49 6 random_walk 5     # seed 5: 6 mensagens, não encontrado
p2p> trace                             # log da última busca
p2p> sair
```

Outros comandos: `rede`, `carregar <arquivo>`, `ajuda`. Sem argumentos, `buscar` pergunta cada parâmetro.

### Interface gráfica

```bash
streamlit run app.py            # abre http://localhost:8501
```

Escolha a configuração na barra lateral, preencha origem, recurso, TTL e algoritmo e clique em **Executar busca**. A animação começa sozinha: cada mensagem anda pela rede na ordem em que foi entregue (azul: QUERY pela aresta; laranja: RESPONSE direta ao solicitante, sem aresta). Controles abaixo do gráfico: ▶ 0,5× / 1× / 2×, pausar, reiniciar e slider. O painel **Inspecionar evento a evento** mostra o log detalhado. A animação apenas reproduz o log; a busca não é executada de novo.

## Configurações

| Pasta | Conteúdo |
|---|---|
| `configs/demo_6.json` | Rede de referência (anel de 6 nós) usada nos exemplos e testes manuais |
| `configs/benchmark/` | 28 redes dos experimentos: anel, esparsa e densa × 12, 30, 100 e 500 nós × 3 sorteios; `manifest.json` guarda metadados e consultas |
| `configs/invalid/` | 10 configurações inválidas, cada uma violando uma regra de validação |

Formato (equivalente ao exemplo da p. 7 do enunciado):

```json
{
  "num_nodes": 6,
  "min_neighbors": 2,
  "max_neighbors": 3,
  "resources": {"n1": ["r1", "r2"], "n2": ["r3"], "...": ["..."]},
  "edges": [["n1", "n2"], ["n1", "n3"], ["...", "..."]]
}
```

Validações: rede conectada, número de vizinhos dentro de `min_neighbors`–`max_neighbors`, nenhum nó sem recursos, nenhuma autoaresta, além de JSON bem-formado, chaves e arestas não duplicadas, nós das arestas declarados, `num_nodes` coerente e recursos não repetidos no mesmo nó.

## Experimentos

```bash
python -m experiments.generate_configs --output configs --seed 2026            # 28 redes em configs/benchmark/
python -m experiments.run --configs configs --output results/raw --trials 30   # 86.800 buscas, ~20 s com 16 núcleos
python -m experiments.plot --input results/raw/searches.csv --output results
```

Em cada rede: 5 origens × 5 categorias de recurso (local, próximo, mais distante, replicado, inexistente) × TTL 2, 4, 8, 16. Flooding roda uma vez (determinístico); Random Walk roda com 30 seeds. Rede nova a cada busca.

Saídas:

| Caminho | Conteúdo |
|---|---|
| `results/raw/searches.csv` | Uma linha por busca (~11 MB, fora do git; regenerado de forma idêntica) |
| `results/raw/manifest.json` | Parâmetros, versões, seeds e sha256 do CSV |
| `results/tables/*.csv` | Agregados com média, desvio, IC 95% e taxa de sucesso; `slide_overview_ttl8.csv` é o resumo para slides |
| `results/charts/*.png` | Os 4 gráficos comparativos |

O pipeline é reproduzível: a mesma entrada gera o mesmo CSV byte a byte, inclusive entre processos com `PYTHONHASHSEED` diferente (verificado por teste).

## Resultados (TTL 8, recursos remotos, média de 12, 30, 100 e 500 nós)

| Topologia | Flooding: sucesso | mensagens | nós | Random Walk: sucesso | mensagens | nós |
|---|---:|---:|---:|---:|---:|---:|
| Anel | 73% | 10,2 | 10,4 | 31% | 7,0 | 4,2 |
| Esparsa | 91% | 105,4 | 66,8 | 29% | 7,1 | 5,4 |
| Densa | 100% | 388,6 | 106,7 | 30% | 7,1 | 6,3 |

- Flooding encontra o recurso sempre que há um proprietário a no máximo TTL saltos, mas o custo cresce com densidade e tamanho: com TTL 8, a rede densa custa 323 mensagens com 100 nós e 1.054 com 500; uma busca sem sucesso com TTL 16 chega a 2.501 mensagens.
- Nas redes de 500 nós o TTL passa a limitar o alcance: na esparsa (diâmetro 13), o Flooding encontra 67% dos recursos com TTL 8 (266 mensagens) e 100% com TTL 16 (363 mensagens).
- Random Walk custa no máximo TTL + 1 mensagens, mas encontra de 18% a 76% das vezes, conforme a rede e o TTL.

Esses valores vêm de `results/tables/` e mudam se o código, as redes ou as seeds mudarem.

## Organização do código

```text
src/p2p/
├── config.py         # leitura e validação do JSON
├── models.py         # Node, mensagens QUERY/RESPONSE, SearchResult
├── network.py        # topologia e registro interno de nós (entrega por ID)
├── simulator.py      # transporte, fila FIFO, ciclo de vida da busca
├── metrics.py        # contadores e log de eventos
├── algorithms/       # flooding.py, random_walk.py
├── cli.py            # validate, search, interactive
└── visualization.py  # desenho da rede, reprodução do log e animação
app.py                # interface Streamlit
experiments/          # generate_configs.py, run.py, plot.py
tests/                # 245 testes (pytest)
```

## Convenções adotadas

O enunciado não detalha estes pontos; as regras completas estão na §2.2 da especificação. Por orientação do professor, as variantes informadas (`informed_flooding`, `informed_random_walk`) e o cache local listados na p. 9 do enunciado não fazem parte do trabalho.

- A RESPONSE vai diretamente ao solicitante, pelo ID, e conta como uma mensagem; não cria aresta nem passa pelos nós intermediários.
- Com TTL 0, o nó ainda consulta seus recursos, mas não repassa a QUERY.
- No Flooding, o nó não devolve a QUERY a quem a enviou e descarta cópias repetidas da mesma busca; o envio repetido conta como mensagem.
- No Random Walk, o sorteio inclui todos os vizinhos; revisitas e retorno ao remetente são permitidos.
- A busca termina quando a primeira RESPONSE chega ao solicitante ou quando a fila esvazia. Mensagens já enviadas até ali contam.
- Nós envolvidos: o solicitante mais todo nó que enviou ou recebeu alguma mensagem.

## Limitações

Entrega FIFO sem perdas nem latência, uma busca por vez, rede e recursos estáticos durante a sessão. Não modela churn, NAT ou falhas. A duração da execução em Python não representa tempo de rede.

## Entrega

O enunciado pede slides compartilhados no Google Drive (integrantes, funcionalidades, tabelas e gráficos) e uma demonstração ao vivo. O roteiro dos slides e da demonstração está em [docs/presentation_outline.md](docs/presentation_outline.md). Compartilhar os slides e apresentar são ações da equipe.
