# Plano de implementação da 0.6.0

A versão instalada continua a ser a **0.5.1 experimental**. A 0.6.0 está em desenvolvimento no código-fonte. A entrega exige demonstrar em dados independentes quando compensa acrescentar um especialista e quando a sua intervenção prejudica o resultado. O [roteiro até à 1.0](roadmap.md) mantém os marcos seguintes. O [protocolo v1](../benchmarks/v1/protocolo.md) permanece selado.

## Dez etapas e critérios de passagem

| Etapa | Implementação e prova exigida | Estado |
|---|---|---|
| 1 · Registo e qualificação | Reconstituir experiências por hash, detetar alterações, impedir promoção sem auditoria, custo, cobertura e repetição independente | 259 medições diretas passaram a auditoria individual. Uma candidatura chegou à revisão em 452 comparações. As 400 comparações por custo não acrescentaram candidaturas |
| 2 · Famílias | Associar a cada contrato uma família, distinguir papéis, revisões, dependências, idioma e representações | 35 contratos em 9 famílias. O catálogo ativo distingue modelos disponíveis e dependências em falta |
| 3 · Comparação | Comparar a mesma missão, população, ambiente e orçamento. Repetir por idioma e origem | Q01 e Q02 medidos. [Q03 a Q05, D01, R02 e R03 com medições](../benchmarks/qualification-060.md). R01 pendente |
| 4 · Seleção adaptativa | Aplicar exclusões, orçamento, idioma e qualidade, explicar cada exclusão, comparar a proposta com a decisão atual sem a alterar | A [pré-visualização da pesquisa](#prever-a-equipa-de-pesquisa-antes-de-executar) explica a ordem e as exclusões após reservar os passos obrigatórios. O [modo adaptativo](#seleção-por-custo-de-uma-ligação-falsa) usa o preço do erro. O [filtro opcional](#abstenção-em-alinhamentos-sem-apoio-suficiente) evitou os falsos pares em listas disjuntas e falhou os 98% em três listas com sobreposição parcial. A [margem entre concorrentes](../benchmarks/results/certainty.json) atingiu o limiar nas três aplicações seguintes e agravou o custo em duas. A [escolha por custo](#comparação-offline-por-custo-e-transferência) funciona na CLI. O [aviso de custo](#custo-dos-modelos-selecionados) soma os tempos disponíveis. O [teste de transferência](#estabilidade-da-escolha-entre-aplicações) verifica a escolha ao retirar cada origem. Faltam perfis qualificados por domínio e risco |
| 5 · Equipas | Comparar o menor método suficiente, individuais, maior admissível, equipa e equipa sem cada membro | Existem ablações de previsão. A [fusão de listas em desenvolvimento](../benchmarks/results/r03-fusion-dev.json) teve 561 acertos em 809 consultas contra 506 do E5. O novo modo cooperativo escolhe entre zero, um e dois codificadores. O reordenador habitual venceu os [controlos bilingues com a média dos cossenos](../benchmarks/results/dual-diagnostic.json) |
| 6 · Partilha | Reutilizar resultados do pedido, manter origens e impedir a mistura de espaços vetoriais | Rasto e reutilização no grafo. R03 separa índices por assinatura. Na [pesquisa em áudio](../benchmarks/results/shared-speech.json), a composição reduziu os carregamentos de 48 para 24 e conservou as localizações em 24 casos. Uma transcrição variou |
| 7 · Escalada | Medir aceitação direta, segunda opinião, recuperação e recusa sob orçamentos reduzidos | [Recuperação de fala em oito recusas](../benchmarks/results/speech-recovery-engine.json) dentro do motor. [Escalada, recuperação sem E5 e recusa lexical](../benchmarks/results/retrieval-diagnostic.json) medidas. O [alinhamento condicional](../benchmarks/results/cascade.json) melhorou F1 nas três aplicações novas. A [repetição](../benchmarks/results/assignment.json) passou nos três catálogos completos. Com faltas, só a atribuição global e o consenso mantiveram 98% em todas as origens |
| 8 · Conflitos e verificação | Recusar conflitos por resolver. Assegurar validação independente em cada decisão crítica aceite | Q07, prazos, estatísticas críticas, [contagens e pesquisas literais](../benchmarks/qualification-060.md#recontagem-independente-de-texto-simples) e diagnósticos de áudio. Falta aumentar a cobertura das decisões semânticas em português preservando as recusas |
| 9 · Ganho marginal e novos candidatos | Publicar acertos recuperados, erros introduzidos e comuns, custo por acerto, condições de uso e reversão | Q01 reconciliado. Retirar a tendência global ajudou em quatro frequências de Q04 e prejudicou o mensal. Naive2 venceu nos dados diários e trimestrais. Em R02, [preencher lacunas](../benchmarks/results/entity-validation.json) recuperou 24 frases e perdeu seis. A prioridade ao dicionário piorou o resultado global. MiniLM multilingue instalado para investigação. [Ganho conjunto no extraGLUE PT-PT](../benchmarks/results/extra-glue-pt.json) em desenvolvimento. Falta confirmação independente |
| 10 · Validação contínua | Repetir testes offline, com pesos e via stdio. Demonstrar os dois sentidos do efeito da cooperação, integridade da instalação e reversão | [685 testes com pesos](../benchmarks/results/reuse-traceaudit.json) e [1 000 testes de avaliação por perfil reduzido](../benchmarks/results/readme-traceaudit.json) passaram localmente com dependências reutilizadas. Os testes dos relatórios e de stdio integram a configuração de CI. [Instalação limpa e reversão da revisão atual](../benchmarks/results/offline-traceaudit.json) passaram sem rede externa. Sem promoção nem alteração da versão instalada |

Na [regressão quotidiana anterior à pesquisa cooperativa](../benchmarks/results/daily-060-preview.json), os 478 pedidos cumpriram o resultado esperado. Houve 378 respostas completas, 68 parciais e 32 pedidos de esclarecimento. Todos os 446 resultados completos ou parciais tiveram rasto. A seleção e a precisão foram de 100% nos 378 casos elegíveis, que representam 79,1% do conjunto. Não houve carregamentos de modelos nem geração. É uma regressão sobre o próprio projeto e os respetivos exemplos. O aumento do número de pedidos face à 0.5.1 resulta da alteração do inventário de ficheiros.

Na [regressão com pesquisa cooperativa](../benchmarks/results/daily-cooperative.json), passaram 505 de 505 pedidos. Houve 400 respostas completas (79,2%), 73 parciais e 32 pedidos de esclarecimento. Os 473 resultados tiveram rasto. A seleção e a precisão nos 400 elegíveis foram 100%, sem modelos ou geração. A [reversão do pacote com lotes de entidades](../benchmarks/results/offline-wheels-batches.json) e o [ensaio de um consumidor de leitura](../benchmarks/results/reading-rehearsal.json) antecipam as fases 6 e 7. As provas externas de generalização continuam abertas.

A [regressão com idioma de OCR explícito](../benchmarks/results/daily-ocr.json) cobriu 520 pedidos. Passaram os 520 com 412 completos, 76 parciais e 32 pedidos de esclarecimento. Todos os 488 resultados tiveram rasto. A seleção e a precisão ficaram em 100% nos 412 elegíveis (79,2% do total) sem modelos nem geração nesta regressão. O [teste de OCR por imagem](../tests/test_ocr_language.py) confirmou num exemplo separado que o idioma explícito mantém o texto entre perguntas PT/EN e pedidos estruturados. A medição original de D01 foi preservada.

A [regressão com históricos incompletos e dependências de áudio](../benchmarks/results/daily-history.json) passou nos 525 pedidos. Os 416 elegíveis (79,24%) tiveram seleção e precisão de 100%. Houve 77 respostas parciais e 32 pedidos de esclarecimento. Os 493 resultados completos ou parciais tiveram rasto, sem modelos nem geração. As execuções sobre novos conjuntos de ficheiros permanecem separadas. A cobertura declarada refere-se à população desta regressão.

A [regressão com cenários e agregação tabular](../benchmarks/results/daily-compound.json) passou nos 540 pedidos. Houve 428 respostas completas com seleção e precisão de 100%, 80 parciais e 32 esclarecimentos. Os 508 resultados tiveram rasto. A cobertura foi de 79,26%, sem modelos nem geração. A [verificação independente de agregados](../tests/test_table_summary.py) foi acrescentada depois deste ensaio.

A [regressão com revisão do custo acumulado](../benchmarks/results/daily-cost.json) manteve os 540 resultados esperados e a mesma cobertura.

## Como ler as provas

A [comparação do E5 centrado em três aplicações novas](../benchmarks/qualification-060.md#transferência-do-e5-centrado-em-três-aplicações) acrescentou 54 medições diretas e seis referências. As 30 medições com faltas usam os mesmos textos de partida e servem para diagnosticar falhas. As 72 comparações entre modelos usam as listas completas. Só o catálogo completo de impressoras cumpriu todos os critérios da hipótese principal. Mantemos a seleção atual.

O [registo](../benchmarks/results/ledger.json) referencia 6 448 medições agregadas. Foram 1 600 por `analyze`, 456 por `ask`, 469 de componentes, 2 364 em conjunto com o avaliador e 1 559 de referência. Os diagnósticos sintéticos locais e a análise posterior de fusão têm relatórios próprios. Nenhuma medição autoriza promoção. O módulo [qualification.py](../src/model_pool_mcp/qualification.py) calcula cobertura sobre elegíveis, elegibilidade sobre o universo e precisão sobre decisões aceites. Mantém valores desconhecidos em falta. F1, correlação e erro contínuo preservam a sua unidade. Os registos históricos sem auditoria completa, controlo do equipamento ou orçamento total identificado permanecem descritivos.

A revisão de pares exige populações e limites iguais dentro de cada comparação. A recomendação conservadora exige melhoria e cobertura preservada em pelo menos duas origens distintas. Um revisor tem ainda de confirmar independência real, ausência de sobreposição e adequação do controlo. Nenhum registo pode editar perfis ou fornecer instruções ao servidor. O modelo ativo só é admitido com o respetivo manifesto. Uma revisão diferente volta a experimental.

Em `capabilities`, consultar `families` para encontrar papéis. Um codificador e um reordenador podem trabalhar na mesma família. Cada um continua limitado ao respetivo contrato. Em `preview`, consultar `planning.graph[].comparison` para obter limites, exclusões, revisões, amostras e tempos observados. `shadow_provider` fica nulo sem observações qualificadas. A disponibilidade é revista dentro do bloqueio de execução. O resultado efetivo consta de `operations[].provenance`.

O cálculo de memória para vídeo acumula os modelos visuais simultâneos e a base do processo. O reconhecimento de fala começa após libertar os modelos de visão. Tanto o planeador como o executor usam a mesma regra. A leitura de uma página com OCR reserva espaço para o leitor do PDF.

O adaptador opcional `paraphrase-minilm` tem revisão e hashes fixos, usa 128 tokens no máximo e dispensa os prefixos assimétricos de E5. Os dois produzem vetores de dimensão 384 com identificadores de representação distintos. As [configurações do modelo](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/tree/e8f8c211226b894fcb81acc59f3b34ba3efd5f42) e os metadados dos três ficheiros foram verificados. Foram instalados e verificados 479 383 773 bytes no armazenamento privado do projeto em `artifacts/benchmarks/research-store`. O candidato só aparece com `MODEL_POOL_MINILM_RESEARCH=1` e está excluído do perfil `full`. A desativação é imediata ao retirar a variável da sessão e usar o armazenamento normal. Não é preciso apagar pesos. Manter a revisão para reproduzir o ensaio.

O comando local `qualification` lê um registo ou pares ordenados de controlo e candidato. Um ficheiro deve ter o SHA-256 do registo canónico como nome, seguido de `.json`. A CLI não escreve perfis. Valores nulos representam medições indisponíveis. Em Q07, por exemplo, a amostra por stdio inclui 48 decisões verificadas entre as 4 800 instâncias elegíveis. A precisão observada nessa amostra não demonstra a seleção automática do método em todas as instâncias.

## Decisões quantitativas

- **Q01** · [Repetição integral](../benchmarks/results/q01-rolling.json) com 71 clientes de desenvolvimento e 278 de avaliação. Ficaram de fora 21 sem calibração positiva. As 405 880 origens de avaliação deram F1 de 0,611 para `rolling` e 0,743 para `phase_peak`. A diferença de F1 teve intervalo emparelhado de 95% de 0,110 a 0,155, por reamostragem de clientes. A equipa corrigiu 18 062 decisões, introduziu 9 291 erros e partilhou 22 920 erros com o método habitual. O erro absoluto médio do pico baixou de 73,16 para 59,83 kW. Os falsos alarmes aumentaram de 5 333 para 10 849. As bandas publicadas cobriram 74,55% e 81,73% das observações. Comparar diretamente os dois extremos publicados pode mudar empates de arredondamento face à conta anterior por resíduos. A banda superior isolada deu F1 de 0,654 e 0,567. A repetição integral executou os componentes do motor. A prova por stdio continua limitada à primeira origem de cada cliente.
- **Q02** · [Nove cenários de custo](../benchmarks/results/q02-cost.json) nas mesmas séries, com preço unitário por alarme falso, preço por omissão e custo horário apenas nos acertos. O método online poupou 2 899 falsos alarmes e omitiu mais 9 incidentes. Com atraso a preço zero, o ponto de equilíbrio é 2 899 / 9 ≈ 322,1. Com uma omissão a valer 100 alarmes o saldo foi favorável em 1 999 unidades. A 500 foi desfavorável em 1 601 e o intervalo incluiu zero. O custo acumulado do atraso depende dos eventos detetados, pelo que deve ser lido com as omissões. Estes preços são cenários de sensibilidade. A escolha automática fica pendente de uma nova fonte.
- **Q03** · [Inventário](../benchmarks/tsb-files.json) dos 870 ficheiros univariados e 200 multivariados do [TSB-AD](https://github.com/thedatumorg/TSB-AD/tree/303dffbfc11612995b17b06633f8c9d0ea0e38e5/Datasets/File_List). As listas oficiais de afinação e avaliação completa particionam os arquivos sem omissões. Os 28 ficheiros NAB ficam separados por sobreposição potencial. A [tabela de licenças](https://thedatumorg.github.io/TSB-AD/) exige revisão por fonte. A primeira execução cobre os nove ficheiros sintéticos [MGAB](https://github.com/MarkusThill/MGAB), em CC0. Uma série é de afinação e oito de avaliação. A elegibilidade das restantes séries depende da fonte e do número de canais. O avaliador original de VUS-PR fica local, com versão e hash fixos.
- **R01** · A [ficha do ASSIN](https://huggingface.co/datasets/nilc-nlp/assin) indica licença desconhecida. Aguarda confirmação das condições da fonte original. O [Serafim de 100 M](https://huggingface.co/PORTULAN/serafim-100m-portuguese-pt-sentence-encoder) e o [MiniLM multilingue](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2) são candidatos do catálogo. O MiniLM foi adquirido para investigação. O Serafim continua por instalar. É preciso excluir contaminação por dados de treino e validar o formato, os prefixos e a normalização de cada representação.
- **R03** · [Inventário e limites](../benchmarks/scifact-files.json) dos arquivos [BEIR](https://github.com/beir-cellar/beir) e [SciFact](https://github.com/allenai/scifact/blob/master/LICENSE.md). O avaliador agrega os vetores devolvidos por MCP, constrói o índice e escolhe passagens para reordenação. O resultado é conjunto. A verificação autónoma usa BM25 sobre as frases de todos os resumos sem conhecer os documentos certos. A variante com evidência fornecida recebe o primeiro conjunto de frases anotadas por ordem de documento. As consultas comuns às duas provas não são réplicas independentes.

## Nova alternativa temporal

Em `detect_anomalies`, `inputs.anomaly_mode="temporal"` aceita matrizes ordenadas de 32 a 1 024 linhas e até 32 canais. O método estima a continuação de contextos semelhantes nos dois sentidos. Exclui referências sobrepostas ao contexto e ao ponto avaliado. Quando ambas as direções são observáveis, o erro tem de ser invulgar nas duas. O limiar de seis desvios robustos é heurístico. As primeiras e últimas posições têm um único sentido observável. Pontuação negativa assinala uma possível anomalia. Os índices de observação e de canal começam em zero. Este método usa futuro e só serve para análises retrospetivas.

O [diagnóstico de transições](../benchmarks/results/transition-diagnostic.json) permutou duas linhas em cada uma de seis sequências periódicas, conservando exatamente os valores. Em 24 chamadas por stdio, os dois métodos sinalizaram os 12 pontos alterados. O método temporal não sinalizou outros pontos. O Isolation Forest assinalou mais 1 492 nas séries alteradas e 1 504 nas séries intactas. É uma prova sintética com padrões repetidos. A nova alternativa precisa de validação noutra fonte antes de qualquer promoção. Os resultados originais de Q03 foram preservados.

## Reprodução local

A partir da raiz, é possível reconstruir o registo agregado e verificar a qualificação com os relatórios publicados no projeto. O primeiro comando de verificação compara o índice e confere os registos já presentes. Após a reconstrução, a opção `--directory` exige a presença de todos os registos no diretório indicado. Os resultados brutos, vetores, textos e registos individuais ficam excluídos do Git.

```bash
export MODEL_POOL_HOME="$PWD/artifacts/store"
PYTHONPATH="$PWD/src" .venv/bin/python benchmarks/ledger.py --check
PYTHONPATH="$PWD/src" .venv/bin/python benchmarks/ledger.py
PYTHONPATH="$PWD/src" .venv/bin/python benchmarks/ledger.py --check --directory artifacts/benchmarks/experiments
PYTHONPATH="$PWD/src" .venv/bin/python benchmarks/promotion_review.py
PYTHONPATH="$PWD/src" .venv/bin/python benchmarks/readiness.py
PYTHONPATH="$PWD/src" .venv/bin/python benchmarks/readiness.py --csv
.venv/bin/python benchmarks/localization_effect.py
PYTHONPATH="$PWD/src" .venv/bin/python -m model_pool_mcp.cli qualification artifacts/benchmarks/experiments/f6a1c42b687cda360ae164c77ee2194878fc3be04d5813925b004a500e730b7b.json
PYTHONPATH="$PWD/src" .venv/bin/python -m unittest discover -s benchmarks
```

Para repetir os ensaios seguintes, preparar os arquivos autorizados no diretório de cada desafio em `artifacts/benchmarks/v1/` e os pesos locais no perfil escolhido. A prova de filas usa o E5 no Linux, numa sessão sem rede externa. O argumento opcional `probe` verifica o arranque com uma janela curta.

```bash
PYTHONPATH="$PWD/src" MODEL_POOL_HOME="$PWD/artifacts/store" unshare --map-current-user --net .venv/bin/python benchmarks/mixed_queue.py
PYTHONPATH="$PWD/src" .venv/bin/python benchmarks/rolling_review.py
PYTHONPATH="$PWD/src" .venv/bin/python benchmarks/rolling_summary.py "$PASTA_Q01"
.venv/bin/python benchmarks/alarm_cost.py
PYTHONPATH="$PWD/src" MODEL_POOL_LIVE=1 .venv/bin/python -m unittest discover -s tests
```

Definir `PASTA_Q01` com o diretório impresso por `rolling_review.py`. Uma mudança de versão do motor gera outro diretório. As experiências de pesquisa inicial, verificação de afirmações e MGAB usam o wheel 0.5.1 já instalado, com a impressão digital registada antes da execução. Executar sem sobrepor `PYTHONPATH` e com a mesma seleção de pesos.

```bash
.venv/bin/python benchmarks/scifact.py
.venv/bin/python benchmarks/scifact_score.py "$PREVISOES_PESQUISA"
.venv/bin/python benchmarks/scifact_claims.py
.venv/bin/python benchmarks/claim_score.py "$PREVISOES_AFIRMACOES"
.venv/bin/python benchmarks/tsb_inventory.py
.venv/bin/python benchmarks/tsb_review.py
.venv/bin/python benchmarks/tsb_score.py "$PASTA_Q03"
```

Usar os caminhos de `predictions.json` impressos pelos ensaios de pesquisa e afirmações e o diretório impresso por `tsb_review.py` para as três variáveis. Para a [comparação adicional de codificadores e a fusão](../benchmarks/qualification-060.md), usar o código-fonte e os dois armazenamentos indicados no relatório. A versão 0.6 só avança após revisão das medições e da compatibilidade. A reserva OfficeQA Pro V2 mantém-se fechada até imobilizar a candidata à 1.0. As integrações externas da fase 8 requerem autorização própria.

## Provas de isolamento e distribuição

O [ensaio simultâneo de dois consumidores](../benchmarks/results/isolation.json) registou 128 recusas de acesso cruzado, duas recusas por política e duas revogações. Em 128 pedidos legítimos de contagem, 125 foram concluídos e três receberam `busy`. As respostas observadas não expuseram os marcadores privados. O pedido de cancelamento por JSON-RPC foi enviado com o processo do E5 residente. O processo terminou cerca de 47 ms depois, libertando o recurso para o outro consumidor. É uma observação local. Faltam séries de medições sob carga prolongada e com outras famílias.

O [consumidor de propostas](../examples/offline_quotes.py) usa duas chamadas de análise crítica por comparação e verifica a correspondência dos artigos, a moeda, o sinal e os empates. No [diagnóstico de 64 casos gerados](../benchmarks/results/quotes.json) com duas propostas por caso, as oito escolhas válidas tiveram verificação independente dos agregados e as 56 situações restantes levaram a recusa. Dezasseis controlos adicionais em PT e EN coincidiram. O cliente só produz uma comparação. Este ensaio surgiu após C02 e fica separado da pontuação original.

A [primeira instalação completa](../benchmarks/results/offline-full-first.json) usou 130 dependências e o pacote do projeto, com Python 3.12.13 e CPU. A resolução direta de cache falhou e motivou a [reconstrução local das wheels](../benchmarks/offline_bundle.py). Com os ficheiros conferidos, a instalação sem índice e em modo offline passou os 131 testes com pesos locais. Na reversão, o primeiro controlo de descoberta recusou um diretório ainda inexistente. Após criar a pasta vazia, o hash do pacote, o inventário de versões e a prova de interfaces coincidiram com os iniciais. Os [procedimentos](operations.md#full-cpu-rehearsal) preservam a instalação ativa. A experiência reutiliza pesos, Python e ferramentas do sistema. Não garante instalação numa máquina sem estes recursos nem isolamento de rede ao nível do sistema operativo.

A [segunda instalação limpa](../benchmarks/results/offline-full.json) usou a mesma lista de 130 dependências e o mesmo pacote de referência. O novo candidato incluiu o rasto de falha saneado. Os 131 testes passaram e o pacote restaurado coincidiu com o anterior. O [programa de repetição](../benchmarks/offline_trial.py) verifica a equivalência mesmo após uma falha de teste. A revisão do custo acumulado do plano é posterior a esta medição.

A estimativa em `planning.cost_review.measured_model_ms` inclui apenas participantes com medições qualificadas. A estimativa separada em `selected` inclui os tempos experimentais disponíveis para a escolha atual. Os [testes de composição](../tests/test_families.py) cobrem custos individuais admissíveis cuja soma excede o prazo, lotes, perfis sem tempo válido e a separação entre proposta e execução.

A [auditoria dos artefactos](../benchmarks/results/profile-audit.json) num armazenamento temporário confirmou os 40 ficheiros de 13 modelos, incluindo o MiniLM de investigação, em 9,11 segundos. Dois pedidos determinísticos via stdio produziram o mesmo resultado. O perfil recusou o pedido de vetores sem modelo qualificado. O [teste de integridade](../tests/test_frozen_models.py) cobre alterações de conteúdo e de manifesto, dependências, prazo, cancelamento e aprovação local inválida. Esta imobilização temporária testa o mecanismo. A reserva final permanece fechada.

A [terceira instalação limpa](../benchmarks/results/offline-pinned.json) validou o perfil com verificação dos pesos e o risco mínimo imposto pelo consumidor local. Passaram os 138 testes incluídos no pacote com as 130 dependências fixadas. A reversão recuperou a referência inicial. Os [testes adicionais de certificados lineares](../tests/test_certificates.py) são posteriores a essa instalação. Não houve publicação nem instalação global.

A [repetição com dois consumidores](../benchmarks/results/isolation-repeat.json) durou 42 s. Antes da correção, quando o detetor não encontrava objetos, a exceção de execução saltava a reverificação da autorização. O cliente recebia `empty_result` após revogação. A validação do acesso passou a ocorrer também à saída por erro. O rasto preserva os passos cobrados e oculta erros derivados da fonte revogada.

Nos seis ciclos após a correção, o servidor recusou 768 acessos cruzados e completou 759 de 768 contagens legítimas. As outras nove receberam `busy`. Os 12 cancelamentos de vetores e deteção de objetos libertaram o processo em 27 a 174 ms. As seis revogações no detetor e as seis em OCR devolveram `invalid_reference`, sem conteúdo ou erro do especialista. O teste confirmou a recuperação do recurso nos 24 casos. A revogação impede a entrega e permite terminar o trabalho em curso. O ensaio procurou marcadores nas respostas stdio de processos locais de confiança. Ficam por testar cargas prolongadas e outras fronteiras de isolamento.

A [regressão depois da correção de revogação](../benchmarks/results/daily-revocation.json) passou nos 555 pedidos. Houve 439 respostas completas (79,10%), 82 parciais e 34 esclarecimentos. A seleção e a precisão foram de 100% nos elegíveis. Os 521 resultados tiveram rasto, sem carregamentos de modelos ou geração. O [controlo da escala dos codificadores](../benchmarks/results/extra-glue-controls.json) confirmou um ganho de 0,0104 em Pearson face ao melhor individual ao combinar cossenos no subconjunto sem sobreposição. A confirmação noutra população permanece em aberto.

A [quarta instalação offline](../benchmarks/results/offline-revocation.json) incluiu as verificações de unicidade das soluções lineares e a proteção das respostas após revogação. Os 143 testes passaram com os pesos locais e a reversão recuperou a referência. A opção experimental de [semelhança simétrica](operations.md#symmetric-similarity-in-the-development-build) é posterior a este pacote.

A [quinta instalação offline](../benchmarks/results/offline-dual.json) incluiu o modo simétrico e passou nos 145 testes. A reversão recuperou a referência. O perfil normal de 12 artefactos mantém o MiniLM de investigação fora da seleção. O [diagnóstico de pesquisa](../benchmarks/results/dual-diagnostic.json) correu separadamente com o armazenamento experimental.

A [repetição crítica de Q07](../benchmarks/results/q07-stdio.json) completou os 4 752 pedidos que faltavam por stdio. Com os 48 casos da passagem anterior, todas as instâncias elegíveis tiveram confirmação independente. O [controlo gerado](../benchmarks/results/q07-controls.json) confirmou por enumeração 48 ótimos e verificou 48 decisões sobre restrições. Houve quatro abstenções por falta de prova suficiente e 100 com orçamento de apenas um passo. O novo [verificador de limites inteiros](operations.md#independent-checks-on-integer-constraints) cobre contradições diretas e identifica as linhas que as demonstram.

A [sexta instalação offline](../benchmarks/results/offline-admission.json) usou uma cópia limpa com 130 dependências fixadas, os pesos locais e as mudanças de admissão, provas de limites, alinhamento e proveniência. Os 157 testes passaram. A reversão recuperou o pacote de referência, com a mesma descoberta e inventário. A versão instalada permanece 0.5.1.

Na [primeira prova prolongada](../benchmarks/results/isolation-soak.json), três processos com políticas distintas partilharam um único recurso durante 900 s. Cada processo recebeu 64 pedidos legítimos e 64 acessos cruzados por bloco. As 180 rotações de autorizações produziram mais 1 080 recusas depois de revogação. O teste detetou 1 521 recusas por ocupação e nenhum marcador privado nas respostas ou nos registos de erro. A experiência motivou uma [espera configurável pelo lançador](operations.md#optional-admission-wait), desligada por defeito.

No [diagnóstico de conflito entre voz e imagem](../benchmarks/results/modality-controls.json), 16 cenários gerados testaram a afirmação em cada fonte isolada, nas duas ordens em conjunto e com risco crítico. As quatro discordâncias em inglês resultaram em abstenção nas duas ordens. Em português, o motor aceitou as quatro discordâncias nas duas ordens. Num caso de diagnóstico, a fala sintetizada perdeu os termos essenciais na transcrição e a decisão apoiou-se apenas na imagem. O modelo aceitou como compatíveis dois estados contrários. O motor recusou os 16 pedidos críticos antes da inferência. A [revisão da regra de contraste](engine.md#cross-source-verification-in-the-development-build) exige evidência de todas as fontes e mantém o controlo inicial para comparação.

A origem de uma evidência derivada passou a incluir todas as dependências transitivas. O campo `source` fica nulo quando há mais de um ficheiro e `location.sources` identifica as origens. O alinhamento recusa empates sem alternativa única e verifica o orçamento de todas as chamadas de vetores após a extração e antes de pedir a primeira.

A repetição na mesma revisão confirmou as seis impressões digitais de motor, uma por consumidor e condição. São dois ensaios sequenciais de 15 minutos, com o mesmo [programa](../benchmarks/isolation_soak.py), três clientes de confiança, 180 ciclos e 34 560 pedidos legítimos em cada condição.

| Espera configurada | Pedidos completos | Recusas por ocupação | Maior p95 de um bloco de 64 pedidos | Mínimo servido por cliente e bloco |
|---|---:|---:|---:|---:|
| [10 ms](../benchmarks/results/isolation-soak-wait.json) | 34 560 | 0 | 17,06 ms | 64 |
| [0 ms](../benchmarks/results/isolation-soak-zero.json) | 33 233 | 1 327 | 14,64 ms | 53 |

Cada ensaio impediu os 34 560 acessos cruzados e 1 080 reutilizações após revogação. Não apareceram os marcadores privados na saída nem nos 11 460 366 bytes de registo de erro de cada ensaio. A verificação usou contagem de texto e processos locais de confiança. A diferença de disponibilidade não garante equidade, isolamento de um utilizador hostil ou latência sob inferência longa. Os processos concorreram com outras provas. Manter a espera como opção do lançador.

### Fala, avisos e contradições

Os [16 casos novos](../benchmarks/results/modality-new.json) usam temas diferentes dos da [repetição dos 16 casos iniciais](../benchmarks/results/modality-replay.json). A [auditoria](../benchmarks/results/modality-audit.json) separa a abstenção prudente da capacidade de identificar a contradição. Cada idioma tem quatro situações de acordo e quatro de conflito por conjunto. As duas ordens dos ficheiros deram as mesmas decisões nos 32 casos. Foram recusados todos os pedidos críticos antes da inferência.

| Conjunto após a correção | Decisões certas / aceites | Cobertura automática | Conflitos recusados | Contradições identificadas |
|---|---:|---:|---:|---:|
| Novos, inglês | 3/3 | 3/8 | 4/4 | 4/4 |
| Novos, português | Sem estimativa | 0/8 | 4/4 | 1/4 |
| Repetição, inglês | 4/4 | 4/8 | 4/4 | 4/4 |
| Repetição, português | Sem estimativa | 0/8 | 4/4 | 1/4 |

No conjunto novo em português a imagem isolada produziu quatro decisões certas entre seis aceites e a voz isolada não produziu uma relação conclusiva. Exigir sustentação em cada origem impediu a aceitação de conflitos e eliminou a cobertura. Em inglês, a imagem e a voz isoladas acertaram cada uma as oito relações com a respetiva fonte. A combinação permitiu distinguir os quatro pares em conflito. Estes ensaios usam voz sintetizada e avisos gerados. Não medem o desempenho em falantes humanos, nem autorizam promoção de um perfil.

Na primeira avaliação da correção, o estado de abstenção coincidia, mas o cliente de diagnóstico só encontrava a razão de `ask` em `issues` e `failure_trace`. O motor passou a repeti-la em `error.code`. A [repetição da paridade](../benchmarks/results/modality-parity.json) confirmou as quatro razões de abstenção nas três vias. É um controlo de transporte sobre entradas já vistas.

### Alinhamento de passagens PT/EN

A operação `align` mantém o método recíproco com um codificador por defeito. A opção experimental `inputs.alignment_mode` admite `dual_cosine` e `consensus` sob o perfil adaptativo. Ambas exigem a presença dos dois codificadores na configuração privada de investigação. A primeira procura vizinhos recíprocos únicos na média dos dois cossenos. A segunda exige ainda uma correspondência recíproca em cada espaço, pelo menos duas opções de cada lado, um cosseno de 0,5 e uma margem de 0,02 em todas as escolhas. Os limiares foram fixados antes da [prova suplementar](../benchmarks/bitext.py). São hipóteses de trabalho. O acordo entre codificadores não certifica uma decisão crítica.

O núcleo verifica a disponibilidade antes da primeira codificação e mantém as duas assinaturas de representação. Cada carregamento processa até 128 passagens da mesma fonte, uma de cada vez. O contador de passos continua a debitar um passo por 16 passagens ou fração. No controlo de 64 passagens por ficheiro houve quatro carregamentos, 16 passos de codificação e um de associação. A API pública de `embed` mantém o máximo de 16 textos por pedido.

O [adaptador inicial](../benchmarks/archive/bitext_raw_lines.py.txt) juntou frases que já terminavam com LF e gerou linhas vazias. O controlo dos endereços falhou no primeiro bloco completo de E5 no Tatoeba, antes de gravar ou pontuar ligações. A [configuração inicial](../benchmarks/archive/bitext_raw_receipt.json) foi preservada. A revisão remove apenas o LF terminal de cada campo e identifica os primeiros 125 pares dessa variante como repetição.

A [sétima instalação offline](../benchmarks/results/offline-alignment.json) passou os 161 testes com os pesos locais numa cópia limpa com 130 dependências fixadas. A reversão reproduziu o pacote de referência e o resultado do diagnóstico. A instalação habitual manteve-se intacta. A prova utilizou o mesmo anfitrião com opções offline do instalador e das bibliotecas de modelos.

### Admissão durante inferência

No [ensaio de 15 minutos com inferência](../benchmarks/results/isolation-inference.json), dois clientes pediram representações ao E5 e o terceiro contou palavras. O avaliador alternou a ordem de submissão, verificou cada resultado contra um controlo isolado e preservou um limite de 40 segundos por pedido incluindo repetições. Foram servidos os 135 pedidos, 57 à primeira tentativa. O cliente de contagem precisou de 133 repetições por ocupação e teve p95 de 6,74 segundos. Os três processos recusaram 135 referências alheias, 135 revogadas e 45 pedidos de inferência proibidos. O avaliador não encontrou os marcadores privados na saída nem nos registos de erro dos servidores.

A opção [de admissão separada](operations.md#optional-capacity-for-native-operations) reserva uma única execução de cada vez para contagem e pesquisa literal em texto simples, estatística de vetores em memória ou fusão de listas privadas fornecidas pelo consumidor. O grafo completo determina se o pedido é elegível. Um consumidor não pode pedir o acesso à reserva. A opção pertence ao processo local e vem desativada. Permanecem em vigor as verificações de identidade, prazo, cancelamento e revogação. Qualquer tentativa de iniciar um trabalhador nessa reserva é recusada.

### Janelas independentes de deteção de eventos

O pedido opcional [de janelas](operations.md#independent-anomaly-windows) evita voltar a carregar o processo de cálculo a cada 1 024 linhas. O MCP valida a forma, o tamanho total e os passos antes de iniciar o trabalhador. Cada janela volta a ajustar o detetor sem herdar comparações da anterior. A pontuação e os índices são conferidos na saída. Os [testes](../tests/test_temporal.py) cobrem janelas de tamanhos e larguras diferentes, orçamento insuficiente, entradas incompatíveis e equivalência com execuções individuais. O [adaptador](../benchmarks/tsb_batches.py) fixa a análise de 20 207 janelas em 86 séries adicionais de Q03.

A [comparação posterior](../benchmarks/results/isolation-native.json) com o [controlo da mesma revisão](../benchmarks/results/isolation-shared.json) repetiu a carga em dois períodos sucessivos de 15 minutos. Os 135 pedidos foram servidos em ambos. Com a reserva, as 45 contagens passaram à primeira tentativa, contra 11 no controlo. As recusas por ocupação nesse cliente passaram de 152 para zero e o p95 de 7,018 s para 11,1 ms. Os clientes de inferência somaram 117 recusas contra 114 e o maior p95 foi 7,05 s contra 7,39 s. Em cada ensaio, 135 referências alheias, 135 revogadas e 45 pedidos de inferência excluídos foram rejeitados. Não houve exposição dos marcadores testados. A ordem das provas, a carga de fundo variável e o uso de um único anfitrião impedem atribuir significado a pequenas diferenças. A reserva continua opcional e não assegura equidade entre consumidores da mesma fila.

### Recuperação de passagens longas

Na [prova PT/EN](../benchmarks/results/bitext.json) a média recuperou uma ligação líquida adicional no FLORES em cada condição. O acordo entre codificadores devolveu apenas ligações certas, com menor cobertura. No Tatoeba, duas passagens acima do limite de tokens no mesmo bloco geraram perdas nas três variantes com MiniLM. A opção experimental `alignment_overflow=pool` divide apenas as passagens que excedem o limite e agrega os estados antes de normalizar. O rasto conserva o número de fragmentos por passagem e uma assinatura distinta. A [repetição dirigida](../benchmarks/results/bitext-recovery.json) recuperou os seis pedidos. A validação em material novo continua necessária.

A [oitava instalação isolada](../benchmarks/results/offline-windows.json) confirmou as 130 dependências, 167 testes e reversão ao pacote inicial. Inclui a reserva de admissão, as janelas de deteção de eventos e a agregação de fragmentos no alinhamento. Antecede o ensaio sobre repetibilidade da fala.

### Contradições entre limites inteiros

O verificador independente de `check_constraints` passou a combinar uma desigualdade com limites de variáveis individuais. A prova indica os índices das linhas e os multiplicadores positivos após normalização. A soma de todos os coeficientes de cada variável deve ser zero e a soma dos limites deve ser negativa. Os [testes](../tests/test_certificates.py) verificam as 729 combinações de uma desigualdade em duas variáveis numa caixa inteira pequena, incluindo igualdade no limite. O custo continua dentro do segundo passo do plano. Ciclos sem limites individuais podem ficar sem prova.

### Repetibilidade da fala

O contrato de `transcribe` e `analyze_video` admite `inputs.speech_decoding`. O modo habitual mantém `adaptive`. O perfil reproduzível e o reconhecedor regional EP-X usam sempre `fixed`. O plano e a proveniência indicam o modo efetivo. Nos [14 excertos das reuniões AMI](../benchmarks/results/m05-decoding.json) a igualdade dos segmentos nas quatro interfaces aumentou de 8 para 14. Esta comparação abrange o mesmo equipamento, idioma e revisão.

A [nona instalação isolada](../benchmarks/results/offline-decoding.json) incluiu o modo de fala e as provas de limites combinados. Passaram os 171 testes da cópia instalada com as 130 dependências locais. Após reposição da 0.5.1, o hash do pacote, o inventário e as verificações de CLI e stdio coincidiram com a referência. Esta execução usou os modos offline das ferramentas no mesmo anfitrião, sem isolamento de rede ao nível do sistema operativo.

A [transferência para EAC](../benchmarks/results/eac.json) usou 4 331 unidades inglesas com e sem tradução portuguesa fornecida. O MiniLM exigiu fragmentação em sete passagens. Todas as variantes concluíram os 34 blocos. A média aumentou F1 nos dois conjuntos e ficou abaixo de 98% de precisão nos formulários. O acordo atingiu mais de 99% de precisão com perda de cobertura. Os dois conjuntos da Comissão Europeia pertencem à mesma origem. O E5 continua a escolha habitual.

### Seleção por custo de erro

A [transferência doméstica](../benchmarks/results/q01-household.json) confirmou um ganho em F1 face ao modo habitual, com perda perante o previsor sazonal simples. A [opção experimental de custos](../examples/extended/capacity-cost.json) compara cinco previsores e uma equipa em fases anteriores. O pedido indica a penalização por falso alarme e por omissão. O plano expõe os participantes. A resposta regista as posições históricas de validação, os erros e o critério de desempate. A projeção é reutilizada em `capacity_plan`. A escolha por defeito continua a ser `rolling`.

A [regressão local](../benchmarks/results/daily-capacity.json) passou nos 580 pedidos. A seleção e a precisão foram de 100% nos 458 elegíveis, com cobertura de 78,97% do total. Os 88 resultados parciais e as 458 respostas completas tiveram rasto. Houve 34 esclarecimentos, sem carregamentos de modelos ou geração. O [mapa de cobertura por família e idioma](../benchmarks/readiness.md) acompanha em separado os requisitos em falta para as provas externas.

Na [décima instalação isolada](../benchmarks/results/offline-cost.json) a cópia com seleção por custo passou os 174 testes, com as mesmas 130 dependências e reposição verificada do pacote anterior.

A [repetição sem rede externa](../benchmarks/results/offline-disconnected.json) confirmou o mesmo motor, os 174 testes com pesos locais, CLI, stdio e a reversão. O [ensaio Linux](../benchmarks/disconnected_trial.py) criou um espaço de rede temporário com `unshare --map-current-user --net` para a instalação e todos os processos descendentes. Antes e depois só havia a interface `lo`, sem rotas externas. A prova limita-se a esta máquina com CPU e Python 3.12. Não mede tentativas de ligação, acesso a sockets Unix nem portabilidade para outro equipamento.

### Paridade da classificação em português

A instrução «Classificação de intenção» não ativava o idioma português. A execução de `classify_intent` em `ask` também usava o molde inglês mesmo quando o planeador identificava português. Num exemplo de consulta, o primeiro candidato teve pontuações de 0,564 e 0,153 nos dois caminhos. Ambos se abstiveram. O [teste com pesos](../tests/test_intent_language.py) exige agora igualdade do resultado completo, incluindo margem e candidatos. O idioma explícito em `analyze` continua a prevalecer.

Na [regressão com o novo teste](../benchmarks/results/daily-intent.json), os 585 pedidos tiveram o resultado esperado. Houve 462 sucessos (78,97%), 89 respostas parciais e 34 esclarecimentos. A seleção e a precisão nos 462 elegíveis foram 100%. Os 551 resultados completos ou parciais tinham rasto, sem modelos carregados ou geração. A população local depende dos ficheiros do projeto. Esta série não mede a precisão de classificação de intenções reais. A [instalação sem rede externa](../benchmarks/results/offline-intent.json) passou os 176 testes e voltou à versão de referência.

### Sensibilidade da escolha aos custos

O [ensaio Appliances](../benchmarks/results/q01-appliances.json) mostrou perdas nos três cenários face à equipa fixa. Nas 436 janelas, subir o preço de uma omissão de cinco para vinte falsos alarmes nunca mudou o método. A [auditoria](../benchmarks/results/q01-choices.json) encontrou 195 decisões sem excessos nas quatro fases anteriores. O motor passou a explicar o intervalo exato de preços relativos em que manteria o mesmo método nesse histórico. Os [testes](../tests/test_capacity_cost.py) comparam a explicação com a escolha direta em 729 combinações de erros, incluindo os empates. Esta informação não modifica a seleção nem o valor previsto.

### Espera ordenada e saturação

A opção experimental `MODEL_POOL_QUEUE_MS` regista até 16 esperas por vaga e preserva a ordem de registo entre processos cooperantes. Os pedidos podem sair por cancelamento, expiração ou revogação. A [verificação de admissão](../tests/test_admission_wait.py) testa a ordem, a capacidade, a recuperação de um bilhete abandonado e a revisão das autorizações antes de consumir passos. O comportamento habitual continua a devolver `busy` imediatamente. A [regressão da fila](../benchmarks/results/daily-queue.json) passou nos 590 pedidos. A [instalação limpa](../benchmarks/results/offline-queue.json) passou 182 testes e a reversão sem rede externa.

O [ensaio inicial](../benchmarks/results/pressure-control.json) mostrou até 22,03 s sem resposta bem-sucedida para o mesmo cliente, apesar de totais semelhantes. O [adaptador](../benchmarks/saturation.py) mantém um pedido concorrente por cliente durante cinco minutos. Verifica cada vetor de E5 contra o controlo do mesmo consumidor. Os tempos dos pedidos concluídos durante a janela excluem tentativas ocupadas e resultados que terminam depois do corte. O intervalo máximo sem resposta inclui as margens inicial e final. As variantes foram sequenciais, na mesma máquina com outras cargas ativas. Os ficheiros [inicial](../benchmarks/archive/saturation_initial.py.txt) e [seguinte](../benchmarks/archive/saturation_ordered.py.txt) preservam os avaliadores exatos.

| Configuração | Sucessos por cliente nos 300 s | Ocupado | Sucessos posteriores | Maior intervalo sem sucesso | Maior p95 individual |
|---|---|---:|---:|---:|---:|
| [Espera anterior de 1 s, mesma revisão de código](../benchmarks/results/pressure-poll.json) | 42, 39, 37 | 536 | 1 | 18,61 s | 3,60 s |
| [Fila de 1 s](../benchmarks/results/pressure-queue.json) | 42, 43, 44 | 527 | 1 | 13,47 s | 3,42 s |
| [Fila de 10 s](../benchmarks/results/pressure-extended.json) | 40, 40, 40 | 0 | 3 | 8,62 s | 8,43 s |

O prazo total por pedido manteve-se em 20 s. O maior p95 de 8,43 s inclui a espera dentro do pedido. Com expiração a 1 s há muitas novas tentativas, que só entram no p95 dos sucessos quando conseguem a vaga. O índice de Jain sobre os totais foi 0,9973, 0,9996 e 1,0000. Não houve exposição dos marcadores nos canais observados. A configuração mais longa eliminou recusas neste ensaio, com maior latência por resposta e menos conclusões do que a fila de 1 s. O ensaio não mede clientes com várias chamadas simultâneas por consumidor nem garante equidade sob outras cargas.

### Amostragem de vídeo e regressão

A nova opção `inputs.video_sampling="uniform"` cobre até 24 intervalos de tempo. O padrão adaptativo mantém a deteção de cortes e a seleção por tempo decorrido. O motor expõe o primeiro instante em que atingiu o limite e valida a correspondência entre os índices de fala e os intervalos dos segmentos. A [prova complementar](../benchmarks/ocw-plan.json) usa uma aula com voz e ecrã, com pacote e cronologia verificados.

Uma tentativa da regressão local partilhou o armazenamento de uma análise de vídeo em curso. O avaliador interrompeu-se com `KeyError` ao esperar evidência numa resposta sem esse campo. Não conservou o código da falha original. Agora identifica o caso e o código, sem incluir a pergunta no erro. Na [execução com bloqueios independentes e os mesmos pesos](../benchmarks/results/daily-sampling.json) passaram 595 pedidos. Houve 470 respostas completas, 91 parciais e 34 esclarecimentos. A seleção e a precisão nos 470 elegíveis foram 100%, com cobertura de 78,99%. Os 561 resultados completos ou parciais tinham rasto, sem modelos nem geração.

Na [instalação com amostragem de vídeo](../benchmarks/results/offline-video.json), os 185 testes com pesos e a reversão passaram sem rede externa.

### Várias ligações por consumidor

Na [prova assimétrica inicial](../benchmarks/results/scope-control.json), o consumidor que usava dois processos obteve 84 respostas em 300 s. O outro obteve 43. O índice de Jain por consumidor ficou em 0,906. A ordem por ligação pode distribuir o serviço de forma desigual quando o número de ligações varia.

O modo experimental `MODEL_POOL_QUEUE_PER_CONSUMER=1` exige uma fila configurada e uma identidade definida pelo lançador. Só uma operação desse consumidor por vaga pode estar em espera na fila comum ou em execução. As restantes guardam a ordem de registo na fila desse consumidor. O prazo é único para as duas esperas. A [regressão local](../benchmarks/results/daily-scoped.json) manteve os 595 resultados esperados e a [instalação sem rede externa](../benchmarks/results/offline-scoped.json) passou 188 testes, incluindo a ordem das duas filas, com reversão verificada.

Na mesma revisão, com uma vaga E5, três ligações e 15 s de espera máxima, o [controlo](../benchmarks/results/scope-0.json) serviu 96 e 47 pedidos em cinco minutos. A [fila por consumidor](../benchmarks/results/scope-1.json) serviu 72 de cada lado. O índice de Jain subiu de 0,895 para 1. Em cada ronda, três pedidos terminaram depois do intervalo de contagem, sem recusas por ocupação nem marcadores privados observados no registo.

O p95 do consumidor com duas ligações passou de 6,79 para 8,65 s e o do consumidor com uma de 6,77 para 4,34 s. O maior intervalo sem serviço entre os dois consumidores baixou de 7,24 para 4,51 s. A carga externa variou entre rondas. Um pedido adicional no total não demonstra aumento de capacidade. A comparação cobre trabalho homogéneo e identidades do lançador, sem garantia de equidade para durações muito diferentes.

### Filas com pedidos de custos diferentes

Na [experiência com cargas diferentes](../benchmarks/results/mixed-queue.json), o consumidor A abriu duas ligações stdio e B abriu uma. Um enviou lotes de oito textos longos e o outro enviou um texto curto por pedido. O [ensaio](../benchmarks/mixed_queue.py) alternou os papéis, com E5 numa vaga de CPU, uma espera máxima de 15 s e um prazo total de 20 s por pedido. Cada janela durou 90 s após uma verificação isolada de cada ligação. Os vetores de cada resposta coincidiram com os do respetivo controlo isolado.

| Lote longo | Fila | Respostas A / B | p95 A / B em segundos | Tempo de operação A / B em segundos | Jain por pedidos | Jain por tempo |
|---|---|---:|---:|---:|---:|---:|
| A | Comum | 19 / 10 | 9,17 / 9,17 | 70,05 / 17,45 | 0,912 | 0,735 |
| A | Por consumidor | 16 / 17 | 11,34 / 5,88 | 59,30 / 30,38 | 0,999 | 0,906 |
| B | Por consumidor | 17 / 16 | 10,98 / 5,49 | 29,74 / 59,02 | 0,999 | 0,902 |
| B | Comum | 24 / 12 | 7,53 / 7,58 | 42,77 / 44,26 | 0,900 | 1,000 |

O p95 inclui a espera. O tempo de operação soma a duração observada no passo de vetorização, sem a fila. Não mede segundos de CPU. O índice de Jain aproxima-se de 1 quando os dois totais se aproximam. Com a fila por consumidor, a distribuição de respostas aproximou-se da igualdade nos dois cenários. Quando B enviava o lote longo, o tempo de operação ficou mais desigual e o p95 dos pedidos curtos de A aumentou 3,45 s.

Dentro das janelas concluíram-se 131 pedidos com 572 vetores. Outros 12 terminaram depois e foram excluídos dessas contagens. Sem recusas por ocupação ou marcadores privados observados no transporte e nos registos de erro. Cada cenário foi medido uma vez, sem rede externa. A fila por consumidor continua opcional. Para decidir sobre quotas é necessário repetir a medição sob cargas variáveis e distinguir a meta de tempo de resposta da repartição do tempo de execução.

### Custos variáveis por consumidor

Na [segunda prova](../benchmarks/results/variable-queue.json), A manteve duas ligações e B uma. Cada um enviou quatro pedidos curtos e quatro lotes de oito textos longos. As ligações trocaram o tamanho do pedido a meio da sua sequência. O [plano](../benchmarks/variable-queue-plan.json) fixou a ordem das condições, um trabalhador E5 de CPU, uma espera máxima de 15 s e um prazo de 20 s por pedido. Os valores seguintes incluem espera e comunicação.

| Primeiro lote longo | Fila | Respostas A / B quando o primeiro terminou | Fim A / B em segundos | p95 A / B em segundos |
|---|---|---:|---:|---:|
| A | Comum | 8 / 4 | 35,40 / 52,09 | 11,27 / 11,18 |
| A | Por consumidor | 7 / 8 | 50,01 / 47,90 | 12,71 / 8,39 |
| B | Por consumidor | 7 / 8 | 50,24 / 46,01 | 12,70 / 6,43 |
| B | Comum | 8 / 3 | 36,17 / 47,94 | 12,21 / 12,15 |

Os 64 pedidos concorrentes produziram 288 vetores, todos coincidentes com os controlos isolados. Os 24 pedidos de controlo ficam fora da contagem. Não houve recusas por ocupação, prazos excedidos nem marcadores privados observados nas respostas ou nos registos de erro. Com oito observações por consumidor e condição, o p95 empírico corresponde ao máximo observado.

O intervalo entre a conclusão dos dois consumidores caiu de 16,70 para 2,11 s quando A começou com o lote pesado e de 11,76 para 4,22 s na ordem inversa. O p95 de A aumentou em ambos os casos. A duração total caiu numa ordem e subiu na outra. As quatro condições partilharam a estação com outras provas e cada uma foi medida uma vez. A opção por consumidor continua desligada por defeito. Antes de decidir quotas, repetir em ambiente dedicado e medir o custo de esperar por pedidos que são cancelados.

### Reconstrução de uma aula

Na [prova suplementar](../benchmarks/results/ocw.json), as duas estratégias de amostragem deram o mesmo erro de transcrição de 10,79% e 44/44 rastos. A pesquisa por fala localizou 50/86 passagens na primeira posição. A fusão com OCR desceu para 19 e 17. O [diagnóstico](../benchmarks/results/ocw-losses.json) separa a falta de texto no instante correto dos erros em que duas modalidades favorecem o instante errado. Manter a amostragem adaptativa e a pesquisa separada por fonte até haver perguntas independentes sobre elementos visuais.

### Verificação de restrições circulares

O verificador de desigualdades inteiras usa Bellman–Ford em diferenças normalizadas, incluindo limites de uma só variável ligados ao mesmo zero. Só devolve uma prova se as arestas formarem um ciclo com soma estritamente negativa. A resposta identifica linhas e multiplicadores. Os casos com outros coeficientes continuam sujeitos às verificações anteriores e à abstenção quando falta prova. Foram acrescentados 3 125 sistemas verificados por enumeração, além de casos com arestas paralelas, caudas e prazos absolutos.

O [consumidor de durações](../benchmarks/results/timeline-cycles.json) obteve 282 decisões críticas verificadas, incluindo seis recusas anteriores. O [controlo](../benchmarks/results/timeline-original.json) ficou restrito à aula por duas interrupções do avaliador. A [regressão](../benchmarks/results/daily-cycles.json) passou os 595 casos e a [instalação isolada](../benchmarks/results/offline-cycles.json) passou 191 testes com reversão.

### Inventário de código e fala

Em [46 módulos Python de duas distribuições](../benchmarks/results/symbols.json), o AST devolveu todos os inventários corretamente. O analisador genérico assinalou 35 resultados parciais. O avaliador interrompeu um módulo adicional sem nova tentativa. A escolha automática do AST manteve paridade em ambos os idiomas.

No [CORAA](../benchmarks/results/m01-coraa.json) o Whisper Small adaptativo reduziu o erro do Base em 5,55 pontos percentuais com mais 86,4% de tempo. O acordo lexical ficou abaixo da precisão exigida em números e negações. A [recusa opcional de repetições](../benchmarks/results/m01-guard.json) evitou expor oito transcrições suspeitas em modo fixo. Continuam por medir falsos positivos em fala com repetições intencionais. Nenhum modelo foi promovido.

### Auditoria de decisões automáticas em tabelas

A recontagem crítica rejeita contagens booleanas ou fracionárias, chaves malformadas, cabeçalhos ambíguos e números fora do contrato, mesmo se o primeiro leitor aceitar a entrada. O [inventário de arquivos](../benchmarks/results/wheel-inventory.json) e o [inventário de aeroportos](../benchmarks/results/airport.json) passaram as verificações de seleção, precisão, isolamento, rasto, limites e recontagem. Cada origem tem três medições diretas, uma estruturada e duas automáticas. Nenhuma combinação foi promovida. Os objetivos de contagem e soma são diferentes e não há comparação emparelhada de ganho com alternativa.

As instalações completas passaram [193 testes com a proteção de fala](../benchmarks/results/offline-guarded.json) e [195 testes com recontagem reforçada](../benchmarks/results/offline-recount.json), incluindo reversão sem rede externa. A [regressão quotidiana](../benchmarks/results/daily-recount.json) passou 600 pedidos com 474 respostas completas, 92 parciais e 34 esclarecimentos. A cobertura foi de 79% e as 566 respostas com conteúdo tiveram rasto. A população de desenvolvimento varia com o código do projeto.

A [revisão automática](../benchmarks/results/promotion-review.json) percorre o registo atual. Para cada candidato que passa individualmente procura configurações diferentes no mesmo âmbito, com os mesmos casos, motor, avaliador, pré-registo, métrica e sentido de melhoria. Conserva as réplicas emparelhadas que falharam e bloqueia origens duplicadas ou ambíguas. Mantém separados o pedido estruturado, o português e o inglês. Os seis registos de recontagem continuam sem alternativa comparável. A revisão não modifica perfis.

Para regenerar o relatório após atualizar e verificar o registo, executar `PYTHONPATH=src python benchmarks/promotion_review.py > benchmarks/results/promotion-review.json`. A integração contínua compara o relatório com o cálculo atual e verifica que uma réplica com perda ou sem custo impede a recomendação.

### Transferência da intenção e instalação reduzida

A [prova por exemplos](../benchmarks/results/intent-examples.json) melhora os dois codificadores face às descrições isoladas. A média entre eles não supera consistentemente o melhor individual. A regra de concordância com margem errou 3 de 56 decisões aceites em PT e 29 de 149 em EN. O cálculo da decisão permanece no avaliador. A autorização de investigação mantém MiniLM fora dos perfis por defeito.

O [wheel de recontagem](../benchmarks/results/offline-recount.json) foi também instalado numa cópia isolada local Python 3.12 com os extras de integração contínua `onnx,code,math`. A verificação das dependências passou. Dos 195 testes do motor, 188 passaram e sete foram omitidos neste perfil. A CLI e o protocolo por stdio passaram sem rede. A primeira verificação abrangia apenas Python 3.12.

### Privacidade da descoberta

Durante uma preparação sem identidade, a descoberta devolveu o caminho da pasta temporária ao cliente stdio. A correção mantém a chave `storage_path` nula no MCP e conserva o diagnóstico administrativo local. O novo teste inspeciona a resposta estruturada e o texto serializado. A [instalação completa em rede isolada](../benchmarks/results/offline-discovery.json) passou 196 testes e a reversão. A [regressão diária](../benchmarks/results/daily-discovery.json) passou os 600 casos. A verificação stdio manteve a mesma lista de contratos. A validação de marcadores é limitada às superfícies e permissões exercitadas.

### Matriz local de compatibilidade

O [ensaio de regressão](../benchmarks/reuse_validation.py) instalou o mesmo pacote do motor em quatro ambientes pequenos do projeto. Cada ambiente reutilizou as dependências do perfil correspondente de `naturalview`. O perfil completo em Python 3.12.13 passou os 625 testes com os pesos locais. A [matriz reduzida](../benchmarks/results/reuse-grantwatch.json) executou as versões em sequência, sem afinidade fixa, sem pesos nem rede externa. Conferiu os ficheiros instalados, a CLI e a descoberta por stdio.

| Python | Pacotes incluindo o MCP | Testes do motor aprovados | Omitidos no perfil reduzido | Testes de avaliação aprovados |
|---|---:|---:|---:|---:|
| 3.11.15 | 68 | 618 | 7 | 969 |
| 3.12.13 | 69 | 618 | 7 | 969 |
| 3.13.14 | 68 | 618 | 7 | 969 |

As duas compilações produziram o mesmo SHA-256 `0ebc1f820dd6356ad3699ee3db45ae0dedf6024e3feb9d420a82a43a4d22b841`. A [instalação limpa com reversão](../benchmarks/results/offline-grantwatch.json) confirmou esse mesmo pacote em duas execuções locais, cada uma com 625 testes e duas [reconstruções](../benchmarks/results/rebuilt-grantwatch.json). Falta a repetição em ambiente independente. As [instruções de regressão](operations.md#reusing-dependencies-for-development) mantêm as provas separadas.

### Critérios para revisão das equipas

Cada comparação conserva o resultado individual e a lista de execuções sem par. Uma tentativa incompleta na mesma configuração, incluindo uma com menos casos, pode impedir a recomendação. Um candidato só chega à revisão se vencer todos os controlos comparáveis observados no mesmo âmbito. Uma vitória sobre um controlo mais fraco fica visível se outro controlo vencer a equipa. A contagem final usa candidatos por contexto. A revisão humana confirma ainda a presença das alternativas relevantes e a independência das origens.

A [comparação de qualidade e custo](../benchmarks/readiness.md#qualidade-e-custo-na-mesma-população) mostra, para cada população, as alternativas que não foram superadas em conjunto nas sete dimensões medidas. Inclui pontuação, precisão, cobertura, seleção, tempo total, latência p95 e memória máxima. A comparação exige auditoria individual completa, zero falhas de execução e os mesmos denominadores de seleção. Mantém alternativas empatadas e impede a escolha entre medições repetidas da mesma configuração. Um método mais rápido com menor cobertura pode continuar na fronteira. É uma análise descritiva sem alteração do planeador.

A [auditoria dos diagnósticos](../benchmarks/readiness.md#provas-de-esforço-ligadas-à-avaliação) preserva as duas populações quando uma perturbação muda o número de elegíveis. Exige o mesmo plano identificado, origem, conjunto, universo, configuração, equipamento, orçamento e avaliador. Conserva as contagens de recusas e falhas separadas. A comparação emparelhada de ganhos continua a exigir populações idênticas.

Os diagnósticos de [Q03](../benchmarks/results/q03-cost.json), [Q04](../benchmarks/results/q04-reconcile.json) e [Q05](../benchmarks/results/q05-bands.json) reconstituem, respetivamente, os custos relativos de alertas, as métricas por frequência e a cobertura por horizonte. São análises das previsões anteriores. Não contam como novas origens.

### Leitura parcial de documentos técnicos

A extração de estrutura conserva avisos de fórmulas por descodificar como `partial` e identifica quantos marcadores ficaram na conversão. Verifica-se que existe texto no prefixo entregue, mesmo quando o limite corta um comentário. Na [reavaliação com as saídas guardadas](../benchmarks/results/d01-formula-replay.json), a política identificou 484 documentos com lacunas explícitas. A melhoria está na comunicação da limitação. O reconhecimento de fórmulas continua indisponível.

A [nova instalação isolada](../benchmarks/results/offline-verifiedlayout.json) passou 199 testes completos e a reversão. A [regressão local](../benchmarks/results/daily-verifiedlayout.json) passou 605 verificações, com 478 respostas completas, 93 parciais e 34 pedidos de esclarecimento. Todas as 571 respostas com resultados tinham rasto. A cobertura de respostas completas foi de 79,01%. Não houve geração nem carregamento de modelos nessa regressão.

### Decisão sobre E5 e MiniLM

A [prova em três aplicações](../benchmarks/results/localization.json) encontrou 54 acertos líquidos adicionais para a média dos dois codificadores no Coreutils e uma perda de 20 no Dolphin face ao E5. Nesse momento, dez das 14 medições admissíveis individualmente ficaram sem alternativa de configuração comparável. A média e o consenso puderam ser comparados com os mesmos pesos em três origens. A média falhou em precisão e o consenso em cobertura e F1. Nenhum perfil foi promovido. A autorização de MiniLM continua limitada ao armazenamento de investigação.

A [verificação do manual técnico](../benchmarks/results/manual.json) mostrou o aviso real nos três blocos com fórmulas por descodificar, com paridade PT, EN e CLI nos dois blocos auditados. A contagem de páginas foi exata em todos os blocos.

### Seleção e segunda opinião na mesma instalação

O campo opcional `policy.exclude_models` exclui identificadores do catálogo do pedido e impede que sejam utilizados como dependências de outro fornecedor. A regra aplica-se à pré-visualização e à admissão efetiva. Não permite instalar ou ativar pesos. A primeira prova sintética com ambos os codificadores excluídos devolveu `model_excluded` e uma contagem de carregamentos indeterminada. Corrigimos a contagem para zero quando o passo é recusado antes de iniciar o processo e não houve tentativas anteriores que possam ter carregado pesos.

O modo experimental `inputs.alignment_mode="cascade"` começa pelo codificador admitido. Se os pares recíprocos de maior confiança cobrirem o lado menor, termina aí. Caso contrário, havendo orçamento e outro codificador, o motor pede a segunda opinião, remove conflitos fortes e procura ligações adicionais. O [contrato](engine.md#comparing-encoders-on-the-development-engine) descreve a pontuação e os estados de paragem. O resultado identifica a fase de cada ligação. Nenhum destes métodos fornece verificação crítica.

Nos [testes do motor](../tests/test_cascade.py), as 6 561 combinações de duas matrizes 2 × 2 com valores 0, 0,5 e 1 respeitaram a unicidade, a exclusão de conflitos e a permutação de colunas. As provas incluem orçamento insuficiente, falha durante a segunda opinião, representações repetidas e exclusão de dependências transitivas.

A [comparação na mesma instalação](../benchmarks/results/cascade.json) utilizou sete lotes e cinco configurações com modelos, além do controlo lexical. A segunda opinião melhorou F1 contra todos os controlos nas três aplicações. A precisão ficou abaixo do necessário no GNOME Logs e no Meld. A seleção continua explícita e o comportamento por defeito permanece inalterado.

Os [controlos de robustez e contribuição marginal](../benchmarks/results/cascade-effect.json) reproduziram as mesmas 317 ligações sem o segundo especialista em três circunstâncias. O orçamento só permitiu um codificador, o pedido excluiu o MiniLM ou os respetivos pesos estavam indisponíveis. O primeiro passo acertou todas, com cobertura de 43,42%. No percurso completo, a segunda opinião retirou quatro ligações corretas e acrescentou 331 corretas e 14 erradas. Doze acertos foram exclusivos face às outras cinco variantes principais. O [relatório por aplicação](../benchmarks/qualification-060.md#segunda-opinião-no-alinhamento-en--pt) discrimina correções, lacunas e custos.

A [regressão da cascata](../benchmarks/results/daily-cascade.json) abrangeu 610 pedidos PT e EN. Foram 482 respostas completas (79,02%), 94 parciais e 34 esclarecimentos. A seleção e a precisão nos 482 elegíveis atingiram 100%. Os 576 resultados completos ou parciais tinham rasto. Não houve carregamentos de modelos nem geração nesta regressão. A [instalação sem rede externa](../benchmarks/results/offline-cascade.json) passou 209 testes com pesos e a reversão repôs a referência anterior.

### Atribuição global e primeira candidatura para revisão

O [modo opcional](engine.md#optional-one-to-one-assignment) `inputs.alignment_mode="assignment"` usa a mesma admissão, os mesmos limites e a mesma possibilidade de concluir só com âncoras do modo `cascade`. Se o segundo codificador intervier, o [otimizador](../src/model_pool_mcp/assignment.py) calcula uma atribuição um para um com desistência gratuita. Um par adicional tem de ficar estritamente pior quando proibido, medindo a queda da pontuação total em milionésimos. Abaixo de 40 000 exige-se ainda a preferência recíproca dos dois codificadores. O otimizador rejeita ciclos de melhoria e consulta o prazo e o cancelamento durante as duas fases. A [verificação exaustiva](../tests/test_assignment.py) compara o valor e a perda de cada ligação com enumeração independente em matrizes pequenas, incluindo retangulares e empates. Esta prova verifica a otimização matemática. A equivalência dos textos continua por confirmar.

Após [calibração em dados conhecidos](../benchmarks/results/assignment-calibration.json), a [avaliação com três outras aplicações](../benchmarks/results/assignment-effect.json) confirmou um compromisso entre cobertura e precisão. A atribuição global conseguiu 99,87% de precisão com 82,43% de cobertura nos 956 pares completos. A cascata chegou a 98,68% com 87,24%. Nos três catálogos completos, a cascata superou os cinco controlos com modelos e chegou à revisão. Ao retirar 196 traduções, a precisão da cascata desceu a 97,18% e a da atribuição global ficou em 99,68%. O [relatório de revisão](../benchmarks/readiness.md#diagnósticos-das-candidaturas-em-revisão) liga os diagnósticos da mesma instalação, origem, plano e configuração sem lhes atribuir o peso de uma repetição independente. **Não há promoção.** O E5 continua por defeito e o MiniLM permanece no armazenamento de investigação.

### Composição e diagnóstico quantitativo

O [consumidor de arquivo](../benchmarks/archive_budget.py) liga metadados de áudio e vídeo à seleção sob restrições. Leu 382 ficheiros com autorização revogável e certificou as 99 seleções solicitadas. O avaliador confirmou cada ótimo pela enumeração de subconjuntos. Os [resultados](../benchmarks/results/archive-budget.json) documentam 79 vantagens e 20 empates face a uma heurística. O consumidor escolheu a utilidade e preparou o problema numérico. Esta integração local de diagnóstico usa os contratos existentes, fora do núcleo, com ficheiros conhecidos.

Para Q01, a [reavaliação do custo de alerta](../benchmarks/results/peak-replay.json) separa a decisão de alertar do cálculo da previsão. O histórico de erros ajudou em vários cenários, sem uma regra vencedora nas duas origens para todos os custos. Seguiu-se uma medição em duas novas origens com custos fixados antes da avaliação.

### Verificação da instalação com atribuição global

A [regressão diária](../benchmarks/results/daily-assignment.json) passou 620 verificações com 490 respostas completas (79,03%), 96 parciais e 34 esclarecimentos. A seleção e a precisão foram de 100% nos 490 elegíveis. Os 586 resultados tinham rasto, sem modelos nem geração. Trata-se de regressão local. A [prova de instalação](../benchmarks/results/offline-assignment.json) passou os 215 testes com pesos e 130 dependências fixadas, em rede isolada, e repôs o pacote de referência.

Na primeira tentativa, o teste de dois consumidores encontrou uma resposta sem resultado. Os registos mostraram uma diferença de 1 h 52 min entre operações durante o arranque dos clientes, superior aos cinco minutos de validade dos acessos. O teste inicial não guardou o código do erro. A repetição passou a emitir as autorizações após o arranque, mantendo a duração original, e a verificar o estado antes de consultar o resultado. O [teste de expiração](../tests/test_consumers.py) avança o relógio duas horas e exige recusa em pré-visualização e execução sem carregar modelos.

### Alertas experimentais por horizonte

O modo [`capacity_alert`](engine.md#experimental-horizon-alerts-in-the-development-engine) separa a previsão do momento de alertar. Os dois previsores partilham a história com dez regras de decisão. Cada regra recebe apenas os resultados conhecidos no instante de emitir o seu voto. O motor expõe a decisão, a regra, a contagem de observações, os erros e os custos na previsão, no plano de capacidade e na proveniência. A utilização crítica é recusada.

Na [prova suplementar de Q01](../benchmarks/qualification-060.md#q01-suplementar--alertas-com-custos-definidos-antes-da-prova), o novo modo detetou mais 24 de 875 eventos em Tétouan, com mais 74 falsos alarmes. Na siderurgia detetou apenas dois de onze eventos. As regras isoladas venceram a equipa em ambas as origens pelo custo principal. A [reconstrução independente](../benchmarks/results/energy-audit.json) confirmou as 15 804 decisões. Também reproduziu dez inversões ao tornar uma omissão mais cara. A [revisão dos desacordos](../benchmarks/results/energy-conflicts.json) mostra a perda de cobertura ao exigir unanimidade dos membros. O modo continua experimental.

A [regressão diária desta versão](../benchmarks/results/daily-energy.json) passou 630 verificações. Houve 498 respostas completas (79,05%), 98 parciais e 34 esclarecimentos. A seleção e a precisão foram de 100% nos 498 pedidos elegíveis. Os 596 resultados tinham rasto, sem modelos nem geração. A [instalação completa](../benchmarks/results/offline-energy.json) passou 222 testes com pesos locais, 130 dependências fixadas e reversão em isolamento de rede. Os três perfis reduzidos passaram 215 testes do motor e 219 de avaliação com o mesmo pacote de desenvolvimento, ainda com versão 0.5.1.

### Consistência entre cenários de custo

O motor assinala inversões em `alert_selection.price_conflict` e permite pedir `inputs.alert_selector="brier"` para fixar uma única regra antes de aplicar os custos. Na [repetição das 5 268 janelas](../benchmarks/results/energy-stability.json), a opção eliminou as dez inversões e reduziu o custo conjunto a preço cinco de 400 para 381. A preço vinte subiu de 872 para 986. A [análise](../benchmarks/qualification-060.md#seleção-por-brier-nas-mesmas-janelas) mantém os dois casos separados. Falta evidência independente em eventos raros. A seleção habitual por custo permanece disponível.

A [regressão](../benchmarks/results/daily-brier.json) repetiu os 630 resultados esperados e as mesmas contagens de respostas completas, parciais e esclarecimentos. A [instalação com pesos e reversão](../benchmarks/results/offline-brier.json) passou 225 testes. A [matriz local](#matriz-local-de-compatibilidade) passou os 218 testes do motor aplicáveis e os 220 de avaliação em cada um dos três ambientes.

### Medições diretas nos 35 contratos

O [mapa de cobertura](../benchmarks/readiness.md) tem medições por `ask` ou `analyze` nos 35 contratos. O [CSV por medição](../benchmarks/results/decision-coverage.csv) preserva as divisões, os denominadores, as falhas, a precisão, a cobertura e o custo por acerto. Os registos de desenvolvimento, as repetições, os diagnósticos e as avaliações permanecem identificados separadamente. A cobertura de interfaces permite localizar lacunas de qualificação.

- O [consumidor de relatórios](../benchmarks/results/report-audit.json) conferiu 136 matrizes de confusão com verificação independente e 130 pares de quantis elegíveis.
- O [consumidor de descritores](../benchmarks/results/manifest-audit.json) comparou os 130 ficheiros instalados, incluindo alterações controladas em memória, e pesquisou a tabela gerada em PT e EN.
- O [cliente de faturas](../benchmarks/results/invoice-currency.json) usa uma restrição de domínio opcional. Das 31 faturas de exemplo, 29 ficaram completas e duas parciais. O modo anterior continua disponível sem alteração.
- A [pesquisa visual](../benchmarks/results/image-index.json) recuperou 28 acertos e perdeu seis face ao CLIP na primeira posição. As categorias do detetor isolado deram melhor nDCG@10 com todas as classes. Há um caso interrompido em cada método e falta o custo total.
- A [pesquisa de funções](../benchmarks/results/api-search.json) mediu as duas famílias de vetores, reordenação, pesquisa semântica, classificação e pesquisa literal. A concordância entre Jina e mMARCO preservou um erro comum. O cliente não executa código candidato.

### Nova comparação com custo de erro definido antes da prova

O [ensaio de custo](../benchmarks/results/link-cost.json) fixou um erro como equivalente a dez omissões. Nos 1 383 pares de três outros catálogos, a cascata obteve perda 164, a atribuição global 171 e o E5 228. A cascata empatou com E5 na Calculadora e perdeu para a atribuição global no Ark. Ao retirar 284 traduções, a atribuição global ganhou nas três origens. A [verificação por fonte](../benchmarks/results/link-cost-audit.json) encontrou nove erros evitados à custa de 43 acertos líquidos perdidos face à cascata. A precisão agregada melhorou e a cobertura desceu de 73,97% para 70,21%.

A [análise de sensibilidade](../benchmarks/qualification-060.md#custo-de-uma-tradução-errada) mostra que o ponto de equilíbrio entre os dois métodos depende das faltas. Nem a composição dos catálogos futuros nem o custo relativo dos erros podem ser inferidos a partir do número de pares. A utilização automática exige confirmação independente das condições observáveis antes do pedido.

### Entrega experimental da restrição de moeda

A opção [`inputs.invoice_currency`](engine.md#invoice-currency-constraint-in-the-development-build) está disponível na descoberta e na pré-visualização. Exige o mesmo código em cada montante reconhecido. A [repetição](../benchmarks/results/invoice-currency.json) usa os mesmos exemplos da análise inicial e não qualifica uma política automática. A [regressão local](../benchmarks/results/daily-invoice.json) cumpriu os 635 resultados esperados. Foram 502 completos, 99 parciais e 34 esclarecimentos. A seleção e a precisão foram de 100% nos 502 elegíveis. Os 601 resultados tinham rasto. Não houve carregamentos de modelos nem geração.

A [instalação isolada](../benchmarks/results/offline-invoice.json) passou 230 testes com as 130 dependências fixadas, acesso aos pesos locais e reversão verificada. A primeira execução reduzida em Python 3.11 revelou uma diferença no último algarismo de uma média entre três origens. A soma com `math.fsum` e um teste de cancelamento numérico permitem reproduzir o mesmo relatório nas três versões de Python. Mantiveram-se os critérios e as decisões de revisão.

### Seleção por custo de uma ligação falsa

O [modo adaptativo](engine.md#cost-sensitive-alignment-in-the-development-build) é opcional. O pedido indica quantas omissões equivalem ao custo de um erro. A pré-visualização devolve a identidade da calibração, ambas as revisões e as famílias de ligações admissíveis. O executante verifica a revisão instalada antes de inferir e as assinaturas das representações ao receber as matrizes. Qualquer divergência invalida o resultado. O perfil normal mantém E5 e o modo recíproco.

A [calibração](../src/model_pool_mcp/alignment_profile.json) usa seis aplicações de desenvolvimento. Contámos uma vez cada mensagem por tipo de ligação e aplicação. Um erro em qualquer das duas vistas conta como erro. Omitimos cada aplicação à vez, exigimos precisão observada de pelo menos 98% nas restantes e dividimos os acertos pelo número de erros acrescido de um. O limite é o menor quociente inteiro dos seis grupos.

| Tipo de ligação | Acertos | Avaliadas | Custo máximo admitido |
|---|---:|---:|---:|
| Consenso estrito | 1 120 | 1 120 | 805 |
| Âncora do E5 sem veto estrito | 222 | 223 | 68 |
| Atribuição global depois das âncoras | 701 | 705 | 109 |
| Média centrada com reciprocidade no E5 e extremos livres | 69 | 69 | 52 |
| Apenas média centrada | 44 | 75 | Excluído |

Estes limites são empíricos. A mesma mensagem pode mudar de tipo entre vistas. Os totais não são populações independentes e o erro adicional não é um intervalo de confiança. A [verificação automática](../tests/test_adaptive_alignment.py) cobre 6 561 pares de matrizes de duas linhas e duas colunas, cinco níveis de custo e troca das colunas. Uma subida de custo só pode retirar ligações. A partir de 110 dispensa-se o cálculo da atribuição global e acima de 805 há abstenção antes de inferir. Os dois modelos continuam obrigatórios para qualquer aceitação, incluindo o veto de conflitos.

### Instalação do modo adaptativo e repetição da compilação

Na primeira instalação limpa um teste de consenso recebeu um simulador sem o par de retorno de `resolve`. A falha ficou registada localmente. Corrigimos o simulador em [test_graph.py](../tests/test_graph.py). As fontes do motor eram idênticas nas duas instalações. Na [segunda instalação](../benchmarks/results/offline-adaptive.json) passaram os 237 testes com pesos locais, 130 dependências fixadas, CLI, stdio e reversão em Python 3.12. A [auditoria diária](../benchmarks/results/daily-adaptive.json) passou 645 pedidos, dos quais 510 completos, 101 parciais e 34 esclarecimentos. Todos os 611 resultados tinham rasto. Não houve carregamentos de modelos nem geração nesta auditoria de regressão.

As duas compilações normais deram hashes diferentes apesar de os 51 ficheiros internos coincidirem. As datas ZIP variaram. A [reconstrução](../benchmarks/results/rebuilt-adaptive.json) fixa `SOURCE_DATE_EPOCH=1797638400`, usa diretórios de trabalho e caches distintos e varia `PYTHONHASHSEED` entre 1 e 877. Os dois arquivos resultantes têm SHA-256 `0d8cc9533178d874c45d5fd95d0f92fbe7d70db2ff0079c4361d6e44a4074031`. Cada entrada coincide com o pacote testado, inclusive `RECORD`. Este ensaio usa a mesma estação e o mesmo ambiente de construção. Falta a repetição independente.

Para repetir, fornecer a pasta de uma instalação offline com o ambiente preservado, o relatório dessa instalação e uma pasta de destino nova dentro de `artifacts`. O [verificador](../benchmarks/rebuild_wheel.py) confere o hash da distribuição testada, a reversão e o backend antes de reconstruir.

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/rebuild_wheel.py \
  "$PASTA_DA_INSTALACAO" benchmarks/results/offline-adaptive.json \
  artifacts/benchmarks/repeticao-adaptativa
```

### Abstenção em alinhamentos sem apoio suficiente

A opção experimental [`alignment_guard`](engine.md#when-two-lists-might-have-no-translations-in-common) exige o modo adaptativo, o preço do erro e as duas revisões fixadas. Recusa cedo os blocos demasiado pequenos. Nos restantes, usa os vetores calculados no pedido para medir o consenso antes de chamar o otimizador. A remoção de pares com pouco apoio deixa as posições livres sem escolher substitutos. O filtro não chama modelos adicionais. O pedido de risco crítico continua a exigir verificação independente.

Uma prova com duplicados detetou que a resposta de diagnóstico de `ask` revelava evidências intermédias de um alinhamento recusado. A correção alinha a resposta com `analyze` para este objetivo e conserva custos conhecidos no rasto. A [regressão diária](../benchmarks/results/daily-overlap.json) passou os 645 pedidos, com 510 respostas completas, 101 parciais e 34 esclarecimentos. Todos os 611 resultados tinham rasto. A [instalação limpa](../benchmarks/results/offline-overlap.json) passou 242 testes e a reversão. A [reconstrução](../benchmarks/results/rebuilt-overlap.json) com época fixa produziu duas cópias idênticas ao pacote testado, incluindo os metadados ZIP. A prova de reprodução abrange uma estação.

### Confirmar a identidade do motor

O [recibo de desenvolvimento](../benchmarks/results/source-grantwatch.json) relaciona os ficheiros do motor com os testes, a matriz, as interfaces e os ensaios de revogação. A conferência de fontes funciona sem pesos. A opção `--wheel` também verifica o conteúdo do ficheiro local.

```sh
.venv/bin/python benchmarks/reuse_check.py
.venv/bin/python benchmarks/reuse_check.py --wheel "$WHEEL_A_VERIFICAR"
```

O [verificador](../benchmarks/reuse_check.py) recusou o pacote anterior no controlo negativo. O [recibo de entrega anterior](../benchmarks/results/delivery-interfacepack.json) continua associado à árvore de `naturalview`, incluindo a prova de reversão e os 614 testes desse momento. O [recibo atual](../benchmarks/results/delivery-grantwatch.json) liga a instalação limpa ao pacote, à matriz e às provas com e sem pesos. O [verificador atual](../benchmarks/grantwatch_delivery.py) recusou o pacote base e as [17 adulterações em memória](../benchmarks/results/controls-grantwatch.json). Os hashes pressupõem um repositório de confiança.

### Estatística sob contenção

Uma verificação adicional de `check.py --stdio` terminou com a indicação genérica `stats`. A repetição no mesmo ambiente e a execução com armazenamento isolado passaram. A resposta original não foi preservada, pelo que a causa ficou por determinar.

O [diagnóstico de admissão](../benchmarks/admission_stats.py) usa num servidor stdio a mesma lista de cinco valores de P01. Outro processo ocupa alternadamente o recurso geral e o reservado a operações nativas. São doze ciclos com a configuração habitual e doze com `MODEL_POOL_NATIVE_SLOT=1`, sem espera nem repetição automática. Os [resultados](../benchmarks/results/admission-stats.json) reproduziram-se numa segunda execução sem rede.

| Configuração | Recurso geral ocupado | Recurso nativo ocupado | Após libertação |
|---|---:|---:|---:|
| Habitual | 12 respostas `busy` | 12 cálculos corretos | 24/24 corretos |
| Reserva nativa | 12 cálculos corretos | 12 respostas `busy` | 24/24 corretos |

As 48 pré-visualizações passaram durante a ocupação. As 24 recusas identificaram a fase de admissão sem passos cobrados, modelos, geração ou resultados. As 24 chamadas iniciais com os recursos livres devolveram a média e a mediana corretas. A contenção pode produzir a mesma falha genérica do verificador. Para verificar o contrato isoladamente, indicar em `MODEL_POOL_HOME` uma pasta vazia já existente do projeto.

```sh
PYTHONPATH=src unshare --map-current-user --net .venv/bin/python benchmarks/admission_stats.py 2>artifacts/benchmarks/admission-stats.log | cmp - benchmarks/results/admission-stats.json
```

O novo [diagnóstico de pré-verificação](../benchmarks/preflight.py) conserva as asserções de `check.py --stdio`. Com o recurso geral ocupado num armazenamento temporário de teste, `--shared` devolveu código de saída 1 e assinalou `busy` na admissão, com o mesmo código no rasto. No mesmo instante a variante com pasta própria passou. Após a libertação, a verificação partilhada passou também. Os dois resultados positivos coincidiram com [P01](../benchmarks/results/stdio-051.json). Os [comandos](../benchmarks/README.md#reproduzir-a-partir-da-raiz-do-projeto) separam o teste isolado da disponibilidade do armazenamento do projeto.


### Previsão e deteção de interrupções num novo consumidor

O [ensaio de mobilidade](../benchmarks/qualification-060.md#previsão-da-procura-e-interrupções-de-serviço) reutilizou o mesmo motor em Washington e Seul. As 672 análises coincidiram com os pedidos em português e inglês e passaram a [recontagem](../benchmarks/results/mobility-audit.json). Os 22 controlos pela CLI coincidiram e as 22 tentativas críticas foram recusadas. A [primeira matriz de mobilidade](../benchmarks/results/delivery-mobility.json) incluiu nove testes novos no avaliador. A [repetição](../benchmarks/results/delivery-alerts.json) acrescentou dois testes para a revisão de alertas e dois para as bandas de previsão com o mesmo wheel de mobilidade.

Em ambas as cidades, a equipa habitual reduziu o erro diário face aos participantes isolados. Repetir a semana anterior estimou melhor o pico do que os cinco modos diretos. O ensaio de alertas ultrapassou os 98% de precisão num período de procura quase sempre acima do limite. Alertar sempre teria custado menos. A [análise posterior de sensibilidade](../benchmarks/results/mobility-sensitivity.json) confirma a necessidade de incluir controlos constantes e medir semanas com e sem excessos antes de escolher um perfil. A concordância de dois detetores perdeu as únicas duas interrupções detetadas por um deles. Mantêm-se os perfis experimentais.

A [revisão posterior](../benchmarks/qualification-060.md#quando-um-alerta-acrescenta-valor) exige exemplos das duas classes e custo inferior às decisões constantes em todas as origens para o custo de omissão cinco. Doze das 14 medições perderam para pelo menos uma das decisões constantes. Os dois modos de Tétouan venceram ambas e falharam o limiar de precisão. O controlo adicional limita a revisão de candidaturas. Não modifica os critérios individuais, o protocolo selado ou o motor.

A [cobertura conjunta dos sete dias](../benchmarks/qualification-060.md#cobertura-de-um-dia-e-de-uma-semana-inteira) ficou abaixo de metade das semanas completas nas duas cidades com o modo habitual. Usar o percentil 90 dos máximos semanais das últimas 12 semanas para recalibrar o intervalo aumentou a cobertura e piorou a pontuação diária de `rolling` nas duas origens. O diagnóstico permanece fora do motor.

### Localização de células e reutilização de texto incompleto

Na [prova do boletim da EIA](../benchmarks/qualification-060.md#reconciliação-de-tabelas-anuais-da-eia) cruzámos 128 leituras de páginas com 20 tabelas de referência, uma de desenvolvimento e 19 de avaliação. A combinação de texto e imagem acertou em 1 765 células, mais 644 do que a leitura do texto. A precisão foi de 97,95% com cobertura de 58,22%. A [verificação independente](../benchmarks/results/bulletin-audit.json) confirmou as páginas e as contagens. O diagnóstico posterior de casas decimais requer validação externa. Os oito registos da prova inicial ficam no canal conjunto com o avaliador.

**Correção do motor.** A passagem de texto entre operações podia perder o aviso de truncagem da leitura. A [pesquisa no mesmo DOCX longo](../benchmarks/qualification-060.md#limites-da-extração-reutilizada) passou de uma contagem incompleta com sucesso para uma recusa antes de pesquisar. A leitura simples de imagem devolve o texto disponível, marca o resultado parcial e avisa em PT/EN. A camada que reutiliza as páginas exige agora que todas as fontes estejam completas. A [repetição](../benchmarks/results/office-cutoff.json) com os extratores reais confirmou a recusa em DOCX, XLSX e PPTX.

A primeira compilação modificou o formato interno da extração que o alinhamento consumia. A instalação de teste registou 26 falhas e um erro e reverteu para a referência. Corrigimos o contrato e verificámos também as duas ordens de uma fonte completa e outra truncada. Os [247 testes com pesos e a reversão](../benchmarks/results/offline-bulletin.json) passaram na nova instalação. As [duas reconstruções](../benchmarks/results/rebuilt-bulletin.json) coincidiram byte a byte com o wheel testado. Na [regressão local](../benchmarks/results/daily-bulletin.json), os 650 pedidos cumpriram o resultado esperado, com 514 respostas completas, 102 parciais e 34 esclarecimentos. Os 616 resultados tinham rasto. A cobertura de respostas completas foi de 79,08% e não houve carregamentos de modelos ou geração. A população muda com os ficheiros do projeto.

### Transferência da verificação de tabelas

A [prova do BEA](../benchmarks/qualification-060.md#transferência-das-regras-de-leitura-para-o-bea) mostrou que o ganho da EIA depende da publicação. Nas duas edições de 2025, a leitura nativa acertou nas 328 divergências entre texto e OCR. A condição de formato proposta na EIA perdeu mais 172 acertos além dos conflitos. A cobertura numérica passou de 64,68% para 56,86%. Mantivemos o critério de igualdade fixado e publicámos também [as diferenças para o XML bruto](../benchmarks/results/yearbook-audit.json).

Após as perdas na captura do PIB, o [coletor](../benchmarks/page_capture.py) passou a registar individualmente cada tentativa do novo ensaio. Uma falha sem medição de memória mantém o código de erro e o pico desconhecido. Nos testes, uma segunda tentativa no mesmo destino foi recusada antes da chamada e um sucesso sem pico foi rejeitado.

Na [transferência temporal](../benchmarks/results/yearbook-transfer.json), separar as tabelas por sequências completas de números de linha recuperou 288 células. Em 2 352 posições, a cobertura foi de 76,19% e a precisão das 1 792 respostas aceites foi de 100% pela referência fixada. A [verificação por posição](../benchmarks/results/yearbook-confirm.json) confirmou as propostas e recuperou depois da pontuação as 560 lacunas. A entidade editora é a mesma. O próximo teste deve comparar leitores que preservem a posição das linhas e dos títulos quando há tabelas com dimensões iguais. O motor, o wheel e a política de seleção mantêm-se inalterados.

### Leitura por posição e limite de fios

A opção experimental [`page_order="rows"`](engine.md#reading-horizontal-pdf-rows) agrupa palavras pelas coordenadas do PDF e referencia cada linha por caixa e intervalo de texto. O pedido exclui a via de OCR, recusa páginas sem camada de texto e preserva a leitura habitual por defeito. A [comparação em 25 páginas](../benchmarks/results/spatial.json) mostrou ganhos e perdas. A estratégia condicional simulada no consumidor resolveu 560 posições adicionais e atingiu 75,28% de cobertura numérica. A leitura sempre por posição perdeu 456 acertos anteriores. Os oito registos são conjuntos. Não houve promoção de perfil.

Uma falha na instalação com limite OpenMP de um fio revelou que o executante podia pedir dois. O [diagnóstico](../benchmarks/results/thread-audit.json) reproduziu dez falsos sucessos em 40 chamadas de voz. A admissão passou a respeitar `OMP_THREAD_LIMIT` e a impressão digital inclui o limite. Os executantes e o validador recusam transcrições só com símbolos ou espaços. A avaliação repetida obteve 40/40 ocorrências da palavra esperada.

Os 252 testes com pesos passaram na [instalação com limite externo de um fio](../benchmarks/results/offline-rows-limited.json) e na [instalação com verificação da rede antes e depois](../benchmarks/results/offline-rows.json). Ambas reverteram. As [reconstruções](../benchmarks/results/rebuilt-rows.json) reproduziram o mesmo wheel testado. Durante a validação, alterações paralelas aos programas de instalação invalidaram a conferência das provas antigas. Separámos as opções de candidatura nos [programas próprios](../benchmarks/access-060.md#edições-para-testar-a-ordem-das-linhas) e confirmámos os hashes históricos. A versão continua experimental.

A [regressão diária](../benchmarks/results/daily-rows.json) passou 655 casos, com 518 respostas completas, 103 parciais e 34 esclarecimentos. Os 621 resultados tinham rasto. A cobertura de respostas completas foi de 79,08%. Não houve geração nem carregamento de modelos. O conjunto depende dos ficheiros presentes no projeto.

### Validação local da candidata 0.6.0rc1

A [candidata local](../benchmarks/results/candidate-060rc1.json) usa uma cópia da árvore anterior à opção `margin`. O [verificador](../benchmarks/candidate_audit.py) compara os 46 ficheiros do pacote com o [recibo dessa árvore](../benchmarks/results/delivery-rows.json) descontando apenas a versão em `__init__.py`. As duas compilações do RC deram o SHA-256 `3dfd745909be5683ccd018f1c5e93bac8733c10aea8192819324575dfcbba92b`. A instalação limpa em Python 3.12 com 130 dependências passou 252 testes com pesos. A referência 0.5.1 antes e depois da reversão coincidiu. O pacote ativo continua na versão de referência.

As execuções iniciais em paralelo, com afinidade fixa, ficaram presas no teste de risco mínimo via stdio. Uma primeira repetição em série passou o motor, mas a avaliação detetou uma cópia com alterações nos adaptadores históricos e relatórios desatualizados. A repetição com os adaptadores separados, sem afinidade fixa e com limite de 300 segundos por versão, passou nos três ambientes. Os relatórios de [3.11](../benchmarks/results/ci311-060rc1.json), [3.12](../benchmarks/results/ci312-060rc1.json) e [3.13](../benchmarks/results/ci313-060rc1.json) mostram 245 testes do motor aprovados, sete omitidos e 331 testes de avaliação aprovados em cada perfil reduzido. O [executor](../benchmarks/candidate_ci.py) compara todo o contrato histórico stdio com a versão da candidata, verifica os bytes instalados e corre as suítes sem acesso à rede externa. Estes resultados locais deixam em aberto a CI remota e outra máquina.

Dois ensaios separados usaram o código fonte da mesma fase. A [recuperação de fornecedor](../benchmarks/results/provider-recovery-final.json) cobriu cinco condições em PT e EN. A via normal manteve o E5. A ausência ou exclusão do E5 levou ao MiniLM de investigação no ambiente isolado, com assinatura vetorial distinta. A ausência dos dois e o limite de 256 MiB levaram a recusas. A escolha de outro fornecedor exige reconstruir o índice no espaço correspondente.

O [ensaio de pressão](../benchmarks/results/resident-pressure-measured.json) colocou dois consumidores, três ligações e um processo de carga num único CPU lógico. Nas quatro janelas de 30 segundos, terminaram dentro do prazo 16, 7, 8 e 17 pedidos, respetivamente sem carga, com carga, com carga e sem carga. Mais três pedidos por janela terminaram após o limite. Os dois consumidores receberam respostas em todas as janelas. Não houve recusa por ocupação nem exposição dos marcadores. A latência p95 do consumidor com lotes de oito textos subiu de 6,97–7,45 s para 14,64–15,14 s. A amostra mede contenção local num CPU e deixa por provar o comportamento em máquinas e cargas distintas.


### Margem, orçamento e reutilização no motor em desenvolvimento

A [comparação direta](../benchmarks/qualification-060.md#precisão-e-custo-em-três-aplicações-inéditas) encontrou 154 acertos entre 155 propostas com `inputs.alignment_guard="margin"`. Cumpriu o limiar por aplicação e evitou qualquer aceitação nas vistas disjuntas. A cobertura desceu para 54,20% e a perda subiu de 84 para 87 face a `overlap`. A configuração continua experimental.

O [orçamento da pré-visualização](operations.md) passou a contar as passagens dos dois textos autorizados, os lotes por modelo e o trabalho condicional da revisão. O [diagnóstico de 54 pedidos](../benchmarks/results/step-preview-after.json) conciliou os 1 110 passos cobrados. A [instalação completa](../benchmarks/results/offline-steps.json) passou 257 testes com pesos e a reversão. A [reconstrução](../benchmarks/results/rebuilt-steps.json) reproduziu o pacote byte a byte. A [regressão local](../benchmarks/results/daily-steps.json) passou 655 casos, com 518 completos, 103 parciais e 34 esclarecimentos, sem modelos nem geração.

A [partilha entre transcrição e pesquisa](../benchmarks/qualification-060.md#partilha-de-evidência-entre-transcrição-e-pesquisa) poupou 48,94% do tempo de análise em 24 excertos. As localizações coincidiram, mas a descodificação adaptativa variou num excerto. A [recuperação com um segundo modelo](../benchmarks/results/speech-handoff.json) melhorou os oito casos extremos face à recusa. Neste ensaio, a segunda chamada ficou a cargo do cliente. A comparação integral é retrospetiva e mantém a escolha automática inalterada.


### Recuperação de fala dentro do motor

O [modo opcional para áudio em português](engine.md#portuguese-audio-recovery) passou do cliente de ensaio ao motor comum. A pré-visualização mostra a dependência condicional. Um único pedido pode transcrever e pesquisar, em qualquer ordem. Só uma recusa por repetição autoriza o segundo reconhecimento. O prazo, a reserva de passos, as exclusões, a memória e o acesso ao ficheiro continuam a valer. Se o motor recusar as duas tentativas, não apresenta palavras, ocorrências ou evidências intermédias.

Nos [16 excertos conhecidos](../benchmarks/qualification-060.md#recuperação-de-fala-no-motor), as oito recusas tiveram uma segunda transcrição aceite e nenhum dos oito controlos exigiu outra tentativa. Nos [14 excertos brasileiros](../benchmarks/qualification-060.md#transferência-da-recuperação-para-português-do-brasil), a equipa ficou sempre pelo Base. O Small sozinho acertou mais uma contagem de texto. A opção continua experimental. O [diagnóstico de reuniões](../benchmarks/qualification-060.md#m05--contexto-em-torno-das-intervenções) identificou uma diferença entre cobrir mais intervenções inteiras e localizar pelo menos parte de cada uma. A expansão do contexto continua no avaliador.

A [regressão diária](../benchmarks/results/daily-rescue.json) passou 655 casos sem carregamentos de modelos ou geração. Houve 518 respostas completas, 103 parciais e 34 esclarecimentos. A [instalação limpa](../benchmarks/results/offline-rescue.json) passou 266 testes com pesos e reverteu para a referência. As [duas reconstruções](../benchmarks/results/rebuilt-rescue.json) coincidiram byte a byte com o pacote testado. Estes ensaios usam o pacote de desenvolvimento local, que mantém a versão declarada 0.5.1. O recibo anterior da 0.6.0rc1 continua a identificar a árvore que testou.

### Leitura de contexto, isolamento e migração

O [motor](engine.md#ordered-reading-lists) permite preservar a ordem da fonte ao apresentar passagens vizinhas. O consumidor escolhe um limite e quantos resultados servem de âncora. Um empate que afete a seleção provoca uma recusa. A opção de dividir passagens longas para o codificador mantém limites por fragmento e uma identidade de representação distinta. A consulta continua sujeita ao limite original. As duas opções são independentes. A [comparação em 48 artigos](../benchmarks/qualification-060.md#leitura-de-artigos-do-squad) não justifica mudar o comportamento habitual.

No [ensaio de isolamento](../benchmarks/results/context-isolation.json), dois consumidores partilharam o armazenamento com políticas diferentes. O motor recusou os quatro acessos cruzados. O processo ativo terminou 104 ms após o pedido de cancelamento. Verificámos a ocupação da vaga, a revogação durante a execução e duas recuperações. As 20 passagens longas produziram 40 fragmentos no codificador. Nenhum marcador do outro consumidor apareceu nas saídas observadas. O alcance desta prova limita-se aos cinco contextos conferidos, às autorizações e às superfícies exercitadas.

Na [comparação de migração](../benchmarks/results/context-migration.json), os dois wheels declaram 0.5.1. As somas SHA-256 e os 32 e 46 ficheiros instalados, respetivamente, distinguem a referência e a versão em desenvolvimento. Os 35 contratos coincidiram nos campos antigos verificados e na sequência de capacidades e condições planeadas por CLI e MCP. As cinco execuções determinísticas, incluindo uma otimização crítica verificada, e as duas instruções PT e EN deram resultados e passos idênticos. Ambos recusaram a referência revogada. A versão original recusou a opção nova, que o motor de desenvolvimento anuncia e aceita. O catálogo passou a indicar a família dos 35 contratos. O ensaio compara amostras sintéticas sem inferência e não cobre toda a semântica de cada operação.

A [regressão diária](../benchmarks/results/daily-reading.json) voltou a passar 655 casos, com 518 entregas completas, 103 parciais e 34 esclarecimentos. A [instalação limpa](../benchmarks/results/offline-reading.json) passou 273 testes com pesos e reverteu para o pacote anterior. As [reconstruções](../benchmarks/results/rebuilt-reading.json) reproduziram o [wheel da prova de leitura](../benchmarks/results/delivery-reading.json).
### Custos de recusas e limite da pesquisa literal

O processo ONNX agora confirma quando já carregou um codificador que depois recusou uma entrada demasiado longa. O motor contabiliza o custo e conserva o modelo fora da evidência de resposta. Na [repetição de 16 artigos](../benchmarks/results/encoder-meter.json) houve 30 carregamentos. Os dois controlos usaram só E5. Os 14 casos antes sem contagem usaram E5 e MiniLM, com 18,935 segundos acumulados no segundo codificador recusado. Houve 12 entregas e duas abstenções nestes 14 casos. Mantiveram-se os estados, passos, localizações e participantes. A [primeira instalação](../benchmarks/results/offline-meter.json) passou 276 testes com pesos. O diagnóstico mediu custos de novas execuções e não substitui os custos históricos.

A [regressão seguinte](../benchmarks/results/daily-meter-initial.json) passou 650 dos 655 casos. Cinco instruções de contagem e pesquisa pediram esclarecimento quando este documento atingiu 101 204 carateres em 104 050 bytes. O ficheiro cabia no limite de bytes mas ultrapassava a restrição de carateres das operações com modelos. Para ficheiros de texto UTF-8, pedidos exclusivamente de contagem e pesquisa literal passaram a usar todo o limite existente de 400 000 bytes. Os pedidos mistos e os limites das restantes operações não mudaram.

A [prova anterior](../benchmarks/results/exactfile-meter.json) e a [prova corrigida](../benchmarks/results/exactfile-exactfile.json) usaram as mesmas cinco instruções e os mesmos bytes nos pacotes instalados. As cinco respostas completas conferem com a contagem independente e a posição dos títulos. O MCP aceitou 100 000, 100 001 e 400 000 bytes, com resultados idênticos na CLI, e recusou 400 001 sem devolver contagens parciais. O ensaio anterior só aceitou 100 000. Nenhum caso carregou modelos ou gerou texto.

Na [regressão completa](../benchmarks/results/daily-exactfile.json) passaram 655 pedidos com 518 entregas completas, 103 parciais e 34 esclarecimentos. A composição do código e dos testes influencia esta bateria. A comparação com entradas idênticas limita-se à prova dos dois pacotes. A [instalação limpa](../benchmarks/results/offline-exactfile.json) passou 280 testes com pesos e reverteu para a referência. As [reconstruções](../benchmarks/results/rebuilt-exactfile.json) deram o mesmo wheel da [matriz local](#matriz-local-de-compatibilidade).

### Elegibilidade de uma equipa para revisão

A [qualificação](../src/model_pool_mcp/qualification.py) bloqueia falhas de execução na candidata e no controlo, mesmo quando os acertos entre decisões aceites parecem suficientes. Exige um tempo total positivo para avaliar custo e rejeita totais inferiores ao percentil 95 observado. Quando dois pares atribuem métricas com o mesmo nome a avaliadores diferentes, a revisão conjunta devolve ganhos desconhecidos e indica a incompatibilidade.

Numa [prova da CLI anterior](../benchmarks/results/eligibility-exactfile.json), cinco de nove alterações inválidas a cópias de seis medições ainda permitiam avançar para revisão. A [repetição com o pacote corrigido](../benchmarks/results/eligibility-eligibility.json) impediu as nove e preservou a comparação de controlo. Nenhuma entrada alterada foi guardada no registo. O ensaio histórico de faturas mantém os seus 13 acertos e 17 falhas em 31 exemplos, agora com a falha de execução expressa entre os motivos de bloqueio.

O [controlo de transferência](../benchmarks/readiness.md#transferência-das-candidaturas-em-revisão) compara cada origem com as referências e variantes disponíveis. A cascata mantém uma candidatura restrita aos catálogos completos. Ficou abaixo da precisão exigida em GNOME Contacts e Konsole quando se retiraram traduções. O [ensaio de perguntas paralelas](../benchmarks/qualification-060.md#perguntas-sobre-o-mesmo-assunto) mostra também como a concordância pode confundir tema e identidade. A revisão não altera a configuração do servidor.

A [regressão](../benchmarks/results/daily-eligibility.json) passou 655 pedidos com 518 entregas completas, 103 parciais e 34 esclarecimentos. A [instalação isolada](../benchmarks/results/offline-eligibility.json) passou 283 testes com pesos e a reversão. As duas [reconstruções](../benchmarks/results/rebuilt-eligibility.json) produziram um pacote idêntico, byte a byte, ao testado, nesta máquina.


### Dependências e custo das recusas

O [catálogo](../src/model_pool_mcp/catalog.py) expande cada cadeia de dependências até às folhas e visita cada componente uma vez. A descoberta e a seleção descartam ramos incompletos, cíclicos, desativados ou sem suporte de instalação. A preparação administrativa deteta ciclos antes de iniciar transferências. A ordem das dependências é usada para os planos, a execução e o rasto. As exclusões explícitas do consumidor continuam a aplicar-se antes de escolher um fornecedor.

Num catálogo sintético com três níveis e uma alternativa, o [pacote anterior](../benchmarks/results/dependencies-eligibility.json) escolhia sempre o fornecedor de menor memória, mesmo com a última dependência ausente, desativada, desconhecida ou num ciclo. O [pacote seguinte](../benchmarks/results/dependencies-providerdeps.json) escolheu a alternativa válida nos quatro casos e manteve a cadeia válida no controlo. A [instalação intermédia](../benchmarks/results/offline-providerdeps.json) passou 286 testes e a reversão. A prova de recuperação em GLiNER tem dois níveis reais. Em ambas as versões, o servidor recusou a ausência e a exclusão, depois extraiu uma entidade na posição esperada com as revisões do modelo e da dependência.

A recuperação revelou uma lacuna na medição. O [rasto anterior](../benchmarks/results/admission-cost-providerdeps.json) comunicava custo desconhecido quando faltava o modelo, a qualidade não chegava ou a memória era insuficiente. Apenas a exclusão explícita indicava zero carregamentos. Agora o motor distingue uma recusa emitida durante a seleção de uma falha comunicada depois de iniciar o processo. Uma recusa preserva o custo das operações anteriores. Uma falha do processo com o mesmo código continua a admitir custo desconhecido.

Na [repetição pela CLI e pelo MCP](../benchmarks/results/admission-cost-admittrace.json), cada uma das quatro recusas consumiu um passo e zero carregamentos. O pedido permitido voltou a carregar o GLiNER uma vez. A [instalação limpa](../benchmarks/results/offline-admittrace.json) passou 289 testes com pesos e a reversão no mesmo anfitrião. As duas [reconstruções](../benchmarks/results/rebuilt-admittrace.json) coincidiram com o pacote testado. A [regressão](../benchmarks/results/daily-admittrace.json) voltou a passar os 655 pedidos com 518 entregas completas, 103 parciais e 34 esclarecimentos. A [reprodução](../benchmarks/access-060.md#dependências-de-fornecedores-e-custo-de-recusa) não exige um serviço externo.

### Ganho de uma equipa escolhida antes de ver o resultado

O [balanço](../benchmarks/results/team-value.json) separa a melhor equipa conhecida depois da avaliação da escolha feita com os resultados de outras aplicações do mesmo ensaio. A [análise](../benchmarks/qualification-060.md#quanto-vale-acrescentar-outro-codificador) encontrou vantagem auditada em 11 de 21 escolhas simuladas, sete sem vantagem e três falhas de precisão. Exigir ganho nas duas origens anteriores reduziu a cobertura e manteve as três falhas. A [transferência para pedidos de intenção semelhante](../benchmarks/results/intent-pairs.json) atingiu 98,63% de precisão agregada com 10,37% de cobertura e deixou cinco pares falsos na prova disjunta. Estes diagnósticos ficam fora dos critérios de promoção. A matriz `value` reutiliza o pacote de `admittrace` com seis novos testes de avaliação.

### Paragem lexical antes dos codificadores

O [motor de pesquisa](engine.md#optional-early-exit-in-cooperative-retrieval) permite experimentar uma paragem com um único voto BM25 antes de gastar o orçamento em E5 e MiniLM. A opção exige pesquisa cooperativa com uma âncora. A prévia identifica os critérios e os nós condicionais. O resultado regista a decisão, as contagens, os dois melhores valores e as razões para omitir modelos. A remoção de `inputs.retrieval_stop` repõe o percurso habitual. E5 continua a ser o modelo por defeito.

A [comparação em artigos e reuniões](../benchmarks/qualification-060.md#paragem-antecipada-na-pesquisa) encontrou poupança em artigos e falha de transferência em reuniões. A proposta continua experimental. O próximo ensaio deve distinguir localização de evidência e recuperação de um intervalo completo, incluindo um controlo determinístico com o mesmo limite de leitura.

A [regressão diária](../benchmarks/results/daily-lexstop.json) passou 655 casos, com 518 respostas completas, 103 parciais e 34 esclarecimentos. A [instalação limpa sem rede externa](../benchmarks/results/offline-lexstop.json) passou 292 testes com pesos e a reversão. A [reconstrução](../benchmarks/results/rebuilt-lexstop.json) e a [matriz reduzida](#matriz-local-de-compatibilidade) reproduziram a identidade do pacote. Todos os ensaios desta entrega foram executados nesta estação.

### Comparação offline por custo e transferência

O novo modo administrativo [`qualification --select`](operations.md#find-the-least-expensive-sufficient-configuration) compara várias configurações na mesma população e exige repetição entre origens. O operador indica a cobertura e o valor limite da métrica. Pode também limitar o percentil 95 da latência e o pico de memória observados. Cada configuração deve passar todos os critérios em cada origem antes de concorrer pelo menor tempo acumulado. O resultado distingue a falta de repetição e a ausência de alternativas elegíveis. Mantêm-se o comando anterior de revisão por pares, a API do MCP e os perfis ativos.

A [primeira instalação](../benchmarks/results/offline-fitcost.json) passou 296 testes com pesos. Uma [prova adicional](../benchmarks/qualification-060.md#integridade-da-população-comparada) revelou que uma alternativa sem auditoria podia esconder uma diferença entre os denominadores de duas outras alternativas. A correção valida as contagens disponíveis por origem, mesmo quando falta a auditoria do primeiro método. A [repetição pela CLI](../benchmarks/results/selection-audit-peercheck.json) recusou o caso incompatível e reproduziu as 84 escolhas originais.

Na [transferência simulada](../benchmarks/qualification-060.md#escolha-pelo-menor-tempo-observado), o menor custo entre as opções suficientes noutras aplicações produziu oito escolhas válidas em 21, face a nove com E5 fixo. A [prova com 240 mensagens inéditas](../benchmarks/qualification-060.md#atribuição-global-em-três-aplicações-novas) rejeitou a promoção da atribuição global. Falta qualificar a deteção de pares ausentes em várias origens antes de usar este tipo de seleção em inferência.

O [pacote corrigido](../benchmarks/results/offline-peercheck.json) passou 297 testes com pesos e reversão sem rede externa. As [reconstruções](../benchmarks/results/rebuilt-peercheck.json) deram o mesmo arquivo. A [regressão diária](../benchmarks/results/daily-peercheck.json) manteve os 655 resultados esperados, 518 completos, 103 parciais e 34 esclarecimentos. A validação continua limitada a este anfitrião.

### Correspondência de registos com vários campos

O contrato [`inputs.alignment_records`](operations.md#align-records-made-of-unordered-fields) agrupa linhas consecutivas em registos de tamanho fixo. O consumidor escolhe quantas ligações recíprocas exigir, sempre mais de metade dos campos. Cada linha só pode sustentar uma ligação, o que impede aceitar duas correspondências para a mesma entrada. O resultado distingue os campos não usados dos registos sem correspondência e identifica as linhas que sustentam cada proposta. Só admite dois TXT, o perfil adaptativo experimental e a capacidade `align` isolada. O modo é opcional. Para o desativar basta omitir `alignment_records`.

Os [testes do motor](../tests/test_adaptive_alignment.py) cobrem o contrato, fronteiras dos registos, votos, rasto, abstenção e resposta nos dois idiomas. A [repetição com pesos](../benchmarks/results/record-check.json) reconstruiu exatamente as propostas e custos por lote. No [novo consumidor local](../benchmarks/qualification-060.md#catálogo-bilingue-de-aplicações), uma maioria de campos com o E5 obteve maior cobertura e menor tempo que o consenso. A decisão de associar dois registos continua sujeita a revisão.

A [regressão](../benchmarks/results/daily-records.json) manteve os 655 resultados esperados, com 518 pedidos completos, 103 parciais e 34 esclarecimentos. A [instalação limpa](../benchmarks/results/offline-records.json) e a reversão passaram em ambiente sem rede externa, incluindo os 302 testes com pesos. As [duas reconstruções](../benchmarks/results/rebuilt-records.json) foram idênticas ao arquivo instalado. A [matriz local](#matriz-local-de-compatibilidade) e o [recibo](../benchmarks/results/delivery-records.json) referem-se ao mesmo pacote de desenvolvimento neste anfitrião. O pacote mantém a versão declarada 0.5.1.

### Comparação integral em várias cargas

O motor compara registos de até 256 campos por ficheiro ao longo de todas as cargas de cada codificador. A pesquisa guarda a melhor e a segunda melhor pontuações por coluna para testar reciprocidade, empates e margens. Nenhum bloco de 128 campos decide sozinho. A [pré-visualização](operations.md#align-records-made-of-unordered-fields) antecipa as cargas, o orçamento continua a cobrar um passo por 16 campos e as evidências identificam o início de cada sequência. Os restantes modos mantêm o limite de 16 384 pares na matriz.

Os [testes](../tests/test_adaptive_alignment.py) incluem um registo dividido entre duas cargas, duplicados separados pela fronteira, recusas antecipadas e comparação do cálculo incremental com a ordenação completa. O [ensaio bilingue](../benchmarks/results/whole.json) demonstrou estabilidade nas duas novas ordens de cada vista e bloco. O E5 com proposta individual obteve mais quatro acertos do que com a proposta conjunta e o mesmo número de erros. O ensaio permanece diagnóstico.

A [regressão](../benchmarks/results/daily-whole.json) manteve os 655 resultados. A [instalação limpa](../benchmarks/results/offline-whole.json) passou 307 testes com pesos e a reversão no anfitrião local. As [reconstruções](../benchmarks/results/rebuilt-whole.json) coincidiram com o arquivo testado.

### Capacidade e número de artigos

O contrato [`selection_max_items`](operations.md#selection-with-a-capacity-and-an-item-limit) acrescenta uma restrição opcional ao CP-SAT. A pré-visualização indica o máximo pedido e antecipa a recusa quando falta espaço para a prova crítica. A verificação usa contagens descendentes de artigos e continua correta com pesos nulos. Reduz os pesos pelo divisor comum e arredonda a capacidade para baixo. O limite de dois milhões de células aplica-se à tabela com contagem de artigos. Um limite que não restringe a lista mantém o verificador de uma dimensão.

Os [testes](../tests/test_item_limit.py) comparam o resultado com a enumeração de 2 430 casos pequenos, verificam o caminho vetorizado e incluem uma proposta com o peso e valor ótimos que excede o número de artigos. A [revisão dos pacotes](../benchmarks/results/q07-package-review.json) acrescentou quatro medições diretas de diagnóstico à família exata. Nas duas capacidades e nos dois contratos de seleção, todos os ótimos foram confirmados. Os quatro grupos partilham a mesma origem e não contam como quatro replicações.

A [regressão diária](../benchmarks/results/daily-slots.json) passou 660 casos, incluindo 522 completos, 104 parciais e 34 esclarecimentos. A inclusão de um novo ficheiro de testes acrescentou cinco pedidos à partição final, que é construída a partir das fontes locais. A [instalação limpa](../benchmarks/results/offline-slots.json) passou 313 testes com pesos e a reversão. As [reconstruções](../benchmarks/results/rebuilt-slots.json) foram idênticas à instalação testada. O [índice histórico](../benchmarks/archive/teams/results/ledger.json) mantém a reprodução de 22 grupos de equipas e das 84 escolhas da CLI após a extensão do registo.

### Seleção por erro em janelas passadas

O [modo opcional](engine.md#choosing-a-seasonal-forecast-from-past-decisions) está em [prequential.py](../src/model_pool_mcp/prequential.py). O pedido precisa de período, horizonte até um período e pelo menos seis ciclos mais 24 horizontes consecutivos. O método normal continua a ser `rolling`. A escolha ocorre antes de observar o trimestre seguinte ou qualquer valor da janela prevista. O histórico de decisões permite separar o erro de escolher uma estratégia do erro da própria estratégia. [Seis testes do motor](../tests/test_prequential.py) incluem os limites de entrada, a origem do ciclo repetido, decisões refeitas com o histórico truncado e a rejeição de um rasto alterado.

Na [prova portuguesa](../benchmarks/qualification-060.md#previsões-trimestrais-em-duas-séries-portuguesas), a comparação direta mediu três estratégias em duas séries. As alternativas reconstruídas e os [diagnósticos de remoção](../benchmarks/results/horizon-value.json) não receberam crédito como decisões automáticas do MCP. O seletor fez todos os cálculos de comparação e consumiu mais tempo do que a estratégia de menor erro em ambas as séries. Sem promoção.

A [regressão diária](../benchmarks/results/daily-horizon.json) passou 670 casos, com 530 respostas completas, 106 parciais e 34 esclarecimentos. A [instalação limpa](../benchmarks/results/offline-horizon.json) passou 319 testes com pesos e a reversão. A [reconstrução](../benchmarks/results/rebuilt-horizon.json) produziu o mesmo pacote. Os ensaios usam o motor de desenvolvimento instalado em ambientes do projeto e preservam a versão ativa.

### Escolha de uma ou duas regras sazonais

Os modos [`seasonal_single` e `seasonal_pair`](engine.md#comparing-one-rule-with-a-pair) partilham o [mesmo histórico](../src/model_pool_mcp/seasonal_pairs.py). A pré-visualização mostra a lista de candidatos, o máximo de pares e o número de janelas. Cada origem histórica calcula quatro projeções uma vez e permite reutilizá-las em até seis pares. A projeção corrente calcula apenas os participantes selecionados. O grafo verifica a escolha, os pesos, as origens e os valores entregues. Nenhuma combinação constitui verificação independente para risco crítico.

A [prova semestral](../benchmarks/qualification-060.md#seleção-de-pares-em-previsões-semestrais) acrescentou 50 medições diretas e 80 referências. Quinze das diretas correspondem às três séries principais. As 35 restantes são diagnósticos associados às mesmas fontes. O [registo de custo e qualidade](../benchmarks/readiness.md#erro-de-previsão-e-recursos) separa erro diário, mensal e trimestral. Os modos novos permanecem experimentais e não alteram a seleção por defeito.

A [regressão diária](../benchmarks/results/daily-duo.json) passou 680 casos, com 538 respostas completas, 108 parciais e 34 esclarecimentos. A [instalação limpa](../benchmarks/results/offline-duo.json) passou 326 testes com pesos e a reversão. A [reconstrução](../benchmarks/results/rebuilt-duo.json) manteve o mesmo pacote.

### Custo de arranque dos especialistas

O servidor continua a validar os pedidos com os contratos públicos. Os processos locais de cálculo sazonal, pontuação temporal, leitura de PDF, visão e inferência ONNX importam a mesma classe `PoolError` diretamente de [errors.py](../src/model_pool_mcp/errors.py). Assim deixam de carregar os esquemas de pedidos para tratar um erro. Os [testes](../tests/test_worker_imports.py) conferem a identidade da exceção, a recusa de um histórico insuficiente e a previsão com a importação de Pydantic bloqueada apenas no processo de cálculo.

No [diagnóstico anterior](../benchmarks/results/duo-startup.json) e [posterior](../benchmarks/results/lean-startup.json), a primeira chamada de cálculo para pares passou de 141,71 para 15,67 ms em mediana. As 39 chamadas seguintes em cada um de seis processos ficaram perto de 1,17 ms. A medição exclui o transporte e a criação do processo.

Na [comparação via MCP](../benchmarks/results/worker-cost.json), as versões antiga e nova foram executadas em ordem A, B, B, A. Em cada passagem enviámos cinco modos na primeira e na última janela de cada uma das três séries principais. Inverteu-se a ordem dos casos nas últimas duas passagens. Os resultados coincidiram nos 120 pedidos. Separadamente, as duas versões reproduziram todos os 800 cálculos da prova semestral, incluindo as bandas e a seleção dos modos novos. A [verificação adicional](../benchmarks/results/worker-transfer.json) cobriu 36 pedidos sobre os mesmos três exemplos de texto, fotografia e PDF. Os resultados coincidiram entre versões. As ligações a modelos foram locais e os ficheiros usaram referências revogadas no fim do pedido.

| Operação | Pedidos por versão | Mediana anterior | Mediana nova |
|---|---:|---:|---:|
| rolling | 12 | 79,6 ms | 79,5 ms |
| phase | 12 | 324,6 ms | 156,1 ms |
| prequential | 12 | 353,2 ms | 208,3 ms |
| seasonal_single | 12 | 247,0 ms | 94,4 ms |
| seasonal_pair | 12 | 259,1 ms | 103,0 ms |
| Texto E5 | 6 | 1 881,3 ms | 1 732,5 ms |
| Imagem CLIP | 6 | 742,6 ms | 583,2 ms |
| Primeira página de PDF nativo | 6 | 261,1 ms | 112,8 ms |

Tempos de `analyze` nesta estação, sujeitos à carga concorrente. Estes exemplos repetidos medem latência e paridade. Não representam novas origens de qualificação. A [regressão diária](../benchmarks/results/daily-lean.json) passou 685 casos, com 542 respostas completas, 109 parciais e 34 esclarecimentos. A [instalação completa](../benchmarks/results/offline-lean.json) passou 328 testes com pesos e a reversão. A [reconstrução](../benchmarks/results/rebuilt-lean.json) manteve o mesmo pacote.

### Escolha externa de uma regra ou de um par

O modo experimental [`seasonal_fixed`](engine.md#replaying-a-fixed-rule-or-pair) permite ao consumidor comparar a política dinâmica com uma escolha congelada. O [exemplo](../examples/extended/seasonal-fixed.json) usa uma regra de persistência e uma correção de nível. O CLI devolveu 4 e 5,5. A pré-visualização identifica os membros, a execução regista pesos, erros individuais e origens históricas e o grafo recalcula a previsão e as bandas antes de aceitar o resultado. Omitir o modo e a lista de membros repõe `rolling`.

O [ensaio europeu](../benchmarks/qualification-060.md#transferência-das-escolhas-portuguesas-para-26-países) comparou sete estratégias por MCP em 1 040 casos. Em 506 casos o seletor admitiu dois participantes. O ganho médio face ao seletor limitado a um participante resistiu à retirada de cada ano. Os intervalos face ao método habitual incluíram zero em todos os setores. O motor continua sem regras específicas de países, setores ou consumidores.

A [regressão quotidiana](../benchmarks/results/daily-eu26.json) passou 690 casos, com 546 respostas completas, 110 parciais e 34 esclarecimentos. Todos os 656 resultados têm rasto. A [instalação limpa](../benchmarks/results/offline-eu26.json) passou 332 testes com pesos e reversão sem rede externa. A [reconstrução](../benchmarks/results/rebuilt-eu26.json) produziu o mesmo pacote.

### Ganho e custo da segunda verificação bilingue

O [ensaio de recuperação](../benchmarks/qualification-060.md#recuperação-de-propostas-com-um-segundo-codificador) compara E5 e MiniLM no armazenamento de investigação. A alternativa com recuperação usou 63 dos 64 passos por bloco. O E5 individual usou 36. Na [segunda lista](../benchmarks/results/alternate.json) a recuperação elevou as ligações corretas de 123 para 168. Os 45 acertos adicionais custaram mais 87,95 segundos de análise e uma ligação incorreta adicional. Sem traduções disponíveis, houve sete ligações falsas. Esta composição decorreu no avaliador. O modelo habitual continua a ser o E5.

A primeira comparação estatística em Python 3.11 divergiu da edição 3.12 em 71 extremos de intervalos de reamostragem, no máximo 1,43 × 10⁻¹⁴ pontos percentuais. O [teste de reprodução](../benchmarks/test_eu26.py) admite uma diferença absoluta máxima de 10⁻¹³ apenas nesses extremos. As escolhas, os resultados por país, as contagens e as estimativas centrais continuam sujeitos a igualdade exata no resumo reproduzido.

### Alinhamento de linhas longas

A [nova opção de alinhamento](operations.md#preserve-long-lines-during-alignment) conserva uma linha por unidade em dois TXT autorizados. O limite é de 4 096 caracteres por linha e mantém os limites existentes de texto total, passagens, produtos de dimensões e tempo. O pedido exige perfil adaptativo, qualidade experimental e alinhamento recíproco ou por consenso. Os controlos de risco crítico permanecem ativos. O modo habitual segue a divisão em passagens. A opção de agregação de fragmentos por limite de tokens é independente.

O [novo consumidor local](../benchmarks/qualification-060.md#transferência-para-o-global-mmlu) encontrou 494 perguntas longas no conjunto de 1 299. As identidades das perguntas ficaram no avaliador. O MCP não recebeu as ligações verdadeiras, os temas ou a opção correta. O consumidor usou os contratos públicos e o motor desconhece o formato do conjunto de avaliação.

A [auditoria diária](../benchmarks/results/daily-lines.json) passou 695 casos, com 550 respostas completas, 111 parciais e 34 esclarecimentos. Os 661 resultados tinham rasto, sem geração ou carregamentos de modelos. A [instalação limpa](../benchmarks/results/offline-lines.json) passou 335 testes com pesos e reversão sem rede externa. A [reconstrução](../benchmarks/results/rebuilt-lines.json) produziu o mesmo pacote. Os 80 novos registos de alinhamento distinguem 16 medições diretas, 44 de composição com o avaliador e 20 referências determinísticas. A precisão calculada no estudo compara propostas com etiquetas conhecidas. A fila de revisão não concede aprovações automáticas.

### Revisão seletiva de registos

O modo experimental [`record_review`](operations.md#review-records-with-a-heading) executa a composição dentro do MCP. O pedido indica dois ficheiros TXT, o número de campos por título e a maioria exigida. O núcleo desconhece a coleção de avaliação, os identificadores e a resposta certa. O primeiro especialista alinha títulos e campos em passagens separadas. A revisão só pode propor um par de títulos recíprocos que ficou por resolver. As ligações iniciais mantêm os mesmos extremos. O segundo especialista volta a competir contra todos os campos, incluindo os de registos já associados.

`preview` distingue os lotes de títulos, os de campos e os passos condicionais. Os identificadores de representação têm de coincidir entre os dois passos iniciais e diferir na revisão. A evidência de cada carga regista a função e as linhas originais. A revisão depende das cargas iniciais. A falta de orçamento para o segundo modelo conserva a primeira resposta. Sem uma ligação inicial, o motor abstém-se antes de o chamar. Uma falha durante a inferência interrompe o pedido. Os [testes](../tests/test_record_review.py) cobrem estes limites e impedem a aceitação de sugestões como ligações iniciais.

A [regressão diária](../benchmarks/results/daily-keyed.json) passou 700 casos, com 554 respostas completas, 112 parciais e 34 esclarecimentos. Os 666 resultados tinham rasto. Houve zero carregamentos e zero gerações. A [instalação limpa](../benchmarks/results/offline-keyed.json) passou 341 testes com pesos e reverteu para a referência sem rede externa. A [reconstrução](../benchmarks/results/rebuilt-keyed.json) produziu os mesmos bytes. O modelo habitual continua a ser o E5. O MiniLM usado na prova está no armazenamento privado de investigação.

### Controlo determinístico de medidas no alinhamento

O [controlo opcional de medidas](operations.md#screen-explicit-measurements-during-alignment) filtra pares de linhas recíprocas ou por consenso e títulos em `record_review`. Opera depois da proposta, antes de pedir apoio sobre os campos. Uma exclusão mantém todos os concorrentes originais e não permite reatribuir os extremos. Se todos os títulos forem incompatíveis, o MCP abstém-se antes de codificar os campos. O plano identifica a opção e conserva o orçamento para o caminho que chega à comparação dos campos.

O [comparador](../src/model_pool_mcp/quantities.py) usa aritmética inteira para comparar percentagens, comprimento, massa, volume e tempo. Respeita a multiplicidade dos valores, aceita a vírgula e o ponto decimais e dispensa uma dimensão com escrita ambígua. Só intervém quando há valores comparáveis dos dois lados. O resultado separa propostas, pares comparados e pares sem dimensão explícita comum. Cada conflito indica as duas linhas e as dimensões que divergiram. A verificação não confirma o sentido da frase. A regra não certifica decisões críticas nem interfere com o alinhamento habitual.

Os [testes do motor](../tests/test_quantity_alignment.py) verificam as conversões, os sinais, os limites da escrita, as repetições, a contagem de passos, a abstenção e o modo habitual. A [regressão diária](../benchmarks/results/daily-units.json) passou 710 casos, com 562 respostas completas, 114 parciais e 34 esclarecimentos. Os 676 resultados tinham rasto. Houve zero carregamentos e zero gerações. A [instalação limpa](../benchmarks/results/offline-units.json) passou 348 testes com pesos e reverteu para a referência sem rede externa. A [reconstrução](../benchmarks/results/rebuilt-units.json) reproduziu o pacote byte a byte.

### Unidades compostas e generalização do controlo

A [prova em disciplinas reservadas](../benchmarks/qualification-060.md#controlo-de-escala-em-disciplinas-reservadas) encontrou um conflito comum aos dois codificadores. O [comparador](../src/model_pool_mcp/quantities.py) distingue agora colunas de água e de mercúrio de comprimentos simples e aceita a forma adjetiva com hífen. Uma barra num valor continua a tornar ambígua a respetiva dimensão. Os [testes](../tests/test_quantity_alignment.py) verificam as equivalências dentro de cada fluido, a separação entre fluidos, as escalas incompatíveis, a preservação das restrições sobre intervalos e o tratamento de espaços.

A [reprodução posterior](../benchmarks/qualification-060.md#correção-do-comparador-após-a-prova) manteve os erros históricos no registo. A nova versão bloqueou as 16 ligações erradas adicionais nas mesmas propostas e conservou todas as propostas corretas que a versão anterior aceitava. As sugestões da regra de investigação continuam fora do motor. A utilização mantém-se opcional e limitada a pedidos de risco normal.

Os [710 casos diários](../benchmarks/results/daily-pressurefix.json) conservaram os estados, seleção, precisão, cobertura e os 676 rastos da versão anterior. A [instalação limpa](../benchmarks/results/offline-pressurefix.json) passou 352 testes com pesos e recuperou a referência. A [reconstrução](../benchmarks/results/rebuilt-pressurefix.json) produziu o mesmo pacote. Os relatórios das instalações anteriores mantêm-se separados.

### Quando uma referência simples supera a combinação

A [prova regional](../benchmarks/qualification-060.md#transferência-para-nove-regiões-dos-estados-unidos) acrescentou 90 medições diretas de previsão, todas diagnósticas, e 198 referências. O consumidor enviou as séries ao mesmo motor que tinha recebido os dados do Eurostat. A verificação da folga, a rotação e o calendário de pedidos reutilizaram o [executor português](../benchmarks/duo_trial.py). Nenhuma regra por país ou variável entrou no núcleo.

A [análise nos históricos de treino](../benchmarks/qualification-060.md#quando-mudar-para-a-mediana-longa) confirmou que a melhoria face ao individual pode coexistir com vantagem inconclusiva face a outra equipa. Os cálculos de componentes não contam como novas chamadas ao MCP. Os dados identificam um candidato especializado para séries estáveis, mas a escolha experimental entre a mediana longa e a estratégia inicial ainda falha em duas populações. O modo habitual mantém-se inalterado.

### Escalada em listas com correspondências esparsas

A [comparação das listas completas](../benchmarks/qualification-060.md#que-listas-só-a-equipa-conseguiu-completar) encontrou dois casos em que os campos dos dois codificadores se complementaram. No [ensaio seguinte](../benchmarks/qualification-060.md#quando-há-poucas-traduções-na-lista), nenhum acerto do E5 ficou fora da resposta do MiniLM. A regra que recusava listas com menos de quatro ligações antes de chamar o segundo codificador perdeu 13 dos 17 acertos do E5 na vista mais esparsa. O resultado desaconselha usar a contagem inicial de ligações como condição única para escalar ou recusar uma lista. A regra ficou no avaliador. O modo `record_review` e o fornecedor habitual mantêm o comportamento anterior.

### Mediana de ciclos completos

Em `seasonal_fixed`, o consumidor pode agora indicar `history_median` entre os [métodos disponíveis](engine.md#replaying-a-fixed-rule-or-pair). O motor alinha os ciclos com a origem de previsão e ignora a fração de ciclo mais antiga. Para calibrar a banda, recalcula a mediana sobre o prefixo de cada uma das doze origens anteriores. A chamada conserva as evidências dos participantes e a ligação ao cálculo da folga de capacidade. A regra requer indicação explícita. Não integra os quatro candidatos dos modos de seleção automática.

### Pesquisa visual com um novo consumidor

O [consumidor de pesquisa de imagens](../examples/offline_image_search.py) usa duas capacidades já existentes através de uma sessão MCP. A [verificação local](../benchmarks/results/image-example.json) reproduziu a ordem integral das 256 consultas do segundo índice usando os descritores guardados. Uma segunda verificação apresentou cinco imagens ao MCP, desta vez com os candidatos reordenados. A ordem devolvida foi 3, 2, 1, 4. Das dez análises, nove produziram evidência e uma deteção vazia ficou explícita. A revogação da referência de consulta impediu uma nova ordenação. A primeira tentativa de integração tinha criado referências fora da pasta de execução da sessão. O ensaio corrigido cria e revoga as referências dentro da sessão. O núcleo não conhece o consumidor.

### Validação do pacote após o ensaio de turismo

A [comparação em 634 séries](../benchmarks/qualification-060.md#previsão-e-custo-em-turismo) manteve a estratégia habitual de previsão. A [regressão diária](../benchmarks/results/daily-tourism.json) passou os 710 casos, com 562 respostas completas, 114 parciais e 34 pedidos de esclarecimento. As 676 respostas completas ou parciais têm rasto.

A [instalação isolada](../benchmarks/results/offline-tourism.json) passou 354 testes com pesos em Python 3.12 e a reversão. A [reconstrução](../benchmarks/results/rebuilt-tourism.json) produziu um pacote idêntico. Em cada versão da [matriz local](#matriz-local-de-compatibilidade) passaram 347 testes do motor e 496 de avaliação. Sete testes do motor ficaram de fora do perfil reduzido. A [conferência do pacote](../benchmarks/results/delivery-tourism.json) abrange a mesma estação nas três versões.

### Desempate visual com orçamento

O [exemplo seletivo](../examples/selective_image_search.py) recebe o número de lugares e o limite de análises. O [diagnóstico de custo e qualidade](../benchmarks/qualification-060.md#quantas-chamadas-são-necessárias-para-desempatar) inclui a comparação com a dupla completa, com cada modelo e com um controlo simples que preenche as abstenções. O [guia de operação](operations.md#rank-a-small-set-of-authorized-images) explica os limites. O exemplo e as verificações suplementares são externos ao pacote instalado e à matriz acima.

### Transferência da colaboração visual

A [comparação no Open Images](../benchmarks/qualification-060.md#transferência-da-pesquisa-visual-para-open-images) manteve a estratégia de ordenação e substituiu a fonte das fotografias. O ganho de ordenação face ao melhor especialista não se repetiu. O consumidor seletivo conservou a ordenação da equipa nos quatro limites e precisou de menos análises teóricas por pedido isolado. Os tempos do índice partilhado são medições separadas.

A verificação de seleção em pesquisa visual usa o mesmo critério conservador da medição anterior, exigindo entrega do descritor com proveniência. As 256 pré-visualizações do detetor indicaram a operação pedida, 212 produziram objetos e 44 terminaram com `empty_result`. Esta é a primeira medição de seleção do registo abaixo de 95%. O rasto cobriu as 256, incluindo as falhas. A taxa de entrega e a escolha do plano devem ser apresentadas separadamente.

A [revisão de sobreposições](../benchmarks/qualification-060.md#rever-caixas-sobrepostas-sem-perder-as-originais) preserva as caixas originais. A execução suplementar de deteção falhou o controlo estrito entre interfaces. A [repetição das recusas](../benchmarks/results/open-box-parity.json) confirmou um código de erro comum com estados diferentes. Os resultados de localização ficaram como diagnósticos. Nenhum destes ensaios muda a política automática.

### Pesquisas concluídas sem correspondência

O [motor](engine.md#completed-searches-without-a-match) distingue uma pesquisa concluída sem deteções de uma falha de execução. Quando o fornecedor YOLOS ou GLiNER devolve uma lista vazia com prova de execução, a resposta estruturada passa de `error` a `abstain`. Mantêm-se o código `empty_result` e a saída 1 da CLI. Os consumidores que testavam apenas `error` devem reconhecer os dois estados durante a transição. O campo `execution.no_matches` identifica o fornecedor e o custo. Faltando prova de carregamento, não se atribui custo zero.

A [comparação](../benchmarks/qualification-060.md#pesquisas-concluídas-sem-correspondência) preservou as deteções em 256 fotografias e confirmou a paridade nas 44 recusas. Os [testes](../tests/test_no_matches.py) cobrem também resultados parciais, revogação e telemetria insuficiente. A [regressão diária](../benchmarks/results/daily-nomatch.json) passou 715 casos, incluindo 566 completos, 115 parciais e 34 esclarecimentos. Houve rasto nos 681 resultados, sem carregamentos nem geração. A [instalação completa](../benchmarks/results/offline-nomatch.json) passou 360 testes e a reversão. A [reconstrução](../benchmarks/results/rebuilt-nomatch.json) reproduziu o pacote byte a byte.

### Sugestões de entidades fora dos intervalos do modelo

O [consumidor de revisão](../examples/entity_review.py) classifica propostas do dicionário sem alterar o resultado do GLiNER. O [diagnóstico de R02](../benchmarks/results/entity-gaps.json) mostrou que a origem de um nome e os limites do intervalo importam. Na [validação em 2 076 frases sem repetição anterior](../benchmarks/qualification-060.md#validação-do-preenchimento-de-lacunas-no-crossner), a equipa que preenche lacunas resolveu 20 frases em que ambos os métodos individuais falharam. Recuperou 24 e perdeu seis face ao modelo. O filtro mais conservador recuperou 13 e perdeu uma. Nenhum destes métodos atingiu a precisão de 98%. As propostas continuam fora das decisões automáticas.

A [matriz](#matriz-local-de-compatibilidade) reutilizou o pacote da correção de pesquisas vazias e acrescentou 12 testes do consumidor e dos relatórios. Nas três versões de Python passaram 534 testes de avaliação, além de 353 do motor sem pesos. O [recibo](../benchmarks/results/delivery-entities.json) confirmou as fontes, os testes do motor e as duas compilações anteriores. A nova [prova suplementar em português](../benchmarks/multinerd-pt-plan.json) fixa as 17 815 frases de teste e separa as 735 já presentes no treino ou na validação. Os pesos permanecem fixos.

### Integridade de lotes de entidades

A resposta de um lote vazio era tratada como uma pesquisa concluída assim que apareciam uma lista vazia e medições coerentes do fornecedor. Uma lista incompleta podia assim omitir frases por processar. O [contrato atualizado](engine.md#completed-searches-without-a-match) exige que a contagem, os tamanhos e os índices sem correspondências reconciliem o pedido inteiro. Também exclui números em vírgula flutuante e booleanos destes índices. A resposta referente a um único texto não pode alegar que a entidade pertence a outro índice.

Aplicados ao código anterior, os [testes de intervalos](../tests/test_entity_spans.py) e os [testes de recusas](../tests/test_no_matches.py) falharam em 11 verificações. Com a correção passaram os 13 testes. O [controlo bilingue](../benchmarks/results/entity-coverage.json) mediu duas entradas por pedido no caso sem correspondências e quatro no caso misto, sempre em dois lotes. Coincidiram os estados e as localizações em `analyze`, `ask` PT, `ask` EN e CLI. Nas oito execuções o GLiNER carregou uma vez por pedido, com dois passos e zero geração. No pedido misto identificou nomes nos textos 0 e 2. O outro pedido terminou em abstenção nas quatro vias. O controlo é sintético e [reproduzível](../benchmarks/access-060.md#conferência-de-lotes-de-entidades). Os ensaios de qualidade iniciados com o pacote anterior continuam ligados ao respetivo código.

A [instalação completa](../benchmarks/results/offline-batchproof.json) passou 363 testes com pesos e a reversão. A [reconstrução](../benchmarks/results/rebuilt-batchproof.json) foi idêntica. A [regressão diária](../benchmarks/results/daily-batchproof.json) conservou 566 respostas completas, 115 parciais e 34 esclarecimentos. A [primeira matriz](../benchmarks/results/delivery-batchproof.json) verificou 535 testes de avaliação por versão. A [ordenação de sugestões](../benchmarks/qualification-060.md#orçamento-de-revisão-das-sugestões-de-entidades) acrescentou cinco testes no consumidor. Cada estratégia trabalha com a mesma lista de propostas e respeita a quantidade máxima indicada, sem alterar decisões do motor.

## Prever a equipa de pesquisa antes de executar

A [prova inicial](../benchmarks/results/route-matrix.json) distinguia os modelos instalados e os motivos de indisponibilidade no grafo. Faltava indicar quais ainda cabiam após reservar o passo da ordenação. Por exemplo, com dois passos disponíveis e os dois modelos instalados, apenas o E5 cabia. O [plano fixado](../benchmarks/route-matrix-plan.json) repetiu a mesma consulta do Tatoeba nos dois sentidos PT e EN. As oito passagens candidatas não tinham termos em comum com a consulta. No controlo literal, o texto correto foi substituído pela própria consulta.

A [primeira alteração](../benchmarks/results/route-replay.json) e o [motor reorganizado](../benchmarks/results/route-routing.json) acertaram na ordem dos codificadores, nas exclusões e na falta de evidência em 20 de 20 pré-visualizações admitidas. Nos quatro pedidos restantes, a política impediu o plano antes de qualquer passo. Em cada versão as 96 execuções produziram os mesmos estados, resumos dos resultados, participantes, passos, motivos de exclusão e primeiras posições que na referência. Cada condição foi executada por `analyze`, `ask` em PT e EN e CLI. As 72 comparações com `analyze` coincidiram por versão. Os [testes](../benchmarks/test_route_matrix.py) reconciliam essas observações.

| Condição repetida em cada sentido | Codificadores executados | Decisão observada |
|---|---|---|
| Três passos e investigação ativa | E5 e MiniLM | Primeira posição correta |
| Dois passos ou investigação desligada | E5 | Primeira posição correta |
| E5 excluído ou ausente | MiniLM | Primeira posição correta |
| Um passo, 256 MiB, operação excluída ou nenhum modelo instalado | Nenhum | Abstenção por falta de evidência |
| Risco crítico ou qualidade qualificada obrigatória | Nenhum | Falta de verificação independente ou de qualificação |
| Correspondência literal | Nenhum | Primeira posição correta |

O campo `retrieval_selection` é consultivo. Os ficheiros ficam pendentes. Se houver um vencedor lexical único, o primeiro modelo pode confirmar essa posição e dispensar a segunda chamada. A execução volta a verificar recursos, modelos e limites. A amostra cobre um par bilingue já utilizado, sem estimativa de superioridade ou promoção.

A [regressão intermédia](../benchmarks/results/daily-route-dev.json) falhou em quatro pedidos sobre o próprio `daily.py`, com 100 223 caracteres para um limite de 100 000. Transferir a descrição dos fornecedores para `families.py` reduziu o ficheiro a 96 631 caracteres. A [regressão corrigida](../benchmarks/results/daily-routing.json) passou 715 de 715 pedidos, sem alterar o limite nem o avaliador. A comparação do primeiro pacote com as fontes já reorganizadas rejeitou a divergência. A reconstrução a partir da cópia intermédia coincidiu com o [primeiro pacote](../benchmarks/results/offline-route.json). A [instalação corrigida](../benchmarks/results/offline-routing.json) e a [reconstrução final](../benchmarks/results/rebuilt-routing.json) usaram as mesmas fontes e produziram pacotes idênticos.

## Confirmação e revisão com pesos fixos

O [consumidor de pesquisa](../examples/peer_review.py) exige que um segundo participante confirme a escolha do primeiro. Em [192 perguntas por idioma](../benchmarks/qualification-060.md#confirmação-da-primeira-escolha-em-novas-passagens), o MiniLM aumentou a cobertura. Em português, a precisão caiu abaixo de 98% e o custo aumentou. Mantém-se o E5 por defeito.

No [teste de entidades em português](../benchmarks/qualification-060.md#transferência-para-entidades-em-português), preencher todas as lacunas prejudicou o F1. O acordo estrito recuperou 3 885 frases completas que os dois métodos individuais falharam. A [fila de revisão](../examples/entity_shortlist.py) exige apoio e deixa capacidade por usar. No [reconto posterior](../benchmarks/results/entity-shortlist.json), aos dez lugares por cem frases, retirou 1 019 sugestões erradas e 24 corretas em PT. Não ocorreu nova inferência. O [recibo](../benchmarks/results/weight-audit.json) permite repetir a conferência de 11 ficheiros locais de quatro artefactos.

A [matriz final desta iteração](../benchmarks/results/delivery-shortlist.json) reutilizou a instalação de desenvolvimento com a explicação da escolha em pré-visualização. As extensões do consumidor e do avaliador ficaram fora do pacote. A bateria de 566 testes de avaliação inclui a [conferência dos totais](../benchmarks/test_dashboard.py) do roteiro contra os relatórios. Mantém-se a reserva final fechada.

### Falha de um especialista com outro consumidor em fila

O [diagnóstico de memória](../benchmarks/budget_failure.py) usou os mesmos pesos de E5 e MiniLM, sem rede externa, com um pedido de 4 000 MiB e um limite local de 3 500 MiB. Os processos executaram a pesquisa cooperativa. O ensaio alterou as leituras de memória em condições controladas, sem provocar esgotamento físico.

| Condição | [Antes](../benchmarks/results/budget-before.json) | [Depois](../benchmarks/results/budget-after.json) |
|---|---|---|
| 1 KiB acima do limite comunicado pelo primeiro processo, em pedido estrito, parcial ou por instrução | Três respostas aceites com os dois codificadores | Três erros de orçamento, uma chamada por pedido |
| 1 KiB acima do limite comunicado pelo segundo processo | Resposta aceite com os dois codificadores | Erro após a segunda chamada, sem entregar resultados intermédios |
| Supervisor interrompe o primeiro processo por excesso na árvore | O segundo codificador entrega sozinho | Erro após a primeira chamada |
| Pedido com limite de 256 MiB, antes de lançar processos | Só BM25 | Só BM25 |
| Pico igual ao teto e novo pedido após a falha | Duas respostas completas | Duas respostas completas |

A [execução com dois clientes stdio](../benchmarks/results/budget-queue.json) partilhou a fila e o armazenamento temporário. O [ensaio](../benchmarks/budget_queue.py) confirmou a entrada do segundo cliente na fila antes de provocar uma falha no primeiro. Repetiu o excesso observado pelo supervisor, terminou um processo real de inferência e simulou um pico no fim do processamento. Nos três casos, o segundo cliente obteve o mesmo vetor do controlo em série. O primeiro voltou a obter a mesma ordenação depois de cada falha. Nenhum pedido falhado acionou um segundo especialista.

As seis leituras autorizadas passaram, as seis tentativas cruzadas e as duas tentativas após revogação foram recusadas. Nenhum dos marcadores procurados apareceu nas respostas ou nos registos de erro. A repetição dos dois diagnósticos reproduziu os três relatórios byte a byte. A amostragem pode perder picos breves de processos filhos. Estes ensaios locais verificam contenção de falhas no pedido e recuperação, sem estabelecer garantias de isolamento do sistema operativo, latência ou qualidade.

O [perfil completo](../benchmarks/results/offline-overrun.json) passou 373 testes e a reversão. A [reconstrução](../benchmarks/results/rebuilt-overrun.json) reproduziu o pacote. A [regressão diária](../benchmarks/results/daily-overrun.json) passou 304 casos de desenvolvimento e 412 finais com 567 respostas completas, 115 parciais e 34 esclarecimentos previstos. Os 682 resultados tiveram rasto, sem cargas de modelos ou geração. Os documentos e fontes do projeto constituem uma população de regressão que evolui com o código.

### Transferência da confirmação para novas fontes em português

A [prova brasileira](../benchmarks/qualification-060.md#confirmação-de-fontes-em-português-do-brasil) e a [prova europeia](../benchmarks/qualification-060.md#títulos-de-artigos-em-português-europeu) começam pela pesquisa em todo o índice. O filtro lexical externo pode excluir a fonte correta. As duas mantêm a regra de corroboração anterior e o custo de dez por erro e um por omissão. O MiniLM só pode confirmar uma escolha do E5. Cada uma tem o seu universo, com referências completas na primeira e anotações parciais na segunda. O [relatório por idioma](../benchmarks/readiness.md) separa 13 medições em `pt-BR` e 16 em `pt-PT`, todas no canal conjunto. As etiquetas identificam a origem do texto. O pedido ao motor usa o código `pt` nas duas provas. O ganho de cobertura não foi acompanhado pelo nível de precisão exigido.

A [matriz com os novos avaliadores](../benchmarks/results/delivery-languages.json) usa o mesmo pacote do [ensaio de contenção de falhas](../benchmarks/results/delivery-overrun.json). As duas provas são complementares ao programa v1. A instalação habitual, os pesos, os perfis de qualificação e a reserva final mantêm-se inalterados.

## Confirmação de uma fonte com limite lexical

O [motor de desenvolvimento](engine.md#optional-confirmation-of-one-passage) admite `inputs.retrieval_support_limit` em pesquisa cooperativa experimental. A [operação](operations.md#confirming-a-single-suggestion) exige uma única âncora e mantém o modelo preferido. O limite elimina escolhas sem apoio lexical suficiente antes de pedir revisão. Uma recusa preserva motivos e custo, sem expor o resultado intermédio. A alteração é opcional.

Na [transferência](../benchmarks/qualification-060.md#confirmação-com-limite-lexical), 15 cargas poupadas custaram oito acertos e evitaram um erro. A meta de precisão falhou. Dois dos três erros envolveram listas sem a referência. O protocolo continua selado e nenhum modelo mudou de função por defeito.

O [perfil completo](../benchmarks/results/offline-supportlimit.json) passou 380 testes com pesos e reversão em Python 3.12. A [reconstrução](../benchmarks/results/rebuilt-supportlimit.json) foi idêntica. Nos [716 controlos diários](../benchmarks/results/daily-supportlimit.json), 567 respostas completas, 115 parciais e 34 esclarecimentos corresponderam ao esperado, sem cargas de modelos nem geração. O [recibo](../benchmarks/results/delivery-supportlimit.json) liga o mesmo pacote à matriz reduzida nas três versões.

## Índice mantido pelo consumidor

O [exemplo de pesquisa](../examples/passage_index.py) prepara uma lista de até 16 índices com pontuação positiva. O consumidor mantém os textos localmente e envia apenas a seleção para o MCP. O núcleo desconhece a origem dos dados. Na [comparação com listas de oito](../benchmarks/qualification-060.md#confirmação-pelo-índice-completo), a confirmação do E5 pelo índice completo aumentou a cobertura face à confirmação pelo BM25 apenas na lista. O ensaio combinou duas mudanças e falhou as metas de precisão e de intervalo da poupança.

A [verificação de sobreposição](../benchmarks/results/question-history.json) detetou perguntas de experiências anteriores mesmo quando a ordem de amostragem ou o identificador mudavam. Preservámos os resultados integrais e medimos também as perguntas distintas sem repetição nos lotes comparados. A análise lexical prévia das 10 521 perguntas impede tratar essas amostras como uma reserva inédita. O [recibo atualizado](../benchmarks/results/delivery-globalsearch.json) liga a matriz com 589 testes de avaliação ao mesmo pacote do ensaio anterior.

## Limite de candidatos antes da codificação

A opção experimental [`retrieval_candidate_limit`](operations.md#limiting-the-text-sent-to-encoders) restringe o trabalho dos codificadores e conserva o BM25 e os índices no documento completo. A [comparação direta](../benchmarks/qualification-060.md#limite-de-candidatos-por-documento) reduziu os trechos codificados em 85,49% e o tempo acumulado de análise em 53,56%, com os mesmos dois erros. As 48 autorizações foram revogadas e a tentativa seguinte de as utilizar foi recusada. O limite está desligado por defeito.

O [perfil completo](../benchmarks/results/offline-candidatecap.json) passou 386 testes e a reversão. A [reconstrução](../benchmarks/results/rebuilt-candidatecap.json) reproduziu o pacote e a [matriz](../benchmarks/results/delivery-candidatecap.json) conferiu o mesmo wheel em três versões de Python. Os [716 controlos diários](../benchmarks/results/daily-candidatecap.json) repetiram os resultados anteriores, sem cargas de modelos nem geração.

## Medir leituras de imagem sem texto

A [prova de localização de páginas](../benchmarks/qualification-060.md#qual-é-a-página-visível-neste-momento) expôs 43 respostas de OCR sem contagem de carregamentos. Quando o Tesseract termina com êxito e não devolve texto, o processo isolado sinaliza essa condição. O motor valida a operação, o fornecedor, o código, a marca booleana e o pico de memória depois de impor o orçamento. Um erro genérico, falha de processo ou pico inválido continua sem essa atribuição. O resultado de uma leitura vazia é uma abstenção com rasto de execução e sem evidência de resposta. Não certifica ausência de texto na imagem.

O [controlo das 87 imagens](../benchmarks/results/screen-trace.json) recuperou as 43 medições e conservou os 44 textos. A CLI concordou nos dois exemplos, um de cada tipo. Os pedidos de diagnóstico em PT e EN divergiram na comparação literal do campo `result` da abstenção. No [ensaio completo](../benchmarks/results/screen-ask.json), os 44 textos e as 43 decisões sem resposta coincidiram nas três vias. Em cada recusa, o pedido estruturado estrito omitiu o campo e o diagnóstico devolveu um objeto vazio. Cada chamada cobrou um passo e um carregamento, sem geração. As 87 referências ficaram inutilizáveis após revogação. Estes controlos reutilizam as imagens do diagnóstico e não medem qualidade de reconhecimento.

A [instalação offline](../benchmarks/results/offline-ocrtrace.json) passou 388 testes com pesos e a reversão. A [reconstrução](../benchmarks/results/rebuilt-ocrtrace.json) produziu o mesmo pacote byte a byte. A [bateria diária](../benchmarks/results/daily-ocrtrace.json) passou os 716 pedidos sem modelos nem geração.

## Confirmação lexical fora do desenvolvimento

No [SciQ](../benchmarks/qualification-060.md#confirmação-em-perguntas-de-ciências), a confirmação do E5 pelo índice completo aumentou o custo de 275 para 342 face à confirmação pelo BM25 recalculado na mesma lista. A regra que usa o índice completo continua apenas no consumidor. O limite de apoio lexical do [motor de desenvolvimento](operations.md#confirming-a-single-suggestion) continua experimental. O resultado de 747 acertos em 762 sugestões na parte anotada foi calculado no consumidor sobre votos do motor anterior. Não é uma medição direta do novo limite. A [reprodução](../benchmarks/access-060.md#pesquisa-de-passagens-científicas) verifica as previsões fechadas e calcula os limites para as 113 perguntas sem referência.

A [reprodução da decisão](../benchmarks/results/sciq-support.json) aplicou as funções do motor atual aos votos BM25 e E5 já guardados, com `retrieval_support_limit=1`. O consumidor e o motor escolheram a mesma passagem em 785 casos e abstiveram-se nos mesmos 215. Em 214, a primeira escolha do E5 ficou fora do limite e num faltou apoio lexical inequívoco. O [verificador](../benchmarks/sciq_support_replay.py) compara índices e recusas por pergunta. Só testa a decisão com votos iguais. Não repete a obtenção dos votos, os custos ou a qualidade.

## Medir o que muda entre duas decisões

A CLI de desenvolvimento inclui [`qualification --marginal`](operations.md#compare-recovered-decisions-and-new-errors). Com dois registos calcula saldos, limites possíveis e o preço de erro em que muda a escolha. Uma terceira tabela opcional contém as nove transições possíveis entre acerto, erro e omissão. O motor valida a população, a ordem, a identidade dos registos e os totais por linha e coluna. Sem a tabela, não supõe que duas configurações acertaram nos mesmos casos. Com falhas de execução ou população incompleta, recusa a comparação. Os limites possíveis decorrem das contagens e não são intervalos estatísticos.

Na [reprodução de 887 perguntas](../benchmarks/results/sciq-marginal.json), a confirmação lexical local manteve 747 acertos, 15 erros e duas omissões da votação adaptativa. Passaram a omissões 70 acertos e 53 erros. A confirmação local poupou 407 unidades ao preço dez e fica mais barata acima de 123/53 omissões por erro. Face ao índice completo isolado corrigiu quatro erros, introduziu dois novos e omitiu 84 escolhas certas e 40 erradas. O custo de computação é separado desta perda. A [verificação](../benchmarks/paired_decisions.py) reconstituiu as observações privadas e comparou a CLI com o cálculo local nos cinco controlos. Não fez inferência nem modificou perfis.

```sh
P=artifacts/benchmarks
export PYTHONPATH="$PWD/src:benchmarks:$PWD"
PYTHONPATH="$PWD/benchmarks:$PWD" unshare --map-current-user --net "$P/v1/claimcost/validator/env/bin/python" benchmarks/paired_decisions.py sciq | cmp - benchmarks/results/sciq-marginal.json
.venv/bin/python -m model_pool_mcp.cli qualification --marginal 10 \
  "$P/experiments/a8533c7d3e9d32ec8bcb3b9b2b1aac292e165794c40bb67c24bc4284dd8b60db.json" \
  "$P/experiments/8e8a5858e18ef574a8c20473e16cf329e2cb2bdf3c2080d768fb32691b25bb5a.json" \
  "$P/v1/sciq/transitions/8c45a995911359341e2054fd04dcf76b2c9acd77821d16aad521fa38b9d8d720.json"
```

Os [testes](../tests/test_marginal.py) incluem as 81 combinações para dois casos, tabelas invertidas ou inconsistentes, dados ausentes, ficheiros adulterados e uma recusa sem revelar campos privados. A [instalação completa](../benchmarks/results/offline-marginal.json) passou 394 testes e a reversão. A [reconstrução](../benchmarks/results/rebuilt-marginal.json) produziu o mesmo pacote. Os [726 pedidos diários](../benchmarks/results/daily-marginal.json) cumpriram as expectativas, com 575 respostas completas, 117 parciais e 34 esclarecimentos. A composição desta bateria acompanha as fontes do projeto e não constitui uma população externa fixa.

## Transferência para pesquisa de duplicados

A [prova direta](../benchmarks/qualification-060.md#confirmação-em-perguntas-duplicadas) fixou o motor do [recibo de OCR](../benchmarks/results/delivery-ocrtrace.json) antes da extensão da CLI. Os 1 570 casos foram executados pelo MCP. O novo [relatório marginal](../benchmarks/results/cqa-marginal.json) usou os mesmos pacotes fechados. A confirmação local teve menos carregamentos e menor perda do que a votação adaptativa. Falhou o limiar de precisão e perdeu para o controlo que omitia sempre. As cinco variantes diretas, os votos individuais, as duas fusões, o índice e a abstenção constante entram no registo como onze medições do conjunto consumidor e MCP. As referências de avaliação não são comandos de fusão de registos.

## Verificar vetores antes de os entregar

Na versão que produziu os índices, a verificação comum aceitava um vetor de dimensão zero, um vetor de código com `NaN` ou um vetor visual nulo quando testada isoladamente. Os fornecedores já validavam os seus próprios resultados. O ensaio reproduziu a lacuna no contrato, sem mostrar que um fornecedor real tivesse devolvido esses valores.

O [grafo](../src/model_pool_mcp/graph.py) passou a conferir a dimensão de cada capacidade, o comprimento, os tipos numéricos e a norma ao quadrado com tolerância de 0,0001. Para texto e código confirma o papel pedido e o método de agregação. Para imagem confirma a presença e o intervalo da semelhança apenas com consulta. Os [testes](../tests/test_embedding_validation.py) incluem lotes parciais, dimensões incoerentes, booleanos, inteiros extremos, valores não finitos e uma passagem inválida entre duas. Um lote defeituoso falha inteiro antes da atribuição da identidade da representação.

O [ensaio local por CLI e MCP](../benchmarks/results/vector-live.json) comparou os resultados para consultas e passagens com E5 e Jina e para uma imagem com e sem consulta com CLIP. Os seis pares coincidiram. A primeira versão do ensaio emitiu a autorização da imagem fora do ambiente temporário do servidor e foi recusada. Depois de a emitir no mesmo ambiente, corrigimos a leitura da chave pública de evidência `visual`. A autorização temporária foi revogada em cada execução. O ensaio valida o transporte e a forma dos resultados. A qualidade da ordenação tem uma experiência separada.

A [bateria quotidiana](../benchmarks/results/daily-vectorcheck.json) passou 309 verificações de desenvolvimento e 422 finais. O gerador inclui os ficheiros de testes do projeto. O novo ficheiro de validação acrescentou cinco pedidos à partição final. A [instalação limpa](../benchmarks/results/offline-vectorcheck.json) passou 398 testes com pesos e recuperou a referência anterior. A [segunda compilação](../benchmarks/results/rebuilt-vectorcheck.json) reproduziu o pacote byte a byte. A instalação habitual do projeto e os perfis por defeito foram preservados.

A [revalidação offline](../benchmarks/results/vector-replay.json) aplicou o novo contrato aos 47 394 vetores de texto dos 2 964 lotes da prova Android, mantendo os papéis, a ordem e os identificadores originais. Todos passaram sem nova inferência. O [programa](../benchmarks/vector_check.py) verifica a identidade do conteúdo de cada lote antes de o ler. Esta é uma verificação de compatibilidade com saídas existentes.

## Índices privados de títulos

O [consumidor de exemplo](../examples/semantic_index.py) associa cada índice a uma representação, mantém os vetores privados e combina apenas posições sobre um conjunto de documentos comum. A [utilização](engine.md#building-a-private-shortlist) exige que o consumidor confira a ordem dos documentos. A [prova](../benchmarks/qualification-060.md#pesquisa-semântica-antes-da-lista-curta) mediu as sete combinações de três métodos. A alternativa com [reserva por especialista](../examples/reserved_search.py) usa os mesmos resultados. Ambas servem para preparar material para revisão. Não há novo modelo de produção nem alteração do encaminhamento automático.

No primeiro ensaio de compatibilidade com o novo importador, os testes do motor passaram e quatro verificações dos relatórios recusaram a identidade antiga do registo. A reconstrução anterior à importação preservou exatamente as 3 511 chaves. A importação acrescentou seis medições conjuntas e uma de referência. O controlo do painel detetou também a contagem desatualizada no roteiro. Após a atualização, a matriz com os dois testes adicionais passou nas três versões de Python. Os testes verificam os planos, a consistência das perdas e os comprovativos de validação de vetores.

## Votação sobre exemplos do consumidor

O [novo exemplo](../examples/example_vote.py) verifica a identidade dos exemplos por texto normalizado. Não permite que cópias do mesmo exemplo ou categorias contraditórias contem como votos independentes. A [regra de escalada](engine.md#voting-over-local-examples) lê as listas por ordem de custo até encontrar uma lista unânime, detetar conflito ou esgotar as alternativas. O MCP produz vetores, o consumidor mantém exemplos e categorias. Os [testes](../benchmarks/test_banking.py) incluem paragem antecipada, maioria sem unanimidade, ausência de votos e separação entre pedidos sem categoria e pedidos válidos.

A [transferência](../benchmarks/qualification-060.md#pedidos-de-apoio-com-exemplos-locais) acrescentou 92 medições ao registo, preservando as 3 518 anteriores. São 54 medições de pesquisa e propostas nas duas vistas do catálogo completo e 38 no catálogo incompleto. Neste último há 19 medições de perda nos pedidos suportados e 19 de falsas propostas nos restantes. O relatório mantém também a precisão global, incluindo as falsas propostas. A CLI reproduziu os oito balanços emparelhados sobre os pedidos suportados. As propostas não são decisões diretas do servidor e não qualificam um perfil.

A [matriz do ensaio bancário](../benchmarks/results/delivery-banking.json) usa a mesma compilação do validador de vetores. Os 12 testes suplementares passaram nas três versões de Python. O número de testes de avaliação passou de 631 para 643. A bateria com pesos continua a ser a da instalação anterior, com os mesmos 50 ficheiros do pacote e 51 ficheiros de testes do motor.

## Avaliar recusas e propostas no mesmo universo

A [qualificação de pedidos fora do catálogo](../src/model_pool_mcp/open_set.py) foi integrada no motor de desenvolvimento. O [comando local](operations.md#measuring-unsupported-requests-offline) exige dois registos selados e uma única configuração. Rejeita universos incompletos, critérios incompatíveis, partições iguais e taxas que não identificam uma contagem inteira única. O avaliador continua responsável por provar que cada pedido pertence a uma só partição. Um hash identifica o conteúdo e por si só não demonstra essa propriedade.

O [exemplo de seleção para revisão](../examples/review_choice.py) estima o custo de omissões e erros para uma mistura de pedidos fornecida pelo consumidor. Requer pelo menos 98% de precisão projetada e uma perda menor que a de reter todas as propostas. Se não existir opção elegível, devolve a indicação de abstenção sem precisão calculada. Com os registos do ensaio bancário, um custo de erro de dez e 4 500 casos suportados, a escolha passou da cascata à reserva unânime quando se acrescentaram 1 000 pedidos fora do catálogo. O [plano de transferência](../benchmarks/clinc-transfer-plan.json) fixou esta previsão antes de abrir o teste seguinte. A escolha continua a servir exclusivamente para planear revisão humana.

A [regressão local](../benchmarks/results/daily-openset.json) passou 314 verificações de desenvolvimento e 427 finais. Nos pedidos finais houve 338 respostas completas, 72 parciais e 17 esclarecimentos. A instalação habitual permanece inalterada. A [instalação limpa](../benchmarks/results/offline-openset.json) passou 402 testes com pesos e foi revertida. A [reconstrução](../benchmarks/results/rebuilt-openset.json) confirmou igualdade byte a byte nesta estação.

## Fusão de listas privadas pelo motor

A opção experimental [`rank_fusion`](operations.md#combining-private-rankings-in-one-call) da capacidade `rerank` permite combinar listas de especialistas externos ao pedido sem transmitir o texto dos documentos. A mesma interface serve CLI, MCP e Python. A pré-visualização informa o número de listas, a reserva e o limite. O resultado indica a posição original de cada candidato em cada lista, a pontuação e a participação na reserva. A validação rejeita discrepâncias de âmbito, posições duplicadas ou inválidas e um limite inferior ao número de listas quando há reserva. Sem votos, há abstenção com rasto. Pedidos críticos são recusados.

O [ensaio de transferência](../benchmarks/qualification-060.md#pedidos-falados-com-categorias-ausentes) acrescentou 114 medições ao registo, mantendo as 3 686 anteriores. A classificação por unanimidade continua no consumidor. A fusão ativada por pedido é determinística. A [primeira instalação](../benchmarks/results/offline-rankfusion.json) passou os 408 testes com pesos. A [regressão quotidiana seguinte](../benchmarks/results/daily-rankfusion-dev.json) encontrou quatro pedidos de análise de código que pediram esclarecimento. O módulo `daily.py` tinha atingido 100 129 caracteres, acima dos 100 000 suportados para análise estrutural.

A separação da [apresentação das respostas](../src/model_pool_mcp/presentation.py) reduziu `daily.py` a 87 539 caracteres. Mantivemos o limite de entrada. A [nova regressão](../benchmarks/results/daily-rankreply.json) passou 324 verificações de desenvolvimento e 432 finais, sem carregamentos de modelos ou geração. A [instalação limpa corrigida](../benchmarks/results/offline-rankreply.json) passou os 408 testes com pesos e a reversão. A [reconstrução](../benchmarks/results/rebuilt-rankreply.json) confirmou um pacote idêntico nesta máquina. A [nova execução das duas estratégias](../benchmarks/results/minds-repeat.json) reproduziu os resultados da fusão antes da separação.

## Seleção offline de regras para revisão humana

A [nova opção da CLI](operations.md#choosing-a-rule-for-human-review) compara pares de registos de uma população de cada vez. O [comparador](../src/model_pool_mcp/review_selection.py) só recomenda para revisão humana quando a precisão observada atinge 98%, a cobertura atinge o limite solicitado e a perda é inferior à de omitir todos os pedidos. Os limites de tempo e memória exigem medições nos dois grupos. A análise conserva os impedimentos à qualificação. A separação impede que um diagnóstico altere a política de execução. Os [testes](../tests/test_review_selection.py) cobrem combinações indevidas, exposição de informação nos erros da CLI, limites e empates.

Nas [35 comparações com o pacote instalado](../benchmarks/results/hint-review.json), os sete conjuntos receberam cinco cenários cada. Confirmámos o resultado com a aritmética do [consumidor](../examples/review_choice.py) para a proporção observada. Com 30% de cobertura mínima e preço dez, a escolha foi reserva unânime em BANKING77, dupla BM25 e E5 em CLINC e MInDS português e E5 em MInDS inglês. Nenhuma regra passou nos três serviços do [HINT3](../benchmarks/qualification-060.md#pedidos-reais-em-três-serviços). Baixar a exigência para 1% admitiu a variante para categorias raras em Curekart e a dupla em Sofmattress. A imposição de um p95 de 60 s deixou todos os conjuntos sem escolha porque falta o tempo completo por grupo. A análise reutiliza os próprios dados de avaliação e não demonstra ganho independente.

Os 48 registos suplementares conservaram as 3 800 identidades anteriores. A [regressão](../benchmarks/results/daily-hint-final.json) passou 329 pedidos de desenvolvimento e 437 finais com zero carregamentos e zero geração. A [instalação offline](../benchmarks/results/offline-hint.json) passou 415 testes com pesos e recuperou a instalação anterior. A [reconstrução](../benchmarks/results/rebuilt-hint.json) reproduziu os bytes do pacote. A [matriz local](#matriz-local-de-compatibilidade) cobre as três versões com o perfil reduzido. A versão continua experimental.

O [ensaio de tempo por pedido](../benchmarks/qualification-060.md#latência-de-um-pedido-com-o-índice-preparado) mediu o percurso completo com índice preparado no serviço menor. A comparação por limites de latência voltou a funcionar com medições dos dois grupos. A falta de cobertura manteve todas as opções de fora a 30%. Os quatro registos de tempo desta repetição ficam no [diagnóstico separado](../benchmarks/results/hint-cost.json). A [primeira regressão](../benchmarks/results/daily-hint.json) e a repetição após atualizar a documentação identificam as respetivas entradas.

## Fusão concorrente de listas privadas

O [planeador](../src/model_pool_mcp/daily.py) passou a admitir na [reserva nativa opcional](operations.md#optional-capacity-for-native-operations) uma fusão determinística de listas já fornecidas, sem ficheiro, modelo ou dependência. O grafo tem de conter apenas o nó de reordenação. O motor continua a recusar chamadas a processos auxiliares nessa reserva e mantém o controlo de risco crítico. A ativação pertence ao administrador local de cada consumidor. A instalação habitual continua a usar a admissão partilhada.

Com dois consumidores, o tempo total diminuiu entre 30,02% e 51,17% no [ensaio HINT3 com o E5](../benchmarks/qualification-060.md#fusão-de-listas-durante-inferência-de-outro-consumidor) e entre 19,29% e 27,06% na [transferência MInDS com o MiniLM](../benchmarks/qualification-060.md#transferência-da-concorrência-para-minds-e-minilm). O ganho concentra-se nos pedidos que coincidiam com a vetorização. O p95 de todas as fusões em MInDS piorou com a reserva. A carga sintética e a execução num único anfitrião limitam o alcance da comparação.

O [relatório local de custos](../src/model_pool_mcp/benchmark.py) distingue a memória da CLI da árvore de processos auxiliares, mantém as métricas legadas e retira da proveniência do relatório o identificador privado da pesquisa. O MCP não comunica aos clientes o pico de memória do processo partilhado. Os [testes do motor](../tests/test_native_fusion.py) cobrem permissões, bloqueios, medições parciais e recusas. Os [testes da experiência](../benchmarks/test_fusion_contention.py) conferem as duas ordens da comparação e os cálculos de tempo.

A [instalação limpa](../benchmarks/results/offline-parallelrank.json) passou 421 testes com pesos e recuperou a referência anterior. A [reconstrução](../benchmarks/results/rebuilt-parallelrank.json) gerou os mesmos bytes. Na [matriz local](#matriz-local-de-compatibilidade) passaram por versão 414 testes do motor e 671 dos avaliadores. Os sete casos omitidos em cada instalação reduzida passaram na completa. A [regressão quotidiana](../benchmarks/results/daily-parallelrank.json) inclui os novos testes de fusão entre os ficheiros analisados.

### Escolher pares quando faltam traduções

O [consumidor de investigação](../examples/reciprocal_match.py) testa a correspondência recíproca com uma opção explícita de ausência e uma regra de apoio mínimo. Os [dois ensaios com seis aplicações](../benchmarks/qualification-060.md#correspondência-recíproca-em-seis-catálogos) usaram as mesmas revisões do E5 e MiniLM e o mesmo pacote do ensaio de fusão. Na confirmação a equipa acertou em 509 de 515 sugestões, com 71,53% de cobertura. Só duas das três aplicações cumpriram todos os critérios. A auditoria reproduziu as escolhas por uma segunda fórmula e isolou o custo dos vetos. O modelo por defeito, as decisões automáticas e o protocolo permanecem inalterados.

Os [12 testes adicionais](../benchmarks/test_reciprocal.py) cobrem o cálculo nos dois sentidos, recusas, custo, identidade das provas e a contagem de pares em falta. A [nova matriz](#matriz-local-de-compatibilidade) e o [recibo](../benchmarks/results/delivery-reciprocal.json) reutilizam o pacote que passou a instalação completa com pesos.

### Rever listas com muitas correspondências

O [modo centrado](operations.md#review-two-lists-with-high-overlap) usa um codificador e mantém os dois ficheiros como dependências de cada resultado. O modo é opcional e experimental. A [primeira experiência](../benchmarks/qualification-060.md#centrar-cada-lista-antes-de-escolher-uma-tradução) manteve a equipa fora do motor. A [prova direta](../benchmarks/qualification-060.md#correspondência-centrada-no-motor) com E5 reduziu a perda nas três aplicações com listas completas. As listas parciais do Anaconda ficaram abaixo do limiar de precisão. A [verificação separada](../benchmarks/results/dense-replay.json) reproduziu as propostas a partir de lotes independentes de vetores. A opção destina-se a revisão humana. Retirar `alignment_mode` repõe a regra anterior.

A [instalação completa](../benchmarks/results/offline-centering.json) passou 426 testes com pesos e recuperou a referência. A [segunda compilação](../benchmarks/results/rebuilt-centering.json) produziu bytes idênticos. A [regressão diária](../benchmarks/results/daily-centering.json) passou 329 pedidos de desenvolvimento e 442 finais sem carregar modelos nem gerar texto. A aplicação instalada do proprietário mantém-se na 0.5.1.

### Verificação da resposta apresentada e de estatísticas inteiras

A [comparação das respostas](../benchmarks/qualification-060.md#q07--conferir-o-número-que-o-utilizador-lê) mostrou que o consumidor podia receber um ótimo certo no JSON e perder algarismos no texto. O motor valida os índices, a capacidade, a quantidade e o total antes de apresentar o inteiro completo. A deteção de idioma reconhece «Otimiza a seleção». Os campos numéricos `values`, `weights` e `capacity` rejeitam booleanos e texto numérico. Os clientes devem enviar números JSON.

O novo [verificador de estatística](operations.md#verified-statistics-for-explicit-integer-lists) usa as frequências e os dois primeiros momentos inteiros da entrada original. Apura as posições por contagem acumulada e compara a variância exata com os quadrados dos pontos médios entre o desvio proposto e os dois números representáveis adjacentes. Uma igualdade na fronteira leva à recusa. O cálculo principal recebe uma cópia da série. O segundo passo verifica os nove campos sem chamar a rotina que os produziu.

O [ensaio de perturbação](../benchmarks/moments_check.py) percorreu os 1 024 comprimentos permitidos, incluindo séries quase constantes perto do máximo, extremos alternados e sequências com valores positivos e negativos. Em cada versão, [Python 3.11](../benchmarks/results/moments311.json), [3.12](../benchmarks/results/moments312.json) e [3.13](../benchmarks/results/moments313.json), o verificador aceitou as 3 072 propostas originais e recusou as 27 648 alterações individuais. Em cada alteração aumentou-se a contagem em um ou avançou-se um único número representável num dos restantes campos. Trata-se de um teste de componente com entradas geradas.

O [consumidor de revisão](../examples/review_budget.py) encadeou duas decisões críticas sobre [50 filas de metadados externos](../benchmarks/qualification-060.md#q07--filas-de-revisão-de-imagens). O resultado permite usar a prova numa aplicação com entradas explícitas. A vantagem observada sobre a ordenação por rácio pertence ao otimizador. A segunda passagem confirmou o resultado do otimizador individual nas 50 filas.

A [instalação completa](../benchmarks/results/offline-exactdisplay.json) passou 432 testes com pesos e a reversão recuperou a referência. A [reconstrução](../benchmarks/results/rebuilt-exactdisplay.json) preservou os bytes do pacote. A [regressão quotidiana](../benchmarks/results/daily-exactdisplay.json) passou 329 pedidos de desenvolvimento e 442 finais. Estes ensaios não alteraram o motor instalado por defeito.

### Veto de uma configuração frágil em diagnóstico

O [seletor com diagnóstico](operations.md#check-a-choice-against-a-second-scenario) avalia todas as alternativas sobre o mesmo conjunto de origens e exige uma segunda vista de cada população. Preserva a escolha da avaliação em `evaluation_choice`. Cada método tem de passar nos dois cenários de cada origem. Os diagnósticos podem vetar uma configuração e deixam intacto o custo usado para ordenar as restantes. Uma aplicação repetida com traduções em falta continua a contar como uma só origem.

A [CLI de desenvolvimento](../src/model_pool_mcp/cli.py) mantém `--select` e acrescenta `--stress`. Os [controlos sobre cópias](../benchmarks/results/stress-controls.json) confirmam sete recusas de entradas incompatíveis e quatro vetos por risco observado ou evidência insuficiente. As outras opções de qualificação mantêm os mesmos argumentos. A verificação restringe-se aos registos fornecidos. Uma origem omitida ou falsamente rotulada precisa de auditoria do plano e da recolha.

Na [reavaliação de 18 aplicações](../benchmarks/qualification-060.md#testar-a-escolha-noutra-aplicação), o filtro evitou três escolhas inválidas com cobertura mínima de 50% e reduziu as escolhas válidas de seis para cinco. Com o limite adicional de dez segundos no percentil 95, aumentou de quatro para cinco as escolhas válidas. A aplicação automática continua bloqueada. Os ensaios medem propostas para revisão humana e preservam os perfis ativos.

Na [prova com 480 entradas de três aplicações novas](../benchmarks/qualification-060.md#transferência-da-escolha-para-três-aplicações) houve empate entre os seletores. Ao repor o comprimento das listas com traduções alheias, a atribuição global reduziu a perda de 130 para 32 face à cascata. O E5 centrado teve perda de 72 e demorou menos de metade do tempo por acerto da atribuição global. O erro comum aos dois modelos justifica testar uma verificação de natureza diferente antes de considerar qualquer ativação automática.

O [perfil completo](../benchmarks/results/offline-stresschoice.json) passou 436 testes com pesos e a reversão. A [reconstrução](../benchmarks/results/rebuilt-stresschoice.json) produziu bytes idênticos. Na [regressão quotidiana](../benchmarks/results/daily-stresschoice.json) passaram 329 casos de desenvolvimento e 442 finais. Os três perfis reduzidos usam o mesmo pacote de desenvolvimento.

Uma [verificação de códigos e números em mensagens](../benchmarks/qualification-060.md#um-erro-partilhado-pelos-nove-métodos-com-modelos) detetou o erro comum, mas teria retirado 15 ligações corretas à atribuição global. Também falhou o critério nas três aplicações da repetição com E5 centrado. O exemplo de investigação permanece fora do motor.

### Auditoria do consumidor bilingue e custo da escolha

O [novo consumidor de teste](../benchmarks/audited_pairs.py) usa o mesmo pacote e duas revisões fixas dos modelos. Os dados, as referências e a observação de processos ficam no ambiente de investigação. A [reconciliação](../benchmarks/audited_records.py) valida os pedidos e os processos antes de adicionar as medições ao registo. O número de escolhas de operação é medido por pedido. Os acertos, erros e abstenções são medidos por mensagem. A ausência de eventos de rede observados está limitada ao [âmbito descrito no procedimento](../benchmarks/access-060.md#auditoria-de-pedidos-de-alinhamento-bilingues).

Na [prova direta](../benchmarks/qualification-060.md#auditoria-bilingue-nas-três-aplicações-seguintes), as 27 avaliações principais passaram a auditoria individual. Só dois métodos passaram também os limites explícitos no diagnóstico das três aplicações. A [CLI](../benchmarks/results/audited-selection.json) propôs MiniLM centrado pelo custo de execução. A atribuição global teve menor perda nas seis combinações de aplicação e vista face a esse método. O E5 centrado teve menor perda que a atribuição global nas três listas completas. A [reprodução por aplicação omitida](../benchmarks/results/audited-transfer.json) mostrou uma falha de transferência em três para cada uma das prioridades testadas. A hipótese de superioridade geral da atribuição global falhou e a recomendação continua offline.

O pacote anterior passou de novo os [três perfis reduzidos](#matriz-local-de-compatibilidade). Os 707 testes de avaliação incluem oito novos testes da auditoria. Os sete testes que requerem dependências adicionais ficaram fora de cada perfil reduzido e constam da instalação completa com pesos. O [recibo](../benchmarks/results/delivery-alarmreview.json) liga a matriz ao mesmo pacote verificado. O próximo ensaio deve testar os dois candidatos e os controlos em novas origens com limites de tempo pré-definidos, distinguindo o custo do segundo participante da redução de erros.

### Valorar o tempo de um especialista adicional

A [opção de desenvolvimento](operations.md#price-the-time-spent-reducing-errors) `qualification --tradeoff` recebe os limites de `--stress`, a identificação explícita da perda média por caso e quantos milissegundos vale evitar uma unidade dessa perda. Só admite uma métrica de minimização com valores não negativos. A interpretação como média aditiva depende do contrato do avaliador. Percentagens de acerto, somas e quantis não servem como entrada.

O [seletor](../src/model_pool_mcp/tradeoff.py) toma como referência o método de menor duração total que respeitou os requisitos nas avaliações e nos diagnósticos. Para cada alternativa elegível e cada origem calcula quantas unidades de perda se evitam, multiplicando a diferença entre as médias pelo número de casos. Subtrai o tempo adicional ao valor dessa redução. Um aumento de perda ou um saldo negativo em qualquer uma das vistas impede a troca. O diagnóstico pode vetar a alternativa. Somente as avaliações principais contribuem para o saldo usado na ordenação. Em igualdade de saldo, prevalecem o menor tempo observado e depois o nome da configuração.

O uso é offline, com decisão explicada por origem e sem escrita em perfis ativos. Os [testes do motor](../tests/test_qualification.py) verificam a fronteira do preço, a troca de ordem, a falta de confirmação, o veto de uma única origem, o limite numérico e a integridade dos registos. O [perfil completo](../benchmarks/results/offline-pricedreview.json) passou 441 testes com pesos e a reversão. As [duas reconstruções](../benchmarks/results/rebuilt-pricedreview.json) foram idênticas à instalação. Na [regressão quotidiana](../benchmarks/results/daily-pricedreview.json) passaram 334 casos de desenvolvimento e 442 finais sem carregar modelos nem gerar texto.

Na [validação em três novas aplicações](../benchmarks/qualification-060.md#quanto-tempo-vale-evitar-um-erro-de-alinhamento), nenhum dos quatro perfis se transferiu para todas as origens. A equipa reduziu a perda nas seis comparações com o MiniLM centrado, mas falhou a precisão em duas listas parciais. O E5 centrado teve menor perda em todas as células. A [primeira tentativa interrompida](../benchmarks/results/priced-interruption.json) está separada do registo de qualificação.

A [matriz de telemetria](../benchmarks/results/delivery-alarmreview.json) reutilizou a instalação de desenvolvimento e acrescentou cinco testes do avaliador de Q02. A [recontagem por evento](../benchmarks/qualification-060.md#q02--quanto-custa-chegar-tarde) distingue o atraso dos acertos comuns do atraso das deteções adicionais. Os controlos constantes e os custos limitados por evento são diagnósticos posteriores.

### Duas decisões críticas sobre a mesma matriz

O [planeador](../src/model_pool_mcp/decisions.py) mantém os dois objetivos quando o pedido identifica expressamente um sistema linear e restrições em partes coordenadas da instrução e fornece uma matriz. A palavra «resolve» por si só continua a permitir um pedido apenas de restrições. A alternativa «ou» pede esclarecimento. Em risco crítico, os dois objetivos precisam do orçamento integral antes de começar.

O [rasto](../src/model_pool_mcp/graph.py) reconcilia cada proposta com a operação, os passos cobrados, os identificadores de evidência, a dependência do verificador e o método aplicado antes de devolver os resultados. Uma divergência bloqueia a entrega. O método para restrições corresponde ao certificado efetivo de viabilidade ou incompatibilidade. O [contrato JSON](engine.md#critical-decision-traces) mantém `execution.steps` e acrescenta `execution.critical_checks` quando há decisões críticas aceites. Os [testes](../tests/test_certificates.py) cobrem a política do consumidor, ausência de verificação, troca de identificadores, adulteração da origem e falha da segunda verificação.

A [instalação intermédia](../benchmarks/results/offline-criticaltrace.json) passou 446 testes e a reversão. A reconstrução com as fontes correntes detetou uma alteração de `decisions.py` durante o ensaio. Duas reconstruções a partir da cópia intermédia preservada confirmaram o conteúdo dessa versão. A [nova instalação completa](../benchmarks/results/offline-matrixproof.json) com a correção de planeamento passou 448 testes e a reversão. As [duas reconstruções](../benchmarks/results/rebuilt-matrixproof.json) coincidiram com o pacote usado na [matriz](../benchmarks/results/delivery-matrixproof.json). A [prova de balanço](../benchmarks/qualification-060.md#q02--reconstituir-o-balanço-dos-alarmes) tem verificação separada. A [regressão diária](../benchmarks/results/daily-matrixproof.json) conserva a separação por origem.

### Dependências de visão e rasto das recusas

A [resolução de fornecedores](../src/model_pool_mcp/service.py) verifica a presença dos módulos NumPy, ONNX Runtime e Pillow para a visão ONNX e acrescenta tokenizers para uma consulta de texto CLIP. O [grafo](../src/model_pool_mcp/families.py) sinaliza a rejeição antes da inferência. A execução repete a verificação e inclui as versões das dependências de imagem na proveniência das operações entregues. A deteção dos módulos não os importa nem instala. Mantêm-se o orçamento e as exclusões.

Os [testes do motor](../tests/test_no_matches.py) simulam a falta de cada módulo e confirmam que nenhum processo é lançado. A [verificação no ambiente de investigação](../benchmarks/qualification-060.md#rastreabilidade-das-recusas-históricas) compara os dois estados de instalação, incluindo a via de texto do CLIP. A [instalação completa](../benchmarks/results/offline-visiondeps.json) passou 450 testes e regressou à versão anterior. A [reconstrução](../benchmarks/results/rebuilt-visiondeps.json) coincidiu com o pacote dos três ambientes da [matriz](../benchmarks/results/delivery-visiondeps.json). A [auditoria quotidiana](../benchmarks/results/daily-visiondeps.json) mede em separado o comportamento dos pedidos habituais.

### Sensibilidade da seleção a pedidos sem categoria

O [seletor de revisão](../src/model_pool_mcp/review_selection.py) aceita `max_unsupported_percent`. O controlo é opcional e conserva a comparação anterior quando o parâmetro está ausente. Usa as taxas condicionais observadas para testar os extremos do intervalo, mantém as exclusões originais e continua a ordenar por perda observada. Os [testes](../tests/test_review_selection.py) incluem empate com a recusa total, 98% exatos, falta de propostas, alterações de cobertura e uma troca de regra.

A [comparação independente de cálculos](../benchmarks/results/review-shift.json) incluiu 96 cenários nas oito populações disponíveis. O preço dez teve também paridade entre a CLI e a função interna. A [prova Snips](../benchmarks/qualification-060.md#snips--quando-compensa-acrescentar-pesquisa-por-palavras-ao-e5) foi congelada antes da execução no motor anterior. A sensibilidade foi estudada depois de conhecer as pontuações. O novo parâmetro só limita a seleção para revisão humana.

A [instalação offline](../benchmarks/results/offline-reviewshift.json) passou 454 testes com pesos locais, verificou a CLI e o protocolo stdio e repôs o pacote anterior. As [duas reconstruções](../benchmarks/results/rebuilt-reviewshift.json) foram idênticas à distribuição ensaiada. Na primeira passagem reduzida em Python 3.11, o teste do painel detetou a contagem antiga de experiências na documentação. Atualizámos o roteiro e este plano com as dez novas medições mantendo os resultados anteriores.

### Escalada condicionada pela possibilidade de unanimidade

A operação `rerank` admite uma [verificação opcional](operations.md#checking-whether-to-call-a-second-ranker) a partir de uma lista. O [núcleo](../src/model_pool_mcp/rank_bound.py) calcula o maior número de posições que ainda podem pertencer ao mesmo grupo, com margem conservadora nos empates. Um segundo cálculo enumera comprimentos possíveis antes de entregar a evidência. A pré-visualização identifica o método. A execução custa um passo determinístico e não prevê categorias.

O [consumidor de exemplo](../examples/unanimous_review.py) envia grupos locais por posição e mantém as categorias no seu lado. Se não houver possibilidade de unanimidade, abstém-se. Nos restantes casos ainda precisa da segunda pesquisa, da fusão e do voto. O [contrato](engine.md#when-unanimity-is-impossible) limita o uso a duas listas sem reservas com pesos iguais. Os [testes](../tests/test_rank_bound.py) percorrem as 67 600 combinações de duas listas ordenadas parciais e de categorias binárias num catálogo de quatro elementos. Acrescentam 2 000 casos pseudoaleatórios, validação de empates, recusas por política e paridade bilingue.

A [comparação direta e em arquivo](../benchmarks/qualification-060.md#quando-dispensar-a-segunda-consulta) mantém a regra de revisão e todas as suas propostas. Os resultados de custo ficam separados do registo de qualidade para não duplicar as avaliações das mesmas populações. O comportamento por defeito mantém-se.

A [instalação completa](../benchmarks/results/offline-rankbound.json) passou 461 testes com pesos e a reversão. As [duas reconstruções](../benchmarks/results/rebuilt-rankbound.json) reproduziram o pacote da [matriz local](../benchmarks/results/delivery-rankbound.json). Na [regressão diária](../benchmarks/results/daily-rankbound.json), passaram 339 pedidos de desenvolvimento e 447 de avaliação. A prova de entrega numa segunda máquina com pesos continua em aberto.

### Consumidor de revisão de pedidos compostos

O [consumidor de exemplo](../examples/multi_intents.py) implementa voto por componente, acordo entre conjuntos de intenções e comparação com o exemplo mais próximo. Reutiliza `embed` e `rerank` para trabalhar com índices privados de cada especialista. O núcleo permanece independente das categorias de banca e hotelaria. A [verificação de omissões](../examples/intent_cues.py) devolve ao consumidor as palavras que sustentam a sugestão, o número de exemplos positivos, as posições consultadas e os métodos que recuperaram essa intenção. Estas informações são privadas. A confirmação por exemplos do mesmo catálogo não constitui verificação independente.

A [prova em NLU++](../benchmarks/qualification-060.md#pedidos-com-várias-intenções-em-nlu) separa conjuntos completos de resultados parciais. O [registo](../benchmarks/nlu_records.py) reconcilia as contagens e as transições de 26 alternativas em dois domínios. São seis medições de referência e 46 do sistema conjunto. As verificações posteriores são diagnósticos sobre as mesmas previsões. Os [testes](../benchmarks/test_nlu_review.py) incluem provas de exclusão de textos coincidentes, custos de abstenção, regressões introduzidas e rejeição de totais adulterados. A qualificação de pedidos compostos continua em aberto.

A primeira execução reduzida em 3.11 detetou que a contagem no roteiro ainda não incluía os registos de NLU++. Após reconciliar os totais, a [matriz completa](../benchmarks/results/delivery-nlureview.json) validou o mesmo pacote do motor com os 13 novos testes de avaliação. A [regressão local](../benchmarks/results/daily-nlureview.json) abrange a documentação atualizada.

### Execução de pedidos compostos incompletos

O planeador liga os termos entre aspas às cláusulas ativas e distingue pesquisa literal, semântica e procura de anomalias. A [resposta estruturada](engine.md#incomplete-compound-instructions) identifica a tarefa e o argumento em falta. No modo estrito, uma pendência impede o início das operações. Se o orçamento se esgotar em execução, o consumidor pode identificar as tarefas que ficaram por executar. O [ensaio antes e depois](../benchmarks/qualification-060.md#tarefas-pendentes-em-pedidos-compostos) mede a correção em português e inglês.

A [instalação completa](../benchmarks/results/offline-compound.json) passou 468 testes com pesos e a reversão. Usou um ambiente novo e uma cópia privada da cache de dependências já preenchida. As [duas reconstruções](../benchmarks/results/rebuilt-compound.json) reproduziram o mesmo pacote nas [três versões de Python](../benchmarks/results/delivery-compound.json). A [regressão diária](../benchmarks/results/daily-compound-final.json) cobre 339 casos de desenvolvimento e 452 de avaliação. A entrega numa máquina independente continua em aberto.

### Previsão direta e encadeada a dois anos

O [consumidor de turismo](../benchmarks/tourism_long.py) usa os mesmos contratos de previsão e capacidade em chamadas consecutivas. O [piloto](../benchmarks/qualification-060.md#turismo-a-dois-anos) confirmou as previsões anteriores e separou o efeito de encadear pedidos do efeito de autorizar pares. Não alterámos o método predefinido. A [matriz local](../benchmarks/results/delivery-tourismlong.json) validou o pacote anterior com mais seis testes de avaliação. A [regressão diária](../benchmarks/results/daily-tourismlong.json) verifica os pedidos sobre a documentação atualizada.

### Pesquisa após uma exclusão inicial

O [planeador](engine.md#incomplete-compound-instructions) reconhece pesquisas entre aspas após «sem» e «without» no início de um pedido, incluindo aspas simples tipográficas. A [comparação dos dois pacotes](../benchmarks/qualification-060.md#ordem-da-pesquisa-e-âmbito-das-exclusões) cobre a ordem dos verbos e as listas que mantêm a pesquisa excluída.

A [instalação isolada](../benchmarks/results/offline-introsearch.json) passou 472 testes com pesos e a reversão. A cache de dependências já estava preenchida. As [reconstruções](../benchmarks/results/rebuilt-introsearch.json) e a [matriz](../benchmarks/results/delivery-introsearch.json) identificam o pacote. A [regressão diária](../benchmarks/results/daily-introsearch-final.json) mantém a avaliação separada da prova dirigida. A confirmação de turismo usa o pacote anterior já fixado no plano.

### Cancelar consultas com lugares reservados

O [contrato experimental](operations.md#checking-reserved-places-before-the-next-lookup) acrescenta a `rerank` uma verificação antes de concluir uma fusão com reservas. O motor valida o âmbito e os grupos por posição e reconstrói os lugares obrigatórios. As categorias ficam no consumidor. Os [testes](../tests/test_reserved_check.py) incluem 1 200 conclusões de listas com reservas. O [exemplo de revisão](../examples/reserved_review.py) confere a decisão do motor. A [ordem de consulta](../examples/reserved_order.py) é opcional.

Nos [pedidos com transcrições](../benchmarks/qualification-060.md#reserva-de-lugares-e-ordem-de-consulta), a [paragem antecipada](../benchmarks/results/reserved-check.json) manteve as propostas com menos cargas e menos tempo nas duas línguas. A [escolha da ordem](../benchmarks/results/reserved-order.json) falhou o requisito de melhoria estrita em cada transferência. Ambas as provas usaram dados já conhecidos. Os resultados continuam fora da decisão automática e do registo de qualificação.

A [instalação isolada](../benchmarks/results/offline-reservedcheck.json) passou 477 testes com pesos e a reversão, com dependências já disponíveis no projeto. As [duas reconstruções](../benchmarks/results/rebuilt-reservedcheck.json) coincidiram byte a byte. A [matriz local](../benchmarks/results/delivery-reservedcheck.json) identifica a mesma compilação nos três ambientes reduzidos. A [regressão diária](../benchmarks/results/daily-reservedcheck-final.json) separa 339 casos de desenvolvimento e 457 de avaliação. A confirmação de turismo conserva a instalação anterior definida no plano.

Na [primeira passagem diária](../benchmarks/results/daily-reservedcheck.json), uma pesquisa literal de desenvolvimento passou de resposta completa a parcial. O ficheiro `presentation.py` passou de 497 a 519 ocorrências de `r`. O limite de apresentação é de 500 posições e a contagem conservou o total. As respostas parciais entram na cobertura publicada separadamente.

### Integridade do rasto antes da entrega

Uma injeção de falha na contagem de palavras mostrou que o motor podia devolver sucesso com uma dependência inexistente no recibo. O [controlo de entrega](engine.md#evidence-checks-before-delivery) confere as dependências, a origem dos dados e a relação entre as operações e os objetivos antes de expor resultados completos ou parciais. O código `invalid_evidence` conserva os passos cobrados e suprime o conteúdo. Os [testes](../tests/test_evidence_delivery.py) incluem troca entre objetivos, perda de um codificador, referências circulares e fontes incoerentes.

A [repetição de alinhamentos](../benchmarks/results/alignment-trace.json) confirmou o rasto nas 63 entregas, incluindo a escalada de revisão. A [reconciliação](../benchmarks/results/alignment-trace-diff.json) identificou a razão das seis diferenças face à versão original. A interpretação e os limites estão na [análise](../benchmarks/qualification-060.md#rasto-dos-alinhamentos-com-medidas).

A [instalação offline](../benchmarks/results/offline-evidencecheck.json) passou 481 testes com pesos e a reversão com a cache verificada. As [reconstruções](../benchmarks/results/rebuilt-evidencecheck.json) foram idênticas. Na primeira passagem reduzida em Python 3.11, o teste do relatório por família excedeu 30 s. A execução isolada reproduziu o relatório em 2,63 s. A [matriz](../benchmarks/results/delivery-evidencecheck.json) foi repetida com os mesmos limites, preservando o registo da falha. A [regressão diária](../benchmarks/results/daily-evidencecheck.json) tem 339 casos de desenvolvimento e 462 de avaliação.

### Políticas de modelos por consumidor

Na pré-visualização de uma fusão de listas, a configuração específica `MODEL_POOL_MIN_RERANK_MULTILINGUAL=experimental` permitia ignorar o mínimo global `qualified`. O motor de desenvolvimento passou a exigir o nível mais alto definido pelo operador e pelo pedido. A fusão experimental recusa esse caso com `quality_threshold`. Os [testes do motor](../tests/test_launcher_models.py) cobrem também a exclusão por dependência, um pedido com 64 exclusões, a invalidação de perfis e a rejeição de erros no nome de um modelo configurado pelo operador.

A variável [`MODEL_POOL_EXCLUDE_MODELS`](operations.md#local-consumer-boundaries-in-the-development-build) restringe modelos por processo. O [ensaio local](../benchmarks/results/launcher-scope.json) manteve dois servidores stdio ligados à mesma pasta. Um só podia usar o E5 para alinhar três frases PT/EN e o outro só o MiniLM. A descoberta, a pré-visualização e a execução concordaram. Os quatro percursos por cliente foram `analyze`, `ask` em português e inglês e a CLI. Cada um recuperou os três pares com evidência das duas fontes. Os pedidos de contagem devolveram 17 palavras sem inferência.

Ao excluir o modelo restante, quatro pedidos receberam `model_excluded`. O motor contabilizou a tentativa de alinhamento e a procura do codificador, com zero carregamentos. As duas referências do outro consumidor foram recusadas antes de debitar passos. As chamadas foram sequenciais. O [procedimento](../benchmarks/access-060.md#políticas-de-modelos-por-consumidor) usa frases sintéticas e operadores locais de confiança. A prova de desempenho sob concorrência e a qualificação da qualidade dos modelos são avaliações distintas.

A [instalação completa](../benchmarks/results/offline-launchpolicy.json) passou 488 testes com pesos e a reversão sem rede externa. As [reconstruções](../benchmarks/results/rebuilt-launchpolicy.json) produziram o mesmo pacote. O [recibo](../benchmarks/results/delivery-launchpolicy.json) liga-o à matriz reduzida. A [regressão quotidiana](../benchmarks/results/daily-launchpolicy-final.json) cobre as duas partições locais. A versão instalada por defeito e os perfis de qualidade ficaram intactos.

### Dependências antes de escolher o modelo

Com pesos reais e um ambiente reduzido, o [pacote anterior](../benchmarks/results/runtime-before.json) apresentou quatro modelos prontos e escolheu-os na pré-visualização. As quatro execuções falharam por falta de dependências e o número de carregamentos ficou indeterminado. O [pacote corrigido](../benchmarks/results/runtime-after.json) antecipou as quatro recusas. Os ficheiros instalados continuam visíveis no catálogo. A lista `ready` e a seleção descontam os componentes indisponíveis. O pedido indica o que falta para o formato concreto.

| Operação | Perfil reduzido após a correção | [Perfil completo](../benchmarks/results/runtime-full.json) |
|---|---|---|
| Transcrever | Falta o suporte de áudio | A transcrição contém a palavra esperada |
| Ler uma imagem | Falta Pillow | O texto contém o total de 123,45 |
| Analisar PDF | Faltam Docling, Docling Core e PDFium | O documento contém o total de 123,45 |
| Extrair entidades | Falta o conjunto de dependências do GLiNER | O nome esperado foi classificado como pessoa |
| Codificar texto | O E5 devolve um vetor válido | O E5 devolve um vetor válido |

Cada recusa consumiu um passo e terminou com zero carregamentos. Os cinco controlos positivos conservaram evidência. A [verificação de módulos](engine.md#provider-runtime-checks) antecede a criação do processo do modelo. A presença de um módulo ainda permite falhas binárias ou de importação. O [ensaio](../benchmarks/access-060.md#disponibilidade-antes-da-inferência) manteve os mesmos exemplos sintéticos e revisões dos modelos. Mede a admissão e a recuperação de capacidades num perfil completo, sem qualificar a precisão externa.

A [instalação completa](../benchmarks/results/offline-runtimecheck.json) passou 492 testes com pesos e a reversão offline. A [reconstrução](../benchmarks/results/rebuilt-runtimecheck.json) reproduziu o pacote. O [recibo](../benchmarks/results/delivery-runtimecheck.json) liga a matriz às fontes. A [regressão quotidiana](../benchmarks/results/daily-runtimecheck.json) mantém a divisão entre desenvolvimento e teste local.

### Comparação de linhas entre ficheiros e texto direto

Ao comparar duas fontes, o motor acrescentava uma quebra de linha após cada página. Um ficheiro que já terminava em LF podia ganhar uma linha vazia. O mesmo conteúdo enviado diretamente não a tinha. O [motor](../src/model_pool_mcp/daily.py) passou a separar as linhas de cada página antes de as juntar por fonte. Os dois percursos usam a [mesma comparação](../src/model_pool_mcp/native.py). Uma quebra que termina a última linha não cria outra. Uma linha vazia verdadeira continua a fazer diferença. A operação compara o texto extraído, sem certificar identidade binária ou visual.

Os [testes](../tests/test_graph.py) cobrem LF, CRLF, omissão do terminador, inserções e os limites de 5 000 e 5 001 linhas. Os cinco exemplos de paridade falhavam no motor anterior. A [prova em tabelas públicas](../benchmarks/qualification-060.md#comparação-de-tabelas-de-fusos-horários) usou os dois pacotes através de MCP e CLI. A [instalação completa](../benchmarks/results/offline-lineproof.json) passou 494 testes e a reversão. A [reconstrução](../benchmarks/results/rebuilt-lineproof.json) é idêntica. O [recibo](../benchmarks/results/delivery-lineproof.json) e a [regressão local](../benchmarks/results/daily-lineproof.json) identificam a compilação de desenvolvimento.

### Verificar o enunciado antes de aceitar uma solução

A [leitura de equações](../src/model_pool_mcp/native.py) reconhecia um sufixo válido depois de descartar parte da expressão. Por exemplo, em `2.5 = x` o pedido podia chegar ao resolvedor como `5 = x`. O certificado confirmava essa matriz. A leitura agora exige a expressão completa e verifica se o formato numérico preserva cada coeficiente. Se a equação e os dados estruturados não coincidirem, o [motor](../src/model_pool_mcp/daily.py) recusa com `conflict`, inclusive na pré-visualização. Mantém-se o limite de 32 equações. A [sintaxe suportada](engine.md#critical-decision-traces) usa ponto decimal.

Em risco crítico o [verificador](../src/model_pool_mcp/graph.py) mantém a confirmação da unicidade e da solução racional e volta a avaliar os dois membros de cada equação textual por substituição. Os [testes](../tests/test_certificates.py) incluem uma matriz deliberadamente alterada cuja solução passaria na verificação matricial. O resultado é retido antes da apresentação. O [consumidor de catálogos](../examples/catalog_pack.py) usa apenas respostas públicas. Os [resultados](../benchmarks/qualification-060.md#seleção-de-catálogos-para-uso-offline) preservam as falhas anteriores em separado.

A [instalação com pesos](../benchmarks/results/offline-equationcheck.json) passou 499 testes e a reversão sem rede. A [segunda compilação](../benchmarks/results/rebuilt-equationcheck.json) produziu o mesmo pacote. O [recibo](../benchmarks/results/delivery-equationcheck.json) e a [regressão](../benchmarks/results/daily-equationcheck.json) identificam a versão de desenvolvimento.

### Correspondência entre a página pedida e a evidência

A pré-visualização de `read_page` podia indicar a página 3 enquanto o trabalhador lia a página 1. O [planeador](../src/model_pool_mcp/decisions.py) distingue números de página de termos entre aspas. A [execução](../src/model_pool_mcp/daily.py) valida conflitos com os campos explícitos, aplica a página escolhida e verifica a estabilidade do total por documento. A [fronteira do trabalhador](../src/model_pool_mcp/graph.py) valida os tipos, os limites e a identidade da página. Uma pesquisa integral pára quando a primeira leitura revela mais de 30 páginas. O limite de texto continua em 400 000 caracteres.

Na [comparação offline](../benchmarks/qualification-060.md#seleção-de-páginas-em-manuais-pdf) as 18 leituras estruturadas passaram a corresponder ao pedido. Os [testes](../tests/test_extraction_limits.py) cobrem também intervalos, conflitos entre argumentos e alterações do total. A [instalação completa](../benchmarks/results/offline-pagelimits.json) passou 506 testes, a reversão recuperou a base e a [reconstrução](../benchmarks/results/rebuilt-pagelimits.json) produziu os mesmos bytes. O resultado limita-se à seleção de páginas numeradas e à contagem. A qualidade integral da leitura e a cooperação entre modelos continuam a exigir provas próprias.

### Verificação da suficiência dos exemplos antes de consultar especialistas

O consumidor de exemplo [SupportVote](../examples/support_vote.py) verifica a possibilidade de unanimidade antes de pedir a primeira ordenação. Cada texto normalizado conta uma vez. Um texto com rótulos contraditórios não conta para o mínimo de nenhuma categoria. Quando não há categorias com exemplos suficientes, a resposta é `insufficient_support` com zero consultas. Os exemplos de categorias pequenas continuam a concorrer pela posição na pesquisa. Isto evita criar um consenso artificial retirando opções difíceis. O limiar continua em oito, com três disponível apenas por escolha explícita no exemplo. O [guia de utilização](operations.md#checking-catalogue-support-before-inference) explica a integração no consumidor.

No [teste de transferência](../benchmarks/qualification-060.md#apoio-técnico-com-poucos-exemplos-por-categoria), a verificação impediu trabalho desnecessário em Web Applications e a regra de três votos falhou nos dois serviços. Os 30 registos novos são diagnósticos de decisão conjunta e controlos de referência. Os casos com consulta dispensada ficam apenas no relatório. A [recontagem pela CLI instalada](../benchmarks/results/support-decision.json) e os [testes](../benchmarks/test_support_transfer.py) confirmam as contas das propostas, erros, omissões e custos. A identificação da opção mais económica para revisão no Ask Ubuntu é posterior à observação dos resultados. A prova continua a exigir replicação para qualquer promoção.

### Separar classificação de intenção e classificação de tema

O [planeador](../src/model_pool_mcp/decisions.py) reconhece pedidos PT e EN de intenção, mantém uma classificação temática pedida em separado e respeita negações. A [execução](../src/model_pool_mcp/daily.py) pergunta pelo pedido quando falta texto e recusa fontes contraditórias. O [validador](../src/model_pool_mcp/graph.py) confere a lista de alternativas, a ordem, os limites das pontuações e a decisão de abstenção. A [resposta](../src/model_pool_mcp/presentation.py) assinala a abstenção sem sugerir a primeira opção. O [contrato](engine.md#classifying-an-intent) explica o significado dos campos. O modelo, os pesos e os limiares são os mesmos.

A [repetição de casos conhecidos](../benchmarks/qualification-060.md#escolha-da-operação-de-intenção) confirmou a escolha da operação em 24 de 24 formulações e a igualdade dos resultados entre interfaces. A amostra inclui deliberadamente oito erros e oito abstenções. O classificador reproduziu-os. O [ensaio de instalação e reversão](../benchmarks/results/offline-intentroute.json) passou 513 testes com o perfil completo. A [reconstrução](../benchmarks/results/rebuilt-intentroute.json) confirmou a identidade do pacote.

### Afirmação e evidência em pedidos mistos

O planeador associa cada citação ao respetivo papel. Uma pesquisa separada conserva a sua consulta e uma informação em falta pode ser fornecida por campo estruturado. O motor rejeita papéis contraditórios antes da inferência. Uma relação só pode ser entregue com as três pontuações coerentes, incluindo nas comparações entre passagens. Os [testes](../tests/test_compound_requests.py) cobrem a ordem inversa, conflitos, consulta independente, campos incompletos e pontuações inválidas.

Na [prova bilingue](../benchmarks/qualification-060.md#direção-da-verificação-de-afirmações), as 24 comparações respeitaram a direção pedida. Houve três erros e três resultados neutros. O NLI mantém o estado experimental. A cobertura de pedidos em linguagem natural passou a 15 dos 35 contratos com medições diretas.


### Custo de verificação em caso de conflito

A [repetição pelo servidor](../benchmarks/qualification-060.md#custo-de-uma-recusa-por-conflito) recuperou a contagem de três carregamentos e o pico de memória numa recusa estruturada. A contagem exige que a sequência de operações coincida com os passos cobrados e que todas tenham terminado com proveniência e memória medidas. Uma medição incompleta continua a produzir um valor desconhecido. Os dados das passagens rejeitadas continuam privados.


### Avaliar a escalada antes de ativar uma equipa

A [nova opção da CLI](operations.md#replay-selective-review) simula três regras com os mesmos casos emparelhados. Pode consultar o segundo método após uma recusa, entregar o resultado da segunda consulta após uma aceitação ou reter apenas escolhas coincidentes. A ordem importa. A decisão de consultar usa apenas a presença da primeira resposta. A avaliação usa a referência depois de escolher a saída.

A [comparação de nove pares](../benchmarks/results/selective-review.json) conferiu os resultados agregados contra as respostas privadas, oito de pesquisa de passagens e um de verificação de afirmações. Os [testes](../tests/test_marginal.py) incluem acertos diferentes no mesmo caso, erros coincidentes, casos sem resposta, pares invertidos e recibos incompletos. As experiências originais permanecem no registo. O [diagnóstico](../benchmarks/qualification-060.md#quando-compensa-uma-segunda-opinião) usa o preço explícito de dez omissões por erro. Nenhuma regra passa a ser automática.

Para reproduzir as comparações antigas byte a byte, o comando na secção de medição marginal usa o ambiente anterior preservado. O resumo de implementação inclui o ficheiro completo do módulo. A opção `--marginal` conserva o formato anterior.


### Consumidor de ajuda offline

O [consumidor](../examples/help_search.py) constrói um índice local, envia ao contrato `rerank` apenas a consulta e os excertos com as opções de execução e confirma a posição e o texto antes de devolver uma referência para leitura. O motor instalado é o da matriz `reviewgate`. A nova matriz `deskhelp` repete os testes desse pacote com seis [testes adicionais do avaliador e consumidor](../benchmarks/test_desk_help.py).

O [registo](../benchmarks/desk_help_records.py) distingue 20 medições conjuntas e quatro controlos de referência nos dois idiomas. As condições com a página retirada ficam em diagnóstico. Os custos do BM25 sem processo de inferência estão no [relatório](../benchmarks/results/desk-help.json). As comparações por reprodução de votos não recebem custos imputados. Os [resultados](../benchmarks/qualification-060.md#pesquisa-de-ajuda-com-páginas-em-falta) mantêm a confirmação como sugestão sujeita a revisão.

### Confirmar referências antes de gastar o orçamento

Na pesquisa cooperativa com limite de apoio, o consumidor pode exigir até oito [referências literais](operations.md#requiring-references-in-a-reading-suggestion). A pré-visualização devolve a quantidade pedida e, com passagens em memória, antecipa as exclusões. O [motor](../src/model_pool_mcp/retrieval.py) mantém os votos e as posições originais. Verifica as referências localmente na mesma passagem. Se a escolha elegível do E5 não as contém, dispensa o revisor e recusa. Uma escolha exata também tem de satisfazer as referências. O resultado e a proveniência incluem as posições dos excertos no texto escolhido. Os [testes](../tests/test_retrieval.py) cobrem o limite de candidatos, a origem num ficheiro, versões numéricas, marcas Unicode, orçamento, empates, recusa sem texto e paridade das posições.

O [diagnóstico em manuais](../benchmarks/qualification-060.md#referências-obrigatórias-na-pesquisa) compara o mesmo pedido com e sem restrições e mede uma alternativa determinística no MCP. A via literal é preferível para chaves conhecidas e inequívocas. O consumidor conserva a responsabilidade de definir as referências e resolver a interseção dos resultados. A verificação da presença de palavras não avalia o sentido de uma afirmação. A configuração normal mantém-se.

### Correspondência exata na mesma linha

A opção [`literal_with`](operations.md#finding-a-unique-line-by-several-references) acrescenta uma a sete referências à consulta. O motor examina o texto completo ou um ficheiro de texto autorizado. A pesquisa normal mantém a contagem de ocorrências por fragmento. A nova via devolve as posições apenas quando há uma linha única com todas as referências. A pesquisa semântica e a função [nativa](../src/model_pool_mcp/native.py) partilham as regras de fronteira dos termos.

Para risco crítico, o plano exige um segundo passo antes de aceitar. O [verificador](../src/model_pool_mcp/graph.py) percorre os caracteres da fonte original e recompõe linha, coluna, limites e número de linhas válidas sem chamar o pesquisador. A operação e a verificação deixam evidências separadas. A [bateria de regressão](../tests/test_unique_line.py) cobre alterações dolosas de posição, fragmentos, limites de ficheiro e falta de orçamento.

A [prova XKB](../benchmarks/qualification-060.md#pesquisa-de-uma-linha-única-no-catálogo-de-teclados) entrou como diagnóstico. Três medições diretas usam os mesmos 60 pares. A quarta mede a interseção no consumidor de duas pesquisas simples. O controlo não oferece verificação crítica. As diferenças de âmbito e os dois reinícios do avaliador impedem tratar este ensaio como prova independente de promoção.

### Custo dos modelos selecionados

A [pré-visualização](operations.md#previewing-the-cost-of-cooperation) apresenta duas somas separadas. A proposta em `measured_model_ms` exige tempos qualificados. A escolha atual em `selected.profiled_ms` admite também perfis experimentais com a mesma revisão, operação e idioma. A lista identifica o estatuto, a dimensão da amostra e o número de unidades cobradas por perfil. Uma revisão diferente, uma amostra vazia ou um tempo inválido deixam uma lacuna explícita. A falta de fornecedor fica em `unavailable`.

Em pesquisa cooperativa, `with_encoders` acrescenta à parte obrigatória apenas os codificadores previstos em `retrieval_selection.encoder_order`. Pode haver paragem por consenso. Os restantes trabalhos condicionais ficam fora do cálculo. O [ensaio via MCP](../benchmarks/qualification-060.md#custo-dos-modelos-selecionados) mostrou que os custos podem estar incompletos ou sobrestimar a duração. O aviso `deadline_risk` assinala uma soma acima do prazo e não autoriza nem impede execuções. Calibrar por ambiente, tipo de entrada e dimensão da carga antes de mudar a política.

### Revisão de traduções e tempos locais

O [consumidor de revisão](../examples/translation_review.py) recebe duas listas de posições no mesmo espaço de candidatos. Contradição ou empate na liderança dispensa a terceira opinião. Um primeiro lugar comum permite consultar o reordenador. O consumidor exige a mesma escolha sem empate. A [prova em catálogos de aplicações](../benchmarks/qualification-060.md#pesquisa-de-traduções-entre-oito-opções) cobrou todos os modelos e mediu também a possibilidade de paragem antecipada por repetição dos votos. A regra falhou quando faltava a tradução correta. Não autoriza escolher automaticamente.

A [recontagem dos tempos](../benchmarks/results/shortlist-audit.json) comparou o tempo de `analyze` observado pelo consumidor com os tempos da pré-visualização e com a mediana de oito pedidos por método e idioma no GNU Make. Esta última estimativa reduziu o erro absoluto médio de 789 para 86 ms nos 48 pedidos com referência completa. O estudo usou um servidor local, execução sequencial e painéis fixos de oito mensagens curtas. Antes de usar estes tempos na seleção, verificar a transferência para outra instalação, tamanhos diferentes e cargas concorrentes. Manter as medições de velocidade separadas da qualificação de qualidade.

### Tempos de reordenação na sessão

O [servidor stdio](../src/model_pool_mcp/server.py) dispõe de uma [opção de arranque](operations.md#estimate-reranking-time-within-a-stdio-session) para apresentar a mediana das durações observadas em pedidos estruturados de reordenação. O processo exige uma identidade de consumidor e só acrescenta amostras depois de receber uma resposta completa com evidência. As amostras e a estimativa nunca passam de um processo para outro. A pré-visualização não acrescenta amostras. As revisões, o idioma, o número de candidatos, o intervalo de comprimento máximo, os votos lexicais, o número de threads e os modos de pesquisa e tratamento de textos longos distinguem as configurações.

A [verificação local](../benchmarks/qualification-060.md#tempos-de-reordenação-na-sessão) confirmou que a estimativa começa após oito sucessos compatíveis. O erro médio foi inferior ao da sessão anterior no conjunto dos pedidos e superior na glibc. A estimativa representa a duração típica de pedidos bem-sucedidos, sem transporte. Há subestimações e não existe garantia de prazo. A opção permanece desligada por defeito, sem alteração da seleção de modelos ou da qualificação.

### Transcrição do centro das reuniões AMI

Na [comparação em 20 reuniões](../benchmarks/qualification-060.md#transcrição-do-centro-das-reuniões-ami), fixar a temperatura do Whisper base permitiu reproduzir todos os segmentos nas três interfaces adicionais. A taxa de erro por palavra passou de 32,93% para 33,24%. O modo adaptativo mantém-se por defeito. A temperatura fixa continua disponível para quem precisa de reproduzir uma transcrição. O [registo](../benchmarks/ami_center_records.py) separa estas duas medições das decisões binárias e exclui ambas da promoção. O desafio M05 continua parcial, pois exige recuperar as intervenções relevantes para cada pergunta.

### Conferência de inventários por chave

A opção [`expected_keys_sha256`](operations.md#streaming-table-summaries) de `stats` permite exigir um conjunto de chaves exato após os filtros. O cálculo normal e o verificador crítico leem os registos em separado. A primeira leitura recebe uma cópia da especificação para evitar que uma alteração inadvertida afete a segunda. Os testes cobrem essa alteração, uma assinatura incorreta na primeira passagem, caracteres multibyte, linhas partidas, filtros e chaves que ficam iguais quando concatenadas sem comprimentos.

O [consumidor de inventários](../examples/archive_receipt.py) compara nomes e tamanhos com um manifesto independente. O MCP recebe uma tabela de chaves e quantidades e desconhece o formato dos pacotes. A [prova instalada](../benchmarks/qualification-060.md#conferência-de-inventários-por-chave) confirmou os inventários dos 130 pacotes e recusou todas as trocas simuladas. A comparação direta das listas em memória foi mais rápida. O consumidor ilustra o uso quando se exige um contrato comum com autorização, revogação e certificado. Esta extensão não promove modelos.

### Prazo e custo das recusas

O [motor comum](../src/model_pool_mcp/daily.py) começa a medir antes de aplicar a política local e usa os mesmos limites para todas as fontes. Verifica o prazo durante a abertura e volta a conferi-lo depois da validação final das autorizações. O [teste de admissão](../tests/test_admission_wait.py) simula atrasos, cancelamento e revogação. Antes da alteração, dois segundos simulados na abertura ou no fecho de uma fonte podiam originar uma resposta completa com 0 ms e limite de um segundo. O motor agora recusa a entrega. Se a autorização for revogada, prevalece esse erro. A [comparação instalada](../benchmarks/qualification-060.md#prazo-e-custo-das-recusas) manteve o resultado e os passos cobrados nos 20 pedidos. Ver [limites do relógio](operations.md#failure-diagnostics-and-cancellation).

Na primeira instalação, o teste de paridade do alinhamento exigiu que duas recusas demorassem o mesmo tempo. O [teste corrigido](../tests/test_adaptive_alignment.py) valida cada duração e compara os restantes campos de execução. A reversão foi conferida nas duas instalações. Na segunda passaram os 554 testes com pesos.

### Reconstrução idêntica ao pacote testado

As duas instalações tinham os mesmos 61 conteúdos ZIP mas permissões diferentes em 56 entradas. A máscara de criação de ficheiros afetava o hash mesmo com a data fixada. O [verificador de entrega](../benchmarks/verified_rebuild.py) aplica a máscara 022 apenas no subprocesso de reconstrução, em diretórios temporários privados. Exige que as duas compilações e o ficheiro a guardar tenham o mesmo hash do pacote testado antes de produzir uma cópia local. Recusa uma reconstrução incompatível e um destino já existente. Os recibos anteriores conservam o respetivo procedimento.

Com máscaras de origem 077 e 022, as quatro compilações deram o [mesmo pacote testado](../benchmarks/results/verified-rebuild-dispatchclock.json). Para repetir com o ambiente preservado, numa pasta de saída nova, usar

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/verified_rebuild.py \
  "$PASTA_DA_INSTALACAO" benchmarks/results/offline-dispatchclock.json \
  artifacts/benchmarks/repeticao-dispatchclock
```

A prova continua limitada a esta máquina, versões e ambiente de compilação. O verificador pressupõe uma instalação local de confiança. A cópia não publica nem instala o pacote.

### Análise do próprio motor

A [primeira regressão de desenvolvimento](../benchmarks/results/daily-requestclock-dev.json) após alterar o relógio passou em 335 de 339 pedidos. O módulo `daily.py` tinha crescido de 99 947 para 100 628 caracteres. Os quatro pedidos com análise de código ou comparação ultrapassaram o limite de 100 000 caracteres e pediram esclarecimento. Separámos a apresentação de perguntas e erros em [presentation.py](../src/model_pool_mcp/presentation.py). O [despacho](../src/model_pool_mcp/daily.py) ficou com 96 204 caracteres. Preservámos o limite, o avaliador e os dados de validação externos. O conjunto de desenvolvimento depende do código atual e mudou com a divisão dos módulos.

A [repetição instalada](../benchmarks/results/dispatch-clock.json) usou a mesma tabela e os mesmos 20 pedidos de controlo do relógio. O [teste bilingue](../benchmarks/test_dispatch_clock.py) também verifica a análise dos dois módulos e as ocorrências literais de um símbolo, sem executar o código lido. A correção mantém estes ficheiros analisáveis. A análise estrutural de fontes individuais acima do limite continua por resolver.

### Transferência da fusão de três listas

O mesmo pacote instalado da campanha de prazos executou os [dois codificadores](../benchmarks/math-titles-plan.json) e as [duas regras de fusão](../benchmarks/math-rank-plan.json) sobre 804 perguntas da comunidade Mathematica. O [consumidor de ensaio](../benchmarks/math_rank.py) manteve a pesquisa no índice privado, enviou posições ao MCP e conferiu a ordem das duas listas em cada pergunta. A [recontagem independente](../benchmarks/math_recount.py) conferiu a pertença às listas e os acertos. O [resultado](../benchmarks/qualification-060.md#duplicados-na-comunidade-mathematica) mantém a regra experimental. Não houve alteração ao motor, aos pesos nem aos perfis. Os 12 diagnósticos integram o registo com as restrições de promoção originais.

A primeira passagem de Python 3.11 detetou uma divergência entre o total do registo e a documentação. Atualizados os totais, os três ambientes reduzidos passaram os 863 testes de avaliação. A [bateria diária](../benchmarks/results/daily-mathtitles.json) também passou durante a construção do índice. A carga concorrente limita a comparação dos tempos com execuções anteriores.

### Estabilidade da escolha entre aplicações

O [motor de qualificação](../src/model_pool_mcp/qualification.py) passou a oferecer [`qualification --transfer`](operations.md#test-whether-the-recommendation-depends-on-one-origin). O modo é opcional e local. A escolha inicial considera custo, cobertura e os limites de cada origem. Ao repetir a escolha, o motor retira tanto a avaliação principal como o diagnóstico da aplicação omitida. Todos os métodos voltam a concorrer nessa repetição. Impedir que a eliminação anterior de um candidato revele o desempenho na aplicação omitida é essencial para este teste.

A [validação em 30 aplicações](../benchmarks/qualification-060.md#escolha-sem-consultar-a-aplicação-avaliada) confirmou dois casos em que os métodos escolhidos sem a aplicação falharam os critérios nessa aplicação, apesar de a comparação global admitir uma recomendação. O relatório separa custo adicional, recusa prudente, oportunidade perdida e falha. Os dados continuam a pertencer às campanhas originais. A opção não ativa qualquer perfil nem acrescenta operações ao servidor.

O [pacote testado](../benchmarks/results/offline-transfergate.json) inclui apenas duas alterações nos ficheiros do motor face ao pacote anterior, em `qualification.py` e `cli.py`. A [reconstrução verificada](../benchmarks/results/verified-rebuild-transfergate.json) reproduziu os mesmos bytes. Na [regressão diária](../benchmarks/results/daily-transfergate.json), as 811 verificações passaram, com 777 resultados rastreados e 34 esclarecimentos.

## Inspeção de áudio sem modelos

O motor reconhece pedidos PT e EN de frequência de amostragem e número de canais. O contrato de `media_info` inclui `.oga`. O leitor partilha uma única operação entre duração e metadados. O resultado distingue dados desconhecidos de valores positivos e recusa responder a uma pergunta específica sem a propriedade pedida. A [verificação em seis pacotes](../benchmarks/qualification-060.md#metadados-de-áudio-sem-transcrição) acrescentou 12 medições de diagnóstico ao registo, passando para 16 os contratos medidos também via `ask`.

A [instalação com pesos](../benchmarks/results/offline-audioinfo.json) passou 565 testes e a reversão. A [reconstrução](../benchmarks/results/verified-rebuild-audioinfo.json) reproduziu o pacote. A [regressão](../benchmarks/results/daily-audioinfo.json) manteve os 811 comportamentos previstos, com 777 resultados rastreados e 34 esclarecimentos. A prova suplementar de áudio tem uma [recontagem local](../benchmarks/access-060.md#recontagem-dos-sons-instalados).

## Privacidade nas recusas por argumentos inválidos

A validação automática podia devolver valores e chaves no texto do erro antes de entrar na ferramenta. O servidor passa a responder com uma indicação fixa para consultar o esquema em `tools/list`. Preserva o indicador de erro, os resultados válidos e o cancelamento. O [ensaio em dois consumidores](../benchmarks/qualification-060.md#argumentos-inválidos-em-dois-consumidores) confirmou a eliminação das 18 repetições de argumentos nos erros testados.

A [instalação completa](../benchmarks/results/offline-toolprivacy.json) passou 567 testes com pesos e foi revertida. A [reconstrução verificada](../benchmarks/results/verified-rebuild-toolprivacy.json) foi idêntica. Os [811 casos de regressão](../benchmarks/results/daily-toolprivacy.json) mantiveram os resultados e a [matriz local](#matriz-local-de-compatibilidade) cobre os três ambientes reduzidos. O [procedimento local](../benchmarks/access-060.md#verificar-erros-de-argumentos-mcp) permite repetir a comparação.

## Arranque stdio e compatibilidade de transporte

O servidor verifica a notificação local antes de ler o primeiro pedido. A [comparação com recusa induzida](../benchmarks/qualification-060.md#arranque-com-notificação-local-indisponível) cobriu o arranque pelo módulo e pela CLI. O [P01 local](../benchmarks/qualification-060.md#p01-em-quatro-revisões-do-protocolo) confirmou os quatro cenários em quatro revisões do protocolo por versão de Python. O índice de campanha confere as revisões, a identidade do pacote, o ambiente e os resultados.

A [instalação completa](../benchmarks/results/offline-stdio-start.json) passou 569 testes com pesos e foi revertida. A [reconstrução](../benchmarks/results/verified-rebuild-stdio-start.json) reproduziu o pacote. Os [811 pedidos de regressão](../benchmarks/results/daily-stdio-start.json) conservaram os comportamentos previstos. A [nova matriz](#matriz-local-de-compatibilidade) manteve os sete testes opcionais omitidos em cada instalação reduzida.

## Novo consumidor para planear uma sessão de escuta

O [cliente local](../examples/bounded_client.py) usa uma ligação stdio e revoga referências durante a recuperação. O [planeador de revisão](../examples/sound_review.py) reutiliza o verificador de orçamentos já existente. O operador fornece prioridades e limites e recebe índices de ficheiros, tempos e referências às evidências. Não há transcrição nem reprodução. A [prova suplementar](../benchmarks/qualification-060.md#seleção-de-sons-para-revisão) separa seleção ótima, precisão dos cabeçalhos e recuperação da sessão.

A [instalação completa](../benchmarks/results/offline-codecname.json) passou 572 testes com pesos e foi revertida. A [reconstrução verificada](../benchmarks/results/verified-rebuild-codecname.json) foi idêntica. Nos [812 casos de regressão](../benchmarks/results/daily-codecname.json), houve 643 respostas completas, 135 parciais e 34 esclarecimentos. A nova secção do manual sobre interrupções acrescentou uma pergunta por pesquisa literal no conjunto final. A [matriz](#matriz-local-de-compatibilidade) foi executada em cópias privadas dos ambientes anteriores, preservando as instalações da prova P01.

### Supervisão após a perda do processo pai

O serviço inclui a sua identidade no pedido interno de inferência. O [processo isolado](../src/model_pool_mcp/worker.py) valida o parentesco e a sessão antes de executar a tarefa. Ao perder o supervisor termina o grupo privado, incluindo os auxiliares nele presentes. O campo interno não faz parte da interface pública. Os [testes do motor](../tests/test_worker_owner.py) cobrem o arranque sem o supervisor esperado, grupos alheios e perda do pai após a validação. Nas [seis interrupções com o E5](../benchmarks/results/worker-owner.json) a presença dos processos um segundo depois passou de três em três para zero em três.

A [instalação completa](../benchmarks/results/offline-workerowner.json) passou 575 testes com pesos e a reversão. A [reconstrução verificada](../benchmarks/results/verified-rebuild-workerowner.json) reproduziu o pacote. A [matriz local](#matriz-local-de-compatibilidade) passou 568 testes do motor com sete omissões e 885 testes de avaliação em cada versão de Python. O [recibo](../benchmarks/results/delivery-workerowner.json) liga a instalação, as fontes e os testes à mesma compilação.

### Confirmação entre comunidades da dupla de pesquisa

A [comparação em Gaming](../benchmarks/qualification-060.md#dupla-de-codificadores-na-comunidade-gaming) confirmou o ganho da dupla sobre cada individual numa nova comunidade da mesma coleção. Custou 2 932 lotes de vetorização adicionais face a usar um só codificador. A fusão com reserva ganhou 39 perguntas líquidas frente ao E5. A vantagem dos lugares reservados face à fusão simples ficou inconclusiva. Os testes cobrem a separação dos participantes, a ordem das chamadas, votos inválidos, perguntas dependentes, alterações aos agregados e a integridade dos planos. A prova utilizou a instalação histórica de Mathematica. O perfil normal mantém o E5.

### Vetorização em vários lotes

O pedido experimental `embedding_batches` mantém um processo e um carregamento por pedido. Cada lote usa um passo e aceita até 16 textos. O [contrato](operations.md#sharing-one-text-encoder-load-across-batches) permite quatro lotes sem partilhar modelos ou dados entre pedidos. A [adaptação do índice](../examples/grouped_index.py) confere as fronteiras e devolve lotes de até 16 vetores ao consumidor existente. Os [testes do motor](../tests/test_embedding_batches.py) cobrem previsão do custo, passos, exclusões, conflitos de entrada e recusa de formas inválidas.

No [ensaio independente de pesquisa](../benchmarks/qualification-060.md#nanoquora-e-carregamento-partilhado), E5 e MiniLM pouparam 66,42% e 66,39% do tempo acumulado de vetorização. A dupla empatou com cada modelo nas 50 perguntas. Mantemos a seleção atual. A [instalação completa](../benchmarks/results/offline-vectorbatch.json) passou 580 testes com pesos e a reversão. A [reconstrução verificada](../benchmarks/results/verified-rebuild-vectorbatch.json) reproduziu o pacote. A [matriz local](#matriz-local-de-compatibilidade) passou 573 testes do motor com sete omissões e 890 testes de avaliação em cada versão. O [recibo](../benchmarks/results/delivery-vectorbatch.json) liga a instalação, as fontes e os testes à mesma compilação.

### Idioma da classificação no plano e na evidência

A [repetição bilingue](../benchmarks/qualification-060.md#pedidos-bilingues-sobre-código-real) revelou que o plano estruturado podia indicar o idioma inferido de uma instrução vazia. O serviço já enviava ao modelo a língua pedida. O plano passa a reportar o idioma explícito e a evidência de `classify` inclui o idioma da frase e o número de alternativas. A classificação por intenção continua a registar também a abstenção.

No [controlo com o pacote corrigido](../benchmarks/results/api-language-after.json), os 64 planos estruturados indicaram o idioma correto e as duas interfaces devolveram os mesmos resultados dentro de cada idioma. O pacote anterior falhava nos [32 planos portugueses](../benchmarks/results/api-language-before.json). A [instalação com pesos e reversão](../benchmarks/results/offline-planlang.json) passou 582 testes. A [reconstrução](../benchmarks/results/verified-rebuild-planlang.json) reproduziu o pacote. A opção por defeito e os modelos mantêm-se.

### Recuperação de documentação por um novo consumidor

O [cliente de revisão](consumer-readiness.md#recuperar-ligações-entre-ajuda-e-código) usa o transporte local com limite de tempo, os contratos de vetorização e a biblioteca de atribuição do projeto. O cliente gere as duas listas, a regra de consenso e o encaminhamento para revisão. A execução usou o mesmo pacote do [controlo de idioma](../benchmarks/results/offline-planlang.json) sem alterar o motor. A [prova em seis bibliotecas](../benchmarks/qualification-060.md#recuperação-de-descrições-sem-ligação-ao-código) acrescentou 36 medições conjuntas e 12 referências. São medidas da tarefa completa do consumidor. A contagem de medições diretas mantém-se em 1 792.

### Intervalo de custos por origem

A opção experimental [`qualification --error-cost-range`](operations.md#compare-the-cost-of-errors-across-origins) recebe um nome e os registos de todas as alternativas, emparelhadas por origem. Com um custo unitário por omissão, calcula os preços inteiros não negativos de um erro para os quais essa alternativa empata ou vence em todas as comparações. Calcula separadamente as condições de vitória estrita. A ferramenta mantém visíveis os impedimentos individuais. Não modifica os perfis nem permite substituir os critérios de promoção por um critério económico.

No [ensaio sobre a cascata](../benchmarks/results/price-cascade.json) foram reavaliados 18 registos de avaliação e 18 de perturbação separadamente. A cascata vence os cinco controlos nas três origens para preços inteiros de zero a três na avaliação. Com traduções em falta, só vence para zero e um. A dois empata com a atribuição global no Konsole, onde evita 28 omissões e introduz 14 erros. O [verificador](../benchmarks/price_windows.py) conferiu a CLI por enumeração direta até ultrapassar o número máximo de casos. Os dois impedimentos de precisão com faltas mantêm-se.

A [instalação completa](../benchmarks/results/offline-pricerange.json) passou 587 testes com pesos e reversão. A [reconstrução](../benchmarks/results/verified-rebuild-pricerange.json) reproduziu o pacote de desenvolvimento. A prova de transferência da política de confirmação usa a instalação anterior para manter fixos os codificadores e a implementação da atribuição.

### Estatística em português e inglês

Os pedidos de anomalias, taxas e estimativas em português podem indicar o idioma mesmo sem verbo de comando. O [planeador](../src/model_pool_mcp/decisions.py) mantém os termos entre aspas fora da identificação do idioma. Na presença de ensaios numéricos, a palavra «ocorrências» na própria oração sobre inferência bayesiana pode designar os eventos observados. Uma pesquisa explícita, uma expressão entre aspas ou uma oração separada preservam o objetivo de pesquisa. A [repetição](../benchmarks/results/meter-replay.json) corrigiu 40 escolhas de idioma e oito pedidos de esclarecimento indevidos. O [pacote intermédio](../benchmarks/results/offline-meterfix.json) passou 591 testes.

A [apresentação](../src/model_pool_mcp/presentation.py) identifica o intervalo de credibilidade, distingue excesso previsto de excesso possível na banda empírica e assinala a convenção dos índices. Mantém o alerta experimental separado da previsão e identifica a folga de um cenário não verificado. O [controlo das 448 respostas](../benchmarks/results/meter-display.json) verificou os valores apresentados contra os resultados estruturados e confirmou a mesma evidência. As limitações estruturadas dos métodos continuam em inglês.

A [instalação completa](../benchmarks/results/offline-metertext.json) passou 595 testes com pesos e reversão sem rede externa. A [reconstrução](../benchmarks/results/verified-rebuild-metertext.json) reproduziu o pacote de desenvolvimento. Ver a [qualificação estatística](../benchmarks/qualification-060.md#pedidos-bilingues-sobre-consumo-horário) para os erros de previsão e a carga de revisão.

### Seleção dos campos de uma fatura

O [seletor nativo](../src/model_pool_mcp/native.py) limita a procura do número da fatura a rótulos completos de identificação, incluindo abreviaturas portuguesas e inglesas. Ao procurar um NIF, exige a palavra completa. Num pedido conjunto só entrega resultados se existirem os dois tipos no conjunto devolvido. Mantém os números de página e de linha, os rótulos originais e o limite de cem ocorrências. Uma consulta genérica de campos conserva os restantes pares. O consumidor deve rever várias ocorrências e nunca presumir que o primeiro registo identifica a fatura.

Na [repetição dos cabeçalhos](../benchmarks/results/header-replay.json) o único ficheiro do motor alterado face à primeira versão foi `native.py`. A [prova de leitura de páginas](../benchmarks/results/page-pair.json) usou a instalação anterior. A [verificação de concordância](../benchmarks/results/header-confirm.json) usa os mesmos pesos em dois idiomas e não constitui verificação independente. Ver [resultados e limitações](../benchmarks/qualification-060.md#leitura-de-páginas-e-seleção-de-campos).

A [instalação completa](../benchmarks/results/offline-headerfix.json) passou 601 testes com pesos e reversão sem rede externa. A [reconstrução](../benchmarks/results/verified-rebuild-headerfix.json) reproduziu o pacote de desenvolvimento.

### Texto da análise de vídeo e medições visuais

O pacote de desenvolvimento `avtext` corrige a identificação do idioma em pedidos de transcrição e inclui a fala na cronologia da análise de vídeo. Preserva a ordem de semelhança nas pesquisas visuais e não mostra bytes de imagem na resposta textual. Na [repetição audiovisual](../benchmarks/qualification-060.md#fala-na-resposta-de-vídeo) o conteúdo falado ficou visível sem alterar transcrições ou tempos. O [ensaio visual](../benchmarks/qualification-060.md#pedidos-visuais-em-dois-idiomas) mantém a pesquisa e a localização separadas. A disponibilidade de instruções PT e EN não comprova qualidade em ambos os idiomas de entrada.

A [instalação completa e reversão](../benchmarks/results/offline-avtext.json) e a [reconstrução](../benchmarks/results/verified-rebuild-avtext.json) usaram o armazenamento do projeto. As evidências anteriores continuam disponíveis. O [registo](../benchmarks/readiness.md) cobre 33 das 35 operações por pedido em linguagem natural. Faltam medições deste tipo de extração de entidades e de inspeção de código multilingue. O alinhamento ainda precisa de medições separadas nos dois idiomas. Nenhum modelo foi treinado ou promovido nesta etapa.

### Verificação de parâmetros e identificação de chaves JSON

O [consumidor de documentação](../examples/parameter_review.py) confronta propostas de Jina com parâmetros documentados e assinaturas de funções. Pede a concordância do E5 para os casos ambíguos. A [avaliação em quatro bibliotecas](../benchmarks/qualification-060.md#parâmetros-como-verificação-das-ligações) melhorou a utilidade face à concordância sistemática nas duas condições. Todos os lotes precisaram do E5. Os resultados de algumas bibliotecas impediram a promoção do método.

O pacote `jsonkeys` corrige a [leitura de chaves de esquemas](../benchmarks/qualification-060.md#chaves-de-esquemas-json). No JSON sem erros sintáticos cada par representa a chave descodificada. Os nós de texto são folhas e os fragmentos de escapes deixam de entrar na contagem. Os nomes com mais de 256 bytes UTF-8 são reduzidos a um prefixo válido e assinalados como truncados. O texto da resposta apresenta os nomes JSON entre aspas e escapa caracteres de controlo. O contrato conserva as listas de símbolos e de nós, com o limite de 500 nós. A contagem pode diferir de versões anteriores.

A [instalação completa com reversão](../benchmarks/results/offline-jsonkeys.json) e a [reconstrução](../benchmarks/results/verified-rebuild-jsonkeys.json) mantêm a versão declarada de desenvolvimento. Nessa revisão, o [registo](../benchmarks/readiness.md) cobria 34 das 35 operações por pedido em linguagem natural. Faltavam a extração de entidades por este canal e a medição de alinhamento com registos separados nos dois idiomas.

### Respostas sobre entidades e alinhamento

O pacote de desenvolvimento `naturalview` reconhece formulações portuguesas curtas para [entidades](../benchmarks/qualification-060.md#entidades-por-pedido-em-português-e-inglês) e [alinhamento](../benchmarks/qualification-060.md#alinhamento-de-frases-e-números-alterados). Na resposta ao utilizador os textos começam em 1. Os intervalos de caracteres começam em 0 e excluem a posição final. O motor indica quais os textos sem deteções e protege caracteres de controlo nos valores apresentados. Para alinhamentos longos, a resposta explica que mostra dez pares e que a lista completa está disponível no resultado estruturado. O contrato estruturado preserva os índices originais.

A [reconstrução verificada](../benchmarks/results/verified-rebuild-naturalview.json) e a [instalação com reversão](../benchmarks/results/offline-naturalview.json) usaram os recursos locais. Só mudaram `decisions.py` e `presentation.py` entre os módulos dos dois pacotes. A [repetição](../benchmarks/natural_replay.py) confirmou a escolha do idioma em 42 de 42 pedidos, face a 30 na versão anterior. A primeira execução de entidades exigiu [retoma](../benchmarks/ner-resume-plan.json) após um limite de espera do cliente de teste. A repetição concluiu todos os casos à primeira tentativa.

As 35 operações têm agora medições via `ask` separadas em português e inglês. O [relatório por idioma](../benchmarks/readiness.md#auditorias-em-português-e-inglês) distingue os nove contratos que passaram uma auditoria individual em ambas as línguas no mesmo estudo. Na altura, apenas a estatística tinha resultados nas duas línguas em mais de uma origem. O veto por diferenças de inteiros fica apenas no [exemplo de revisão](../examples/integer_review.py). A prova com traduções reais não sustentou a sua generalização. A seleção habitual do E5, o protocolo e a reserva mantêm-se inalterados.

### Transferência da revisão de texto

O [consumidor de revisão](../examples/revision_audit.py) divide o par de textos em blocos de linhas completas, soma as contagens e converte posições locais em coordenadas globais. As duas versões de cada ficheiro têm deslocamentos independentes. O consumidor recusa partes ausentes, índices repetidos ou trocados e resultados truncados. Não alterámos o pacote `naturalview`, os pedidos da prova de tabelas IANA nem os limites por chamada.

Nos [ficheiros Unicode e MIME](../benchmarks/qualification-060.md#revisão-dos-ficheiros-unicode-e-mime), os 79 blocos passaram em três operações, por `analyze` e `ask` em português e inglês. O [controlo externo](../benchmarks/results/revision-check.json) reconstruiu as sequências de linhas nos dois sentidos. Os registos diretos são por bloco. A composição por ficheiro pertence ao consumidor. Os testes de remoção do último avanço de linha ficam separados como diagnóstico. A nova [matriz local](../benchmarks/results/delivery-revision.json) reutiliza as três instalações reduzidas do mesmo pacote. A bateria [quotidiana](../benchmarks/results/daily-revision.json) verifica a revisão atual dos documentos.

### Reutilização da seleção crítica e do leitor de páginas

A [seleção de documentação de interfaces](../benchmarks/qualification-060.md#seleção-de-documentação-de-interfaces) usa o mesmo cliente de catálogos e um inventário novo de 58 ficheiros. O [auditor](../benchmarks/catalog_records.py) conserva a enumeração de subconjuntos para os oito catálogos históricos. Em inventários com mais de doze elementos guarda o menor custo de cada valor atingível. Os identificadores de todas as medições anteriores permaneceram iguais. O primeiro cenário está classificado como repetição após a interrupção do avaliador.

Nos [manuais de TeX](../benchmarks/qualification-060.md#páginas-dos-manuais-de-tex), os dois idiomas coincidiram dentro de cada canal. Para ler o texto de uma única página, a resposta de `analyze` tem `result.text` e a de `ask` tem `result.pages[0].text`. A conferência do conteúdo é adicional à prova de endereçamento.

O [recibo](../benchmarks/results/delivery-interfacepack.json) mantém a instalação completa e as três instalações reduzidas do pacote `naturalview`. A [bateria diária](../benchmarks/results/daily-interfacepack.json) cobre o estado revisto. O motor, os pesos e os critérios de promoção mantiveram-se iguais. A auditoria passou a identificar nove operações com pares de resultados aprovados em mais de uma origem. Para avaliar a generalização de uma equipa continuam a ser necessárias alternativas comparáveis e dados independentes.

## Previsão da segunda opinião e espaço de validação

A previsão anterior contava os lotes, mas orçamentava apenas um carregamento por ficheiro nos alinhamentos sem registos. Agora todos usam o tamanho real dos grupos de até 128 passagens. O novo cenário `with_review` inclui o percurso obrigatório e os dois lados de uma revisão de alinhamento ou uma transcrição de recurso. Se a extração ainda estiver por fazer, os totais de passos ficam em aberto. Uma falha do revisor não invalida a via principal. As estimativas de latência continuam informativas. Ver [contrato](operations.md#previewing-the-cost-of-cooperation) e [prova PT e EN](../benchmarks/qualification-060.md#orçamento-da-segunda-opinião).

A [regressão com dependências partilhadas](../benchmarks/results/reuse-teamcost.json) criou 1 471 entradas contadas por `du --inodes` e referenciou 11 563 008 bytes por `du -s -B1` antes da bateria diária. Uma instalação limpa anterior tinha 76 089 entradas e os ambientes de validação associados tinham mais 98 002. Estes números medem a dimensão das árvores percorridas. O Btrfs pode partilhar blocos entre ficheiros. O valor que uma remoção libertaria continua desconhecido. Manter as dependências que sustentam os ambientes de trabalho e reservar a instalação limpa para provas de entrega ou alterações de dependências.

## Inspeção de Python e validação de diagnósticos

A revisão anterior mostrava um passo no plano de diagnóstico e executava dois. Ao comparar dois módulos em linha, mostrava um e executava três. A revisão atual declara os analisadores no grafo e verifica o orçamento antes de os iniciar. Um pedido explícito de diagnósticos sem o Ruff instalado deixa de produzir uma lista vazia de avisos. O nome de entrada normalizado também evita expor o diretório do processo. O [contrato](operations.md#reading-python-diagnostics) distingue falha, ausência, relatório completo e limite de apresentação.

O [ensaio em dois pacotes](../benchmarks/qualification-060.md#inventário-de-python-e-diagnósticos) acrescentou oito medições individuais em português e inglês de `inspect_python`. Dez operações têm agora pelo menos duas origens com auditoria bilingue. A [verificação das interfaces](../benchmarks/results/inspection-parity.json) inclui 20 casos sintéticos fora dessas medições. Os pedidos de inventário e de inventário com diagnósticos têm objetivos distintos. Esta prova não demonstra um ganho de equipas de modelos.

As [fontes do pacote](../benchmarks/results/source-inspection.json) conferem com os quatro ambientes. O pacote anterior foi recusado no controlo negativo. Após o registo das novas provas, os ambientes reduzidos executaram de novo as duas baterias com os mesmos binários. A [regressão diária](../benchmarks/results/daily-inspection.json) é distinta da instalação limpa, que continua pendente nesta revisão.

## Recuperação de pares sem substituir decisões do primeiro modelo

O [exemplo de consumidor](../examples/centered_review.py) recebe posições indexadas a partir de zero e uma função de revisão. Ambos os alinhamentos têm de usar exatamente as mesmas listas na mesma ordem. Rejeita posições inválidas, atribuições repetidas e margens fora de intervalo. O chamador conserva as referências de evidência das respostas que utilizou. O exemplo não intervém no encaminhamento por defeito.

A [prova independente em três aplicações](../benchmarks/qualification-060.md#segunda-opinião-para-pares-em-falta) confirma que é possível aproveitar parte do trabalho de outro modelo sem alterar os pares aceites. O melhor resultado depende da aplicação. Perderam-se todas as 128 traduções disponíveis nas duas listas parciais de gnome-settings-daemon. Manter a recusa em pedidos automáticos. Uma hipótese futura para revisão humana é encaminhar blocos recusados para um método com suporte próprio e contabilizar integralmente os erros sobre alvos ausentes. As aplicações usadas agora passam a desenvolvimento. A próxima confirmação exigirá outras origens.

A [calibração](../benchmarks/recovery_dev.py), o [executor](../benchmarks/recovery_trial.py) e a [auditoria](../benchmarks/recovery_audit.py) usam o pacote de desenvolvimento `inspection` com dependências partilhadas. As provas privadas e o procedimento de repetição ficam em `artifacts/benchmarks/v1/linkreview/WORK.md`. Mantêm-se o protocolo v1, a versão do motor e o registo das 4 860 medições.

## Dados intermédios de um alinhamento falhado

O [motor](../src/model_pool_mcp/daily.py) passou a usar o mesmo tratamento para um alinhamento isolado em `ask` e `analyze`, mesmo com entrega parcial autorizada. Uma falha técnica e uma abstenção por falta de suporte têm estados diferentes. Em pedidos compostos, o [grafo](../src/model_pool_mcp/graph.py) conserva os antecessores dos resultados entregues e separa os custos da informação que pode ser mostrada. O modelo ativo mantém-se.

A [verificação das interfaces](../benchmarks/qualification-060.md#isolamento-de-um-alinhamento-falhado) voltou a testar o pedido após a falha. Os [testes do motor](../tests/test_line_alignment.py) incluem um erro com texto privado, instruções nos dois idiomas, versões da resposta com e sem diagnóstico e a ordem dos objetivos. A [bateria diária](../benchmarks/results/daily-alignguard.json) passou 339 e 488 pedidos com 793 resultados rastreáveis e 34 esclarecimentos. A [matriz](../benchmarks/results/reuse-alignguard.json) reutilizou as dependências. O [recibo](../benchmarks/results/source-alignguard.json) identifica as duas alterações de produção face a `inspection`. A instalação limpa e reversão da nova revisão continuam por provar.

## Revogação entre especialistas e durante o processamento

A primeira medição com dois consumidores mostrou que a entrega era recusada, mas o modelo ainda recebia a segunda entrada depois da revogação. O [motor](../src/model_pool_mcp/daily.py) associa as referências de todo o pedido a cada fonte. Confere-as antes de cobrar o próximo passo. O [serviço](../src/model_pool_mcp/service.py) repete a leitura após preparar o modelo, antes de lançar o processo. O [supervisor](../src/model_pool_mcp/resources.py) reconfirma o acesso durante a amostragem de memória e termina o grupo de processos quando perde a autorização. Os tokens ficam no supervisor. Mantém-se a verificação de saída para trabalho nativo ou operações que acabam entre amostras.

O [controlo emparelhado](../benchmarks/qualification-060.md#revogação-durante-o-alinhamento-de-dois-ficheiros) mostra a redução dos arranques de trabalhadores e a recuperação dos dois consumidores com autorizações novas. Os [testes específicos](../tests/test_grant_watch.py) cobrem também a falha do mecanismo de verificação e a revogação durante a preparação do processo. O intervalo de amostragem de 80 ms não constitui uma garantia de latência.

A [matriz](../benchmarks/results/reuse-grantwatch.json) preservou as dependências e omissões do pacote anterior. Os [18 pedidos de alinhamento](../benchmarks/results/grantwatch-parity.json) mantiveram os resultados e custos previstos. Na [bateria diária](../benchmarks/results/daily-grantwatch.json) houve 339 e 493 pedidos, 798 respostas rastreáveis e 34 esclarecimentos. A nova fonte de testes acrescentou cinco pedidos à segunda parte. A qualificação externa dos modelos e a prova de entrega permanecem separadas.

## Conferir transcrições com referências incompletas

O [executor](../benchmarks/transcript_trial.py) alternou a ordem de E5 e MiniLM em 66 lotes. Fez 132 pré-visualizações e 132 análises via MCP com a unidade por linha e agregação dos blocos longos. O [consumidor experimental](../examples/transcript_review.py) recebeu apenas texto e índices das propostas. A avaliação usa a identidade do excerto depois de fixar as previsões. Os [testes](../benchmarks/transcript_checks.py) incluem empates, recusas, colisões de índices e 14 alterações a recibos.

O [diagnóstico](../benchmarks/qualification-060.md#correspondência-entre-transcrições) acrescentou 12 medições diretas, 18 referências e 42 resultados conjuntos. Em listas parciais a equipa atingiu 98,18% de precisão em PT e 90,48% em EN. A regra lexical forte sozinha conseguiu os mesmos acertos com menos erros. A seleção automática mantém-se inalterada. A próxima comparação deve incluir uma origem independente e medir recusas quando faltam referências.

## Transferência para pedidos falados em duas línguas

O [ensaio em MInDS-14](../benchmarks/qualification-060.md#do-áudio-à-identificação-de-uma-transcrição) acrescentou duas medições diretas de transcrição, 12 de alinhamento, 24 referências e 42 comparações conjuntas ao registo. O [consumidor](../benchmarks/minds_match.py) apresenta as mesmas listas aos dois modelos e ao [filtro por frase](../examples/phrase_check.py). O filtro fica fora do motor. O custo de transcrever é comum e entra uma vez em cada simulação da tarefa completa. A medida de erro por palavra fica separada da precisão das decisões de associação.

O [avaliador](../benchmarks/minds_match_score.py) reconstrói as listas, as propostas e as omissões com os dois conjuntos de previsões selados. O [importador](../benchmarks/minds_audio_records.py) reconcilia os totais públicos sem precisar de áudio ou texto. A [análise posterior](../benchmarks/minds_word_audit.py) mede a diferença entre identificar a gravação e acertar nas palavras. O detetor opcional de repetição rápida não sinalizou nenhum destes casos. A próxima investigação deve distinguir erros de reconhecimento, divergências nas referências e frases partilhadas entre pedidos.

## Verificação de texto crítico

O [contrato opcional](operations.md#independent-text-recounts) permite pedir uma segunda contagem sobre a fonte original para `count` e `literal`. A pré-visualização reserva dois passos por objetivo. O motor compara o conteúdo exato, associa cada proposta à sua prova e retém a resposta inteira se a validação de um objetivo falhar. Os [testes](../tests/test_text_recount.py) cobrem também adulteração dos resultados, autorização revogada, limites e separadores Unicode.

O [ensaio sobre 128 casos](../benchmarks/qualification-060.md#recontagem-independente-de-texto-simples) cobre a CLI e o MCP. A [reprodução local](operations.md#rehearsing-the-critical-text-package) identifica o pacote por hash, inclui as verificações dos dois armazenamentos e conserva a revisão anterior para reversão. Mantêm-se o risco habitual e as regras de seleção de modelos.

## Ordenação e cobertura dos exemplos

O novo [guia de pedidos](../examples/requests.md) completa a cobertura explícita das 35 operações. O [teste do README](../benchmarks/readme_check.py) valida os planos no servidor instalado e confere cinco respostas adicionais no perfil base. O caso CSV exige a coluna indicada na frase mesmo quando outra coluna se chama `rows`. A [comparação das duas revisões](../benchmarks/qualification-060.md#ordenação-de-colunas-em-português-e-inglês) cobre também TSV, empates, ordem decrescente e pedidos em português. A [verificação da entrega](../benchmarks/results/source-roworder.json) confirma que o único módulo do motor alterado face à revisão de texto foi `native.py`.

## Contexto das correspondências bilingues

O [consumidor](../examples/anchor_pairs.py) calcula cada semelhança no espaço do respetivo modelo e usa como referências pares com apoio recíproco. A [recontagem](../benchmarks/results/anchor-audit.json) exclui os dois extremos da comparação e testa as mesmas decisões com a ordem dos ficheiros baralhada. As [240 medições](../benchmarks/anchor_records.py) são diagnósticos de uma decisão do consumidor ou de controlos de referência. Os 180 lotes de vetores são partilhados e o seu custo está no [relatório](../benchmarks/results/anchor-pairs.json). A [comparação com limiares fixos](../benchmarks/qualification-060.md#alinhamento-com-pares-de-referência) distingue o efeito desta informação do efeito de aceitar mais propostas.

### Admissão da verificação adaptativa

Antes da ordenação, o motor verifica se os fornecedores obrigatórios podem correr com a língua e a política do pedido. Conta os passos ainda necessários e o custo mínimo de abrir fontes que exigem extração. Depois de ler os documentos, volta a verificar o saldo e inclui a pré-seleção se houver mais de 16 passagens. Cada execução volta a verificar as permissões e os recursos. Uma recusa posterior conserva os custos. A resposta parcial mostra apenas as evidências que sustentam os resultados entregues quando falha a verificação adaptativa.

Os [testes do motor](../tests/test_claim_admission.py) cobrem indisponibilidade, exclusão, limite de passos, entrada PDF, texto longo, resposta parcial, ordenação partilhada e segunda opinião. A [comparação pelo MCP](../benchmarks/qualification-060.md#orçamento-e-relevância-na-verificação-de-afirmações) documenta as poupanças e um falso positivo que permanece. O ensaio com contraste não justifica alterar a política por defeito. A [instalação e reversão](../benchmarks/results/delivery-claimpath.json) usam o pacote identificado pelo recibo de desenvolvimento.

## Verificação de afirmações independentes

O [contrato](engine.md#direct-claim-batches-in-the-development-build) aceita listas de pares de afirmação e evidência com índices a partir de zero. O planeador reserva o orçamento de todas as comparações antes da primeira execução. O processo local reutiliza o modelo e aplica a validação de cada distribuição. A [verificação da entrega](operations.md#rehearsing-the-claim-batch-package) liga o novo pacote à revisão anterior.

Os [testes](../tests/test_claim_pairs.py) verificam as dimensões, fontes em conflito, orçamento, ordem, previsões inválidas, risco e recusas. A [prova bilingue](../benchmarks/qualification-060.md#verificação-de-pares-em-lote) inclui uma aplicação externa que trabalha com traduções alinhadas pelo requerente. O consumidor decide quando pedir uma segunda avaliação, mantém a identidade das entradas nas duas passagens e confere as evidências devolvidas. A política do motor mantém-se. O [exemplo](../examples/paired_claims.py) é uma experiência de triagem. Uma falha num pedido interrompe a triagem antes de entregar sugestões.

### Validação do comprimento antes de carregar o modelo

O [motor](../src/model_pool_mcp/onnx_adapter.py) codifica cada par uma vez, sem truncar, e devolve todas as posições que ultrapassam os 512 tokens. O modelo só é carregado se todos couberem. Os [testes](../tests/test_claim_limit.py) cobrem a ordem, a reutilização das codificações, a prioridade da memória e a recusa de diagnósticos incompletos ou inconsistentes. A [comparação entre pacotes](../benchmarks/qualification-060.md#limites-de-tokens-antes-da-inferência) mantém os passos reservados e distingue zero cargas de custo desconhecido. A [entrega anterior](../benchmarks/results/delivery-pairnli.json) permanece como referência.

### Leitura inversa e custo marginal

O [ensaio de transferência para o SNLI](../benchmarks/qualification-060.md#direção-da-inferência-no-snli) separa a comparação de qualidade do custo de executar a mesma regra. Os [testes do consumidor](../benchmarks/test_direction.py) cobrem o limite de 0,98, a correspondência entre lotes, o isolamento das referências, a mudança de fornecedor, empates, referências ausentes e falhas parciais. O [cliente agrupado](../examples/queued_contradictions.py) manteve os 10 000 indicadores com 161 cargas em vez de 275. A espera pelo conjunto de primeiras leituras é adequada a listas finitas do mesmo trabalho. O modelo e a seleção automática permanecem inalterados.

### Prova de incompatibilidade de equações

O [verificador](../src/model_pool_mcp/graph.py) passa a distinguir uma solução única de um sistema incompatível. O mesmo orçamento de dois passos chega para uma proposta e uma verificação. Em caso de incompatibilidade, a verificação reconstrói uma combinação de equações e confere os multiplicadores já serializados contra as linhas originais. Uma segunda leitura das equações escritas valida todos os coeficientes e termos independentes, incluindo quando o ponto proposto pertenceria a um conjunto infinito de soluções. Os [testes](../tests/test_linear_conflict.py) cobrem combinações racionais, cancelamento, orçamento, idioma, falsos certificados e falhas de interpretação. A [repetição com balanços de alarmes](../benchmarks/qualification-060.md#prova-de-equações-incompatíveis) preserva as decisões anteriores sobre dados coerentes.

### Portabilidade do processo de inferência

A [comparação com a revisão anterior](../benchmarks/qualification-060.md#instalação-sem-acesso-ao-projeto) reproduziu uma falha de inicialização em ambientes Linux sem conta local. A correção no processo descartável manteve as pontuações originais. O [recibo de código](../benchmarks/results/source-workeruid.json) liga a experiência à revisão instalada. O [kit](../benchmarks/portable.md) permitiu repetir a instalação sem o diretório do projeto, incluindo a reversão após rejeição simulada. Cada reconstrução foi feita com as dependências locais. Falta a prova num ambiente independente com pesos.

O novo ficheiro de testes acrescentou cinco pedidos à partição final da [regressão diária](../benchmarks/results/daily-workeruid.json). O [controlo da documentação](../benchmarks/results/readme-workeruid.json) verifica a correspondência entre as operações expostas, os exemplos do README e o guia português. A comparação usa cinco perfis instalados localmente. A execução de CI alojada não foi verificada.

### Perguntas simultâneas sobre gravações

A [auditoria de WAV mono](../benchmarks/qualification-060.md#leitura-de-gravações-wav-com-pedidos-simultâneos) acrescentou quatro medições diretas em duas origens, cada uma com perguntas PT e EN. As 2 938 respostas elegíveis passaram a verificação de cabeçalho, duração, apresentação e rasto. A [importação](../benchmarks/pcm_records.py) conserva os limites, custos e exclusões. O arquivo anterior de resultados de equipas continua intacto.

A [comparação de admissão](../benchmarks/qualification-060.md#espera-com-três-consumidores) isolou os 24 ficheiros excluídos. O envio em série e as três opções de espera recuperaram os mesmos 64 pedidos por método. Não há demonstração de que esperar cinco segundos seja necessário. Os servidores continuam a recusar imediatamente se o operador não escolher uma política de espera.

### Correspondência parcial em nove aplicações

O [consumidor de listas bilingues](../examples/balanced_pairs.py) compara a atribuição iterativa e a decisão local com capacidade máxima de uma ligação por posição. A [calibração](../benchmarks/results/balance-dev.json) usou 12 aplicações anteriores. O [primeiro ensaio](../benchmarks/results/balance-pairs.json) avaliou três novas aplicações. Na [repetição](../benchmarks/results/balance-repeat.json) em outras seis, o melhor resultado agregado da variante local nas listas parciais não se confirmou. A [fila de revisão](../benchmarks/qualification-060.md#prioridade-de-revisão) mostrou sinais complementares entre os dois modelos. Em quotas maiores o E5 isolado recuperou mais erros. A escolha automática mantém-se inalterada.

### Verificação da média e dos quantis de uma taxa

A [comparação com a revisão anterior](../benchmarks/qualification-060.md#verificação-de-taxas-binárias) conservou as 32 estimativas normais e permitiu aceitar os cálculos críticos com verificação independente. O âmbito restringe-se a observações binárias explícitas. A validade das hipóteses estatísticas continua a depender do contexto. Sem alteração de modelos, promoções ou avanço da qualificação por família.

Os [testes do verificador](../tests/test_rate_proof.py) incluem adulteração dos parâmetros, da média e dos quantis, cancelamento e recusa sem resultados parciais. O novo ficheiro de testes acrescentou cinco pedidos à partição final da [regressão diária](../benchmarks/results/daily-rateproof.json). A [verificação da documentação](../benchmarks/results/readme-rateproof.json) inclui o plano do novo exemplo e, quando há SciPy, o resultado e a prova.

### Taxas verificadas por idioma e catálogo

A [qualificação de taxas em dois catálogos](../benchmarks/qualification-060.md#taxas-em-dois-catálogos-públicos) acrescentou quatro medições diretas por `ask` ao registo. O avaliador reteve os pedidos emparelhados sem duplicar o número de grupos. A [auditoria dos dados de entrada](../benchmarks/results/registry-audit.json) confirmou a composição de cada grupo e a paridade dos resultados numéricos. Os [testes da auditoria](../benchmarks/test_registry_rate.py) exercitam deteção de contagens inconsistentes, falta de evidência, eventos adicionais, parâmetros errados e custos inválidos.

Os testes de avaliação passaram de 992 para 1 000 depois da instalação da revisão `rateproof`. O [verificador da instalação anterior](../benchmarks/rateproof_snapshot.py) recompõe a lista original de testes de avaliação num diretório temporário. Naquela revisão, o pacote e os 680 testes do motor permaneceram os mesmos. A [verificação dos catálogos](../benchmarks/results/readme-registry.json) usa os três perfis reduzidos e confere o README em cinco ambientes locais.

### Terceiro especialista na fila de revisão

O [consumidor de revisão bilingue](../examples/bilingual_entailment.py) combina a posição na fila de E5 e MiniLM com uma leitura em ambos os sentidos por NLI. O [diagnóstico de nove aplicações](../benchmarks/qualification-060.md#revisão-bilingue-com-inferência-nos-dois-sentidos) precedeu uma [transferência para seis origens novas](../benchmarks/qualification-060.md#transferência-da-fila-para-seis-aplicações-novas). Na quota principal, não houve ganho na transferência. As aplicações podem usar a fila experimental para investigar sugestões. O motor mantém os fornecedores e a política anteriores. A [verificação do README](../benchmarks/results/readme-entailment.json) foi repetida nos cinco ambientes.

### Correspondências ausentes e custo da recusa

O [ensaio pré-registado](../benchmarks/overlap-gate-plan.json) comparou 23 métodos em 84 listas bilingues de 12 aplicações novas. O [consumidor](../examples/overlap_gate.py) tenta medir a ambiguidade escondendo as primeiras escolhas. O [controlo de volume](../benchmarks/results/overlap-equal.json) mostrou que essa penalização perdeu para a ordenação anterior. Mantém-se como experiência externa. A [análise](../benchmarks/qualification-060.md#detetar-listas-com-traduções-em-falta) separa a recusa integral da precisão e da cobertura nas linhas retidas. O [README](../benchmarks/results/readme-overlap-gate.json) foi novamente validado nos cinco ambientes locais.

### Diagnóstico de pedidos parciais no motor

A revisão `traceaudit` conserva a origem do primeiro problema recuperável e calcula o custo de toda a execução. O [ensaio em português e inglês](../benchmarks/qualification-060.md#origem-dos-erros-em-pedidos-parciais) reproduziu a atribuição incorreta à execução em 20 pedidos. Em dois pedidos ambíguos o código público do diagnóstico divergia do erro. A revisão corrigiu os dois comportamentos. A [regressão diária](../benchmarks/results/daily-traceaudit.json) cobriu 879 pedidos, incluindo mais cinco na partição final por causa do novo ficheiro de testes.

A primeira compilação levou o módulo de despacho a 100 315 caracteres. O teste de inspeção do próprio código apanhou o excesso. A contabilização de operações passou para `Trace.execution_summary` e o módulo ficou com 98 917 caracteres. O limite de entrada continua nos 100 000. A [matriz local](../benchmarks/results/reuse-traceaudit.json) passou 685 testes do motor com pesos e 678 com sete omissões em cada perfil reduzido, além dos 1 000 testes de avaliação por perfil reduzido.

O [verificador da documentação](../benchmarks/readme_check.py) executa o exemplo de resposta parcial pelo MCP. Também compara os totais bilingues do README e do guia português com as origens distintas na [tabela de auditorias](../benchmarks/readiness.md). O guia ainda indicava onze operações quando a tabela já contava doze. A [revisão dos exemplos](../benchmarks/results/readme-traceaudit.json) inclui controlos que voltam a introduzir a contagem desatualizada em separado nos dois idiomas.

### Classificação de temas e verificação por uma segunda família

O [novo consumidor](../examples/topic_review.py) usa só contratos públicos do MCP. Recebe até 16 textos e entre duas e 16 categorias distintas, compara vetores no mesmo espaço e verifica a primeira hipótese por texto. Exige todas as evidências antes de devolver qualquer sugestão. O consumidor que o integrar terá de impor o prazo total para as três chamadas e garantir revisão humana. A [primeira experiência](../benchmarks/qualification-060.md#triagem-de-temas-com-opções-em-falta) ligou esta decisão ao custo de não oferecer uma das categorias verdadeiras.

As 24 medições novas no [registo](../benchmarks/results/ledger.json) são de desenvolvimento. Todas as 6 424 chaves anteriores foram conservadas. Os resultados da triagem de equipas mantiveram-se, incluindo as 452 comparações. O [adaptador anterior](../benchmarks/archive/ledger_traceaudit.py.txt) documenta a composição do registo usado na revisão `traceaudit`. Os [controlos de classificação](../benchmarks/results/topic-review-audit.json) são adicionais aos 1 000 testes de avaliação repetidos por perfil reduzido.
