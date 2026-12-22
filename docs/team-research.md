# Equipas de especialistas para o Model Pool MCP

Investigação local de 18 de dezembro de 2026 sobre o MCP 0.4.2. As propostas estão isoladas do serviço. As medições usam os pesos já instalados e um modelo estatístico treinado em memória. Os restantes modelos são candidatos documentais.

**Recomendação.** Começar por tarefas em que os especialistas tenham acesso a sinais diferentes. Por exemplo, para reconstruir o índice de um arquivo, um leitor recupera o enunciado de uma imagem, outro transcreve uma intervenção e um terceiro compara os significados. Um algoritmo de atribuição pode depois resolver conflitos entre propostas de toda a coleção. O resultado útil é a ligação verificável entre a ficha e o áudio. A semelhança média dos textos é apenas uma medida intermédia.

[Explorar o catálogo offline](../artifacts/equipas.html) · [Dados e fontes por modelo](team-models.json) · [Resultados dos ensaios](team-results.json) · [Medições anteriores de português e previsão](pt-forecast-review.md)

## Como ler o catálogo

São 106 entradas em 18 categorias. Incluem 14 artefactos do catálogo local, dos quais dois são opcionais, 22 candidatos prioritários, 51 alternativas, nove referências de escala e dez casos com restrições a rever. As entradas incluem conversões e dependências. Um tokenizador auxiliar e uma conversão INT8 não constituem votos independentes. Cada linha aponta para a revisão exata da fonte. Em cada proposta está indicado o trabalho que valeria a pena experimentar e o erro a procurar.

A dimensão usa o total de parâmetros reportado pelo Hub em Safetensors. Os limites são uma convenção deste estudo. Os nomes comerciais podem contar só uma parte da arquitetura ou arredondar. A aproximação FP16 multiplica o total por dois bytes. Em modelos com especialistas esparsos, o número de parâmetros ativados por token serve um propósito diferente do armazenamento de todos os pesos.

| Classe | Parâmetros | Entradas | Exemplo de utilização |
|---|---:|---:|---|
| Micro | abaixo de 50 M | 17 | Detetar regiões, agrupar duplicados, prever telemetria |
| Pequeno | 50 a menos de 300 M | 21 | Classificar, recuperar texto, ler blocos |
| Médio | 300 M a menos de mil milhões | 21 | Contrastar evidência, alinhar som, rever cenas |
| Grande | 1 a menos de 10 mil milhões | 16 | Interpretar um conjunto reduzido de provas |
| XL | 10 mil milhões ou mais | 4 | Comparação de qualidade fora do percurso diário |
| Sem contagem comparável | — | 27 | Conversões, coleções e outros formatos |

O anfitrião do [piloto](evaluation.md) tem 30,45 GiB de RAM e uma GPU de 8 GiB. Os ensaios atuais usaram CPU. O serviço trabalha por defeito com uma estimativa máxima de 6.000 MiB e uma reserva de 2.048 MiB. Um modelo de 9,15 mil milhões de parâmetros dá cerca de 17 GiB só para pesos em FP16. A estimativa ideal de 4 bits ronda 4,26 GiB, antes de escalas, estados de atenção, contexto e motor. A quantização exige uma nova medição de qualidade e de pico. Não há demonstração de que esse modelo caiba na GPU disponível. O tamanho em disco de cada artefacto local está separado da estimativa de admissão e do RSS medido.

As licenças no inventário reproduzem metadados declarados. Confirmar também o modelo de origem, as vozes, os dados e os termos de cada subcomponente antes da utilização. Por exemplo, [OmniParser](https://huggingface.co/microsoft/OmniParser-v2.0) identifica termos distintos para deteção e legendagem. O acesso ao [pyannote Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) é condicionado. Manter a opção [EP-X](https://huggingface.co/inesc-id/WhisperLv3-EP-X) separada devido à restrição de uso não comercial.

## Ensaios de colaboração

### 1 · Reconstruir um arquivo bilingue

**Problema editorial.** Recebi imagens de fichas de produção em português e inglês e um conjunto de ficheiros áudio renomeados. Quero saber que intervenção corresponde a cada ficha e quais precisam de revisão. Os áudios são gravações parlamentares reais do [FalAR](https://huggingface.co/datasets/inesc-id/FalAR). Redigimos as fichas a partir das referências publicadas e simulámos a compressão JPEG e a perda dos nomes. Não são digitalizações independentes. As fichas são suficientemente específicas para que um editor conhecedor consiga fazer a ligação. Não usámos gravações privadas.

Foram dois lotes de 12 excertos, seis descrições por idioma em cada um. A ordem do áudio foi baralhada. As respostas corretas, nomes e referências escritas ficaram fora dos modelos. O Tesseract leu as fichas. O Whisper Small transcreveu os áudios. Comparámos semelhança lexical, E5, mMARCO e MiniLM NLI usado como classificador de 12 assuntos, além de dois tipos de fusão. Cada percurso recebeu as mesmas saídas de OCR e ASR. O erro de caracteres normalizado do OCR foi 1,15% no desenvolvimento e 2,09% na avaliação inicial.

Para cada ficha, normalizámos os valores de cada método pela média e desvio padrão entre gravações, usando zero se todos eram iguais. Para combinar, calculámos a média desses valores normalizados. A atribuição global maximiza a soma dos valores sob a restrição de um áudio por ficha e uma ficha por áudio. Cada especialista tem uma função verificável. Sem OCR faltaria o enunciado, sem ASR faltaria o conteúdo falado, e sem a restrição global várias fichas poderiam disputar a mesma gravação.

| Sinal após OCR e ASR | Desenvolvimento, primeira escolha | Desenvolvimento, atribuição global | Avaliação, primeira escolha | Avaliação, atribuição global | Custo adicional de inferência na avaliação |
|---|---:|---:|---:|---:|---:|
| Palavras comuns | 7/12 | 7/12 | 6/12 | 8/12 | 0 s |
| E5 | 11/12 | 12/12 | 12/12 | 12/12 | 5,1 s |
| mMARCO | 10/12 | 12/12 | 12/12 | 12/12 | 29,4 s |
| Classificador | 9/12 | 9/12 | 11/12 | 12/12 | 25,4 s |
| E5 e mMARCO | 10/12 | 12/12 | 12/12 | 12/12 | 34,5 s |
| Os três sinais neuronais | 11/12 | 12/12 | 12/12 | 12/12 | 59,9 s |

Na primeira avaliação os 12 OCR demoraram 7,2 s e as 12 transcrições 79,4 s. O percurso com E5 somou cerca de 91,7 s e o de três sinais 146,5 s. Os tempos adicionais são somas das operações observadas. O cliente calculou os sinais para comparação e reutilizou-os nas várias alternativas. O principal ganho veio da passagem da pesquisa lexical para a semântica. Com o lote completo, juntar mais modelos de texto a E5 não melhorou o resultado.

**Ficheiros em falta.** Atribuir à força uma gravação a cada ficha traria erros. Acrescentámos uma opção de abstenção por ficha, com valor 1,5 na escala normalizada, antes de observar os resultados. Este limiar é exploratório e não corresponde a uma probabilidade. Na primeira experiência retirámos a terceira e a décima gravações de referência. Na avaliação, o E5 encontrou as dez restantes e rejeitou as duas ausências. No desenvolvimento, ligou sete bem e uma mal. Repetimos a experiência do princípio para avaliar todas as remoções de dois ficheiros. Reutilizámos apenas as matrizes de pontuação da repetição, recalculando as normalizações sem os ficheiros retirados. Cada lote tem 66 combinações e 660 ligações possíveis, fortemente dependentes entre si.

| Método | Desenvolvimento, certas / erradas | Avaliação, certas / erradas | Ausências detetadas na avaliação, em 132 | Lotes de avaliação totalmente certos, em 66 |
|---|---:|---:|---:|---:|
| Palavras comuns | 320 / 43 | 275 / 95 | 91 | 0 |
| E5 | 536 / 38 | 637 / 10 | 122 | 43 |
| mMARCO | **566 / 0** | 658 / 2 | 130 | 64 |
| Classificador | 449 / 82 | 583 / 57 | 75 | 11 |
| Média normalizada de E5 e mMARCO | 559 / 7 | **660 / 0** | 132 | 66 |
| Média dos três sinais | 569 / 46 | 659 / 1 | 131 | 65 |
| Acordo estrito de E5 e mMARCO | 481 / 0 | 635 / 0 | 132 | 41 |

O acordo estrito só liga uma ficha se os dois métodos escolherem a mesma gravação. Há 792 decisões por lote contando as 132 ausências. As abstenções são as restantes decisões depois de subtrair as ligações certas e erradas. Uma abstenção para uma gravação realmente ausente é desejável. As métricas da tarefa inicial, incluindo a escolha de duas ausências, repetiram-se nos dois lotes.

**Decisão.** Se estiver garantido que as 12 gravações existem e são distintas, começar por E5 e atribuição global. Quando faltam itens, a fusão dos dois sinais merece um ensaio independente. Na avaliação corrigiu os erros de ambos. No desenvolvimento, mMARCO sozinho conseguiu mais ligações certas com menos erros. Para revisão humana de alto risco, ordenar primeiro as correspondências em que ambos concordam e reter o resto para inspeção. Mesmo o acordo estrito precisa de validação independente. Acrescentar um terceiro modelo indiscriminadamente aumentou o custo e introduziu falsos positivos. Nesta experiência, 100 chamadas MCP por execução produziram os sinais para os dois lotes. As 132 simulações de remoção são cálculos adicionais do cliente sobre esses sinais.

### 2 · Procurar termos num arquivo de fala portuguesa

A mesma amostra pública [FalAR do INESC-ID](https://huggingface.co/datasets/inesc-id/FalAR), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), permitiu comparar os dois reconhecedores sobre gravações idênticas. Foram 48 pedidos MCP com duração, transcrição e marcação temporal. Cada pedido usou uma autorização temporária revogada após a resposta. Para cada par de gravação e palavra alfabética com pelo menos seis letras, contamos presença uma vez. Ignoramos maiúsculas e pontuação, mantendo acentos. A referência publicada foi usada para pontuar. É uma métrica de pesquisa e não de exatidão da transcrição completa.

| Estratégia na avaliação | Pares certos em 239 | Falsos positivos | Precisão | Cobertura | F1 | Tempo total do servidor |
|---|---:|---:|---:|---:|---:|---:|
| Base | 185 | 71 | 72,3% | 77,4% | 74,7% | 38,6 s |
| Small | 209 | 43 | 82,9% | 87,4% | 85,1% | 80,3 s |
| Só concordâncias | 181 | 27 | 87,0% | 75,7% | 81,0% | 118,9 s |
| União | 213 | 87 | 71,0% | 89,1% | 79,0% | 118,9 s |

O Base acrescentou quatro pares corretos e 44 incorretos aos resultados do Small. Mesmo quando concordaram houve 27 erros. Escolher sempre a interseção também perderia 28 pares corretos exclusivos do Small. Manter o Small como primeira escolha do perfil português. Para uma pesquisa de elevada importância, apresentar pistas discordantes separadas e citar o intervalo para audição.

O próximo contraste deve trocar a família de reconhecimento. O [Parakeet TDT v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) inclui português e fornece tempos. Testar também [Qwen3-ASR](https://huggingface.co/Qwen/Qwen3-ASR-0.6B) e [ForcedAligner](https://huggingface.co/Qwen/Qwen3-ForcedAligner-0.6B). Este último ajuda a localizar texto revisto. Medir a distância entre o início de palavra anotado e o previsto. Em áudio com várias pessoas, adicionar diarização apenas se o pedido exigir turnos. Preservar sobreposições e rótulos anónimos. Para fusão ao nível da palavra, [ROVER do NIST](https://www.nist.gov/publications/post-processing-system-yield-reduced-word-error-rates-recognizer-output-voting-error) é uma referência. O ensaio acima mede conjuntos de palavras, sem alinhamento nem votação de sequências.

### 3 · Prever 18 meses e dimensionar a margem de segurança

O [arquivo M3 mensal](https://zenodo.org/records/4656298) contém 1.428 séries. Usámos 143 para ajustar uma regressão Ridge conjunta em 2.251 janelas, outras 143 para calibrar os intervalos e 1.142 para comparar. A regressão observa 36 meses e prevê os 18 seguintes em simultâneo. Retirámos os últimos 18 meses inclusive nas séries de treino. Cada janela é centrada pela média do último ano e normalizada pelo maior entre o desvio padrão dos 36 meses, 1% do valor absoluto da média e 10⁻⁸. A escala usa apenas o passado. A equipa calcula a média simples entre a regressão global e o fornecedor sazonal instalado. Este ensaio invoca diretamente o motor estatístico. O [teste anterior de transporte](pt-forecast-review.md) cobriu 24 séries pelo MCP.

| Previsor | sMAPE médio ↓ | Cobertura de meses com banda mensal de 90% | Séries com os 18 meses nessa banda | Séries com os 18 meses na banda conjunta de 90% | Largura conjunta em unidades de escala |
|---|---:|---:|---:|---:|---:|
| Último valor | 18,18% | — | — | — | — |
| Repetir último ano | 17,23% | — | — | — | — |
| Ridge global | 17,14% | 91,20% | 59,28% | 90,81% | 8,23 |
| Motor atual | **14,04%** | 91,91% | 61,73% | 90,02% | 8,31 |
| Média dos dois | 15,03% | 91,74% | 58,23% | 92,73% | 8,72 |

Em 19,7% dos meses os erros tiveram sinais opostos. A equipa superou ambos em 170 séries, melhorou 557 face ao motor atual e piorou 585. Não substituir o previsor atual. Há um benefício distinto em associar-lhe um calibrador de risco. Para uma pergunta sobre cada mês, calibrar o erro absoluto normalizado em cada horizonte. Para um compromisso durante o período inteiro, calibrar o máximo dos 18 erros de cada série. Usámos o 130.º erro ordenado em 143 séries para o alvo de 90%. A largura média da banda do motor atual subiu de 4,72 para 8,31 unidades ao passar à proteção conjunta.

Estas coberturas são empíricas. A comparação de bandas é exploratória e foi alargada após observar o primeiro resultado. A reutilização de M3 e FalAR da revisão anterior limita as conclusões. Para promover uma configuração, repetir noutros domínios e com dados posteriores ao treino dos candidatos. O histórico de treino dos modelos de previsão pode incluir arquivos públicos. O [método de avaliação temporal](https://otexts.com/fpp3/tscv.html) exige que todas as decisões em cada origem usem apenas informação já disponível.

## Equipas a investigar por problema

### Classificação, entidades e português europeu

**Encaminhar pedidos de assistência com mais de um problema.** Um único email pode incluir uma correção de dados, um comprovativo e uma pergunta técnica. Identificar o idioma do corpo, ignorar assinaturas e separar pedidos. Os limites de acesso, as negações e os objetivos proibidos continuam sob controlo determinístico. Um classificador multilabel sugere categorias por excerto. O GLiNER aponta produto, data, entidade e intervalo de texto. O validador cruza estas posições com a fonte. Uma categoria em conflito com os campos observados vai para revisão.

| Função | Candidato | Decisão experimental |
|---|---|---|
| Comparar pedidos equivalentes em português | [Serafim 100M](https://huggingface.co/PORTULAN/serafim-100m-portuguese-pt-sentence-encoder) e [Serafim 335M IR](https://huggingface.co/PORTULAN/serafim-335m-portuguese-pt-sentence-encoder-ir) | Separar agrupamento de paráfrases e recuperação de documentos. O segundo produz vetores de 1.024 posições. O E5 local usa 384. Manter índices distintos e combinar posições nos rankings. |
| Classificar no domínio PT-PT | [Albertina PT-PT 100M](https://huggingface.co/PORTULAN/albertina-100m-portuguese-ptpt-encoder) e [900M](https://huggingface.co/PORTULAN/albertina-900m-portuguese-ptpt-encoder) | São codificadores. Ajustar uma cabeça com pedidos autorizados e rotulados. Comparar com TF-IDF e regressão logística, incluindo classes raras, pedidos sobrepostos e assuntos desconhecidos. |
| Verificar afirmações contra fontes | [mDeBERTa NLI](https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-mnli-xnli) e [BGE ZeroShot](https://huggingface.co/MoritzLaurer/bge-m3-zeroshot-v2.0) | Avaliar três relações para verificação. A saída binária do segundo serve para triagem temática. Classificar falta de suporte como contradição introduziria falsos alertas. |
| Redigir a resposta | [AMÁLIA 9B SFT](https://huggingface.co/amalia-llm/AMALIA-9B-0626-SFT) e [Gervásio PT-PT](https://huggingface.co/PORTULAN/gervasio-7b-portuguese-ptpt-decoder) | Comparar com um modelo multilíngue de 4B e com resposta por molde sobre as mesmas provas. Medir correção de entidades, números, variante linguística e omissões por avaliadores humanos. |

Manter PT-PT e PT-BR em grupos próprios e reservar autores ou clientes completos para avaliação. Medir macro-F1 por assunto, exatidão dos intervalos de entidades, calibração por classe, percentagem de decisões automáticas e erro nas aceites. O [piloto de intenção](intent-pilot.json) absteve-se em 24 de 24 casos. Não usar esse resultado para autorizar ações.

### Documentos, imagem e contas

**Reconciliar uma fatura, uma nota de crédito e os pagamentos.** Obter primeiro os textos e coordenadas nativos. Detetar tabelas com Heron. TableFormer propõe células e cabeçalhos. Tesseract lê regiões sem texto. Um segundo OCR com [detetor](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det) e [reconhecedor latino](https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec) revê apenas as células que faltam ou divergem. Reprocessar tabelas com células fundidas em [Granite Docling](https://huggingface.co/ibm-granite/granite-docling-258M) ou [PaddleOCR-VL](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.5) se a estrutura continuar ambígua.

O reconciliador compara números de documento, datas, moedas, descontos e valores inteiros em cêntimos. Gera alternativas quando existem leituras próximas de um dígito. Uma combinação que fecha a soma continua a ser uma hipótese se a imagem não a sustentar. Devolver saldo, páginas, caixas e conflitos ou abster-se quanto ao saldo. A [revisão anterior](field-review.md) cobriu faturas simuladas e valores etiquetados. A validação de linhas, notas de crédito e vários ficheiros continua por demonstrar. Comparar contra o melhor leitor isolado pelo valor final correto, taxa de reconciliações falsas e páginas pesadas por processo.

### Imagem, vídeo e áudio

**Localizar quando um equipamento muda de estado, o aviso aparece e a pessoa reage.** Usar cortes e [DINOv2](https://huggingface.co/facebook/dinov2-small) para selecionar sequências distintas. Preservar janelas em torno de alterações pequenas nos indicadores. [SigLIP 2](https://huggingface.co/google/siglip2-base-patch16-224) ou CLIP ordenam cenas pela descrição. [Grounding DINO](https://huggingface.co/IDEA-Research/grounding-dino-tiny) propõe caixas por texto e [SAM 2.1](https://huggingface.co/facebook/sam2.1-hiera-tiny) acompanha a região. OCR verifica o aviso, um [classificador acústico](https://huggingface.co/MIT/ast-finetuned-audioset-10-10-0.4593) procura sinais sonoros e o ASR localiza a fala. Reunir tudo pelo relógio do ficheiro e indicar lacunas de amostragem.

Só passar recortes disputados a [Qwen3-VL 2B](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct). Como comparação monolítica, [Gemma 4 E2B](https://huggingface.co/google/gemma-4-E2B-it) permite estudar som e imagem no mesmo modelo. Avaliar com legendas fora de sincronia, alarmes sem imagem e eventos silenciosos. Medir interseção temporal, início do evento, falsos alarmes por hora e referências corretas. A proximidade temporal por si só não estabelece causalidade.

**Acessibilidade.** Traduzir quando solicitado, com [OPUS EN-PT](https://huggingface.co/Helsinki-NLP/opus-mt-tc-big-en-pt), e conservar a fonte. Verificar datas, unidades e nomes antes da leitura por voz. [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md) identifica vozes brasileiras. [Qwen3-TTS](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice) inclui português. Avaliar inteligibilidade e pronúncia PT-PT com ouvintes, sem presumir que transcrição de retorno prova naturalidade. Nenhuma síntese de voz foi ativada.

### Previsão, anomalias e dados tabulares

**Planear capacidade quando há procura sazonal, manutenção e falhas.** Distinguir falta de dados, evento observado e mudança de regime. Comparar o motor atual com [Chronos-3 Mini](https://huggingface.co/amazon/chronos-3-mini) de cerca de 46 M de parâmetros. Permitir apenas covariáveis conhecidas na origem, sem a componente opcional de interpretação externa de texto. Comparar [TinyTimeMixer](https://huggingface.co/ibm-granite/granite-timeseries-ttm-r2) em telemetria regular e [TimesFM](https://huggingface.co/google/timesfm-2.5-200m-pytorch) se houver falhas persistentes de cobertura. Só misturar previsões se o ganho se repetir em origens posteriores. O calibrador produz limites separados para consumo mensal e compromisso de capacidade durante todo o período.

Pontuar resíduos por mediana e desvio absoluto mediano, Isolation Forest e, se justificado, erro de reconstrução do [MOMENT](https://huggingface.co/AutonLab/MOMENT-1-small). Medir alertas por dia, atraso e incidentes perdidos. Manter valores observados e imputados separados. Havendo incidentes rotulados, comparar regressão logística, árvores e [TabICL](https://huggingface.co/jingang/TabICL) por área sob a curva precisão-cobertura e custo de decisões erradas. Um otimizador com restrições pode converter cenários em opções de capacidade. A aprovação de despesa fica fora da tarefa.

### Pesquisa, código e provas contraditórias

**Descobrir que mudança alterou um relatório sem modificar o repositório.** Seguir referências da AST e dependências SQL, procurar nomes exatos e usar Jina Code para funções de nome diferente. Recuperar documentação com E5 ou [BGE-M3](https://huggingface.co/BAAI/bge-m3). Agregar posições por documento e linha. Reordenar só as alternativas próximas com mMARCO ou [Qwen3 Reranker](https://huggingface.co/Qwen/Qwen3-Reranker-0.6B). Dar ao verificador a alteração e os trechos a favor e contra, preservando versões. Devolver símbolos, linhas, hipótese e dados em falta. A [investigação sobre complementaridade na recuperação híbrida](https://aclanthology.org/2023.acl-long.746/) motiva medir especificamente as passagens relevantes exclusivas de cada via.

Medir posição da primeira alteração correta, cobertura de dependências transversais e afirmações sem prova. Um [modelo de código](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct) pode sugerir uma alteração num ensaio separado. Qualquer benefício exige validação independente contra a revisão anterior e casos funcionais. Código e instruções encontrados nos documentos continuam a ser dados.

## Como integrar a cooperação no MCP

A sessão de investigação usa um cliente que combina várias chamadas reais. O serviço ainda não expõe a reconstrução de um arquivo como uma só operação. A migração deve preservar o contrato atual e permitir que o utilizador peça um resultado sem escolher modelos.

1. **Descrever o resultado e as restrições.** Em [decisions.py](../src/model_pool_mcp/decisions.py) e [daily.py](../src/model_pool_mcp/daily.py), distinguir pesquisa de elevada precisão, exploração exaustiva, associação individual e reconciliação de um lote. Só impor uma correspondência por item se essa regra existir. Para pedidos ambíguos, esclarecer se podem faltar ficheiros ou se uma gravação serve várias fichas.
2. **Autorizar cada origem.** [AskRequest](../src/model_pool_mcp/contracts.py) tem hoje um único `file_ref`. Até existir suporte a lotes, o cliente deve manter uma autorização por ficheiro. Uma futura lista limitada de referências deve validar cada identidade, expiração e revogação antes da leitura e antes de devolver resultados derivados. Sem autorização para uma origem, invalidar também as combinações que dela dependem. Sem caminhos livres, acesso por diretório ou persistência automática de transcrições.
3. **Partilhar provas dentro do pedido.** Cada observação deve conter identificador local da fonte, página e caixa ou tempo inicial e final, método, versão, idioma, transformações, incerteza e dependências. A mesma imagem ou passagem pode servir vários verificadores. A chave da cache temporária deve distinguir revisão, idioma, página, transformação, papel do vetor e conjunto de componentes. O identificador de uma autorização nunca entra na resposta.
4. **Selecionar uma primeira equipa económica.** [service.resolve](../src/model_pool_mcp/service.py) escolhe hoje um fornecedor por capacidade. Fazer o planeador selecionar funções a cumprir e registar o motivo para acrescentar um segundo candidato. Estimar recursos por etapa e pelo pico simultâneo. Manter a execução sequencial quando os modelos não precisam de coexistir. Partilhar o limite de tempo, o cancelamento e a reserva de memória.
5. **Avaliar conflitos.** [Daily.rank e verify](../src/model_pool_mcp/daily.py) e [service.compose](../src/model_pool_mcp/service.py) usam hoje a passagem mais bem classificada para verificar quando não há evidência direta. Para pedidos de confronto, procurar também a melhor prova contrária e versões datadas. Distinguir fontes independentes, citações repetidas e versões do mesmo documento. Uma evidência forte contra outra forte exige apresentar o conflito. Um número sem fonte ou uma palavra só sugerida não passa a facto por votação.
6. **Parar e explicar.** Se uma leitura determinística já resolveu o pedido, terminar. Quando há divergência, escolher apenas o especialista que consegue arbitrá-la. Se o custo exceder o orçamento ou a prova faltar, devolver resultados parciais. O diagnóstico deve indicar custo incremental, alternativas descartadas e motivo de paragem. Ativar um gerador só quando a tarefa exigir redação livre e a verificação de afirmações a justificar.

### Ordem de investimento proposta

| Ordem | Primeira comparação | Quando avançar | Quando parar |
|---|---|---|---|
| 1 | Associação de lotes com OCR, Small, E5 e atribuição global | Coleção nova com ficheiros ausentes, duplicados e perguntas inéditas. Medir ligações falsas, abstenções e custo por lote | Não impor unicidade fora de lotes que a garantam. Se E5 resolver, dispensar reordenação |
| 2 | Previsor atual com calibrador mensal e conjunto | Séries de outra origem e período futuro. Comparar cobertura à mesma largura e custo de decisões | Recusar garantias de cobertura sem calibração representativa |
| 3 | Small com segunda opinião de Parakeet e alinhamento | Entrevistas PT-PT com ruído e alternância de idioma. Contar correções certas, erros novos, tempos e nomes | Sem melhoria de erro por minuto de computação, manter um reconhecedor |
| 4 | Serafim IR e Albertina contra o percurso multilíngue | Pedidos PT-PT e PT-BR anotados separadamente. Medir erro a cobertura comum e recuperação de evidência exclusiva | Sem ganho, evitar um segundo índice e nova tarefa de treino |
| 5 | Leitura localizada de tabelas e procura de eventos visuais | Documentos e vídeos reais anotados por região e tempo, com casos sem resposta | Sem redução de reconciliações falsas ou falsos alarmes, não escalar para VLM |
| 6 | AMÁLIA ou outro gerador local contra resposta por molde | Redação longa com fontes e avaliação humana cega. Medir factos alterados, omissões, custo e pico | Não ativar geração em tarefas exatas nem aceitar conclusões sem apoio |

Para cada promoção, comparar o percurso completo com o melhor componente isolado aplicável, com uma alternativa determinística e com a equipa sem cada componente. Registar o conjunto de erros corrigidos e introduzidos. Reservar dados inéditos por orador, entidade, série ou repositório, verificar a qualidade por língua e repetir sob pressão. Usar as metas do plano de 98% de precisão nas decisões aceites e 95% de seleção correta apenas onde estas métricas se apliquem. Os resultados exploratórios não estabelecem essas taxas em produção.

## Reproduzir

O catálogo pode ser consultado sem pesos, sem rede e sem dependências adicionais. O comando seguinte gera a página autónoma em `artifacts/equipas.html`. Os filtros e os conjuntos propostos funcionam localmente. Só abrir as fontes requer rede.

```bash
python3 scripts/team_catalog.py
```

Para rever os metadados de cada entrada do Hub, consultar a revisão indicada em [team-models.json](team-models.json) com `hf models info ORGANIZACAO/MODELO --revision SHA --expand sha,safetensors,cardData,pipeline_tag,gated --format json`. A exceção é tessdata_fast, que usa a revisão GitHub do manifesto local. As contagens de parâmetros e licenças descrevem os metadados da fonte nesta data. As prioridades e testes propostos são decisões do estudo.

Os ensaios requerem o ambiente completo com SciPy e scikit-learn, os pesos locais e os [dados públicos preparados anteriormente](pt-forecast-review.md). O catálogo não instala modelos. Usar um conjunto local em `artifacts/full-pt` com Base, Small, Tesseract, E5, mMARCO e MiniLM NLI. Os scripts executam em série e guardam apenas contagens, métricas e revisões. Os ficheiros temporários são geridos pelo cliente. Uma execução pode demorar vários minutos em CPU.

```bash
export HF_HUB_OFFLINE=1
.venv/bin/python scripts/team_speech.py > artifacts/team-speech.json
.venv/bin/python scripts/team_archive.py > artifacts/team-missing.json
OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2 .venv/bin/python scripts/team_forecast.py > artifacts/team-forecast.json
```

Os tempos do servidor incluem arranque dos processos e carregamentos repetidos. As somas excluem o transporte, a renderização dos cartões, a combinação no cliente e a inspeção manual. O pico de RSS é o maior observado por operação e pode contar memória partilhada mais de uma vez. As versões instaladas e a carga da máquina podem alterar a latência e algumas transcrições. O [relatório](team-results.json) separa a primeira execução do arquivo da repetição com remoções sistemáticas.
