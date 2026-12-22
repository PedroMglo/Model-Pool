# Acesso às provas externas

## Transferência de Q01 · Uma habitação

Georges Hebrail e Alice Berard, [Individual Household Electric Power Consumption](https://doi.org/10.24432/C58K54), [UCI, CC BY 4.0](https://archive.ics.uci.edu/dataset/235/individual+household+electric+power+consumption). O [ZIP](https://archive.ics.uci.edu/static/public/235/individual+household+electric+power+consumption.zip) e o único TXT estão fixados por SHA-256 no [adaptador](household.py). Arquivo local em `artifacts/benchmarks/v1/Q01/sceaux.zip`. Conservar no projeto para reprodução, sem publicar a série, as previsões ou as marcas temporais.

Esta comparação suplementar mantém Q01 intacta. A série tem 2 075 259 minutos consecutivos no relógio fornecido, com 25 979 medições ausentes. A partir de janeiro de 2007, calcular a média em kW de cada quarto de hora civil completo. Ficam de fora os 21 996 minutos iniciais e três minutos finais. O limiar anual usa o percentil 95 por ordem das médias válidas do ano anterior. Medir a partir de janeiro de 2008, separando o fim incompleto e todas as lacunas. Os três anos pertencem à mesma origem.

Executar `household.py predict` em três processos com diretórios vazios separados e uma thread por pedido. Cada janela tem 300 s para preparação, pedidos, controlos e auditorias. A primeira janela elegível de cada mês inclui perguntas PT e EN e paridade CLI em cada modo. O [avaliador](household_score.py) verifica os ficheiros selados antes de calcular as métricas. Uma primeira preparação falhou por falta de diretório explícito de execução, antes de guardar previsões. O armazenamento de modelos não é necessário.

## Q06 · Impermanent

A [revisão examinada](https://github.com/TimeCopilot/impermanent/tree/e5111bd7b1b24eb8f24c01b369d230cee6c9e0a4) tem código sob [Apache 2.0](https://github.com/TimeCopilot/impermanent/blob/e5111bd7b1b24eb8f24c01b369d230cee6c9e0a4/LICENSE). O [leitor dos autores](https://github.com/TimeCopilot/impermanent/blob/e5111bd7b1b24eb8f24c01b369d230cee6c9e0a4/src/data/gh_archive/utils/gh_archive_data.py) especifica 512 dias de contexto, sete de horizonte e uma partição por dia. O código de [agregação](https://github.com/TimeCopilot/impermanent/blob/e5111bd7b1b24eb8f24c01b369d230cee6c9e0a4/src/data/gh_archive/aggregate/core.py) identifica o repositório, a métrica, a série e a data de início do período.

Em 18 de dezembro de 2026 às 23h58 UTC, os pedidos HEAD anónimos para as partições de 17 de dezembro e de 1 de março de 2026 devolveram ambos HTTP 403. A localização testada foi `s3://impermanent-benchmark/v0.1.0/gh-archive/processed-events/daily/year=AAAA/month=MM/day=DD/series.parquet`, região `us-east-1`. O estado dos objetos individuais continua desconhecido. Não foram utilizadas credenciais. A licença do código não estabelece por si só as condições de uso dos dados.

A prova aguarda disponibilização das séries e condições de utilização verificáveis. A data de corte ainda não foi fixada. Preservar todas as séries diárias disponíveis no primeiro corte UTC após fixar os dados e os respetivos hashes. Selar as previsões antes de consultar as observações dos sete dias seguintes. A classificação pública do projeto não substitui estas previsões.

Em 20 de dezembro de 2026 a [documentação consultada do Impermanent](https://github.com/TimeCopilot/impermanent#readme) continuava a identificar o armazenamento das séries e avaliações processadas. Não encontrei aí autorização específica de utilização das séries. A nova consulta foi documental. Os códigos HTTP acima correspondem apenas aos pedidos registados no dia 18.

## R01 · ASSIN original

Em 20 de dezembro de 2026, a [ficha do NILC](https://huggingface.co/datasets/nilc-nlp/assin) indicava licença desconhecida. O [histórico da distribuição](https://huggingface.co/datasets/nilc-nlp/assin/commit/b17f4231c302a0a2096396f25fbb83697a0b9ef2) apresenta uma licença no código do leitor. Não encontrei nessa indicação uma licença para os textos do conjunto de teste. A prova continua a exigir os 2 000 pares originais de português europeu. O extraGLUE e as provas de alinhamento bilingue não contam para R01.

Em 21 de dezembro, o [inventário do NILC](https://sites.google.com/view/nilc-usp/resources-and-tools) voltou a identificar o ASSIN, sem explicitar aí as condições dos textos. A consulta direta ao endereço original excedeu o tempo limite. A [análise das duas variantes, secção 5.4](https://www.mdpi.com/2078-2489/9/2/34) confirma a dimensão do teste. A [segunda edição](https://sites.google.com/view/assin2) usa outro conjunto em português do Brasil. Mantemos a pendência de R01 e a separação entre edições.

## D01 · olmOCR-Bench

Os [dados da Allen Institute for AI](https://huggingface.co/datasets/allenai/olmOCR-bench/tree/54a96a6fb6a2bd3b297e59869491db4d3625b711) indicam ODC-BY. Os [testes por propriedade](https://github.com/allenai/olmocr/blob/f7cfe4c22098b154c76b6ec950d1c0a464eecf8d/olmocr/bench/tests.py) usam a licença Apache 2.0 do repositório. O [inventário](olm-files.json) contém os hashes das sete listas de testes, dos 1 403 PDFs distintos e dos oito ficheiros do avaliador. Os dados e a cache de fórmulas ficam em `artifacts/benchmarks/v1/D01`. O sistema de inferência não tem acesso aos testes através dos pedidos.

O [adaptador](olm_review.py) guarda cada saída pelo hash do documento. A primeira versão, usada em `read_page`, pode ser reconstruída com `patch -o artifacts/benchmarks/v1/D01/initial.py benchmarks/olm_review.py < benchmarks/olm-initial.patch` num ambiente novo. O primeiro arranque da variante de OCR falhou antes de gravar uma previsão. Uma imagem sintética confirmou que o contrato de OCR devolve o texto dentro de `pages`. Corrigiu-se essa leitura antes da passagem efetiva. As revisões do motor, dos pesos e do binário Tesseract são iguais entre variantes. Cada documento dispõe de 1 200 s no total, com 420 s para leitura e 390 s para cada uma das duas outras variantes. Cada pedido permite 120 s, 6 144 MiB, uma linha de execução e quatro passos.

O [avaliador local](olm_score.py) verifica os selos e usa os testes originais offline. Uma página sem resposta falha todas as verificações, incluindo as de ausência. Além das verificações anotadas, aplica o controlo básico da página quando omisso tal como faz o [programa dos autores](https://github.com/allenai/olmocr/blob/f7cfe4c22098b154c76b6ec950d1c0a464eecf8d/olmocr/bench/benchmark.py). A falta de telemetria de carregamento em erros é registada separadamente. No primeiro arranque da comparação matemática faltava um leitor XML do MathML. Essa pontuação foi interrompida e o leitor instalado no ambiente isolado de avaliação. Uma verificação com MathML sintético precede agora a pontuação. Nenhum destes incidentes originou novas previsões sobre resultados observados.

## D02 · DocILE

A [página de acesso dos autores](https://docile.rossum.ai/) exige o envio de um formulário para acesso de investigação. O [repositório](https://github.com/rossumai/docile) distingue o código do conjunto documental. Não foi enviado um formulário em nome do utilizador. A avaliação fica pendente de acesso ao conjunto de validação e de revisão dos termos associados ao token.

## D03 · MMLongBench-Doc

A [ficha de dados dos autores, secção F](https://papers.nips.cc/paper_files/paper/2024/file/ae0e43289bffea0c1fa34633fc608e92-Supplemental-Datasets_and_Benchmarks_Track.pdf#page=4) indica CC BY-NC-SA 4.0 para o conjunto. Uso local de investigação não comercial, sem treino nem redistribuição. A [revisão dos dados](https://huggingface.co/datasets/yubo2333/MMLongBench-Doc/tree/2ff6aa9237fc777b6627dc57a486e9225ac5fb86) apresenta as 1 091 perguntas como um único ficheiro identificado como treino. O caderno fixa todas para avaliação, com parâmetros externos. Os exemplos públicos do cartão podem ter sido vistos na verificação de acesso. Separar essa exposição ao avaliar independência. A associação pergunta-documento pertence ao avaliador. A recuperação autónoma tem de procurar no conjunto completo.

O [inventário de D03](mmlong-files.json) compara os 135 nomes com os objetos Git dos [documentos publicados pelos autores](https://github.com/mayubo2333/MMLongBench-Doc/tree/d73f0dc0be7e0a2ff6a403d5fe65fcd96461f384/data/documents). Dois pares repetem exatamente o mesmo conteúdo. São 133 conteúdos distintos. A pergunta repetida pertence ao mesmo documento. O avaliador conserva as duas posições.

Houve [duas inconsistências de transferência já relatadas na fonte](https://huggingface.co/datasets/yubo2333/MMLongBench-Doc/discussions/3). Para o manual do telefone foi usada a [versão indicada pelos autores](https://huggingface.co/datasets/yubo2333/MMLongBench-Doc/discussions/4) que reproduziu tanto o tamanho como o SHA-256 esperado. Para o ficheiro terminado em `emissionsources-121120210508-phpapp02_95.pdf` o ponteiro Git LFS declara 11 191 551 bytes mas aponta para o SHA-256 de outro PDF de 15 398 470 bytes. O ficheiro de 15 398 470 bytes coincide com o objeto Git da publicação original e com o SHA-256 desse ponteiro. O [leitor](mmlong_inventory.py) só admite a exceção de tamanho para aquele ponteiro. A correção do conteúdo atribuído a esse nome continua por confirmar. Não substituir o PDF por material de terceiros.

A leitura por referências temporárias pode ultrapassar o limite de 16 MiB de entradas em base64 em sete PDFs. O [adaptador de leitura](mmlong_pages.py) verifica a contagem pelo MCP e usa blocos de até 30 páginas, mantendo o índice original. Os 135 nomes e as perguntas ficam fora das mensagens de leitura. As páginas recuperadas são material comum de preparação. A sua disponibilidade por si só não mede a localização de evidência.

Os [autores de MMLongBench-Doc confirmaram a numeração a partir de 1](https://github.com/mayubo2333/MMLongBench-Doc/issues/6). O avaliador mantém as referências fora dos limites como inalcançáveis e conta as perguntas afetadas separadamente. A recuperação conjunta usa o conjunto de páginas dos documentos distintos. Só o avaliador pode associar o identificador do documento esperado às páginas depois de seladas as previsões.

## M01 · FalAR

A [ficha de FalAR do INESC-ID](https://huggingface.co/datasets/inesc-id/FalAR/blob/2a48bad7c7a2248fbb38fdaddceb55a0c0f20d56/README.md) identifica a licença CC BY 4.0 e distingue a referência `wrd` da transcrição automática. Crédito a Francisco Teixeira e colaboradores, *FalAR: A Large-scale Speaker-Annotated European Portuguese Speech Corpus of Parliamentary Sessions*, LREC 2026. A prova de reconhecimento usa a partição de teste. A de desenvolvimento serve aqui para identificar ligações à amostra anterior. As partições de treino ficam excluídas.

O [inventário](falar-files.json) contém os hashes publicados dos 35 ficheiros e os hashes verificados dos intervalos transferidos para a auditoria de metadados. O [leitor](falar_inventory.py) reconstrói localmente as colunas de identificação, orador, data e duração sem carregar a coluna de áudio. Houve uma sondagem inicial de 65 536 bytes do fim do primeiro ficheiro de teste. O inventário final pede o rodapé com o comprimento exato. As zonas contíguas entre os blocos de áudio podem conter outras colunas. Só as colunas acima foram interpretadas. Os hashes integrais são verificados na preparação dos sete ficheiros com candidatos.

A sessão é aproximada pelos três primeiros campos do identificador. Cada orador liga todas as sessões em que intervém e cada sessão liga os respetivos oradores. O [programa da amostra original](../scripts/falar_sample.py) fixa os índices. A auditoria reproduz as durações dos 24 excertos e a contagem de sete oradores. Em 23 713 linhas, as exclusões disjuntas foram 24 excertos estudados, 9 537 do mesmo orador, 86 da mesma sessão e 13 843 ligados por outros oradores e sessões. Sobraram 223 candidatos de teste em seis componentes, sem candidatos de desenvolvimento. Esta estimativa depende da interpretação do identificador e da exatidão das anotações. Fica por verificar a independência relativamente aos dados de treino do próprio reconhecedor.

A preparação em `artifacts/benchmarks/v1/M01` pertence ao projeto. Os ficheiros públicos volumosos e os excertos são dados de investigação T3. A cache, os recortes, as previsões e os dados de referência permanecem privados. Manter as revisões e os registos até à reprodução e revisão dos resultados. A reversão consiste em deixar de apontar para este ambiente isolado. Não há alterações ao perfil instalado. O [preparador](falar_audio.py) lê áudio e referência em passagens diferentes. O [adaptador](falar_mcp.py) fixa o motor, as versões e os orçamentos antes de gravar previsões. O [avaliador](falar_score.py) verifica a selagem antes de ler o campo de referência.

## M02 · COCO 2017

Os [termos do COCO Consortium](https://cocodataset.org/dataset/termsofuse.htm) distinguem a licença CC BY 4.0 das anotações das condições de cada fotografia. O [inventário de validação](coco-files.json) regista as licenças de origem. Das 5 000 imagens, 3 475 incluem restrições de uso comercial e 1 660 incluem restrições de adaptação. Há sobreposição entre os grupos. A prova limita-se a investigação local não comercial. Os originais ficam no arquivo local com a informação de atribuição. Não se distribuem imagens nem recortes e não se treina o detetor.

A primeira ligação HTTPS ao domínio de imagens falhou por incompatibilidade do certificado. A origem S3 pública permitiu confirmar os [hashes de TensorFlow Datasets](https://github.com/tensorflow/datasets/blob/master/tensorflow_datasets/url_checksums/coco.txt). Os [dois](https://s3.amazonaws.com/images.cocodataset.org/annotations/annotations_trainval2017.zip) [arquivos](https://s3.amazonaws.com/images.cocodataset.org/zips/val2017.zip) são dados de investigação T3 do projeto em `artifacts/benchmarks/v1/M02`. Manter até à revisão da prova. Reversão por desativação do armazenamento de investigação.

O [inventário](coco_inventory.py) lê apenas os metadados das fotografias e das licenças. O [adaptador](coco_detect.py) recebe cada JPEG através de referência temporária sem indicação das classes esperadas. O ensaio com uma imagem local identificou a ausência de `inputs` no pedido de pré-visualização. Depois da correção, as duas deteções coincidiram por CLI, MCP e nas duas línguas. O [avaliador](coco_score.py) só interpreta as caixas de referência depois da selagem. A associação é por ordem decrescente de confiança e maior IoU disponível na mesma classe. Cada caixa de multidão conta uma vez. As áreas de referência determinam o tamanho dos acertos e omissões. Os falsos positivos usam a área da sua própria caixa. A métrica principal é F1 micro local. O modelo já conhece as classes COCO e a prova não estima generalização para novas categorias.

## M03 a M05 · Cobertura multimédia

O [inventário conjunto](media-files.json) liga cada revisão Git ao manifesto de objetos e reconstrói as árvores de diretórios. O [auditor](media_inventory.py) verifica a correspondência dos ficheiros usados. Os dados permanecem privados no respetivo diretório em `artifacts/benchmarks/v1`.

- Em [QVHighlights](https://github.com/jayleicn/moment_detr/tree/b7e553ac3b0c898ee6b85e03ee507c064eab89ca/data) há 1 550 perguntas de validação, 1 519 excertos de 474 vídeos e 227 266 segundos distintos por identificador de excerto. Todas as durações são positivas e até 300 s. Os [autores](https://github.com/jayleicn/moment_detr/blob/b7e553ac3b0c898ee6b85e03ee507c064eab89ca/README.md#license) indicam CC BY-NC-SA 4.0 para as anotações. O arquivo de vídeo respondeu a HEAD com 143 734 787 897 bytes. Faltam direitos confirmados para os vídeos e uma estratégia de armazenamento compatível com o espaço disponível. Os vetores publicados não substituem o vídeo original nesta missão.
- Em [MaViLS](https://github.com/andererka/MaViLS/tree/b3c55a869a24a8f3f3881aa3e89fea9b1c81c0ad) há 21 PDFs, 20 ficheiros de legendas e 25 folhas de cálculo em `data`, incluindo controlos e um modelo sem rótulos. A contagem de ficheiros não equivale à de aulas independentes. A licença Apache 2.0 é referida para o código. As condições dos dados e a distribuição dos [vídeos no Kaggle](https://kaggle.com/datasets/e98bcdecedc67af45204338260556f932f8ec426b81caed0130d2cce80c4ea84) continuam pendentes.
- Em [QMSum, Yale-LILY](https://github.com/Yale-LILY/QMSum/tree/83d7768c1f2b4dfeb091385d3dc7e239b8e5bb7e), licença MIT, cruzaram-se os três ficheiros agregados de Product com os objetos individuais por igualdade do conteúdo. Três objetos exigiram comparar os JSON desserializados. As [anotações manuais AMI 1.6.2](https://groups.inf.ed.ac.uk/ami/download/) do projeto AMI, CC BY 4.0, identificaram os participantes. Há 97 reuniões de treino, 20 de validação e 20 de teste com 593, 125 e 129 perguntas específicas. Nenhum dos 140 participantes pertence a mais de uma divisão. O [adaptador](qmsum_rank.py) isola a pesquisa por reunião. Só passa a pergunta e fragmentos das intervenções ao MCP. Os rótulos ficam no processo de preparação e pontuação. O [avaliador](qmsum_score.py) interpreta os limites de cada intervalo como inclusivos, como no [processamento original](https://github.com/Yale-LILY/QMSum/blob/83d7768c1f2b4dfeb091385d3dc7e239b8e5bb7e/data_process.ipynb). A pesquisa de transcrição fornecida é uma variante conjunta. A [variante temporal com áudio](results/m05-asr.json) usa uma segmentação distinta sobre o mesmo relógio.

### Continuidade de M02

O adaptador inicial tentou comparar uma medição de carregamentos indisponível com um inteiro. Os dois processos pararam antes de gravar os índices 370 e 113, contados desde zero. A retoma conserva os 241 ficheiros anteriores com os mesmos hashes e marca essas duas posições como falhas do adaptador, sem custo conhecido nem repetição. A [diferença para os programas originais](coco-initial.patch) permite reconstruir as versões iniciais numa cópia de trabalho. O modelo e as entradas permaneceram fixos. A pontuação só pode usar o conjunto completo após selagem.

## C02 e C03 · Contexto estruturado

O [inventário conjunto](compound-files.json) e o [auditor](compound_inventory.py) fixam as revisões e verificam os hashes dos ficheiros. Os dados e respostas ficam no armazenamento T3 privado do projeto até à revisão das experiências. A reversão consiste em desativar este ambiente de investigação.

- **C02** usa o [contexto sintético e os dez problemas públicos de desenvolvimento da Adyen](https://huggingface.co/datasets/adyen/DABstep/tree/b46e51894f7a46adc51380f913f38229058e7534/data) sob [CC BY 4.0](https://huggingface.co/datasets/adyen/DABstep/blob/b46e51894f7a46adc51380f913f38229058e7534/LICENSE). O conjunto reservado consta apenas do inventário remoto. O [consumidor](dab_review.py) traduz as perguntas, projeta campos, cruza a tabela de preços com as condições do manual e calcula as respostas. O MCP agrega tabelas. A verificação independente repete as contagens e somas. O [avaliador local](dab_score.py) verifica a selagem e o hash do [avaliador da Adyen](https://huggingface.co/spaces/adyen/DABstep/blob/f0189a616c81f8ea47ac1231d71f4d189588cef2/dabstep_benchmark/evaluation/scorer.py) revisto antes de o utilizar. Uma segunda métrica conserva sinais, identificadores e arredondamentos. Sem submissão.
- **C03** usa a tabela de efeitos estruturados de [Salesforce GIFT-Eval-CTX](https://huggingface.co/datasets/Salesforce/GiftEvalCTX/tree/2136f1c16934c2b86bae2e5e8e6b0051aba92c8d), para investigação, com licença Apache 2.0 indicada na ficha. O [ensaio](context_review.py) limita-se às 1 791 janelas diárias com horizonte suportado de 30 passos entre 10 000 linhas. A leitura separa histórico, pista macro e alvo. Exclui as previsões de terceiros e pistas locais. A pista deriva do futuro e serve para medir a sensibilidade a uma hipótese fornecida. Comparam-se pedidos separados sem pista, com limites da fonte, com limites nulos e com um intervalo disjunto acima do fornecido. As séries podem repetir origens de Q05. A prova mede cenários condicionados.

A [definição dos autores](https://arxiv.org/abs/2610.17794) exprime `macro.level_range` em percentagem da amplitude observada. A inversão é `mínimo + nível × (máximo − mínimo) / 100` sobre o histórico finito completo, antes de recortar a sequência final e sem limitar o nível a 0–100. A [versão executada](archive/context_review_unscaled.py.txt) omitiu a conversão. A [auditoria](context_scale.py) valida a unidade com a tolerância de arredondamento a quatro casas decimais. O adaptador revisto recusa a repetição da prova original. As duas variantes dependentes desses níveis permanecem inválidas.

## R04, R05 e C04 · Metadados sem aquisição de exemplos

O [inventário de pesquisa e código](retrieval-files.json) e o [programa de conferência](retrieval_inventory.py) fixam as referências encontradas. As licenças de código dos avaliadores não bastam para concluir a revisão dos dados exigida em v1.

- **R04** · Os dez [conjuntos do CoIR](https://huggingface.co/CoIR-Retrieval/datasets) têm 20 configurações com relações de teste identificadas pelo nome da divisão, incluindo seis linguagens em cada variante CodeSearchNet. As fichas declaram 162 216 relações de teste e 2 389 123 entradas nos corpora correspondentes. Podem existir várias relações por pergunta. Não se somou o corpus adicional sem emparelhamento em CodeSearchNet-ccr. Falta validar os direitos das fontes originais.
- **R05** · A [página de WDC Products](https://webdatacommons.org/largescaleproductcorpus/wdc-products/) fornece três arquivos de pares e descreve nove combinações com 4 500 pares de teste cada. Podem sobrepor-se. A página tem hash local, mas falta confirmar uma licença e fixar a revisão dos arquivos.
- **C04** · O manifesto de [SWE-bench Lite](https://huggingface.co/datasets/SWE-bench/SWE-bench_Lite/tree/b0dde1093fe417d83b7184254edf8199c1f0dff5) lista 23 casos de desenvolvimento e 300 de teste. Os hashes LFS são declarações remotas. A licença está omissa na ficha consultada. Não se abriram enunciados, correções ou repositórios de teste. A prova prevista limita-se à pesquisa nos ficheiros anteriores à correção.

## Q03 · Transferência de deteção de anomalias

A [tabela de licenças do TSB-AD](https://thedatumorg.github.io/TSB-AD/) indica Apache 2.0 para [TODS](https://github.com/datamllab/tods/tree/benchmark) e [Exathlon](https://github.com/exathlonbenchmark/exathlon) e MIT para [SMD](https://github.com/NetManAIOps/OmniAnomaly). O [manifesto adicional](tsb-transfer-files.json) cobre as 15, 32 e 38 séries univariadas respetivas. O [auditor](tsb_sources.py) calcula os intervalos do arquivo original, confere os tamanhos, o CRC e a distribuição entre desenvolvimento e avaliação, e calcula o SHA-256 de cada conteúdo. Os intervalos permanecem em armazenamento de investigação local até à revisão.

O [adaptador](tsb_transfer.py) compara blocos consecutivos de 1 024 observações por stdio com orçamento total de 1 200 s por série. A referência robusta usa o desvio absoluto à mediana. A variante conjunta toma o menor dos dois sinais de anomalia após divisão por constantes fixas. Só alerta quando ambos alertam. Nos seis blocos finais de 24 observações o detetor temporal recusa e recebe pontuação neutra, mantendo as observações na avaliação. A primeira janela de cada série inclui paridade PT, EN e CLI. Os canais provenientes de uma mesma máquina ou traço podem estar relacionados. Não atribuir independência a cada ficheiro.

## Prova complementar de semelhança em PT-PT

O [extraGLUE do PORTULAN](https://huggingface.co/datasets/PORTULAN/extraglue/tree/d3d7ee103cc4961d735ad0e4b403b5718498fd43) disponibiliza a tradução automática do STS-B para português europeu sob licença MIT. A [revisão e hashes](pt_similarity.py) fixam as 5 749 linhas de treino e 1 500 de validação. O treino só serve para identificar sobreposição de frases normalizadas, incluindo ligações transitivas. As duas variantes usam representações distintas. Para E5 ambos os lados usam o [prefixo de consulta](https://huggingface.co/intfloat/multilingual-e5-small). MiniLM trabalha sem prefixo. O [avaliador](pt_similarity_score.py) calcula os cossenos a partir das representações do MCP, compara com Jaccard e mede a contribuição de cada participante na média dos postos percentuais. As combinações pertencem ao avaliador. O agrupamento de frases não permite excluir a exposição dos modelos ao corpus original.

Os ficheiros locais e as previsões ficam em `artifacts/benchmarks/extraglue`, sob gestão do projeto, até à revisão da prova. Os modelos são partilhados por ligação de leitura apenas durante a experiência. A reversão consiste em deixar de apontar para estas cópias. A prova é complementar. R01 continua a exigir os 2 000 pares do ASSIN original e a confirmação dos [direitos de utilização](https://huggingface.co/datasets/nilc-nlp/assin).

## Retoma das replicações de Q05

A [primeira passagem](archive/gift_replication_initial.py.txt) terminou com sinal 15 antes de abrir os alvos. Dos 49 218 registos escritos, 47 522 tinham previsões e 1 696 tinham histórico incompleto. O registo do servidor contava 95 255 chamadas, das quais 95 237 reconciliadas com os resultados, os controlos de idioma e a descoberta. A [retoma](gift_replication.py) verifica a igualdade dos ficheiros de entrada, a revisão, o orçamento e a ordem de cada registo. Por precaução exclui as 19 origens elegíveis seguintes em cada partição, uma por chamada sem correspondência mais uma em curso. Contabiliza as 57 separadamente. A duração e os carregamentos dessas origens são desconhecidos.

### Q03 · Canais de telemetria

O [manifesto por série](tsb-channel-files.json) acrescenta 36 séries multivariadas e uma univariada. A [verificação local](tsb_channels.py) cobre os 277 957 928 bytes de intervalos públicos, identifica cada membro no índice ZIP, valida dimensão e CRC, calcula o SHA-256 do CSV e verifica apenas os atributos de entrada. Mantêm-se as divisões do TSB-AD. As licenças de [Exathlon, Genesis, CATSv2 e GECCO](https://thedatumorg.github.io/TSB-AD/) estão identificadas por origem. O [repositório da eBay](https://github.com/eBay/RANSynCoders) identifica a licença CC BY 4.0 para os dados PSM. Genesis fica restrito à investigação não comercial. A pasta T3 privada `artifacts/benchmarks/v1/Q03` conserva os intervalos, as previsões e os selos até à reprodução e revisão.

O [adaptador](tsb_channel_review.py) prevê 3 690 janelas consecutivas em 3 756 083 observações, de um a 31 canais. Cada pedido tem 60 s, 1 024 MiB, uma linha de execução e um passo. O conjunto das variantes tem 3 600 s por série. Para cada canal por janela usa-se a menor divisão por potência de dois que mantém todos os valores entre −10⁹ e 10⁹. As 1 550 164 linhas acima do limite original pertencem a Exathlon. A transformação é a mesma para a referência robusta e os dois detetores. As escalas entre janelas podem diferir. Verifica-se a paridade PT, EN e CLI na primeira janela de cada série. A fusão é do avaliador. Exathlon e CATSv2 podem ter medições relacionadas entre as representações uni e multivariada. Preservar os resultados por origem, dimensão e divisão.

### R04 · CodeTransOcean-DL

Os [autores do CoIR](https://aclanthology.org/2025.acl-long.1072.pdf#page=14) descrevem a reutilização dos pares de implementações do DLTrans. Os [autores do CodeTransOcean](https://aclanthology.org/2023.findings-emnlp.337.pdf#page=16) identificam como fonte o material didático de [Dive into Deep Learning, Apache 2.0](https://github.com/d2l-ai/d2l-zh/blob/master/LICENSE). A [ficha da adaptação](https://huggingface.co/datasets/CoIR-Retrieval/codetrans-dl/tree/cc89b05537b266de55ed5caa10e3570a321f41cf) não declara uma licença própria. Uso local de investigação sobre esses exemplos, sem publicar excertos nem executar código. As restantes tarefas continuam pendentes de análise por origem.

O [inventário](code-dl-files.json) e o [leitor](code_corpus.py) validam os ficheiros por hash. O leitor só abre a relação oficial após a selagem. Há 50 textos distintos em 180 consultas de teste e 266 em 816 registos do corpus completo. O [adaptador](code_transfer.py) usa só texto, ordena os identificadores por hash antes da pesquisa e processa o corpus sem filtrar a divisão. O Jina recebe segmentos de até 480 tokens. O índice externo normaliza a média dos vetores de cada exemplo. O avaliador compara BM25, cosseno e fusão de postos com empates. O MCP reordena os 16 primeiros da fusão sobre prefixos de até 240 tokens por texto. Cada pedido permite 90 s, duas linhas de execução, 3 500 MiB e um passo. O teto agregado é 600 s por consulta, incluindo o custo amortizado do índice.

A [pontuação local](code_transfer_score.py) conserva a identidade de cada alvo em nDCG@10 e na posição recíproca. O acerto de texto idêntico é apenas um diagnóstico. Os intervalos reamostram grupos de consultas idênticas. Os ficheiros e previsões ficam em `artifacts/benchmarks/v1/R04` para revisão, sob gestão T3 do projeto. Desativar a experiência deixa o modelo habitual e os perfis ativos intactos.

## P02 e P03 · Ensaios de agentes

O [inventário de agentes](agent-files.json) e o [auditor](agent_inventory.py) verificam as árvores Git pelas revisões e separam tarefas, elegibilidade e execução. Metadados e ficheiros públicos de P02 permanecem no espaço privado do projeto. Ainda não foi executada nenhuma destas tarefas.

- [MCP-Bench da Accenture](https://github.com/Accenture/mcp-bench/tree/7a8eaeae83a842a2949080acc5473f65e1569daf/tasks) apresenta a licença Apache 2.0 no README. Os três ficheiros declaram zero tarefas no campo de total. A contagem por identificador dá 56 tarefas de um servidor, 30 de dois e 18 de três. Há 12 que só pedem servidores principais de matemática, conversão ou computação científica. Todas incluem outros servidores de distração. O filtro indica o que rever primeiro e deixa a elegibilidade em aberto. Remover distrações altera a prova e requer identificação da variante.
- [MCPMark](https://github.com/eval-sys/mcpmark/tree/cd45b7f57923b9b3985467f5139927575f83141c/tasks/filesystem) contém 30 tarefas normais e dez fáceis de ficheiros, em dez categorias. Cada pasta tem descrição, metadados e verificador. A [licença do repositório](https://github.com/eval-sys/mcpmark/blob/cd45b7f57923b9b3985467f5139927575f83141c/LICENSE) é Apache 2.0. O [guia original](https://github.com/eval-sys/mcpmark/blob/cd45b7f57923b9b3985467f5139927575f83141c/docs/mcp/filesystem.md) prevê aquisição automática de ambientes. Antes da execução é necessário rever a origem e os direitos dos dados, fixar hashes e preparar cópias descartáveis sem aquisição em inferência.

A [auditoria de serviços de P02](results/p02-services.json) confirmou dez distratores distintos por tarefa, sempre alheios à lista principal, entre 28 nomes de serviços no total. Considerando os três serviços do filtro como ponto de partida, enumerámos os 4 095 subconjuntos não vazios das 12 tarefas candidatas. Uma só tarefa requer pelo menos nove nomes adicionais, duas requerem pelo menos 13, seis requerem 19 e as 12 requerem 24. A contagem mede os nomes que o agente deve poder distinguir. Não pressupõe que todos sejam chamados ou que todos precisem de rede. O [auditor](agent_scope.py) só lê ficheiros locais e verifica as revisões e os hashes. Para repetir, usar `python benchmarks/agent_scope.py | cmp - benchmarks/results/p02-services.json` com os ficheiros privados disponíveis.

Em ambas as provas ainda falta um consumidor autorizado num ambiente isolado. Comparar a mesma revisão do consumidor, entradas e orçamento com e sem Model Pool. Manter o verificador fora dos recursos acessíveis ao consumidor. Registar o estado inicial, alterações permitidas, diferenças finais, operações recusadas, custos e resultado de cada verificação. Acesso à rede e serviços externos continuam fora do ensaio local.

## Q07 · Extensão da cobertura por stdio

O [adaptador de verificação](selection_stdio.py) mantém a [revisão de KPLIB](https://github.com/likr/kplib/tree/c5bea0df8169749caaba5ce7dfcf21437aa1ca5c) e verifica o inventário e as exclusões da [primeira passagem](results/q07-selection.json). Exclui as 48 instâncias anteriormente executadas por MCP. As outras 4 752 já foram estudadas no componente e são replicações. O servidor recebe um perfil local com risco crítico obrigatório. Cada cliente pede risco normal, no máximo dois passos, 30 segundos, uma linha de execução e 2 048 MiB. O teto agregado por caso é de 240 segundos.

A medição exige que o plano incorpore o risco crítico e que o resultado ótimo seja verificado pelo programa dinâmico independente. O avaliador confirma ainda capacidade, unicidade dos índices e soma dos valores. Controla a paridade via CLI e perguntas PT/EN na primeira instância restante de cada grupo. Recusas e erros integram o denominador. Os resultados individuais ficam na pasta privada de Q07.

### Continuação após interrupção em Q05 e M05

Uma segunda interrupção por SIGTERM em Q05 deixou 80 999 registos. O [adaptador de continuação](gift_replication.py) confere os prefixos da [primeira execução](archive/gift_replication_initial.py.txt) e da [segunda](archive/gift_replication_resume.py.txt). O segundo registo de transporte contém 63 585 chamadas, das quais 63 579 explicadas. Excluem-se mais sete históricos elegíveis por processo, 21 no total, além dos 57 anteriores. Os custos destes casos são desconhecidos.

M05 parou após 302 respostas gravadas, com 1 219 chamadas observadas e 1 217 explicadas. O [adaptador](qmsum_rank.py) conserva as 302 respostas byte a byte, compara os identificadores e a lista de candidatos, marca a pergunta de índice 302 como falha de ambos os percursos MCP e conserva o controlo lexical. A execução é sequencial. A retoma começa no índice 303. Os tempos excluem a preparação inicial e o caso interrompido. Os originais de [execução](archive/qmsum_rank_initial.py.txt) e [avaliação](archive/qmsum_score_initial.py.txt) ficam arquivados. Nenhuma retoma consulta os alvos antes de selar todas as previsões.

### R04 · CodeTransOcean-Contest

O [artigo do CoIR](https://aclanthology.org/2025.acl-long.1072.pdf#page=16) identifica MultilingualTrans como origem das duplas Python e C++. Os autores de [CodeTransOcean, apêndice A.2.1](https://aclanthology.org/2023.findings-emnlp.337.pdf#page=16) identificam Rosetta Code e indicam CC BY-SA 4.0 para essa origem. Na [revisão dos ficheiros do CoIR](https://huggingface.co/datasets/CoIR-Retrieval/codetrans-contest/tree/142cc8bd249e0dc5df68cbada4f66fcce2aac2c7) falta um campo de licença específico para a transformação. A utilização segue a atribuição da origem, limitada a avaliação local. Sem redistribuição, execução ou geração de código dos exemplos. A revisão refere 1 008 pares, dos quais 221 no teste. O âmbito é a versão do conjunto fixada no inventário. A coluna de relações permanece fora da preparação e da inferência.

### Q03 · Série interrompida

Após 73 séries guardadas o processo univariado terminou por SIGTERM. A execução sequencial tinha 7 827 chamadas de ferramentas no registo, das quais 7 801 explicadas pela descoberta, pelas previsões e pelos controlos dos resultados completos. As 26 chamadas restantes pertencem à série em curso `U-830.part` da avaliação de Exathlon, com 43 066 observações. A [continuação](tsb_resume.py) verifica a configuração inicial, preserva os ficheiros por hash e ligação local, exclui a série incompleta sem a repetir e começa na seguinte. A série permanece no denominador de elegibilidade. As métricas só incluem as séries concluídas e seladas. O adaptador inicial e o avaliador mantêm-se inalterados.

### M05 · Áudio original

A [página de distribuição da Universidade de Edimburgo](https://groups.inf.ed.ac.uk/ami/download/) atribui CC BY 4.0 aos sinais e transcrições do projeto AMI. O [arquivo de misturas dos microfones](https://groups.inf.ed.ac.uk/ami/AMICorpusMirror/amicorpus/HeadsetAudio/) permite obter uma faixa por reunião. O [programa de aquisição administrativa](ami_download.py) limita-se às 137 reuniões já identificadas, em série, com conferência de nome, tamanho, cabeçalho e SHA-256. Não requer conta nem partilha gravações. O arquivo não fornece hashes de conteúdo independentes. Os hashes locais fixam as cópias para investigação.

O Model Pool MCP gere estes dados T3 em armazenamento interno do projeto em `artifacts/benchmarks/v1/M05/headsets`, com bloqueio exclusivo de aquisição, teto de 12 GiB para os sinais completos e reserva de 20 GiB no volume. O proprietário é o projeto. A avaliação depende das anotações manuais 1.6.2 e do inventário de QMSum. Conservar gravações, fragmentos temporários interrompidos, previsões e registos até revisão da prova. A reversão consiste em deixar de referenciar esta pasta. Qualquer eliminação posterior exige inventário e autorização.

A [primeira aquisição](archive/ami_download_initial.py.txt) obteve a faixa ES2004a. Após dez respostas sucessivas HTTP 503 parou-se o processo, preservando a cópia e os ficheiros temporários privados. O programa atual interrompe à primeira falha. A [cópia pública da AMI](https://huggingface.co/datasets/ggfox00000/dia-AMICorpus-all/tree/a249db53de253a3a0a864c93a51d613159dfec7c) identifica CC BY 4.0 e os hashes de todas as 137 faixas (8 307 546 285 bytes). O SHA-256 de ES2004a corresponde ao ficheiro obtido diretamente. Essa validação de origem cobre uma gravação. Para as restantes, o [segundo programa](ami_mirror.py) verifica a revisão, o caminho, o tamanho, o SHA-256 declarado e o formato WAV mono a 16 kHz. A aquisição é separada da inferência.

O [alinhamento das intervenções](ami_clock.py) recorre à função de cada participante na reunião e à sequência de palavras das anotações AMI. Exige coincidência temporalmente anotada de pelo menos três quartos dos tokens de cada intervenção. Não interpola tempos em falta. Os tempos são usados pelo avaliador. O [reconhecimento](ami_asr.py) só recebe excertos de áudio consecutivos até 300 s. O [avaliador de pesquisa](ami_retrieval.py) projeta segmentos e intervenções em intervalos de 30 s pelo ponto médio, compara os três primeiros intervalos BM25 nas duas pistas e mantém as intervenções relevantes sem tempo como omissões.

### R04 · Restantes oito tarefas do CoIR

A [secção 8 do artigo dos autores](https://aclanthology.org/2025.acl-long.1072.pdf#page=9) identifica as condições aplicáveis às cópias CoIR. A investigação local respeita a limitação de investigação não comercial indicada para APPS, CoSQA e CodeSearchNet, incluindo a variante de recuperação entre códigos. Os autores indicam Apache 2.0 para as duas variantes CodeFeedback e para [Synthetic Text2SQL](https://huggingface.co/datasets/gretelai/synthetic_text_to_sql). Para Stack Overflow QA indicam CC BY-SA 3.0. O identificador interno `MIT-NC-research` conserva a restrição indicada pelos autores. Estes dados ficam fora do pacote, sem publicação ou reutilização comercial.

O [inventário de aquisição](coir-files.json) contém os 54 objetos de 18 configurações. São 1 099 904 005 bytes para 2 387 299 documentos e 161 815 relações de teste declaradas, além das duas tarefas anteriores. O [programa de aquisição](coir_sources.py) valida os hashes e mantém um bloqueio exclusivo no NVMe do projeto, com limite de 2 GiB para os originais e reserva de 20 GiB. Os artefactos T3 de R04 ficam em `artifacts/benchmarks/v1/R04` até revisão da experiência. O projeto é responsável por estes dados. Desativar a referência a esta pasta reverte a ligação. Os trechos de código são texto inerte. Os ficheiros das relações de treino e validação e o corpus sem consultas associadas ficam excluídos.

A [referência lexical](coir_lexical.py) processa todas as consultas da partição de teste com o [índice local](../src/model_pool_mcp/lexical_index.py). A lista de termos das perguntas limita as entradas do índice em memória, preservando todos os documentos e respetivos comprimentos. Os votos BM25 usam palavras distintas, `k1=1,2` e `b=0,75`. A ordem dos identificadores por SHA-256 desempata as pontuações. Cada vetor de pontuações é selado pelo hash e os 16 primeiros identificadores ficam guardados antes de abrir as associações. O avaliador recompõe os vetores para confirmar o hash e medir a posição recíproca em todo o corpus.

A [reordenação de CoSQA](coir_rerank.py) recebe apenas as 16 primeiras passagens de cada consulta. O MCP usa mMARCO por stdio. O avaliador mede a ordem direta e a fusão RRF com constante 60. O orçamento é de 600 s por consulta, incluindo o custo amortizado do índice. O limite é de 90 s, duas threads, 3 500 MiB e um passo por pedido. Os prefixos têm até 240 tokens nos primeiros 8 000 caracteres. Um controlo em cada 25 consultas verifica português, inglês e CLI. A fase lexical mede o componente. A fase com MCP mede a combinação do avaliador com o servidor. Estes dois ensaios não substituem a avaliação do codificador de código.

A [lista das 137 gravações](ami-audio-files.json) confirmou todos os hashes. O primeiro [validador](archive/ami_mirror_mono.py.txt) recusou uma faixa estéreo antes da inferência. A gravação tem 15 507 542 amostras por canal, duração de 969,22 s e a última palavra alinhada termina aos 969,18 s. O [adaptador de reconhecimento](ami_asr.py) preserva as 136 faixas mono e transforma a estéreo pela média inteira dos dois canais, com soma em 32 bits e arredondamento para baixo. Os 258 640,32 segundos de áudio dão 935 janelas consecutivas de até 300 s.

O orçamento por reunião é de 4 800 s. Cada pedido admite 240 s, 2 600 MiB, três threads e um passo. São três processos com armazenamentos temporários, apenas com Whisper base. O idioma de origem é inglês. As consultas ficam separadas do reconhecimento. O [avaliador](ami_retrieval.py) usa blocos de 30 segundos, atribui cada segmento ao seu ponto médio e recupera os três melhores blocos por BM25. Compara com as intervenções fornecidas usando a mesma divisão temporal. A falta de alinhamento de uma intervenção relevante conta como omissão. O teste usa a mesma população do ensaio com texto fornecido.

A [mesma reordenação](coir_rerank.py) será aplicada sem alteração às 1 261 consultas Ruby de cada variante de CodeSearchNet. São as duas menores partições das seis linguagens em cada variante. A execução mantém a cópia do motor, as revisões e o orçamento de CoSQA, com um armazenamento isolado por servidor. Trata-se de uma extensão descritiva após medir as referências lexicais. Não se afinam parâmetros nem se contam as duas tarefas como origens independentes.

### Q03 · Movimento e replicação NAB

O [manifesto de movimento](tsb-motion-files.json) acrescenta os 59 intervalos elegíveis de três origens, num total de 1 536 202 bytes guardados em Q03 até revisão. O [índice de licenças](https://thedatumorg.github.io/TSB-AD/) indica CC BY 4.0 para [OPPORTUNITY](https://archive.ics.uci.edu/dataset/226/opportunity+activity+recognition) e [Daphnet](https://archive.ics.uci.edu/dataset/245/daphnet+freezing+of+gait), e GPL para o estrato [NAB](https://github.com/numenta/NAB). São 29 séries univariadas de OPPORTUNITY e duas representações de Daphnet com um e nove canais. Ficam de fora as gravações completas de OPPORTUNITY com mais de 32 canais. A avaliação é de deteção de eventos em sinais, sem interpretação clínica. As 28 séries NAB ficam como replicação pela possível sobreposição com Q02.

O [adaptador](tsb_motion.py) reutiliza o avaliador de canais com o mesmo limite de 3 600 segundos por série, audita 700 142 linhas em 705 blocos e deixa os rótulos para depois da selagem. A divisão original mantém-se no relatório. As representações do mesmo sinal podem ser dependentes.

### Alinhamento bilingue complementar à 0.6

O [adaptador de alinhamento](bitext.py) fixa o teste português–inglês do [Tatoeba via MTEB](https://huggingface.co/datasets/mteb/tatoeba-bitext-mining/tree/4f65d2990c55534b6aa84eeb7da78b1f13c97426/test) sob CC BY 2.0 e o devtest do [FLORES via MTEB](https://huggingface.co/datasets/mteb/FloresBitextMining/tree/863ac039b06990daec7190e6af00ea12ec854cfa/data) sob CC BY-SA 4.0. São 1 000 e 1 012 pares únicos respetivamente. A leitura restringe-se às duas línguas. A distribuição das variantes regionais do português e a exposição anterior dos codificadores são desconhecidas. Os dados e as correspondências ficam em `artifacts/benchmarks/bitext` até revisão. A prova é separada de R01 e da reserva final.

Dividir cada corpus em oito blocos consecutivos, permutar as frases em inglês por hash e repetir após retirar um quinto das traduções arredondado para baixo. Uma ligação correta recupera a linha de origem. Uma ligação a partir de uma linha sem tradução é um falso positivo. Registar o conjunto completo de ligações antes de consultar as correspondências no [avaliador](bitext_score.py). Medir F1, precisão, cobertura, recuperação, falsos positivos, ganhos e perdas. As duas passagens partilham exemplos e os blocos de uma mesma origem podem ser dependentes.

Comparar Jaccard recíproco com E5 isolado, MiniLM isolado, média dos cossenos e concordância dos dois codificadores. Para concordância exigir cosseno de 0,5 e distância de 0,02 à segunda opção nos dois sentidos em cada espaço. Fixar por pedido 120 segundos, 3 500 MiB, duas threads e 36 passos. Limitar a 720 segundos cada bloco por método incluindo paridade PT, EN e CLI no primeiro bloco de cada divisão e pista. Contabilizar tempos de análise, carregamentos, passos e picos de memória separadamente. Os fornecedores são disponibilizados em pastas temporárias privadas com referências aos pesos do projeto.

### Q03 · Sinais de longa duração

O [auditor de intervalos](tsb_signals.py) confirma 39 958 455 bytes comprimidos e as somas de controlo das três origens TSB-AD. As fontes originais de PhysioNet, [LTDB](https://physionet.org/content/ltdb/1.0.0/), [MITDB](https://physionet.org/content/mitdb/1.0.0/) e [SVDB](https://physionet.org/content/svdb/1.0.0/), indicam Open Data Commons Attribution License v1.0. Os [14 sinais LTDB](tsb-ltdb-files.json), [21 MITDB](tsb-mitdb-files.json) e [51 SVDB](tsb-svdb-files.json) incluem transformações uni e multivariadas que podem ter origem comum. Avaliação exclusivamente retrospetiva de eventos. Não se fazem inferências sobre pessoas. Os intervalos e as previsões ficam na pasta privada de Q03 até revisão.

O [adaptador de janelas](tsb_batches.py) agrupa até 16 blocos independentes com 1 024 observações ou a fração final e um máximo de 32 768 escalares. Nenhuma cauda tem menos de 32 observações. Cada bloco consome um passo. Mantém-se o limite de um minuto, 1 024 MiB e uma thread por pedido e 3 600 segundos por série, incluindo as comparações PT, EN e CLI sobre o primeiro lote. Custos e latências são observações por pedido. Cada origem tem um selo anterior à leitura dos rótulos. A avaliação usa o mesmo VUS-PR das restantes séries de Q03, na escala original das medições.

A [licença do código Telemanom](https://github.com/khundman/telemanom/blob/master/LICENSE.txt) e a [distribuição da telemetria SMAP e MSL](https://www.kaggle.com/datasets/patrickfleith/nasa-anomaly-detection-dataset-smap-msl) não esclareceram as condições das observações. O catálogo da distribuição atribui os dados aos autores originais. A aquisição destas fontes continua pendente.

### Transferência para educação e cultura

A [EAC Translation Memory](https://joint-research-centre.ec.europa.eu/language-technology-resources/eac-translation-memory_en) é publicada pelo Centro Comum de Investigação da Comissão Europeia. O [aviso de reutilização](https://commission.europa.eu/legal-notice_en) indicado pela Comissão atribui CC BY 4.0 aos conteúdos da União salvo indicação em contrário. Referência dos autores [Steinberger et al., 2014](https://doi.org/10.1007/s10579-014-9277-0). O [adaptador](eac_alignment.py) verifica a revisão pelo hash do ZIP e dos dois TMX. Lê apenas o XML de formulários e referências, sem executar utilitários do arquivo. O ZIP e as previsões ficam na pasta privada de alinhamento do projeto até à revisão.

O ensaio em inglês para português normaliza espaços e exclui unidades com mais de uma tradução portuguesa, passagens com mais de 900 caracteres, frases repetidas depois de normalização e coincidências com Tatoeba ou FLORES na mesma língua. Dos 2 512 formulários, 939 têm tradução única elegível e 962 não têm tradução portuguesa fornecida. Entre 2 642 registos de referência, são 1 883 e 547. A ausência de tradução fornecida é um controlo negativo e não prova ausência de uma paráfrase.

O avaliador permuta as frases por hash e volta a permutar os destinos de cada um dos 34 blocos. Mede ligações exatas depois de selar as escolhas de Jaccard, E5, MiniLM, média de cossenos e concordância com o mesmo limiar do ensaio anterior. Os quatro métodos do MCP usam a opção de recuperação de comprimento, os mesmos limites por pedido e por bloco do ensaio PT/EN e paridade no primeiro bloco de cada divisão. As duas divisões pertencem à mesma origem. Sem ajuste de limiares.

## Transferência de M01 · Português europeu no CORAA

O [repositório dos autores](https://github.com/nilc-nlp/CORAA) remete para a [revisão dos dados de teste](https://huggingface.co/datasets/gabrielrstan/CORAA-v1.1/tree/719c91226a79f5f9a8984145f15f29626eabc29a). Candido Junior et al. indicam [CC BY-NC-ND 4.0 na apresentação do corpus](https://arxiv.org/pdf/2110.15731#page=1). A ficha do espelho não especifica a licença. Os dados destinam-se aqui a investigação local não comercial. Guardar o ZIP de teste, o índice e as previsões apenas em `artifacts/benchmarks/v1/M01`, sob gestão do projeto, para revisão e reprodução. Não distribuir áudio, transcrições ou material adaptado.

O [adaptador](coraa.py) fixa os hashes do índice e do ZIP de 2 421 277 906 bytes. O filtro da divisão oficial de teste considera todos os 326 registos marcados `pt_pt` entre 12 676 entradas. São palestras TEDx. O prefixo do identificador, retirando o sufixo numérico do excerto, distingue 67 gravações aparentes. A independência de oradores e a exposição anterior dos modelos são desconhecidas. Não se juntam a FalAR. A preparação revê apenas metadados para selecionar os membros do ZIP. Os pedidos recebem áudio por referência temporária sem título nem texto.

A comparação usa os pesos Base e Small já disponíveis no projeto, em processos separados com o mesmo limite de duas threads e 3 072 MiB por pedido. O [avaliador](coraa_score.py) pontua as transcrições seladas, incluindo como omissões as palavras de excertos sem resposta. Mede separadamente a correspondência exata de sequências de negações e termos numéricos. Uma proposta conjunta exige que os dois modelos devolvam a mesma sequência não vazia. O léxico pode contar artigos e distingue palavras de algarismos. As duas variantes Whisper partilham a família e não constituem verificação independente de decisões críticas.

A primeira abertura de um excerto CORAA pelo leitor PCM da biblioteca padrão recusou o formato WAV de vírgula flutuante. Não foi escrita nenhuma previsão nessa tentativa. A duração passou a resultar da soma das amostras descodificadas por PyAV à frequência de cada quadro, com entrada local. O [plano atualizado](coraa-plan.json) precede a primeira inferência na divisão de teste.

## Transferência de Q01 · Eletrodomésticos

Luis Candanedo, 2017, [Appliances Energy Prediction](https://doi.org/10.24432/C5VC8G), [UCI, CC BY 4.0](https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction). O [plano](appliances-plan.json) fixa hashes do ZIP e CSV, programação dos casos, avaliador e custos. Guardar o [ZIP](https://archive.ics.uci.edu/static/public/374/appliances+energy+prediction.zip) e resultados individuais no projeto em `artifacts/benchmarks/v1/Q01` para revisão. O [adaptador](appliances.py) lê apenas a coluna de tempo e o consumo de eletrodomésticos. Agrupa três intervalos de dez minutos e multiplica a soma em Wh por 2/1000 para obter a potência média em kW de meia hora.

A série tem 19 735 registos. Calibrar no primeiro período de 28 dias pelo percentil 95. Avaliar todas as 436 janelas completas de seis horas seguintes com sete dias de história e período diário. Sobram duas meias horas e dez minutos. Além dos quatro modos anteriores, a seleção por custo usa uma unidade por falso alarme e 1, 5 ou 20 por excesso omitido. Os candidatos individuais e ablações de fase são controlos de componente. Cada caso tem limite de 300 segundos. Paridade por PT, EN e CLI de 40 em 40 casos desde o primeiro. A fonte e a agregação são distintas da prova Q01.

### MASSIVE 1.0 · classificação complementar

[Amazon Science](https://github.com/alexa/massive) disponibiliza o [arquivo 1.0](https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.0.tar.gz) de 39 500 415 bytes. A licença e o aviso no arquivo identificam Amazon.com Inc. e afiliadas, [SLURP](https://aclanthology.org/2020.emnlp-main.588/) como origem e [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Ficha dos idiomas](https://huggingface.co/datasets/AmazonScience/massive). Cópia T3 de investigação local em `artifacts/benchmarks/v1/massive/original.tar.gz`. Conservar para auditoria e reconstituição. Apenas agregados, parâmetros e identificadores de revisão no repositório.

O [plano complementar](massive-plan.json) fixa hashes, nove alternativas e as divisões oficiais de teste de `pt-PT` e `en-US`. Inclui as 640 frases de alarme, agenda e listas e as 62 de áudio como controlo de recusa em cada língua. O subconjunto cobre os mesmos 702 identificadores, com traduções e adaptações locais. Nenhum idioma constitui repetição independente do outro. O [adaptador](massive.py) fornece a frase e todas as alternativas, sem revelar o cenário. Não executa as ordens das frases. O [avaliador](massive_score.py) distingue a decisão nativa de combinações posteriores. Ensaio separado de R01 e das provas de agentes.

### Q03 · Reconciliação de todo o universo

O [inventário de cobertura](results/q03-coverage.json) reconcilia os 870 ficheiros univariados e 200 multivariados dos índices selados com os sete manifestos de aquisição. O [auditor](tsb_coverage.py) compara nomes e origens com os relatórios, separa as séries por pontuar e conserva a interrupção. As 276 séries adquiridas incluem replicações e sinais correlacionados.

Segundo as [dimensões publicadas pelo TSB-AD](https://thedatumorg.github.io/TSB-AD/), 48 séries multivariadas excedem os 32 canais fixados na prova. São oito OPPORTUNITY com 248 canais, 22 SMD com 38, 16 MSL com 55 e duas SWaT com 59. É uma classificação pelo catálogo, sujeita a confirmação de cada cabeçalho se houver acesso. Não foi feita seleção de canais. Para as 746 restantes, a licença das observações, a proveniência ou as condições de acesso ainda precisam de confirmação. Isto inclui 259 YAHOO e 228 UCR. A [publicação de UCR](https://research.cs.wisc.edu/dbworld/messages/2021-08/1629756974.html) identifica o desafio de origem. A licença de reutilização da adaptação permanece por esclarecer.

### Q06 · Preparação do corte sem acesso a dados reais

O [esquema de origem](https://github.com/TimeCopilot/impermanent/blob/e5111bd7b1b24eb8f24c01b369d230cee6c9e0a4/src/data/gh_archive/transform/core.py) associa cada série ao identificador do repositório e à métrica. O [adaptador de avaliação](activity_cut.py) recebe linhas normalizadas com dia UTC em formato ISO, mantém 512 dias de histórico e separa os sete dias seguintes. Rejeita dias repetidos, datas fora do intervalo, contagens negativas e identificadores incoerentes. As lacunas mantêm-se distintas de contagens nulas. A pontuação agrega primeiro por série e depois por repositório. O erro do pico compara máximos. Só dias de atividade nula contribuem para a métrica de inatividade.

O [ensaio gerado](results/activity-rehearsal.json) usa uma fronteira fictícia a 29 de fevereiro. Das cinco séries históricas, uma contém uma lacuna e quatro passaram por três modos, cada um com `preview`, `analyze`, `ask` PT/EN e CLI. Uma série não tinha toda a semana futura, outra surgiu depois do corte. Três foram comparadas com os controlos de zero, último dia e semana anterior. A leitura dos alvos só ocorreu após conferir o recibo e os hashes. Os [testes](test_activity.py) rejeitam a adulteração anterior à leitura. O compromisso tem de ser guardado separadamente pelo responsável pela prova. O ensaio não prova a data de selagem nem controla o acesso direto do operador aos ficheiros.

Antes de uma execução real continuam necessários o acesso, os termos, o inventário e hashes de todas as partições, a verificação de completude, o leitor da distribuição efetiva e a fixação do primeiro corte UTC disponível. O tratamento de eventuais lacunas reais terá de ser registado antes da inferência. O [programa de ensaio](activity_rehearsal.py) não faz pedidos de rede e não contribui para a contagem de provas externas.

### Ensaio complementar de vídeo e fala

A [aula 1 de 6.0001, Ana Bell, MIT OpenCourseWare, outono de 2016](https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/resources/lecture-1-what-is-computation/) disponibiliza o [vídeo](https://archive.org/download/MIT6.0001F16/MIT6_0001F16_Lecture_01_300k.mp4) e [legendas em inglês](https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/a746f6bc380f5e6d807ffff5f56cd877_nykOeWgQcHM.vtt). Atribuição e [termos CC BY-NC-SA 4.0 do MIT](https://ocw.mit.edu/pages/privacy-and-terms-of-use/). Utilização local de investigação, sem treino nem redistribuição do conteúdo. O original, os excertos e os textos derivados permanecem em `artifacts/benchmarks/v1/ocw`, com gestão T3 do projeto e retenção para auditoria. O vídeo original tem 101 137 401 bytes e 2 585,964 segundos. A aquisição não altera os direitos pendentes de QVHighlights nem MaViLS.

O [manifesto](ocw-packets.json) inclui os hashes de origem, as ferramentas e o comando de divisão. Foram copiados apenas H.264 e AAC, sem a faixa de legendas, capa ou capítulos. O [auditor](ocw_packets.py) conferiu a ordem e os hashes de todos os 77 498 pacotes de vídeo e 121 215 de áudio. Registou separadamente a origem local de cada pista nos 22 excertos. A variação dentro de cada pista ficou abaixo de 10 microssegundos e a diferença entre as origens das duas pistas ficou abaixo de 1 ms.

O [plano](ocw-plan.json) fixa as duas grelhas de amostragem, o reconhecedor com temperatura zero, o OCR inglês e a exclusão do detetor de objetos. O [cliente MCP](ocw.py) alterna a ordem das grelhas, usa um máximo conjunto de 1 200 s por excerto e verifica `ask` PT/EN e CLI nos extremos da aula. As legendas são lidas pelo [avaliador](ocw_score.py) após o fecho das previsões. Os resultados de localização por pistas derivadas das legendas medem o sistema conjunto com o avaliador. Permanecem fora de M03 e M04.

### Inventário de declarações Python

Usaram-se apenas os módulos Python das distribuições Jinja2 3.1.6 e Packaging 26.4 da própria instalação do projeto. Os ficheiros de licença locais de Jinja2 têm três cláusulas BSD. Packaging oferece a escolha entre Apache 2.0 e BSD de duas cláusulas. O [plano](symbols-plan.json) fixa as licenças, metadados, módulos, Ruff e ambiente por SHA-256. Os módulos foram passados como texto, sem executar o código fornecido. As saídas individuais ficam em armazenamento privado. Não houve aquisição externa adicional.

### Inventários críticos · dois consumidores locais

A [primeira prova](wheel-inventory-plan.json) lê apenas metadados ZIP dos 130 wheels presentes no conjunto offline do projeto. Conferiu-se novamente a [lista de versões e hashes](local-cpu312.txt). Não houve extração, execução do conteúdo dos arquivos ou redistribuição. A soma de tamanhos anunciados não mede armazenamento recuperável.

A [segunda prova](airport-plan.json) usa o CSV integral do [OurAirports nesta revisão](https://github.com/davidmegginson/ourairports-data/commit/d1f7235c9ac8b4356cc8626fd2d70604a241a25a). A [página de dados](https://ourairports.com/data/) declara domínio público e ausência de garantia. A referência usa o [dicionário de campos](https://ourairports.com/help/data-dictionary.html) e o leitor Arrow 26.0.1 já instalado no ambiente isolado de investigação. Manter as colunas como texto, incluindo o continente `NA`. O ficheiro tem 12 790 649 bytes e SHA-256 `d8a9cee539e81664fd926483579c010b4d0f861da198e9b13f66f2938a931f89`. O CSV fica no armazenamento local de provas. Uso exclusivo para comparar consultas de inventário.

Os servidores e a CLI foram executados com um diretório de trabalho temporário sem pesos e rede externa indisponível. Só se guardam no projeto resultados agregados e tempos por consulta, sem referências de acesso, identificadores de sessão ou linhas originais. A proteção contra divulgação verifica os marcadores, caminhos e autorizações abrangidos em cada prova.

Uma [segunda prova](intent-examples-plan.json) usa os mesmos ficheiros MASSIVE em cenários distintos. O conjunto de apoio usa apenas exemplos da divisão de treino, sem atualização de pesos. O teste cobre correio, redes sociais, transportes e encomenda de comida. Notícias fica fora das alternativas. Na primeira preparação, a auditoria de rótulos tentou procurar uma instrução de classificação para `embed` e parou antes de processar exemplos ou consultas. O [primeiro plano](archive/intent-examples-initial.json) ficou preservado. A análise revista usa a CLI prevista para verificar os primeiros lotes de vetores.

### Localização de software · correspondência de traduções

O [plano](localization-plan.json) fixa as mensagens em português instaladas pelos pacotes locais gnome-calendar 50.0-1.fc44, dolphin 26.12.0-1.fc44 e coreutils-common 9.10-5.fc44. Os ficheiros públicos vêm de `/usr/share/locale/pt/LC_MESSAGES`. As declarações das licenças de cada pacote foram consultadas na base RPM e os textos locais em `/usr/share/licenses`. O plano conserva as versões, termos declarados e SHA-256 dos catálogos. A prova limita-se a leitura e comparação local. Os três ficheiros auxiliares, as traduções e as previsões individuais ficam no armazenamento privado do projeto, sem publicação ou modificação no anfitrião.

Das 3 320 entradas de catálogo, três eram cabeçalhos. Excluíram-se 110 formas plurais, 144 textos idênticos, uma entrada fora do formato e 187 ambiguidades antes de submeter as mensagens ao MCP. Ficaram 248 pares do Calendário, 480 do Dolphin e 2 147 do Coreutils. A normalização remove os contextos e reduz espaços. Excluíram-se repetições em qualquer língua entre e dentro dos três catálogos. Esta filtragem não garante que as equipas de tradução e os restantes recursos sejam independentes.

A preparação em exemplos sintéticos detetou que a descoberta sem identidade expunha o diretório do armazenamento. O motor foi corrigido e testado antes de fixar a campanha. O ensaio usa uma identidade local e rede externa indisponível. O plano fixa configurações individuais em armazenamentos com apenas o respetivo modelo e duas combinações com ambos. As verificações de marcadores cobrem RPC e stderr do servidor e não demonstram isolamento fora destes canais.

### Manual técnico · propagação de avisos de leitura

O [plano](manual-plan.json) usa The Speex Codec Manual, versão 1.2 Beta 3 de Jean-Marc Valin, de 8 de dezembro de 2007. A página 2 indica GNU Free Documentation License 1.1 ou posterior, sem secções invariáveis ou textos de capa. A cópia instalada pelo pacote speexdsp 1.2.1-10.fc44 tem SHA-256 `7b3c242882ff7da7c71e24ffcc0356a8eb2262d9090867d51959e109f2f819e9`. A preparação com Poppler preservou a ordem das 65 páginas em cinco ficheiros de 13 páginas. Os PDF e conteúdos extraídos permanecem no projeto em armazenamento privado. Esta verificação suplementar incide no contrato de resultados parciais. O manual não tem anotações de referência de reconhecimento matemático.

### Transferência entre aplicações com os dois codificadores na mesma instalação

O [plano principal](cascade-plan.json) fixa as traduções portuguesas de três pacotes já presentes no sistema. As colunas de versão e licença reproduzem os metadados RPM locais. Os ficheiros de entrada e as previsões por mensagem ficam fora de Git.

| Catálogo | Versão | Licença indicada pelo pacote | Entradas | Repetidas da avaliação anterior após os filtros | Elegíveis |
|---|---|---|---:|---:|---:|
| gnome-logs | 50.0-1.fc44 | GPL-3.0-or-later AND CC0-1.0 AND CC-BY-3.0 | 127 | 11 | 93 |
| findutils | 4.10.0-7.fc44 | GPL-3.0-or-later | 194 | 6 | 183 |
| meld | 3.24.1-1.fc44 | GPL-2.0-or-later | 550 | 14 | 454 |

Em `artifacts/benchmarks/v1/cascade/inputs/`, cada par de ficheiros contém o catálogo `NOME.mo` de `/usr/share/locale/pt/LC_MESSAGES/` e os metadados `NOME.rpm.txt` de `rpm -qf --qf '%{NAME} %{VERSION}-%{RELEASE} %{LICENSE}\n' FICHEIRO`. Para excluir mensagens já vistas, o ensaio verifica os três catálogos da [primeira avaliação](localization-plan.json) em `artifacts/benchmarks/v1/localization/inputs/`. Exclui mensagens singulares já observadas em qualquer dos idiomas depois de normalizar os espaços e a caixa. A comparação por texto não deteta todas as paráfrases nem estabelece independência entre tradutores.

Os pesos permanecem nos armazenamentos locais originais. Cada ensaio usa uma pasta de trabalho temporária e referências locais aos pesos. A primeira avaliação da recusa usou apenas quatro pares sintéticos. Revelou que a contagem de carregamentos podia ficar indeterminada quando um pedido era recusado na admissão. A correção e a repetição sintética antecederam o plano principal. Os [controlos de robustez](cascade-controls-plan.json) repetem os sete blocos e preservam os identificadores originais.

Para reproduzir numa cópia de trabalho preparada, validar o plano antes de inferir. Os dois comandos `run` recusam sobrescrever pastas de previsões. Quando já existem previsões seladas, usar apenas a pontuação. O avaliador de efeitos confere a pontuação publicada e os selos de ambas as pistas.

```bash
export PYTHONPATH="$PWD/src" MODEL_POOL_CONSUMER=cascade OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/cascade_trial.py plan | cmp - benchmarks/cascade-plan.json
unshare --map-current-user --net .venv/bin/python benchmarks/cascade_controls.py plan | cmp - benchmarks/cascade-controls-plan.json
unshare --map-current-user --net .venv/bin/python benchmarks/cascade_trial.py run
unshare --map-current-user --net .venv/bin/python benchmarks/cascade_trial.py score
unshare --map-current-user --net .venv/bin/python benchmarks/cascade_controls.py run
unshare --map-current-user --net .venv/bin/python benchmarks/cascade_effect.py
```

O último comando usa o selo da execução publicada em `results/cascade.json`. Para uma nova execução, guardar a saída de `score` nesse caminho apenas na nova cópia de trabalho. Os tempos e os selos das previsões dependem da execução.

### Atribuição global EN → PT

Os sete lotes de desenvolvimento são os mesmos do ensaio de segunda opinião. [A captura](assignment_dev.py) exige o motor da experiência anterior e confere cada previsão e cada contagem antes de guardar as duas matrizes privadas. A cópia local de código dessa instalação fica em `artifacts/benchmarks/offline-full-3cat3rok/source`. O [estudo de limiares](assignment_calibrate.py) usa o recibo em `artifacts/benchmarks/v1/assignment-dev/seal`. O [plano novo](assignment-plan.json) fixa as revisões e as somas de verificação dos programas e do estudo anterior.

Usei três catálogos PT do sistema já instalado. Cada ficheiro `/usr/share/locale/pt/LC_MESSAGES/NOME.mo` foi copiado para `artifacts/benchmarks/v1/assignment/inputs/`, com o resultado de `rpm -qf --qf '%{NAME} %{VERSION}-%{RELEASE} %{LICENSE}\\n' FICHEIRO` em `NOME.rpm.txt`. Os pacotes foram GNOME Contacts 50.0-1.fc44, Diffutils 3.12-5.fc44 e Konsole 26.12.0-1.fc44. As declarações RPM completas constam do plano. Os textos ficam locais. Excluí correspondências exatas sem distinção de maiúsculas com os seis catálogos anteriores, incluindo qualquer dos dois lados de cada par admissível antes da deduplicação.

Usar uma cópia com as entradas verificadas e sem saídas anteriores para uma nova execução. A ação `score` lê as previsões locais seladas. A auditoria posterior requer o relatório da mesma execução em `results/assignment.json`.

```sh
export PYTHONPATH="$PWD/src" MODEL_POOL_CONSUMER=cascade OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
.venv/bin/python benchmarks/assignment_calibrate.py | cmp - benchmarks/results/assignment-calibration.json
unshare --map-current-user --net .venv/bin/python benchmarks/assignment_trial.py plan | cmp - benchmarks/assignment-plan.json
unshare --map-current-user --net .venv/bin/python benchmarks/assignment_trial.py run
unshare --map-current-user --net .venv/bin/python benchmarks/assignment_trial.py score
unshare --map-current-user --net .venv/bin/python benchmarks/assignment_effect.py
```

### Consumidor de planeamento de arquivo

O [plano](archive-budget-plan.json) reutiliza apenas os ficheiros locais já inventariados em [FalAR](falar-inputs.json), [AMI](ami-audio-files.json) e [MIT OCW](ocw-packets.json). Aplicam-se as condições registadas acima para cada origem. O consumidor lê os ficheiros, testa a revogação das autorizações e transmite ao otimizador apenas números. A experiência não materializa a seleção. As previsões e os recibos ficam em `artifacts/benchmarks/v1/archive-budget/`. Os identificadores de CPU correspondem a esta estação e fazem parte do registo de hardware. Houve sobreposição temporal com parte da prova de alinhamento. As latências são observações locais sob carga.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=media-pack OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
nice -n 15 taskset -c 20,21 unshare --map-current-user --net .venv/bin/python benchmarks/archive_budget.py plan | cmp - benchmarks/archive-budget-plan.json
nice -n 15 taskset -c 20,21 unshare --map-current-user --net .venv/bin/python benchmarks/archive_budget.py run
nice -n 15 taskset -c 20,21 unshare --map-current-user --net .venv/bin/python benchmarks/archive_budget.py score
```

### Alertas de capacidade em duas origens novas

O [plano suplementar](energy-transfer-plan.json) fixa as fontes, os hashes dos arquivos e CSV, os avaliadores, o ambiente, o hardware, as políticas e a divisão. O protocolo de Q01 permanece intacto. A aquisição foi administrativa, diretamente dos endereços públicos do repositório UCI e sem credenciais, antes de iniciar os clientes isolados.

| Conjunto e crédito | Licença | Conversão horária |
|---|---|---|
| A. Salam e A. El Hibaoui, [Power Consumption of Tetouan City](https://doi.org/10.24432/C5B034), 2018, UCI | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Média de seis observações sucessivas de cada zona. As três zonas ficam na mesma origem |
| Sathishkumar V E, C. Shin e Y. Cho, [Steel Industry Energy Consumption](https://doi.org/10.24432/C52G8C), 2021, UCI | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Soma de quatro intervalos de 15 minutos em kWh. A última observação do dia traz a data desse dia com hora 00h00 e NSM zero |

Conferiram-se as 52 416 datas de 2017, de 1 de janeiro a 30 de dezembro, e as 35 040 datas e contagens de segundos de 2018. Os dados horários preservam a ordem do ficheiro. Não se utilizaram colunas meteorológicas, classificações de carga ou indicadores de calendário para inferência. O [adaptador](energy_transfer.py) lê os ZIP sem extrair ficheiros arbitrários. Os originais ficam em `artifacts/benchmarks/v1/Q01/transfer/{849,851}.zip`, sob controlo do projeto. O diretório de previsões é exclusivo por execução. Conservar os originais, o recibo e as previsões locais para reprodução desta avaliação. A reversão consiste em voltar ao modo habitual. Nenhum dado entra na instalação de modelos.

Para repetir, usar uma cópia com os dois originais verificados, ambiente fixado e sem previsões anteriores. A pontuação consulta as observações futuras apenas após a selagem. A auditoria usa o resultado correspondente em `benchmarks/results/energy-transfer.json`. A medição local inclui carga concorrente e quatro clientes em processos separados com uma thread por pedido.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=energy-transfer OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/energy_transfer.py plan | cmp - benchmarks/energy-transfer-plan.json
unshare --map-current-user --net .venv/bin/python benchmarks/energy_transfer.py run
unshare --map-current-user --net .venv/bin/python benchmarks/energy_score.py
unshare --map-current-user --net .venv/bin/python benchmarks/energy_audit.py
unshare --map-current-user --net .venv/bin/python benchmarks/energy_conflicts.py
```

O plano original recusa um motor com outra impressão digital. A reprodução integral da primeira prova requer o código dessa execução, preservado no ambiente local de instalação e no respetivo pacote. Para o diagnóstico posterior com o motor que já inclui o seletor Brier, usar as mesmas variáveis e o arquivo selado da primeira execução. Executar `unshare --map-current-user --net .venv/bin/python benchmarks/energy_stability.py`. O diagnóstico confere os hashes dos dados e das previsões originais, sem voltar a escrever nesse arquivo.

### Conferência de relatórios de alertas

O [consumidor de conferência](report_audit.py) lê os agregados da [primeira prova](results/energy-transfer.json). Preservar a ordem e os identificadores das séries. Os dados horários e os modelos ficam fora do consumidor. O [plano](report-audit-plan.json) fixa as operações, as verificações e os limites. O cliente só transmite ao motor os quatro totais e a matriz de equações. A segunda operação recebe as contagens reconstruídas sob a forma de uma sequência binária. Não há instruções de domínio no núcleo. Os intervalos têm pressupostos de independência e probabilidade constante que as séries temporais não demonstram. Servem para conferir o cálculo.

Usar um diretório de trabalho local vazio, sem modelos e sem acessos a ficheiros, dentro do projeto. Executar na versão do código correspondente ao plano. Os registos de transporte ficam no armazenamento de diagnóstico do projeto.

```sh
P="$PWD/artifacts/benchmarks/v1/report-audit"
mkdir -p "$P/empty"
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=report-audit MODEL_POOL_HOME="$P/empty" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/report_audit.py plan | cmp - benchmarks/report-audit-plan.json
unshare --map-current-user --net .venv/bin/python benchmarks/report_audit.py run
```

### Custo das ligações EN → PT em catálogos novos

O [plano](link-cost-plan.json) inclui as licenças declaradas nos pacotes locais GNOME Calculator 50.0-1.fc44, GNU tar 1.35-9.fc44 e Ark 26.12.0-1.fc44. Os ficheiros públicos instalados foram copiados como na prova de atribuição, agora para `artifacts/benchmarks/v1/link-cost/inputs/`. Os textos não são publicados. As nove aplicações anteriores só servem para identificar mensagens já vistas. O filtro compara texto normalizado em ambos os lados, sem distinção entre maiúsculas e minúsculas. Uma tradução equivalente com redação diferente pode escapar a este filtro.

O [adaptador](link_cost_trial.py) reutiliza o cliente e a divisão em blocos da atribuição global. A relação de custos 10 para 1 é uma hipótese de avaliação, sem efeito nos modelos ou no encaminhamento normal. A retirada de alvos afeta os índices divisíveis por cinco a partir de zero em cada bloco. A avaliação completa e a perturbação usam a mesma aplicação. O limite temporal por caso inclui as duas medições do bloco, os sete métodos, os controlos e a conferência. Outra carga local pode alterar as durações. Os pesos permanecem nos dois armazenamentos já preparados. O cliente vê a combinação temporariamente num diretório privado, sem acesso à rede externa.

A reprodução exige uma cópia com os ficheiros de entrada fixados e sem o diretório de previsões anterior. A pontuação só é calculada com todas as previsões seladas. Guardar o resultado de `score` em `benchmarks/results/link-cost.json` na cópia de reprodução antes da auditoria.

```sh
export PYTHONPATH="$PWD/src" MODEL_POOL_CONSUMER=cascade OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/link_cost_trial.py plan | cmp - benchmarks/link-cost-plan.json
unshare --map-current-user --net .venv/bin/python benchmarks/link_cost_trial.py run
unshare --map-current-user --net .venv/bin/python benchmarks/link_cost_trial.py score
unshare --map-current-user --net .venv/bin/python benchmarks/link_cost_audit.py
```

### Descritores da instalação offline

O [plano](manifest-audit-plan.json) usa os mesmos 130 ficheiros wheel e a instalação local de Python 3.12 já conferida na regressão de Brier. O [consumidor](manifest_audit.py) lê apenas os descritores WHEEL de topo, sem importar os pacotes. Os 12 descritores internos de dependências incorporadas ficam de fora. As alterações de uma etiqueta são feitas em memória. A tabela temporária de resultados usa uma autorização revogável. O relatório conserva contagens, durações e hashes.

Na cópia original do motor, definir `BUNDLE` para o conjunto fixado por `local-cpu312.txt` e `SITE` para o diretório de pacotes da instalação offline. Para os dois ensaios seguintes, usar também a cópia correspondente ao respetivo hash de motor. Os relatórios de desenvolvimento usam a compilação com Brier e o segundo ensaio de faturas usa a compilação com moeda explícita.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=manifest-audit OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/manifest-audit/empty"
unshare --map-current-user --net .venv/bin/python benchmarks/manifest_audit.py plan "$BUNDLE" "$SITE" | cmp - benchmarks/manifest-audit-plan.json
unshare --map-current-user --net .venv/bin/python benchmarks/manifest_audit.py run "$BUNDLE" "$SITE"
```

### Exemplos de faturação em duas sintaxes

A [versão validation-1.3.17](https://github.com/ConnectingEurope/eInvoicing-EN16931/releases/tag/validation-1.3.17) de ConnectingEurope fornece [exemplos UBL e CII](https://github.com/ConnectingEurope/eInvoicing-EN16931/tree/d0dea7300c2ad60d50af4a4f31e122fdbf7c0ed3) sob EUPL-1.2. Conservar o [ZIP da revisão](https://codeload.github.com/ConnectingEurope/eInvoicing-EN16931/zip/d0dea7300c2ad60d50af4a4f31e122fdbf7c0ed3) localmente em `artifacts/benchmarks/v1/invoice/examples.zip` até à revisão da prova. Reversão por desativação desta pasta T3. Conferir o SHA-256 `8959abf8e6b09aa026c41e1a800569babb3c46b02b533e7beb48d0efe84721d3`. O [cliente](invoice_trial.py) lê os XML de exemplos diretamente do ZIP com `defusedxml` e DTD proibida. Exclui uma nota de crédito, ignora identidades e anexos e não executa transformações incluídas no arquivo.

O cliente envia só os valores monetários identificados em texto PT e EN. A primeira execução tem [plano próprio](invoice-plan.json). Conservar o [resultado inicial](results/invoice.json) para o [ensaio emparelhado](invoice_currency.py), que verifica o seu hash e só admite mudança de motor. Na segunda execução usar o código com `invoice_currency` e substituir `invoice_trial.py` por `invoice_currency.py` e `invoice-plan.json` por `invoice-currency-plan.json`.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=invoice-trial OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/invoice-trial/empty"
unshare --map-current-user --net .venv/bin/python benchmarks/invoice_trial.py plan | cmp - benchmarks/invoice-plan.json
unshare --map-current-user --net .venv/bin/python benchmarks/invoice_trial.py run
```

A cópia candidata usada para as faturas com moeda e para a pesquisa de funções continha apenas o pacote Python. Na raiz local, `src/model_pool_mcp.egg-info` e a distribuição instalada na `.venv` registam o mesmo pacote duas vezes. A presença dos dois registos altera a impressão digital do ambiente. Para reproduzir os três planos da candidata, usar uma pasta de importação privada que expõe só o código do pacote. A sequência seguinte reproduziu os três hashes após a integração. Preservar os metadados originais.

```sh
IMPORTS="$PWD/artifacts/benchmarks/v1/invoice/verified-src"
mkdir -p "$IMPORTS"
test -L "$IMPORTS/model_pool_mcp" || ln -s "$PWD/src/model_pool_mcp" "$IMPORTS/model_pool_mcp"
test "$(readlink -f "$IMPORTS/model_pool_mcp")" = "$PWD/src/model_pool_mcp"
export PYTHONPATH="$IMPORTS:benchmarks"
unshare --map-current-user --net .venv/bin/python benchmarks/invoice_currency.py plan | cmp - benchmarks/invoice-currency-plan.json
unshare --map-current-user --net .venv/bin/python benchmarks/invoice_currency.py run
```

### Pesquisa visual nos originais de M02

O [plano](image-index-plan.json) reutiliza os arquivos e as atribuições de [COCO 2017](#m02--coco-2017). Entre 857 JPEG distintos com licença 4, [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/), seleciona os primeiros 256 por SHA-256 dos bytes originais. Cada consulta exclui a própria fotografia. Um ensaio preliminar conferiu a paridade no primeiro caso. O [consumidor](image_index.py) alterna a ordem dos dois modelos e revoga a referência a cada imagem. Os vetores, os rótulos, os registos e o selo ficam em armazenamento de investigação local, sem distribuição. O [avaliador](image_index_score.py) consulta as classes de referência depois da selagem.

A primeira execução parou na verificação de recursos do índice 32 após guardar 32 pares. A causa exata desse caso ficou desconhecida. O [plano da retoma](image-index-resume.json) fixa os 32 hashes e o registo da interrupção. O [adaptador de retoma](image_index_resume.py) conta o caso interrompido como falha em ambos os métodos, mantém a duração em falta e começa em 33. Aceita uma contagem de modelos desconhecida apenas perante recusa sem resultado nem geração. Continua a exigir uma carga e proveniência nos sucessos. Reserva 80 segundos do limite por caso para o primeiro segmento. O segundo segmento teve uma recusa observada por ausência de deteções.

Para verificar a execução preservada, usar a pasta original de M02 com `index-plan.json`, `index-run.log` e `image-index/seal`. O comando verifica o registo e os hashes antes de calcular a pontuação. Os tempos da nova avaliação podem variar. Uma nova recolha exige outro diretório e um protocolo próprio para a interrupção.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=image-index MODEL_POOL_HOME="$PWD/artifacts/store"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/image_index_resume.py score
```

### Pesquisa de funções a partir da documentação

O [consumidor](api_search.py) lê estaticamente as distribuições Jinja2 3.1.6 e Packaging 26.4 do [inventário de símbolos](symbols-plan.json) no ambiente local de Python 3.12. Mantém os hashes dos módulos e das licenças BSD-3-Clause e Apache-2.0 ou BSD-2-Clause, respetivamente. A seleção de funções é de desenvolvimento. O código é lido como texto e analisado por árvore sintática. O programa não importa nem executa as funções candidatas. O relatório retém posições, resultados booleanos, recursos e hashes, sem excertos de código.

O [plano](api-search-plan.json) requer o perfil normal de pesos e a compilação com a opção de moeda. Um ensaio sintético verificou previamente o contrato de cada chamada. O cliente real compara E5, Jina, mMARCO e a pesquisa cooperativa. Verifica a exclusão por modelo e a possibilidade de usar apenas a via lexical perante a exclusão de E5. Cada bloco tem 360 segundos, com 45 segundos, 3 500 MiB e uma linha de execução por pedido.

```sh
export PYTHONPATH="$PWD/artifacts/benchmarks/v1/invoice/verified-src:benchmarks" MODEL_POOL_CONSUMER=api-search MODEL_POOL_HOME="$PWD/artifacts/store"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/api_search.py plan | cmp - benchmarks/api-search-plan.json
unshare --map-current-user --net .venv/bin/python benchmarks/api_search.py run
```

O [diagnóstico de categorias](api_categories.py) mantém o mesmo ambiente e confere o hash do resultado de pesquisa já publicado. O [segundo plano](api-categories-plan.json) inverte a ordem dos rótulos e usa como exemplos as descrições do outro bloco. Reproduzir com o mesmo ambiente e os comandos seguintes.

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/api_categories.py plan | cmp - benchmarks/api-categories-plan.json
unshare --map-current-user --net .venv/bin/python benchmarks/api_categories.py run
```

### Alinhamento por custo de erro

O [plano fixado](adaptive-plan.json) identifica os catálogos de português de GNOME Clocks 50.0, GNU grep 3.12 e KDialog 26.12.0, os pacotes, as licenças declaradas pelos RPM e os hashes. Foram usadas cópias locais de `/usr/share/locale/pt/LC_MESSAGES/<nome>.mo` em `artifacts/benchmarks/v1/adaptive/inputs`, acompanhadas por `<nome>.rpm.txt` com nome, versão, release e licença obtidos por `rpm -qf`. O projeto mantém os dados, ficheiros de trabalho e previsões originais no armazenamento interno de investigação T3 para reprodução. Os relatórios públicos contêm apenas agregados. A reversão consiste em deixar de optar pelo modo experimental. Nenhum modelo foi instalado no perfil normal.

A [calibração](alignment_calibration.py) exige as previsões seladas de `assignment` e `link-cost`. A inventariação verifica os catálogos anteriores antes de excluir mensagens repetidas. O cliente abre dois modelos locais no armazenamento temporário de cada aplicação. E5 vem do perfil normal e MiniLM do diretório de investigação autorizado. Não há aquisição durante o ensaio.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=cascade
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/alignment_calibration.py | cmp - src/model_pool_mcp/alignment_profile.json
unshare --map-current-user --net .venv/bin/python benchmarks/adaptive_trial.py plan | cmp - benchmarks/adaptive-plan.json
```

Para uma recolha nova usar uma cópia com as mesmas entradas, `predictions` vazio e o ambiente fixado. Cada comando cria um subdiretório exclusivo e recusa sobrescrever medições. Na execução original, os três comandos correram em simultâneo. O orçamento inclui as duas vistas, controlos, paridade e pontuação. A duração observada depende da carga concorrente.

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/adaptive_trial.py run gnome-clocks
unshare --map-current-user --net .venv/bin/python benchmarks/adaptive_trial.py run grep
unshare --map-current-user --net .venv/bin/python benchmarks/adaptive_trial.py run kdialog
```

Com as previsões originais, usar diretamente a pontuação e a auditoria. O primeiro comando recalcula tempos de avaliação e verifica os três selos. O segundo compara os pares completos com o relatório arquivado e reconstrói as escolhas a partir das outras variantes, sem inferência.

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/adaptive_trial.py score
unshare --map-current-user --net .venv/bin/python benchmarks/adaptive_audit.py | cmp - benchmarks/results/adaptive-audit.json
```

### Pressão variável de dois consumidores

O [plano](variable-queue-plan.json) fixa as três ligações e a ordem das quatro condições. A prova [variable_queue.py](variable_queue.py) usa o E5 local e mensagens sintéticas. Cria um armazenamento privado com o único modelo, partilhado pelos três servidores dentro de cada condição. Os clientes validam as seis combinações de ligação e tamanho de pedido antes da carga concorrente. Só se conservam hashes de ambiente, tempos, contagens e máximos de memória. As comparações de vetores e a pesquisa dos marcadores privados ocorrem durante o ensaio. A carga externa do anfitrião não foi isolada.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_HOME="$PWD/artifacts/store"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/variable_queue.py plan | cmp - benchmarks/variable-queue-plan.json
unshare --map-current-user --net .venv/bin/python benchmarks/variable_queue.py run
```

### Traduções ausentes com listas de igual tamanho

O [plano](distractors-plan.json) identifica GNOME Connections 50.0, GNU gettext-runtime 0.26 e KEditBookmarks 26.12.0. Foram usados os mesmos procedimentos de cópia dos ficheiros `.mo` de português, registo de versões e licenças RPM e retenção privada T3 em `artifacts/benchmarks/v1/distractors/inputs`. O [adaptador](distractors_trial.py) verifica a exclusão de textos de quinze aplicações anteriores. Reutiliza os modelos de investigação com o mesmo perfil de preço dez e a calibração imutável. O diretório `predictions` começa vazio numa nova recolha. O ensaio original executou um processo por aplicação em paralelo, com isolamento de rede.

A etiqueta interna `complete` identifica a vista principal de listas de igual tamanho. Há traduções em falta nas duas vistas. A primeira contém ainda traduções reservadas sem mensagem de origem correspondente. A etiqueta `missing` identifica a vista de diagnóstico após retirar apenas esses candidatos. O avaliador calcula a verdade pela interseção dos identificadores. Os identificadores e a correspondência correta não são enviados ao servidor.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=cascade
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/distractors_trial.py plan | cmp - benchmarks/distractors-plan.json
unshare --map-current-user --net .venv/bin/python benchmarks/distractors_trial.py run gnome-connections
unshare --map-current-user --net .venv/bin/python benchmarks/distractors_trial.py run gettext-runtime
unshare --map-current-user --net .venv/bin/python benchmarks/distractors_trial.py run keditbookmarks
```

Com as previsões já seladas, passar diretamente aos dois comandos seguintes. A auditoria compara as transições por origem e verifica as decisões adaptativas usando os outros quatro métodos necessários à reconstrução.

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/distractors_trial.py score
unshare --map-current-user --net .venv/bin/python benchmarks/distractors_audit.py | cmp - benchmarks/results/distractors-audit.json
```

### Alinhamento com sobreposição parcial ou nula

O [plano inicial](overlap-plan.json) fixa as traduções portuguesas locais de GNOME Bluetooth 47.2, GNU sed 4.9 e KConfigWidgets 6.33.0. As versões RPM, licenças declaradas, hashes e exclusões por origem constam do plano. As cópias dos catálogos ficaram em `artifacts/benchmarks/v1/overlap/inputs`. O [adaptador](overlap_trial.py) elimina coincidências em qualquer idioma com dezoito catálogos anteriores e cria duas vistas por aplicação. Reutiliza só os dois codificadores já instalados no projeto. O modelo por defeito continua a ser E5.

**Interrupção da primeira execução.** A sessão terminou antes de qualquer uma das três aplicações fechar as previsões. Ficaram 13, 11 e 14 ficheiros, respetivamente. Os três processos já tinham terminado e a identificação do equipamento mudou. Conservámos os ficheiros sem pontuação em `predictions`. O [plano de repetição](overlap-restart-plan.json) fixa os seus hashes agregados e a nova identificação. O [verificador da repetição](overlap_restart.py) compara com o original, permite apenas a diferença de equipamento e impede a repetição se alguma das aplicações já tiver fechado as previsões originais. A execução recomeçou integralmente na pasta `restart`, sem combinar resultados ou tempos das duas sessões. O custo da tentativa interrompida ficou incompleto.

O projeto conserva as matrizes e previsões locais em T3. Para repetir a verificação com as fontes desta execução, é preciso manter as entradas, os modelos fixados, os ficheiros interrompidos e os recibos locais. A impressão digital inclui CPU, RAM e afinidade. A primeira verificação abaixo pode detetar uma mudança do equipamento. A auditoria dos pares funciona com os recibos, sem nova inferência.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=cascade
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/overlap_restart.py plan | cmp - benchmarks/overlap-restart-plan.json
unshare --map-current-user --net .venv/bin/python benchmarks/overlap_restart.py score
unshare --map-current-user --net .venv/bin/python benchmarks/overlap_audit.py | cmp - benchmarks/results/overlap-audit.json
unshare --map-current-user --net .venv/bin/python benchmarks/guard_replay.py | cmp - benchmarks/results/guard-replay.json
```

A recolha usou um processo por aplicação em paralelo, com os mesmos prefixos de isolamento e `benchmarks/overlap_restart.py run` seguido de `gnome-bluetooth-3.0`, `sed` ou `kconfigwidgets6`. Cada processo cria a sua pasta uma única vez. A pontuação só é possível depois dos três recibos. O tempo de pontuação volta a ser medido em cada execução. O ficheiro agregado conserva apenas contagens, custos e referências por hash.

A [captura de desenvolvimento](abstention_dev.py) usou a instalação anterior à alteração do alinhamento e confirmou as ligações, etapas e conflitos contra os recibos anteriores. Os dados privados T3 em `artifacts/benchmarks/v1/abstention-dev` e `assignment-dev` contêm posições de referência e semelhanças dos modelos. Os relatórios públicos [de exploração](results/abstention-dev.json) e [de repetição](results/guard-replay.json) conservam os hashes das fontes e separam as duas versões do motor.

### Procura de bicicletas e interrupções de serviço

O [plano suplementar](mobility-plan.json) identifica dois conjuntos públicos de investigação com [licença CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) declarada nas páginas da UCI. O projeto conserva os arquivos sem alterações em `artifacts/benchmarks/v1/mobility`, armazenamento interno T3. Os ficheiros e previsões por caso ficam privados. Só são publicados agregados e hashes. Não há aquisição de modelos.

| Origem e atribuição | Arquivo local | Dados usados e adaptações |
|---|---|---|
| H. Fanaee-T, 2013. [Bike Sharing](https://archive.ics.uci.edu/dataset/275/bike+sharing+dataset), [DOI](https://doi.org/10.24432/C5W894). UCI | `capital.zip` · 279 992 bytes | Washington, 731 totais diários de 2011 e 2012. A auditoria posterior compara os totais com a soma dos registos horários disponíveis |
| S. Easwaramoorthy, 2020. [Seoul Bike Sharing Demand](https://archive.ics.uci.edu/dataset/560/seoul+bike+sharing+demand), [DOI](https://doi.org/10.24432/C5F62R). UCI | `seoul.zip` · 604 298 bytes | Seul, 8 760 observações horárias de dezembro de 2017 a novembro de 2018. Soma de 24 horas consecutivas por dia para previsão. Na deteção retrospetiva o avaliador compara os alertas horários com a coluna de funcionamento |

O [adaptador](mobility.py) verifica os SHA-256 dos arquivos e dos CSV, as datas, a ordem e as contagens. Sem divisão oficial, as duas cidades entram por inteiro em avaliação, cada uma como uma origem. Os primeiros 84 dias fixam a capacidade simulada e fornecem o primeiro histórico. O serviço de deteção só recebe a coluna de contagens. As tarefas de Seul partilham a fonte e não representam origens independentes. Estas provas suplementares não alteram o caderno v1 nem a cobertura de Q01, Q03 ou Q04.

O plano, os métodos e o [avaliador](mobility_score.py) ficaram fixados antes da primeira execução real. A recolha usou três processos concorrentes, um por tarefa, com `benchmarks/mobility.py run` seguido de `capital`, `seoul` ou `closures`. Cada processo cria a sua pasta uma vez. Com a recolha preservada, usar a partir da raiz os seguintes comandos. Os tempos de pontuação variam. O penúltimo comando reconstrói as contagens de forma independente a partir das previsões seladas. O último repete a análise posterior de limites móveis nos componentes do motor, sem novos pedidos ao MCP.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=mobility
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/mobility.py plan | cmp - benchmarks/mobility-plan.json
unshare --map-current-user --net .venv/bin/python benchmarks/mobility_score.py
unshare --map-current-user --net .venv/bin/python benchmarks/mobility_audit.py | cmp - benchmarks/results/mobility-audit.json
unshare --map-current-user --net .venv/bin/python benchmarks/mobility_sensitivity.py | cmp - benchmarks/results/mobility-sensitivity.json
```

A avaliação de interrupções reutiliza o cálculo VUS-PR fixado para Q03 e exige o respetivo ficheiro local validado por hash. O estado de funcionamento identifica um tipo específico de interrupção. Não anota todas as variações anómalas da procura nem indica a causa de uma quebra. Para a prova Q03 continuam pendentes os direitos das fontes sem licença explícita no [inventário TSB-AD](https://thedatumorg.github.io/TSB-AD/). A licença publicada para o software [Telemanom](https://github.com/khundman/telemanom) não esclarece por si só o âmbito aplicável à adaptação da telemetria.

Para reproduzir a [avaliação posterior das bandas](qualification-060.md#cobertura-de-um-dia-e-de-uma-semana-inteira), usar o mesmo ambiente acima com os dois arquivos locais e as previsões seladas. A saída só contém agregados.

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/mobility_bands.py | cmp - benchmarks/results/mobility-bands.json
```


### Boletim de eletricidade em PDF e CSV

**Fonte.** U.S. Energy Information Administration, *Monthly Energy Review*, 24 de novembro de 2026. A [página de dados](https://www.eia.gov/totalenergy/data/monthly/) liga a [secção 7](https://www.eia.gov/totalenergy/data/monthly/pdf/sec7.pdf) a vinte tabelas CSV. O [aviso de reutilização](https://www.eia.gov/about/copyrights_reuse.php) permite usar os dados da EIA com atribuição. O relatório do projeto inclui métricas e referências. Imagens, documentos, texto extraído, ficheiros de trabalho e registos ficam apenas no armazenamento interno do projeto em `artifacts/benchmarks/v1/eia`. Conservar os originais e os selos até à revisão da campanha. As ligações da EIA apontam para publicações que mudam. Validar sempre os 22 hashes do [plano](bulletin-plan.json) e não substituir esta edição pela publicação corrente.

**Separação.** O índice público indica os identificadores das tabelas. Durante a preparação consultámos as unidades, o número e a ordem das colunas e a disponibilidade temporal. Usámos apenas a tabela 7.1 para desenvolver o leitor de linhas e confirmar o transporte. Nessa prova de desenvolvimento o OCR de uma imagem devolveu texto por página e foi necessário adaptar o leitor da resposta. O [cliente](bulletin.py) não envia ao servidor os CSV, os números de página pretendidos ou as respostas. O [avaliador](bulletin_score.py) extrai candidatos de todas as páginas, calcula o hash das previsões e só depois usa os campos de valor das tabelas de avaliação. A fonte e o editor são comuns. O desenvolvimento e a avaliação partilham a edição e o formato. Esta é uma prova adicional sem efeito na reserva C01 ou no denominador das 27 provas.

**Reprodução.** O ensaio usou o motor do [recibo anterior](results/delivery-alerts.json) com os pesos locais. A mesma instalação e o ambiente registado são necessários para repetir `bulletin.py plan` e, numa cópia sem a pasta `sealed`, `bulletin.py run`. O plano impede repetir a recolha com um motor diferente. Com a recolha selada, os comandos seguintes reproduzem as medições sem executar o motor. O tempo de pontuação em `total_seconds` varia.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=bulletin
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/bulletin_score.py
unshare --map-current-user --net .venv/bin/python benchmarks/bulletin_audit.py | cmp - benchmarks/results/bulletin-audit.json
```

O [diagnóstico de truncagem](extraction_cutoff.py) gera dois DOCX de teste com duas ocorrências conhecidas. Para preparar apenas em diretório novo executar `unshare --map-current-user --net .venv/bin/python -c 'from extraction_cutoff import prepare; prepare()'` no mesmo ambiente. Reutilizar os mesmos dois ficheiros entre versões, porque os metadados ZIP podem variar. A primeira tentativa com 4 096 MiB foi recusada pelo orçamento de memória antes da inferência. Os ensaios comparáveis [anterior](results/cut-baseline.json) e [corrigido](results/cut-fixed.json) usaram 8 192 MiB, uma thread, três passos e 90 s por pedido. Repetir com `unshare --map-current-user --net .venv/bin/python benchmarks/extraction_cutoff.py`.


O [segundo programa](office_cutoff.py) cria os exemplos de folha de cálculo e apresentação. O [verificador](office_audit.py) compara os seis ficheiros com os hashes da recolha e reconta o marcador nos membros XML dos arquivos ZIP gerados. O ensaio registou os hashes dos recibos de entrega, da versão do motor e dos utilitários. Os dois formatos correram em paralelo, com os mesmos limites por pedido do DOCX e 600 s por formato e versão. A verificação a partir dos agregados funciona sem os ficheiros locais.

```sh
PYTHONPATH="$PWD/src:benchmarks" .venv/bin/python benchmarks/office_audit.py --check
```

Para uma recontagem completa na estação, executar com o ambiente acima `unshare --map-current-user --net .venv/bin/python benchmarks/office_audit.py | cmp - benchmarks/results/office-cutoff.json`. Para criar uma nova experiência numa cópia de trabalho, `office_cutoff.py prepare` exige uma pasta de exemplos nova. Usar `office_cutoff.py xlsx baseline`, `office_cutoff.py pptx baseline` com as fontes do pacote anterior e o mesmo par com `fixed` nas fontes corrigidas. Guardar as saídas em `artifacts/benchmarks/v1/eia/office/FORMATO-VERSAO.json`. O controlo exige a mesma instalação e os modelos originais. A execução não instala pacotes nem ativa integrações.


## Boletins do BEA e leitura de tabelas numeradas

O arquivo público do BLS devolveu HTTP 403 nos pedidos de HTML e PDF de `empsit_01102025` e `cpi_01152025`. Não houve recolha desses conteúdos. Para verificar a transferência da regra experimental da EIA usámos o U.S. Bureau of Economic Analysis, de acordo com as suas [condições de reprodução](https://www.bea.gov/help/faq/145). Consultar o [primeiro plano](yearbook-plan.json) e o [segundo plano](yearbook-transfer-plan.json) para URLs, hashes e versões. São edições históricas, inadequadas para consultar estimativas atualizadas.

| Identificador local | Edição e ficheiros públicos |
|---|---|
| `gdp` | [30 de janeiro de 2025](https://www.bea.gov/news/2025/gross-domestic-product-4th-quarter-and-year-2024-advance-estimate) · [PDF](https://www.bea.gov/sites/default/files/2025-01/gdp4q24-adv.pdf) · [XLSX](https://www.bea.gov/sites/default/files/2025-01/gdp4q24-adv.xlsx) |
| `income` | [27 de junho de 2025](https://www.bea.gov/news/2025/personal-income-and-outlays-may-2025) · [PDF](https://www.bea.gov/sites/default/files/2025-06/pi0525.pdf) · [XLSX](https://www.bea.gov/sites/default/files/2025-06/pi0525.xlsx) |
| `prior` | [28 de julho de 2023](https://www.bea.gov/news/2023/personal-income-and-outlays-june-2023) · [PDF](https://www.bea.gov/sites/default/files/2023-07/pi0623.pdf) · [XLSX](https://www.bea.gov/sites/default/files/2023-07/pi0623_0.xlsx) |

Os ficheiros locais e registos por chamada pertencem ao projeto e ficam em `artifacts/benchmarks/v1/bea`. As decisões e os tempos originais foram preservados. Os relatórios públicos têm apenas metadados e agregados. A preparação verificou dimensões, tipos e numeração das linhas. A tabela 1 do PIB foi usada para desenvolver o extrator. O motor recebeu apenas documentos de leitura e imagens. O avaliador pontuou o conteúdo depois de conferir os selos.

**Interrupção do PIB.** A primeira execução escreveu as duas leituras de cada página em conjunto. Uma resposta de OCR sem a chave de memória fez o coletor falhar na página 8 antes da gravação. Desconhece-se o erro original. Perderam-se também as métricas da contagem inicial de páginas. A [primeira retoma](yearbook-recovery.json) usou a dimensão do boletim anterior para conferir a leitura nativa da página 9. A [segunda retoma](yearbook-resume.json) conservou essa perda e começou pelo OCR da página 9. A recontagem usa [o adaptador de custos](yearbook_costs.py), preservando os totais desconhecidos. Não se repetiram pedidos perdidos. A nova [recolha por chamada](page_capture.py) reserva cada tentativa antes do pedido e guarda o erro mesmo que falte a medição de pico. Um sucesso continua a exigir rasto e pico medido.

**Recontagem offline.** Os comandos seguintes usam as capturas existentes. Os tempos de pontuação variam. O último comando também compara a recontagem da edição anterior com a publicada, exceto o tempo total. Os verificadores utilizam os XML internos, `defusedxml` e `pdftotext -layout`. Para confirmar apenas as relações entre agregados e os recibos sem dados locais, executar a bateria de testes em `benchmarks`.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=yearbook
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/yearbook_costs.py
unshare --map-current-user --net .venv/bin/python benchmarks/yearbook_audit.py | cmp - benchmarks/results/yearbook-audit.json
unshare --map-current-user --net .venv/bin/python benchmarks/yearbook_groups.py | cmp - benchmarks/results/yearbook-groups.json
unshare --map-current-user --net .venv/bin/python benchmarks/yearbook_confirm.py | cmp - benchmarks/results/yearbook-confirm.json
```

Uma execução nova exige um diretório de capturas novo, os ficheiros públicos com os hashes indicados e o mesmo motor. Em ambiente isolado, conferir `yearbook.py plan` antes de `yearbook.py gdp` e `yearbook.py income`, e chamar `yearbook_score.py` apenas se ambos tiverem terminado integralmente. As retomas são específicas das interrupções observadas. Para a edição de 2023 usar `yearbook_transfer.py plan`, depois `run` e por fim `score`. O controlo de grupos é comum a todos os leitores, com identificadores alargados para dois dígitos em 2023. A [análise](qualification-060.md#transferência-das-regras-de-leitura-para-o-bea) distingue a prova fixada, o diagnóstico posterior e a transferência dentro do mesmo editor.

## Edições para testar a ordem das linhas

O [plano de leitura](spatial-plan.json) fixa as edições históricas do U.S. Bureau of Economic Analysis e as [condições de reprodução](https://www.bea.gov/help/faq/145). Obtivemos a [edição de setembro de 2022](https://www.bea.gov/news/2022/personal-income-and-outlays-september-2022), com [PDF](https://www.bea.gov/sites/default/files/2022-10/pi0922.pdf) e [XLSX](https://www.bea.gov/sites/default/files/2022-10/pi0922.xlsx), e a [edição de agosto de 2024](https://www.bea.gov/news/2024/personal-income-and-outlays-august-2024), com [PDF](https://www.bea.gov/sites/default/files/2024-09/pi0824.pdf) e [XLSX](https://www.bea.gov/sites/default/files/2024-09/pi0824.xlsx). Os identificadores locais são `sep` e `aug`. A preparação verificou contagens, tipos e dimensões, incluindo uma tabela de 67 colunas.

A pasta local `artifacts/benchmarks/v1/rows` contém os originais, as tentativas e os resultados das leituras. Os dados e ambientes de instalação são do projeto e ficam disponíveis para auditoria e reversão. A opção `page_order` foi desenvolvida com documentos anteriores. O [avaliador](spatial_trial.py) não passa ao MCP folhas de cálculo nem localização de valores. As duas passagens por documento foram seladas antes de consultar referências.

```sh
export PYTHONPATH="$PWD/src:benchmarks:tests" MODEL_POOL_CONSUMER=rows
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/spatial_trial.py score
unshare --map-current-user --net .venv/bin/python benchmarks/spatial_audit.py | cmp - benchmarks/results/spatial-audit.json
unshare --map-current-user --net .venv/bin/python benchmarks/thread_audit.py | cmp - benchmarks/results/thread-audit.json
unshare --map-current-user --net .venv/bin/python benchmarks/speech_loops.py | cmp - benchmarks/results/m01-loops-rows.json
```

O verificador de posição confere todas as pontuações originais exceto tempo total, sujeito ao teto. Para uma nova execução em armazenamento separado, verificar `spatial_trial.py plan` e depois usar `sep` e `aug` com os mesmos prefixos. O programa recusa gravar por cima de uma tentativa. A auditoria de voz usa a primeira instalação revertida e quatro ficheiros de resultados locais. O [diagnóstico de voz](speech_probe.py) usa uma frase sintética gerada com espeak-ng e os pesos locais. Alternar a descodificação em ambos os ambientes com o mesmo pacote, sem partilhar o diretório de execução. Os ficheiros anteriores à correção permanecem associados ao motor registado.

Os programas originais `offline_trial.py` e `disconnected_trial.py` estão identificados por hash em relatórios anteriores. As opções para indicar a versão candidata e a raiz de artefactos estão em [candidate_offline_trial.py](candidate_offline_trial.py) e [candidate_disconnected_trial.py](candidate_disconnected_trial.py). A verificação atual utilizou os programas originais. A variante candidata só modifica os metadados na cópia de compilação. O teste de metadados não atesta uma instalação de uma versão candidata.

### Alinhamento por margem e orçamento

A [prova suplementar](certainty-plan.json) usa os catálogos de interface locais do GNOME Tweaks, GNU cpio e KTextWidgets. Os ficheiros `.mo` e metadados RPM foram copiados para `artifacts/benchmarks/v1/certainty/inputs`. As licenças e os hashes de cada distribuição constam do plano. As previsões e os selos individuais ficam no projeto. Os resultados públicos contêm apenas agregados. A edição do protocolo permanece intacta.

A [calibração](certainty_dev.py) aplicou uma primeira grelha de limiares simples e depois acrescentou margens nos dois sentidos e combinações de critérios. Todas as escolhas usaram apenas capturas antigas. O [plano](certainty_trial.py) fixou os limiares antes das previsões novas. Foram usadas três execuções concorrentes com `MODEL_POOL_CONSUMER=cascade`, `OMP_THREAD_LIMIT=1`, `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `PYTHONPATH=src:benchmarks` e `unshare --map-current-user --net`. Executar `plan` antes de `run NOME` em armazenamento novo. Só usar `score` depois de obter os três selos. A [recontagem](certainty_audit.py) verifica os ficheiros sem voltar a executar os modelos. A aplicação mais longa consumiu 717,33 s dos 1 200 s permitidos. Os tempos incluem variações de carga concorrente e não servem para estimar ganhos de latência entre configurações próximas.

A experiência usou o código do [pacote intermédio](results/offline-certainty.json), anterior à correção do orçamento. Para reproduzir a impressão digital inicial com as mesmas dependências e pesos, usar o diretório `src` da cópia de compilação desse pacote em `PYTHONPATH`. O [verificador do orçamento](step_preview.py) lê os registos privados e refaz apenas as pré-visualizações com cada versão. A execução posterior usou o [pacote com o orçamento revisto](results/offline-steps.json).

### Partilha de transcrição

O [ensaio de partilha](shared-speech-plan.json) reutiliza a autorização de investigação local não comercial e os 326 excertos europeus já inventariados em CORAA. Não foram adquiridos dados ou pesos adicionais. O primeiro excerto ordenado por hash serviu de piloto e a gravação inteira foi excluída. A prova observou um excerto de cada uma das primeiras 24 gravações distintas restantes. As transcrições ficam privadas em `artifacts/benchmarks/v1/M01/shared-speech`. O [avaliador](shared_speech_score.py) verifica os selos antes de consultar as referências. Usar o mesmo ambiente isolado da experiência de alinhamento, com `MODEL_POOL_CONSUMER=speech-share` e o pacote intermédio. Executar [shared_speech.py](shared_speech.py) com `plan` e depois `run` em armazenamento novo.

O [diagnóstico de estabilidade](speech_stability.py) e a [prova da recusa](speech_stability_guard.py) usaram o pacote posterior e o único excerto que teve transcrições diferentes. O adaptador histórico [speech_guard_replay.py](speech_guard_replay.py) conserva o hash do relatório original. As repetições servem para explicar falhas conhecidas e não alteram a pontuação de M01.


O [cliente de recuperação](speech_handoff.py) cria um armazenamento temporário dentro do ambiente isolado, com ligações aos dois modelos de voz existentes. As exclusões são específicas de cada pedido. Não descarrega pesos nem altera a configuração do utilizador. Os 16 casos foram identificados a partir dos selos de CORAA, com conferência do áudio por SHA-256. A primeira execução sem argumentos escreve os resultados privados e o selo em `artifacts/benchmarks/v1/M01/handoff`. O argumento `score` reconta os resultados sem inferência. A seleção de oito casos problemáticos e oito controlos impede interpretar os 16 casos como amostra representativa.


### Recuperação integrada e transferência de fala

A [prova integrada](speech_recovery_trial.py) usou os mesmos 16 ficheiros e revisões de voz sob `MODEL_POOL_CONSUMER=speech-share`. O diretório privado `artifacts/benchmarks/v1/M01/recovery-engine` contém o plano, as respostas e o selo. A [prova brasileira](speech_brazil.py) fixou [antes da inferência](speech-brazil-plan.json) um excerto por cada um dos 14 prefixos TEDx brasileiros do mesmo arquivo, escolhendo o menor hash de caminho em cada grupo. São 14 de 814 excertos dessa população. Nenhum desses prefixos está entre os 67 portugueses. O teste não garante independência de oradores ou ausência no treino. A licença e a retenção de investigação de CORAA mantêm-se. Os resultados individuais ficam em `artifacts/benchmarks/v1/M01/brazil`.

O [diagnóstico de reuniões](meeting_context.py) reutiliza os identificadores de blocos selados em M05 e os limites das transcrições fornecidas. Confere o selo das previsões, os 847 hashes individuais e a pontuação lexical original antes de publicar os agregados. A expansão é feita no avaliador. Não altera os dados do arquivo nem a execução anterior do MCP.

Para rever as três provas no projeto com os artefactos privados existentes, usar os comandos seguintes. Os modos `run` de voz exigem diretórios novos. Manter as previsões anteriores e os pesos verificados para reprodução. A desativação da recuperação consiste em omitir `speech_recovery` no pedido.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=speech-share
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/speech_recovery_trial.py score | cmp - benchmarks/results/speech-recovery-engine.json
unshare --map-current-user --net .venv/bin/python benchmarks/speech_brazil.py score | cmp - benchmarks/results/speech-brazil.json
unshare --map-current-user --net .venv/bin/python benchmarks/meeting_context.py | cmp - benchmarks/results/meeting-context.json
```

### Leitura de artigos em inglês

O [SQuAD de Rajpurkar e colaboradores](https://rajpurkar.github.io/SQuAD-explorer/) identifica a licença [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). O [ficheiro da revisão fixa](https://raw.githubusercontent.com/rajpurkar/SQuAD-explorer/240e165ab706d95bd4323653bb92421f446208cf/dataset/dev-v1.1.json) coincidiu byte a byte com a [divisão de desenvolvimento 1.1 publicada](https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v1.1.json). Cada cópia tem 4 854 279 bytes. O projeto conserva as cópias em `artifacts/benchmarks/v1/squad/dev.json` e `reference.json` para auditoria T3. Não publicar os artigos, respostas ou os ficheiros de trabalho. Esta adaptação local usa parágrafos com quebras de linha internas substituídas por espaços, preservando os índices de caracteres. Não altera o protocolo original das 27 provas.

O [plano](squad-context-plan.json) fixa os dois endereços da mesma origem, o SHA-256, os modelos, as configurações, o equipamento, o avaliador, a versão do motor e o limite agregado. O [cliente](squad_context.py) ordena as perguntas de cada artigo pelo SHA-256 do identificador codificado em JSON. Só a primeira de cada artigo entra nesta prova. Usa três processos com armazenamentos temporários separados e os mesmos pesos locais verificados. O servidor recebe uma referência temporária ao artigo, sem título, e a pergunta. O [avaliador](squad_context_score.py) verifica os ficheiros e o selo antes de usar as respostas de referência. Os intervalos são da forma [início, fim), relativos à linha indicada. Para repetir a pontuação no projeto com os ficheiros privados preservados, usar o comando seguinte.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=context-read
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/squad_context_score.py | cmp - benchmarks/results/squad-context.json
```

Uma execução nova de `squad_context.py run` exige um diretório de previsões ainda inexistente e a correspondência exata com o plano. A criação do plano usa `plan` em modo exclusivo. Preservar os originais. A execução de [context_isolation.py](context_isolation.py) usa texto sintético, dois consumidores, o mesmo armazenamento e o mesmo diretório de autorizações. Não usa dados SQuAD. As medições de tempo locais estão sujeitas a carga concorrente, incluindo o ensaio de isolamento.

O cliente de investigação reutiliza o MiniLM já autorizado, sem adquirir pesos. O perfil normal mantém E5. A reversão consiste em omitir `context_size`, `context_anchors` e `retrieval_overflow` e voltar à configuração habitual do armazenamento.

### Repetir a comparação das duas instalações

Usar o ambiente completo após a reversão para a referência, com os dois wheels já validados e um diretório novo dentro do projeto. O [cliente](context_migration.py) compara os ficheiros importados com o conteúdo de cada wheel. O caminho adicional só vale para o processo em que se ensaia a versão nova. A execução abaixo mantém o ambiente original.

```sh
set -e
D="$PWD/artifacts/benchmarks/offline-full-n8n3zlhm"
P="$(mktemp -d "$PWD/artifacts/benchmarks/v1/reading/repeat-XXXXXXXX")"
W=model_pool_mcp-0.5.1-py3-none-any.whl
export UV_CACHE_DIR="$PWD/artifacts/benchmarks/v1/ci-matrix-cache" UV_PYTHON_DOWNLOADS=never
unset PYTHONPATH
unshare --map-current-user --net uv pip install --offline --no-index --no-deps --python "$D/env/bin/python" --target "$P/migration" "$D/wheels/$W"
unshare --map-current-user --net "$D/env/bin/python" benchmarks/context_migration.py baseline "$PWD/artifacts/daily-dist/$W" > "$P/base.json"
PYTHONPATH="$P/migration" unshare --map-current-user --net "$D/env/bin/python" benchmarks/context_migration.py candidate "$D/wheels/$W" > "$P/new.json"
unshare --map-current-user --net "$D/env/bin/python" benchmarks/context_migration.py compare "$P/base.json" "$P/new.json" > "$P/result.json"
cmp "$P/result.json" benchmarks/results/context-migration.json
```
### Repetir os diagnósticos de custo e dimensão

O [diagnóstico de custos](encoder_meter.py) usa o armazenamento de investigação e os ficheiros privados selados da prova de leitura. Repete apenas o modo de recusa por comprimento nos 14 casos com carregamentos desconhecidos e nos dois primeiros controlos com contagens. Usar as mesmas variáveis e isolamento da pontuação SQuAD com `benchmarks/encoder_meter.py`. A versão que produziu o [recibo](results/encoder-meter.json) está registada em [offline-meter.json](results/offline-meter.json). Os tempos, picos e a identidade do motor podem mudar numa nova execução.

A [prova do limite de texto](exactfile_probe.py) usa uma cópia local de `docs/implementation-060.md` conservada em `artifacts/benchmarks/v1/meter/`. Confere os bytes antes de executar. As duas instalações usam o mesmo ambiente Linux CPython 3.12 após reversão. Pode repetir-se a partir da raiz com os pacotes e os caminhos locais dos ensaios preservados.

```sh
set -e
P="$(mktemp -d "$PWD/artifacts/benchmarks/v1/exactfile/repeat-XXXXXXXX")"
D="$PWD/artifacts/benchmarks/offline-full-cz2tqbuf"
export UV_CACHE_DIR="$PWD/artifacts/benchmarks/v1/ci-matrix-cache" UV_PYTHON_DOWNLOADS=never
for stage in meter exactfile
do
    W="$(head -n 1 "artifacts/benchmarks/v1/$stage-wheel.log")/wheels/model_pool_mcp-0.5.1-py3-none-any.whl"
    unshare --map-current-user --net uv pip install --offline --no-index --no-deps --python "$D/env/bin/python" --target "$P/$stage" "$W"
    PYTHONPATH="$P/$stage" unshare --map-current-user --net "$D/env/bin/python" benchmarks/exactfile_probe.py "$stage" "$W" > "$P/$stage.json"
    cmp "$P/$stage.json" "benchmarks/results/exactfile-$stage.json"
done
```
### Perguntas paralelas do Belebele

O [conjunto de avaliação Belebele](https://github.com/facebookresearch/belebele/blob/main/README.md) de Bandarkar e colaboradores indica CC BY-SA 4.0 para os dados de teste. Usámos apenas os ficheiros [inglês](https://huggingface.co/datasets/facebook/belebele/blob/c8e56b6fb6e58e7000e648ffb8828375ac7c059b/data/eng_Latn.jsonl) e [português](https://huggingface.co/datasets/facebook/belebele/blob/c8e56b6fb6e58e7000e648ffb8828375ac7c059b/data/por_Latn.jsonl) da revisão `c8e56b6fb6e58e7000e648ffb8828375ac7c059b`. [Publicação dos autores](https://aclanthology.org/2024.acl-long.44/). Não foi usado material do treino. A variedade de português não é classificada neste ensaio.

Os dois ficheiros têm 836 071 e 971 069 bytes. Os identificadores de objeto Git coincidem com o inventário publicado. O [plano](belebele-plan.json) fixa as somas SHA-256. Os dados permanecem sob gestão do projeto em `artifacts/benchmarks/v1/belebele/{eng,por}.raw`, em armazenamento interno até à revisão. Os primeiros ficheiros de 307 bytes eram avisos de redirecionamento e não entram no analisador. O cliente retira espaços nos extremos das perguntas. As únicas chaves de correspondência são a ligação ao texto e o número da pergunta. A avaliação usa o inglês como origem e o português como destino. Nenhuma pergunta, resposta, ligação ou credencial é guardada nos relatórios públicos.

O [adaptador](belebele.py) divide por ligação ao texto, estratificando os grupos com uma ou duas perguntas. Ordena os grupos pelo hash da ligação e distribui-os alternadamente por oito lotes, mantendo a mesma pergunta em todas as vistas em que intervém. As listas de cada lado são ordenadas por hashes distintos. Somente as perguntas entram no MCP, sem texto de apoio, respostas, títulos, identificadores ou indicações dos pares esperados. As passagens de FLORES já usadas em tradução ficam de fora. A exposição dos modelos ao corpus continua desconhecida. Esta é uma adaptação de alinhamento de perguntas, separada do resultado oficial de compreensão e de R01.

A execução usa quatro armazenamentos temporários, cada um com acesso de leitura aos mesmos pesos locais, e quatro ligações stdio. Cada lote tem um limite conjunto de 2 400 segundos para as três vistas e todos os métodos. Cada pedido pode usar 36 passos, 120 segundos, dois fios e 3 500 MiB. O ambiente limita OpenMP a um fio. Em todas as variantes com modelos, verificamos o plano e uma proibição antes de executar a análise. No modo com margem, há duas exclusões individuais, um limite de passos insuficiente e um pedido crítico. A primeira lista completa de cada método e as duas restantes vistas do primeiro lote com margem passam também por `ask` PT e EN e pela CLI.

Para repetir a pontuação a partir do selo local, executar na raiz do projeto.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=parallel-questions
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/belebele_score.py | cmp - benchmarks/results/belebele.json
unshare --map-current-user --net .venv/bin/python benchmarks/alignment_shift.py | cmp - benchmarks/results/alignment-shift.json
```

As operações `plan` e `run` de `belebele.py` requerem criação exclusiva do plano ou diretório de previsões. A execução exige a versão exata do motor fixada antes da prova. A pontuação confirma os ficheiros e os seus hashes, sem nova inferência. A reversão consiste em não ativar o armazenamento de investigação. E5 permanece o codificador habitual.
### Diagnóstico do comando de qualificação

O [cliente de diagnóstico](qualification_probe.py) usa os três pares de registos de E5 e da cascata em catálogos completos, identificados pelos seus hashes no relatório de revisão. Os ensaios alteram apenas cópias em diretórios temporários. O cliente confirma no fim que as seis entradas originais continuam intactas. Os dados alterados não integram o registo de experiências.

Para repetir, usar a instalação isolada do pacote correspondente, conferir o caminho do wheel testado e executar `unshare --map-current-user --net CAMINHO_DO_AMBIENTE/bin/python benchmarks/qualification_probe.py ETAPA WHEEL`. As etapas são `exactfile` e `eligibility`. Confirmar a identidade do pacote instalado antes de comparar o JSON com o respetivo ficheiro `results/eligibility-ETAPA.json`. A execução requer os registos agregados locais em `artifacts/benchmarks/experiments` e o relatório de revisão que contém a comparação original. A prova mede o comportamento da CLI perante entradas inconsistentes, sem alterar decisões nem qualificar modelos.

### Perguntas com alternativas

O [plano suplementar](question-options-plan.json) foi criado depois de conhecer a pontuação das perguntas isoladas. O [adaptador](question_options.py) usa os mesmos ficheiros licenciados do Belebele. Normaliza espaços e ordena as quatro alternativas separadamente por idioma, sem ordenar pela resposta, conservando duplicados. O modelo recebe apenas as opções ou a pergunta seguida das opções. Os conteúdos ficam no projeto. O controlo original e a versão nova usam as mesmas revisões dos dois modelos.

Os comandos `plan` e `run` têm as mesmas condições de isolamento e criação exclusiva do ensaio anterior. As 128 análises novas passaram 224 controlos de recusa e seis comparações de paridade. Os dois percursos de interseção são calculados pelo avaliador após o selo, sem inferência adicional. No ambiente isolado de perguntas indicado acima, repetir com `unshare --map-current-user --net .venv/bin/python benchmarks/question_options_score.py | cmp - benchmarks/results/question-options.json`. O relatório fica fora das medições para promoção.


### Dependências de fornecedores e custo de recusa

[Descoberta e recuperação](provider_dependencies.py) mede dois percursos separados. Num catálogo sintético com uma dependência de segundo nível, injeta uma ausência, uma desativação, um identificador desconhecido e um ciclo. A exclusão explícita e a cadeia saudável são os controlos. A segunda parte usa um servidor stdio, armazenamento temporário dentro do ensaio e ligações para duas pastas de modelos existentes em `artifacts/store/models`. O auxiliar verifica os ficheiros locais de GLiNER e da sua dependência. O servidor começa sem a dependência visível. O cliente disponibiliza-a na mesma sessão e exclui-a só por política do segundo pedido. No terceiro confirma a posição de uma entidade e as duas revisões. Nenhum peso é alterado. O exemplo de controlo é conhecido dos testes do motor.

O [segundo adaptador](admission_cost.py) confronta quatro recusas por CLI e MCP e repete a recuperação na mesma ligação. Cada ensaio usa uma instalação isolada e confere todos os ficheiros instalados do pacote com o wheel. Para repetir, definir `OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1` e executar `unshare --map-current-user --net CAMINHO_DO_AMBIENTE/bin/python benchmarks/provider_dependencies.py ETAPA WHEEL` com `eligibility` ou `providerdeps`. Para `admission_cost.py`, usar as etapas `providerdeps` ou `admittrace`. Os relatórios correspondem aos prefixos `dependencies-` e `admission-cost-` na pasta `results`. A elegibilidade em catálogos simulados e um exemplo de recuperação não medem precisão de extração em documentos inéditos.

### Correspondência de pedidos em cenários novos

Reutilizamos a cópia MASSIVE 1.0 da Amazon, CC BY 4.0, identificada na [prova de intenção](#massive-10--classificação-complementar). O [adaptador](intent_pairs.py) excluiu os nove cenários das duas provas de intenção anteriores. Dos 1 590 pedidos de teste nos cenários restantes, 1 424 passaram a verificação de unicidade e formato. A unicidade é verificada nas duas línguas, sobre todas as divisões do corpus, por palavras normalizadas sem pontuação. Em cada intenção emparelhámos os pedidos por maior Jaccard em inglês, com ordem e desempate por hash. Ficaram de fora 16 pedidos sem segundo elemento. Os 704 pares de alternativas foram distribuídos por oito lotes, com ordens distintas de cada lado. Cada lote de 88 pedidos ingleses tem 44 destinos corretos na parcial e nenhum na disjunta. A outra alternativa fornece os restantes destinos. A divisão é feita no avaliador. O MCP recebe apenas os textos.

A [captura de calibração](pair_floor.py) usa os mesmos ficheiros do Belebele e o mesmo perfil de pesquisa isolado. O [ajuste](pair_floor_fit.py) só usa os dois cossenos de pares que o MCP já devolveu. A [transferência](intent-pairs-plan.json) fixa as revisões e o limiar antes de executar os pedidos. Foram 48 chamadas a `preview` e 48 a `analyze` por stdio na MASSIVE. Os limites são 120 segundos, 3 500 MiB, dois fios e 36 passos por análise. O ambiente limita OpenMP a um fio. Cada lote tem um limite conjunto de 720 segundos. Os quatro processos usam armazenamentos temporários distintos. O filtro, Jaccard e a abstenção total ficam no avaliador. Os resumos não contêm os textos.

Para conferir os agregados a partir dos selos locais, usar o ambiente de perguntas paralelas. A execução original exige criação exclusiva dos diretórios de resultados. Para novas experiências, conservar os selos e os resultados observados.

```sh
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=parallel-questions
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/pair_floor_fit.py | cmp - benchmarks/results/pair-floor-fit.json
unshare --map-current-user --net .venv/bin/python benchmarks/intent_pairs_score.py | cmp - benchmarks/results/intent-pairs.json
unshare --map-current-user --net .venv/bin/python benchmarks/historical_teams.py
```

O último comando usa apenas os registos agregados. Nenhuma destas análises posteriores foi acrescentada ao registo como nova prova de promoção.

### Paragem lexical em artigos e reuniões

Os três ensaios reutilizam os artigos SQuAD 1.1 e as transcrições Product de QMSum já inventariados acima. Mantêm os termos das fontes. Não exigem acesso a áudio, novas transferências, outro serviço ou qualquer alteração no protocolo v1. O armazenamento de investigação do MiniLM serve apenas os percursos com modelos. Os documentos, perguntas, referências e respostas por fonte ficam em `artifacts/benchmarks/v1/{squad/stop,M05/stop,M05/stop-pairs}`. Preservar os diretórios e os selos. Os relatórios públicos contêm apenas métricas, identificadores locais de grupos e hashes.

O [plano dos artigos](reading-stop-plan.json) fixa as perguntas antes da execução. O [plano das reuniões](meeting-stop-plan.json) testa a mesma condição com armazenamento vazio. O [plano de repetição](meeting-pairs-plan.json) fixa todas as paragens observadas, incluindo os erros conhecidos. Cada adaptador aceita `plan` e `run` em diretórios novos e recusa sobrescrever os originais. Para auditar os recibos existentes, a partir da raiz e com as dependências do projeto, usar uma shell com propagação de erros.

```sh
set -eo pipefail
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-h3x55v8m/source/src:benchmarks" OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export MODEL_POOL_CONSUMER=context-read
unshare --map-current-user --net .venv/bin/python benchmarks/reading_stop_score.py | cmp - benchmarks/results/reading-stop.json
unshare --map-current-user --net .venv/bin/python benchmarks/meeting_stop.py score | cmp - benchmarks/results/meeting-stop.json
export MODEL_POOL_CONSUMER=meeting-read
unshare --map-current-user --net .venv/bin/python benchmarks/meeting_pairs.py score | cmp - benchmarks/results/meeting-pairs.json
```

O primeiro comando de pontuação volta a calcular a regra lexical em todas as perguntas elegíveis. O segundo confirma também a identidade do motor de desenvolvimento observado com armazenamento vazio. Os comandos não repetem inferências. Os testes em `test_reading_stop.py` reconciliam os agregados sem as fontes privadas.

O diagnóstico posterior de dispersão reutiliza os dois selos de M05. Para o reproduzir no mesmo ambiente, executar `unshare --map-current-user --net .venv/bin/python benchmarks/meeting_dispersion.py | cmp - benchmarks/results/meeting-dispersion.json` com as variáveis acima. O [relatório](qualification-060.md#procurar-em-pontos-separados-com-o-mesmo-limite-de-leitura) mantém separados os objetivos de localização e cobertura de intervalos.

### Escolher uma configuração suficiente offline

A [comparação retrospetiva](fitcost-plan.json) utiliza os registos agregados verificados em `artifacts/benchmarks/experiments` e as identidades dos métodos de [team-value.json](results/team-value.json). O ensaio não precisa de credenciais, modelos, textos ou novos acessos. O operador indica os limites e a coleção de alternativas. A CLI recebe apenas os registos das outras duas aplicações de cada ensaio. A escolha ocorre antes de conferir os resultados ocultados, já conhecidos das campanhas originais. A coleção inclui um grupo sem pares comparáveis e o relatório de transferência exclui esse grupo.

O [adaptador](fitcost.py) guarda o plano e as escolhas em modo exclusivo. Preservar os originais, incluindo `artifacts/benchmarks/v1/fitcost/choices.json` e `choices.seal`. A pontuação confirma os hashes, as exclusões e a escolha de menor custo. O [diagnóstico de diferenças](fitcost_audit.py) cria cópias temporárias de nove agregados. Retira a auditoria do primeiro método e altera apenas a contagem de pedidos inequívocos e corretamente selecionados no terceiro. Estas cópias não entram no registo. O ensaio verifica também registos completos, uma opção sem auditoria, parâmetros inválidos e a ausência do caminho privado nos resultados.

Para repetir no mesmo anfitrião, usar as árvores de fontes guardadas durante as instalações e os respetivos ficheiros wheel. O verificador compara os 46 ficheiros do pacote com o arquivo. Os diretórios indicados são locais desta execução. Se forem restaurados noutro caminho, selecionar as cópias pelos hashes de [fitcost](results/offline-fitcost.json) e [peercheck](results/offline-peercheck.json).

```sh
set -eo pipefail
A=artifacts/benchmarks/offline-full-8a6mtsmu
B=artifacts/benchmarks/offline-full-_fmmzv84
W=wheels/model_pool_mcp-0.5.1-py3-none-any.whl
export PYTHONPATH="$PWD/$A/source/src:benchmarks"
unshare --map-current-user --net .venv/bin/python benchmarks/historical_teams.py "$A/$W" | cmp - benchmarks/results/fitcost.json
unshare --map-current-user --net .venv/bin/python benchmarks/fitcost_audit.py fitcost "$A/$W" | cmp - benchmarks/results/selection-audit-fitcost.json
export PYTHONPATH="$PWD/$B/source/src:benchmarks"
unshare --map-current-user --net .venv/bin/python benchmarks/fitcost_audit.py peercheck "$B/$W" | cmp - benchmarks/results/selection-audit-peercheck.json
```

A última verificação repete as 84 chamadas à CLI sobre dados agregados. O ensaio separa reprodução da escolha e transferência da qualidade para uma aplicação diferente. Os [testes públicos](test_fitcost.py) reconciliam a comparação sem o armazenamento privado.

A [grelha de populações sintéticas](fitcost_grid.py) reutiliza a fábrica de experiências dos testes. Na raiz do projeto, executar `PYTHONPATH="$PWD/src:tests" unshare --map-current-user --net .venv/bin/python benchmarks/fitcost_grid.py | cmp - benchmarks/results/fitcost-grid.json` com propagação de erros.

### Atribuição global em aplicações novas

A prova utiliza apenas ficheiros públicos locais de `/usr/share/locale/pt/LC_MESSAGES`. A consulta `rpm -qf` identificou GNOME Maps 50.6-1.fc44, GNU nano 8.7.1-2.fc44 e kf6-ktexteditor 6.33.0-1.fc44. O [plano](price-transfer-plan.json) conserva a identificação, as licenças declaradas nos pacotes e os hashes de cada catálogo. As cópias de `gnome-maps.mo`, `nano.mo` e `ktexteditor6.mo`, a identificação dos RPM e as previsões ficam no armazenamento interno do projeto em `artifacts/benchmarks/v1/price-transfer`. O projeto mantém os dados de investigação e os recibos para reprodução. Não houve instalação de RPM, transferência de pesos ou publicação dos textos.

O [adaptador](price_transfer.py) valida os hashes das 24 aplicações anteriores, exclui repetições em ambos os idiomas, plurais, textos idênticos ou ambíguos e entradas incompatíveis. Restaram 365, 535 e 1 012 pares, respetivamente. A seleção das linhas e a ordem dos destinos usam hashes de identificadores. No mesmo pedido são fornecidas duas referências temporárias, uma por idioma. O consumidor é `price-transfer`. As ações `plan` e `run` usam criação exclusiva. Preservar os originais. A execução precisa dos pesos locais do E5 e do MiniLM de investigação. A pontuação posterior não repete inferência.

```sh
set -eo pipefail
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=price-transfer
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/price_transfer_score.py | cmp - benchmarks/results/price-transfer.json
unshare --map-current-user --net .venv/bin/python benchmarks/price_support.py | cmp - benchmarks/results/price-support.json
```

O segundo comando exige também os ficheiros selados do Belebele. Os [testes públicos](test_price_transfer.py) conferem as contagens, os erros em comum, as perdas e o diagnóstico sem consultar os textos.

### Alternativas e registos bilingues

Os [campos das perguntas](option-fields-plan.json) e a [repetição no motor](record-check-plan.json) reutilizam exclusivamente os ficheiros e previsões locais da edição do Belebele já identificada acima. O consumidor `parallel-questions` lê as alternativas, sem usar o rótulo da opção correta. O consumidor `directory` usa outro conjunto e o mesmo contrato público de alinhamento. As entradas são locais, em `/usr/share/applications`. O [adaptador](directory_trial.py) exclui ligações simbólicas, ficheiros com mais de um milhão de bytes e entradas sem pacote RPM identificável. Lê exclusivamente os valores apresentados de Name, Comment e Keywords do primeiro grupo Desktop Entry, na versão de base e em [pt]. Ignora ações, comandos e diretórios do utilizador. Não inicia aplicações.

O [plano do catálogo](directory-plan.json) fixa os programas de execução e pontuação, a impressão do conjunto, a divisão e os modelos. O ficheiro privado `artifacts/benchmarks/v1/directory/inputs.json` contém os seis valores, identificadores por hash, a referência RPM e a licença indicada pelo pacote. As licenças variam. Manter a cópia e as previsões no diretório privado do projeto para conferir os recibos. Os relatórios públicos contêm apenas agregados. A reprodução exata depende da cópia local. Outra instalação constitui outra amostra.

Para verificar os recibos a partir das previsões seladas, executar na raiz do projeto.

```sh
set -eo pipefail
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=parallel-questions
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/option_fields_score.py | cmp - benchmarks/results/option-fields.json
unshare --map-current-user --net .venv/bin/python benchmarks/record_probe_score.py | cmp - benchmarks/results/record-check.json
export MODEL_POOL_CONSUMER=directory
unshare --map-current-user --net .venv/bin/python benchmarks/directory_score.py | cmp - benchmarks/results/directory.json
```

Os [testes de integridade e contagem](test_option_fields.py) funcionam sem os dados privados, sem rede e sem os pesos.

### Retirar o segundo modelo da proposta

O [plano de comparação](single-fields-plan.json) reutilizou as propostas individuais da mesma edição das perguntas e as mesmas alternativas. O MCP executou apenas a nova verificação dos campos. Para cada codificador o comparador coteja propostas do consenso e do próprio codificador. A [segunda auditoria](single_fields_audit.py) recompõe as decisões a partir dos números de linha e testa em que etapa mudaram. Usa apenas as respostas locais seladas. Reproduzir com o mesmo ambiente de `parallel-questions` indicado acima.

```sh
export MODEL_POOL_CONSUMER=parallel-questions
unshare --map-current-user --net .venv/bin/python benchmarks/single_fields_score.py | cmp - benchmarks/results/single-fields.json
unshare --map-current-user --net .venv/bin/python benchmarks/single_fields_audit.py | cmp - benchmarks/results/single-fields-audit.json
```

O [controlo da composição dos lotes](quota-plan.json) reutilizou as propostas do E5. Cada bloco e vista recebeu uma só ordenação por hash dos índices das propostas. Um método conserva todas as propostas nessa ordem. O outro conserva tantas quantas o consenso e repõe a ordem original antes de formar os lotes. O [cálculo dos custos](field_costs.py) verifica os totais públicos por bloco, confronta os efeitos da auditoria com os resultados e varia o preço do erro sem usar perguntas, pesos ou previsões privadas.

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/quota_score.py | cmp - benchmarks/results/quota.json
unshare --map-current-user --net .venv/bin/python benchmarks/field_costs.py | cmp - benchmarks/results/field-costs.json
```

### Belebele com a lista inteira

A [comparação integral](whole-plan.json) usa os mesmos oito blocos, perguntas e alternativas. As propostas foram recalculadas com o motor atual e só depois da selagem foram confrontadas com as propostas iniciais. Todas as alternativas de cada lista passaram pelo MCP sem seleção prévia, em três ordens no caso do E5. Os índices das permutações dependem apenas do bloco, vista e posição. O plano fixa uma deslocação circular diferente em cada idioma e uma terceira ordem por hash. O controlo original do plano detetou uma diferença de representação na lista de tarefas, antes do início das medições. Os ficheiros iniciais ficaram em `artifacts/benchmarks/v1/belebele/whole-preflight`. A serialização passou a usar listas explícitas.

```sh
set -eo pipefail
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=parallel-questions
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/whole_score.py | cmp - benchmarks/results/whole.json
```

Os [testes públicos](test_whole.py) reconstituem os agregados, as diferenças por método e a análise de custo anterior. A reprodução linha a linha depende das previsões privadas e dos dados identificados acima.

### Q07 · Revisão local de pacotes

O [adaptador de revisão](package_review.py) reutiliza a cópia privada da instalação em `artifacts/benchmarks/verified-full-7fdVps/bundle`. Confere os 130 hashes do manifesto local `offline.txt`, cujo SHA-256 consta do [plano](package-review-plan.json). Consulta tamanhos e nomes de membros no diretório central, conta os membros que não são diretórios e não extrai nem executa o conteúdo. Os ficheiros e respetivas licenças permanecem locais. A ordenação, os critérios de comparação e a enumeração exaustiva foram fixados antes da execução. A identidade `package-review` recebeu um armazenamento próprio, com risco mínimo crítico e no máximo dois passos. As provas por caso e a cópia numérica de entrada estão sob `artifacts/benchmarks/v1/Q07/package-review`.

```sh
set -eo pipefail
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=package-review
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/Q07/review-store"
export MODEL_POOL_MIN_RISK=critical MODEL_POOL_MAX_STEPS=2
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/package_review_score.py | cmp - benchmarks/results/q07-package-review.json
```

A extensão do registo com quatro medições de diagnóstico alterou o hash do índice. Para preservar a avaliação das equipas, o [índice anterior](archive/teams/results/ledger.json) foi reconstituído a partir das chaves dos registos e da versão anterior dos adaptadores. Os bytes reproduzem o SHA-256 já gravado na [comparação original](results/team-value.json). O [verificador histórico](historical_teams.py) confirma que o registo atual conserva todas as chaves anteriores e recalcula as comparações originais dos 22 grupos. Só admite a diferença no hash do índice. A reprodução de `fitcost` usa o índice da altura para respeitar a identidade congelada do plano.

## Portugal mensal

Prova suplementar de previsão e de incerteza, separada dos universos oficiais de Q04 e Q05. Fonte Eurostat, [dormidas em estabelecimentos de alojamento turístico](https://ec.europa.eu/eurostat/databrowser/view/tour_occ_nim/default/table?lang=en) e [produção industrial](https://ec.europa.eu/eurostat/databrowser/view/sts_inpr_m/default/table?lang=en), consultadas em 19 de dezembro de 2026. A [política de reutilização](https://ec.europa.eu/eurostat/help/copyright-notice) permite reutilizar dados estatísticos com atribuição. O Model Pool selecionou Portugal, dormidas totais e índice da indústria transformadora sem ajustamento sazonal, de janeiro de 2000 a dezembro de 2025. As previsões e os cálculos são nossos. Não se utilizaram contas ou credenciais.

O [plano](horizon-plan.json) contém as consultas completas e os hashes das duas respostas. Os ficheiros locais `tour.json` e `industry.json` ficam em `artifacts/benchmarks/v1/horizon`. As consultas são mutáveis. Uma revisão exige novo plano e novo diretório de trabalho. O [controlo de histórico](horizon-long-plan.json) tem selo próprio e as mesmas observações. As séries são da edição disponível na data da recolha e podem incorporar revisões posteriores aos meses simulados.

Para verificar as cópias locais e as previsões seladas, a partir da raiz do projeto, no ambiente original com a mesma afinidade herdada, usar

```sh
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/empty-preview"
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-odzvfqnp/source/src:benchmarks" MODEL_POOL_CONSUMER=horizon-pt
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/horizon_score.py | cmp - benchmarks/results/horizon.json
unshare --map-current-user --net .venv/bin/python benchmarks/horizon_cost.py | cmp - benchmarks/results/horizon-cost.json
unshare --map-current-user --net .venv/bin/python benchmarks/horizon_long.py score | cmp - benchmarks/results/horizon-long.json
```

Para uma execução nova em cópia isolada, manter os planos e as duas respostas originais, criar a pasta vazia do consumidor e executar `horizon_trial.py run` e `horizon_long.py run` com as mesmas variáveis e isolamento. Guardar o erro padrão da primeira execução em `artifacts/benchmarks/v1/horizon/server.log`. Gerar o relatório principal com `horizon_score.py` antes de calcular os tempos com `horizon_cost.py`. Uma nova execução produz outros tempos e selos.

Para refazer o diagnóstico posterior dos especialistas a partir dos mesmos selos, usar as variáveis acima e executar

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/horizon_value.py | cmp - benchmarks/results/horizon-value.json
```

As observações, os registos de execução, as previsões individuais e os selos locais ficam no armazenamento interno do Model Pool MCP. A reprodução depende das respostas originais, da versão do motor e dos ambientes locais. Preservar estes artefactos com os recibos. O modo por defeito, os perfis de modelos e a reserva OfficeQA permanecem inalterados.

## Três origens com alvos semestrais

Fonte Eurostat. Consultámos em 19 de dezembro de 2026 a [produção de laticínios](https://ec.europa.eu/eurostat/databrowser/view/apro_mk_colm/default/table?lang=en), o [desemprego mensal](https://ec.europa.eu/eurostat/databrowser/view/une_rt_m/default/table?lang=en) e as [contas nacionais trimestrais portuguesas](https://ec.europa.eu/eurostat/cache/metadata/EN/namq_10_gdp_esms_pt.htm). A [política de reutilização](https://ec.europa.eu/eurostat/help/copyright-notice) admite a reutilização dos dados estatísticos com atribuição. A seleção de séries, as projeções e a comparação são do Model Pool.

O [plano](duo-plan.json) fixa as três respostas originais, as dimensões, as exclusões, o motor, os avaliadores, os limites e a população. O primeiro pedido de desemprego com a idade `Y15-74` devolveu uma dimensão vazia e ficou de fora. A consulta sem filtro de idade permite identificar o total e os dois subgrupos. No leite, selecionámos a quantidade de produto obtido em milhares de toneladas. Três produtos têm lacunas e um quarto tem observações assinaladas como negligenciáveis. Excluímos os quatro da avaliação. Mantivemos os quatro valores provisórios de consumo. O consumo inclui as famílias e instituições sem fim lucrativo ao serviço das famílias. Usa volumes encadeados de 2020 em milhões de euros.

Os ficheiros locais `milk.json`, `labour.json` e `consumption.json` e as previsões por série pertencem ao projeto e ficam no armazenamento interno em `artifacts/benchmarks/v1/duo`. Preservar dados, ambiente e recibos originais para reprodução. As fontes públicas podem ser revistas. Uma nova edição exige nova identificação. O ensaio suplementar não altera os conjuntos de Q04 ou Q05.

Para conferir a execução selada no ambiente original com a mesma afinidade herdada, usar

```sh
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/empty-preview"
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-443liyv6/source/src:benchmarks" MODEL_POOL_CONSUMER=pair-pt
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/duo_score.py | cmp - benchmarks/results/duo.json
unshare --map-current-user --net .venv/bin/python benchmarks/duo_dev.py | cmp - benchmarks/results/duo-dev.json
```

Para repetir em cópia isolada, manter as três respostas e o plano. Começar com diretório de previsões inexistente. Executar `duo_trial.py run` no mesmo ambiente e isolamento, guardando o erro padrão em `artifacts/benchmarks/v1/duo/server.log`. Executar depois `duo_score.py`. A nova medição terá tempos e selos próprios. O diagnóstico `duo_dev.py` requer ainda as respostas locais e os recibos da prova portuguesa anterior. O protocolo continua a exigir autorização própria para integrações.

O [controlo posterior](duo_freeze.py) mantém as decisões do início de 2018 e mede o efeito de voltar a escolher. Requer as previsões locais seladas e o relatório principal. Com as mesmas variáveis, executar

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/duo_freeze.py | cmp - benchmarks/results/duo-frozen.json
```

## Arranque dos processos de cálculo

Os diagnósticos usam os ambientes originais e as cópias de desenvolvimento conservadas em `artifacts/benchmarks/offline-full-443liyv6/source/src` e `artifacts/benchmarks/offline-full-t72k09xo/source/src`. A primeira corresponde aos [pares sazonais](results/delivery-duo.json). A segunda inclui a alteração de importações. Mantêm-se os dados e os selos da prova semestral. O [diagnóstico de componentes](seasonal_startup.py) mede a primeira chamada e 39 repetições por processo. O [ensaio MCP](worker_startup.py) alterna a versão inicial, a nova, a nova e a inicial, invertendo a ordem dos casos nas últimas duas passagens. Cada execução usa um consumidor temporário.

A [extensão a outras famílias](worker_transfer.py) usa duas frases de [provider_recovery.py](provider_recovery.py), a primeira fotografia por hash da [população COCO com licença 4](image_index.py) e a primeira página de `bea/gdp.pdf` com OCR excluído. Os modelos E5 e CLIP já instalados são verificados e usados apenas através do armazenamento temporário. A primeira tentativa parou no verificador de evidência quando procurou a chave da operação em vez de `visual`. O diagnóstico local ficou guardado à parte. Os custos usam apenas as quatro passagens completas depois da correção.

Para rever os agregados a partir das medições locais originais, partindo da raiz com os ficheiros `startup-0.json` a `startup-3.json` e `transfer-0.json` a `transfer-3.json` em `artifacts/benchmarks/v1/lean`, usar

```sh
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/empty-preview"
export PYTHONPATH="$PWD/src:benchmarks" MODEL_POOL_CONSUMER=pair-pt
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/worker_startup.py | cmp - benchmarks/results/worker-cost.json
unshare --map-current-user --net .venv/bin/python benchmarks/worker_transfer.py | cmp - benchmarks/results/worker-transfer.json
```

Para nova medição, usar outra cópia isolada e conservar os recibos anteriores. No mesmo ambiente, definir `PYTHONPATH` com a cópia correspondente acima e `benchmarks`. Executar os programas com o índice de passagem de 0 a 3, gravando as respostas nos respetivos ficheiros. Agregar as quatro passagens de previsão antes do ensaio com ficheiros. Redirecionar as mensagens de diagnóstico para ficheiros privados do projeto. Os tempos dependem da carga da estação.

### Transferência das escolhas portuguesas para 26 países

O [desenho](eu26-design.json) foi registado antes da aquisição. As três respostas são do Eurostat, consultadas a 19 de dezembro de 2026. A seleção de observações, os cálculos e a interpretação são do projeto. Aplicam-se as [condições de reutilização do Eurostat](https://ec.europa.eu/eurostat/help/copyright-notice).

* [Entregas de leite de vaca](https://ec.europa.eu/eurostat/databrowser/view/apro_mk_colm/default/table?lang=en) em milhares de toneladas, mensais, `PRD` e `D1110D`.
* [Desemprego](https://ec.europa.eu/eurostat/databrowser/view/une_rt_m/default/table?lang=en) em milhares de pessoas, mensal, ambos os sexos, total de idades, sem ajustamento sazonal.
* [Consumo das famílias e instituições sem fins lucrativos ao serviço das famílias](https://ec.europa.eu/eurostat/databrowser/view/namq_10_gdp/default/table?lang=en) em milhões de euros encadeados de 2020, trimestral, sem ajustamento sazonal.

O [plano de execução](eu26-plan.json) fixa as consultas, os resumos SHA-256, o inventário e as versões do motor e dos avaliadores. As 13 exclusões por lacunas estão identificadas por país e fonte. Os indicadores de quebras, estimativas, diferenças de definição e valores provisórios ficam no inventário. As edições são revistas e não permitem reproduzir a informação disponível na data original de cada previsão.

O projeto conserva as respostas em `artifacts/benchmarks/v1/eu26` e os controlos portugueses em `artifacts/benchmarks/v1/duo`. Manter os dados internos e os recibos para reprodução. Em cópia isolada sem previsões, executar `eu26_trial.py run` e guardar a saída de erro em `eu26/server.log`. Para conferir uma execução existente usar o ambiente original e a mesma afinidade herdada.

```sh
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/empty-preview"
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-hnustt7s/source/src:benchmarks" MODEL_POOL_CONSUMER=pair-eu26
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/eu26_score.py | cmp - benchmarks/results/eu26.json
```

### Recuperação de perguntas bilingues

O [primeiro ensaio](field-rescue-design.json) reutiliza as respostas seladas em `artifacts/benchmarks/v1/belebele/whole`. O [segundo](alternate-plan.json) troca as perguntas dos dois lados, mantendo o assunto de cada ramo. Reutiliza a edição do [Belebele](https://github.com/facebookresearch/belebele/blob/main/README.md) de Bandarkar e colaboradores em CC BY-SA 4.0, os mesmos ficheiros inglês e português e os dois codificadores no armazenamento de investigação. A execução mantém só os índices de ligações e as medições no diretório local `alternate`. Preservar os originais e os recibos locais. Em cópia sem esse diretório, repetir com `alternate_questions.py run`. Para conferir os resultados usar

```sh
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/empty-preview"
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-hnustt7s/source/src:benchmarks" MODEL_POOL_CONSUMER=parallel-questions
export TMPDIR="$PWD/artifacts/benchmarks/v1/belebele" OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/field_rescue.py | cmp - benchmarks/results/field-rescue.json
unshare --map-current-user --net .venv/bin/python benchmarks/alternate_questions.py score | cmp - benchmarks/results/alternate.json
```

### Global-MMLU em inglês e português

O [conjunto Global-MMLU da Cohere Labs](https://huggingface.co/datasets/CohereLabs/Global-MMLU/blob/0e619dbeb34206cd48705a1a0ea7fb21cae09993/README.md) indica Apache 2.0. Usámos apenas os ficheiros oficiais de teste [inglês](https://huggingface.co/datasets/CohereLabs/Global-MMLU/blob/0e619dbeb34206cd48705a1a0ea7fb21cae09993/en/test-00000-of-00001.parquet) e [português](https://huggingface.co/datasets/CohereLabs/Global-MMLU/blob/0e619dbeb34206cd48705a1a0ea7fb21cae09993/pt/test-00000-of-00001.parquet). O [desenho inicial](history-design.json) fixou revisão, SHA-256, disciplinas, orçamento e critérios antes da aquisição dos ficheiros. O acesso foi público e sem credenciais. O projeto conserva internamente em `artifacts/benchmarks/v1/mmlu` os dados, a cache e os registos de reprodução. Não publicar os textos. Não há classificação oficial nem resolução de exames.

O [leitor](history_read.py) usa o ambiente local de Q05 com PyArrow 26.0.1. Lê apenas o identificador, disciplina, pergunta e quatro alternativas. A coluna da resposta correta fica de fora. A associação original serve para construir e pontuar as vistas. O MCP recebe dois ficheiros de perguntas ou dois de alternativas com espaços normalizados. Ordenámos as quatro alternativas separadamente por idioma. Nenhum identificador ou posição original acompanha o texto. Os direitos temporários de leitura são revogados depois dos pedidos.

O [plano curto](history-plan.json) e o [plano longo](history-long-plan.json) identificam as duas instalações do motor. O [desenho longo](history-long-design.json) foi registado depois de medir os comprimentos e antes de abrir o resultado da prova curta. Os dois estratos usam a mesma fonte e têm perguntas de origem distintas. O novo consumidor local `subject-index` usa o mesmo contrato público de alinhamento. Reutiliza as revisões já instaladas do E5 e do MiniLM. Os valores de latência refletem a carga de outros processos na estação.

Para conferir os dados e resultados locais com os ficheiros selados, na mesma máquina e com a mesma afinidade herdada, executar

```sh
P="$PWD/artifacts/benchmarks/v1/mmlu"
unshare --map-current-user --net artifacts/benchmarks/v1/Q05/reader/bin/python benchmarks/history_read.py | cmp - "$P/rows.json"
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/empty-preview" MODEL_POOL_CONSUMER=subject-index
export TMPDIR="$P" OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-hnustt7s/source/src:benchmarks"
unshare --map-current-user --net .venv/bin/python benchmarks/history_score.py | cmp - benchmarks/results/history.json
export PYTHONPATH="$PWD/artifacts/benchmarks/v1/lines/candidate/src:benchmarks"
unshare --map-current-user --net .venv/bin/python benchmarks/history_long.py score | cmp - benchmarks/results/history-long.json
```

Em cópias de trabalho sem diretórios de previsões, manter os planos e substituir a avaliação de cada estrato por `history_trial.py run` e `history_long.py run`, respetivamente, antes de pontuar. A [verificação por agregados](test_subject_index.py) dispensa textos e pesos.

O ensaio longo usou uma cópia privada do código durante a execução do ensaio curto. Os 48 ficheiros do pacote coincidem com os da instalação limpa em `artifacts/benchmarks/offline-full-s0ubowks/source/src/model_pool_mcp`. O diretório pai da instalação limpa inclui também `model_pool_mcp.egg-info`. Acrescentá-lo ao `PYTHONPATH` do ensaio longo duplica a entrada da distribuição no inventário da máquina e causa a recusa esperada por divergência de identidade. Usar o caminho da cópia indicado acima.

O [diagnóstico posterior](field_ablation.py) usa em conjunto os quatro conjuntos de respostas locais já selados. Requer também os dados do Belebele. Para verificar, usar o último ambiente acima e executar

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/field_ablation.py | cmp - benchmarks/results/field-ablation.json
```

### Reprodução das medições e da revisão de registos

A [prova de revisão](keyed-plan.json), a [transferência para seis disciplinas](commerce-plan.json) e o [ensaio de medidas explícitas](units-plan.json) reutilizam os ficheiros locais de Global-MMLU, Belebele, Tatoeba, FLORES e EAC descritos neste documento. Não houve nova aquisição de pesos ou conteúdos. A opção de investigação do MiniLM está limitada às pastas temporárias do ensaio. Os dados privados e as previsões por linha continuam em `artifacts/benchmarks/v1/mmlu`. As provas publicáveis contêm contagens, tempos e impressões digitais. O leitor de medidas só pede identificador, disciplina e enunciado aos ficheiros Global-MMLU. O leitor das seis disciplinas usa também as alternativas.

Para confirmar os recibos locais, usar o Python do projeto com o mesmo inventário de pacotes, afinidade herdada e revisões originais. A reprodução em Python de um motor antigo exige os ficheiros desse motor. Os avaliadores ficam em `benchmarks` e conferem os respetivos planos antes de pontuar.

```sh
set -eo pipefail
P="$PWD/artifacts/benchmarks/v1/mmlu"
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/empty-preview" TMPDIR="$P"
export OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-7x4_9tsa/source/src:benchmarks"
export MODEL_POOL_CONSUMER=catalog-review
unshare --map-current-user --net .venv/bin/python benchmarks/keyed_score.py | cmp - benchmarks/results/keyed.json
unshare --map-current-user --net .venv/bin/python benchmarks/keyed_guard.py | cmp - benchmarks/results/keyed-guard.json
export MODEL_POOL_CONSUMER=parallel-catalogue
unshare --map-current-user --net .venv/bin/python benchmarks/commerce_score.py | cmp - benchmarks/results/commerce.json
unshare --map-current-user --net .venv/bin/python benchmarks/commerce_audit.py | cmp - benchmarks/results/commerce-audit.json
unshare --map-current-user --net .venv/bin/python benchmarks/heading_audit.py | cmp - benchmarks/results/heading-audit.json
```

O [leitor de medidas](units_read.py) reutiliza o PyArrow do ambiente Q05 apenas na preparação. Os pedidos de inferência e a pontuação usam o ambiente próprio do MCP. Os comandos seguintes partem do mesmo diretório com os limites acima.

```sh
export MODEL_POOL_CONSUMER=measure-check
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-ooqkcmh8/source/src:benchmarks"
PYTHONPATH="$PYTHONPATH:$PWD/artifacts/benchmarks/v1/Q05/reader/lib/python3.12/site-packages" unshare --map-current-user --net .venv/bin/python benchmarks/units_read.py | cmp - "$P/units.json"
unshare --map-current-user --net .venv/bin/python benchmarks/units_score.py | cmp - benchmarks/results/units.json
unshare --map-current-user --net .venv/bin/python benchmarks/units_audit.py | cmp - benchmarks/results/units-audit.json
unshare --map-current-user --net .venv/bin/python benchmarks/historical_units.py
```

Em nova cópia de trabalho, preparar a entrada local com o leitor e conservar o plano fixado. O [executor](units_trial.py) com `run` exige que a pasta de resultados ainda não exista. Os pedidos alterados trabalham sobre cópias em memória. Os originais continuam intactos. Inspecionar qualquer divergência antes de interpretar as métricas.

### Q03 · Verificação suplementar das origens

Na revisão de 19 de dezembro, o [projeto TSB-AD](https://github.com/TheDatumOrg/TSB-AD) distingue a licença da preparação dos dados das [condições de cada origem](https://thedatumorg.github.io/TSB-AD/). A página do [autor de UCR](https://wu.renjie.im/research/anomaly-benchmarks-are-flawed/) identifica o arquivo. Para IOPS, o catálogo aponta para [iopsai/iops](https://github.com/iopsai/iops). Há uma [licença MIT](https://github.com/NetManAIOps/KPI-Anomaly-Detection/blob/master/LICENSE) no repositório diferente de NetManAIOps, com objeto Git `99adcc2efc252a14a3479a6fa11065bcad13b2e1`. Falta demonstrar que cobre as observações adaptadas das 17 séries no índice. Também não se confirmou a permissão de reutilização das observações de [WSD](https://github.com/alumik/AnoTransfer-data) e [NEK](https://github.com/CSTCloudOps/datasets). O [Telemanom](https://github.com/khundman/telemanom) refere Apache 2.0 para o projeto. O inventário TSB-AD identifica Caltech para a telemetria SMAP e MSL. Nenhuma destas verificações alterou as permissões registadas, os dados adquiridos ou a contagem de séries pontuadas.

### Alterações de escala em traduções

O [plano suplementar](scale-plan.json) usa os mesmos ficheiros do Global-MMLU anteriores. O [leitor](scale_read.py) exclui as 20 disciplinas usadas nas três experiências anteriores, os enunciados coincidentes com essas disciplinas e os textos já selecionados no primeiro ensaio de medidas. As alterações só afetam as cópias em memória. O [executor](scale_trial.py) usa o mesmo consumidor `measure-check` da comparação original, que faz parte da impressão digital do motor. Para conferir os recibos, partir da raiz do projeto.

```sh
set -eo pipefail
P="$PWD/artifacts/benchmarks/v1/mmlu"
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/empty-preview" TMPDIR="$P"
export MODEL_POOL_CONSUMER=measure-check OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-ooqkcmh8/source/src:benchmarks"
PYTHONPATH="$PYTHONPATH:$PWD/artifacts/benchmarks/v1/Q05/reader/lib/python3.12/site-packages" unshare --map-current-user --net .venv/bin/python benchmarks/scale_read.py | cmp - "$P/scale.json"
unshare --map-current-user --net .venv/bin/python benchmarks/scale_score.py | cmp - benchmarks/results/scale.json
unshare --map-current-user --net .venv/bin/python benchmarks/scale_audit.py | cmp - benchmarks/results/scale-audit.json
```

### Previsão regional mensal com dados NOAA

NOAA National Centers for Environmental Information, [nClimDiv](https://www.ncei.noaa.gov/pub/data/cirs/climdiv/), edição de 7 de dezembro de 2026. A [política de dados abertos do NCEI](https://www.ncei.noaa.gov/sites/default/files/2023-12/NCEI%20PD-10-2-02%20-%20Open%20Data%20Policy%20Signed.pdf) identifica os dados ambientais federais como de domínio público nos Estados Unidos. A seleção de regiões e os cálculos pertencem ao ensaio do Model Pool. As séries são médias regionais de temperatura em graus Fahrenheit e totais mensais regionais de precipitação em polegadas. As previsões são retrospetivas sobre uma versão publicada das observações.

O [plano fixado](climate-plan.json) contém os nomes e os hashes da [temperatura](https://www.ncei.noaa.gov/pub/data/cirs/climdiv/climdiv-tmpcst-v1.0.0-20261207), da [precipitação](https://www.ncei.noaa.gov/pub/data/cirs/climdiv/climdiv-pcpnst-v1.0.0-20261207) e do [dicionário](https://www.ncei.noaa.gov/pub/data/cirs/climdiv/state-readme.txt). Os ficheiros locais `temperature`, `rain` e `state-readme.txt` ocupam 2 528 829 bytes na pasta do ensaio. A retenção local T3 inclui as entradas e as previsões necessárias à auditoria. Para repetir a verificação, usar o mesmo ambiente e a mesma afinidade do processo inicial.

```sh
set -eo pipefail
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/empty-preview"
export TMPDIR="$PWD/artifacts/benchmarks/v1/climate" MODEL_POOL_CONSUMER=regional-series
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-ooqkcmh8/source/src:benchmarks"
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/climate_score.py | cmp - benchmarks/results/climate.json
unshare --map-current-user --net .venv/bin/python benchmarks/climate_audit.py | cmp - benchmarks/results/climate-audit.json
```

O [executor](climate_trial.py) usa `pin` para criar o plano e `run` para recolher previsões numa pasta nova. O histórico de 18 anos acompanha o pedido. A capacidade é o máximo dos primeiros 18 anos e serve para verificar a dependência entre previsão e planeamento. O relatório pontua apenas as previsões. Os resultados de região ficam como diagnósticos correlacionados.

#### Mediana longa e histórico de treino

O [ensaio histórico](calendar-switch-plan.json) usa os mesmos dois ficheiros nClimDiv nas datas de 1922 a 1999. Reutiliza os arquivos mensais e trimestrais do [M4](m4-files.json) de Makridakis, Spiliotis e Assimakopoulos, via Monash Time Series Forecasting Repository, CC BY 4.0. O leitor usa `records` sem conversão numérica dos alvos oficiais. Os recibos anteriores de Portugal e restantes países da UE identificam os ficheiros Eurostat usados na [reprodução de escolhas](calendar-design.json).

Com o ambiente da secção anterior e os recibos locais, os dois últimos comandos repetem as verificações de componentes com quatro processos. O código de seleção do ensaio com `pin` e `run` usa um processo. A aquisição e a inferência continuam separadas.

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/calendar_replay.py | cmp - benchmarks/results/calendar.json
unshare --map-current-user --net .venv/bin/python benchmarks/calendar_switch.py score | cmp - benchmarks/results/calendar-switch.json
unshare --map-current-user --net .venv/bin/python benchmarks/calendar_audit.py | cmp - benchmarks/results/calendar-audit.json
unshare --map-current-user --net .venv/bin/python benchmarks/calendar_controls.py | cmp - benchmarks/results/calendar-controls.json
```

### Reproduzir o controlo de unidades compostas

Os dois relatórios de [reprodução](pressure_replay.py) usam as propostas privadas anteriores ao veto nos ensaios de medidas e de escala. As capturas do motor anteriores e posteriores à alteração estão identificadas pelos dois recibos de instalação. Para conferir as contagens sem nova inferência, usar a raiz do projeto.

```sh
set -eo pipefail
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/empty-preview" TMPDIR="$PWD/artifacts/benchmarks/v1/mmlu"
export MODEL_POOL_CONSUMER=measure-check OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-ooqkcmh8/source/src:benchmarks"
unshare --map-current-user --net .venv/bin/python benchmarks/pressure_replay.py | cmp - benchmarks/results/pressure-before.json
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-rid4ka_4/source/src:benchmarks"
unshare --map-current-user --net .venv/bin/python benchmarks/pressure_replay.py | cmp - benchmarks/results/pressure-after.json
```

Para executar a [prova sintética](pressure_probe.py) no mesmo ambiente, utilizar `unshare --map-current-user --net .venv/bin/python benchmarks/pressure_probe.py` com cada um dos caminhos de motor anteriores. O ensaio usa E5 com e sem controlo, com o mesmo armazenamento temporário de investigação das provas de medidas. As durações e os picos de memória variam. Os testes comparam as propostas, os índices de linha e os controlos de recusa. Os dois recibos da matriz reduzida, [antes](results/delivery-transfer20.json) e [depois](results/delivery-pressurefix.json), distinguem o código apesar da mesma versão declarada.

### Turismo e custo da previsão

O [plano suplementar](tourism-plan.json) usa os arquivos [Tourism Monthly](https://zenodo.org/records/4656096) e [Tourism Quarterly](https://zenodo.org/records/4656093) de Godahewa, Bergmeir, Webb, Hyndman e Montero-Manso, Monash Time Series Forecasting Repository, sob [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Estudo original de Athanasopoulos, Hyndman, Song e Wu, [The tourism forecasting competition](https://doi.org/10.1016/j.ijforecast.2010.04.009). Para o ensaio local reduzimos o horizonte de dois anos ao primeiro semestre e restringimos o histórico aos últimos 18 anos de treino. A comparação usa as métricas locais. Não equivale à classificação da competição.

Os ZIP originais `tourism_monthly_dataset.zip` e `tourism_quarterly_dataset.zip` ficaram em `artifacts/benchmarks/v1/tourism` sob os nomes `monthly.zip` e `quarterly.zip`. Verificámos os MD5 publicados e fixámos os SHA-256. A triagem usa ainda M3 mensal e M4 de igual frequência do [inventário anterior](m4-files.json). O [executor](tourism_trial.py) tem os modos `probe`, `pin` e `run`. Os dois últimos criam ficheiros exclusivos. O pontuador verifica os recibos e reconstrói as escolhas antes de interpretar os valores futuros. Para repetir a avaliação com as previsões locais seladas, usar o seguinte comando na raiz do projeto.

```sh
set -eo pipefail
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/empty-preview"
export TMPDIR="$PWD/artifacts/benchmarks/v1/tourism" MODEL_POOL_CONSUMER=visitor-series
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-cdydj928/source/src:benchmarks"
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/tourism_score.py | cmp - benchmarks/results/tourism.json
unshare --map-current-user --net .venv/bin/python benchmarks/tourism_audit.py | cmp - benchmarks/results/tourism-audit.json
```

### Densidade de correspondências entre listas

O [diagnóstico de divergências](field_disagreement.py) reutiliza as listas anteriores do Belebele e do Global-MMLU. A [prova suplementar](density-design.json) usa os mesmos ficheiros públicos [Global-MMLU](https://huggingface.co/datasets/CohereLabs/Global-MMLU/tree/0e619dbeb34206cd48705a1a0ea7fb21cae09993), CohereLabs, Apache 2.0. O [plano](density-plan.json) fixa as oito disciplinas, os hashes dos dados e as duas revisões dos codificadores. Selecionámos e reordenámos as linhas e as alternativas. Os identificadores e as soluções ficam fora dos pedidos. Os enunciados não entram na comparação dos campos pelos modelos. O diagnóstico numérico posterior à inferência usa os enunciados locais.

Para uma nova recolha, `density_trial.py read` usa o leitor PyArrow 26.0.1 do projeto e grava apenas identificadores, temas, enunciados e alternativas. As fases `pin` e `run` usam a instalação normal do projeto, E5 local e MiniLM no armazenamento de investigação. Criam os recibos em caminhos novos. Não invocar sobre a recolha existente. Para recontar sem pesos nem leitura de Parquet, usar os registos locais.

```sh
set -eo pipefail
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/empty-preview"
export TMPDIR="$PWD/artifacts/benchmarks/v1/mmlu" MODEL_POOL_CONSUMER=sparse-matching
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-cdydj928/source/src:benchmarks"
export OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/field_disagreement.py | cmp - benchmarks/results/field-disagreement.json
unshare --map-current-user --net .venv/bin/python benchmarks/density_score.py | cmp - benchmarks/results/density.json
unshare --map-current-user --net .venv/bin/python benchmarks/density_audit.py | cmp - benchmarks/results/density-audit.json
```

O [diagnóstico de listas completas](field_frontier.py) reconta controlos sobre os mesmos registos e requer os mesmos recibos privados. Com o ambiente da secção anterior, executar `unshare --map-current-user --net .venv/bin/python benchmarks/field_frontier.py | cmp - benchmarks/results/field-frontier.json`.

### Segundo índice de imagens de M02

O [diagnóstico de contribuição](image_contribution.py) conserva o primeiro índice e a interrupção. Para a [prova de desempate](image-ties-plan.json) usámos as posições 257 a 512 das 857 imagens de licença 4 em ordem de SHA-256, sem repetir o primeiro índice. As imagens do [COCO 2017](#m02--coco-2017) já foram objeto da prova de deteção. Mantêm-se o inventário e as condições de [atribuição de cada imagem](coco-files.json). Os dois índices partilham a fonte. É uma nova seleção de imagens para recuperação e não uma origem independente para promoção.

O [executor](image_ties.py) reutiliza as medições de `image_index.py` com as verificações de recusa de `image_index_resume.py`. As ações `pin` e `run` destinam-se a uma recolha nova. Os dois comandos seguintes conferem as medições guardadas sem descarregar ficheiros nem executar modelos.

```sh
set -eo pipefail
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/empty-preview"
export TMPDIR="$PWD/artifacts/benchmarks/v1/M02" MODEL_POOL_CONSUMER=image-index
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-cdydj928/source/src:benchmarks"
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/image_contribution.py | cmp - benchmarks/results/image-contribution.json
unshare --map-current-user --net .venv/bin/python benchmarks/image_ties.py score | cmp - benchmarks/results/image-ties.json
```

A [reprodução no primeiro índice](image_ties_replay.py) preserva as previsões históricas. O [exemplo de consumo](image_example.py) também requer os pesos locais para a demonstração com cinco ficheiros. Os testes usam apenas autorizações temporárias. Partindo do ambiente da secção anterior, a comparação dos recibos é feita com os comandos abaixo.

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/image_ties_replay.py | cmp - benchmarks/results/image-ties-replay.json
PYTHONPATH="$PYTHONPATH:$PWD" MODEL_POOL_CONSUMER=photo-library unshare --map-current-user --net .venv/bin/python benchmarks/image_example.py | cmp - benchmarks/results/image-example.json
```

### Transferência da pesquisa visual para Open Images

A [página oficial de distribuição](https://storage.googleapis.com/openimages/web/download_v7.html) identifica o inventário de validação de abril de 2018, as anotações humanas v5 ao nível da imagem para categorias com caixas e a tabela de nomes v7. O [inventário local](open-image-files.json) fixa as três versões dos objetos Google Cloud Storage pelo número de geração e SHA-256. A [ficha de licenças](https://storage.googleapis.com/openimages/web/factsfigures_v7.html#licenses) indica Google LLC, CC BY 4.0 para as anotações. O fornecedor não garante os direitos de cada fotografia. Verificámos nos metadados de cada entrada selecionada o endereço CC BY 2.0, o autor, o perfil e a correspondência entre a página Flickr e a fotografia original. A verificação limita-se aos registos da distribuição. Guardámos localmente a atribuição integral, incluindo títulos e ligações, em `validation-images-with-rotation.csv`. O Git recebe identificadores e hashes, sem fotografias nem perfis pessoais. As cópias JPEG da [CVDF](https://github.com/cvdfoundation/open-images-dataset) têm no máximo 1 024 píxeis no lado maior.

O [seletor](open_image_source.py) ordena os 41 620 registos pelo SHA-256 de `visual-transfer/v1/<ImageID>`. Exclui 92 com dados de origem ou atribuição insuficientes, quatro por coincidência do identificador Flickr com a validação COCO, 5 783 com rotação desconhecida ou diferente de zero e 20 039 repetições de perfil de autor ou fotografia. Mantém os primeiros 256 dos 15 702 elegíveis. O conjunto tem 256 hashes distintos, nenhum igual aos 5 000 JPEG de COCO. Estas verificações não excluem cópias com outro identificador e transformação, nem sobreposição com o treino dos fornecedores.

Esta é uma extensão de pesquisa de imagens. A deteção oficial de M02 continua separada. O [plano suplementar](open-image-plan.json) congela os pedidos, pesos, limites, avaliador e consumidor antes da leitura dos rótulos positivos. A área local é `artifacts/benchmarks/v1/open-images` no volume interno do projeto. É material de investigação do Model Pool MCP, conservado para auditoria e repetição. A reversão consiste em voltar ao consumidor anterior. Não instalar pesos nem alterar o perfil normal.

Para reproduzir, guardar os três objetos indicados em `files` pelos nomes de ficheiro e os JPEG em `photos/<ImageID>.jpg` sob a área local. Conferir os hashes antes de iniciar. São também necessários o arquivo de anotações COCO para conferir as identidades Flickr e os dois modelos já instalados. A leitura da folha de resultados usa o selo original. A recolha recusa uma pasta de previsões existente e só deve ser executada numa cópia nova com o mesmo ambiente.

```sh
export MODEL_POOL_HOME="$PWD/artifacts/benchmarks/v1/empty-preview"
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-cdydj928/source/src:benchmarks:$PWD" MODEL_POOL_CONSUMER=image-index
export TMPDIR="$PWD/artifacts/benchmarks/v1/open-images"
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/open_image_source.py inventory | cmp - benchmarks/open-image-files.json
# Apenas numa cópia com a pasta de previsões ainda por criar
unshare --map-current-user --net .venv/bin/python benchmarks/open_image_trial.py run
# Conferência sem voltar a executar os modelos
unshare --map-current-user --net .venv/bin/python benchmarks/open_image_score.py | cmp - benchmarks/results/open-image.json
unshare --map-current-user --net .venv/bin/python benchmarks/open_image_audit.py | cmp - benchmarks/results/open-image-audit.json
```

A igualdade byte a byte da pontuação refere-se à reprodução do mesmo selo local. Uma execução nova terá novos tempos e novo selo.

### Caixas no Open Images

Usei as mesmas 256 imagens do ensaio de pesquisa. O [plano de deteção](open-boxes-plan.json) acrescenta o [CSV oficial de caixas v5](https://storage.googleapis.com/openimages/v5/validation-annotations-bbox.csv), geração `1557303844893197`, 25 105 048 bytes, Google LLC, CC BY 4.0. As categorias previstas na fase de pesquisa já eram conhecidas. As coordenadas de referência foram abertas depois de seladas as novas deteções. Esta população conta como repetição no registo.

Seguindo a distinção do [guia de avaliação](https://storage.googleapis.com/openimages/web/evaluation.html) entre ausência verificada e falta de anotação, o avaliador ignora previsões sem uma caixa anotada dessa categoria na imagem nem confirmação negativa. Fixámos a interseção exata por nome inglês em minúsculas com as 80 categorias do modelo. São 64 nomes comuns. Não se associam sinónimos nem se propagam categorias pela hierarquia. Usamos a regra de M02 para os grupos, com uma análise suplementar que exclui o par imagem e classe por inteiro se contiver um grupo. As áreas de referência são as dos retângulos. O F1 adaptado não é a pontuação oficial.

O ambiente é o da secção anterior. Guardar o CSV em `$TMPDIR/validation-annotations-bbox.csv`. A conferência exige as previsões locais seladas de pesquisa e deteção. A revisão COCO requer também as previsões originais de M02. No selo original, `open_box_score.py` interrompe a avaliação com `Trace and parity`. O diagnóstico exige essa falha, conserva as respostas originais, verifica os tempos e os rastos e usa as funções de pontuação congeladas. A repetição da paridade faz novas chamadas com os mesmos pesos e é avaliada à parte.

```sh
# Recolha apenas em cópia sem a pasta boxes
unshare --map-current-user --net .venv/bin/python benchmarks/open_boxes.py run
# Conferências dos selos existentes
unshare --map-current-user --net .venv/bin/python benchmarks/open_box_diagnostic.py | cmp - benchmarks/results/open-boxes.json
unshare --map-current-user --net .venv/bin/python benchmarks/box_replay.py | cmp - benchmarks/results/box-replay.json
# Repetição separada das recusas com modelos
unshare --map-current-user --net .venv/bin/python benchmarks/open_box_parity.py | cmp - benchmarks/results/open-box-parity.json
```

### Repetição das pesquisas sem correspondência

O [plano](no-match-plan.json) fixa as 256 fotografias anteriores, os selos originais, o hardware, os fornecedores, as instruções PT e EN, os limites de execução e as posições de controlo. O teste conserva os recibos anteriores em `open-images/boxes`. Também exige as revisões locais do GLiNER e do seu codificador para o controlo bilingue. A reprodução do risco observado usa ainda as anotações e as previsões locais do COCO. Não há aquisição durante as provas.

```sh
export PYTHONPATH=$PWD/artifacts/benchmarks/offline-full-gvp7rc0y/source/src:benchmarks:$PWD
export MODEL_POOL_HOME=$PWD/artifacts/benchmarks/v1/empty-preview MODEL_POOL_CONSUMER=image-index
export TMPDIR=$PWD/artifacts/benchmarks/v1/nomatch
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
# Conferir as observações originais e a repetição, sem executar os modelos
unshare --map-current-user --net .venv/bin/python benchmarks/empty_risk.py | cmp - benchmarks/results/empty-risk.json
unshare --map-current-user --net .venv/bin/python benchmarks/no_match_audit.py | cmp - benchmarks/results/no-match-audit.json
# Nova recolha apenas numa cópia com a pasta nomatch criada e sem checks
unshare --map-current-user --net .venv/bin/python benchmarks/no_match_trial.py run
```

Uma nova execução mede outros tempos e gera outros selos. A auditoria compara os resumos com os registos individuais da mesma execução. Conservar cada par em separado e usar a versão de código indicada para cada ensaio histórico.

### Entidades em inglês e português

O [diagnóstico de lacunas](entity-gaps-plan.json) usa os mesmos lotes e a mesma divisão de teste de R02. O [plano suplementar](entity-validation-plan.json) cobre os cinco ficheiros `dev.txt` de [CrossNER, Liu e colaboradores](https://github.com/zliucr/CrossNER/tree/2e7ba2a7798c961e3f29fbc51252c5a8d40224bf/ner_data). A revisão, a licença MIT e os cinco domínios mantêm-se. Excluir CoNLL. Cada ficheiro fica em `artifacts/benchmarks/v1/R02/<domínio>-dev.txt`. Os hashes estão no plano. O inventário anterior mantém a definição de etiquetas e os ficheiros de treino e teste. O pedido estruturado usa inglês e os dois pedidos de paridade usam português e inglês.

A transferência para português utiliza os dados de Tedeschi e Navigli (2022), [MultiNERD, ficha e licença da revisão](https://huggingface.co/datasets/Babelscape/multinerd/blob/2814b78e7af4b5a1f1886fe7ad49632de4d9dd25/README.md), CC BY-NC-SA 4.0, apenas para investigação local não comercial. A ficha indica anotação automática e identifica as 15 classes. A [publicação dos autores](https://github.com/Babelscape/multinerd) descreve os géneros Wikipédia e Wikinotícias. A distribuição não fornece grupos de artigos nem garante a variedade regional do português. Os resultados medem concordância com estas anotações. Não redistribuir frases, dicionários, excertos ou previsões por frase.

O [inventário PT](multinerd-pt-files.json) fixa hashes e dimensões. O [plano PT](multinerd-pt-plan.json) fixa a ordem, a comparação principal, os limites, os pesos, os adaptadores e o avaliador. Preservam-se as etiquetas em inglês para o mesmo modelo multilingue. Os textos físicos, as posições e as classes são determinados localmente. As palavras originais são unidas por um espaço. Uma etiqueta I sem antecessora contígua da mesma classe inicia uma entidade. A fase administrativa obteve 54,6 MB do Hub, antes da inferência, além de 908 753 bytes da divisão de desenvolvimento inglesa pelo GitHub.

```sh
P=$PWD/artifacts/benchmarks/v1/R02
export HF_HOME="$P/hf" HF_HUB_DISABLE_IMPLICIT_TOKEN=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_XET=1
hf download Babelscape/multinerd README.md train/train_pt.jsonl val/val_pt.jsonl test/test_pt.jsonl \
  --repo-type dataset --revision 2814b78e7af4b5a1f1886fe7ad49632de4d9dd25 --local-dir "$P/multinerd"
export MODEL_POOL_HOME=$PWD/artifacts/store TMPDIR="$P" MODEL_POOL_CONSUMER=entity-review
export OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
export PYTHONPATH=$PWD/artifacts/benchmarks/offline-full-gvp7rc0y/source/src:benchmarks:$PWD
unshare --map-current-user --net .venv/bin/python benchmarks/entity_gaps.py | cmp - benchmarks/results/entity-gaps.json
unshare --map-current-user --net .venv/bin/python benchmarks/multinerd_pt.py | cmp - benchmarks/multinerd-pt-files.json
# Nova recolha só em cópia sem validation nem multinerd/predictions
unshare --map-current-user --net .venv/bin/python benchmarks/entity_validation.py run
unshare --map-current-user --net .venv/bin/python benchmarks/multinerd_trial.py run
# Avaliação apenas com os respetivos selos completos
unshare --map-current-user --net .venv/bin/python benchmarks/entity_validation_score.py
unshare --map-current-user --net .venv/bin/python benchmarks/multinerd_score.py
```

As duas sessões de cada ensaio usam uma pasta temporária por processo e acesso aos mesmos modelos por referência. Não treinaram pesos. Apenas o consumidor constrói um dicionário a partir das anotações de treino. Os registos privados e selos ficam no projeto sob R02, com retenção para auditoria. Para regressar à configuração anterior basta usar o MCP sem o exemplo. Não há migração de dados, serviço persistente ou integração externa.

### Conferência de lotes de entidades

A prova portuguesa continua associada ao código congelado em `offline-full-gvp7rc0y`. A verificação abaixo usa a correção posterior em `offline-full-nwgk_tif`. O [plano](entity-coverage-plan.json) contém apenas entradas sintéticas e as condições da repetição. Conservar estes resultados separados das medições externas.

```sh
export MODEL_POOL_HOME=$PWD/artifacts/store TMPDIR=$PWD/artifacts/benchmarks/v1/batchproof
export MODEL_POOL_CONSUMER=entity-review OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
export PYTHONPATH=$PWD/artifacts/benchmarks/offline-full-nwgk_tif/source/src:benchmarks:$PWD
unshare --map-current-user --net .venv/bin/python benchmarks/entity_coverage.py run
```

A execução volta a medir tempos. A comparação exige os mesmos estados e posições dos [controlos registados](results/entity-coverage.json). Para reproduzir as falhas com respostas simuladas, usar os testes da árvore atual e alternar a primeira pasta de `PYTHONPATH` entre as duas fontes acima.

```sh
PYTHONPATH=$PWD/artifacts/benchmarks/offline-full-nwgk_tif/source/src:$PWD/tests \
  unshare --map-current-user --net .venv/bin/python -m unittest test_entity_spans test_no_matches
```

Os dados e as instalações de prova continuam no armazenamento interno do projeto. Preservar os recibos e as versões para conferência. A reversão da instalação foi ensaiada no ambiente temporário da prova.

### Orçamento de revisão das entidades

O [plano suplementar](entity-queue-plan.json) congela a ordem, os três limites e o código de revisão. O ensaio inglês requer o agregado de validação e os 23 registos locais de grupos. Para português o avaliador exige a conclusão da inferência, o selo e o agregado `results/multinerd-pt.json`. Nenhuma estratégia recebe as classes de referência ao ordenar as propostas.

```sh
export PYTHONPATH=$PWD/src:benchmarks:$PWD
unshare --map-current-user --net .venv/bin/python benchmarks/entity_queue.py en | cmp - benchmarks/results/entity-queue-en.json
# Após verificar o agregado português
unshare --map-current-user --net .venv/bin/python benchmarks/entity_queue.py pt
```

Cada ordem deve reproduzir na totalidade os acertos e erros do preenchimento integral ao retirar o limite. Um desvio bloqueia a avaliação.

## Diagnóstico bilingue do planeador

Reutiliza a cópia local de [Tatoeba PT e EN](https://huggingface.co/datasets/mteb/tatoeba-bitext-mining/tree/4f65d2990c55534b6aa84eeb7da78b1f13c97426), CC BY 2.0, verificada por `bitext.py`. A [referência](route-matrix-plan.json), a [versão intermédia](route-replay-plan.json) e a [versão corrigida](route-routing-plan.json) têm o mesmo par, candidatos, orçamentos e modelos. As pastas temporárias tornam visíveis apenas os modelos de cada variante por referências locais. MiniLM continua no armazenamento de investigação e desativado por defeito.

Usar as fontes arquivadas de cada instalação a partir da raiz do projeto. Os comandos não recriam os planos nem escrevem sobre resultados. As durações e a memória variam. Conferir os campos funcionais como em [test_route_matrix.py](test_route_matrix.py).

```sh
(
  export MODEL_POOL_HOME=$PWD/artifacts/store TMPDIR=$PWD/artifacts/benchmarks/v1/routing
  export MODEL_POOL_CONSUMER=search-check OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
  run_local_route() {
    PYTHONPATH=$PWD/artifacts/benchmarks/offline-full-"$1"/source/src:benchmarks:$PWD \
      unshare --map-current-user --net .venv/bin/python "${@:2}"
  }
  run_local_route nwgk_tif benchmarks/route_matrix.py run
  run_local_route m7zec8bu benchmarks/route_replay.py run
  run_local_route rtvd889q - <<'PY'
import route_replay as r
with r.patch.multiple(r.trial, PLAN=r.HERE/"route-routing-plan.json", plan=r.plan):
    output = r.asyncio.run(r.trial.run())
print(r.json.dumps(output, sort_keys=True, allow_nan=False, indent=2))
PY
)
```

## Encontrar uma passagem do Belebele

O [plano de pesquisa](passage-plan.json) reutiliza os dois ficheiros de Bandarkar e colaboradores em [português e inglês](#perguntas-paralelas-do-belebele), CC BY-SA 4.0. Das 900 perguntas por idioma, a primeira pergunta por ligação distinta, por ordem de hash, fornece 48 pares. Cada tradução concorre contra os sete textos de outras ligações com maior BM25 no respetivo idioma. Cada língua tem os seus próprios distratores. Só entram no MCP a pergunta e oito passagens permutadas. As opções, os identificadores e a resposta de referência ficam de fora. A métrica verifica a recuperação da fonte indicada e admite a possibilidade de outras passagens relevantes.

Uma sessão stdio por idioma, em paralelo, com rotação dos quatro métodos e os mesmos limites por pedido. O [consumidor de revisão](passage-review-plan.json) foi fixado com a execução em curso, antes de consultar as classificações. A comparação por votos usa resultados já produzidos. Os dois idiomas são traduções das mesmas perguntas. Os textos FLORES e perguntas já tinham participado em avaliações de alinhamento. A tarefa difere da prova oficial de compreensão.

A inferência cria uma única vez a pasta privada `artifacts/benchmarks/v1/belebele/retrieval` e recusa sobrescrever resultados. Para reproduzir a pontuação com os dados e pesos locais, a partir da raiz do projeto, usar o seguinte bloco. A última operação também confere o relatório principal.

```sh
(
  set -e
  export MODEL_POOL_HOME=$PWD/artifacts/store TMPDIR=$PWD/artifacts/benchmarks/v1/routing
  export MODEL_POOL_CONSUMER=passage-review OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
  export PYTHONPATH=$PWD/artifacts/benchmarks/offline-full-rtvd889q/source/src:benchmarks:$PWD
  cd_path=artifacts/benchmarks/v1/belebele
  test "$(cat "$cd_path/retrieval.sha")" = "$(sha256sum "$cd_path/retrieval/seal" | cut -d' ' -f1)"
  unshare --map-current-user --net .venv/bin/python benchmarks/passage_score.py | cmp - benchmarks/results/passage.json
  unshare --map-current-user --net .venv/bin/python benchmarks/passage_review.py score | cmp - benchmarks/results/passage-review.json
)
```

O [limite de estabilidade](passage-bound-plan.json) e o [consumidor de revisão](passage-review-plan.json) foram fixados durante a recolha, antes de consultar as classificações. A primeira regra só utiliza os votos BM25 e E5. A terceira votação serve depois para verificar as previsões de estabilidade. No mesmo ambiente do bloco acima, o comando `unshare --map-current-user --net .venv/bin/python benchmarks/passage_bound.py score` reproduz o [relatório](results/passage-bound.json).

### Confirmação em passagens diferentes

O [segundo plano](peer-passages-plan.json) elimina qualquer ligação cuja passagem tenha figurado como fonte ou alternativa no primeiro ensaio de 48 perguntas, em qualquer dos idiomas. Das 488 ligações restaram 276 elegíveis em português e 265 em inglês, com 192 em comum. O ensaio usa todas as 192 nas duas línguas. A escolha de sete alternativas por BM25 faz-se sobre as outras 191 fontes de cada idioma. Não há atribuição regional do português. Os distratores dentro desta nova amostra podem repetir-se. Esta escolha permite verificar a transferência entre perguntas da mesma origem, com uma população diferente da primeira.

Cada sessão pede uma pré-visualização e uma análise cooperativa por pergunta. O [consumidor](../examples/peer_review.py) usa só os votos disponíveis no momento de propor a leitura. A hipótese principal exige que o custo ponderado desça e a cobertura suba ao admitir a confirmação do E5 pelo MiniLM, com precisão de pelo menos 98% nos dois idiomas. Os dados privados ficam em `artifacts/benchmarks/v1/belebele/peers`. O comando `benchmarks/campaign.py --local` conta apenas posições de trabalho. O avaliador exige todas as posições e o selo produzido por `peer_passages.py run` antes de calcular o resultado.

Com as mesmas variáveis da reprodução do Belebele, verificar a segunda recolha e comparar com o [agregado publicado no projeto](results/peer-passages.json).

```sh
study=artifacts/benchmarks/v1/belebele
test "$(cat "$study/peers.sha")" = "$(sha256sum "$study/peers/seal" | cut -d' ' -f1)"
unshare --map-current-user --net .venv/bin/python benchmarks/peer_passages_score.py | cmp - benchmarks/results/peer-passages.json
```

### Conferir a transferência do reconhecimento de entidades

A recolha portuguesa terminou com 140 grupos. Depois do [plano de avaliação](multinerd-pt-plan.json), os diagnósticos de concentração e filtragem reutilizaram os mesmos registos locais. Os agregados deixam de fora as formas de superfície, os textos e os vocabulários. Para reproduzir os quatro relatórios a partir da raiz, manter o motor específico da experiência e o ambiente de projeto.

```sh
(
  set -e
  export MODEL_POOL_HOME=$PWD/artifacts/store TMPDIR=$PWD/artifacts/benchmarks/v1/R02
  export MODEL_POOL_CONSUMER=entity-review OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
  export PYTHONPATH=$PWD/artifacts/benchmarks/offline-full-gvp7rc0y/source/src:benchmarks:$PWD
  study=artifacts/benchmarks/v1/R02/multinerd
  test "$(cat "$study/trial.sha")" = "$(sha256sum "$study/predictions/seal" | cut -d' ' -f1)"
  unshare --map-current-user --net .venv/bin/python benchmarks/multinerd_score.py | cmp - benchmarks/results/multinerd-pt.json
  unshare --map-current-user --net .venv/bin/python benchmarks/entity_queue.py pt | cmp - benchmarks/results/entity-queue-pt.json
  unshare --map-current-user --net .venv/bin/python benchmarks/entity_concentration.py | cmp - benchmarks/results/entity-concentration.json
  unshare --map-current-user --net .venv/bin/python benchmarks/entity_shortlist.py | cmp - benchmarks/results/entity-shortlist.json
)
```

## Pesquisa de fontes em português por título e por parágrafo

O [FaQuAD de Sayama e colaboradores](https://github.com/liafacom/faquad/tree/6ad978f20672bb41625b3b71fbe4a88b893d0a86) disponibiliza os ficheiros em [CC BY 4.0](https://github.com/liafacom/faquad/blob/6ad978f20672bb41625b3b71fbe4a88b893d0a86/LICENSE.txt). A [ficha de distribuição](https://huggingface.co/datasets/eraldoluis/faquad/blob/205ba826a2282a4a5aa9bd3651e55ee4f2da1546/README.md) confirma as divisões. O [plano](faquad-plan.json) usa os 211 parágrafos de `data/train.json` apenas para pesquisa e os 38 parágrafos e 63 perguntas de `data/dev.json` para a prova. As perguntas de treino e as respostas textuais ficam fora dos pedidos. O parágrafo de origem serve de referência após o selo das previsões. Os dados privados do projeto ficam em `artifacts/benchmarks/v1/faquad`. Guardar nessa pasta os dois ficheiros de dados pelo nome final e `LICENSE.txt`. A adaptação compara fontes em português do Brasil.

O [pt-image-ir-dataset de Duarte, Campos, Proença e Branco](https://doi.org/10.5281/zenodo.15566573) indica [CC BY 4.0](https://github.com/LIAAD/pt-image-ir-dataset/blob/29b4cfcf05414992807b712d6c475be5153f6429/LICENSE). A [descrição](https://github.com/LIAAD/pt-image-ir-dataset/blob/29b4cfcf05414992807b712d6c475be5153f6429/README.md) indica 4 678 artigos e 42 333 imagens. A revisão do [plano](title-retrieval-plan.json) contém 4 743 identificadores de artigo, 4 603 endereços de artigo, 4 037 títulos distintos após aparar espaços, 42 920 identificadores de imagem e 44 290 associações. As listas cobrem os mesmos 42 920 identificadores. Foram agrupados os artigos com título idêntico, reunindo as referências às imagens. Foram guardados `LICENSE`, `README.md` e os quatro ficheiros de `data/` pelo nome final em `artifacts/benchmarks/v1/pt-image-ir`. Nenhuma URL de fotografia foi seguida. A língua das consultas é português europeu.

Em cada repositório, verificar a revisão, o tamanho e o identificador Git de cada ficheiro na árvore pública antes de conferir os SHA-256 do plano. Estes ensaios suplementares usam os pesos já disponíveis. Os dados, pedidos e registos por caso ficam em armazenamento privado. A primeira instalação cria os planos com `pin` e as previsões com `run` em diretórios novos. A execução recusa substituir resultados. Reproduzir a pontuação com os planos e ficheiros locais e a versão do motor conferida em [delivery-overrun](results/delivery-overrun.json).

```sh
(
  set -eo pipefail
  export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=passage-review
  export OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
  export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-z9o8y8fu/source/src:benchmarks:$PWD"
  export TMPDIR="$PWD/artifacts/benchmarks/v1/faquad"
  test "$(cat "$TMPDIR/stamp")" = "$(sha256sum "$TMPDIR/predictions/seal" | cut -d' ' -f1)"
  unshare --map-current-user --net .venv/bin/python benchmarks/faquad_score.py | cmp - benchmarks/results/faquad.json
  export TMPDIR="$PWD/artifacts/benchmarks/v1/pt-image-ir"
  test "$(cat "$TMPDIR/stamp")" = "$(sha256sum "$TMPDIR/titles/seal" | cut -d' ' -f1)"
  unshare --map-current-user --net .venv/bin/python benchmarks/title_retrieval_score.py | cmp - benchmarks/results/title-retrieval.json
)
```

O [AIA-BDE](https://github.com/NLP-CISUC/AIA-BDE) constitui outra fonte potencial em português europeu. A descrição consultada não esclareceu a licença do corpus de perguntas e reformulações. O ensaio fica pendente, sem aquisição dos exemplos.

## Confirmação de fontes com limite lexical

O [plano](support-plan.json) reutiliza o ficheiro local `squad/dev.json` do SQuAD v1.1 de Rajpurkar e colaboradores, CC BY-SA 4.0, para uma nova seleção de perguntas e adaptação à recuperação de passagens. A seleção exclui as 48 perguntas anteriores. Mantém os artigos. A [reanálise](support_replay.py) também requer os recibos anteriores de Belebele, FaQuAD e dos títulos portugueses, com as atribuições e licenças indicadas nas respetivas secções. O motor de cada estudo deve corresponder ao seu recibo. Os nomes de diretório identificam as cópias locais das fontes validadas.

O primeiro ensaio correu `benchmarks/support_trial.py pin` e depois `benchmarks/support_trial.py run` no ambiente isolado abaixo. O plano e a pasta `squad/support` são de criação exclusiva. O selo impresso ficou em `supportlimit/stamp` e os registos de diagnóstico ficaram privados. Recalcular os agregados sem voltar a executar inferência com o [motor verificado](results/delivery-supportlimit.json).

```sh
(
  set -eo pipefail
  export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=passage-review
  export OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
  export TMPDIR="$PWD/artifacts/benchmarks/v1/supportlimit"
  export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-0w38goig/source/src:benchmarks:$PWD"
  test "$(cat "$TMPDIR/stamp")" = "$(sha256sum artifacts/benchmarks/v1/squad/support/seal | cut -d' ' -f1)"
  unshare --map-current-user --net .venv/bin/python benchmarks/support_score.py | cmp - benchmarks/results/support.json
  unshare --map-current-user --net .venv/bin/python benchmarks/support_replay.py | cmp - benchmarks/results/support-replay.json
)
```

## Índice de passagens e confirmação global

Os [índices](index-plan.json) e a [prova com o MCP](global-plan.json) reutilizam o SQuAD v1.1 em CC BY-SA 4.0 e o FaQuAD em CC BY 4.0 identificados acima. A adaptação usa o parágrafo anotado para pontuar a recuperação. Os índices são temporários em memória. Os recibos individuais e selos pertencem ao projeto e ficam nas pastas privadas `squad/index` e `squad/global`. Preservar os recibos originais. A cópia inicial do avaliador de confirmação global com a diferença de perda invertida e os seus relatórios fica em `globalsearch/initial`, excluída do registo atual.

Na recolha do índice, `index_trial.py pin` fixou o plano. Cada combinação de `squad`, `support` e `faquad` com `words` e `expanded` correu num processo próprio, passando o grupo e o método por esta ordem. O comando `seal` precedeu `score`. O [reprodutor](index_snapshot.py) confere os ficheiros do pacote histórico antes de montar temporariamente os caminhos relativos usados pelo avaliador original. O segundo ensaio usou `global_trial.py pin` e `global_trial.py run`, com as revisões locais do E5 e do MiniLM. A [auditoria](question_history.py) inclui o [ensaio de paragem](reading-stop-plan.json) na lista de perguntas anteriores. Reproduzir os agregados a partir da raiz com a cópia do motor de [delivery-supportlimit](results/delivery-supportlimit.json) e os avaliadores atuais.

```sh
(
  set -eo pipefail
  export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=passage-review
  export OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
  export TMPDIR="$PWD/artifacts/benchmarks/v1/globalsearch"
  export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-0w38goig/source/src:benchmarks:$PWD"
  sha256sum --check artifacts/benchmarks/v1/squad/index/stamp
  test "$(cat "$TMPDIR/stamp")" = "$(sha256sum artifacts/benchmarks/v1/squad/global/seal | cut -d' ' -f1)"
  unshare --map-current-user --net .venv/bin/python benchmarks/index_snapshot.py index | cmp - benchmarks/results/index-trial.json
  unshare --map-current-user --net .venv/bin/python benchmarks/index_snapshot.py history | cmp - benchmarks/results/question-history.json
  unshare --map-current-user --net .venv/bin/python benchmarks/global_score.py | cmp - benchmarks/results/global.json
)
```

## Confirmação em documentos com menos candidatos

O [plano](article-cap-plan.json) usa os mesmos artigos do SQuAD v1.1, CC BY-SA 4.0, identificados acima. Cada ficheiro temporário contém um parágrafo por linha. Não se indica ao motor a linha nem a resposta. O módulo [article_cap](article_cap.py) cria uma referência temporária, alterna os três pedidos e testa a recusa após revogação. A comparação é diagnóstica porque a função lexical já tinha processado as perguntas. Os testes com pesos e a reversão da [instalação](results/offline-candidatecap.json) precederam a prova. A pasta de previsões é `artifacts/benchmarks/v1/squad/cap`. A primeira execução usou `pin` e depois `run` em diretórios novos. Reproduzir a pontuação só com o selo final.

```sh
(
  set -eo pipefail
  export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=passage-review
  export OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
  export TMPDIR="$PWD/artifacts/benchmarks/v1/candidatecap"
  export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-16qg4bxo/source/src:benchmarks:$PWD"
  test "$(cat "$TMPDIR/stamp")" = "$(sha256sum artifacts/benchmarks/v1/squad/cap/seal | cut -d' ' -f1)"
  unshare --map-current-user --net .venv/bin/python benchmarks/article_cap_score.py | cmp - benchmarks/results/article-cap.json
)
```

## Pesquisa de passagens científicas

O [SciQ de Johannes Welbl, Nelson F. Liu e Matt Gardner](https://huggingface.co/datasets/allenai/sciq/blob/2c94ad3e1aafab77146f384e23536f97a4849815/README.md) indica [CC BY-NC 3.0](https://creativecommons.org/licenses/by-nc/3.0/). O [estudo](sciq-plan.json) adapta a validação para pesquisa local não comercial. A consulta é a pergunta original e a referência é o texto de apoio, quando existe. Não se medem as escolhas múltiplas originais. A ferramenta administrativa obteve apenas o README e a validação do conjunto público, sem credenciais, com cache privada no projeto. O ficheiro de validação tem 338 503 bytes. O seu SHA-256 coincidiu com o da árvore do repositório. O conjunto de teste fica fora deste ensaio.

```sh
D="$PWD/artifacts/benchmarks/v1/sciq"
env -u HF_TOKEN -u HUGGING_FACE_HUB_TOKEN HF_HOME="$D/hf" HF_HUB_DISABLE_IMPLICIT_TOKEN=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_XET=1 hf download allenai/sciq README.md data/validation-00000-of-00001.parquet --repo-type dataset --revision 2c94ad3e1aafab77146f384e23536f97a4849815 --local-dir "$D" --max-workers 1
```

O [leitor](sciq_read.py) só abre as colunas de pergunta e apoio. Usa o ambiente local de Q05 com PyArrow 26.0.1 num processo isolado. O motor conserva a instalação anterior ao limite de candidatos. O plano e as respostas são de criação exclusiva. O primeiro ensaio usou `sciq_trial.py pin` e `sciq_trial.py run` no ambiente abaixo. As previsões individuais e os registos ficam na pasta privada do conjunto, fora do Git. O avaliador exige a conclusão das quatro sessões, a cobertura das 1 000 perguntas e a correspondência dos hashes. Após o selo, recalcular sem inferência.

```sh
(
  set -eo pipefail
  export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=passage-review
  export OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
  export TMPDIR="$PWD/artifacts/benchmarks/v1/sciq"
  export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-0w38goig/source/src:benchmarks:$PWD"
  test "$(cat "$TMPDIR/stamp")" = "$(sha256sum "$TMPDIR/predictions/seal" | cut -d' ' -f1)"
  unshare --map-current-user --net .venv/bin/python benchmarks/sciq_score.py | cmp - benchmarks/results/sciq.json
  export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-dai_1njc/source/src:benchmarks:$PWD"
  unshare --map-current-user --net .venv/bin/python benchmarks/sciq_support_replay.py | cmp - benchmarks/results/sciq-support.json
)
```

As 113 perguntas sem referência continuam no denominador de cobertura. Só as outras 887 permitem estimar a precisão pontual de recuperação. Os limites de precisão para as mil perguntas tratam todas as escolhas sem julgamento como certas ou erradas nos dois extremos. A pesquisa inicial e a interpretação dos votos pertencem ao consumidor. A experiência não qualifica diretamente uma política do núcleo.

## Identificação da página visível numa aula

Usámos os [diapositivos da primeira aula](https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/resources/mit6_0001f16_lec1/) de Ana Bell, MIT OpenCourseWare, 6.0001, outono de 2016, e o vídeo já inventariado em [OCW](ocw-packets.json). Aplicam-se as condições do [curso](https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/pages/lecture-slides-code/) e da [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), com exceções de terceiros assinaladas no material. Investigação local. Não distribuímos páginas, fotogramas, áudio, transcrições ou texto reconhecido. O [PDF](https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/e921a690079369751bcce3e34da6c6ee_MIT6_0001F16_Lec1.pdf) tem 823 569 bytes. A identidade dos dois ficheiros consta do [plano](screen-review-plan.json).

Em `artifacts/benchmarks/v1/ocw/slides`, o FFmpeg extraiu 87 imagens para `frames/%03d.png` começando em zero, com `-map 0:v:0 -vf "select='gte(t,min(15+30*selected_n,2582.982))',showinfo" -fps_mode passthrough -frames:v 87`. Usámos os primeiros 87 tempos de `show.log` e verificámos o desvio em relação ao ponto médio de cada intervalo. Uma única anotação visual pelo assistente associou cada imagem a uma página de 1 a 35 ou zero quando não havia diapositivo visível. O ficheiro privado `labels.json` ficou fixado antes da pesquisa. O anotador conhecia a sequência da aula. A anotação não é uma referência oficial.

O [primeiro plano](screen-plan.json) ficou interrompido por falta de telemetria numa resposta sem texto. O diagnóstico seguinte separou os picos desconhecidos. O contador de modelos também veio nulo em algumas respostas. Depois de seladas as previsões, o [reprocessamento](screen_replay.py) separou os carregamentos conhecidos das medições ausentes, mantendo o [cálculo original](screen_score.py) e as previsões intactas. O segundo diagnóstico não substitui a interrupção. Ambos ficam fora do registo de promoção.

Para rever a execução guardada, usar a raiz do projeto e a mesma instalação de dependências e pesos do ensaio. A [verificação posterior](screen_trace.py) e o [controlo por idioma](screen_ask.py) usam o novo motor. A primeira tentativa de pré-visualização do controlo falhou antes da inferência por falta de `inputs`. O pedido corrigido envia `inputs={}`.

```sh
export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=lecture-review
export TMPDIR="$PWD/artifacts/benchmarks/v1/ocw/slides"
export OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-16qg4bxo/source/src:benchmarks:$PWD"
unshare --map-current-user --net .venv/bin/python benchmarks/screen_replay.py | cmp - benchmarks/results/screen.json
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-dai_1njc/source/src:benchmarks:$PWD"
unshare --map-current-user --net .venv/bin/python benchmarks/screen_trace.py
unshare --map-current-user --net .venv/bin/python benchmarks/screen_ask.py
```

Os tempos e os picos das novas chamadas variam. O [cliente](screen_trial.py) recusa uma recolha sobre a pasta fechada. As etiquetas entram na pontuação depois da verificação dos selos e da reprodução integral da ordenação.

## Perguntas duplicadas em inglês

Usámos a secção English do CQADupStack de Doris Hoogeveen, Karin Verspoor e Timothy Baldwin, na distribuição BEIR. O [corpus e as consultas](https://huggingface.co/datasets/BeIR/cqadupstack/tree/e84b7220ce5a4e6c49aeb568983b0ec5a7584c2c/english) e os [juízos de relevância](https://huggingface.co/datasets/BeIR/cqadupstack-qrels/tree/13595a9f221256a9a21e91c8b0fed3563382b6a7/english) indicam CC BY-SA 4.0 nas fichas. Para cada contribuição original aplicam-se as [condições da Stack Exchange por data de revisão](https://stackoverflow.com/help/licensing). Uso local. Não publicamos perguntas, títulos, identificadores individuais, juízos ou transcrições das chamadas.

A ferramenta administrativa `hf` obteve os três ficheiros da secção e as duas fichas sem credenciais, com cache interna ao projeto. Conferimos os hashes SHA-256 dos dois Parquet com o inventário LFS e a identidade Git do TSV e dos dois README. O [plano](cqa-plan.json) fixa as revisões e os hashes. O [leitor](cqa_read.py) só lê a consulta ou o título e o identificador, no ambiente local de leitura de Q05. A inferência não recebe identificadores, textos integrais, respostas nem ligações entre perguntas. Os ficheiros das previsões ficam sob `artifacts/benchmarks/v1/cqa-english` como evidência local da equipa do projeto, sem remoção automática.

```sh
D="$PWD/artifacts/benchmarks/v1/cqa-english"
export HF_HOME="$D/hf" HF_HUB_DISABLE_IMPLICIT_TOKEN=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_XET=1
env -u HF_TOKEN -u HUGGING_FACE_HUB_TOKEN hf download BeIR/cqadupstack README.md english/corpus/corpus-00000-of-00001.parquet english/queries/queries-00000-of-00001.parquet --repo-type dataset --revision e84b7220ce5a4e6c49aeb568983b0ec5a7584c2c --local-dir "$D/corpus" --max-workers 1
env -u HF_TOKEN -u HUGGING_FACE_HUB_TOKEN hf download BeIR/cqadupstack-qrels README.md english/test.tsv --repo-type dataset --revision 13595a9f221256a9a21e91c8b0fed3563382b6a7 --local-dir "$D/qrels" --max-workers 1
```

O [cliente](cqa_trial.py) congela a lista de oito títulos por consulta, ordenados por hash antes da entrega ao motor, e faz a recolha em seis servidores stdio separados com armazenamento privado e rede externa desativada. Cada servidor executa as variantes de cada caso em sequência. O primeiro servidor a terminar não altera o plano dos seguintes. O limite de 1 200 s por caso inclui conservadoramente a preparação comum. As consultas são em inglês. Português e inglês designam as instruções de ordenação. Cada caso usa a CLI, dois pedidos `ask` e `preview` e `analyze` nas cinco variantes.

Uma prova sintética com uma ligação fora da lista revelou uma inversão do sinal na estatística de poupança antes de abrir o TSV ou consultar as previsões. O [registo da correção](cqa-correction.json) fixa o [avaliador corrigido](cqa_savings.py) e preserva o [original](cqa_score.py). As contagens de relevância e as condições de passagem mantêm-se. Os [testes](test_cqa.py) comparam as duas funções e só admitem a mudança de sinal das perdas. A prova suplementar permanece diagnóstica.

```sh
export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=duplicate-review
export TMPDIR="$PWD/artifacts/benchmarks/v1/cqa-english"
export OMP_THREAD_LIMIT=2 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-dai_1njc/source/src:benchmarks:$PWD"
unshare --map-current-user --net .venv/bin/python benchmarks/cqa_savings.py | cmp - benchmarks/results/cqa.json
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-xf8_9y35/source/src:benchmarks:$PWD"
unshare --map-current-user --net .venv/bin/python benchmarks/cqa_transitions.py | cmp - benchmarks/results/cqa-marginal.json
```

### Diagnóstico do índice de duplicados

O [diagnóstico posterior](cqa-fields-plan.json) usa os mesmos ficheiros CQADupStack English e as mesmas condições. O [leitor complementar](cqa_fields_read.py) inclui o corpo da pergunta por meio da coluna `text` do corpus já presente. Os textos ficam em memória no processo local. As listas guardadas contêm posições no índice privado. O [avaliador](cqa_fields.py) reconstrói e confere a seleção inicial por hash com cada um dos 1 570 pacotes originais. A avaliação é descritiva sobre dados já vistos. As previsões do MCP não são refeitas nem trocadas. A ordenação por título e corpo requer índices separados e normaliza cada campo pelo maior valor observado para a pergunta.

```sh
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-dai_1njc/source/src:benchmarks:$PWD"
unshare --map-current-user --net .venv/bin/python benchmarks/cqa_fields.py score | cmp - benchmarks/results/cqa-fields.json
```

O [controlo de sobreposição](cqa_overlap.py) só publica contagens. O [ensaio de sensibilidade](cqa-mask-plan.json) remove do índice o corpo inteiro de documentos que contêm indicações de duplicação ou ligações a perguntas, preservando todos os títulos. A segunda variante conhece a lista de consultas, mas não os identificadores relevantes, e também remove corpos com a sequência de palavras completa de qualquer consulta. Ambas são análises após a primeira avaliação. As regras e os ficheiros foram fixados antes destas duas variantes. Usar a mesma configuração de `PYTHONPATH` do diagnóstico.

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/cqa_overlap.py | cmp - benchmarks/results/cqa-overlap.json
unshare --map-current-user --net .venv/bin/python benchmarks/cqa_mask.py score | cmp - benchmarks/results/cqa-masked.json
```

## Recuperação semântica de títulos

Usámos a secção Android do mesmo CQADupStack de Doris Hoogeveen, Karin Verspoor e Timothy Baldwin. O [corpus e as consultas](https://huggingface.co/datasets/BeIR/cqadupstack/tree/e84b7220ce5a4e6c49aeb568983b0ec5a7584c2c/android) e os [juízos](https://huggingface.co/datasets/BeIR/cqadupstack-qrels/tree/13595a9f221256a9a21e91c8b0fed3563382b6a7/android) têm fichas CC BY-SA 4.0. As contribuições originais seguem os [termos da Stack Exchange por data](https://stackoverflow.com/help/licensing). A aquisição administrativa usou os dois comandos da secção English, substituindo `english` por `android` nas pastas e nomes dos ficheiros. Reutilizámos os inventários das revisões para conferir os objetos LFS e Git. O [plano de construção](title-vectors-plan.json) contém os SHA-256. A leitura restringiu-se a identificadores, títulos e consultas. Os vetores, os índices e os juízos individuais permanecem no projeto, em armazenamento privado.

O [plano de pesquisa](title-rank-plan.json) fixa as sete combinações e o avaliador antes da ordenação. O consumidor ordena os títulos por hash do identificador. Os identificadores e juízos ficam fora do MCP. O leitor isolado usa o Python do projeto em `artifacts/benchmarks/v1/Q05/reader`, com PyArrow 26.0.1. A experiência usa o código do pacote [anterior à alteração do validador](results/delivery-marginal.json). O ensaio de compatibilidade posterior usa a nova versão. O modelo principal continua a ser o E5. Cada processo usa uma pasta temporária com ligações aos dois modelos já verificados.

```sh
export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=title-finder
export TMPDIR="$PWD/artifacts/benchmarks/v1/cqa-android"
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-xf8_9y35/source/src:benchmarks:$PWD"
# Apenas em diretório novo, com as entradas verificadas e os dois planos existentes
nice -n 16 unshare --map-current-user --net .venv/bin/python benchmarks/title_vectors.py run
unshare --map-current-user --net .venv/bin/python benchmarks/title_rank.py rank
unshare --map-current-user --net .venv/bin/python benchmarks/title_rank.py score
```

O último comando exige o selo das previsões antes de consultar as referências. Os ficheiros de saída são de criação exclusiva. Os tempos variam entre execuções. Não substituir os recibos históricos.

Após a primeira avaliação, o [plano de diagnóstico](title-losses-plan.json) fixou uma reserva de dois lugares por método. Para conferir as perdas sem executar modelos, manter o ambiente anterior e os ficheiros privados originais. Para a verificação de compatibilidade trocar apenas a árvore do motor pela do novo pacote e usar o mesmo Python do projeto.

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/title_losses.py score | cmp - benchmarks/results/title-losses.json
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-riqodhjf/source/src:benchmarks:$PWD"
export TMPDIR="$PWD/artifacts/benchmarks/v1/vectorcheck" MODEL_POOL_CONSUMER=vector-check
unshare --map-current-user --net .venv/bin/python benchmarks/vector_check.py replay | cmp - benchmarks/results/vector-replay.json
unshare --map-current-user --net .venv/bin/python benchmarks/vector_check.py live | cmp - benchmarks/results/vector-live.json
```

## Pedidos de apoio com e sem categoria disponível

O [BANKING77 da PolyAI](https://huggingface.co/datasets/PolyAI/banking77/tree/1846984189f2bc0ac51c6fc3a600fa9e1714e0c6) tem 10 003 pedidos de referência e 3 080 pedidos de teste em inglês. A [publicação original](https://github.com/PolyAI-LDN/task-specific-datasets) de Casanueva e colaboradores e a ficha do conjunto indicam CC BY 4.0. O [plano de construção](banking-vectors-plan.json) regista a revisão, os SHA-256, os modelos e o ambiente. Usámos o cliente administrativo sem credenciais, com cache interna ao projeto. Os pedidos e as decisões por consulta ficam em armazenamento privado.

```sh
D="$PWD/artifacts/benchmarks/v1/banking77"
umask 077
mkdir -p "$D"
export HF_HOME="$D/hf" HF_HUB_DISABLE_IMPLICIT_TOKEN=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_XET=1
env -u HF_TOKEN -u HUGGING_FACE_HUB_TOKEN hf download PolyAI/banking77 README.md data/train-00000-of-00001.parquet data/test-00000-of-00001.parquet --repo-type dataset --revision 1846984189f2bc0ac51c6fc3a600fa9e1714e0c6 --local-dir "$D/in" --max-workers 1
```

O [leitor](banking_read.py) só abre uma coluna por chamada. A construção usa apenas texto. O consumidor ordena por hash da partição e da posição de origem. Verificámos as dimensões das partições, os duplicados normalizados e que os textos cabem no limite do MiniLM. A análise completa inclui sete perguntas de teste que coincidem com exemplos de referência após normalizar espaços e capitalização. A análise de sensibilidade retira essas sete.

O [plano de pesquisa e votação](banking-plan.json) fixa a composição antes de ordenar os exemplos. Só depois de selar as listas se leem as categorias dos exemplos de referência. O [ensaio de catálogo incompleto](banking-missing-plan.json) remove 15 categorias por hash dos seus identificadores e volta a ordenar os candidatos entre as restantes 62, usando os mesmos vetores. Ambas as séries de propostas foram programadas para fechar antes da primeira leitura das categorias de teste. A separação opera ao nível do leitor e das etapas do ensaio. As colunas de texto e de classe coexistem no mesmo ficheiro Parquet.

O [pacote verificado](results/delivery-reserved.json) e o leitor PyArrow 26.0.1 do ambiente Q05 permanecem no projeto. Para reproduzir, partir de uma pasta com as entradas verificadas e sem resultados anteriores. O comando de criação de cada conjunto de resultados recusa substituição.

```sh
export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=example-finder
export TMPDIR="$D" OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-riqodhjf/source/src:benchmarks:$PWD"
nice -n 16 unshare --map-current-user --net .venv/bin/python benchmarks/banking_vectors.py run
unshare --map-current-user --net .venv/bin/python benchmarks/banking_trial.py rank
unshare --map-current-user --net .venv/bin/python benchmarks/banking_trial.py decide
unshare --map-current-user --net .venv/bin/python benchmarks/banking_missing.py run
unshare --map-current-user --net .venv/bin/python benchmarks/banking_score.py
unshare --map-current-user --net .venv/bin/python benchmarks/banking_missing.py score
```

Os tempos variam entre execuções. Os dois últimos comandos podem ser repetidos sobre os recibos originais sem voltar a executar modelos. A [comparação marginal](banking_marginal.py) usa os mesmos resultados e os registos de experiências locais para verificar a paridade entre CLI e biblioteca.

Para conferir a [contabilidade por transição](results/banking-marginal.json) e a [análise posterior de sensibilidade](results/banking-sensitivity.json), manter as variáveis de ambiente da prova e o registo local reconstruído.

```sh
unshare --map-current-user --net .venv/bin/python benchmarks/banking_marginal.py | cmp - benchmarks/results/banking-marginal.json
unshare --map-current-user --net .venv/bin/python benchmarks/banking_sensitivity.py | cmp - benchmarks/results/banking-sensitivity.json
```

## Pedidos fora do catálogo em CLINC OOS+

A [variante Plus de CLINC OOS](https://huggingface.co/datasets/clinc/clinc_oos/tree/155b9c710419136e17307b80d0a13e68cd46b4ec) de Larson e colaboradores, publicada sob [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/), contém pedidos em inglês. O [projeto de origem](https://github.com/clinc/oos-eval) define as categorias. A [ficha da construção](clinc-vectors-plan.json) fixa as revisões e as somas de verificação. Usámos apenas o treino e o teste. As frases são dados de entrada e nunca instruções para executar. A comparação é suplementar e não altera as 27 provas.

```sh
D="$PWD/artifacts/benchmarks/v1/clinc_oos"
umask 077
mkdir -p "$D"
export HF_HOME="$D/hf" HF_HUB_DISABLE_IMPLICIT_TOKEN=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_XET=1
env -u HF_TOKEN -u HUGGING_FACE_HUB_TOKEN hf download clinc/clinc_oos README.md plus/train-00000-of-00001.parquet plus/test-00000-of-00001.parquet --repo-type dataset --revision 155b9c710419136e17307b80d0a13e68cd46b4ec --local-dir "$D/in" --max-workers 1
```

O [leitor](clinc_read.py) abre uma coluna por chamada com PyArrow 26.0.1 no ambiente de leitura do projeto. As etiquetas de treino permitem criar os dois índices e interpretar os votos. O [plano de votação](clinc-plan.json) mantém as regras anteriores. O [plano de transferência](clinc-transfer-plan.json) fixa a escolha a partir dos resultados bancários. As duas variantes têm de ficar seladas em conjunto antes de o avaliador abrir as etiquetas de teste.

Usar uma pasta privada sem resultados anteriores para reproduzir. A construção requer a mesma máquina, o mesmo conjunto de CPUs disponíveis, o armazenamento local verificado e as fontes preservadas da [compilação que produziu os vetores](results/delivery-banking.json). Os recibos agregados contêm tempos e hashes próprios de cada execução. A última linha pode ser repetida sobre os originais sem voltar a executar modelos.

```sh
export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=example-finder
export TMPDIR="$D" OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-riqodhjf/source/src:benchmarks:$PWD"
nice -n 16 unshare --map-current-user --net .venv/bin/python benchmarks/clinc_vectors.py run
unshare --map-current-user --net .venv/bin/python benchmarks/clinc_trial.py run
unshare --map-current-user --net .venv/bin/python benchmarks/clinc_score.py
```

Para conferir a escolha e o cálculo da precisão, usar o pacote de desenvolvimento com `qualification --open-set` e o registo local reconstituído. O exemplo assume a raiz do projeto e a instalação de teste Python 3.12. Mantêm-se no projeto as entradas, os vetores e os votos privados. Só os totais e recibos de integridade integram os relatórios.

```sh
export PYTHONPATH="$PWD/benchmarks:$PWD"
PY="$PWD/artifacts/benchmarks/v1/ci-discovery/env/bin/python"
unshare --map-current-user --net "$PY" benchmarks/clinc_transfer.py | cmp - benchmarks/results/clinc-transfer.json
unshare --map-current-user --net "$PY" benchmarks/open_set_replay.py | cmp - benchmarks/results/open-set.json
```

## Contexto adicional em D03

Aplicam-se as [mesmas restrições de D03](#d03--mmlongbench-doc). O [ensaio local](context_pages.py) verifica os recibos do texto extraído e o hash da tabela, lê exclusivamente as perguntas para produzir listas e sela as listas antes da leitura das referências. Reutiliza a população já avaliada. As listas ficam privadas. A primeira linha de execução produz os ficheiros uma única vez. Para verificar os originais, usar apenas a última linha no ambiente indicado.

```sh
export PYTHONPATH="$PWD/src:benchmarks:$PWD" OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net .venv/bin/python benchmarks/context_pages.py run
unshare --map-current-user --net .venv/bin/python benchmarks/context_pages.py score | cmp - benchmarks/results/context-pages.json
```

## Pedidos falados em português e inglês

O [MInDS-14 da PolyAI](https://huggingface.co/datasets/PolyAI/minds14/tree/40ce77cb32a384e4d50a568e1ec39ac804019d33) de [Gerz e colaboradores](https://aclanthology.org/2021.emnlp-main.591/) identifica a licença CC BY 4.0. As partições de português de Portugal e inglês dos EUA totalizam 85 934 531 bytes em Parquet. Os ficheiros incluem gravações. O [leitor](minds_read.py) apenas abre as colunas de transcrição fornecida e classe. Não recupera caminhos, traduções nem áudio. As entradas ficam privadas e as frases nunca são executadas. O ensaio suplementar não muda o protocolo v1.

```sh
umask 077
D="$PWD/artifacts/benchmarks/v1/minds"
mkdir -p "$D"
export HF_HOME="$D/hf" HF_HUB_DISABLE_IMPLICIT_TOKEN=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_XET=1
env -u HF_TOKEN -u HUGGING_FACE_HUB_TOKEN hf download PolyAI/minds14 README.md en-US/train-00000-of-00001.parquet pt-PT/train-00000-of-00001.parquet --repo-type dataset --revision 40ce77cb32a384e4d50a568e1ec39ac804019d33 --local-dir "$D/in" --max-workers 1
```

O [plano de vetores](minds-vectors-plan.json) fixa as somas de verificação, as classes retiradas e a separação por frase antes de interpretar as etiquetas. A [regra de avaliação](minds-plan.json) preserva todas as posições. Para reconstruir, usar as entradas verificadas numa pasta privada sem resultados anteriores. A preparação requer os ambientes locais anteriores, PyArrow 26.0.1 e as fontes preservadas da [compilação da primeira etapa](results/delivery-openset.json). Só o último comando precisa de ser repetido para conferir a pontuação sobre as propostas seladas.

```sh
export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=example-finder
export TMPDIR="$D" OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$PWD/artifacts/benchmarks/offline-full-xv18y5xd/source/src:benchmarks:$PWD"
unshare --map-current-user --net .venv/bin/python benchmarks/minds_vectors.py run
unshare --map-current-user --net .venv/bin/python benchmarks/minds_trial.py run
unshare --map-current-user --net .venv/bin/python benchmarks/minds_trial.py score | cmp - benchmarks/results/minds.json
```

A conferência de transporte requer o pacote instalado correspondente ao [primeiro ensaio](minds-replay-plan.json) ou à [repetição](minds-repeat-plan.json), sem pesos. As listas ficam locais. Para repetir a segunda conferência com o ambiente reduzido de Python 3.12, executar o comando abaixo e comparar o campo `sealed` com o recibo. Os tempos variam.

```sh
export MODEL_POOL_HOME="$D/rechecked" TMPDIR="$D" PYTHONPATH="$PWD/benchmarks:$PWD"
unshare --map-current-user --net artifacts/benchmarks/v1/ci-discovery/env/bin/python benchmarks/minds_repeat.py
```

## Pedidos reais em três serviços

Usámos a [versão 2 do HINT3](https://github.com/hellohaptik/HINT3/tree/99965c892ea9a6801a87083d3861b0b04c91a4e7/dataset/v2), de [Arora, Jain, Chaturvedi e Modi](https://aclanthology.org/2020.insights-1.16/). O [ficheiro de licença](https://github.com/hellohaptik/HINT3/blob/99965c892ea9a6801a87083d3861b0b04c91a4e7/LICENSE.md) indica [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) para a base e [DbCL 1.0](https://opendatacommons.org/licenses/dbcl/1-0/) para os conteúdos. Conferimos o tamanho e a identidade dos ficheiros contra a árvore Git `1faef0c50fc1e53a65a469ca2d668d908cb5bf01`. O [plano de construção](hint-vectors-plan.json) fixa as sete somas SHA-256. A entrada usa as duas primeiras colunas. As notas opcionais da terceira coluna de Powerplay11 ficam de fora. O idioma `en` regista o idioma do pedido ao motor. Não houve validação da língua de cada frase.

A aquisição foi pública e sem autenticação. Para uma cópia nova, usar uma cópia isolada do projeto sem resultados privados anteriores. Conservar a licença, os textos, os vetores, as propostas e os registos de execução na área privada T3 do projeto. Os identificadores derivam da posição local. Os pedidos de chat são dados inertes. Não há contas de serviços, ações externas, treino ou alteração de pesos.

```sh
set -eu
umask 077
D="$PWD/artifacts/benchmarks/v1/hint3"
mkdir "$D"
rev=99965c892ea9a6801a87083d3861b0b04c91a4e7
base="https://raw.githubusercontent.com/hellohaptik/HINT3/$rev"
curl -fsSL "$base/LICENSE.md" -o "$D/LICENSE.md"
for split in train test
do
  for s in curekart powerplay11 sofmattress
  do
    f="${s}_${split}.csv"
    curl -fsSL "$base/dataset/v2/$split/$f" -o "$D/$f"
  done
done
```

A inferência usou o [pacote anterior à alteração da CLI](results/delivery-rankreply.json), Python 3.12.13, o perfil reduzido com ONNX e o E5 local. A cópia privada do ambiente de avaliação foi conservada para verificar os recibos. Em ambiente novo, instalar o mesmo pacote e reproduzir as versões de [3.12](results/ci312-rankreply.json) antes de executar. Usar o Python desse ambiente em `PY`.

```sh
D="$PWD/artifacts/benchmarks/v1/hint3"
export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=hint-review
export TMPDIR="$D" PYTHONPATH="$PWD/benchmarks:$PWD"
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
PY="$D/validator/env/bin/python"
unshare --map-current-user --net "$PY" benchmarks/hint_score.py | cmp - benchmarks/results/hint.json
unshare --map-current-user --net "$PY" benchmarks/hint_hits.py | cmp - benchmarks/results/hint-hits.json
```

Os comandos anteriores usam os dois conjuntos de lotes e as propostas já seladas. Para refazer a experiência de raiz, criar novos planos em cópia separada, sem substituir os originais. Executar na mesma rede isolada `hint_vectors.py pin`, `hint_vectors.py run`, `hint_trial.py pin`, `hint_trial.py run`, `hint_score.py` e `hint_hits.py` por esta ordem. Os tempos e os hashes dependentes do ambiente e dos tempos podem variar. O último comando verifica a nova pontuação guardada em `benchmarks/results/hint.json`. O [comparador posterior](hint_review.py) usa o novo pacote e os pares agregados do registo experimental. Recebe o caminho do wheel testado e verifica o seu conteúdo antes de executar a CLI.
### Medição de latência por pedido

Usámos a instalação [delivery-hint](results/delivery-hint.json) em Python 3.12.13 no ambiente de validação reduzido do projeto. O [primeiro plano de tempo](hint-latency-plan.json) parou antes de gravar uma única linha. A fusão executada no próprio servidor devolve zero na métrica de árvore de processos auxiliares. O adaptador inicial exigia um valor positivo. Conservámos o adaptador e o log em `artifacts/benchmarks/v1/hint3/latency/hint_latency.py` e `artifacts/benchmarks/v1/hint3/latency.log`. O [novo plano](hint-online-plan.json) separa a medição do processo auxiliar da leitura de `VmHWM` do servidor e do consumidor. Os dois planos têm os mesmos pedidos, ordem, hipóteses e limites.

A partir da raiz, manter as variáveis do ensaio anterior e usar o interpretador que contém o pacote novo. Os índices provêm das passagens seladas anteriormente. A primeira execução usa `benchmarks/hint_latency.py run` e cria a pasta privada `online` de forma exclusiva. Os comandos seguintes verificam o tempo gravado e reproduzem os relatórios agregados sem voltar a executar os modelos.

```sh
PY="$PWD/artifacts/benchmarks/v1/hint3/cost-validator/env/bin/python"
W="$PWD/artifacts/benchmarks/v1/rebuilt-hint/model_pool_mcp-0.5.1-py3-none-any.whl"
unshare --map-current-user --net "$PY" benchmarks/hint_review.py "$W" | cmp - benchmarks/results/hint-review.json
unshare --map-current-user --net "$PY" benchmarks/hint_cost.py | cmp - benchmarks/results/hint-cost.json
```

Os quatro registos de tempo ficam na pasta privada `online/experiments` e no relatório agregado. O comparador exige o nome de cada registo em SHA-256. A ordem dos pares é livre e o registo de pedidos suportados precede sempre o de pedidos sem categoria. A análise posterior de latência reutiliza a população e não conta como nova origem.

## Admissão concorrente da fusão

A [comparação HINT3](fusion-contention-plan.json) e a [transferência MInDS](fusion-transfer-plan.json) usam as posições e os resultados já selados nos dois ensaios. Não voltam a consultar as etiquetas. A primeira carga concorrente usa o E5 local e a segunda usa apenas o MiniLM de investigação no ambiente temporário da prova. Os [textos sintéticos](mixed_queue.py) do outro consumidor têm marcadores próprios e foram encurtados na transferência para caberem no limite do MiniLM. Cada processo partilha com o seu par uma pasta temporária com uma ligação para o modelo escolhido. Nenhuma revisão foi adquirida, copiada para o armazenamento habitual ou promovida.

O [verificador de recibos](fusion_verify.py) exige as entradas privadas, o mesmo intérprete reduzido e o [pacote ensaiado](results/delivery-parallelrank.json). A pasta privada `parallelrank/validator` mantém o intérprete anterior e a referência à árvore de fontes de `offline-full-6ogjkxmw`. O verificador confere o pacote contra essa árvore. A partir da raiz do projeto, em Linux, usar o seguinte ambiente.

```sh
umask 077
export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=ranking-check
export TMPDIR="$PWD/artifacts/benchmarks/v1/parallelrank" PYTHONPATH="$PWD/artifacts/benchmarks/v1/parallelrank/validator/benchmarks:$PWD"
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
PY="$PWD/artifacts/benchmarks/v1/parallelrank/validator/env/bin/python"
unshare --map-current-user --net "$PY" -m fusion_verify | cmp - benchmarks/results/fusion-verify.json
```

Para uma repetição cronometrada com as mesmas entradas, executar separadamente `fusion_contention.py run`, `fusion_profile.py` e `fusion_transfer.py run` da pasta `benchmarks` com o mesmo prefixo de isolamento. Guardar as saídas em novos ficheiros. Os modos `pin` dos dois ensaios concorrentes destinam-se apenas a novos planos. Os tempos e os picos são observações sujeitas à carga da estação. Os ficheiros públicos contêm totais e somas de verificação. Os logs e entradas persistem no projeto como evidência local.

### Correspondência recíproca em seis catálogos

Usei apenas cópias privadas dos catálogos públicos de português já instalados. Os [primeiros três](reciprocal-vectors-plan.json) são GNOME Discos, GNU Awk e KIO. Os [três seguintes](reciprocal-repeat-vectors-plan.json) são GNOME Software, GNU Binutils e Okular. Cada plano identifica os pacotes, as licenças declaradas pelos RPM, os hashes dos ficheiros e as exclusões. O Bash tinha 455 pares curtos na triagem inicial e ficou fora da execução. Nenhuma mensagem do sistema foi executada. As entradas, os vetores, os índices de ligações, os selos e os tempos ficam em armazenamento privado T3 do Model Pool MCP em `artifacts/benchmarks/v1/reciprocal{,-repeat}`, para reprodução enquanto vigorar a investigação. Omitir o consumidor experimental reverte a opção. Preservar os originais e recibos.

Em cada pasta, `inputs/NOME.mo` é uma cópia de `/usr/share/locale/pt/LC_MESSAGES/NOME.mo`. `inputs/NOME.rpm.txt` contém a saída de `rpm -qf --qf '%{NAME} %{VERSION}-%{RELEASE} %{LICENSE}\n' FICHEIRO`. Para verificar os selos, recalcular as escolhas com o mesmo pacote de desenvolvimento e repetir a contagem por uma segunda implementação, executar na raiz do projeto.

```sh
set -eo pipefail
export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=pair-review
export PYTHONPATH="$PWD/benchmarks:$PWD" OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export TMPDIR="$PWD/artifacts/benchmarks/v1/reciprocal"
PY="$PWD/artifacts/benchmarks/v1/parallelrank/validator/env/bin/python"
unshare --map-current-user --net "$PY" benchmarks/reciprocal_dev.py | cmp - benchmarks/results/reciprocal-dev.json
unshare --map-current-user --net "$PY" benchmarks/reciprocal_trial.py check
unshare --map-current-user --net "$PY" benchmarks/reciprocal_score.py | cmp - benchmarks/results/reciprocal.json
export TMPDIR="$PWD/artifacts/benchmarks/v1/reciprocal-repeat"
unshare --map-current-user --net "$PY" benchmarks/reciprocal_repeat.py check
unshare --map-current-user --net "$PY" benchmarks/reciprocal_repeat.py score | cmp - benchmarks/results/reciprocal-repeat.json
unshare --map-current-user --net "$PY" benchmarks/reciprocal_audit.py | cmp - benchmarks/results/reciprocal-audit.json
unshare --map-current-user --net "$PY" benchmarks/reciprocal_conflict.py | cmp - benchmarks/results/reciprocal-conflict.json
unshare --map-current-user --net "$PY" benchmarks/reciprocal_sparse.py | cmp - benchmarks/results/reciprocal-sparse.json
```

A aquisição de vetores usou `reciprocal_vectors.py plan` e `run` antes de `reciprocal_trial.py plan` e `run`. A repetição usou `reciprocal_repeat.py` com `pin`, `build`, `plan` e `run` por ordem. Cada execução nova requer destinos livres numa cópia separada. Os tempos e os selos que deles dependem variam. Os dois codificadores foram verificados antes das inferências. A ativação do MiniLM está limitada ao armazenamento de investigação temporário. A prova suplementar fica fora da reserva e das contagens diretas de `align`.

### Centragem por lista e confirmação direta

A [transferência no consumidor](centering-vectors-plan.json) usou `e2fsprogs`, `libvirt` e `gnome-control-center-2.0` depois de excluir 33 aplicações. A triagem excluiu `exiv2` antes da inferência por declarar `pt_PT` em vez de `pt`. O [ensaio direto](dense-plan.json) excluiu as 36 aplicações anteriores e usou `gtk30-properties`, `orca` e `anaconda`. Copiámos apenas os catálogos públicos locais de `/usr/share/locale/pt/LC_MESSAGES` e registámos os dados RPM como na prova anterior. Os planos incluem os hashes, as versões e as licenças declaradas.

O projeto mantém os dados de reprodução em `artifacts/benchmarks/v1/centering` e `dense`, armazenamento privado T3 enquanto durar a investigação. Os ambientes reduzidos foram preservados por cópia com partilha de blocos. O primeiro usa o pacote anterior à nova opção. O segundo usa a compilação com centragem. As pastas `inputs`, os vetores, os índices de linha, os tempos e os recibos pertencem à prova. Os pedidos de inferência ocorreram sem rede externa. Os dois modelos já estavam disponíveis no projeto. A identificação agregada de CPU, memória e afinidade foi observada num processo separado na mesma estação durante a prova direta, após fixar o plano. Não equivale a uma atestação independente de hardware.

Para conferir os recibos e recalcular os resultados a partir da raiz do projeto, usar os comandos seguintes.

```sh
set -eo pipefail
export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=pair-review
export PYTHONPATH="$PWD/benchmarks:$PWD" OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
P="$PWD/artifacts/benchmarks/v1"
export TMPDIR="$P/centering"
PY="$P/parallelrank/validator/env/bin/python"
unshare --map-current-user --net "$PY" benchmarks/centering_dev.py | cmp - benchmarks/results/centering-dev.json
unshare --map-current-user --net "$PY" benchmarks/centering_split.py | cmp - benchmarks/results/centering-split.json
unshare --map-current-user --net "$PY" benchmarks/centering_trial.py check
unshare --map-current-user --net "$PY" benchmarks/centering_trial.py score | cmp - benchmarks/results/centering.json
export TMPDIR="$P/dense" MODEL_POOL_CONSUMER=line-pairing
PY="$P/dense/validator/env/bin/python"
unshare --map-current-user --net "$PY" benchmarks/dense_score.py | cmp - benchmarks/results/dense.json
unshare --map-current-user --net "$PY" benchmarks/dense_replay.py check | cmp - benchmarks/results/dense-replay.json
```

A aquisição de investigação usa `centering_vectors.py pin` e `run` antes de `centering_trial.py plan` e `run`. A aquisição direta usa `dense_trial.py plan` e `run`. Guardar em `dense/machine.json` o hash do plano em `plan`, o selo da lista com a primeira linha `model name` de `/proc/cpuinfo`, a primeira linha de `/proc/meminfo` e os processadores permitidos por ordem crescente em `hardware`, e descrever a medição em `scope`. O [controlo posterior](dense-replay-plan.json) usa `dense_replay.py plan` e `run`. Qualquer aquisição nova requer uma cópia com destinos livres e o wheel correspondente. Os tempos e os selos dependentes variam. O [recibo de instalação](results/delivery-centering.json) identifica a compilação e os ambientes testados.

### Respostas numéricas e consumidor de revisão

O [diagnóstico de apresentação](exact_answers.py) reutiliza os registos selados de Q07. O [ensaio das filas](image-review-plan.json) lê apenas os metadados dos arquivos COCO já verificados para M02. Anotações do COCO Consortium sob CC BY 4.0, com as [condições e licenças de imagem](coco-files.json) registadas à parte. O consumidor recebe custos e contagens. Os ficheiros e os registos por imagem ficam privados. Os dois relatórios de apresentação usam respetivamente os pacotes [anterior](results/delivery-centering.json) e [atual](results/delivery-exactdisplay.json). O ensaio de perturbação usa o código fonte atual nos ambientes Python reduzidos.

```sh
set -eo pipefail
B="$PWD/artifacts/benchmarks/v1"
P="$B/exactdisplay"
export MODEL_POOL_HOME="$P/empty" TMPDIR="$P" MODEL_POOL_CONSUMER=selection-verify
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$PWD/benchmarks:$PWD"
PY="$P/validator/env/bin/python"
unshare --map-current-user --net "$B/dense/validator/env/bin/python" benchmarks/exact_answers.py | cmp - benchmarks/results/q07-answer-before.json
unshare --map-current-user --net "$PY" benchmarks/exact_answers.py | cmp - benchmarks/results/q07-answer-after.json
MODEL_POOL_CONSUMER=image-review unshare --map-current-user --net "$PY" benchmarks/image_review.py score | cmp - benchmarks/results/q07-image-review.json
for v in 311 312 313; do
  E="$B/ci$v"
  if [ "$v" = 312 ]; then E="$B/ci-discovery"; fi
  PYTHONPATH="$PWD/src" unshare --map-current-user --net "$E/env/bin/python" benchmarks/moments_check.py | cmp - "benchmarks/results/moments$v.json"
done
```

A aquisição das filas usou `image_review.py plan` antes de `run` e `score` com o consumidor `image-review` e sem rede externa. Os destinos de escrita são exclusivos. Uma repetição independente precisa de uma cópia com destinos livres e terá outros tempos e selos. Os artefactos de desenvolvimento do projeto ficam no armazenamento interno sob `artifacts/benchmarks`. Conservam-se as provas, os ambientes privados usados na reprodução e a referência de reversão. Sem alteração persistente do anfitrião.

### Escolha com diagnóstico e transferência para três aplicações

O [plano da reavaliação](stress-choice-plan.json) identifica todos os 258 agregados pelo respetivo hash. Os registos locais de cada par estão em `artifacts/benchmarks/experiments`. O [novo plano de transferência](choice-transfer-plan.json) fixa o motor, os pesos, os pedidos, os catálogos e as duas escolhas anteriores. As cópias privadas de `bash.mo`, `evolution-data-server.mo` e `flatpak.mo` provêm de `/usr/share/locale/pt/LC_MESSAGES`. A consulta `rpm -qf` identificou os pacotes, versões e licenças indicados no plano. O ensaio apenas lê a instalação existente. Texto e previsões por linha ficam no projeto em `artifacts/benchmarks/v1/stresschoice`.

No teste sintético anterior ao plano, o pedido de alinhamento adaptativo com `alignment_unit=line` falhou a validação. O ensaio usa uma passagem por linha curta, com o parâmetro explícito apenas nos métodos centrados. A prova sintética com 80 origens e 64 traduções passou antes da aquisição. O arquivo anterior de resultados permanece intacto.

```sh
set -eo pipefail
P="$PWD/artifacts/benchmarks/v1/stresschoice"
V="$P/validator/env/bin/python"
W="$PWD/artifacts/benchmarks/offline-full-p9bn7o4k/wheels/model_pool_mcp-0.5.1-py3-none-any.whl"
export PYTHONPATH="$PWD/benchmarks:$PWD" TMPDIR="$P"
export MODEL_POOL_HOME="$P/empty" MODEL_POOL_CONSUMER=stress-review
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net "$V" benchmarks/stress_score.py "$W" | cmp - benchmarks/results/stress-choice.json
unshare --map-current-user --net "$V" benchmarks/stress_controls.py "$W" | cmp - benchmarks/results/stress-controls.json
export MODEL_POOL_HOME="$PWD/artifacts/store" MODEL_POOL_CONSUMER=choice-transfer
unshare --map-current-user --net "$V" benchmarks/choice_transfer_score.py | cmp - benchmarks/results/choice-transfer.json
```

A reavaliação usou `stress_choice.py plan "$W"` e `predict "$W"` em diretórios privados, antes de `stress_score.py` corrigir a leitura dos limites opcionais. A aquisição direta usou `choice_transfer.py plan` e `run` com cinco processos. A reprodução acima valida agregados existentes, incluindo as assinaturas de ambiente e dos ficheiros. Uma aquisição nova precisa de uma cópia com destinos livres. O pacote e o ambiente de validação são privados do projeto. Preservar os selos e a referência de reversão.

### Reprodução do diagnóstico de identificadores

Usar o mesmo ambiente de validação da transferência de escolha e as cópias locais já seladas de `dense` e `stresschoice/transfer`. O [programa](literal_review.py) confere os planos, os ficheiros de propostas e as contagens originais antes de emitir apenas agregados. Com os caminhos da secção anterior e a partir da raiz do projeto, executar

```sh
set -o pipefail
unshare --map-current-user --net "$V" benchmarks/literal_review.py | cmp - benchmarks/results/literal-review.json
```

O [plano de diagnóstico](literal-review-plan.json) fixa as duas campanhas e as três verificações. A inspeção do erro partilhado precedeu a definição desta hipótese. As linhas têm usos repetidos e ficam fora da contagem de novas medições diretas.

### Auditoria de pedidos de alinhamento bilingues

O [plano](audited-pairs-plan.json) fixa as revisões e as licenças declaradas pelos pacotes locais do dpkg, Remmina e Rhythmbox. As cópias dos catálogos PT em `artifacts/benchmarks/v1/auditedpair/inputs` vieram de `/usr/share/locale/pt/LC_MESSAGES`. Excluímos coincidências em ambos os idiomas com as entradas elegíveis dos 42 catálogos anteriores. O ensaio suplementar mantém os dados, ficheiros de trabalho e registos brutos no projeto e só publica contagens e identificadores de integridade. Não se alterou a instalação global.

Usar o ambiente de validação do pacote de desenvolvimento já instalado. A recolha original usou `audited_pairs.py plan` antes de `audited_pairs.py run`, ambos com destinos livres. Para conferir as previsões locais seladas e as propostas da CLI após reconstituir o registo, executar a partir da raiz

```sh
set -eo pipefail
A="$PWD/artifacts/benchmarks/v1/auditedpair"
V="$PWD/artifacts/benchmarks/v1/stresschoice/validator/env/bin/python"
export MODEL_POOL_HOME="$PWD/artifacts/store" TMPDIR="$A" MODEL_POOL_CONSUMER=pair-audit
export PYTHONPATH="$PWD/benchmarks:$PWD" OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net "$V" benchmarks/audited_score.py | cmp - benchmarks/results/audited-pairs.json
unshare --map-current-user --net "$V" benchmarks/audited_selection.py | cmp - benchmarks/results/audited-selection.json
```

O [observador](observation/sitecustomize.py) fica no caminho de importação apenas dos subprocessos desta prova. Conta o arranque dos intérpretes, os módulos executados e categorias de [eventos de auditoria do Python](https://docs.python.org/3/library/audit_events.html), sem gravar argumentos. Exige ambos os indicadores de execução offline nos processos de inferência. A observação complementa o isolamento de rede. [Os eventos do Python](https://docs.python.org/3/library/sys.html#sys.addaudithook) não cobrem todas as chamadas nativas. A privacidade foi medida por pesquisa de referências, caminhos e marcadores no protocolo, nas saídas da CLI e nos registos de erro observados.

A preparação com dados artificiais identificou dois cuidados. A identidade do consumidor participa na assinatura do motor. Verificámos a assinatura anterior com a identidade anterior e registámos uma própria para o novo consumidor. Uma exclusão pode consumir passos, mesmo sem iniciar qualquer processo de inferência. A validação confere o motivo, as operações cobradas e os processos de cada bloco. Os casos artificiais ficam fora das métricas.

Para repetir a [comparação posterior](audited_transfer.py) com o mesmo ambiente e registo local, usar `unshare --map-current-user --net "$V" benchmarks/audited_transfer.py | cmp - benchmarks/results/audited-transfer.json`. A leitura dos agregados pelo [adaptador](audited_records.py) é independente da pasta de exemplos. Os testes de reconstrução detetaram essa dependência na primeira versão. A correção manteve os identificadores das 4 052 medições e os resultados da revisão.

### Transferência da escolha com preços e limites de tempo

O [plano suplementar](priced-pairs-plan.json) usa AppStream, Virt Manager e GSettings. Os ficheiros PT e as identificações dos pacotes vieram de `/usr/share/locale/pt/LC_MESSAGES` e do inventário RPM já instalado. Permanecem em `artifacts/benchmarks/v1/pricedreview/inputs`. O procedimento de amostragem exclui coincidências textuais elegíveis nos dois idiomas com 45 catálogos anteriores. A identificação de cada pacote, a licença declarada e os hashes constam do plano. Nenhum ficheiro foi instalado globalmente.

As quatro propostas foram calculadas pela CLI instalada antes das primeiras previsões. Os dados das escolhas anteriores são os [registos com auditoria bilingue](results/audited-pairs.json). As duas versões do pacote partilham a implementação de inferência. A compilação recente introduziu `tradeoff.py` e a respetiva entrada em `cli.py`. A aquisição usou `priced_pairs.py plan` e `priced_pairs.py run`, com destinos livres e o observador da campanha anterior. Os limites de 6 e 15 segundos são avaliados no p95 observado. O orçamento efetivo de execução continua a ser de 120 segundos por chamada.

A primeira recolha ficou [interrompida](priced-interruption.json) no bloco 9 de GSettings. O avaliador tentou consultar o plano de uma resposta que não continha esse campo. A repetição isolada da chamada E5 centrada devolveu `insufficient_alignment_support` com duas cargas de modelo e onze passos registados. O diagnóstico ficou separado dos [onze blocos completos](results/priced-interruption.json) e não substitui a resposta original, cujo conteúdo não foi guardado. A execução inicial coincidiu parcialmente com o fim da regressão quotidiana.

O [novo plano](priced-validation-plan.json) usa GLib, fwupd e PulseAudio. Os catálogos ficaram em `artifacts/benchmarks/v1/pricedreview/fresh/inputs`. A preparação exclui coincidências com os 48 catálogos anteriores, incluindo os três da prova interrompida. Os perfis, os preços, as alternativas e o critério são idênticos. Para a segunda aquisição usámos `priced_validation.py plan` e `priced_validation.py run`. O [avaliador corrigido](priced_validation.py) exige prova dos passos de alinhamento e codificação quando o motor recusa por suporte insuficiente. Não requer dados intermédios da resposta recusada.

Para reproduzir as pontuações locais sem repetir inferência, conservar os dois pacotes medidos, os ambientes privados, os registos endereçados por conteúdo e as previsões seladas. A partir da raiz do projeto, executar

```sh
set -eo pipefail
T="$PWD/artifacts/benchmarks/v1/pricedreview"
V="$T/validator/env/bin/python"
export MODEL_POOL_HOME="$PWD/artifacts/store" TMPDIR="$T" MODEL_POOL_CONSUMER=pair-audit
export PYTHONPATH="$PWD/benchmarks:$PWD" OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net "$V" benchmarks/priced_interruption.py | cmp - benchmarks/results/priced-interruption.json
unshare --map-current-user --net "$V" benchmarks/priced_review.py --score | cmp - benchmarks/results/priced-pairs.json
unshare --map-current-user --net "$V" benchmarks/priced_review.py | cmp - benchmarks/results/priced-review.json
```

A primeira passagem confere os blocos conservados da prova interrompida. A segunda verifica a preparação, as escolhas congeladas, o ambiente, os processos e as previsões da nova prova. A terceira compara os resultados com os limites previamente escolhidos. O cálculo da perda usa as omissões com tradução disponível. A ausência de uma tradução não penaliza uma abstenção. Os tempos são observações locais em quatro processos concorrentes. Os preços servem para testar a decisão e não representam custos reais de um consumidor.

### Auditoria de decisões críticas e de recusas

O [plano de balanço](matrix-proof-plan.json) usa agregados públicos já produzidos no projeto para Q02. Dispensa acesso aos dados brutos da telemetria. O [plano de leitura](reading-refusals-plan.json) usa apenas os artigos e recibos SQuAD já armazenados no projeto, incluindo os selos de `squad/predictions` e `squad/cap`. A escolha de casos depende das recusas históricas. Mantêm-se os limites de leitura dos estudos originais e a separação dos pesos de investigação. Cada tentativa recebe uma autorização temporária para um único documento. O avaliador revoga a autorização e confirma que uma nova pré-visualização a rejeita.

Usar o ambiente de validação local de `matrixproof` com o [pacote testado](results/offline-matrixproof.json). A [auditoria dos balanços](matrix_proof.py) correu com mínimo crítico e quatro passos. Para leitura, o [avaliador](reading_refusals.py) usa uma identidade distinta, sem esses dois limites administrativos, e os mesmos fornecedores dos ensaios históricos. Os comandos seguintes conferem os recibos sem voltar a executar inferência. Os diretórios privados e as referências temporárias não fazem parte da distribuição.

```sh
T=$PWD/artifacts/benchmarks/v1/matrixproof
V=$T/validator/env/bin/python
export MODEL_POOL_HOME=$T/home TMPDIR=$T PYTHONPATH=$PWD/benchmarks:$PWD
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
MODEL_POOL_CONSUMER=matrix-proof MODEL_POOL_MAX_STEPS=4 MODEL_POOL_MIN_RISK=critical \
  unshare --map-current-user --net "$V" benchmarks/matrix_report.py | cmp - benchmarks/results/matrix-proof.json
MODEL_POOL_CONSUMER=reading-trace \
  unshare --map-current-user --net "$V" benchmarks/reading_refusals.py | cmp - benchmarks/results/reading-refusals.json
```

O motor, a instalação, as revisões e as entradas ficam sob responsabilidade do projeto. Os recibos agregados referenciam os ficheiros privados por hash. O ambiente anterior e os recibos de diagnóstico ficam disponíveis para comparação. A reversão da instalação foi ensaiada no ambiente temporário. Nenhuma integração adicional foi ativada.

### Verificação da disponibilidade de visão

A [interrupção de visão](image-refusals-plan.json) e a [continuação](image-refusals-tail-plan.json) mantêm os pesos originais, o índice das 857 imagens COCO com licença 4 e as duas seleções de 256 imagens. Os identificadores das licenças e as referências por imagem constam do [inventário](coco-files.json). Os dois pedidos interrompidos do elemento 32 do primeiro índice ficam excluídos. O ambiente inicial desta auditoria tinha ONNX mas o módulo `PIL` não estava disponível. A importação do adaptador falhou nesse ambiente. O primeiro caso não foi repetido. As respostas não foram conservadas antes de interromper. Os outros dois casos correram numa cópia do ambiente com a dependência Pillow 11.3.0 da reserva do projeto, confirmada pelo hash em [local-cpu312.txt](local-cpu312.txt).

A [prova do planeador](vision-dependencies-plan.json) usou a primeira fotografia da primeira seleção, fora das interrupções e recusas. O processo de instalação local acrescentou unicamente a dependência anterior entre as duas medições. Os dois modelos já existiam no perfil normal. Sem acesso à rede externa, as verificações seguintes reconstituem os relatórios guardados, sem novas chamadas aos modelos.

```sh
P=$PWD/artifacts/benchmarks/v1
export MODEL_POOL_HOME=$PWD/artifacts/store PYTHONPATH=$PWD/benchmarks:$PWD
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
T=$P/matrixproof
MODEL_POOL_CONSUMER=visual-trace TMPDIR=$T XDG_RUNTIME_DIR=$T \
  unshare --map-current-user --net "$T/visual/env/bin/python" benchmarks/image_refusals_tail.py | cmp - benchmarks/results/image-refusals-tail.json
T=$P/visiondeps
MODEL_POOL_CONSUMER=vision-check TMPDIR=$T \
  unshare --map-current-user --net "$T/validator/env/bin/python" benchmarks/vision_dependencies.py | cmp - benchmarks/results/vision-dependencies.json
```

### Verificação da seleção crítica KPLIB

O [plano](selection-trace-plan.json) usa os mesmos ficheiros locais e a mesma revisão de KPLIB que [Q07](selection_review.py), sem aquisição. O comando confere a integridade dos dados e das respostas privadas e reconstitui o relatório sem executar de novo o otimizador. A opção `--run` foi usada uma única vez no ambiente de validação de [visiondeps](results/offline-visiondeps.json). O diretório de respostas fica no projeto para reprodução e a criação exclusiva evita sobrescritas.

```sh
T=$PWD/artifacts/benchmarks/v1/visiondeps
export MODEL_POOL_HOME=$T/kplib-home TMPDIR=$T PYTHONPATH=$PWD/benchmarks:$PWD
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export MODEL_POOL_CONSUMER=selection MODEL_POOL_MAX_STEPS=2 MODEL_POOL_MIN_RISK=critical
V=$T/validator/env/bin/python
unshare --map-current-user --net "$V" benchmarks/selection_trace.py | cmp - benchmarks/results/selection-trace.json
```

### Snips · pedidos fora de um catálogo reduzido

Coucke, A. et al. (2018), [Snips Voice Platform: an embedded Spoken Language Understanding system for private-by-design voice interfaces](https://arxiv.org/abs/1805.10190), Privacy in Machine Learning and Artificial Intelligence, ICML 2018. O repositório [Snips / Sonos](https://github.com/sonos/nlu-benchmark/tree/b86ac7f1577868c42158d0dec77db50956046696/2017-06-custom-intent-engines) disponibiliza a prova de junho de 2017 e a [licença CC0 1.0](https://github.com/sonos/nlu-benchmark/blob/b86ac7f1577868c42158d0dec77db50956046696/LICENSE). Adaptámos as categorias a encaminhamento de pedidos em inglês. A tarefa original avaliava o preenchimento de campos. A prova complementar fica separada das 27 provas v1.

O projeto conserva em `artifacts/benchmarks/v1/snips` a árvore Git, os metadados da revisão e o [arquivo dessa revisão](https://codeload.github.com/sonos/nlu-benchmark/tar.gz/b86ac7f1577868c42158d0dec77db50956046696) como `sonos.tar.gz`. O [plano](snips-plan.json) fixa os hashes de 14 ficheiros e do arquivo, o contrato do ensaio, a máquina, o pacote, o código, as revisões e os orçamentos antes de interpretar os ficheiros de validação. A leitura confirma tamanho e identidade de cada objeto Git. Usa os pequenos ficheiros de treino e todas as frases de validação. O consumidor junta os fragmentos sem etiquetas de campos. Guarda as categorias dos exemplos para votação local. As categorias esperadas dos pedidos só intervêm na pontuação. Nenhum texto é uma instrução para o assistente ou para o sistema.

Cada alternativa usa até 900 segundos para a prova, incluindo construção dos índices e controlos. A soma dos limites é 4 500 segundos. Os quatro processos de vetorização usam uma thread por pedido, lotes até 16 entradas, 60 segundos e 3 500 MiB por chamada. A fusão por MCP permite um passo, 60 segundos e 2 048 MiB. A pesquisa por palavras é local. Cada alternativa constrói os próprios índices. A CLI, `ask` PT/EN e `analyze` são comparados nas extremidades de cada sequência de lotes e fusões. O armazenamento de modelos temporário contém apenas o codificador correspondente e fica vazio na fusão. Usámos o [pacote anterior à alteração do seletor](results/delivery-selectiontrace.json) no ambiente de validação de `visiondeps`.

Os vetores, posições e propostas ficam no armazenamento privado do projeto. Manter os dados para reprodução local e rever a retenção antes de remover artefactos. O procedimento seguinte confere o plano e os recibos e refaz a votação sem inferência. A criação inicial com `snips_trial.py --pin` e `--run` usa criação exclusiva. O resultado público contém apenas agregados e hashes.

```sh
T=$PWD/artifacts/benchmarks/v1
export TMPDIR=$T/snips PYTHONPATH=$PWD/benchmarks:$PWD
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MODEL_POOL_CONSUMER=snips-review
V=$T/visiondeps/validator/env/bin/python
unshare --map-current-user --net "$V" benchmarks/snips_score.py | cmp - benchmarks/results/snips.json
```

O [ensaio de sensibilidade](review_shift.py) usa só os registos agregados. Com os registos locais já reconstruídos por `benchmarks/ledger.py`, o comando abaixo percorre as oito populações sem as misturar. A versão da CLI é a do código-fonte de desenvolvimento.

```sh
PYTHONPATH="$PWD/src:$PWD/benchmarks:$PWD" unshare --map-current-user --net .venv/bin/python benchmarks/review_shift.py | cmp - benchmarks/results/review-shift-nlu.json
```

O [recibo com o registo alargado](results/review-shift-nlu.json) mantém os 96 resultados do [recibo original](results/review-shift.json). Só mudou a identificação do registo de experiências após incluir NLU++.

### Consulta opcional do segundo especialista

O [ensaio direto](bound-online-plan.json) reutiliza o catálogo e os lotes de exemplos E5 de HINT3 Sofmattress. O [ensaio histórico](bound-replay-plan.json) depende dos recibos privados de HINT3, MInDS-14, Snips, Banking77 com categorias retiradas e CLINC. Aplicam-se as condições de acesso de cada fonte já descritas acima. Não houve aquisição de dados ou pesos. Os textos, categorias por pedido, tempos individuais e índices permanecem no projeto, em armazenamento privado. O exemplo de consumidor envia ao verificador apenas posições, grupos numéricos locais, dimensão e identificador do âmbito.

Os programas `bound_online.py` e `bound_replay.py` fixaram cada plano com `--pin` antes da respetiva execução única com `--run`. A conferência abaixo usa o pacote de desenvolvimento instalado no ambiente isolado, verifica a identidade das dependências da experiência e lê os recibos existentes. Requer a mesma máquina e a mesma afinidade disponível. Não repetir a recolha nos diretórios existentes.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/rankbound
export TMPDIR="$R" PYTHONPATH=$PWD/benchmarks:$PWD OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MODEL_POOL_CONSUMER=vote-review
V=$R/validator/env/bin/python
unshare --map-current-user --net "$V" benchmarks/bound_online.py | cmp - benchmarks/results/bound-online.json
unshare --map-current-user --net "$V" benchmarks/bound_costs.py | cmp - benchmarks/results/bound-costs.json
unshare --map-current-user --net "$V" benchmarks/bound_replay.py | cmp - benchmarks/results/bound-replay.json
```

Os [testes públicos](test_bound_review.py) conferem as contagens anteriores da dupla, a distribuição dos limites e os custos agregados sem as consultas privadas.

### NLU++ · pedidos com várias intenções

Casanueva, Vulić, Spithourakis e Budzianowski publicaram o [NLU++](https://aclanthology.org/2022.findings-naacl.154/). A [revisão da PolyAI](https://github.com/PolyAI-LDN/task-specific-datasets/tree/57ec275d8078af65b7731c2a98be812d844a6d6b/nlupp) inclui as [divisões oficiais](https://github.com/PolyAI-LDN/task-specific-datasets/blob/57ec275d8078af65b7731c2a98be812d844a6d6b/nlupp/README.md) e a [licença CC BY 4.0](https://github.com/PolyAI-LDN/task-specific-datasets/blob/57ec275d8078af65b7731c2a98be812d844a6d6b/LICENSE). Adaptação local para recuperação de exemplos e avaliação do conjunto de intenções. Excluímos o preenchimento de campos. Não executamos pedidos nem instruções da coleção.

A aquisição administrativa guardou apenas a árvore Git recursiva `05eb3f1c7b43a6e1f2b8576b882115423e9031e3`, a licença, o README de NLU++ e os 40 JSON `nlupp/data/{banking,hotels}/fold{0..19}.json` desta revisão, com diretórios por domínio. O [leitor](nlu_vectors.py) compara dimensões e identificadores Git antes de ler as perguntas. O [plano dos vetores](nlu-vectors-plan.json) fixa os SHA-256, os dois modelos já disponíveis, o ambiente, o orçamento e a hipótese. As representações de pesquisa e exemplo foram calculadas separadamente por função, sem rótulos, ajuste de pesos ou estatísticas do conjunto de teste. Os dados privados e os recibos ficam em `artifacts/benchmarks/v1/nlupp`.

O [plano da comparação](nlu-review-plan.json) fixa o consumidor e o avaliador antes da pesquisa. Para cada par consecutivo de divisões de teste do regime grande, o catálogo usa só as outras 18 divisões do mesmo domínio. Retiramos do catálogo todos os textos iguais a qualquer consulta desse par após normalizar maiúsculas e espaços. Uma repetição coerente contribui uma vez. Uma repetição com anotações contraditórias fica excluída. Nunca removemos a consulta da avaliação. Como o mesmo exemplo pode servir de apoio noutra divisão, os resultados partilham exemplos. A prova suplementar não altera os desafios v1.

Os programas `nlu_vectors.py` e `nlu_trial.py` usam `--pin` e depois `--run` uma vez por etapa. A conferência seguinte lê os recibos já fechados, refaz a pesquisa e a votação, verifica os rastos e usa as referências para pontuar. Requer os dados locais e o ambiente de validação identificado no plano.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/nlupp
V=$P/rankbound/validator/env/bin/python
export TMPDIR="$R" PYTHONPATH=$PWD/benchmarks:$PWD OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MODEL_POOL_CONSUMER=intent-review
unshare --map-current-user --net "$V" benchmarks/nlu_score.py | cmp - benchmarks/results/nlu-review.json
unshare --map-current-user --net "$V" benchmarks/nlu_cues.py | cmp - benchmarks/results/nlu-cues.json
```

O último comando valida também o [diagnóstico posterior de omissões](nlu-cues-plan.json). O programa `nlu_cues.py` fixou a regra com `--pin` depois de conhecermos o resultado principal. Apenas reabre os recibos e os mesmos exemplos locais. Não envia textos para o exterior nem recalcula os vetores com os modelos. Os relatórios públicos contêm totais e hashes.

### Pedidos compostos em português e inglês

O [plano](compound-plan.json) fixa os dois pacotes, quatro ficheiros de exemplos lidos como texto, os pedidos e os critérios. A instalação de desenvolvimento usou `offline_warm.py` com uma cópia privada por reflink da cache de `offline-rankbound.json`. O programa verifica o recibo, o pacote anterior e os registos da instalação e reversão antes de criar a cópia. O ambiente virtual é novo e mantém a verificação de hashes das dependências.

Fixámos o plano com `compound_trial.py --pin` e executámos uma vez `before` com `$P/rankbound/validator/env/bin/python` e `after` com `$V`, cada um com a sua pasta de modelos inicialmente vazia em `$R`. Para conferir as respostas locais e o resumo sem repetir a inferência, executar na raiz do projeto.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/compound
export TMPDIR="$R" UV_CACHE_DIR="$P/ci-matrix-cache" UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONPATH=$PWD/benchmarks:$PWD OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MODEL_POOL_CONSUMER=compound-review
V=$R/validator/env/bin/python
unshare --map-current-user --net "$V" benchmarks/compound_trial.py | cmp - benchmarks/results/compound-review.json
```

O [controlo de operações e faturas](results/compound-field.json) usou `scripts/field_review.py operations invoices` em isolamento de rede com o Python do ensaio completo, `PYTHONPATH=$PWD/src`, `TMPDIR=$R` e `MODEL_POOL_HOME=$R/daily`. O servidor herda esse ambiente. O teste lê `docs/pilot.json`, gera documentos temporários e compara a interface de `server.py` com o HEAD local `ba2383cf34909843071715191488cbf2565e76d4`. Tempos e memória podem variar.

### Turismo a dois anos

Usámos os dois ficheiros originais da [prova anterior](#turismo-e-custo-da-previsão) e a respetiva ordem por hash. O [novo plano](tourism-long-plan.json) fixa as 12 primeiras séries elegíveis de cada frequência, o orçamento e a análise principal. O programa `tourism_long.py` executou primeiro `probe` em valores sintéticos, depois `pin` e por fim `run` uma única vez. Os registos privados ficam em `artifacts/benchmarks/v1/tourism-long`. O executor só converte em números o histórico anterior aos dois anos de avaliação.

A conferência seguinte exige o ambiente de validação do pacote de pedidos compostos. O primeiro comando de avaliação reconstrói os quatro pedidos de cada estratégia recursiva e a previsão direta, confere os hashes e só depois calcula os erros. O segundo compara os primeiros seis meses com os recibos anteriores e volta a calcular a métrica nos 18 meses finais.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/compound
export TMPDIR="$R" UV_CACHE_DIR="$P/ci-matrix-cache" UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONPATH=$PWD/benchmarks:$PWD OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MODEL_POOL_CONSUMER=compound-review
V=$R/validator/env/bin/python
D=$P/tourism-long
export TMPDIR="$D" MODEL_POOL_HOME="$D/store" MODEL_POOL_CONSUMER=visitor-series
unshare --map-current-user --net "$V" benchmarks/tourism_long_score.py | cmp - benchmarks/results/tourism-long.json
unshare --map-current-user --net "$V" benchmarks/tourism_long_audit.py | cmp - benchmarks/results/tourism-long-audit.json
```

Para a [confirmação](tourism-confirm-plan.json), `tourism_confirm.py` reutiliza os mesmos programas com `D=$P/tourism-confirm`, `TMPDIR=$D` e `MODEL_POOL_HOME=$D/store`. Apenas muda a população e os destinos dos registos. Os modos `pin` e `run` são de uso único. Os modos `score` e `audit` verificam os recibos depois do fecho dos dois grupos. O primeiro produz `results/tourism-confirm.json`, necessário para executar o segundo.

Em 21 de dezembro de 2026 os dois relatórios foram confirmados byte a byte depois do fecho dos 610 casos. A verificação seguinte preserva a tentativa única e usa a instalação isolada original.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/compound
export TMPDIR="$R" UV_CACHE_DIR="$P/ci-matrix-cache" UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONPATH=$PWD/benchmarks:$PWD OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MODEL_POOL_CONSUMER=compound-review
V=$R/validator/env/bin/python
D=$P/tourism-confirm
export TMPDIR="$D" MODEL_POOL_HOME="$D/store" MODEL_POOL_CONSUMER=visitor-series
unshare --map-current-user --net "$V" benchmarks/tourism_confirm.py score | cmp - benchmarks/results/tourism-confirm.json
unshare --map-current-user --net "$V" benchmarks/tourism_confirm.py audit | cmp - benchmarks/results/tourism-confirm-audit.json
```

### Ordem da pesquisa e âmbito das exclusões

O [ensaio sobre exclusões](intro_search.py) mantém os 64 casos da [prova anterior](#pedidos-compostos-em-português-e-inglês) e acrescenta 32 casos com pesquisa antes da contagem, aspas simples tipográficas ou listas de exclusões. Usámos `--pin`, `before` com o pacote `compound` e `after` com `introsearch`, em ambientes isolados e pastas de modelos inicialmente vazias. O comando seguinte confere o resumo e os identificadores dos registos locais.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/introsearch
export TMPDIR="$R" UV_CACHE_DIR="$P/ci-matrix-cache" UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONPATH=$PWD/benchmarks:$PWD OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MODEL_POOL_CONSUMER=compound-review
V=$R/validator/env/bin/python
unshare --map-current-user --net "$V" benchmarks/intro_search.py | cmp - benchmarks/results/introsearch-review.json
```

### Reserva de lugares e ordem de consulta

Usámos as [transcrições do MInDS-14](#pedidos-falados-em-português-e-inglês), os catálogos de [Banking77](#pedidos-de-apoio-com-e-sem-categoria-disponível) e de [CLINC OOS+](#pedidos-fora-do-catálogo-em-clinc-oos), nas condições de acesso e atribuição já indicadas. As transcrições, as categorias, os índices, os vetores e os recibos por pedido ficam no diretório privado do projeto. Reutilizámos os pesos existentes de E5 e MiniLM. O segundo ensaio só reproduz classificações anteriores e verifica as decisões de paragem por MCP.

No ambiente isolado de `reservedcheck`, [reserved_trial.py](reserved_trial.py) fixou o [plano](reserved-check-plan.json) com `--pin` e executou `--run` uma vez. Para o [segundo plano](reserved-order-plan.json), [reserved_order.py](reserved_order.py) usou `pin` e `run` uma vez, com um armazenamento vazio. Conservar ambos os conjuntos de recibos. Para conferir os [resultados](qualification-060.md#reserva-de-lugares-e-ordem-de-consulta) sem nova inferência, executar na raiz do projeto com os artefactos originais disponíveis.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/reservedcheck
export TMPDIR="$R" UV_CACHE_DIR="$P/ci-matrix-cache" UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONPATH=$PWD/benchmarks:$PWD OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MODEL_POOL_CONSUMER=reserved-review
V=$R/validator/env/bin/python
export MODEL_POOL_HOME="$R/order/empty"
unshare --map-current-user --net "$V" benchmarks/reserved_score.py | cmp - benchmarks/results/reserved-check.json
unshare --map-current-user --net "$V" benchmarks/reserved_order.py score | cmp - benchmarks/results/reserved-order.json
```

### Rasto dos alinhamentos com medidas

O [plano de repetição](alignment-trace-plan.json) reutiliza as [medidas e os registos de contabilidade](#reprodução-das-medições-e-da-revisão-de-registos) com os mesmos textos, alterações, métodos e limites do [plano original](units-plan.json). O programa [alignment_trace.py](alignment_trace.py) confirmou os hashes, as duas revisões dos modelos e a instalação de `evidencecheck`. Usou `pin` e depois `run` uma única vez. Os três processos usaram servidores residentes, ficheiros e autorizações próprios, sob a mesma identidade de ensaio. A prova de isolamento entre consumidores é separada.

Antes da fixação, um controlo sintético com três frases mostrou que a rejeição por falta de passos já tinha debitado o passo nativo de alinhamento. O avaliador passou a exigir essa cobrança e zero tentativas de modelo. A rejeição por risco crítico e a revogação têm custo de zero passos. A seguir à execução, o [diagnóstico de diferenças](alignment_trace_diff.py) usou os dois pacotes verificados, em processos separados, para reconstituir os controlos de medidas sem inferência. Os textos e os recibos individuais ficam no projeto. Os resultados publicados são agregados. Conservar os pacotes, as entradas, os manifestos e os recibos usados na comparação.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/evidencecheck
export TMPDIR="$R" UV_CACHE_DIR="$P/ci-matrix-cache" UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONPATH=$PWD/benchmarks:$PWD OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MODEL_POOL_CONSUMER=alignment-review
V=$R/validator/env/bin/python
unshare --map-current-user --net "$V" benchmarks/alignment_trace_score.py | cmp - benchmarks/results/alignment-trace.json
unshare --map-current-user --net "$V" benchmarks/alignment_trace_diff.py | cmp - benchmarks/results/alignment-trace-diff.json
```

Em 21 de dezembro de 2026 voltámos a consultar as fontes de R05 e C04. A [página WDC Products](https://webdatacommons.org/largescaleproductcorpus/wdc-products/) identifica dados de 2020. A ficha de [WDC Products 2017](https://huggingface.co/datasets/wdc/products-2017) corresponde a outra coleção. A referência a MIT no [repositório SWE-bench](https://github.com/SWE-bench/SWE-bench) não esclareceu as condições específicas dos enunciados de terceiros na revisão de Lite. Mantemos a pendência de verificação em ambas as provas.

### Políticas de modelos por consumidor

O [controlo de isolamento](launcher_scope.py) usa duas ligações stdio residentes e chamadas sequenciais. A pasta temporária reúne referências aos pesos locais verificados do E5 e do MiniLM. A opção de investigação só vigora no ensaio. A comparação usa as três frases bilingues sintéticas do próprio programa. O recibo inclui os hashes dos auxiliares e da instalação. O comando volta a executar inferência local para confirmar o agregado, sem consultar dados externos.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/launchpolicy
export TMPDIR="$R" UV_CACHE_DIR="$P/ci-matrix-cache" UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never PYTHONPATH=$PWD/benchmarks:$PWD OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MODEL_POOL_CONSUMER=scope-review
V=$R/validator/env/bin/python
unshare --map-current-user --net "$V" benchmarks/launcher_scope.py "$P"/rebuilt-launchpolicy/*.whl | cmp - benchmarks/results/launcher-scope.json
```

### Disponibilidade antes da inferência

O [ensaio local de admissão](runtime_admission.py) usa duas instalações reduzidas em Python 3.12 com os mesmos pacotes opcionais, uma com `launchpolicy` e a seguinte com `runtimecheck`. O controlo completo usa o ambiente offline com as 130 dependências fixadas e a árvore de fontes da compilação de `runtimecheck`. O programa verifica cada árvore carregada contra o conteúdo do respetivo wheel e confirma os hashes dos pesos. Conservámos a instalação original após a reversão.

As entradas sintéticas de [make_test_documents.py](../scripts/make_test_documents.py) e a gravação gerada com `espeak-ng` estão em `runtimecheck/fixtures`. O código fixa o texto, os rótulos e a consulta de controlo. Cada pedido permite um passo, uma thread e 60 segundos. A comparação exige os mesmos conteúdos e revisões, uma pré-visualização sem execução e um resultado com evidência ou uma recusa explícita.

A preparação revelou dois pressupostos errados no avaliador. A lista genérica de dependências em falta no Docling aumenta para um pedido PDF. A resposta pública de OCR expõe o texto em `pages`. Os primeiros registos locais ficaram preservados com os prefixos `receipt-` e `profile-`. A verificação abaixo repete os três controlos finais com o avaliador corrigido, sem alterar os pedidos.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/runtimecheck
F=$(head -n 1 "$R/offline.log")
export TMPDIR="$R" UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
unset PYTHONPATH
for phase in before after full; do
  case "$phase" in
    before) V=$R/before/env/bin/python ;;
    after) V=$R/validator/env/bin/python ;;
    full) V=$F/env/bin/python; export PYTHONPATH="$F/source/src" ;;
  esac
  unshare --map-current-user --net "$V" benchmarks/runtime_admission.py "$phase" | cmp - "benchmarks/results/runtime-$phase.json"
done
```

### Transferência do E5 centrado para outros catálogos

A [hipótese fixada](center-transfer-plan.json) vem do [ensaio com preços](qualification-060.md#quanto-tempo-vale-evitar-um-erro-de-alinhamento). Os novos catálogos portugueses provêm de `/usr/share/locale/pt/LC_MESSAGES`. A consulta local `rpm -qf` registou as versões e as licenças declaradas no plano. O GRUB usa GPL-3.0-or-later, a configuração de impressoras e o GWeather usam GPL-2.0-or-later. Guardámos cópias privadas no projeto, em `artifacts/benchmarks/v1/centertransfer/inputs`. As entradas com plurais, as inalteradas ou ambíguas e as coincidências em qualquer idioma com os 51 catálogos anteriores foram excluídas antes da amostragem. Restaram 1 226, 602 e 555 pares curtos elegíveis, respetivamente. A seleção por hash fixou 320 por aplicação, metade para fornecer as origens e a outra metade para fornecer os candidatos de substituição.

O [adaptador](center_transfer.py) reutiliza as nove configurações, os limites, as instruções PT e EN e os controlos de recusa de [priced-validation](priced-validation-plan.json). O programa verificou os pesos, os ficheiros do motor e o ambiente isolado. Os modos `plan` e `run` são exclusivos. Quatro processos trataram blocos separados com ordem de execução rotativa. Cada chamada de alinhamento dispôs de 120 segundos, 3 500 MiB, duas threads e 36 passos. O observador verifica eventos dos processos Python e marcadores privados na comunicação. Esta cobertura não inclui todas as chamadas de sistema.

Para conferir os dois resultados a partir das previsões seladas, sem nova inferência, executar na raiz do projeto.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/centertransfer
V=$P/runtimecheck/validator/env/bin/python
export PYTHONPATH=$PWD/benchmarks:$PWD UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never OPENBLAS_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 MODEL_POOL_CONSUMER=catalog-transfer HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export TMPDIR="$R"
umask 077
unshare --map-current-user --net "$V" benchmarks/center_transfer.py score | cmp - benchmarks/results/center-transfer.json
unshare --map-current-user --net "$V" benchmarks/center_audit.py | cmp - benchmarks/results/center-audit.json
```

### Tabelas de fusos horários por referências locais

Os ficheiros `zone.tab` e `zone1970.tab` indicam domínio público nos cabeçalhos. Vieram de `/usr/share/zoneinfo` no pacote Fedora `tzdata-2026f-1.fc44.noarch`. O [plano](zone-review-plan.json) fixa hashes das cópias privadas em `artifacts/benchmarks/v1/lineproof/inputs`, das duas compilações existentes sob `rebuilt-runtimecheck` e `rebuilt-lineproof`, do código de aquisição e das onze partições. Só os dados de texto foram utilizados. A prova não valida regras para cálculo de horas.

O [consumidor](zone_review.py) lê ficheiros autorizados temporariamente numa pasta isolada por versão. Usa um serviço principal e outro consumidor com o mesmo armazenamento vazio. Um observador de eventos Python acompanha os dois servidores. Os testes cobrem marcadores em stdio, referências alheias, revogação, exclusões, passos, carregamentos, geração, tempo e máximo de memória residente do processo principal. A observação é limitada aos processos e eventos indicados e não mede todas as chamadas do sistema. O isolamento de rede abrange também a CLI. O plano foi escrito com a ação `plan` antes de correr `runtimecheck` e `lineproof`, uma única vez por destino. O caso de terminação usa um defeito já observado com entradas artificiais e fica separado da avaliação principal.

Para conferir os dados e resultados locais sem repetir inferência ou mudar instalações, executar na raiz do projeto.

```sh
set -eo pipefail
R=$PWD/artifacts/benchmarks/v1/lineproof
V=$R/validator/env/bin/python
unset PYTHONPATH
unshare --map-current-user --net "$V" benchmarks/zone_review.py plan | cmp - benchmarks/zone-review-plan.json
unshare --map-current-user --net "$V" benchmarks/zone_replay.py | cmp - benchmarks/results/zone-replay.json
```

A comparação com os ficheiros públicos usa [24 medições](zone_records.py). Os [testes](test_zone_review.py) verificam as duas versões sem depender das tabelas privadas. A recontagem local exige as cópias e os resultados selados do projeto.

Para repetir apenas o [diagnóstico de terminações](line_endings.py) em Python 3.12 com o mesmo pacote, usar o armazenamento vazio do projeto.

```sh
set -eo pipefail
R=$PWD/artifacts/benchmarks/v1/lineproof
V=$R/validator/env/bin/python
unset PYTHONPATH
export MODEL_POOL_CONSUMER=zone-review MODEL_POOL_HOME="$R/empty" XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net "$V" benchmarks/line_endings.py | cmp - benchmarks/results/line-endings.json
```

### Planeamento de pacotes de catálogos ISO

O [plano](catalog-pack-plan.json) fixa as oito tabelas JSON de `/usr/share/iso-codes/json/iso_*.json` e o respetivo número de entradas. A consulta local de `rpm -qf` identificou nos oito ficheiros o pacote Fedora `iso-codes-4.20.1-3.fc44` com licença declarada LGPL-2.1-or-later. Conservámos cópias internas em `artifacts/benchmarks/v1/equationcheck/inputs`. Só se publicam contagens, nomes, hashes e resultados numéricos. O [consumidor](../examples/catalog_pack.py) apenas planeia. Não instala nada.

A ação `plan` do [ensaio](catalog_trial.py) precedeu as duas aquisições. As ações `lineproof` e `equationcheck` usam cada uma o ambiente local `validator/env` da versão correspondente com os ficheiros conferidos contra o wheel reconstruído. O ambiente fixa `MODEL_POOL_CONSUMER=balance-review`, `MODEL_POOL_MIN_RISK=critical`, `OMP_THREAD_LIMIT=1`, uma pasta vazia para modelos e isolamento de rede. Cada pedido permite 20 segundos, uma thread, 1 024 MiB e dois passos. O conjunto por orçamento tem 240 segundos. Os marcadores privados cobrem caminhos, nomes e um ficheiro sentinela em respostas e registos de erro. O observador verifica eventos Python e execução offline dos processos de cálculo. A memória máxima medida abrange a árvore do processo de cálculo. Não há rastreio de todas as chamadas do sistema.

Para conferir os dados, as alternativas e o registo local sem nova aquisição, executar na raiz do projeto.

```sh
set -eo pipefail
R=$PWD/artifacts/benchmarks/v1/equationcheck
V=$R/validator/env/bin/python
export PYTHONPATH=$PWD/benchmarks:$PWD
unshare --map-current-user --net "$V" benchmarks/catalog_trial.py plan | cmp - benchmarks/catalog-pack-plan.json
unshare --map-current-user --net "$V" - <<'PY'
import json
from catalog_records import records
from catalog_trial import alternatives, inventory, HERE
from check import require
table = inventory()
rows = list(records())
index = json.loads((HERE / "results/ledger.json").read_bytes())
require(len(rows) == 12 and all(r.key in index["records"] for r in rows), "Ledger")
for version in ("lineproof", "equationcheck"):
    data = json.loads((HERE / "results" / f"catalog-{version}.json").read_bytes())
    for case in data["cases"]:
        require(alternatives(table, case["budget"]) == (case["best"], case["greedy"]), "Alternatives")
PY
```

### Seleção de páginas em manuais PDF

O [plano](page-scope-plan.json) fixa os caminhos relativos a `/usr/share/doc` e os resumos dos manuais de bzip2-devel 1.0.8-23.fc44 (BSD-4-Clause), hwloc-libs 2.16.0-1.fc44 (BSD-2-Clause) e sil-padauk-fonts 3.003-21.fc44 (OFL-1.1). As licenças indicadas são as dos pacotes RPM. Os ficheiros já estavam no sistema. O ensaio lê os originais sem os distribuir. A referência usa Poppler e a leitura usa PDFium. A digitalização sintética já existia em `runtimecheck/fixtures`. O controlo de OCR usa os pesos locais verificados do Tesseract. A prova suplementar permanece fora das 27 provas v1.

Para conferir as entradas e os recibos sem repetir inferência, usar os ambientes completos preservados no projeto. A instalação de ensaio foi revertida. Por isso o comando seleciona explicitamente as fontes testadas de cada compilação. O executor recusa reutilizar o diretório de uma medição. Uma nova execução precisa de uma cópia de trabalho separada com os mesmos dados e diretórios de saída novos.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/pagelimits
export MODEL_POOL_CONSUMER=page-review XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
for key in equationcheck pagelimits; do
    F=$(head -1 "$P/$key/offline.log")
    V="$F/env/bin/python"
    export PYTHONPATH="$F/source/src:$PWD/benchmarks:$PWD" MODEL_POOL_HOME="$F/live"
    unshare --map-current-user --net "$V" benchmarks/page_scope.py plan | cmp - benchmarks/page-scope-plan.json
    unshare --map-current-user --net "$V" - "$key" <<'PY'
import json, sys
from pathlib import Path
from zipfile import ZipFile
import model_pool_mcp
from check import HERE, require
from page_scope import wheel
from page_scope_records import records
with ZipFile(wheel(sys.argv[1])) as package:
    names = [p for p in package.namelist() if p.startswith("model_pool_mcp/") and p.endswith((".py", ".json"))]
    root = Path(model_pool_mcp.__file__).parent.parent
    require(len(names) == 56 and all(package.read(p) == (root / p).read_bytes() for p in names), "Wheel")
rows = list(records())
ledger = json.loads((HERE / "results/ledger.json").read_bytes())
require(len(rows) == 16 and all(r.key in ledger["records"] for r in rows), "Ledger")
PY
done
```

### Apoio técnico com poucos exemplos por categoria

Usámos os ficheiros `AskUbuntuCorpus.json` e `WebApplicationsCorpus.json` de [Braun, Hernandez-Mendez, Matthes e Langen, SIGDIAL 2017](https://aclanthology.org/W17-3622/). O [repositório dos autores](https://github.com/sebischair/NLU-Evaluation-Corpora/tree/9bac08b980f0f570c4166e2d7243c2971df50d8f) identifica a licença [CC BY-SA 3.0](https://github.com/sebischair/NLU-Evaluation-Corpora/blob/9bac08b980f0f570c4166e2d7243c2971df50d8f/LICENSE). As perguntas provêm do Ask Ubuntu e de Web Applications no Stack Exchange. O README e a licença acompanham os originais na pasta privada `artifacts/benchmarks/v1/supporttransfer/inputs`. O [avaliador](support_transfer.py) confere os quatro objetos Git e o [plano](support-transfer-plan.json) fixa os SHA-256. A adaptação usa apenas o texto da pergunta como entrada de pesquisa. O consumidor conserva localmente os rótulos e ignora as respostas, nomes, URLs e entidades. Os pedidos são dados de teste. Nenhuma instrução dos exemplos é executada.

Mantêm-se as divisões originais. A categoria `None` foi retirada apenas dos exemplos de apoio e conservada na avaliação. A prova suplementar permanece fora das 27 provas v1. A recolha pública terminou antes de iniciar os servidores offline. O ambiente reduzido de `pagelimits` contém o pacote testado. O E5 e o MiniLM usam as duas instalações locais já verificadas. Cada processo de inferência vê apenas o modelo em prova. O projeto conserva os vetores, os recibos e as posições localmente para reprodução. Os relatórios públicos do projeto contêm agregados e identificadores de integridade.

Para auditar os lotes, repetir as decisões a partir dos vetores selados e verificar a seleção pela CLI sem voltar a executar inferência, usar os comandos seguintes. Uma medição nova exige uma cópia de trabalho com diretórios de resultados vazios e a mesma revisão das entradas. A criação do plano e das saídas usa escrita exclusiva.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/supporttransfer
V=$P/pagelimits/validator/env/bin/python
export PYTHONPATH="$PWD/benchmarks:$PWD" MODEL_POOL_CONSUMER=support-transfer
export MODEL_POOL_HOME="$R/empty" XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 UV_OFFLINE=1
unshare --map-current-user --net "$V" benchmarks/support_transfer.py report | cmp - benchmarks/results/support-transfer.json
unshare --map-current-user --net "$V" benchmarks/support_decision.py | cmp - benchmarks/results/support-decision.json
```

### Escolha da operação de intenção

A prova reutiliza os [dados e a licença de MASSIVE 1.0](#massive-10--classificação-complementar), os lotes privados de NLI em `artifacts/benchmarks/v1/massive` e os [resultados originais](results/massive.json). Não houve novas aquisições. O plano contém índices e resumos, sem transcrições. O ambiente isolado de cada versão usa apenas o NLI já instalado no armazenamento do projeto. Os recibos de pré-visualização e inferência são separados. As pastas `pagelimits` e `intentroute` dentro da pasta do ensaio são exclusivas de cada execução.

A conferência seguinte reconstitui o plano nos dois ambientes preservados, valida os lotes originais e verifica os diagnósticos contra o índice. Não repete inferência. Uma nova medição necessita de diretórios de execução novos e dos mesmos pacotes.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/intentroute
export PYTHONPATH="$PWD/benchmarks:$PWD" MODEL_POOL_CONSUMER=intent-route
export MODEL_POOL_HOME="$R/empty" XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
for key in pagelimits intentroute; do
    V=$P/$key/validator/env/bin/python
    unshare --map-current-user --net "$V" - "$key" <<'PY'
import sys
from pathlib import Path
from zipfile import ZipFile
from intent_records import records
from intent_route import HERE, PLAN, ROOT, plan, read, require
import model_pool_mcp
require(plan() == read(PLAN), "Plan")
wheel = ROOT.parent / ("rebuilt-" + sys.argv[1]) / "model_pool_mcp-0.5.1-py3-none-any.whl"
with ZipFile(wheel) as package:
    paths = [k for k in package.namelist() if k.startswith("model_pool_mcp/")]
    base = Path(model_pool_mcp.__file__).parent.parent
    require(len(paths) == 56 and all(package.read(p) == (base / p).read_bytes() for p in paths), "Installation")
rows = list(records())
ledger = read(HERE / "results/ledger.json")
require(len(rows) == 4 and all(r.key in ledger["records"] for r in rows), "Ledger")
PY
done
```

### Direção da verificação de afirmações

Reutilizei a cópia local de *The Speex Codec Manual*, Jean-Marc Valin, versão 1.2 Beta 3, 2007, GFDL-1.1-or-later, identificada no [plano do manual](manual-plan.json). O programa [claim_scope.py](claim_scope.py) lê as páginas 7 a 9 com `pdftotext`. O manual fica no armazenamento do projeto. As paráfrases PT e os pares de hipóteses constam do programa. O único modelo é o NLI já instalado. A rede externa esteve inacessível durante as chamadas.

A conferência seguinte reconstitui o [plano](claim-scope-plan.json), verifica os pacotes, as respostas registadas e o índice sem carregar pesos. Uma nova execução de `claim_scope.py` para cada versão exige pastas novas de execução dentro de `claimscope`. As pastas históricas preservam os eventos e registos locais.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/claimscope
export PYTHONPATH="$PWD/benchmarks:$PWD" MODEL_POOL_CONSUMER=claim-scope
export MODEL_POOL_HOME="$R/empty" XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
for key in intentroute claimscope; do
    V=$P/$key/validator/env/bin/python
    unshare --map-current-user --net "$V" - "$key" <<'PY'
import sys
from pathlib import Path
from zipfile import ZipFile
from claim_records import records
from claim_scope import HERE, PLAN, ROOT, plan, read, require
import model_pool_mcp
require(plan() == read(PLAN), "Plan")
wheel = ROOT.parent / ("rebuilt-" + sys.argv[1]) / "model_pool_mcp-0.5.1-py3-none-any.whl"
with ZipFile(wheel) as package:
    paths = [k for k in package.namelist() if k.startswith("model_pool_mcp/")]
    base = Path(model_pool_mcp.__file__).parent.parent
    require(len(paths) == 56 and all(package.read(p) == (base / p).read_bytes() for p in paths), "Installation")
rows = list(records())
ledger = read(HERE / "results/ledger.json")
require(len(rows) == 4 and all(r.key in ledger["records"] for r in rows), "Ledger")
PY
done
```

### Conferência de custos em caso de conflito

O [ensaio de regressão](claim_cost.py) reutiliza os mesmos excertos e os modelos `mmarco-minilm` e `nli-minilm` no armazenamento do projeto. Os recibos incluem as revisões e o resumo do programa. As pré-condições de verificação offline do manual e dos ambientes são as da secção anterior. O comando seguinte valida os dois recibos publicados sem inferência.

```sh
PYTHONPATH="$PWD/src:$PWD/benchmarks" .venv/bin/python -m unittest test_claim_cost
```

Para repetir com pesos, na raiz do projeto, usar um espaço privado temporário e os pacotes de validação preservados. Os picos de memória podem variar.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/claimcost
export PYTHONPATH="$PWD/benchmarks:$PWD" MODEL_POOL_CONSUMER=claim-scope
export MODEL_POOL_HOME="$R/empty" XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
for key in claimscope claimcost; do
    V=$P/$key/validator/env/bin/python
    unshare --map-current-user --net "$V" benchmarks/claim_cost.py "$key"
done
```

### Segunda opinião sobre decisões guardadas

O [programa](selective_review.py) reutiliza os artefactos locais dos ensaios [SciFact](results/r03-claims.json), [SciQ](results/sciq.json) e [Belebele](results/passage.json) com as mesmas condições de acesso. Não adquire modelos nem dados. É necessário o leitor local Q05 para o ficheiro SciQ, os registos de experiência, a cópia original das entradas e os recibos privados de cada ensaio. A comparação antiga de SciQ com `--marginal` usa o ambiente preservado de `claimcost` para reproduzir o resumo histórico da implementação.

Para conferir a [nova simulação](results/selective-review.json) e um dos nove pares, usar o pacote de desenvolvimento preservado. Cada recibo contém a contagem de escolhas coincidentes e uma impressão digital do emparelhamento. Só o avaliador com as entradas pode confirmar a igualdade das respostas. Os ficheiros públicos não contêm os textos das perguntas ou passagens.

```sh
set -eo pipefail
P=$PWD/artifacts/benchmarks
R=$P/v1/reviewgate
V=$R/validator/env/bin/python
export MODEL_POOL_CONSUMER=review-gate MODEL_POOL_HOME="$R/empty" XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export PYTHONPATH="$PWD/benchmarks:$PWD" OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
flock -n "$P/v1/reviewgate.lock" unshare --map-current-user --net "$V" benchmarks/selective_review.py | cmp - benchmarks/results/selective-review.json
unshare --map-current-user --net "$V" -m model_pool_mcp.cli qualification --escalation 10 \
  "$P/experiments/e92a7c68898f76c61f6644a71c10a258ec8cbb334d5d1c2ae2449de8faf18421.json" \
  "$P/experiments/fd57710513d4331b4f4818d6a452ee3465b5f53d65fe4a3f209a6d04f475b475.json" \
  "$R/3ff1d97f54a57a008a8f346f68e0dca53789c227070c10c0244b57bdd13bb470.json"
```

Os [testes do relatório](test_selective_review.py) permitem verificar os agregados sem as entradas privadas. A métrica de tempo dos votos separados do SciQ é a da chamada que forneceu o voto. As projeções dos componentes de Belebele ficam fora das comparações diretas da CLI.

A [conferência do motor](review_gate_replay.py) exige o conteúdo do [pacote desta etapa](results/delivery-reviewgate.json). O programa anterior para SciQ conserva o vínculo ao pacote histórico. Com o mesmo ambiente da secção anterior, a conferência das decisões corre sem carregar modelos.

```sh
unshare --map-current-user --net "$V" benchmarks/review_gate_replay.py | cmp - benchmarks/results/review-gate-replay.json
```

### Pesquisa local na ajuda do GNOME

A origem é o GNOME User Documentation Project, `gnome-user-docs 50.7-1.fc44`, CC BY-SA 3.0 conforme `/usr/share/help/C/gnome-help/legal.xml`. O [leitor](help_pages.py) consulta as páginas Mallard instaladas em `/usr/share/help/{pt,C}/gnome-help` e guarda o resumo SHA-256 de cada ficheiro usado. Utilizámos os títulos e os parágrafos diretos de cada tópico, normalizados e limitados a 480 caracteres. Os textos, índices de correspondência e respostas ficam no projeto em armazenamento privado. O relatório público contém apenas contagens, tempos e resumos de integridade.

A [execução](desk_help.py) usou a instalação completa de [reviewgate](results/delivery-reviewgate.json) com E5 local, um fluxo por inferência e quatro servidores sem rotas externas. Os quatro grupos alternaram a ordem das pesquisas. O plano foi fixado antes de produzir as respostas. Para conferir as respostas seladas no mesmo projeto, sem novas inferências, executar a partir da raiz com Bash.

```sh
set -eC
umask 077
P=$PWD/artifacts/benchmarks/v1
R=$P/deskhelp
F=$(head -1 "$P/reviewgate/offline.log")
V="$P/reviewgate/validator/env/bin/python"
export PYTHONPATH="$PWD/benchmarks:$PWD" MODEL_POOL_CONSUMER=desk-help MODEL_POOL_HOME=$R/empty XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 UV_OFFLINE=1
unshare --map-current-user --net "$V" benchmarks/desk_help_score.py | cmp - benchmarks/results/desk-help.json
```

A [chave do plano](desk-help-plan.json) está no [relatório](results/desk-help.json), juntamente com o resumo do selo das 192 respostas agrupadas. O [avaliador](desk_help_score.py) reconstrói as listas, as primeiras posições e as perdas a partir da cópia local e verifica os contadores dos processos. O ensaio não requer alterações na documentação do sistema nem acesso à reserva.

### Referências obrigatórias em excertos de manuais

Utilizámos as versões instaladas dos manuais de `man`, `apropos` e `whatis` do projeto man-db 2.13.1 em inglês e português de Portugal. Os seis ficheiros pertencem ao pacote `man-db-2.13.1-3.fc44`. O cabeçalho do manual de `man` remete para a GPLv2 da distribuição. Os textos ficam locais. O [plano](literal-plan.json) identifica os ficheiros por SHA-256 e fixa os programas de execução e conferência. O [leitor](literal_trial.py) chama `man -l` para renderizar o ficheiro local e `col -bx` para retirar os caracteres de apresentação. O consumidor acrescenta a identificação do manual a cada excerto.

O relatório é um diagnóstico suplementar do mecanismo. As perguntas foram escritas para este teste e a construção dos oito candidatos usa o nome da opção. A prova de entrega usa o mesmo pacote reconstruído e o ambiente de validação do projeto. Para reproduzir a conferência das observações seladas, executar na raiz com Bash, com a mesma versão dos manuais e dos utilitários.

```sh
set -eC
umask 077
P=$PWD/artifacts/benchmarks/v1
R=$P/literalproof
V="$R/validator/env/bin/python"
export PYTHONPATH="$PWD/benchmarks:$PWD" MODEL_POOL_CONSUMER=literal-proof MODEL_POOL_HOME=$R/empty XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 UV_OFFLINE=1
unshare --map-current-user --net "$V" benchmarks/literal_score.py | cmp - benchmarks/results/literal-proof.json
```

O [avaliador](literal_score.py) verifica a posição dos dois textos por uma expressão regular separada do código do motor. Confere a escolha com a do método anterior seguida de um filtro no consumidor, os recursos, o número de processos e a identidade do pedido. A reprodução usa o E5 local apenas para verificar a identidade dos pesos. A opção permanece experimental.

O [controlo posterior](literal_control.py) usou a mesma população, num armazenamento vazio, com duas consultas ao contrato `literal` por caso. Para conferir o relatório a partir das decisões privadas usar o ambiente do bloco anterior e executar `unshare --map-current-user --net "$V" benchmarks/literal_control.py replay | cmp - benchmarks/results/literal-control.json`. A conferência repete a agregação e valida contagens, tempos e identidade das entradas. As respostas textuais foram verificadas durante o ensaio e não foram conservadas.

### Catálogo de teclados XKB

Origem local `/usr/share/X11/xkb/rules/base.lst`, do pacote `xkeyboard-config-2.47-1.fc44`. O RPM declara licenças HPND, HPND-sell-variant, X11, X11-distribute-modifications-variant, MIT, MIT-open-group e xkeyboard-config-Zinoviev. A cópia privada `artifacts/benchmarks/v1/linelookup/rules.txt` preserva os bytes do original. O ensaio leu a cópia com uma autorização temporária revogada no fim. Nenhuma disposição de teclado foi alterada.

O [plano original](line-lookup-plan.json) fixou a divisão, os critérios, as instruções, os limites e a identidade do pacote antes das chamadas. A primeira execução parou quando uma referência do controlo atingiu 2 437 ocorrências e apenas as primeiras 500 posições foram devolvidas. O [primeiro aditamento](line-lookup-retry.json) conservou os dez pares afetados como incompletos. Essa repetição parou antes de gravar o relatório porque o avaliador esperava oito arranques de intérprete em vez de sete. O [segundo aditamento](line-lookup-audit.json) corrigiu a conta para um servidor e seis CLI. Os dois registos de falha, os eventos e os programas anteriores ficaram em armazenamento privado. O [programa de repetição](line_retry.py) confirma que a alteração do programa inicial se limita à contagem de processos. Só a execução completa entra no [relatório](results/line-lookup.json). Não mudou a amostra, o motor, o critério para escolher uma linha ou a resposta esperada de qualquer caso.

Para reconstruir os resultados a partir da cópia local e verificar os resumos sem contactar o MCP, executar na raiz do projeto.

```sh
PYTHONPATH="$PWD/src:$PWD/benchmarks:$PWD" unshare --map-current-user --net .venv/bin/python benchmarks/line_replay.py
```

A [conferência](line_replay.py) usa expressões regulares sobre as referências do catálogo e repete a interseção por fragmentos. O [adaptador](line_records.py) verifica a proveniência dos programas, os limites de execução e os identificadores das provas. O resumo público evita divulgar os textos completos e a autorização. A repetição sem servidor não volta a medir tempos ou pico de memória.

### Custo dos modelos selecionados

A [prova operacional](cost_plan.py) reutiliza o par PT e EN da matriz Tatoeba, os pesos E5 e MiniLM já verificados e dois controlos locais de reordenação e inferência com os modelos instalados. Não acrescenta dados de qualificação. A primeira execução ficou em `artifacts/benchmarks/v1/costplan/trial`. Para repetir a partir do ambiente local de validação, usar a raiz do projeto. O comando reserva uma pasta nova para o registo, guarda a repetição ao lado e compara todas as saídas salvo a duração observada. Preservar os originais, o plano, a instalação e os relatórios para auditoria offline.

```sh
set -eC
umask 077
P=$PWD/artifacts/benchmarks/v1
R=$P/costplan
V="$R/validator/env/bin/python"
export PYTHONPATH="$PWD/benchmarks:$PWD" MODEL_POOL_CONSUMER=cost-plan MODEL_POOL_HOME=$R/empty XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 UV_OFFLINE=1
label=$(mktemp -d "$R/replay-XXXXXXXX")
unshare --map-current-user --net "$V" benchmarks/cost_plan.py run "$(basename "$label")-audit" 2> "$label/server.log"
"$V" - "$label-audit/report.json" <<'PY'
import json, sys
from pathlib import Path
def read(path):
    report = json.loads(Path(path).read_text())
    for item in [*report["routes"], *report["claims"].values()]:
        assert 0 < item.pop("observed_ms") <= 60000
    return report
assert read(sys.argv[1]) == read("benchmarks/results/cost-plan.json")
PY
```

### Pesquisa de traduções entre oito opções

Utilizei os catálogos públicos de mensagens instalados em `/usr/share/locale/pt/LC_MESSAGES`. A identificação e os termos declarados por cada RPM estão no [plano](shortlist-plan.json). GNU Make 4.4.1 serviu para calibrar a margem e os tempos, GParted 1.7.0 e GNOME Shell 50.6 para avaliar. A inspeção inicial excluiu o Exiv2 porque o seu cabeçalho declara `pt_PT` e o leitor da campanha exige `pt`. Não foi feita inferência com esse ficheiro. As mensagens, o conteúdo dos modelos e os identificadores originais ficaram locais.

O [adaptador](shortlist_trial.py) excluiu sobreposições com os dois idiomas de 54 catálogos anteriores, repetições, textos idênticos e candidatos com palavras comuns à consulta. Dentro de cada catálogo, escolheu as mensagens por hash e os distratores pela semelhança de Jaccard entre as versões no idioma da consulta. A construção usou o catálogo bilingue. O MCP recebeu só a consulta e os oito candidatos na outra língua. A chave ficou fora dos pedidos. Os procedimentos de ordenação e saída encontram-se no [avaliador](shortlist_score.py).

O ensaio usou o pacote `costplan` e os pesos locais E5, MiniLM de investigação e mMARCO. O servidor correu num espaço de rede isolado. O observador conta eventos de Python. A verificação de caminhos privados cobre a raiz do projeto nas respostas. Estes controlos têm alcance limitado. Não há publicação de catálogos nem alteração dos perfis do motor. A pasta `artifacts/benchmarks/v1/shortlist` conserva cópias de entrada, os registos, os resultados por caso e o selo para repetição offline. O armazenamento e a retenção para auditoria pertencem ao projeto. Para reverter a experiência basta deixar de usar esse ambiente e o consumidor.

Repetir a conferência na raiz do projeto. O primeiro comando Python exige os ficheiros locais e verifica o ambiente, os catálogos e as chaves. A recontagem do segundo usa as [observações sem texto](results/shortlist-observations.json). As execuções originais `plan` e `run` recusam sobrescrever o plano ou as previsões.

```sh
set -eC
umask 077
P=$PWD/artifacts/benchmarks/v1
R=$P/shortlist

V="$P/costplan/validator/env/bin/python"
export PYTHONPATH="$PWD/benchmarks:$PWD" MODEL_POOL_CONSUMER=shortlist-probe MODEL_POOL_HOME=$R/empty XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 UV_OFFLINE=1
unshare --map-current-user --net "$V" benchmarks/shortlist_score.py extract | cmp - benchmarks/results/shortlist-observations.json
unshare --map-current-user --net "$V" benchmarks/shortlist_score.py score | cmp - benchmarks/results/shortlist.json
.venv/bin/python benchmarks/shortlist_audit.py | cmp - benchmarks/results/shortlist-audit.json
PYTHONPATH=$PWD/src:benchmarks:$PWD .venv/bin/python -m unittest test_shortlist
```

### Tempos de reordenação na sessão

O [plano](session-timing-plan.json) fixa as revisões dos três modelos e as versões e licenças declaradas pelos RPM. Os catálogos públicos de mensagens vêm de `/usr/share/locale/pt/LC_MESSAGES`. O [adaptador](session_timing.py) conservou no projeto cópias de `gettext-tools.mo`, `gtk40.mo` e `libc.mo`. Removeu sobreposições com os dois idiomas de 57 catálogos anteriores e mensagens ambíguas. As listas têm 4, 8 ou 16 mensagens na outra língua, uma correspondente por construção, sem palavras em comum com a consulta. As consultas são distintas. Os candidatos podem reaparecer em outros pedidos. A prova mede tempos e isolamento. As ligações propostas não recebem uma pontuação de qualidade.

O consumidor de ensaio usa o pacote `sessiontime` e ligações temporárias aos pesos locais já verificados. Quatro processos stdio isolados da rede externa permitem verificar a medição na sessão principal, uma segunda identidade, o reinício e a desativação. Os registos e o selo ficam em `artifacts/benchmarks/v1/sessiontime` para auditoria offline. Manter as entradas e tentativas no armazenamento interno do projeto. Encerrar o servidor elimina o histórico de tempos em memória. As medições de teste conservadas pelo avaliador são independentes desse histórico.

Para reproduzir os resultados a partir da raiz do projeto, o primeiro comando Python exige o ambiente original e os catálogos locais. O segundo usa apenas as [observações sem conteúdo das mensagens](results/session-observations.json) e os recibos da campanha. O [avaliador](session_score.py) verifica a ordem dos pedidos e recalcula a mediana antes de acrescentar o tempo da execução atual.

```sh
set -eC
umask 077
P=$PWD/artifacts/benchmarks/v1
R=$P/sessiontime
V="$R/validator/env/bin/python"
export PYTHONPATH="$PWD/benchmarks:$PWD" MODEL_POOL_CONSUMER=session-clock MODEL_POOL_HOME=$R/empty XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 UV_OFFLINE=1
export MODEL_POOL_SESSION_TIMING=1
unshare --map-current-user --net "$V" benchmarks/session_score.py extract | cmp - benchmarks/results/session-observations.json
unshare --map-current-user --net "$V" benchmarks/session_score.py score | cmp - benchmarks/results/session-timing.json
unshare --map-current-user --net "$V" -m unittest test_session_timing
```

### Transcrição do centro das reuniões AMI

Em 21 de dezembro de 2026 usámos as misturas de microfones e as anotações manuais AMI 1.6.2 da Universidade de Edimburgo, CC BY 4.0, já inventariadas em [M05](#m05--áudio-original). Nenhuma aquisição nova. O primeiro ambiente, de validação reduzida, devolveu `dependency_missing` nas 70 chamadas. O observador detetou zero processos de inferência. Os recibos estão em `amicenter/missing-runtime`. A execução com as dependências de áudio do projeto manteve o plano, exceto a impressão digital do ambiente. Os 56 ficheiros Python e JSON do motor coincidiram com os do pacote reconstruído em `rebuilt-sessiontime`.

O [adaptador](ami_center.py) fixa os excertos e os modos antes de executar. O [avaliador](ami_center_score.py) verifica os resumos antes de ler o XML e no fim da contagem. Os excertos temporários ficam no ambiente privado de cada processo. O projeto conserva respostas e recibos em `artifacts/benchmarks/v1/amicenter` como T3 para recontagem local, sem incluir fala ou identificadores de participantes no [relatório](results/ami-center.json). A execução exige um diretório de saída novo. Para conferir a execução existente sem repetir a inferência, na raiz do projeto usar

```sh
set -eC
umask 077
P=$PWD/artifacts/benchmarks/v1
R=$P/amicenter

V="$PWD/.venv/bin/python"
export PYTHONPATH="$PWD/src:$PWD/benchmarks:$PWD" MODEL_POOL_CONSUMER=ami-center MODEL_POOL_HOME=$PWD/artifacts/store XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=3 OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=1 UV_OFFLINE=1
unshare --map-current-user --net "$V" benchmarks/ami_center.py verify
unshare --map-current-user --net "$V" benchmarks/ami_center_score.py verify
unshare --map-current-user --net "$V" -m unittest benchmarks/test_ami_center.py
```

### Conferência de inventários por chave

Em 21 de dezembro de 2026 reutilizámos os [130 pacotes do conjunto offline](local-cpu312.txt) guardados internamente no projeto. O [adaptador](keyset_trial.py) verifica os ficheiros contra os hashes da lista, consulta os metadados ZIP e lê apenas o `RECORD` do primeiro nível. Exclui o próprio manifesto, cujo tamanho não vem preenchido. Um manifesto aninhado conta como ficheiro comum. Sem instalação desses pacotes para esta tarefa, extração em disco, execução do seu conteúdo ou acesso à reserva. Os testes da instalação e reversão offline do MCP têm [recibo próprio](results/offline-keyset.json).

Durante a preparação conferimos a concordância dos nomes e tamanhos dos 130 inventários. O [plano](keyset-plan.json) ficou fixado antes da prova instalada. O [consumidor](../examples/archive_receipt.py) gera uma chave por par de nome e tamanho. A variante de controlo substitui o primeiro nome num inventário derivado. Os arquivos originais permanecem intactos. As tabelas temporárias, os tempos por caso e os registos do projeto ficam em armazenamento interno T3 em `artifacts/benchmarks/v1/keyset`. O relatório público contém apenas contagens, resumos e tempos. O adaptador cria o diretório de casos uma só vez.

Para conferir o pacote e recontar os [resultados](results/manifest-keys.json) dos casos locais sem repetir o ensaio, executar na raiz do projeto

```sh
set -eC
umask 077
P=$PWD/artifacts/benchmarks/v1
R=$P/keyset
F=$(head -1 "$R/offline.log")
V="$R/validator/env/bin/python"
export PYTHONPATH="$PWD/benchmarks:$PWD" MODEL_POOL_CONSUMER=archive-count MODEL_POOL_HOME=$R/empty XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 UV_OFFLINE=1
unshare --map-current-user --net "$V" benchmarks/keyset_trial.py verify
unshare --map-current-user --net "$V" -m unittest benchmarks/test_keyset.py tests/test_table_summary.py
```

### Prazo e custo das recusas

Em 21 de dezembro de 2026 usámos dois ambientes locais de validação, `keyset` e `requestclock`, com os pacotes instalados e verificados. O [adaptador](request_clock.py) cria uma tabela sintética de 100 000 linhas dentro de cada pasta de trabalho. O [plano](request-clock-plan.json) foi fixado antes da comparação. Mantivemos o mesmo consumidor, limites, ordem de pedidos e armazenamento de modelos vazio. Os processos executaram sem rede. Os ficheiros, registos de falha e cópias de controlo ficam no projeto em `artifacts/benchmarks/v1/requestclock`, T3, para auditoria offline. Não houve aquisição externa.

Para verificar as duas instalações, recontar os resultados desta execução e comparar as reconstruções sem criar novos arquivos, usar na raiz do projeto

```sh
set -eC
umask 077
P=$PWD/artifacts/benchmarks/v1
R=$P/requestclock
F=$(head -1 "$R/offline.log")
V="$R/validator/env/bin/python"
export PYTHONPATH="$PWD/benchmarks:$PWD" MODEL_POOL_CONSUMER=request-cost MODEL_POOL_HOME=$R/empty XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 UV_OFFLINE=1
for k in keyset requestclock; do
  unshare --map-current-user --net "$P/$k/validator/env/bin/python" benchmarks/request_clock.py check "$k"
done
unshare --map-current-user --net "$V" benchmarks/request_clock.py verify
unshare --map-current-user --net "$V" -m unittest benchmarks/test_request_clock.py tests/test_admission_wait.py tests.test_adaptive_alignment.Adaptive.test_abstention_parity
cmp "$R"/guard-077.json "$R"/guard-022.json
cmp "$R"/guard-077.json benchmarks/results/verified-rebuild-requestclock.json
for mask in 077 022; do
  cmp "$R/guard-$mask/model_pool_mcp-0.5.1-py3-none-any.whl" "$F/wheels/model_pool_mcp-0.5.1-py3-none-any.whl"
done
```

### Repetição depois de separar a apresentação

O [adaptador de repetição](request_clock_repeat.py) usa os mesmos casos, orçamentos, formatos e critérios do ensaio de duração. O [plano](dispatch-clock-plan.json) acrescenta apenas o hash do pacote seguinte. O ambiente `dispatchclock` e os casos locais pertencem ao projeto em `artifacts/benchmarks/v1/dispatchclock`, com a mesma retenção T3. Para verificar a repetição, o recibo e as duas reconstruções do novo pacote, executar na raiz do projeto

```sh
set -eC
umask 077
P=$PWD/artifacts/benchmarks/v1
R=$P/dispatchclock
F=$(head -1 "$R/offline.log")
V="$R/validator/env/bin/python"
export PYTHONPATH="$PWD/benchmarks:$PWD" MODEL_POOL_CONSUMER=request-cost MODEL_POOL_HOME=$R/empty XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 UV_OFFLINE=1
unshare --map-current-user --net "$V" benchmarks/request_clock_repeat.py verify
unshare --map-current-user --net "$V" -m unittest benchmarks/test_dispatch_clock.py
cmp "$R"/guard-077.json "$R"/guard-022.json
cmp "$R"/guard-077.json benchmarks/results/verified-rebuild-dispatchclock.json
for mask in 077 022; do
  cmp "$R/guard-$mask/model_pool_mcp-0.5.1-py3-none-any.whl" "$F/wheels/model_pool_mcp-0.5.1-py3-none-any.whl"
done
```

## Transferência das listas de duplicados para Mathematica

Suplemento local de recuperação em inglês com o CQADupStack de Doris Hoogeveen, Karin Verspoor e Timothy Baldwin, distribuído pelo BEIR. A [revisão dos textos](https://huggingface.co/datasets/BeIR/cqadupstack/tree/e84b7220ce5a4e6c49aeb568983b0ec5a7584c2c/mathematica) e a [revisão dos juízos](https://huggingface.co/datasets/BeIR/cqadupstack-qrels/tree/13595a9f221256a9a21e91c8b0fed3563382b6a7/mathematica) são as usadas no inventário de English. As fichas do [corpus](https://huggingface.co/datasets/BeIR/cqadupstack) e das [anotações](https://huggingface.co/datasets/BeIR/cqadupstack-qrels) indicam CC BY-SA 4.0. As contribuições mantêm as condições da [licença do Stack Exchange por data](https://stackoverflow.com/help/licensing). Conservar os originais e a atribuição no projeto. Os resultados públicos contêm apenas agregados.

O [plano de construção](math-titles-plan.json) fixa as revisões, os hashes dos ficheiros, as hipóteses, os limites e a identidade do pacote instalado. A aquisição administrativa com `hf download` ficou limitada às fichas, aos dois Parquet de Mathematica e ao TSV desta comunidade. O [leitor](math_titles_read.py) só projeta identificadores, títulos e consultas. Os identificadores originais ficam fora do motor. Os processos de inferência têm a rede externa isolada. Os pesos já verificados de E5 e MiniLM são ligados a uma pasta privada de cada processo. O modelo por defeito continua a ser o E5.

O [plano de ordenação](math-rank-plan.json) fecha o avaliador antes da pesquisa. Um teste artificial com um só grupo revelou que o avaliador consultava um intervalo inexistente. Antecipámos a recusa nesse caso. A cópia inicial em `artifacts/benchmarks/v1/mathtitles/before/benchmarks` permite confirmar que apenas mudou o hash de `math_rank.py` no plano. O corpus, a regra, os orçamentos e os critérios ficaram iguais. Não havia listas calculadas nem juízos locais nessa altura.

### Recontar a prova Mathematica

Usar a instalação preservada, as pastas privadas de Android, English e Mathematica e o leitor PyArrow 26.0.1. A primeira verificação confere os vetores, refaz a ordenação e compara todas as métricas com o recibo. A segunda parte das listas individuais já fechadas e recalcula a fusão e os acertos principais sem importar o motor ou o avaliador.

```sh
set -eC
umask 077
P=$PWD/artifacts/benchmarks/v1
R=$P/cqa-mathematica

V="$P/dispatchclock/validator/env/bin/python"
export PYTHONPATH="$PWD/benchmarks:$PWD" MODEL_POOL_CONSUMER=math-titles MODEL_POOL_HOME=$R/empty XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 UV_OFFLINE=1
unshare --map-current-user --net "$V" benchmarks/math_rank.py check
unshare --map-current-user --net "$P/Q05/reader/bin/python" -I benchmarks/math_recount.py
```

O TSV recebido tem 19 779 bytes e SHA-256 `328d123124f9cffde8508a39c05954ec8dce81fd1eae8658b729022c374cd342`. A sua identidade Git coincidiu com o inventário anterior. O [recibo](results/math-titles.json) fixa o selo das listas por SHA-256. A [análise posterior da dupla](title_pair_review.py) reutiliza as listas de Android e Mathematica. No mesmo ambiente do bloco anterior, executar `unshare --map-current-user --net "$V" benchmarks/title_pair_review.py check`. Conservar fontes, vetores, recibos e listas no armazenamento privado do projeto. Desativar a prova para reverter, preservando os originais.

## Verificar a escolha ao retirar uma origem

O [plano de transferência](transfer-gate-plan.json) usa os 501 registos agregados de dez campanhas de alinhamento bilingue já conservados em `artifacts/benchmarks/experiments`. Não requer acesso aos textos originais. Cada conjunto é conferido pela identidade do plano de origem, pelo canal e pelo hash dos registos ordenados. A aplicação dos diagnósticos de remoção e de substituição às mesmas três aplicações reutiliza 27 medições principais. As 528 entradas dos onze grupos correspondem a 501 registos distintos. Os quatro limites já eram os da experiência [fitcost](fitcost-plan.json).

O [avaliador](transfer_gate.py) lê os agregados privados referidos no registo, verifica o pacote instalado e executa a CLI sem rede. Para reproduzir os 44 relatórios com o ambiente preservado, a partir da raiz do projeto, usar

```sh
P=$PWD/artifacts/benchmarks/v1
R=$P/transfergate
unset PYTHONPATH
export TMPDIR="$R" MODEL_POOL_HOME="$R/empty" UV_OFFLINE=1
export OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1
unshare --map-current-user --net "$R/validator/env/bin/python" benchmarks/transfer_gate.py check
```

O [recibo](results/transfer-gate.json) contém as decisões e tempos históricos e o hash de cada resposta completa. O [teste dos agregados](test_transfer_gate.py) também funciona sem as pastas privadas. A nova instalação usou uma cópia local da cache verificada. Os ambientes da matriz reduzida receberam apenas o pacote do projeto, sem acesso ao índice de dependências. Para reverter a matriz usar o pacote preservado em `rebuilt-dispatchclock`. Manter os resultados anteriores, as fontes, os ambientes privados e os registos de execução na área do projeto.

## Recontagem dos sons instalados

Foram lidos apenas os sons públicos em `/usr/share/sounds` e os manifestos RPM locais. O [inventário](audio-info-plan.json) fixa as seis versões, as licenças declaradas pelos pacotes, as contagens e as impressões digitais. O ensaio verifica a origem dos ficheiros e os respetivos hashes. Não foi necessário descarregar nem redistribuir sons. O ensaio correu sem rede externa e com transcrição excluída.

O primeiro controlo estruturado omitiu `inputs`. A tentativa ficou guardada em `artifacts/benchmarks/v1/audioinfo/first`. Corrigiu-se esse argumento antes de consultar as referências e repetiram-se ambas as versões. Os dois conjuntos de previsões foram fechados antes da pontuação. O [relatório](results/audio-info.json) contém apenas agregados. A recontagem local exige os pacotes, o ambiente, as duas distribuições e os registos privados preservados da prova.

```sh
set -eC
P=$PWD/artifacts/benchmarks/v1
R=$P/audioinfo
W=$P/rebuilt-audioinfo/model_pool_mcp-0.5.1-py3-none-any.whl
V=$R/validator/env/bin/python
export UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never UV_CACHE_DIR=$P/ci-matrix-cache OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 SOURCE_DATE_EPOCH=1797638400 TMPDIR="$R"
unset PYTHONPATH
B=$P/transfergate/validator/env/bin/python
export MODEL_POOL_HOME="$R/empty" MODEL_POOL_CONSUMER=audio-info XDG_RUNTIME_DIR="$R" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export PYTHONPATH=$PWD/benchmarks:$PWD
OLD=$R/previous/env/bin/python
unshare --map-current-user --net "$V" benchmarks/audio_info_score.py check
```

## Verificar erros de argumentos MCP

A [comparação](results/tool-privacy.json) reutiliza duas distribuições e os ambientes de validação do projeto, sem acesso externo. As entradas inválidas são sintéticas. A primeira tentativa de recuperação simultânea obteve `busy` numa das sessões com espera zero. O ensaio comparativo permite um segundo de espera nos dois pacotes, apenas nos processos do teste. O comando volta a executar as duas versões e compara os agregados sem guardar as mensagens.

```sh
set -eC
P=$PWD/artifacts/benchmarks/v1
R=$P/toolprivacy
W=$P/rebuilt-toolprivacy/model_pool_mcp-0.5.1-py3-none-any.whl
V=$R/validator/env/bin/python
export UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never UV_CACHE_DIR=$P/ci-matrix-cache OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 SOURCE_DATE_EPOCH=1797638400 TMPDIR="$R"
unset PYTHONPATH
B=$P/audioinfo/validator/env/bin/python
export MODEL_POOL_HOME="$R/empty" MODEL_POOL_CONSUMER=audio-info XDG_RUNTIME_DIR="$R" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export PYTHONPATH=$PWD/benchmarks
unshare --map-current-user --net "$V" benchmarks/tool_privacy.py | cmp - benchmarks/results/tool-privacy.json
```

## Arranque local e revisões de P01

Esta recontagem usa as instalações do projeto, um armazenamento temporário por sessão, cinco valores de exemplo e ferramentas locais. A [injeção](stdio_observer/sitecustomize.py) é exclusiva do subprocesso de teste. Simula uma recusa em envios de um byte nulo por threads auxiliares em sockets Unix. A prova de compatibilidade usa o observador de processos habitual. Não requer serviço HTTP, dados externos ou novos pesos. A primeira verificação compara os resultados omitindo os tempos medidos. As três restantes comparam cada recibo byte a byte. A instalação precisa de permitir notificações por pares de sockets locais.

```sh
set -e -o pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/stdio-start
V=$R/validator/env/bin/python
export PYTHONPATH=$PWD/benchmarks TMPDIR="$R" XDG_RUNTIME_DIR="$R"
export MODEL_POOL_HOME="$R/empty" MODEL_POOL_CONSUMER=audio-info
export OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
unshare --map-current-user --net "$V" benchmarks/stdio_start.py | "$V" -c '
import json,sys
def outcomes(report):
    for build in report["builds"].values():
        for group in build["commands"].values():
            for case in group.values():
                del case["seconds"]
    return report
with open("benchmarks/results/stdio-start.json") as receipt:
    if outcomes(json.load(sys.stdin)) != outcomes(json.load(receipt)):
        raise SystemExit("Changed outcomes")'
for X in 311 312 313; do
    B="$P/ci$X"
    if [ "$X" = 312 ]; then B="$P/ci-discovery"; fi
    unshare --map-current-user --net "$B/env/bin/python" benchmarks/stdio_protocols.py |
        cmp - "benchmarks/results/p01-python$X.json"
done
```

## Continuidade de duas sessões stdio

O [cliente local](stdio_continuity.py) usa uma pasta temporária do projeto por combinação de identidade e condição. A simulação só afeta o envio de notificações locais no subprocesso de teste escolhido, depois da inicialização e das primeiras respostas. O relatório compara resultados e encerramentos, omitindo as durações na recontagem. Não há ficheiros pessoais, serviços externos ou integrações ativas.

```sh
set -e -o pipefail
R=$PWD/artifacts/benchmarks/v1/stdio-start
V=$R/validator/env/bin/python
export PYTHONPATH=$PWD/benchmarks TMPDIR="$R"
export OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
unshare --map-current-user --net "$V" benchmarks/stdio_continuity.py | "$V" -c '
import json,sys
def outcomes(report):
    for group in report["trials"].values():
        for case in group.values():
            del case["seconds"]
    return report
with open("benchmarks/results/stdio-continuity.json") as receipt:
    if outcomes(json.load(sys.stdin)) != outcomes(json.load(receipt)):
        raise SystemExit("Changed outcomes")'
```

## Rever sons e recuperar o cliente

O [plano suplementar](sound-schedule-plan.json) fixa as impressões digitais, o orçamento e a população antes da avaliação. A experiência lê localmente os MP3 de dois diretórios da distribuição instalada de Code, 32 sinais e 12 exemplos de voz. Confirma a origem e o conteúdo pelo manifesto RPM e regista a identificação da licença indicada pelo pacote. Os ficheiros e caminhos individuais ficam fora do relatório. Não há redistribuição, transcrição, serviço externo ou nova aquisição. A recontagem usa o Mutagen 1.47.0 já instalado com o Python do sistema. As previsões originais estão seladas no armazenamento privado do projeto.

A sequência abaixo verifica a [pontuação original](results/sound-schedule.json), exercita a [recuperação do cliente](results/bounded-recovery.json) e repete a [leitura corrigida](results/codec-replay.json) numa pasta temporária. Só o tempo total pode variar na última comparação. São necessários os mesmos pacotes, as duas instalações de validação, os recibos e a disponibilidade das notificações locais.

```sh
set -e -o pipefail
P=$PWD/artifacts/benchmarks/v1
R=$P/review-audio
B=$P/stdio-start/validator/env/bin/python
V=$P/codecname/validator/env/bin/python
export MODEL_POOL_HOME=$R/empty XDG_RUNTIME_DIR="$R" TMPDIR="$R"
export MODEL_POOL_CONSUMER=review-audio PYTHONPATH=$PWD/benchmarks:$PWD
export OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
unshare --map-current-user --net "$B" benchmarks/sound_schedule_score.py check
unshare --map-current-user --net "$V" benchmarks/bounded_recovery.py |
    cmp - benchmarks/results/bounded-recovery.json
unshare --map-current-user --net "$V" - <<'PY'
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import codec_replay as trial
from squad_context import read
from check import require

with TemporaryDirectory(dir=trial.ROOT) as folder, patch.object(trial,"ROOT",Path(folder)):
    result = asyncio.run(trial.run())
original = read(trial.REPORT)
for receipt in (result,original):
    del receipt["seconds"]
require(result==original,"Changed results")
PY
```

## Interrupção do servidor com o modelo carregado

O [ensaio local](worker_owner.py) usa uma frase sintética, os pesos E5 já instalados e duas sessões do cliente local. O [observador](owner_observer/sitecustomize.py) só atua no processo de inferência do ensaio. Depois de obter o vetor real, inicia um auxiliar e prolonga a execução de ambos até cinco segundos. Confirmamos o parentesco e o grupo privado, medimos a memória, terminamos à força apenas o nosso servidor de teste e observamos os dois processos após um segundo. Aguardamos a saída de ambos antes de voltar a pedir o vetor. O outro cliente pede um plano na sessão original.

As seis execuções do [recibo](results/worker-owner.json) alternaram a ordem dentro dos pares. O primeiro controlo precedeu a correção. A ordem foi anterior, novo, novo, anterior, anterior, novo. Para repetir um par nos ambientes preservados, a partir da raiz do projeto, usar uma pasta temporária privada dentro de `artifacts` e manter os recibos anteriores.

```sh
P=$PWD/artifacts/benchmarks/v1
export PYTHONPATH=$PWD/benchmarks:$PWD MODEL_POOL_CONSUMER=worker-owner
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
for build in codecname workerowner; do
  export TMPDIR="$P/workerowner" XDG_RUNTIME_DIR="$P/workerowner" MODEL_POOL_HOME="$P/workerowner/empty"
  unshare --map-current-user --net "$P/$build/validator/env/bin/python" benchmarks/worker_owner.py "$P/rebuilt-$build/model_pool_mcp-0.5.1-py3-none-any.whl"
done
```

O [teste do recibo](test_owner_receipt.py) verifica a identidade das duas instalações e dos auxiliares, o isolamento da rede, a intervenção e a recuperação. Os tempos e a memória variam.

## Dupla de codificadores na comunidade Gaming

Teste suplementar sobre a divisão integral em inglês do CQADupStack de Doris Hoogeveen, Karin Verspoor e Timothy Baldwin, via BEIR. Conferimos a [revisão dos textos](https://huggingface.co/datasets/BeIR/cqadupstack/tree/e84b7220ce5a4e6c49aeb568983b0ec5a7584c2c/gaming) e a [dos juízos](https://huggingface.co/datasets/BeIR/cqadupstack-qrels/tree/13595a9f221256a9a21e91c8b0fed3563382b6a7/gaming) nos inventários já guardados em `cqa-english`. As fichas indicam CC BY-SA 4.0. As contribuições Stack Exchange conservam as condições da respetiva revisão. Uso privado. Ficam no projeto os textos, identificadores, vetores, listas e traços.

A hipótese foi registada antes da aquisição. O comando administrativo `hf download` obteve apenas os dois ficheiros Parquet de Gaming na revisão fixa. O leitor usa os títulos, as perguntas e os identificadores. Os hashes SHA-256 coincidiram com os do inventário. O [plano de construção](gaming-titles-plan.json) fixa as 1 595 perguntas, os 45 301 títulos, os dois modelos, o protocolo e o pacote instalado de `dispatchclock`, o mesmo da comunidade Mathematica. O nome local do consumidor mantém-se para preservar essa configuração. Teto de aquisição de 16 MiB e de 3 GiB de material de trabalho com uma reserva interna de 20 GiB.

O [plano de ordenação](gaming-rank-plan.json) fixa o par de codificadores e a métrica antes de calcular as listas. O ensaio usa sete processos em paralelo com pedidos de uma thread. A construção pode demorar até 3 600 segundos, a busca e a fusão até 1 200 segundos e a conferência com as respostas até 300 segundos. Os tempos por lote incluem encargos de arranque. A soma de tempos de pedidos simultâneos pode ultrapassar o tempo de relógio. A pesquisa por títulos é uma composição do consumidor com o MCP. Os resultados ficam separados das decisões automáticas.

Após calcular, fechar e reconstituir as listas, recebemos `gaming/test.tsv` com 35 653 bytes e SHA-256 `a39736b2be1cf8922ed3a7c56017c02a5492131cc75156d77c6c3825124ba4dc`. A identidade Git coincidiu com o inventário anterior. O [avaliador](gaming_rank.py) valida o ambiente, refaz a ordenação, confere os juízos e recalcula a comparação. A [recontagem independente](gaming_recount.py) reconstrói as duas fusões, as componentes ligadas e os intervalos a partir das listas individuais e dos identificadores, sem importar o motor nem o avaliador.

```sh
P=$PWD/artifacts/benchmarks/v1
R=$P/cqa-gaming
V=$P/dispatchclock/validator/env/bin/python
export PYTHONPATH=$PWD/benchmarks:$PWD MODEL_POOL_CONSUMER=math-titles MODEL_POOL_HOME=$R/empty
export XDG_RUNTIME_DIR="$R" TMPDIR="$R" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 UV_OFFLINE=1
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
sha256sum -c "$R/closed.sha256"
unshare --map-current-user --net "$V" benchmarks/gaming_rank.py check
unshare --map-current-user --net "$P/Q05/reader/bin/python" -I benchmarks/gaming_recount.py
```

## NanoQuora e carregamento partilhado

Usámos a [revisão pública fixa de NanoQuoraRetrieval](https://huggingface.co/datasets/zeta-alpha-ai/NanoQuoraRetrieval/tree/2ab2d73e6c862026282808b913a34f4136928545), da Zeta Alpha. A ficha indica CC BY 4.0. As [condições de origem do Quora](https://www.kaggle.com/datasets/quora/question-pairs-dataset) restringem a utilização a fins não comerciais. Mantemos a prova em investigação local sem publicar textos, identificadores, vetores, listas ou traços privados. A distribuição contém uma única divisão denominada `train`. Usámos a totalidade como diagnóstico externo. Nenhum modelo foi treinado.

A primeira consulta de metadados sofreu uma interrupção. A nova consulta anónima fixou a revisão e o inventário antes da aquisição. O comando administrativo `hf download` recebeu a ficha e os ficheiros Parquet de `corpus` e `queries`. O limite de aquisição é 1 MiB e o de trabalho privado é 1 GiB, com reserva interna de 20 GiB. Os hashes SHA-256 constam do [plano de construção](nano-build-plan.json). O ensaio cobre os 5 046 candidatos integrais e as 50 perguntas. Preservámos os três títulos de candidatos repetidos e todos os identificadores originais.

O [processo de construção](nano_build.py) alterna a ordem dos pedidos separados e agrupados por bloco e codificador. A alternância recomeça para as perguntas. Nos 160 blocos, o agrupamento corre primeiro em 80, dos quais 41 pertencem ao E5 e 39 ao MiniLM. Cada variante de cada bloco tem quatro passos e até 60 segundos. Os pedidos de paridade nos extremos ficam fora da comparação dos tempos e entram no limite global de 1 200 segundos de construção. O [plano de ordenação](nano-rank-plan.json) fixa mais 300 segundos para a pesquisa e a fusão e 180 segundos para a pontuação. O plano exige o mesmo conjunto de controlos de Gaming. Os juízos ficam fechados até reconstituirmos e selarmos todas as listas.

A primeira tentativa de ordenação parou antes da fusão. O índice do consumidor aceita 16 vetores por vez e recebeu um bloco com mais vetores. Guardámos o primeiro plano com SHA-256 `1b9f407461d0a5c62be80b9f1fbe17de21e767f41d55fca08a4f7b7dac187a83` e o código correspondente no arquivo privado de `vectorbatch/before`. O [adaptador](../examples/grouped_index.py) recupera as fronteiras dos lotes já verificadas. Antes de calcular as listas confirmámos que apenas as referências ao código de ordenação e a esse adaptador mudaram no plano. O novo SHA-256 é `f6e215545289349cbbbe56eeda7997f5162c76219a0e7505db3433918654a5c0`. Os vetores e os critérios de decisão ficaram intactos.

Após a reconstituição das listas, o ficheiro de juízos recebido tinha o SHA-256 previsto no inventário, `cad732a7ae59eca75c0a1e00b541bcce1b4e7ede989761363a1d4188a5f33f00`. A primeira chamada administrativa ficou em modo offline e a segunda obteve apenas o ficheiro previsto. Para recontar os resultados com os artefactos privados preservados e confirmar a recusa de pedidos fora dos limites, executar a partir da raiz do projeto.

```sh
P=$PWD/artifacts/benchmarks/v1
R=$P/nanoquora
V=$P/vectorbatch/validator/env/bin/python
W=$P/rebuilt-vectorbatch/model_pool_mcp-0.5.1-py3-none-any.whl
export PYTHONPATH=$PWD/benchmarks:$PWD MODEL_POOL_CONSUMER=nano-retrieval MODEL_POOL_HOME=$R/empty
export XDG_RUNTIME_DIR="$R" TMPDIR="$R" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 UV_OFFLINE=1
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
sha256sum -c "$R/closed.sha256"
unshare --map-current-user --net "$V" benchmarks/nano_rank.py check
unshare --map-current-user --net "$P/Q05/reader/bin/python" -I benchmarks/nano_recount.py
unshare --map-current-user --net "$V" benchmarks/nano_depth.py | cmp - benchmarks/results/nano-depth.json
unshare --map-current-user --net "$V" benchmarks/grouped_failure.py "$W" | cmp - benchmarks/results/grouped-failure.json
```

### Instruções bilingues sobre código já inventariado

Reutilização local dos [módulos Python](symbols-plan.json) de Jinja2 3.1.6 e Packaging 26.4, com as revisões e licenças do inventário. O [plano complementar](api-pair-plan.json) mantém a partição da [pesquisa anterior](api-search-plan.json), os pesos locais e os limites por pedido. O cliente lê a sintaxe sem importar os módulos avaliados. Os recibos guardam contagens, índices, resumos de resultados e tempos. Não houve aquisições, acessos externos nem utilização da reserva. As medições repetem material conhecido.

### Descrições sem ligação ao código

O [inventário](orphan-plan.json) usa os módulos Python já instalados no ambiente do projeto. Rich 15.0.0, SQLGlot 30.41.0 e openpyxl 3.1.5 indicam MIT nos metadados. SymPy 1.14.0 indica BSD. scikit-learn 1.10.0 e pandas 2.3.3 indicam BSD de três cláusulas. Estão fixados os resumos dos metadados, dos termos distribuídos e das fontes por pacote. O [leitor](orphan_inventory.py) analisa a sintaxe sem importar os módulos candidatos. O ensaio usa texto local para avaliação e não distribui os ficheiros, as descrições ou os vetores.

A seleção antecede a execução. Dentro de cada biblioteca usam-se os primeiros 48 pares distintos por ordem de resumo após os filtros fixados. A ordem das descrições e dos fragmentos é independente. O segundo cenário remove um em cada quatro fragmentos antes da vetorização. Estas condições são simuladas sobre código real. As duas condições partilham as 288 descrições e ambas ficam fora das provas v1.

### Transferência da confirmação seletiva de ligações

O [novo inventário](link-policy-plan.json) aplica os filtros do [primeiro ensaio](orphan-plan.json) a módulos já instalados no ambiente do projeto. Preserva a ordem de candidatura e o resumo dos termos locais, metadados e ficheiros de cada distribuição. Os seis primeiros conjuntos com 60 pares elegíveis foram python-docx 1.2.0 e python-pptx 1.0.2 (MIT), NetworkX 3.7 (BSD de três cláusulas), Pillow 11.3.0 (MIT-CMU), AnyIO 4.16.0 e Pydantic 2.14.4 (MIT). São seis bibliotecas e não seis garantias de independência estatística.

O leitor exclui repetições textuais das candidatas anteriores e verifica a separação da pesquisa em Jinja2 e Packaging. Separa 48 descrições por biblioteca e reserva os restantes 12 fragmentos como distratores. Não importa nem executa o código candidato e não distribui os textos. A execução é local. Não foi necessário descarregar dados, obter novos modelos ou consultar a reserva.

## Pedidos bilingues sobre consumo horário

Reutilização local dos dois arquivos já verificados para [transferência de energia](energy-transfer-plan.json). Tétouan, zona 1, de A. Salam e A. El Hibaoui, [UCI 849](https://doi.org/10.24432/C5B034), usa a média de seis leituras em cada hora. A série industrial de Sathishkumar V E, C. Shin e Y. Cho, [UCI 851](https://doi.org/10.24432/C52G8C), soma quatro leituras por hora em kWh. Ambos os conjuntos usam CC BY 4.0. O [plano](meter-plan.json) fixa as referências, os resumos dos arquivos e CSV, os horários e as instruções. Para testar os detetores, em cópias de cada histórico substituímos a 49.ª leitura por dez vezes o máximo original.

As duas séries já tinham sido exploradas. Não as contabilizamos como novas origens de validação independente. As respostas integrais ficam na área privada do projeto. Os resultados de avaliação conservam tempos, resumos, contagens e erros agregados por janela. Nenhum novo acesso externo, modelo ou serviço. A reserva continua fechada.

## Leitura de páginas e seleção de campos

O [plano de páginas](page-pair-plan.json) reutiliza o [inventário D01](olm-files.json) e o avaliador original descritos em [olmOCR-Bench](#d01--olmocr-bench). Os PDFs e as perguntas de avaliação mantêm os resumos originais. A execução usa a instalação `metertext`, os três conjuntos de pesos locais fixados e uma cópia privada da cache de fórmulas. Para cada grupo conserva o PDF com menor SHA-256 e gera uma imagem da página com a mesma escala do ensaio anterior. O processo de pontuação corre no ambiente local de D01 depois do fecho das previsões. Não há alteração ao protocolo oficial.

O [plano de cabeçalhos](header-pair-plan.json) reutiliza os [exemplos EN 16931](#exemplos-de-faturação-em-duas-sintaxes) de ConnectingEurope, EUPL-1.2. O número da fatura é o elemento ID da raiz UBL ou de ExchangedDocument em CII. O [cliente](header_pair.py) verifica a revisão, proíbe DTD, exclui a nota de crédito e usa apenas o identificador do exemplo, a moeda e os montantes. Não lê anexos nem exporta números individuais no relatório. As páginas de teste são cabeçalhos gerados em texto e em PNG com uma única fonte Noto Sans local. Também produz cópias sem o identificador. Os valores vêm dos XML, a apresentação não reproduz faturas digitalizadas reais. A [repetição](header-replay-plan.json) verifica a identidade das entradas nas duas versões do motor. O [ensaio de confirmação](header-confirm-plan.json) reutiliza as imagens da segunda versão.

Conservar os materiais privados de revisão nas áreas T3 `docask`, `headerpair`, `headerfix` e `headerconfirm` em `artifacts/benchmarks/v1`. A execução usa ficheiros autorizados temporariamente por pedido, revoga cada autorização, verifica a ausência do identificador de acesso na resposta e observa tentativas de rede. As verificações não abrangem todos os canais de divulgação possíveis. Não foi necessário obter novos pesos, alterar o anfitrião ou abrir a reserva.

### Diagnóstico bilingue de áudio, vídeo e imagem

O [plano audiovisual](av-pair-plan.json) reutiliza os excertos de [FalAR](falar-inputs.json) de Francisco Teixeira e colaboradores, INESC-ID, CC BY 4.0, e a [primeira aula](ocw-packets.json) de Ana Bell, 6.0001, MIT OpenCourseWare, outono de 2016, CC BY-NC-SA 4.0. Mantêm-se os termos dos inventários anteriores. A [repetição](av-replay-plan.json) usa os mesmos ficheiros e referências. As seis componentes de FalAR fornecem duas gravações curtas cada. As quatro secções da aula são da mesma origem. Os rótulos já foram usados em ensaios anteriores. O [leitor](av_refs.py) exige o fecho dos 64 pedidos iniciais antes de extrair as referências humanas. As legendas permanecem fora dos ficheiros enviados ao MCP.

O [plano visual](visual-pair-plan.json) escolhe os 32 primeiros JPEG por SHA-256 do [inventário de validação Open Images](open-image-files.json). As fotografias mantêm as atribuições locais CC BY 2.0 descritas na [avaliação anterior](#transferência-da-pesquisa-visual-para-open-images). As anotações são de Google LLC, CC BY 4.0. O [avaliador](visual_score.py) verifica os recibos antes de consultar as categorias humanas e as caixas. A expressão inglesa para CLIP refere-se a uma classe genérica e não identifica pessoas.

As execuções em rede isolada usam os pesos do projeto, pré-visualização e autorizações temporárias por pedido. O projeto conserva em armazenamento T3 os diretórios locais `avask`, `avtext`, `rebuilt-avtext` e `visualask` sob `artifacts/benchmarks/v1`. A instalação completa está em `artifacts/benchmarks/offline-full-jo1xyie2`. Preservar os dados e resultados privados para reprodução e auditoria. Para reverter a experiência basta escolher o pacote anterior `headerfix` e as suas referências. A instalação habitual permanece inalterada.

### Verificação de parâmetros e leitura de esquemas

A [seleção de código](parameter_inventory.py) lê estaticamente as distribuições Python instaladas no ambiente do projeto. O [manifesto](parameter-plan.json) fixa as fontes, os metadados e o ficheiro de licença consultado. Inclui NumPy 2.5.5 com a expressão de licenças da distribuição, fsspec 2026.9.0, Shapely 2.2.0 e SciPy 1.18.1 com as licenças BSD de três cláusulas indicadas. As licenças e avisos dos componentes integrados mantêm-se nas distribuições. A utilização é local. O avaliador não importa nem executa os fragmentos candidatos. Os modelos recebem o resumo ou o fragmento sem a documentação original. O verificador usa a lista de parâmetros retirada da secção `Parameters` da documentação separada. NumPy e SciPy têm relações de dependência. As bibliotecas não representam quatro famílias independentes de projetos.

Usámos o mesmo filtro de resumos e tamanho dos fragmentos que na [recuperação de documentação](orphan_inventory.py). Excluímos resumos ambíguos dentro do módulo. Selecionámos 60 pares por hash por biblioteca, eliminando duplicados exatos da seleção atual. Nenhuma das quatro bibliotecas tinha sido pontuada nas duas provas de ligação anteriores. A presença de uma secção de parâmetros legível não foi obrigatória. O [programa de avaliação](parameter_score.py) verifica a cópia privada das respostas por hash e volta a gerar todo o conjunto depois de fechadas as previsões.

Os [esquemas e vocabulários](schema-pair-plan.json) são os 20 ficheiros da distribuição local `jsonschema-specifications` 2025.9.1. A distribuição inclui o aviso de Julian Berman de 2022 e licença MIT. Os ficheiros, respetivos avisos e as variantes equivalentes permanecem locais. A aplicação não consulta endereços de esquemas nem resolve referências externas.

O projeto conserva em T3 `signature`, `schemakeys`, `jsonkeys` e `rebuilt-jsonkeys` sob `artifacts/benchmarks/v1` e a instalação de validação `artifacts/benchmarks/offline-full-cx69pt3c`. Guardar para auditoria e reprodução. A revisão anterior é `avtext`. A instalação habitual e a configuração do anfitrião permanecem inalteradas.

### Entidades e alinhamento por pedido em linguagem natural

Em 21 de dezembro de 2026 usámos as cópias locais já identificadas neste documento. O [plano de entidades](ner-pair-plan.json) reutiliza [CrossNER](crossner-files.json) de Liu e colaboradores, MIT, e os dados em português de [MultiNERD](multinerd-pt-files.json) de Tedeschi e Navigli, 2022, CC BY-NC-SA 4.0, apenas para investigação não comercial. A amostra de desenvolvimento e validação exclui repetições exatas do treino da respetiva origem. As anotações portuguesas são automáticas e não distinguem variantes regionais. Os dois exemplos negativos são locais. Só estes dois textos artificiais, as formulações dos pedidos, os nomes das classes, os hashes e os indicadores agregados fazem parte dos registos públicos da prova de entidades.

O [plano de alinhamento](line-pair-plan.json) usa os pares PT e EN de Tatoeba, CC BY 2.0, e FLORES, CC BY-SA 4.0, nas revisões já fixadas via MTEB. As colunas de [FLORES](natural_flores.py), a reordenação e a alteração de oito inteiros por corpus ficaram locais. Para verificar o [filtro experimental](../examples/integer_review.py) reutilizámos também as propostas e a memória de tradução EAC da Comissão Europeia, CC BY 4.0. O [plano de transferência](integer-transfer-plan.json) exige reproduzir as propostas originais antes de as comparar. Não foram distribuídas passagens, traduções, anotações, previsões individuais nem pesos.

Os diretórios privados `natural` e `naturalview` pertencem ao projeto. Guardam as respostas e os registos de execução necessários à auditoria. As experiências decorreram sem rede externa, com GLiNER multilingue, E5 e MiniLM já disponíveis localmente. O ensaio com MiniLM usou armazenamento separado. Mantivemos o modelo habitual, o protocolo v1 e a reserva C01.

### Revisão dos ficheiros Unicode e MIME

O [plano suplementar](revision-plan.json) de 21 de dezembro de 2026 identifica os pacotes, as somas SHA-256 dos 28 ficheiros e os avisos conservados na pasta privada `artifacts/benchmarks/v1/revision`. O ensaio leu cópias locais já instaladas. Não houve aquisição, atualização do sistema, nem redistribuição dos conteúdos.

- UCD, © Unicode, Inc. Usámos todos os 13 nomes de ficheiro TXT comuns à distribuição de dados Unicode 17 no pacote `texlive-unicode-data-svn76413-11.fc44` e à árvore `/usr/share/unicode/ucd` do pacote `unicode-ucd-18.0.0-2.fc44`. A árvore TeX usada foi `/usr/share/texlive/texmf-dist/tex/generic/unicode-data`. Os avisos Unicode License V3 e LPPL 1.3c do pacote TeX acompanham a cópia privada. Os cabeçalhos e as linhas em branco foram mantidos.
- Os ficheiros locais completos `/usr/share/mime/globs` e `globs2` correspondem a dois formatos gerados em simultâneo. O RPM `shared-mime-info-2.4-3.fc44` declara GPL-2.0-or-later e o aviso COPYING foi guardado. A composição destes ficheiros pode depender dos pacotes instalados. A reprodução exige os dois hashes exatos.

Em cada origem foi usada a população integral indicada. Os blocos pertencentes à mesma publicação permanecem juntos. O exemplo de consumidor e os adaptadores públicos contêm lógica, posições agregadas e hashes. Os corpos dos ficheiros, referências transitórias, excertos, registos de execução e alterações individuais permanecem locais. A partição e a comparação têm fins de revisão e não atribuem significado às propriedades Unicode ou às diferenças entre esquemas MIME.

### Documentação de interfaces e manuais de TeX

As duas provas de 21 de dezembro de 2026 usaram exclusivamente ficheiros de pacotes locais do Fedora. Os resumos no projeto contêm metadados, indicadores e hashes. Não incluímos XML, páginas ou excertos dos manuais no repositório. Os clientes não acederam a aplicações, serviços ou definições da sessão gráfica.

- [Inventário das interfaces](interface-pack-plan.json) de `wayland-protocols-devel-1.50-1.fc44`, MIT. Todos os 58 ficheiros XML sob `/usr/share/wayland-protocols`, incluindo 5 estáveis, 31 em preparação e 22 instáveis. A cópia privada do aviso COPYING acompanha o inventário de investigação. O cliente recebe números derivados de tamanhos em bytes e contagens de elementos XML, sem o conteúdo das definições. A [retoma](interface-resume-plan.json) conserva o inventário e as condições.
- [Manuais](typography-plan.json) dos pacotes `texlive-ltxcmds-svn77682-4.fc44`, `texlive-pdftexcmds-svn77682-4.fc44` e `texlive-iftex-svn77682-11.fc44`, LPPL 1.3c. Usámos os três PDFs homónimos em `/usr/share/texlive/texmf-dist/doc/generic`. O plano contém as somas dos ficheiros e das palavras de referência calculadas localmente com Poppler. O teste de digitalização artificial reutiliza a imagem de controlo do ensaio anterior e o OCR já instalado. Fica separado das medições de páginas. As autorizações temporárias dos documentos foram revogadas.

Os dados privados e os registos de tentativas estão em `artifacts/benchmarks/v1/interfacepack` e `artifacts/benchmarks/v1/typography`. Os ambientes foram reutilizados do projeto, sem acesso à rede externa nem alterações persistentes ao anfitrião.

## Orçamento de revisão e reutilização local

Em 21 de dezembro, o [diagnóstico de revisão](results/review-budget.json) reutilizou as revisões locais de E5 e MiniLM em ficheiros sintéticos. MiniLM continuou restrito à investigação. A [regressão](results/reuse-teamcost.json) reutilizou dependências do projeto, sem acesso à rede externa, instalação global ou novos pesos. A reserva C01 permaneceu fechada. Os ensaios não alteram a qualificação.

## Inventário de Python

Em 21 de dezembro de 2026, a prova utilizou os módulos Python já instalados no ambiente local do projeto em `h11` (0.16.0) e `yaml` (PyYAML 6.0.5). Os avisos MIT mantêm-se nas distribuições. O [plano](python-review-plan.json) identifica os avisos, os módulos e os metadados por hash. O código de entrada foi tratado como texto na inspeção. As respostas detalhadas permaneceram no projeto. Não houve transferência de pacotes, instalação no Fedora ou alteração de dados da reserva.

## Revisão de correspondências em catálogos locais

Em 21 de dezembro de 2026 usei os catálogos GNU gettext em português já instalados no Fedora. O [plano](recovery-plan.json) fixa as revisões RPM, as expressões de licença e os hashes de `xkeyboard-config`, `nm-applet` e `gnome-settings-daemon`. Na contagem preliminar de elegibilidade entraram também `gtk30`, `clutter-1.0` e `gtk20-properties`. Estes três ficaram fora da prova. A contagem foi refeita para o trio selecionado, porque a remoção de duplicados depende das aplicações incluídas.

Os ficheiros locais e as respostas por linha ficam em `artifacts/benchmarks/v1/linkreview`. Os textos não são redistribuídos. O ensaio usa os vetores históricos apenas na calibração. Para as novas aplicações usou o servidor local com E5 e o MiniLM do armazenamento de investigação, em ambiente isolado da rede. A opção por defeito, os pesos, os 27 desafios e a reserva C01 mantêm-se inalterados.

## Recusa e entrega parcial no alinhamento

Em 21 de dezembro de 2026 usei apenas ficheiros TXT sintéticos temporários e os modelos já instalados. A [verificação de interfaces](results/alignguard-parity.json) selecionou o MiniLM com a opção de investigação. As permissões dos ficheiros foram revogadas no fim do ensaio. A matriz local reutilizou as dependências de `naturalview`. Não alterei modelos, contas, integrações nem a reserva C01.

## Autorizações durante a execução

Em 22 de dezembro de 2026 o [ensaio local de revogação](qualification-060.md#revogação-durante-o-alinhamento-de-dois-ficheiros) usou exclusivamente textos sintéticos, E5 e MiniLM já disponíveis. O segundo modelo continuou limitado ao armazenamento de investigação. Cada consumidor recebeu referências temporárias independentes e excluiu um dos modelos. Os relatórios públicos guardam contagens, revisões e tempos. Os ficheiros de execução, registos do observador e cópias de controlo ficaram no projeto. A reserva C01 permaneceu fechada.

## Instalação limpa da revisão com revogação

Em 22 de dezembro o projeto reutilizou o pacote base, a pasta privada com 130 dependências verificadas e os pesos locais. Os dois ensaios completos decorreram em espaços de rede separados, apenas com loopback e sem rota externa. O [recibo](results/delivery-grantwatch.json) liga a prova à revisão em desenvolvimento. Os registos de diagnóstico e as cópias de fontes e pacotes ficam nos diretórios privados `clean-grantwatch` até `clean-grantwatch-7`. Os ambientes e as caches temporários tiveram a duração de cada ensaio. A instalação habitual, o armazenamento de modelos e as regras de seleção permaneceram inalterados. A prova reservada permaneceu fechada.

## Transcrições de FalAR e AMI

Em 22 de dezembro de 2026 o [ensaio de correspondência](qualification-060.md#correspondência-entre-transcrições) reutilizou as hipóteses locais de FalAR do INESC-ID e das 20 reuniões AMI do ensaio central. O [leitor](transcript_sources.py) verificou os recibos e as anotações locais. Para AMI, cada uma das quatro janelas de 30 segundos recebeu os segmentos automáticos e as palavras anotadas pelo respetivo ponto médio. Mantêm-se as condições de uso e atribuição das fontes documentadas neste registo.

O ensaio correu sem rota externa, com o pacote verificado de desenvolvimento e os dois modelos já disponíveis. O MiniLM permaneceu na área de investigação. Cada lote usou duas referências temporárias, revogadas após a comparação. Os ficheiros privados de controlo, decisões, identidades e registos ficam em `artifacts/benchmarks/v1/transcript-review`. Os resultados públicos contêm contagens, custos e impressões digitais. O ensaio não retomou o reconhecimento de voz, não descarregou dados nem acedeu à reserva C01.

## Áudio de pedidos MInDS-14

Em 22 de dezembro de 2026 usámos pela primeira vez o áudio das duas partições locais da [PolyAI, Gerz e colaboradores, CC BY 4.0](#pedidos-falados-em-português-e-inglês) no ensaio de correspondência. A [revisão dos dados](https://huggingface.co/datasets/PolyAI/minds14/tree/40ce77cb32a384e4d50a568e1ec39ac804019d33) é a mesma do ensaio com texto. O [leitor privado](minds_wave.py) leu a coluna de áudio e enviou por um canal local apenas os bytes WAV das linhas selecionadas por classe e hash. Nenhum modelo recebeu etiquetas de intenção ou caminhos de origem. O leitor antigo continua limitado às duas colunas de texto e classe em momentos diferentes. O [plano de áudio](minds-audio-plan.json) fixa as revisões e as regras de avaliação antes de transcrever. O [plano da segunda etapa](minds-match-plan.json) fixa o consumidor, os métodos e as condições de correspondência antes de ler o texto de referência.

Os ficheiros de trabalho em `artifacts/benchmarks/v1/minds-audio` são privados e pertencem ao projeto. A reprodução requer o pacote local verificado, Whisper Base, E5, o MiniLM de investigação e os dois Parquet já existentes. Cada gravação usa uma autorização temporária revogada após a análise. A execução decorre sem rota de rede, sem novas aquisições e sem acesso à prova C01. Para repetir a avaliação sobre os selos guardados, executar `benchmarks/minds_match_score.py` no ambiente completo com o consumidor `minds-audio`. Os [controlos do avaliador](minds_match_checks.py) incluem casos sintéticos e adulterações do relatório público. A reutilização dos dados para outras tarefas de texto e a identidade desconhecida dos locutores limitam as conclusões.

## Ficheiros de texto para recontagem

A 22 de dezembro de 2026 reutilizámos os pares PT e EN de Tatoeba via MTEB (CC BY 2.0) e FLORES via MTEB (CC BY-SA 4.0). O [plano](text-recount-plan.json) identifica as revisões, licenças, impressões digitais, leitor e 128 casos. O [avaliador](text_recount.py) confirma o original e a cópia local de FLORES preparada por [este leitor](natural_flores.py). Os dados já tinham sido usados em alinhamento bilingue. A reutilização destina-se a conferir o contrato, sem qualificar modelos nem consumir a reserva C01.

O consumidor `plain-text-audit` usa um ficheiro temporário no armazenamento privado do projeto, com uma autorização por caso válida até 180 segundos e revogada no fim do pedido, incluindo em caso de falha. A sessão fica sem rota externa. Texto, consultas e excertos das fontes ficam locais. O [relatório](results/text-recount.json) publica contagens e tempos por caso. O diretório privado `artifacts/benchmarks/v1/recount-audit` contém os registos de reprodução.

## Verificação da ordenação e dos exemplos

Os [pedidos de ordenação](roworder_check.py) usam apenas quatro registos sintéticos, escritos em ficheiros temporários CSV e TSV. Cada autorização expira em cinco minutos e é revogada no fim do respetivo grupo. A comparação usa os pacotes privados `textscan` e `roworder` com perfis de execução locais e sem rota de rede. As verificações do [guia de pedidos](readme_check.py) criam um CSV de três registos, dois textos e marcadores sem conteúdo multimédia real. As extensões permitem testar o plano sem descodificar os ficheiros. O teste revoga as referências mesmo em caso de falha. Os dados privados do projeto ficam em `artifacts/benchmarks/v1/row-audit`. Sem dados externos, aquisições ou acesso à reserva.

## Catálogos para comparação das vizinhanças

Em 22 de dezembro de 2026 usámos três catálogos públicos de mensagens GNU gettext da instalação local, em `/usr/share/locale/pt/LC_MESSAGES`. O [inventário](anchor-vectors-plan.json) contém as versões, as expressões de licença completas declaradas pelos pacotes RPM, as impressões digitais e as contagens de exclusão. A escolha incidiu em três pacotes com pelo menos 320 pares curtos elegíveis após a inspeção preliminar das contagens locais, antes de calcular semelhanças.

| Catálogo | Pacote Fedora | Pares curtos elegíveis | Selecionados |
| --- | --- | ---: | ---: |
| bfd | binutils 2.46.1-1.fc44 | 1 951 | 320 |
| gvfs | gvfs-client 1.60.3-1.fc44 | 341 | 320 |
| PackageKit | PackageKit 1.4.1-2.fc44 | 387 | 320 |

O [leitor](localization.py) omite plurais, textos idênticos ou inválidos e entradas ambíguas em qualquer idioma. A [preparação](anchor_vectors.py) exclui coincidências textuais, após a normalização do leitor e `casefold`, com os pares extraídos de 63 catálogos anteriores. A ausência de coincidências literais não exclui proximidade editorial. Por aplicação, o MCP recebeu 160 frases inglesas e 320 portuguesas por modelo, em lotes separados. Os identificadores de correspondência ficaram no avaliador. Os dois modelos e o pacote instalado foram verificados antes e depois da construção. A avaliação usa o MiniLM apenas através do armazenamento privado de investigação. Sem acesso à rede externa, novos pesos ou abertura da reserva C01.

Em `artifacts/benchmarks/v1/anchor-pairs` ficam as cópias privadas, os vetores, os registos e as previsões seladas. Os nove catálogos de desenvolvimento usam apenas os três arquivos anteriores já registados. Para reproduzir a conferência com o pacote `roworder`, correr `benchmarks/anchor_score.py` e `benchmarks/anchor_audit.py` com o consumidor `pair-review` sem rota de rede, uma thread e os arquivos originais. A importação dos [agregados](anchor_records.py) dispensa os dados privados.

## Verificação adaptativa com orçamento limitado

Os ensaios [de admissão](claimpath_check.py) e [de relevância](claim_relevance.py) usam texto sintético em português e inglês. O único ficheiro de entrada criado para a comparação dos pacotes é um TXT temporário de 17 linhas por idioma e pacote. Cada autorização é revogada no fim. Os modelos já existiam no armazenamento local do projeto. As execuções por stdio decorreram em espaços de rede sem rotas externas. Os relatórios públicos omitem referências privadas, caminhos locais e textos devolvidos pelo utilizador.

Os artefactos de trabalho, os pacotes e os registos ficam nas pastas privadas `claim-audit`, `claimpath` e `clean-claimpath` de `artifacts/benchmarks/v1`. A instalação limpa usou o conjunto verificado de 130 dependências. A revisão anterior tem [recibo próprio](results/delivery-roworder.json). Não houve aquisição, treino, alteração da instalação global, publicação, integração externa ou consulta da reserva.

## Transferência de inferência entre duas línguas

Usámos a validação de [GLUE em inglês](https://huggingface.co/datasets/nyu-mll/glue/tree/bcdcba79d07bc864c1c254ccfcedcce55bcc9a8c) e a tradução automática para português europeu de [ExtraGLUE do PORTULAN](https://huggingface.co/datasets/PORTULAN/extraglue/tree/d3d7ee103cc4961d735ad0e4b403b5718498fd43). Os [autores do MultiNLI](https://aclanthology.org/N18-1101.pdf#page=5), Williams, Nangia e Bowman, descrevem a utilização para aprendizagem automática e as licenças de origem, sobretudo OANC, com condições próprias na ficção. A ficha da distribuição traduzida indica MIT. Os ficheiros e previsões individuais ficam privados.

Os [dois primeiros ficheiros](inference-sources.json) e os [dois da repetição](inference-matched-sources.json) foram obtidos pelo CLI público do Hugging Face sem credenciais, com uma revisão fixa por distribuição e sem descarregar treino, teste ou pesos. Os inventários indicam caminhos, tamanhos e SHA-256. A primeira divisão usa géneros diferentes dos de treino e a segunda usa géneros correspondentes. A família MultiNLI faz parte da formação do modelo. As traduções têm referências comuns. Nenhum destes painéis substitui o ASSIN ou o SciFact.

### Reprodução offline

As pastas privadas `inference-transfer` e `inference-matched` em `artifacts/benchmarks/v1` têm as fontes nas subpastas `pt` e `en`, seguidas do caminho do inventário. O leitor PyArrow 26.0.1 já existia em `Q05/reader`. Os testes usaram o pacote instalado de `pairnli/full`, um espaço de rede sem rotas externas e quatro processos independentes com armazenamento temporário dentro do projeto. Cada processo só referenciou os modelos existentes. Cada pedido teve uma thread, 3 072 MiB, 90 segundos e no máximo 64 passos. O limite de cada divisão e braço foi de 2 400 segundos. As previsões foram seladas antes de consultar as referências para pontuar.

Para conferir os recibos privados sem repetir a inferência, correr na raiz do projeto com o mesmo pacote, dependências e armazenamento.

```sh
set -eu
base="$PWD/artifacts/benchmarks/v1"
py="$base/pairnli/full/env/bin/python"
export PYTHONPATH="$PWD" MODEL_POOL_HOME="$PWD/artifacts/store"
export OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1
export TMPDIR="$base/inference-transfer"
export XDG_RUNTIME_DIR="$TMPDIR" XDG_CACHE_HOME="$TMPDIR/cache"
unshare --map-current-user --net "$py" -B benchmarks/inference_score.py
unshare --map-current-user --net "$py" -B benchmarks/inference_recovery.py score
unshare --map-current-user --net "$py" -B benchmarks/inference_audit.py
```

O [primeiro plano](inference-transfer-plan.json) e a [repetição](inference-matched-plan.json) fixam as duas avaliações. Na segunda, duas das quatro sequências pararam ao receber texto vazio. O inventário de entrada detetou cinco lotes inválidos antes da correção. A [adenda](inference-recovery-plan.json) preserva as previsões anteriores e mantém os 320 casos sem resultado português no denominador. Os dois lotes recusados e os três identificados antes do envio têm custo de inferência zero. Não se mediu o tempo da rejeição de esquema. O [programa de recuperação](inference_recovery.py) completa os lotes por enviar, executa o consumidor antes da pontuação e verifica os pedidos e os resultados com a mesma regra. A recontagem exige os recibos privados e as cópias originais dos 187 resumos de ficheiros preservados.

Os ambientes, fontes, previsões e registos pertencem ao projeto. A instalação temporária de verificação foi revertida. A entrega [pairnli](results/delivery-pairnli.json) preserva o pacote, o código, os testes e os recibos de validação. Não houve instalação global, publicação ou acesso à reserva.

A [preparação posterior](intake_check.py) releu apenas as entradas portuguesas para validar índices e orçamentos com um armazenamento de modelos vazio. Executar no mesmo ambiente com `MODEL_POOL_HOME="$TMPDIR/empty" unshare --map-current-user --net "$py" -B benchmarks/intake_check.py`. A pré-visualização não reutiliza resultados do classificador. O cliente preserva o texto original, limita os caracteres do pedido e devolve uma lista de rejeições estruturais.

## Limites de tokens em lotes

Os ensaios usam exclusivamente palavras repetidas e índices gerados localmente. O [verificador](pairlimit_check.py) usa o tokenizador de `nli-minilm` na revisão `0a71e92a985b6e1ad1828cf67ce9c459639c1dca`. Os pesos existentes ficam no projeto. A [primeira ronda](archive/pairlimit_pilot.py.txt) executou o pacote anterior e o atual. A segunda executou a ordem inversa e tornou explícito o tratamento do código de saída da CLI. Os tempos variam entre execuções. O [recibo](results/source-pairlimit.json) identifica os quatro registos originais e ambos os programas.

Na raiz do projeto, com os ambientes privados da matriz presentes, repetir as validações sem substituir os registos históricos. O pedido ao MCP passa por stdio no mesmo espaço de rede isolado. O exemplo de correspondência importa o cliente a partir da raiz do projeto.

```sh
set -eu
export MODEL_POOL_HOME="$PWD/artifacts/store" PYTHONPATH="$PWD"
export OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1
base="$PWD/artifacts/benchmarks/v1"
for tag in pairlimit pairnli
do
  unshare --map-current-user --net "$base/$tag/full/env/bin/python" -B benchmarks/pairlimit_check.py --audit "$tag"
done
unshare --map-current-user --net "$base/pairlimit/full/env/bin/python" -B benchmarks/claim_positions.py
.venv/bin/python -B benchmarks/pairlimit_check.py
```

A [entrega local](../docs/operations.md#rehearsing-the-claim-batch-package) identifica o pacote de desenvolvimento 0.5.1 pelo SHA-256 `19a99bc73d8fa3ee083d0b3051c169fd7668c47f775c18178c2ba12b98a32fa1`. A instalação de ensaio foi revertida. As evidências e os ambientes reutilizáveis ficam sob gestão do projeto. Não houve acesso a dados reservados, aquisição de modelos ou alteração do protocolo v1.

## Direção da inferência no SNLI

O [SNLI de Bowman, Angeli, Potts e Manning](https://aclanthology.org/D15-1075/) inclui pares de frases em inglês. A [ficha da distribuição](https://huggingface.co/datasets/stanfordnlp/snli/blob/cdb5c3d5eed6ead6e5a341c8e56e669bb666725b/README.md) indica [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Consultámos anonimamente o inventário e obtivemos só a ficha e a validação, 429 127 bytes em conjunto, com o CLI do Hugging Face. O [inventário local](direction-sources.json) fixa os dois SHA-256. A inversão e a troca de premissas são transformações locais de diagnóstico. Os pares e previsões individuais ficam privados.

A [ficha do fornecedor](https://huggingface.co/MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli) identifica MultiNLI e XNLI no ajuste. O SNLI muda a fonte de avaliação. A ficha não permite excluir toda a exposição anterior a estes textos. Os dados ingleses não qualificam outros idiomas. A prova suplementar não altera os desafios v1.

O [plano](direction-plan.json) fixa o motor, os dados, o consumidor, as regras e o orçamento. Usámos o pacote de desenvolvimento `pairlimit` instalado, os pesos locais e o leitor PyArrow 26.0.1 já existente em `Q05/reader`. O leitor projeta apenas as colunas de texto durante a execução. O avaliador exige os selos dos dois ensaios e reconstrói os pedidos antes de ler a coluna de referência.

Para repetir a avaliação dos recibos no projeto, com as fontes em `snli-direction/en` e os ambientes originais disponíveis, executar na raiz do projeto.

```sh
set -eu
base="$PWD/artifacts/benchmarks/v1"
py="$base/pairlimit/full/env/bin/python"
export PYTHONPATH="$PWD" MODEL_POOL_HOME="$PWD/artifacts/store"
export OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1
export TMPDIR="$base/snli-direction" XDG_RUNTIME_DIR="$base/snli-direction"
export XDG_CACHE_HOME="$base/snli-direction/cache"
unshare --map-current-user --net "$py" -B benchmarks/direction_score.py | cmp - benchmarks/results/direction.json
```

Uma reprodução de raiz num diretório de trabalho independente requer os mesmos ficheiros, uma cópia do modelo verificado e o plano correspondente. A sequência é `direction_trial.py plan` apenas se ainda não existir plano, `direction_trial.py predict`, `direction_replay.py run` e `direction_score.py` no mesmo ambiente isolado. Os executores usam um bloqueio local e recusam substituir ensaios selados. Cada processo usa um diretório temporário próprio. Os tempos variam entre execuções.

A [comparação adicional de custos](direction-queue-plan.json) foi fixada antes da execução agrupada e da consulta das referências. O [executor](direction_queue.py) repete todas as chamadas, mantendo a distribuição dos registos pelos mesmos quatro trabalhos. Só agrupa segundas leituras dentro de cada trabalho. Para conferir o recibo, executar no ambiente anterior.

```sh
unshare --map-current-user --net "$py" -B benchmarks/direction_queue.py report | cmp - benchmarks/results/direction-queue.json
```

Numa cópia independente, os modos `plan` e `run` de `direction_queue.py` antecedem `report` e exigem os recibos originais de execução. Os tempos somados por pedido incluem o custo da comunicação local. Há sobreposição entre processos, pelo que a soma difere da duração total observada.

## Balanços com uma equação redundante

A [comparação](linear_balance.py) reutiliza os 23 relatórios da avaliação em linha do Q02, com os identificadores e totais já fixados no [plano original do balanço](matrix-proof-plan.json). Acrescentámos o número histórico de eventos detetados como quarta equação e gerámos uma segunda entrada com essa contagem acrescida de uma unidade. Não houve aquisição, acesso a texto privado ou consulta à reserva. O exemplo de falha de interpretação altera apenas uma função do leitor no processo de ensaio.

Para repetir os dois ensaios instalados a partir da raiz do projeto, usar os ambientes privados abaixo, com um armazenamento de modelos vazio. Os tempos variam. As verificações não substituem os recibos publicados.

```sh
set -eu
base="$PWD/artifacts/benchmarks/v1"
export PYTHONPATH="$PWD" MODEL_POOL_HOME="$base/linear-conflict/empty"
export TMPDIR="$base/linear-conflict" XDG_RUNTIME_DIR="$base/linear-conflict"
export XDG_CACHE_HOME="$base/linear-conflict/cache" PYTHONDONTWRITEBYTECODE=1
export OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
for tag in pairlimit linproof
do
  unshare --map-current-user --net "$base/$tag/full/env/bin/python" -B benchmarks/linear_balance.py "$tag"
done
unshare --map-current-user --net "$base/linproof/full/env/bin/python" -B benchmarks/linear_replay.py | cmp - benchmarks/results/linear-replay.json
.venv/bin/python -B benchmarks/linproof_check.py
```

O pacote de desenvolvimento 0.5.1 tem SHA-256 `0c31fefc6ecd01279425ebfadf7f75de7b00c60f0bdef49d6ca1f11de8c38a6d`. Os ambientes, fontes, registos e pesos locais pertencem ao projeto. A [reprodução da instalação](../docs/operations.md#rehearsing-the-linear-verification-package) exige os arquivos de dependências já verificados. Os programas de validação da revisão anterior estão preservados em `benchmarks/archive/*_pairlimit.py.txt`.

## Execução sem conta local

Para repetir os oito pedidos de extração, usar os ambientes privados da matriz de cada revisão, as dependências partilhadas de `naturalview`, os dois pacotes, os pesos locais do GLiNER e Bubblewrap. O [ensaio](uid_trial.py) recorre a processos com rede isolada, sem base de contas nem nomes de login herdados. A prova de controlo define apenas `USER` com o número do utilizador. Os resumos dos resultados não registam o identificador.

```bash
set -euo pipefail
umask 077
mkdir -p artifacts/benchmarks/v1/portable-linproof
.venv/bin/python -B benchmarks/uid_trial.py | cmp - benchmarks/results/uid-trial.json
.venv/bin/python -B benchmarks/workeruid_check.py
```

O pacote de desenvolvimento 0.5.1 tem SHA-256 `8f3bef43b08186484d5ab4fd85f14a711d66637e4faec0b6a8aa97e3c15ae286`. A [instalação limpa](../docs/operations.md#rehearsing-the-worker-identity-package) e a [prova sem acesso ao projeto](portable.md) usam os mesmos recursos locais. Os arquivos, registos e ambientes de ensaio ficam no projeto.

## Cabeçalhos WAV e acesso concorrente

Reutilizámos [MInDS-14 da PolyAI, Gerz e colaboradores](#áudio-de-pedidos-minds-14), com licença CC BY 4.0, e os [326 excertos europeus de CORAA](#transferência-de-m01--português-europeu-no-coraa), nas condições de investigação local não comercial já documentadas. Nenhum excerto foi distribuído. O [leitor](pcm_reader.py) só pede a coluna de bytes de áudio nos Parquet. O índice de CORAA identifica os membros do ZIP. Os pedidos recebem uma referência temporária, sem transcrição nem nome original. Duas partições de MInDS constituem uma só origem.

O [plano inicial](pcm-plan.json) e o [adaptador correspondente](archive/pcm_trial_initial.py.txt) documentam a tentativa interrompida durante a verificação de paridade. O [plano com fila](pcm-queue-plan.json) fixa as exclusões antes da nova execução. A [comparação das opções de espera](pcm-contention-plan.json) só usa os ficheiros excluídos. O [leitor RIFF independente](pcm_reference.py) aceita os dois tipos mono observados na inspeção dos formatos. O seu âmbito exclui outros formatos e ficheiros com várias faixas.

Para reproduzir os resumos na mesma estação, usar o pacote `workeruid`, o leitor PyArrow 26.0.1 e os registos privados preservados. Os comandos mantêm a rede isolada e pressupõem a revisão e o equipamento registados.

```bash
set -euo pipefail
umask 077
base="$PWD/artifacts/benchmarks/v1"
work="$base/pcm-audit"
py="$base/workeruid/full/env/bin/python"
export HOME="$work" XDG_RUNTIME_DIR="$work" TMPDIR="$work" XDG_CACHE_HOME="$work/cache"
export PYTHONPATH="$PWD"
export MODEL_POOL_HOME="$work/empty" MODEL_POOL_CONSUMER=pcm-inspection MODEL_POOL_QUEUE_MS=5000
export OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1
unshare --map-current-user --net "$py" -B benchmarks/pcm_score.py queued | cmp - benchmarks/results/pcm-queue.json
unshare --map-current-user --net "$py" -B benchmarks/pcm_contention.py contention --replay | cmp - benchmarks/results/pcm-contention.json
```

Para uma execução nova, passar um nome alfanumérico ainda livre a `benchmarks/pcm_trial.py` e depois a `benchmarks/pcm_score.py`. Usar outro nome livre em `benchmarks/pcm_contention.py` sem `--replay`. Preservar os perfis e o isolamento acima. Os adaptadores bloqueiam o diretório durante a execução e recusam substituir provas. A reprodução sobre resultados guardados verifica os resumos. Uma repetição real tem novos tempos e pode ter outras recusas por ocupação.

## Atribuição parcial de traduções

Em 22 de dezembro de 2026 usámos cópias privadas de nove catálogos de tradução existentes em `/usr/share/locale/pt/LC_MESSAGES`. A preparação verificou o caminho, o proprietário e a impressão digital dos ficheiros contra os registos RPM. Os planos de [construção inicial](balance-vectors-plan.json) e de [repetição](balance-repeat-vectors-plan.json) registam os pacotes, versões, expressões de licença e contagens. Não foi instalada nenhuma aplicação nem transferido qualquer peso.

| Fase | Catálogos e número de pares curtos elegíveis | Seleção por catálogo |
|---|---|---:|
| Inicial | kbd 328, clutter-1.0 517, sssd 687 | 320 |
| Repetição | rpm 290, rygel 269, abrt 266, dconf-editor 260, gnome-color-manager 247, bison 210 | 160 |

Foram excluídas formas plurais, identidades, duplicados por idioma e textos presentes nos 66 catálogos anteriores à primeira prova ou nos 69 anteriores à repetição. As listas entram no MCP já baralhadas e em lotes separados. Os códigos que ligam as versões inglesa e portuguesa ficam no avaliador. Conservámos os catálogos, as representações, os resultados por bloco e os registos de execução em `artifacts/benchmarks/v1/alignment-balance` e `artifacts/benchmarks/v1/alignment-repeat`. As propostas usam apenas os pesos locais do E5 e do MiniLM autorizado para investigação.

O [adaptador inicial](balance_vectors.py) construiu o primeiro índice. Para a repetição, o [adaptador do índice](balance_repeat.py) usa os modos `pin` e `build`. Ao reconstruir os controlos depois de guardar o segundo índice, a primeira tentativa pediu `fixed-local` antes de construir esse controlo. Falhou antes de calcular ligações. A [correção do ensaio](balance_transfer.py) reconstrói primeiro os controlos originais, valida a igualdade dos parâmetros e seleciona depois `fixed-local`. Usar este último programa para os modos `design`, `predict` e `score` da repetição. A correção preserva o índice e a variante definidos antes das previsões.

Para repetir os cálculos com os ficheiros privados preservados e o pacote `workeruid`, executar na raiz do projeto. Os comandos não substituem dados nem calculam novos vetores.

```bash
set -euo pipefail
umask 077
base="$PWD/artifacts/benchmarks/v1"
work="$base/alignment-balance"
py="$base/workeruid/full/env/bin/python"
export PYTHONPATH="$PWD:$PWD/benchmarks" PYTHONDONTWRITEBYTECODE=1 MODEL_POOL_CONSUMER=pair-review
export OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never
export XDG_CACHE_HOME="$work/cache" MODEL_POOL_HOME="$work/home" XDG_RUNTIME_DIR="$work" TMPDIR="$work"
export PATH="$base/naturalview/full/bin:$PATH"
unshare --map-current-user --net "$py" -B benchmarks/balance_dev.py | cmp - benchmarks/results/balance-dev.json
unshare --map-current-user --net "$py" -B benchmarks/balance_score.py | cmp - benchmarks/results/balance-pairs.json
unshare --map-current-user --net "$py" -B benchmarks/balance_transfer.py score | cmp - benchmarks/results/balance-repeat.json
unshare --map-current-user --net "$py" -B benchmarks/balance_audit.py | cmp - benchmarks/results/balance-audit.json
unshare --map-current-user --net "$py" -B benchmarks/balance_review.py | cmp - benchmarks/results/balance-review.json
```

### Taxas binárias verificadas

A [prova](qualification-060.md#verificação-de-taxas-binárias) reutiliza os dois arquivos públicos já verificados de Tetuão e Steel Industry Energy Consumption, sem nova aquisição. O [plano](rate-proof-plan.json) fixa as fontes, a atribuição, os pacotes, os pedidos e os limites. O [recibo](results/source-rateproof.json) distingue as revisões embora ambas declarem 0.5.1. A reprodução requer os dois ambientes completos instalados com os respetivos pacotes, os arquivos locais já usados no ensaio dos contadores e Linux com isolamento de rede. Preservar os registos anteriores. Para conferir as provas locais sem voltar a executar inferência, usar os comandos de [instalação e reversão](../docs/operations.md#rehearsing-the-critical-rate-package).

Para repetir os pedidos em sequência na raiz do projeto, usar um novo diretório privado em armazenamento interno. Os tempos variam. Comparar os resumos das estimativas e provas, não os tempos individuais. Não executar `pin` sobre o plano publicado.

```sh
set -eu
umask 077
base="$PWD/artifacts/benchmarks/v1"
run=$(mktemp -d "$base/rate-replay-XXXXXXXX")
mkdir "$run/empty" "$run/cache"
export PYTHONDONTWRITEBYTECODE=1 MODEL_POOL_HOME="$run/empty" TMPDIR="$run"
export XDG_RUNTIME_DIR="$run" XDG_CACHE_HOME="$run/cache" HF_HUB_OFFLINE=1
export OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
for tag in workeruid rateproof
do
  unshare --map-current-user --net "$base/$tag/full/env/bin/python" -B benchmarks/rate_trial.py "$tag" > "$run/$tag.json"
done
.venv/bin/python -B - "$run" <<'PY'
import json, sys
from pathlib import Path
published = json.loads(Path("benchmarks/results/rate-trial.json").read_bytes())
for tag, receipt in published["receipts"].items():
    fresh = json.loads((Path(sys.argv[1]) / (tag + ".json")).read_bytes())
    for key in ("plan", "wheel", "files", "protocol"):
        assert fresh[key] == receipt[key]
    assert fresh["results"].keys() == published["outcomes"].keys()
    for window, row in fresh["results"].items():
        for key in ("estimate", "proof"):
            assert row.get(key) == published["outcomes"][window][tag].get(key)
PY
```

Para repetir o [ensaio de admissão](qualification-060.md#taxas-com-dois-consumidores-simultâneos) após a execução em série, usar o mesmo ambiente privado, sem outros processos em execução nesse armazenamento. O [plano de concorrência](rate-contention-plan.json) referencia o recibo em série. Os totais por cliente e os tempos variam com o escalonamento.

```sh
unshare --map-current-user --net "$base/rateproof/full/env/bin/python" -B benchmarks/rate_contention.py > "$run/contention.json"
```

### Taxas em catálogos locais

O [plano](registry-rate-plan.json) identifica por SHA-256 os dois ficheiros públicos já instalados. O catálogo do PCI ID Project é a revisão de 3 de dezembro de 2026 de `/usr/share/hwdata/pci.ids`. O cabeçalho atribui a manutenção a Albert Pool, Martin Mares e outros voluntários e permite GPL 2 ou posterior ou BSD de três cláusulas. O ficheiro `/usr/share/iso-codes/json/iso_639-3.json` pertence ao pacote iso-codes, com licença local LGPL 2.1 ou posterior. Não houve consulta aos dispositivos físicos da estação nem transferência de dados. Apenas contagens, resumos e hashes são publicados. Uma atualização dos catálogos pode impedir a reprodução das entradas. A verificação dos agregados usa apenas o projeto.

Para repetir as verificações dos resultados privados na mesma estação, usar o pacote instalado no projeto e o armazenamento vazio do ensaio. A comparação exige as versões originais das fontes, bibliotecas e configuração local.

```sh
set -eu
base="$PWD/artifacts/benchmarks/v1"
run="$base/registry-rate"
py="$base/rateproof/full/env/bin/python"
unset PYTHONPATH
export TMPDIR="$run" XDG_RUNTIME_DIR="$run" XDG_CACHE_HOME="$run/cache"
export PYTHONDONTWRITEBYTECODE=1 MODEL_POOL_HOME="$run/empty" UV_OFFLINE=1
export OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
unshare --map-current-user --net "$py" -B benchmarks/registry_score.py run-1 | cmp - benchmarks/results/registry-rate.json
unshare --map-current-user --net "$py" -B benchmarks/registry_audit.py run-1 | cmp - benchmarks/results/registry-audit.json
```

Uma nova recolha usa `benchmarks/registry_trial.py run-2` com o mesmo prefixo de isolamento e um número ainda livre. A pasta tem de ser nova. Não executar `pin` sobre o plano existente. Os tempos e hashes dos registos privados mudam entre recolhas. O [auditor](registry_audit.py) valida a execução publicada. Para recolhas novas, usar o [avaliador](registry_score.py) e comparar as contagens. Guardar os dados privados no projeto e manter a reserva final fechada.

### Revisão de traduções com três especialistas

O [diagnóstico](entailment-queue-plan.json) reutiliza os dois índices de alinhamento anteriores. O [ensaio de transferência](entailment-transfer-plan.json) usa os catálogos portugueses de ibus-typing-booster, evolution-ews, libhandy, seahorse, xz e systemd. Cada ficheiro `.mo` veio de `/usr/share/locale/pt/LC_MESSAGES`. A leitura de metadados com `rpm -qf` e a comparação com o SHA-256 listado por `rpm -qf --dump` precederam a cópia privada. Pacotes, versões, licenças declaradas e hashes constam do plano. Nenhuma aplicação, conta ou serviço foi aberto. Não há cópia pública dos textos, dos vetores ou dos resultados individuais.

Com os materiais preservados, o pacote `rateproof` e os três modelos locais, correr na raiz do projeto. Os verificadores confirmam os resumos sem repetir a inferência. Os modos de recolha `pin`, `build`, `review` e `run` destinam-se a novas pastas. Os ficheiros selados da experiência permanecem associados aos caminhos originais.

```bash
set -euo pipefail
umask 077
base="$PWD/artifacts/benchmarks/v1"
py="$base/rateproof/full/env/bin/python"
export PYTHONPATH="$PWD:$PWD/benchmarks" PYTHONDONTWRITEBYTECODE=1 MODEL_POOL_CONSUMER=pair-review
export OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never
export PATH="$base/naturalview/full/bin:$PATH" MODEL_POOL_HOME="$PWD/artifacts/store"
work="$base/translation-review"
export XDG_CACHE_HOME="$work/cache" XDG_RUNTIME_DIR="$work" TMPDIR="$work"
unshare --map-current-user --net "$py" -B benchmarks/entailment_queue.py score | cmp - benchmarks/results/entailment-queue.json
unshare --map-current-user --net "$py" -B benchmarks/entailment_queue_audit.py | cmp - benchmarks/results/entailment-queue-audit.json
work="$base/review-transfer"
export XDG_CACHE_HOME="$work/cache" XDG_RUNTIME_DIR="$work" TMPDIR="$work"
unshare --map-current-user --net "$py" -B benchmarks/entailment_transfer_score.py | cmp - benchmarks/results/entailment-transfer.json
```

### Correspondências ausentes em dois grupos de catálogos

O [índice](overlap-vectors-plan.json) contém as versões, as licenças declaradas pelos pacotes e os resumos dos catálogos de `/usr/share/locale/pt/LC_MESSAGES` e `/usr/share/locale/pt_BR/LC_MESSAGES`. A leitura limitou-se a ficheiros públicos de tradução e aos metadados dos pacotes. Para cada ficheiro, o SHA-256 teve de coincidir com todos os valores de `rpm -qf --dump`. No gtk30, os pacotes de duas arquiteturas declararam o mesmo ficheiro e o mesmo resumo. Contou como uma única origem. A cópia privada não inclui dados de utilizadores. Não houve instalação ou alteração dos pacotes.

A [preparação](overlap_vectors.py) excluiu os textos dos 81 catálogos anteriores, entradas sem tradução distinta, plurais, ambiguidades por idioma e textos com mais de 149 caracteres. Os doze catálogos novos foram verificados em conjunto antes da escolha de 160 pares por aplicação. A [calibração](overlap_dev.py) leu exclusivamente três experiências anteriores e o [plano de decisão](overlap-gate-plan.json) foi registado antes da utilização dos vetores novos para escolher as ligações.

Para verificar os relatórios com os dados privados preservados e os pesos locais, executar a partir do projeto. Os comandos não repetem a geração dos vetores nem substituem previsões seladas.

```bash
set -euo pipefail
umask 077
base="$PWD/artifacts/benchmarks/v1"
work="$base/overlap-gate"
py="$base/rateproof/full/env/bin/python"
export PYTHONPATH="$PWD:$PWD/benchmarks" PYTHONDONTWRITEBYTECODE=1 MODEL_POOL_CONSUMER=pair-review
export OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never
export PATH="$base/naturalview/full/bin:$PATH" MODEL_POOL_HOME="$PWD/artifacts/store"
export XDG_CACHE_HOME="$work/cache" XDG_RUNTIME_DIR="$work" TMPDIR="$work"
unshare --map-current-user --net "$py" -B benchmarks/overlap_dev.py | cmp - benchmarks/results/overlap-calibration.json
unshare --map-current-user --net "$py" -B benchmarks/overlap_gate_score.py | cmp - benchmarks/results/overlap-gate.json
unshare --map-current-user --net "$py" -B benchmarks/overlap_gate_audit.py | cmp - benchmarks/results/overlap-gate-audit.json
```

A [atribuição dos erros com volumes iguais](overlap_equal.py) usa os mesmos índices e as propostas originais. Para reproduzir a comparação após os comandos anteriores, executar `unshare --map-current-user --net "$py" -B benchmarks/overlap_equal.py | cmp - benchmarks/results/overlap-equal.json`.

### Atribuição da fase em pedidos parciais

O [ensaio](trace_trial.py) usa duas instalações locais, texto sintético e um armazenamento vazio, sem rede externa ou inferência. O [plano](trace-audit-plan.json) fixa os pedidos. Os [resultados](results/trace-trial.json) guardam códigos, fases e resumos das respostas. A revisão anterior é `rateproof` e a nova é `traceaudit`. Para repetir a comparação num projeto com estas duas instalações verificadas, usar uma pasta privada de ensaio nova em `artifacts/benchmarks/v1/trace-audit`. Não substituir recibos anteriores.

```sh
set -euC
umask 077
p="$PWD/artifacts/benchmarks/v1"
r="$p/trace-audit"
mkdir "$r" "$r/empty" "$r/cache"
export TMPDIR="$r" MODEL_POOL_HOME="$r/empty" XDG_RUNTIME_DIR="$r" XDG_CACHE_HOME="$r/cache"
export OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
for tag in rateproof traceaudit
do
  unshare --map-current-user --net "$p/$tag/full/env/bin/python" -B benchmarks/trace_trial.py "$tag" > "$r/$tag.json"
done
unshare --map-current-user --net "$p/traceaudit/full/env/bin/python" -B benchmarks/trace_trial.py join > "$r/comparison.json"
cmp "$r/comparison.json" benchmarks/results/trace-trial.json
```

O comando `pin` é exclusivo da preparação original. Os 27 desafios e a reserva continuam intactos.

### Triagem de temas com opções em falta

O [plano](topic-review-plan.json) usa uma cópia local de [Amazon MASSIVE 1.0](https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.0.tar.gz), da Amazon, sob [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). A transformação usa os cenários como temas e omite duas opções em cada painel. São os mesmos identificadores da partição de desenvolvimento em inglês dos EUA e português de Portugal. Não foram adquiridos dados ou modelos. A avaliação usa o E5 e o NLI MiniLM já instalados. Os textos ficam no arquivo privado, os resultados públicos incluem apenas agregados e resumos criptográficos.

A repetição requer as duas revisões indicadas no plano, o arquivo `massive/original.tar.gz` e a instalação de desenvolvimento `traceaudit`. Usar um diretório de trabalho novo para uma repetição independente. O coletor pode retomar blocos completos do mesmo plano. Os tempos e os resumos dos blocos variam numa nova execução. Comparar as contagens de `methods` e `matched` por painel. O comando `pin` serviu apenas para congelar o plano original.

```sh
set -euC
umask 077
p="$PWD/artifacts/benchmarks/v1"
r="$p/topic-review"
mkdir "$r" "$r/cache"
py="$p/traceaudit/full/env/bin/python"
export PYTHONPATH="$PWD:$PWD/benchmarks" MODEL_POOL_HOME="$PWD/artifacts/store"
export TMPDIR="$r" XDG_RUNTIME_DIR="$r" XDG_CACHE_HOME="$r/cache"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
unshare --map-current-user --net "$py" -B benchmarks/topic_trial.py run
unshare --map-current-user --net "$py" -B benchmarks/topic_score.py > "$r/summary.json"
unshare --map-current-user --net "$py" -B benchmarks/topic_audit.py | cmp - benchmarks/results/topic-review-audit.json
```

O [verificador](topic_audit.py) testa a integridade dos agregados publicados e introduz falhas num bloco local e em respostas simuladas. Para recalcular as métricas a partir de todos os blocos locais usa-se o [avaliador](topic_score.py). A prova fica fora dos 27 desafios e da reserva.

A [repetição](topic-repeat-plan.json) reutiliza o mesmo arquivo e as mesmas revisões. Seleciona 16 pedidos adicionais por cenário sem permitir frases repetidas em qualquer dos dois idiomas, após normalização. Para reproduzir, manter as variáveis anteriores, usar uma subpasta nova e conservar os recibos publicados da primeira amostra.

```sh
mkdir "$r/repeat"
unshare --map-current-user --net "$py" -B benchmarks/topic_repeat.py run
unshare --map-current-user --net "$py" -B benchmarks/topic_repeat_score.py > "$r/second.json"
```

Comparar as métricas por painel com o [segundo relatório](results/topic-repeat.json). As duas amostras provêm do mesmo conjunto de desenvolvimento.

### Temas descritos e exclusões explícitas

O [plano](topic-scope-plan.json) reutiliza os 384 pedidos da [repetição MASSIVE](#triagem-de-temas-com-opções-em-falta), mais 128 pedidos de outros cenários, e 256 [transcrições do MInDS-14](#pedidos-falados-em-português-e-inglês). A seleção, o vocabulário e os dois catálogos de origem ficam identificados no [adaptador](topic_scope_data.py). Os cenários MASSIVE usam identificadores comuns aos dois idiomas. Os exemplos do MInDS são diferentes em cada idioma e já tinham sido usados em estudos anteriores. O ensaio lê as colunas anotadas, sem descodificar gravações.

A repetição requer os blocos privados originais de `topic-review/repeat`, a instalação local de `traceaudit`, os dois arquivos públicos e o leitor Parquet de Q05. A execução mantém a rede externa desligada. As previsões por pedido ficam no projeto. Os resultados públicos conservam agregados, referências e resumos criptográficos. Usar uma pasta nova para repetir, com os pesos e os dados no projeto.

```sh
set -euC
umask 077
p="$PWD/artifacts/benchmarks/v1"
r="$p/scope-review"
mkdir "$r" "$r/cache"
py="$p/traceaudit/full/env/bin/python"
export PYTHONPATH="$PWD:$PWD/benchmarks" MODEL_POOL_HOME="$PWD/artifacts/store"
export TMPDIR="$r" XDG_RUNTIME_DIR="$r" XDG_CACHE_HOME="$r/cache"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
unshare --map-current-user --net "$py" -B benchmarks/topic_scope_trial.py run
unshare --map-current-user --net "$py" -B benchmarks/topic_scope_score.py > "$r/summary.json"
```

O coletor retoma blocos do mesmo plano. O avaliador confirma que cada bloco corresponde à amostra e que as 384 decisões históricas coincidem. Numa nova execução comparar as contagens por painel, já que os tempos e os resumos dos blocos podem mudar.
