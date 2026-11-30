# Roteiro da apresentação

Apresentação do Trabalho 7 (docs/README.md §20). O deck foi montado como apresentação no claude.ai, com 18 slides e notas do apresentador:
https://claude.ai/artifact/MLzSet1KnbBvQDnk5ZsbEP

O link é privado até ser compartilhado pelo menu **Share** da página. Para a entrega, exporte em PowerPoint ou PDF pelo mesmo menu e suba no Google Drive da equipe (exigência da p. 6 do enunciado).

## Pendências da equipe

- [ ] Substituir `[Nome 1] · [Nome 2] · [Nome 3] · [Nome 4]` na capa pelos integrantes reais.
- [ ] Exportar o deck e compartilhar no Google Drive.
- [ ] Ensaiar a demonstração ao vivo (seção "Demonstração" abaixo).
- [ ] Se o professor orientar regras diferentes das convenções (slide 17), atualizar código, testes, resultados e slides juntos.

## Slides

Os números vêm das execuções registradas em `results/` (sha256 do CSV em `results/raw/manifest.json`). Se os experimentos forem refeitos com outras redes ou seeds, confira os números marcados com a fonte.

| # | Slide | Conteúdo | Fonte dos números |
|---:|---|---|---|
| 1 | Capa | Título, disciplina, professor, integrantes | — |
| 2 | O problema | Sem catálogo central; a busca viaja; quatro algoritmos | Enunciado pp. 2–5, 9 |
| 3 | Entrada e validação | Formato JSON e as quatro validações (+ seis checagens extras) | `src/p2p/config.py`, `configs/invalid/` |
| 4 | Como as mensagens circulam | QUERY pelas arestas, RESPONSE direta por ID, TTL por mensagem | docs/README.md §2–3 |
| 5 | Flooding | Regras e as 7 mensagens do exemplo de referência | `tests/test_flooding.py::test_reference_flooding_n1_r49_ttl3` |
| 6 | Random Walk | Regras; caminho de 4 mensagens (sucesso) e de 3 (falha com revisita) | `tests/test_random_walk.py::test_reference_walk_*` |
| 7 | Variantes informadas | Sequência 7 → 0 → 2 mensagens; só o solicitante aprende | `tests/test_cache.py` |
| 8 | O programa | CLI, interface com animação, experimentos, 346 testes | `docs/TESTS.md` |
| 9 | Metodologia | Redes, consultas, TTLs, repetições, E1/E2, métricas | `results/raw/manifest.json` |
| 10 | Resultado 1: mensagens | Gráfico 1; Flooding 37 → 323 (densa, 100 nós, TTL 2 → 8); Random Walk ≈ TTL + 1 | `results/tables/cold_remote_by_size.csv` |
| 11 | Resultado 2: sucesso | Gráfico 2; Flooding 100% com TTL 8 (exceto anel de 100: 67%); Random Walk 18% a 76% | `results/tables/cold_remote_by_size.csv` |
| 12 | Resultado 3: nós envolvidos | Gráfico 3; Flooding 90 de 100 nós; Random Walk 3 a 11 | `results/tables/cold_remote_by_size.csv` |
| 13 | Resultado 4: tamanho e densidade | Gráfico 4; Flooding 54 → 123 → 323 na densa; Random Walk ≈ 7 mensagens | `results/tables/cold_remote_by_size.csv` |
| 14 | Resultado 5: cache | Gráfico 5; −72% mensagens (166 → 47); sucesso RW 36% → 68% | `results/tables/warm_measurement_by_topology.csv` |
| 15 | Resumo numérico | Tabela TTL 8 por topologia; custo de busca sem sucesso (32 / 201 / 501 × 16) | `results/tables/slide_overview_ttl8.csv`, `cold_nonexistent_cost.csv` |
| 16 | Conclusões | Flooding compra certeza; Random Walk economiza; cache melhora os dois | Slides 10–15 |
| 17 | Convenções e limitações | Regras adotadas e o que o simulador não modela | docs/README.md §2.2 e §22 |
| 18 | Demonstração ao vivo | Roteiro e comandos | Seção abaixo |

Gráficos: `results/charts/1_mensagens_por_ttl.png` a `5_cache_basico_vs_informado.png`.

## Demonstração ao vivo (≈ 5 minutos)

Preparação: `source .venv/bin/activate` e `streamlit run app.py` aberto antes de começar; um segundo terminal livre.

1. **Rede de referência.** Na interface, com `configs/demo_6.json` carregada, mostrar o grafo e passar o mouse sobre um nó (recursos, vizinhos, cache).
2. **Validação.** Escolher `configs/invalid/disconnected.json` → **Carregar configuração**: a rede é rejeitada com o motivo e a anterior continua carregada. Voltar para `demo_6.json`.
3. **Flooding.** Origem `n1`, recurso `r49`, TTL `3`, `flooding` → **Executar busca**. Acompanhar na animação as 7 mensagens: a duplicata em n6 e a RESPONSE tracejada direta para n1.
4. **Random Walk.** Mesma busca com `random_walk` e seed `5`; depois outra seed, mostrando que o caminho muda com o sorteio.
5. **Falhas.** TTL `2` com `flooding` (4 mensagens, sem sucesso) e recurso `r999` (inexistente).
6. **Cache.** No segundo terminal: `python -m p2p.cli interactive --config configs/demo_6.json` e então
   `buscar n1 r49 3 informed_flooding` (7) → `cache` → `buscar n1 r49 0 informed_flooding` (0) → `buscar n3 r49 3 informed_flooding` (4, n1 responde pelo cache).
7. **Rede maior.** Na interface, carregar `configs/benchmark/sparse_30_s1.json` e depois `dense_100_s1.json`; comparar `flooding` e `random_walk` buscando `r_rep` com TTL 8.
8. **Resultados.** Voltar aos slides 10–15.

Se algo falhar ao vivo, os mesmos casos rodam pela CLI com `--trace`, por exemplo:
`python -m p2p.cli search --config configs/demo_6.json --node-id n1 --resource-id r49 --ttl 3 --algo flooding --trace`.

## Como regenerar os números

```bash
python -m experiments.generate_configs --output configs --seed 2026
python -m experiments.run --configs configs --output results/raw --trials 30
python -m experiments.plot --input results/raw/searches.csv --output results
```

Com a mesma seed, o CSV sai idêntico (o sha256 deve bater com `results/raw/manifest.json`). Se os gráficos mudarem, reenvie as imagens ao deck e revise os números dos slides 10–15.
