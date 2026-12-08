# Roteiro da apresentação

Apresentação do Trabalho 7 (docs/README.md §20). O deck foi montado como apresentação no claude.ai, com 16 slides e notas do apresentador:
https://claude.ai/artifact/MLzSet1KnbBvQDnk5ZsbEP

O link é privado até ser compartilhado pelo menu **Share** da página. Para a entrega, exporte em PowerPoint ou PDF pelo mesmo menu e suba no Google Drive da equipe (exigência da p. 6 do enunciado).

## Pendências da equipe

- [ ] Substituir `[Nome 1] · [Nome 2] · [Nome 3] · [Nome 4]` na capa pelos integrantes reais.
- [ ] Exportar o deck e compartilhar no Google Drive.
- [ ] Ensaiar a demonstração ao vivo (seção "Demonstração" abaixo).
- [ ] Se o professor orientar regras diferentes das convenções (slide 15), atualizar código, testes, resultados e slides juntos.

## Slides

Os números vêm das execuções registradas em `results/` (sha256 do CSV em `results/raw/manifest.json`). Se os experimentos forem refeitos com outras redes ou seeds, confira os números marcados com a fonte.

| # | Slide | Conteúdo | Fonte dos números |
|---:|---|---|---|
| 1 | Capa | Título, disciplina, professor, integrantes | — |
| 2 | O problema | Sem catálogo central; a busca viaja; dois algoritmos | Enunciado pp. 2–5, 9 |
| 3 | Entrada e validação | Formato JSON e as quatro validações (+ seis checagens extras) | `src/p2p/config.py`, `configs/invalid/` |
| 4 | Como as mensagens circulam | QUERY pelas arestas, RESPONSE direta por ID, TTL por mensagem | docs/README.md §2–3 |
| 5 | Flooding | Regras e as 7 mensagens do exemplo de referência | `tests/test_flooding.py::test_reference_flooding_n1_r49_ttl3` |
| 6 | Random Walk | Regras; caminho de 4 mensagens (sucesso) e de 3 (falha com revisita) | `tests/test_random_walk.py::test_reference_walk_*` |
| 7 | O programa | CLI, interface com animação, experimentos (28 redes, 86.800 buscas), 245 testes | `docs/TESTS.md` |
| 8 | Metodologia | Redes, consultas, TTLs, repetições, métricas | `results/raw/manifest.json` |
| 9 | Resultado 1: mensagens | Gráfico 1; Flooding 40 → 1.054 (densa, 500 nós, TTL 2 → 8); Random Walk ≈ TTL + 1 | `results/tables/remote_by_size.csv` |
| 10 | Resultado 2: sucesso | Gráfico 2; Flooding 100% quando o TTL cobre a rede (esparsa de 500: 67% com TTL 8, 100% com TTL 16); Random Walk 18% a 76% | `results/tables/remote_by_size.csv` |
| 11 | Resultado 3: nós envolvidos | Gráfico 3; Flooding 90 de 100 e 296 de 500 nós (densa); Random Walk 3 a 11 | `results/tables/remote_by_size.csv` |
| 12 | Resultado 4: tamanho e densidade | Gráfico 4; Flooding 54 → 123 → 323 → 1.054 na densa; Random Walk ≈ 7 mensagens | `results/tables/remote_by_size.csv` |
| 13 | Resumo numérico | Tabela TTL 8 por topologia; custo de busca sem sucesso com 500 nós (32 / 1.001 / 2.501 × 16) | `results/tables/slide_overview_ttl8.csv`, `nonexistent_cost.csv` |
| 14 | Conclusões | Flooding compra certeza com mensagens; Random Walk economiza e perde recursos | Slides 9–13 |
| 15 | Convenções e limitações | Regras adotadas e o que o simulador não modela | docs/README.md §2.2 e §22 |
| 16 | Demonstração ao vivo | Roteiro e comandos | Seção abaixo |

As variantes informadas e o cache foram retirados do trabalho por orientação do professor; os slides que tratavam deles (variantes informadas e efeito do cache) foram removidos.

Gráficos: `results/charts/1_mensagens_por_ttl.png` a `4_tamanho_e_densidade.png`.

## Demonstração ao vivo (≈ 5 minutos)

Preparação: `source .venv/bin/activate` e `streamlit run app.py` aberto antes de começar; um segundo terminal livre.

1. **Rede de referência.** Na interface, com `configs/demo_6.json` carregada, mostrar o grafo e passar o mouse sobre um nó (recursos e vizinhos).
2. **Validação.** Escolher `configs/invalid/disconnected.json` → **Carregar configuração**: a rede é rejeitada com o motivo e a anterior continua carregada. Voltar para `demo_6.json`.
3. **Flooding.** Origem `n1`, recurso `r49`, TTL `3`, `flooding` → **Executar busca**. Acompanhar na animação as 7 mensagens: a duplicata em n6 e a RESPONSE tracejada direta para n1.
4. **Random Walk.** Mesma busca com `random_walk` e seed `5`; depois outra seed, mostrando que o caminho muda com o sorteio.
5. **Falhas.** TTL `2` com `flooding` (4 mensagens, sem sucesso) e recurso `r999` (inexistente).
6. **Terminal.** No segundo terminal: `python -m p2p.cli interactive --config configs/demo_6.json` e então
   `buscar n1 r49 3 flooding` (7) → `trace` (log mensagem por mensagem) → `buscar n1 r49 6 random_walk 5` (6, sem sucesso).
7. **Rede maior.** Na interface, carregar `configs/benchmark/sparse_30_s1.json` e depois `dense_100_s1.json`; comparar `flooding` e `random_walk` buscando `r_rep` com TTL 8.
8. **Resultados.** Voltar aos slides 9–13.

Se algo falhar ao vivo, os mesmos casos rodam pela CLI com `--trace`, por exemplo:
`python -m p2p.cli search --config configs/demo_6.json --node-id n1 --resource-id r49 --ttl 3 --algo flooding --trace`.

## Como regenerar os números

```bash
python -m experiments.generate_configs --output configs --seed 2026
python -m experiments.run --configs configs --output results/raw --trials 30
python -m experiments.plot --input results/raw/searches.csv --output results
```

Com a mesma seed, o CSV sai idêntico (o sha256 deve bater com `results/raw/manifest.json`). Se os gráficos mudarem, reenvie as imagens ao deck e revise os números dos slides 9–13.
