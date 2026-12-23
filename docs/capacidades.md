# O que o Model Pool MCP faz hoje

**23 de dezembro de 2026 · motor de desenvolvimento 0.5.1 · 40 operações em 10 famílias.** O perfil completo usa CPU, ficheiros autorizados e pesos locais. A disponibilidade depende das bibliotecas, dos modelos instalados e das permissões do consumidor. A ferramenta `capabilities` permite consultar o que está disponível na instalação em uso.

Os [pedidos de exemplo](../examples/requests.md) complementam os [ficheiros JSON do README](../README.md#capability-reference). Em conjunto permitem pré-visualizar as 40 operações. Nos exemplos com ficheiros, substitui cada marcador pela respetiva autorização temporária e revoga-a no fim.

## Imagem, vídeo e áudio

- **Análise de vídeo** (`analyze_video`) deteta mudanças de cena, extrai fotogramas com marca temporal e combina a pedido leitura de texto, deteção de objetos, pesquisa visual e fala. Aceita MP4, MOV, WebM e MKV. Analisa até 180 segundos por defeito, com máximo de 300 segundos, 18 000 fotogramas descodificados e 24 amostras detalhadas. Pode perder eventos breves. Convém verificar o último instante observado e os avisos de truncagem.
- **Metadados** (`media_info`) incluem duração, codecs, frequência de amostragem e canais quando disponíveis. É possível pedir apenas estes dados.
- **Objetos** (`detect_objects`) identifica categorias do conjunto COCO e indica posição, dimensão e pontuação. Uma deteção em falta deixa a presença do objeto em aberto.
- **Pesquisa visual** (`embed_image`) produz um vetor CLIP da imagem e pode compará-lo com uma descrição em inglês. O recorte central pode excluir pormenores das margens.
- **Consulta visual** (`embed_visual_query`) representa a descrição no espaço das imagens CLIP. A qualidade em português varia com o vocabulário.
- **Cópias de imagens** (`image_signature`) compara padrões de luminosidade para localizar possíveis cópias. Uma correspondência ainda exige inspeção.
- **Semelhança acústica** (`embed_acoustic`) mede a textura do sinal numa janela curta ou em lotes de intervalos completos. A opção experimental `acoustic_representation="encoder_mean"` reutiliza o codificador de fala para segmentos completos de cinco segundos. Os dois espaços são independentes. As janelas sem sinal utilizável podem ser assinaladas sem produzir vetores.
- **Atividade de fala** (`detect_speech_activity`) indica os intervalos em que detetou voz. A identidade do locutor fica por determinar.
- **Fala** (`transcribe`) devolve segmentos com tempos. Processa a primeira faixa de áudio, até cinco minutos. Há opções de português com ativação e condições de utilização próprias. Confirma nomes, números e negações no áudio original. No [ensaio com 224 pedidos falados](../benchmarks/qualification-060.md#do-áudio-à-identificação-de-uma-transcrição), o sistema conseguiu identificar a gravação certa mesmo quando a transcrição tinha erros.

## Documentos, imagens digitalizadas e faturas

- **Folhas de cálculo** (`read_sheet`) devolve células XLSX com folha, linha, coordenada e tipo. As fórmulas ficam como texto. Segue `next_window` até ao fim do livro.
- **Estrutura** (`analyze_document`) recupera texto, disposição da página e tabelas. A estrutura reconhecida pode exigir conferência manual.
- **Leitura de imagem** (`ocr`) reconhece texto com Tesseract, incluindo opções para português e inglês.
- **PDF** (`count_pages`, `read_page`) conta páginas e lê o texto da página pedida. Pode recorrer a OCR quando falta a camada de texto.
- **Campos e totais** (`fields`, `invoice`) extrai pares de rótulo e valor, identifica montantes, verifica a moeda e confere subtotal e imposto quando disponíveis. Um total isolado pode produzir uma resposta parcial. Montantes incompatíveis impedem uma conclusão automática.

## Pesquisa e linguagem

- **Representação e relevância** (`embed`, `rerank`) converte perguntas e passagens em vetores e ordena excertos pela relevância para uma pergunta.
- **Pesquisa** (`literal`, `semantic`) encontra ocorrências exatas com linha e coluna ou recupera passagens por significado.
- **Alinhamento** (`align`) procura passagens correspondentes entre dois ficheiros. Pode deixar blocos sem par ou associar excertos sem relação entre si. Confirma ambas as passagens antes de aceitar o par. No [ensaio com transcrições](../benchmarks/qualification-060.md#correspondência-entre-transcrições), até a concordância entre E5 e MiniLM produziu associações erradas. Na [comparação de listas bilingues](../benchmarks/qualification-060.md#alinhamento-com-pares-de-referência), o consumidor experimental ligou corretamente 424 de 480 entradas com as listas completas e 34 de 480 quando só 96 tinham tradução disponível. O [exemplo de revisão bilingue](../examples/bilingual_entailment.py) lê as propostas nos dois sentidos para ordenar a fila de inspeção. Cada par consome dois passos e um lote admite até 32 pares. Os [testes da fila](../benchmarks/qualification-060.md#revisão-bilingue-com-inferência-nos-dois-sentidos) encontraram erros entre as propostas de menor prioridade. O [ensaio de correspondências ausentes](../benchmarks/qualification-060.md#detetar-listas-com-traduções-em-falta) mostra o custo de rejeitar uma lista inteira. Mesmo uma lista recusada pode conter traduções corretas.
- **Afirmações** (`verify_claim`) verifica se as evidências fornecidas sustentam ou contradizem uma afirmação e admite uma resposta neutra. Para [verificar pares independentes](../examples/extended/claim-pairs.json), usa `inputs.claim_pairs`. Até 64 pares partilham uma carga do modelo e cada um consome um passo. O campo `result.relations` conserva a ordem dos pares e começa no índice zero. A pré-visualização verifica a estrutura e o orçamento. Na execução, o processo verifica todos os pares antes de carregar o modelo. Se a evidência e a afirmação juntas ultrapassarem 512 tokens, incluindo os especiais, o lote inteiro falha com `token_limit`. Consulta `execution.claim_preflight.rejected_indices` para localizar os pares a rever no mapa de índices da entrada. Os passos continuam contabilizados, com zero cargas do modelo. Se faltar o diagnóstico, conserva o lote inteiro para revisão. O [exemplo de correspondência](../benchmarks/claim_positions.py) mostra como recuperar as posições originais ao longo de vários lotes. Com passagens para ordenar, o modo adaptativo precisa de pelo menos dois passos. A extração, a pré-seleção e uma segunda verificação podem exigir mais. Para preservar a ordenação quando a verificação falha, pede também `rerank` e permite respostas parciais. O [exemplo de validação](../examples/claim_intake.py) separa entradas inválidas antes do envio e preserva os índices originais. O [consumidor bilingue](../examples/paired_claims.py) usa duas versões já alinhadas pelo requerente. Na [segunda prova](../benchmarks/qualification-060.md#inferência-com-premissas-fornecidas), acertou em 1 473 das 1 504 decisões, com 15,32% de cobertura. As duas avaliações partilham o mesmo modelo. Para sinalizar possíveis contradições, o [cliente de revisão](../examples/contradiction_review.py) inverte a ordem das frases quando a primeira pontuação de contradição atinge 0,98. O [cliente para listas](../examples/queued_contradictions.py) agrupa essas segundas leituras dentro do mesmo trabalho. Ambos devolvem um indicador por linha. A ausência de alerta não prova que as frases sejam compatíveis. Na [validação inglesa do SNLI](../benchmarks/qualification-060.md#direção-da-inferência-no-snli), ambas as variantes detetaram apenas 20 das 3 278 contradições. Confere a passagem citada. Num [teste em português](../benchmarks/qualification-060.md#orçamento-e-relevância-na-verificação-de-afirmações), o modelo tomou uma frase sobre uma rua fechada como prova do horário de um comboio.
- **Classificação** (`classify`, `classify_intent`) atribui pontuações a rótulos fornecidos ou avalia intenções alternativas. A classificação de intenção por modelo requer um pedido explícito. Se o tema verdadeiro estiver ausente, até uma pontuação elevada pode induzir em erro. O [exemplo de triagem](../README.md#topic-review) permite reter a sugestão para revisão. Na [segunda amostra](../benchmarks/qualification-060.md#repetição-com-volume-fixado) a equipa errou seis das 53 sugestões. O [exemplo com temas excluídos](../examples/scope_review.py) permite recusar opções próximas. Pode também reter quase todas as sugestões válidas.
- **Entidades** (`extract_entities`) identifica no texto entidades dos tipos solicitados, como pessoas, organizações e locais.

## Estatística, previsões e alertas

- **Descrição** (`stats`) calcula estatísticas sobre valores ou colunas numéricas, incluindo agregações por grupo.
- **Taxas** (`estimate_rate`) estima a taxa de ocorrências binárias e um intervalo de credibilidade de 95%. Em risco crítico, fornece de 1 a 1 024 zeros ou uns em `inputs.values` e reserva dois passos. A [verificação independente](operations.md#checking-a-binary-rate) reconta os eventos e confere a média e os dois limites do intervalo. A [prova em dois catálogos](../benchmarks/qualification-060.md#taxas-em-dois-catálogos-públicos) conferiu também os valores apresentados em português e inglês. Continua a ser necessário justificar a independência dos ensaios e a estabilidade da taxa.
- **Previsão** (`forecast`) compara métodos de nível, tendência e sazonalidade em janelas históricas e apresenta previsões e erros observados. O erro futuro precisa de avaliação em dados posteriores.
- **Capacidade** (`capacity_plan`) usa a previsão para identificar períodos acima de um limite. Há opções experimentais para avaliar picos e custos distintos de falsos alertas e omissões.
- **Anomalias** (`anomalies`, `detect_anomalies`) assinala valores extremos numa coluna, observa várias variáveis em conjunto ou examina desvios no tempo. Cada alerta é uma indicação para revisão.

## Ficheiros, código e cálculo exato

- **Inspeção** (`count`, `rows`, `compare`) conta elementos de texto, filtra e ordena linhas de CSV e mostra diferenças entre dois textos. A [recontagem crítica opcional](../examples/extended/text-recount.json) confere de forma independente o número de caracteres, palavras e linhas e as posições das ocorrências literais num texto simples. Cada objetivo exige dois passos. A prova limita-se ao texto recebido.
- **Python** (`inspect_python`) identifica sintaxe, funções, símbolos, importações e referências. Pode acrescentar diagnósticos Ruff.
- **Outras estruturas** (`inspect_code`) examina SQL, Rust, JSON e YAML. Em SQL distingue tabelas físicas de referências a expressões comuns de tabela. A análise é estática.
- **Pesquisa de código** (`embed_code`) produz vetores para comparar trechos por significado.
- **Equações** (`solve_linear`) resolve sistemas lineares. Em risco crítico, confirma a solução única por substituição exata e verificação do posto. Quando as equações são incompatíveis, [mostra como combinar as linhas](operations.md#checking-incompatible-linear-equations) para obter `0 = 1`. Se houver várias soluções, abstém-se. Para equações escritas no pedido, também confere cada coeficiente e termo independente.
- **Restrições e otimização** (`check_constraints`, `optimize_selection`) verifica condições inteiras ou escolhe uma combinação de itens sob limites. Há verificadores independentes para casos suportados.

## Como pedir e avaliar o resultado

- Use `ask` para pedidos em português ou inglês, `preview` para inspecionar o plano sem inferência e `analyze` para pedidos estruturados. A CLI e o servidor MCP local usam o mesmo núcleo. [Exemplos e limites por formato](daily.md).
- Um pedido pode reunir até quatro objetivos explícitos e reutilizar evidências. É possível impor limites de tempo e recursos, excluir operações, conceder e revogar acesso temporário a ficheiros e aceitar resultados parciais. [Guia do motor](engine.md).
- Se faltar informação num pedido parcial, consulte `failure_trace.phase` e `failure_trace.code`. Ao pedir para contar palavras e classificar o texto sem indicar categorias, a contagem pode ser entregue. A falta de categorias foi detetada no planeamento. O passo de contagem fica registado em `charged_steps`. [Como interpretar o diagnóstico](engine.md#reading-a-failure-trace).
- O motor pode pedir esclarecimentos, recusar uma conclusão ou indicar informação insuficiente. As opções de colaboração, segunda opinião e escalada dependem do perfil. Nenhuma nova equipa foi promovida a escolha automática geral. A assistência generativa fica desligada por defeito.
- Há [medições diretas de 35 das 40 operações](../benchmarks/readiness.md). 12 das 40 operações passaram auditorias individuais em português e inglês em pelo menos duas origens. Na [prova de áudio](../benchmarks/qualification-060.md#leitura-de-gravações-wav-com-pedidos-simultâneos), a auditoria abrange a duração e os metadados de duas variantes WAV mono. O limiar de 98% refere-se ao acerto entre decisões automáticas aceites dentro de um âmbito definido. A cobertura mede a fração de casos em que o motor aceitou decidir. [Estado e critérios da versão estável](roadmap.md).

## Instalação e recuperação

- Num ambiente Linux sem nome de utilizador, o processo de extração de entidades ou de análise de documentos pode usar o número do utilizador para identificar a cache do PyTorch. As permissões e o ambiente da aplicação mantêm-se. A [comparação em português e inglês](../benchmarks/results/uid-trial.json) usou duas frases para testar a extração de entidades.
- Consulte a [instalação limpa e reversão](operations.md#rehearsing-the-trace-package) e o [ensaio anterior sem acesso à pasta do projeto](../benchmarks/portable.md). A validação num segundo anfitrião continua em aberto.

## Inteligência documental e de conhecimento v1

Para fazer uma pergunta sobre vários ficheiros, indicar o caminho de cada
um no cliente local. O exemplo sem modelos procura a linha original e mostra
a localização. O segundo exemplo usa os especialistas instalados.

```bash
model-pool ask-sources 'Onde consulto o arquivo de fotografia?' --file examples/knowledge-sample.csv --strategy lexical
model-pool ask-sources 'Quando aparece a tarifa de fevereiro e o que consta na folha?' --file visita.mp4 --file precos.xlsx --selection per_source --json
```

O cliente concede acesso temporário e revoga as referências que criou ao
terminar. Um consumidor MCP envia uma pergunta e referências já autorizadas
em [`ask_sources_v1`](knowledge.md#questions-over-granted-sources). O resultado
indica os excertos, as localizações, as pistas visuais e as lacunas.
Uma coincidência de termos pode corresponder a outra data ou a uma negação.
Verificar `abstained` e as fontes antes de decidir.

Na [prova SciFact](../benchmarks/generic-multimodal-report.md#evidências-e-afirmações),
apenas três das 35 citações indicadas pelo modelo como contraditórias
coincidiram com as anotações. Reservar a avaliação de contradições para
triagem e rever sempre a frase e a sua origem.

Com `--selection per_source`, a pesquisa reserva candidatos para cada
fonte antes da fusão dos resultados. A condição `--require 2 Stone --require
2 2026-03 --unique 2` exige um único excerto da segunda fonte com ambos os
termos, incluindo o título da folha. Se a condição falhar, o MCP indica
o motivo e mantém as pistas disponíveis para revisão. Consultar os
[ensaios com várias fontes](../benchmarks/complex-report.md) e a
[comparação multimodal](../benchmarks/generic-multimodal-report.md).

| Capacidade | Acesso | Estado |
| --- | --- | --- |
| Pergunta sobre uma a quatro fontes locais com limites de leitura e proveniência | `ask_sources_v1` ou `model-pool ask-sources` | Experimental |
| Leitura nativa com diagnóstico de raster, OCR e orientação | `read_page` com `page_order=scan` | Experimental |
| Blocos, hierarquia, páginas, tabelas e células com referências | `analyze_document` com `document_pages=[primeira, última]` | Experimental |
| Leitura paginada de CSV e TSV com colunas escolhidas e linhas físicas | `rows` com `record_window` | Experimental |
| Grelha de uma tabela nativa regular com células referenciadas | `read_page` com `page_order=rows` e `table_grid=true` | Experimental |
| Segmentação e vetores em lotes com posições e representação | `chunk_v1`, `embed_chunks_v1` | Experimental |
| Pesquisa de coleções em memória, diversidade de fontes e uma ligação por percurso | `knowledge_v1` com `collections`, `selection` ou `follow_references` | Experimental |
| Cobertura por fonte, comparação de quantidades e citações por afirmação | `knowledge_v1` com `requirements`, `quantities` ou `claims` | Experimental |
| Associação temporal na mesma fonte e revisão | `knowledge_v1` com `temporal_alignment` | Experimental |
| Composição de candidatos, RRF, reranking e NLI | `knowledge_v1` | Experimental |
| Pesquisa lexical, densa e híbrida em até quatro providers aprovados, com filtros temporais | `knowledge_v1` com providers configurados | Referência experimental |
| Semelhança acústica em excertos curtos de áudio | `embed_acoustic` no espaço acústico dedicado | Experimental |
| Intervalos de atividade de fala em áudio ou vídeo | `detect_speech_activity`, com tempos e proveniência | Experimental |

Consultar o [contrato e os exemplos](knowledge.md) e a [qualificação por fase](document-knowledge-roadmap.md).

A extensão multimodal disponibiliza `observe_media_v1` para evidência
temporal e espacial, `embed_visual_query` para consultas no espaço CLIP
partilhado e `knowledge_v1` para composição de rankings independentes.
Os modos uniforme, por cena e adaptativo estão em avaliação.
[Contrato multimodal](knowledge.md#multimodal-evidence).
