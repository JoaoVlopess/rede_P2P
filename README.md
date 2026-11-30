# Simulador de Busca em Redes P2P

Trabalho 7 — Computação Distribuída (UNIFOR), Prof. Nabor C. Mendonça.

Simulador de uma rede P2P não estruturada: lê uma configuração JSON, valida a rede e executa buscas por recursos com quatro algoritmos — `flooding`, `random_walk`, `informed_flooding` e `informed_random_walk` —, informando o total de mensagens trocadas e o total de nós envolvidos. Inclui interface gráfica com animação das mensagens e um pipeline de experimentos comparativos.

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
python -m pytest -q          # 346 passed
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
Encontrado: sim | Proprietário: n6 | Respondente: n6 | Via: local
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
| `--algo` | `flooding`, `informed_flooding`, `random_walk` ou `informed_random_walk` |
| `--seed N` | Torna o Random Walk reproduzível (sem seed, uma é sorteada e mostrada) |
| `--trace` | Mostra o log de eventos, mensagem por mensagem |
| `--json` | Saída estruturada (com `--trace`, inclui os eventos) |

Cada `search` usa uma rede nova, com caches vazios. Códigos de saída: `0` busca executada (com ou sem sucesso), `1` configuração inválida, `2` parâmetro inválido. Um recurso inexistente não é erro: a busca roda e termina com `Encontrado: não`.

### Sessão interativa (cache entre buscas)

```bash
python -m p2p.cli interactive --config configs/demo_6.json
```

```text
p2p> buscar n1 r49 3 informed_flooding    # 7 mensagens; n1 aprende r49 -> n6
p2p> cache                                # n1  r49 -> n6
p2p> buscar n1 r49 0 informed_flooding    # 0 mensagens: resposta do cache
p2p> buscar n3 r49 3 informed_flooding    # 4 mensagens: n1 responde pelo cache
p2p> sair
```

Outros comandos: `trace`, `rede`, `cache <nó>`, `limpar-cache`, `carregar <arquivo>`, `ajuda`. Sem argumentos, `buscar` pergunta cada parâmetro.

### Interface gráfica

```bash
streamlit run app.py            # abre http://localhost:8501
```

Escolha a configuração na barra lateral, preencha origem, recurso, TTL e algoritmo e clique em **Executar busca**. A animação começa sozinha: cada mensagem anda pela rede na ordem em que foi entregue (azul: QUERY pela aresta; laranja: RESPONSE direta ao solicitante, sem aresta). Controles abaixo do gráfico: ▶ 0,5× / 1× / 2×, pausar, reiniciar e slider. O painel **Inspecionar evento a evento** mostra o log detalhado. A animação apenas reproduz o log; a busca não é executada de novo.

## Configurações

| Pasta | Conteúdo |
|---|---|
| `configs/demo_6.json` | Rede de referência (anel de 6 nós) usada nos exemplos e testes manuais |
| `configs/benchmark/` | 21 redes dos experimentos: anel, esparsa e densa × 12, 30 e 100 nós × 3 sorteios; `manifest.json` guarda metadados e consultas |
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
python -m experiments.generate_configs --output configs --seed 2026            # 21 redes em configs/benchmark/
python -m experiments.run --configs configs --output results/raw --trials 30   # 270.816 buscas, ~12 s com 16 núcleos
python -m experiments.plot --input results/raw/searches.csv --output results
```

- **E1 — cache frio:** em cada rede, 5 origens × 5 categorias de recurso (local, próximo, mais distante, replicado, inexistente) × TTL 2, 4, 8, 16. Flooding roda uma vez (determinístico); Random Walk roda 30 seeds, as mesmas na variante informada. Rede nova a cada busca.
- **E2 — workload quente:** aquecimento (TTL 16) seguido de medição com os caches preservados; os algoritmos básicos passam pela mesma sequência sem aprender.

Saídas:

| Caminho | Conteúdo |
|---|---|
| `results/raw/searches.csv` | Uma linha por busca (~44 MB, fora do git; regenerado de forma idêntica) |
| `results/raw/manifest.json` | Parâmetros, versões, seeds e sha256 do CSV |
| `results/tables/*.csv` | Agregados com média, desvio, IC 95% e taxa de sucesso; `slide_overview_ttl8.csv` é o resumo para slides |
| `results/charts/*.png` | Os 5 gráficos comparativos |

O pipeline é reproduzível: a mesma entrada gera o mesmo CSV byte a byte, inclusive entre processos com `PYTHONHASHSEED` diferente (verificado por teste).

## Resultados (TTL 8, recursos remotos, média de 12, 30 e 100 nós)

| Topologia | Flooding: sucesso | mensagens | nós | Random Walk: sucesso | mensagens | nós |
|---|---:|---:|---:|---:|---:|---:|
| Anel | 78% | 10,0 | 10,1 | 32% | 7,0 | 4,2 |
| Esparsa | 99% | 51,7 | 30,9 | 32% | 7,1 | 5,4 |
| Densa | 100% | 166,7 | 43,8 | 34% | 7,1 | 6,1 |

- Flooding encontra o recurso sempre que há um proprietário a no máximo TTL saltos, mas o custo cresce com densidade e tamanho (até 323 mensagens na rede densa de 100 nós, ou 501 numa busca sem sucesso com TTL 16).
- Random Walk custa no máximo TTL + 1 mensagens, mas encontra de 18% a 76% das vezes, conforme a rede e o TTL.
- Com cache aquecido, Informed Flooding usa cerca de 72% menos mensagens que o Flooding, e Informed Random Walk quase dobra a taxa de sucesso (36% → 68% na rede densa).

Esses valores vêm de `results/tables/` e mudam se o código, as redes ou as seeds mudarem.

## Organização do código

```text
src/p2p/
├── config.py         # leitura e validação do JSON
├── models.py         # Node, mensagens QUERY/RESPONSE, SearchResult
├── network.py        # topologia e registro interno de nós (entrega por ID)
├── simulator.py      # transporte, fila FIFO, ciclo de vida da busca, cache
├── metrics.py        # contadores e log de eventos
├── algorithms/       # flooding.py, random_walk.py (variantes informadas usam as mesmas políticas)
├── cli.py            # validate, search, interactive
└── visualization.py  # desenho da rede, reprodução do log e animação
app.py                # interface Streamlit
experiments/          # generate_configs.py, run.py, plot.py
tests/                # 346 testes (pytest)
```

## Convenções adotadas

O enunciado não detalha estes pontos; as regras completas estão na §2.2 da especificação.

- A RESPONSE vai diretamente ao solicitante, pelo ID, e conta como uma mensagem; não cria aresta nem passa pelos nós intermediários. Por isso, nas buscas informadas, só o solicitante aprende.
- Com TTL 0, o nó ainda consulta seus recursos (e o cache, se informado), mas não repassa a QUERY.
- No Flooding, o nó não devolve a QUERY a quem a enviou e descarta cópias repetidas da mesma busca; o envio repetido conta como mensagem.
- No Random Walk, o sorteio inclui todos os vizinhos; revisitas e retorno ao remetente são permitidos.
- A busca termina quando a primeira RESPONSE chega ao solicitante ou quando a fila esvazia. Mensagens já enviadas até ali contam.
- Nós envolvidos: o solicitante mais todo nó que enviou ou recebeu alguma mensagem.

## Limitações

Entrega FIFO sem perdas nem latência, uma busca por vez, rede e recursos estáticos durante a sessão, cache sem invalidação. Não modela churn, NAT ou falhas. A duração da execução em Python não representa tempo de rede.

## Entrega

O enunciado pede slides compartilhados no Google Drive (integrantes, funcionalidades, tabelas e gráficos) e uma demonstração ao vivo. O roteiro dos slides e da demonstração está em [docs/presentation_outline.md](docs/presentation_outline.md). Compartilhar os slides e apresentar são ações da equipe.
