# Trabalho 7 — Implementação de Algoritmos de Busca em Sistemas P2P

**Disciplina:** Computação Distribuída — Universidade de Fortaleza (UNIFOR)  
**Professor:** Nabor C. Mendonça  
**Documento:** especificação oficial de desenvolvimento da equipe, versão 2.0  
**Prioridade:** `flooding` e `random_walk`; em seguida, variantes informadas.  
**Decisão central:** busca somente entre vizinhos; resposta direta ao solicitante original por ID.

> Este README é o contrato de implementação para o agente de programação. Não é um relato de um sistema já executado. Implemente, teste e documente os resultados reais. Esta versão substitui a proposta anterior de retorno pelo caminho inverso. Não reintroduza esse mecanismo.

## 1. Objetivo e escopo

Construir um simulador de uma rede P2P não estruturada. A partir de um arquivo de configuração, o programa deverá criar e validar uma rede, executar buscas por recursos armazenados em nós e comparar o custo de comunicação de diferentes algoritmos.

Em uma rede P2P não estruturada, cada nó conhece seus próprios recursos e seus vizinhos, mas não possui um catálogo global de recursos. O objetivo da busca é descobrir **qual nó possui o recurso**, e não transferir um arquivo real.

Os algoritmos deverão ser implementados manualmente, sobre uma infraestrutura comum de mensagens. A simulação pode ser executada em um único processo Python. O enunciado não exige máquinas físicas distintas, sockets, APIs, banco de dados, Docker ou serviços externos. Não acrescentar essas dependências ao núcleo.

### 1.1. Requisitos e rastreabilidade

| ID | Requisito | Fonte | Seção de implementação |
|---|---|---|---|
| R01 | Ler arquivo de configuração com quantidade de nós, limites de vizinhos, recursos e arestas | PDF p. 7 | 5 |
| R02 | Validar conectividade, limites de vizinhos, recursos não vazios e ausência de autoarestas | PDF p. 8 | 6 |
| R03 | Receber `node_id`, `resource_id`, `ttl`, `algo` | PDF p. 9 | 7, 14 |
| R04 | Executar `flooding`, `random_walk`, `informed_flooding`, `informed_random_walk` | PDF p. 9 | 10–12 |
| R05 | Informar total de mensagens e total de nós envolvidos por busca | PDF p. 9 | 13 |
| R06 | Comparar algoritmos em diferentes topologias e configurações até a resposta à origem ou o fim sem sucesso | PDF p. 5 | 16–17 |
| R07 | Slides com integrantes, funcionalidades e tabelas/gráficos; compartilhamento no Google Drive | PDF p. 6 | 20 |
| R08 | Demonstração ao vivo em diferentes topologias e configurações | PDF p. 6 | 20 |
| O01 | Representação gráfica da rede | PDF p. 10 (opcional no enunciado) | 18 |
| O02 | Animação dos nós e mensagens durante a busca | PDF p. 10 (opcional no enunciado) | 18 |

O trabalho deve ser realizado em equipe de 3–4 alunos (PDF p. 5). Mesmo com a prioridade dada em aula a Flooding e Random Walk, não omitir as variantes informadas: os quatro nomes constam expressamente na p. 9.

## 2. Decisões arquiteturais oficiais deste projeto

### 2.1. Decisões alinhadas com o aluno

1. Cada nó tem ID, recursos locais, vizinhos e cache próprio.
2. Toda QUERY contém o ID do solicitante original (`origin_id`), que nunca muda durante a busca.
3. O TTL pertence à mensagem; não é uma variável global nem um atributo permanente do nó.
4. Cada salto de QUERY reduz o TTL em uma unidade. No Flooding, cada cópia recebe o mesmo TTL decrementado, independentemente das demais cópias.
5. A propagação de QUERY é restrita às arestas do grafo, tanto no Flooding quanto no Random Walk.
6. Ao localizar um recurso, o nó envia uma RESPONSE diretamente ao solicitante original pelo ID, mesmo se eles não forem vizinhos. Segundo o aluno, essa possibilidade foi autorizada em sala pelo professor; o PDF não especifica a rota de resposta.
7. A resposta direta é uma mensagem lógica. Não criar uma nova aresta no grafo nem alterar as listas de vizinhos.
8. Não é necessário armazenar o caminho completo na mensagem. O log de eventos pode registrar a trajetória para auditoria e visualização, mas não é utilizado para rotear a resposta.
9. O componente `Network` usa um dicionário privado de nós para entregar mensagens por ID. Ele não pode ser consultado pelos algoritmos para descobrir onde recursos estão armazenados.
10. Como a resposta é direta, os nós intermediários não aprendem automaticamente a localização. O solicitante atualiza seu cache quando recebe uma resposta em busca informada.

### 2.2. Convenções adotadas para fechar as lacunas do enunciado

As regras a seguir são escolhas técnicas desta especificação, não citações do professor. Implementá-las como padrão, sem bloquear o desenvolvimento; caso a equipe obtenha orientação diferente, atualizar os testes, este documento e os experimentos em conjunto.

| Tema | Regra adotada |
|---|---|
| Grafo | Simples, não direcionado, estático durante cada sessão |
| Transporte | Confiável, sem perda, com fila FIFO e entrega em eventos discretos |
| TTL zero | Consultar recursos/cache no nó alcançado, mas não retransmitir QUERY; TTL zero na origem permite consulta local |
| Flooding | Excluir remetente imediato; descartar QUERY repetida por ID no próprio nó receptor |
| Random Walk | Sorteio uniforme entre todos os vizinhos; revisitas e retorno imediato permitidos |
| Resposta | Direta ao solicitante, sem consumir TTL e sem alterar grafo |
| Encerramento | Primeira RESPONSE entregue à origem ou fila vazia sem sucesso |
| Mensagens em trânsito | Contabilizar todos os envios efetuados antes do encerramento; não enviar novas mensagens após encerrar |
| Falha | Não gerar mensagens negativas por ramo; fila vazia representa esgotamento da busca |
| Nós envolvidos | IDs únicos da origem e dos remetentes/destinatários de mensagens enviadas |
| Cache | Local, persistente na sessão informada; somente aprende de informação efetivamente recebida; básico não consulta nem atualiza cache |
| Replicação | Um recurso pode existir em vários nós; basta retornar um proprietário válido |

**Observação sobre TTL:** a p. 3 do PDF diz que a requisição é descartada quando TTL chega a zero. Não detalha se a consulta local ocorre antes do descarte. Adotamos a consulta local antes de verificar a possibilidade de retransmissão, garantindo que TTL T permita consultar nós a T saltos. Essa semântica precisa permanecer uniforme nos quatro algoritmos.

## 3. Visão geral da arquitetura

### 3.1. Topologia lógica versus transporte

A topologia lógica define os vizinhos elegíveis para propagação das buscas. O transporte simulado representa a possibilidade de entregar uma mensagem a um destino conhecido. Em uma rede real, seria possível usar um endereço de comunicação conhecido (por exemplo, IP e porta, quando alcançáveis). Neste simulador, o ID faz o papel desse endereço lógico.

```mermaid
flowchart LR
    A["n1: solicitante"] -->|"QUERY"| B[n2]
    B -->|"QUERY"| C[n3]
    C -->|"QUERY"| D["n4: possui r49"]
    D -. "RESPONSE direta para n1" .-> A
```

No exemplo, a busca percorre três arestas e a resposta é uma única mensagem lógica. A linha tracejada não representa uma aresta persistente da topologia.

### 3.2. Dicionário de nós

Conceitualmente, `Network` mantém:

```python
nodes = {
    "n1": node_1,
    "n2": node_2,
    "n3": node_3,
    "n4": node_4,
}
```

A ideia é equivalente à de localizar uma posição conhecida em um array, porém um dicionário indexado pelo ID não depende de IDs numéricos consecutivos ou da ordem da lista. O acesso por chave é em média O(1).

Quando `n4` gera a resposta, o transporte resolve `nodes["n1"]` e agenda sua entrega. A implementação pode guardar o registro em `_nodes`, sem expô-lo aos algoritmos. Não permitir que o algoritmo percorra esse dicionário procurando recursos. O registro não representa um servidor central de busca; é infraestrutura interna de um simulador em memória.

### 3.3. Fluxo de componentes

```mermaid
flowchart TD
    F[JSON de configuração] --> V[Parser e validação]
    V --> N[Network: grafo e registro de nós]
    U[CLI ou interface] --> S[Simulator]
    N --> S
    S --> P[Processamento local do nó]
    P --> A[Política Flooding ou Random Walk]
    P --> C[Cache local, se informado]
    A --> T[Transporte e fila de mensagens]
    C --> T
    T --> S
    T --> M[Métricas e eventos]
    S --> R[SearchResult]
    M --> R
    R --> E[Experimentos, tabelas e gráficos]
    M --> G[Visualização e animação]
```

## 4. Etapa 0 — Ambiente e estrutura do repositório

### 4.1. Tecnologias

- Python 3.11+; `dataclasses`, `enum`, `json`, `argparse`, `collections.deque`, `random.Random`, `uuid`, `pathlib`, `csv`.
- NetworkX: construção, validação e layout de grafos. Não usar `shortest_path`, BFS global ou busca de atributos do grafo para implementar os algoritmos P2P.
- pytest: testes unitários, integração e regressão.
- pandas e Matplotlib: análise dos experimentos e exportação de gráficos.
- Streamlit e Plotly: interface opcional no enunciado, recomendada como última fase do projeto.

### 4.2. Estrutura proposta

```text
p2p-search-simulator/
├── README.md
├── pyproject.toml
├── requirements.txt
├── .gitignore
├── configs/
│   ├── demo_6.json
│   ├── ring_12.json
│   ├── sparse_30.json
│   ├── dense_30.json
│   └── invalid/
├── src/p2p/
│   ├── __init__.py
│   ├── models.py
│   ├── config.py
│   ├── network.py
│   ├── simulator.py
│   ├── metrics.py
│   ├── cli.py
│   └── algorithms/
│       ├── __init__.py
│       ├── flooding.py
│       └── random_walk.py
├── tests/
│   ├── test_config.py
│   ├── test_transport.py
│   ├── test_flooding.py
│   ├── test_random_walk.py
│   ├── test_cache.py
│   └── test_integration.py
├── experiments/
│   ├── __init__.py
│   ├── generate_configs.py
│   ├── run.py
│   └── plot.py
├── results/
│   ├── raw/
│   ├── tables/
│   └── charts/
├── docs/
│   └── presentation_outline.md
└── app.py                        # interface visual
```

As variantes informadas podem reutilizar os dois módulos básicos mediante uma opção `informed`; não duplicar a lógica de propagação. A interface pública aceita obrigatoriamente os quatro nomes do PDF.

### 4.3. Inicialização

Criar `pyproject.toml` com descoberta de pacotes em `src`, configuração do pytest e dependências do núcleo. Criar `requirements.txt` com as dependências de desenvolvimento e visualização (usar versões efetivamente testadas e registrá-las ao finalizar). No Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
python -m pip install -r requirements.txt
python -m pytest -q
```

Esses comandos definem o alvo de instalação após a criação dos arquivos; não são comandos de um projeto que já existe. Incluir `.venv/`, `__pycache__/`, `.pytest_cache/` e arquivos temporários no `.gitignore`.

**Critério de conclusão:** pacote importável, instalação reproduzível e estrutura pronta para testes.

## 5. Etapa 1 — Arquivo de configuração e construção da rede

Usar JSON no formato equivalente ao exemplo da p. 7. O arquivo especifica as arestas explicitamente; o carregador não deve inventar conexões ou recursos.

Criar `configs/demo_6.json` exatamente assim para servir de teste de referência:

```json
{
  "num_nodes": 6,
  "min_neighbors": 2,
  "max_neighbors": 3,
  "resources": {
    "n1": ["r1", "r2"],
    "n2": ["r3"],
    "n3": ["r4"],
    "n4": ["r5"],
    "n5": ["r6"],
    "n6": ["r49", "r72"]
  },
  "edges": [
    ["n1", "n2"], ["n1", "n3"],
    ["n2", "n4"], ["n3", "n5"],
    ["n4", "n6"], ["n5", "n6"]
  ]
}
```

```mermaid
flowchart TD
    n1["n1: r1, r2"] --- n2["n2: r3"]
    n1 --- n3["n3: r4"]
    n2 --- n4["n4: r5"]
    n3 --- n5["n5: r6"]
    n4 --- n6["n6: r49, r72"]
    n5 --- n6
```

| Campo | Tipo | Descrição |
|---|---|---|
| `num_nodes` | inteiro positivo | Número de nós declarados |
| `min_neighbors` | inteiro não negativo | Limite inferior inclusivo de vizinhos |
| `max_neighbors` | inteiro não negativo | Limite superior inclusivo de vizinhos |
| `resources` | objeto ID → lista de strings | Declara os nós e seus recursos locais |
| `edges` | lista de pares de IDs | Conexões bidirecionais da topologia |

Os IDs são strings não vazias e sensíveis a maiúsculas/minúsculas; usar `n1`, `n2` etc. nos exemplos, mas não exigir sequência numérica. Recursos são identificadores, não arquivos reais. Permitir o mesmo ID de recurso em nós diferentes. Criar os nós a partir de `resources`, inserir todas as arestas validadas em `nx.Graph`, montar vizinhanças e inicializar caches vazios e independentes.

## 6. Etapa 2 — Validação da rede

### 6.1. Quatro validações obrigatórias (PDF p. 8)

1. **Conectividade:** a rede não pode estar particionada. Usar `nx.is_connected` sobre o grafo não vazio.
2. **Grau:** cada nó deve respeitar os limites mínimo e máximo de vizinhos. Usar `graph.degree(node_id)`.
3. **Recursos:** cada nó deve possuir ao menos um recurso válido.
4. **Autoarestas:** não aceitar conexão de um nó consigo mesmo.

### 6.2. Validações complementares

- Arquivo existente, JSON bem-formado, objeto raiz e campos obrigatórios presentes.
- Inteiros reais (não aceitar `true`/`false` como inteiros); `num_nodes >= 1` e igual ao número de IDs declarados.
- `0 <= min_neighbors <= max_neighbors <= num_nodes - 1`.
- Recursos em listas não vazias, cada identificador sendo string não vazia. Rejeitar duplicação do mesmo recurso na lista de um nó ou normalizar explicitamente; adotar rejeição para manter o formato inequívoco. Replicação entre nós é válida.
- Cada aresta possui dois endpoints existentes e distintos; rejeitar duplicatas inclusive invertidas.
- Detectar chaves duplicadas no JSON, se possível no parser, para não perder declarações silenciosamente.
- Caso especial de um único nó: válido com limites zero e recursos não vazios.

Validar endpoints, duplicatas e autoarestas antes da inserção no NetworkX, pois o grafo poderia criar vértices implícitos ou colapsar duplicações. Se houver qualquer erro, retornar uma mensagem clara e não iniciar buscas. Não corrigir a topologia automaticamente.

**Critério de conclusão:** os quatro requisitos obrigatórios possuem testes independentes, e `demo_6.json` carrega corretamente.

## 7. Etapa 3 — Modelos de domínio e contratos

### 7.1. Node

| Campo | Tipo sugerido | Finalidade |
|---|---|---|
| `node_id` | `str` | Identificador único |
| `resources` | `set[str]` | Recursos que o próprio nó possui |
| `neighbors` | `tuple[str, ...]` | IDs dos vizinhos, ordenados de forma estável |
| `cache` | `dict[str, str]` | Recurso → ID do proprietário conhecido |
| `seen_queries` | `set[str]` | IDs processados pelo Flooding durante a operação |

Métodos sugeridos: `has_resource(resource_id)`, `lookup_cache(resource_id)`, `learn(resource_id, owner_id)` e `has_seen(search_id)`. Cada nó deve ter coleções próprias, nunca defaults mutáveis compartilhados. A topologia e os recursos ficam imutáveis durante a sessão; os caches podem mudar.

### 7.2. SearchRequest (entrada da operação)

| Campo | Tipo | Regra |
|---|---|---|
| `node_id` | str | Nó de origem existente |
| `resource_id` | str | Identificador não vazio; pode não existir na rede |
| `ttl` | int | Inteiro não negativo |
| `algo` | enum/string | Um dos quatro valores do enunciado |
| `seed` | int ou null | Opcional, para reproduzir sorteios |

`search_id` será criado internamente por operação (UUID ou contador de sessão). Não reutilizar IDs entre buscas, mesmo pelo mesmo recurso.

### 7.3. QueryMessage

Mensagem imutável de busca:

```json
{
  "type": "QUERY",
  "search_id": "search-001",
  "origin_id": "n1",
  "sender_id": "n2",
  "recipient_id": "n4",
  "resource_id": "r49",
  "ttl": 1,
  "algo": "flooding"
}
```

- `origin_id`: solicitante original; permanece `n1` em todas as cópias.
- `sender_id`: nó que está enviando neste salto; muda a cada envio.
- `recipient_id`: próximo vizinho; muda a cada envio.
- `search_id`: identifica a operação inteira, não cada cópia.
- `ttl`: quantidade de saltos restantes na chegada ao destinatário; cada envio usa o valor anterior menos um.
- `resource_id` e `algo`: permanecem constantes.

Não adicionar `path` como campo necessário para entrega. A trajetória, se desejada, deve ser reconstruída por logs ou registrada como telemetria opcional, sem servir de roteamento.

### 7.4. ResponseMessage

```json
{
  "type": "RESPONSE",
  "search_id": "search-001",
  "origin_id": "n1",
  "sender_id": "n6",
  "recipient_id": "n1",
  "resource_id": "r49",
  "owner_id": "n6",
  "found_via": "local"
}
```

`found_via` é `local` quando o nó respondente possui o recurso ou `cache` quando ele apenas conhece a localização. Nesse último caso, `sender_id` e `owner_id` podem ser diferentes. `recipient_id` é sempre o solicitante original. RESPONSE não contém TTL de busca: é outro tipo de mensagem.

Não confundir proprietário, respondente, remetente imediato e origem. O resultado deve indicar o proprietário, não apenas quem respondeu.

### 7.5. SearchResult

Campos mínimos e recomendados:

- `search_id`, `node_id`, `resource_id`, `algo`, `ttl`, `seed`;
- `success`, `owner_id` (nulo em falha), `responder_id`, `found_via` (local/cache/nulo);
- `query_messages`, `response_messages`, `total_messages`, `unique_nodes`, `involved_node_ids`;
- `termination_reason`: `local_hit`, `local_cache_hit`, `response_received`, `exhausted`;
- `cache_hits`, `duplicate_queries`, `processed_query_events`, `pending_at_stop` (diagnóstico);
- log ordenado de eventos, opcionalmente exportado separadamente para não sobrecarregar benchmarks.

Os contadores começam do zero a cada operação. Incluir a origem no conjunto de nós envolvidos mesmo em busca local. `found_via` indica o mecanismo que produziu o resultado vencedor, enquanto `cache_hits` contabiliza todas as consultas de cache positivas processadas até o encerramento.

## 8. Etapa 4 — Implementar Network e o transporte

A classe `Network` é responsável pela topologia e pela infraestrutura de entrega. O `Simulator` controla a operação, a fila e o relógio lógico; a política de busca decide para quais vizinhos encaminhar. Pode haver um componente de transporte separado ou integrado a `Network`, desde que os contratos abaixo sejam respeitados.

### 8.1. Contratos de envio

| Operação | Comportamento |
|---|---|
| `send_query(sender_id, recipient_id, message)` | Verifica que os IDs existem, que são vizinhos e que a mensagem pertence à operação ativa; valida TTL e agenda entrega |
| `send_response(sender_id, origin_id, message)` | Resolve o destino diretamente no dicionário de nós; valida origem e tipo de mensagem; agenda entrega sem exigir aresta |
| `deliver_next()` | Retira o evento mais antigo e entrega ao nó indicado; não incrementa novamente o contador de mensagens |
| `neighbors_of(node_id)` | Retorna apenas os vizinhos diretos; pode ser usado para validação e visualização |

Em ambas as operações de envio, primeiro validar, depois registrar o envio, atualizar métricas e enfileirar a mensagem. Não contar tentativas inválidas. O transporte deve rejeitar QUERY entre não vizinhos; RESPONSE direta a um não vizinho é permitida, mas apenas para a origem daquela busca. `send_response` deve conferir que o destinatário é o `origin_id` original, sem confiar em um valor arbitrário do respondente.

Pseudocódigo conceitual:

```python
# O contexto da busca mantém os parâmetros originais e a fila.

def send_query(sender, recipient, query):
    assert recipient in network.neighbors_of(sender)
    assert query.origin_id == context.origin_id
    assert query.ttl >= 0
    register_send(query)
    queue.append(query)


def send_response(sender, response):
    assert response.recipient_id == context.origin_id
    assert network.has_node(response.recipient_id)
    # Não verificar vizinhança para RESPONSE.
    register_send(response)
    queue.append(response)


def deliver_next():
    message = queue.popleft()
    recipient = network.resolve_for_delivery(message.recipient_id)
    process_message(recipient, message)
```

Este pseudocódigo é ilustrativo; implementar validação com exceções apropriadas (não usar apenas `assert` para entradas externas), verificar também consistência de IDs, tipo e contexto ativo. A resolução de destinatário é interna ao transporte. Não permitir leitura de recursos remotos por esse método nas políticas de busca.

### 8.2. Proibições arquiteturais

- Não percorrer todos os nós para descobrir o recurso antes de executar a busca.
- Não usar a posição conhecida do proprietário para enviar QUERY diretamente a ele.
- Não usar `nx.shortest_path` para decidir próximos saltos ou entregar respostas.
- Não criar novas arestas ao responder.
- Não atualizar automaticamente o cache de todos os nós visitados.
- Não contabilizar como mensagens as chamadas internas de função, o acesso ao dicionário, o uso do cache ou a leitura de recursos locais.

**Critério de conclusão:** teste de transporte prova que `n6 → n1` como RESPONSE funciona na rede de seis nós, enquanto a mesma entrega como QUERY é rejeitada. A topologia permanece idêntica após a resposta.

## 9. Etapa 5 — Motor de simulação, fila e ciclo de vida

### 9.1. Modelo de eventos

Executar uma busca por vez. Usar `collections.deque` como fila FIFO, mensagens imutáveis e vizinhos ordenados (por ID) para que o Flooding seja reproduzível. Considerar custo unitário e entrega sem perdas; cada evento da fila representa uma entrega lógica, não um pacote real de rede. As várias ramificações do Flooding são simuladas pela fila, sem exigir threads.

A origem é processada localmente antes da fila; isso não constitui mensagem. Quando um nó encaminha para vários vizinhos, registrar **todos** os envios naquele processamento antes de retirar o próximo evento. Não executar uma recursão que explore completamente um ramo antes de emitir os demais.

### 9.2. Controle de TTL

Exemplo com TTL inicial 2:

```text
n1 (TTL 2)
 ├─ QUERY → n2 (TTL 1)
 │          ├─ QUERY → n4 (TTL 0)
 │          └─ QUERY → n6 (TTL 0)
 └─ QUERY → n3 (TTL 1)
            └─ QUERY → n5 (TTL 0)
```

Neste desenho, os nós não reenviam para o remetente imediato no Flooding. Cada filho recebe uma nova mensagem com TTL reduzido. O envio de uma cópia para n2 não altera o TTL da cópia enviada para n3. O receptor com TTL zero consulta seu recurso local/cache conforme a convenção adotada, mas não encaminha a QUERY. Se encontrar o recurso, pode responder, pois RESPONSE não consome TTL.

### 9.3. Fluxo de uma busca

1. Validar os quatro parâmetros e gerar um `search_id` novo.
2. Criar contexto com fila vazia, contadores zerados, origem envolvida e RNG da operação.
3. Executar a consulta local da origem com o TTL inicial; no Flooding, marcar a origem como processada.
4. Se houver resultado local/cache na origem, concluir com zero mensagens.
5. Caso contrário, se houver TTL, enfileirar as QUERYs conforme a política.
6. Enquanto a fila contiver eventos e a operação estiver ativa, entregar a mensagem mais antiga e executar seu tratamento.
7. Para QUERY, o receptor consulta seus próprios recursos/cache e decide responder, descartar ou encaminhar.
8. Para RESPONSE, entregar ao solicitante, validar o `search_id` e registrar o resultado. Em modo informado, o solicitante aprende a localização nesse momento.
9. Encerrar na primeira resposta recebida ou, se a fila esvaziar sem resposta, em `exhausted`.
10. Registrar a quantidade de mensagens pendentes no momento do término; limpar a fila e o controle temporário de duplicatas antes da próxima busca. Preservar somente o cache conforme a política.

```mermaid
flowchart TD
    A[Validar operação] --> B[Consultar origem]
    B --> C{Recurso ou cache localizado?}
    C -->|Sim| H[Sucesso local: zero mensagens]
    C -->|Não| D[Encaminhar se TTL permitir]
    D --> E{Fila contém evento?}
    E -->|Não| I[Encerrar sem sucesso]
    E -->|Sim| F[Entregar próximo evento]
    F --> G{Tipo de mensagem}
    G -->|QUERY| J[Processar nó e gerar envios se necessário]
    J --> E
    G -->|RESPONSE| K[Origem recebe localização]
    K --> L[Atualizar cache se informado e encerrar]
```

### 9.4. Definição de encerramento e métricas

Encontrar o recurso em um nó remoto não encerra instantaneamente a operação: a resposta deve ser entregue à origem. No Flooding, outros eventos já enfileirados podem produzir mensagens adicionais enquanto a resposta aguarda entrega. Contabilizar todos os envios realizados antes do encerramento, inclusive mensagens pendentes e respostas concorrentes já enviadas. Após o término, não executar eventos residuais nessa operação. Essa é uma delimitação da janela de medição do simulador, não uma transmissão de cancelamento real para toda a rede.

Se o recurso não existir ou não for alcançado, o esgotamento da fila encerra a busca. Não inventar mensagens de falha, ACKs, cancelamentos ou timeouts para contabilizar; o enunciado não exige esses mecanismos. Se forem estudados futuramente, devem ser contabilizados separadamente em uma variante.

## 10. Etapa 6 — Flooding (primeira prioridade)

### 10.1. Ideia

Encaminhar uma cópia da QUERY a todos os vizinhos elegíveis. Cada nó decide usando exclusivamente seus próprios recursos, sua lista de vizinhos, o identificador da operação e o TTL da mensagem. A duplicação de requisições pode ocorrer devido a ciclos do grafo.

### 10.2. Política de duplicatas

Cada nó guarda localmente os `search_id` já processados. Quando recebe uma QUERY repetida, descarta a mensagem sem consultar/encaminhar novamente. O envio duplicado já ocorreu e conta na métrica. Não usar uma lista global de visitados para impedir o envio a vizinhos que o remetente não tem como saber que foram visitados. Excluir o remetente imediato evita somente a devolução redundante de uma QUERY no mesmo enlace.

O FIFO com saltos de custo unitário faz a primeira QUERY processada chegar com a menor distância de propagação nesse modelo. Se futuramente houver latências diferentes, reconsiderar a política de duplicatas (por exemplo, guardar maior TTL recebido). Não alterar essa política no experimento básico.

### 10.3. Pseudocódigo

```text
process_flooding(node, query, informed):
    se query.search_id já está em node.seen_queries:
        registrar descarte de duplicata
        retornar
    adicionar query.search_id em node.seen_queries

    owner = consultar recurso local e, se informed, cache local
    se owner encontrado:
        se node é a origem:
            concluir localmente
        senão:
            enfileirar RESPONSE direta ao query.origin_id
        retornar

    se query.ttl == 0:
        registrar limite de TTL
        retornar

    para cada vizinho em ordem estável:
        se vizinho != query.sender_id:
            criar nova QUERY com:
                mesmo search_id, origin_id, resource_id e algo
                sender_id = node.id
                recipient_id = vizinho
                ttl = query.ttl - 1
            enviar QUERY pelo transporte
```

A origem é tratada pelo mesmo comportamento, por meio de um contexto inicial sem remetente anterior (não é uma mensagem de rede). A versão informada será habilitada apenas na etapa 12.

**Critério de conclusão:** Flooding passa pelos testes de TTL, ciclos, recursos existentes/inexistentes e pelo exemplo manual da seção 15 (7 mensagens com TTL 3).

## 11. Etapa 7 — Random Walk (segunda prioridade)

### 11.1. Ideia

Existe somente uma QUERY ativa por vez. Se o nó não encontra o recurso, sorteia uniformemente um vizinho e encaminha uma única mensagem. Usar uma instância de `random.Random(seed)` por busca; ordenar a lista de vizinhos antes do sorteio para garantir reprodutibilidade em ambientes equivalentes.

### 11.2. Revisitas

Permitir que o passeio volte ao remetente ou visite nós já visitados. É a versão simples de Random Walk. O TTL limita o número de passos e impede circulação indefinida. Não aplicar o conjunto de duplicatas do Flooding ao Random Walk. Uma variante sem retorno imediato pode ser estudada separadamente, mas não substituir o algoritmo básico.

### 11.3. Pseudocódigo

```text
process_random_walk(node, query, informed, rng):
    owner = consultar recurso local e, se informed, cache local
    se owner encontrado:
        se node é a origem:
            concluir localmente
        senão:
            enfileirar RESPONSE direta ao query.origin_id
        retornar

    se query.ttl == 0 ou não há vizinhos:
        registrar fim do passeio
        retornar

    neighbor = rng.choice(vizinhos ordenados de node)
    criar QUERY com os mesmos identificadores da busca,
        sender_id = node.id,
        recipient_id = neighbor,
        ttl = query.ttl - 1
    enviar QUERY pelo transporte
```

Uma visita repetida à origem não implica sucesso; ela deve ser tratada normalmente. Com recursos/cache estáticos durante a operação, se a origem não possuía a informação no início, voltar a ela não cria um acerto espontâneo.

### 11.4. Limites úteis para testes

Com TTL inicial T, há no máximo T mensagens QUERY. Se uma busca remota tiver sucesso, há exatamente uma RESPONSE (retorno direto). Assim, o total é no máximo T + 1; se falhar, no máximo T. O total de nós distintos é no máximo `min(N, T + 1)`. A busca pode falhar mesmo quando o proprietário está dentro do alcance topológico, porque o caminho sorteado pode não passar por ele.

**Critério de conclusão:** validar o caso de percurso bem-sucedido da seção 15 (4 mensagens) e o caso de revisita com seed ou sorteio controlado.

## 12. Etapa 8 — Informed Flooding e Informed Random Walk

O PDF (p. 4) descreve um cache local de informações sobre localização de recursos. O nó pode responder quando conhece o proprietário, mesmo sem possuir o recurso. As variantes informadas reutilizam exatamente a política de encaminhamento dos algoritmos básicos, mas consultam o cache antes de expandir a busca.

### 12.1. Ordem da consulta local

```text
1. Se node.resources contém resource_id: retornar node.id, found_via=local.
2. Se informed e node.cache contém resource_id:
       retornar node.cache[resource_id], found_via=cache.
3. Caso contrário, seguir a política de encaminhamento e o TTL.
```

Não consultar globalmente se a entrada do cache está correta durante a busca. Nesta versão, topologia e recursos são estáticos, portanto a informação aprendida permanece válida. A verdade global pode ser usada externamente pelos testes para verificar a resposta.

### 12.2. Aprendizagem com retorno direto

Exemplo: n1 consulta r49, a QUERY percorre n2 e n4, e n6 responde diretamente para n1. O cache de n1 passa a conter `r49 → n6`. Os caches de n2 e n4 não mudam, pois eles não receberam a resposta. n6 já possui o recurso e não precisa guardar uma entrada para si mesmo.

Se n3 fizer outra busca por r49 e alcançar n1, n1 pode responder diretamente para n3 informando `owner_id=n6`, ainda que `sender_id=n1`. n3 passa a conhecer a localização. Não confundir o nó que responde com o proprietário.

O cache é atualizado exclusivamente por uma RESPONSE entregue em uma operação informada, e somente pelo nó que a recebe (a origem). Se uma futura versão acrescentar mensagens de divulgação do cache, deverá contabilizá-las; isso não integra esta especificação.

### 12.3. Persistência e isolamento

- Cada nó inicia com um dicionário de cache vazio.
- Manter caches na mesma instância `Network` entre operações informadas.
- `flooding` e `random_walk` não consultam nem atualizam cache; não apagam caches preexistentes da sessão.
- Uma nova configuração ou reinicialização explícita começa sem caches anteriores.
- Não guardar resultados negativos em cache nesta versão.
- Não preencher cache com o conteúdo do JSON ou um índice global de recursos. Pré-aquecimento experimental ocorre por consultas reais da simulação.
- A origem com acerto de cache conclui sem mensagens de rede.

**Critério de conclusão:** primeira busca informada fria, segunda busca quente na mesma origem e busca por outra origem com acerto em um nó intermediário passam pelos testes, comprovando que não há aprendizagem automática no trajeto de ida.

## 13. Etapa 9 — Métricas e registro de eventos

### 13.1. Métricas obrigatórias

| Métrica | Definição |
|---|---|
| `query_messages` | Um por envio de QUERY, inclusive duplicatas |
| `response_messages` | Um por envio de RESPONSE direta |
| `total_messages` | `query_messages + response_messages` |
| `unique_nodes` | Cardinalidade do conjunto de IDs envolvidos |

Inicializar `involved_node_ids` com a origem. A cada envio efetivo, adicionar remetente e destinatário. Uma revisita não aumenta a cardinalidade. Não adicionar o proprietário informado por cache se ele não participou da comunicação. Uma mensagem pendente no encerramento já conta porque foi enviada; seu destinatário entra no conjunto de envolvidos, mas não necessariamente no conjunto de nós que processaram a consulta.

Distinguir total de nós envolvidos (por envio) de total de nós efetivamente processados, caso essa última métrica seja coletada. O PDF exige total de nós envolvidos; a convenção adotada deve aparecer nos slides.

### 13.2. Métricas adicionais

Registrar sucesso, localização, mecanismo de descoberta, cache hits, duplicatas descartadas, mensagens pendentes, duração opcional e motivo do encerramento. Duração real da execução Python não representa latência de uma rede física; não apresentá-la como tal.

### 13.3. Log

Eventos recomendados: `SEARCH_STARTED`, `LOCAL_LOOKUP`, `CACHE_HIT`, `QUERY_SENT`, `QUERY_RECEIVED`, `DUPLICATE_DROPPED`, `TTL_EXHAUSTED`, `RESPONSE_SENT`, `RESPONSE_RECEIVED`, `CACHE_UPDATED`, `SEARCH_FINISHED`.

Cada evento deve ter `sequence`, `search_id`, tipo, IDs relevantes, recurso, TTL quando aplicável e contadores acumulados. O índice lógico é suficiente; timestamps reais são opcionais. A interface deve reproduzir esse log, não executar seu próprio algoritmo. Permitir desativar logs detalhados durante benchmarks sem mudar o comportamento nem a contagem.

## 14. Etapa 10 — Interface de linha de comando (CLI)

Implementar primeiro a execução por terminal. O núcleo deve poder ser importado como biblioteca pelos testes, experimentos e interface visual, sem depender do CLI.

### 14.1. Comandos-alvo

```bash
# Validação isolada
python -m p2p.cli validate --config configs/demo_6.json

# Busca única
python -m p2p.cli search --config configs/demo_6.json --node-id n1 --resource-id r49 --ttl 3 --algo flooding

# Passeio reproduzível
python -m p2p.cli search --config configs/demo_6.json --node-id n1 --resource-id r49 --ttl 3 --algo random_walk --seed 42

# Sessão persistente para múltiplas buscas
python -m p2p.cli interactive --config configs/demo_6.json
```

O modo interativo deve manter a rede carregada, pedir origem, recurso, TTL e algoritmo a cada operação, aceitar seed opcional, mostrar o resultado e permitir exibir/limpar o cache, carregar nova configuração validada e sair. Não reiniciar os caches entre buscas informadas. Uma execução de busca única começa com rede e caches novos.

Adicionar `--json` para saída estruturada e `--trace` para log detalhado, se conveniente. Validar a existência da origem, a sintaxe do recurso, TTL inteiro não negativo e os quatro nomes permitidos. A inexistência do recurso não é erro de entrada: é um cenário legítimo que deve executar o algoritmo e retornar falha de busca. Erros de configuração/parâmetros devem retornar status não zero e diagnóstico legível; uma busca válida sem sucesso pode retornar status zero com `success=false`.

### 14.2. Exemplo de saída esperado (não é resultado já executado)

```text
Algoritmo: flooding
Solicitante: n1 | Recurso: r49 | TTL: 3
Encontrado: sim | Proprietário: n6 | Respondente: n6
Mensagens de busca: 6
Mensagens de resposta: 1
Total de mensagens: 7
Total de nós envolvidos: 6
Motivo do término: response_received
```

## 15. Etapa 11 — Exemplo do quadro e regressões manuais

### 15.1. Interpretação da foto do professor

A parte superior da fotografia permite identificar as conexões 1–2, 1–3, 2–6, 2–4 e 3–5. Mais abaixo são visíveis conexões como 6–11, 4–8 e 5–9; algumas arestas e nós estão riscados ou pouco legíveis. Ao lado do nó 1 aparece TTL = 2, e o conjunto de vizinhos parece ser {2, 3}. O recurso procurado parece ser r49; o nó 12 aparentemente contém r72 e r49.

Com TTL 2 e pelas conexões superiores legíveis, a propagação pode chegar a 2 e 3 com TTL 1, e a 6, 4 e 5 com TTL 0. A parte inferior não permite reconstruir com segurança a rede completa ou seus recursos. A seta curva desenhada no quadro pode representar uma comunicação de resposta ou outra etapa da explicação; não afirmar sua finalidade com base apenas na imagem.

Não inventar arestas e recursos para chamar uma reconstrução de “grafo exato do professor”. Para demonstrar o comportamento, usar a topologia própria e válida `demo_6.json`; ela preserva a lógica das ramificações.

### 15.2. Flooding em `demo_6.json`, n1 buscando r49 com TTL 3

| Ordem de envio | Tipo | Remetente → destinatário | TTL da QUERY |
|---:|---|---|---:|
| 1 | QUERY | n1 → n2 | 2 |
| 2 | QUERY | n1 → n3 | 2 |
| 3 | QUERY | n2 → n4 | 1 |
| 4 | QUERY | n3 → n5 | 1 |
| 5 | QUERY | n4 → n6 | 0 |
| 6 | QUERY | n5 → n6 | 0 |
| 7 | RESPONSE | n6 → n1 | — |

A segunda QUERY para n6 é descartada quando recebida, pois o nó já processou o `search_id`; continua contando como envio. A fila entrega essa duplicata antes da RESPONSE, pois já estava enfileirada. A RESPONSE direta encerra a operação ao chegar a n1. Resultado esperado: sucesso, proprietário n6, 6 QUERY, 1 RESPONSE, **7 mensagens**, 6 nós envolvidos, 1 duplicata descartada. Não são 9 mensagens: a resposta não passa por n4 nem n2.

### 15.3. Random Walk na mesma rede (sorteio controlado)

```text
n1 → n2   QUERY, TTL 2
n2 → n4   QUERY, TTL 1
n4 → n6   QUERY, TTL 0
n6 → n1   RESPONSE direta
```

Resultado: sucesso, 3 QUERY, 1 RESPONSE, **4 mensagens**, 4 nós distintos. Usar um RNG controlado nos testes para produzir esse caminho; não assumir que uma seed arbitrária gera exatamente esse percurso.

Um passeio alternativo `n1 → n2 → n1 → n3` com TTL 3 falha: 3 QUERY, 0 RESPONSE, 3 mensagens, 3 nós distintos. O retorno a n1 é permitido e não aumenta a contagem de nós únicos.

### 15.4. Casos de TTL e cache

- Flooding com n1, r49, TTL 2: 4 QUERY, nenhuma RESPONSE, 5 nós, falha.
- n1 busca r1 com TTL 0: sucesso local, 0 mensagens, 1 nó.
- n1 busca r49 com TTL 0 e cache vazio: falha, 0 mensagens, 1 nó.
- `informed_flooding`, n1, r49, TTL 3, cache frio: 7 mensagens; apenas n1 aprende `r49 → n6`.
- Repetir a busca informada de n1 com TTL 0: sucesso pelo cache, 0 mensagens, 1 nó.
- Depois desse aquecimento, `informed_random_walk` de n2 por r49, TTL 1, sorteio controlado para n1: n2 → n1 (QUERY), n1 → n2 (RESPONSE), 2 mensagens, 2 nós, proprietário n6 não visitado, n2 aprende a localização. O cache de n1 permanece correto.

Esses valores são resultados deduzidos manualmente das convenções adotadas e deverão ser verificados por testes; não apresentá-los como medições já realizadas.

## 16. Etapa 12 — Testes automatizados e qualidade

Criar os testes junto com cada módulo, não apenas no final. Usar pytest e fixtures com redes pequenas. Preferir testes de comportamento e de contadores exatos, não apenas verificar ausência de exceção.

| Teste | Resultado esperado |
|---|---|
| Configuração válida de seis nós | 6 nós, 6 arestas, todos com grau 2 |
| Dois componentes desconectados | Rejeição por conectividade |
| Grau menor que o mínimo | Rejeição |
| Grau maior que o máximo | Rejeição |
| Nó sem recurso | Rejeição |
| Autoaresta | Rejeição |
| Endpoint desconhecido, aresta duplicada, número divergente, JSON inválido | Rejeição clara |
| Rede de um nó, limites zero | Válida; sucesso/falha local sem mensagens |
| QUERY entre não vizinhos | Rejeição sem incrementar métricas |
| RESPONSE para origem não vizinha | Entrega direta, uma mensagem, sem criar aresta |
| RESPONSE para destino diferente da origem | Rejeição |
| Cópias de uma QUERY em Flooding | Mesmo origin_id e search_id; TTL independente por cópia |
| Consulta com TTL 0 | Apenas consulta local; nenhuma retransmissão |
| Flooding em ciclo | Duplicata descartada localmente e envio contabilizado |
| Flooding de referência | 7 mensagens, 6 nós, proprietário n6 |
| Flooding com TTL insuficiente | 4 mensagens, 5 nós, sem sucesso no exemplo |
| Random Walk de referência | 4 mensagens, 4 nós, proprietário n6 |
| Random Walk com revisita | 3 mensagens, 3 nós, falha no exemplo |
| Random Walk, seed igual em sessões iguais | Mesma sequência de envios e métricas |
| Recurso replicado | Primeiro proprietário informado é válido |
| Recurso inexistente | Falha finita, sem RESPONSE positiva |
| Cache frio | Equivalente à variante básica para a mesma entrada e sorteios, exceto aprendizagem |
| Cache quente na origem | 0 mensagens, 1 nó |
| Cache intermediário | Respondente diferente do proprietário; proprietário não visitado |
| Retorno direto em busca informada | Só o solicitante aprende; intermediários permanecem inalterados |
| Busca básica com cache previamente quente | Não usa nem modifica o cache |
| Nova configuração ou reset | Cache vazio |
| Buscas sucessivas pelo mesmo recurso | IDs distintos; seen_queries anterior não bloqueia nova busca |
| Resposta concorrente e fila pendente | Primeira resposta entregue vence; envios prévios contados, nenhum envio após conclusão |
| CLI e exportação | Parâmetros aceitos; saída válida; erro de entrada distinto de busca sem sucesso |

### 16.1. Invariantes

- `total_messages == query_messages + response_messages`.
- Toda QUERY percorre uma aresta existente; toda RESPONSE tem como destino a origem da operação.
- A topologia nunca muda durante uma busca.
- `origin_id`, `resource_id`, `search_id` e algoritmo permanecem invariáveis ao encaminhar uma QUERY.
- TTL nunca negativo e decrementado uma única vez por salto de QUERY.
- `1 <= unique_nodes <= num_nodes` para operação válida; quantidade igual à cardinalidade do conjunto de envolvidos.
- O sucesso informa um proprietário verdadeiro (verificar a verdade global somente no teste, não na busca).
- A ausência de resposta implica falha, salvo sucesso local registrado sem mensagens.
- Cada operação termina; a fila e o estado temporário são descartados antes da próxima operação.
- No Random Walk, `query_messages <= ttl_inicial` e `response_messages <= 1`.
- No Flooding, cada nó processa uma QUERY inédita por operação; mensagens duplicadas podem ser enviadas, recebidas e descartadas.
- Acesso ao cache não produz mensagem por si só, e a aprendizagem não é global.

### 16.2. Testes de competição no Flooding

Criar uma rede de teste com dois proprietários do mesmo recurso alcançados na primeira camada e pelo menos uma ramificação que produz envios extras antes de a primeira RESPONSE ser entregue. Verificar explicitamente os eventos `RESPONSE_SENT` e `RESPONSE_RECEIVED` e os contadores no instante de término. Esse caso evita implementar a parada incorreta no primeiro encontro do recurso ou eliminar mensagens que já foram enviadas.

Executar:

```bash
python -m pytest -q
```

Documentar a versão do Python e das dependências, quantidade real de testes aprovados e eventuais limitações. Não afirmar que os testes passaram sem executá-los.

## 17. Etapa 13 — Experimentos comparativos (obrigatório)

O objetivo experimental é comparar o tráfego de comunicação necessário para localizar recursos em condições diferentes. A métrica central é o total de mensagens até a localização chegar à origem ou a busca terminar sem sucesso (PDF p. 5). O total de nós envolvidos também é obrigatório por operação (p. 9).

### 17.1. Topologias e configurações

Gerar e salvar arquivos JSON completos usando `experiments/generate_configs.py`; todos devem passar pelo mesmo validador usado pelo programa. Sugestão de matriz inicial:

| Topologia | Número de nós | Limites de grau |
|---|---|---|
| Anel | 12, 30, 100 | 2–2 |
| Aleatória esparsa conectada | 12, 30, 100 | 2–4 |
| Aleatória mais densa conectada | 12, 30, 100 | 4–8 |

Construção recomendada: iniciar por um anel para garantir conectividade; na rede densa, adicionar conexões de segundo vizinho circular para obter grau 4; depois adicionar arestas aleatórias sem exceder o máximo até atingir uma densidade-alvo documentada. Usar número fixo de arestas-alvo (por exemplo, grau médio 3 no cenário esparso e 6 no denso), com tentativas limitadas e reinício determinístico se necessário. Não confundir os limites de grau com a densidade efetiva. Registrar seed, número de arestas, grau médio e demais informações de cada configuração. Usar três seeds distintas para cada topologia aleatória; o anel necessita apenas uma configuração por tamanho, salvo variações de recursos.

### 17.2. Recursos e consultas

Distribuir pelo menos um recurso único por nó (`r1`, `r2` etc.) e recursos replicados adicionais em um subconjunto documentado. Não deixar nenhum nó sem recurso. Criar uma lista fixa de consultas por configuração, com os mesmos pares origem/recurso para todos os algoritmos. Incluir:

- recurso local;
- recurso remoto próximo (distância mínima 1–2, quando possível);
- recurso remoto distante (escolher um dos nós mais distantes da origem);
- recurso replicado;
- recurso inexistente (ID reservado não atribuído a nenhum nó).

A distância mínima pode ser calculada offline pelo gerador experimental, nunca para guiar a busca. Registrar a distância ao proprietário mais próximo para recursos replicados. Se um cenário não existir numa configuração específica, registrar como não aplicável. Não falsificar distância para forçar categorias.

Usar TTL 2, 4, 8 e 16; incluir TTL 0 nos testes de regressão. Manter a matriz inicial gerenciável (por exemplo, uma origem e um recurso por categoria em cada configuração e ao menos 30 seeds para cada cenário estocástico). Expandir a amostra de origens se houver tempo; informar o tamanho efetivo.

### 17.3. Protocolo de cache frio

1. Para cada configuração, selecionar a lista de consultas e os TTLs definidos.
2. Usar uma instância independente da rede com cache vazio para cada execução.
3. Executar os quatro algoritmos para as mesmas entradas.
4. Para Random Walk e Informed Random Walk, utilizar ao menos 30 seeds por cenário e a mesma lista de seeds nas duas variantes.
5. Para Flooding e Informed Flooding, uma execução por cenário determinístico basta. Não duplicar uma medição idêntica 30 vezes para inflar a amostra.
6. Registrar cada operação individual, incluindo falhas. As versões informadas frias devem reproduzir as básicas nas mesmas condições, exceto aprendizagem após o resultado.

### 17.4. Protocolo de cache quente

Usar um segundo experimento, claramente separado do frio. Para cada configuração, algoritmo e seed de repetição, iniciar rede independente e executar uma sequência predefinida de aquecimento. A sequência deve incluir consultas repetidas por uma mesma origem e consultas originadas em nós diferentes que possam encontrar um nó já informado. Usar TTL de aquecimento declarado (por exemplo, 16) e as mesmas entradas para todos os algoritmos. Não garantir acertos mediante acesso global: caches somente aprendem com buscas realmente bem-sucedidas.

Registrar custo e taxa de sucesso do aquecimento separadamente. Depois executar a sequência de medição predefinida; preservar os caches ao longo dela. Os algoritmos básicos passam pela mesma sequência sem aprender. Usar seeds derivadas de um esquema fixo por repetição e consulta, compartilhadas entre variantes aleatórias. O estado inicial quente pode variar entre algoritmos por causa das buscas de aquecimento; explicitar essa diferença e não confundir com cache artificialmente idêntico. Iniciar do zero para cada sequência independente e não compartilhar cache entre algoritmos.

### 17.5. Armazenamento de resultados

Gerar `results/raw/searches.csv` com uma linha por busca, além de um manifesto JSON dos experimentos contendo parâmetros, seeds, versões e lista de configurações. Campos mínimos:

```text
experiment_id,phase,cache_state,trial,topology,network_seed,num_nodes,
num_edges,min_neighbors,max_neighbors,origin,resource,resource_category,
nearest_owner_distance,ttl,algorithm,walk_seed,success,owner,responder,
found_via,query_messages,response_messages,total_messages,unique_nodes,
cache_hits,duplicate_queries,pending_at_stop,termination_reason
```

`phase`: `warmup` ou `measurement`. `cache_state`: `cold` ou `warm_workload` (sequência com possibilidade de cache preenchido). Campos não aplicáveis ficam vazios. Registrar a seed efetivamente usada em Random Walk; não rotular Flooding como estocástico. Não substituir resultados reais por médias fictícias. Guardar os dados brutos para auditoria.

### 17.6. Agregação e gráficos

Agrupar por algoritmo, topologia, tamanho, TTL, categoria de recurso e condição de cache. Informar número de operações, média de mensagens, desvio padrão quando houver mais de uma observação, média de nós envolvidos e taxa de sucesso (`sucessos / total de buscas válidas`). Mostrar separadamente média de mensagens condicionada ao sucesso; se não houver sucessos, exibir N/A, nunca zero fictício. Não comparar custo bruto isoladamente quando a taxa de sucesso divergir.

Gerar tabelas CSV em `results/tables/` e gráficos PNG em `results/charts/`:

1. Média de mensagens por algoritmo e TTL, com comparação por topologia.
2. Taxa de sucesso por algoritmo e TTL.
3. Média de nós envolvidos por algoritmo.
4. Impacto da densidade e do tamanho da rede sobre mensagens e sucesso.
5. Comparação frio/quente para variantes informadas (e básicos como referência).

Preferir gráficos separados ou facetas legíveis; eixos e legendas com unidades claras. Quando houver variabilidade, indicar desvio padrão ou outra medida escolhida e documentada. Indicar se os resultados são agregados por consultas ou por configuração, e manter as comparações equivalentes.

### 17.7. Hipóteses a investigar

- Flooding tende a alcançar mais nós e gerar mais mensagens, especialmente em grafos densos e TTL alto.
- Random Walk limita os envios, mas pode não localizar recursos alcançáveis.
- O cache pode reduzir mensagens e aumentar a chance de localizar um recurso conhecido, sobretudo em consultas repetidas.
- O retorno direto tem custo de uma mensagem lógica em caso de resposta individual e não replica aprendizado pelos nós intermediários.

Essas são hipóteses, não conclusões experimentais. Explicar os resultados observados, inclusive se contrariarem as expectativas.

### 17.8. Comandos-alvo

```bash
python -m experiments.generate_configs --output configs --seed 2026
python -m experiments.run --configs configs --output results/raw --trials 30
python -m experiments.plot --input results/raw/searches.csv --output results
```

Implementar os argumentos acima, ou documentar uma interface equivalente no README de execução final. O executor deve selecionar somente configurações de benchmark válidas, não os fixtures inválidos da pasta `invalid/` nem redes de demonstração que não façam parte da matriz. Preservar o manifesto e garantir que a mesma entrada reproduza as contagens e trajetórias, independentemente de IDs novos ou timestamps.

## 18. Etapa 14 — Interface gráfica e animação (opcional no PDF)

O professor considera representação gráfica e animação opcionais na p. 10. Para esta especificação de projeto, implementá-las após concluir e validar todos os requisitos obrigatórios, sem prejudicar o núcleo. Recomendação: Streamlit + Plotly + layout NetworkX, em um único aplicativo Python, sem frontend separado. Se houver restrição de prazo, priorizar os requisitos obrigatórios e registrar o estado real da interface.

### 18.1. Tela principal

- Selecionar/carregar um JSON e informar resultado da validação.
- Exibir quantidade de nós, arestas e limites de vizinhos.
- Exibir grafo com IDs, informações dos recursos e cache ao selecionar ou inspecionar um nó.
- Permitir escolher origem, digitar recurso (inclusive inexistente), selecionar TTL, algoritmo e seed opcional.
- Botões para executar busca, reiniciar visualização, limpar cache e carregar outra configuração.
- Mostrar sucesso/falha, proprietário, respondente, total de mensagens, QUERY/RESPONSE e nós envolvidos.

### 18.2. Visualização dos eventos

Manter posições dos nós fixas durante uma busca. Usar legenda que diferencie origem, não visitado, destinatário envolvido, nó processado, cache hit e proprietário. QUERY deve seguir a aresta real do grafo. A RESPONSE direta deve aparecer como seta tracejada temporária do respondente à origem, mesmo que não exista aresta entre ambos. A seta não altera grau nem conectividade.

Distinguir nó proprietário não visitado (informado via cache) de nó que efetivamente participou. Mostrar TTL da mensagem, contagem acumulada, eventos de envio/recebimento, descarte de duplicata e aprendizagem de cache. Como há eventos pendentes possíveis, distinguir mensagem enviada de mensagem entregue e nó envolvido de nó processado.

### 18.3. Animação

Consumir o log do mesmo simulador, com controles de avançar, retroceder, reproduzir e velocidade ajustável; a reprodução deve ser apenas visual, não executar novamente a busca. Se a reprodução retroceder, reconstruir o estado visual pelo prefixo do log, sem desfazer o cache real da rede ou reaprender entradas. Usar estado de sessão para manter rede, cache, último resultado e layout entre interações.

Uma reprodução de eventos previamente registrados é uma animação didática da simulação, não tráfego real. Se a equipe implementar um gerador de eventos ao vivo, manter a mesma política de FIFO, contagem e encerramento. Resultados no terminal e na interface devem ser idênticos para entradas/estado/seed equivalentes.

```bash
streamlit run app.py
```

**Critério de conclusão:** demonstrar a busca no exemplo de seis nós, a seta de retorno direto n6 → n1, TTL, contadores e cache persistente; trocar para outra topologia e realizar nova busca.

## 19. Etapa 15 — Integração e documentação de execução

Antes da entrega, executar a instalação em ambiente limpo, rodar todos os testes, validar todas as configurações de demonstração, executar experimentos e abrir a interface, se implementada. Corrigir inconsistências entre código, comandos e documentação.

Preservar este documento como especificação da arquitetura. Acrescentar ao README uma seção de execução real (ou criar `docs/USAGE.md` com link explícito), informando requisitos de instalação, comandos efetivamente suportados, exemplos, organização do código, resultados obtidos e limitações. Se algum contrato mudar, registrar justificativa e atualizar testes e resultados. Não substituir a regra de retorno direto por retorno multissalto.

Não incluir credenciais, caminhos pessoais ou resultados fictícios no repositório. Configurações, scripts, manifesto, CSV e gráficos devem ser suficientes para reproduzir a avaliação. Deixar instruções sobre como gerar os slides a partir dos resultados reais.

## 20. Etapa 16 — Entrega e apresentação

### 20.1. Entregáveis exigidos pelo professor (PDF p. 6)

- Apresentação de slides compartilhada no Google Drive, com identificação dos integrantes da equipe.
- Descrição das principais funcionalidades do programa implementado.
- Tabelas e/ou gráficos dos resultados dos testes comparativos.
- Demonstração ao vivo, executando o programa em diferentes topologias e configurações.

O repositório e o README são materiais de apoio ao desenvolvimento e à reprodução; o PDF não especifica um formato adicional obrigatório de entrega do código. Confirmar com o professor se houver exigências de submissão não contidas no documento.

### 20.2. Roteiro recomendado de slides

1. Capa, disciplina, professor, integrantes reais.
2. Objetivo: encontrar recursos em uma rede P2P não estruturada.
3. Grafo, recursos, vizinhos e TTL.
4. Arquitetura: topologia lógica e transporte por ID.
5. Flooding: cópias, TTL e duplicatas.
6. Random Walk: sorteio, revisitas e custo limitado.
7. Variantes informadas: cache local e consequência do retorno direto.
8. Métricas e metodologia experimental.
9. Resultados de mensagens, nós envolvidos e taxa de sucesso.
10. Análise do efeito da densidade, TTL e cache.
11. Conclusões fundamentadas nos dados e limitações.
12. Demonstração do programa (separada dos slides ou indicada no último slide).

O agente deve produzir `docs/presentation_outline.md` com conteúdo proposto e referência aos gráficos gerados, usando os resultados reais. Não inventar nomes de integrantes. O compartilhamento no Google Drive e a apresentação ao vivo dependem da ação da equipe, salvo acesso e autorização explícita a ferramentas externas.

### 20.3. Demonstração ao vivo

1. Carregar o JSON de seis nós e apresentar as conexões e recursos.
2. Mostrar a validação de uma configuração inválida.
3. Executar Flooding: n1, r49, TTL 3; demonstrar as 7 mensagens esperadas.
4. Executar Random Walk com seed previamente verificada; explicar que o percurso depende do sorteio.
5. Mostrar busca com TTL insuficiente ou recurso inexistente.
6. Demonstrar resposta direta ao solicitante e ausência de nova aresta.
7. Executar busca informada com cache frio e repetir com TTL 0; demonstrar a aprendizagem somente na origem.
8. Se possível, executar outra origem que receba resposta de um nó com cache, sem consultar o proprietário.
9. Trocar para topologia maior/diferente e executar buscas comparáveis.
10. Mostrar tabelas e gráficos reais e explicar as diferenças entre os algoritmos.

## 21. Ordem de execução do agente de programação

Implementar por etapas pequenas, verificando os critérios de cada fase antes de avançar. Se já houver código, inspecioná-lo e preservar o que estiver correto; não apagar trabalho existente sem justificativa. O agente deve entregar código executável, não apenas pseudocódigo.

| Fase | Implementação | Critério de aceite |
|---|---|---|
| 0 | Ambiente, pacote, dependências e diretórios | Instalação e importação funcionam |
| 1 | JSON, modelos, construção e validação | Quatro validações obrigatórias testadas |
| 2 | Mensagens, transporte por ID, fila FIFO e métricas | QUERY restrita, RESPONSE direta testada |
| 3 | Flooding | Contagem manual de 7 mensagens confirmada |
| 4 | Random Walk | Caso de 4 mensagens e revisitas confirmados |
| 5 | CLI e sessões | Busca com os parâmetros do professor executável |
| 6 | Cache e variantes informadas | Cache frio/quente e isolamento confirmados |
| 7 | Testes de integração e regressão | Suíte executada e resultados registrados |
| 8 | Geração de topologias, benchmarks, CSV e gráficos | Experimentos reproduzíveis em várias configurações |
| 9 | Visualização e animação | Reprodução fiel do log, se implementada |
| 10 | Documentação de execução e roteiro de apresentação | Comandos reais e gráficos disponíveis |

### 21.1. Checklist final de entrega

- [ ] Configuração JSON com todos os campos do professor.
- [ ] Rede conectada, limites de grau, recursos e autoarestas validados.
- [ ] Cada nó possui estado local próprio.
- [ ] Solicitante original presente em todas as mensagens QUERY.
- [ ] TTL por mensagem, com decremento correto e independente por ramo.
- [ ] QUERY limitada aos vizinhos e RESPONSE direta por ID.
- [ ] Dicionário interno de nós utilizado somente para infraestrutura, não para busca global.
- [ ] Flooding implementado manualmente e testado.
- [ ] Random Walk implementado manualmente e testado.
- [ ] Informed Flooding e Informed Random Walk implementados.
- [ ] Cache persiste na sessão e não aprende artificialmente nos intermediários.
- [ ] Métricas contabilizam ida, resposta e duplicatas enviadas, sem dupla contagem.
- [ ] Nós envolvidos contabilizados por IDs únicos.
- [ ] Encerramento ocorre na entrega da resposta à origem ou esgotamento da fila.
- [ ] CLI executável com os quatro parâmetros exigidos.
- [ ] Testes executados, inclusive casos manuais e invariantes.
- [ ] Diferentes topologias e configurações usadas nos experimentos.
- [ ] Resultados brutos, tabelas e gráficos reais disponíveis.
- [ ] Interface e animação desenvolvidas, se concluídos os requisitos prioritários; estado documentado.
- [ ] Instruções de instalação e execução testadas.
- [ ] Slides preparados com integrantes reais, funcionalidades e resultados.
- [ ] Compartilhamento dos slides no Google Drive e demonstração ao vivo providenciados pela equipe.

### 21.2. Definição de pronto

O projeto está tecnicamente pronto quando todos os requisitos obrigatórios R01–R08 estão implementados ou, no caso das ações presenciais e compartilhamento, preparados para execução pela equipe, com testes e resultados verificáveis. A visualização é adicional. O agente deve informar ao final: arquivos criados/alterados, comandos de execução, resultados reais dos testes e benchmarks, artefatos gerados e pendências. Não declarar como concluído o que não foi executado.

## 22. Decisões não especificadas pelo PDF e limitações

A prioridade dos dois algoritmos básicos e a autorização do retorno direto foram informadas pelo aluno com base na aula. O PDF não estabelece um protocolo de retorno. A implementação por dicionário de nós formaliza essa orientação, sem exigir uma nova aresta ou um caminho de resposta. A contagem de uma RESPONSE lógica não equivale à quantidade de saltos físicos que um pacote faria na internet.

A política de duplicatas, as revisitas do Random Walk, a consulta no TTL zero, o escalonamento FIFO, os critérios de encerramento, a contagem de nós envolvidos por envio, a ausência de mensagens negativas e as regras de isolamento de cache são convenções propostas para tornar a implementação inequívoca e os experimentos reproduzíveis. O professor não as detalha integralmente. Se houver orientação posterior, a equipe deve reconciliar código, testes e resultados.

O simulador pressupõe nós estáticos e alcançáveis pelo transporte, entrega sem perdas e execução de uma busca por vez. Não modela latência física, NAT, falhas de conexão, churn, concorrência entre operações distintas ou invalidação de cache. Esses aspectos são extensões futuras, não requisitos explícitos deste trabalho. A foto do quadro é referência didática parcial, não uma fonte suficiente para reconstrução integral da topologia.

**Fontes:** PDF do Trabalho 7 — Implementação de Algoritmos de Busca em Sistemas P2P, Prof. Nabor C. Mendonça (pp. 2–10); fotografia do quadro fornecida pelo aluno; decisões discutidas na conversa de especificação. As bibliotecas, estrutura de código, parâmetros experimentais e convenções complementares são propostas técnicas deste documento.
