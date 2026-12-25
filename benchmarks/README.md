# Model Pool MCP · Programa de provas externas

[Estado por desafio](status.md) · [27 desafios e fontes](v1/desafios.md) · [Protocolo de avaliação](v1/protocolo.md) · [Pesquisa original](../docs/benchmark-candidates.md)

A versão 1 fixa as missões, as divisões, os controlos e os critérios de medição. O identificador SHA-256 do [manifesto](v1/SHA256SUMS) é `55a4f72ced1fffc67cd7017a31a62ff429731f8ea7018b0a9d3ac7c3cde95db4`. Preservar a pasta `v1/` e acrescentar resultados fora dela. Uma nova revisão do programa recebe outra pasta. O [registo de acessos](access-060.md) separa inventários, aquisição e impedimentos.

## Estado em 19 de dezembro de 2026

O [plano da 0.6.0](../docs/implementation-060.md) acompanha a execução, os novos resultados de Q01 e Q02, o [registo de experiências](results/ledger.json), a [revisão dos candidatos](results/promotion-review.json) e o [inventário de R03](scifact-files.json). Os arquivos e as previsões individuais ficam em `artifacts/`.

O [mapa das nove famílias](readiness.md) cobre os 35 contratos por chamadas diretas ao MCP. O [CSV de medições](results/decision-coverage.csv) permite filtrar por idioma, domínio, dificuldade, origem e risco. Para comparar alternativas, consultar os [resultados emparelhados](readiness.md#comparações-no-mesmo-orçamento). Os ensaios complementares de [pesquisa de funções](results/api-search.json), [pesquisa visual](results/image-index.json), [faturação](results/invoice-currency.json) e [custo de alinhamento](results/link-cost-audit.json) mantêm a sua própria população e não alteram a divisão das 27 provas.

**Dezasseis provas de capacidade têm medições em dados externos, ainda parciais**, incluindo uma origem sintética de Q03. O [relatório de cooperação](cooperation.md) e o [relatório de qualificação](qualification-060.md) separam a avaliação dos componentes, as chamadas ao MCP e os resultados conjuntos com o avaliador. A qualificação integral das 24 provas continua aberta. As 26 operações distintas necessárias para experimentar as partes já suportadas passaram em `preview` por stdio. Essa verificação usa entradas mínimas, incluindo marcadores em vez de ficheiros multimédia. O teste de planeamento não mede qualidade.

| Ordem | Campanha | Estado e próxima ação |
|---|---|---|
| P01 | Contrato MCP | [4 de 4 cenários locais](results/stdio-051.json) passaram. Inicialização, descoberta, chamada válida e rejeição de esquema inválido. Adaptação própria, sem certificação oficial |
| Q01–Q07 | Previsão, anomalias e otimização | Q01, Q02 e [Q07 com as 4 800 instâncias elegíveis verificadas em duas fases](results/q07-stdio.json). [Q03 com 275 de 1 070 séries pontuadas](results/q03-coverage.json) e [custos reconciliados](results/q03-cost.json). [Q04 reconciliada](results/q04-reconcile.json) com [359 séries semanais](results/q04-weekly.json) e [4 227 diárias](results/q04-daily.json). [23 000 anuais](results/q04-yearly.json), [24 000 trimestrais](results/q04-quarterly.json) e [48 000 mensais](results/q04-monthly.json) também pontuadas. Q05 com [18 configurações](qualification-060.md#q05--gift-eval), [95 004 históricos com lacunas](results/q05-gaps.json) e [sete replicações identificadas](results/q05-overlap.json). [100 746 previsões nas replicações de Q05](results/q05-replication.json). Faltam o [acesso a Q06](access-060.md), restantes fontes de Q03 e robustez |
| D01–D03 | Documentos | [D01 medido](results/d01-read-page.json) nos 1 403 documentos com leitura nativa e recuperação por OCR. [OCR isolado pontuado](results/d01-ocr-delta.json). [Estrutura com 1 226 recuperações e 194 perdas](results/d01-structure-delta.json). [D02 depende de acesso](access-060.md). [D03 com 6 289 páginas processadas](results/d03-pages.json) e [1 091 perguntas](results/d03-rank.json). O BM25 venceu em F1 |
| M01–M05 | Fala, visão e vídeo | [M01 com 223 excertos e WER de 30,23%](results/m01-falar.json). [CORAA com quatro variantes e 326 excertos](results/m01-coraa.json). M02 com [F1 micro de 0,419 em 5 000 imagens](results/m02-detect.json). [M03 a M05 inventariados](media-files.json). M05 com [60 899 de 73 379 intervenções alinhadas](results/m05-clock.json) e [847 consultas pontuadas](results/m05-rank.json) e [935 excertos de áudio processados](results/m05-asr.json) |
| R01–R05 | Pesquisa e verificação | R01 aguarda condições de utilização. R03 com recuperação autónoma e prova com evidência fornecida. [R02 medido](results/r02-crossner.json) nos cinco domínios. [R04 e R05 inventariados](retrieval-files.json), com [180 consultas DLTrans medidas](results/r04-dl.json) e [221 de Contest](results/r04-contest.json) e [161 815 pesquisas lexicais em 18 configurações adicionais](results/r04-lexical.json) e [500 consultas CoSQA reordenadas](results/r04-cosqa.json) |
| C01–C04 | Problemas compostos | C01 fechado. [C02 em desenvolvimento](results/c02-dev.json). [C03 parcial, duas condições invalidadas por erro de unidade](results/c03-units.json). C04 aguarda licença |
| P02–P03 | Consumidor e ferramentas | [104 tarefas e 40 provas de ficheiros inventariadas](agent-files.json). Pendentes de consumidor autorizado e ambiente isolado |
| C01 · Pro V2 | Reserva final | Fechada. Não abrir os enunciados nem o arquivo antes de fixar o planeador final |

## Primeiro ensaio real · Q02

O servidor local processou por `analyze` a [série de latência EC2 do NAB](https://github.com/numenta/NAB/blob/ea702d75cc2258d9d7dd35ca8e5e2539d71f3140/data/realKnownCause/ec2_request_latency_system_failure.csv). Foram 288 observações de aquecimento e 3744 chamadas sequenciais. Cada pedido continha apenas o histórico da janela e o valor corrente. Não houve carregamentos de modelos nem chamadas de geração. O verificador comparou os alertas com as janelas anotadas depois de calcular o hash das previsões.

| Método | Incidentes detetados | Falsos alarmes | Falsos/dia | F1 local |
|---|---:|---:|---:|---:|
| MCP 0.5.0 · Tukey | 3/3 | 54 | 4,15 | 0,100 |
| Mediana e desvio absoluto mediano | 3/3 | 30 | 2,31 | 0,167 |

Ambos tiveram quatro alertas repetidos dentro das janelas e os mesmos atrasos até à primeira deteção de cada evento (10 min, 5 h 15 min e 2 h). O MCP gerou 24 falsos alarmes adicionais sem antecipar qualquer deteção. Um segundo cálculo com quantis e medianas em NumPy reproduziu o hash dos alertas e as contagens. É uma única série de desenvolvimento. A avaliação posterior das 23 séries independentes está no [relatório](cooperation.md).

O ensaio conservou as 11 marcas temporais repetidas e outros três intervalos irregulares, na ordem da fonte. Para calcular a taxa diária usou o tempo entre a primeira e a última observação avaliadas mais os cinco minutos nominais do último intervalo. O [relatório](results/q02-dev.json) inclui latências de ponta a ponta no cliente, memória máxima do processo filho e hash do avaliador.

## Reproduzir a partir da raiz do projeto

A primeira verificação usa só a biblioteca padrão. Os ensaios por stdio precisam do ambiente do projeto. Executar sem alterar o perfil da máquina.

```bash
.venv/bin/python benchmarks/check.py
PYTHONPATH="$PWD/src" .venv/bin/python -m unittest discover -s benchmarks
PYTHONPATH="$PWD/src" .venv/bin/python benchmarks/preflight.py
PYTHONPATH="$PWD/src" MODEL_POOL_HOME="$PWD/artifacts/store" .venv/bin/python benchmarks/preflight.py --shared
PYTHONPATH="$PWD/src" MODEL_POOL_HOME="$PWD/artifacts/store" .venv/bin/python benchmarks/nab_dev.py
```

O [diagnóstico stdio](preflight.py) usa as verificações originais de `check.py --stdio`. A primeira chamada usa uma pasta temporária vazia. A opção `--shared` usa o armazenamento indicado e mede também a disponibilidade nessa instalação. A política do lançador mantém-se em ambos os casos. Em caso de recusa de `stats`, procurar o código e a fase na última linha de stderr. Uma recusa `busy` é uma falha de admissão. O comando termina com erro sem repetir o pedido.

A última linha usa os três ficheiros locais de `artifacts/benchmarks/v1/Q02/`. Para reproduzir noutro ambiente, o [registo de dados](v1/q02.json) fornece o URL base e o caminho de cada entrada, o nome local e o SHA-256 esperado. Conservar a licença. Os comandos não descarregam dados. Os relatórios saem em JSON e os registos do servidor em stderr. Verificar os hashes e as contagens em cada reprodução. Latências e memória podem variar.

## Comparação de encoders de texto

`python -m benchmarks.embedding_candidates` compara os adaptadores E5 Small
e MiniLM com um checkpoint Qwen3 local. Executar na raiz do repositório com
`PYTHONPATH=src:.` e `OPENBLAS_NUM_THREADS=1`. Indicar o candidato em `--arm`,
a pasta do modelo em `--model`, os CSV Pirá em `--pira` e um caminho JSON
ainda livre em `--output`.

O ensaio reutiliza o leitor Pirá, a segmentação e as métricas de pesquisa.
As três execuções usam o mesmo subconjunto público e as mesmas janelas de
texto. O relatório regista as métricas por idioma, o digest do conjunto
comum, a taxa de codificação e o pico de RSS do processo. O vetor Qwen3
completo e a projeção de 384 dimensões são normalizados e avaliados
separadamente. O ensaio cobre encoding em CPU e ranking de origens em
memória. O tamanho real dos índices PostgreSQL, as perguntas sem resposta
e a transferência entre domínios requerem provas próprias.

No [resultado emparelhado Pirá](results/embedding-candidates-pira-v1.json),
os três encoders recuperaram a origem anotada nas primeiras quatro
posições das 28 consultas. O Qwen3 ficou em primeiro nas 28 consultas com
ambas as dimensões. E5 Small e MiniLM ficaram em primeiro em 25. Em lotes
de 16, o Qwen3 codificou 3,6 excertos/s com pico de 3,82 GiB de RSS. E5
codificou 114,4/s e MiniLM 125,1/s, ambos com cerca de 1,18 GiB. Os pesos
e as representações Qwen3 ficam na experiência. A comparação de contextos
mais longos fica para um ensaio com segmentação própria por modelo.
