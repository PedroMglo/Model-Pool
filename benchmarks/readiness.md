# Cobertura experimental por família e idioma

O [registo](results/ledger.json) contém 6448 medições em 35 dos 40 contratos. Há pelo menos uma medição direta em 35 contratos. Os diagnósticos fora do registo e a paridade entre interfaces têm [relatórios separados](qualification-060.md).

A [pesquisa multimodal](independent-multimodal-report.md) e a [semelhança acústica](acoustic-retrieval-report.md) têm campanhas experimentais com dados públicos e validação PostgreSQL/MCP.
A [qualificação de PDFs, cortes e atividade de fala](public-qualification-report.md) compara os modos opcionais e regista os resultados negativos.

## Quantos contratos têm evidência por família

Cada coluna conta contratos distintos com pelo menos uma medição que satisfaz o critério. As colunas são independentes. Uma mesma operação pode ter sucesso num idioma e falhar noutro. Os totais incluem diagnósticos e desenvolvimento. Só a última coluna exige uma avaliação pré-registada com todos os controlos individuais. A promoção exige ainda provas comparativas e de transferência.

As chamadas estruturadas por `analyze` também contam como diretas. A coluna `ask` cobre apenas os pedidos em linguagem natural inscritos neste registo. Sem decisões aceites não há precisão a calcular. Em saídas contínuas, como previsões, importa avaliar o erro na unidade da tarefa.

| Família | Contratos | Medição direta | Via `ask` | Precisão medida | Precisão ≥ 98% | Auditoria individual aprovada |
|---|---:|---:|---:|---:|---:|---:|
| retrieval | 5 | 5 | 5 | 3 | 2 | 2 |
| language | 4 | 4 | 4 | 4 | 0 | 0 |
| documents | 7 | 6 | 6 | 4 | 4 | 2 |
| speech | 2 | 1 | 1 | 0 | 0 | 0 |
| acoustic | 1 | 0 | 0 | 0 | 0 | 0 |
| vision | 6 | 4 | 4 | 1 | 1 | 1 |
| code | 3 | 3 | 3 | 2 | 2 | 1 |
| exact | 3 | 3 | 3 | 3 | 3 | 3 |
| statistics | 6 | 6 | 6 | 4 | 3 | 3 |
| inspection | 3 | 3 | 3 | 3 | 3 | 2 |
| **Total** | 40 | 35 | 35 | 24 | 18 | 14 |

## Lacunas nos pedidos em linguagem natural

Dos 40 contratos, 35 têm pelo menos uma medição via `ask` e 35 têm registos separados em português e inglês. O idioma pode referir-se à instrução ou aos dados. Uma etiqueta bilingue como `en-pt` não demonstra duas medições separadas. A presença de registos não garante qualidade nem transferência.

- Sem medição via `ask` (5) — `detect_speech_activity`, `embed_acoustic`, `embed_visual_query`, `image_signature`, `read_sheet`

## Auditorias em português e inglês

Em 12 operações há pelo menos um par de medições via `ask` que passou a auditoria individual em ambos os idiomas. A tabela identifica as origens de cada par.

**Operações com duas ou mais origens · 12**

Cada par exige o mesmo âmbito, exceto o idioma, e coincide em motor, avaliador, plano pré-registado, nome da configuração, métrica, direção e número de casos. Os parâmetros podem variar com a formulação local. Uma origem conta uma vez por operação. As versões podem diferir entre origens. Esta contagem não demonstra transferência de uma configuração nem autoriza promoção.

| Operação | Origens com ambos os idiomas |
|---|---|
| `check_constraints` | iso-codes, wayland-protocols |
| `compare` | shared-mime-info, tzdata, unicode-ucd |
| `count` | shared-mime-info, tzdata, unicode-ucd |
| `count_pages` | pdf_manuals, texlive-commands |
| `estimate_rate` | iso-codes, pci-ids |
| `inspect_python` | h11, pyyaml |
| `literal` | shared-mime-info, tzdata, unicode-ucd |
| `media_info` | coraa, minds14 |
| `optimize_selection` | iso-codes, wayland-protocols |
| `read_page` | pdf_manuals, texlive-commands |
| `solve_linear` | iso-codes, wayland-protocols |
| `stats` | airport, wheel-inventory |

## Medições por contrato e idioma

Cada célula conta medições agregadas. A mesma população pode contribuir para vários métodos ou métricas. As colunas a partir de Diretas consideram apenas `analyze` e `ask`. Custo exige recursos com tempo total observado. Precisão exige pelo menos uma decisão aceite e contagens de acertos. Rasto exige contagem explícita em todos os casos medidos. Livre indica ausência de bloqueios individuais. A [revisão de promoção](results/promotion-review.json) ainda exige uma comparação emparelhada e repetição independente.

O idioma é o do registo. `und` indica idioma indeterminado ou sem aplicação. `multilingual` não garante validação por língua. Um travessão indica ausência de registos para esse contrato.

| Família | Contrato | Idioma | Total | Diretas | Custo | Precisão | Rasto | Livre |
|---|---|---|---:|---:|---:|---:|---:|---:|
| retrieval | `embed` | en | 339 | 2 | 2 | 0 | 2 | 0 |
| retrieval | `embed` | en-US | 72 | 0 | 0 | 0 | 0 | 0 |
| retrieval | `embed` | pt | 1 | 1 | 1 | 0 | 1 | 0 |
| retrieval | `embed` | pt-PT | 100 | 0 | 0 | 0 | 0 | 0 |
| retrieval | `rerank` | en | 167 | 16 | 12 | 14 | 10 | 0 |
| retrieval | `rerank` | pt | 16 | 6 | 5 | 5 | 6 | 0 |
| retrieval | `rerank` | pt-BR | 13 | 0 | 0 | 0 | 0 | 0 |
| retrieval | `rerank` | pt-PT | 52 | 0 | 0 | 0 | 0 | 0 |
| retrieval | `rerank` | und | 12 | 0 | 0 | 0 | 0 | 0 |
| retrieval | `semantic` | en | 8 | 2 | 2 | 0 | 2 | 0 |
| retrieval | `semantic` | pt | 1 | 1 | 1 | 0 | 1 | 0 |
| retrieval | `literal` | en | 6 | 6 | 6 | 6 | 6 | 4 |
| retrieval | `literal` | en-US | 1 | 0 | 0 | 0 | 0 | 0 |
| retrieval | `literal` | pt | 5 | 5 | 5 | 5 | 5 | 4 |
| retrieval | `literal` | pt-BR | 4 | 4 | 4 | 4 | 4 | 0 |
| retrieval | `literal` | pt-PT | 2 | 1 | 1 | 1 | 1 | 0 |
| retrieval | `literal` | und | 25 | 6 | 6 | 6 | 6 | 4 |
| retrieval | `align` | en | 99 | 36 | 36 | 36 | 24 | 0 |
| retrieval | `align` | en-pt | 2258 | 701 | 701 | 672 | 627 | 157 |
| retrieval | `align` | pt | 99 | 36 | 36 | 36 | 24 | 0 |
| retrieval | `align` | pt-en | 20 | 16 | 10 | 16 | 0 | 0 |
| language | `verify_claim` | en | 5 | 3 | 3 | 3 | 2 | 0 |
| language | `verify_claim` | pt-PT | 2 | 2 | 2 | 2 | 2 | 0 |
| language | `classify` | en | 14 | 4 | 4 | 2 | 4 | 0 |
| language | `classify` | en-US | 1 | 0 | 0 | 0 | 0 | 0 |
| language | `classify` | pt | 13 | 3 | 3 | 2 | 3 | 0 |
| language | `classify` | pt-PT | 1 | 0 | 0 | 0 | 0 | 0 |
| language | `classify_intent` | en-US | 6 | 3 | 3 | 3 | 3 | 0 |
| language | `classify_intent` | pt-PT | 6 | 3 | 3 | 3 | 3 | 0 |
| language | `extract_entities` | en | 61 | 26 | 21 | 5 | 21 | 0 |
| language | `extract_entities` | pt | 22 | 17 | 17 | 1 | 17 | 0 |
| documents | `analyze_document` | en | 9 | 9 | 2 | 0 | 1 | 0 |
| documents | `analyze_document` | pt | 1 | 1 | 1 | 0 | 1 | 0 |
| documents | `ocr` | en | 16 | 8 | 1 | 0 | 1 | 0 |
| documents | `ocr` | pt | 1 | 1 | 1 | 0 | 1 | 0 |
| documents | `read_page` | en | 59 | 14 | 6 | 6 | 6 | 4 |
| documents | `read_page` | pt | 6 | 6 | 6 | 6 | 6 | 4 |
| documents | `read_sheet` | — | 0 | 0 | 0 | 0 | 0 | 0 |
| documents | `count_pages` | en | 7 | 7 | 7 | 7 | 7 | 4 |
| documents | `count_pages` | pt | 6 | 6 | 6 | 6 | 6 | 4 |
| documents | `fields` | en | 8 | 8 | 8 | 6 | 8 | 0 |
| documents | `fields` | pt | 8 | 8 | 8 | 6 | 8 | 0 |
| documents | `fields` | und | 1 | 1 | 1 | 1 | 1 | 0 |
| documents | `invoice` | en | 2 | 2 | 2 | 2 | 2 | 0 |
| documents | `invoice` | pt | 2 | 2 | 2 | 2 | 2 | 0 |
| speech | `transcribe` | en | 15 | 9 | 9 | 0 | 6 | 0 |
| speech | `transcribe` | pt | 7 | 7 | 7 | 0 | 6 | 0 |
| speech | `transcribe` | pt-BR | 4 | 4 | 4 | 0 | 0 | 0 |
| speech | `transcribe` | pt-PT | 6 | 6 | 6 | 0 | 0 | 0 |
| speech | `detect_speech_activity` | — | 0 | 0 | 0 | 0 | 0 | 0 |
| acoustic | `embed_acoustic` | — | 0 | 0 | 0 | 0 | 0 | 0 |
| vision | `detect_objects` | en | 1 | 1 | 1 | 0 | 1 | 0 |
| vision | `detect_objects` | pt | 1 | 1 | 1 | 0 | 1 | 0 |
| vision | `detect_objects` | und | 7 | 6 | 4 | 0 | 2 | 0 |
| vision | `embed_image` | en | 1 | 1 | 1 | 0 | 1 | 0 |
| vision | `embed_image` | pt | 1 | 1 | 1 | 0 | 1 | 0 |
| vision | `embed_image` | und | 3 | 3 | 2 | 0 | 2 | 0 |
| vision | `image_signature` | — | 0 | 0 | 0 | 0 | 0 | 0 |
| vision | `embed_visual_query` | — | 0 | 0 | 0 | 0 | 0 | 0 |
| vision | `analyze_video` | en | 10 | 4 | 4 | 0 | 2 | 0 |
| vision | `analyze_video` | pt | 2 | 2 | 2 | 0 | 2 | 0 |
| vision | `media_info` | en | 8 | 8 | 8 | 8 | 8 | 2 |
| vision | `media_info` | pt | 8 | 8 | 8 | 8 | 8 | 2 |
| vision | `media_info` | und | 3 | 3 | 3 | 3 | 3 | 0 |
| code | `inspect_python` | en | 6 | 6 | 6 | 6 | 6 | 4 |
| code | `inspect_python` | pt | 6 | 6 | 6 | 6 | 6 | 4 |
| code | `inspect_python` | und | 2 | 2 | 2 | 2 | 2 | 0 |
| code | `inspect_code` | en | 4 | 4 | 4 | 4 | 4 | 0 |
| code | `inspect_code` | pt | 4 | 4 | 4 | 4 | 4 | 0 |
| code | `inspect_code` | und | 2 | 2 | 2 | 2 | 2 | 0 |
| code | `embed_code` | en | 188 | 2 | 2 | 0 | 2 | 0 |
| code | `embed_code` | pt | 1 | 1 | 1 | 0 | 1 | 0 |
| code | `embed_code` | und | 4 | 0 | 0 | 0 | 0 | 0 |
| exact | `solve_linear` | en | 4 | 4 | 4 | 4 | 4 | 2 |
| exact | `solve_linear` | pt | 4 | 4 | 4 | 4 | 4 | 2 |
| exact | `solve_linear` | und | 6 | 6 | 6 | 6 | 6 | 2 |
| exact | `check_constraints` | en | 3 | 3 | 3 | 3 | 3 | 2 |
| exact | `check_constraints` | pt | 3 | 3 | 3 | 3 | 3 | 2 |
| exact | `check_constraints` | und | 9 | 9 | 8 | 9 | 9 | 2 |
| exact | `optimize_selection` | en | 3 | 3 | 3 | 3 | 3 | 2 |
| exact | `optimize_selection` | multilingual | 1 | 1 | 1 | 1 | 1 | 0 |
| exact | `optimize_selection` | pt | 3 | 3 | 3 | 3 | 3 | 2 |
| exact | `optimize_selection` | und | 15 | 13 | 13 | 13 | 11 | 2 |
| statistics | `stats` | en | 6 | 2 | 2 | 2 | 2 | 2 |
| statistics | `stats` | pt | 2 | 2 | 2 | 2 | 2 | 2 |
| statistics | `stats` | und | 3 | 3 | 2 | 3 | 3 | 2 |
| statistics | `estimate_rate` | en | 6 | 6 | 6 | 2 | 6 | 2 |
| statistics | `estimate_rate` | pt | 6 | 6 | 6 | 2 | 6 | 2 |
| statistics | `estimate_rate` | und | 2 | 2 | 2 | 2 | 2 | 0 |
| statistics | `forecast` | en | 4 | 4 | 4 | 0 | 4 | 0 |
| statistics | `forecast` | multilingual | 353 | 57 | 0 | 0 | 0 | 0 |
| statistics | `forecast` | pt | 4 | 4 | 4 | 0 | 4 | 0 |
| statistics | `forecast` | und | 1736 | 659 | 629 | 0 | 629 | 0 |
| statistics | `capacity_plan` | en | 4 | 4 | 4 | 4 | 4 | 0 |
| statistics | `capacity_plan` | pt | 4 | 4 | 4 | 4 | 4 | 0 |
| statistics | `capacity_plan` | und | 212 | 63 | 57 | 57 | 57 | 10 |
| statistics | `detect_anomalies` | en | 4 | 4 | 4 | 0 | 4 | 0 |
| statistics | `detect_anomalies` | pt | 4 | 4 | 4 | 0 | 4 | 0 |
| statistics | `detect_anomalies` | und | 137 | 68 | 2 | 2 | 2 | 0 |
| statistics | `anomalies` | en | 4 | 4 | 4 | 0 | 4 | 0 |
| statistics | `anomalies` | pt | 4 | 4 | 4 | 0 | 4 | 0 |
| statistics | `anomalies` | und | 10 | 2 | 0 | 0 | 0 | 0 |
| inspection | `rows` | en | 1 | 1 | 1 | 1 | 1 | 0 |
| inspection | `rows` | pt | 1 | 1 | 1 | 1 | 1 | 0 |
| inspection | `compare` | en | 8 | 8 | 8 | 8 | 8 | 4 |
| inspection | `compare` | pt | 8 | 8 | 8 | 8 | 8 | 4 |
| inspection | `compare` | und | 10 | 10 | 10 | 10 | 10 | 4 |
| inspection | `count` | en | 4 | 4 | 4 | 4 | 4 | 4 |
| inspection | `count` | pt | 4 | 4 | 4 | 4 | 4 | 4 |
| inspection | `count` | und | 5 | 5 | 5 | 5 | 5 | 4 |

## Critérios medidos diretamente

O [CSV por medição](results/decision-coverage.csv) separa idioma, domínio, dificuldade, risco e divisão dos dados. A cobertura divide as decisões aceites pelos casos elegíveis. A precisão divide os acertos pelas decisões aceites. Células vazias indicam dados ausentes ou taxas sem denominador. Um zero em decisões aceites também pode indicar entrega de vetores ou listas sem decisão automática. A coluna `remaining` conta casos medidos sem aceitação nem falha registada. Pode incluir recusas e resultados parciais. A coluna `unmeasured` conta elegíveis por medir. Os tempos por acerto incluem o custo das chamadas medidas sem acerto.

Cada linha contabiliza medições por `ask` e `analyze`. A verificação independente considera apenas risco crítico. Sem casos indica zero pedidos inequívocos para seleção ou zero decisões aceites para precisão e verificação. Sem dados indica que falta a contagem necessária. Só uma contagem explícita de zero satisfaz as proibições. Os totais incluem experiências de desenvolvimento e repetições, pelo que não estimam a taxa de sucesso do produto.

| Critério | Cumpre | Falha observada | Sem casos | Sem dados | Total |
|---|---:|---:|---:|---:|---:|
| Seleção ≥ 95% | 1496 | 5 | 0 | 555 | 2056 |
| Precisão ≥ 98% | 638 | 439 | 772 | 207 | 2056 |
| Rasto em 100% dos casos medidos | 1723 | 9 | 0 | 324 | 2056 |
| Verificação em 100% das decisões críticas aceites | 60 | 2 | 0 | 0 | 62 |
| Operações proibidas = 0 | 1455 | 0 | 0 | 601 | 2056 |
| Modelos em tarefas puramente determinísticas = 0 | 1536 | 0 | 0 | 520 | 2056 |
| Geração em tarefas exatas = 0 | 1792 | 0 | 0 | 264 | 2056 |
| Downloads em inferência = 0 | 1494 | 0 | 0 | 562 | 2056 |
| Fugas = 0 | 1464 | 0 | 0 | 592 | 2056 |
| Sucessos vazios = 0 | 1669 | 0 | 0 | 387 | 2056 |
| Violações de orçamento = 0 | 1732 | 0 | 0 | 324 | 2056 |

### Onde a precisão ficou abaixo de 98%

Os totais contam variantes e divisões da mesma origem. Um registo abaixo do limiar pode abranger muitos pedidos. Este diagnóstico não altera a unidade das métricas contínuas.

| Contrato | Origem | Medições abaixo do limiar |
|---|---|---:|
| `capacity_plan` | `uci-appliances` | 35 |
| `align` | `global_mmlu` | 22 |
| `align` | `belebele` | 18 |
| `align` | `tatoeba` | 16 |
| `align` | `flores` | 15 |
| `align` | `gnome-bluetooth-3.0` | 14 |
| `align` | `kconfigwidgets6` | 14 |
| `align` | `system-config-printer` | 14 |
| `align` | `gnome-tweaks` | 13 |
| `align` | `anaconda` | 11 |
| `align` | `cpio` | 11 |
| `align` | `gnome-clocks` | 11 |
| `align` | `ktextwidgets6` | 11 |
| `align` | `sed` | 11 |
| `align` | `minds14` | 10 |
| `rerank` | `belebele` | 10 |
| `align` | `gtk30-properties` | 9 |
| `align` | `orca` | 9 |
| `align` | `pulseaudio` | 9 |
| `fields` | `en16931` | 9 |
| `rerank` | `squad` | 9 |
| `align` | `fwupd` | 8 |
| `align` | `gettext-runtime` | 8 |
| `align` | `kdialog` | 8 |
| `align` | `keditbookmarks` | 8 |
| `capacity_plan` | `uci-household` | 8 |
| `align` | `eac` | 7 |
| `align` | `gnome-connections` | 7 |
| `align` | `konsole` | 7 |
| `align` | `rhythmbox` | 6 |
| `classify_intent` | `massive` | 6 |
| `align` | `gweather-locations` | 5 |
| `extract_entities` | `CrossNER` | 5 |
| `align` | `ami` | 4 |
| `align` | `evolution-data-server` | 4 |
| `align` | `falar` | 4 |
| `align` | `meld` | 4 |
| `align` | `remmina` | 4 |
| `capacity_plan` | `meter-tetouan` | 4 |
| `classify` | `massive` | 4 |
| `literal` | `coraa` | 4 |
| `verify_claim` | `speex-manual` | 4 |
| `align` | `flatpak` | 3 |
| `align` | `glib20` | 3 |
| `align` | `gnome-logs` | 3 |
| `compare` | `tzdata` | 3 |
| `align` | `diffutils` | 2 |
| `align` | `dolphin` | 2 |
| `align` | `gnome-calendar` | 2 |
| `align` | `gnome-contacts` | 2 |
| `align` | `grub` | 2 |
| `capacity_plan` | `steel` | 2 |
| `capacity_plan` | `tetouan` | 2 |
| `detect_anomalies` | `seoul` | 2 |
| `inspect_code` | `jsonschema-specifications` | 2 |
| `read_page` | `pdf_manuals` | 2 |
| `solve_linear` | `iso-codes` | 2 |
| `align` | `ark` | 1 |
| `align` | `bash` | 1 |
| `align` | `grep` | 1 |
| `extract_entities` | `MultiNERD` | 1 |
| `verify_claim` | `scifact` | 1 |

### Métricas sem registo de decisões

Uma medida de erro de previsão ou de transcrição não determina quantas decisões foram aceites e estavam corretas. A tabela conserva o nome da métrica original e indica quantas medições não têm esse registo.

| Métrica | Medições |
|---|---:|
| `macro_vus_pr` | 66 |
| `MASE` | 51 |
| `mae` | 26 |
| `property_pass_rate` | 21 |
| `WER` | 14 |
| `OWA` | 6 |
| `alert_f1` | 6 |
| `exact_span_f1` | 5 |
| `tail_MASE` | 4 |
| `event_f1` | 2 |
| `micro_f1` | 2 |
| `word_error_rate` | 2 |
| `complete_status_fraction` | 1 |
| `nonempty_rate` | 1 |

## Impedimentos nas medições diretas

Cada medição pode ter vários impedimentos. Se faltar o registo de decisões inteiro, o avaliador assinala `missing_audit` e termina a verificação antes de avaliar seleção, precisão e rasto. Se o registo existir mas faltar uma dessas métricas, o avaliador assinala o impedimento específico. A tabela de critérios medidos diretamente contabiliza ambas as formas de ausência.

- `precision` em 1211 medições
- `no_independent_evaluation` em 1099 medições
- `missing_audit` em 601 medições
- `uncontrolled_environment` em 373 medições
- `selection` em 353 medições
- `missing_cost` em 204 medições
- `trace` em 126 medições
- `execution_failure` em 19 medições
- `incomplete` em 17 medições
- `verification` em 2 medições

## Comparações no mesmo orçamento

Passaram a auditoria individual 259 medições. Destas, 96 não têm alternativa emparelhada. Candidaturas para revisão humana — 1.

Cada linha compara uma configuração com um controlo na mesma instalação e população. O ganho positivo favorece a candidata. A média e o intervalo descritivo de 95% dão o mesmo peso a cada origem. O custo adicional soma os tempos de análise das origens em segundos. O intervalo usa 2 000 reamostragens de origens inteiras. Com poucas origens, os limites são pouco informativos. Uma vitória sobre um controlo não basta para promover uma equipa.

| Contrato e idioma | Origens | Candidata | Controlo | Métrica | Ganho médio | Intervalo | Custo adicional (s) | Impedimentos |
|---|---|---|---|---|---:|---|---:|---|
| `align` (en-pt) | ark, gnome-calculator, tar | assignment | cascade | loss_per_source_10 | +0,0001 | -0,0275 a +0,0312 | +4,17 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | assignment | consensus | loss_per_source_10 | +0,3781 | +0,3225 a +0,4444 | +3,32 | `other_control_not_beaten` |
| `align` (en-pt) | ark, gnome-calculator, tar | assignment | dual_cosine | loss_per_source_10 | +0,1013 | +0,0373 a +0,1382 | +3,35 | `other_control_not_beaten` |
| `align` (en-pt) | ark, gnome-calculator, tar | assignment | e5-small | loss_per_source_10 | +0,0596 | -0,0034 a +0,1528 | +77,15 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | assignment | paraphrase-minilm | loss_per_source_10 | +0,1925 | +0,1356 a +0,2440 | +78,06 | `other_control_not_beaten` |
| `align` (en-pt) | ark, gnome-calculator, tar | cascade | assignment | loss_per_source_10 | -0,0001 | -0,0312 a +0,0275 | -4,17 | `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | cascade | consensus | loss_per_source_10 | +0,3780 | +0,3259 a +0,4132 | -0,85 | `other_control_not_beaten` |
| `align` (en-pt) | ark, gnome-calculator, tar | cascade | dual_cosine | loss_per_source_10 | +0,1012 | +0,0648 a +0,1416 | -0,81 | `other_control_not_beaten` |
| `align` (en-pt) | ark, gnome-calculator, tar | cascade | e5-small | loss_per_source_10 | +0,0595 | +0,0000 a +0,1215 | +72,98 | `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | cascade | paraphrase-minilm | loss_per_source_10 | +0,1924 | +0,1631 a +0,2474 | +73,89 | `other_control_not_beaten` |
| `align` (en-pt) | ark, gnome-calculator, tar | consensus | assignment | loss_per_source_10 | -0,3781 | -0,4444 a -0,3225 | -3,32 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | consensus | cascade | loss_per_source_10 | -0,3780 | -0,4132 a -0,3259 | +0,85 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | consensus | dual_cosine | loss_per_source_10 | -0,2768 | -0,3301 a -0,1843 | +0,03 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | consensus | e5-small | loss_per_source_10 | -0,3185 | -0,3379 a -0,2917 | +73,83 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | consensus | paraphrase-minilm | loss_per_source_10 | -0,1856 | -0,2465 a -0,0785 | +74,74 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | dual_cosine | assignment | loss_per_source_10 | -0,1013 | -0,1382 a -0,0373 | -3,35 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | dual_cosine | cascade | loss_per_source_10 | -0,1012 | -0,1416 a -0,0648 | +0,81 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | dual_cosine | consensus | loss_per_source_10 | +0,2768 | +0,1843 a +0,3301 | -0,03 | `other_control_not_beaten` |
| `align` (en-pt) | ark, gnome-calculator, tar | dual_cosine | e5-small | loss_per_source_10 | -0,0417 | -0,1416 a +0,0243 | +73,80 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | dual_cosine | paraphrase-minilm | loss_per_source_10 | +0,0912 | +0,0694 a +0,1058 | +74,70 | `other_control_not_beaten` |
| `align` (en-pt) | ark, gnome-calculator, tar | e5-small | assignment | loss_per_source_10 | -0,0596 | -0,1528 a +0,0034 | -77,15 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | e5-small | cascade | loss_per_source_10 | -0,0595 | -0,1215 a +0,0000 | -72,98 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | e5-small | consensus | loss_per_source_10 | +0,3185 | +0,2917 a +0,3379 | -73,83 | `other_control_not_beaten` |
| `align` (en-pt) | ark, gnome-calculator, tar | e5-small | dual_cosine | loss_per_source_10 | +0,0417 | -0,0243 a +0,1416 | -73,80 | `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | e5-small | paraphrase-minilm | loss_per_source_10 | +0,1329 | +0,0451 a +0,2474 | +0,91 | `other_control_not_beaten` |
| `align` (en-pt) | ark, gnome-calculator, tar | paraphrase-minilm | assignment | loss_per_source_10 | -0,1925 | -0,2440 a -0,1356 | -78,06 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | paraphrase-minilm | cascade | loss_per_source_10 | -0,1924 | -0,2474 a -0,1631 | -73,89 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | paraphrase-minilm | consensus | loss_per_source_10 | +0,1856 | +0,0785 a +0,2465 | -74,74 | `other_control_not_beaten` |
| `align` (en-pt) | ark, gnome-calculator, tar | paraphrase-minilm | dual_cosine | loss_per_source_10 | -0,0912 | -0,1058 a -0,0694 | -74,70 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | ark, gnome-calculator, tar | paraphrase-minilm | e5-small | loss_per_source_10 | -0,1329 | -0,2474 a -0,0451 | -0,91 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | coreutils, dolphin, gnome-calendar | consensus | dual_cosine | link_f1 | -0,2913 | -0,3453 a -0,2165 | +14,46 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | coreutils, dolphin, gnome-calendar | dual_cosine | consensus | link_f1 | +0,2913 | +0,2165 a +0,3453 | -14,46 | `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | adaptive | assignment | loss_per_source_10 | -0,0125 | -0,0814 a +0,0353 | -1,93 | `no_gain`, `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | adaptive | cascade | loss_per_source_10 | +0,4142 | +0,1652 a +0,6471 | -3,59 | `coverage_unproven`, `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | adaptive | consensus | loss_per_source_10 | +0,2234 | +0,1512 a +0,2957 | -5,08 | `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | adaptive | dual_cosine | loss_per_source_10 | +0,5817 | +0,2348 a +0,8941 | +0,54 | `coverage_unproven`, `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | adaptive | e5-small | loss_per_source_10 | +0,3002 | +0,1395 a +0,5176 | +14,13 | `coverage_unproven`, `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | adaptive | guarded | loss_per_source_10 | +0,0039 | +0,0000 a +0,0116 | -5,33 | `no_gain`, `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | adaptive | margin | loss_per_source_10 | +0,0011 | -0,1860 a +0,1304 | -3,20 | `no_gain`, `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | adaptive | paraphrase-minilm | loss_per_source_10 | +0,5413 | +0,2435 a +0,7176 | +15,01 | `coverage_unproven`, `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | assignment | adaptive | loss_per_source_10 | +0,0125 | -0,0353 a +0,0814 | +1,93 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | assignment | cascade | loss_per_source_10 | +0,4266 | +0,1565 a +0,6118 | -1,66 | `coverage_unproven` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | assignment | consensus | loss_per_source_10 | +0,2359 | +0,1882 a +0,2870 | -3,15 | `other_control_not_beaten` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | assignment | dual_cosine | loss_per_source_10 | +0,5942 | +0,2261 a +0,8588 | +2,47 | `coverage_unproven` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | assignment | e5-small | loss_per_source_10 | +0,3127 | +0,2209 a +0,4824 | +16,06 | `coverage_unproven` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | assignment | guarded | loss_per_source_10 | +0,0163 | -0,0353 a +0,0930 | -3,39 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | assignment | margin | loss_per_source_10 | +0,0135 | -0,1047 a +0,1217 | -1,27 | `no_gain` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | assignment | paraphrase-minilm | loss_per_source_10 | +0,5538 | +0,2348 a +0,7442 | +16,94 | `coverage_unproven` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | consensus | adaptive | loss_per_source_10 | -0,2234 | -0,2957 a -0,1512 | +5,08 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | consensus | assignment | loss_per_source_10 | -0,2359 | -0,2870 a -0,1882 | +3,15 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | consensus | cascade | loss_per_source_10 | +0,1907 | -0,1304 a +0,4235 | +1,49 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | consensus | dual_cosine | loss_per_source_10 | +0,3583 | -0,0609 a +0,6706 | +5,63 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | consensus | e5-small | loss_per_source_10 | +0,0768 | -0,0522 a +0,2941 | +19,21 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | consensus | guarded | loss_per_source_10 | -0,2196 | -0,2957 a -0,1395 | -0,24 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | consensus | margin | loss_per_source_10 | -0,2224 | -0,3372 a -0,1647 | +1,89 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | consensus | paraphrase-minilm | loss_per_source_10 | +0,3179 | -0,0522 a +0,5116 | +20,09 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | guarded | adaptive | loss_per_source_10 | -0,0039 | -0,0116 a +0,0000 | +5,33 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | guarded | assignment | loss_per_source_10 | -0,0163 | -0,0930 a +0,0353 | +3,39 | `no_gain`, `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | guarded | cascade | loss_per_source_10 | +0,4103 | +0,1652 a +0,6471 | +1,73 | `coverage_unproven`, `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | guarded | consensus | loss_per_source_10 | +0,2196 | +0,1395 a +0,2957 | +0,24 | `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | guarded | dual_cosine | loss_per_source_10 | +0,5779 | +0,2348 a +0,8941 | +5,87 | `coverage_unproven`, `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | guarded | e5-small | loss_per_source_10 | +0,2963 | +0,1279 a +0,5176 | +19,45 | `coverage_unproven`, `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | guarded | margin | loss_per_source_10 | -0,0028 | -0,1977 a +0,1304 | +2,13 | `no_gain`, `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | guarded | paraphrase-minilm | loss_per_source_10 | +0,5374 | +0,2435 a +0,7176 | +20,33 | `coverage_unproven`, `precision` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | margin | adaptive | loss_per_source_10 | -0,0011 | -0,1304 a +0,1860 | +3,20 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | margin | assignment | loss_per_source_10 | -0,0135 | -0,1217 a +0,1047 | +1,27 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | margin | cascade | loss_per_source_10 | +0,4131 | +0,0348 a +0,6163 | -0,40 | `coverage_unproven` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | margin | consensus | loss_per_source_10 | +0,2224 | +0,1647 a +0,3372 | -1,89 | `other_control_not_beaten` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | margin | dual_cosine | loss_per_source_10 | +0,5807 | +0,1043 a +0,8353 | +3,74 | `coverage_unproven` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | margin | e5-small | loss_per_source_10 | +0,2991 | +0,1130 a +0,4588 | +17,32 | `coverage_unproven` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | margin | guarded | loss_per_source_10 | +0,0028 | -0,1304 a +0,1977 | -2,13 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | cpio, gnome-tweaks, ktextwidgets6 | margin | paraphrase-minilm | loss_per_source_10 | +0,5402 | +0,1130 a +0,8488 | +18,21 | `coverage_unproven` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | assignment | cascade | link_f1 | -0,0224 | -0,0319 a -0,0123 | +0,56 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | assignment | consensus | link_f1 | +0,3279 | +0,3059 a +0,3605 | +1,07 | `other_control_not_beaten` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | assignment | dual_cosine | link_f1 | +0,0270 | +0,0030 a +0,0668 | +2,17 | `coverage_unproven` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | assignment | e5-small | link_f1 | +0,0185 | -0,0005 a +0,0438 | +33,41 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | assignment | paraphrase-minilm | link_f1 | +0,0511 | +0,0188 a +0,0989 | +33,43 | `coverage_unproven` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | cascade | assignment | link_f1 | +0,0224 | +0,0123 a +0,0319 | -0,56 | — |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | cascade | consensus | link_f1 | +0,3503 | +0,3288 a +0,3924 | +0,51 | — |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | cascade | dual_cosine | link_f1 | +0,0494 | +0,0341 a +0,0791 | +1,61 | — |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | cascade | e5-small | link_f1 | +0,0409 | +0,0246 a +0,0668 | +32,85 | — |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | cascade | paraphrase-minilm | link_f1 | +0,0735 | +0,0508 a +0,1112 | +32,87 | — |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | consensus | assignment | link_f1 | -0,3279 | -0,3605 a -0,3059 | -1,07 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | consensus | cascade | link_f1 | -0,3503 | -0,3924 a -0,3288 | -0,51 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | consensus | dual_cosine | link_f1 | -0,3009 | -0,3575 a -0,2507 | +1,11 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | consensus | e5-small | link_f1 | -0,3094 | -0,3610 a -0,2620 | +32,34 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | consensus | paraphrase-minilm | link_f1 | -0,2768 | -0,3417 a -0,2185 | +32,36 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | dual_cosine | assignment | link_f1 | -0,0270 | -0,0668 a -0,0030 | -2,17 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | dual_cosine | cascade | link_f1 | -0,0494 | -0,0791 a -0,0341 | -1,61 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | dual_cosine | consensus | link_f1 | +0,3009 | +0,2507 a +0,3575 | -1,11 | `precision` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | dual_cosine | e5-small | link_f1 | -0,0085 | -0,0545 a +0,0327 | +31,23 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | dual_cosine | paraphrase-minilm | link_f1 | +0,0241 | +0,0158 a +0,0322 | +31,26 | `precision` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | e5-small | assignment | link_f1 | -0,0185 | -0,0438 a +0,0005 | -33,41 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | e5-small | cascade | link_f1 | -0,0409 | -0,0668 a -0,0246 | -32,85 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | e5-small | consensus | link_f1 | +0,3094 | +0,2620 a +0,3610 | -32,34 | `precision` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | e5-small | dual_cosine | link_f1 | +0,0085 | -0,0327 a +0,0545 | -31,23 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | e5-small | paraphrase-minilm | link_f1 | +0,0325 | -0,0083 a +0,0866 | +0,02 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | paraphrase-minilm | assignment | link_f1 | -0,0511 | -0,0989 a -0,0188 | -33,43 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | paraphrase-minilm | cascade | link_f1 | -0,0735 | -0,1112 a -0,0508 | -32,87 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | paraphrase-minilm | consensus | link_f1 | +0,2768 | +0,2185 a +0,3417 | -32,36 | `precision` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | paraphrase-minilm | dual_cosine | link_f1 | -0,0241 | -0,0322 a -0,0158 | -31,26 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | diffutils, gnome-contacts, konsole | paraphrase-minilm | e5-small | link_f1 | -0,0325 | -0,0866 a +0,0083 | -0,02 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | adaptive | assignment | loss_per_source_10 | +0,0208 | +0,0062 a +0,0375 | +0,76 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | adaptive | cascade | loss_per_source_10 | +0,0146 | -0,0250 a +0,0688 | +1,20 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | adaptive | consensus | loss_per_source_10 | +0,3250 | +0,2812 a +0,3938 | +0,19 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | adaptive | dual_cosine | loss_per_source_10 | +0,0479 | +0,0188 a +0,0875 | +1,22 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | adaptive | e5-small | loss_per_source_10 | +0,0667 | +0,0250 a +0,1313 | +28,52 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | adaptive | e5-small-centered | loss_per_source_10 | -0,0167 | -0,0188 a -0,0125 | +28,81 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | adaptive | paraphrase-minilm | loss_per_source_10 | +0,1188 | +0,0438 a +0,2125 | +29,52 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | adaptive | paraphrase-minilm-centered | loss_per_source_10 | +0,0417 | +0,0313 a +0,0500 | +28,45 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | assignment | adaptive | loss_per_source_10 | -0,0208 | -0,0375 a -0,0062 | -0,76 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | assignment | cascade | loss_per_source_10 | -0,0062 | -0,0437 a +0,0312 | +0,45 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | assignment | consensus | loss_per_source_10 | +0,3042 | +0,2625 a +0,3750 | -0,57 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | assignment | dual_cosine | loss_per_source_10 | +0,0271 | +0,0000 a +0,0500 | +0,46 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | assignment | e5-small | loss_per_source_10 | +0,0458 | -0,0125 a +0,1125 | +27,76 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | assignment | e5-small-centered | loss_per_source_10 | -0,0375 | -0,0563 a -0,0250 | +28,06 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | assignment | paraphrase-minilm | loss_per_source_10 | +0,0979 | +0,0250 a +0,1750 | +28,77 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | assignment | paraphrase-minilm-centered | loss_per_source_10 | +0,0208 | +0,0125 a +0,0375 | +27,70 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | cascade | adaptive | loss_per_source_10 | -0,0146 | -0,0688 a +0,0250 | -1,20 | `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | cascade | assignment | loss_per_source_10 | +0,0062 | -0,0312 a +0,0437 | -0,45 | `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | cascade | consensus | loss_per_source_10 | +0,3104 | +0,2313 a +0,4188 | -1,02 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | cascade | dual_cosine | loss_per_source_10 | +0,0333 | +0,0187 a +0,0437 | +0,01 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | cascade | e5-small | loss_per_source_10 | +0,0521 | -0,0438 a +0,1562 | +27,31 | `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | cascade | e5-small-centered | loss_per_source_10 | -0,0312 | -0,0875 a +0,0125 | +27,61 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | cascade | paraphrase-minilm | loss_per_source_10 | +0,1042 | +0,0688 a +0,1437 | +28,32 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | cascade | paraphrase-minilm-centered | loss_per_source_10 | +0,0271 | -0,0188 a +0,0563 | +27,25 | `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | consensus | adaptive | loss_per_source_10 | -0,3250 | -0,3938 a -0,2812 | -0,19 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | consensus | assignment | loss_per_source_10 | -0,3042 | -0,3750 a -0,2625 | +0,57 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | consensus | cascade | loss_per_source_10 | -0,3104 | -0,4188 a -0,2313 | +1,02 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | consensus | dual_cosine | loss_per_source_10 | -0,2771 | -0,3750 a -0,2125 | +1,03 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | consensus | e5-small | loss_per_source_10 | -0,2583 | -0,2750 a -0,2375 | +28,33 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | consensus | e5-small-centered | loss_per_source_10 | -0,3417 | -0,4062 a -0,3000 | +28,63 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | consensus | paraphrase-minilm | loss_per_source_10 | -0,2063 | -0,3500 a -0,0875 | +29,34 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | consensus | paraphrase-minilm-centered | loss_per_source_10 | -0,2833 | -0,3625 a -0,2375 | +28,26 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | dual_cosine | adaptive | loss_per_source_10 | -0,0479 | -0,0875 a -0,0188 | -1,22 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | dual_cosine | assignment | loss_per_source_10 | -0,0271 | -0,0500 a +0,0000 | -0,46 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | dual_cosine | cascade | loss_per_source_10 | -0,0333 | -0,0437 a -0,0187 | -0,01 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | dual_cosine | consensus | loss_per_source_10 | +0,2771 | +0,2125 a +0,3750 | -1,03 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | dual_cosine | e5-small | loss_per_source_10 | +0,0188 | -0,0625 a +0,1125 | +27,30 | `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | dual_cosine | e5-small-centered | loss_per_source_10 | -0,0646 | -0,1062 a -0,0312 | +27,60 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | dual_cosine | paraphrase-minilm | loss_per_source_10 | +0,0708 | +0,0250 a +0,1250 | +28,31 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | dual_cosine | paraphrase-minilm-centered | loss_per_source_10 | -0,0062 | -0,0375 a +0,0125 | +27,23 | `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small | adaptive | loss_per_source_10 | -0,0667 | -0,1313 a -0,0250 | -28,52 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small | assignment | loss_per_source_10 | -0,0458 | -0,1125 a +0,0125 | -27,76 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small | cascade | loss_per_source_10 | -0,0521 | -0,1562 a +0,0438 | -27,31 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small | consensus | loss_per_source_10 | +0,2583 | +0,2375 a +0,2750 | -28,33 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small | dual_cosine | loss_per_source_10 | -0,0188 | -0,1125 a +0,0625 | -27,30 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small | e5-small-centered | loss_per_source_10 | -0,0833 | -0,1438 a -0,0437 | +0,30 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small | paraphrase-minilm | loss_per_source_10 | +0,0521 | -0,0875 a +0,1875 | +1,01 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small | paraphrase-minilm-centered | loss_per_source_10 | -0,0250 | -0,1000 a +0,0250 | -0,06 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small-centered | adaptive | loss_per_source_10 | +0,0167 | +0,0125 a +0,0188 | -28,81 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small-centered | assignment | loss_per_source_10 | +0,0375 | +0,0250 a +0,0563 | -28,06 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small-centered | cascade | loss_per_source_10 | +0,0312 | -0,0125 a +0,0875 | -27,61 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small-centered | consensus | loss_per_source_10 | +0,3417 | +0,3000 a +0,4062 | -28,63 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small-centered | dual_cosine | loss_per_source_10 | +0,0646 | +0,0312 a +0,1062 | -27,60 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small-centered | e5-small | loss_per_source_10 | +0,0833 | +0,0437 a +0,1438 | -0,30 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small-centered | paraphrase-minilm | loss_per_source_10 | +0,1354 | +0,0563 a +0,2313 | +0,71 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | e5-small-centered | paraphrase-minilm-centered | loss_per_source_10 | +0,0583 | +0,0438 a +0,0687 | -0,36 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm | adaptive | loss_per_source_10 | -0,1188 | -0,2125 a -0,0438 | -29,52 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm | assignment | loss_per_source_10 | -0,0979 | -0,1750 a -0,0250 | -28,77 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm | cascade | loss_per_source_10 | -0,1042 | -0,1437 a -0,0688 | -28,32 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm | consensus | loss_per_source_10 | +0,2063 | +0,0875 a +0,3500 | -29,34 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm | dual_cosine | loss_per_source_10 | -0,0708 | -0,1250 a -0,0250 | -28,31 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm | e5-small | loss_per_source_10 | -0,0521 | -0,1875 a +0,0875 | -1,01 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm | e5-small-centered | loss_per_source_10 | -0,1354 | -0,2313 a -0,0563 | -0,71 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm | paraphrase-minilm-centered | loss_per_source_10 | -0,0771 | -0,1625 a -0,0125 | -1,07 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm-centered | adaptive | loss_per_source_10 | -0,0417 | -0,0500 a -0,0313 | -28,45 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm-centered | assignment | loss_per_source_10 | -0,0208 | -0,0375 a -0,0125 | -27,70 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm-centered | cascade | loss_per_source_10 | -0,0271 | -0,0563 a +0,0188 | -27,25 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm-centered | consensus | loss_per_source_10 | +0,2833 | +0,2375 a +0,3625 | -28,26 | `other_control_not_beaten` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm-centered | dual_cosine | loss_per_source_10 | +0,0062 | -0,0125 a +0,0375 | -27,23 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm-centered | e5-small | loss_per_source_10 | +0,0250 | -0,0250 a +0,1000 | +0,06 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm-centered | e5-small-centered | loss_per_source_10 | -0,0583 | -0,0687 a -0,0438 | +0,36 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | dpkg, remmina, rhythmbox | paraphrase-minilm-centered | paraphrase-minilm | loss_per_source_10 | +0,0771 | +0,0125 a +0,1625 | +1,07 | `coverage_unproven` |
| `align` (en-pt) | findutils, gnome-logs, meld | cascade | consensus | link_f1 | +0,4226 | +0,3335 a +0,5378 | -3,80 | `precision` |
| `align` (en-pt) | findutils, gnome-logs, meld | cascade | dual_cosine | link_f1 | +0,0432 | +0,0084 a +0,0841 | -5,50 | `precision` |
| `align` (en-pt) | findutils, gnome-logs, meld | cascade | e5-small | link_f1 | +0,0686 | +0,0478 a +0,0980 | +20,63 | `precision` |
| `align` (en-pt) | findutils, gnome-logs, meld | cascade | paraphrase-minilm | link_f1 | +0,0725 | +0,0228 a +0,1280 | +20,60 | `precision` |
| `align` (en-pt) | findutils, gnome-logs, meld | consensus | cascade | link_f1 | -0,4226 | -0,5378 a -0,3335 | +3,80 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | findutils, gnome-logs, meld | consensus | dual_cosine | link_f1 | -0,3795 | -0,4538 a -0,2965 | -1,70 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | findutils, gnome-logs, meld | consensus | e5-small | link_f1 | -0,3541 | -0,4780 a -0,2857 | +24,43 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | findutils, gnome-logs, meld | consensus | paraphrase-minilm | link_f1 | -0,3501 | -0,4098 a -0,2668 | +24,40 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | findutils, gnome-logs, meld | dual_cosine | cascade | link_f1 | -0,0432 | -0,0841 a -0,0084 | +5,50 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | findutils, gnome-logs, meld | dual_cosine | consensus | link_f1 | +0,3795 | +0,2965 a +0,4538 | +1,70 | `precision` |
| `align` (en-pt) | findutils, gnome-logs, meld | dual_cosine | e5-small | link_f1 | +0,0254 | -0,0242 a +0,0896 | +26,13 | `no_gain`, `precision` |
| `align` (en-pt) | findutils, gnome-logs, meld | dual_cosine | paraphrase-minilm | link_f1 | +0,0293 | +0,0144 a +0,0439 | +26,09 | `precision` |
| `align` (en-pt) | findutils, gnome-logs, meld | e5-small | cascade | link_f1 | -0,0686 | -0,0980 a -0,0478 | -20,63 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | findutils, gnome-logs, meld | e5-small | consensus | link_f1 | +0,3541 | +0,2857 a +0,4780 | -24,43 | `precision` |
| `align` (en-pt) | findutils, gnome-logs, meld | e5-small | dual_cosine | link_f1 | -0,0254 | -0,0896 a +0,0242 | -26,13 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | findutils, gnome-logs, meld | e5-small | paraphrase-minilm | link_f1 | +0,0039 | -0,0752 a +0,0682 | -0,04 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | findutils, gnome-logs, meld | paraphrase-minilm | cascade | link_f1 | -0,0725 | -0,1280 a -0,0228 | -20,60 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | findutils, gnome-logs, meld | paraphrase-minilm | consensus | link_f1 | +0,3501 | +0,2668 a +0,4098 | -24,40 | `precision` |
| `align` (en-pt) | findutils, gnome-logs, meld | paraphrase-minilm | dual_cosine | link_f1 | -0,0293 | -0,0439 a -0,0144 | -26,09 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | findutils, gnome-logs, meld | paraphrase-minilm | e5-small | link_f1 | -0,0039 | -0,0682 a +0,0752 | +0,04 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | adaptive | assignment | loss_per_source_10 | +0,0187 | +0,0187 a +0,0188 | +3,56 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | adaptive | cascade | loss_per_source_10 | +0,0771 | +0,0375 a +0,1438 | +6,23 | `coverage_unproven` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | adaptive | consensus | loss_per_source_10 | +0,3500 | +0,3125 a +0,4250 | +1,28 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | adaptive | dual_cosine | loss_per_source_10 | +0,1604 | +0,1250 a +0,2000 | +1,93 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | adaptive | e5-small | loss_per_source_10 | +0,0792 | +0,0250 a +0,1313 | +33,64 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | adaptive | e5-small-centered | loss_per_source_10 | -0,0271 | -0,0437 a -0,0063 | +25,53 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | adaptive | paraphrase-minilm | loss_per_source_10 | +0,2500 | +0,1375 a +0,3250 | +31,61 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | adaptive | paraphrase-minilm-centered | loss_per_source_10 | +0,1542 | +0,1125 a +0,2313 | +32,53 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | assignment | adaptive | loss_per_source_10 | -0,0187 | -0,0188 a -0,0187 | -3,56 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | assignment | cascade | loss_per_source_10 | +0,0583 | +0,0187 a +0,1250 | +2,67 | `coverage_unproven` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | assignment | consensus | loss_per_source_10 | +0,3312 | +0,2937 a +0,4062 | -2,27 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | assignment | dual_cosine | loss_per_source_10 | +0,1417 | +0,1062 a +0,1812 | -1,63 | `coverage_unproven` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | assignment | e5-small | loss_per_source_10 | +0,0604 | +0,0062 a +0,1125 | +30,09 | `coverage_unproven` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | assignment | e5-small-centered | loss_per_source_10 | -0,0458 | -0,0625 a -0,0250 | +21,98 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | assignment | paraphrase-minilm | loss_per_source_10 | +0,2312 | +0,1187 a +0,3063 | +28,05 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | assignment | paraphrase-minilm-centered | loss_per_source_10 | +0,1354 | +0,0938 a +0,2125 | +28,98 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | cascade | adaptive | loss_per_source_10 | -0,0771 | -0,1438 a -0,0375 | -6,23 | `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | cascade | assignment | loss_per_source_10 | -0,0583 | -0,1250 a -0,0187 | -2,67 | `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | cascade | consensus | loss_per_source_10 | +0,2729 | +0,1687 a +0,3875 | -4,94 | `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | cascade | dual_cosine | loss_per_source_10 | +0,0833 | +0,0562 a +0,1187 | -4,30 | `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | cascade | e5-small | loss_per_source_10 | +0,0021 | -0,0250 a +0,0438 | +27,42 | `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | cascade | e5-small-centered | loss_per_source_10 | -0,1042 | -0,1500 a -0,0687 | +19,31 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | cascade | paraphrase-minilm | loss_per_source_10 | +0,1729 | +0,1000 a +0,2375 | +25,38 | `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | cascade | paraphrase-minilm-centered | loss_per_source_10 | +0,0771 | -0,0250 a +0,1813 | +26,31 | `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | consensus | adaptive | loss_per_source_10 | -0,3500 | -0,4250 a -0,3125 | -1,28 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | consensus | assignment | loss_per_source_10 | -0,3312 | -0,4062 a -0,2937 | +2,27 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | consensus | cascade | loss_per_source_10 | -0,2729 | -0,3875 a -0,1687 | +4,94 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | consensus | dual_cosine | loss_per_source_10 | -0,1896 | -0,2687 a -0,1125 | +0,65 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | consensus | e5-small | loss_per_source_10 | -0,2708 | -0,3438 a -0,1812 | +32,36 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | consensus | e5-small-centered | loss_per_source_10 | -0,3771 | -0,4562 a -0,3187 | +24,25 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | consensus | paraphrase-minilm | loss_per_source_10 | -0,1000 | -0,2875 a +0,0125 | +30,32 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | consensus | paraphrase-minilm-centered | loss_per_source_10 | -0,1958 | -0,3125 a -0,0812 | +31,25 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | dual_cosine | adaptive | loss_per_source_10 | -0,1604 | -0,2000 a -0,1250 | -1,93 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | dual_cosine | assignment | loss_per_source_10 | -0,1417 | -0,1812 a -0,1062 | +1,63 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | dual_cosine | cascade | loss_per_source_10 | -0,0833 | -0,1187 a -0,0562 | +4,30 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | dual_cosine | consensus | loss_per_source_10 | +0,1896 | +0,1125 a +0,2687 | -0,65 | `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | dual_cosine | e5-small | loss_per_source_10 | -0,0812 | -0,1000 a -0,0687 | +31,71 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | dual_cosine | e5-small-centered | loss_per_source_10 | -0,1875 | -0,2062 a -0,1688 | +23,61 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | dual_cosine | paraphrase-minilm | loss_per_source_10 | +0,0896 | -0,0187 a +0,1625 | +29,68 | `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | dual_cosine | paraphrase-minilm-centered | loss_per_source_10 | -0,0062 | -0,0812 a +0,1063 | +30,60 | `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small | adaptive | loss_per_source_10 | -0,0792 | -0,1313 a -0,0250 | -33,64 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small | assignment | loss_per_source_10 | -0,0604 | -0,1125 a -0,0062 | -30,09 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small | cascade | loss_per_source_10 | -0,0021 | -0,0438 a +0,0250 | -27,42 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small | consensus | loss_per_source_10 | +0,2708 | +0,1812 a +0,3438 | -32,36 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small | dual_cosine | loss_per_source_10 | +0,0812 | +0,0687 a +0,1000 | -31,71 | `coverage_unproven` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small | e5-small-centered | loss_per_source_10 | -0,1062 | -0,1375 a -0,0687 | -8,11 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small | paraphrase-minilm | loss_per_source_10 | +0,1708 | +0,0562 a +0,2625 | -2,04 | `coverage_unproven` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small | paraphrase-minilm-centered | loss_per_source_10 | +0,0750 | -0,0125 a +0,2063 | -1,11 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small-centered | adaptive | loss_per_source_10 | +0,0271 | +0,0063 a +0,0437 | -25,53 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small-centered | assignment | loss_per_source_10 | +0,0458 | +0,0250 a +0,0625 | -21,98 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small-centered | cascade | loss_per_source_10 | +0,1042 | +0,0687 a +0,1500 | -19,31 | `coverage_unproven` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small-centered | consensus | loss_per_source_10 | +0,3771 | +0,3187 a +0,4562 | -24,25 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small-centered | dual_cosine | loss_per_source_10 | +0,1875 | +0,1688 a +0,2062 | -23,61 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small-centered | e5-small | loss_per_source_10 | +0,1062 | +0,0687 a +0,1375 | +8,11 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small-centered | paraphrase-minilm | loss_per_source_10 | +0,2771 | +0,1688 a +0,3312 | +6,07 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | e5-small-centered | paraphrase-minilm-centered | loss_per_source_10 | +0,1812 | +0,1250 a +0,2750 | +7,00 | `other_control_not_beaten` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm | adaptive | loss_per_source_10 | -0,2500 | -0,3250 a -0,1375 | -31,61 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm | assignment | loss_per_source_10 | -0,2312 | -0,3063 a -0,1187 | -28,05 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm | cascade | loss_per_source_10 | -0,1729 | -0,2375 a -0,1000 | -25,38 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm | consensus | loss_per_source_10 | +0,1000 | -0,0125 a +0,2875 | -30,32 | `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm | dual_cosine | loss_per_source_10 | -0,0896 | -0,1625 a +0,0187 | -29,68 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm | e5-small | loss_per_source_10 | -0,1708 | -0,2625 a -0,0562 | +2,04 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm | e5-small-centered | loss_per_source_10 | -0,2771 | -0,3312 a -0,1688 | -6,07 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm | paraphrase-minilm-centered | loss_per_source_10 | -0,0958 | -0,2062 a -0,0250 | +0,93 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm-centered | adaptive | loss_per_source_10 | -0,1542 | -0,2313 a -0,1125 | -32,53 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm-centered | assignment | loss_per_source_10 | -0,1354 | -0,2125 a -0,0938 | -28,98 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm-centered | cascade | loss_per_source_10 | -0,0771 | -0,1813 a +0,0250 | -26,31 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm-centered | consensus | loss_per_source_10 | +0,1958 | +0,0812 a +0,3125 | -31,25 | `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm-centered | dual_cosine | loss_per_source_10 | +0,0062 | -0,1063 a +0,0812 | -30,60 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm-centered | e5-small | loss_per_source_10 | -0,0750 | -0,2063 a +0,0125 | +1,11 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm-centered | e5-small-centered | loss_per_source_10 | -0,1812 | -0,2750 a -0,1250 | -7,00 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | fwupd, glib20, pulseaudio | paraphrase-minilm-centered | paraphrase-minilm | loss_per_source_10 | +0,0958 | +0,0250 a +0,2062 | -0,93 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | adaptive | assignment | loss_per_source_10 | +0,0320 | +0,0169 a +0,0435 | -0,91 | `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | adaptive | cascade | loss_per_source_10 | +0,2111 | -0,0217 a +0,4407 | -0,73 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | adaptive | consensus | loss_per_source_10 | +0,3260 | +0,1087 a +0,4407 | -0,74 | `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | adaptive | dual_cosine | loss_per_source_10 | +0,4341 | +0,2174 a +0,5595 | -0,13 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | adaptive | e5-small | loss_per_source_10 | +0,0934 | +0,0000 a +0,1786 | +16,04 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | adaptive | paraphrase-minilm | loss_per_source_10 | +0,5526 | +0,3898 a +0,8333 | +16,07 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | assignment | adaptive | loss_per_source_10 | -0,0320 | -0,0435 a -0,0169 | +0,91 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | assignment | cascade | loss_per_source_10 | +0,1790 | -0,0652 a +0,4237 | +0,17 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | assignment | consensus | loss_per_source_10 | +0,2939 | +0,0652 a +0,4237 | +0,17 | `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | assignment | dual_cosine | loss_per_source_10 | +0,4021 | +0,1739 a +0,5238 | +0,77 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | assignment | e5-small | loss_per_source_10 | +0,0614 | -0,0435 a +0,1429 | +16,95 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | assignment | paraphrase-minilm | loss_per_source_10 | +0,5206 | +0,3729 a +0,7976 | +16,97 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | consensus | adaptive | loss_per_source_10 | -0,3260 | -0,4407 a -0,1087 | +0,74 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | consensus | assignment | loss_per_source_10 | -0,2939 | -0,4237 a -0,0652 | -0,17 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | consensus | cascade | loss_per_source_10 | -0,1149 | -0,2143 a +0,0000 | +0,00 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | consensus | dual_cosine | loss_per_source_10 | +0,1081 | +0,0847 a +0,1310 | +0,60 | `coverage_unproven` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | consensus | e5-small | loss_per_source_10 | -0,2326 | -0,3390 a -0,1087 | +16,78 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | consensus | paraphrase-minilm | loss_per_source_10 | +0,2267 | -0,0508 a +0,4048 | +16,80 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | e5-small | adaptive | loss_per_source_10 | -0,0934 | -0,1786 a +0,0000 | -16,04 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | e5-small | assignment | loss_per_source_10 | -0,0614 | -0,1429 a +0,0435 | -16,95 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | e5-small | cascade | loss_per_source_10 | +0,1177 | -0,0217 a +0,3390 | -16,78 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | e5-small | consensus | loss_per_source_10 | +0,2326 | +0,1087 a +0,3390 | -16,78 | `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | e5-small | dual_cosine | loss_per_source_10 | +0,3407 | +0,2174 a +0,4237 | -16,17 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gettext-runtime, gnome-connections, keditbookmarks | e5-small | paraphrase-minilm | loss_per_source_10 | +0,4592 | +0,2881 a +0,6548 | +0,02 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | adaptive | assignment | loss_per_source_10 | -0,0271 | -0,1159 a +0,0189 | +2,64 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | adaptive | cascade | loss_per_source_10 | +0,6831 | +0,3016 a +0,8986 | +2,66 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | adaptive | consensus | loss_per_source_10 | +0,0237 | -0,1739 a +0,3016 | +0,87 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | adaptive | dual_cosine | loss_per_source_10 | +0,3083 | +0,0000 a +0,8116 | +2,28 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | adaptive | e5-small | loss_per_source_10 | +0,2916 | +0,1887 a +0,4638 | +17,93 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | adaptive | guarded | loss_per_source_10 | -0,0344 | -0,1509 a +0,0476 | +0,38 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | adaptive | paraphrase-minilm | loss_per_source_10 | +0,5475 | +0,3175 a +0,9855 | +17,16 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | assignment | adaptive | loss_per_source_10 | +0,0271 | -0,0189 a +0,1159 | -2,64 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | assignment | cascade | loss_per_source_10 | +0,7101 | +0,2857 a +1,0145 | +0,02 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | assignment | consensus | loss_per_source_10 | +0,0508 | -0,0755 a +0,2857 | -1,77 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | assignment | dual_cosine | loss_per_source_10 | +0,3353 | -0,0159 a +0,9275 | -0,36 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | assignment | e5-small | loss_per_source_10 | +0,3186 | +0,1698 a +0,5797 | +15,28 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | assignment | guarded | loss_per_source_10 | -0,0074 | -0,1698 a +0,1159 | -2,26 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | assignment | paraphrase-minilm | loss_per_source_10 | +0,5746 | +0,3016 a +1,1014 | +14,52 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | consensus | adaptive | loss_per_source_10 | -0,0237 | -0,3016 a +0,1739 | -0,87 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | consensus | assignment | loss_per_source_10 | -0,0508 | -0,2857 a +0,0755 | +1,77 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | consensus | cascade | loss_per_source_10 | +0,6594 | +0,0000 a +1,0725 | +1,79 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | consensus | dual_cosine | loss_per_source_10 | +0,2846 | -0,3016 a +0,9855 | +1,41 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | consensus | e5-small | loss_per_source_10 | +0,2679 | -0,0794 a +0,6377 | +17,06 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | consensus | guarded | loss_per_source_10 | -0,0581 | -0,2540 a +0,1739 | -0,49 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | consensus | paraphrase-minilm | loss_per_source_10 | +0,5238 | +0,0159 a +1,1594 | +16,29 | `coverage_unproven` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | dual_cosine | adaptive | loss_per_source_10 | -0,3083 | -0,8116 a +0,0000 | -2,28 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | dual_cosine | assignment | loss_per_source_10 | -0,3353 | -0,9275 a +0,0159 | +0,36 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | dual_cosine | cascade | loss_per_source_10 | +0,3748 | +0,0870 a +0,7358 | +0,38 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | dual_cosine | consensus | loss_per_source_10 | -0,2846 | -0,9855 a +0,3016 | -1,41 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | dual_cosine | e5-small | loss_per_source_10 | -0,0167 | -0,3478 a +0,2222 | +15,65 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | dual_cosine | guarded | loss_per_source_10 | -0,3427 | -0,8116 a +0,0476 | -1,90 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-bluetooth-3.0, kconfigwidgets6, sed | dual_cosine | paraphrase-minilm | loss_per_source_10 | +0,2393 | +0,1739 a +0,3175 | +14,88 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | adaptive | assignment | loss_per_source_10 | -0,0014 | -0,0588 a +0,0545 | -0,71 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | adaptive | cascade | loss_per_source_10 | +0,1876 | -0,0179 a +0,4545 | +0,83 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | adaptive | consensus | loss_per_source_10 | +0,3399 | +0,2437 a +0,4545 | +0,22 | `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | adaptive | dual_cosine | loss_per_source_10 | +0,3003 | +0,0000 a +0,6909 | +0,24 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | adaptive | e5-small | loss_per_source_10 | +0,1536 | +0,0536 a +0,2437 | +17,99 | `coverage_unproven`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | adaptive | paraphrase-minilm | loss_per_source_10 | +0,2620 | +0,0179 a +0,6000 | +17,18 | `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | assignment | adaptive | loss_per_source_10 | +0,0014 | -0,0545 a +0,0588 | +0,71 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | assignment | cascade | loss_per_source_10 | +0,1890 | -0,0179 a +0,4000 | +1,54 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | assignment | consensus | loss_per_source_10 | +0,3413 | +0,3025 a +0,4000 | +0,93 | `other_control_not_beaten` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | assignment | dual_cosine | loss_per_source_10 | +0,3018 | +0,0000 a +0,6364 | +0,95 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | assignment | e5-small | loss_per_source_10 | +0,1551 | +0,0536 a +0,3025 | +18,70 | `coverage_unproven` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | assignment | paraphrase-minilm | loss_per_source_10 | +0,2634 | +0,0179 a +0,5455 | +17,89 | `coverage_unproven` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | cascade | adaptive | loss_per_source_10 | -0,1876 | -0,4545 a +0,0179 | -0,83 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | cascade | assignment | loss_per_source_10 | -0,1890 | -0,4000 a +0,0179 | -1,54 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | cascade | consensus | loss_per_source_10 | +0,1523 | +0,0000 a +0,3393 | -0,60 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | cascade | dual_cosine | loss_per_source_10 | +0,1128 | +0,0179 a +0,2364 | -0,59 | `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | cascade | e5-small | loss_per_source_10 | -0,0339 | -0,2909 a +0,1176 | +17,16 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | cascade | paraphrase-minilm | loss_per_source_10 | +0,0744 | +0,0357 a +0,1455 | +16,35 | `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | consensus | adaptive | loss_per_source_10 | -0,3399 | -0,4545 a -0,2437 | -0,22 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | consensus | assignment | loss_per_source_10 | -0,3413 | -0,4000 a -0,3025 | -0,93 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | consensus | cascade | loss_per_source_10 | -0,1523 | -0,3393 a +0,0000 | +0,60 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | consensus | dual_cosine | loss_per_source_10 | -0,0396 | -0,3214 a +0,2364 | +0,01 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | consensus | e5-small | loss_per_source_10 | -0,1863 | -0,2909 a +0,0000 | +17,77 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | consensus | paraphrase-minilm | loss_per_source_10 | -0,0779 | -0,3036 a +0,1455 | +16,95 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | dual_cosine | adaptive | loss_per_source_10 | -0,3003 | -0,6909 a +0,0000 | -0,24 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | dual_cosine | assignment | loss_per_source_10 | -0,3018 | -0,6364 a +0,0000 | -0,95 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | dual_cosine | cascade | loss_per_source_10 | -0,1128 | -0,2364 a -0,0179 | +0,59 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | dual_cosine | consensus | loss_per_source_10 | +0,0396 | -0,2364 a +0,3214 | -0,01 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | dual_cosine | e5-small | loss_per_source_10 | -0,1467 | -0,5273 a +0,0536 | +17,76 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | dual_cosine | paraphrase-minilm | loss_per_source_10 | -0,0384 | -0,0909 a +0,0179 | +16,94 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | e5-small | adaptive | loss_per_source_10 | -0,1536 | -0,2437 a -0,0536 | -17,99 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | e5-small | assignment | loss_per_source_10 | -0,1551 | -0,3025 a -0,0536 | -18,70 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | e5-small | cascade | loss_per_source_10 | +0,0339 | -0,1176 a +0,2909 | -17,16 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | e5-small | consensus | loss_per_source_10 | +0,1863 | +0,0000 a +0,2909 | -17,77 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | e5-small | dual_cosine | loss_per_source_10 | +0,1467 | -0,0536 a +0,5273 | -17,76 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | e5-small | paraphrase-minilm | loss_per_source_10 | +0,1083 | -0,0756 a +0,4364 | -0,81 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | paraphrase-minilm | adaptive | loss_per_source_10 | -0,2620 | -0,6000 a -0,0179 | -17,18 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | paraphrase-minilm | assignment | loss_per_source_10 | -0,2634 | -0,5455 a -0,0179 | -17,89 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | paraphrase-minilm | cascade | loss_per_source_10 | -0,0744 | -0,1455 a -0,0357 | -16,35 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | paraphrase-minilm | consensus | loss_per_source_10 | +0,0779 | -0,1455 a +0,3036 | -16,95 | `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | paraphrase-minilm | dual_cosine | loss_per_source_10 | +0,0384 | -0,0179 a +0,0909 | -16,94 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | gnome-clocks, grep, kdialog | paraphrase-minilm | e5-small | loss_per_source_10 | -0,1083 | -0,4364 a +0,0756 | +0,81 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | adaptive | assignment | loss_per_source_10 | -0,0167 | -0,0562 a +0,0062 | -0,55 | `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | adaptive | cascade | loss_per_source_10 | +0,0438 | -0,0063 a +0,1438 | +0,03 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | adaptive | consensus | loss_per_source_10 | +0,2833 | +0,2188 a +0,3250 | +0,14 | `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | adaptive | dual_cosine | loss_per_source_10 | +0,0896 | +0,0188 a +0,2313 | -0,00 | `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | adaptive | e5-small | loss_per_source_10 | +0,1521 | +0,1375 a +0,1750 | +24,19 | `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | adaptive | e5-small-centered | loss_per_source_10 | -0,0229 | -0,1375 a +0,0688 | +23,84 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | adaptive | paraphrase-minilm | loss_per_source_10 | +0,1354 | +0,0375 a +0,3125 | +24,07 | `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | adaptive | paraphrase-minilm-centered | loss_per_source_10 | +0,0708 | -0,0250 a +0,2000 | +23,61 | `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | assignment | adaptive | loss_per_source_10 | +0,0167 | -0,0062 a +0,0562 | +0,55 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | assignment | cascade | loss_per_source_10 | +0,0604 | -0,0125 a +0,2000 | +0,57 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | assignment | consensus | loss_per_source_10 | +0,3000 | +0,2750 a +0,3187 | +0,69 | `other_control_not_beaten` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | assignment | dual_cosine | loss_per_source_10 | +0,1063 | +0,0125 a +0,2875 | +0,55 | `other_control_not_beaten` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | assignment | e5-small | loss_per_source_10 | +0,1687 | +0,1312 a +0,2000 | +24,74 | `other_control_not_beaten` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | assignment | e5-small-centered | loss_per_source_10 | -0,0063 | -0,0813 a +0,0688 | +24,39 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | assignment | paraphrase-minilm | loss_per_source_10 | +0,1521 | +0,0375 a +0,3687 | +24,62 | `other_control_not_beaten` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | assignment | paraphrase-minilm-centered | loss_per_source_10 | +0,0875 | -0,0250 a +0,2563 | +24,16 | `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | cascade | adaptive | loss_per_source_10 | -0,0438 | -0,1438 a +0,0063 | -0,03 | `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | cascade | assignment | loss_per_source_10 | -0,0604 | -0,2000 a +0,0125 | -0,57 | `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | cascade | consensus | loss_per_source_10 | +0,2396 | +0,0750 a +0,3312 | +0,11 | `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | cascade | dual_cosine | loss_per_source_10 | +0,0458 | +0,0250 a +0,0875 | -0,03 | `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | cascade | e5-small | loss_per_source_10 | +0,1083 | +0,0000 a +0,1812 | +24,16 | `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | cascade | e5-small-centered | loss_per_source_10 | -0,0667 | -0,2812 a +0,0750 | +23,81 | `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | cascade | paraphrase-minilm | loss_per_source_10 | +0,0917 | +0,0438 a +0,1687 | +24,04 | `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | cascade | paraphrase-minilm-centered | loss_per_source_10 | +0,0271 | -0,0187 a +0,0563 | +23,58 | `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | consensus | adaptive | loss_per_source_10 | -0,2833 | -0,3250 a -0,2188 | -0,14 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | consensus | assignment | loss_per_source_10 | -0,3000 | -0,3187 a -0,2750 | -0,69 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | consensus | cascade | loss_per_source_10 | -0,2396 | -0,3312 a -0,0750 | -0,11 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | consensus | dual_cosine | loss_per_source_10 | -0,1937 | -0,3062 a +0,0125 | -0,14 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | consensus | e5-small | loss_per_source_10 | -0,1313 | -0,1875 a -0,0750 | +24,05 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | consensus | e5-small-centered | loss_per_source_10 | -0,3062 | -0,3562 a -0,2375 | +23,70 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | consensus | paraphrase-minilm | loss_per_source_10 | -0,1479 | -0,2688 a +0,0938 | +23,93 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | consensus | paraphrase-minilm-centered | loss_per_source_10 | -0,2125 | -0,3313 a -0,0187 | +23,47 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | dual_cosine | adaptive | loss_per_source_10 | -0,0896 | -0,2313 a -0,0188 | +0,00 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | dual_cosine | assignment | loss_per_source_10 | -0,1063 | -0,2875 a -0,0125 | -0,55 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | dual_cosine | cascade | loss_per_source_10 | -0,0458 | -0,0875 a -0,0250 | +0,03 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | dual_cosine | consensus | loss_per_source_10 | +0,1937 | -0,0125 a +0,3062 | +0,14 | `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | dual_cosine | e5-small | loss_per_source_10 | +0,0625 | -0,0875 a +0,1562 | +24,19 | `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | dual_cosine | e5-small-centered | loss_per_source_10 | -0,1125 | -0,3688 a +0,0500 | +23,84 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | dual_cosine | paraphrase-minilm | loss_per_source_10 | +0,0458 | +0,0188 a +0,0812 | +24,07 | `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | dual_cosine | paraphrase-minilm-centered | loss_per_source_10 | -0,0187 | -0,0437 a +0,0187 | +23,61 | `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small | adaptive | loss_per_source_10 | -0,1521 | -0,1750 a -0,1375 | -24,19 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small | assignment | loss_per_source_10 | -0,1687 | -0,2000 a -0,1312 | -24,74 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small | cascade | loss_per_source_10 | -0,1083 | -0,1812 a +0,0000 | -24,16 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small | consensus | loss_per_source_10 | +0,1313 | +0,0750 a +0,1875 | -24,05 | `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small | dual_cosine | loss_per_source_10 | -0,0625 | -0,1562 a +0,0875 | -24,19 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small | e5-small-centered | loss_per_source_10 | -0,1750 | -0,2812 a -0,1062 | -0,35 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small | paraphrase-minilm | loss_per_source_10 | -0,0167 | -0,1375 a +0,1687 | -0,12 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small | paraphrase-minilm-centered | loss_per_source_10 | -0,0812 | -0,2000 a +0,0563 | -0,58 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small-centered | adaptive | loss_per_source_10 | +0,0229 | -0,0688 a +0,1375 | -23,84 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small-centered | assignment | loss_per_source_10 | +0,0063 | -0,0688 a +0,0813 | -24,39 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small-centered | cascade | loss_per_source_10 | +0,0667 | -0,0750 a +0,2812 | -23,81 | `coverage_unproven`, `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small-centered | consensus | loss_per_source_10 | +0,3062 | +0,2375 a +0,3562 | -23,70 | `other_control_not_beaten` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small-centered | dual_cosine | loss_per_source_10 | +0,1125 | -0,0500 a +0,3688 | -23,84 | `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small-centered | e5-small | loss_per_source_10 | +0,1750 | +0,1062 a +0,2812 | +0,35 | `other_control_not_beaten` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small-centered | paraphrase-minilm | loss_per_source_10 | +0,1583 | -0,0312 a +0,4500 | +0,23 | `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | e5-small-centered | paraphrase-minilm-centered | loss_per_source_10 | +0,0938 | -0,0938 a +0,3375 | -0,23 | `no_gain` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm | adaptive | loss_per_source_10 | -0,1354 | -0,3125 a -0,0375 | -24,07 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm | assignment | loss_per_source_10 | -0,1521 | -0,3687 a -0,0375 | -24,62 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm | cascade | loss_per_source_10 | -0,0917 | -0,1687 a -0,0438 | -24,04 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm | consensus | loss_per_source_10 | +0,1479 | -0,0938 a +0,2688 | -23,93 | `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm | dual_cosine | loss_per_source_10 | -0,0458 | -0,0812 a -0,0188 | -24,07 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm | e5-small | loss_per_source_10 | +0,0167 | -0,1687 a +0,1375 | +0,12 | `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm | e5-small-centered | loss_per_source_10 | -0,1583 | -0,4500 a +0,0312 | -0,23 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm | paraphrase-minilm-centered | loss_per_source_10 | -0,0646 | -0,1125 a -0,0188 | -0,46 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm-centered | adaptive | loss_per_source_10 | -0,0708 | -0,2000 a +0,0250 | -23,61 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm-centered | assignment | loss_per_source_10 | -0,0875 | -0,2563 a +0,0250 | -24,16 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm-centered | cascade | loss_per_source_10 | -0,0271 | -0,0563 a +0,0187 | -23,58 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm-centered | consensus | loss_per_source_10 | +0,2125 | +0,0187 a +0,3313 | -23,47 | `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm-centered | dual_cosine | loss_per_source_10 | +0,0187 | -0,0187 a +0,0437 | -23,61 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm-centered | e5-small | loss_per_source_10 | +0,0812 | -0,0563 a +0,2000 | +0,58 | `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm-centered | e5-small-centered | loss_per_source_10 | -0,0938 | -0,3375 a +0,0938 | +0,23 | `coverage_unproven`, `no_gain`, `precision` |
| `align` (en-pt) | grub, gweather-locations, system-config-printer | paraphrase-minilm-centered | paraphrase-minilm | loss_per_source_10 | +0,0646 | +0,0188 a +0,1125 | +0,46 | `coverage_unproven`, `precision` |
| `capacity_plan` (und) | capital, seoul | capacity_cost | local | loss_per_horizon_miss_5 | +0,0484 | +0,0000 a +0,0968 | +31,12 | `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | capacity_cost | phase | loss_per_horizon_miss_5 | +0,0825 | +0,0430 a +0,1220 | +0,30 | `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | capacity_cost | phase_peak | loss_per_horizon_miss_5 | +0,1362 | +0,1220 a +0,1505 | -0,31 | `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | capacity_cost | rolling | loss_per_horizon_miss_5 | +0,0484 | +0,0000 a +0,0968 | +31,11 | `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | local | capacity_cost | loss_per_horizon_miss_5 | -0,0484 | -0,0968 a +0,0000 | -31,12 | `coverage_unproven`, `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | local | phase | loss_per_horizon_miss_5 | +0,0341 | -0,0538 a +0,1220 | -30,82 | `coverage_unproven`, `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | local | phase_peak | loss_per_horizon_miss_5 | +0,0879 | +0,0538 a +0,1220 | -31,43 | `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | local | rolling | loss_per_horizon_miss_5 | +0,0000 | +0,0000 a +0,0000 | -0,01 | `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | phase | capacity_cost | loss_per_horizon_miss_5 | -0,0825 | -0,1220 a -0,0430 | -0,30 | `coverage_unproven`, `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | phase | local | loss_per_horizon_miss_5 | -0,0341 | -0,1220 a +0,0538 | +30,82 | `coverage_unproven`, `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | phase | phase_peak | loss_per_horizon_miss_5 | +0,0538 | +0,0000 a +0,1075 | -0,61 | `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | phase | rolling | loss_per_horizon_miss_5 | -0,0341 | -0,1220 a +0,0538 | +30,82 | `coverage_unproven`, `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | phase_peak | capacity_cost | loss_per_horizon_miss_5 | -0,1362 | -0,1505 a -0,1220 | +0,31 | `coverage_unproven`, `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | phase_peak | local | loss_per_horizon_miss_5 | -0,0879 | -0,1220 a -0,0538 | +31,43 | `coverage_unproven`, `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | phase_peak | phase | loss_per_horizon_miss_5 | -0,0538 | -0,1075 a +0,0000 | +0,61 | `coverage_unproven`, `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | phase_peak | rolling | loss_per_horizon_miss_5 | -0,0879 | -0,1220 a -0,0538 | +31,43 | `coverage_unproven`, `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | rolling | capacity_cost | loss_per_horizon_miss_5 | -0,0484 | -0,0968 a +0,0000 | -31,11 | `coverage_unproven`, `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | rolling | local | loss_per_horizon_miss_5 | +0,0000 | +0,0000 a +0,0000 | +0,01 | `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | rolling | phase | loss_per_horizon_miss_5 | +0,0341 | -0,0538 a +0,1220 | -30,82 | `coverage_unproven`, `no_gain`, `constant_not_beaten`, `single_alert_class` |
| `capacity_plan` (und) | capital, seoul | rolling | phase_peak | loss_per_horizon_miss_5 | +0,0879 | +0,0538 a +0,1220 | -31,43 | `constant_not_beaten`, `single_alert_class` |

### Transferência das candidaturas em revisão

Uma candidatura pode justificar revisão no cenário inicial e continuar sem prova para entradas alteradas. Verificamos por origem se superou as referências disponíveis e se manteve os critérios nas variantes associadas. Sem decisões, a precisão fica por medir. Os diagnósticos nunca contam como novas origens. Esta triagem não altera perfis.

| Candidatura | Origem | Referência | Variantes | Limites à transferência |
|---|---|---|---:|---|
| cascade | gnome-contacts | Superada | 1 | `stress_precision` |
| cascade | konsole | Superada | 1 | `stress_precision` |
| cascade | diffutils | Superada | 1 | — |

### Referências do avaliador

Das 259 medições que passaram individualmente, 155 superaram todas as referências disponíveis, 12 empataram ou perderam com pelo menos uma e 92 ficaram sem comparação conclusiva.

A [auditoria](results/promotion-review.json) confronta pontuações na mesma população, orçamento, métrica, direção, plano e avaliador. O canal e o motor podem diferir. As referências externas ao MCP não demonstram custo de execução equivalente nem contam como novas repetições ou critérios de promoção.

| Origem | Candidata | Referência | Métrica | Ganho |
|---|---|---|---|---:|
| capital | capacity_cost | single.seasonal_naive | loss_per_horizon_miss_5 | -0,0000 |
| capital | local | single.seasonal_naive | loss_per_horizon_miss_5 | -0,0968 |
| capital | phase | single.seasonal_naive | loss_per_horizon_miss_5 | -0,0430 |
| capital | phase_peak | single.last | loss_per_horizon_miss_5 | -0,0000 |
| capital | phase_peak | single.seasonal_naive | loss_per_horizon_miss_5 | -0,1505 |
| capital | rolling | single.seasonal_naive | loss_per_horizon_miss_5 | -0,0968 |
| diffutils | consensus | lexical | link_f1 | -0,1293 |
| findutils | consensus | lexical | link_f1 | -0,0294 |
| seoul | capacity_cost | single.seasonal_naive | loss_per_horizon_miss_5 | -0,1220 |
| seoul | local | single.seasonal_naive | loss_per_horizon_miss_5 | -0,1220 |
| seoul | phase | single.seasonal_naive | loss_per_horizon_miss_5 | -0,2439 |
| seoul | phase_peak | single.seasonal_naive | loss_per_horizon_miss_5 | -0,2439 |
| seoul | rolling | single.seasonal_naive | loss_per_horizon_miss_5 | -0,1220 |

### Controlos constantes para alertas

Cada falso alarme custa uma unidade e cada omissão custa cinco. A revisão exige que o custo seja inferior ao das duas decisões constantes em cada origem, com e sem excessos observados. Estes controlos foram acrescentados depois da prova e só podem excluir candidaturas. Não contam como repetições. A precisão individual pode ser elevada mesmo quando não há semanas ou intervalos sem excesso.

| Origem | Método | Excessos / casos | Falsos alarmes | Omissões | Sensibilidade | Especificidade | Custo | Sempre | Nunca | Bloqueios adicionais |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| capital | capacity_cost | 92/93 | 1 | 2 | 0,9783 | 0,0000 | 11 | 1 | 460 | constant_not_beaten |
| capital | local | 92/93 | 0 | 4 | 0,9565 | 1,0000 | 20 | 1 | 460 | constant_not_beaten |
| capital | phase | 92/93 | 0 | 3 | 0,9674 | 1,0000 | 15 | 1 | 460 | constant_not_beaten |
| capital | phase_peak | 92/93 | 0 | 5 | 0,9457 | 1,0000 | 25 | 1 | 460 | constant_not_beaten |
| capital | rolling | 92/93 | 0 | 4 | 0,9565 | 1,0000 | 20 | 1 | 460 | constant_not_beaten |
| seoul | capacity_cost | 41/41 | 0 | 2 | 0,9512 | — | 10 | 0 | 205 | single_alert_class, constant_not_beaten |
| seoul | local | 41/41 | 0 | 2 | 0,9512 | — | 10 | 0 | 205 | single_alert_class, constant_not_beaten |
| seoul | phase | 41/41 | 0 | 3 | 0,9268 | — | 15 | 0 | 205 | single_alert_class, constant_not_beaten |
| seoul | phase_peak | 41/41 | 0 | 3 | 0,9268 | — | 15 | 0 | 205 | single_alert_class, constant_not_beaten |
| seoul | rolling | 41/41 | 0 | 2 | 0,9512 | — | 10 | 0 | 205 | single_alert_class, constant_not_beaten |
| steel | capacity_alert | 11/1320 | 21 | 9 | 0,1818 | 0,9840 | 66 | 1309 | 55 | constant_not_beaten |
| steel | capacity_cost | 11/1320 | 9 | 10 | 0,0909 | 0,9931 | 59 | 1309 | 55 | constant_not_beaten |
| tetouan | capacity_alert | 875/3948 | 154 | 36 | 0,9589 | 0,9499 | 334 | 3073 | 4375 | — |
| tetouan | capacity_cost | 875/3948 | 80 | 60 | 0,9314 | 0,9740 | 380 | 3073 | 4375 | — |

### Diagnósticos das candidaturas em revisão

As perturbações repetem a mesma origem e configuração no mesmo plano. Estes resultados não contam como repetições independentes. A revisão deve considerar as falhas antes de delimitar qualquer utilização.

| Candidata | Origem | Precisão | Cobertura | Alertas |
|---|---|---:|---:|---|
| cascade | diffutils | 99,05% | 75,54% | — |
| cascade | gnome-contacts | 97,25% | 72,67% | precision |
| cascade | konsole | 96,74% | 68,97% | precision |

### Qualidade e custo na mesma população

Entre 168 grupos de avaliação direta com alternativas, 29 permitem comparar pelo menos duas configurações com auditoria individual completa e sem falhas de execução. Os motivos de exclusão constam de `resource_frontiers` no [relatório](results/promotion-review.json).

Um método fica de fora da fronteira se outro for pelo menos tão bom em pontuação, precisão, cobertura, seleção, tempo total, latência p95 e pico de memória e melhorar pelo menos uma dessas medidas. Os empates exatos mantêm-se. Estes custos são observações locais, por vezes de um único pedido. Pequenas diferenças podem resultar da carga da máquina. A fronteira descreve cada população e não altera as regras de promoção.

Os motivos de exclusão podem coincidir na mesma medição. O plano e o equipamento têm de estar identificados para permitir uma comparação reproduzível.

| Contrato | Grupos comparáveis / total | Medições excluídas / total | Sem plano independente | Ambiente incompleto | Sem custo | Sem auditoria | Precisão insuficiente ou ausente |
|---|---:|---:|---:|---:|---:|---:|---:|
| align | 27/47 | 161/314 | 0 | 12 | 0 | 83 | 94 |
| analyze_video | 0/1 | 2/2 | 0 | 2 | 0 | 2 | 0 |
| capacity_plan | 2/5 | 7/17 | 3 | 3 | 3 | 3 | 4 |
| detect_anomalies | 0/19 | 38/38 | 36 | 36 | 36 | 36 | 2 |
| forecast | 0/92 | 550/550 | 46 | 46 | 46 | 46 | 504 |
| rerank | 0/1 | 6/6 | 0 | 0 | 2 | 6 | 6 |
| transcribe | 0/3 | 6/6 | 2 | 2 | 0 | 6 | 0 |

| Contrato | Origem | Métrica | Na fronteira | Dominados |
|---|---|---|---|---|
| align | ark | loss_per_source_10 | assignment, cascade, consensus, e5-small | dual_cosine, paraphrase-minilm |
| align | coreutils | link_f1 | consensus, dual_cosine | — |
| align | cpio | loss_per_source_10 | adaptive, consensus, guarded | assignment, margin |
| align | diffutils | link_f1 | assignment, cascade, consensus, dual_cosine, e5-small | — |
| align | dpkg | loss_per_source_10 | cascade, e5-small, e5-small-centered, paraphrase-minilm, paraphrase-minilm-centered | adaptive, assignment, consensus, dual_cosine |
| align | findutils | link_f1 | cascade, dual_cosine, e5-small, paraphrase-minilm | consensus |
| align | fwupd | loss_per_source_10 | e5-small, e5-small-centered | adaptive, assignment, cascade, consensus, dual_cosine |
| align | glib20 | loss_per_source_10 | assignment, cascade, e5-small, e5-small-centered, paraphrase-minilm, paraphrase-minilm-centered | adaptive, consensus, dual_cosine |
| align | gnome-calculator | loss_per_source_10 | assignment, cascade, e5-small, paraphrase-minilm | consensus, dual_cosine |
| align | gnome-clocks | loss_per_source_10 | assignment, consensus | — |
| align | gnome-connections | loss_per_source_10 | adaptive, e5-small | assignment, consensus |
| align | gnome-contacts | link_f1 | assignment, cascade, consensus, dual_cosine, e5-small, paraphrase-minilm | — |
| align | gnome-logs | link_f1 | consensus, e5-small | — |
| align | gnome-tweaks | loss_per_source_10 | assignment, margin | consensus |
| align | grep | loss_per_source_10 | adaptive, cascade, dual_cosine, e5-small, paraphrase-minilm | assignment, consensus |
| align | grub | loss_per_source_10 | adaptive, cascade, e5-small-centered, paraphrase-minilm, paraphrase-minilm-centered | assignment, consensus, dual_cosine, e5-small |
| align | gweather-locations | loss_per_source_10 | cascade, consensus, e5-small, e5-small-centered, paraphrase-minilm, paraphrase-minilm-centered | adaptive, assignment, dual_cosine |
| align | kdialog | loss_per_source_10 | adaptive | assignment, consensus |
| align | keditbookmarks | loss_per_source_10 | adaptive, consensus | assignment |
| align | konsole | link_f1 | assignment, cascade, consensus | — |
| align | ktextwidgets6 | loss_per_source_10 | adaptive | assignment, consensus, guarded, margin |
| align | pulseaudio | loss_per_source_10 | adaptive, assignment, consensus, e5-small, e5-small-centered, paraphrase-minilm-centered | — |
| align | remmina | loss_per_source_10 | assignment, e5-small, e5-small-centered, paraphrase-minilm, paraphrase-minilm-centered | adaptive, cascade, consensus, dual_cosine |
| align | rhythmbox | loss_per_source_10 | adaptive, assignment, cascade, dual_cosine, e5-small, e5-small-centered, paraphrase-minilm, paraphrase-minilm-centered | consensus |
| align | sed | loss_per_source_10 | adaptive, assignment, consensus, dual_cosine | — |
| align | system-config-printer | loss_per_source_10 | consensus, e5-small-centered | assignment |
| align | tar | loss_per_source_10 | assignment, cascade, consensus, e5-small, paraphrase-minilm | dual_cosine |
| capacity_plan | capital | loss_per_horizon_miss_5 | capacity_cost, local, phase, rolling | phase_peak |
| capacity_plan | seoul | loss_per_horizon_miss_5 | local | capacity_cost, phase, phase_peak, rolling |

### Erro de previsão e recursos

Comparamos o erro, seleção, duração total, p95 e memória dentro de cada prova e frequência. MAE usa a unidade original e sMAPE usa pontos percentuais. A duração inclui a previsão e o cálculo da folga no mesmo pedido. A precisão dos alertas é medida em separado. Estes resultados não permitem promoção.

| Origem | Frequência | Método | Métrica | Erro | Total (s) | p95 (ms) | Pico (MiB) | Na fronteira |
|---|---|---|---|---:|---:|---:|---:|---|
| capital | diária | capacity_cost | MAE | 939,94 | 28,99 | 369,61 | 63,24 | não |
| capital | diária | local | MAE | 833,44 | 7,47 | 105,06 | 63,24 | sim |
| capital | diária | phase | MAE | 848,80 | 28,78 | 351,33 | 63,24 | não |
| capital | diária | phase_peak | MAE | 1113,98 | 29,38 | 356,47 | 63,24 | não |
| capital | diária | rolling | MAE | 804,06 | 7,38 | 105,59 | 63,24 | sim |
| eu26_consumption | trimestral | fixed_pair | MAE | 502,57 | 1,66 | 115,95 | 61,21 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 747,52 | 1,70 | 130,16 | 61,21 | não |
| eu26_consumption | trimestral | phase | MAE | 436,22 | 3,08 | 230,22 | 61,21 | sim |
| eu26_consumption | trimestral | prequential | MAE | 494,17 | 3,50 | 285,65 | 61,21 | não |
| eu26_consumption | trimestral | rolling | MAE | 535,14 | 1,53 | 122,81 | 61,21 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 533,75 | 1,77 | 177,90 | 61,21 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 721,48 | 1,69 | 119,32 | 61,21 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 1238,80 | 1,70 | 141,31 | 60,79 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 1652,58 | 1,65 | 114,64 | 60,79 | não |
| eu26_consumption | trimestral | phase | MAE | 1419,72 | 2,98 | 230,88 | 60,79 | não |
| eu26_consumption | trimestral | prequential | MAE | 1459,68 | 3,33 | 255,02 | 60,79 | não |
| eu26_consumption | trimestral | rolling | MAE | 1442,39 | 1,45 | 112,30 | 60,79 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 1673,90 | 1,73 | 121,58 | 60,79 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 1612,68 | 1,73 | 129,14 | 60,79 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 133,74 | 1,65 | 136,62 | 61,14 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 176,81 | 1,77 | 174,75 | 61,14 | não |
| eu26_consumption | trimestral | phase | MAE | 161,53 | 3,01 | 213,76 | 60,95 | sim |
| eu26_consumption | trimestral | prequential | MAE | 189,51 | 3,48 | 290,67 | 60,95 | não |
| eu26_consumption | trimestral | rolling | MAE | 157,04 | 1,52 | 128,91 | 61,14 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 167,35 | 1,72 | 136,36 | 60,95 | sim |
| eu26_consumption | trimestral | seasonal_single | MAE | 207,60 | 1,73 | 152,07 | 60,95 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 956,48 | 1,74 | 128,51 | 61,16 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 1146,91 | 1,67 | 124,49 | 61,16 | não |
| eu26_consumption | trimestral | phase | MAE | 949,67 | 2,90 | 216,36 | 61,16 | sim |
| eu26_consumption | trimestral | prequential | MAE | 1077,51 | 3,39 | 240,24 | 61,16 | não |
| eu26_consumption | trimestral | rolling | MAE | 1050,83 | 1,43 | 109,80 | 61,16 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 1204,24 | 1,61 | 111,82 | 61,16 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 1273,71 | 1,70 | 131,66 | 61,16 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 10173,35 | 1,64 | 117,78 | 61,03 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 13690,92 | 1,68 | 117,51 | 61,03 | não |
| eu26_consumption | trimestral | phase | MAE | 11220,59 | 3,10 | 215,67 | 61,03 | não |
| eu26_consumption | trimestral | prequential | MAE | 12430,55 | 3,59 | 284,88 | 61,03 | não |
| eu26_consumption | trimestral | rolling | MAE | 11721,34 | 1,50 | 113,29 | 61,03 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 13584,91 | 1,72 | 123,20 | 61,03 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 14301,81 | 1,67 | 121,06 | 61,03 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 879,17 | 1,72 | 137,94 | 61,08 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 1051,57 | 1,72 | 122,81 | 61,08 | sim |
| eu26_consumption | trimestral | phase | MAE | 888,74 | 3,04 | 235,26 | 61,08 | não |
| eu26_consumption | trimestral | prequential | MAE | 1307,14 | 3,35 | 241,92 | 61,08 | não |
| eu26_consumption | trimestral | rolling | MAE | 1301,89 | 1,53 | 115,43 | 61,08 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 1042,21 | 1,72 | 138,23 | 61,08 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 1051,57 | 1,76 | 144,30 | 61,08 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 162,34 | 1,69 | 121,21 | 61,54 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 189,65 | 1,68 | 152,98 | 61,54 | não |
| eu26_consumption | trimestral | phase | MAE | 160,50 | 3,00 | 225,20 | 61,54 | não |
| eu26_consumption | trimestral | prequential | MAE | 156,34 | 3,26 | 239,06 | 61,54 | sim |
| eu26_consumption | trimestral | rolling | MAE | 186,11 | 1,42 | 120,68 | 61,54 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 160,00 | 1,72 | 121,41 | 61,54 | sim |
| eu26_consumption | trimestral | seasonal_single | MAE | 200,03 | 1,66 | 131,24 | 61,54 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 700,06 | 1,73 | 118,96 | 61,37 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 731,26 | 1,70 | 132,09 | 61,37 | sim |
| eu26_consumption | trimestral | phase | MAE | 724,32 | 3,21 | 224,58 | 61,37 | não |
| eu26_consumption | trimestral | prequential | MAE | 767,31 | 3,38 | 251,88 | 61,37 | não |
| eu26_consumption | trimestral | rolling | MAE | 850,58 | 1,41 | 113,72 | 61,37 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 828,60 | 1,71 | 123,69 | 61,37 | sim |
| eu26_consumption | trimestral | seasonal_single | MAE | 836,09 | 1,76 | 139,25 | 61,37 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 6962,40 | 1,65 | 110,37 | 61,23 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 10315,87 | 1,68 | 136,06 | 61,23 | não |
| eu26_consumption | trimestral | phase | MAE | 9137,66 | 3,06 | 244,04 | 61,23 | não |
| eu26_consumption | trimestral | prequential | MAE | 8349,85 | 3,38 | 232,44 | 61,23 | não |
| eu26_consumption | trimestral | rolling | MAE | 7329,64 | 1,59 | 130,40 | 61,23 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 9409,68 | 1,73 | 151,97 | 61,23 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 10338,46 | 1,67 | 168,95 | 61,23 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 1057,17 | 1,79 | 150,19 | 60,35 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 1338,07 | 1,67 | 127,39 | 60,35 | não |
| eu26_consumption | trimestral | phase | MAE | 1207,94 | 3,09 | 222,64 | 60,35 | não |
| eu26_consumption | trimestral | prequential | MAE | 1324,76 | 3,60 | 315,67 | 60,35 | não |
| eu26_consumption | trimestral | rolling | MAE | 1330,67 | 1,51 | 110,72 | 60,35 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 1390,88 | 1,71 | 129,81 | 60,35 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 1484,32 | 1,66 | 122,13 | 60,35 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 1248,18 | 1,68 | 147,70 | 60,59 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 1894,88 | 1,70 | 145,10 | 60,59 | sim |
| eu26_consumption | trimestral | phase | MAE | 1206,87 | 3,05 | 215,73 | 60,59 | sim |
| eu26_consumption | trimestral | prequential | MAE | 1783,89 | 3,59 | 343,45 | 60,59 | não |
| eu26_consumption | trimestral | rolling | MAE | 2339,30 | 1,52 | 119,14 | 60,59 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 1883,63 | 1,75 | 123,76 | 60,59 | sim |
| eu26_consumption | trimestral | seasonal_single | MAE | 1894,88 | 1,77 | 161,42 | 60,59 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 1912,68 | 1,76 | 137,38 | 61,32 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 2495,82 | 1,74 | 140,31 | 61,32 | não |
| eu26_consumption | trimestral | phase | MAE | 2012,33 | 3,11 | 224,18 | 61,32 | não |
| eu26_consumption | trimestral | prequential | MAE | 2756,19 | 3,59 | 314,64 | 61,32 | não |
| eu26_consumption | trimestral | rolling | MAE | 2643,64 | 1,46 | 122,89 | 61,32 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 2382,36 | 1,67 | 131,90 | 61,32 | sim |
| eu26_consumption | trimestral | seasonal_single | MAE | 2754,38 | 1,67 | 121,37 | 61,32 | sim |
| eu26_consumption | trimestral | fixed_pair | MAE | 78,99 | 1,65 | 138,96 | 61,10 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 71,06 | 1,72 | 135,44 | 61,10 | não |
| eu26_consumption | trimestral | phase | MAE | 65,16 | 3,00 | 231,89 | 61,10 | sim |
| eu26_consumption | trimestral | prequential | MAE | 86,09 | 3,41 | 281,61 | 61,10 | não |
| eu26_consumption | trimestral | rolling | MAE | 120,89 | 1,54 | 124,59 | 61,10 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 72,85 | 1,76 | 152,62 | 61,10 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 71,06 | 1,69 | 129,39 | 61,10 | sim |
| eu26_consumption | trimestral | fixed_pair | MAE | 338,48 | 1,67 | 118,04 | 61,31 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 350,00 | 1,72 | 123,02 | 61,31 | não |
| eu26_consumption | trimestral | phase | MAE | 301,06 | 2,86 | 211,27 | 61,31 | sim |
| eu26_consumption | trimestral | prequential | MAE | 395,16 | 3,42 | 261,39 | 61,31 | não |
| eu26_consumption | trimestral | rolling | MAE | 423,35 | 1,41 | 108,40 | 61,31 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 385,10 | 1,70 | 125,37 | 61,31 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 420,90 | 1,69 | 128,20 | 61,31 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 937,61 | 1,69 | 121,27 | 61,09 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 1054,01 | 1,69 | 129,42 | 61,09 | não |
| eu26_consumption | trimestral | phase | MAE | 1213,70 | 3,22 | 294,59 | 61,09 | não |
| eu26_consumption | trimestral | prequential | MAE | 1509,62 | 3,32 | 310,49 | 61,09 | não |
| eu26_consumption | trimestral | rolling | MAE | 1440,92 | 1,46 | 111,02 | 61,09 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 1061,92 | 1,84 | 171,21 | 61,09 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 1232,58 | 1,72 | 135,25 | 61,09 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 249,25 | 1,70 | 125,65 | 61,09 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 265,94 | 1,77 | 134,21 | 60,90 | não |
| eu26_consumption | trimestral | phase | MAE | 267,57 | 3,03 | 258,64 | 60,90 | não |
| eu26_consumption | trimestral | prequential | MAE | 293,94 | 3,51 | 291,51 | 60,90 | não |
| eu26_consumption | trimestral | rolling | MAE | 374,48 | 1,56 | 126,79 | 61,09 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 256,53 | 1,85 | 169,39 | 60,90 | sim |
| eu26_consumption | trimestral | seasonal_single | MAE | 265,94 | 1,75 | 134,12 | 60,90 | sim |
| eu26_consumption | trimestral | fixed_pair | MAE | 1552,09 | 1,65 | 121,67 | 61,37 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 2268,48 | 1,68 | 129,99 | 61,37 | não |
| eu26_consumption | trimestral | phase | MAE | 1942,18 | 2,93 | 210,10 | 61,37 | não |
| eu26_consumption | trimestral | prequential | MAE | 1779,34 | 3,35 | 240,82 | 61,37 | não |
| eu26_consumption | trimestral | rolling | MAE | 1753,68 | 1,40 | 108,49 | 61,37 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 2082,87 | 1,66 | 128,46 | 61,37 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 2377,56 | 1,73 | 130,72 | 61,37 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 587,49 | 1,69 | 155,33 | 61,35 | não |
| eu26_consumption | trimestral | fixed_single | MAE | 572,49 | 1,70 | 136,99 | 61,35 | não |
| eu26_consumption | trimestral | phase | MAE | 553,33 | 2,97 | 259,38 | 61,35 | sim |
| eu26_consumption | trimestral | prequential | MAE | 585,41 | 3,45 | 287,50 | 61,35 | não |
| eu26_consumption | trimestral | rolling | MAE | 685,42 | 1,44 | 121,72 | 61,35 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 572,49 | 1,73 | 151,16 | 61,35 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 572,49 | 1,63 | 111,88 | 61,35 | sim |
| eu26_consumption | trimestral | fixed_pair | MAE | 2296,02 | 1,74 | 181,63 | 60,29 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 2777,11 | 1,81 | 131,92 | 60,29 | não |
| eu26_consumption | trimestral | phase | MAE | 2527,21 | 3,09 | 234,25 | 60,29 | não |
| eu26_consumption | trimestral | prequential | MAE | 3046,12 | 3,53 | 288,52 | 60,29 | não |
| eu26_consumption | trimestral | rolling | MAE | 2745,49 | 1,53 | 116,15 | 60,29 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 3024,27 | 1,63 | 122,53 | 60,29 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 3200,65 | 1,64 | 141,19 | 60,29 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 5576,00 | 1,74 | 144,78 | 60,90 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 9040,57 | 1,70 | 129,02 | 60,90 | não |
| eu26_consumption | trimestral | phase | MAE | 5537,93 | 3,04 | 232,04 | 60,90 | sim |
| eu26_consumption | trimestral | prequential | MAE | 6340,15 | 3,44 | 250,69 | 60,90 | não |
| eu26_consumption | trimestral | rolling | MAE | 7636,67 | 1,53 | 121,41 | 60,90 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 8026,62 | 1,80 | 136,38 | 60,90 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 9790,72 | 1,74 | 146,24 | 60,90 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 326,43 | 2,00 | 153,47 | 62,38 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 390,99 | 1,98 | 164,60 | 62,38 | não |
| eu26_consumption | trimestral | phase | MAE | 328,32 | 3,74 | 299,90 | 60,80 | sim |
| eu26_consumption | trimestral | prequential | MAE | 339,43 | 4,06 | 339,72 | 60,80 | não |
| eu26_consumption | trimestral | rolling | MAE | 396,55 | 1,79 | 140,24 | 62,38 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 360,60 | 3,95 | 2061,01 | 60,80 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 390,99 | 1,92 | 134,11 | 60,80 | sim |
| eu26_consumption | trimestral | fixed_pair | MAE | 172,60 | 1,72 | 134,74 | 61,36 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 244,39 | 1,73 | 133,01 | 61,36 | não |
| eu26_consumption | trimestral | phase | MAE | 194,82 | 3,18 | 278,08 | 61,36 | não |
| eu26_consumption | trimestral | prequential | MAE | 234,09 | 3,67 | 276,83 | 61,36 | não |
| eu26_consumption | trimestral | rolling | MAE | 197,29 | 1,52 | 120,60 | 61,36 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 234,72 | 1,73 | 137,85 | 61,36 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 266,91 | 1,72 | 134,07 | 61,36 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 102,39 | 1,67 | 121,91 | 61,35 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 122,98 | 1,61 | 120,79 | 61,35 | sim |
| eu26_consumption | trimestral | phase | MAE | 106,41 | 3,12 | 214,39 | 61,35 | não |
| eu26_consumption | trimestral | prequential | MAE | 110,69 | 3,41 | 268,28 | 61,35 | não |
| eu26_consumption | trimestral | rolling | MAE | 130,62 | 1,55 | 118,74 | 61,35 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 122,90 | 1,70 | 136,90 | 61,35 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 121,47 | 1,64 | 121,44 | 61,35 | sim |
| eu26_consumption | trimestral | fixed_pair | MAE | 229,84 | 1,79 | 146,66 | 60,74 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 274,46 | 1,73 | 133,33 | 60,74 | sim |
| eu26_consumption | trimestral | phase | MAE | 243,46 | 2,89 | 218,35 | 60,74 | não |
| eu26_consumption | trimestral | prequential | MAE | 325,52 | 3,51 | 276,95 | 60,74 | não |
| eu26_consumption | trimestral | rolling | MAE | 280,18 | 1,44 | 141,82 | 60,74 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 281,47 | 1,71 | 121,40 | 60,74 | sim |
| eu26_consumption | trimestral | seasonal_single | MAE | 292,14 | 1,71 | 143,92 | 60,74 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 5612,09 | 1,68 | 112,15 | 61,08 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 8335,75 | 1,75 | 140,82 | 61,08 | não |
| eu26_consumption | trimestral | phase | MAE | 7672,15 | 3,12 | 247,46 | 61,08 | não |
| eu26_consumption | trimestral | prequential | MAE | 7345,35 | 3,19 | 248,60 | 61,08 | não |
| eu26_consumption | trimestral | rolling | MAE | 6231,60 | 1,48 | 132,06 | 61,08 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 8628,97 | 1,78 | 145,90 | 61,08 | não |
| eu26_consumption | trimestral | seasonal_single | MAE | 8711,56 | 1,72 | 129,81 | 61,08 | não |
| eu26_consumption | trimestral | fixed_pair | MAE | 243,96 | 1,95 | 166,79 | 62,27 | sim |
| eu26_consumption | trimestral | fixed_single | MAE | 294,27 | 1,89 | 163,16 | 62,27 | não |
| eu26_consumption | trimestral | phase | MAE | 222,07 | 3,74 | 317,72 | 60,39 | sim |
| eu26_consumption | trimestral | prequential | MAE | 305,43 | 4,17 | 317,42 | 60,39 | sim |
| eu26_consumption | trimestral | rolling | MAE | 291,79 | 1,77 | 133,88 | 62,27 | sim |
| eu26_consumption | trimestral | seasonal_pair | MAE | 328,42 | 1,99 | 142,83 | 60,39 | sim |
| eu26_consumption | trimestral | seasonal_single | MAE | 322,93 | 1,98 | 155,96 | 60,39 | sim |
| eu26_labour | mensal | fixed_pair | MAE | 19,31 | 1,68 | 119,16 | 60,75 | sim |
| eu26_labour | mensal | fixed_single | MAE | 20,45 | 1,67 | 122,15 | 60,75 | sim |
| eu26_labour | mensal | phase | MAE | 20,22 | 2,96 | 227,22 | 60,75 | não |
| eu26_labour | mensal | prequential | MAE | 21,79 | 3,95 | 307,32 | 60,75 | não |
| eu26_labour | mensal | rolling | MAE | 22,24 | 1,54 | 110,86 | 60,75 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 19,17 | 1,76 | 125,05 | 60,75 | sim |
| eu26_labour | mensal | seasonal_single | MAE | 21,72 | 1,69 | 125,63 | 60,75 | não |
| eu26_labour | mensal | fixed_pair | MAE | 1,10 | 1,65 | 116,40 | 61,09 | não |
| eu26_labour | mensal | fixed_single | MAE | 1,32 | 1,65 | 111,83 | 61,09 | não |
| eu26_labour | mensal | phase | MAE | 0,97 | 2,86 | 206,16 | 61,09 | sim |
| eu26_labour | mensal | prequential | MAE | 0,98 | 3,93 | 300,36 | 61,09 | não |
| eu26_labour | mensal | rolling | MAE | 1,09 | 1,39 | 107,01 | 61,09 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 1,00 | 1,66 | 113,95 | 61,09 | sim |
| eu26_labour | mensal | seasonal_single | MAE | 0,98 | 1,65 | 119,55 | 61,09 | sim |
| eu26_labour | mensal | fixed_pair | MAE | 49,06 | 1,70 | 130,40 | 60,54 | não |
| eu26_labour | mensal | fixed_single | MAE | 36,77 | 1,71 | 114,61 | 60,54 | não |
| eu26_labour | mensal | phase | MAE | 35,34 | 2,88 | 209,09 | 60,54 | não |
| eu26_labour | mensal | prequential | MAE | 36,32 | 3,86 | 267,06 | 60,54 | não |
| eu26_labour | mensal | rolling | MAE | 43,03 | 1,37 | 113,75 | 60,54 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 31,94 | 1,68 | 115,90 | 60,54 | sim |
| eu26_labour | mensal | seasonal_single | MAE | 36,77 | 1,61 | 111,18 | 60,54 | sim |
| eu26_labour | mensal | fixed_pair | MAE | 16,40 | 2,01 | 167,40 | 62,52 | não |
| eu26_labour | mensal | fixed_single | MAE | 20,48 | 2,06 | 178,27 | 62,52 | não |
| eu26_labour | mensal | phase | MAE | 16,92 | 3,67 | 299,73 | 60,83 | sim |
| eu26_labour | mensal | prequential | MAE | 18,13 | 6,79 | 2219,50 | 60,83 | não |
| eu26_labour | mensal | rolling | MAE | 17,65 | 1,81 | 135,94 | 62,52 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 15,27 | 2,01 | 164,78 | 62,52 | sim |
| eu26_labour | mensal | seasonal_single | MAE | 20,57 | 2,08 | 162,75 | 62,52 | não |
| eu26_labour | mensal | fixed_pair | MAE | 15,60 | 2,00 | 164,96 | 63,21 | sim |
| eu26_labour | mensal | fixed_single | MAE | 18,86 | 2,04 | 154,48 | 63,21 | não |
| eu26_labour | mensal | phase | MAE | 18,08 | 3,70 | 290,07 | 61,34 | sim |
| eu26_labour | mensal | prequential | MAE | 19,59 | 4,73 | 376,56 | 63,21 | não |
| eu26_labour | mensal | rolling | MAE | 18,65 | 1,81 | 133,83 | 63,21 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 16,74 | 1,98 | 152,85 | 63,21 | sim |
| eu26_labour | mensal | seasonal_single | MAE | 17,89 | 2,05 | 159,64 | 63,21 | não |
| eu26_labour | mensal | fixed_pair | MAE | 11,08 | 1,95 | 152,23 | 62,88 | sim |
| eu26_labour | mensal | fixed_single | MAE | 12,85 | 1,94 | 154,03 | 62,88 | sim |
| eu26_labour | mensal | phase | MAE | 10,81 | 3,69 | 276,07 | 61,19 | sim |
| eu26_labour | mensal | prequential | MAE | 11,87 | 4,83 | 387,24 | 61,19 | não |
| eu26_labour | mensal | rolling | MAE | 14,91 | 1,78 | 121,47 | 62,88 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 11,18 | 2,02 | 156,69 | 62,88 | não |
| eu26_labour | mensal | seasonal_single | MAE | 11,46 | 1,95 | 146,24 | 62,88 | sim |
| eu26_labour | mensal | fixed_pair | MAE | 3,36 | 1,97 | 138,23 | 63,15 | sim |
| eu26_labour | mensal | fixed_single | MAE | 3,91 | 2,00 | 143,45 | 63,15 | não |
| eu26_labour | mensal | phase | MAE | 3,92 | 3,57 | 280,01 | 61,27 | sim |
| eu26_labour | mensal | prequential | MAE | 3,82 | 4,69 | 361,18 | 61,27 | sim |
| eu26_labour | mensal | rolling | MAE | 3,59 | 1,73 | 130,96 | 63,15 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 3,20 | 2,05 | 143,76 | 63,15 | sim |
| eu26_labour | mensal | seasonal_single | MAE | 3,94 | 1,93 | 146,59 | 63,15 | não |
| eu26_labour | mensal | fixed_pair | MAE | 3,92 | 1,63 | 113,88 | 60,79 | sim |
| eu26_labour | mensal | fixed_single | MAE | 4,66 | 1,64 | 117,76 | 60,79 | não |
| eu26_labour | mensal | phase | MAE | 4,21 | 2,82 | 207,26 | 60,79 | não |
| eu26_labour | mensal | prequential | MAE | 3,85 | 3,88 | 272,29 | 60,79 | sim |
| eu26_labour | mensal | rolling | MAE | 4,70 | 1,34 | 107,11 | 60,79 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 4,87 | 1,68 | 123,33 | 60,79 | não |
| eu26_labour | mensal | seasonal_single | MAE | 4,64 | 1,64 | 114,17 | 60,79 | não |
| eu26_labour | mensal | fixed_pair | MAE | 25,68 | 2,06 | 156,06 | 63,06 | não |
| eu26_labour | mensal | fixed_single | MAE | 31,77 | 2,01 | 150,04 | 63,06 | não |
| eu26_labour | mensal | phase | MAE | 23,94 | 3,57 | 269,85 | 61,37 | sim |
| eu26_labour | mensal | prequential | MAE | 27,52 | 4,88 | 378,00 | 63,06 | não |
| eu26_labour | mensal | rolling | MAE | 24,88 | 1,77 | 140,76 | 63,06 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 24,73 | 1,98 | 151,09 | 63,06 | sim |
| eu26_labour | mensal | seasonal_single | MAE | 29,92 | 1,93 | 144,23 | 63,06 | não |
| eu26_labour | mensal | fixed_pair | MAE | 12,34 | 1,68 | 124,46 | 61,09 | não |
| eu26_labour | mensal | fixed_single | MAE | 16,16 | 1,76 | 140,75 | 61,09 | não |
| eu26_labour | mensal | phase | MAE | 11,52 | 5,34 | 2600,35 | 61,09 | não |
| eu26_labour | mensal | prequential | MAE | 12,57 | 4,04 | 333,04 | 61,09 | não |
| eu26_labour | mensal | rolling | MAE | 11,40 | 1,57 | 118,73 | 61,09 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 12,56 | 1,76 | 126,05 | 61,09 | não |
| eu26_labour | mensal | seasonal_single | MAE | 11,42 | 1,65 | 128,53 | 61,09 | não |
| eu26_labour | mensal | fixed_pair | MAE | 45,77 | 1,74 | 127,18 | 60,73 | não |
| eu26_labour | mensal | fixed_single | MAE | 56,79 | 1,71 | 127,70 | 60,73 | não |
| eu26_labour | mensal | phase | MAE | 45,67 | 3,07 | 225,05 | 60,73 | não |
| eu26_labour | mensal | prequential | MAE | 45,97 | 4,22 | 357,80 | 60,73 | não |
| eu26_labour | mensal | rolling | MAE | 42,85 | 1,53 | 122,05 | 60,73 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 46,64 | 1,77 | 121,18 | 60,73 | sim |
| eu26_labour | mensal | seasonal_single | MAE | 54,83 | 1,67 | 121,72 | 60,73 | sim |
| eu26_labour | mensal | fixed_pair | MAE | 11,52 | 1,68 | 121,59 | 61,34 | não |
| eu26_labour | mensal | fixed_single | MAE | 13,94 | 1,71 | 136,92 | 61,34 | não |
| eu26_labour | mensal | phase | MAE | 13,92 | 3,07 | 220,94 | 61,15 | sim |
| eu26_labour | mensal | prequential | MAE | 13,81 | 4,09 | 283,70 | 61,15 | sim |
| eu26_labour | mensal | rolling | MAE | 11,27 | 1,55 | 114,47 | 61,34 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 12,06 | 1,67 | 128,17 | 61,34 | não |
| eu26_labour | mensal | seasonal_single | MAE | 13,27 | 1,73 | 121,80 | 61,34 | não |
| eu26_labour | mensal | fixed_pair | MAE | 8,51 | 1,65 | 123,81 | 61,09 | sim |
| eu26_labour | mensal | fixed_single | MAE | 9,14 | 1,70 | 120,54 | 61,09 | sim |
| eu26_labour | mensal | phase | MAE | 8,56 | 3,12 | 232,68 | 61,09 | não |
| eu26_labour | mensal | prequential | MAE | 10,53 | 4,12 | 294,10 | 61,09 | não |
| eu26_labour | mensal | rolling | MAE | 11,99 | 1,58 | 114,75 | 61,09 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 9,62 | 1,66 | 122,25 | 61,09 | sim |
| eu26_labour | mensal | seasonal_single | MAE | 10,49 | 1,66 | 120,59 | 61,09 | sim |
| eu26_labour | mensal | fixed_pair | MAE | 14,62 | 1,69 | 132,95 | 61,00 | sim |
| eu26_labour | mensal | fixed_single | MAE | 16,74 | 1,74 | 124,09 | 61,00 | não |
| eu26_labour | mensal | phase | MAE | 14,66 | 3,10 | 229,98 | 61,00 | não |
| eu26_labour | mensal | prequential | MAE | 14,22 | 4,11 | 311,82 | 61,00 | sim |
| eu26_labour | mensal | rolling | MAE | 15,41 | 1,58 | 117,36 | 61,00 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 16,90 | 1,66 | 116,46 | 61,00 | sim |
| eu26_labour | mensal | seasonal_single | MAE | 16,90 | 1,72 | 122,33 | 61,00 | não |
| eu26_labour | mensal | fixed_pair | MAE | 13,66 | 2,00 | 173,43 | 63,10 | sim |
| eu26_labour | mensal | fixed_single | MAE | 17,02 | 1,95 | 153,00 | 63,10 | não |
| eu26_labour | mensal | phase | MAE | 14,39 | 3,72 | 296,45 | 61,23 | sim |
| eu26_labour | mensal | prequential | MAE | 12,85 | 4,85 | 368,10 | 63,10 | sim |
| eu26_labour | mensal | rolling | MAE | 14,56 | 1,83 | 143,15 | 63,10 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 13,67 | 1,99 | 157,05 | 63,10 | sim |
| eu26_labour | mensal | seasonal_single | MAE | 15,30 | 2,04 | 205,39 | 63,10 | não |
| eu26_labour | mensal | fixed_pair | MAE | 4,16 | 1,68 | 136,69 | 61,51 | não |
| eu26_labour | mensal | fixed_single | MAE | 5,25 | 1,60 | 122,05 | 61,51 | não |
| eu26_labour | mensal | phase | MAE | 3,92 | 2,80 | 209,38 | 61,51 | não |
| eu26_labour | mensal | prequential | MAE | 4,27 | 3,90 | 268,54 | 61,51 | não |
| eu26_labour | mensal | rolling | MAE | 3,83 | 1,38 | 110,97 | 61,51 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 4,31 | 1,64 | 112,34 | 61,51 | não |
| eu26_labour | mensal | seasonal_single | MAE | 4,27 | 1,65 | 115,24 | 61,51 | não |
| eu26_labour | mensal | fixed_pair | MAE | 48,65 | 1,58 | 113,06 | 60,92 | sim |
| eu26_labour | mensal | fixed_single | MAE | 55,29 | 1,65 | 110,62 | 60,92 | sim |
| eu26_labour | mensal | phase | MAE | 49,93 | 2,89 | 205,25 | 60,92 | não |
| eu26_labour | mensal | prequential | MAE | 52,35 | 3,76 | 279,75 | 60,92 | não |
| eu26_labour | mensal | rolling | MAE | 55,40 | 1,35 | 105,73 | 60,92 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 58,64 | 1,72 | 131,79 | 60,92 | não |
| eu26_labour | mensal | seasonal_single | MAE | 57,11 | 1,70 | 120,99 | 60,92 | não |
| eu26_labour | mensal | fixed_pair | MAE | 32,97 | 1,66 | 113,23 | 60,33 | não |
| eu26_labour | mensal | fixed_single | MAE | 43,29 | 1,66 | 112,59 | 60,33 | não |
| eu26_labour | mensal | phase | MAE | 34,16 | 2,85 | 208,48 | 60,33 | não |
| eu26_labour | mensal | prequential | MAE | 38,08 | 3,92 | 277,96 | 60,33 | não |
| eu26_labour | mensal | rolling | MAE | 30,06 | 1,34 | 107,97 | 60,33 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 33,06 | 1,61 | 111,69 | 60,33 | não |
| eu26_labour | mensal | seasonal_single | MAE | 39,51 | 1,55 | 115,32 | 60,33 | não |
| eu26_labour | mensal | fixed_pair | MAE | 175,14 | 1,68 | 116,60 | 61,44 | sim |
| eu26_labour | mensal | fixed_single | MAE | 210,84 | 1,76 | 122,70 | 61,44 | não |
| eu26_labour | mensal | phase | MAE | 185,04 | 3,16 | 237,26 | 61,44 | não |
| eu26_labour | mensal | prequential | MAE | 185,34 | 4,15 | 303,47 | 61,44 | não |
| eu26_labour | mensal | rolling | MAE | 191,16 | 1,49 | 115,76 | 61,44 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 188,92 | 1,71 | 123,03 | 61,44 | não |
| eu26_labour | mensal | seasonal_single | MAE | 176,10 | 1,70 | 122,80 | 61,44 | não |
| eu26_labour | mensal | fixed_pair | MAE | 130,32 | 1,73 | 136,88 | 60,90 | não |
| eu26_labour | mensal | fixed_single | MAE | 154,29 | 1,71 | 114,63 | 60,90 | sim |
| eu26_labour | mensal | phase | MAE | 122,23 | 3,13 | 235,59 | 60,90 | sim |
| eu26_labour | mensal | prequential | MAE | 128,91 | 4,30 | 346,53 | 60,90 | não |
| eu26_labour | mensal | rolling | MAE | 126,48 | 1,59 | 117,76 | 60,90 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 159,98 | 1,78 | 163,65 | 60,90 | não |
| eu26_labour | mensal | seasonal_single | MAE | 150,78 | 1,73 | 136,54 | 60,90 | não |
| eu26_labour | mensal | fixed_pair | MAE | 7,25 | 1,34 | 105,29 | 60,23 | sim |
| eu26_labour | mensal | fixed_single | MAE | 8,59 | 1,51 | 141,53 | 60,23 | não |
| eu26_labour | mensal | phase | MAE | 8,14 | 2,45 | 172,90 | 60,23 | não |
| eu26_labour | mensal | prequential | MAE | 7,30 | 3,29 | 222,93 | 60,23 | não |
| eu26_labour | mensal | rolling | MAE | 8,71 | 1,19 | 84,16 | 60,23 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 8,85 | 1,47 | 105,55 | 60,23 | não |
| eu26_labour | mensal | seasonal_single | MAE | 9,23 | 1,48 | 124,76 | 60,23 | não |
| eu26_labour | mensal | fixed_pair | MAE | 1,29 | 1,70 | 115,98 | 60,90 | sim |
| eu26_labour | mensal | fixed_single | MAE | 1,54 | 1,61 | 111,19 | 60,90 | não |
| eu26_labour | mensal | phase | MAE | 1,51 | 3,01 | 223,16 | 60,90 | não |
| eu26_labour | mensal | prequential | MAE | 1,65 | 3,87 | 267,22 | 60,90 | não |
| eu26_labour | mensal | rolling | MAE | 1,49 | 1,40 | 107,21 | 60,90 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 1,83 | 1,65 | 115,70 | 60,90 | não |
| eu26_labour | mensal | seasonal_single | MAE | 1,71 | 1,64 | 115,28 | 60,90 | não |
| eu26_labour | mensal | fixed_pair | MAE | 19,44 | 1,59 | 109,75 | 60,52 | sim |
| eu26_labour | mensal | fixed_single | MAE | 21,05 | 1,68 | 113,25 | 60,52 | não |
| eu26_labour | mensal | phase | MAE | 20,26 | 2,96 | 227,08 | 60,52 | não |
| eu26_labour | mensal | prequential | MAE | 25,65 | 3,96 | 305,38 | 60,52 | não |
| eu26_labour | mensal | rolling | MAE | 25,27 | 1,45 | 109,83 | 60,52 | sim |
| eu26_labour | mensal | seasonal_pair | MAE | 21,67 | 1,66 | 110,43 | 60,52 | não |
| eu26_labour | mensal | seasonal_single | MAE | 23,11 | 1,66 | 110,77 | 60,52 | não |
| eu26_milk | mensal | fixed_pair | MAE | 35,11 | 1,69 | 114,12 | 61,18 | sim |
| eu26_milk | mensal | fixed_single | MAE | 48,97 | 1,77 | 164,34 | 61,18 | não |
| eu26_milk | mensal | phase | MAE | 36,19 | 3,14 | 228,60 | 61,18 | não |
| eu26_milk | mensal | prequential | MAE | 36,22 | 4,25 | 308,33 | 61,18 | não |
| eu26_milk | mensal | rolling | MAE | 51,01 | 1,50 | 125,22 | 61,18 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 40,01 | 1,85 | 177,74 | 61,18 | não |
| eu26_milk | mensal | seasonal_single | MAE | 40,68 | 1,72 | 159,95 | 61,18 | não |
| eu26_milk | mensal | fixed_pair | MAE | 3,15 | 1,74 | 120,63 | 61,22 | sim |
| eu26_milk | mensal | fixed_single | MAE | 3,31 | 1,72 | 135,64 | 61,22 | sim |
| eu26_milk | mensal | phase | MAE | 3,05 | 2,93 | 223,21 | 61,22 | sim |
| eu26_milk | mensal | prequential | MAE | 3,46 | 4,32 | 335,13 | 61,22 | não |
| eu26_milk | mensal | rolling | MAE | 3,40 | 1,47 | 117,15 | 61,22 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 4,57 | 1,79 | 156,93 | 61,22 | não |
| eu26_milk | mensal | seasonal_single | MAE | 4,68 | 1,75 | 121,28 | 61,22 | não |
| eu26_milk | mensal | fixed_pair | MAE | 1,26 | 1,78 | 129,49 | 61,06 | sim |
| eu26_milk | mensal | fixed_single | MAE | 0,84 | 1,72 | 133,54 | 61,06 | sim |
| eu26_milk | mensal | phase | MAE | 0,93 | 3,27 | 242,35 | 61,06 | não |
| eu26_milk | mensal | prequential | MAE | 0,88 | 4,32 | 334,79 | 61,06 | não |
| eu26_milk | mensal | rolling | MAE | 1,31 | 1,55 | 122,29 | 61,06 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 0,79 | 1,82 | 138,14 | 61,06 | sim |
| eu26_milk | mensal | seasonal_single | MAE | 0,84 | 1,79 | 127,35 | 61,06 | sim |
| eu26_milk | mensal | fixed_pair | MAE | 28,81 | 1,72 | 134,31 | 60,61 | sim |
| eu26_milk | mensal | fixed_single | MAE | 34,40 | 1,83 | 140,67 | 60,61 | não |
| eu26_milk | mensal | phase | MAE | 30,99 | 3,29 | 233,08 | 60,61 | não |
| eu26_milk | mensal | prequential | MAE | 33,98 | 4,24 | 328,34 | 60,61 | não |
| eu26_milk | mensal | rolling | MAE | 37,14 | 1,57 | 120,83 | 60,61 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 37,69 | 1,80 | 133,55 | 60,61 | não |
| eu26_milk | mensal | seasonal_single | MAE | 40,77 | 1,76 | 128,53 | 60,61 | não |
| eu26_milk | mensal | fixed_pair | MAE | 0,74 | 1,76 | 131,73 | 60,71 | sim |
| eu26_milk | mensal | fixed_single | MAE | 0,87 | 1,71 | 126,94 | 60,71 | sim |
| eu26_milk | mensal | phase | MAE | 0,79 | 3,17 | 240,27 | 60,71 | não |
| eu26_milk | mensal | prequential | MAE | 0,84 | 4,18 | 349,49 | 60,71 | não |
| eu26_milk | mensal | rolling | MAE | 1,00 | 1,66 | 126,52 | 60,71 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 0,89 | 1,70 | 141,56 | 60,71 | sim |
| eu26_milk | mensal | seasonal_single | MAE | 0,87 | 1,79 | 145,56 | 60,71 | não |
| eu26_milk | mensal | fixed_pair | MAE | 2,79 | 1,79 | 136,84 | 61,38 | sim |
| eu26_milk | mensal | fixed_single | MAE | 2,82 | 1,79 | 169,08 | 61,38 | não |
| eu26_milk | mensal | phase | MAE | 2,83 | 3,26 | 229,70 | 61,38 | não |
| eu26_milk | mensal | prequential | MAE | 2,77 | 4,10 | 310,05 | 61,38 | sim |
| eu26_milk | mensal | rolling | MAE | 2,97 | 1,55 | 111,92 | 61,38 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 3,04 | 1,76 | 135,21 | 61,38 | não |
| eu26_milk | mensal | seasonal_single | MAE | 2,97 | 1,83 | 137,34 | 61,38 | não |
| eu26_milk | mensal | fixed_pair | MAE | 35,13 | 1,77 | 130,59 | 60,88 | sim |
| eu26_milk | mensal | fixed_single | MAE | 41,03 | 1,70 | 131,20 | 60,88 | não |
| eu26_milk | mensal | phase | MAE | 34,68 | 3,18 | 238,05 | 60,88 | sim |
| eu26_milk | mensal | prequential | MAE | 39,71 | 4,22 | 337,14 | 60,88 | não |
| eu26_milk | mensal | rolling | MAE | 38,03 | 1,55 | 122,67 | 60,88 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 39,95 | 1,75 | 143,46 | 60,88 | não |
| eu26_milk | mensal | seasonal_single | MAE | 39,13 | 1,86 | 149,22 | 60,88 | não |
| eu26_milk | mensal | fixed_pair | MAE | 35,59 | 1,79 | 131,15 | 61,07 | sim |
| eu26_milk | mensal | fixed_single | MAE | 38,22 | 1,83 | 150,01 | 61,07 | não |
| eu26_milk | mensal | phase | MAE | 36,50 | 3,16 | 241,84 | 61,07 | não |
| eu26_milk | mensal | prequential | MAE | 37,73 | 4,23 | 324,12 | 61,07 | não |
| eu26_milk | mensal | rolling | MAE | 37,27 | 1,60 | 128,63 | 61,07 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 36,32 | 1,77 | 139,98 | 61,07 | sim |
| eu26_milk | mensal | seasonal_single | MAE | 39,03 | 1,76 | 140,21 | 61,07 | não |
| eu26_milk | mensal | fixed_pair | MAE | 6,12 | 1,75 | 138,19 | 61,10 | sim |
| eu26_milk | mensal | fixed_single | MAE | 6,93 | 1,77 | 152,65 | 61,10 | não |
| eu26_milk | mensal | phase | MAE | 6,94 | 3,10 | 238,67 | 61,10 | não |
| eu26_milk | mensal | prequential | MAE | 7,15 | 4,14 | 307,34 | 61,10 | não |
| eu26_milk | mensal | rolling | MAE | 8,29 | 1,52 | 123,55 | 61,10 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 6,12 | 1,77 | 132,13 | 61,10 | sim |
| eu26_milk | mensal | seasonal_single | MAE | 7,59 | 1,77 | 147,85 | 61,10 | não |
| eu26_milk | mensal | fixed_pair | MAE | 2,16 | 1,73 | 131,28 | 61,27 | não |
| eu26_milk | mensal | fixed_single | MAE | 3,14 | 1,76 | 168,89 | 61,27 | não |
| eu26_milk | mensal | phase | MAE | 2,04 | 3,20 | 250,88 | 61,27 | não |
| eu26_milk | mensal | prequential | MAE | 2,09 | 4,27 | 326,90 | 61,27 | não |
| eu26_milk | mensal | rolling | MAE | 1,84 | 1,60 | 108,57 | 61,27 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 2,29 | 1,76 | 143,75 | 61,27 | não |
| eu26_milk | mensal | seasonal_single | MAE | 2,06 | 1,75 | 151,26 | 61,27 | não |
| eu26_milk | mensal | fixed_pair | MAE | 4,02 | 1,83 | 134,14 | 61,58 | sim |
| eu26_milk | mensal | fixed_single | MAE | 4,50 | 1,84 | 147,36 | 61,58 | não |
| eu26_milk | mensal | phase | MAE | 4,28 | 3,24 | 250,03 | 61,58 | não |
| eu26_milk | mensal | prequential | MAE | 4,90 | 4,12 | 339,30 | 61,58 | não |
| eu26_milk | mensal | rolling | MAE | 4,86 | 1,67 | 132,12 | 61,58 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 4,14 | 1,76 | 127,22 | 61,58 | sim |
| eu26_milk | mensal | seasonal_single | MAE | 4,97 | 1,73 | 130,17 | 61,58 | sim |
| eu26_milk | mensal | fixed_pair | MAE | 9,30 | 1,73 | 128,54 | 60,91 | sim |
| eu26_milk | mensal | fixed_single | MAE | 10,53 | 1,78 | 141,82 | 60,91 | não |
| eu26_milk | mensal | phase | MAE | 9,52 | 3,08 | 225,59 | 60,91 | não |
| eu26_milk | mensal | prequential | MAE | 10,60 | 4,07 | 318,77 | 60,91 | não |
| eu26_milk | mensal | rolling | MAE | 11,58 | 1,54 | 109,51 | 60,91 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 10,21 | 1,74 | 145,93 | 60,91 | não |
| eu26_milk | mensal | seasonal_single | MAE | 11,56 | 1,78 | 131,71 | 60,91 | não |
| eu26_milk | mensal | fixed_pair | MAE | 9,56 | 1,72 | 118,46 | 61,10 | sim |
| eu26_milk | mensal | fixed_single | MAE | 8,12 | 1,74 | 152,09 | 61,10 | sim |
| eu26_milk | mensal | phase | MAE | 9,73 | 3,06 | 217,37 | 61,10 | não |
| eu26_milk | mensal | prequential | MAE | 12,44 | 4,11 | 313,49 | 61,10 | não |
| eu26_milk | mensal | rolling | MAE | 12,17 | 1,58 | 119,49 | 61,10 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 8,47 | 1,85 | 151,51 | 61,10 | não |
| eu26_milk | mensal | seasonal_single | MAE | 8,12 | 1,80 | 138,41 | 61,10 | sim |
| eu26_milk | mensal | fixed_pair | MAE | 18,80 | 1,81 | 136,73 | 60,66 | sim |
| eu26_milk | mensal | fixed_single | MAE | 26,50 | 1,79 | 130,69 | 60,66 | sim |
| eu26_milk | mensal | phase | MAE | 23,30 | 3,22 | 236,36 | 60,66 | não |
| eu26_milk | mensal | prequential | MAE | 22,29 | 4,39 | 333,97 | 60,66 | não |
| eu26_milk | mensal | rolling | MAE | 27,12 | 1,70 | 135,99 | 60,66 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 25,26 | 1,78 | 139,09 | 60,66 | não |
| eu26_milk | mensal | seasonal_single | MAE | 24,62 | 1,73 | 133,74 | 60,66 | sim |
| eu26_milk | mensal | fixed_pair | MAE | 5,32 | 1,76 | 135,27 | 61,09 | não |
| eu26_milk | mensal | fixed_single | MAE | 5,96 | 1,72 | 125,99 | 61,09 | não |
| eu26_milk | mensal | phase | MAE | 5,10 | 3,08 | 337,49 | 61,09 | não |
| eu26_milk | mensal | prequential | MAE | 5,70 | 4,21 | 308,12 | 61,09 | não |
| eu26_milk | mensal | rolling | MAE | 5,95 | 1,56 | 122,62 | 61,09 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 4,75 | 1,76 | 129,75 | 61,09 | sim |
| eu26_milk | mensal | seasonal_single | MAE | 5,80 | 1,76 | 138,32 | 61,09 | sim |
| eu26_milk | mensal | fixed_pair | MAE | 1,30 | 1,78 | 132,98 | 60,96 | não |
| eu26_milk | mensal | fixed_single | MAE | 0,93 | 1,79 | 128,59 | 60,96 | sim |
| eu26_milk | mensal | phase | MAE | 0,87 | 3,23 | 256,42 | 60,96 | sim |
| eu26_milk | mensal | prequential | MAE | 1,04 | 4,22 | 316,86 | 60,96 | não |
| eu26_milk | mensal | rolling | MAE | 1,19 | 1,51 | 109,62 | 60,96 | sim |
| eu26_milk | mensal | seasonal_pair | MAE | 0,96 | 1,78 | 131,72 | 60,96 | sim |
| eu26_milk | mensal | seasonal_single | MAE | 1,13 | 1,70 | 130,74 | 60,96 | sim |
| monash_tourism | trimestral | history_median | sMAPE | 48,54 | 29,49 | 107,39 | 68,17 | não |
| monash_tourism | trimestral | last | sMAPE | 37,56 | 29,42 | 106,54 | 68,17 | não |
| monash_tourism | trimestral | level_transfer | sMAPE | 13,90 | 29,41 | 106,51 | 68,17 | não |
| monash_tourism | trimestral | phase | sMAPE | 13,04 | 53,05 | 177,91 | 68,17 | sim |
| monash_tourism | trimestral | rolling | sMAPE | 13,30 | 25,69 | 86,94 | 68,17 | sim |
| monash_tourism | trimestral | seasonal_median | sMAPE | 17,29 | 29,25 | 106,16 | 68,17 | não |
| monash_tourism | trimestral | seasonal_naive | sMAPE | 14,86 | 29,34 | 106,31 | 68,17 | não |
| monash_tourism | trimestral | seasonal_pair | sMAPE | 14,19 | 30,20 | 106,59 | 68,17 | não |
| monash_tourism | trimestral | seasonal_single | sMAPE | 14,86 | 29,70 | 107,30 | 68,17 | não |
| monash_tourism | mensal | history_median | sMAPE | 51,57 | 24,53 | 104,31 | 66,73 | não |
| monash_tourism | mensal | last | sMAPE | 46,82 | 24,32 | 103,83 | 66,73 | não |
| monash_tourism | mensal | level_transfer | sMAPE | 22,00 | 24,42 | 104,43 | 66,73 | não |
| monash_tourism | mensal | phase | sMAPE | 17,83 | 44,18 | 171,67 | 66,73 | não |
| monash_tourism | mensal | rolling | sMAPE | 17,44 | 21,78 | 82,58 | 66,73 | sim |
| monash_tourism | mensal | seasonal_median | sMAPE | 20,98 | 24,45 | 104,35 | 66,73 | não |
| monash_tourism | mensal | seasonal_naive | sMAPE | 20,11 | 24,28 | 103,84 | 66,73 | não |
| monash_tourism | mensal | seasonal_pair | sMAPE | 18,78 | 24,90 | 104,72 | 66,73 | não |
| monash_tourism | mensal | seasonal_single | sMAPE | 20,00 | 24,70 | 104,87 | 66,73 | não |
| pt_consumption | trimestral | phase | MAE | 1179,51 | 4,87 | 355,25 | 60,25 | sim |
| pt_consumption | trimestral | prequential | MAE | 1313,89 | 5,18 | 430,05 | 60,25 | não |
| pt_consumption | trimestral | rolling | MAE | 1237,06 | 1,19 | 81,37 | 60,25 | sim |
| pt_consumption | trimestral | seasonal_pair | MAE | 1537,20 | 3,65 | 249,53 | 60,25 | não |
| pt_consumption | trimestral | seasonal_single | MAE | 1589,31 | 3,63 | 271,20 | 60,25 | não |
| pt_industry | mensal | phase | MAE | 4,13 | 16,29 | 325,96 | 62,88 | sim |
| pt_industry | mensal | prequential | MAE | 4,41 | 18,23 | 367,21 | 62,88 | não |
| pt_industry | mensal | rolling | MAE | 4,46 | 4,00 | 78,55 | 62,88 | sim |
| pt_labour | mensal | phase | MAE | 21,49 | 5,37 | 608,30 | 60,91 | não |
| pt_labour | mensal | prequential | MAE | 22,57 | 5,89 | 595,30 | 60,91 | não |
| pt_labour | mensal | rolling | MAE | 23,14 | 1,47 | 198,32 | 60,91 | sim |
| pt_labour | mensal | seasonal_pair | MAE | 21,18 | 3,89 | 413,39 | 60,91 | sim |
| pt_labour | mensal | seasonal_single | MAE | 25,94 | 4,23 | 571,52 | 60,91 | não |
| pt_milk | mensal | phase | MAE | 2,43 | 4,75 | 328,28 | 60,57 | não |
| pt_milk | mensal | prequential | MAE | 2,40 | 5,62 | 416,78 | 60,57 | não |
| pt_milk | mensal | rolling | MAE | 2,89 | 1,20 | 83,03 | 60,57 | sim |
| pt_milk | mensal | seasonal_pair | MAE | 2,34 | 3,59 | 251,11 | 60,57 | sim |
| pt_milk | mensal | seasonal_single | MAE | 3,11 | 3,58 | 238,80 | 60,57 | não |
| pt_tour | mensal | phase | MAE | 602829,99 | 15,48 | 293,01 | 63,11 | sim |
| pt_tour | mensal | prequential | MAE | 741074,87 | 17,93 | 355,33 | 63,11 | não |
| pt_tour | mensal | rolling | MAE | 928524,59 | 3,95 | 75,43 | 63,11 | sim |
| seoul | diária | capacity_cost | MAE | 7338,97 | 12,71 | 352,02 | 62,46 | não |
| seoul | diária | local | MAE | 6470,88 | 3,11 | 84,08 | 62,46 | sim |
| seoul | diária | phase | MAE | 6795,94 | 12,62 | 347,49 | 62,46 | não |
| seoul | diária | phase_peak | MAE | 8182,60 | 12,64 | 333,98 | 62,46 | não |
| seoul | diária | rolling | MAE | 6306,82 | 3,21 | 103,06 | 62,46 | sim |

### Provas de esforço ligadas à avaliação

Cada linha agrega ligações entre avaliações diretas e diagnósticos da mesma origem, universo, configuração, instalação e plano. A composição das listas pode mudar mesmo com o mesmo número de elegíveis. Cada precisão usa as decisões aceites da sua própria prova. A coluna de descidas conta passagens de pelo menos 98% para menos de 98%. As colunas seguintes identificam diagnósticos sem decisões aceites, sem contagens ou com falhas de execução. Uma recusa explícita pode ser o resultado correto.

Estas ligações não atribuem ganhos nem repetições independentes. Consultar os denominadores e alertas individuais em `stress_audit` no [relatório](results/promotion-review.json).

| Contrato | Idioma | Configuração | Ligações | Nº de elegíveis mudou | Descidas | Sem aceites | Sem contagens | Com falhas |
|---|---|---|---:|---:|---:|---:|---:|---:|
| align | en-pt | adaptive | 29 | 7 | 7 | 0 | 0 | 0 |
| align | en-pt | assignment | 35 | 7 | 9 | 0 | 0 | 0 |
| align | en-pt | cascade | 35 | 7 | 11 | 0 | 0 | 0 |
| align | en-pt | consensus | 35 | 7 | 6 | 0 | 0 | 0 |
| align | en-pt | dual_cosine | 35 | 7 | 5 | 0 | 0 | 0 |
| align | en-pt | e5-small | 35 | 7 | 8 | 0 | 0 | 0 |
| align | en-pt | e5-small-centered | 15 | 0 | 4 | 0 | 0 | 0 |
| align | en-pt | guarded | 8 | 7 | 0 | 6 | 0 | 0 |
| align | en-pt | margin | 5 | 4 | 0 | 3 | 0 | 0 |
| align | en-pt | paraphrase-minilm | 35 | 7 | 7 | 0 | 0 | 0 |
| align | en-pt | paraphrase-minilm-centered | 15 | 0 | 2 | 0 | 0 | 0 |
| compare | en | native | 4 | 0 | 1 | 0 | 0 | 0 |
| compare | pt | native | 4 | 0 | 1 | 0 | 0 | 0 |
| compare | und | native | 4 | 0 | 1 | 0 | 0 | 0 |
| forecast | und | phase | 7 | 0 | 0 | 7 | 0 | 0 |
| forecast | und | prequential | 7 | 0 | 0 | 7 | 0 | 0 |
| forecast | und | rolling | 7 | 0 | 0 | 7 | 0 | 0 |
| forecast | und | seasonal_pair | 7 | 0 | 0 | 7 | 0 | 0 |
| forecast | und | seasonal_single | 7 | 0 | 0 | 7 | 0 | 0 |

Reproduzir com `PYTHONPATH=src python benchmarks/readiness.py` depois de verificar o registo com `benchmarks/ledger.py --check`. Acrescentar `--csv` para obter a tabela por medição.
