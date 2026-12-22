# Qualificação experimental · 0.6 em desenvolvimento

As [medições de Q01 e Q02](../docs/implementation-060.md) usam os grupos já conhecidos. As novas provas abaixo usam o servidor stdio da 0.5.1 com assistência desligada. As versões do adaptador, do motor, dos pesos e dos dados constam dos recibos. Os modelos não foram atualizados entre as variantes. A avaliação é local e adaptada. Os perfis estáveis mantêm-se inalterados.

## Q03 · O que se perde ao ignorar a ordem temporal

A [lista oficial do TSB-AD](https://github.com/thedatumorg/TSB-AD/tree/303dffbfc11612995b17b06633f8c9d0ea0e38e5/Datasets/File_List) cobre 870 séries univariadas e 200 multivariadas. Os índices dos dois arquivos coincidem com as listas. As divisões de afinação e avaliação completa contêm respetivamente 68 e 1 002 ficheiros. O [inventário local](tsb-files.json) identifica a revisão, hashes e nomes. As 28 entradas NAB ficam separadas. A elegibilidade das demais depende da revisão das [condições de cada origem](https://thedatumorg.github.io/TSB-AD/) e do limite de 32 canais.

A primeira execução abrange toda a contribuição sintética do [MGAB de Markus Thill](https://github.com/MarkusThill/MGAB), em CC0. Foram obtidos apenas os intervalos dos nove membros relevantes do ZIP e conferidos o nome, a dimensão, o CRC e o SHA-256. A série de afinação ficou separada das oito de avaliação. A prova enviou 880 000 observações em 863 janelas consecutivas com até 1 024 valores. O servidor só recebeu os valores. A pontuação usou as etiquetas após selar as previsões.

| Método | VUS-PR macro | Eventos localizados | Intervalos de alerta com sobreposição |
|---|---:|---:|---:|
| Isolation Forest via MCP | 0,00589 | 73/77 | 184/65 929 |
| Referência robusta | 0,00612 | 0/77 | 0/0, sem estimativa |

O [relatório por série](results/q03-mgab.json) usa o negativo de `decision_function` e o [avaliador VUS-PR do TSB-AD](https://github.com/thedatumorg/TSB-AD/blob/303dffbfc11612995b17b06633f8c9d0ea0e38e5/TSB_AD/evaluation/basic_metrics.py) com janela 100 e 250 limiares. A referência usa desvio absoluto à mediana dividido por 1,4826 × MAD. Para medir eventos, o detetor usa a classificação nativa e a referência exige desvio superior a três. Cada sequência contígua de alertas conta uma vez. Um evento pode intersectar várias sequências. A precisão dos alertas foi de 0,28%. Uma origem sintética não permite estimar generalização entre fontes. O detetor atual trata cada linha sem contexto temporal explícito. A próxima comparação deve medir resíduos de previsão ou transições entre estados numa origem nova. Sem promoção.

## R03 · Recuperação dos artigos

O [inventário SciFact](scifact-files.json) identifica o corpus de Wadden e colaboradores, a adaptação BEIR de Thakur e colaboradores e a origem S2ORC dos resumos. As 300 consultas de teste da [adaptação BEIR](https://github.com/beir-cellar/beir) partilham identificador e texto com as 300 afirmações de desenvolvimento do [SciFact original](https://github.com/allenai/scifact). Contam como uma única origem. A pesquisa e a verificação respondem a perguntas distintas.

O avaliador separou os 5 183 títulos e resumos em 7 864 passagens consecutivas de até 360 tokens. Enviou 511 lotes de vetores ao MCP. Agregou o maior cosseno de cada documento, conservou os 16 melhores e pediu ao MCP que reordenasse as passagens vencedoras em 300 chamadas. A escolha de passagens e o índice pertencem ao avaliador. O [relatório](results/r03-retrieval.json) mede esse sistema conjunto. A referência BM25 usa os documentos completos, com k1 de 1,2 e b de 0,75.

| Método | nDCG@10 | Recall@10 | Consultas com pelo menos um artigo relevante entre os dez |
|---|---:|---:|---:|
| BM25 | 0,662 | 0,791 | 243/300 |
| E5 | 0,653 | 0,778 | 239/300 |
| E5 e mMARCO | 0,680 | 0,773 | 236/300 |

Face ao E5, a reordenação melhorou o nDCG em 62 consultas, piorou em 38 e manteve 200. Recuperou quatro consultas sem acerto e perdeu sete anteriormente certas. As duas variantes falharam em 57. O ganho médio de nDCG foi 0,027, com intervalo de 95% de −0,003 a 0,055 após 2 000 reamostragens dos 247 grupos ligados por artigos relevantes. A latência mediana adicional por chamada de reordenação foi de 7,49 s sob carga, com o arranque do processo incluído. A evidência não basta para tornar esta etapa obrigatória.

## R03 · Verificação de afirmações

A [avaliação de vereditos](results/r03-claims.json) usa o mesmo NLI nas três variantes. A procura autónoma parte de todas as frases dos resumos e usa BM25 sem receber os artigos citados. A variante simples verifica a primeira frase. A equipa recebe as 16 melhores, reordena e compara até três. Na terceira variante o avaliador fornece uma justificação anotada. As 112 afirmações sem justificação ficam fora dessa última variante. O anotador de referência não intervém na escolha autónoma.

| Variante | Aceites / elegíveis | Vereditos corretos / aceites | Corretos com justificação completa / aceites | F1 micro das frases |
|---|---:|---:|---:|---:|
| Uma frase | 124/300 | 54/124 | 29/124 | 0,155 |
| Revisão em equipa | 98/300 | 47/98 | 22/98 | 0,129 |
| Justificação fornecida | 63/188 | 52/63 | 52/63 | Não aplicável |

Uma saída neutra ou uma abstenção não conta como decisão aceite. Uma justificação só é completa se contiver todas as frases de pelo menos um conjunto anotado e o veredito estiver certo. O F1 usa a união das frases anotadas e as frases selecionadas nas decisões aceites. A variante simples teve 176 respostas neutras. A equipa absteve-se 156 vezes por evidência insuficiente e 46 por conflito. Aceitou 25 das 112 afirmações sem justificação anotada, contra 40 na variante simples.

A equipa fundamentou sete respostas que a variante simples não conseguiu fundamentar, mas perdeu 14. Ambas fundamentaram 15. Não se observou passagem direta de um veredito aceite errado para outro correto e fundamentado. Mesmo com justificação fornecida, a precisão foi de 82,54%, abaixo dos 98% exigidos. Manter a restrição de uso crítico e continuar a investigar separadamente a seleção das frases, a relação textual e a calibração da recusa.

## R03 · Comparação administrativa de codificadores

O ensaio adicional usa apenas as 809 consultas oficiais de treino e o título de cada um dos 5 183 artigos. Dois textos também surgem nas consultas de teste. A análise conserva a divisão original e apresenta separadamente o efeito de retirar as repetições. A redução para títulos assegura a mesma entrada para os dois limites de contexto. Esta comparação de desenvolvimento não substitui a prova com resumos completos.

O [MiniLM multilingue](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/tree/e8f8c211226b894fcb81acc59f3b34ba3efd5f42) foi instalado administrativamente em `artifacts/benchmarks/research-store`. O armazenamento interno pertence ao projeto Model Pool MCP. A revisão fixa ocupa 479 383 773 bytes de ficheiros de modelo com licença Apache 2.0. O instalador verificou os SHA-256 de pesos, tokenizador e configuração. Manter a revisão para reprodução das experiências. A reversão consiste em usar o perfil normal sem a variável de investigação. A remoção física requer inventário e autorização próprios.

Cada servidor lê apenas o codificador correspondente. O ensaio verifica os ficheiros antes de criar índices distintos. Ambos os especialistas devolvem vetores de dimensão 384. A pesquisa por cosseno decorre apenas dentro de cada representação. A comparação inclui BM25 sobre os mesmos títulos, com limitação a 16 passagens por pedido, um passo, uma thread, 3 072 MiB e 60 s por lote. O custo de preparação e indexação é distribuído pelas consultas. Cada caso tem limite de 1 200 s para o conjunto de variantes. Os tempos incluem arranque a frio sob carga e são inadequados para estimar um serviço persistente.

Para verificar a instalação já autorizada e repetir localmente com o código de investigação e os dois armazenamentos presentes, executar a partir da raiz do projeto.

```bash
MODEL_POOL_HOME="$PWD/artifacts/benchmarks/research-store" MODEL_POOL_MINILM_RESEARCH=1 PYTHONPATH="$PWD/src" .venv/bin/python -m model_pool_mcp.cli verify paraphrase-minilm
MODEL_POOL_HOME="$PWD/artifacts/store" PYTHONPATH="$PWD/src" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python benchmarks/encoder_review.py
```

Uma revisão diferente gera um diretório novo. O adaptador verifica a identidade das entradas e a integridade dos resultados antes de reutilizar um lote da mesma execução. A execução normal continua independente deste armazenamento e não descarrega pesos.

### Resultados de desenvolvimento e contribuição de cada participante

Foram concluídos [375 lotes por codificador](results/r03-encoders.json), todos por MCP. A mediana por lote foi de 2,71 s nos dois casos. O consumo máximo observado de cada processo foi de aproximadamente 1 175 MiB. O MiniLM encontrou pelo menos um artigo relevante em 76 consultas que o E5 falhou, perdendo 81 que o E5 tinha acertado. Este padrão motivou uma [análise exploratória posterior](results/r03-fusion-dev.json) sobre as listas já calculadas, sem novas chamadas aos modelos.

| Participantes | nDCG@10 | Recall@10 | Consultas com acerto em 809 |
|---|---:|---:|---:|
| BM25 | 0,413 | 0,519 | 435 |
| E5 | 0,491 | 0,607 | 506 |
| MiniLM | 0,467 | 0,598 | 501 |
| E5 e BM25 | 0,511 | 0,639 | 533 |
| MiniLM e BM25 | 0,498 | 0,628 | 523 |
| E5 e MiniLM | 0,519 | 0,655 | 544 |
| E5, MiniLM e BM25 | 0,540 | 0,674 | 561 |

A função `fuse_rankings` do motor aplica Reciprocal Rank Fusion aos 16 primeiros documentos de cada lista. Cada ocorrência contribui com 1 / (60 + posição), com posições a começar em 1. Os identificadores originais e as posições de cada participante acompanham o resultado. O avaliador forneceu as listas e fez a chamada local à função. O planeador não escolheu a equipa autonomamente.

A equipa completa recuperou 76 consultas, perdeu 21 e falhou as mesmas 227 que o E5. A diferença média de nDCG foi de 0,049, com intervalo emparelhado de 95% de 0,027 a 0,071 nos 490 grupos ligados por documentos relevantes. A remoção dos dois textos partilhados com o teste deixou 560 acertos em 807 e nDCG de 0,540. O primeiro ganho requer carregar um segundo codificador. A variante E5 com BM25 já acrescentou 27 acertos líquidos com uma única família de pesos. Os resultados justificam uma comparação independente do custo de cada etapa. A experiência foi definida depois de observar as alternativas individuais em treino e não qualifica os modelos.

Para repetir a análise de fusão, usar `PYTHONPATH="$PWD/src" .venv/bin/python benchmarks/fusion_review.py "$PASTA_CODIFICADORES/ranks.json"` com o diretório impresso por `encoder_review.py`.

## Pesquisa interativa · Diagnóstico bilingue

O [ensaio local](retrieval_diagnostic.py) usa oito consultas originais com quatro passagens cada. Inclui quatro consultas em português, quatro em inglês e duas pesquisas entre idiomas. Cada variante recebeu os mesmos textos. A primeira passagem correta só conta como acerto quando é a única vencedora. Os empates e as recusas permanecem no denominador. Os [resultados](results/retrieval-diagnostic.json) preservam posições e custos. O limite por pedido foi 60 segundos, 3 500 MiB e duas linhas de execução, com um máximo de três passos. A campanha inteira demorou 98,855 segundos, dentro do teto conservador de 600 segundos incluindo preparação e verificações de paridade.

| Percurso | Passos permitidos | Acertos | Carregamentos | Segundos em analyze |
|---|---:|---:|---:|---:|
| BM25 | 1 | 1/8 | 0 | 0,048 |
| BM25 com E5 disponível | 2 | 1/8 | 8 | 15,958 |
| Cooperação adaptativa | 3 | 4/8 | 14 | 28,413 |
| Reordenador mMARCO habitual | 3 | 8/8 | 8 | 16,500 |
| Recuperação com MiniLM e sem E5 | 3 | 1/8 | 8 | 16,190 |

As primeiras duas linhas medem restrições de orçamento. As três restantes partilham o mesmo teto. As medições incluem o arranque dos processos de inferência e excluem a preparação do servidor e a pré-visualização. As variantes seguem uma ordem fixa. Não se mediu cache fria do sistema operativo. O primeiro ensaio de desenvolvimento parou na recusa lexical por falta de sobreposição. Corrigiu-se o avaliador para contar recusas e repetiu-se o diagnóstico integral sem modificar os casos nem o motor.

A segunda opinião corrigiu três casos face ao percurso de dois passos. Em dois casos houve concordância inicial e o motor dispensou o MiniLM. Uma dessas concordâncias estava errada. Ao pedir informação sobre estacionamento de bicicletas, os dois métodos preferiram um aviso de infração. O reordenador habitual recuperou quatro casos adicionais com menos seis carregamentos. Confirmou-se paridade entre `analyze`, `ask` e CLI na primeira consulta de cada idioma. O diagnóstico demonstra o funcionamento da escalada e um risco concreto de consenso errado. A fusão continua experimental, sem promoção. A prova de transferência exige novas origens e consultas independentes.

Para repetir o diagnóstico no projeto, usar `PYTHONPATH="$PWD/src" .venv/bin/python benchmarks/retrieval_diagnostic.py`. O programa verifica os hashes dos pesos, cria referências temporárias para os armazenamentos do projeto e não instala modelos.

## Q04 · M4 por frequência

O [inventário de Q04](m4-files.json) contém as cinco frequências elegíveis de Makridakis, Spiliotis e Assimakopoulos, distribuídas pelo Monash Time Series Forecasting Repository sob CC BY 4.0. Foram conferidos os ficheiros [anual](https://zenodo.org/records/4656379), [trimestral](https://zenodo.org/records/4656410), [mensal](https://zenodo.org/records/4656480), [semanal](https://zenodo.org/records/4656522) e [diário](https://zenodo.org/records/4656548) pelos hashes dos autores e por SHA-256. Das 100 000 séries, 414 horárias excedem o limite de horizonte. As 99 586 séries elegíveis têm pontuações locais por frequência.

A triagem comparou todos os blocos de 12 valores consecutivos do treino M4 com os dados mensais M3 anteriormente estudados. Não encontrou igualdades exatas. Não deteta sobreposições após reescala, arredondamento ou outras transformações. Todos os estratos abaixo contam como uma única origem para qualificação.

A adaptação segue o [avaliador da competição](https://github.com/Mcompetitions/M4-methods/blob/6c1067e5a57161249b17289a565178dc7a3fb3ca/Benchmarks%20and%20Evaluation.R) e as [frequências de escala](https://github.com/Mcompetitions/M4-methods/blob/6c1067e5a57161249b17289a565178dc7a3fb3ca/Dataset/M4-info.csv). O erro absoluto escalado usa a média das diferenças absolutas em todo o treino, com desfasamento de um passo nas séries semanais, diárias e anuais, quatro nas trimestrais e doze nas mensais. Com frequência de escala 1, Naive2 repete o último valor em cada horizonte. OWA é a média das razões entre sMAPE e MASE do método e os da referência, agregados em cada estrato. Menor é melhor. Não se alterou a divisão oficial. Os ficheiros TSF contêm treino e teste juntos. O adaptador separa os sufixos sem converter os valores de teste em números até gravar e selar as previsões. Os hashes dos dados e do motor são conferidos antes da pontuação.

| Estrato e método | sMAPE | MASE | OWA |
|---|---:|---:|---:|
| Semanal · Naive2 | 9,1613 | 2,7773 | 1,0000 |
| Semanal · rolling | 9,8442 | 2,6346 | 1,0116 |
| Semanal · sem tendência global, componente | 9,4785 | 2,5705 | 0,9801 |
| Diário · Naive2 | 3,0453 | 3,2784 | 1,0000 |
| Diário · rolling | 3,3212 | 3,6553 | 1,1028 |
| Diário · local | 3,2028 | 3,4983 | 1,0594 |

Na [prova semanal](results/q04-weekly.json) o horizonte foi de 13 semanas. As 359 séries passaram por `analyze`, `ask` PT e EN e CLI com igualdade de resultados, 1 436 rastos e zero chamadas generativas ou carregamentos de pesos. Em 161 séries o motor recebeu apenas as últimas 1 024 observações. As bandas empíricas cobriram 3 864 de 4 667 valores. A remoção isolada de cada especialista foi medida no componente. Retirar a tendência linear de todo o histórico melhorou o erro absoluto médio em 11 séries, piorou duas e manteve 346. Esta hipótese foi escolhida depois da comparação semanal.

Para testar transferência implementou-se a opção experimental `inputs.forecast_mode="local"`, que conserva a seleção por erro histórico sem o especialista de tendência global. O último valor, a média recente e a tendência das últimas 20 observações continuam disponíveis nos casos com histórico suficiente. A seleção habitual permanece `rolling`.

Na [prova diária](results/q04-daily.json) foram enviados os dois modos por `analyze` para todas as 4 227 séries. Horizonte de 14 dias, 2 603 históricos com corte a 1 024 observações. Verificou-se a paridade nas duas línguas e na CLI em cada centésima série a partir de T1, 43 séries por modo. As 8 712 respostas tiveram rasto, sem pesos nem geração. O modo local reproduziu exatamente a remoção no componente. Face a rolling, ganhou em 202 séries, perdeu em 109 e empatou em 3 916. As bandas passaram de 45 376 para 46 456 acertos em 59 178 observações. Face a Naive2, a variante local ganhou em 338 séries e perdeu em 697. A melhoria interna não basta para promover o modo.

Os dois ensaios usaram oito servidores stdio em armazenamentos temporários separados, com limites de 30 segundos, 1 024 MiB, uma linha de execução e um passo por pedido. O limite total foi de 180 segundos por série, incluindo todas as variantes. O máximo observado por série ficou abaixo de 1,7 segundos. Os tempos de preparação comuns entram no tempo global. A prova semanal ocorreu antes da separação do contrato de erros da validação de pedidos nos processos de cálculo. A diária coincidiu parcialmente com testes de instalação e regressão. Comparar latências apenas dentro de cada ensaio. Os picos de memória referem-se aos processos de inferência. Os componentes e as ablações não são chamadas adicionais ao MCP.

Os [scripts de inventário](m4_inventory.py), [prova semanal](m4_weekly.py) e [transferência](m4_transfer.py) usam os ZIP locais em `artifacts/benchmarks/v1/Q04/<frequência>.zip`, por exemplo `weekly.zip`. O inventário requer ainda o M3 mensal anteriormente verificado. Os diretórios privados de cada prova guardam a configuração inicial, as previsões e o respetivo selo. Uma repetição posterior deve ser identificada como replicação.

### Anual e sazonal

| Estrato e método | sMAPE | MASE | OWA |
|---|---:|---:|---:|
| Anual · Naive2 | 16,3422 | 3,9744 | 1,0000 |
| Anual · rolling | 16,7896 | 3,9459 | 1,0101 |
| Anual · sem tendência global | 16,0454 | 3,8139 | 0,9707 |
| Trimestral · Naive2 | 11,0116 | 1,3714 | 1,0000 |
| Trimestral · rolling | 11,3438 | 1,3970 | 1,0244 |
| Trimestral · sem tendência global | 11,3024 | 1,3857 | 1,0184 |
| Mensal · Naive2 | 14,4268 | 1,0634 | 1,0000 |
| Mensal · rolling | 13,4242 | 1,0105 | 0,9404 |
| Mensal · sem tendência global | 13,5653 | 1,0051 | 0,9427 |

Na [avaliação anual](results/q04-yearly.json), retirar a tendência global reduziu o erro absoluto médio em 4 954 séries, aumentou-o em 4 488 e manteve-o em 13 558. As bandas de rolling cobriram 87 595 dos 138 000 valores. Os dois estimadores recentes individuais só puderam ser avaliados em 8 906 séries com pelo menos 32 observações.

Na [avaliação trimestral](results/q04-quarterly.json), a mesma remoção ganhou em 11 949 séries, perdeu em 11 697 e empatou em 354. As bandas cobriram 155 508 dos 192 000 valores. Naive2 superou ambas as opções. O [adaptador sazonal](m4_seasonal.py) implementa em Python o teste de autocorrelação e a decomposição multiplicativa da referência. Reporta em separado a referência com histórico completo e o controlo limitado à cauda de treino. A pontuação é uma adaptação local, sem certificação dos organizadores.

Nas [48 000 séries mensais](results/q04-monthly.json), a equipa habitual venceu Naive2 em erro absoluto médio em 25 918 séries, perdeu em 22 081 e empatou numa. As bandas empíricas cobriram 674 947 dos 864 000 valores. A tendência global isolada obteve OWA 1,7557. Retirá-la da equipa piorou a OWA em 0,0023, apesar de melhorar a MASE. A remoção ganhou em 22 289 séries, perdeu em 25 697 e empatou em 14. Omitir o nível sazonal elevou a OWA a 1,0193. A média recente foi a única remoção com OWA ligeiramente menor que a equipa habitual, 0,9401. Tratar esse efeito como exploratório. As comparações refletem nova ponderação dos restantes participantes. A referência Naive2 com a mesma cauda de treino obteve OWA 0,99997.

O [adaptador anual](m4_yearly.py) e o sazonal submetem todas as séries a `preview` e `analyze` com rolling. As remoções são medidas nos componentes. Uma em cada 100 séries compara ainda PT/EN, CLI e a execução direta de `local` com a remoção no componente. Passaram as 230 verificações anuais, 240 trimestrais e 480 mensais. Houve 23 920, 24 960 e 49 920 respostas rastreadas respetivamente, sem pesos nem geração. O limite total foi de 180 s por série.

## Q05 · GIFT-Eval

O [inventário de configurações](gift-files.json) reconcilia a [lista oficial](https://github.com/SalesforceAIResearch/gift-eval/blob/ba660bb5c2a51e4a823b1fce8ac4b413224f4c55/scripts/dataset_configurations.csv), as [regras do leitor](https://github.com/SalesforceAIResearch/gift-eval/blob/ba660bb5c2a51e4a823b1fce8ac4b413224f4c55/src/gift_eval/data.py) e a [revisão dos dados de Salesforce](https://huggingface.co/datasets/Salesforce/GiftEval/tree/30841734ac5cfddbd0c3bad6d09d2b6b32becbb0). O cartão indica Apache 2.0. O programa local usa os objetos Arrow sem os redistribuir. Dos 97 casos, 38 excedem o horizonte e são multivariados, 29 excedem apenas o horizonte, cinco são apenas multivariados e 25 passam os dois critérios.

Os 25 ficheiros somam 204 110 056 bytes. Os SHA-256 publicados foram confirmados antes da leitura por PyArrow 26.0.1 num ambiente próprio. O [inventário das partições](gift-partitions.json) conta 138 025 séries e 206 318 origens, incluindo 5 547 com mais de 1 024 observações passadas. Cinco configurações M4 e duas de eletricidade têm potencial sobreposição com Q04 ou Q01. No M4 anual há 22 974 séries no GIFT-Eval contra 23 000 no arquivo Monash. As configurações relacionadas não contam como origens independentes.

### Primeira execução

O [adaptador](gift_single.py) fixou as seis configurações com uma só série antes de calcular os erros. O [relatório](results/q05-single.json) tem 83 origens, 501 execuções rastreadas e paridade de `rolling` nas 83 entre `analyze`, `ask` PT/EN e CLI. Nas origens com pelo menos seis ciclos e horizonte até um ciclo, testaram-se também `phase` e `phase_peak`. As previsões foram seladas antes de entregar os alvos ao avaliador. Origens posteriores podem incluir observações anteriores da mesma série segundo a divisão oficial. Os intervalos de previsão sucessivos não se sobrepõem.

| Configuração | Origens | Persistência | Repetição sazonal | rolling | local | phase | phase_peak |
|---|---:|---:|---:|---:|---:|---:|---:|
| Saugeen diária | 20 | 3,413 | 4,183 | 3,623 | 3,621 | — | — |
| Saugeen semanal | 20 | 1,991 | 1,935 | 1,689 | 1,737 | 1,490 | 1,634 |
| Saugeen mensal | 7 | 1,230 | 0,976 | 0,877 | 0,865 | 0,853 | 0,995 |
| US Births diária | 20 | 1,865 | 0,596 | 0,619 | 0,600 | — | — |
| US Births semanal | 14 | 1,563 | 1,442 | 1,381 | 1,243 | 1,178 | 1,033 |
| US Births mensal | 2 | 1,499 | 0,761 | 0,787 | 0,747 | 0,633 | 0,473 |

Valores em MASE, menor é melhor. Usou-se a escala de treino completo com atraso de um dia, uma semana ou 12 meses. A referência sazonal e o motor usaram ciclos de sete dias, 52 semanas ou 12 meses nas últimas 1 024 observações no máximo. Não houve históricos em falta, alvos ausentes ou escalas nulas. O ficheiro inclui o MAE por horizonte, a cobertura das bandas e a remoção de cada participante do método habitual. Essas remoções são ensaios do componente.

Na média simples das três frequências de cada domínio, `rolling` obteve 2,063 em Nature e 0,929 em Healthcare. O modo `local` obteve 2,074 e 0,863. O método `phase` melhorou as quatro comparações semanais e mensais face a `rolling`. Em Saugeen mensal o estimador individual de nível sazonal alcançou 0,829. Nos dados diários de US Births a repetição sazonal venceu os dois modos testados através do MCP. As seis configurações representam duas séries de base em três frequências, com apenas duas origens no caso mensal de US Births. A extrapolação para os dois domínios exige mais fontes. Não há classificação oficial nem promoção.

A execução usou um servidor stdio, com 60 segundos, 1 024 MiB, uma linha de execução e um passo por pedido. O limite total foi de 600 segundos por origem. O maior tempo observado por origem foi inferior a três segundos. A campanha coincidiu com outras provas locais, pelo que a latência é indicativa. Os ficheiros Arrow e a cache de investigação ficam em `artifacts/benchmarks/v1/Q05`. O inventário pode ser verificado com `benchmarks/gift_inventory.py` e `benchmarks/gift_partitions.py` no ambiente de leitura.

### Cobertura nas 18 configurações sem sobreposição conhecida

O [lote intermédio](results/q05-grouped.json) fixou as onze configurações com várias séries e até 10 000 origens. Produziu 5 193 previsões em 7 499 origens. Faltaram sete alvos e 52 escalas eram nulas. O [lote de meteorologia](results/q05-weather.json) produziu 3 518 previsões em 96 216 origens, com 58 alvos incompletos. Os [dois](gift_grouped.py) [adaptadores](gift_weather.py) selaram as previsões antes de entregar os alvos. Em conjunto houve 19 244 execuções rastreadas e 96 verificações de paridade, sem modelos nem geração. As medianas por caso com previsão foram 0,313 e 0,305 s, com p95 de 1,286 e 0,371 s.

Somando o primeiro lote, havia 103 798 origens. Em 95 004 faltava pelo menos um valor no histórico completo. Foram produzidas 8 794 previsões, 8 729 com alvo completo e 8 677 com MASE definido. O [resumo reprodutível](results/q05-summary.json) por domínio dá o mesmo peso às configurações pontuáveis. Inclui todos os modos disponíveis em todas as origens comparadas. O erro de cada configuração e a cobertura das bandas estão nos relatórios. Estes agregados não representam as origens omitidas.

| Domínio | Configurações com MASE | Origens com MASE / total | Persistência | rolling | local |
|---|---:|---:|---:|---:|---:|
| Energy | 2/2 | 411/411 | 1,313 | 1,182 | 1,206 |
| Healthcare | 5/5 | 1 033/1 069 | 10,562 | 9,484 | 8,900 |
| Nature | 5/5 | 3 522/96 803 | 2,081 | 1,826 | 1,867 |
| Sales | 3/4 | 2 975/4 779 | 1,183 | 0,982 | 0,997 |
| Transport | 2/2 | 736/736 | 1,701 | 0,961 | 0,958 |

Em Healthcare, a série diária de mortes por COVID pesa bastante na média. O MASE de `rolling` foi 43,870 e a tendência recente individual obteve 31,427. No conjunto hospitalar mensal, `phase` obteve 0,843 face a 0,766 de `rolling`. Nos dados diários de vendas hierárquicas faltavam observações nas 826 origens. Nos restaurantes só dez das 807 passaram o filtro. A comparação exige uma prova separada de tolerância a lacunas.

O [diagnóstico de desenvolvimento](results/gap-diagnostic.json) construiu 256 séries artificiais com ruído e quatro periodicidades. O motor conservou apenas a sequência final depois da última lacuna. Em 128 séries com mudança de nível, o MAE foi 2,330 com todo o histórico, 1,806 com seis ciclos finais e 1,906 com três. Em 128 séries sem salto foi 1,840, 1,790 e 1,923. Houve 780 resultados rastreados e 512 recusas por falta do último valor ou por haver apenas dois ciclos. Estes números não entram na classificação externa.

### Históricos com lacunas

O [ensaio de robustez](results/q05-gaps.json) tratou as 95 004 origens antes excluídas, sem repetir previsões. O [adaptador](gift_gaps.py) conserva no máximo 1 024 observações e exige três ciclos consecutivos no fim. O MASE usa apenas essa sequência como escala. A comparação é interna a esta prova.

| Fonte | Origens | Recusas | Sem alvo completo | Escala nula | MASE de rolling | Persistência | Sazonal |
|---|---:|---:|---:|---:|---:|---:|---:|
| Peças de automóvel | 165 | 165 | 0 | 0 | — | — | — |
| Vendas hierárquicas | 826 | 354 | 354 | 0 | 1,144 | 1,178 | 1,155 |
| KDD Cup 2018 | 518 | 60 | 67 | 0 | 1,283 | 1,475 | 1,595 |
| Restaurantes | 797 | 591 | 59 | 0 | 0,852 | 1,053 | 1,024 |
| Temperatura e chuva | 92 698 | 215 | 210 | 353 | 1,719 | 1,835 | 1,816 |

Houve 93 619 previsões, 92 929 com alvo completo e 92 576 com MASE. As bandas empíricas cobriram entre 82,29% e 86,96% dos valores nas quatro fontes pontuáveis. O erro médio de `rolling` foi menor em cada uma. A meteorologia domina a população e ainda falta estimar a incerteza por origem independente. Os 186 controlos em PT, EN e CLI coincidiram. Registaram-se 94 177 resultados rastreados, mediana de 0,156 s e p95 de 0,354 s por caso com previsão.

### Sobreposição confirmada

O [cruzamento](results/q05-overlap.json) comparou apenas os históricos e os identificadores originais. Os 370 clientes coincidiram com Q01 nas duas frequências. Todos os 99 560 históricos de M4 coincidiram com Q04 após conversão para a precisão de 32 bits da fonte, contando a multiplicidade. As 26 séries em falta são anuais. Dentro de M4 há também repetições de históricos mensais, trimestrais e anuais. As sete configurações restantes, com 102 520 origens, ficam separadas como replicações.

### Replicações de Q01 e Q04

Nas [sete configurações sobrepostas](results/q05-replication.json) houve 100 746 previsões em 102 520 origens. Faltava histórico completo em 1 696. Os [dois incidentes de execução](access-060.md#continuação-após-interrupção-em-q05-e-m05) excluíram outras 78 por incerteza sobre chamadas em curso, 57 mensais e 21 anuais. O MCP não repetiu previsões guardadas. Não houve modelos ou geração nas 100 746 previsões. Os 202 controlos PT, EN e CLI coincidiram. A mediana por análise foi de 0,167 s e o p95 de 0,352 s.

| Configuração | Com MASE / origens | Rolling | Persistência | Sazonal |
|---|---:|---:|---:|---:|
| Eletricidade diária | 790 / 1 850 | 1,783 | 1,933 | 1,878 |
| Eletricidade semanal | 474 / 1 110 | 2,000 | 2,085 | 1,810 |
| M4 diária | 4 227 / 4 227 | 3,745 | 3,278 | 4,128 |
| M4 mensal | 47 943 / 48 000 | 1,010 | 1,205 | 1,259 |
| M4 trimestral | 24 000 / 24 000 | 1,397 | 1,477 | 1,602 |
| M4 semanal | 359 / 359 | 2,501 | 2,777 | 9,578 |
| M4 anual | 22 953 / 22 974 | 3,938 | 3,966 | — |

Menor MASE é melhor. O modo habitual venceu todos os controlos disponíveis em cinco das sete configurações. A referência sazonal venceu na eletricidade semanal e a persistência venceu na M4 diária. A sobreposição impede contar estas medições como generalização independente. O registo converte o nome de domínio `Econ/Fin` em `Econ.Fin` para cumprir o formato dos identificadores.

## R02 · Entidades em cinco domínios

O [inventário](crossner-files.json) fixa as divisões públicas de [CrossNER, Zihan Liu e colaboradores](https://github.com/zliucr/CrossNER/tree/2e7ba2a7798c961e3f29fbc51252c5a8d40224bf/ner_data), sob licença MIT. Exclui CoNLL. As 700 frases de treino definem as etiquetas e o dicionário de cada domínio. O [adaptador](crossner.py) une tokens por um espaço e exige igualdade de classe e dos dois limites do intervalo. O dicionário procura a expressão mais longa alinhada com os tokens, distingue maiúsculas e resolve empates de classe por ordem alfabética entre as mais frequentes. O modelo usa os nomes expandidos e o limiar 0,5. A variante conjunta do avaliador dá prioridade ao dicionário e acrescenta os intervalos do modelo que não se sobrepõem.

| Domínio | Frases | F1 do dicionário | F1 do GLiNER | F1 conjunto |
|---|---:|---:|---:|---:|
| Inteligência artificial | 431 | 0,3440 | 0,5023 | 0,5708 |
| Literatura | 416 | 0,2284 | 0,6195 | 0,6381 |
| Música | 465 | 0,2275 | 0,7073 | 0,6933 |
| Política | 651 | 0,2587 | 0,6802 | 0,6417 |
| Ciência · 16 + 1 etiquetas | 543 | 0,2554 | 0,5807 | 0,6016 |
| Micro | 2 506 | 0,2576 | 0,6358 | 0,6361 |
| Média por domínio | 5 | 0,2628 | 0,6180 | 0,6291 |

Na [execução por stdio](results/r02-crossner.json), 28 chamadas a `analyze` processaram 192 lotes. Houve rasto em todas. O [ensaio](crossner_review.py) dividiu as 17 etiquetas de ciência em duas chamadas por grupo, com união dos resultados. A paridade de `ask` PT/EN e CLI foi verificada apenas no primeiro grupo de IA. Os textos são em inglês. Cada pedido teve até oito lotes, 180 s, 5 200 MiB e duas linhas de execução. O máximo por grupo foi 285,02 s para um limite de 1 200 s. Por pedido, a mediana foi 76,26 s e o p95 foi 98,54 s. O pico foi 2 977 912 KiB. O dicionário gastou 0,80 s no conjunto, excluindo preparação.

A [análise posterior de erros](results/r02-delta.json) recontou as previsões seladas. A união recuperou 807 entidades face ao modelo, perdeu 630, introduziu 1 206 falsos positivos e eliminou 842. Ambos falharam 4 861 referências. A precisão caiu de 65,84% para 64,59%. Seis frases de música e uma de ciência repetiam texto do treino. Sem essas frases o F1 micro passou de 0,63515 no modelo para 0,63495 na união. A vantagem é sensível à sobreposição. A fusão permanece no avaliador. A origem única e a paridade parcial limitam a qualificação.

## Consumidor independente de leitura offline

O [exemplo de cliente](../examples/offline_reading.py) quis levar o maior número de palavras possível em 48 KiB. Usou autorizações temporárias, contagem e otimização crítica. Nos [14 documentos do ensaio](results/reading-rehearsal.json), escolheu cinco com 7 175 palavras em 49 047 bytes. O motor verificou a seleção por programação dinâmica. O [avaliador](reading_review.py) enumerou os 16 384 subconjuntos e confirmou o ótimo. O acesso depois de revogar uma referência devolveu `invalid_reference`. O cliente teve de preservar o motivo da recusa durante o planeamento. O núcleo não contém regras desta aplicação. Os documentos são do projeto e a composição foi pedida pelo cliente. A prova de generalização autónoma da 1.0 continua reservada.

## D01 · Leitura documental por propriedade

A [primeira passagem](results/d01-read-page.json) leu 1 403 PDFs ingleses através de `read_page` com texto nativo e OCR em páginas sem camada de texto. O [registo de acesso e reprodução](access-060.md) identifica os dados, o avaliador original e as correções de preparação. O controlo nativo considera sem resposta as páginas que obrigaram a recorrer ao OCR. É uma ablação a partir do método registado em cada resposta. Os intervalos no ficheiro usam 2 000 reamostragens dos PDFs por família, com semente 20261218. Podem existir dependências entre documentos, pelo que são descritivos.

| Família | Controlos e propriedades | Acertos nativos | Acertos com recuperação | Acertos por tipo, excluindo o controlo básico |
|---|---:|---:|---:|---|
| Fórmulas em artigos | 3 449 | 522 | 522 | 0/2 927 fórmulas |
| Cabeçalhos e rodapés | 1 019 | 513 | 546 | 280/753 ausências esperadas |
| Texto pequeno | 504 | 252 | 337 | 275/442 presenças |
| Múltiplas colunas | 1 115 | 800 | 819 | 588/884 relações de ordem |
| Digitalizações antigas | 624 | 0 | 192 | 49/70 ausências, 16/177 relações de ordem, 40/279 presenças |
| Fórmulas antigas | 494 | 15 | 36 | 0/458 fórmulas |
| Tabelas | 1 208 | 175 | 188 | 1/1 020 relações de tabela |

O controlo básico pode passar mesmo quando todas as propriedades especializadas falham. A leitura simples não reconstitui matemática nem estrutura tabular de forma fiável. A recuperação por Tesseract obteve texto em 167 das 178 páginas sem resposta nativa. As outras 11 terminaram com `empty_document`, sem sucesso vazio. Os 1 392 resultados tiveram rasto. A mediana por pedido foi 0,354 s, p95 de 2,958 s e pico de 213 388 KiB. Os pedidos coincidiram com outras campanhas em CPU. As falhas não têm contagem confirmada de modelos.

Nos 15 documentos de controlo, houve igualdade entre CLI e MCP estruturado em todos. Cada idioma de `ask` coincidiu em 12. As três divergências de cada idioma ocorreram nas mesmas páginas rasterizadas. O pedido estruturado indicava inglês e `ask` usava o OCR bilingue. Esta passagem fica preservada. A experiência posterior com idioma de OCR explícito usa uma página sintética separada.

### OCR em todas as páginas

A [passagem exclusiva por Tesseract](results/d01-ocr.json) produziu 1 392 respostas com rasto e 11 erros explícitos de saída vazia. A mediana por pedido foi 3,036 s e o p95 foi 5,958 s. Os erros têm contagem de carregamentos desconhecida. Houve 2 522 acertos nas 8 413 verificações, incluindo controlos básicos, face a 2 640 na leitura adaptativa e 2 277 com texto nativo apenas.

A [comparação emparelhada](results/d01-ocr-delta.json) identifica 186 acertos recuperados e 304 perdidos com OCR exclusivo. Nas páginas com várias colunas recuperou 63 e perdeu 177. A diferença foi de −10,22 pontos percentuais, com intervalo descritivo de 95% de −13,87 a −6,45 por reamostragem de PDFs. Nas digitalizações antigas os dois caminhos coincidiram. O OCR exclusivo acertou uma de 1 020 relações de tabela e uma de 3 385 fórmulas. Mantém-se a preferência pela camada de texto disponível. A [análise](olm_delta.py) volta a pontuar as saídas seladas e exige a reprodução dos totais antes da comparação.

## D03 · Leitura antes da pesquisa

A [extração](results/d03-pages.json) percorreu 6 289 páginas de 133 PDFs distintos. A leitura nativa forneceu 4 867 páginas e o OCR outras 1 365. As 57 falhas por página sem conteúdo utilizável permanecem na avaliação. Não houve páginas truncadas. A mediana por página foi 0,403 s e o percentil 95 foi 2,031 s. O texto coincidiu com o pedido estruturado em 13 das 14 verificações para cada idioma. A linguagem de OCR foi inferida nas perguntas. A pesquisa sobre as 1 091 perguntas é uma prova separada. A contagem de páginas com conteúdo mede disponibilidade de texto e deixa por verificar a exatidão desse texto.

### D03 · Localização de evidência

A [pesquisa](results/d03-rank.json) cobriu as 1 091 perguntas sem indicar o documento de origem aos especialistas. Das 845 com referência, 487 indicam uma página e 358 indicam várias. As outras 246 exigem recusa. A precisão exata exige acertar todo o conjunto de páginas. O F1 médio inclui as recusas nas perguntas com referência. A localização combina a leitura e a reordenação pelo MCP com a seleção de excertos e a decisão pelo avaliador.

| Estratégia | F1 nas 845 | Exatas / aceites | Respostas indevidas nas 246 |
|---|---:|---:|---:|
| BM25 na página completa | 0,315 | 189 / 1 091 | 246 |
| mMARCO nos excertos | 0,282 | 170 / 1 090 | 246 |
| Pesquisa cooperativa | 0,274 | 164 / 1 083 | 246 |
| Exigir concordância no primeiro lugar | 0,205 | 134 / 496 | 112 |
| Concordância e até três páginas | 0,195 | 77 / 496 | 112 |

A última estratégia recuperou 14 conjuntos exatos e perdeu 126 face ao BM25. Evitou 134 respostas indevidas. O F1 caiu 0,120 com intervalo de 95% de −0,153 a −0,089 em 2 000 reamostragens dos 133 documentos. Mesmo a maior precisão exata entre as estratégias com respostas foi só 27,0% com cobertura de 45,5%. Manter revisão humana.

A [análise posterior de perdas](results/d03-losses.json) reconcilia as 1 586 referências. Há 12 fora dos limites em nove perguntas, 19 adicionais sem texto útil, 869 legíveis que ficaram fora da lista dos 16 candidatos e 686 nessa lista. As 16 páginas incluíam alguma evidência em 509 perguntas e toda a evidência em 420. Um filtro perfeito restrito a estes candidatos atingiria no máximo F1 de 0,561, ou 0,559 limitado a três páginas. Este limite usa as referências e serve só para localizar perdas. É prioritário testar a seleção inicial numa origem nova.

Os dois percursos MCP concluíram 1 091 chamadas cada. O cooperativo acrescentou MiniLM em 812 e dispensou-o em 279 por consenso. Os 11 controlos do reordenador coincidiram em PT, EN e CLI. A duração combinada por pergunta com preparação e leitura amortizadas teve mediana de 19,45 s e p95 de 25,06 s. A soma de tempos de análise foi 6 341 s para mMARCO e 10 149 s para o cooperativo, com três processos em paralelo.

## C02 · Reconciliação de pagamentos sintéticos

O [ensaio de desenvolvimento](results/c02-dev.json) cobre os dez problemas públicos. O MCP efetuou dez agregações distintas, incluindo três leituras sobre as 138 236 linhas da tabela original. As contagens e somas coincidiram com um segundo cálculo por dicionários. As dez consultas concordaram entre pedido estruturado, português, inglês e CLI. Houve zero modelos e zero geração. O consumidor traduziu as perguntas, projetou as restantes tabelas, aplicou as regras e calculou as respostas. O resultado avalia essa composição.

| Grupo | Avaliador público | Comparação estrita |
|---|---:|---:|
| Fácil | 3/3 | 3/3 |
| Difícil | 6/7 | 5/7 |

O desvio na tarefa 1871 foi de 0,00000000000017 EUR. O avaliador admite a diferença e a comparação a 14 casas decimais regista uma divergência. Na tarefa 2697 a opção proposta deixou 64 dos 94 pagamentos sem tarifa aplicável. O código da opção e o valor divergiram da referência. Não há base para aceitar uma decisão com esse grau de cobertura. A hipótese de soma de todas as tarifas aplicáveis e a definição da população do cenário permanecem sob revisão. As respostas originais continuam seladas.

A primeira execução perdeu a serialização ao ordenar chaves de tipos diferentes, antes da pontuação. Foram reservados 50 s para essa falha. A execução com a escrita corrigida demorou 41,57 s, dentro do teto conjunto de 1 200 s. O recibo original identificou o processo de lançamento. O [registo complementar](results/c02-runtime.json) reconstitui a impressão digital do servidor sem pesos a partir da cópia imutável do código. A correção posterior de cobertura tem testes próprios. Não se voltou a pontuar o desenvolvimento.

## M01 · Fala em português europeu

A [prova FalAR](results/m01-falar.json) cobriu 223 excertos em seis grupos independentes segundo o [inventário](falar-inputs.json), num total de 85 minutos. A transcrição isolada e a transcrição com pesquisa literal obtiveram o mesmo WER de 30,23%. Em 11 770 palavras de referência houve 1 882 substituições, 609 omissões e 1 067 inserções. O intervalo descritivo de 95% por grupos foi de 26,04% a 36,22%. As 446 execuções principais devolveram conteúdo com rasto. Houve paridade nas 23 verificações de cada interface, sem erros estruturais de tempo. Mediana e p95 foram 7,81 e 13,54 s na transcrição e 7,77 e 13,69 s na composição, com carga concorrente.

Para a palavra «não», a contagem por excerto recuperou 73 de 76 ocorrências e acrescentou 12, ou 8,47 falsos positivos por hora. Faltam rótulos temporais por palavra. O alinhamento encontrou erros em 6 de 108 negações, 230 de 448 termos do léxico numérico e 301 de 1 031 palavras com inicial maiúscula no interior da frase. O léxico inclui artigos ambíguos e a capitalização é um indicador imperfeito de nomes. Convém confirmar números e negações no áudio antes de agir.

## M02 · Deteção de objetos

A [prova adaptada](results/m02-detect.json) incluiu as 5 000 imagens COCO 2017 de validação e as 80 classes. Com pontuação e IoU de pelo menos 0,5 e correspondência única por classe, o YOLOS teve 21 205 acertos, 43 180 falsos positivos e 15 576 omissões. A precisão foi 32,93%, a cobertura dos objetos 57,65% e o F1 micro 0,4192 (intervalo de 95% de 0,4132 a 0,4254 por imagem). O F1 foi 0,278 para objetos pequenos, 0,460 para médios e 0,575 para grandes. A avaliação usa uma caixa por anotação de multidão e difere da AP oficial.

Houve 4 945 sucessos com rasto, 53 recusas por resultado vazio e dois erros do adaptador sem previsão recuperável. Estas 55 imagens entram com zero caixas e número desconhecido de carregamentos. Os 50 controlos coincidiram em PT, EN e CLI. Nas 4 998 observações com tempos disponíveis, a mediana foi de 2,13 s e o p95 de 3,28 s.

No [diagnóstico posterior](results/m02-errors.json), 6 955 falsos positivos repetiam um alvo já atribuído, 1 640 coincidiam espacialmente com outra classe, 23 030 tinham alguma interseção com a mesma classe abaixo do limiar e 11 555 ficaram nas restantes situações. A supressão de caixas da mesma classe com IoU de pelo menos 0,5 entre previsões, começando pela maior pontuação, retirou 11 294 falsos positivos e perdeu 587 acertos. O F1 resultante foi 0,4618 e a cobertura dos objetos baixou para 56,06%. O ensaio reutiliza as respostas seladas. Confirmar esta troca noutra fonte antes de alterar o detetor.

## C03 · Contexto em previsões

A [passagem original](results/c03-context.json) abrangeu as 1 791 janelas diárias elegíveis de 10 000 linhas. Houve 111 recusas por histórico insuficiente e 1 680 previsões em cada condição. O cenário neutro reproduziu a previsão histórica. Contaram-se 6 771 resultados rastreados, incluindo 17 controlos PT, EN e CLI. Não houve modelos nem geração.

**Duas condições inválidas.** Tratei os níveis normalizados da pista como valores absolutos. O erro afeta o intervalo fornecido e o intervalo contraditório derivado dele. Ambos ficam excluídos da comparação e do registo de experiências. A [auditoria de unidades](results/c03-units.json) recuperou os extremos observados em 1 791 de 1 791 janelas com a conversão publicada, contra 12 sem conversão. Verificou apenas a representação dos dados. Mantive as previsões originais seladas. Falta medir o efeito das pistas numa população nova.

Em [16 controlos sintéticos](results/scenario-controls.json) separados, com escalas positivas e negativas, lacuna e valores fora de 0–100%, a projeção coincidiu com o cálculo independente e manteve a previsão de base. Os limites alteraram 12 previsões. Os quatro intervalos de largura zero coincidiram com a transformação de controlo. Houve 112 resultados com rasto e 16 controlos de paridade.

## Semelhança em português europeu

O [ensaio complementar](results/extra-glue-pt.json) usou a [tradução automática do STS-B publicada pelo PORTULAN](https://huggingface.co/datasets/PORTULAN/extraglue/tree/d3d7ee103cc4961d735ad0e4b403b5718498fd43). Os dois servidores tinham os mesmos limites por pedido e um único codificador disponível em cada armazenamento. O avaliador calculou os cossenos dentro de cada espaço. Para combinar métodos, calculou a média dos percentis de cada método no lote de validação completo. Esta normalização depende da população. A prova mede uma estratégia em lote e não permite inferir a precisão de uma resposta isolada.

| Método | Pearson em 1 500 pares | Spearman em 1 500 | Pearson em 1 270 sem sobreposição | Spearman em 1 270 |
|---|---:|---:|---:|---:|
| Jaccard | 0,6379 | 0,6454 | 0,6747 | 0,6868 |
| E5 | 0,8289 | 0,8310 | 0,8219 | 0,8214 |
| MiniLM | 0,8436 | 0,8472 | 0,8363 | 0,8366 |
| E5 e MiniLM | 0,8662 | 0,8639 | 0,8565 | 0,8530 |
| Ambos e Jaccard | 0,8345 | 0,8335 | 0,8307 | 0,8296 |

A remoção de grupos ligados por frases comuns à partição de treino excluiu 230 pares. Nos restantes 1 258 grupos, acrescentar o MiniLM ao E5 melhorou Pearson em 0,0347 (intervalo de 95% de 0,0269 a 0,0433). Acrescentar o E5 ao MiniLM melhorou 0,0202 (0,0122 a 0,0290). Os intervalos usam 2 000 reamostragens emparelhadas de grupos, com pontuações fixas. Os controlos individuais usam cosseno em bruto, pelo que a diferença inclui o efeito da transformação em percentis. Acrescentar Jaccard prejudicou o par.

Os 188 lotes por modelo passaram por MCP. Houve igualdade com as duas instruções PT e EN e a CLI em oito lotes por modelo. Só em chamadas estruturadas, E5 consumiu 668,7 s (p50 de 3,48 s e p95 de 4,38 s) e MiniLM 826,3 s (4,26 s e 5,53 s). A fusão reutilizou os dois conjuntos de respostas, num total de 1 495,0 s de chamadas, antes da avaliação. Estes tempos refletem concorrência de outros processos. A fusão requer duas chamadas e não foi medida como operação única sob o limite de um passo. O ensaio de desenvolvimento fica separado do ASSIN e da seleção automática. Os dados traduzidos e a possível exposição no pré-treino limitam a generalização. O E5 mantém-se por defeito.

### Quanto do ganho vem do segundo codificador

O [controlo posterior por escala](results/extra-glue-controls.json) reutilizou os cossenos selados. Nos 1 270 pares sem sobreposição, a média simples de cossenos obteve Pearson de 0,8467. O ganho sobre o MiniLM na mesma escala foi 0,0104 (intervalo de 95% de 0,0085 a 0,0125). Sobre o E5 foi 0,0248 (0,0112 a 0,0383). Este método permite comparar cada par isoladamente.

Recalculando os percentis apenas dentro destes 1 270 pares, a média obteve 0,8563, o MiniLM 0,8403 e o E5 0,8241. O ganho sobre o melhor individual foi 0,0159 (0,0085 a 0,0237). O valor difere ligeiramente de 0,8565 porque o ensaio inicial calculou percentis na validação inteira antes de selecionar o subconjunto. A [análise](pt_ablation.py) confirma que o ganho nesta amostra persiste quando a escala é igual. Trata-se de uma análise posterior sobre as mesmas previsões. A replicação independente continua em falta.

### Transferência para pesquisa de passagens

A [repetição com o motor atualizado](results/dual-diagnostic.json) manteve os oito exemplos bilingues de desenvolvimento e os mesmos limites por pedido de três passos, 60 s, 3 500 MiB e duas linhas de execução. O modo `dual_cosine` usa a média simples das duas semelhanças com o mesmo papel de codificação para a pergunta e para os textos. As respostas coincidiram entre o pedido estruturado, as instruções PT e EN e a CLI em dois controlos, um por idioma.

| Método | Primeiro lugar correto | Carregamentos | Soma dos tempos de análise |
|---|---:|---:|---:|
| mMARCO habitual | 8/8 | 8 | 33,88 s |
| Pesquisa cooperativa condicional | 4/8 | 14 | 55,77 s |
| Média dos cossenos | 4/8 | 16 | 63,55 s |

O primeiro lugar de cada codificador na execução conjunta foi correto três vezes para E5 e quatro para MiniLM. A média seguiu o MiniLM nas oito escolhas. Em três casos os dois codificadores concordaram na resposta errada. Estes exemplos já eram conhecidos e os tempos variam com a concorrência. A melhoria de correlação entre frases no extraGLUE não justifica alterar a pesquisa habitual de passagens.

## R04 · Pesquisa de código

O [DLTrans](results/r04-dl.json) cobre as 180 consultas de teste contra os 816 candidatos. Só se usou texto estático. O avaliador calculou BM25, o índice denso e a fusão por posição. O MCP produziu vetores com Jina e reordenou os 16 primeiros candidatos da fusão com mMARCO. Os limites de tempo, memória e passos por chamada foram iguais. O custo de cada percurso depende de quantos especialistas invoca.

| Método | nDCG@10 | Posição recíproca média | ID correto nos dez primeiros | Mesmo texto nos dez primeiros |
|---|---:|---:|---:|---:|
| BM25 | 0,351 | 0,219 | 152 | 170 |
| Jina | 0,290 | 0,187 | 128 | 142 |
| Fusão por posição | 0,331 | 0,212 | 142 | 160 |
| mMARCO após fusão | 0,330 | 0,238 | 128 | 152 |
| Fusão com mMARCO | 0,336 | 0,233 | 135 | 154 |

Face a Jina, a fusão recuperou 16 identificadores e perdeu dois. Face a BM25 recuperou sete e perdeu 17. A diferença de nDCG@10 face a BM25 ficou em −0,021 com intervalo de 95% de −0,039 a −0,002 por texto de consulta. O ganho de 0,005 ao acrescentar mMARCO à fusão ficou entre −0,025 e 0,034. Não há evidência para substituir a referência lexical.

A preparação durou 1 092 s, incluindo os controlos. A análise dos vetores exigiu 84 lotes do corpus e 23 das perguntas. As 180 chamadas de reordenação demoraram 1 417 s no total, com p50 de 7,38 s e p95 de 10,89 s. Os 13 lotes ou consultas de controlo coincidiram em PT, EN e CLI. A preparação do reordenador encurtou 2 576 entradas entre perguntas e candidatos.

A [análise das duplicações](results/r04-aliases.json) mostra 266 textos distintos no corpus e 50 nas consultas. Todos os alvos têm duplicados. Cada grupo de consultas idênticas exige vários identificadores e 27 grupos exigem vários textos distintos. Com uma lista fixa por texto de consulta, mesmo a melhor ordenação com conhecimento dos alvos atingiria no máximo 0,646 de nDCG@10. Todos os métodos devolveram os mesmos dez primeiros candidatos dentro de cada grupo. Permutando uniformemente os identificadores de textos idênticos nas suas posições, o valor esperado de BM25 é 0,347 e o da última fusão é 0,338. Esta análise preserva as classificações originais.

### Transferência entre Python e C++

Na [segunda tarefa](results/r04-contest.json), as 221 consultas em Python e os 1 008 candidatos em C++ tinham textos distintos. O motor, os pesos e os limites por pedido coincidem com DLTrans. Os 119 lotes de vetores e as 221 reordenações produziram resultados com rasto. Os 15 controlos PT, EN e CLI coincidiram. A preparação demorou 754 s. As 221 análises do reordenador consumiram mais 1 254 s, p50 de 5,96 s e p95 de 6,51 s. As entradas foram encurtadas em 3 352 ocasiões.

| Método | nDCG@10 | Posição recíproca média | ID correto nos dez primeiros |
|---|---:|---:|---:|
| BM25 | 0,618 | 0,593 | 159 |
| Jina | 0,775 | 0,740 | 198 |
| Fusão por posição | 0,759 | 0,728 | 193 |
| mMARCO após fusão | 0,450 | 0,388 | 157 |
| Fusão com mMARCO | 0,636 | 0,569 | 192 |

Jina recuperou 46 consultas e perdeu sete face a BM25. O ganho de nDCG@10 foi 0,157 com intervalo de 95% de 0,100 a 0,211. A fusão por posição ganhou dez e perdeu 15 face a Jina. A diferença de nDCG@10 de −0,015 é inconclusiva (−0,056 a 0,026). Acrescentar mMARCO à fusão baixou a métrica em 0,123 (intervalo de −0,162 a −0,087). O ganho de BM25 em DLTrans e o de Jina em Contest apontam para a necessidade de qualificação por tarefa. As duas tarefas pertencem ao CodeTransOcean e cobrem apenas duas das dez origens previstas. Não há classificação global do CoIR.

### Q07 · Seleção com verificação independente via stdio

Na [repetição das 4 752 instâncias restantes](results/q07-stdio.json) de KPLIB, o consumidor pediu risco normal e a política local impôs risco crítico. Nas 48 famílias de instâncias houve 99 decisões por grupo, todas aceites. A programação dinâmica confirmou o ótimo do CP-SAT nas 4 752. O avaliador reconstruiu o valor e a viabilidade, verificou a ligação entre as duas evidências e exigiu zero modelos carregados e zero geração. O controlo guloso atingiu o ótimo em 1 038 instâncias (21,84%). A cobertura e a precisão observadas foram ambas 100% no lote.

A latência de `analyze` foi 0,783 s na mediana e 1,388 s no percentil 95. O maior caso completo demorou 6,88 s dos 240 s previstos. No primeiro caso de cada grupo, os dois pedidos em linguagem natural e a CLI coincidiram com o resultado estruturado em 48 de 48 comparações por via. A primeira [avaliação por componentes](results/q07-selection.json) já incluía estas entradas. A prova amplia a cobertura de transporte e de verificação. O protocolo exclui 15 600 instâncias com mais de 100 artigos e outras 400 fora do intervalo numérico e falta outra origem para avaliar generalização.

O [controlo gerado](results/q07-controls.json) usou 48 mochilas com 5 a 12 artigos, incluindo pesos nulos, empates, capacidade nula e limites de um milhão. A enumeração exaustiva dos subconjuntos confirmou os 48 ótimos. Os [testes do verificador](../tests/test_certificates.py) também cobrem propostas contraditórias e a invariância perante restrições redundantes.

Na extensão a restrições lineares inteiras, o MCP verificou 24 soluções por substituição e 24 impossibilidades por limites incompatíveis. Em quatro casos com contradição entre três restrições, absteve-se. A precisão nas decisões aceites foi 48/48 e a cobertura 48/52. Com apenas um passo disponível, os 100 pedidos dos dois grupos produziram abstenção antes de chamar o proponente. Houve paridade nos 12 controlos por via em português, inglês e CLI. Estes casos gerados são ensaios de robustez e ficam separados das medições externas.

### Q03 · Transferência entre três origens univariadas

O [ensaio de transferência](results/q03-transfer.json) concluiu 84 de 85 séries, 2 362 janelas e 2 362 255 de 2 405 321 observações. A interrupção após as primeiras 73 séries deixou 26 chamadas em curso ou sem resultado conservado na série seguinte. As 43 066 observações desse caso de avaliação Exathlon ficam fora da pontuação. A [retoma](tsb_resume.py) manteve os hashes das 73 saídas iniciais e prosseguiu sem repetir a série interrompida. Em seis caudas de SMD abaixo das 32 observações mínimas, o método temporal recusou 144 observações. O avaliador manteve pontuação neutra nesses pontos.

| Origem em avaliação | Séries medidas / elegíveis | Isolation Forest | Temporal | Referência robusta | Acordo |
|---|---:|---:|---:|---:|---:|
| TODS | 13/13 | 0,5304 | 0,8143 | 0,4914 | 0,7994 |
| SMD | 33/33 | 0,0872 | 0,2549 | 0,3480 | 0,1840 |
| Exathlon | 29/30 | 0,1575 | 0,1398 | 0,1741 | 0,1538 |

A tabela apresenta VUS-PR macro por série. As nove séries de desenvolvimento estão separadas no relatório. As séries de uma mesma origem podem partilhar sensores, pelo que a contagem de séries não demonstra independência.

Em TODS o temporal melhorou a área nas 13 séries, reduziu os intervalos de alerta de 5 093 para 1 281 e localizou 1 004 de 1 210 eventos, contra 1 159 do Isolation Forest. Em SMD ambos localizaram 77 de 82 eventos. A referência robusta localizou 68. Em Exathlon os dois especialistas e o acordo localizaram os 90 eventos medidos. O acordo reduziu os intervalos assinalados de 124 565 para 76 279, mas apenas 11 615 destes coincidiram com eventos. O método mais adequado depende do custo de omissão e de falso alarme.

Nas séries completas, o custo acumulado de `analyze` foi 5 297 s no Isolation Forest e 1 175 s no temporal. A primeira janela de cada série teve resultados coincidentes nas três vias de controlo para ambos os métodos. A combinação é calculada no avaliador. Nenhuma variante venceu em todas as origens.

### M05 · Recuperar intervenções em transcrições fornecidas

As [847 perguntas específicas](results/m05-rank.json) abrangem 137 reuniões e 140 participantes, sem participantes comuns entre as três divisões. Cada reunião foi dividida em blocos consecutivos de oito intervenções. A pesquisa inicial usou o texto fornecido. O avaliador recortou 9 390 das 13 516 passagens apresentadas à reordenação. O consenso exige o mesmo primeiro bloco na reordenação individual e na cooperativa e mantém a interseção dos três primeiros blocos.

| F1 macro por pergunta | Treino, 593 | Validação, 125 | Teste, 129 |
|---|---:|---:|---:|
| BM25, três blocos | 0,1736 | 0,1125 | 0,1619 |
| Consenso, até três blocos | 0,0862 | 0,0907 | 0,0861 |
| BM25, um bloco | 0,1177 | 0,0538 | 0,0949 |
| mMARCO, um bloco | 0,1131 | 0,0923 | 0,1084 |
| Cooperação, um bloco | 0,1132 | 0,0843 | 0,0927 |

Nas 129 perguntas de teste, o consenso melhorou 18, piorou 68 e empatou 43 face ao BM25 com três blocos. A diferença média foi −0,0758, com intervalo de 95% de −0,1044 a −0,0493, reamostrando os cinco grupos ligados por participantes. O consenso assinalou 916 intervenções contra 3 084. Intersetou 44 de 162 intervalos relevantes e cobriu três por inteiro. A referência intersetou 98 e cobriu cinco. A regra de concordância perde demasiada cobertura nesta tarefa. A utilização de um só bloco altera o resultado da comparação e o orçamento de resposta.

Houve 846 medições conjuntas com mediana de 11,21 s e percentil 95 de 20,61 s. Uma pergunta interrompida ficou sem previsão nos métodos do MCP e permanece na pontuação. Os nove controlos por via em português, inglês e CLI coincidiram. O ensaio mede localização sobre transcrições fornecidas. A substituição por áudio é avaliada separadamente.

### D01 · Estrutura de documentos

A [extração estruturada](results/d01-analyze-document.json) produziu 1 359 respostas rastreáveis em 1 403 páginas. As 44 falhas incluem 40 documentos vazios, dois prazos excedidos, uma falha de inferência e uma recusa por recursos. A latência mediana foi 17,31 s e o percentil 95 foi 33,90 s. O tempo de parede foi 13 592 s e o acumulado dos pedidos 26 790 s. Esta passagem não repetiu o controlo bilingue de leitura simples.

A [comparação por verificação](results/d01-structure-delta.json) reproduziu as mesmas 8 413 verificações da leitura simples. A extração estruturada acertou 3 672 contra 2 640, com 1 226 recuperações, 194 perdas, 2 446 acertos comuns e 4 547 falhas comuns. Estes totais contam propriedades e controlos básicos. A distribuição das páginas e o número de propriedades por página variam entre grupos.

| Grupo | Recuperações | Perdas | Saldo |
|---|---:|---:|---:|
| Tabelas | 663 | 7 | +656 |
| Cabeçalhos e rodapés | 403 | 26 | +377 |
| Texto longo ou pequeno | 33 | 27 | +6 |
| Várias colunas | 92 | 91 | +1 |
| Digitalizações antigas | 35 | 39 | −4 |
| Matemática em digitalizações | 0 | 4 | −4 |
| Matemática arXiv | 0 | 0 | 0 |

A estrutura recuperou 662 de 1 020 relações de tabela, contra uma com leitura simples. Em páginas com várias colunas o saldo de um acerto esconde 183 alterações. As 3 385 verificações de fórmulas falharam todas na variante estruturada. A melhoria concentra-se em tabelas e exclusão de cabeçalhos. Falta confirmar a transferência para documentos independentes e medir o custo de uma escolha automática.

### R04 · CoSQA

Na [prova estática de CoSQA](results/r04-cosqa.json), as 500 consultas usaram o corpus completo de 20 604 documentos. Houve 500 reordenações via MCP e 20 verificações de paridade por via, sem falhas. Foram encurtadas 57 entradas. O custo acumulado de `analyze` foi 1 784,26 s, com mediana de 3,52 s e percentil 95 de 4,73 s.

| Ordem | nDCG@10 | Posição recíproca média | Acertos nos dez primeiros |
|---|---:|---:|---:|
| BM25 | 0,1953 | 0,1639 | 169 |
| mMARCO sobre 16 candidatos | 0,1963 | 0,1679 | 166 |
| Fusão por posições | 0,2027 | 0,1729 | 170 |

A [reconciliação](results/r04-cosqa-losses.json) identifica a principal perda. Em 306 consultas o alvo ficou fora dos 16 candidatos. A reordenação individual recuperou 14 acertos e perdeu 17. A fusão recuperou oito e perdeu sete. A diferença em nDCG@10 da fusão face ao BM25 foi +0,0074, com intervalo de −0,0019 a +0,0178 por texto da consulta. O ganho é inconclusivo. O reordenador não consegue recuperar candidatos ausentes.

### R04 · Pesquisa lexical nas restantes oito tarefas

A [referência BM25](results/r04-lexical.json) cobriu as 161 815 consultas das 18 configurações restantes, com 2 387 299 documentos. Todas as relações de teste corresponderam a consultas e todos os vetores de pontuações reproduziram o hash antes da medição da posição recíproca. O custo acumulado de preparação foi de 151 s e o cálculo das listas e hashes demorou 1 767 s. A repetição para pontuar não entra nestes dois tempos. A pesquisa é uma medição do componente local, sem carregamento de pesos nem chamada ao servidor.

| Tarefa | Consultas | nDCG@10 | Posição recíproca média | Acertos nos 16 primeiros |
|---|---:|---:|---:|---:|
| CodeSearchNet | 52 561 | 0,4716 | 0,4462 | 34 407 |
| CodeSearchNet-ccr | 52 561 | 0,5702 | 0,5341 | 37 416 |
| apps | 3 765 | 0,0071 | 0,0086 | 57 |
| codefeedback-mt | 13 277 | 0,6034 | 0,5796 | 9 628 |
| codefeedback-st | 31 306 | 0,6809 | 0,6452 | 25 871 |
| cosqa | 500 | 0,1953 | 0,1639 | 194 |
| stackoverflow-qa | 1 994 | 0,6194 | 0,5981 | 1 452 |
| synthetic-text2sql | 5 851 | 0,4460 | 0,3877 | 4 088 |

Em cada variante CodeSearchNet a média atribui peso igual a cada uma das seis linguagens. As contagens são somas. Os valores por linguagem estão no relatório. As consultas de Ruby, por exemplo, são 1 261 por variante. Os números das duas tarefas anteriores, DLTrans e Contest, continuam separados.

Em 48 702 consultas o alvo não chegou à lista dos 16 candidatos. A fração de acertos em APPS foi particularmente baixa, com 57 alvos nos primeiros 16 em 3 765 consultas. Não foram executados os programas. A pesquisa por texto não verifica equivalência de comportamento.

A [auditoria de sobreposição textual](results/r04-overlap.json) procurou a sequência integral das palavras de cada pergunta num documento relevante, ignorando pontuação, maiúsculas e sublinhados. Só encontrou 56 consultas, todas em CodeFeedback-ST. A elevada pontuação de Python em CodeSearchNet não se explica por cópia integral nessa normalização. O ensaio não mede repetição parcial nem contaminação de treino. Em CoSQA, 426 de 500 consultas apontam para texto repetido no corpus. Em Synthetic Text2SQL são 5 517 de 5 851. A avaliação conserva os identificadores originais. A equivalência textual não substitui a referência anotada.

#### APPS · Localização da perda

O [diagnóstico de APPS](results/r04-apps-losses.json) reconstruiu os 3 765 vetores de pontuações e conferiu cada hash e cada lista de 16. A posição mediana da solução anotada foi 1 333 em 8 765 documentos. Das 3 708 perdas, nenhuma foi um empate no limite, 207 tinham a solução entre as posições 17 e 100 e 2 162 ficaram além da posição 1 000. Apenas três soluções não partilhavam qualquer termo com a pergunta.

Uma palavra alfabética de pelo menos duas letras presente em até 1% dos documentos ocorria tanto na pergunta como na solução em 54 dos 57 acertos e em 810 das 3 708 perdas. É uma associação descritiva. Alargar a lista para 100 manteria 3 501 soluções fora do alcance da reordenação. A próxima comparação deve medir a recuperação inicial por outra representação numa população nova.

### Q03 · Canais de telemetria

A [comparação adicional](results/q03-channels.json) abrangeu 37 séries, das quais 36 com vários canais, 3 756 083 observações e 3 690 janelas. Os canais variaram de um a 31. Para respeitar o limite de magnitude, o adaptador dividiu 6 196 combinações de janela e canal por uma potência de dois. Não faltaram previsões. Na primeira janela de cada série os dois métodos do MCP coincidiram com os controlos em português, inglês e CLI. O maior tempo por série foi 1 091 s num orçamento de 3 600 s.

| Avaliação por origem | Séries | Isolation Forest | Temporal | Referência robusta | Acordo |
|---|---:|---:|---:|---:|---:|
| Genesis | 1 | 0,0093 | 0,0165 | 0,1038 | 0,0134 |
| PSM | 1 | 0,1353 | 0,1339 | 0,1276 | 0,1401 |
| GECCO | 1 | 0,1883 | 0,0473 | 0,0422 | 0,1830 |
| CATSv2 multivariado | 5 | 0,0339 | 0,0373 | 0,0352 | 0,0370 |
| CATSv2 univariado | 1 | 0,0459 | 0,0707 | 0,0733 | 0,0591 |
| Exathlon multivariado | 25 | 0,1733 | 0,1766 | 0,3350 | 0,1781 |

São médias de VUS-PR por série. As três séries de desenvolvimento estão separadas no relatório. Em PSM o acordo melhorou a área e reduziu os intervalos de alerta para 9 072. Localizou 59 de 72 eventos. O temporal localizou 67, com 28 501 intervalos. Em Exathlon os quatro métodos intersetaram todos os 106 eventos anotados. A referência robusta gerou 173 887 intervalos de alerta e apenas 11 590 com sobreposição. Estes resultados não justificam ligar o acordo a todas as séries. Variantes da mesma origem podem partilhar dados.

### Q03 · Movimento e replicação

O [ensaio adicional](results/q03-motion.json) pontuou 59 séries, com 700 142 observações em 705 blocos. A primeira janela das 59 séries teve paridade PT, EN e CLI para os dois detetores. As sete séries de desenvolvimento estão separadas no relatório.

| Avaliação | Séries | Isolation Forest | Temporal | Referência robusta | Acordo |
|---|---:|---:|---:|---:|---:|
| OPPORTUNITY | 27 | 0,0719 | 0,0900 | 0,1660 | 0,0741 |
| Daphnet com um canal | 1 | 0,0687 | 0,0532 | 0,0771 | 0,0578 |
| Daphnet com nove canais | 1 | 0,0613 | 0,0401 | 0,0661 | 0,0598 |
| NAB em replicação | 23 | 0,1513 | 0,1600 | 0,1704 | 0,1553 |

Em VUS-PR macro a referência robusta venceu em todas estas divisões. Em OPPORTUNITY, Isolation Forest detetou os 39 eventos com 25 327 intervalos de alerta. A referência robusta detetou 33 com 4 061. O acordo e o detetor temporal encontraram 34 cada, com 6 157 e 7 858 intervalos respetivamente. A concordância pode ajudar a conter o volume de alertas. O seu custo em eventos perdidos depende da alternativa. Daphnet mantém as duas representações separadas e as 28 séries NAB, incluindo desenvolvimento, contam como replicação no registo.

Com MGAB, transferência univariada e canais, o balanço parcial é de 189 séries pontuadas em 190 adquiridas das 1 070 inventariadas. Uma série foi interrompida. Estes totais contam representações, incluindo sinais relacionados. As comparações são retrospetivas e não estimam o atraso de um serviço em tempo real.

### Alinhamento PT/EN · Prova complementar

A [comparação original](results/bitext.json) mede ligações exatas entre duas fontes apresentadas ao MCP. São sugestões de correspondência, sem verificação independente. A precisão tem como denominador as ligações devolvidas. A cobertura inclui todas as frases de partida, mesmo quando se retira a tradução. O F1 usa o número de ligações possíveis na pista. As duas origens não partilham frases idênticas na mesma língua. As duas pistas de cada origem partilham frases e os resultados não demonstram generalização para português europeu.

| Origem e condição | Método | Certas / sugeridas | Cobertura | F1 | Tempo de análise |
|---|---|---:|---:|---:|---:|
| Tatoeba, 1 000 pares | E5 | 911 / 930 | 93,0% | 0,9440 | 80,0 s |
| | MiniLM | 819 / 832 | 83,2% | 0,8941 | 70,6 s |
| | Média | 821 / 832 | 83,2% | 0,8963 | 151,3 s |
| | Acordo | 686 / 686 | 68,6% | 0,8138 | 152,2 s |
| Tatoeba, 200 traduções retiradas | E5 | 729 / 749 | 74,9% | 0,9413 | 77,4 s |
| | MiniLM | 653 / 670 | 67,0% | 0,8884 | 68,3 s |
| | Média | 655 / 670 | 67,0% | 0,8912 | 145,3 s |
| | Acordo | 554 / 554 | 55,4% | 0,8183 | 141,9 s |
| FLORES, 1 012 pares | E5 | 1 009 / 1 009 | 99,7% | 0,9985 | 95,1 s |
| | MiniLM | 1 009 / 1 009 | 99,7% | 0,9985 | 100,7 s |
| | Média | 1 010 / 1 010 | 99,8% | 0,9990 | 204,4 s |
| | Acordo | 978 / 978 | 96,6% | 0,9829 | 191,4 s |
| FLORES, 200 traduções retiradas | E5 | 809 / 810 | 80,0% | 0,9975 | 92,8 s |
| | MiniLM | 809 / 810 | 80,0% | 0,9975 | 96,7 s |
| | Média | 810 / 810 | 80,0% | 0,9988 | 190,6 s |
| | Acordo | 784 / 784 | 77,5% | 0,9825 | 208,0 s |

A referência lexical Jaccard obteve F1 de 0,0895 e 0,0989 no Tatoeba e 0,4751 e 0,4796 no FLORES. No FLORES completo a média recuperou três ligações e perdeu duas face ao E5. O tempo mais do que duplicou. Ao remover traduções, cada especialista isolado introduziu uma ligação indevida e a média obteve zero erros. O acordo conservador não devolveu ligações erradas nas quatro condições e teve menor cobertura.

No Tatoeba, o limite de 128 tokens do MiniLM invalidou um bloco de 125 linhas em cada pista e variante que o utilizou. As falhas ficam nos denominadores e impedem promover a equipa. Um bloco completo de E5 é repetição após a correção do separador de linhas. Os quatro métodos do MCP tiveram paridade PT, EN e CLI nas 16 auditorias ao primeiro bloco. Só se pontuaram as consultas estruturadas. O tempo de análise soma chamadas por stdio em ambiente partilhado e exclui a pré-visualização e a auditoria.

#### Recuperação do comprimento em diagnóstico

O [diagnóstico de recuperação](results/bitext-recovery.json) repetiu apenas os seis pedidos que tinham falhado por comprimento no Tatoeba. Com a opção `alignment_overflow=pool` foram divididas duas passagens no bloco completo e uma na pista com omissões. Os 125 registos de partida são os mesmos em ambas as pistas.

| Condição | Referência E5 original | MiniLM | Média | Acordo |
|---|---:|---:|---:|---:|
| 125 correspondências possíveis | 116/118 | 119/121 | 120/121 | 109/109 |
| 100 correspondências possíveis | 92/94 | 94/96 | 95/96 | 88/88 |

Os quocientes mostram acertos por ligação sugerida. As seis chamadas concluíram com rasto. A média melhorou o número de acertos e o acordo evitou ligações incorretas ao propor menos correspondências. Como a alteração respondeu a uma falha já conhecida, mantêm-se os valores da primeira prova e a recuperação não conta para promoção.

### M05 · Pesquisa a partir de áudio real

A [variante com áudio](results/m05-asr.json) processou 258 640,32 segundos de 137 reuniões em 935 excertos. Houve 930 transcrições não vazias e cinco recusas por resultado vazio, abrangendo 37,42 segundos sem transcrição. A duração mediana da chamada foi 26,85 s e o p95 foi 36,69 s. O maior processamento acumulado por reunião foi 324,12 s. O máximo de memória da árvore de processos observado foi 619 028 KiB. Quatro de sete verificações tiveram igualdade exata dos segmentos para cada uma das três interfaces comparadas com `analyze`. As três divergências afetaram as mesmas gravações.

A [pesquisa temporal](ami_retrieval.py) divide o áudio e o texto fornecido em blocos de 30 segundos, por ponto médio. O avaliador executa BM25 sobre esses blocos e seleciona até três por pergunta. As intervenções de referência sem relógio ficam como omissões. É uma adaptação conjunta com o avaliador. O [ensaio sobre texto](results/m05-rank.json) utilizou outra segmentação. A avaliação de áudio reutiliza as perguntas já examinadas.

| Divisão | Perguntas | F1 macro com áudio | F1 macro com texto fornecido | Diferença e intervalo de 95% |
|---|---:|---:|---:|---:|
| Treino | 593 | 0,1485 | 0,1668 | −0,0182 [−0,0317, −0,0049] |
| Validação | 125 | 0,1100 | 0,1160 | −0,0060 [−0,0192, 0,0049] |
| Teste | 129 | 0,1763 | 0,1730 | +0,0034 [−0,0193, 0,0340] |

No teste, a variante de áudio melhorou 45 resultados, piorou 37 e empatou 47. Identificou 805 de 10 206 intervenções relevantes e intersetou 99 de 162 intervalos. A variante de texto identificou 821 e intersetou 101. Apenas dois intervalos ficaram integralmente cobertos em cada variante. Houve 1 386 intervenções relevantes sem tempo de referência. Os intervalos de confiança consideram cinco grupos de participantes no teste. A diferença não permite promover o reconhecimento de fala como alternativa à transcrição fornecida.

### Q07 · Verificação suplementar de restrições

No [controlo original](results/q07-controls.json), quatro contradições precisaram de três linhas e o verificador absteve-se. O [novo diagnóstico](results/q07-combined.json) confirmou as quatro por soma exata das linhas normalizadas. Em 48 novos casos gerados, confirmou 24 testemunhos viáveis e 24 contradições uma unidade além do limite. Recusou seis ciclos inviáveis para os quais não construiu prova. Com apenas um passo disponível, houve 58 abstenções antes de resolver. As nove comparações de estado e validade da prova com perguntas PT, EN e CLI passaram.

O primeiro ensaio do diagnóstico parou ao interpretar o código de saída da CLI numa abstenção prevista. A leitura corrigida valida o estado e a ausência de decisão também nessa situação. A repetição usou os mesmos controlos gerados. O resultado de KPLIB permanece separado.

### M05 · Repetibilidade em quatro interfaces

A [comparação de descodificação](results/m05-decoding.json) usou os primeiros 300 segundos de 14 reuniões. Sete pertencem à auditoria anterior e sete são as gravações seguintes na ordenação fixa. Todas tinham passado pela transcrição inicial. As 112 respostas tiveram conteúdo. A comparação exige que os quatro resultados de cada excerto coincidam. As marcas temporais e a ordem contam no critério exato. No critério textual, juntam-se os segmentos e uniformizam-se os espaços.

| Grupo | Modo | Segmentos iguais | Texto igual | Palavras em `analyze` | Segundos acumulados nas quatro interfaces |
|---|---|---:|---:|---:|---:|
| Original | Adaptativo | 4/7 | 4/7 | 2 799 | 618,26 |
| Original | Fixo | 7/7 | 7/7 | 3 476 | 641,83 |
| Adicional | Adaptativo | 4/7 | 4/7 | 3 072 | 713,13 |
| Adicional | Fixo | 7/7 | 7/7 | 3 261 | 703,90 |

Os tempos incluem a auditoria da pré-visualização e as chamadas a `analyze`, `ask` em PT e EN e à CLI. A execução decorreu com carga concorrente. A [implementação de faster-whisper](https://github.com/SYSTRAN/faster-whisper/blob/master/faster_whisper/transcribe.py) permite novas tentativas com temperaturas superiores. Fixar a temperatura em zero eliminou as divergências observadas nesta amostra. A diferença de 866 palavras exige avaliar omissões e inserções com transcrição de referência antes de uma alteração geral. Este ensaio não mede WER.

### Alinhamento EN–PT · Formulários e referências europeias

O [ensaio EAC](results/eac.json) usou uma única origem, com duas populações. Nos 34 blocos, as quatro variantes do MCP tiveram rasto e as comparações PT, EN e CLI no primeiro bloco de cada população coincidiram com `analyze`. As sete passagens longas do MiniLM exigiram fragmentação em cada variante que o incluiu. Todos os blocos foram processados.

| Conjunto | Método | Corretas / propostas | Precisão | Cobertura | F1 | ms por acerto |
|---|---|---:|---:|---:|---:|---:|
| Formulários | Jaccard | 179 / 235 | 76,17% | 12,36% | 0,3049 | 1,14 |
| Formulários | E5 | 803 / 817 | 98,29% | 42,98% | 0,9146 | 147,63 |
| Formulários | MiniLM | 780 / 818 | 95,35% | 43,03% | 0,8879 | 178,43 |
| Formulários | Média | 816 / 840 | 97,14% | 44,19% | 0,9174 | 300,63 |
| Formulários | Acordo | 524 / 525 | 99,81% | 27,62% | 0,7158 | 521,78 |
| Referências | Jaccard | 435 / 474 | 91,77% | 19,51% | 0,3691 | 0,55 |
| Referências | E5 | 1 641 / 1 653 | 99,27% | 68,02% | 0,9282 | 79,13 |
| Referências | MiniLM | 1 679 / 1 703 | 98,59% | 70,08% | 0,9364 | 94,28 |
| Referências | Média | 1 713 / 1 735 | 98,73% | 71,40% | 0,9469 | 185,76 |
| Referências | Acordo | 1 204 / 1 205 | 99,92% | 49,59% | 0,7798 | 206,54 |

A cobertura inclui as frases sem tradução fornecida. O custo de Jaccard refere-se ao componente. Os custos do MCP incluem o pedido principal. Face ao E5, a média recuperou 82 ligações e perdeu 69 nos formulários. Introduziu 21 erros e evitou 11. Nas referências recuperou 152 ligações e perdeu 80, com 19 erros novos e nove evitados. O acordo perdeu 279 e 437 ligações corretas do E5, respetivamente. Os seus dois erros ocorreram onde faltava tradução de referência. Os valores medem correspondência com as anotações. A precisão da média ficou abaixo de 98% nos formulários e o custo por acerto mais do que duplicou face ao E5 nas duas populações. Manter a configuração habitual.

### Q01 · Transferência para outra origem de consumo

Na [prova doméstica](results/q01-household.json), 2 896 de 4 243 janelas completas puderam ser avaliadas. Faltaram observações futuras em 108 e apenas no histórico em 1 239. Com os quatro modos, foram 11 584 pedidos principais com rasto, sem modelos carregados ou chamadas generativas. Cada modo coincidiu com PT, EN e CLI nas 35 primeiras janelas mensais elegíveis. O maior tempo por caso, incluindo preparação, foi de 13,52 s. Houve 832 excessos.

| Método | Acertos | Falsos alertas | Omissões | F1 | MAE do pico em kW | Antecedência média dos acertos em minutos |
|---|---:|---:|---:|---:|---:|---:|
| Habitual | 35 | 23 | 797 | 0,0787 | 1,122 | 79,3 |
| Local | 71 | 38 | 761 | 0,1509 | 1,072 | 76,5 |
| Fase | 164 | 113 | 668 | 0,2958 | 1,007 | 113,0 |
| Equipa de picos | 242 | 169 | 590 | 0,3894 | 0,901 | 115,0 |

Face ao habitual, a equipa de picos recuperou 208 excessos e perdeu um. Corrigiu 212 decisões e introduziu 151 erros, com 608 erros comuns. Melhorou F1 nos três anos da mesma habitação. O p95 passou de 159 para 568 ms. A precisão dos alertas da equipa foi apenas 58,88%. O ganho observado na prova portuguesa repetiu-se quanto ao modo habitual. A diferença perante os controlos individuais impede uma promoção.

O [avaliador](household_score.py) manteve separadas as cinco variantes individuais e as quatro ablações de fase executadas no componente. Repetir os valores da véspera deu F1 de 0,4916 com 409 acertos e 423 falsos alertas. O método de análogos teve o menor erro de pico, 0,883 kW. Com igual penalização para falsos alarmes e omissões, os análogos custaram 758 unidades e a equipa de picos 759. Com penalizações de 5 e 20 por omissão, alertar pelo limite superior da equipa custou 1 391 e 1 931, com 796 acertos e 1 211 falsos alertas. A banda cobriu 81,91% das observações. A comparação ilustra o efeito dos custos sem assumir uma probabilidade calibrada ou escolher um perfil a partir do teste.

### R04 · Ruby

Em [CodeSearchNet](results/r04-ruby.json) e [CodeSearchNet-CCR](results/r04-ruby-ccr.json) foram reordenados os mesmos 16 candidatos de BM25 para cada uma das 1 261 consultas por tarefa. Houve 51 auditorias PT, EN e CLI por tarefa, sem falhas de execução. Os cortes de texto atingiram 3 351 e 916 entradas respetivamente. A comparação conjunta com o avaliador usou mMARCO e fusão das posições por RRF. Os p95 foram 6,93 e 6,21 segundos.

| Tarefa | nDCG@10 BM25 | mMARCO | Fusão | Variação da fusão com intervalo descritivo de 95% |
|---|---:|---:|---:|---:|
| Ruby | 0,3753 | 0,3103 | 0,3754 | +0,0001 [−0,0098, +0,0102] |
| Ruby CCR | 0,6140 | 0,4642 | 0,5778 | −0,0361 [−0,0483, −0,0241] |

A [contagem de acertos](results/r04-ruby-losses.json) distingue posição e presença. Na primeira tarefa a fusão recuperou 37 alvos nos primeiros dez, perdeu sete e manteve 626. Na segunda recuperou 24, perdeu dez e manteve 942. Os alvos ficaram fora da lista inicial em 572 e 271 consultas. A recuperação adicional no corte não implicou melhor ordenação. Manter a reordenação opcional. As variantes de Ruby não constituem origens independentes.

### Q03 · Sinais de longa duração

O [ensaio LTDB](results/q03-ltdb.json) cobriu 14 séries com 1 400 000 observações, 1 372 janelas e 101 lotes. Não faltaram janelas. Os dois métodos do MCP coincidiram com PT, EN e CLI no primeiro lote de cada série. O maior tempo de previsão por série foi de 89,86 s. Mantêm-se duas séries de desenvolvimento separadas.

| Avaliação | Séries | Isolation Forest | Temporal | Referência robusta | Acordo |
|---|---:|---:|---:|---:|---:|
| LTDB univariado | 8 | 0,2675 | 0,3137 | 0,2895 | 0,2971 |
| LTDB multivariado | 4 | 0,2153 | 0,2744 | 0,2411 | 0,2504 |

O temporal liderou em VUS-PR macro nas duas variantes. Num canal, localizou 948 de 1 038 eventos em 15 977 intervalos de alerta. Isolation Forest localizou 1 031 com 23 015 intervalos. Com vários canais, os dois métodos localizaram 409 e 425 dos 425 eventos. As representações podem reutilizar o mesmo sinal. Trata-se de deteção retrospetiva de desvios, sem validação clínica.

### Q01 · Custo de antecipar o excesso de consumo

Na [prova Appliances](results/q01-appliances.json) os 436 horizontes de seis horas incluíram 99 excessos. O [plano](appliances-plan.json) fixou sete modos em `analyze` e nove controlos do componente. As 3 052 respostas principais tiveram rasto. Cada modo coincidiu com `ask` PT e EN e com a CLI nos 11 controlos. A maior duração total por caso foi 15,41 s. Uma só habitação não permite estimar um intervalo entre origens independentes.

O custo principal de cada previsão pontual soma um por falso alarme e o peso indicado por omissão. Cada linha adaptativa deve ser lida na coluna com o peso que pediu. As outras colunas ilustram a sensibilidade aos custos.

| Método | Acertos | Falsos alertas | Omissões | Custo 1 | Custo 5 | Custo 20 | F1 | MAE do pico (kW) | Cobertura da banda |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Habitual | 5 | 1 | 94 | 95 | 471 | 1 881 | 0,0952 | 0,6315 | 81,80% |
| Local | 13 | 4 | 86 | 90 | 434 | 1 724 | 0,2241 | 0,6090 | 81,21% |
| Fase | 15 | 20 | 84 | 104 | 440 | 1 700 | 0,2239 | 0,6391 | 78,10% |
| Equipa de picos | 33 | 29 | 66 | 95 | 359 | 1 349 | 0,4099 | 0,6092 | 81,77% |
| Adaptativo 1 | 26 | 33 | 73 | **106** | 398 | 1 493 | 0,3291 | 0,6770 | 81,00% |
| Adaptativo 5 | 26 | 35 | 73 | 108 | **400** | 1 495 | 0,3250 | 0,6774 | 81,40% |
| Adaptativo 20 | 26 | 35 | 73 | 108 | 400 | **1 495** | 0,3250 | 0,6774 | 81,40% |
| Análogos, componente | 37 | 30 | 62 | 92 | 340 | 1 270 | 0,4458 | 0,5844 | — |
| Transferência de nível, componente | 40 | 61 | 59 | 120 | 356 | 1 241 | 0,4000 | 0,7405 | — |

As escolhas por custo perderam para a equipa de picos por 11, 41 e 146 unidades respetivamente. A equipa e os três modos adaptativos consumiram cerca de 157 s por variante, com p95 entre 434 e 439 ms. O habitual consumiu 42,8 s com p95 de 120 ms. Os tempos dos componentes isolados excluem transporte e supervisão.

A [auditoria posterior](results/q01-choices.json) leu o histórico e as previsões seladas, sem nova inferência. Em 195 janelas não houve excessos nas quatro fases de validação. Passar de 1 para 5 mudou 28 métodos e só seis alertas. Passar de 5 para 20 manteve todas as escolhas, previsões, bandas e alertas. Com quatro fases, uma omissão a menos compensa qualquer diferença possível de falsos alertas se o peso ultrapassar quatro. Acima desse limite o desempate entre métodos com as mesmas omissões também é constante. Estes dados não justificam promover o seletor.

### Q03 · MITDB

A [segunda origem de longa duração](results/q03-mitdb.json) cobriu 21 séries, incluindo três de desenvolvimento. As 9 420 000 observações ocuparam 9 207 janelas em 586 lotes, sem lacunas. Os dois métodos do MCP coincidiram com PT, EN e CLI no primeiro lote de cada série. A previsão mais longa por série demorou 321,09 s.

| Avaliação | Séries | Isolation Forest | Temporal | Referência robusta | Acordo |
|---|---:|---:|---:|---:|---:|
| MITDB univariado | 7 | 0,06285 | 0,09582 | 0,06478 | 0,08314 |
| MITDB multivariado | 11 | 0,03854 | 0,05737 | 0,04157 | 0,04685 |

O temporal voltou a liderar em VUS-PR macro. Num canal, localizou 499 dos 548 eventos e gerou 61 949 intervalos de alerta. Isolation Forest localizou 543 e gerou 83 143 intervalos. Com vários canais, todos os métodos localizaram os 194 eventos. Só 2 171 dos 64 364 intervalos de alerta do temporal coincidiram com eventos. O acordo reduziu os intervalos para 47 273, dos quais 1 427 coincidiram. A referência robusta gerou 33 125. As representações podem reutilizar o mesmo sinal. A baixa precisão e os custos impedem a promoção. A prova é retrospetiva, sem finalidade clínica.

### Localizar passagens numa aula · suplemento independente

Na [aula do MIT](ocw-packets.json), 22 excertos cobrem 43 minutos com som e vídeo. O [plano](ocw-plan.json) reservou as legendas até ao fecho das previsões. O MCP processou cada excerto em dois modos com o mesmo limite, descodificação fixa e sem deteção de objetos. As [44 análises](results/ocw.json) terminaram com rasto. No primeiro e último excerto, os resultados em português e inglês e na CLI coincidiram com a análise estruturada. A transcrição de ambos os modos teve 723 edições em 6 701 palavras de referência, WER de 10,79%.

O avaliador usou a primeira legenda com quatro ou mais palavras em cada intervalo de 30 s. Obteve 86 consultas em 87 intervalos. Atribuiu a fala e o texto no ecrã pelo instante de início, sem fornecer a localização à pesquisa. A tabela mostra acertos na primeira posição e nas cinco primeiras, seguidos de erro temporal absoluto médio na primeira posição.

| Amostragem | Fala | OCR | Fusão RRF | Imagens com texto | Tempo total de análise e p95 |
|---|---|---|---|---|---|
| Adaptativa | 50 / 67 · 40 s | 9 / 26 · 449 s | 19 / 37 · 339 s | 178/327 | 355,57 s · 19,29 s |
| Uniforme | 50 / 67 · 40 s | 7 / 27 · 394 s | 17 / 39 · 337 s | 302/528 | 388,19 s · 20,63 s |

A amostragem uniforme aumentou de 81 para 85 os intervalos com texto e reduziu de 9,98 para 5,34 s a maior cauda após a última imagem. Nenhum excerto atingiu o limite com imagens por analisar. O custo adicional de 9,2% não trouxe ganho na primeira posição.

O [diagnóstico posterior](results/ocw-losses.json) reproduziu o relatório completo. A fusão adaptativa recuperou quatro acertos e perdeu 35 face à fala. Só quatro dessas perdas têm o intervalo correto sem texto. Em 18 o OCR não lhe atribuiu pontuação positiva. O vencedor errado recebeu votos de ambos os canais nas 35 perdas, incluindo 13 fora das cinco primeiras posições da fala. A fusão uniforme recuperou três e perdeu 36, incluindo 12 fora das cinco primeiras da fala. Só uma das 36 perdas coincidiu com ausência de texto no intervalo correto.

Estas consultas derivam de fala e favorecem esse canal. Falta uma prova independente com perguntas que dependam do ecrã. Não usar os 86 casos para escolher pesos e alegar melhoria. A pesquisa é conjunta com o avaliador e os resultados de uma aula não qualificam M03 ou M04.

### Inventário de classes e funções Python

O [ensaio](results/symbols.json) usou 25 módulos de Jinja2 e 22 de Packaging. O [avaliador inicial](archive/symbol_inventory_initial.py.txt) interrompeu-se no módulo 24 de Jinja2 ao encontrar uma chave de dicionário do tipo `pair`. A [retoma](symbols-recovery.json) preservou os 23 registos anteriores, deixou o caso interrompido fora da pontuação e ignorou as chaves de dicionário ao ler declarações. O plano restante, os dados e o motor ficaram iguais. Não se repetiu nenhum pedido desse módulo.

Nos 46 módulos pontuados, o AST de Python recuperou as 935 declarações de Jinja2 e 594 de Packaging, incluindo as aninhadas. A comparação por tipo, nome e linha contra os tokens lexicais foi exata nos 46 casos. Os pedidos automáticos PT e EN escolheram o AST em 92/92 e coincidiram. As 92 comparações estruturadas com a CLI coincidiram. Houve 184 respostas MCP com rasto, sem modelos nem geração.

O analisador genérico entregou 11 inventários completos corretos. Devolveu `partial` nos outros 35 módulos com o limite de 500 nós. O avaliador recusa inventários truncados. O campo `failures` conta aqui essas 35 respostas parciais. As 1 479 declarações registadas em `missing` pertencem aos módulos recusados e podem estar parcialmente presentes na resposta original. A cobertura de inventários completos é 11/47 no universo inicial, face a 46/47 com AST. Os tempos totais de análise foram 5,53 e 3,25 s. O pedido automático já escolhe o AST para Python.

Esta prova verifica declarações em módulos válidos, sem analisar o significado do código ou a deteção de sintaxe inválida. A execução sem rede e sem pesos usou um só consumidor. Faltam auditorias de isolamento nessa população.

### M01 · Português europeu no CORAA

O [plano](coraa-plan.json) incluiu os 326 excertos de teste PT-PT, 2 862,84 s e 67 grupos aproximados por gravação. Os 326 ficheiros são distintos por hash, sem coincidência binária com o FalAR. Isto não exclui a mesma voz nem transcodificações. As [quatro variantes](results/m01-coraa.json) conservaram todos os casos na métrica de erro, cada uma com 325 respostas com rasto e uma recusa por transcrição vazia.

| Modelo e descodificação | Edições / 5 731 palavras | WER | Tempo total | p95 | Igualdade PT, EN e CLI |
|---|---:|---:|---:|---:|---:|
| Base adaptativa | 2 076 | 36,22% | 822,55 s | 5,37 s | 32/33 |
| Base fixa | 3 376 | 58,91% | 748,65 s | 3,11 s | 33/33 |
| Small adaptativa | 1 758 | 30,68% | 1 533,02 s | 5,39 s | 33/33 |
| Small fixa | 1 767 | 30,83% | 1 522,81 s | 5,38 s | 33/33 |

Em modo adaptativo, o Small reduziu o erro em 5,55 pontos percentuais, com intervalo emparelhado de 95% de 3,96 a 7,26 por gravação. Melhorou 167 excertos, piorou 64 e empatou em 95. Gastou 86,4% mais tempo. O pico passou de 538 688 para 1 110 592 KiB. As revisões dos dois modelos e os dois armazenamentos estão identificados no plano. O Small permanece opcional.

O avaliador comparou sequências lexicais não vazias, com ordem e multiplicidade. A lista numérica inclui termos como «um» e «uma», que também podem ser artigos. O acordo adaptativo acertou 69 de 106 propostas numéricas, precisão de 65,09% e recuperação de 69/135. Seis propostas ocorreram em excertos sem termos numéricos na referência e 31 eram sequências diferentes. Nas negações acertou 61/70, precisão de 87,14% e recuperação de 61/77. O Small sozinho acertou 84/137 e 65/76, respetivamente. A concordância aumenta a precisão à custa de cobertura. Os dois modelos podem cometer o mesmo erro e não verificam uma decisão crítica.

#### Repetição na descodificação fixa

A [análise posterior](results/m01-loops.json) aplicou uma regra experimental aos resultados selados. Em cada segmento e par adjacente, exige mais de oito palavras por segundo e um padrão de uma a doze palavras repetido pelo menos quatro vezes consecutivas, cobrindo pelo menos 32 palavras. A opção `inputs.speech_repetition_guard=true` recusa a transcrição inteira quando a regra dispara. Não altera as palavras nem tenta outro modelo. O valor por defeito é falso.

No Base fixo, oito alertas concentraram 1 250 das 1 728 inserções. As 317 transcrições restantes tiveram WER de 36,83%. Contando todas as recusas como silêncio, o erro seria de 38,44%, acima dos 36,22% do Base adaptativo. Não houve alertas nas outras três variantes nem nas referências com duração do excerto completo. A duração da referência não permite excluir falsos positivos locais. Em inglês, um dos 930 resultados não vazios do AMI disparou a regra, sem classificação independente.

A [repetição pelo servidor](results/m01-guard.json) confirmou oito abstenções com código `speech_repetition`, sem conteúdo devolvido, e oito controlos idênticos ao original. Cada pedido usou um único passo. É uma verificação de funcionamento nos casos já observados. Falta avaliar repetições legítimas em gravações inéditas.

### Limites de duração · consumidor de restrições

O [consumidor](timeline_constraints.py) usa os comprimentos reais dos 935 blocos de 137 reuniões AMI e dos 22 excertos da aula do MIT. Para cada gravação exige que o primeiro bloco comece a partir de zero, os seguintes respeitem a duração do anterior e o último termine dentro do prazo. Os dois testes por gravação têm a duração total e uma unidade a menos, em amostras de áudio ou microssegundos de vídeo. O núcleo só recebe inequações inteiras. É um diagnóstico sobre metadados conhecidos, separado de Q07, M05 e da recuperação temporal.

O [verificador revisto](results/timeline-cycles.json) certificou 138 soluções e 138 impossibilidades. Confirmou também as seis impossibilidades circulares anteriormente recusadas. O avaliador substituiu as soluções ou somou as linhas indicadas, verificando o cancelamento de todos os coeficientes e um limite negativo. Cada aceitação teve duas etapas com dependência explícita e zero modelos ou geração. Cada um dos 282 controlos limitados a uma etapa terminou em abstenção antes de executar o proponente. Nos dez casos auditados houve paridade com PT, EN e CLI.

O [controlo anterior](results/timeline-original.json) só permite comparar as duas variantes da aula. Aceitou o prazo exato e recusou a impossibilidade por falta de prova. O [primeiro avaliador](archive/timeline_initial.py.txt) interrompeu-se ao exigir memória máxima numa abstenção sem essa medição. O [segundo](archive/timeline_prior.py.txt) perdeu os agregados em memória quando o último limite em microssegundos excedeu o máximo de 10⁹ na pré-visualização da aula. Os pedidos de controlo das reuniões e dos seis ciclos não foram repetidos. O [plano revisto](timeline-plan.json) valida previamente todas as entradas, conserva resultados por pedido e representa cada início da aula pelo desvio face a uma grelha de 120 s. A mudança é reversível, sem arredondar a tolerância de um microssegundo.

### Inventários de arquivos e registos públicos · estatísticas críticas

Dois problemas novos usaram o contrato `stats` sem alterações específicas do consumidor. No [inventário de instalação](results/wheel-inventory.json), o consumidor converteu os metadados dos 130 arquivos em tabelas e pediu contagens e somas de bytes por tipo de entrada. O avaliador calculou os totais diretamente sobre os metadados ZIP. No [inventário geográfico](results/airport.json), o MCP leu o ficheiro original e o [Arrow](airport_reference.py) leu o mesmo CSV em processo separado. Houve uma consulta global, sete por continente, sete por tipo e duas por serviço regular. Todas contaram por código de país. O universo inclui 86 582 identificadores únicos e 247 códigos de país, incluindo os não oficiais.

| População | Decisões críticas corretas por via | p50 / p95 estruturado | p95 PT / EN | Pico do servidor |
|---|---:|---:|---:|---:|
| [30 711 entradas de arquivo](results/wheel-inventory-cases.json) | 130/130 | 6,37 / 15,94 ms | 15,26 / 14,96 ms | 70 552 KiB |
| [86 582 registos de aeroportos](results/airport-cases.json) | 17/17 | 875,44 / 1 210,35 ms | 1 275,24 / 1 077,23 ms | 74 184 KiB |

Cada caso foi executado com `analyze`, `ask` PT, `ask` EN e CLI. Nas três vias MCP a seleção de `stats`, a cobertura, a precisão, a ligação à prova e a verificação independente foram 100%. A CLI coincidiu em todos os casos. Em ambas as provas o servidor impôs risco crítico e dois passos. O primeiro agregou por posição com aritmética decimal. O segundo releu por nome de coluna e somou unidades inteiras. A validação externa comparou os grupos completos. Os 735 controlos negativos recusaram a autorização de outro consumidor, a autorização revogada, a operação excluída, a falta do passo de verificação ou a contagem incompatível.

Não houve modelos, geração ou operações excluídas nas execuções auditadas. Não houve exposição dos marcadores verificados, ficheiros de pesos ou rota externa. O pico é o máximo residente do processo de serviço, incluindo o arranque. A medição de tempo é por pedido, com o orçamento total por caso verificado separadamente. A contagem por país usa consultas sobrepostas. As instalações usam um conjunto de dependências relacionado. Não estimar um intervalo com estas consultas como origens independentes.

Os seis registos passaram os critérios individuais. As duas missões têm objetivos e domínios diferentes, sem pares contra uma variante concorrente. Estes resultados não demonstram ganho marginal nem autorizam promoção de perfil. A comparação por idioma mede instruções com uma especificação estruturada comum.

### MASSIVE · intenção em português e inglês

O [plano](massive-plan.json) incluiu 702 pedidos em cada idioma, com os mesmos identificadores e nove alternativas fixas. Os 640 pedidos de alarme, agenda e listas tinham uma opção válida. Os 62 de áudio deviam ficar sem resposta. A [medição](results/massive.json) separa a seleção de uma ferramenta MCP do acerto na escolha de uma intenção.

| Método | PT · corretas / aceites | PT · cobertura | EN · corretas / aceites | EN · cobertura |
|---|---:|---:|---:|---:|
| Decisão nativa de intenção | 22/40 | 5,70% | 18/26 | 3,70% |
| Primeira classe temática | 301/702 | 100% | 206/702 | 100% |
| E5 | 318/702 | 100% | 324/702 | 100% |
| MiniLM | 328/702 | 100% | 342/702 | 100% |
| Média dos dois codificadores | 337/702 | 100% | 342/702 | 100% |
| Acordo dos dois codificadores | 236/401 | 57,12% | 253/435 | 61,97% |
| Intenção e E5 | 19/23 | 3,28% | 17/19 | 2,71% |
| Intenção e MiniLM | 19/27 | 3,85% | 18/19 | 2,71% |
| Unanimidade dos três | 18/21 | 2,99% | 17/18 | 2,56% |

A intenção nativa aceitou zero pedidos de áudio em português e um em inglês. A precisão foi de 55,00% e 69,23%. A unanimidade subiu para 85,71% e 94,44%, mas perdeu quatro acertos em português e um em inglês. A média recuperou 18 casos e perdeu nove face ao MiniLM em PT. Em inglês recuperou 12 e perdeu 12. Ambas as médias aceitaram todos os casos fora das opções. Os resultados agrupam 11 identificadores de anotador em PT e 340 em EN. Não usar os dois idiomas como replicações independentes.

Houve 702/702 chamadas com rasto por idioma e por classificador. A intenção custou 1 560,44 s em PT e 1 558,45 s em EN, p95 de 2,67 e 2,68 s. As 44 auditorias por classificador e língua coincidiram com `ask` e CLI. Por idioma, cada codificador realizou 88 chamadas em lote, incluindo alternativas, e consumiu entre 180,38 e 187,08 s. Só a primeira linha é uma decisão operacional do MCP. As restantes dependem da escolha ou combinação do avaliador. Não executar ações a partir destas previsões.

### MASSIVE · recuperação por exemplos

O [segundo plano](intent-examples-plan.json) reservou quatro cenários novos com 12 intenções e 124 pedidos de notícias sem resposta válida. Cada língua usou 192 exemplos de treino. Dos 682 pedidos de teste por idioma, a normalização encontrou quatro repetições em PT e zero em EN. A [análise](results/intent-examples.json) exclui essas repetições. A margem indica a diferença mínima entre as duas primeiras opções em cada codificador.

| Método | PT · corretas / aceites | PT · fora das opções aceites | EN · corretas / aceites | EN · fora das opções aceites |
|---|---:|---:|---:|---:|
| BM25, três melhores exemplos | 377/673 | 123 | 407/676 | 121 |
| E5, só descrição | 313/678 | 124 | 343/682 | 124 |
| E5, três exemplos | 409/678 | 124 | 407/682 | 124 |
| MiniLM, só descrição | 346/678 | 124 | 341/682 | 124 |
| MiniLM, três exemplos | 388/678 | 124 | 424/682 | 124 |
| Média dos cossenos por exemplo | 406/678 | 124 | 430/682 | 124 |
| Acordo dos codificadores | 337/470 | 69 | 371/528 | 87 |
| Acordo incluindo BM25 | 278/359 | 47 | 322/419 | 62 |
| Acordo e margem mínima 0,03 | 53/56 | 0 | 120/149 | 21 |

Face ao E5 com descrições, usar três exemplos por classe recuperou 149 acertos e perdeu 53 em PT. Em EN recuperou 140 e perdeu 76. O ganho líquido por pedido foi de 14,16 pontos percentuais em PT e 9,38 em EN, com intervalos emparelhados de 6,43 a 22,39 e de 5,22 a 13,59. Os grupos de reamostragem foram os dez anotadores PT e 346 EN. Com os exemplos, a média dos dois codificadores perdeu três acertos face ao E5 em português e ganhou seis face ao MiniLM em inglês. Ambos os intervalos incluem zero.

A regra da margem conseguiu 94,64% de precisão com 8,26% de cobertura em PT e 80,54% com 21,85% em EN. Os 21 erros ingleses em notícias impedem transferir a regra de recusa de um idioma para o outro. Não promover. O avaliador faz a escolha a partir dos vetores do MCP. Os dois idiomas partilham a origem e os identificadores.

As 224 chamadas de vetorização tiveram rasto e as 12 auditorias da CLI coincidiram. Cada codificador consumiu entre 121 e 124 s por idioma. O teto de 1 200 s por caso inclui todo o custo de preparação e o maior lote observado, com máximo inferior a 79 s. O cálculo inicial de latência falhou ao tentar obter uma mediana de chamadas posteriores ao único lote de descrições. O [avaliador de retoma](intent_examples_score.py) regista esse campo como indisponível e reutiliza integralmente os dois conjuntos selados de previsões.

### Q03 · SVDB e sensibilidade aos custos

As [51 séries SVDB](results/q03-svdb.json) incluem cinco de desenvolvimento. As 9 848 400 observações ocuparam 9 628 janelas em 640 lotes. Não faltaram janelas e as auditorias PT, EN e CLI coincidiram nos dois métodos do MCP. O maior tempo de previsão por série foi de 139,96 s.

| Avaliação | Séries | Isolation Forest | Temporal | Referência robusta | Acordo |
|---|---:|---:|---:|---:|---:|
| SVDB univariado | 18 | 0,06189 | 0,08870 | 0,06131 | 0,08836 |
| SVDB multivariado | 28 | 0,08564 | 0,13837 | 0,09204 | 0,11948 |

O temporal liderou em VUS-PR macro. Em vários canais, cobriu 1 842 dos 1 988 eventos com 201 997 intervalos de alerta. Só 12 825 coincidiram com eventos. O acordo cobriu 1 830, com 87 976 intervalos dos quais 7 943 coincidiram. A referência robusta cobriu 1 985 com 116 534 intervalos. Uso retrospetivo, sem finalidade clínica.

O [inventário](results/q03-coverage.json) reconcilia 275 séries pontuadas das 276 adquiridas. Uma de Exathlon univariado ficou interrompida. Do universo de 1 070, outras 746 têm condições de uso por confirmar e 48 excedem os 32 canais segundo o catálogo. As 28 séries NAB ficam em replicação. Não somar versões do mesmo sinal como provas independentes.

O [diagnóstico de custos](results/q03-cost.json) calcula, sem alterar previsões, a perda igual ao número de intervalos de alerta sem correspondência mais o custo de cada evento omitido. O custo é expresso em unidades de um falso alerta. A referência de silêncio omite todos os eventos. O cálculo considera todos os custos não negativos, conserva empates e separa as divisões.

Das 222 séries nos 19 grupos de avaliação, o silêncio minimiza a perda em 17 grupos com custo unitário, 15 com custo 20 e 12 com custo 100. Em SVDB multivariado, o acordo começa a compensar perto de 43,73 falsos alertas por omissão e deixa de ser a melhor escolha acima de 184,61. Os limites exatos constam do relatório. Esta análise posterior exclui atrasos, duração e alertas repetidos sobre o mesmo evento. Não justifica configurar um limiar de atuação.

### Q04 · recontagem por horizonte

O [avaliador de recontagem](m4_reconcile.py) conferiu os selos e os ficheiros privados antes de recalcular sMAPE, MASE e OWA nas 58 combinações de método e frequência. As [medições](results/q04-reconcile.json) coincidiram com os valores publicados dentro da tolerância relativa de 10⁻¹⁰. O cálculo reutilizou o leitor dos dados, os mesmos alvos e as previsões seladas, incluindo a previsão de referência. Os componentes parciais usam apenas as séries em que ambos os métodos estavam presentes. As 99 586 séries forneceram 1 257 845 valores de teste.

| Frequência | Cobertura inicial | Cobertura final | Largura média inicial | Largura média final |
|---|---:|---:|---:|---:|
| Anual | 60,49% | 66,00% | 4,50 | 12,39 |
| Trimestral | 82,75% | 78,97% | 3,45 | 6,29 |
| Mensal | 81,18% | 75,31% | 2,22 | 4,15 |
| Semanal | 83,84% | 79,39% | 5,29 | 13,13 |
| Diária | 80,79% | 75,44% | 4,90 | 15,89 |

As bandas empíricas de `rolling` alargaram nas cinco frequências. A largura é dividida pela escala da MASE de cada série. Apenas na frequência anual a cobertura final foi maior que a inicial. O modo local diário cobriu 82,47% no primeiro passo e 77,50% no último. Não interpretar estes valores como uma garantia de cobertura futura.

Retirar a tendência global reduziu a OWA anual. No entanto, em 4 189 séries anuais só a equipa completa bateu Naive2 em erro absoluto e em apenas 262 só a variante reduzida o conseguiu. Ambas venceram em 3 393 e nenhuma em 15 156, contando os empates como ausência de vitória. A melhoria da média não traduz uma vantagem sistemática por série.

### Q05 · cobertura por horizonte e lacunas

O [diagnóstico de bandas](results/q05-bands.json) verificou novamente os selos e ligou as previsões com lacunas aos exatos identificadores excluídos no primeiro ensaio. As 18 configurações sem sobreposição conhecida com Q01 ou Q04 têm 103 798 origens temporais. Das 8 729 com histórico e alvo completos, 52 tiveram escala nula. Contam para cobertura e ficam fora da MASE. Entre as 95 004 com falhas de histórico, houve 93 619 previsões e 92 929 alvos completos entre as previstas. Não houve novos pedidos ao MCP.

No primeiro conjunto, 17 configurações permitem comparar as bandas do primeiro e último passo. Todas alargaram em média. A cobertura de `rolling` diminuiu em oito, aumentou em cinco e ficou igual em quatro. Na configuração diária de temperatura e chuva, baixou de 87,43% para 71,30% em 3 460 origens completas. Em 92 273 origens com histórico incompleto, passou de 82,52% para 87,69%, com larguras médias de 25,45 e 33,36 unidades, contra 11,85 e 15,16 no histórico completo. As populações são distintas. Não atribuir a diferença à presença de lacunas.

Na comparação emparelhada dos históricos completos, os dois modos cobriram 154 660 valores e ambos falharam em 29 412. A variante local cobriu sozinha 2 617 e perdeu 1 905 que a habitual cobriu. As séries, frequências e janelas estão relacionadas. As contagens de valores não provam uma melhoria independente, nem medem a calibração para um nível de confiança fixo.

### D01 · distinguir texto disponível de fórmulas legíveis

A [auditoria dos delimitadores](results/d01-formula.json) reutilizou as previsões seladas e a ordem de procura do avaliador fixado para D01. As contagens referem-se a verificações cuja página tinha pelo menos um candidato do formato procurado. Um par de sinais de moeda também pode satisfazer a procura.

| Método | Sem texto | Sem delimitador | Só delimitado por dólar | Parênteses ou parênteses retos de TeX | Acertos publicados |
|---|---:|---:|---:|---:|---:|
| Leitura | 0 | 3 372 | 13 | 0 | 0 |
| OCR | 0 | 3 312 | 63 | 10 | 1 |
| Estrutura | 48 | 3 319 | 18 | 0 | 0 |

Na estrutura, 421 dos 522 artigos e 29 das 36 digitalizações de matemática continham avisos de fórmulas omitidas. A [reavaliação da política de saída](results/d01-formula-replay.json) sobre todo o Markdown guardado encontrou 2 239 marcadores em 484 dos 1 359 documentos que tinham devolvido texto. A regra preservou esse texto e assinalou a omissão. Os 44 documentos que tinham falhado permaneceram excluídos e não se repetiu a inferência. Os outros 875 documentos não continham o marcador. A sua ausência não prova que todas as fórmulas foram recuperadas. As pontuações originais mantêm-se.

### Localização EN → PT · comparação por aplicação

O [plano](localization-plan.json) incluiu 2 875 traduções de interfaces, retiradas de três catálogos existentes antes do ensaio. O avaliador misturou a ordem das mensagens e das traduções separadamente. Cada ligação exige os dois índices exatos. O [relatório](results/localization.json) identifica a cobertura de cada variante, os erros em comum e as ligações recuperadas e perdidas. As aplicações partilham a tarefa e podem ter colaboradores em comum.

| Método | Calendário · corretas / aceites | Dolphin · corretas / aceites | Coreutils · corretas / aceites |
|---|---:|---:|---:|
| Jaccard recíproco | 22/25 | 49/57 | 1 045/1 069 |
| E5 | 167/170 | 373/376 | 1 929/1 934 |
| MiniLM | 182/186 | 319/333 | 1 941/1 950 |
| Média dos cossenos | 190/196 | 353/363 | 1 983/1 994 |
| Consenso com margem | 85/85 | 171/171 | 1 265/1 266 |

O E5 ultrapassou os 98% de precisão nas três aplicações, com 68,55%, 78,33% e 90,08% de cobertura. Face a esse controlo, a média recuperou 48 e perdeu 25 ligações no Calendário, recuperou 57 e perdeu 77 no Dolphin e recuperou 164 e perdeu 110 no Coreutils. A média acrescentou dez erros no Dolphin e evitou os três do E5. Contra o MiniLM, ganhou 46 e perdeu quatro no Coreutils. Aí custou 118,93 ms por acerto, face a 61,16 do E5 e 58,84 do MiniLM. No Calendário e no Dolphin a média ficou em 96,94% e 97,25% de precisão. O consenso cobriu 34,27%, 35,62% e 58,97% e reduziu o F1 nas três origens. Também aceitou uma ligação incorreta.

Houve 23 lotes por método, com 92 análises vetoriais por MCP, 92 recusas da operação proibida sem carregar pesos e 36 auditorias de paridade bem-sucedidas. O limite total foi de 1 200 s por caso, com máximo observado de 182,74 s incluindo a preparação medida. As comparações com os individuais têm entradas, código e limites iguais mas instalações de pesos distintas. No registo automático só a média e o consenso partilham a mesma instalação. A média venceu em F1 nas três aplicações e falhou o mínimo de precisão em duas. A decisão de manter o E5 evita duplicar o custo para obter um ganho inconsistente.

A [análise de sensibilidade](results/localization-effect.json) dá o mesmo peso a cada aplicação para medir a variação de F1. A diferença média da combinação dos cossenos face ao E5 foi +0,0117, com intervalo de 95% de −0,0340 a +0,0568. O consenso perdeu 0,2796, com intervalo de −0,3461 a −0,2041. As 2 000 réplicas emparelhadas com semente 20261218 reamostram três aplicações inteiras. Com tão poucas origens e possíveis colaboradores comuns, os intervalos são descritivos.

Somando as ligações das três aplicações, a média acrescentou 57 acertos líquidos e 16 erros em 153,02 s adicionais de análise, ou 2,68 s por acerto líquido. Se uma ligação correta vale um ponto e uma recusa vale zero, a vantagem agregada desaparece quando cada erro custa 3,5625 pontos. Com uma penalização de cinco pontos, a média perdeu 23 pontos. O consenso evitou dez erros à custa de 948 acertos. Estes cenários foram calculados após a avaliação e não definem a política do motor.

### Manual do Speex · aplicação efetiva do aviso

Na [prova do manual](results/manual.json), as cinco contagens acertaram as 13 páginas indicadas por bloco pelo Poppler, sem pesos. As contagens coincidiram com os dez pedidos PT e EN e as cinco execuções da CLI. Os cinco pedidos de análise de estrutura mantiveram rasto e texto sem corte. Os blocos das páginas 1–13, 14–26 e 27–39 devolveram `partial` com um, quatro e oito marcadores de fórmulas. Os restantes devolveram `ok`. As seis verificações PT, EN e CLI nos blocos começados nas páginas 1 e 27 coincidiram com a análise estruturada. A contagem das 13 omissões explícitas confirma a propagação do aviso. Estes blocos não têm verdade de referência para medir a precisão da extração de fórmulas.

### Segunda opinião no alinhamento EN → PT

Fixámos o [plano](cascade-plan.json) e as [entradas](access-060.md#transferência-entre-aplicações-com-os-dois-codificadores-na-mesma-instalação) antes de executar a avaliação. Os dois codificadores estavam disponíveis na mesma instalação de investigação. A exclusão por pedido permitiu medir cada um isoladamente sem alterar pesos, versões ou orçamento. Dos 871 registos de três aplicações novas sobraram 730 pares elegíveis, depois de excluir também 31 sobreposições com a avaliação anterior.

O [relatório principal](results/cascade.json) abrange sete lotes. Cada uma das cinco variantes com modelos teve sete planos, sete recusas quando ambos os codificadores estavam excluídos e sete análises completas. As 45 verificações adicionais com instruções PT e EN e com a CLI coincidiram com as análises. O controlo lexical correu no avaliador. Os tempos somam as análises principais e excluem a preparação e a paridade.

| Método | GNOME Logs · certas / aceites | Findutils · certas / aceites | Meld · certas / aceites | Precisão conjunta | Cobertura | Tempo (s) |
|---|---:|---:|---:|---:|---:|---:|
| Jaccard | 16/18 | 83/84 | 62/69 | 94,15% | 23,42% | 0,04 |
| E5 | 71/72 | 147/147 | 347/357 | 98,09% | 78,90% | 26,14 |
| MiniLM | 63/66 | 171/171 | 336/349 | 97,27% | 80,27% | 26,18 |
| Média | 69/72 | 176/176 | 354/363 | 98,04% | 83,70% | 52,27 |
| Consenso | 22/22 | 77/77 | 181/181 | 100% | 38,36% | 50,57 |
| Segunda opinião condicional | 81/83 | 179/179 | 384/396 | 97,87% | 90,14% | 46,77 |

A segunda opinião melhorou o F1 nas três aplicações face a cada alternativa. A [diferença média](readiness.md#comparações-no-mesmo-orçamento) foi de +0,0686 face ao E5, com intervalo descritivo de 95% de +0,0478 a +0,0980. Face à média simples, a diferença foi de +0,0432, com intervalo de +0,0084 a +0,0841. As três aplicações inteiras foram as unidades das 2 000 réplicas emparelhadas. Os limites são frágeis com três origens. As latências variaram durante a execução. Todos os lotes pediram a segunda opinião, pelo que a diferença de tempo para a média simples não demonstra economia de chamadas.

Os [controlos de robustez](results/cascade-effect.json) compararam quatro variantes adicionais em cada lote. Reduzir os passos ao necessário para um codificador, excluir o MiniLM e tornar os respetivos pesos indisponíveis produziu exatamente as mesmas 317 ligações, todas corretas. A cobertura caiu para 43,42%. Quando o E5 foi excluído, o MiniLM com a regra estrita acertou 527 de 536 ligações. Um passo abaixo do mínimo, todas as 28 tentativas foram recusadas antes de iniciar um processo de inferência. O limite conservador medido por lote, incluindo controlos e preparação, foi 187,09 s perante um orçamento de 1 200 s.

A revisão retirou quatro ligações corretas do primeiro passo por conflito e propôs 345 ligações novas, 331 delas corretas. Dos 644 acertos finais, 17 escaparam aos dois codificadores individuais em modo habitual e 12 escaparam a todas as outras variantes principais. O custo adicional face ao E5 habitual foi de 20,63 s por 79 acertos líquidos, cerca de 261 ms por acerto líquido.

No Meld, o E5 habitual errou a tradução da entrada 84 do lote 0 ao propor o destino 96. A equipa escolheu o destino correto 1. Os índices começam em zero e seguem a permutação fixada. Houve sete correções deste tipo e 12 novos erros em entradas antes sem correspondência no Meld. A primeira fase estrita já se abstinha nas entradas corrigidas. A distinção entre corrigir uma hipótese errada e preencher uma lacuna é necessária para medir a contribuição da revisão.

**Decisão de produto.** O modo condicional fica experimental. A precisão foi 97,59% no GNOME Logs e 96,97% no Meld. O Findutils atingiu 100%, mas uma única aplicação não demonstra repetição independente. O próximo teste deve medir a recusa de ligações duvidosas noutras origens e a frequência com que o primeiro codificador consegue terminar sozinho. Preservar esta prova como avaliação já observada.

### Arquivo de gravações com limite de espaço

O [consumidor de ensaio](archive_budget.py) agrupou os 382 ficheiros já medidos de FalAR, AMI e MIT OCW em 33 lotes por origem e ordem do hash. Pediu ao MCP a duração e os fluxos de cada ficheiro, revogou cada autorização e tentou reutilizá-la. As 382 tentativas falharam antes de nova leitura. As durações ficaram a menos de um microssegundo das referências. Nos WAV a referência é o número de amostras dividido pela frequência. Nos MP4 a referência vem de ffprobe, que partilha a base FFmpeg com PyAV. Esta última conferência tem independência limitada.

O [plano](archive-budget-plan.json) define três capacidades por lote, de 25%, 50% e 75% do espaço necessário. Cada ficheiro inteiro ocupa blocos de 64 KiB arredondados por excesso. O valor é a duração indicada pelo MCP em décimos de segundo arredondados ao inteiro mais próximo. Para cada orçamento, o consumidor enviou apenas os pesos, os valores e o limite. O MCP propôs uma seleção com CP-SAT e verificou o ótimo por programação dinâmica. O avaliador enumerou todos os subconjuntos de cada lote, até 4 096, usando as durações de referência. Conferiu também o valor efetivo dos itens escolhidos pela heurística que privilegia duração por bloco.

| Origem | Ficheiros | Ótimos certificados | Vitórias face à heurística | Empates | Ganho acumulado nos cenários em segundos | p95 da seleção em ms |
|---|---:|---:|---:|---:|---:|---:|
| FalAR | 223 | 57/57 | 39 | 18 | 229,6 | 413 |
| AMI | 137 | 36/36 | 34 | 2 | 11 193,3 | 376 |
| MIT OCW | 22 | 6/6 | 6 | 0 | 161,4 | 388 |

O [relatório selado](results/archive-budget.json) inclui os 99 cenários, com 79 ganhos e 20 empates. O ganho agregado contabiliza várias opções sobre os mesmos ficheiros. As 99 tentativas com orçamento para apenas uma das duas etapas terminaram em abstenção antes de executar o proponente. Nos seis pedidos de auditoria, as 18 comparações com perguntas em PT e EN e com a CLI passaram. Não se observaram carregamentos de modelos, geração ou exposição dos marcadores privados. O plano calculou conjuntos de ficheiros sem copiar conteúdo. A construção da utilidade e do orçamento pertence ao consumidor. A decisão certificada limita-se ao problema numérico fornecido. O tempo da heurística não foi medido. O ensaio é um diagnóstico de composição com origens conhecidas e não conta para a prova inédita da 1.0.

### Atribuição global EN → PT com pares em falta

O [estudo de desenvolvimento](results/assignment-calibration.json) repetiu os sete lotes de GNOME Logs, Findutils e Meld. As previsões e os números da segunda opinião coincidiram com os da execução selada. Avaliaram-se vizinhanças de zero, quatro e oito elementos, 11 limiares e variantes com âncoras e acordo. A regra escolhida acertou 611 de 616 ligações aceites com todos os alvos e 483 de 487 com alvos em falta. Estes 730 pares já tinham sido avaliados.

O [plano seguinte](assignment-plan.json) fixou o motor, os dados, as seis configurações com modelos e a referência lexical antes de medir. Dos 1 302 registos de GNOME Contacts, Diffutils e Konsole, ficaram 956 pares após os filtros, incluindo a exclusão de 126 sobreposições com os seis catálogos anteriores. Os dez lotes tinham até 128 pares. Um segundo cenário removeu os alvos com índice divisível por cinco, contando do zero, depois da permutação. Cada pedido teve até 120 s, 3 500 MiB, duas threads e 36 passos. O mesmo armazenamento isolado continha E5 e MiniLM. A execução rodou a ordem dos métodos. Houve 120 controlos de exclusão dos dois modelos, sem execução, e 108 verificações de paridade nos dois idiomas e na CLI. A [medição](results/assignment.json) separa a latência de análise do tempo total com auditoria.

| Método | Certos / aceites | Precisão | Cobertura | F1 | ms por acerto | Certos / aceites com faltas | Falsas ligações a partir das 196 frases sem par |
|---|---:|---:|---:|---:|---:|---:|---:|
| Jaccard | 225/236 | 95,34% | 24,69% | 0,378 | 0,18 | 190/209 | 10 |
| E5 | 775/791 | 97,98% | 82,74% | 0,887 | 40,48 | 626/642 | 6 |
| MiniLM | 688/708 | 97,18% | 74,06% | 0,827 | 45,57 | 547/569 | 13 |
| Média | 728/747 | 97,46% | 78,14% | 0,855 | 86,00 | 583/605 | 13 |
| Consenso | 391/391 | 100% | 40,90% | 0,581 | 162,95 | 315/315 | 0 |
| Cascata | 823/834 | 98,68% | 87,24% | 0,920 | 78,03 | 655/674 | 12 |
| Atribuição global | 787/788 | 99,87% | 82,43% | 0,903 | 82,31 | 630/632 | 1 |

A cobertura divide as ligações aceites pelas 956 entradas, mesmo quando só há 760 alvos. O F1 usa duas vezes o número de acertos dividido pela soma das ligações aceites e dos alvos. O custo de Jaccard considera a função local. Os outros custos incluem o transporte MCP. As medidas são descritivas, com três aplicações e carga concorrente durante parte do ensaio.

A [auditoria dos pares exatos](results/assignment-effect.json) separa erros na mesma origem de erros na mesma ligação. No cenário completo a atribuição global eliminou dez das onze ligações erradas da cascata. Acrescentou três acertos e deixou 39 acertos da cascata por preencher. Face ao E5 ganhou 80 e perdeu 68. Com alvos em falta manteve 620 dos 628 acertos que continuavam possíveis e encontrou mais dez. A precisão com faltas ficou em 99,68% com 66,11% de cobertura.

A análise posterior de custo atribui uma unidade a cada abstenção quando o par existe e zero quando falta. Cada ligação errada custa um valor variável. Nos catálogos completos, a cascata teve 122 abstenções com par e 11 erros. A atribuição global teve 168 e um erro. O custo é igual quando um erro vale 4,6 revisões. Com faltas, os totais foram 98 e 19 contra 129 e dois, com equilíbrio em 31/17, cerca de 1,82. Entre os sete métodos, o consenso passa a minimizar esta perda a partir de 397 revisões por erro nos catálogos completos e 158 com faltas. Estes intervalos variam por aplicação e ignoram o custo de computação. A medição posterior não entra no planeador.

**Decisão de revisão**. Nos catálogos completos, a cascata superou os cinco controlos com modelos em F1 nas três aplicações, preservou a cobertura e passou o limiar individual de precisão. O controlo lexical corre fora do MCP e também ficou abaixo em F1. Os [diagnósticos ligados à candidatura](readiness.md#diagnósticos-das-candidaturas-em-revisão) mostram precisão com faltas de 97,25% em GNOME Contacts e 96,74% em Konsole. A cascata também falhou o limiar na campanha anterior. A atribuição global sacrifica cobertura e perdeu em F1 nas três aplicações face à cascata. A equipa continua experimental. O próximo teste deve distinguir, antes de mostrar uma ligação, o custo de ligar o par errado do custo de deixar uma entrada para revisão. Os cenários com faltas nunca contam como origens adicionais.

### Q01 · Reavaliar a decisão de alertar com histórico

A [repetição](results/peak-replay.json) usa as previsões de picos já seladas em [Appliances](results/q01-appliances.json) e [Household](results/q01-household.json). O [avaliador](peak_replay.py) percorre blocos consecutivos de seis horas, ignora os intervalos indisponíveis e reinicia o histórico por origem e ano da avaliação Household. Só considera os 28 dias anteriores. Com menos de quatro exemplos usa a previsão pontual. Quando há histórico suficiente, alerta se o número de exemplos com excesso multiplicado pelo custo de omissão ultrapassa o número sem excesso. Cada falso alarme custa uma unidade.

| Método | Appliances 1 | 5 | 20 | Household 1 | 5 | 20 |
|---|---:|---:|---:|---:|---:|---:|
| Nunca alertar | 99 | 495 | 1 980 | 832 | 4 160 | 16 640 |
| Alertar sempre | 337 | 337 | 337 | 2 064 | 2 064 | 2 064 |
| Pico previsto | 95 | 359 | 1 349 | 759 | 3 119 | 11 969 |
| Limite superior da banda | 206 | 250 | 415 | 1 247 | 1 391 | 1 931 |
| Frequência histórica | 100 | 341 | 356 | 854 | 1 858 | 2 172 |
| Frequência no mesmo horário | 98 | 261 | 263 | 731 | 1 423 | 2 104 |
| Erros históricos aplicados ao pico | 98 | 245 | 303 | 749 | 1 542 | 2 135 |
| Erros no mesmo horário | 92 | 263 | 300 | 757 | 1 522 | 1 984 |
| Até 28 picos previstos mais próximos | 100 | 255 | 319 | 749 | 1 589 | 1 961 |

As 436 e 2 896 janelas reproduziram todos os custos da previsão pontual e do limite superior dos relatórios originais. A melhor regra mudou com a origem e o preço da omissão. O cálculo posterior usa previsões já conhecidas. Não acrescenta execuções MCP ao registo nem altera a política de produção.

### Q01 suplementar · Alertas com custos definidos antes da prova

O [plano](energy-transfer-plan.json) fixou os dados, o motor, os preços e o orçamento antes de gerar as previsões. Em cada série das [duas origens](access-060.md#alertas-de-capacidade-em-duas-origens-novas), a capacidade é a 798.ª observação por ordem crescente das primeiras 840 horas. A cada seis horas o cliente fornece as últimas 840. A decisão cobre um excesso estrito em qualquer passo do horizonte. As três zonas de Tétouan formam uma única unidade para reamostragem. O [resultado](results/energy-transfer.json) cobre todas as 5 268 janelas após o aquecimento, sem sobreposição entre horizontes da mesma série.

A referência `capacity_cost` escolhe uma previsão por custo no mesmo horário. O modo `capacity_alert` mantém a previsão de dois especialistas e escolhe entre dez regras de alerta pelo custo acumulado nas 112 janelas anteriores. A omissão custa cinco vezes o falso alarme. As duas variantes dispuseram do mesmo limite por pedido. Os 10 536 pedidos principais produziram resultados com rasto. As 288 comparações com CLI e `ask` PT/EN coincidiram e os 96 pedidos críticos foram recusados antes de executar. Em quatro processos concorrentes, o p95 de `analyze` foi de 374–375 ms para a nova variante e 361 ms para a referência. A primeira também calculou cenários com preços 1 e 20. Os quatro registos diretos contabilizam apenas o preço principal.

| Origem e modo | Excederam | Alertas certos | Falsos alarmes | Omissões | Precisão dos alertas | Excedências detetadas | Exatidão global | Custo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Tétouan · referência | 875/3 948 | 815 | 80 | 60 | 91,06% | 93,14% | 96,45% | 380 |
| Tétouan · novo | 875/3 948 | 839 | 154 | 36 | 84,49% | 95,89% | 95,19% | 334 |
| Siderurgia · referência | 11/1 320 | 1 | 9 | 10 | 10,00% | 9,09% | 98,56% | 59 |
| Siderurgia · novo | 11/1 320 | 2 | 21 | 9 | 8,70% | 18,18% | 97,73% | 66 |

Todas as janelas receberam decisão. O registo avalia a precisão de cada alerta positivo. Na siderurgia a referência acerta em 98,56% das janelas apesar de omitir dez dos onze eventos. Usar a exatidão global como critério de promoção ocultaria esta falha.

Em Tétouan a mudança corrigiu 45 erros e introduziu 95. Reduziu as omissões em 24 e aumentou os falsos alarmes em 74. Na siderurgia corrigiu seis erros e introduziu 17. A redução conjunta de 39 unidades corresponde a 0,0074 por janela. O intervalo descritivo de 95% ficou entre −0,0053 e +0,0117 por janela ao reamostrar origens inteiras 2 000 vezes. Só há duas origens. O erro absoluto médio do pico passou de 818,01 para 772,19 em Tétouan e de 63,37 para 66,38 na siderurgia, em unidades diferentes.

| Custo por origem e preço de omissão | Nunca | Pico | Banda superior | Análogo | Erros históricos | Erros no mesmo horário | Escolha adaptativa |
|---|---:|---:|---:|---:|---:|---:|---:|
| Tétouan · 1 | 875 | 131 | 343 | 125 | 132 | 135 | 127 |
| Tétouan · 5 | 4 375 | 367 | 383 | 357 | 271 | 296 | 334 |
| Tétouan · 20 | 17 500 | 1 252 | 533 | 1 227 | 488 | 475 | 683 |
| Siderurgia · 1 | 11 | 25 | 354 | 17 | 25 | 25 | 18 |
| Siderurgia · 5 | 55 | 61 | 358 | 53 | 123 | 189 | 66 |
| Siderurgia · 20 | 220 | 196 | 373 | 188 | 373 | 393 | 189 |

Os controlos reutilizam as previsões. Ao excluir apenas a banda da seleção, o custo a preço cinco caiu para 326 e 56. Ao excluir o pico pontual caiu para 328 em Tétouan e subiu para 72 na siderurgia. A análise mede a contribuição para a decisão, sem poupança de execução. Os resultados de cada regra isolada impedem atribuir uma vantagem geral à equipa.

A [reconstrução escalar](results/energy-audit.json) refez o cálculo a partir das mesmas séries horárias. Reproduziu 15 804 escolhas e alertas, 158 040 votos e 158 040 custos históricos. O maior desvio absoluto das previsões foi inferior a 1,46 × 10⁻¹¹. Esta auditoria verifica a implementação. A qualidade preditiva mede-se contra as observações seguintes.

A [análise posterior de conflitos](results/energy-conflicts.json) encontrou dez janelas de Tétouan onde o alerta desapareceu ao subir o preço de omissão, quatro entre 1 e 5 e seis entre 5 e 20. O vencedor mudava com o preço. Remeter essas dez janelas para revisão deu 84,90% de precisão em 99,75% de janelas decididas. Exigir também acordo dos dois previsores deu 94,90% em 94,76% das janelas. Exigir unanimidade deu 639 acertos em 654 alertas (97,71%), com 56,18% de janelas decididas e 73,03% dos eventos detetados. Na siderurgia a unanimidade deixou 389 janelas para revisão e nenhum alerta positivo, pelo que a precisão ficou indefinida. Os votos correlacionados não fornecem verificação independente. Nenhuma destas regras cumpre os critérios de promoção.

### Seleção por Brier nas mesmas janelas

Na [repetição retrospetiva](results/energy-stability.json) o motor manteve os dois previsores, as dez regras e as 112 janelas de histórico. A opção `inputs.alert_selector="brier"` escolhe uma única regra pela média dos erros quadráticos entre a fração estimada de excedências e o desfecho binário. Um voto binário usa probabilidade zero ou um. O preço só afeta a decisão final dessa regra. Ao aumentar o preço relativo da omissão, o lado esquerdo da condição de alerta só pode aumentar em relação ao lado direito. A seleção permanece igual mesmo entre pedidos separados com os mesmos dados.

O [avaliador](energy_stability.py) verificou as 52 680 pontuações contra o cálculo escalar. O maior desvio foi inferior a 5,56 × 10⁻¹⁷. As previsões pontuais coincidiram com as seladas. Cada um dos 15 804 sinais coincidiu com o voto da regra selecionada no arquivo original. As dez inversões passaram a zero.

| Origem | Preço | Custo anterior | Custo Brier | Acertos recuperados | Acertos perdidos | Precisão Brier | Eventos detetados |
|---|---:|---:|---:|---:|---:|---:|---:|
| Tétouan | 1 | 127 | 127 | 15 | 15 | 92,50% | 814/875 |
| Tétouan | 5 | 334 | 321 | 55 | 34 | 86,47% | 837/875 |
| Tétouan | 20 | 683 | 757 | 63 | 61 | 78,18% | 849/875 |
| Siderurgia | 1 | 18 | 15 | 4 | 1 | 16,67% | 1/11 |
| Siderurgia | 5 | 66 | 60 | 8 | 2 | 11,76% | 2/11 |
| Siderurgia | 20 | 189 | 229 | 30 | 32 | 4,17% | 3/11 |

Com preço cinco, a alteração diminuiu os falsos alarmes de 154 para 131 em Tétouan e de 21 para 15 na siderurgia. Em Tétouan perdeu duas deteções. Na siderurgia voltou a falhar nove eventos e permaneceu acima do custo de nunca alertar (55). Com preço vinte agravou o custo em ambas as origens. As 5 268 janelas receberam decisão. Estes dados já tinham sido avaliados quando se definiu a alternativa. Trata-se de uma verificação de componente, sem medição adicional de desempenho por stdio nem novos registos de qualificação. A escolha por custo continua disponível e assinala inversões entre os cenários pedidos.

## Verificação independente de relatórios de alertas

O [consumidor de relatórios](results/report-audit.json) recebeu apenas população, número de eventos, alertas, preço de omissão e custo de cada uma das 136 configurações. Resolveu um sistema linear por configuração em risco crítico. A substituição racional e a conferência com as células reservadas confirmaram as 136 matrizes de confusão. As 136 execuções com apenas um passo foram recusadas. Quatro tabelas contraditórias também foram recusadas.

A segunda tarefa verifica os quantis da distribuição beta da precisão condicional com prior uniforme. O limite é de 1 a 1 024 alertas. Quatro configurações sem alertas e duas acima do limite ficaram visíveis no denominador. As 130 verificações elegíveis passaram a comparação com a soma binomial independente, com desvio máximo de 3,01 × 10⁻¹⁴ na função de distribuição. As 130 tentativas em risco crítico foram recusadas. Os dois cálculos tiveram 24 conferências de paridade por CLI e em PT e EN. As configurações partilham séries e observações. A concordância numérica não atesta a precisão de alertas futuros.

## Auditoria de instalação por um consumidor local

O [relatório de descritores](results/manifest-audit.json) regista 528 chamadas principais. Os 130 ficheiros forneceram 577 campos, incluindo 187 ocorrências de `Tag`. Todas as contagens coincidiram. A comparação encontrou zero alterações entre as cópias originais e instaladas. Localizou também as 130 substituições individuais feitas em memória. Em cada idioma o consumidor filtrou e ordenou a tabela, conservando os índices originais e os empates. As quatro consultas devolveram 41, 89, 42 e 50 linhas, respetivamente. As 260 verificações conjuntas de campos e contagens passaram. A autorização revogada e a consulta sem resultados produziram recusas. A prova limita-se aos metadados WHEEL de topo.

## Resumos monetários em português e inglês

Os [exemplos EN 16931](access-060.md#exemplos-de-faturação-em-duas-sintaxes) contêm 16 faturas UBL e 15 CII, com apenas 18 resumos monetários distintos. O cliente produz linhas com subtotal após ajustes, imposto quando explícito na moeda do documento, total, adiantamento e saldo. A extração do XML pertence ao cliente. O MCP recebe texto com rótulos conhecidos. A prova não mede OCR, validação fiscal ou leitura direta de XML.

| Modo | Completas corretas | Parciais corretas | Recusadas | Completas incorretas |
|---|---:|---:|---:|---:|
| [Leitura habitual](results/invoice.json) | 13 | 1 | 17 | 0 |
| [Código explícito](results/invoice-currency.json) | 29 | 2 | 0 | 0 |

Os números são por idioma e coincidem entre `analyze` e `ask`. Dos 14 documentos em EUR, um não indicava o imposto. A leitura habitual recusou os 9 em DKK, 4 em NOK, 3 em SEK e 1 em HUF. Na repetição emparelhada houve 16 recuperações sem perda, com 16 de 18 resumos distintos completos. O imposto em falta ficou por resolver em dois exemplos. A mudança mantém o código indicado pelo consumidor como condição explícita.

A prova inicial recusou 248 alterações. Em 136 delas a própria moeda já impedia a leitura. A repetição com os dois modos recusou 496 alterações, 62 códigos esperados errados e 124 pedidos de risco crítico. Passaram dez verificações de CLI na repetição e oito na primeira execução. Os exemplos, idiomas e transportes repetidos não são origens independentes. Apenas a primeira execução entra no registo, em desenvolvimento.

## M02 · Pesquisa por imagem e complementaridade

O [ensaio de pesquisa](results/image-index.json) mede a semelhança entre conjuntos de categorias anotadas nas 256 consultas. Cada uma compara a fotografia com as outras 255. O ganho é o índice de Jaccard, com desconto logarítmico e normalização pela melhor ordem possível. As sete consultas sem outra imagem relevante contam zero. Sem a classe `person`, passam a nove. A primeira posição é um acerto se partilhar pelo menos uma categoria.

| Ordenação | nDCG@10 | Acertos / respostas | Ganhos e perdas face ao CLIP na primeira posição | nDCG@10 sem pessoa |
|---|---:|---:|---:|---:|
| Ordem por hash | 0,181 | 139/256 | +14 e −87 | 0,061 |
| CLIP | 0,564 | 212/255 | referência | 0,498 |
| Categorias do YOLOS | **0,726** | 230/251 | +27 e −9 | 0,668 |
| Fusão por posições recíprocas | 0,721 | **234/255** | +28 e −6 | **0,670** |
| Reordenação dos dez primeiros do CLIP | 0,612 | 231/255 | +23 e −4 | 0,545 |

A fusão melhorou a ordenação do CLIP em 219 consultas, piorou 21 e empatou 16. Os dois erraram em conjunto na primeira posição em 16 casos. Sem a classe pessoa a fusão passou de 187 para 214 acertos face ao CLIP. Na métrica principal com todas as classes, o detetor isolado continua à frente da equipa. A definição de relevância favorece quem conhece o vocabulário de objetos da própria prova.

Houve 255 vetores e 254 deteções não vazias. O custo observado em 255 chamadas por método foi 194,04 s e 331,70 s, respetivamente. A [interrupção](access-060.md#pesquisa-visual-nos-originais-de-m02) impede declarar o custo total. Passaram oito exclusões e 24 verificações de paridade. O registo separa as duas taxas de entrega das métricas do consumidor. Esta repetição de dados de M02 fica excluída de promoção.

## Encontrar uma implementação pela documentação

O [consumidor de pesquisa de funções](results/api-search.json) começou com 88 funções de Jinja2 e 28 de Packaging após os filtros. Cada um dos dois blocos inclui oito de cada biblioteca. O pedido é o primeiro parágrafo da documentação inglesa, sem o nome literal da função. Os candidatos são implementações reconstruídas por árvore sintática sem comentários, decoradores ou o bloco inicial de documentação. Os nomes continuam no código. Um empate no primeiro lugar não recebe crédito.

| Método | Jinja2 / 16 | Packaging / 16 | Acertos / respostas | Acertos ganhos e perdidos face a mMARCO |
|---|---:|---:|---:|---:|
| BM25 | 10 | 12 | 22/32 | +0 e −7 |
| E5 | 13 | 16 | 29/32 | +1 e −1 |
| Jina para código | 15 | 15 | 30/32 | +2 e −1 |
| mMARCO | 14 | 15 | 29/32 | referência |
| Pesquisa cooperativa com BM25 e E5 | 12 | 13 | 25/29 | +0 e −4 |
| Fusão de mMARCO e Jina por posição | 14 | 14 | 28/30 | +0 e −1 |
| Concordância entre mMARCO e Jina | 14 | 14 | 28/29 | +0 e −1 |

A regra de concordância conservou um erro partilhado. A sua precisão de 96,55% entre respostas ainda fica abaixo de 98%. Os cálculos do consumidor sobre vetores usam lotes de 16. Quatro chamadas a Jina consumiram 7,29 s e quatro a E5 consumiram 11,26 s. As 32 chamadas a mMARCO levaram 113,01 s e as 32 de pesquisa cooperativa 103,49 s. Os tempos por lote não representam a latência de uma consulta interativa.

Com o nome explícito, a pesquisa literal encontrou a posição exata das 32 definições em 0,16 s no conjunto, sem modelos. Com apenas a descrição e duas categorias, a classificação identificou a biblioteca em 17/32 casos. A leitura de texto, a pesquisa exata e a avaliação vetorial são objetivos diferentes. O registo conta 136 chamadas diretas em seis contratos e conserva os resultados das ordenações sem os tratar como autorizações automáticas. Os 12 controlos de exclusão ficam separados.

### O desequilíbrio depende da ordem das categorias?

O [diagnóstico de categorias](results/api-categories.json) inverteu a ordem das duas opções. Nenhuma previsão mudou. Em ambas as ordens, a primeira categoria original, Jinja2, foi escolhida 31 vezes. A posição das opções não explica o desequilíbrio observado nesta amostra. A influência da redação das próprias categorias continua por medir.

Cada codificador comparou depois as descrições de um bloco com as 16 do outro bloco. A categoria com maior média dos oito cossenos recebeu a proposta. Os exemplos de uma consulta nunca incluem a sua própria descrição. A segunda experiência dispõe de exemplos rotulados adicionais e usa dados conhecidos.

| Estratégia | Jinja2 | Packaging | Corretas / propostas | Cobertura |
|---|---:|---:|---:|---:|
| Classificação por dois rótulos, ordem invertida | 16/16 | 1/16 | 17/32 | 100% |
| E5 com exemplos | 7/16 | 16/16 | 23/32 | 100% |
| Jina com exemplos | 11/16 | 15/16 | 26/32 | 100% |
| Concordância dos codificadores | 6/10 | 15/15 | 21/25 | 78,13% |

A concordância ainda errou quatro vezes, todas em Jinja2. A precisão de 84% e a assimetria entre bibliotecas impedem recomendar decisões automáticas. Os três métodos individuais consumiram respetivamente 62,17 s, 9,15 s e 5,06 s em inferência observada, com 32 pedidos individuais de classificação e quatro lotes por codificador.

## Custo de uma tradução errada

A [comparação fixada antes da execução](link-cost-plan.json) cobre 1 383 mensagens EN → PT após exclusão de textos de nove catálogos anteriores. São 586 mensagens da Calculadora do GNOME, 509 do GNU tar e 288 do Ark. Cada uma tem tradução disponível na prova principal. Uma segunda passagem retira 284 traduções. Um erro custa dez unidades e uma fonte sem ligação custa uma quando havia tradução. A abstenção em fonte sem alvo custa zero. O preço é uma hipótese de avaliação. A métrica registada divide a perda pelo número de fontes em cada aplicação.

| Método | Certas / aceites | Custo total | Com faltas, certas / aceites | Custo com faltas | Falsas ligações nas 284 sem tradução |
|---|---:|---:|---:|---:|---:|
| Abstenção em todas | 0/0 | 1 383 | 0/0 | 1 099 | 0 |
| Referência lexical | 317/337 | 1 246 | 255/280 | 1 074 | 5 |
| E5 | 1 200/1 205 | 228 | 963/978 | 283 | 12 |
| MiniLM | 1 078/1 093 | 440 | 874/888 | 358 | 7 |
| Média dos cossenos | 1 138/1 145 | 308 | 920/932 | 295 | 8 |
| Consenso estrito | 708/708 | 675 | 577/577 | 522 | 0 |
| Cascata | 1 264/1 269 | **164** | 1 011/1 023 | 205 | 9 |
| Atribuição global | 1 212/1 212 | 171 | 968/971 | **161** | 3 |

Os [resultados originais](results/link-cost.json) e a [auditoria linha a linha](results/link-cost-audit.json) coincidem. Com todos os alvos a cascata empatou com E5 na Calculadora (85), ganhou no tar (33 contra 62) e perdeu para a atribuição global no Ark (46 contra 37). As 18 medições diretas nos catálogos completos passaram os critérios individuais. Nenhuma das seis alternativas superou todos os controlos nas três origens. As 30 comparações ordenadas com esta métrica não sustentam outra candidatura.

A atribuição global eliminou os cinco erros da cascata nos catálogos completos, recuperou sete acertos e perdeu 59. Custou 152,18 s no total de análise, contra 148,02 s na cascata e 75,03 s com E5. Cada uma destas durações agrega os 12 blocos. Quando o custo de uma ligação errada ultrapassa 11,4 vezes o de uma omissão, a atribuição global passa a minimizar a perda conjunta nestes dados.

Na perturbação com faltas, a atribuição global custou 94, 30 e 37, contra 124, 43 e 38 da cascata. Evitou nove erros da cascata, partilhou três, recuperou quatro acertos e perdeu 47. As coberturas sobre todas as fontes foram 70,21% e 73,97%, respetivamente. A mudança de vencedor depende de quanto custa errar. A cascata minimiza a perda conjunta até 46/9, a atribuição global entre 46/9 e 391/3 e o consenso estrito a partir de 391/3. Nos limites há empate. A vantagem por fonte da atribuição sobre a cascata a preço dez teve intervalo descritivo de 0,0035 a 0,0512 ao reamostrar aplicações. São apenas três origens conhecidas e o ensaio com faltas é diagnóstico. O E5 ficou abaixo do limiar de precisão no Ark perturbado, com 96,39%. Os pesos e as políticas habituais permanecem inalterados.

## Alinhamento adaptativo em três aplicações novas

A [calibração](../docs/implementation-060.md#seleção-por-custo-de-uma-ligação-falsa) ficou fechada antes das primeiras previsões. O [plano](adaptive-plan.json) reservou GNOME Clocks, GNU grep e KDialog. Dos 378 registos iniciais, 230 ficaram elegíveis. Excluímos 91 repetições de qualquer dos lados de doze catálogos anteriores, 28 ambiguidades, 25 identidades e quatro plurais. Cada aplicação constituiu uma origem, com um bloco completo e outro sem os alvos de índices divisíveis por cinco. Na segunda vista faltam 47 dos 230 alvos. Trata-se de uma perturbação emparelhada.

O [resultado](results/adaptive.json) foi calculado depois de selar os 48 blocos de previsões. No custo principal, uma ligação errada custa dez e uma tradução disponível sem proposta custa um. Uma ligação errada paga apenas o erro. Uma abstenção com tradução ausente custa zero. O preço dez é o valor enviado ao MCP. Os outros preços dos mesmos pares servem para análise de sensibilidade.

| Método | Acertos / aceites completos | Perda | Acertos / aceites com faltas | Perda com faltas | Análise completa em s |
|---|---:|---:|---:|---:|---:|
| Abstenção geral | 0/0 | 230 | 0/0 | 183 | — |
| Jaccard recíproco | 41/42 | 198 | 35/37 | 166 | 0,02 |
| E5 | 150/155 | 125 | 124/131 | 124 | 17,65 |
| MiniLM | 155/162 | 138 | 126/132 | 113 | 18,46 |
| Média | 164/173 | 147 | 135/141 | 103 | 35,40 |
| Consenso estrito | 74/74 | 156 | 62/62 | 121 | 35,41 |
| Cascata | 179/187 | 123 | 149/155 | 90 | 34,81 |
| Atribuição global | 159/160 | **80** | 132/134 | 69 | 36,35 |
| Adaptativo | 164/166 | 84 | 138/140 | **63** | 35,64 |

A [auditoria](results/adaptive-audit.json) reconstruiu os pares adaptativos a partir do consenso, E5, cascata e atribuição global. Com os catálogos completos, as seis propostas adicionais face à atribuição global deram cinco acertos e um erro. A perda aumentou quatro unidades. Com alvos em falta, as seis propostas adicionais foram corretas. Nenhuma das 47 mensagens sem tradução recebeu uma ligação adaptativa. Face à cascata, o adaptativo evitou seis erros e perdeu 15 acertos nos blocos completos. Na perturbação evitou quatro erros e perdeu 11 acertos.

| Origem | Elegíveis | Acertos / aceites | Precisão | Cobertura | Acertos / aceites com faltas | Precisão com faltas | Cobertura com faltas |
|---|---:|---:|---:|---:|---:|---:|---:|
| GNOME Clocks | 119 | 74/76 | 97,37% | 63,87% | 61/63 | 96,83% | 52,94% |
| GNU grep | 56 | 51/51 | 100% | 91,07% | 41/41 | 100% | 73,21% |
| KDialog | 55 | 39/39 | 100% | 70,91% | 36/36 | 100% | 65,45% |
| Total | 230 | 164/166 | 98,80% | 72,17% | 138/140 | 98,57% | 60,87% |

Os dois erros iniciais em GNOME Clocks dividem-se entre a atribuição global e a recuperação por média centrada confirmada pelo E5. Os dois erros com faltas vieram da atribuição global. A projeção retrospetiva do preço 53 retiraria o segundo tipo de ligação. Restariam 159 acertos em 160 propostas iniciais e 132 em 134 com faltas. Com preço 110 só sobreviveriam os 74 e 62 consensos estritos. Estes números resultam da filtragem dos pares selados e não medem o tempo de uma nova execução. A diferença descritiva de perda por mensagem a favor do adaptativo face à atribuição global ficou entre −0,0588 e +0,0545 no cenário principal, ao reamostrar as três origens. O limite inferior foi zero na perturbação.

Os 42 blocos com modelos coincidiram em `analyze`, `ask` PT/EN e CLI. Nos seis blocos adaptativos confirmaram-se as 24 recusas antes de carregar modelos por falta de passos, exclusão de cada codificador e risco crítico. O caso mais demorado consumiu 591,10 s dos 1 200 s permitidos, incluindo as duas vistas, os controlos e o avaliador. O modo adaptativo custou 217,3 ms por acerto na vista completa e 247,7 ms com faltas. O pico registado foi 1 202 876 KiB. As aplicações correram em paralelo e as duas vistas têm entradas distintas. A experiência não separa o efeito de aquecimento.

**Decisão.** A precisão agregada esconde a falha no GNOME Clocks. Nenhum modo venceu todos os controlos nas três origens. Preservámos o modo recíproco por defeito, sem alteração de pesos, perfil ou limiares. Uma nova comparação deve separar ambiguidades da tradução de ausências de alvo, com aplicações ainda intactas e igual número de candidatos dos dois lados.

### Referências sem modelos

A [auditoria de referências](readiness.md#referências-do-avaliador) compara o mesmo plano, avaliador, orçamento e população, incluindo referências calculadas fora do MCP. O consenso estrito passou individualmente em Findutils e Diffutils. O seu F1 ficou 0,0294 e 0,1293 abaixo da referência lexical, respetivamente. A precisão individual deixa de fora a quantidade de trabalho que fica por resolver. As comparações com referências externas são descritivas e não contam como repetições do motor.

## Traduções em falta com listas de igual tamanho

O [novo plano](distractors-plan.json) manteve os modelos, a calibração, o custo dez e os controlos. A partir de 307 registos, ficaram 189 mensagens de origem e 153 traduções disponíveis nas duas vistas. A primeira lista de destino tinha também 36 alternativas da mesma aplicação sem origem correspondente. Com isto, contar linhas deixa de revelar que faltam traduções. A segunda vista retirou exclusivamente essas 36 alternativas. O avaliador acompanhou os mesmos identificadores e a mesma ordem relativa. Os [resultados originais](results/distractors.json) distinguem a lista de candidatos da população com tradução disponível.

| Método | Acertos / aceites com alternativas | Custo | Ligações a alternativas | Acertos / aceites sem alternativas | Custo |
|---|---:|---:|---:|---:|---:|
| Abstenção geral | 0/0 | 153 | 0 | 0/0 | 153 |
| Jaccard recíproco | 26/36 | 219 | 4 | 29/35 | 178 |
| E5 | 127/130 | 53 | 1 | 129/132 | 51 |
| MiniLM | 111/122 | 145 | 4 | 114/123 | 123 |
| Média | 118/127 | 120 | 4 | 121/126 | 80 |
| Consenso estrito | 54/54 | 99 | 0 | 60/60 | 93 |
| Cascata | 134/140 | 75 | 3 | 134/138 | 57 |
| Atribuição global | 125/126 | 38 | 1 | 129/129 | 24 |
| Adaptativo | **131/132** | **32** | 1 | **132/132** | **21** |

O adaptativo teve a menor perda total nas duas vistas. Na principal reduziu o custo da atribuição global de 6 para 5 em GNOME Connections, de 14 para 12 no GNU gettext-runtime e de 18 para 15 em KEditBookmarks. Recuperou seis traduções sem acrescentar erros face à atribuição global. No gettext-runtime empatou com E5 e perdeu para a cascata, que teve custo 11. A vantagem sobre a atribuição global não demonstra superioridade sobre todas as alternativas.

| Origem | Elegíveis | Alvos verdadeiros | Certas / aceites com alternativas | Precisão | Cobertura |
|---|---:|---:|---:|---:|---:|
| GNOME Connections | 59 | 48 | 43/43 | 100% | 72,88% |
| GNU gettext-runtime | 46 | 37 | 35/36 | 97,22% | 78,26% |
| KEditBookmarks | 84 | 68 | 53/53 | 100% | 63,10% |
| Total | 189 | 153 | 131/132 | 99,24% | 69,84% |

A [reconciliação por mensagem](results/distractors-audit.json) encontrou 130 acertos comuns. Ao acrescentar alternativas, o adaptativo perdeu dois acertos por abstenção, recuperou um e aceitou uma ligação entre uma origem sem tradução e uma alternativa sem origem. Esse último erro foi cobrado uma vez. Veio da etapa de atribuição global no gettext-runtime. A recuperação adicional pela média centrada confirmada por E5 acertou as seis propostas. Em KEditBookmarks a troca entre uma perda e uma recuperação preservou os totais. Os erros de emparelhamento evidenciam que um resultado estável para a otimização global pode corresponder a uma tradução inexistente.

A análise adaptativa demorou 33,02 s na primeira vista, com 252,1 ms por acerto e pico de 1 202 956 KiB. O E5 isolado demorou 16,98 s. Na segunda vista o adaptativo demorou 29,30 s. As 42 execuções com modelos coincidiram com PT, EN e CLI. Os 24 controlos de recusa adaptativa passaram. O caso mais demorado, incluindo ambas as vistas e controlos, consumiu 502,78 s dos 1 200 s fixados. A ordem das vistas e a concorrência entre aplicações impedem atribuir a diferença temporal apenas ao tamanho das listas.

**Decisão.** A precisão agregada de 99,24% tem intervalo descritivo de 97,22% a 100% por reamostragem das três aplicações. No GNU gettext-runtime ficou abaixo de 98%. Manter o modo experimental. Uma revisão futura terá de testar a abstenção em pares sem contraparte, com exemplos novos e controlo das ligações corretas que se perderiam. Não alterar os limites à luz desta avaliação.

### Quando uma média esconde uma falha

O [quadro de taxas](results/alignment-rates.json) conserva cada estudo e cada vista em separado. Em dez combinações de método e vista a precisão conjunta atingiu 98% e pelo menos uma das três origens falhou o limiar. Nas listas de igual tamanho isso aconteceu tanto na atribuição global como no adaptativo. Sem aceites a precisão fica indeterminada. Se faltar o denominador em alguma origem, o intervalo fica por estimar. O [cálculo](alignment_rates.py) usa 2 000 reamostragens de aplicações inteiras e a semente do protocolo. Três origens deixam incerteza substancial. Uma vista de diagnóstico não acrescenta uma replicação.

### Quando as listas não têm traduções em comum

A [exploração](results/abstention-dev.json) voltou a usar nove aplicações já avaliadas. Em cada um dos 13 blocos de desenvolvimento, duas metades alternadas forneceram as origens e apenas as traduções da metade oposta. Entre 1 113 origens sem tradução, o método adaptativo produziu 255 ligações falsas, o consenso estrito produziu 31 e o filtro local isolado deixou passar 178. A concordância de dois modelos pode surgir por acaso quando faltam traduções.

O [filtro opcional de sobreposição](../docs/engine.md#when-two-lists-might-have-no-translations-in-common) exige um número mínimo de pares estritos no bloco e verifica o apoio local de cada ligação. Os limiares foram escolhidos depois de observar os erros. O [ensaio com matrizes guardadas](results/guard-replay.json) substituiu progressivamente candidatos sem correspondência por traduções verdadeiras, com o mesmo tamanho de lista. As percentagens indicam a fração pretendida. O arredondamento e as metades ímpares explicam a diferença para o número real de traduções disponíveis.

| Fração | Traduções disponíveis | Blocos recusados / 26 | Adaptativo · certas e erradas | Com filtro · certas e erradas | Perda antes → depois |
|---:|---:|---:|---:|---:|---:|
| 0% | 0 | 26 | 0 e 255 | 0 e 0 | 2 550 → 0 |
| 25% | 268 | 16 | 226 e 172 | 98 e 48 | 1 758 → 649 |
| 50% | 548 | 0 | 475 e 93 | 466 e 56 | 998 → 641 |
| 75% | 820 | 0 | 708 e 40 | 701 e 20 | 504 → 316 |
| 100% | 1 106 | 0 | 971 e 9 | 959 e 6 | 216 → 201 |

Cada erro custa dez e cada abstenção com tradução disponível custa um. Uma ligação errada conta uma vez. As vistas reutilizam as mesmas origens. As seis aplicações dos dois ensaios adaptativos anteriores, incluindo as vistas com faltas, passaram de 565 acertos em 570 ligações para 555 em 555. Nas três aplicações mais antigas com listas completas, a perda subiu de 148 para 154. Estas observações são de desenvolvimento e mostram o risco de perder ligações úteis.

### Ensaio em três novas aplicações

O [plano](overlap-restart-plan.json) preserva as duas vistas do [plano original](overlap-plan.json) após uma [interrupção sem pontuação](access-060.md#alinhamento-com-sobreposição-parcial-ou-nula). Dos 330 registos iniciais, 220 entraram nas partições. Na vista principal, as duas listas têm o mesmo tamanho e há 150 correspondências possíveis em 185 origens. A vista de diagnóstico contém 109 origens e 111 candidatos sem uma única tradução correspondente. Os dois conjuntos partilham mensagens. A unidade de repetição é a aplicação.

O [relatório dos nove métodos](results/overlap.json) separa a análise estruturada dos pedidos de controlo. Cada pedido teve até 120 s, 3 500 MiB, duas threads e 36 passos. A aplicação mais demorada consumiu 571,33 s dos 1 200 s do caso. As 48 análises com modelos coincidiram com as 144 repetições em PT, EN e CLI, incluindo as abstenções. Foram observadas 66 recusas de controlo antes de inferência. Os tempos de análise abaixo incluem apenas a primeira chamada estruturada de cada método por aplicação, sob carga concorrente.

| Método | Vista parcial · certas / aceites | Perda | Análise (s) | Sem tradução em comum · falsas / 109 |
|---|---:|---:|---:|---:|
| Lexical | 25/32 | 191 | 0,01 | 17 |
| E5 | 100/112 | 161 | 14,62 | 37 |
| MiniLM | 100/117 | 211 | 15,38 | 37 |
| Média | 105/118 | 167 | 30,27 | 39 |
| Consenso estrito | 41/41 | 109 | 31,67 | 4 |
| Cascata | 109/129 | 231 | 29,88 | 49 |
| Atribuição global | 99/104 | 99 | 29,90 | 27 |
| Adaptativo | 102/108 | 105 | 32,54 | 31 |
| Adaptativo com filtro | 98/103 | 100 | 32,16 | 0 |

A [auditoria por mensagem](results/overlap-audit.json) confirmou que o filtro suprimiu quatro acertos e um erro. Nenhuma ligação mudou de alvo. O custo desceu oito no GNOME Bluetooth, subiu três no sed e manteve-se no KConfigWidgets. A diferença por origem elegível teve intervalo descritivo de −0,151 a +0,048 após reamostrar aplicações. Face ao E5, o filtro recuperou seis acertos, perdeu oito, evitou oito ligações erradas, introduziu uma e manteve quatro erros comuns. Face ao MiniLM, recuperou seis acertos e perdeu oito, com catorze erros evitados, dois novos e três comuns.

| Origem | Com filtro · certas / aceites | Precisão | Pares estritos observados / mínimo na vista sem traduções | Erros evitados nessa vista |
|---|---:|---:|---:|---:|
| GNOME Bluetooth | 25/26 | 96,15% | 1/4 | 9 |
| GNU sed | 47/48 | 97,92% | 2/5 | 13 |
| KConfigWidgets | 26/29 | 89,66% | 1/6 | 9 |

**Decisão.** Na vista parcial a precisão do filtro ficou em 95,15%, com 55,68% de cobertura e 65,33% das traduções disponíveis recuperadas. Houve três ligações falsas nas 35 mensagens sem alvo. A [estimativa por aplicação](results/alignment-rates.json) situa o intervalo descritivo da precisão entre 89,66% e 97,92%. As três origens falharam o limiar individual de 98%. Na vista sem correspondências o motor recusou os três blocos com `insufficient_alignment_support` e evitou as 31 ligações falsas do adaptativo. Sem aceites e sem alvos disponíveis, precisão e recuperação ficam sem estimativa. O filtro continua experimental e opcional. O consenso sozinho também produziu quatro ligações falsas nesta vista. Não promover nenhum dos métodos para uso automático.

## Previsão da procura e interrupções de serviço

O [plano suplementar](mobility-plan.json) separa duas perguntas sobre [dados da UCI](access-060.md#procura-de-bicicletas-e-interrupções-de-serviço). Em Washington e Seul, quantos alugueres haverá em cada dia da próxima semana e haverá algum dia acima da capacidade simulada? Em Seul, olhando retrospetivamente para os alugueres por hora, os alertas coincidem com períodos assinalados como sem funcionamento?

### Previsão e capacidade

A janela móvel tem 84 dias e o período sazonal é sete. As origens avançam uma semana sem sobreposição dos alvos. Washington tem 93 origens com 647 dias de avaliação e Seul tem 41 com 281 dias. Os últimos blocos têm três dias e um dia, respetivamente. Cada dia contribui igualmente para o erro absoluto médio diário. Cada origem contribui igualmente para o erro do pico. Há um alerta se algum valor previsto ultrapassa estritamente o percentil 95 inicial, fixo na posição 80 dos primeiros 84 valores ordenados. Um falso alarme custa um e uma omissão custa cinco. A precisão mede a fração de alertas emitidos que anteciparam um excesso. A cobertura de alertas mede a fração de origens com alerta. A cobertura da banda mede a fração de observações dentro dos limites empíricos.

Foram comparados os cinco modos do MCP, dois controlos simples, os restantes participantes individuais e as equipas sem cada participante. O [avaliador](mobility_score.py) reconstrói fora do servidor as variantes individuais e as ablações. Verifica a previsão, o método, a banda e o alerta originais antes de pontuar essas variantes. A previsão e a decisão de capacidade partilham a execução. O registo separa as métricas dos dois contratos. Somar os tempos dos dois duplicaria o custo. A previsão contínua por si só não tem decisões binárias aceites. A [análise descritiva de custo](readiness.md#erro-de-previsão-e-recursos) preserva essa distinção sem alterar os critérios de promoção.

O [relatório](results/mobility.json) cobre 670 análises da procura e duas de interrupções. Cada uma teve pré-visualização e paridade de resultados com `ask` em PT e EN. A CLI coincidiu nas 22 verificações adicionais. As 22 tentativas críticas foram recusadas sem executar passos. Cada pedido teve um teto de 60 s, 2 048 MiB, uma thread e dois passos para previsão e folga ou 16 para deteção. O caso mais demorado de cada cidade, incluindo arranque e pontuação, ficou em 25,43 s ou menos. A análise das interrupções ficou em 35,47 s. O limite total por caso era de 300 s. As durações são observações locais sob carga concorrente.

| Método | Washington · MAE diário | MAE do pico | Perda dos alertas | Seul · MAE diário | MAE do pico | Perda dos alertas |
|---|---:|---:|---:|---:|---:|---:|
| Último dia | 970,15 | 881,54 | 25 | 6 970,03 | 6 955,02 | 45 |
| Semana anterior | 987,11 | 549,27 | 11 | 7 567,22 | 2 052,93 | 5 |
| Mediana sazonal | 845,08 | 561,59 | 10 | 6 710,67 | 3 073,83 | 10 |
| `rolling` | **804,06** | 713,25 | 20 | **6 306,82** | 5 075,98 | 10 |
| `local` | 833,44 | 692,29 | 20 | 6 470,88 | 5 092,14 | 10 |
| `phase` | 848,80 | 555,61 | 15 | 6 795,94 | 4 814,06 | 15 |
| `phase_peak` | 1 113,98 | 779,53 | 25 | 8 182,60 | 5 805,82 | 15 |
| `capacity_cost` | 939,94 | 615,93 | 11 | 7 338,97 | 2 183,31 | 10 |

**O melhor método depende da pergunta.** O modo habitual `rolling` reduziu o MAE diário face à semana anterior em 70 das 93 origens de Washington e 29 das 41 de Seul. Teve menor erro diário médio do que qualquer participante individual nas duas cidades. Ao retirar a componente de ajuste de nível sazonal, o MAE aumentou 91,1 e 230,4 alugueres por dia. Ao retirar a repetição da semana anterior, o MAE baixou 6,4 e 47,3. A cobertura da banda de `rolling` foi 85,94% e 77,94%, respetivamente. A melhoria da média não se estendeu à previsão do pico. O método da semana anterior teve menor erro do pico em ambas as cidades do que os cinco modos diretos.

**O limite inicial tornou o alerta pouco informativo.** Houve excessos em 92/93 semanas de Washington e 41/41 de Seul, com limites de 2 703 e 8 307 alugueres diários. Os cinco modos atingiram pelo menos 98% de precisão dos alertas em cada cidade. Em Seul não houve semanas negativas para medir a especificidade. Em Washington, `capacity_cost` recuperou duas omissões de `rolling` e introduziu um falso alarme. Em Seul, ambos omitiram os mesmos dois excessos. A [recontagem independente](results/mobility-audit.json) recobrou os totais diários de Washington a partir dos 17 379 registos horários disponíveis. Só 655 dos 731 dias têm 24 registos. Mantivemos o total diário da fonte, sem imputar as horas ausentes.

### Sensibilidade ao limite de procura

A [repetição posterior](results/mobility-sensitivity.json) acrescentou os controlos de alertar sempre e nunca alertar. Para cada semana, o [avaliador](mobility_sensitivity.py) recalculou três percentis dos 84 dias imediatamente anteriores. Também voltou a executar a seleção por custo em cada cenário. A tabela mostra a perda. A alternativa de nunca alertar custa cinco vezes o número de excessos.

| Cidade | Limite | Excessos | Sempre | Semana anterior | `rolling` | `capacity_cost` |
|---|---|---:|---:|---:|---:|---:|
| Washington | Fixo | 92/93 | 1 | 11 | 20 | 11 |
| Washington | P90 móvel | 54/93 | 39 | 77 | 181 | 98 |
| Washington | P95 móvel | 39/93 | 54 | 81 | 156 | 99 |
| Washington | P99 móvel | 14/93 | 79 | 70 | 70 | 72 |
| Seul | Fixo | 41/41 | 0 | 5 | 10 | 10 |
| Seul | P90 móvel | 21/41 | 20 | 13 | 56 | 33 |
| Seul | P95 móvel | 18/41 | 23 | 12 | 65 | 23 |
| Seul | P99 móvel | 12/41 | 29 | 60 | 60 | 60 |

Com P95 móvel, o seletor alterou o participante escolhido em 50 semanas de Washington e 18 de Seul. A semana anterior teve custo inferior ao do seletor nas duas cidades. Esta análise reutiliza os dados vistos. Não conta como replicação. Para avaliar um novo seletor será necessário confrontar também as decisões constantes e medir falsos alarmes e omissões em origens independentes.

### Identificação de interrupções em Seul

Em nove blocos consecutivos, o último com 568 horas, a [análise retrospetiva](results/mobility.json) recebeu apenas os alugueres. O avaliador juntou os blocos antes de contar as sequências contíguas. A [segunda contagem](mobility_audit.py) confirmou 295 horas em 12 intervalos sem funcionamento. A concordância é a interseção dos alertas dos dois métodos do MCP, calculada pelo avaliador.

| Método | Horas certas / assinaladas | Intervalos detetados / 12 | Intervalos de alerta | VUS-PR |
|---|---:|---:|---:|---:|
| Isolation Forest | 72/2 790 | 2 | 983 | 0,0885 |
| Temporal | 0/223 | 0 | 152 | 0,0792 |
| Concordância | 0/117 | 0 | 88 | 0,0805 |
| Desvio robusto | 0/84 | 0 | 77 | 0,0960 |
| Procura zero | 295/295 | 12 | 12 | 1,0000 |

**Decisão.** Nesta fonte a ausência de alugueres coincide exatamente com o indicador de serviço. A regra determinística resolveu a tarefa inteira. Noutra rede, um período sem clientes pode ocorrer durante o funcionamento normal. Não inferir um encerramento a partir de um zero sem confirmar essa relação. A combinação dos detetores perdeu os dois eventos identificados isoladamente. Nenhum método foi promovido.


### Quando um alerta acrescenta valor

A [revisão dos 14 ensaios diretos](readiness.md#controlos-constantes-para-alertas) considera o custo por horizonte de um falso alarme mais cinco unidades por omissão. O avaliador confere a perda publicada com as decisões aceites, recupera as omissões e verifica se os métodos viram o mesmo número de excessos. Publica a sensibilidade e a especificidade quando há casos da classe correspondente. Uma contagem impossível ou divergente interrompe a revisão. Medições sem informação suficiente não podem apoiar uma candidatura.

Para passar esta verificação, uma configuração tem de observar as duas classes e custar menos do que alertar sempre e nunca alertar em cada origem. Esta regra posterior só pode bloquear uma candidatura. Não altera o protocolo v1, a precisão individual, as pontuações originais nem a seleção do motor.

- **Washington e Seul** · As dez medições falham perante a decisão de alertar sempre. Quatro das 20 comparações entre modos passaram isoladamente antes de aplicar o controlo. Nenhuma combinação cumpriu todos os critérios.
- **Siderurgia** · Com 11 excessos em 1 320 janelas, o custo de nunca alertar foi 55. Ambos os modos custaram mais, 59 e 66. A especificidade atingiu 99,31% e 98,40% apesar de detetarem só um e dois excessos.
- **Tétouan** · Os custos de 334 e 380 ficaram abaixo dos dois controlos, 3 073 e 4 375. A precisão individual dos alertas continuou abaixo de 98% nos dois modos.

O [teste de regressão](test_promotion_review.py) cobre duas origens com 130 casos cada. Verifica uma vitória útil, um empate com a decisão constante, uma derrota, a ausência de exemplos de uma das classes, dados em falta e incoerências nas contagens. É uma verificação do avaliador, sem valor de replicação externa.

### Cobertura de um dia e de uma semana inteira

A [recontagem das bandas](results/mobility-bands.json) verificou os selos e as dez coberturas diárias do ensaio original. Em Washington a banda de `rolling` incluiu 556/647 observações e cobriu os sete dias em 42/92 semanas completas. Em Seul foram 219/281 dias e 17/40 semanas. Nas primeiras 12 semanas avaliadas em Seul faltou pelo menos um dia em cada semana. As bandas empíricas não garantem cobertura conjunta de 90%.

O [diagnóstico posterior](mobility_bands.py) conserva cada previsão e só usa erros de semanas já terminadas. Com as últimas 12 semanas calcula dois raios em torno da mesma previsão pontual. A variante diária usa o 76.º menor dos 84 erros absolutos. A semanal usa o 11.º menor dos 12 máximos semanais. Ambos correspondem ao percentil 90 arredondado para cima na respetiva amostra. Não há ajuste dos limites a zero. Os últimos três dias de Washington e o último dia de Seul só entram nas métricas diárias.

A comparação emparelhada começa depois de observar as 12 semanas necessárias. A pontuação por dia soma a largura da banda a vinte vezes a distância da observação ao intervalo, que é zero quando o valor está dentro. Preferem-se valores baixos. Apresentamos as médias em alugueres para `rolling`.

| Cidade | Banda | Dias cobertos | Semanas inteiras | Largura média | Pontuação diária |
|---|---|---:|---:|---:|---:|
| Washington | Publicada | 483/563 | 35/80 | 3 203 | 5 695 |
| Washington | Erros diários | 489/563 | 41/80 | 3 287 | 5 468 |
| Washington | Máximos semanais | 542/563 | 64/80 | 5 509 | 6 306 |
| Seul | Publicada | 164/197 | 17/28 | 27 319 | 46 376 |
| Seul | Erros diários | 168/197 | 18/28 | 27 834 | 46 109 |
| Seul | Máximos semanais | 189/197 | 24/28 | 44 761 | 50 331 |

A correção diária melhorou a pontuação em oito das dez combinações de cidade e modo. Piorou em `capacity_cost` em Washington e em `phase` em Seul. A correção semanal cobriu mais semanas inteiras nas dez combinações, sempre com bandas mais largas. Nenhuma combinação cobriu 90% das semanas completas. Em `rolling`, a largura média aumentou cerca de 72% e 64% com a correção semanal. Não há uma escolha universal. Esta análise reutiliza as respostas do MCP sem novas chamadas e sem acrescentar origens ou resultados ao registo de promoção. Uma repetição independente deve fixar antes da recolha se o consumidor precisa de cobertura diária ou simultânea e quanto aceita pagar em largura.


## Reconciliação de tabelas anuais da EIA

O [boletim de eletricidade](access-060.md#boletim-de-eletricidade-em-pdf-e-csv) da U.S. Energy Information Administration de 24 de novembro de 2026 permite conferir o mesmo valor no PDF e no CSV do editor. O [plano](bulletin-plan.json) separou a tabela 7.1, usada em desenvolvimento, das restantes 19 tabelas. Procurámos os anos de 2010 a 2023, inclusive, em todas as colunas. As 3 290 posições existem nos CSV. Em 195 o campo não era numérico. A cobertura abaixo usa as 3 095 posições numéricas. Os quatro modos não propuseram valores para as outras 195.

O MCP contou e leu as 64 páginas completas em blocos até 30. A primeira via usou a camada de texto do PDF com OCR desativado. A segunda reconheceu os píxeis de cada página renderizada à escala 3. As duas leituras têm a mesma origem visual. Uma camada já reconhecida no PDF pode partilhar erros com outro OCR. O avaliador forneceu o número de colunas por tabela, localizou os cabeçalhos, exigiu linhas anuais únicas com o número esperado de campos e associou cada número à sua posição. O número da página não foi fornecido à busca. Trata-se de uma decisão conjunta com o avaliador. O MCP não escolheu as células sozinho.

No [resultado inicial](results/bulletin.json), a concordância exige o mesmo valor à mesma precisão decimal, com referências à mesma página. O modo complementar aceita valores disponíveis numa só via e recusa divergências. A comparação com o CSV admite meio passo de arredondamento na última casa apresentada. O critério mede concordância numérica à resolução lida. Não verifica o significado dos cabeçalhos nem equivalência de unidades. Uma vírgula de milhares é removida apenas nos formatos previstos.

| Leitura | Certas / aceites | Precisão | Cobertura | Acertos recuperados face ao texto | Acertos perdidos |
|---|---:|---:|---:|---:|---:|
| Texto do PDF | 1 121/1 121 | 100% | 36,22% | 0 | 0 |
| OCR da imagem | 1 164/1 202 | 96,84% | 38,84% | 645 | 602 |
| Concordância | 519/519 | 100% | 16,77% | 0 | 602 |
| Complementar | 1 765/1 802 | 97,95% | 58,22% | 645 | 1 |

A divergência explícita entre as duas vias ocorreu numa posição da tabela 7.3b. A camada de texto tinha razão e o modo complementar absteve-se. As duas vias deixaram 1 329 posições sem acerto. Na tabela 7.4c não se obteve nenhuma célula. Na avaliação, 34 dos 37 erros do modo complementar vieram das tabelas 7.7c e 7.7d. Um OCR pode perder o separador decimal e transformar uma fração num inteiro mesmo quando o número de campos da linha parece correto.

### Recursos e localização

Houve 64 respostas com rasto por via, sem geração. A contagem e o texto nativo não carregaram modelos. Houve um carregamento de OCR por imagem. A primeira e a última páginas coincidiram com a CLI nos dois modos. No texto, `ask` em PT e EN coincidiu com `analyze` nos dois controlos. A proibição explícita do OCR impediu a execução nas duas imagens de controlo.

| Via | Primeira chamada | Mediana das seguintes | P95 das seguintes | Total de análise | Pico de memória |
|---|---:|---:|---:|---:|---:|
| Texto | 0,23 s | 0,27 s | 0,31 s | 17,58 s | 76,0 MiB |
| OCR | 0,67 s | 2,29 s | 5,20 s | 173,80 s | 183,2 MiB |

A renderização custou mais 11,60 s. O conjunto, incluindo preparação local, verificações, pedidos e pontuação, demorou 209,99 s dos 1 200 s reservados. Por pedido o limite foi de 60 s, 2 048 MiB, uma thread e dois passos. A primeira chamada inclui uma página diferente das seguintes. Não isola o custo de arranque. Medir a latência por página e evitar imputar o custo total a cada célula.

A [auditoria](results/bulletin-audit.json) refez a leitura dos CSV por posição e usou aritmética inteira para confirmar a tolerância de arredondamento. Só depois de seladas as saídas aplicou a correspondência entre tabelas e páginas deduzida das ligações da EIA. Confirmou as contagens nas vinte tabelas sem qualquer resposta aceite fora da página esperada. A busca também encontrou menções a tabelas nas notas. Não atribuir a localização correta das respostas a todas as páginas candidatas.

### Diagnóstico posterior de casas decimais

O [filtro exploratório](bulletin_audit.py) considera as células do modo complementar. Em cada eixo testado exige pelo menos três outras células numéricas aceites e maioria estrita com o mesmo número de casas decimais da proposta. Não deixa uma célula votar em si própria nem conta a concordância de dois leitores como dois votos.

| Eixos verificados | Certas / aceites | Precisão | Cobertura | Erros remanescentes |
|---|---:|---:|---:|---:|
| Linha | 1 746/1 759 | 99,26% | 56,83% | 13 |
| Coluna | 1 756/1 775 | 98,93% | 57,35% | 19 |
| Ambos | 1 743/1 747 | 99,77% | 56,45% | 4 |

O último filtro retirou 33 erros e 22 acertos. As quatro divergências restantes incluem três em 21 respostas aceites na tabela 7.7d. Uma tabela com unidades e precisões diferentes pode perder valores corretos por esta regra. É necessário fixar o método e medir novas publicações com outro desenho e outros dados. Mantivemos o diagnóstico fora da revisão de promoção. O ensaio inicial e a análise posterior usam o mesmo documento.

### Limites da extração reutilizada

A integração revelou uma falha distinta na passagem de texto entre operações. Num [teste com DOCX](results/cut-baseline.json) com 132 740 caracteres de parágrafos, a leitura de estrutura indicou truncagem aos 100 000 caracteres. A pesquisa literal em `analyze` e em `ask` PT/EN indicou sucesso e contou só uma das duas ocorrências do marcador. Com a [correção](results/cut-fixed.json), o pedido estruturado devolveu `input_limit` e os dois pedidos em linguagem natural abstiveram-se. No documento de controlo, com 1 374 caracteres, os três pedidos encontraram as duas ocorrências antes e depois. A leitura de estrutura continua a fornecer a parte disponível com estado parcial.

Os [testes do núcleo](../tests/test_extraction_limits.py) cobrem também a imagem, XLSX e PPTX com respostas de extração simuladas. A leitura de uma imagem truncada avisa em PT/EN. A reutilização por pesquisa ou alinhamento é interrompida. A prova de imagem truncada continua limitada à simulação.

A [repetição com os extratores reais](results/office-cutoff.json) incluiu também uma folha de cálculo e uma apresentação com 24 diapositivos. Os ficheiros foram gerados para esta regressão. A recontagem do marcador no XML confirma duas ocorrências em cada ficheiro, incluindo os três de controlo. Cada contagem foi pedida por `analyze` e por `ask` em português e inglês.

| Formato | Caracteres de texto no controlo | Caracteres de texto longo | Controlo antes e depois | Documento longo antes | Documento longo depois |
|---|---:|---:|---|---|---|
| DOCX | 1 374 | 132 740 | 2/2 | 1/2 com sucesso | Recusa |
| XLSX | 10 258 | 123 566 | 2/2 | 1/2 com sucesso | Recusa |
| PPTX | 10 184 | 122 098 | 2/2 | 1/2 com sucesso | Recusa |

A versão corrigida evitou as nove contagens incompletas e preservou os nove resultados certos nos documentos curtos. A leitura de estrutura assinalou os três documentos longos como parciais em ambas as versões. Os números de caracteres são os das entradas antes da conversão para Markdown. As 48 chamadas incluem doze leituras de estrutura. Estes controlos medem o tratamento de uma falha, sem constituir mais uma fonte de qualificação.


## Transferência das regras de leitura para o BEA

**O OCR não recuperou nenhum valor adicional nesta população.** Na EIA tinha alargado a cobertura, o que justificou [fixar a regra de casas decimais](yearbook-plan.json) e medi-la em publicações de outra entidade. Para o BEA, usar o consenso de linha e coluna como condição de aceitação perdeu 500 acertos face ao texto nativo. A precisão nas células numéricas aceites manteve-se igual. As regras ficam no avaliador.

Usámos as publicações do U.S. Bureau of Economic Analysis sobre [PIB](https://www.bea.gov/news/2025/gross-domestic-product-4th-quarter-and-year-2024-advance-estimate) e [rendimento e despesa de maio de 2025](https://www.bea.gov/news/2025/personal-income-and-outlays-may-2025). A tabela 1 do PIB serviu para desenvolver a leitura das linhas. Ficaram para avaliação nove tabelas do PIB e sete de rendimentos. O MCP recebeu cada página por duas vias, texto do PDF com OCR excluído e imagem a três vezes a escala original. O avaliador conhecia as dimensões das tabelas e procurou os títulos e os números de linha. As propostas ficaram seladas antes da leitura das referências para pontuação.

### Prova inicial em duas publicações

Os [resultados originais](results/yearbook.json) mantêm os dois documentos separados. A soma descritiva abaixo tem 6 393 referências numéricas em 6 576 posições. As 183 posições com marcadores ficaram fora do denominador de precisão e cobertura. Uma proposta sobre um marcador é indevida e tem contagem explícita na última coluna. A precisão de 100% na coluna numérica pode assim coexistir com propostas indevidas.

| Método | Corretas / aceites | Precisão numérica | Cobertura | Propostas em marcadores |
|---|---:|---:|---:|---:|
| Texto nativo | 4 135 / 4 135 | 100% | 64,68% | 0 |
| OCR | 291 / 619 | 47,01% | 9,68% | 4 |
| Só concordância entre leitores | 291 / 291 | 100% | 4,55% | 0 |
| União com recusa de conflitos | 3 807 / 3 807 | 100% | 59,55% | 4 |
| União com voto da linha | 3 785 / 3 785 | 100% | 59,21% | 0 |
| União com voto da coluna | 3 657 / 3 657 | 100% | 57,20% | 0 |
| **União com ambos os votos, regra principal** | **3 635 / 3 635** | **100%** | **56,86%** | **0** |
| Ambos os votos apenas no OCR unilateral | 3 807 / 3 807 | 100% | 59,55% | 0 |
| OCR isolado com ambos os votos | 190 / 369 | 51,49% | 5,77% | 4 |

O texto nativo acertou nas 275 divergências do PIB e nas 53 de rendimentos. Na regra principal, 328 perdas vieram da recusa de conflitos e 172 dos votos sobre o formato. A concordância de formato dentro de uma tabela também pode preservar erros sistemáticos. O OCR isolado com ambos os votos conservou 179 erros numéricos.

**Integridade e custo.** No PIB, a leitura nativa acertou em 3 303 de 5 073 células e o método principal em 2 891. Perderam-se os resultados nativo e OCR da página 8 e o nativo da 9. As duas páginas têm 1 140 e 630 células numéricas, respetivamente. Contámos essas células como falhas das variantes dependentes do texto. Para OCR isolado há 1 140 falhas e as 630 da página 9 ficaram sem proposta. Nenhuma página foi repetida. Os 166,64 s do caso incluem a interrupção e o tempo de espera. Apenas 3,93 s de leitura nativa, 54,34 s de OCR e 2,18 s de renderização estão individualmente contabilizados. Os totais e picos incompletos ficaram desconhecidos.

Na publicação de rendimentos, o texto acertou em 832 de 1 320 células e o método principal em 744. O caso completo demorou 34,42 s, incluindo 2,55 s de texto, 21,26 s de OCR e 1,33 s de renderização. O teto em ambos foi de 1 200 s por documento e 60 s, 2 048 MiB, um fio e dois passos por pedido. Os controlos CLI, PT, EN e de exclusão de OCR passaram na primeira e última páginas de cada publicação. Os custos são por documento ou chamada. O registo conjunto não atribui um custo artificial a cada célula.

**Igualdade numérica.** A referência fixada usa a representação decimal do número lido por openpyxl. A [auditoria independente](results/yearbook-audit.json) leu o XML diretamente e localizou as páginas por título e número de linha com Poppler. Não encontrou trocas de página. No PIB os dois leitores de referência coincidiram. Em rendimentos, 175 valores XML têm uma representação decimal diferente que converge para o mesmo valor binário de dupla precisão. Se exigíssemos igualdade ao decimal cru, os acertos nativos nessa publicação passariam de 832 para 700 e os do método principal de 744 para 618. À precisão impressa os acertos coincidiram com a métrica inicial. Ambas as representações ficaram registadas.

### Mais de uma tabela por página

Nas páginas 8 e 9 de rendimentos o leitor inicial recusou quatro tabelas com 488 células. Os títulos podem aparecer depois das linhas ou pela ordem inversa no texto extraído. O [diagnóstico posterior](results/yearbook-groups.json) separou sequências completas de linhas numeradas de 1 a N quando cada N identificava uma única tabela naquela página. Exigiu o número repetido à direita. Uma linha por registo recuperou 208 valores. Permitir até duas linhas de continuação recuperou os 488, todos corretos segundo a métrica inicial e 445 iguais ao decimal cru. Esta análise reutilizou as propostas originais e não entra como prova independente.

**Transferência temporal.** Fixámos [as três opções](yearbook-transfer-plan.json) antes de processar o [boletim de junho de 2023](https://www.bea.gov/news/2023/personal-income-and-outlays-june-2023), também do BEA. A publicação tem 11 tabelas e 12 páginas. Todas as opções aceitam identificadores de dois dígitos e partilham a mesma leitura sem OCR. As 13 chamadas de análise, incluindo a contagem, demoraram 3,31 s, com pico observado de 61 716 KiB, rasto em todas e nenhum carregamento de modelo. O caso demorou 6,54 s.

| Método | Corretas / aceites | Cobertura em 2 352 | Ganho face à leitura original |
|---|---:|---:|---:|
| Uma tabela por página | 1 504 / 1 504 | 63,95% | — |
| Grupos completos, uma linha por registo | 1 792 / 1 792 | 76,19% | +288 |
| Grupos completos com continuação | 1 792 / 1 792 | 76,19% | +288 |

Os [288 novos acertos](results/yearbook-transfer.json) vieram das tabelas 9 a 11. As tabelas 5 e 6 têm ambas 20 linhas e as tabelas 7 e 8 têm ambas 15. A dimensão deixa 560 posições ambíguas. A [extração independente com disposição visual](results/yearbook-confirm.json) confirmou página e valor das 1 792 propostas e recuperou as 2 352 posições por título e numeração nas duas margens. Destas propostas, 1 568 coincidem exatamente com o decimal XML bruto. A segunda leitura foi feita depois da pontuação e não alterou nenhuma decisão.

O ganho transferiu-se dentro do mesmo editor. Continuam por provar a generalização a outros editores e o benefício de uma segunda leitura que preserve a posição dos títulos sob o mesmo orçamento. As 30 medições novas ficam no canal conjunto. Nenhum resultado altera as opções por defeito, qualifica decisões críticas ou consome a reserva C01.

## Ordem de leitura e revisão por posição

**A revisão seletiva acertou em 3 672 de 4 878 células, mais 560 que a referência.** O ganho concentrou-se na edição de setembro de 2022 do BEA. A edição de agosto de 2024 mostrou uma limitação em tabelas que continuam na página seguinte. As duas edições são do mesmo editor e as posições já tinham sido estudadas em documentos diferentes. A seleção de páginas para revisão é uma simulação no consumidor. O motor oferece a [leitura por coordenadas](../docs/engine.md#reading-horizontal-pdf-rows) a pedido.

O [plano](spatial-plan.json) incluiu todas as linhas numeradas das duas folhas de cálculo. O consumidor conhecia as dimensões das tabelas. A pontuação só leu os valores de referência depois de selar as decisões de ambas as publicações. A comparação alternou a ordem das duas chamadas por página e usou o mesmo teto de 1 200 s por documento, 60 s por chamada, um fio, dois passos e 2 048 MiB. A política excluiu OCR. Foram usadas 25 páginas e 50 leituras de avaliação. A primeira e a última página de cada documento passaram os controlos CLI, PT, EN e de proibição de leitura.

| Método | Setembro de 2022 · 2 352 posições | Agosto de 2024 · 2 526 posições | Cobertura total | Tempo de análise acumulado |
|---|---:|---:|---:|---:|
| Regra de grupos anterior | 1 792 | 1 320 | 63,80% | 6,70 s |
| Secções entre títulos no texto nativo | 0 | 0 | 0% | 6,70 s |
| Secções entre títulos por posição | 2 080 | 1 136 | 65,93% | 7,27 s |
| Grupos com revisão das páginas ambíguas | 2 352 | 1 320 | 75,28% | 7,81 s |

Cada número é o total de acertos. A precisão foi de 100% nas células aceites pela referência numérica fixada. A variante sem propostas não tem precisão estimável. Os tempos por variante contam as chamadas de análise que seriam necessárias a cada estratégia. O ensaio completo, incluindo controlos e pontuação, durou 10,51 s e 10,59 s. O tempo de análise é partilhado entre variantes e não deve ser somado entre linhas.

Nos [resultados originais](results/spatial.json), aplicar o mesmo extrator de secções ao texto na ordem do PDF falhou porque os títulos apareciam depois dos valores. A ordenação por coordenadas recuperou as 560 células que a regra anterior não distinguia. Usá-la em todas as páginas também perdeu 272 e 184 acertos da referência. A página 4 de cada edição foi recusada por formato incompatível. Estas páginas não continham células de referência. Os picos completos da leitura por posição continuam desconhecidos. A revisão seletiva consultaria apenas as páginas 5, 10 e 11 em setembro e a página 5 em agosto. O custo de rever os dois índices faz parte do total.

A [verificação independente](results/spatial-audit.json) localizou as 4 878 posições pelo texto alinhado do Poppler, comparou as posições com as células XLSX e confirmou página e valor de cada proposta aceite. As 1 206 posições em falta pertenciam à tabela 8 de agosto, com 18 linhas e 67 meses repartidos pelas páginas 11 a 13. Depois da pontuação, exigimos anos consecutivos, meses por ordem desde janeiro, todas as linhas com identificadores nas duas margens e largura final idêntica à da folha. A análise recuperou as 1 206 posições usando as leituras por coordenadas já guardadas. Não houve novas chamadas nem alteração das medições fixadas. Falta repetir esta regra noutro documento e medir o custo de decidir que páginas ler.

## Limite externo de execução e transcrições vazias

Na primeira instalação da leitura por posição, 249 dos 250 testes passaram. O teste de voz com uma frase sintética devolveu uma sequência de parênteses aceite como texto. A instalação reverteu para o pacote anterior. O [diagnóstico de 80 chamadas](results/thread-audit.json) alternou descodificação adaptativa e fixa. Cada grupo inclui cinco chamadas por descodificador. O pedido amplo admitia dois fios no servidor. A restrição externa foi introduzida no processo de teste com `OMP_THREAD_LIMIT=1`, juntamente com as sugestões de um fio para OpenMP e OpenBLAS. O executante redefine estas últimas a partir do orçamento admitido.

| Configuração | Palavra esperada antes | Palavra esperada depois | Sucessos sem conteúdo antes → depois |
|---|---:|---:|---:|
| Limite externo de um, pedido amplo | 0/10 | 10/10 | 10 → 0 |
| Limite externo de um, pedido de um | 10/10 | 10/10 | 0 → 0 |
| Ambiente habitual, pedido amplo | 10/10 | 10/10 | 0 → 0 |
| Ambiente habitual, pedido de um | 10/10 | 10/10 | 0 → 0 |

A impressão digital anterior coincidia nos dois ambientes. A nova distingue o limite externo e a admissão respeita-o. A mediana do grupo adaptativo com pedido amplo e teto externo de um fio passou de 27 299 ms para 2 383 ms. O novo validador exige alguma letra ou número no conjunto de segmentos. Preserva a pontuação das frases e abrange a faixa falada do vídeo. A [recontagem de repetições em CORAA e AMI](results/m01-loops-rows.json) reproduziu os resultados do [filtro anterior](results/m01-loops.json) sobre segmentos guardados. O ensaio sintético testa o erro observado. A precisão de transcrição em fala livre continua por qualificar.

## Precisão e custo em três aplicações inéditas

A [calibração](results/certainty-dev.json) ensaiou 243 configurações sobre matrizes anteriores de nove aplicações. O primeiro critério foi minimizar o número de grupos com precisão inferior a 98%, sem decisões quando existiam pares verdadeiros ou com qualquer aceitação em listas disjuntas. Seguiram-se custo agregado, erros e ordem da grelha. A combinação escolhida reduziu os grupos em falta de dois para zero, mas aumentou a perda de 543 para 592 nas vistas de desenvolvimento. As vistas reutilizam linhas.

A [prova direta](results/certainty.json) excluiu os textos de 21 catálogos anteriores. O MCP recebeu 286 mensagens inglesas e 286 candidatas portuguesas, das quais 231 eram traduções disponíveis. Todos os métodos tiveram os mesmos limites. Cada associação errada custa dez unidades. Deixar por traduzir uma origem disponível custa uma. Recusar todas custaria 231. A última coluna usa uma vista de diagnóstico diferente com 169 origens sem correspondência. As duas vistas partilham mensagens.

| Método | Acertos / aceites | Precisão | Cobertura | Perda | Segundos de análise | Erros em listas disjuntas |
|---|---:|---:|---:|---:|---:|---:|
| Lexical | 31/36 | 86,11% | 12,59% | 247 | 0,02 | 13 |
| E5 | 176/188 | 93,62% | 65,73% | 167 | 15,45 | 41 |
| MiniLM | 153/169 | 90,53% | 59,09% | 229 | 14,56 | 61 |
| Média | 161/179 | 89,94% | 62,59% | 239 | 29,03 | 59 |
| Consenso | 82/82 | 100% | 28,67% | 149 | 34,66 | 7 |
| Cascata | 180/195 | 92,31% | 68,18% | 194 | 33,17 | 80 |
| Atribuição global | 170/172 | 98,84% | 60,14% | 80 | 31,50 | 30 |
| Adaptativo | 176/179 | 98,32% | 62,59% | 83 | 29,57 | 32 |
| Com `overlap` | 175/178 | 98,31% | 62,24% | 84 | 34,90 | 0 |
| Com `margin` | 154/155 | 99,35% | 54,20% | 87 | 32,77 | 0 |

A [recontagem dos pares](results/certainty-audit.json) encontrou ganhos concentrados no GNOME Tweaks. Aí, `margin` passou de 50/52 para 49/49 e baixou a perda de 37 para 20. No cpio passou de 82/83 para 67/68 e subiu de 21 para 36. No KTextWidgets passou de 43/43 para 38/38 e subiu de 26 para 31. O erro que persistiu ligou uma origem sem tradução a uma candidata alheia. A troca retirou 21 acertos e evitou dois erros. O intervalo descritivo para a variação de custo por origem foi de −0,198 a +0,130 com apenas três aplicações. A precisão passou os 98% em cada aplicação com `margin`. A menor cobertura e a perda adicional impedem a promoção. A abstenção total na vista disjunta não fornece uma estimativa de precisão.

### Orçamento por lote antes da inferência

As 54 execuções com modelos deram [um controlo](results/step-preview-before.json) para a [repetição da pré-visualização](results/step-preview-after.json). O cálculo antigo indicava 330 passos para 1 110 cobrados. Contava as fontes de texto como trabalho adicional e tratava os lotes de cada ficheiro como uma só operação. O cálculo revisto reproduziu os custos dos 54 pedidos com 978 passos obrigatórios e 132 condicionais. Com um passo a menos, 42 pedidos ficaram abaixo do mínimo. Nos outros 12, o orçamento permitia a primeira análise, mas impedia a segunda opinião. O ensaio comparou planos com execuções seladas. A disponibilidade do segundo modelo e o desacordo entre modelos continuam a determinar se o custo condicional se concretiza.


## Partilha de evidência entre transcrição e pesquisa

A [prova em voz portuguesa](results/shared-speech.json) alternou a ordem de dois percursos nas mesmas 24 gravações. Um pediu ao MCP uma transcrição e a pesquisa literal de `que` em conjunto. O outro fez as duas operações em pedidos separados, cada um com acesso ao áudio. Os dois percursos dispunham de três passos e 90 segundos no total por áudio. Cada chamada correu com o Whisper Base adaptativo, duas threads no máximo e 3 072 MiB. A janela de tempo medida inclui o transporte de `analyze` e exclui a pré-visualização e os controlos. A prova usou dados já conhecidos e houve trabalho concorrente na estação.

| Medida | Pedido conjunto | Pedidos separados |
|---|---:|---:|
| Chamadas e carregamentos | 24 | 48 |
| Passos cobrados | 48 | 72 |
| Tempo acumulado | 63,58 s | 124,52 s |
| Pico observado | 482 048 KiB | 485 428 KiB |
| Edições sobre 455 palavras | 163 | 158 |
| WER | 35,82% | 34,73% |
| Ocorrências certas / falsas / omitidas | 29 / 4 / 4 | 29 / 4 / 4 |

O pedido conjunto foi mais rápido nos 24 casos, com menos 48,94% do tempo acumulado. O intervalo descritivo da poupança média por gravação foi de 2,00 a 3,42 segundos. As localizações coincidiram nos 24 casos. O avaliador verificou os inícios dos segmentos, as linhas e as colunas, sem presumir que o instante corresponde à palavra exata. A consulta é sensível a maiúsculas e permite ocorrências dentro de palavras. A paridade em PT, EN e CLI passou nos três casos auditados. O limite de um passo bloqueou os 24 pedidos conjuntos antes da inferência.

As transcrições coincidiram em 23 casos. A [repetição do excerto divergente](results/speech-stability.json) alternou a ordem e deu os mesmos limites a ambos os tipos de pedido. O modo adaptativo produziu oito sequências distintas em oito execuções e 9–17 erros. O fixo produziu uma única sequência, sempre com 230 erros. O resultado não permite atribuir a diferença à composição do pedido.

A [inspeção do caso fixo](results/speech-guard-replay.json) encontrou 221 inserções e nove substituições para uma referência com 16 palavras. Com `speech_repetition_guard=true` houve abstenção antes de entregar qualquer resultado na transcrição, na pesquisa isolada e no pedido composto. O [diagnóstico anterior](results/m01-loops-rows.json) não sinalizou nenhuma das 326 referências, usando a duração total de cada excerto. Faltam tempos por palavra e uma prova independente com repetições legítimas.


### Recuperação após uma repetição na fala

O [cliente de diagnóstico](speech_handoff.py) fez uma chamada ao Whisper Base com descodificação fixa e proteção ativa. Só uma recusa por `speech_repetition` autorizava uma segunda chamada, ao Whisper Small, com a mesma proteção. A política de cada chamada limitou a inferência a um passo, 45 segundos, duas threads e 3 072 MiB. A composição usa dois pedidos MCP separados. Não altera a seleção automática do motor.

Na [prova direta](results/speech-handoff.json), os oito casos anteriormente sinalizados exigiram a segunda chamada e os oito controlos ficaram pela primeira. Os 24 pedidos consumiram 76,61 s no total. As 16 transcrições finais coincidiram com as saídas arquivadas dos respetivos modelos. Nos oito casos recuperados, o Small teve 56 erros sobre 145 palavras. Em cada caso, o erro foi menor do que contar toda a transcrição como ausente.

O mesmo relatório simula o efeito nas 5 731 palavras dos 326 excertos europeus anteriores, contando as recusas como silêncio. Os tempos somam as durações das chamadas arquivadas e não incluem nova coordenação. Esta análise posterior partilha os exemplos que motivaram a regra.

| Estratégia | Chamadas | Transcrições devolvidas | WER | Segundos |
|---|---:|---:|---:|---:|
| Base fixo | 326 | 325 | 58,91% | 748,65 |
| Base fixo com recusa | 326 | 317 | 38,44% | 748,65 |
| Base fixo e Small após recusa | 334 | 325 | 36,89% | 786,85 |
| Base adaptativo | 326 | 325 | 36,22% | 822,55 |
| Small fixo | 326 | 325 | 30,83% | 1 522,81 |

A segunda opinião evitou 89 edições face à recusa. A estratégia conjunta continuou a exigir mais 38 edições do que o Base adaptativo e mais 347 do que o Small fixo. O ganho observado nos casos extremos não justifica uma promoção.


### Recuperação de fala no motor

O [ensaio no motor](results/speech-recovery-engine.json) repetiu a seleção anterior com uma única chamada `analyze` por excerto. Cada pedido exigia transcrição e pesquisa de `que`, alternando a ordem dos objetivos. O limite comum foi de 90 segundos, duas threads, 3 072 MiB e três passos. A primeira gravação também serviu de piloto. A autorização inicial do piloto foi criada antes do servidor abrir o seu diretório privado e foi recusada sem inferência. A autorização emitida na sessão correta funcionou.

| Grupo conhecido | Excertos | Carregamentos | Passos | Ocorrências no texto aceite | Edições / palavras | Segundos |
|---|---:|---:|---:|---:|---:|---:|
| Base recusado, Small aceite | 8 | 16 | 24 | 14 | 56 / 145 | 74,92 |
| Base aceite | 8 | 8 | 16 | 11 | 41 / 153 | 12,36 |

Os 16 resultados coincidiram com os do respetivo modelo no arquivo. Cada pesquisa dependeu de uma única transcrição. A recontagem conferiu todas as 25 posições no texto aceite. A referência humana pode diferir desse texto. O pico foi de 641 036 KiB. Nos dois casos auditados, as seis respostas por CLI e `ask` PT/EN coincidiram com o pedido estruturado nas palavras, posições e passos.

Com apenas dois passos ou com o Small excluído, a recusa do Base terminou sem texto nem evidência. Excluir o Base, impor 256 MiB ou pedir verificação crítica também impediu a entrega. Esta amostra selecionada por falhas conhecidas mede o funcionamento da recuperação. A estimativa anterior para os 326 excertos continua a desaconselhar a ativação por defeito.

### M05 · Contexto em torno das intervenções

A [reavaliação de 847 perguntas](results/meeting-context.json) usa as previsões seladas do MCP sobre as transcrições fornecidas. Um bloco contém até oito intervenções. O avaliador acrescentou blocos vizinhos em torno do primeiro resultado ou de três resultados, recuando antes de avançar em caso de empate. Esta operação pode incluir texto fora dos 16 candidatos iniciais. Mantiveram-se a interrupção e as divisões originais. A tabela mostra as 129 perguntas de teste e os 162 intervalos relevantes.

| Máximo de intervenções | Regra | F1 macro | Intervalos intersetados | Completos |
|---:|---|---:|---:|---:|
| 24 | BM25 por ordem | 0,1619 | 98 | 5 |
| 24 | Primeiro de mMARCO e mais dois do BM25 | 0,1683 | 99 | 6 |
| 72 | BM25 por ordem | 0,2162 | 137 | 19 |
| 72 | Contexto em torno do primeiro de mMARCO | 0,2286 | 78 | 36 |
| 120 | BM25 por ordem | 0,2210 | 151 | 27 |
| 120 | Contexto em torno do primeiro do BM25 | 0,2149 | 90 | 60 |
| 120 | Contexto em torno do primeiro de mMARCO | 0,2514 | 93 | 57 |
| 120 | Contexto em torno do primeiro da equipa e de dois do BM25 | 0,2415 | 122 | 57 |

Com limite de 120, a primeira escolha do mMARCO com contexto melhorou o F1 em 58 perguntas e piorou em 58 relativamente à ordem do BM25. A diferença média foi +0,0304, com intervalo de 95% de +0,0033 a +0,0592 por cinco grupos de participantes. Concentrar a leitura ajudou a cobrir intervalos inteiros e deixou mais intervalos por localizar. Com o mesmo teto, o contexto lexical sozinho cobriu 60 intervalos completos. As comparações são posteriores, sem correção para múltiplas hipóteses. A prova mede o limite de leitura. Não houve novas chamadas nem medição de latência da equipa com a expansão. Falta testar noutra origem com o objetivo de cobertura escolhido de antemão.


### Transferência da recuperação para português do Brasil

A [prova suplementar](results/speech-brazil.json) usou 14 excertos distintos, um por gravação TEDx brasileira, com 242 palavras de referência. Os quatro modos responderam a todos os pedidos, com dois passos por caso e sem geração. A ordem de execução rodou entre casos. Os tempos incluem transcrição e pesquisa numa única chamada por gravação. Os controlos de interface foram medidos à parte.

| Modo | Edições | WER | Contagens exatas de `que` | p50 / p95 em s | Total em s | Pico em KiB |
|---|---:|---:|---:|---:|---:|---:|
| Base adaptativo | 44 | 18,18% | 12/14 | 1,77 / 11,02 | 43,60 | 497 980 |
| Base fixo | 44 | 18,18% | 12/14 | 1,93 / 5,02 | 30,21 | 362 852 |
| Small fixo | 41 | 16,94% | 13/14 | 4,59 / 5,26 | 63,47 | 641 152 |
| Base fixo com recuperação | 44 | 18,18% | 12/14 | 1,81 / 10,32 | 34,85 | 362 796 |

O motor não detetou repetição nestes excertos. A recuperação teve o mesmo número de erros por excerto que o Base, sem acerto exclusivo. Frente ao Small, melhorou em três, piorou em quatro e empatou em sete. A diferença de WER foi de +1,24 pontos percentuais, com intervalo de 95% de −3,83 a +5,86 pontos. Cada modo errou uma das 12 negações e um dos três termos numéricos identificados no léxico. A contagem sensível a maiúsculas é de uma cadeia dentro do texto, podendo incluir partes de palavras.

As 42 comparações da equipa com `ask` PT, `ask` EN e CLI coincidiram nos segmentos, posições, estado, passos e carregamentos. A precisão das contagens ficou abaixo de 98% nos quatro modos. Esta amostra de outra variedade da língua, no mesmo corpus, não mede a eficácia da recuperação perante repetições novas. A amostra é pequena e o p95 é o máximo observado. As oito medições no registo partilham quatro séries de pedidos. Não somar os custos das duas métricas de cada série.

### Leitura de artigos do SQuAD

A [prova suplementar](results/squad-context.json) mediu a recuperação de texto em inglês no conjunto de desenvolvimento do [SQuAD 1.1](https://rajpurkar.github.io/SQuAD-explorer/). O [plano](squad-context-plan.json) fixou uma pergunta por artigo, selecionada pelo identificador entre as 10 570 disponíveis. O consumidor forneceu o artigo completo sem o título ou a localização da resposta. O objetivo era cobrir na íntegra pelo menos um intervalo de referência na linha correta, sem lacunas. Não se pediu ao MCP que redigisse ou validasse uma resposta.

Foram 288 pedidos estruturados por stdio com antecipação do plano, alternando a ordem dos métodos. Cada pedido podia usar três passos, 90 segundos e 3 500 MiB. Comparámos duas leituras do mesmo resultado. A primeira inclui a melhor passagem e até duas vizinhas. A segunda usa as três primeiras por relevância, mesmo quando distantes. O limite é em passagens. O volume de texto varia.

| Método | Aceites em 48 | Primeira | Com vizinhas | Por relevância | Precisão com vizinhas nas aceites | p50 / p95 em s | s por acerto com vizinhas |
|---|---:|---:|---:|---:|---:|---:|---:|
| BM25 | 48 | 36 | 39 | 44 | 81,25% | 0,008 / 0,012 | 0,010 |
| E5 seguido de mMARCO | 48 | 42 | 43 | 45 | 89,58% | 7,19 / 12,19 | 8,42 |
| BM25 e E5 | 46 | 40 | 41 | 43 | 89,13% | 4,69 / 8,92 | 5,70 |
| BM25 e MiniLM com fragmentação | 45 | 38 | 39 | 42 | 86,67% | 4,76 / 8,50 | 6,07 |
| Equipa condicional com recusa por comprimento | 46 | 40 | 41 | 43 | 89,13% | 4,81 / 10,03 | 6,21 |
| Equipa condicional com fragmentação | 47 | 43 | 43 | 44 | 91,49% | 5,02 / 14,19 | 7,28 |

A equipa com fragmentação recuperou uma resposta e perdeu outra face a E5 seguido de mMARCO. O intervalo emparelhado de 95% da diferença vai de −6,25 a +6,25 pontos percentuais. Face à equipa que recusa passagens longas, recuperou três e perdeu uma, com intervalo de −4,17 a +12,50 pontos. Os seis métodos falharam em conjunto quatro artigos com vizinhas e um por relevância. Nenhum teve um acerto exclusivo com vizinhas. A equipa teve um acerto exclusivo no primeiro lugar.

Na equipa com fragmentação, o contexto vizinho usou 86 253 carateres contra 97 673 por relevância, perdeu um acerto e não recuperou nenhum. O benefício dos intervalos longos das reuniões não se repetiu nestas respostas. Para pesquisar respostas curtas, a ordem de relevância continua a ser a referência. Com vizinhas, nenhum método atingiu 98% de precisão. A amostra de desenvolvimento é pequena e não conhecemos a exposição prévia dos modelos aos artigos.

As oito recusas foram empates na escolha da passagem. O avaliador verificou os intervalos, as revisões e as relações de evidência em cada uma das 280 entregas. A prova de rasto não cobre as recusas. As 18 comparações de seis artigos com CLI e `ask` PT e EN coincidiram. Na equipa com recusa por comprimento, 14 contagens de carregamentos e duas medições de pico são desconhecidas. As 12 entregas com `token_limit` ficaram sem o segundo codificador. A equipa com fragmentação registou 638 passagens divididas nas entregas e 62 carregamentos no total. Os tempos incluem pedidos recusados e refletem a concorrência local. A [reprodução](access-060.md) usa as previsões seladas e mantém os documentos fora do registo.

### Perguntas sobre o mesmo assunto

A [prova fixada antes da execução](belebele-plan.json) mede alinhamento EN → PT em perguntas do [Belebele](https://github.com/facebookresearch/belebele/blob/main/README.md). O objetivo é identificar a tradução exata de cada pergunta. O sistema recebe listas reordenadas, sem texto de apoio, respostas, números ou título. A prova suplementar não mede compreensão de leitura, nem substitui R01. O português não está separado por variante regional. Desconhecemos a exposição no treino.

As 900 perguntas referem-se a 488 passagens distribuídas por oito lotes. Há 412 passagens com duas perguntas cada. Na vista parcial mantivemos uma pergunta inglesa por passagem e substituímos 204 traduções pela outra pergunta portuguesa sobre a mesma passagem. Restaram 208 correspondências válidas. A vista disjunta troca todas as traduções. As três vistas dependem umas das outras.

| Método | Completa, certas/aceites | Parcial, certas/aceites | Erros na mesma passagem / todos os erros na parcial | Perda parcial | Ligações na disjunta |
|---|---:|---:|---:|---:|---:|
| Jaccard recíproco | 151/174 | 54/95 | 27/41 | 558 | 73 |
| E5 | 879/880 | 207/336 | 124/129 | 1 291 | 272 |
| MiniLM | 883/884 | 208/344 | 131/136 | 1 360 | 300 |
| Média dos cossenos | 891/891 | 208/348 | 136/140 | 1 400 | 306 |
| Consenso | 764/764 | 200/266 | 66/66 | 668 | 133 |
| Cascata | 896/896 | 208/369 | 156/161 | 1 610 | 335 |
| Atribuição global | 896/896 | 208/344 | 134/136 | 1 360 | 278 |
| Adaptativo | 899/899 | 208/350 | 140/142 | 1 420 | 289 |
| Com controlo de sobreposição | 896/896 | 208/343 | 133/135 | 1 350 | 271 |
| Com margem | 892/892 | 208/327 | 118/119 | 1 190 | 252 |

A [pontuação](results/belebele.json) penaliza dez unidades por ligação errada e uma por fonte que tinha tradução disponível mas ficou sem decisão. Adiar todas as decisões custaria 208 na parcial e zero na disjunta. Todos os métodos ficaram atrás desse controlo nas duas vistas. Cada método com modelos atingiu 98% de precisão em todos os lotes completos e nenhum o fez em qualquer lote parcial. A cobertura parcial do consenso foi 64,56% e a precisão 75,19%. A margem atingiu 79,37% e 63,61%, respetivamente.

O controlo de margem removeu 16 erros face ao de sobreposição sem perder acertos na parcial. A poupança por fonte foi 0,388, com intervalo descritivo de 95% de 0,290 a 0,488 ao reamostrar os oito lotes. Face ao consenso, ganhou oito acertos mas introduziu 53 erros e aumentou a perda em 522. Na disjunta, os dois modelos concordaram em **133 correspondências erradas sobre a mesma passagem**. A concordância de modelos com o mesmo tipo de sinal é insuficiente para confirmar identidade.

Foram 216 análises por stdio e 24 referências lexicais do avaliador. Os 288 controlos de recusa e as 33 comparações de paridade passaram. As análises consumiram 4 184 passos e 768 carregamentos, com pico observado de 1 203 564 KiB. Nenhuma falhou tecnicamente. Nenhuma recusou o lote completo na vista disjunta. O [procedimento](access-060.md) separa os controlos medidos de verificações ainda ausentes. Os resultados não autorizam promoção.

A [análise posterior de sensibilidade](results/alignment-shift.json) mistura as taxas observadas na parcial e na disjunta em seis catálogos de software e no Belebele. A fração simulada corresponde a fontes vindas de lotes inteiramente disjuntos, diferente da proporção de traduções individuais ausentes. No consenso, a fração máxima compatível com 98% de precisão variou de 8,76% a 18,65% nos seis catálogos. Na prova de perguntas a precisão já é insuficiente na própria parcial. A mistura não estima o efeito de trocar uma entrada dentro de um lote, onde cada decisão pode alterar outras ligações.


### Separar a pergunta das alternativas

O [diagnóstico posterior](results/question-options.json) usou os mesmos oito lotes parciais e disjuntos. Mantivemos todas as alternativas, sem revelar qual é a resposta correta. Comparamos juntar as opções à pergunta com perguntar ao MCP, em separado, quais os pares de perguntas e quais os pares de conjuntos de alternativas. Na interseção, o avaliador mantém apenas as ligações em que coincidem origem e destino. O segundo percurso soma os custos de duas análises em versões diferentes do motor. Os seus resultados não demonstram uma vantagem com orçamento igual.

| Método | Apenas pergunta | Só alternativas | Texto junto | Interseção | Perda da interseção | Falsas ligações na disjunta após interseção |
|---|---:|---:|---:|---:|---:|---:|
| E5 | 207/336 | 204/297 | 208/384 | 203/262 | 595 | 106 |
| MiniLM | 208/344 | 206/361 | 208/396 | 206/303 | 972 | 192 |
| Consenso | 200/266 | 192/235 | 207/332 | 186/205 | 212 | 36 |
| Com margem | 208/327 | 206/322 | 208/382 | 206/276 | 702 | 129 |

As frações são acertos por ligação aceite na parcial. Juntar os textos aumentou os erros nos quatro métodos. No consenso, a interseção retirou 47 erros e 14 acertos. A precisão subiu de 75,19% para 90,73% e a cobertura desceu de 64,56% para 49,76%. A perda desceu de 668 para 212, ainda acima das 208 unidades de adiar todas as decisões. Os 19 erros restantes são perguntas sobre a mesma passagem. Na parcial, o tempo acumulado das análises passou de 81,05 para 166,54 segundos e os passos de 136 para 272. A poupança de perda por fonte tem intervalo descritivo de 0,820 a 1,374 no confronto com as perguntas isoladas.

Ao rodar artificialmente os destinos das alternativas uma posição por lote, o consenso perdeu todos os acertos e deixou de decidir. A prova de controlo confirma que a associação às alternativas importa. As alternativas partilham o tema e a autoria com a pergunta. Não constituem verificação independente. Uma política automática teria de resolver as falsas ligações disjuntas, reduzir o custo e demonstrar transferência para outra origem.

### Quanto vale acrescentar outro codificador

O [balanço de 22 grupos](results/team-value.json) inclui todos os ensaios de alinhamento EN → PT do registo em que E5 e MiniLM foram testados isoladamente e a equipa operou com a mesma instalação, população e orçamento. Cada grupo pertence a uma aplicação ou ao Belebele. Em três outros grupos de alinhamento as condições das instalações diferiam entre os participantes. Os métodos em equipa admitem dois codificadores. A cascata pode dispensar o segundo quando o primeiro resolve o lote.

A referência individual é o melhor dos dois modelos na métrica de cada grupo, mesmo quando não passou os critérios de precisão. Exigimos também superar a referência lexical e adiar todas as decisões. Os seis grupos medidos por F1 e os 16 por perda a preço dez mantêm as suas unidades. A tabela conta vitórias estritas em vez de fazer a média das duas métricas.

| Pergunta | F1, 6 grupos | Perda, 16 grupos | Total |
|---|---:|---:|---:|
| Pelo menos um modelo individual passou a auditoria | 4 | 5 | 9 |
| Pelo menos uma equipa passou a auditoria | 6 | 15 | 21 |
| Só as equipas passaram a auditoria | 2 | 10 | 12 |
| Alguma equipa passou a auditoria e venceu todas as referências | 4 | 13 | 17 |
| A equipa vencedora auditada também foi tão rápida como o melhor individual ou mais | 0 | 0 | 0 |

Os 17 casos constituem um **limite superior observado**. A equipa foi escolhida depois de ver os resultados. Neles, a mediana da razão entre o tempo da equipa e o do melhor individual foi 2,01. Os resultados variam por método. A atribuição global passou a auditoria e venceu as referências em 13 dos 19 grupos em que participou. A cascata conseguiu o mesmo em 7 de 22 e o consenso em 3 de 22. As populações e as instalações diferem entre ensaios. A contagem não demonstra uma classificação universal.

#### Escolha sem acesso ao resultado da aplicação

Para estimar a parte alcançável desse ganho, o [avaliador](team_value.py) esconde sucessivamente uma aplicação. Só considera equipas sem bloqueios nas duas outras aplicações do mesmo ensaio. Escolhe o maior ganho médio sobre o melhor individual e desempata por tempo relativo e nome. Não há nova tentativa se a escolha falhar. Na segunda regra, exige também uma vitória contra todas as referências nas duas aplicações usadas para escolher. O Belebele não tem outras origens no mesmo ensaio.

| Regra | Venceu e passou | Sem vantagem | Precisão insuficiente | Adiou | Faltaram origens |
|---|---:|---:|---:|---:|---:|
| Melhor ganho entre equipas auditadas | 11 | 7 | 3 | 0 | 1 |
| Também venceu todas as referências nas duas aplicações | 7 | 2 | 3 | 9 | 1 |

A regra mais restritiva adiou nove decisões de escolha e manteve os três casos de precisão insuficiente. Os grupos de treino sobrepõem-se entre repetições. As duas regras foram propostas depois de observar as campanhas. Esta simulação mede a dificuldade da escolha de equipas e não permite ativar um perfil. A decisão de produto é manter a seleção automática experimental e exigir nova validação por tarefa, incluindo entradas sem correspondências e custo do segundo participante.

O que mudou nas 11 vitórias previstas? Nos [registos individuais](results/team-value.json), em `leave_one_origin_out.audited.folds`, seis escolhas com `status=gain` aumentaram os acertos sem aumentar os erros face ao melhor modelo individual. As outras cinco diminuíram os erros e também os acertos. Nestas, a vantagem depende do preço atribuído a uma ligação errada. Por exemplo, uma delas evitou três erros à custa de 15 acertos. Os campos `net_correct` e `net_wrong` são diferenças líquidas de contagens.

Nas 21 escolhas simuladas, 16 reduziram o número de erros e cinco mantiveram-no. Doze perderam acertos. Nenhuma ficou dentro de 1,5 vezes o tempo do melhor individual. Se o limite fosse o dobro, só três das 11 vitórias caberiam nele, segundo `seconds_ratio`. Estes limites ilustram a sensibilidade ao custo com os tempos observados. Não entraram na seleção nem medem latência garantida. Antes de ativar uma equipa é preciso saber se o consumidor valoriza encontrar mais correspondências ou evitar ligações erradas e quanto tempo tem disponível.

### Transferência para pedidos com a mesma intenção

O [ajuste em desenvolvimento](results/pair-floor-fit.json) reutilizou as perguntas do Belebele. Repetimos 16 análises de consenso pelo MCP e confirmámos as mesmas ligações, passos e carregamentos das listas parciais e disjuntas. Dos cossenos já devolvidos, testámos mínimos em centésimas entre 0,50 e 1,00. A regra com maior número de acertos sem erros nas duas vistas e com decisões nos oito lotes exigiu pelo menos 0,93 no MiniLM. O mínimo do E5 ficou no 0,50 original. Um corte adicional só no E5 não satisfez os requisitos. Mantiveram-se 93 acertos em 208 possíveis. Este conjunto já era conhecido.

O [plano de transferência](intent-pairs-plan.json) fixou os limites antes da prova em nove cenários diferentes dos já usados da MASSIVE. Os pedidos de origem são em inglês dos EUA e os destinos são em português de Portugal. Cada par de alternativas tem a mesma intenção e vocabulário inglês semelhante. A referência é a identidade do pedido localizado. Podem existir adaptações locais e diferentes pedidos com significado equivalente. As instruções são texto de avaliação e não são executadas.

| Método | Certas / aceites | Precisão | Cobertura em 704 | Perda parcial | Ligações sem pares válidos | Segundos de análise na parcial |
|---|---:|---:|---:|---:|---:|---:|
| Adiar tudo | 0/0 | — | 0% | 352 | 0 | — |
| Jaccard recíproco | 63/93 | 67,74% | 13,21% | 581 | 52 | — |
| E5 | 288/379 | 75,99% | 53,84% | 970 | 207 | 42,48 |
| MiniLM | 293/440 | 66,59% | 62,50% | 1 521 | 311 | 42,05 |
| Consenso | 203/224 | 90,63% | 31,82% | 359 | 49 | 84,45 |
| MiniLM com mínimo | 83/85 | 97,65% | 12,07% | **289** | 6 | 42,05 |
| Consenso com mínimo | 72/73 | **98,63%** | 10,37% | 290 | 5 | 84,45 |

Na [prova](results/intent-pairs.json) havia 352 correspondências possíveis na vista parcial. A equipa filtrada recuperou 20,45% delas. Evitou 20 erros do consenso normal, perdeu 131 acertos e poupou 69 unidades de perda. Face ao MiniLM filtrado, o E5 adicional evitou um erro e custou 11 acertos. Para estas ligações, a perda empata a preço 11 por erro, sem contar o tempo de análise. A preço dez a diferença observada foi de uma unidade a favor do MiniLM. O intervalo descritivo de 95% da poupança por fonte da equipa foi de −0,023 a 0,031.

O consenso filtrado cumpriu o limiar agregado de precisão e decidiu nos oito lotes. Falhou os outros dois critérios, vencer todos os controlos e recusar todos os pares na vista disjunta. O filtro correu no avaliador, sem voltar a carregar os modelos. Os tempos acumulam chamadas de análise e excluem a filtragem. Não há prova de verificação independente nem fundamento para promoção. O MiniLM permanece no armazenamento de investigação.

### Paragem antecipada na pesquisa

A opção experimental `inputs.retrieval_stop="lexical_margin"` tenta poupar os dois codificadores quando a pesquisa por palavras encontra um vencedor claro. Exige pelo menos quatro passagens, vantagem de 1,75 vezes sobre o segundo resultado e três termos diferentes em comum com a pergunta, dois deles presentes no máximo num quarto das passagens. A igualdade exata continua a ter prioridade. Escolhemos o limiar depois de estudar as 48 perguntas da prova anterior. Nelas, as 18 paragens simuladas tinham a mesma passagem inicial que a equipa.

#### Novas perguntas nos mesmos artigos

O [plano](reading-stop-plan.json) excluiu todas as perguntas iguais às anteriores depois de remover espaços nas extremidades e normalizar maiúsculas e minúsculas. Restaram 10 521 perguntas. Para cada artigo, o menor hash definiu uma pergunta nova. Os três percursos tiveram o mesmo limite de três passos, 3 500 MiB e 90 segundos. A pontuação procurou pelo menos uma resposta de referência completa nas coordenadas recuperadas. Basta uma resposta alternativa válida. Não houve geração.

| Percurso via MCP | Primeira passagem | Contexto de três | Carregamentos | Passos | Segundos de análise |
|---|---:|---:|---:|---:|---:|
| BM25 sem codificadores | 39/48 | 40/48 | 0 | 48 | 0,44 |
| Cooperação habitual com divisão de passagens longas | 37/48 | 39/48 | 62 | 110 | 388,60 |
| Mesma cooperação com paragem antecipada | 38/48 | 40/48 | 46 | 94 | 312,77 |

Nos [resultados](results/reading-stop.json), as 15 paragens acertaram logo na primeira passagem. A opção recuperou uma resposta e perdeu zero face à equipa habitual. Poupou 16 carregamentos e 19,5% do tempo de análise acumulado, embora o percentil 95 tenha subido de 20,18 para 21,27 segundos. Houve quatro processos em paralelo com ordem alternada e a primeira parte coincidiu com ensaios de instalação. Os tempos excluem a preparação do servidor, as prévias e a paridade. As 12 verificações por `ask` em PT e EN e por CLI coincidiram. Nesta amostra a pesquisa lexical sozinha atingiu o mesmo total de contextos corretos com custo inferior.

A função determinística, aplicada às 10 521 perguntas **incluindo as 48**, indicou 3 935 paragens (37,40%). A primeira passagem continha a resposta em 3 876 (98,50%). Com vizinhas foram 3 895 (98,98%), com 40 falhas em 25 artigos. O restante universo não passou pelos modelos. Os dados permitem avaliar mudança de pergunta nos mesmos documentos. Esta precisão mede localização e não garante a correção de uma decisão automática.

#### Transferência para intervenções em reuniões

Mantivemos o limiar e repetimos [847 prévias e análises](results/meeting-stop.json) por MCP em 137 transcrições Product de QMSum já usadas em M05. O [plano](meeting-stop-plan.json) permitiu um passo e zero modelos. Cada linha junta oito intervenções. Se o motor divide a linha, só contam as intervenções com carateres dentro da passagem devolvida. A métrica principal é deliberadamente permissiva. Basta tocar numa intervenção de um intervalo marcado como relevante.

| Partição | Perguntas | Paragens | Primeira passagem relevante | Algum contacto no contexto | Todas as intervenções de pelo menos um intervalo tocadas |
|---|---:|---:|---:|---:|---:|
| Treino | 593 | 28 | 22 | 23 | 4 |
| Validação | 125 | 4 | 1 | 1 | 0 |
| Teste | 129 | 9 | 5 | 5 | 0 |
| Total | 847 | 41 | 28 | 29 | 4 |

A cobertura foi 4,84%. Mesmo com esta condição permissiva, só 70,73% das paragens localizaram uma intervenção relevante. O intervalo descritivo por grupos de participantes foi 56,67%–82,50%. A transferência falhou o mínimo de 98%.

O [ensaio emparelhado posterior](meeting-pairs-plan.json) repetiu **as 41 paragens**, com os acertos e os erros conhecidos. Os dois percursos tiveram agora três passos, os mesmos pesos disponíveis e divisão de passagens longas. As 41 paragens [reproduziram o contexto](results/meeting-pairs.json) em 0,37 segundos acumulados. Usar os especialistas corrigiu uma das 12 falhas e perdeu um acerto, mantendo 29/41. Onze perguntas continuaram sem qualquer contacto relevante. O número de perguntas com um intervalo de intervenções todo tocado subiu de quatro para cinco. Foram 53 carregamentos e 282,67 segundos de análise acumulados em três processos. Não houve falhas de execução. Os 806 casos sem paragem ficam fora desta comparação.

**Decisão** — manter a opção desligada por defeito. A margem lexical poupa trabalho em artigos e falha como indicador geral de suficiência. A repetição com os dois codificadores também deixou os mesmos onze contextos por localizar. Antes de pedir mais votos sobre uma passagem, medir o efeito de procurar evidência em locais separados da mesma fonte com o mesmo limite de leitura. As três provas são diagnósticos suplementares fora do registo de promoção. [Acesso e reprodução](access-060.md#paragem-lexical-em-artigos-e-reuniões).

#### Procurar em pontos separados com o mesmo limite de leitura

A [reavaliação das classificações seladas](results/meeting-dispersion.json) manteve a primeira passagem e escolheu as duas restantes por ordem de relevância, recorrendo às vizinhas quando necessário para respeitar o limite de carateres original de cada pergunta. Usou sempre três passagens inteiras. Não houve novas chamadas nem verificações adicionais de desempate.

| Classificação e população | Com alguma intervenção relevante | Com todas as intervenções de um intervalo tocadas | F1 médio por pergunta | Carateres lidos |
|---|---:|---:|---:|---:|
| BM25, 847 perguntas | 379 → 477 | 68 → 40 | 0,1697 → 0,1655 | 1 281 214 → 1 167 932 |
| BM25, 129 de teste | 56 → 72 | 13 → 7 | 0,1605 → 0,1601 | 177 948 → 160 584 |
| BM25, 41 paragens | 29 → 33 | 4 → 2 | 0,2685 → 0,2336 | 58 792 → 54 496 |
| Equipa, mesmas 41 | 29 → 34 | 5 → 2 | 0,2633 → 0,2411 | 59 682 → 55 790 |

Em cada célula a primeira medição usa vizinhas e a segunda dá prioridade à relevância. No conjunto das 847 perguntas houve 108 novos contactos e dez perdas. O ganho líquido de 11,57 pontos percentuais teve intervalo por participantes de 9,04 a 14,18 pontos. O intervalo da diferença de F1 incluiu zero. O número de intervenções tocadas subiu de 17 222 para 17 762 apesar da redução de carateres. As partições sobrepõem-se aos totais. Os limites são emparelhados dentro de cada classificação, podendo diferir entre a equipa e o BM25.

A distribuição da leitura ajudou a encontrar um ponto de entrada e prejudicou a localização de um intervalo inteiro. Esta análise posterior permite distinguir os dois objetivos. Falta comparar as estratégias numa fonte independente. O [avaliador](meeting_dispersion.py) não altera a política do motor.

### Escolha pelo menor tempo observado

A [opção de qualificação offline](../docs/operations.md#find-the-least-expensive-sufficient-configuration) responde a uma pergunta diferente da [escolha pelo ganho médio](#escolha-sem-acesso-ao-resultado-da-aplicação). Entre todos os especialistas individuais e equipas com medições comparáveis que satisfazem as condições nas duas aplicações conhecidas, qual consumiu menos tempo acumulado? A aplicação oculta não entra na invocação da CLI. Se nenhuma opção satisfizer as condições nos dois pares de treino, o seletor adia.

O [plano retrospetivo](fitcost-plan.json) reutiliza 21 aplicações de sete ensaios. O Belebele não tem outra origem comparável. Há quatro invocações por aplicação. Os requisitos base são os da auditoria individual, cobertura mínima de 50% entre os elegíveis e F1 ≥ 0,8 ou perda por origem ≤ 0,5 quando cada erro custa dez. Os limites são pontos de ensaio escolhidos para esta análise. Não constituem uma política de produção. As três variantes alteram respetivamente a cobertura, o percentil 95 da latência por pedido ou o pico de memória observado. Cada variante parte dos requisitos base.

| Limites | Existia opção adequada | Escolha cumpriu | Escolha falhou | Adiou apesar de haver opção | Adiou sem opção | E5 fixo cumpriu |
|---|---:|---:|---:|---:|---:|---:|
| Base | 17 | 8 | 5 | 6 | 2 | 9 |
| Cobertura de 80% | 9 | 5 | 1 | 3 | 12 | 6 |
| Latência até 10 s | 12 | 5 | 2 | 6 | 8 | 9 |
| Pico até 1 024 MiB | 0 | 0 | 0 | 0 | 21 | 0 |

No [resultado base](results/fitcost.json), três de cinco escolhas individuais e cinco de oito escolhas de equipas passaram. Quatro falharam em precisão e uma em cobertura. Entre as oito escolhas válidas, apenas uma coincidiu com o menor tempo observado na aplicação oculta. Em outras quatro, o custo adicional foi inferior a 5%. As três restantes levaram mais do dobro do tempo da opção suficiente mais rápida. O tempo inclui o volume do trabalho original. O tamanho dos lotes e a carga da estação podem mudar a ordem, sobretudo quando a diferença é pequena.

Seis aplicações passaram com o seletor e com o E5. Apenas o seletor passou no GNOME Clocks e no KDialog. Apenas o E5 passou no Findutils, GNOME Connections e GNOME Logs. A atribuição global fixa cumpriu em 14 das 18 aplicações em que foi medida, contra oito do seletor no mesmo subconjunto. No cenário de latência cumpriu em três dessas 18. O E5 cumpriu em nove das 21. A ausência de uma opção de 1 024 MiB aplica-se aos picos observados nestas configurações.

A repetição usa medições anteriores, incluindo as mesmas aplicações em diferentes combinações de treino. As origens ocultadas simulam a transferência. A avaliação não demonstra que o método escolhido esteja instalado, continue adequado noutro motor ou seja superior em pedidos individuais. A opção permanece administrativa. Não há promoção.

O recurso automático ao E5 quando a comparação adia a escolha também tem um custo. No cenário base recuperaria três das oito aplicações adiadas e introduziria cinco decisões de configuração abaixo dos 98% de precisão. Duas destas cinco também excederiam a perda permitida. Esta leitura posterior usa as entradas de `results.base.cases` sem escolha e verifica `errors["e5-small"]` em cada uma. A falta de uma escolha justificada deve continuar visível.

#### Integridade da população comparada

A [primeira instalação](results/selection-audit-fitcost.json) conseguia escolher uma configuração quando o primeiro registo por nome estava sem auditoria e os dois restantes tinham denominadores de seleção incompatíveis. A [segunda instalação](results/selection-audit-peercheck.json) verifica as contagens disponíveis por origem, independentemente do método que aparece em primeiro. Rejeitou a comparação alterada e manteve a escolha com as duas alternativas comparáveis. As 84 respostas de seleção anteriores foram reproduzidas integralmente em processos novos. A [grelha sintética](results/fitcost-grid.json) cruzou três estados da contagem com seis ordens dos registos. Houve 72 rejeições por incompatibilidade, 84 escolhas e seis recusas por falta de prova. Estes casos artificiais verificam o contrato. Não acrescentam medições da qualidade dos modelos. [Reprodução](access-060.md#escolher-uma-configuração-suficiente-offline).

### Atribuição global em três aplicações novas

A atribuição global cumpriu os requisitos base em 14 das 18 aplicações em que estava disponível na análise retrospetiva. Isso motivou a [prova previamente fixada](price-transfer-plan.json) no GNOME Maps, GNU nano e KTextEditor. Excluímos mensagens coincidentes com as 24 aplicações anteriores. Cada catálogo forneceu 80 mensagens em inglês e três listas de 80 traduções portuguesas. A lista principal manteve 64 pares e substituiu 16 destinos. A lista completa manteve os 80 pares. Na lista disjunta todos os destinos eram alheios às 80 origens. As três listas de cada aplicação partilham as origens e não são réplicas independentes.

Os três métodos com modelos passaram pelo mesmo MCP. Cada chamada admitia 120 segundos, 3 500 MiB, dois threads e 36 passos. O controlo lexical usa Jaccard recíproco no avaliador. O custo de adiar uma tradução disponível é um. O erro custa dez e não é contado novamente como omissão. O silêncio sobre um destino ausente custa zero. A [análise emparelhada](results/price-transfer.json) mede a duração de `analyze` sem prévia, verificações de exclusão ou paridade. Os três processos correram em paralelo com ordem alternada. Uma parte da execução coincidiu com testes da instalação, pelo que os tempos não estabelecem garantias de latência.

| Método nas listas parciais | Certas / aceites | Precisão | Cobertura em 240 | Perda a preço dez | Perda a preço um | Segundos acumulados |
|---|---:|---:|---:|---:|---:|---:|
| Adiar todas | 0/0 | — | 0% | 192 | 192 | — |
| Jaccard | 27/39 | 69,23% | 16,25% | 276 | 168 | 0,02 |
| E5 | 151/160 | 94,38% | 66,67% | 130 | 49 | 19,52 |
| MiniLM | 143/157 | 91,08% | 65,42% | 184 | 58 | 18,50 |
| Atribuição global | 154/162 | 95,06% | 67,50% | 116 | 44 | 37,92 |

A equipa recuperou 17 acertos do E5 e perdeu 14. Evitou sete erros e introduziu seis. Ambos cometeram os mesmos dois erros. Todos os acertos da equipa nas listas parciais estavam presentes em pelo menos um dos codificadores individuais. Assim, a melhoria líquida veio de escolher entre propostas existentes. Nenhum método atingiu os 98% de precisão no agregado parcial.

| Aplicação | Perda E5 | Perda MiniLM | Perda da equipa | Acertos / aceites pela equipa | Falsas ligações da equipa na lista disjunta |
|---|---:|---:|---:|---:|---:|
| GNOME Maps | 40 | 63 | 41 | 51/54 | 12 |
| GNU nano | 18 | 75 | 31 | 53/55 | 18 |
| KTextEditor | 72 | 46 | 44 | 50/53 | 16 |

Nas listas parciais a equipa venceu todas as referências apenas no KTextEditor. Nas completas alcançou 196/199 contra 189/193 do E5 e 178/185 do MiniLM. A equipa continuou abaixo de 98% no GNOME Maps, com 63/66. Nas disjuntas houve 46 ligações falsas da equipa, 54 do E5, 80 do MiniLM e 16 do controlo lexical. A execução concluiu as 27 análises e as 27 verificações de exclusão. As nove comparações de paridade do percurso de atribuição nas listas parciais, por `ask` nos dois idiomas e pela CLI, coincidiram. **A promoção foi rejeitada** pelos resultados por aplicação, a precisão e as ligações em listas disjuntas. A medição suplementar não entra no registo de promoção.

#### O que o acordo entre codificadores consegue filtrar

O [diagnóstico posterior](results/price-support.json) usa apenas os pares selados. Simulámos exigir que a atribuição coincidisse com o E5 e que os dois individuais tivessem escolhido em comum pelo menos um oitavo do comprimento da maior lista, com um mínimo de três. Reutilizámos apenas a regra de contagem do filtro de sobreposição. As ligações recíprocas dos dois individuais não equivalem às âncoras estritas do motor.

Nas três aplicações novas este filtro eliminou as 46 ligações disjuntas. Nas listas parciais deixou 137 acertos em 139 decisões, contra 154 em 162. A precisão agregada subiu a 98,56% com cobertura de 57,92%, mas no KTextEditor ficou em 46/48 (95,83%). Ao reaplicar a mesma simulação às previsões anteriores do Belebele, permaneceram 232 ligações falsas em listas disjuntas. Duas perguntas podem ser muito semelhantes sem serem traduções. O acordo também pode reproduzir o mesmo erro. A regra não foi integrada. [Acesso e reprodução](access-060.md#atribuição-global-em-aplicações-novas).

### Correspondência por campos sem ordem fixa

No [plano das alternativas](option-fields-plan.json), mantivemos as 266 propostas do consenso nas listas parciais e as 133 nas disjuntas do Belebele. Para verificar cada proposta, o MCP recebeu as quatro alternativas em linhas individuais, ordenadas por texto em cada idioma. Cada lote continha até 32 propostas. O avaliador repôs a ordem de origem de cada lado antes de enviar as linhas. Não enviou a pergunta, a passagem, a opção certa ou os identificadores. As traduções de 208 das 412 perguntas estavam disponíveis na vista parcial. A disjunta não tinha correspondências válidas. As duas vistas são dependentes.

| [Verificação](results/option-fields.json) | Acertos / decisões parciais | Perda parcial | Blocos com precisão ≥98% | Erros na vista disjunta |
|---|---:|---:|---:|---:|
| MiniLM, três de quatro, principal | 182/199 | 196 | 0/8 | 31 |
| MiniLM, quatro de quatro | 148/152 | 100 | 5/8 | 8 |
| E5, três de quatro | 175/186 | 143 | 1/8 | 25 |
| E5, quatro de quatro | 133/134 | 85 | 7/8 | 5 |
| Ambos, os mesmos quatro pares de linhas | 118/119 | 100 | 7/8 | 4 |

Cada erro custa dez e cada pergunta com tradução disponível mas sem decisão custa um. Adiar tudo custaria 208. O critério principal reduziu a perda de 212 na [verificação com as alternativas juntas](results/question-options.json) para 196. Falhou a precisão e o controlo disjunto. Trocar ciclicamente o registo de destino de cada conjunto de linhas anulou todas as decisões do critério principal. As 42 chamadas de alinhamento e os 42 controlos de exclusão passaram, tal como as seis verificações de paridade. O máximo de 61 passos por bloco e vista inclui a proposta anterior e os dois verificadores.

#### Repetição no motor

O [ensaio posterior](record-check-plan.json) repetiu os 21 lotes do E5 com `alignment_records` e quatro campos obrigatórios. As [ligações, linhas de suporte, passos e carregamentos](results/record-check.json) coincidiram com a reconstituição independente dos resultados anteriores. Nenhuma ligação saiu das propostas originais. A verificação acrescentou 42 carregamentos e 243 passos ao trabalho de formular as propostas. Agrupar linhas não acrescentou inferência à verificação por campos. Houve quatro abstenções de lote, 42 recusas preventivas por orçamento ou risco e seis comparações iguais em CLI e `ask` nos dois idiomas.

Os 99,25% de precisão do E5 vieram com 32,52% de cobertura das 412 perguntas. Escapou um erro na vista parcial e cinco na disjunta. Exigir também o MiniLM eliminou um falso positivo na lista disjunta, perdeu 15 acertos na parcial e manteve o erro nessa lista. Este limiar foi escolhido depois de conhecidos os resultados. A repetição comprova a implementação e fica fora da qualificação independente.

### Catálogo bilingue de aplicações

O [plano](directory-plan.json) fixou a comparação antes de executar os modelos. O consumidor local `directory` usou o mesmo MCP sem regras próprias no motor. Partiu de 54 entradas de sistema com nome, comentário e palavras-chave de base e em português genérico. Cada lado foi ordenado de forma independente. A lista parcial tinha 21 traduções válidas para 27 entradas, a completa tinha 27 e a disjunta zero. Cada modelo viu os três valores ordenados por texto, numa linha única ou em três linhas consecutivas por entrada. A maioria exigia dois pares de campos. A avaliação estrita exigia três e foi calculada a partir das mesmas respostas.

| [Método](results/directory.json) | Acertos / decisões parciais | Perda parcial | Acertos / decisões completas | Falsas ligações disjuntas | Tempo nas três vistas |
|---|---:|---:|---:|---:|---:|
| Nome exato e único | 3/3 | 18 | 3/3 | 0 | — |
| Jaccard recíproco | 14/15 | 16 | 18/19 | 8 | — |
| E5 numa linha | 21/21 | 0 | 27/27 | 5 | 16,42 s |
| MiniLM numa linha | 21/24 | 30 | 27/27 | 13 | 16,41 s |
| Consenso numa linha | 17/17 | 4 | 23/23 | 1 | 32,82 s |
| E5 com maioria | 20/20 | 1 | 26/26 | 1 | 18,38 s |
| MiniLM com maioria | 19/19 | 2 | 25/25 | 2 | 18,02 s |
| Consenso com maioria, principal | 12/12 | 9 | 17/17 | 1 | 37,08 s |
| E5 estrito | 15/15 | 6 | 18/18 | 0 | reutilizado |
| MiniLM estrito | 9/9 | 12 | 13/13 | 0 | reutilizado |
| Consenso estrito | 4/4 | 17 | 6/6 | 0 | reutilizado |

Todas as configurações com maioria tiveram precisão de 100% na vista parcial. A cobertura foi 74,07% com E5, 70,37% com MiniLM e 44,44% com consenso. Ao acrescentar o segundo codificador ao E5 com maioria, perdemos oito acertos na vista parcial e nove na completa. O número de erros na disjunta ficou igual. O tempo das chamadas de análise passou de 18,38 para 37,08 segundos, os carregamentos de seis para doze e os passos de 39 para 75. Cada chamada tinha o mesmo teto de 36 passos, 3 500 MiB e 120 segundos. Os tempos excluem pré-visualização, controlos e paridade. Houve 18 análises, 27 recusas preventivas e três verificações de paridade do E5 com maioria.

A regra principal falhou duas condições, a perda e a ausência de erros na vista disjunta. O E5 numa linha recuperou todas as traduções disponíveis nas duas primeiras vistas, mas sugeriu cinco pares incorretos na terceira. A unanimidade dos três campos do E5 foi a configuração com mais acertos parciais entre as que rejeitaram todos os pares disjuntos. É um resultado secundário numa amostra pequena com vistas dependentes e possível sobreposição de autores ou termos com estudos de tradução de interfaces. Manter a revisão das propostas. Nenhuma promoção.

### Vale a pena pedir a segunda opinião logo no início?

O [plano de comparação](single-fields-plan.json) deixou cada codificador propor as ligações e verificar as quatro alternativas sozinho. Comparámos cada execução com a equipa que tinha proposto por consenso e verificado com esse mesmo codificador. Para as propostas reutilizámos as respostas originais às mesmas perguntas. Para verificar os campos dos individuais fizemos 61 novas chamadas ao MCP com pesos reais e 122 controlos de risco e orçamento. Cada política pôde usar até 64 passos por bloco e vista. O máximo observado foi 39. Nenhuma operação de verificação das propostas individuais devolveu ligações exteriores ao conjunto de propostas. A comparação é posterior à escolha do limiar.

| [Proposta e verificação](results/single-fields.json) | Acertos / decisões parciais | Cobertura parcial | Perda parcial | Blocos ≥98% | Carregamentos na vista parcial | Erros na disjunta |
|---|---:|---:|---:|---:|---:|---:|
| E5 nas duas etapas | 138/141 | 34,22% | 100 | 5/8 | 48 | 6 |
| Consenso e E5 | 133/134 | 32,52% | 85 | 7/8 | 58 | 5 |
| MiniLM nas duas etapas | 157/162 | 39,32% | 101 | 5/8 | 48 | 12 |
| Consenso e MiniLM | 148/152 | 36,89% | 100 | 5/8 | 58 | 8 |

A equipa com E5 recuperou três acertos, perdeu oito e evitou dois dos três erros do E5 individual na vista parcial. A perda caiu de 100 para 85 porque o ensaio atribuiu a cada erro o custo de dez omissões. Se um erro custasse o mesmo que uma omissão, a perda do individual seria 73 e a da equipa 76. O ponto de igualdade é 2,5 omissões por erro. Com o MiniLM, o consenso evitou um erro e perdeu nove acertos líquidos, pelo que a perda só melhorou uma unidade. Os intervalos por pergunta para a redução da perda, com reamostragem dos oito blocos, incluem zero em ambos os casos. Os tempos somados da proposta e da verificação com E5 foram 131,44 s no individual e 159,46 s na equipa. As etapas decorreram em execuções distintas.

A [auditoria dos pares de linhas](results/single-fields-audit.json) mostrou que todas as propostas do consenso já faziam parte das listas de ambos os individuais. Aplicar o consenso **depois** da verificação do E5 retiraria quatro acertos e nenhum dos três erros. Aplicá-lo **antes** mudou também os candidatos comparados em cada lote. Foi nessa segunda mudança que desapareceram dois erros, saíram mais quatro acertos e entraram três. Portanto, os dois modelos tinham concordado nas duas propostas erradas. A verificação por campos acabou por as rejeitar. Só exigir textos de alternativas idênticos teria mantido sete acertos do E5 na vista parcial e ainda duas ligações falsas na disjunta.

#### O efeito de mudar os lotes

Repetimos a verificação só com o E5 em [dois controlos](quota-plan.json), com uma ordenação fixa por hash dos índices em cada bloco e vista. O primeiro reduziu a lista ao número de propostas do consenso e repôs a ordem original. O segundo conservou todas as propostas do E5, mudando apenas os lotes em que concorriam. Mantivemos o limite de 64 passos e os quatro pares de campos obrigatórios.

| [Comparação](results/quota.json) | Propostas parciais | Acertos / decisões parciais | Perda parcial | Passos na vista parcial | Erros na disjunta |
|---|---:|---:|---:|---:|---:|
| E5 original | 336 | 138/141 | 100 | 266 | 6 |
| Consenso e E5 | 266 | 133/134 | 85 | 297 | 5 |
| E5, redução por hash | 266 | 108/109 | 110 | 233 | 3 |
| E5, lotes reordenados | 336 | 137/138 | 81 | 266 | 6 |

Ambos os controlos eliminaram os mesmos dois erros que o consenso na vista parcial. A redução por hash custou 30 acertos líquidos e depende de conhecer o tamanho da lista da equipa. A simples redistribuição do E5 mudou 17 decisões, recuperou sete acertos, perdeu oito e eliminou os dois erros. Conseguiu quatro acertos a mais do que a equipa com o mesmo número de erros e dez carregamentos a menos. Na vista disjunta manteve os seis erros originais. Foram 50 análises com 100 controlos preventivos. Uma única ordenação por bloco permite detetar sensibilidade à constituição do lote. É insuficiente para recomendar essa ordenação.

A [análise de custo](results/field-costs.json) compara as quatro políticas originais com o adiamento, sem atribuir um custo ao tempo ou aos controlos. Na vista parcial, para um preço de erro de uma a cinco omissões, o MiniLM individual teve o menor custo entre as alternativas avaliadas nessa gama. A seis empatou com a equipa verificada por E5. A dez a equipa liderou essas quatro políticas. A 133 empatou com o adiamento. Na disjunta, adiar ganhou sempre. A redistribuição posterior do E5 ficou fora desta escolha. A sua perda de 81 a preço dez mostra que atribuir ao segundo modelo a redução de 100 para 85 seria prematuro.

O critério para a próxima experiência é manter os mesmos concorrentes de cada registo em todas as alternativas, variar apenas a presença do segundo modelo e verificar a estabilidade com várias partições. Manter as propostas experimentais sem ativação automática.

### Listas completas de concorrentes

O [plano](whole-plan.json) repetiu a comparação das perguntas com todos os campos das duas listas disponíveis para cada verificador. O motor conservou até 208 linhas por ficheiro sem separar os candidatos em pedidos diferentes. Cada registo continuou a ter quatro alternativas sem ordem fixa. Os três métodos de proposta receberam apenas as perguntas. Os dois verificadores receberam apenas as alternativas. O avaliador calculou as interseções depois da selagem. As 48 listas de propostas coincidiram com as anteriores. O orçamento máximo de 64 passos por política, bloco e vista incluiu as duas etapas.

| [Proposta e verificação](results/whole.json) | Acertos / decisões parciais | Cobertura parcial | Perda parcial | Blocos ≥98% | Carregamentos na vista parcial | Erros na disjunta |
|---|---:|---:|---:|---:|---:|---:|
| Só campos com E5 | 124/126 | 30,58% | 104 | 6/8 | 32 | 7 |
| E5 nas duas etapas | 124/125 | 30,34% | 94 | 7/8 | 48 | 5 |
| MiniLM e E5 | 124/126 | 30,58% | 104 | 6/8 | 48 | 6 |
| Consenso e E5, principal | 120/121 | 29,37% | 98 | 7/8 | 64 | 5 |
| Só campos com MiniLM | 149/154 | 37,38% | 109 | 5/8 | 32 | 12 |
| E5 e MiniLM | 148/152 | 36,89% | 100 | 5/8 | 48 | 9 |
| MiniLM nas duas etapas | 149/154 | 37,38% | 109 | 5/8 | 48 | 11 |
| Consenso e MiniLM | 143/147 | 35,68% | 105 | 5/8 | 64 | 8 |

A hipótese principal falhou. Usando o E5 para verificar, acrescentar o MiniLM à proposta perdeu quatro acertos e manteve todos os erros nas duas vistas. A precisão agregada foi 99,20% com o E5 e 99,17% com a equipa. Nos dois casos só sete blocos atingiram 98%. A redução da perda por pergunta teve intervalo de −0,0195 a −0,0024 entre os blocos estudados. O tempo acumulado na vista parcial passou de 171,73 s para 217,69 s e os passos de 288 para 352. São somas de chamadas concorrentes no mesmo anfitrião. Com o MiniLM a verificar, o consenso perdeu seis acertos e evitou um erro na vista parcial. A redução da perda foi quatro unidades, com intervalo por pergunta de −0,0193 a 0,0581, e evitou três erros na disjunta.

Nas 112 análises e 176 recusas preventivas, o limite máximo observado por método e pedido composto foi 44 passos. A primeira verificação de campos com E5 na vista parcial coincidiu com `ask` nos dois idiomas e com a CLI. As 32 repetições em que se trocaram as posições dos registos, incluindo mudanças através da fronteira entre carregamentos, mantiveram **todas as ligações e as respetivas linhas** após inverter as permutações.

O ganho aparente da equipa com E5 desapareceu ao fixar a concorrência. A lista integral inclui alternativas que antes tinham ficado de fora, pelo que a diferença de cobertura entre este ensaio e o dos lotes não é uma comparação isolada do algoritmo. A experiência usa perguntas já observadas. O alinhamento continua experimental e a seleção automática de equipas não foi ativada.

### Duas restrições para planear uma revisão offline

O [ensaio suplementar de Q07](package-review-plan.json) usa os 130 pacotes reais da instalação local, separados em oito filas de 16 ou 17 pacotes por rotação dos hashes ordenados. A tarefa é escolher arquivos inteiros para uma revisão de integridade que permita inspecionar o maior número de ficheiros. Cada arquivo ocupa blocos de 64 KiB arredondados para cima. Simulámos uma capacidade de transferência de 15% e outra de 50% do total de blocos em cada fila, sempre com espaço para o menor pacote. Há quatro lugares por revisão. A solução sem o limite de lugares foi medida à parte.

| [Capacidade](results/q07-package-review.json) | Filas | Ótimos sem limite que excederam quatro lugares | Ficheiros com limite | Controlo por ficheiros/bloco | Quatro maiores contribuições da solução sem limite |
|---|---:|---:|---:|---:|---:|
| 15% | 8 | 7 | 9 072 | 2 888 | 9 060 |
| 50% | 8 | 8 | 14 257 | 2 888 | 14 257 |

Cada combinação de fila e capacidade fez dois pedidos diferentes, com e sem limite de artigos. O MCP propôs uma solução por CP-SAT e o programa dinâmico independente conferiu cada decisão crítica. O avaliador enumerou todos os subconjuntos possíveis depois da selagem. Os 32 pedidos por `analyze` devolveram ótimos confirmados. Os 64 pedidos por `ask` em português e inglês e os 32 por CLI atingiram os mesmos valores ótimos, com testemunhos viáveis e provas rastreadas. Foi avaliado o valor objetivo, pois pode haver várias soluções com o mesmo valor. Não houve carregamentos de modelos nem geração. Com orçamento de apenas um passo, os 32 controlos foram recusados sem iniciar o solver.

Nos 16 cenários limitados, ordenar pelo quociente entre ficheiros e blocos perdeu sempre. Cortar a solução anterior para os quatro artigos com mais ficheiros empatou em 15 casos e perdeu 12 ficheiros no restante. As 16 chamadas de análise com o limite consumiram ao todo 9,12 s, face a 9,12 s sem limite por arredondamento a duas casas. O pico medido foi 100 636 KiB. Os perfis de capacidade partilham as filas e os tamanhos das amostras são pequenos. Os valores medem membros de arquivo que poderiam ser revistos. A prova não inclui uma instalação dos subconjuntos, dependências transitivas ou revisão dos conteúdos. Não representa uma nova população KPLIB. Os quatro agregados diretos continuam fora da promoção.

### Previsões trimestrais em duas séries portuguesas

A [prova suplementar](horizon-plan.json) usou dados mensais do Eurostat sobre [dormidas e indústria transformadora](access-060.md#portugal-mensal). As duas séries têm unidades distintas e exposição a choques comuns. Janeiro de 2000 a dezembro de 2005 dão o histórico inicial. Os 24 trimestres seguintes permitem simular a seleção e observar erros. Foram pontuados todos os 56 trimestres de 2012 a 2025 por série. Cada pedido antecipa os três meses seguintes, sem sobreposição entre alvos. Só o passado de cada janela entra no pedido. A edição das séries pode incluir revisões posteriores. Esta prova complementa Q04 e Q05 e não altera as respetivas populações.

O [seletor](../docs/engine.md#choosing-a-seasonal-forecast-from-past-decisions) compara duas regras simples com `rolling` e `phase`. Cada candidato recebe os seis anos anteriores à sua projeção. O seletor recebe doze anos para reconstruir janelas anteriores. Para controlar essa diferença, fixámos [uma segunda execução](horizon-long-plan.json) com doze anos para os métodos fixos antes de abrir o resultado principal. Os [resultados originais](results/horizon.json) e o [controlo](results/horizon-long.json) têm os mesmos alvos. O erro absoluto médio e a largura usam a unidade mensal de cada série. As três contagens indicam quantos dos 56 valores ficaram na banda em cada posição do trimestre.

| Série | Estratégia | Anos de entrada | Erro médio | Meses 1 / 2 / 3 | Largura média | Tempo total de analyze |
|---|---|---:|---:|---|---:|---:|
| Dormidas | Repetição anual | 6 | 942 593 | — | — | — |
| Dormidas | rolling | 6 | 928 525 | 47 / 45 / 48 | 3 261 605 | 3,95 s |
| Dormidas | phase | 6 | 602 830 | 36 / 37 / 39 | 1 354 033 | 15,48 s |
| Dormidas | prequential | 12 | 741 075 | 47 / 43 / 47 | 3 083 392 | 17,93 s |
| Dormidas | rolling | 12 | 922 956 | 48 / 45 / 48 | 3 212 458 | 4,10 s |
| Dormidas | phase | 12 | 474 045 | 39 / 46 / 46 | 1 778 843 | 16,27 s |
| Indústria | Repetição anual | 6 | 4,388 | — | — | — |
| Indústria | rolling | 6 | 4,458 | 48 / 48 / 51 | 17,12 | 4,00 s |
| Indústria | phase | 6 | 4,125 | 39 / 40 / 39 | 12,43 | 16,29 s |
| Indústria | prequential | 12 | 4,408 | 47 / 50 / 48 | 19,21 | 18,23 s |
| Indústria | rolling | 12 | 4,433 | 48 / 48 / 52 | 17,09 | 3,97 s |
| Indústria | phase | 12 | 3,933 | 51 / 49 / 46 | 22,56 | 15,90 s |

O seletor escolheu `phase` em 30 trimestres nas dormidas e apenas cinco na indústria. O custo de reconstituir o passado manteve-se mesmo quando a regra simples ganhou. Os [tempos](results/horizon-cost.json) incluem a folga de capacidade, excluem aquecimento e verificações de paridade e estão sujeitos à carga concorrente. A banda de `prequential` incluiu 137/168 dormidas mensais e 145/168 índices industriais. Cobriu todos os meses em 36 e 38 trimestres, respetivamente. A pontuação que soma a largura a vinte vezes a distância à banda favoreceu `phase` com doze anos nas dormidas e `rolling` com seis na indústria. Não atingimos 90% de cobertura mensal agregada com nenhuma das estratégias nas duas séries.

Nos dois ensaios, 656 pedidos estruturados de previsão e folga foram repetidos em português e inglês com resultados iguais. Incluem 96 pedidos de aquecimento. Cada pedido teve pré-visualização, rasto, zero modelos e zero geração. Também houve 20 verificações de paridade CLI e 20 recusas em risco crítico. Entre as 656 chamadas estruturadas, a maior duração foi 0,442 s e o maior pico de memória foi 65 056 KiB. Os limites eram 60 s, 1 024 MiB, uma thread e dois passos por pedido. O [avaliador](horizon_score.py) refez as 112 escolhas e as 336 bandas do seletor a partir das previsões seladas e dos erros disponíveis em cada data.

#### Quanto acrescentou a combinação em phase

O [diagnóstico posterior](results/horizon-value.json) reproduziu cada projeção de `phase` e a respetiva banda antes de retirar especialistas. Os controlos foram a última observação, a repetição anual, a mediana sazonal e a repetição com correção de nível. O melhor fixo é identificado depois de observar toda a avaliação. A escolha pelo histórico usa apenas o erro anterior dos quatro candidatos nas mesmas janelas de validação de `phase`. O ganho é a redução do erro médio. Os intervalos descritivos reamostram 14 anos, com 2 000 repetições. A dependência temporal pode persistir entre anos.

| Série com doze anos | Combinações em 56 | Erro de phase | Melhor fixo | Ganho face ao fixo e intervalo | Escolha individual pelo histórico | Ganho face à escolha e intervalo |
|---|---:|---:|---:|---|---:|---|
| Dormidas | 27 | 474 045 | 465 746 | −8 299 [−42 430, 27 995] | 485 001 | 10 956 [−16 723, 42 466] |
| Indústria | 46 | 3,933 | 4,388 | 0,454 [−0,051, 1,074] | 4,450 | 0,517 [0,180, 0,875] |

Na indústria, combinar melhorou 28 trimestres e piorou 18 face à escolha individual pelo histórico. Nos restantes dez a regra individual foi mantida. Nas dormidas foram 14 melhorias, 13 perdas e 29 empates. Retirar a correção de nível mais do que duplicou o erro de `phase` nas dormidas, de 474 045 para 959 320. Essa mesma regra sozinha foi a melhor nessa série. Na indústria, cada uma das quatro remoções agravou o erro médio com doze anos de entrada. Nenhum desses quatro intervalos de ganho excluiu zero.

**Decisão.** Manter as opções experimentais e o método habitual. A combinação teve benefício localizado. O novo seletor ficou atrás de `phase` em erro e tempo nas duas séries. A seguir, repetir a comparação com os quatro candidatos individuais acessíveis ao seletor, em dados novos e com horizontes mais longos. Conservar estes resultados como diagnóstico.

### Seleção de pares em previsões semestrais

A [prova suplementar](duo-plan.json) usa [três origens do Eurostat](access-060.md#três-origens-com-alvos-semestrais). Para cada semestre de 2018 a 2025, os cinco modos receberam os mesmos 18 anos anteriores e previram os seis meses ou os dois trimestres seguintes. Os dados referem-se a Portugal. As séries são da edição disponível na data da recolha e podem refletir revisões posteriores aos meses simulados. A série de consumo inclui quatro trimestres provisórios.

O modo `seasonal_single` escolhe entre última observação, repetição sazonal, mediana sazonal e correção de nível. O modo `seasonal_pair` admite também a média de cada par. A média precisa de baixar o erro absoluto médio e vencer o melhor individual em pelo menos sete das doze janelas anteriores. A previsão de cada janela precede o acesso ao respetivo alvo. A [reconstrução independente](duo_score.py) refez as propostas, os pesos iguais, as decisões, as bandas e as remoções a partir dos valores históricos e das respostas seladas.

Na [repetição local das duas séries já estudadas](results/duo-dev.json), a política que admite pares reduziu o erro de 4,873 para 4,285 pontos na indústria e de 479 738 para 478 299 dormidas. Com o mesmo histórico, `phase` conseguiu 3,933 e 474 045. Estas comparações posteriores usam componentes e não constituem validação nova.

#### Séries principais

[Erros absolutos médios por observação](results/duo.json), na unidade de cada série. O melhor fixo é identificado depois de observar toda a avaliação. O individual escolhido usa apenas o passado. A coluna de pares inclui os casos em que a regra optou por um só participante.

| Série | Melhor fixo dos quatro | Individual escolhido | Pares permitidos | rolling | phase | prequential |
|---|---:|---:|---:|---:|---:|---:|
| Leite entregue às centrais, milhares de toneladas | 2,822 | 3,107 | **2,343** | 2,888 | 2,432 | 2,399 |
| Desemprego total, milhares de pessoas | 22,573 | 25,938 | **21,177** | 23,144 | 21,490 | 22,573 |
| Consumo, milhões de euros em volume | 1 305,25 | 1 589,31 | 1 537,20 | 1 237,06 | **1 179,51** | 1 313,89 |

Face ao individual escolhido, permitir pares melhorou 13 semestres e piorou três no leite, melhorou oito e piorou dois no desemprego e dividiu três melhorias e três perdas no consumo. A redução média foi 24,58%, 18,35% e 3,28%, respetivamente. Os intervalos descritivos da redução em unidades originais foram [0,248, 1,320], [1,141, 8,656] e [−262,57, 348,24]. A reamostragem usou apenas oito anos por série. Os intervalos face ao melhor fixo incluíram zero no leite e no desemprego. No consumo, esse controlo ganhou [40,31, 464,67] milhões de euros de erro médio. As três séries partilham país e período.

| Série | Escolhas de par | Banda por posição em 16 casos | Todos os passos cobertos | Largura média | Segundos do individual / com pares / rolling |
|---|---:|---|---:|---:|---:|
| Leite | 16 | 12 / 14 / 15 / 15 / 14 / 15 | 9 | 11,15 | 3,58 / 3,59 / 1,20 |
| Desemprego | 10 | 14 / 14 / 15 / 14 / 13 / 15 | 11 | 98,81 | 4,23 / 3,89 / 1,47 |
| Consumo | 6 | 13 / 13 | 12 | 6 845,76 | 3,63 / 3,65 / 1,19 |

O [controlo posterior de escolha fixa](results/duo-frozen.json) conservou a decisão anterior a 2018. No leite, combinar a mediana sazonal e a correção de nível deu o mesmo resultado nos 16 casos que repetir a seleção. O erro aumentou de 2,343 para 2,926 ao retirar a mediana e para 2,856 ao retirar a correção. No desemprego, a dupla acionada juntou a última observação e a correção de nível. Repetir a escolha em cada semestre baixou o erro de 22,760 para 21,177. No consumo, substituir a correção de nível em seis semestres perdeu em todos os seis face a manter a escolha inicial. A melhor dupla observada depois de abrir os alvos teria dado 1 106,31. Esse valor mede uma possibilidade retrospetiva.

#### Verificações e transferência

As outras sete séries são diagnósticos relacionados. Nas cinco séries de laticínios a política com pares reduziu o erro face à escolha individual entre 0,40% e 10,73%. No desemprego abaixo dos 25 anos agravou o erro em 13,41% e nos 25 a 74 anos em 7,02%. A melhoria do total não se transferiu para os subgrupos.

As dez séries deram 160 casos, 800 chamadas `analyze` com previsão e cálculo da folga, 1 600 repetições por `ask`, 100 verificações CLI e 100 recusas de risco crítico. A paridade, o rasto e os controlos de zero modelos e zero geração passaram. O máximo de `analyze` foi 0,7981 s e 62 376 KiB, dentro dos limites de 60 s e 1 024 MiB. Os tempos incluem o custo do processo. Até três séries correram em simultâneo. As diferenças pequenas de duração não sustentam uma conclusão de desempenho.

**Decisão.** Preservar o modo habitual. O efeito de uma dupla depende dos participantes, da série e da frequência com que se volta a decidir. Repetir em locais novos com o par fixo escolhido em desenvolvimento, os quatro individuais e o custo completo de voltar a escolher. Não usar previsões contínuas para declarar a meta de 98% de precisão em decisões aceites.

### Transferência das escolhas portuguesas para 26 países

**Permitir um par melhorou a escolha entre quatro regras sazonais.** A comparação com o método habitual do MCP continua inconclusiva. Os pares usam algoritmos determinísticos sobre a mesma série. Não há aqui modelos de linguagem nem verificação independente.

O [desenho](eu26-design.json) usou apenas os dados portugueses de 2000 a 2017 para escolher os candidatos fixos. A cada semestre de 2012 a 2017 comparamos os quatro individuais e as seis médias de dois. O melhor individual foi sempre a correção de nível. Os melhores pares combinaram essa regra com a mediana sazonal no leite, a última observação no desemprego e a repetição sazonal no consumo. A política portuguesa de menor erro preferiu os pares nos dois primeiros setores e o individual no terceiro.

O [inventário](eu26-plan.json) reteve 65 de 78 séries do [Eurostat](access-060.md#transferência-das-escolhas-portuguesas-para-26-países), sem preencher lacunas. Em cada uma, sete estratégias receberam os mesmos 18 anos anteriores ao início de cada semestre de 2018 a 2025. O teste cobriu seis meses ou dois trimestres. Os valores seguintes são médias por país da redução percentual do erro absoluto médio (MAE) face ao controlo. Cada país tem o mesmo peso dentro de cada setor. Os intervalos descritivos de 95% usam 2 000 reamostragens dos países, que podem partilhar choques económicos.

| [Comparação](results/eu26.json) | Leite, 16 países | Desemprego, 23 | Consumo, 26 |
|---|---:|---:|---:|
| Admitir pares vs. selecionar só individuais | +5,00% [0,76, 9,33] | +5,38% [1,47, 9,24] | +7,08% [4,20, 10,07] |
| Vitórias / empates / derrotas por país | 10 / 0 / 6 | 14 / 1 / 8 | 21 / 1 / 4 |
| Semestres em que foi escolhido um par | 145/256 | 195/368 | 166/416 |
| Admitir pares vs. `rolling` | +8,47% [−1,16, 16,92] | +1,32% [−4,54, 6,79] | +0,53% [−6,23, 7,42] |
| Par fixo português vs. individual fixo português | +5,37% [−5,96, 15,37] | +13,80% [8,47, 17,55] | +18,97% [14,17, 23,47] |
| Admitir pares vs. manter a primeira escolha local | −4,02% | −1,25% | −0,30% |
| Admitir pares vs. melhor individual conhecido a posteriori | −2,66% | −3,89% | −3,77% |

A seleção com pares melhorou o resultado médio em seis, cinco e seis dos oito anos, respetivamente, face à seleção individual. O [diagnóstico posterior](results/eu26-sensitivity.json) repetiu a pontuação retirando cada ano à vez, sem alterar o histórico disponível ao motor. O ganho manteve-se nos três setores. No consumo, o par fixo venceu o individual fixo em 24 de 26 países no período completo, mas a vantagem média passou de +18,97% para −0,65% quando excluímos 2020 e 2021 juntos. O melhor individual observado em cada série depende dos resultados futuros. Serve para medir a margem de melhoria do seletor.

A banda da seleção com pares cobriu 1 304/1 536 observações de leite, 1 892/2 208 de desemprego e 640/832 de consumo. Cobriu os semestres inteiros em 146/256, 231/368 e 282/416 casos. A cobertura exige calibração adicional. O erro de previsão é contínuo e não entra na precisão de decisões binárias.

As 7 280 chamadas de análise passaram pela pré-visualização e repetição em português e inglês. Houve 910 comparações com a CLI e 910 recusas preventivas para risco crítico. A mediana das medianas por país de `analyze` foi de 108 a 109 ms com seleção de pares. O máximo de memória observado por análise foi de 64 728 KiB. Os oito processos concorrentes e uma interrupção do relógio da estação durante a campanha limitam a comparação temporal. O maior tempo medido pelo relógio monotónico por série e semestre foi de 11,22 segundos antes da despesa comum de preparação e avaliação. Não promovemos qualquer escolha automática.

### Recuperação de propostas com um segundo codificador

O [desenho exploratório](field-rescue-design.json) reaproveitou as [respostas integrais](results/whole.json) do MCP no Belebele. O E5 propõe uma ligação entre perguntas. Se as quatro alternativas a confirmam com o próprio E5, a ligação fica fechada. Quando a confirmação falha, o MiniLM pode confirmar a mesma proposta pelas alternativas. Não se pode trocar uma ligação já decidida nem voltar a usar a mesma linha. A composição é feita pelo avaliador.

| [Método](results/field-rescue.json) | Acertos / decisões parciais | Perda | Erros na vista disjunta | Carregamentos na parcial |
|---|---:|---:|---:|---:|
| E5 | 124/125 | 94 | 5 | 48 |
| MiniLM | 149/154 | 109 | 11 | 48 |
| E5 com recuperação pelo MiniLM | 163/167 | 85 | 10 | 80 |
| MiniLM com recuperação pelo E5 | 164/169 | 94 | 12 | 80 |
| E5 com acordo obrigatório nos campos | 109/110 | 109 | 4 | 80 |

O MiniLM acrescentou 39 acertos e três erros em 42 novas decisões. A cobertura passou de 30,34% para 40,53% das 412 perguntas. A precisão agregada desceu de 99,20% para 97,60% e apenas cinco dos oito blocos atingiram 98%. Nas listas sem correspondências válidas o número de erros duplicou. Ao preço de dez omissões por erro, a perda caiu nove unidades face ao E5. O intervalo descritivo por pergunta foi de −0,056 a +0,100 unidades poupadas. O segundo verificador foi necessário nos oito blocos. O custo das chamadas somadas passou de 171,73 para 292,97 segundos. O método usou 63 dos 64 passos por bloco. As duas sequências completas juntas exigiriam 72.

#### Trocar a pergunta dentro de cada tema

O [plano da segunda medição](alternate-plan.json) trocou cada pergunta pela outra do mesmo assunto nos dois idiomas. As 412 perguntas inglesas da vista parcial mudaram. Mantivemos 208 traduções disponíveis e os mesmos oito blocos, com ordem independente de cada lado. O MCP não recebeu as correspondências nem a resposta correta. A primeira tentativa falhou no controlo de recursos durante a comparação entre interfaces, com uma descontinuidade no relógio da estação. Não ficou nenhum bloco completo. A causa exata não foi recuperada. Conservámos o registo em `alternate-interrupted` e repetimos toda a execução com o plano original.

| [Nova execução](results/alternate.json) | Acertos / decisões parciais | Precisão | Blocos ≥98% | Perda | Erros na disjunta | Tempo parcial |
|---|---:|---:|---:|---:|---:|---:|
| E5 | 123/125 | 98,40% | 6/8 | 105 | 6 | 131,13 s |
| MiniLM | 152/156 | 97,44% | 5/8 | 96 | 7 | 127,08 s |
| E5 com recuperação pelo MiniLM | 168/171 | 98,25% | 6/8 | 70 | 7 | 219,08 s |
| MiniLM com recuperação pelo E5 | 169/174 | 97,13% | 5/8 | 89 | 9 | 218,48 s |
| E5 com acordo obrigatório nos campos | 106/107 | 99,07% | 7/8 | 112 | 4 | 219,08 s |

A recuperação pelo MiniLM acrescentou 45 acertos e um erro. A cobertura subiu de 30,34% para 41,50%. Face ao E5, a perda diminuiu de 105 para 70, com intervalo descritivo de 0,027 a 0,131 unidades poupadas por pergunta. Face ao MiniLM, o intervalo foi de 0,022 a 0,119. A média ultrapassou os 98%, mas os dois primeiros blocos tiveram 24/25 e 21/23. Na vista sem qualquer tradução correta houve sete ligações falsas. Os 64 pedidos de análise, as pré-visualizações e os controlos correram sem rede. Os tempos somam as chamadas necessárias a cada alternativa. Cada política de recuperação usou 63 passos por bloco, face a 36 do individual.

A recuperação demonstrou complementaridade nestes assuntos, com custo adicional. A equipa perdeu o critério de precisão por bloco e o de ausência de falsos pares na vista disjunta em ambas as medições. Os assuntos, a fonte e parte dos textos em português são partilhados. A composição permanece no avaliador. Avaliar sugestões para revisão humana num conjunto de outra origem antes de as levar ao motor.

#### Quanto vale recuperar uma omissão

Calculámos depois o ponto de equilíbrio face ao E5 sozinho, sem atribuir um preço ao tempo. Se cada omissão custar uma unidade e cada ligação errada custar `p`, a poupança na primeira lista parcial é `39 − 3p`. Na segunda é `45 − p`. A ordem dos métodos depende do custo que o consumidor atribui a cada tipo de falha.

| Custo de uma ligação errada | Poupança na primeira lista | Poupança na segunda lista |
|---:|---:|---:|
| 5 | 24 | 40 |
| 10 | 9 | 35 |
| 13 | 0 | 32 |
| 20 | −21 | 25 |
| 45 | −96 | 0 |

Em cada lista parcial, a recuperação consumiu mais 216 passos e 32 carregamentos. Por acerto adicional, o acréscimo observado foi de 3,11 s na primeira lista e 1,95 s na segunda. Estes valores não incluem a revisão humana. Quando não há tradução válida, o segundo codificador só pode manter ou agravar a perda desta política, que preserva todas as aceitações iniciais. Medir a prevalência de traduções ausentes é indispensável para estimar o custo no uso real.

### Transferência para o Global-MMLU

O [consumidor de indexação bilingue](history_trial.py) procurou traduções das perguntas em seis disciplinas do [Global-MMLU](access-060.md#global-mmlu-em-inglês-e-português). O motor recebeu dois ficheiros de texto em cada chamada. As identidades das perguntas ficaram no avaliador. A coluna de respostas certas ficou fora da leitura. Esta é uma prova adicional de alinhamento de texto, fora das classificações oficiais de perguntas e respostas.

O [primeiro desenho](history-design.json) abrangeu 1 299 perguntas nos dois idiomas. Excluímos dois registos duplicados e 494 com pelo menos uma pergunta acima de 900 caracteres. Nas 803 perguntas restantes formámos pares dentro de cada disciplina, com uma pergunta sem par. A [segunda prova](history-long-design.json) recuperou as 494 longas com a nova opção de [alinhamento por linha](../docs/operations.md#preserve-long-lines-during-alignment). Duas delas ficaram sem par. De cada par, uma pergunta inglesa serviu de origem e a outra de alternativa errada em português. As vistas parciais incluem também traduções corretas. As vistas disjuntas só incluem alternativas erradas. Os blocos curtos e longos usaram dimensões diferentes. Não há comparação causal entre os estratos.

A regra principal mantém as propostas recíprocas do E5 que o próprio modelo confirma pelas quatro alternativas sem ordem fixa. O MiniLM procura confirmar as restantes pelas alternativas. Cada verificação vê a lista completa. A composição e a pontuação decorrem no avaliador, a partir de respostas do MCP por stdio. A coluna de acertos mede ligações corretas entre as propostas, sem aprovação automática. O custo é de dez unidades por erro e uma por omissão de tradução disponível.

| [Curtas](results/history.json), 401 origens, 203 traduções | Acertos / propostas | Perda | Falsas ligações na disjunta | Segundos na parcial |
|---|---:|---:|---:|---:|
| Alternativas idênticas e únicas | 11/11 | 192 | 1 | — |
| Jaccard recíproco das perguntas | 57/90 | 469 | 53 | — |
| Só perguntas com E5 | 200/238 | 382 | 133 | 73,85 |
| Só alternativas com E5 | 118/118 | 85 | 1 | 124,67 |
| Só alternativas com MiniLM | 115/115 | 88 | 1 | 125,84 |
| E5 nas duas etapas | 115/115 | 88 | 0 | 198,52 |
| MiniLM nas duas etapas | 110/110 | 93 | 0 | 198,49 |
| Recuperação com MiniLM | 138/138 | 65 | 0 | 324,36 |
| Recuperação com E5 | 136/136 | 67 | 0 | 318,11 |
| Acordo dos dois em ambas as etapas | 85/85 | 118 | 0 | 397,01 |

A recuperação pelo MiniLM cobriu 34,41% das origens e 67,98% das traduções disponíveis. Passou os quatro critérios do estudo em doze blocos. O ganho de 23 acertos sobre o E5 nas duas etapas veio de pré-história (15), geografia (6), história mundial (1) e história dos EUA (1). Não houve ganho em história europeia ou religiões. A poupança por origem teve intervalo descritivo de 0,011 a 0,085 face ao E5 e 0,047 a 0,088 face ao MiniLM nas duas etapas. Reamostrámos as seis disciplinas 2 000 vezes. São poucas unidades independentes.

| [Longas](results/history-long.json), 246 origens, 125 traduções | Acertos / propostas | Perda | Falsas ligações na disjunta | Segundos na parcial |
|---|---:|---:|---:|---:|
| Alternativas idênticas e únicas | 1/1 | 124 | 0 | — |
| Jaccard recíproco das perguntas | 98/129 | 330 | 77 | — |
| Só perguntas com E5 | 114/139 | 259 | 77 | 151,20 |
| Só alternativas com E5 | 110/110 | 15 | 0 | 76,04 |
| Só alternativas com MiniLM | 116/116 | 9 | 0 | 79,44 |
| E5 nas duas etapas | 99/99 | 26 | 0 | 227,25 |
| MiniLM nas duas etapas | 105/105 | 20 | 0 | 226,51 |
| Recuperação com MiniLM | 109/109 | 16 | 0 | 306,69 |
| Recuperação com E5 | 109/109 | 16 | 0 | 302,55 |
| Acordo dos dois em ambas as etapas | 90/90 | 35 | 0 | 453,76 |

Nas longas a recuperação pelo MiniLM cobriu 44,31% das origens e 87,20% das traduções. O ganho de dez acertos face ao E5 nas duas etapas repartiu-se pelas três disciplinas de história. O intervalo foi positivo face ao E5 (0,032 a 0,063), mas incluiu zero face ao MiniLM nas duas etapas (−0,011 a 0,047). A regra principal passou o critério de perda comparando os dois percursos individuais completos e os controlos determinísticos. **O controlo que usou só as alternativas com o MiniLM fez melhor** e consumiu menos 227,25 segundos. É obrigatório conservar este controlo na seleção futura.

As previsões da fila de revisão ficaram separadas. A simulação com máximo de cinco sugestões por bloco reteve 22 das 23 recuperações corretas nas curtas e as dez nas longas, sem adições incorretas. Ordenar por confirmação da pergunta no MiniLM exige uma chamada suplementar. Nas listas parciais, a recuperação usou até 53 e 31 passos por bloco, respetivamente. Com a verificação adicional das perguntas seriam 60 e 36. A primeira política custa mais 5,47 s por acerto recuperado nas curtas e 7,94 s nas longas face ao E5 nas duas etapas. Não houve revisão humana nem aceitação automática da fila.

O MCP executou 96 análises no primeiro estudo e 88 no segundo. Cada estudo repetiu quatro pedidos do primeiro bloco pela CLI e com `ask` em ambos os idiomas. O tempo mediano da primeira chamada de cada servidor foi de 8,71 e 14,10 s, contra 6,91 e 9,36 s nas restantes, com carga concorrente e entradas diferentes. Os máximos de memória por chamada ficaram abaixo de 1 189 000 KiB. Nas duas vistas longas os codificadores processaram 984 ocorrências de linhas de perguntas cada. O E5 dividiu 91 internamente, num máximo de duas partes. O MiniLM dividiu todas, num máximo de oito partes. As ligações devolvidas conservaram as linhas originais. A execução usou os dois codificadores no armazenamento privado de investigação, sem alteração do modelo habitual.

#### Efeito de retirar a pergunta

O [diagnóstico posterior](results/field-ablation.json) uniu os pares de registos propostos pelos dois codificadores apenas a partir das alternativas. Eliminaria todos os pares que partilhassem uma linha com uma proposta diferente. Não apareceram conflitos entre os extremos nestas listas. Todos os métodos reutilizaram as mesmas respostas do MCP e os mesmos concorrentes. Os totais de tempo somam as chamadas de entrada.

| População | Acertos / propostas da união | Perda da união | Perda da recuperação com pergunta | Erros da união na disjunta |
|---|---:|---:|---:|---:|
| Belebele original | 164/169 | 94 | 85 | 13 |
| Belebele com outras perguntas | 169/174 | 89 | 70 | 10 |
| Global-MMLU curtas | 141/141 | 62 | 65 | 1 |
| Global-MMLU longas | 120/120 | 5 | 16 | 0 |

Nas longas, combinar as alternativas demorou 155,48 s e recuperou quatro acertos adicionais face ao MiniLM sozinho. Nas curtas, a mesma regra introduziu uma ligação falsa na vista sem traduções. Nas duas populações do Belebele, verificar a pergunta evitou erros suficientes para diminuir a perda. O diagnóstico foi definido depois de observar os resultados. Requer confirmação independente. Nenhuma combinação foi promovida.

### Revisão seletiva executada pelo MCP

O [plano de reprodução](keyed-plan.json) fixou as entradas, os dois modelos e os [78 pedidos](keyed_trial.py) a partir das quatro populações conhecidas. Cada registo tinha uma pergunta e quatro alternativas, em ordem independente por língua. O MCP não recebeu identificadores, rótulos, soluções nem exemplos de correspondência. A [auditoria](keyed_score.py) recuperou os pares esperados das execuções anteriores, reconstruiu as linhas originais e comparou também os custos em lotes e cargas. O [resultado](results/keyed.json) mede a implementação. As mesmas observações não entram uma segunda vez no registo de qualificação.

| Listas | Iniciais certas / propostas | Sugestões certas / propostas | Revisões / pedidos | Revisões sem adições |
|---|---:|---:|---:|---:|
| Global-MMLU curtas, parciais | 115/115 | 23/23 | 12/12 | 4 |
| Global-MMLU longas, parciais | 99/99 | 10/10 | 11/11 | 5 |
| Belebele original, parciais | 124/125 | 39/42 | 8/8 | 0 |
| Belebele alternativo, parciais | 123/125 | 45/46 | 8/8 | 0 |
| Global-MMLU curtas e longas, disjuntas | 0/0 | 0/0 | 0/23 | 0 |
| Belebele original, disjuntas | 0/5 | 0/3 | 4/8 | 2 |
| Belebele alternativo, disjuntas | 0/6 | 0/1 | 5/8 | 4 |

Na tabela, 0/0 indica que não houve propostas. As 39 listas parciais continham 744 traduções. O E5 acertou 461 em 464 ligações. A fila de revisão recuperou mais 117 em 121 sugestões. Nas listas sem correspondências surgiram 11 falsas ligações iniciais e quatro sugestões falsas. A precisão agregada da fila foi **117/125, ou 93,6%**. Cada lista disjunta reutiliza as origens da respetiva lista parcial. A contagem combinada serve para expor falhas e não estima a frequência destes casos em produção.

Em 30 abstenções a falta de um par inicial evitou 92 cargas do revisor e suprimiu duas sugestões erradas face à simulação anterior. As 48 revisões consumiram 164 cargas. Quinze não produziram sugestões. As chamadas principais totalizaram 576 cargas, 3 058 passos e 2 275,87 segundos somados em cinco processos concorrentes. O máximo por pedido foi de 61 passos e 1 188 884 KiB. Os 156 controlos de risco crítico e orçamento insuficiente recusaram antes da inferência. Os quatro controlos com orçamento limitado preservaram os pares iniciais. As 12 repetições por CLI e `ask` em PT e EN coincidiram com `analyze`.

Uma [simulação posterior](results/keyed-guard.json) exigiu três ligações iniciais e pelo menos um oitavo da lista maior para chamar o segundo codificador. Mantendo o resto fixo, evitaria as nove revisões de listas disjuntas, 234 passos, 36 cargas e quatro sugestões erradas. Preservaria todas as sugestões das listas parciais, incluindo quatro erros. Os 11 erros iniciais em listas disjuntas também permaneceriam. Esta regra foi [fixada para o ensaio seguinte](commerce-design.json) antes de pontuar os novos temas.

### Transferência da revisão para seis disciplinas novas

**O MiniLM encontrou 36 correspondências adicionais corretas. Combinar só os campos dos dois modelos recuperou exatamente os mesmos pares a menor custo nas listas parciais.** A revisão não passou os critérios para promoção.

O [desenho](commerce-design.json) usou seis disciplinas do mesmo Global-MMLU que ficaram de fora da comparação anterior. As 1 030 entradas em cada idioma incluíam quatro duplicados. Duas entradas ficaram sem par na construção das listas. As restantes 1 024 originaram 15 blocos, com 512 registos de origem. Cada bloco teve uma vista com traduções parciais e outra sem traduções. O identificador serviu apenas para construir e pontuar as listas. O [leitor](history_read.py) ignora as colunas de respostas. A [configuração fixada](commerce-plan.json) identifica a revisão da coleção, os pesos, os pedidos, o equipamento, o motor e os programas.

O [ensaio](commerce_trial.py) rodou a ordem das estratégias. Nos dois ficheiros TXT, cada título vinha seguido de quatro alternativas ordenadas separadamente por idioma. O pedido de revisão exigia reciprocidade dos títulos e das quatro alternativas. Os controlos individuais usaram apenas as alternativas. A união posterior eliminou pares com concorrentes diferentes no mesmo extremo. Cada estratégia teve até 64 passos e 120 segundos por vista, dois fios e 3 500 MiB por pedido. A união soma os dois pedidos de campos. Os 90 pedidos principais via MCP tiveram pré-visualização e dois controlos de recusa cada. No primeiro bloco parcial também houve paridade com a CLI e `ask` nos dois idiomas e uma repetição da revisão com passos limitados ao caminho inicial.

Os [resultados](results/commerce.json) foram calculados após selar as previsões. A [recontagem independente](results/commerce-audit.json) reconstruiu os pares a partir das linhas. Esta é uma verificação do avaliador. Os dois modelos podem cometer o mesmo erro e não são verificadores independentes de uma decisão crítica.

| Estratégia nas listas parciais | Certas / propostas | Omissões | Perda | Cargas | Passos | Segundos somados |
|---|---:|---:|---:|---:|---:|---:|
| Adiar todas | 0/0 | 262 | 262 | 0 | — | — |
| Campos idênticos e únicos | 6/6 | 256 | 256 | 0 | — | — |
| Jaccard recíproco dos campos | 13/13 | 249 | 249 | 0 | — | — |
| E5 nos campos | 144/145 | 118 | 128 | 48 | 285 | 187,38 |
| MiniLM nos campos | 155/156 | 107 | 117 | 48 | 285 | 195,25 |
| União dos campos sem conflitos | 180/181 | 82 | 92 | 96 | 570 | 382,63 |
| Revisão do MCP, apenas ligações iniciais | 144/145 | 118 | 128 | 126 | 633 | 497,97 |
| Simulação com todas as sugestões | 180/181 | 82 | 92 | — | — | — |
| Simulação com apoio inicial mínimo | 178/179 | 84 | 94 | — | — | — |

A perda soma dez por ligação errada e um por omissão de uma origem com tradução. O custo da revisão inclui produzir as sugestões. As duas simulações reutilizam a mesma execução. Não houve revisão humana nem aceitação automática da fila. A duração soma chamadas principais com quatro processos concorrentes na estação. A união poupou 30 cargas e 115,34 segundos nas listas parciais. Nas listas disjuntas, a revisão consumiu 82 cargas em 327,52 segundos e a união precisaria de 96 em 383,53 segundos. O maior pedido usou 55 passos. O bloco mais demorado, incluindo controlos, demorou 216,92 segundos antes da pontuação, dentro dos 1 200 previstos.

A fila recuperou seis acertos em ética empresarial, dois em gestão, seis em marketing, quatro em relações públicas, nove em contabilidade e nove em sociologia. Com todas as sugestões, a cobertura das traduções disponíveis subiria de 144/262 para 180/262. O intervalo descritivo de 95% da redução de perda por origem foi de 0,055 a 0,090 face ao E5 e de 0,025 a 0,068 face ao MiniLM, com 2 000 reamostragens das seis disciplinas. O intervalo face à união foi zero nos dois extremos. O critério de apoio mínimo pouparia seis cargas entre as duas vistas, mas perderia dois acertos.

O [diagnóstico de divergências numéricas](results/heading-audit.json) confirmou um par errado comum ao E5 e ao MiniLM em contabilidade. A mesma combinação surgiu nas vistas parcial e disjunta. O bloco parcial ficou em 18/19, abaixo dos 98% exigidos por bloco. As alternativas numéricas eram semelhantes, mas os enunciados não tinham as mesmas condições. O diagnóstico posterior comparou os grupos de algarismos dos títulos sem interpretar unidades, formatação ou equivalências. Um veto por qualquer diferença perderia quatro pares certos na vista parcial. Mesmo restrito a alternativas numéricas perderia um par certo. Nenhum veto foi ativado.

O registo inclui apenas os dois especialistas individuais e as ligações iniciais da revisão nas duas vistas. As sugestões, simulações, diagnósticos e repetições de paridade ficam fora da contagem de decisões. A transferência testa novos assuntos de uma origem já conhecida e não constitui uma segunda coleção independente.

### Controlo de medidas em traduções bilingues

O [desenho](units-design.json) e o [plano fixado](units-plan.json) testaram se o [controlo de medidas](../docs/operations.md#screen-explicit-measurements-during-alignment) evitava erros comuns a dois codificadores sem perder traduções válidas. A triagem encontrou 156 pares em oito disciplinas novas do Global-MMLU, 27 no FLORES, 12 no EAC e nenhum no Tatoeba. As coleções já eram conhecidas. O [ensaio](units_trial.py) baralhou os destinos em cinco blocos. Na segunda vista, somou uma unidade a uma medida inteira em 49 traduções portuguesas. Ficaram 146 traduções válidas. As duas vistas partilham exemplos. A frequência de erros introduzidos não estima a prevalência real.

Os [resultados](results/units.json) e a [recontagem independente](results/units-audit.json) mostram pares certos por proposta e a perda de dez por erro e um por omissão de par válido. Os segundos somam as chamadas principais sob concorrência de três processos. Cada pedido teve os mesmos limites de 120 segundos, 64 passos, 3 500 MiB e duas linhas de execução.

| Estratégia | Originais, certas/propostas | Perda | Segundos | Alteradas, certas/propostas | Perda | Segundos |
|---|---:|---:|---:|---:|---:|---:|
| E5 | 193/193 | 2 | 33,89 | 145/192 | 471 | 35,02 |
| E5 com controlo | 189/189 | 6 | 33,37 | 142/142 | 4 | 36,62 |
| MiniLM | 190/191 | 14 | 33,82 | 144/192 | 481 | 34,47 |
| MiniLM com controlo | 186/187 | 18 | 34,94 | 141/141 | 5 | 35,36 |
| Consenso | 184/184 | 11 | 68,67 | 139/184 | 457 | 69,60 |
| Consenso com controlo | 180/180 | 15 | 67,86 | 136/136 | 10 | 68,92 |
| Lexical | 166/166 | 29 | — | 122/157 | 374 | — |
| Igualdade exata | 1/1 | 194 | — | 0/0 | 146 | — |
| Abstenção | 0/0 | 195 | — | 0/0 | 146 | — |

Com o E5, o controlo comparou medidas em 144 das 193 propostas originais e em 143 das 192 da segunda vista. Em cada vista, 49 propostas ficaram sem comparação possível. Evitou 39 erros no Global-MMLU, quatro no FLORES e quatro no EAC. O E5 já se abstinha nos outros dois casos alterados. A cobertura dos pares disponíveis ficou em 189/195 e 142/146. O controlo manteve a precisão acima do limiar por coleção e vista e reduziu a perda nas três coleções com alterações face a todos os codificadores sem controlo. **Falhou o critério de preservar todos os acertos** ao retirar quatro traduções válidas na vista original e três na segunda. O consenso consumiu 20 carregamentos por vista contra dez por especialista individual.

No bloco de contabilidade já conhecido, incluindo sugestões por rever, o resultado passou de 18/19 para 18/18 com traduções parciais. Com listas disjuntas, a única ligação era o mesmo erro e o motor absteve-se, passando de 55 para 31 passos. Estas repetições, os 128 controlos de recusa e as nove verificações de paridade ficaram fora das 60 chamadas principais.

Em três dos quatro acertos perdidos nas frases originais faltava uma unidade junto de um número. No quarto, uma unidade estava escrita por extenso. Um [diagnóstico posterior](results/units-diagnostic.json) simulou enviar para revisão os conflitos com os mesmos números nas duas linhas e conjuntos de medidas incluídos um no outro, contando repetições. Identificou os quatro acertos retirados na primeira vista e os três na segunda, sem sinalizar para revisão nenhuma das 47 ligações falsas do E5. Manteve a recusa em contabilidade. A hipótese surgiu depois da medição e exige validação independente. A aceitação automática e o modelo por defeito mantêm-se inalterados.

### Transferência para nove regiões dos Estados Unidos

O [plano](climate-plan.json) repetiu a comparação semestral numa nova família de séries. Usámos o [nClimDiv da NOAA](access-060.md#previsão-regional-mensal-com-dados-noaa) de 2000 a 2025 nas nove regiões de códigos 101 a 109. Em cada uma das 18 séries, a partir de janeiro de 2018, o MCP recebeu os últimos 216 valores e previu os seis meses seguintes. Há 16 semestres sem sobreposição por série. A simulação usa uma versão publicada das observações e não reconstrói as revisões disponíveis em tempo real.

O [executor](climate_trial.py) chamou cinco estratégias com os mesmos limites de 60 segundos, uma linha de execução, 1 024 MiB e dois passos. A previsão alimentou o cálculo de folga no mesmo pedido. O maior caso demorou menos de 7,38 segundos antes de somar a preparação e a pontuação, dentro dos 300 segundos. Os [resultados](results/climate.json) cobrem 1 440 pedidos principais, 2 880 repetições por `ask` em português e inglês, 180 pela CLI e 180 recusas de risco crítico. A execução usou quatro processos concorrentes durante parte do ensaio bilingue. Os tempos somam as chamadas principais. As [contagens independentes](results/climate-audit.json) conferem as duas leituras do ficheiro de largura fixa, os erros absolutos, as previsões dentro da banda e as decisões de combinar métodos.

| Estratégia | Precipitação, MAE em polegadas | Temperatura, MAE em °F | Segundos, precipitação | Segundos, temperatura |
|---|---:|---:|---:|---:|
| Escolha de uma regra | 0,934919 | 2,742824 | 14,38 | 13,87 |
| Escolha que admite pares | 0,934884 | 2,721470 | 14,20 | 13,97 |
| `rolling` | 0,914787 | 2,747178 | 12,30 | 11,60 |
| `phase` | 0,945316 | 2,754404 | 25,07 | 23,47 |
| `prequential` | 0,961633 | 2,805504 | 32,86 | 32,01 |
| Melhor individual fixo nos 12 semestres iniciais de validação | 0,943380 | 2,804630 | — | — |
| Melhor par fixo nos mesmos semestres | 0,953906 | 2,754977 | — | — |
| Mediana mensal dos 18 anos anteriores | 0,773241 | 2,295081 | — | — |

As três últimas linhas são referências do avaliador. O [cálculo](climate_score.py) inclui ainda as quatro regras individuais e quatro exclusões, uma por participante. Das 144 previsões semestrais de precipitação, 39 usaram pares. Melhoraram 19 e pioraram 20. Na temperatura, os pares intervieram em 60 de 144, melhoraram 33 e pioraram 27. Nas restantes o motor repetiu a escolha individual. As bandas da estratégia que admite pares cobriram 741/864 observações de precipitação e 756/864 de temperatura.

Os intervalos descritivos de 95% da diferença face à escolha individual incluíram zero em ambas as variáveis, tanto ao reamostrar os oito anos como as nove regiões. A mediana mensal de 18 anos reduziu o erro face à estratégia que admite pares nas nove regiões em ambas as variáveis. A redução relativa calculada a partir das médias regionais foi de 17,29% na precipitação e 15,67% na temperatura. Os campos são correlacionados e pertencem à mesma origem. A estratégia de pares falhou os critérios de transferência.

#### Separar o valor do novo método do valor da equipa

O [desenho exploratório](calendar-design.json) comparou o efeito de acrescentar a mediana longa ao catálogo com o de permitir pares nesse catálogo. A [reprodução](calendar_replay.py) verificou as escolhas e previsões originais do MCP nos 1 376 semestres de 86 séries. As variantes com a mediana são simulações. A [comparação](results/calendar.json) calcula a variação relativa em cada série antes de fazer a média por grupo, o que explica a diferença face às percentagens anteriores.

Nas 18 séries meteorológicas a escolha individual alargada preferiu a mediana longa nas 288 oportunidades. Autorizar pares entre os cinco candidatos aumentou o erro médio relativo em 1,46% na precipitação e 0,98% na temperatura, face à escolha individual alargada. Nas 65 séries europeias fora de Portugal a mediana longa usada isoladamente perdeu sempre face à estratégia original que admite pares. No catálogo alargado, admitir pares reduziu o erro médio relativo face à escolha de uma regra em 7,30% no consumo, 5,12% no desemprego e 6,66% no leite. Em comparação com o catálogo anterior que já admitia pares, o novo perdeu 0,53% no desemprego europeu e 4,30% no leite em Portugal. Falhou o critério de melhoria média em todos os grupos.

#### Quando mudar para a mediana longa

Fixámos a [regra de escolha](calendar-switch-plan.json) depois de observar as séries recentes. O [simulador](calendar_switch.py) só troca a previsão por uma mediana longa se esta apresentar menor erro absoluto médio e pelo menos sete vitórias nos doze semestres anteriores, tanto face ao individual escolhido como à escolha que admite pares. Os candidatos recebem o mesmo histórico de 18 anos. Usámos três períodos anteriores do nClimDiv, cada um com 18 anos iniciais e oito de avaliação. Para o M4 usámos uma janela por série, separando o último semestre do **treino**. Os alvos numéricos oficiais continuaram fora desta análise. É uma prova adicional sobre fontes já conhecidas. Não altera Q04 nem representa nova pontuação oficial.

| Histórico | Previsões | Mudanças para mediana | Escolha individual | Escolha com pares | Com mudança | Mediana sempre |
|---|---:|---:|---:|---:|---:|---:|
| Precipitação 1922–47 | 144 | 114 | 0,93459 | 0,90658 | 0,82749 | 0,79623 |
| Precipitação 1948–73 | 144 | 95 | 0,86135 | 0,84895 | 0,79301 | 0,75635 |
| Precipitação 1974–99 | 144 | 125 | 0,95454 | 0,97289 | 0,85555 | 0,83518 |
| Temperatura 1922–47 | 144 | 109 | 2,71181 | 2,67824 | 2,39225 | 2,29456 |
| Temperatura 1948–73 | 144 | 118 | 2,53704 | 2,53767 | 2,25318 | 2,18605 |
| Temperatura 1974–99 | 144 | 126 | 2,84155 | 2,85978 | 2,41493 | 2,38142 |
| M4 mensal | 22 564 | 294 | 5,46507 | 5,24696 | 5,27271 | 25,24175 |
| M4 trimestral | 14 066 | 167 | 6,79174 | 6,63653 | 6,64425 | 35,82045 |

Os [resultados](results/calendar-switch.json) usam MAE em polegadas ou °F para o nClimDiv e sMAPE em pontos percentuais para o M4. Um par de zeros contribui com zero. As séries do M4 sem 18 anos e um semestre foram 25 436 mensais de 48 000 e 9 934 trimestrais de 24 000. A mediana melhorou a escolha com pares em todos os grupos meteorológicos, mas escolhê-la sempre foi melhor nos seis. A troca piorou ambos os grupos do M4. Nos dados trimestrais a troca melhorou 89 previsões e piorou 78. A dimensão dos erros anulou a vantagem em número de vitórias. Falhou o critério de melhorar todos os grupos.

O [auditor](calendar_audit.py) executou diretamente a função de previsão do motor para confirmar as estratégias individual e com pares nas 37 494 janelas. A [recontagem](results/calendar-audit.json) encontrou 12 580 escolhas efetivas de dois métodos nas 36 630 janelas M4. Melhoraram 7 225, pioraram 5 316 e empataram 39. Nas outras 24 050, a escolha com pares repetiu a previsão individual. Os erros médios do M4 baixaram 3,99% nas mensais e 2,29% nas trimestrais, relativamente à escolha individual. São combinações de regras determinísticas. Este resultado não demonstra ganhos para equipas de modelos de linguagem.

Uma [comparação posterior](calendar_controls.py) acrescentou o modo habitual, `phase` e a reprodução local de Naive2 para as mesmas janelas. A tabela mostra a redução de sMAPE em pontos percentuais ao permitir pares, com intervalos descritivos de 95% dos [2 000 reamostramentos por série](results/calendar-controls.json). Valores negativos favorecem a referência.

| Referência | Mensal | Trimestral |
|---|---:|---:|
| Escolha de uma regra | 0,218 [0,171 a 0,262] | 0,155 [0,105 a 0,204] |
| `rolling` | 0,222 [0,156 a 0,285] | 0,748 [0,643 a 0,855] |
| Naive2 | 0,183 [0,124 a 0,243] | 0,242 [0,140 a 0,342] |
| `phase` | −0,040 [−0,082 a 0,002] | 0,041 [−0,033 a 0,122] |

A margem face a `phase` permanece inconclusiva. As simulações e as chamadas ao componente não medem o custo de transporte nem contam como novas decisões MCP. Na altura ambas as regras estavam no avaliador. A mediana longa passou depois a estar disponível por escolha explícita. Nenhuma delas foi promovida.

### Controlo de escala em disciplinas reservadas

O [desenho](scale-design.json) transferiu a regra de revisão definida depois do primeiro ensaio de medidas. Mantivemos o código fixado no [plano](scale-plan.json). Das 37 disciplinas restantes no Global-MMLU, 27 contribuíram com 343 pares elegíveis. Dos 9 972 registos iniciais, 23 coincidiam com textos anteriores, cinco excediam os limites, 227 eram repetidos e 9 374 não apresentavam indícios das medidas procuradas. A origem já era conhecida. Não se leram respostas.

Em seis blocos, o [executor](scale_trial.py) comparou cada configuração com as mesmas traduções concorrentes. Na segunda vista, trocou a unidade de 62 medidas inteiras portuguesas sem mudar os números, mantendo 281 traduções disponíveis. Houve 72 pedidos principais, 144 recusas de controlo e três repetições de paridade no primeiro bloco. O mais lento demorou 252,53 segundos antes da pontuação. Esta execução foi sequencial e coincidiu parcialmente com a experiência da NOAA.

| Estratégia | Certas/propostas originais | Certas/propostas com alterações | Perda com alterações | Segundos com alterações |
|---|---:|---:|---:|---:|
| E5 | 343/343 | 281/343 | 620 | 74,06 |
| E5 com controlo | 337/337 | 279/295 | 162 | 72,63 |
| MiniLM | 342/342 | 281/342 | 610 | 72,31 |
| MiniLM com controlo | 336/336 | 279/295 | 162 | 72,54 |
| Consenso | 336/336 | 277/336 | 594 | 145,50 |
| Consenso com controlo | 330/330 | 275/291 | 166 | 145,06 |
| Lexical | 290/291 | 228/288 | 652 | — |
| Igualdade exata ou abstenção | 0/0 | 0/0 | 281 | — |

Os [resultados originais](results/scale.json) e a [auditoria das substituições](results/scale-audit.json) mantêm o erro observado. No E5, o controlo comparou medidas em 190 propostas e deixou 153 sem comparação em cada vista. Impediu 46 ligações erradas. Aceitou 16, incluindo duas sem qualquer dimensão comparável e 14 em que comparou outras medidas. A precisão nas propostas aceites ficou em 94,58%. A cobertura das traduções válidas foi de 279/281. O consenso com controlo também errou 16 vezes.

A regra de revisão sinalizou cinco dos seis acertos retirados dos originais. Na vista alterada sinalizou um dos dois acertos retirados e duas propostas falsas. Falharam os critérios de sinalizar todos os acertos perdidos, evitar sugestões falsas e impedir todas as trocas de escala. A regra não foi integrada. A [reprodução](access-060.md#alterações-de-escala-em-traduções) usa a captura anterior a qualquer correção e preserva os resultados negativos.

#### Correção do comparador após a prova

Os 16 erros restantes do E5 ocorreram em linhas com `mm Hg`. A versão avaliada interpretava `mm` como comprimento. Uma leitura com barra tornava ambígua a dimensão inteira e fazia o motor ignorar outra indicação explícita em centímetros. Também havia valores com coluna de água e modificadores escritos com hífen. Ignorar simplesmente as colunas deixava passar dois erros na simulação de desenvolvimento.

O [comparador revisto](../src/model_pool_mcp/quantities.py) mantém comprimentos, colunas de água e colunas de mercúrio separados. A [reprodução](pressure_replay.py) aplicou as duas versões às mesmas propostas originais dos codificadores e do consenso nas duas experiências, sem executar nova inferência. A [versão anterior](results/pressure-before.json) reproduziu os resultados e os diagnósticos originais. A [versão corrigida](results/pressure-after.json) recusou os 16 erros restantes nos três métodos. Com E5 conservou 279 pares válidos em 281 disponíveis na vista alterada e recuperou três pares válidos na vista original, passando a 340/343. O controlo comparou medidas em 215 das 343 propostas iniciais de cada vista. As outras 128 ficaram sem comparação. A regra posterior de revisão só identificou dois dos três acertos ainda perdidos nos originais. No ensaio anterior de 195 pares, nenhuma ligação mudou.

Uma [prova sintética](pressure_probe.py) fez pedidos reais ao MCP com seis pares novos, incluindo três conflitos. [Antes](results/pressure-old.json), o controlo deixou passar os seis. [Depois](results/pressure-new.json), comparou todos, reteve os três válidos e identificou as linhas dos três conflitos. O resultado foi idêntico em `analyze`, `ask` PT/EN e CLI, com três passos e dois carregamentos por pedido principal. Esta regressão verifica o funcionamento da opção e não substitui uma avaliação independente. As pontuações originais, incluindo os 16 erros, continuam no registo.

### Que listas só a equipa conseguiu completar?

Recontámos as correspondências com apoio recíproco nos quatro campos de cada registo. O [diagnóstico de divergências](results/field-disagreement.json) usa os mesmos resultados locais de E5 e MiniLM. A união descarta candidatos que disputem uma origem ou destino. O [segundo diagnóstico](results/field-frontier.json) compara cada lista com o melhor resultado individual sem erros entre os dois codificadores, campos idênticos únicos e Jaccard recíproco. A escolha desse controlo usa as respostas certas a posteriori. Uma lista completa exige encontrar todas as traduções disponíveis, pelo menos uma, sem uma única ligação errada. Uma lista com erro vale zero na comparação de acertos sem erros.

| Listas parciais | Completas só pela união | Mais acertos sem erros | Menos acertos sem erros | Listas com erro na união |
|---|---:|---:|---:|---:|
| Belebele original, 8 | 0 | 5 | 2 | 3 |
| Belebele alternativo, 8 | 0 | 4 | 2 | 3 |
| Global-MMLU curtas, 12 | 0 | 6 | 0 | 0 |
| Global-MMLU longas, 11 | 1 | 2 | 0 | 0 |
| Global-MMLU, seis disciplinas, 15 | 1 | 9 | 1 | 1 |

A união completou dez listas e o melhor controlo por lista completou oito. No bloco 3 das longas, dez pares eram comuns e cada codificador acrescentou um. Os dois juntos atingiram 12/12 em 26 passos, com 15,42 s de chamadas somadas. No bloco 12 das seis disciplinas, 12 pares eram comuns, o E5 acrescentou um e o MiniLM quatro. Juntos atingiram 17/17 em 38 passos e 27,76 s. Em toda esta última população, o E5 acrescentou 25 acertos exclusivos e o MiniLM 36 aos 119 comuns, mas os dois também aceitaram o mesmo erro. A união custou mais 7,50 s por acerto líquido face ao MiniLM nas listas parciais destas disciplinas. Nas longas, o acréscimo foi de 19,01 s por acerto líquido.

Estes dois exemplos são de composição pelo avaliador sobre pedidos reais. A exclusividade refere-se à lista completa. Cada ligação já existia num dos controlos individuais. As 54 listas parciais não são réplicas independentes. As vistas do Belebele reutilizam conteúdo e os dois exemplos de listas completas vêm do mesmo Global-MMLU.

### Quando há poucas traduções na lista

O diagnóstico anterior simulou uma regra de escalada. Com menos de três correspondências iniciais ou menos de um oitavo da lista maior, recusar a lista. Com todas as correspondências resolvidas, parar. Nos outros casos, pedir o segundo codificador e conservar a união sem conflitos. Começando por E5, a regra evitava 54 segundas chamadas nas 54 listas disjuntas e as 25 ligações falsas da união. Nas parciais conservava 769 dos 774 acertos e os mesmos 11 erros.

Fixámos [desenho](density-design.json), [partição e custos](density-plan.json) antes de executar a [prova em oito disciplinas](density_trial.py). Das 1 884 entradas retiraram-se 24 duplicados e mais 11 enunciados já usados. Selecionámos 64 por disciplina pela ordem do hash. Cada bloco tinha 32 origens e 32 destinos. Variámos o número de traduções presentes, mantendo as origens. As disciplinas são novas para esta prova de correspondência entre registos. O conjunto é conhecido e os enunciados já foram inspecionados na triagem de medidas. As vistas são correlacionadas.

| Traduções disponíveis por lista | Total disponível | E5 | MiniLM | União | Regra seletiva com E5 primeiro | Segundas chamadas | Listas sem resposta da regra |
|---|---:|---:|---:|---:|---:|---:|---:|
| 16 | 128 | 57 | 69 | 69 | 64 | 6/8 | 2/8 |
| 8 | 64 | 29 | 35 | 35 | 18 | 3/8 | 5/8 |
| 4 | 32 | 17 | 18 | 18 | 4 | 1/8 | 7/8 |
| 0 | 0 | 0 | 0 | 0 | 0 | 0/8 | 8/8 |

Os números das estratégias são acertos. Nos [resultados](results/density.json) não houve ligações erradas dos codificadores, da união ou da regra seletiva. O critério de pelo menos uma proposta por disciplina falhou. Quando havia quatro traduções por lista, a regra rejeitou 13 pares válidos do E5, chamou o MiniLM uma vez e não recuperou nenhum. O MiniLM individual obteve 18/32 em 46,08 s. A união precisou de 91,89 s para os mesmos pares. A regra seletiva obteve 4/32 em 52,02 s. O controlo por igualdade exata dos campos produziu três acertos e um erro nesta vista e dois erros nas listas disjuntas. Os tempos somam inferências e transporte das chamadas principais e excluem a lógica do avaliador.

A [recontagem por linha](results/density-audit.json) confirmou o efeito marginal. Em nenhum dos oito temas surgiu um acerto exclusivo do E5. A união igualou o MiniLM em todas as vistas. Foram 64 chamadas diretas, 128 recusas de controlo e seis repetições de paridade, com 64 passos, 120 s, 3 500 MiB e duas linhas de execução como limites também para a soma das duas chamadas sequenciais em passos e duração. O registo inclui apenas os dois métodos individuais nas quatro vistas. **Rejeitámos esta regra para seleção automática.** A contagem inicial mistura a capacidade do codificador com a quantidade de traduções que de facto existem. Uma lista curta de propostas, por si só, não permite concluir que todas são erradas.

### Acertos exclusivos em pesquisa visual

O [diagnóstico complementar](results/image-contribution.json) reproduziu a ordenação, as falhas e as métricas do [primeiro índice de 256 imagens](results/image-index.json). Um acerto requer pelo menos uma classe anotada em comum no primeiro resultado. A fusão por posições recíprocas acertou em duas consultas falhadas por CLIP, YOLOS e o controlo por hash. Falhou sete consultas em que pelo menos um especialista acertou, incluindo duas em que ambos acertaram. Face ao YOLOS ganhou sete e perdeu três. Na qualidade da ordenação dos primeiros dez resultados, superou os dois especialistas em 89 consultas e ficou abaixo dos dois em sete. A média da fusão ficou abaixo do YOLOS. Retirando a classe pessoa, a fusão recuperou sete casos perdidos pelos dois especialistas e perdeu 18 resolvidos por pelo menos um. O caso interrompido continua sem resposta. A análise reutiliza os descritores já recolhidos e não altera as medições diretas.

### Desempate visual por semelhança

O [segundo índice](image-ties-plan.json) usou outras 256 imagens do mesmo COCO 2017, já conhecidas da deteção de objetos. Cada imagem foi consultada contra as outras 255. A [regra fixada](image_ties.py) ordena os candidatos com alguma categoria prevista em comum por Jaccard decrescente. Em empate usa o cosseno de CLIP. Os restantes candidatos são acrescentados pela ordem do CLIP. O avaliador calcula a relevância pelas classes anotadas, que favorecem o vocabulário de deteção. A medida principal continua a ser a qualidade dos dez primeiros resultados, nDCG@10.

| Estratégia | nDCG@10 | Acertos no primeiro lugar / respostas | nDCG@10 sem pessoa |
|---|---:|---:|---:|
| Ordem por hash | 0,194 | 147/256 | 0,046 |
| CLIP | 0,564 | 218/256 | 0,481 |
| YOLOS | 0,755 | 236/254 | 0,701 |
| Reordenação dos dez primeiros de CLIP | 0,623 | 239/256 | 0,551 |
| Fusão por posições recíprocas | 0,740 | 242/256 | 0,697 |
| Desempate sem completar a lista | 0,762 | 236/254 | 0,718 |
| Desempate e preenchimento com CLIP | **0,771** | 237/256 | **0,729** |

Nos [resultados](results/image-ties.json), a vantagem média da regra sobre o YOLOS foi 0,0165, com intervalo descritivo de 0,0082 a 0,0264 em 2 000 reamostramentos por consulta. Melhorou 128 consultas, piorou 95 e empatou 33. Os candidatos são partilhados e duas consultas não tinham outro resultado relevante. Sem a classe pessoa a vantagem foi 0,0276. Na primeira posição a regra ganhou dois casos e perdeu um face ao YOLOS, mas não resolveu nenhum caso perdido pelos dois especialistas. A fusão por posições recíprocas teve mais acertos nesta métrica.

As 256 chamadas de CLIP demoraram 148,34 s e as 256 de YOLOS demoraram 276,37 s somados. CLIP entregou os 256 vetores. O detetor teve duas recusas por resultado vazio. Passaram oito exclusões e 24 verificações de paridade. Cada estratégia conjunta usa os dois descritores, somando 424,72 s na construção do índice, mais 53,7% que o YOLOS sozinho. A duração exclui o cálculo da ordenação pelo consumidor. A [reprodução posterior no primeiro índice](results/image-ties-replay.json) subiu de 0,726 para 0,742 face ao YOLOS, preservando a interrupção e o custo desconhecido. Os dois índices partilham a fonte. A nova regra continua experimental e fora da política automática.

### Previsão e custo em turismo

O [plano suplementar](tourism-plan.json) fixou nove estratégias, todas por MCP, para prever o primeiro semestre dos dois anos de teste no [Tourism da Monash](access-060.md#turismo-e-custo-da-previsão). Foram elegíveis 292 de 366 séries mensais e 342 de 427 trimestrais. Faltaram 18 anos de treino em 74 e 85 séries, respetivamente. Não encontrámos coincidências de 12 valores consecutivos entre o histórico fornecido e o M3 mensal ou o treino do M4 na mesma frequência. A verificação não deteta alterações de escala ou dependências económicas. Trata-se de uma prova adicional com horizonte reduzido.

O pedido inclui previsão e folga de capacidade. A capacidade é o máximo do histórico fornecido. O [executor](tourism_trial.py) rodou a ordem das estratégias, em série, com um processo residente por frequência e aquecimento sintético. Foram 5 706 chamadas principais de `analyze`, outras tantas pré-visualizações, 11 412 confirmações por `ask` PT/EN, 18 controlos de risco crítico e 18 verificações de CLI. Todas as chamadas principais entregaram os dois resultados ligados por evidência, sem carregar modelos nem gerar texto. Cada pedido teve até 60 s, 1 024 MiB, uma linha de execução e dois passos. A duração inclui o transporte de `analyze` e está sujeita à carga concorrente da estação.

Nos [resultados](results/tourism.json), sMAPE é a média por série do erro absoluto dividido pela média dos módulos da previsão e do valor real, em percentagem. Dois zeros contribuem com zero. Valores menores são melhores. As frequências têm populações diferentes.

| Método | sMAPE mensal | Mediana / p95 em ms | sMAPE trimestral | Mediana / p95 em ms |
|---|---:|---:|---:|---:|
| `rolling` habitual | **17,44** | 73,7 / 82,6 | 13,30 | 73,0 / 86,9 |
| `phase` | 17,83 | 148,6 / 171,7 | **13,04** | 152,5 / 177,9 |
| `seasonal_single` | 20,00 | 82,2 / 104,9 | 14,86 | 82,6 / 107,3 |
| `seasonal_pair` | 18,78 | 83,0 / 104,7 | 14,19 | 84,3 / 106,6 |
| Último valor | 46,82 | 81,4 / 103,8 | 37,56 | 82,7 / 106,5 |
| Repetição sazonal | 20,11 | 81,2 / 103,8 | 14,86 | 82,1 / 106,3 |
| Mediana de três ciclos | 20,98 | 81,7 / 104,3 | 17,29 | 82,2 / 106,2 |
| Transferência de nível | 22,00 | 81,4 / 104,4 | 13,90 | 82,2 / 106,5 |
| Mediana de 18 ciclos | 51,57 | 81,8 / 104,3 | 48,54 | 83,0 / 107,4 |

Permitir pares reduziu o sMAPE face à escolha de uma das mesmas quatro regras em 1,22 pontos mensais e 0,66 trimestrais. Os intervalos descritivos de 95% de 2 000 reamostramentos por série foram 0,56 a 1,91 e 0,11 a 1,28. Face a `rolling`, a estratégia com pares aumentou o erro mensal em 1,34 pontos (0,49 a 2,26) e o trimestral em 0,90 (−0,06 a 1,87). Custou em média mais 10,7 e 13,2 ms por pedido. A incerteza da diferença trimestral inclui zero. A mediana longa que venceu no clima ficou em último nas duas frequências.

A [recontagem independente do avaliador](results/tourism-audit.json) confirmou a separação temporal, os pontos da mediana longa, a média dos componentes escolhidos, os erros e a cobertura das bandas. Houve 164 escolhas efetivas de dois métodos nas mensais e 130 nas trimestrais. Nas restantes 340 séries, o seletor manteve a previsão individual. Entre as 294 duplas, 82 bateram os dois componentes em sMAPE, incluindo 56 que bateram as cinco regras fixas. Os ganhos foram comparados depois de observar os alvos. O motor ainda não demonstra que sabe reconhecer antecipadamente esses 56 casos. Os métodos são regras estatísticas sobre o mesmo histórico. **Mantém-se `rolling` por defeito.**

### Quantas chamadas são necessárias para desempatar

O [consumidor seletivo](../examples/selective_image_search.py) calcula os objetos em todas as imagens. Ordena os grupos pela sobreposição das categorias previstas. Pede vetores apenas para a consulta e os candidatos dos grupos empatados que podem afetar os lugares pedidos. O último grupo entra por inteiro mesmo quando atravessa o limite de lugares. A ordem original resolve semelhanças iguais.

A [reprodução](results/image-cutoff.json) usa os descritores já guardados do segundo índice. Cada consulta tem como candidatos as 16 imagens seguintes na ordem circular dos hashes. A comparação simula pesquisas isoladas, sem reutilização entre consultas. Cada uma custaria 34 análises com a dupla completa. Há sempre 4 352 deteções no total das 256 consultas por linha. Não se incluem descoberta e pré-visualização. As contagens não medem tempo nem o custo de construir um índice partilhado.

| Lugares pedidos | Ordens iguais à dupla completa | Consultas sem CLIP | Vetores CLIP | Análises evitadas em 8 704 |
|---:|---:|---:|---:|---:|
| 1 | 256/256 | 150 | 974 | 3 378 |
| 3 | 256/256 | 28 | 2 058 | 2 294 |
| 10 | 256/256 | 0 | 3 380 | 972 |
| 16 | 256/256 | 0 | 3 832 | 520 |

Na [recontagem de acertos](results/image-cutoff-score.json), a primeira posição tem de partilhar uma categoria anotada com a consulta. Em 50 das 256 listas nenhum candidato servia. O CLIP acertou 148 vezes. O YOLOS acertou em 188 das 217 respostas e absteve-se 39 vezes. A dupla acertou em 190 das 256, ganhando quatro casos e perdendo dois face ao YOLOS. Quando o detetor preenche as abstenções com o primeiro candidato da lista, também acerta em 190. A dupla ganha três casos e perde três face a esse controlo. Nenhum acerto da dupla escapou aos dois especialistas. Excluindo a categoria pessoa, a dupla conseguiu 120 acertos contra 118 do controlo com preenchimento, incluindo dois casos que nenhum especialista resolveu.

Nos 67 empates com alguma categoria prevista em comum, a dupla e o YOLOS acertaram em 61 casos cada. Quando nenhuma categoria coincidiu, os 663 vetores adicionais recuperaram dois acertos nas 39 listas. Em 33 dessas listas não havia candidato relevante. Os resultados justificam a opção de limitar chamadas para reproduzir a ordem da dupla. Não justificam adotar essa dupla para responder automaticamente com uma imagem. É um diagnóstico posterior na mesma fonte, fora das medições diretas do motor.

A [verificação real](image_cutoff.py) usou quatro candidatos por consulta numa sessão MCP isolada. A primeira implementação procurava a evidência pelo nome da capacidade e recusou a análise. A correção valida os identificadores do único objetivo devolvido contra a evidência da capacidade executada. Sem empate bastaram cinco análises. Um empate exigiu oito. Com limite de sete, o consumidor parou após cinco e recusou a ordenação. Uma consulta sem objetos precisou das dez análises. A revogação da referência impediu a ordenação nas quatro verificações.

### Transferência da pesquisa visual para Open Images

O [plano](open-image-plan.json) transferiu sem afinação a regra de desempate do COCO para [256 fotografias da validação de Open Images](access-060.md#transferência-da-pesquisa-visual-para-open-images). A relevância mede a sobreposição de categorias positivas verificadas por pessoas. São 925 rótulos positivos de 172 categorias. Há 27 imagens sem positivos e 40 consultas sem outro candidato com categoria em comum. Todas contam no denominador. As anotações são incompletas e a ausência de sobreposição anotada pode ocultar fotografias relevantes.

**Índice partilhado.** Cada fotografia é consultada contra as outras 255. Os [resultados](results/open-image.json) usam as mesmas saídas diretas do MCP nas sete ordenações. Só o consumidor combina resultados.

| Estratégia | nDCG@10 | Acertos no primeiro lugar / respostas | nDCG@10 sem pessoa |
|---|---:|---:|---:|
| Ordem por hash | 0,062 | 0/256 | 0,062 |
| CLIP | 0,396 | 157/256 | 0,390 |
| YOLOS | 0,287 | 138/210 | 0,225 |
| Reordenação dos dez primeiros do CLIP | 0,400 | 157/256 | 0,390 |
| Fusão por posições recíprocas | 0,396 | 146/256 | 0,372 |
| Desempate sem preenchimento | 0,307 | 138/210 | 0,244 |
| Desempate e preenchimento | 0,378 | 153/256 | 0,353 |

A estratégia principal ficou 0,0907 acima do YOLOS e 0,0182 abaixo do CLIP. Face ao CLIP melhorou 88 consultas, piorou 98 e empatou 70. O intervalo descritivo da diferença foi de −0,0414 a 0,0064 e passou a −0,0587 a −0,0154 quando se excluiu a categoria pessoa. O reamostramento é por consulta e há candidatos partilhados. Na primeira posição a equipa acertou numa consulta perdida pelos dois modelos e falhou 29 resolvidas por pelo menos um deles. A reordenação dos dez primeiros do CLIP é um controlo secundário. A sua média não autoriza uma mudança de estratégia.

O YOLOS entregou objetos em 212 fotografias e recusou 44 por resultado vazio. O número de carregamentos nessas recusas ficou desconhecido. O CLIP entregou os 256 vetores. As 512 chamadas tiveram rasto, incluindo as recusas. Passaram oito exclusões e 24 verificações PT, EN e CLI. As chamadas de CLIP somaram 79,90 s e as de YOLOS 138,00 s. O índice com ambos custou 217,90 s em inferência e transporte. Os tempos excluem a ordenação.

**Consultas isoladas.** Cada fotografia foi consultada contra as 16 seguintes na ordem circular por hash. Para o primeiro lugar houve 93 listas sem candidato relevante. O CLIP acertou 93 vezes, o YOLOS 86 em 156 respostas e a dupla 107 em 256. Face ao CLIP a equipa recuperou 27 acertos e perdeu 13. Face ao YOLOS com preenchimento pelo primeiro candidato, recuperou 18 e perdeu dois. A fusão por posições recíprocas também acertou em 107. A diferença entre estes resultados e os do índice completo envolve tanto o conjunto de candidatos como a métrica de interesse.

A seleção por empate reproduziu a ordem da dupla nas 256 consultas para cada limite de 1, 3, 10 e 16 lugares. Para o primeiro lugar dispensou CLIP em 102 listas. Em 100 precisou dos 17 vetores. O custo simulado foi de 4 352 deteções e 1 889 vetores, menos 2 463 análises (28,3%) que a dupla exaustiva. Ainda são mais 1 889 chamadas que um especialista único. Para dez lugares poupou apenas 352 chamadas (4,0%). A [segunda contagem](results/open-image-audit.json) conferiu as ordenações principais, os custos e as poupanças a partir dos identificadores de classe originais. A cooperação permanece opcional. O ganho de ordenação visto no COCO não se confirmou face ao melhor especialista nesta nova origem.

### Rever caixas sobrepostas sem perder as originais

O [consumidor de revisão](../examples/box_review.py) agrupa deteções da mesma categoria quando a interseção dividida pela união das caixas (IoU) é pelo menos 0,5. Percorre as deteções por confiança decrescente, com desempate pela posição original. Cada caixa assinalada conserva a sua posição, a posição da caixa mantida e a sobreposição. A aplicação pode rever cada caso antes de decidir se deve ignorá-lo.

Na [reprodução posterior de COCO](results/box-replay.json) o efeito global foi de +0,0426 em F1 micro. O intervalo descritivo da diferença emparelhada por imagem vai de 0,0410 a 0,0445. As 5 000 observações originais mantêm as duas interrupções e as recusas sem previsão.

| Tamanho COCO | F1 inicial | F1 filtrado | Redução líquida de falsos positivos | Acertos perdidos líquidos |
|---|---:|---:|---:|---:|
| Pequeno | 0,278 | 0,287 | 2 625 | 230 |
| Médio | 0,460 | 0,506 | 4 058 | 238 |
| Grande | 0,575 | 0,696 | 4 611 | 119 |
| Todos | 0,419 | 0,462 | 11 294 | 587 |

Em objetos pequenos, a cobertura desceu de 35,04% para 33,54%. Se o custo de uma omissão ultrapassar o de cerca de 11,4 falsos positivos, a perda líquida nesse estrato já excede a poupança, assumindo custos lineares. O equivalente para todos os tamanhos é cerca de 19,2. Esta sensibilidade descreve a população observada. O tamanho corresponde à área da anotação para acertos e omissões e à área prevista para falsos positivos.

**Transferência e paridade.** O [novo ensaio](access-060.md#caixas-no-open-images) executou o detetor sobre as mesmas 256 fotografias da pesquisa. As categorias previstas coincidiram com as da primeira execução. Houve 212 resultados com objetos e 44 recusas. O número de carregamentos nas recusas fica desconhecido. As chamadas estruturadas somaram 135,73 s com mediana de 522 ms e p95 de 705 ms. A CLI coincidiu com o pedido estruturado nas quatro verificações. Cada idioma de `ask` coincidiu em três de quatro. A primeira imagem não produziu objetos. A pontuação congelada interrompeu-se ao comparar os estados.

Na [repetição das 44 recusas](results/open-box-parity.json), as 176 respostas apresentaram `empty_result`, rasto da falha, ausência de resultado e zero geração. O estado foi `error` em `analyze` e na CLI e `abstain` em `ask` nos dois idiomas. O primeiro ensaio de pesquisa comparava o descritor ou o código de recusa. A segunda prova exige também o estado idêntico. O controlo estrito continua reprovado.

O [diagnóstico de localização](results/open-boxes.json) conserva essa falha e usa as funções congeladas nas mesmas previsões. Das 1 871 caixas de referência, entraram as 267 com nome comum aos vocabulários, incluindo 20 grupos. Havia referências elegíveis em 117 imagens. Foram ignoradas 876 das 1 670 previsões por falta de categoria comparável ou de anotação suficiente. As áreas de referência são as dos retângulos. A definição de tamanho é diferente da área anotada em COCO.

| Condição | Acertos | Falsos positivos | Omissões | F1 micro |
|---|---:|---:|---:|---:|
| Original | 173 | 621 | 94 | 0,326 |
| Após revisão simulada | 172 | 459 | 95 | 0,383 |
| Original sem pares imagem e categoria com grupos | 159 | 280 | 70 | 0,476 |
| Após revisão simulada sem esses pares | 158 | 186 | 71 | 0,551 |

O único acerto perdido era grande. Apenas dois dos dez alvos pequenos foram detetados, com ou sem revisão. A amostra é insuficiente para concluir que objetos pequenos estejam protegidos. Os dois resultados constam como diagnósticos. O cálculo adicional no consumidor fica sem custo aferido e sem crédito para o motor. A configuração habitual continua a devolver todas as deteções.

### Pesquisas concluídas sem correspondência

**Risco de inferir ausência.** O [reconto](results/empty-risk.json) comparou os resultados originais com os alvos anotados dentro do vocabulário de cada prova. Duas imagens do COCO com erro do adaptador ficaram separadas. A última coluna inclui apenas imagens com pelo menos um alvo elegível.

| Origem | Recusas por lista vazia | Recusas com alvos | Alvos omitidos nessas recusas | Entregas sem um único acerto de localização |
|---|---:|---:|---:|---:|
| COCO, 80 classes | 53 | 26 | 74 | 134 de 4 925 |
| Open Images, 64 classes partilhadas | 44 | 1 | 1 | 24 de 116 |

No COCO, os 74 alvos eram 22 pequenos, 17 médios e 35 grandes. No Open Images o único alvo omitido nas recusas era pequeno. As anotações são incompletas. Tratar a recusa como contagem zero teria produzido pelo menos 27 respostas erradas nestas duas amostras. Verificar só as recusas também deixaria passar entregas com objetos mal identificados ou mal localizados.

**Repetição após correção.** O [ensaio offline](access-060.md#repetição-das-pesquisas-sem-correspondência) comparou o plano e a execução real com a revisão prevista do YOLOS nas 256 imagens de Open Images. O [relatório](results/no-match.json) confirma 256 seleções e execuções rastreadas, 212 entregas e 44 abstenções. A [auditoria dos hashes](results/no-match-audit.json) confirmou as mesmas imagens recusadas e as mesmas 1 670 caixas. O resultado de localização permanece inalterado. A nova medição de seleção inclui as chamadas comprovadas pelo rasto mesmo quando o modelo não devolve objetos. A original conserva a contagem conservadora baseada nas entregas.

Verificaram-se as 44 recusas e três entregas nas quatro vias. As 141 comparações com `analyze` coincidiram em estado e deteções para `ask` PT, `ask` EN e CLI. Nas recusas houve um carregamento, zero geração, código `empty_result`, estado `abstain` e nenhuma evidência de resposta. A CLI manteve a saída 1. Um lote sintético de duas frases sem nomes de pessoas obteve a mesma abstenção nas quatro vias com o GLiNER. Este controlo não mede qualidade linguística.

As 256 chamadas de `analyze` para imagens somaram 285,03 s, com mediana de 1,099 s, p95 de 1,438 s e pico de 297 000 KiB. A instalação e os testes completos decorreram em paralelo durante parte da recolha. O ensaio não permite atribuir diferenças de velocidade ao código. As conclusões são de compatibilidade e rastreabilidade na amostra anterior. A comparação inicial de paridade continua registada como reprovada. Não há promoção.

### Dicionário como segunda opinião na extração de entidades

O [reconto de R02](results/entity-gaps.json) reutilizou as previsões originais, sem nova inferência. O [plano de diagnóstico](entity-gaps-plan.json) alargou a pesquisa de duplicados ao treino dos cinco domínios em conjunto. Além das sete repetições dentro do mesmo domínio identificou mais uma frase de ciência. Restaram 2 498 frases e 14 640 entidades. A tabela usa a igualdade dos limites e da classe. Uma frase exata tem uma resposta não vazia e o conjunto completo de entidades correto. A última coluna conta as respostas exatas em que os dois métodos individuais falharam.

| Método | Precisão por entidade | F1 micro | Frases com resposta | Frases exatas | Exclusivas da equipa |
|---|---:|---:|---:|---:|---:|
| Dicionário | 62,52% | 0,2533 | 1 637 | 62 | 0 |
| GLiNER | 65,75% | 0,6349 | 2 463 | 294 | 0 |
| Dicionário prioritário | 64,45% | 0,6347 | 2 486 | 282 | 53 |
| Apenas acordo sem conflito | 89,11% | 0,1836 | 926 | 33 | 1 |
| Preencher todas as lacunas | 65,37% | 0,6449 | 2 486 | 321 | 25 |
| Preencher lacunas com apoio no treino | 65,79% | 0,6398 | 2 473 | 305 | 10 |

O [exemplo de revisão no consumidor](../examples/entity_review.py) separa sobreposições e sugestões fora dos intervalos do modelo. Ao preencher todas as lacunas, o F1 subiu nos cinco domínios e preservaram-se todos os acertos do GLiNER. As 586 adições incluíram 330 acertos e 256 erros. Para exigir apoio no treino, a mesma forma e classe tiveram de aparecer corretamente em dois textos diferentes, sem outra classe anotada nem proposta errada daquela forma e classe. Restaram 131 acertos e 61 erros. Em política o filtro propôs 14 acertos e 19 erros.

O acordo sem conflito falhou em 183 das 1 681 entidades propostas. Os dois métodos omitiram em conjunto 4 857 referências. A fusão com dicionário prioritário resolveu mais casos exclusivos e entregou menos respostas exatas no total do que o GLiNER. Contar apenas os êxitos exclusivos favoreceria a estratégia errada. As comparações são posteriores ao contacto com o teste e excluem o custo da revisão. Não houve treino de pesos nem promoção.

### Validação do preenchimento de lacunas no CrossNER

O [plano suplementar](entity-validation-plan.json) foi fixado antes das chamadas sobre a divisão oficial de desenvolvimento. Todas as propostas ficaram seladas antes de consultar as referências para pontuação. Das 2 121 frases, 45 já constavam do treino ou do teste de algum dos cinco domínios. O [relatório](results/entity-validation.json) separa essas repetições. A comparação principal abrange 2 076 frases com 12 050 entidades. A unidade da decisão registada é a resposta completa a uma frase. A precisão por entidade tem outro denominador.

| Estratégia | F1 micro | Precisão por entidade | Frases exatas / entregas | Exatas recuperadas e perdidas face ao modelo | Exclusivas da equipa |
|---|---:|---:|---:|---:|---:|
| Dicionário | 0,26550 | 61,50% | 47 / 1 400 | +32 e −219 | 0 |
| GLiNER | 0,62970 | 65,15% | 234 / 2 050 | — | 0 |
| Dicionário prioritário | 0,62341 | 63,24% | 218 / 2 059 | +64 e −80 | 45 |
| Acordo sem conflito | 0,19492 | 87,83% | 23 / 819 | +7 e −218 | 0 |
| Preencher todas as lacunas | 0,63934 | 64,71% | 252 / 2 059 | +24 e −6 | 20 |
| Preencher lacunas com apoio no treino | 0,63443 | 65,12% | 246 / 2 056 | +13 e −1 | 12 |

| Domínio | Frases | F1 do GLiNER | F1 com preenchimento | Adições certas | Adições erradas | Saldo de frases exatas |
|---|---:|---:|---:|---:|---:|---:|
| IA | 347 | 0,48562 | 0,51615 | 68 | 33 | +7 |
| Literatura | 396 | 0,61538 | 0,63909 | 94 | 55 | +6 |
| Música | 360 | 0,72451 | 0,72446 | 14 | 25 | +1 |
| Política | 540 | 0,65540 | 0,65714 | 49 | 82 | −1 |
| Ciência | 433 | 0,58981 | 0,59939 | 46 | 30 | +5 |

O preenchimento completo melhorou o F1 em quatro domínios. Em política o F1 subiu mesmo perdendo uma resposta exata no saldo final. Houve 271 adições certas e 225 erradas. Ao exigir apoio anterior ficaram 111 certas e 65 erradas. Passar desta versão conservadora ao preenchimento completo acrescentou 160 acertos e 160 erros. Se cada omissão e cada falso positivo tiverem o mesmo custo, estes dois métodos empatam nesse custo. Os dois especialistas individuais partilharam 186 erros e omitiram 4 019 entidades em conjunto.

Ao conservar apenas a primeira ocorrência de cada um dos 2 066 textos novos distintos, o F1 passou de 0,62931 para 0,63902. Em toda a divisão passou de 0,63095 para 0,64038. Os ganhos são da combinação no consumidor e continuam na mesma origem. Os níveis de precisão observados não sustentam aceitação automática.

As [chamadas offline](access-060.md#entidades-em-inglês-e-português) processaram 163 lotes em 28 pedidos estruturados agrupados em 23 casos. Todas as chamadas rastrearam o GLiNER previsto e entregaram pelo menos uma entidade. Houve 18 comparações de paridade nos primeiros 16 textos de cada domínio, incluindo os dois grupos de etiquetas científicas. As chamadas estruturadas somaram 878,08 s. A mediana foi 34,30 s, o p95 foi 47,67 s e o pico foi 2 946 536 KiB. A preparação do dicionário e dos critérios de apoio somou 0,76 s e a revisão conjunta 0,42 s. O máximo por caso foi 128,86 s. Com dois clientes, a execução demorou 644,82 s. Os tempos incluem as frases repetidas e a revisão foi partilhada pelas variantes. O registo atribui tempos e memória aos lotes de inferência. Não mede o custo isolado de cada variante.

### Orçamento de revisão das sugestões de entidades

O [consumidor](../examples/entity_queue.py) distribui uma quantidade limitada de sugestões para inspeção. A [reprodução em inglês](results/entity-queue-en.json) usa os mesmos 2 076 textos e as 496 propostas fora dos intervalos do GLiNER. A ordem de leitura segue o ficheiro original e a posição no texto. A segunda estratégia mostra primeiro os termos com apoio no treino. A terceira distribui as propostas por frases, com preferência por termos com apoio dentro de cada ronda. As três deixam de fora acordos e conflitos.

O [plano](entity-queue-plan.json) fixa limites de 5, 10 e 20 sugestões por 100 frases, arredondados para baixo em cada domínio e limitados às sugestões disponíveis. A coluna de frases dá o saldo de respostas completas se alguém aceitar em bloco as propostas da lista. O limite ideal representa o número de frases recuperáveis se um revisor perfeito conservar apenas as propostas certas.

| Limite por 100 | Ordem | Adições certas / propostas | Frases visitadas | Saldo de frases exatas | Limite ideal |
|---|---|---:|---:|---:|---:|
| 5 | Leitura | 64 / 102 | 80 | +4 | 5 |
| 5 | Apoio | 55 / 102 | 88 | +7 | 7 |
| 5 | Distribuição | 56 / 102 | 102 | +8 | 8 |
| 10 | Leitura | 106 / 206 | 155 | +10 | 11 |
| 10 | Apoio | 115 / 206 | 173 | +11 | 12 |
| 10 | Distribuição | 114 / 206 | 203 | +14 | 15 |
| 20 | Leitura | 194 / 371 | 288 | +15 | 22 |
| 20 | Apoio | 205 / 371 | 292 | +16 | 23 |
| 20 | Distribuição | 209 / 371 | 337 | +19 | 24 |

Na comparação principal de 10 por 100, a prioridade ao apoio acrescentou nove acertos. Seis vieram de política. Em música e literatura houve empate neste indicador. Com metade do limite a ordem de leitura encontrou mais adições certas. A distribuição por frases recuperou mais respostas completas em todos os limites desta amostra. Custos iguais em número de sugestões podem exigir tempos de leitura diferentes. Não há medição com revisores humanos. A comparação inglesa é posterior à consulta dos resultados. A estratégia para português foi fixada durante a inferência, antes de selar as previsões ou medir os acertos. Não altera o protocolo de recolha.

## Votação na pesquisa de passagens do Belebele

O [plano](passage-plan.json) e o [procedimento local](access-060.md#encontrar-uma-passagem-do-belebele) fixam 48 grupos distintos do Belebele, de Bandarkar e colaboradores. Para cada pergunta em português e inglês, o motor recebe oito passagens no mesmo idioma. As sete alternativas são as de maior pontuação BM25 entre os restantes textos. A avaliação mede se o MCP colocou a fonte designada isoladamente em primeiro lugar. Um empate falha. Esta componente de pesquisa usa textos e perguntas já presentes em provas de alinhamento. As traduções de uma pergunta continuam dependentes.

Os [resultados](results/passage.json) cobrem 384 chamadas a `analyze` com pré-visualização, a partir de dois servidores stdio isolados da rede externa. Os tempos incluem a análise com um limite de três passos, 120 s, um fio e 3 500 MiB por pedido. Excluem a montagem das listas e a pré-visualização. As últimas quatro linhas usam os votos reais guardados nas análises com apenas um codificador elegível. Não medimos a duração dessas estratégias isoladamente.

| Método | PT em 48 | EN em 48 | Carregamentos PT / EN | Segundos PT / EN |
|---|---:|---:|---:|---:|
| BM25 | 31 | 35 | 0 / 0 | 0,3 / 0,3 |
| BM25 e E5 | 37 | 39 | 48 / 48 | 112,3 / 107,3 |
| BM25 e MiniLM | 34 | 39 | 48 / 48 | 107,6 / 109,0 |
| Cooperação com paragem por acordo | 39 | 42 | 66 / 61 | 152,6 / 129,7 |
| E5 isolado, por reconstrução | 45 | 46 | — | — |
| MiniLM isolado, por reconstrução | 43 | 42 | — | — |
| Fusão de E5 e MiniLM, por reconstrução | 42 | 43 | — | — |
| Fusão dos três, por reconstrução | 39 | 42 | — | — |

A paragem por acordo poupou 30 chamadas ao MiniLM em PT e 35 em EN face a executar sempre os dois codificadores. Conservou em todos os casos o conjunto dos primeiros classificados. Nos 31 desacordos a segunda opinião recuperou dois acertos em PT e três em EN face a BM25 com E5, sem perdas. O E5 isolado foi o melhor controlo. Comparada com ele, a equipa recuperou um caso e perdeu sete em PT. Em EN perdeu quatro sem ganhos. Houve dois erros comuns em cada língua. Em 2 000 reamostragens emparelhadas por ligação, os intervalos descritivos de 95% da diferença de acerto da equipa face a E5 foram de −25,0 a −2,1 pontos percentuais em PT e de −16,7 a −2,1 em EN. Escolher as alternativas por semelhança lexical torna a prova particularmente difícil para o voto lexical.

### Recomendar uma passagem para leitura

A [regra do consumidor](../examples/passage_review.py) e o [plano suplementar](passage-review-plan.json) foram fixados durante a recolha, antes de consultar as classificações. A regra exige primeiro lugar único na fusão. Na opção com apoio, pelo menos dois participantes efetivos têm de dar o primeiro lugar isolado à mesma passagem. Na opção unânime, todos os participantes efetivos têm de o fazer. A [simulação](results/passage-review.json) atribui custo dez a cada erro e um a cada abstenção.

| Regra | PT certas / sugeridas | Cobertura PT | Custo PT | EN certas / sugeridas | Cobertura EN | Custo EN |
|---|---:|---:|---:|---:|---:|---:|
| Vencedor único | 39 / 48 | 100% | 90 | 42 / 48 | 100% | 60 |
| Apoio de dois | 38 / 38 | 79,2% | 10 | 42 / 45 | 93,8% | 33 |
| Unanimidade | 30 / 30 | 62,5% | 18 | 35 / 35 | 72,9% | 13 |

O melhor custo mudou com o idioma. A unanimidade restringiu as entregas aos acordos iniciais. A concordância de métodos que usam o mesmo texto não verifica alegações. Não houve promoção.

### Quando outro voto já não pode mudar o primeiro lugar

O [limite conservador](passage-bound-plan.json) usa apenas BM25 e E5 e pressupõe mais um voto completo com peso igual. Para uma lista de tamanho n, acrescenta ao líder a pontuação mínima `1/(60+n)` e ao segundo a máxima `1/61`. Só dispensa o próximo voto se o líder ainda vencer com folga superior à tolerância de empate. A [reconstrução](results/passage-bound.json) garantiu o primeiro lugar em apenas uma pergunta inglesa e em nenhuma portuguesa. As outras 64 paragens por acordo mantiveram o vencedor observado sem essa garantia. O limite não garante a ordem dos restantes candidatos nem a relevância da passagem.

## Confirmação da primeira escolha em novas passagens

O [plano](peer-passages-plan.json) excluiu todas as passagens anteriores, incluindo distratores, de ambas as línguas. Usámos as 192 ligações restantes em comum. O universo de alternativas também mudou. Cada um dos 384 pedidos teve uma única análise pelo MCP. O [consumidor](../examples/peer_review.py) calculou as propostas em tempo de execução, sem receber a referência. A escolha preferida é o primeiro lugar isolado do E5. A regra de controlo exige concordância do BM25. A alternativa aceita também confirmação pelo MiniLM se o motor o tiver chamado. Um especialista adicional pode confirmar uma escolha, sem substituir a proposta inicial.

Os [resultados](results/peer-passages.json) usam custo dez por passagem errada e um por omissão. O MCP produziu a votação adaptativa. As restantes linhas são decisões do consumidor sobre os mesmos votos. A cobertura tem sempre denominador 192 por idioma.

| Regra | PT certas / sugeridas | Precisão PT | Cobertura PT | Custo PT | EN certas / sugeridas | Precisão EN | Cobertura EN | Custo EN |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Primeiro lugar da votação adaptativa | 175 / 192 | 91,15% | 100% | 170 | 180 / 192 | 93,75% | 100% | 120 |
| Primeiro lugar do E5 | 181 / 192 | 94,27% | 100% | 110 | 187 / 192 | 97,40% | 100% | 50 |
| Votação com apoio de dois | 173 / 179 | 96,65% | 93,23% | 73 | 177 / 180 | 98,33% | 93,75% | 42 |
| E5 confirmado pelo BM25 | 151 / 154 | 98,05% | 80,21% | 68 | 158 / 159 | 99,37% | 82,81% | 43 |
| E5 confirmado pelo BM25 ou pelo MiniLM | 176 / 182 | 96,70% | 94,79% | 70 | 182 / 185 | 98,38% | 96,35% | 37 |

A abstenção constante custaria 192 por idioma. A unanimidade coincidiu com o controlo lexical. A alternativa principal recuperou 25 sugestões certas em PT e 24 em EN, acrescentando três erros em PT e dois em EN. A precisão marginal dessas sugestões foi de 89,29% e 92,31%. O custo diminui em PT quando um erro custa menos de 28/3 omissões e em EN quando custa menos de 13. Ao preço fixado de dez, o ganho médio por pergunta foi de −0,010 em PT e +0,031 em EN. Os intervalos descritivos de 95% de 2 000 reamostragens por ligação foram [−0,188, +0,141] e [−0,130, +0,151]. Os distratores partilhados limitam a interpretação.

Houve 38 chamadas ao MiniLM em PT e 33 em EN. As análises totalizaram 541,1 s e 520,2 s respetivamente, com p95 de 5,56 s e 4,62 s e pico por árvore inferior a 1 162 MiB. As sessões funcionaram em paralelo. Não imputámos estes tempos a controlos isolados. A regra falhou em PT os requisitos de precisão e custo. **Sem promoção.** O controlo lexical atingiu os dois limiares observados de precisão, com quatro erros aceites no total. A prova continua limitada a uma origem e não permite tratar concordância como verificação independente.

## Transferência para entidades em português

O [plano fixado](multinerd-pt-plan.json) e os [resultados](results/multinerd-pt.json) cobrem o teste português do MultiNERD de Tedeschi e Navigli, com 15 classes. A [ficha de acesso](access-060.md#entidades-em-inglês-e-português) descreve as condições de investigação não comercial. A referência foi produzida por máquina. Não há atribuição regional, separação comprovada por artigo ou controlo da exposição prévia do modelo. As medições usam a versão do motor congelada para a experiência, anterior à alteração de cobertura dos lotes. Não alterámos os pesos.

O avaliador comparou as previsões seladas de 17 815 frases com as anotações oficiais. Das 735 frases repetidas face ao treino ou à validação, nenhuma entra na tabela principal. Nas restantes **17 080 frases** há 26 562 entidades. Uma entidade requer categoria e intervalo exatos. Uma frase exata exige uma resposta não vazia com todas as entidades corretas e nenhuma adicional. As decisões sobre cruzar resultados pertencem ao consumidor.

| Método | Precisão por entidade | Sensibilidade | F1 | Frases exatas / entregues | Exclusivas face aos dois individuais |
|---|---:|---:|---:|---:|---:|
| GLiNER | 46,27% | 76,89% | 0,5777 | 4 439 / 16 735 | — |
| Dicionário | 34,48% | 80,28% | 0,4824 | 3 162 / 16 706 | — |
| Dar prioridade ao dicionário | 29,67% | 88,43% | 0,4444 | 1 966 / 17 056 | 21 |
| Preencher todas as lacunas | 28,42% | 82,70% | 0,4230 | 1 887 / 17 056 | 5 |
| Preencher só lacunas com apoio anterior | 46,88% | 79,08% | 0,5886 | 4 552 / 16 837 | 53 |
| Acordo estrito sem conflito | 86,47% | 61,87% | 0,7213 | 7 947 / 12 062 | 3 885 |

A hipótese principal de preencher as lacunas falhou. Face a GLiNER, recuperou 146 frases completas e estragou 2 698. O acordo estrito recuperou 4 759 e perdeu 1 251. Das 7 947 respostas exatas, 3 885 falharam em ambos os métodos individuais. O acordo removeu muitos falsos positivos, mas deixou 10 129 entidades por recuperar. A precisão por frase entregue ficou em 65,88% com cobertura de 70,62%, aquém do limiar de automatização. Nos 16 997 textos distintos, os F1 do modelo, preenchimento total, preenchimento apoiado e acordo foram 0,5773, 0,4224, 0,5880 e 0,7209. A comparação por texto distinto preservou o sentido das diferenças.

As duas sessões processaram 1 114 lotes em 140 chamadas de análise e 15 controlos adicionais por CLI e pedidos em português e inglês. Todos os controlos coincidiram. O tempo decorrido foi 3 458 s e a soma dos tempos de análise 5 656 s. A mediana por chamada foi 38,82 s e o p95 foi 54,40 s. O máximo por análise foi 75,19 s para o limite de 240 s. O caso mais demorado, incluindo controlos e preparação imputada, levou 241,51 s para um limite de 1 200 s. O pico medido foi 2 979 532 KiB por árvore. A preparação do dicionário nas duas sessões demorou 10,65 s e a composição das respostas 0,75 s no total. Os custos incluem as 735 frases fora da população principal.

### Sugestões com orçamento limitado em português

O [plano de revisão](entity-queue-plan.json) foi definido antes da pontuação em PT. O [resultado](results/entity-queue-pt.json) compara os mesmos intervalos possíveis e a mesma capacidade. O saldo por frase simula a aceitação de todas as sugestões recebidas, sem estimar o comportamento de revisores reais.

| Limite por 100 | Ordem | Adições certas / propostas | Frases visitadas | Saldo de frases exatas | Limite ideal de frases corrigidas |
|---|---|---:|---:|---:|---:|
| 5 | Leitura | 73 / 854 | 360 | −64 | 19 |
| 5 | Apoio | 587 / 854 | 702 | +98 | 116 |
| 5 | Distribuição | 565 / 854 | 854 | +60 | 114 |
| 10 | Leitura | 134 / 1 708 | 715 | −136 | 27 |
| 10 | Apoio | 605 / 1 708 | 1 053 | +19 | 123 |
| 10 | Distribuição | 593 / 1 708 | 1 708 | −124 | 121 |
| 20 | Leitura | 204 / 3 416 | 1 376 | −273 | 37 |
| 20 | Apoio | 647 / 3 416 | 1 683 | −124 | 130 |
| 20 | Distribuição | 653 / 3 416 | 3 416 | −224 | 136 |

A prioridade ao apoio acrescentou 471 acertos ao limite principal de dez por cem. O ganho no CrossNER tinha sido de nove em 206. Em PT, duplicar o limite de dez para vinte ganhou 42 adições corretas e aumentou de 95 para 238 as frases inicialmente exatas danificadas pela aceitação indiscriminada.

### Erros concentrados na pontuação

O [reconto posterior](results/entity-concentration.json) localizou 24 300 dos 31 625 falsos positivos adicionados pelo preenchimento na categoria animal. Destes, 23 829 eram exclusivamente pontuação e uma única forma concentrou 22 065. O dicionário atribui a cada forma anotada a classe mais frequente entre as ocorrências anotadas no treino. O método simples ignora os usos comuns sem anotação. A regra com apoio exige pelo menos dois textos distintos com acerto e nenhuma proposta contradita no treino. Deixou quatro novos falsos positivos na categoria animal.

O [novo consumidor](../examples/entity_shortlist.py) exige uma letra ou um algarismo e, por defeito, apoio anterior. Aceita uma capacidade máxima e mantém os intervalos do texto original. É inadequado quando a tarefa admite nomes compostos exclusivamente por símbolos. A [reprodução posterior](results/entity-shortlist.json) aos dez lugares por cem comparou as filas sobre os mesmos votos.

| População | Prioridade ao apoio | Excluir só símbolos e manter a prioridade | Exigir também apoio |
|---|---:|---:|---:|
| MultiNERD PT | 605 / 1 708 | 686 / 1 708 | 581 / 665 |
| CrossNER EN | 115 / 206 | 115 / 206 | 93 / 155 |

Em PT a regra mais estrita evitou 1 019 sugestões erradas e perdeu 24 certas. O saldo de frases integralmente corretas passou de +19 para +113. Em EN evitou 29 sugestões erradas e perdeu 22 certas. O saldo passou de +11 para +10. O filtro foi desenhado após observar os erros. Falta validação noutros textos com anotação humana. Sem promoção ou aceitação automática.

## Confirmação de fontes em português do Brasil

No [FaQuAD](access-060.md#pesquisa-de-fontes-em-português-por-título-e-por-parágrafo), a regra de [confirmação preferencial](../examples/peer_review.py) do Belebele recebeu todas as 63 perguntas de validação de 14 documentos. O [plano](faquad-plan.json) manteve o custo de dez por sugestão errada e um por omissão. O avaliador selecionou os oito primeiros parágrafos por BM25 entre 249 e baralhou a lista por hash, sem consultar a associação correta. A fonte estava na lista em 58 dos 63 casos. O critério de acerto é a correspondência com o parágrafo designado. A prova dispensa a redação de uma resposta.

Os [resultados](results/faquad.json) incluem 252 análises com pré-visualização e 189 verificações adicionais da escolha adaptativa. Os pedidos via CLI e as instruções PT e EN por stdio reproduziram a análise estruturada em todos os casos. Em cada configuração o limite foi de três passos, 120 s, 3 500 MiB e uma thread. O caso mais demorado ocupou 36,81 s dos 1 200 s disponíveis. As três sessões demoraram 410,05 s em conjunto.

| Regra de sugestão | Certas | Erradas | Omitidas | Precisão | Custo |
|---|---:|---:|---:|---:|---:|
| BM25 na lista | 34 | 22 | 7 | 60,71% | 227 |
| E5 isolado nos votos | 36 | 27 | 0 | 57,14% | 270 |
| MiniLM isolado nos votos | 24 | 39 | 0 | 38,10% | 390 |
| BM25 e E5 por votação | 37 | 22 | 4 | 62,71% | 224 |
| Votação com os três, reconstruída | 36 | 24 | 3 | 60,00% | 243 |
| Votação adaptativa | 37 | 23 | 3 | 61,67% | 233 |
| E5 confirmado pelo BM25 | 28 | 3 | 32 | 90,32% | 62 |
| E5 confirmado pelo BM25 ou pelo MiniLM | 29 | 7 | 27 | 80,56% | 97 |
| Omitir sempre | 0 | 0 | 63 | — | 63 |

O motor chamou o MiniLM 32 vezes e poupou 31 chamadas. A cobertura da confirmação subiu de 49,21% para 57,14%. A confirmação adicional acertou uma vez e errou quatro, sempre com a fonte disponível. A poupança média foi de −0,556 por pergunta, com intervalo descritivo de 95% de −1 a 0 em 2 000 reamostragens dos documentos. A votação adaptativa consumiu 95 cargas e 207,61 s nas análises, com p95 de 5,06 s. A análise restrita a BM25 e E5 usou 63 cargas e 142,31 s. As decisões sobre votos reutilizados não têm medições de tempo próprias.

Um dos três erros da confirmação lexical ocorreu sem a fonte na lista. Melhorar apenas a inclusão dos parágrafos corretos deixaria por resolver os outros dois erros. A prova falhou os critérios de custo e precisão. As treze configurações são medições conjuntas com o filtro do avaliador, sem promoção.

## Títulos de artigos em português europeu

O [plano](title-retrieval-plan.json) adaptou o [pt-image-ir-dataset](access-060.md#pesquisa-de-fontes-em-português-por-título-e-por-parágrafo) à procura de títulos para revisão por um editor. O avaliador selecionou os oito primeiros títulos por BM25 entre 4 037 e baralhou a lista. A pesquisa cooperativa escolheu entre esses títulos. Cada consulta passou por descoberta na sessão, pré-visualização e uma análise. As comparações reutilizam os votos da mesma chamada. O motor recebeu texto, sem qualquer imagem, indicação de relevância ou ligação anotada.

A [pontuação](results/title-retrieval.json) respeita as 5 201 avaliações disponíveis. Um título fica confirmado quando pelo menos uma das fotografias associadas tem uma avaliação positiva. Só fica negativo quando todas as fotografias receberam avaliação negativa. Nos restantes casos a relevância é desconhecida. O intervalo de precisão supõe primeiro que todos os desconhecidos estão errados e depois que todos estão certos. São limites determinados pelas anotações em falta. A prova mede a possibilidade de encontrar uma fotografia a partir de um título. A classificação visual das fotografias é outra tarefa.

As primeiras 16 consultas por hash ficaram em desenvolvimento e as outras 64 em avaliação. Sem ajuste entre as duas, o filtro encontrou um título confirmado em 9/16 e 45/64. Todas as 80 consultas tinham pelo menos uma fotografia positiva no conjunto. Em desenvolvimento, a confirmação lexical aceitou sete títulos com dois confirmados, um negativo e quatro desconhecidos. Com o MiniLM aceitou nove, com três confirmados, um negativo e cinco desconhecidos.

| Regra na avaliação | Confirmados | Negativos | Desconhecidos | Omissões | Precisão possível | Custo possível |
|---|---:|---:|---:|---:|---:|---:|
| BM25 na lista | 24 | 2 | 22 | 16 | 50,00–95,83% | 36–256 |
| E5 | 34 | 1 | 29 | 0 | 53,13–98,44% | 10–300 |
| Votação adaptativa | 33 | 1 | 29 | 1 | 52,38–98,41% | 11–301 |
| Votação com apoio de dois | 24 | 1 | 11 | 28 | 66,67–97,22% | 38–148 |
| E5 confirmado pelo BM25 | 16 | 1 | 2 | 45 | 84,21–94,74% | 55–75 |
| E5 confirmado pelo BM25 ou pelo MiniLM | 21 | 1 | 11 | 31 | 63,64–96,97% | 41–151 |
| Omitir sempre | 0 | 0 | 0 | 64 | — | 64 |

A segunda opinião aumentou a cobertura de 29,69% para 51,56%, com cinco confirmações positivas e nove sem decisão possível a mais. Mesmo supondo favoráveis os onze desconhecidos da equipa, uma escolha negativa em 33 impede atingir 98%. O custo máximo, com preço dez por erro e um por omissão, aumentou de 75 para 151. Os 45 pedidos de segunda opinião elevaram as cargas a 109 nas 64 consultas. A análise levou 240,31 s acumulados, com p95 de 13,00 s e máximo de 19,68 s. As duas sessões processaram as 80 consultas em 146,64 s de tempo real. A carga externa variou ao longo do ensaio. A comparação de políticas usa votos partilhados e não mede a sua latência isolada.

O registo mantém apenas o limite superior da perda para as oito regras em cada partição. Ficam no canal conjunto e fora da promoção. Não há atribuição de precisão pontual aos títulos com julgamento incompleto.

## Confirmação com limite lexical

A hipótese é evitar consultar o MiniLM quando a primeira escolha do E5 tem pouco apoio lexical. O [plano suplementar](support-plan.json) fixou o limite em dois antes da execução no SQuAD. O BM25 tem de colocar a opção do E5 nos dois primeiros lugares da lista local, contando a última posição de um empate. Um primeiro lugar único em comum basta. Nos outros casos elegíveis é necessário que o MiniLM escolha a mesma passagem sem empate. A confirmação vale só para a primeira escolha.

### Simulação sobre votos já vistos

A [reanálise](results/support-replay.json) usa os votos disponíveis das experiências anteriores. As chamadas são projeções. Não há nova inferência nem estimativas de latência. O limite oito ainda exige pontuação lexical positiva. A escolha de dois foi informada pelos diagnósticos anteriores. Estes dados não servem para validar o limiar.

| Amostra | Certas por proposta com limite dois | Cobertura | Cargas anteriores → projetadas | Perda anterior → projetada |
|---|---:|---:|---:|---:|
| Belebele PT | 162/165 (98,18%) | 85,94% | 230 → 205 | 70 → 57 |
| Belebele EN | 167/168 (99,40%) | 87,50% | 225 → 203 | 37 → 34 |
| FaQuAD PT-BR | 29/33 (87,88%) | 52,38% | 95 → 74 | 97 → 70 |
| Títulos PT-PT, avaliação | 17 a 21/22 (77,27–95,45%) | 34,38% | 109 → 70 | 41–151 → 52–92 |

O custo atribui dez a um erro e um à omissão. O limite um teria custado 62 no FaQuAD. Nos títulos ficaram quatro sugestões sem julgamento e uma negativa. Nem a hipótese mais favorável atinge a meta nessa amostra.

### Transferência por artigo

**Limite da auditoria de sobreposição.** A designação `fresh` dos recibos exclui repetições entre os lotes de perguntas indicados em `history`. A análise lexical anterior já percorreu as 10 521 perguntas restantes, incluindo as 47, 764 e 95 que passaram esse filtro. Estas contagens servem para medir o efeito das repetições nos lotes. Nenhuma das três constitui uma reserva inédita ou validação independente.

A [execução real](results/support.json) usou uma segunda pergunta de cada um dos 48 artigos já vistos de SQuAD v1.1. A [verificação do histórico](results/question-history.json) detetou uma coincidência com a prova de paragem antecipada. Ao excluir essa pergunta, a confirmação limitada acertou 28 de 31 propostas em 47 casos (90,32%) e a confirmação sem limite acertou 36 de 40. As cargas passaram de 73 para 58. A tabela preserva o lote completo. Um filtro externo pesquisou 2 067 passagens e entregou oito por pergunta, em ordem independente da posição inicial. A passagem anotada ficou fora em cinco casos. As perguntas estavam em inglês. As instruções PT e EN verificaram a paridade do transporte. A prova mede recuperação da passagem de origem e não avalia a resposta textual oficial.

| Escolha | Certas | Erradas | Omissões | Precisão | Cobertura | Perda |
|---|---:|---:|---:|---:|---:|---:|
| BM25 na lista | 23 | 25 | 0 | 47,92% | 100% | 250 |
| E5 | 38 | 10 | 0 | 79,17% | 100% | 100 |
| E5 confirmado apenas pelo BM25 | 21 | 1 | 26 | 95,45% | 45,83% | 36 |
| E5 confirmado pelo BM25 ou MiniLM | 37 | 4 | 7 | 90,24% | 85,42% | 47 |
| Confirmação limitada aos dois primeiros | 29 | 3 | 16 | 90,63% | 66,67% | 46 |
| Omissão universal | 0 | 0 | 48 | — | 0% | 48 |

A regra poupou 15 das 74 cargas de modelos em `analyze` (20,27%). Nessas 15 consultas, a confirmação sem limite teria dado oito acertos, um erro e seis omissões. Das 22 sugestões por acordo lexical, uma estava errada. O MiniLM interveio em onze casos e confirmou oito escolhas certas e duas erradas. Houve uma recusa por desacordo. Nos cinco casos sem referência, as duas políticas de confirmação por pares cometeram dois erros e recusaram três. Entre as 43 listas com referência, a regra limitada acertou 29, errou uma e recusou 13.

A perda poupada por pergunta face à confirmação sem limite foi 0,021, com intervalo emparelhado de −0,25 a 0,50. Face ao acordo apenas lexical, a poupança foi negativa (−0,208). O ganho de custo computacional não demonstrou melhoria fiável da qualidade. A precisão falhou a meta de 98%. As nove medições ficam no canal conjunto e fora da promoção.

O tempo acumulado de `analyze` caiu de 164,36 para 149,54 s, mas o p95 subiu de 6,20 para 7,41 s. Os três processos em paralelo terminaram em 269,92 s. O maior caso levou 32,27 s. O braço limitado reproduziu as mesmas decisões e cargas em `analyze`, CLI e `ask` PT e EN. As restantes comparações reaproveitam os votos do controlo adaptativo e não têm medições de tempo próprias.

## Pesquisa no índice completo

O [consumidor experimental](../examples/passage_index.py) prepara listas para o MCP sem recorrer a modelos. O índice de palavras implementa a pontuação BM25 usada no motor. O segundo índice acrescenta pares de palavras consecutivas e sequências de quatro caracteres dentro de cada palavra. Cada sinal adicional tem peso máximo de um quarto do melhor resultado por palavras, com escala unitária se esse resultado for zero. Só seguem candidatos com pontuação positiva.

O [plano](index-plan.json) fixou a comparação em oito passagens. A [medição](results/index-trial.json) manteve os índices privados e contabilizou a presença da passagem anotada entre os primeiros resultados.

| Amostra | Limite | Palavras | Índice alargado | Recuperadas | Perdidas |
|---|---:|---:|---:|---:|---:|
| SQuAD, 768 | 1 | 579 | 606 | 36 | 9 |
| SQuAD, 768 | 8 | 721 | 726 | 7 | 2 |
| SQuAD, 768 | 16 | 729 | 735 | 7 | 1 |
| SQuAD, 48 anteriores | 8 | 43 | 44 | 1 | 0 |
| FaQuAD, 63 anteriores | 8 | 58 | 61 | 3 | 0 |

No lote maior, o intervalo emparelhado por artigo do ganho a oito ficou entre 0 e 1,43 pontos percentuais. O mínimo exigido era estritamente positivo. O primeiro lugar melhorou 3,52 pontos (2,08 a 5,08), uma métrica secundária. A construção passou de 0,17 a 1,15 s e as 768 pesquisas de 0,60 a 1,25 s. O pico do processo passou de 82 064 a 208 776 KiB. Os custos são observações locais em processos distintos.

A [auditoria](results/question-history.json) conferiu a ordem das experiências por identificador e pelo texto após normalização de espaços e maiúsculas. O plano excluía os dois primeiros identificadores de cada artigo. O ensaio anterior de paragem antecipada usava outra ordem. No lote de 768, duas perguntas repetiram identificadores, três repetiram textos anteriores e uma repetiu texto dentro do lote. Restaram 764 distintas sem ocorrência anterior nos lotes comparados. A oito, os acertos passaram de 718 a 723. Em primeiro lugar, de 576 a 603. Estes resultados suplementares continuam restritos aos mesmos artigos.

## Confirmação pelo índice completo

O [ensaio seguinte](global-plan.json) comparou duas listas de oito passagens por pergunta. Usou o mesmo motor, os mesmos limites e 96 perguntas do SQuAD distribuídas pelos mesmos 48 artigos. O consumidor ordenou as passagens por hash antes de as enviar. Os dois braços chamaram o MCP por stdio com `preview` e `analyze` adaptativo. Para confirmar o E5, o consumidor pode exigir que a primeira opção coincida com o líder único da pesquisa nas 2 067 passagens. A inversão da ordem inicial deteta empates no primeiro lugar. O BM25 local usa apenas as oito passagens, pelo que o peso das palavras pode mudar.

| Lista | Regra | Certas | Erradas | Omissões | Precisão | Cobertura | Perda |
|---|---|---:|---:|---:|---:|---:|---:|
| Palavras | Índice isolado | 82 | 14 | 0 | 85,42% | 100% | 140 |
| Palavras | E5 isolado | 77 | 19 | 0 | 80,21% | 100% | 190 |
| Palavras | E5 e BM25 local | 57 | 5 | 34 | 91,94% | 64,58% | 84 |
| Palavras | E5 e índice completo | 75 | 4 | 17 | 94,94% | 82,29% | 57 |
| Alargada | Índice isolado | 81 | 15 | 0 | 84,38% | 100% | 150 |
| Alargada | E5 isolado | 79 | 17 | 0 | 82,29% | 100% | 170 |
| Alargada | E5 e BM25 local | 57 | 3 | 36 | 95,00% | 62,50% | 66 |
| Alargada | E5 e índice completo | 73 | 3 | 20 | 96,05% | 79,17% | 50 |
| Alargada | E5 e ambos os critérios lexicais | 56 | 2 | 38 | 96,55% | 60,42% | 58 |
| Alargada | E5 e BM25 local ou MiniLM | 76 | 7 | 13 | 91,57% | 86,46% | 83 |

A [comparação principal](results/global.json) passou de 57 para 73 acertos e de cinco para três erros. Mudaram a lista e o critério de confirmação. Com a lista original e apenas a troca de critério, já se obtinham 75 acertos e quatro erros. Os critérios lexicais partilham a mesma consulta e os mesmos textos. Nenhum constitui verificação independente de uma afirmação.

A lista alargada recuperou três passagens em falta, aumentando o total de 90 para 93. Os três erros da proposta principal ocorreram com a passagem certa disponível. A perda caiu de 84 para 50, com 19 melhorias, uma regressão e 76 empates. A poupança por pergunta foi 0,354, com intervalo emparelhado por artigo de −0,010 a 0,729. Um teste detetou a inversão do sinal no primeiro cálculo. A correção aplicou a diferença entre a perda do controlo e a da proposta, sem alterar previsões nem critérios de aceitação. O intervalo inclui zero e a precisão ficou abaixo dos 98% exigidos.

Uma das 96 perguntas já tinha sido usada na prova de paragem antecipada. Ao excluí-la, o controlo acertou 56 de 61 escolhas e a proposta acertou 72 de 75 (96%). Os 20 registos do ensaio completo são diagnósticos conjuntos. A análise restrita não acrescenta medições de qualificação.

A preparação conjunta das listas demorou 3,34 s, incluindo os índices em ordem inversa. Os três servidores concluíram o ensaio em 189,06 s. A pesquisa por palavras consumiu 130 cargas e 264,36 s de análise acumulada (p95 de 4,40 s). A versão alargada consumiu 132 cargas e 269,55 s (p95 de 4,49 s). Cada lista partilhou os votos de uma execução adaptativa pelas dez regras, pelo que os custos medidos são por lista. A próxima comparação deve isolar o efeito da confirmação global com a lista fixa e medir o custo de executar apenas o especialista necessário.

## Limite de candidatos por documento

O [plano](article-cap-plan.json) manteve a mesma pergunta, a mesma autorização temporária para o artigo completo e a mesma política de execução nos três percursos. Cada um dos 48 artigos do SQuAD forneceu uma pergunta sem repetição de identificador ou texto normalizado nos lotes comparados. A análise determinística anterior já tinha percorrido todas as perguntas selecionadas. O motor recebeu o ficheiro sem título, linha correta ou resposta. O objetivo era encontrar uma passagem que contivesse pelo menos um excerto de resposta anotado completo. A leitura com vizinhas inclui três fragmentos. O contexto adicional não altera a decisão de primeira escolha.

A comparação principal mantém a regra de aceitação. O E5 tem de escolher o líder único de BM25 calculado sobre o documento inteiro. Uma variante envia ao codificador todos os trechos e outra envia até oito com pontuação positiva. Empates que cruzem o limite ficam inteiramente de fora.

| Percurso | Trechos enviados ao E5 | Acertos no primeiro | Acertos com vizinhas | Erros no primeiro | Recusas | Precisão no primeiro | Cobertura |
|---|---:|---:|---:|---:|---:|---:|---:|
| BM25 | 0 | 39 | 41 | 9 | 0 | 81,25% | 100% |
| Confirmação com todos | 2 639 | 32 | 33 | 2 | 14 | 94,12% | 70,83% |
| Confirmação com até oito | 383 | 33 | 34 | 2 | 13 | 94,29% | 72,92% |

A [execução](results/article-cap.json) com o limite recuperou uma sugestão certa que o E5 recusara quando viu todos os trechos. Os outros 47 resultados mantiveram-se. Dos nove erros do BM25, o E5 evitou sete por abstenção. Em contrapartida, seis das 39 escolhas corretas do BM25 ficaram sem sugestão na variante limitada. A perda a dez por erro e um por recusa é 90, 34 e 33, respetivamente. A diferença emparelhada de acertos entre as duas variantes do E5 foi de 2,08 pontos percentuais, com intervalo de 0 a 6,25. A precisão falhou o mínimo de 98%, mesmo contando as vizinhas.

| Percurso | Cargas | Tempo acumulado de análise | Mediana | p95 | Pico da árvore de processos de inferência |
|---|---:|---:|---:|---:|---:|
| BM25 | 0 | 0,76 s | 0,012 s | 0,023 s | Sem processo de inferência |
| E5 com todos | 48 | 249,96 s | 4,26 s | 11,83 s | 1 188 844 KiB |
| E5 com até oito | 48 | 116,09 s | 2,22 s | 3,52 s | 1 188 800 KiB |

A redução foi de 85,49% nos trechos codificados e 53,56% no tempo acumulado. O pico de memória manteve-se próximo do original. Estas medições locais incluem concorrência com o ensaio SciQ. As duas sessões concluíram os pedidos, verificações de paridade e testes de revogação em 377,58 s. O maior caso demorou 30,97 s. A CLI e `ask` PT e EN coincidiram com a execução estruturada da variante limitada em todas as perguntas. As 48 autorizações revogadas foram recusadas. Os três registos diretos são diagnósticos. As recusas ocultam as evidências intermédias e o registo só credita o rasto dos resultados aceites.

## Qual é a página visível neste momento?

O [consumidor de revisão](../examples/screen_review.py) compara o texto reconhecido na imagem com o índice das 35 páginas e pode consultar a transcrição. A pergunta exige localizar o que está **visível**. Uma menção oral durante uma demonstração de código não estabelece que o diapositivo está no ecrã. O [plano](screen-review-plan.json) e os [acessos](access-060.md#identificação-da-página-visível-numa-aula) documentam a única aula, o conhecimento prévio da sequência e a anotação visual pelo assistente. Prova complementar, sem promoção.

A [execução selada](results/screen.json) leu todas as páginas por PDFium, sem modelos. Em 87 imagens, 28 mostravam uma de 18 páginas distintas e 59 não mostravam diapositivo. A transcrição veio de 22 excertos já processados pelo MCP, sem recurso às legendas. Excluímos algarismos e palavras com menos de três letras da comparação. Cada linha conta a mesma população. Um falso positivo é uma página proposta quando não estava nenhuma no ecrã. A precisão inclui esses erros no denominador. Uma recusa certa não entra nos acertos de página.

| Método | Página certa | Página errada | Falso positivo | Recusa com página visível | Precisão das propostas |
|---|---:|---:|---:|---:|---:|
| OCR e BM25 | 28 | 0 | 4 | 0 | 87,50% |
| Fala e BM25 | 18 | 10 | 59 | 0 | 20,69% |
| Fusão por posições recíprocas | 19 | 5 | 59 | 4 | 22,89% |
| Margem lexical da imagem | 27 | 0 | 2 | 1 | 93,10% |
| Margem ou confirmação oral com apoio visual | 28 | 0 | 3 | 0 | 90,32% |
| Fusão com fala atrasada um intervalo | 20 | 7 | 59 | 1 | 23,26% |
| Confirmação seletiva com fala atrasada | 28 | 0 | 3 | 0 | 90,32% |

A confirmação recuperou a única página perdida pela margem e introduziu um falso positivo. A fala atrasada produziu as mesmas contagens na decisão seletiva. O resultado não demonstra benefício do alinhamento temporal. A margem só com imagem teve a melhor precisão observada. Nenhuma regra atingiu 98%.

As 35 leituras demoraram 2,78 s e as 87 análises de imagem 21,22 s, incluindo 43 erros `empty_result` sem registo do custo de memória ou dos carregamentos. A execução demorou 28,58 s, excluindo preparação e inferência anterior de fala. As 122 revogações impediram nova pré-visualização. Verificámos a CLI nos extremos dos dois conjuntos e o pedido em PT e EN na primeira e na última página.

## Confirmação em perguntas de ciências

Concluímos a [comparação pré-especificada](sciq-plan.json) nas 1 000 perguntas de validação do [SciQ](access-060.md#pesquisa-de-passagens-científicas). O [consumidor](../examples/index_review.py) procurou a passagem de apoio a cada pergunta em inglês, sem fornecer opções ou resposta correta. A tarefa é de recuperação de fontes. A lista comum de oito candidatas continha a referência em 871 dos 887 casos com texto de apoio. Os outros 16 contam na avaliação. Mantivemos separadas as 113 perguntas sem referência.

O [relatório selado](results/sciq.json) compara 19 variantes, incluindo combinações calculadas sobre os mesmos votos. Cada erro custa dez e uma omissão custa um. A cobertura divide as propostas por 887. A precisão divide os acertos pelas propostas.

| Método | Certas | Erradas | Omissões | Precisão | Cobertura | Custo |
|---|---:|---:|---:|---:|---:|---:|
| Índice BM25 completo | 829 | 57 | 1 | 93,57% | 99,89% | 571 |
| BM25 recalculado na lista | 789 | 97 | 1 | 89,05% | 99,89% | 971 |
| E5 | 800 | 87 | 0 | 90,19% | 100% | 870 |
| MiniLM | 730 | 157 | 0 | 82,30% | 100% | 1 570 |
| Votação adaptativa | 817 | 68 | 2 | 92,32% | 99,77% | 682 |
| E5 confirmado pelo índice completo | 779 | 26 | 82 | 96,77% | 90,76% | 342 |
| E5 confirmado pelo BM25 da lista | 747 | 15 | 125 | 98,03% | 85,91% | 275 |
| Omitir sempre | 0 | 0 | 887 | — | 0% | 887 |

**A hipótese principal falhou.** Com os mesmos votos do E5, a confirmação pelo índice completo aumentou a cobertura em 4,85 pontos percentuais, acrescentou 32 acertos líquidos e 11 erros. A poupança média por pergunta foi −0,076, com intervalo emparelhado por texto de apoio de −0,158 a 0,000. A vantagem observada no SQuAD com esta troca de confirmação não se transferiu.

**Quanto acrescenta o segundo modelo?** A votação adaptativa acertou em 12 perguntas que nenhum dos dois codificadores acertou isoladamente e perdeu quatro que ambos acertaram. Nos 125 casos com escalada e referência produziu 70 acertos, 53 erros e duas omissões. A confirmação local do E5 omitiu esses 125 casos. Entre as 762 propostas comuns houve 747 acertos e 15 erros. A diferença entre 682 e 275 unidades de custo explica por que é preferível pedir revisão humana nesses desacordos a este preço de erro. Com erro e omissão ao mesmo preço, o índice completo isolado custou 58 e a confirmação local 140.

**Limite dos 98%.** Nas 1 000 perguntas, a confirmação local propôs 785 passagens, das quais 23 sem referência. Conforme nenhuma ou todas essas 23 propostas estejam certas, a precisão global pode variar de 95,16% a 98,09%. Este intervalo descreve respostas sem referência. Não estima a incerteza de amostragem. O resultado de 98,03% na parte anotada é diagnóstico de uma regra conjunta. Não qualifica um perfil nem verifica o conteúdo científico.

A votação adaptativa fez 1 215 carregamentos, com p95 de 4,71 s e 2 638,76 s acumulados nas 1 000 análises. O braço com E5 e BM25 fez 1 000 carregamentos, com p95 de 3,25 s e 2 202,22 s acumulados. As confirmações local e global partilham esse braço. O tempo de parede foi 3 860,49 s com quatro processos, e o máximo observado por caso foi 67,32 s antes de imputar a preparação. As instruções PT e EN e a CLI reproduziram a resposta adaptativa e o número de carregamentos em todos os casos. Os [19 registos conjuntos](results/ledger.json) mantêm-se fora da promoção.

## Confirmação em perguntas duplicadas

O [ensaio de transferência](cqa-plan.json) executou o limite de apoio lexical de um diretamente no MCP em todas as 1 570 consultas de [CQADupStack English](access-060.md#perguntas-duplicadas-em-inglês). A lista de oito títulos veio de um índice BM25 de 40 221 títulos. As perguntas estavam fora desse índice. Cada proposta conta como certa se constar das 3 765 ligações positivas do conjunto de teste. Uma proposta sem ligação conta como erro na métrica. Isso não prova que as perguntas sejam diferentes. Esta adaptação mede a primeira escolha com recusa e não é uma classificação oficial do BEIR.

O [resultado](results/cqa.json) considera também as 1 083 consultas em que nenhum título anotado chegou à lista. Quando duas perguntas partilham um título positivo, o avaliador agrupa-as para a reamostragem. Nesta secção nenhum dos 3 765 identificadores positivos se repetiu. Os distratores podem ser partilhados. Um teste sintético identificou a [correção de sinal](cqa-correction.json) antes da abertura dos juízos. Não houve segunda inferência.

| Método | Certas | Erradas | Omissões | Precisão | Cobertura | Custo a 10 |
|---|---:|---:|---:|---:|---:|---:|
| Índice completo | 267 | 1 198 | 105 | 18,23% | 93,31% | 12 085 |
| BM25 na lista | 195 | 1 286 | 89 | 13,17% | 94,33% | 12 949 |
| Ordem do E5 | 298 | 1 269 | 3 | 19,02% | 99,81% | 12 693 |
| Ordem do MiniLM | 316 | 1 252 | 2 | 20,15% | 99,87% | 12 522 |
| Votação adaptativa | 299 | 1 249 | 22 | 19,32% | 98,60% | 12 512 |
| Confirmação local | 158 | 294 | 1 118 | 34,96% | 28,79% | 4 058 |
| Omitir sempre | 0 | 0 | 1 570 | — | 0% | 1 570 |

**A confirmação local falhou o requisito de precisão.** Entre as 487 consultas que tinham um título anotado na lista, acertou em 158 das 199 sugestões (79,40%). As restantes 253 sugestões erradas ocorreram nas listas sem título anotado. A votação adaptativa acertou em sete casos que os dois codificadores falharam individualmente e perdeu doze que ambos acertaram. As ordens individuais provêm dos votos dos controlos com um codificador. Os dois casos de correspondência literal mantiveram o desvio sem modelos em todas as variantes.

A [matriz de transições](results/cqa-marginal.json) mostra 955 erros evitados à custa de 141 acertos omitidos face à votação adaptativa. A poupança média por consulta foi 5,385, com intervalo emparelhado de 5,155 a 5,611 ao preço de dez omissões por erro. Mesmo assim, a confirmação local custou mais 2 488 unidades do que a abstenção constante. Não ativar decisões automáticas de duplicação com esta combinação.

O MCP executou 1 479 carregamentos na confirmação e 2 686 na votação adaptativa. Os tempos acumulados foram 2 952,38 s e 5 387,93 s, com p95 de 2,91 s e 5,37 s, respetivamente. A confirmação recusou 89 vezes por falta de líder lexical, 1 027 por falta de confirmação da escolha do E5 e duas por empate do E5. As 452 respostas e as 1 118 recusas coincidiram nos pedidos estruturados, na CLI e em `ask` PT e EN. As recusas não incluíram resultados ou evidências de resposta. A coleta em seis processos demorou 4 010,57 s após 27,26 s de preparação. O máximo por caso antes da preparação foi 42,91 s. As onze medições são conjuntas porque o consumidor fez a seleção inicial.

### Onde se perderam os candidatos

O [diagnóstico do índice](results/cqa-fields.json) usou a mesma secção de inglês já observada. O [novo exemplo de pesquisa em campos separados](../examples/field_search.py) reproduziu por identidade dos pedidos as 1 570 listas de oito títulos originais. A cada pergunta, título e corpo recebem o mesmo peso máximo. A expansão acrescenta pares de palavras e fragmentos de quatro caracteres. A tabela conta consultas com pelo menos um duplicado anotado até à posição indicada. O primeiro lugar admite desempate pela identidade do documento. A prova de decisão anterior abstinha-se nos empates.

| Campos | Até 1 | Até 8 | Até 16 | Ganhos / perdas a 8 face ao título | Construção e pesquisa em segundos |
|---|---:|---:|---:|---:|---:|
| Título | 276 | 487 | 573 | 0 / 0 | 58,37 |
| Título expandido | 267 | 499 | 584 | 46 / 34 | 60,80 |
| Corpo | 454 | 675 | 744 | 328 / 140 | 124,53 |
| Título e corpo | 384 | 719 | 812 | 270 / 38 | 187,14 |
| Título expandido e corpo | 384 | 728 | 820 | 278 / 37 | 280,10 |

A passagem de 31,02% para 45,80% de listas com uma fonte relevante é uma melhoria aparente da primeira etapa. O [controlo das pistas no texto](results/cqa-overlap.json) encontrou uma indicação de duplicação em pelo menos uma fonte relevante em 290 das 719 listas e a sequência completa de palavras da pergunta em 234. As contagens podem sobrepor-se. Em 245 listas todos os resultados relevantes tinham algum dos marcadores procurados. Mesmo que o índice só veja títulos, alguns textos associados também contêm pistas. Não se pode atribuir a diferença à compreensão semântica.

**Sensibilidade às pistas.** O [novo diagnóstico](results/cqa-masked.json) conservou todos os títulos. Sem recorrer às consultas ou aos rótulos, retirou 1 321 corpos com vocabulário de duplicação ou ligações a perguntas. Entre os oito primeiros, passaram a existir 500 listas com uma fonte anotada, com 124 ganhos e 111 perdas face ao título. A diferença foi de +0,83 pontos percentuais, com intervalo emparelhado de −1,02 a +2,68. A dezasseis candidatos foram 589 contra 573. A construção e pesquisa a oito e dezasseis em conjunto demorou 192,84 s. A execução com títulos apenas demorou 58,37 s noutra janela de carga.

Quando também se retiraram corpos com a sequência de palavras de qualquer consulta, houve 1 803 exclusões, 481 listas com fonte anotada a oito e 568 a dezasseis. Este segundo controlo conhece as consultas e não é uma estratégia de produção. Excluir o corpo inteiro elimina igualmente conteúdo legítimo. As verificações não isolam o efeito causal de cada pista. O ganho inicial de 232 listas não resistiu aos controlos. Não ativar a pesquisa por corpo por defeito. A investigação seguinte deve procurar duplicados por semelhança dos títulos antes de formar a lista curta e medir numa origem diferente quanto se ganha sem mostrar pistas da anotação.

## Pesquisa semântica antes da lista curta

A [prova suplementar em Android](access-060.md#recuperação-semântica-de-títulos) avalia as 699 consultas sobre 22 998 títulos do CQADupStack. O leitor excluiu os corpos das perguntas. Os 1 696 pares positivos só foram lidos após fechar todas as listas. Usámos o [plano de construção](title-vectors-plan.json) e o [plano de ordenação](title-rank-plan.json). Esta comunidade é nova na experiência, mas pertence à mesma coleção English/Android. As referências positivas podem ser incompletas.

A unidade é uma pergunta com pelo menos um duplicado anotado nas primeiras *k* sugestões. Cada pergunta só conta uma vez. Uma lista com uma referência na oitava posição pode conter sete sugestões inúteis antes dela. **Esta medida não corresponde à precisão de decisões aceites.** A recuperação combina a execução de `embed` no MCP com um índice privado do consumidor. BM25 é a referência determinística. A fusão usa as posições dos 16 primeiros candidatos de cada método, atribuindo 1/(60 + posição) por voto.

| Método | Primeiro | Até 8 | Taxa até 8 | Até 16 |
|---|---:|---:|---:|---:|
| BM25 | 120 | 241 | 34,48% | 287 |
| E5 | 165 | 327 | 46,78% | 369 |
| MiniLM | 154 | 341 | 48,78% | 381 |
| BM25 e E5 | 148 | 319 | 45,64% | 372 |
| BM25 e MiniLM | 150 | 338 | 48,35% | 398 |
| E5 e MiniLM | 177 | 344 | 49,21% | 414 |
| Os três | 155 | 347 | 49,64% | 401 |

**Comparação principal.** Os [resultados](results/title-index.json) mostram um ganho da equipa de três sobre BM25 de 15,16 pontos percentuais, com intervalo descritivo de 95% de 12,16 a 18,17. Face ao E5, o ganho foi de 2,86 pontos, de 0,43 a 5,15. Face ao MiniLM recuperou 42 casos e perdeu 36, com saldo de 0,86 pontos e intervalo de −1,43 a 3,43. O critério fixado exigia um limite inferior positivo face a cada método individual. Não foi cumprido. Os intervalos usam 2 000 reamostragens emparelhadas de componentes ligados por referências comuns, aqui 699 componentes. Não há correção por comparações múltiplas.

O orçamento partilhado permitiu 3 600 s para as duas matrizes com verificação e 1 200 s para a pesquisa completa. Com sete processos isolados de um thread de inferência e 3 500 MiB por pedido, a construção demorou 1 024,60 s e a pesquisa 24,91 s. Atribuir o tempo integral a cada caso dá 1 049,52 s. A média amortizada é 1,50 s por pergunta, incluindo preparação. Os sete primeiros pedidos `analyze` tiveram mediana de 2,76 s e os restantes 2 957 mediana de 2,26 s e p95 de 2,89 s por lote. O máximo de memória medido por pedido foi 1 188 892 KiB. A comparação de tempo é descritiva, com outras verificações da estação em simultâneo. Cada modelo exigiu 1 438 chamadas para os títulos e 44 para as consultas. Nos oito lotes de fronteira, a CLI e os pedidos PT e EN coincidiram com `analyze`, somando mais 24 execuções de controlo. Não se mediu paridade em todos os lotes.

### Efeito de reservar lugares por especialista

Em 417 perguntas pelo menos um método individual encontrou um duplicado até à oitava posição. A equipa de três perdeu 74 desses casos e recuperou quatro que nenhum método tinha nas primeiras oito posições. Entre os 74 perdidos, 50 passaram para as posições 9 a 16 e 24 saíram da lista de 16. Em 71, nenhum título relevante perdido da lista curta tinha votos de dois métodos nas primeiras 16 posições. Cada especialista contribuiu com casos exclusivos a oito, 19 para BM25, 29 para E5 e 52 para MiniLM.

O [diagnóstico posterior](results/title-losses.json) manteve os oito lugares, reservou os dois primeiros de cada método e preencheu os restantes pela fusão original, sem repetir candidatos. O [exemplo de reserva](../examples/reserved_search.py) recuperou 13 casos e perdeu nove, chegando a 351/699. O intervalo para o ganho foi de −0,72 a 1,86 pontos percentuais. A regra foi definida depois de observar as contagens iniciais e continua exploratória. Os mesmos vetores e as mesmas listas serviram de base. Não houve inferência adicional nem alteração dos perfis.

## Pedidos de apoio com exemplos locais

No [BANKING77 da PolyAI](access-060.md#pedidos-de-apoio-com-e-sem-categoria-disponível) cada pedido em inglês tem uma de 77 categorias. Trata-se de uma prova de triagem por exemplos, com 10 003 pedidos de referência e 3 080 de teste. A prova de duplicados usava outra coleção e outra noção de relevância. Aqui basta que o exemplo seja da mesma categoria. Os resultados medem o consumidor com o MCP. Não treinámos nenhum modelo nem alterámos o encaminhamento do servidor.

### Encontrar uma categoria entre oito exemplos

Os [resultados](results/banking.json) mostram um exemplo da categoria certa em 2 961 consultas com BM25, 2 992 com E5, 2 998 com MiniLM, 3 021 com a fusão dos três e 3 026 com a reserva de duas posições por método. A reserva chegou a **98,25% das listas**. Esta taxa inclui listas onde apenas um exemplo corresponde à categoria correta. Um consumidor que use só o primeiro resultado da fusão dos três acerta em 2 810 casos.

| Comparação da reserva a oito | Recuperou | Perdeu | Diferença em pontos percentuais | Intervalo de 95% |
|---|---:|---:|---:|---:|
| Face a BM25 | 80 | 15 | +2,11 | +1,46 a +2,86 |
| Face ao E5 | 44 | 10 | +1,10 | +0,49 a +1,79 |
| Face ao MiniLM | 39 | 11 | +0,91 | +0,49 a +1,36 |
| Face à fusão dos três | 8 | 3 | +0,16 | −0,03 a +0,39 |

A comparação usa 2 000 reamostragens emparelhadas por categoria. O [critério fixado](banking-plan.json) exigia um limite inferior positivo nas quatro comparações, também na vista sem sobreposições. A reserva falhou esse critério face à fusão. Sem os sete pedidos partilhados com o catálogo, ficaram 3 019 acertos em 3 073, com as mesmas recuperações e perdas.

### Propor uma categoria ou pedir revisão

A maioria exige pelo menos cinco votos em oito exemplos distintos. A unanimidade exige os oito votos. A cascata lê BM25, E5 e MiniLM por esta ordem. Para quando uma lista é unânime, a menos que haja conflito com uma maioria anterior. O consenso exige que os três métodos tenham a mesma maioria. As propostas ficam no consumidor para revisão.

| Regra com o catálogo completo | Certas | Erradas | Sem proposta | Precisão | Cobertura |
|---|---:|---:|---:|---:|---:|
| BM25 unânime | 886 | 3 | 2 191 | 99,66% | 28,86% |
| E5 unânime | 1 766 | 18 | 1 296 | 98,99% | 57,92% |
| MiniLM unânime | 1 924 | 20 | 1 136 | 98,97% | 63,12% |
| Fusão dos três com maioria | 2 665 | 109 | 306 | 96,07% | 90,06% |
| Fusão dos três unânime | 1 818 | 13 | 1 249 | 99,29% | 59,45% |
| Reserva unânime | 1 514 | 8 | 1 558 | 99,47% | 49,42% |
| Consenso | 1 794 | 20 | 1 266 | 98,90% | 58,90% |
| Cascata | 2 165 | 28 | 887 | **98,72%** | **71,20%** |

A cascata teve 114 conflitos e 773 recusas por falta de acordo. A precisão nas propostas teve intervalo descritivo de 98,07% a 99,27%. Sem as sobreposições com o treino, acertou em 2 158 das 2 186 propostas, com 71,14% de cobertura.

O [balanço emparelhado pela CLI](results/banking-marginal.json) mostra que a cascata acrescentou 271 acertos e nove erros onde o MiniLM unânime se absteve. Também omitiu 30 acertos e um erro do MiniLM. Com custo dez por erro e um por omissão, a perda desceu de 1 336 para 1 167, uma poupança de 169 unidades. O intervalo descritivo da poupança média por pedido foi de 0,029 a 0,077. A partir de 249/8, ou 31,125 omissões por erro, a vantagem inverte-se. A custo 50, o MiniLM unânime perdeu 2 136 e a cascata 2 287. Estes custos medem o efeito das propostas, sem incluir o tempo de cálculo.

### Quando uma categoria não existe no catálogo

A [retirada de 15 categorias](banking-missing-plan.json) deixou 8 041 exemplos e manteve todos os pedidos de teste. Os [resultados](results/banking-missing.json) separam os 2 480 pedidos suportados dos 600 sem categoria possível. A precisão global considera errada qualquer proposta para estes últimos.

| Proposta | Acertos / aceites nos suportados | Propostas erradas nos 600 sem categoria | Precisão global | Cobertura global |
|---|---:|---:|---:|---:|
| BM25 unânime | 783/786 | 6 | 98,86% | 25,71% |
| E5 unânime | 1 508/1 521 | 50 | 95,99% | 51,01% |
| MiniLM unânime | 1 646/1 661 | 107 | 93,10% | 57,40% |
| BM25 e MiniLM unânimes após fusão | 1 215/1 219 | 11 | 98,78% | 39,94% |
| Reserva unânime | 1 327/1 334 | 15 | **98,37%** | **43,80%** |
| Consenso | 1 587/1 604 | 26 | 97,36% | 52,92% |
| Cascata | 1 837/1 857 | 121 | **92,87%** | **64,22%** |

A [análise posterior de sensibilidade](results/banking-sensitivity.json) mantém fixas as taxas observadas nos dois grupos e varia apenas a sua proporção. Com 5% de pedidos sem categoria, a estimativa para a cascata é 97,54%. A reserva unânime dá 99,23%. Os pontos estimados de passagem pelos 98% são 3,38% e 24,47% de pedidos sem categoria, respetivamente. São cenários condicionais às categorias retiradas. Não são limites operacionais. Esta análise reutiliza os mesmos casos e não constitui confirmação independente.

**Custo da prova.** Os 1 638 lotes de até 16 textos passaram por `preview` e `analyze`. As 24 chamadas adicionais de CLI e `ask` PT/EN coincidiram nos oito lotes de fronteira. O primeiro lote de cada um dos sete processos teve mediana de 2,37 s. Os outros 1 631 tiveram mediana de 2,24 s e p95 de 3,29 s. A construção demorou 602,15 s. Pesquisa e votação completas demoraram 36,71 s. Reordenar e votar no catálogo reduzido demorou 25,72 s, sem novas chamadas aos modelos. A cascata consultaria uma lista em 889 pedidos, duas em 1 028 e três em 1 163. A prova executou todos os métodos e cobrou a construção integral a cada caso. Os números de listas são uma simulação de paragem e não permitem atribuir à cascata uma poupança de tempo medida.

A reserva unânime merece uma nova comparação com pesquisa por palavras e com duplas numa origem em que existam naturalmente pedidos sem categoria. A cascata só ultrapassou os 98% neste ensaio quando todas as categorias estavam representadas ou quando se analisaram apenas pedidos suportados. Nenhuma regra passou a perfil automático.

## Contexto do documento na lista de páginas de D03

A [análise complementar](context-pages-plan.json) reutilizou as 6 232 leituras com texto e todas as 1 091 perguntas. O [consumidor](../examples/source_search.py) pontua separadamente a página e o documento completo com BM25. Normaliza as duas pontuações pelo máximo de cada lista antes de somar. Uma página tem de conter pelo menos um termo da pergunta. A pesquisa desconhece o documento de referência. Os 57 casos de leitura sem conteúdo e as referências inválidas continuam a limitar o que é possível encontrar.

| Lista de até 16 páginas | Referências presentes em 1 586 | Alguma página certa em 845 perguntas | Todas as páginas certas | Fração média recuperada por pergunta |
|---|---:|---:|---:|---:|
| BM25 original | 686 | 509 | 420 | 54,49% |
| Mesmo índice local sem contexto | 686 | 509 | 420 | 54,49% |
| Com contexto do documento | 731 | 522 | 452 | 57,39% |

O [resultado](results/context-pages.json) conserva 662 referências, recupera 69 e perde 24. Em 59 perguntas a fração recuperada aumentou, em 21 diminuiu e em 765 manteve-se. O ganho médio foi de 2,89 pontos percentuais, com intervalo descritivo de 95% de 1,33 a 4,36 pontos em 2 000 reamostragens dos 133 documentos. As duas linhas de controlo usam o mesmo material e não são repetições independentes.

A indexação e a pesquisa local das duas variantes demoraram 35,00 s, dos quais 3,91 s de preparação, com pico de 260 436 KiB. Ao custo prévio de leitura amortizado de 4,01 s por pergunta acrescem 0,032 s de pesquisa amortizada. Não houve novas chamadas a modelos. Todas as variantes produziram listas nas 246 perguntas sem resposta. A prova mede a disponibilidade de páginas para revisão. Falta repetir noutra origem e avaliar o reordenador e a recusa antes de recomendar qualquer alteração automática.

## Pedidos fora do catálogo em CLINC OOS+

A [nova origem](access-060.md#pedidos-fora-do-catálogo-em-clinc-oos) contém 4 500 pedidos de teste em 150 categorias e outros 1 000 que o sistema deveria recusar. No [ensaio principal](clinc-plan.json) o consumidor dispõe de 15 000 exemplos das categorias suportadas. Na variante Plus acrescenta 250 exemplos identificados como fora do catálogo. Nenhuma etiqueta foi fornecida aos modelos. As 19 regras de votação e o custo por erro foram fixados antes da avaliação. Um voto final de categoria externa corresponde a uma abstenção.

**O que foi previsto e observado.** Um [exemplo de seleção por custo](../examples/review_choice.py) usou apenas os resultados bancários com 15 categorias ausentes e a dimensão prevista dos dois grupos. O [plano suplementar](clinc-transfer-plan.json) fixou a escolha antes da consulta das respostas do CLINC. Quando um erro custa dez omissões, a regra para um catálogo fechado escolhe a cascata. Com 1 000 pedidos fora do catálogo, a escolha passa para a reserva unânime, que reserva dois lugares por método na lista de oito exemplos e só propõe uma categoria se os oito exemplos distintos concordarem. Com os métodos individuais, a escolha antecipada é BM25 unânime.

| Método no catálogo principal | Acertos / propostas | Propostas erradas fora do catálogo | Precisão global | Cobertura global | Perda a 10 |
|---|---:|---:|---:|---:|---:|
| BM25 unânime | 2 007 / 2 053 | 29 | 97,76% | 37,33% | 2 936 |
| E5 unânime | 2 649 / 2 748 | 72 | 96,40% | 49,96% | 2 814 |
| MiniLM unânime | 2 868 / 3 024 | 113 | 94,84% | 54,98% | 3 149 |
| BM25 e E5 unânimes após fusão | 2 376 / 2 406 | 17 | 98,75% | 43,75% | 2 411 |
| BM25 e MiniLM unânimes após fusão | 2 375 / 2 416 | 24 | 98,30% | 43,93% | 2 518 |
| Fusão dos três, unânime | 2 784 / 2 853 | 49 | 97,58% | 51,87% | 2 386 |
| Consenso das três maiorias | 2 968 / 3 035 | 37 | 97,79% | 55,18% | 2 172 |
| Cascata | 3 327 / 3 524 | 149 | 94,41% | 64,07% | 3 095 |
| Reserva unânime | **2 434 / 2 474** | **26** | **98,38%** | **44,98%** | **2 452** |
| Reter todas | 0 / 0 | 0 | Indefinida | 0% | 4 500 |

A [transferência da escolha](results/clinc-transfer.json) reduziu a perda em 484 unidades face ao individual escolhido e 643 face à cascata. A reserva deu mais 427 propostas certas e menos seis erradas do que BM25. Em comparação com a cascata, retirou 157 erros e também deixou de obter 893 acertos em termos líquidos. Cada erro custa dez e cada pedido suportado omitido custa um. Uma recusa correta fora do catálogo custa zero. São custos de decisão. Todos os métodos partilharam a mesma execução completa.

O [resultado principal](results/clinc.json) ficou inconclusivo segundo a regra prévia. Exigíamos pelo menos um individual com precisão de 98% e um limite inferior positivo para a redução da perda contra cada individual elegível. Nenhum individual atingiu o limiar. A vantagem por pedido sobre BM25 foi de 0,088, com intervalo de 95% de 0,059 a 0,126. Os intervalos contra E5 e MiniLM incluem zero. As 2 000 reamostragens usam uma unidade por categoria, incluindo uma só unidade para todos os pedidos externos. Alterar a presença desse grupo altera muito os resultados. A dupla BM25 com E5 apresentou a menor perda entre as regras acima dos 98% no teste, mas essa observação é posterior à escolha. A perda do consenso foi ainda menor com precisão abaixo do requisito.

Com os 250 exemplos externos a reserva passou a 2 426 acertos em 2 461 propostas, 98,58% de precisão e 44,75% de cobertura. Evitou cinco propostas indevidas fora do catálogo e perdeu oito acertos líquidos, com perda total de 2 410. A redução média da perda por pedido teve intervalo de −0,0031 a 0,0196. Na cascata as propostas indevidas caíram de 149 para 118 e a precisão passou a 95,26%. BM25 ficou em 97,9922%, abaixo do limiar antes de arredondar. Retirar os dois textos comuns ao treino e teste deixou 4 498 pedidos suportados e preservou a conclusão. Os dois catálogos partilham as perguntas e não constituem duas origens independentes.

O resultado depende do preço escolhido. Na variante principal, a perda da reserva foi 2 092 com preço um e 4 052 com preço 50. A escolha antecipada para o preço 50 foi a dupla BM25 com MiniLM, que registou 4 158. Na pesquisa inicial, a reserva encontrou pelo menos um exemplo certo em 4 446 dos 4 500 pedidos suportados, muito acima dos 2 434 acertos propostos. Encontrar um exemplo na lista não garante saber qual aceitar.

**Execução.** Os 2 596 lotes passaram por pré-visualização e análise MCP. Houve 24 chamadas adicionais de paridade nos oito lotes de fronteira. Os sete lotes iniciais tiveram mediana de 2,50 s e os restantes 2 589 tiveram mediana de 2,25 s e p95 de 3,11 s. O pico medido por processo foi de 1 188 944 KiB. A construção demorou 921,22 s e a pesquisa com votação nos dois catálogos 119,14 s, dentro dos limites de 3 600 e 1 200 s. O custo de parede amortizado foi 0,189 s por pedido para a execução conjunta. Não se pode inferir daí a latência de uma consulta individual a frio.

A [verificação pelo pacote instalado](results/open-set.json) confronta os 19 pares bancários e os 38 pares CLINC com os avaliadores de origem. São propostas para revisão humana e o diagnóstico não concede aprovação automática.

## Pedidos falados com categorias ausentes

No [MInDS-14](access-060.md#pedidos-falados-em-português-e-inglês), o MCP recebeu as transcrições fornecidas pelos autores. A [divisão prévia](minds-vectors-plan.json) separa 604 pedidos em português de Portugal e 563 em inglês dos EUA. A publicação disponibiliza uma única partição. Em cada idioma fizemos cinco rotações fixas. Cada pedido entra uma vez em teste. Os exemplos de apoio pertencem às outras quatro partes. A mesma frase normalizada, mesmo com diferenças de espaços e maiúsculas, permanece na mesma parte. Há 587 frases distintas em português e 541 em inglês. Não há garantia de separação por falante. As etiquetas que servem de referência numa rotação podem servir de apoio noutra.

A versão com lacunas exclui dos exemplos as três categorias fixadas por hash entre as 14 disponíveis. Ficaram 167 pedidos sem categoria em português e 122 em inglês. Os [resultados](results/minds.json) medem a categoria proposta pelo consumidor sobre as listas do motor. Um erro vale dez omissões. Reter um pedido fora do catálogo custa zero. As listas usam os mesmos vetores e os mesmos limites de pesquisa nos dois catálogos.

| Idioma e regra com lacunas | Acertos / propostas | Erros fora do catálogo | Precisão | Cobertura | Perda |
|---|---:|---:|---:|---:|---:|
| PT · BM25 unânime | 174 / 181 | 6 | 96,13% | 29,97% | 332 |
| PT · E5 unânime | 202 / 207 | 4 | 97,58% | 34,27% | 284 |
| PT · MiniLM unânime | 232 / 249 | 15 | 93,17% | 41,23% | 373 |
| PT · Cascata | 298 / 322 | 22 | 92,55% | 53,31% | 377 |
| PT · Reserva unânime | 241 / 248 | 6 | 97,18% | 41,06% | 265 |
| PT · BM25 e E5 unânimes após fusão | **212 / 215** | **2** | **98,60%** | **35,60%** | **254** |
| EN · BM25 unânime | 109 / 110 | 1 | 99,09% | 19,54% | 342 |
| EN · E5 unânime | **285 / 285** | **0** | **100%** | **50,62%** | **156** |
| EN · MiniLM unânime | 232 / 237 | 5 | 97,89% | 42,10% | 259 |
| EN · Cascata | 321 / 325 | 4 | 98,77% | 57,73% | 160 |
| EN · Reserva unânime | 213 / 213 | 0 | 100% | 37,83% | 228 |
| EN · BM25 e E5 unânimes após fusão | 199 / 200 | 1 | 99,50% | 35,52% | 252 |

A [hipótese principal](minds-plan.json) falhou. A reserva unânime perdeu 11 unidades face à dupla em português. O intervalo descritivo de 95% da poupança por pedido foi de −0,140 a 0,075. Em inglês ganhou 24 unidades face à dupla, com intervalo de 0,009 a 0,084 por pedido, mas perdeu 72 unidades face a E5. Cada intervalo usa 2 000 reamostragens de 14 categorias. O catálogo completo muda o resultado. A cascata acertou 442 das 444 propostas em português e 407 das 407 propostas em inglês, com coberturas de 73,51% e 72,29%.

**Custo da pesquisa.** Os 292 lotes de vetores passaram por pré-visualização e análise. Os oito lotes de fronteira tiveram 24 conferências adicionais. O primeiro lote de cada um dos sete processos teve mediana de 2,44 s. Nos outros 285 lotes a mediana foi 2,08 s e o p95 foi 2,43 s. A construção demorou 106,59 s e a pesquisa com votação 6,90 s, cerca de 0,097 s amortizados por pedido. Os modelos não receberam as etiquetas. A etapa de classificação não mede a transcrição de áudio.

**Conferência da integração.** Reproduzimos as listas da dupla e da reserva pela operação `rerank` nos dois catálogos. A [primeira instalação](results/minds-replay.json) e a [repetição após separar a apresentação](results/minds-repeat.json) produziram o mesmo hash sobre 4 668 pares de pedido e resultado. Por instalação houve 4 668 pré-visualizações, 4 668 análises e 120 controlos adicionais de português, inglês e CLI. Nas duas execuções, a fusão usou um passo por análise e zero modelos adicionais. Os tempos totais foram 27,10 s e 24,30 s. Esta repetição verifica a integração com as listas fornecidas. Não acrescenta uma população de teste.

**Comparação posterior das três origens.** Entre as 19 regras, só a unanimidade após fusão de BM25 e E5 [atingiu 98% nas quatro populações com lacunas](results/open-transfer.json). Obteve 98,72% em BANKING77, 98,75% em CLINC e os valores acima no MInDS. A cobertura variou entre 35,52% e 43,75%. Contra E5, a dupla poupou 124 unidades em BANKING77, 403 em CLINC e 30 em MInDS português. Perdeu 96 em MInDS inglês. Os dois idiomas do MInDS pertencem à mesma origem. Os ensaios são diagnósticos de consumidores com orçamentos partilhados e versões distintas do motor. O resultado orienta a próxima comparação independente e não promove uma configuração.

## Pedidos reais em três serviços

A [prova suplementar HINT3 v2](access-060.md#pedidos-reais-em-três-serviços) testou a única dupla que tinha ultrapassado 98% nas quatro populações anteriores. O [plano principal](hint-vectors-plan.json) exigiu, em cada serviço, precisão de pelo menos 98% nas propostas, cobertura de pelo menos 30% de todos os pedidos e redução de perda face a ambos os métodos individuais com limite inferior de 95% positivo. Cada erro custa dez omissões. Exigimos o mesmo resultado depois de excluir perguntas idênticas a exemplos locais. Os 30% são uma escolha para esta investigação.

Os 1 398 exemplos de referência alimentaram índices separados por serviço. Cada pedido passou por dois percursos independentes, um com E5 e outro com E5 e BM25. O MCP fundiu as listas de 16 posições e devolveu oito exemplos. O consumidor exigiu oito textos distintos e unânimes. O [avaliador fixado antes da pesquisa](hint-plan.json) só consultou as etiquetas de teste para pontuar as propostas guardadas. Considerou fora do catálogo qualquer etiqueta ausente do índice do serviço. Não houve diferenças imputáveis apenas à capitalização das etiquetas.

| Serviço | Suportados / total | Categoria nos oito com BM25 / E5 / dupla | Acertos / propostas da dupla | Precisão | Cobertura | Perda BM25 / E5 / dupla / omitir tudo |
|---|---:|---:|---:|---:|---:|---:|
| Curekart | 459 / 991 | 429 / 437 / 443 | 53 / 58 | 91,38% | 5,85% | 447 / 461 / 456 / 459 |
| Powerplay11 | 309 / 983 | 247 / 262 / 263 | 21 / 36 | 58,33% | 3,66% | 382 / 463 / 432 / 309 |
| Sofmattress | 253 / 397 | 214 / 233 / 236 | 12 / 12 | 100% | 3,02% | 249 / 278 / 241 / 253 |

**Nenhum serviço passou.** Nos [resultados](results/hint.json), a dupla fez cinco propostas fora do catálogo em Curekart e nove em Powerplay11. Também errou seis categorias suportadas de Powerplay11. A eliminação das oito coincidências de texto em Curekart deixou 47 acertos em 52 propostas e 983 pedidos. Nos outros serviços não houve coincidências. Os intervalos de poupança face ao E5 incluíram zero nos três serviços.

Na [análise posterior de recuperação](results/hint-hits.json), a dupla recuperou 30 listas que o E5 tinha falhado e perdeu 20 que já tinham a categoria correta. Os intervalos descritivos de 95% das diferenças em pontos percentuais, com 2 000 reamostragens por categoria, foram de −2,46 a +4,29 em Curekart, de −2,50 a +2,40 em Powerplay11 e de −3,21 a +6,74 em Sofmattress. A soma de 942 listas em 1 021 pedidos suportados mede a presença de um exemplo correto. O utilizador teria de o identificar entre os oito.

**Categorias raras.** Em Curekart, oito de 28 categorias tinham menos de oito exemplos. Em Powerplay11 eram 29 de 57. O [ensaio secundário](../examples/sparse_vote.py) exigiu que cada método concordasse nos primeiros três a oito exemplos, conforme a disponibilidade da categoria. Recuperou dois dos oito pedidos de categorias raras em Curekart e um dos 93 em Powerplay11. Considerando todas as categorias, acertou 20 de 20 propostas, oito de 16 e três de três, respetivamente. A concordância também pode reproduzir o mesmo erro.

**Tempo e paridade.** O E5 devolveu a mesma ordenação nos 2 371 pedidos das duas construções. Por percurso houve 238 lotes com pré-visualização e análise e 36 verificações adicionais. A equipa acrescentou 2 371 fusões com pré-visualização e análise e 18 controlos PT, EN e CLI. Cada fusão executou um passo sem carregar modelos nem gerar texto. A construção com cinco processos demorou 117,72 s no percurso individual e 111,74 s no conjunto. A pesquisa, votação e controlos demoraram 0,53 s e 18,91 s. Os dois percursos ficaram dentro dos 2 400 s disponíveis a cada um. A ordem foi fixa e o tempo inclui verificações. Não isolámos a latência de produção. BM25 usou a lista calculada pelo percurso conjunto.

A prova conta como uma origem suplementar de diagnóstico. Os custos medidos por lote de vetores não permitem atribuir uma latência completa a cada grupo de pedidos. Os 48 registos agregados distinguem os dois grupos para oito regras em cada serviço. A vista sem coincidências não duplica o número de registos.

### Latência de um pedido com o índice preparado

Repetimos os 397 pedidos de Sofmattress, o serviço menor, um de cada vez em cada uma de cinco sessões concorrentes com armazenamentos separados. O [novo pacote](results/delivery-hint.json) calculou uma representação E5 por pedido. Os dois percursos partilharam o cálculo e a pesquisa inicial. Cronometrámos os dois finais separadamente e atribuímos o tempo comum integral a cada alternativa. A classificação por grupo ocorreu após selar todos os resultados. As ordenações e propostas coincidiram com a execução por lotes nos 397 pedidos.

| Grupo | Pedidos | E5 p50 / p95 | E5 e BM25 p50 / p95 |
|---|---:|---:|---:|
| Com categoria | 253 | 1 581 / 1 824 ms | 1 594 / 1 835 ms |
| Fora do catálogo | 144 | 1 575 / 1 807 ms | 1 585 / 1 816 ms |

A [medição individual](results/hint-cost.json) inclui transporte, pré-visualização, análise, pesquisa, verificação do resultado e votação. Exclui arranque das sessões, construção do índice e espera numa fila externa. Os percentis incluem as primeiras consultas. A etapa adicional com BM25, fusão e controlos teve mediana de 10,31 ms e p95 de 12,85 ms. O voto individual demorou 0,04 ms na mediana. A execução durou 130,28 s de relógio. A soma de tempos individuais inclui trabalho concorrente.

A árvore de processos de vetorização atingiu 1 188 668 KiB. A fusão é interna ao servidor. O zero na métrica de processo auxiliar não significa ausência de consumo. O maior pico acumulado observado nos servidores foi de 62 128 KiB e nos consumidores de 70 656 KiB. Os picos não são simultâneos. O [registo de acesso](access-060.md#medição-de-latência-por-pedido) documenta a correção da medição inicial.

Conferimos as seis escolhas da CLI contra os quatro registos de tempo desta análise. Com um erro a custar dez omissões e uma cobertura mínima de 1%, o limite de p95 de um segundo excluiu ambas as opções. A três e a 60 segundos, o comparador indicou a dupla para revisão humana. Com os 30% do plano principal, não indicou nenhuma opção em qualquer dos três orçamentos. O cenário de 1% é um diagnóstico posterior. O critério principal permanece inalterado.

## Fusão de listas durante inferência de outro consumidor

O [plano HINT3](fusion-contention-plan.json) comparou o acesso partilhado habitual com a possibilidade de executar a fusão numa via separada. Cada passagem usou dois servidores MCP, um armazenamento comum e permissões diferentes. O primeiro só pôde vetorizar entre as duas operações em estudo. O segundo só pôde fundir as listas privadas. Cada servidor recusou a ação proibida antes da medição e sem cobrar passos. O ensaio verificou marcadores nas respostas do outro consumidor e nos registos de erro dos servidores.

A entrada de cada passagem foi a mesma sequência de 2 371 pedidos reais de fusão do HINT3. As posições dos candidatos já estavam calculadas. O segundo trabalho consistiu em oito lotes sintéticos de oito textos no E5. Cada bloco de até 300 listas arrancou depois de o controlador observar o processo auxiliar do E5. Antes da medição houve um aquecimento por consumidor. A fila ordenada permitiu até 15 s de espera por pedido. O limite foi de 180 s por passagem. O tempo de parede inclui a conclusão de ambos os trabalhos.

| Ordem e configuração | Tempo total | p50 das fusões | p95 das fusões | p95 da primeira fusão de cada bloco | p95 dos lotes E5 |
|---|---:|---:|---:|---:|---:|
| 1 · Partilhada | 26,96 s | 2,79 ms | 5,48 ms | 2 901,06 ms | 2,92 s |
| 2 · Separada | 18,87 s | 3,44 ms | 4,97 ms | 5,57 ms | 2,61 s |
| 3 · Separada | 19,02 s | 3,38 ms | 4,97 ms | 5,66 ms | 2,60 s |
| 4 · Partilhada | 38,95 s | 3,68 ms | 14,76 ms | 5 029,07 ms | 5,06 s |

O [recibo](results/fusion-contention.json) mostra menos 8,09 s no primeiro par e menos 19,93 s no segundo, ou 30,02% e 51,17%. As 9 484 fusões cronometradas coincidiram com as ordenações guardadas e mantiveram todas as contribuições verificadas. O E5 devolveu os mesmos vetores e nenhuma fusão carregou um modelo. Não detetámos os marcadores privados testados.

O benefício concentrou-se nos pedidos que chegavam durante a inferência. A mediana de todas as fusões até piorou no primeiro par. Cada passagem tem apenas oito primeiros pedidos, pelo que o p95 desses pedidos é o máximo. O controlo final foi particularmente lento. Os dois pares no mesmo anfitrião não estabelecem uma percentagem estável de ganho. Esta prova também não mede o tempo de construir o índice nem altera a precisão das propostas.

### Memória da CLI e dos processos auxiliares

No [diagnóstico da CLI](results/fusion-profile.json), 30 fusões tiveram mediana de 0,26 ms, cinco inspeções de Python demoraram 32,09 ms e cinco pedidos de vetorização 1 188,47 ms. Cada grupo usou uma invocação local da CLI. Os picos de memória dos processos auxiliares foram ausente, 36 104 KiB e 1 188 160 KiB, respetivamente. A CLI registou 68 804 KiB de pico de vida do processo nas três invocações. A medição inclui a memória inicial herdada. Não somámos os picos nem atribuímos o total a um pedido. A fusão devolveu uma medição nula de memória do processo auxiliar no resumo. O campo legado por operação mantém o zero. Não foram publicados os identificadores privados de pesquisa.

### Transferência da concorrência para MInDS e MiniLM

O [plano de transferência](fusion-transfer-plan.json) inverteu a ordem dos modos e substituiu a carga concorrente por lotes de oito textos mais curtos no MiniLM de investigação. Cada passagem usou os 1 167 pedidos de MInDS-14 em português e inglês com categorias ausentes. Para cada pedido conferimos duas listas, a fusão da dupla e a reserva de posições com três fornecedores. A transferência usa outra origem e o mesmo anfitrião. Comparamos as opções dentro de cada par. A diferença entre tempos absolutos dos dois estudos não permite ordenar os codificadores.

| Ordem e configuração | Tempo total | p50 das fusões | p95 das fusões | p95 da primeira fusão de cada bloco | p95 dos lotes MiniLM |
|---|---:|---:|---:|---:|---:|
| 1 · Separada | 11,38 s | 2,54 ms | 4,45 ms | 5,28 ms | 1,68 s |
| 2 · Partilhada | 15,60 s | 1,43 ms | 3,67 ms | 1 444,74 ms | 1,48 s |
| 3 · Partilhada | 14,61 s | 1,35 ms | 2,69 ms | 1 721,73 ms | 1,74 s |
| 4 · Separada | 11,79 s | 2,67 ms | 4,69 ms | 5,63 ms | 1,57 s |

Os [dois pares](results/fusion-transfer.json) pouparam 4,22 s e 2,82 s no total, ou 27,06% e 19,29%. Os primeiros pedidos deixaram de esperar pela conclusão da vetorização. A mediana e o p95 de todas as fusões pioraram nos dois pares. No primeiro, o p95 do MiniLM aumentou 0,20 s e no segundo diminuiu 0,16 s. O tempo por lote inclui a conferência de marcadores de privacidade pelo cliente. Nenhum destes percentis é uma garantia de serviço.

A [verificação conjunta](results/fusion-verify.json) cobre 18 820 fusões cronometradas, 64 lotes de vetorização concorrentes e 16 recusas deliberadas de operações excluídas fora da cronometragem. Os 18 820 casos incluem repetições das mesmas listas. Medimos agendamento e paridade de resultados. Não há evidência adicional de precisão das decisões automáticas. Mantemos a reserva opcional para quem precisa de reduzir a espera dos pedidos que coincidem com uma inferência prolongada.

### Correspondência recíproca em seis catálogos

A pergunta foi se a equipa reduz o custo de ligar mensagens inglesas às traduções portuguesas quando cada codificador também pode recusar ligações. A [calibração](results/reciprocal-dev.json) usou matrizes de nove aplicações anteriores. O [consumidor](../examples/reciprocal_match.py) normaliza a escala dos cossenos por codificador, combina as pontuações e exige uma escolha recíproca única. Em cada sentido compete também a opção de deixar a mensagem sem par. O produto das duas proporções obtidas por softmax ordena propostas. Não representa a probabilidade de acerto. O consumidor recusa o bloco se restarem poucas propostas. Após a primeira passagem de desenvolvimento alargámos a grelha de apoio mínimo de um oitavo para um, dois ou três oitavos da lista. Cada individual teve 432 combinações. A equipa teve três pesos e 1 296 combinações.

O [primeiro plano](reciprocal-plan.json) fixou como principal a regra com menos falhas por aplicação e cenário e, em caso de empate, menor perda. A perda atribui dez unidades a uma ligação errada e uma à omissão de um par disponível. Uma proposta errada só é cobrada uma vez. Cada uma das três aplicações forneceu três blocos de 80 origens. As quatro vistas de cada bloco têm 80, 64, 16 ou zero traduções válidas entre 80 candidatas. Os distratores pertencem à mesma aplicação. Cada cenário reutiliza as origens. A cobertura divide as propostas pelas 240 mensagens por aplicação.

Nos [primeiros resultados](results/reciprocal.json) a regra principal acertou em 292 de 293 propostas nas listas com 64 traduções. A cobertura de 40,69% ficou aquém dos 50% exigidos e falhou nas três aplicações. A alternativa calibrada apenas pela perda, `team-cost`, usou 75% do E5 e 25% do MiniLM após ajuste de escala. Exigiu 30 correspondências por bloco, temperatura 0,01, alternativa sem par de −0,15 e produto mínimo de 0,9. Esta regra secundária superou os seis controlos individuais em perda nas três aplicações. Fixámo-la como principal [antes da segunda aquisição](reciprocal-repeat-vectors-plan.json), sem alterar parâmetros, métodos, métricas ou vistas no [segundo plano](reciprocal-repeat-plan.json).

| Prova com 64 pares por bloco | Acertos / propostas de `team-cost` | Precisão | Cobertura | Perda da equipa | Melhor perda individual | Perda de `margin` |
|---|---:|---:|---:|---:|---:|---:|
| Exploração · GNOME Discos | 166/168 | 98,81% | 70,00% | 45 | 62 | 36 |
| Exploração · GNU Awk | 168/168 | 100% | 70,00% | 24 | 41 | 27 |
| Exploração · KIO | 172/174 | 98,85% | 72,50% | 39 | 76 | 39 |
| Confirmação · GNOME Software | 170/171 | 99,42% | 71,25% | 32 | 68 | 36 |
| Confirmação · GNU Binutils | 183/184 | 99,46% | 76,67% | 19 | 26 | 18 |
| Confirmação · Okular | 156/160 | 97,50% | 66,67% | 76 | 51 | 65 |

Na [confirmação](results/reciprocal-repeat.json), as listas completas deram 639 acertos em 640 propostas. Nas incompletas com 64 pares a precisão agregada de 98,83% ocultou a falha no Okular. Os seis erros nas três aplicações ocorreram em frases sem tradução disponível. A equipa teve perda de 127 contra 146 da melhor configuração individual comum às três e 119 da regra cooperativa anterior `margin`. Cada método individual inclui o controlo recíproco original e duas calibrações. Também comparámos com Jaccard e a recusa integral. Nas duas provas com zero pares, `team-cost` recusou todas as propostas. Fez o mesmo nos blocos com 16 pares, deixando 288 traduções válidas por resolver. Nessa vista o mínimo de 30 propostas é inalcançável sem aceitar erros. A ausência de decisões não conta como precisão perfeita.

A [recontagem](results/reciprocal-audit.json) refez por outra fórmula as ligações de `team-cost`, conferiu os controlos e não encontrou textos coincidentes entre as duas provas após normalizar maiúsculas e minúsculas. Usa as mesmas referências e os mesmos vetores. Não verifica de forma independente a correção linguística dos pares. Só duas ligações certas nas listas com 64 pares estavam ausentes de todos os individuais, ambas no KIO. A equipa deixou por recuperar 89 ligações que pelo menos um individual acertou. O ganho observado consiste sobretudo em escolher quais das sugestões conservar.

O [diagnóstico de conflitos](results/reciprocal-conflict.json) mediu o efeito de exigir mais uma confirmação, sem reatribuir os lugares libertados. No Okular, o acordo de ambos os individuais sem calibração teria evitado dois erros e eliminado 31 acertos. Exigir o acordo de `margin` teria evitado três erros e eliminado onze acertos. Esse veto aumentaria a perda em quatro das outras cinco aplicações. É uma hipótese posterior à leitura dos resultados.

O [procedimento](access-060.md#correspondência-recíproca-em-seis-catálogos) usou 540 lotes `analyze` com pré-visualização e 72 repetições por `ask` PT/EN e CLI. Cada codificador processou 4 320 textos. As chamadas principais somaram 535,78 s no E5 e 540,96 s no MiniLM. Os dois índices conjuntos demoraram 126,69 s e 163,65 s com cinco processos concorrentes, incluindo verificações. Os controlos podem reutilizar o mesmo índice. O limite por vista foi equivalente a 20 lotes de 16 passagens, cada lote com uma thread, 60 s e 3 500 MiB. As perdas da tabela excluem o custo computacional. As escolhas são reproduções no consumidor a partir de `embed`, fora das medições diretas de `align`. **Mantemos a regra em investigação.** A próxima experiência deve testar como reconhecer individualmente a ausência de um par, incluindo listas com poucos pares válidos.

O [ensaio posterior sem o mínimo de 30 propostas](results/reciprocal-sparse.json) conservou os limiares por ligação das variantes de custo. Nos dois grupos com 16 traduções por bloco, a equipa recuperou 126 e 127 dos 144 pares disponíveis, respetivamente. Introduziu 56 e 57 erros. Nas listas disjuntas introduziu mais 94 e 86 erros. Exigir também o consenso estrito reduziu os totais a 148 acertos e 22 erros nos blocos com 16 traduções e 33 erros nos disjuntos. A perda nos blocos com poucos pares foi de 1 165 para a equipa sem o mínimo, 1 087 para o E5, 1 468 para o MiniLM e 360 para a equipa com consenso adicional. Recusar todas as ligações custa 288. Mantemos a proteção contra listas sem apoio suficiente. Nenhum destes diagnósticos autoriza usar a equipa em listas de densidade desconhecida.

### Centrar cada lista antes de escolher uma tradução

O [consumidor de investigação](../examples/centered_pairs.py) testa a hipótese de que a direção comum às frases de um mesmo ficheiro prejudica a comparação entre idiomas. Subtrai a média de cada lista aos vetores dessa lista e volta a normalizar. Para uma escolha recíproca única mede a vantagem sobre o concorrente mais próximo em qualquer dos sentidos. Ao estimar o apoio das restantes correspondências, exclui o próprio par. O cálculo utiliza apenas os vetores das frases disponíveis no pedido.

Na [calibração](results/centering-dev.json) com as seis aplicações anteriores, cada codificador individual teve 8 700 configurações por tipo de representação, com e sem centragem. A equipa teve três distribuições de pesos. A [segunda calibração](results/centering-split.json) separou duas situações. Em execução, se a regra de custo anterior produzir pelo menos 30 propostas no bloco, aplicar a regra para listas com muitos pares. Caso contrário, aplicar a regra conservadora. Cada individual fez esta seleção apenas com o próprio codificador. A equipa somou 507 unidades de perda no desenvolvimento, contra 559 do E5. Cada erro custa dez e cada par disponível omitido custa um. Os pesos dos modelos ficaram intactos.

O [plano de transferência](centering-plan.json) fixou 28 métodos sobre os [vetores do MCP](centering-vectors-plan.json), com 16 controlos individuais. As três aplicações novas tinham três blocos de 80 frases cada. As vistas principais tinham 80, 64, 16 e zero traduções válidas por bloco. As vistas com 32 e 48 pares ficaram como diagnóstico adicional. A equipa só cumpriu todos os critérios no libvirt. Eis as perdas nas quatro vistas principais, somando vistas correlacionadas para a comparação planeada.

| Aplicação | E5 com duas regras | MiniLM com duas regras | Equipa com duas regras | Equipa de custo anterior |
|---|---:|---:|---:|---:|
| e2fsprogs | 78 | 169 | 88 | 130 |
| libvirt | 47 | 84 | 41 | 64 |
| Centro de Controlo GNOME | 126 | 190 | 138 | 137 |

Na [transferência](results/centering.json), a equipa propôs uma ligação inexistente na vista disjunta do GNOME. Com 16 pares por bloco acertou em 17 de 18 propostas entre 144 pares válidos. O E5 acertou em 16 de 17. Com 32 e 48 pares a equipa acertou em 184 de 190 e 377 de 391. O resultado mais útil veio do E5 nas vistas com 80 e 64 traduções, com 687/687 e 535/539. Com 80 pares o E5 original acertou em 629 de 631 propostas. Nesta prova o MCP forneceu os vetores. A seleção no consumidor fica fora das medições diretas de `align`. Os 270 pedidos principais tiveram pré-visualização e houve 36 repetições em PT, EN e CLI.

### Correspondência centrada no motor

O [modo experimental](../docs/operations.md#review-two-lists-with-high-overlap) usa a regra de um só codificador para listas com muitos pares. A cobertura mínima de 60% foi escolhida após observar a transferência e antes da prova direta. Abaixo desse limite o motor recusa a lista. A regra conservadora para listas esparsas e a equipa continuam no consumidor de investigação. A opção mantém o perfil experimental, requer ficheiros TXT com uma entrada por linha e apresenta sugestões para revisão humana.

O [plano direto](dense-plan.json) reservou três aplicações adicionais e excluiu coincidências com 36 catálogos anteriores. Dois blocos de 80 mensagens por aplicação, sempre com 80 candidatas. Os quatro métodos com modelos partilharam o limite de 120 segundos, 3 500 MiB, duas threads e 36 passos por pedido. Cada pedido principal usou 11 passos e dois carregamentos do mesmo codificador. Os [resultados](results/dense.json) mostram acertos por proposta. Os tempos somam as chamadas principais com cinco processos concorrentes. Excluem pré-visualização, recusas de controlo e paridade.

| Pares válidos por bloco | E5 original | E5 centrado | Cobertura E5 centrado | MiniLM original | MiniLM centrado | Jaccard |
|---|---:|---:|---:|---:|---:|---:|
| 80 | 404/407 | 422/422 | 87,92% | 377/381 | 383/385 | 92/102 |
| 64 | 324/335 | 337/343 | 71,46% | 302/319 | 312/326 | 72/88 |
| 48 | 240/265 | 90/98 | 20,42% | 228/262 | 0/0 | 51/70 |
| 16 | 82/163 | 0/0 | 0% | 76/190 | 0/0 | 17/60 |
| 0 | 0/119 | 0/0 | 0% | 0/175 | 0/0 | 0/46 |

Nas listas completas, a perda do E5 desceu de 30 para 13 no GTK, de 56 para 36 no Orca e de 17 para 9 no Anaconda. O motor recuperou 27 acertos, perdeu nove e evitou três erros. O tempo passou de 29,14 s para 29,88 s. A precisão observada de 100% não é uma garantia sobre listas futuras. Com 64 pares por bloco, o E5 centrado acertou em 121/123, 97/98 e 119/122. O Anaconda ficou em 97,54% e a perda subiu de 34 para 38. Com 48 pares por bloco a precisão agregada desceu a 91,84%. Nos blocos de 16 recusou inclusivamente 96 traduções disponíveis. As células 0/0 indicam ausência de decisão.

Houve 120 pré-visualizações, 120 chamadas principais, 34 abstenções, 360 recusas de controlo sem carregar modelos e 18 verificações de paridade por `ask` PT/EN e CLI. As 60 medições agregadas separam origem, método e vista. A verificação de caminhos privados e a execução sem interfaces externas não medem todas as fugas ou tentativas de acesso. **A opção fica manual.** O ganho no cenário principal justifica disponibilizar a comparação para revisão. A regra de 60% não identifica de forma fiável a proporção de pares reais, sobretudo quando há distratores semelhantes.

A [reprodução posterior](results/dense-replay.json) voltou a codificar os 1 440 textos em 90 pedidos `embed` fora do alinhamento, com lotes baralhados. Uma segunda implementação em NumPy reproduziu exatamente as 2 152 ligações propostas e as 16 recusas de bloco dos dois modos de E5 nas cinco vistas. As ligações incluem propostas erradas e as mesmas frases podem reaparecer em várias vistas. A verificação confirma o cálculo, usando o mesmo codificador e as mesmas referências. Não constitui verificação linguística independente.

### Q07 · Conferir o número que o utilizador lê

O [ensaio original](results/q07-stdio.json) comparava valores estruturados. A sua paridade entre interfaces não garantia que a resposta em texto preservasse todos os algarismos. Com 1 000 009 como ótimo verificado, a apresentação com seis algarismos significativos escrevia `1.00001e+06`, que corresponde a 1 000 010.

O [diagnóstico](exact_answers.py) reconstituiu os totais a partir do controlo guloso e das diferenças seladas. Há 99 diferenças individuais por grupo. Para o primeiro caso, subtraiu a soma dessas 99 ao total do grupo obtido da média publicada e verificou a proximidade do total a um inteiro. A nova chamada ao MCP para esse primeiro caso em cada grupo também confirmou os totais. Os 4 800 casos da primeira linha são uma simulação da apresentação. As outras linhas usam o servidor por stdio com orçamento de dois passos.

| Medida | [Antes](results/q07-answer-before.json) | [Depois](results/q07-answer-after.json) |
|---|---:|---:|
| Totais alterados ao apresentar os 4 800 ótimos | 191, desvio máximo de 50 | 0 |
| Seleção verificada por MCP em PT e EN | 96/96 | 96/96 |
| Valor exato no texto de seleção | 92/96 | 96/96 |
| Rótulo de valor no idioma do pedido | 48/96 | 96/96 |
| Estatísticas críticas dos valores de cada lista, com média fiel no texto | 96 abstenções | 96/96 verificadas |

### Q07 · Filas de revisão de imagens

O [consumidor de revisão](../examples/review_budget.py) recebe custos e valores inteiros. Usa a soma verificada dos custos para calcular uma capacidade percentual e pede uma seleção ótima com limite de quantidade. Verifica a ligação entre a resposta e a prova em ambos os pedidos. O consumidor conhece a política de revisão. O motor desconhece a origem dos dados.

O [plano fixado](image-review-plan.json) usa uma tarefa nova sobre os metadados COCO de M02. Reparte as 5 000 imagens em 50 filas disjuntas de 100 por ordem de nome. O custo de cada imagem é o tamanho do JPEG em KiB arredondado para cima. O valor é o número de registos de anotação para revisão, contando cada grupo de objetos uma vez. O orçamento simula 18% da soma dos custos e no máximo 20 imagens por fila. Não se transferiram imagens. O ganho mede anotações disponíveis para revisão, sem avaliar a qualidade da deteção nem o tempo humano.

| [Resultado](results/q07-image-review.json) | Observação |
|---|---|
| Anotações na seleção ótima | 18 364 contra 17 811 pelo rácio valor/custo, mais 553 ou 3,10%. Houve 42 ganhos e oito empates. |
| CP-SAT individual e CP-SAT com prova | Mesmo ótimo nas 50 filas. A programação dinâmica acrescentou uma confirmação independente. |
| Verificação crítica | 50 somas verificadas e 200 seleções verificadas, em `analyze`, `ask` PT e EN e CLI. Os 50 pedidos limitados a um passo pararam antes do proponente. |
| Primeira fila | 275,88 ms em risco normal e 245,83 ms em risco crítico. A repetição isolada da prova demorou 30,74 ms. |
| 49 filas seguintes | Medianas de 236,05 ms e 237,59 ms. A mediana das diferenças emparelhadas foi +1,32 ms. A repetição isolada da prova demorou 3,11 ms na mediana. |

Alternou-se a ordem das duas chamadas. A variação de carga da máquina e o arranque dos processos também afetam as diferenças. A medição isolada usa a mesma implementação da prova sobre a proposta normal. O registo inclui três medições de diagnóstico por `analyze`. As chamadas bilingues e CLI verificam paridade na mesma população. A estatística nativa não inicia um processo de trabalho e o seu pico de memória ficou por medir. Os dados já tinham servido para M02 e estes limites são simulados. A reserva final continua fechada.

### Testar a escolha noutra aplicação

Na [reavaliação de seis campanhas](stress-choice-plan.json), a CLI recebeu 258 registos históricos. Cada comparação usou duas aplicações de uma campanha para escolher o método a aplicar na terceira. As 18 aplicações têm uma avaliação e um diagnóstico associado por método. A campanha original da cascata não tinha a segunda vista. Belebele não tinha duas aplicações adicionais. Estas exclusões foram fixadas antes de executar a comparação. As aplicações são conhecidas e os resultados calculam a transferência retrospectiva.

A [CLI com o novo filtro](../docs/operations.md#check-a-choice-against-a-second-scenario) reproduziu as 72 escolhas originais antes de aplicar o veto. O ensaio exige que a opção escolhida cumpra todos os critérios na avaliação e no diagnóstico da aplicação deixada de fora. Manteve os limites do estudo anterior. O mínimo de F1 é 0,80 na campanha de atribuição global. Nas restantes o máximo de perda por entrada é 0,50. Cada erro custa dez e a omissão de uma tradução disponível custa um.

| [Condição em 18 aplicações](results/stress-choice.json) | Escolhas válidas antes → depois | Escolhas inválidas | Recusas com alternativa válida | Recusas sem alternativa válida |
|---|---:|---:|---:|---:|
| Cobertura de 50% | 6 → 5 | 6 → 3 | 2 → 4 | 4 → 6 |
| Cobertura de 80% | 0 → 0 | 6 → 0 | 0 → 0 | 12 → 18 |
| Cobertura de 50% e p95 até 10 s | 4 → 5 | 2 → 1 | 1 → 1 | 11 → 11 |
| Cobertura de 50% e pico até 1 024 MiB | 0 → 0 | 0 → 0 | 0 → 0 | 18 → 18 |

Com 50% de cobertura, a mudança da cascata para a atribuição global resolveu o caso GNOME Contacts. No Konsole, a média dos cossenos continuou abaixo de 98%. No grep e no KDialog, o veto retirou escolhas que teriam passado. Usar sempre a atribuição global passou em dez aplicações e falhou em oito. O melhor individual fixo, MiniLM, passou em quatro e falhou em 14. Estes números medem aplicações que cumpriram as exigências. Não estimam a precisão por ligação efetuada.

O [primeiro avaliador](stress_choice.py) parou antes de pontuar porque a CLI explicitava como `null` os limites opcionais omitidos no plano. O [avaliador corrigido](stress_score.py) exige os valores exatos de todos os limites ativos e aceita os dois campos opcionais nulos quando o plano não os definiu. Reutilizou o mesmo ficheiro selado de decisões, sem voltar a escolher métodos nem alterar o plano.

### Transferência da escolha para três aplicações

O [plano fixado antes de executar](choice-transfer-plan.json) levou as escolhas feitas com Diffutils, GNOME Contacts e Konsole a três aplicações novas. Usámos Bash, Evolution Data Server e Flatpak, com 160 mensagens por aplicação. Excluímos coincidências textuais em qualquer idioma com 39 catálogos anteriores. Cada bloco de 80 mensagens em inglês teve três listas em português. A primeira continha todas as traduções. Na segunda retirámos 16 traduções. Na terceira mantivemos as mesmas 64 e juntámos 16 alternativas alheias ao bloco. São 480 origens distintas vistas três vezes.

A prova principal exigia, em cada aplicação, F1 de ligações ≥ 0,80, precisão ≥ 98% e cobertura ≥ 50% **tanto na lista completa como na curta**. Para preferir um seletor era preciso passar em mais aplicações. Houve empate em três. A cascata acertou 464 de 464 ligações aceites na lista completa e 375 de 377 na curta. A atribuição global acertou 452 de 452 e 364 de 364, respetivamente. Os dois modelos individuais com centragem também passaram nas três aplicações.

| [Método](results/choice-transfer.json) | Aplicações aprovadas na prova principal | Acertos / aceites com alternativas alheias | Precisão nessa condição | Perda | Segundos nas seis chamadas |
|---|---:|---:|---:|---:|---:|
| Cascata escolhida por `--select` | 3/3 | 373/385 | 96,88% | 130 | 84,6 |
| Atribuição global escolhida por `--stress` | 3/3 | 362/363 | 99,72% | 32 | 72,1 |
| Adaptativo | 3/3 | 366/368 | 99,46% | 38 | 77,4 |
| Média dos cossenos | 3/3 | 358/365 | 98,08% | 94 | 78,6 |
| Consenso | 1/3 | 221/222 | 99,55% | 173 | 71,7 |
| E5 centrado | 3/3 | 361/366 | 98,63% | 72 | 33,6 |
| MiniLM centrado | 3/3 | 352/357 | 98,60% | 81 | 34,7 |
| E5 | 2/3 | 341/349 | 97,71% | 121 | 33,4 |
| MiniLM | 2/3 | 343/351 | 97,72% | 119 | 31,5 |
| Jaccard lexical | 0/3 | 130/143 | 90,91% | 377 | — |

Com alternativas alheias, a cascata errou quatro vezes em cada aplicação. A atribuição global evitou 11 dos 12 erros e perdeu 11 acertos, sem acrescentar acertos próprios face à cascata. Cobriu 363 de 480 entradas (75,63%). A perda conta dez por erro e um por abstenção quando existe tradução. O F1 usa as 384 traduções disponíveis. O E5 centrado passou os três limiares nas três aplicações também nesta condição e gastou 93 ms por acerto, contra 199 ms da atribuição global. Os tempos somam as chamadas principais sob carga variável com cinco processos concorrentes. Excluem o arranque, o plano e a prova de paridade.

Na análise adicional dos conflitos, E5 e MiniLM sem centragem concordaram 315 vezes, divergiram duas, só um propôs ligação em 66 e ambos se abstiveram em 97. **O único erro da atribuição global foi partilhado pelos dois modelos.** A atribuição global encontrou três ligações certas que nenhum individual sem centragem acertou e perdeu 11 que pelo menos um deles acertou. O acordo entre modelos é insuficiente como verificação independente.

O [ensaio](choice_transfer.py) registou 162 chamadas principais, 324 recusas esperadas por exclusão de modelos ou risco crítico e 36 verificações de paridade em PT, EN e CLI. O [avaliador](choice_transfer_score.py) leu previsões seladas. Na reconciliação do [registo](choice_records.py) corrigimos o limite de ligações possíveis quando se repõe o comprimento da lista. Há até 80 propostas possíveis por bloco, das quais no máximo 64 podem estar corretas. A correção preservou as previsões e os critérios. As 81 medições diretas não cobrem toda a auditoria necessária à promoção. Mantemos a escolha para revisão offline e a reserva final fechada.

### Um erro partilhado pelos nove métodos com modelos

Na terceira vista do Bash, a tradução da instrução `ABORT` estava ausente. As nove variantes que usam modelos aceitaram uma mensagem sobre `EMT`. Testámos uma [verificação de códigos e números](../examples/alignment_review.py) em cópias das propostas já seladas. Assinala divergências de multiplicidade ou de valor em grupos de letras maiúsculas ou números inteiros isolados, se ambos os lados tiverem elementos desse tipo. O [plano](literal-review-plan.json) identifica a origem da hipótese. Nenhum modelo foi executado novamente.

O [diagnóstico](results/literal-review.json) encontrou o erro conhecido da atribuição global e assinalou também 15 traduções corretas nos três catálogos com alternativas alheias. Reter todas as ligações assinaladas elevaria a perda de 32 para 37. Há termos em maiúsculas que são traduzidos, como `TIME` e `TEMPO`. Nas listas completas, a mesma regra reteria 20 acertos sem evitar qualquer erro.

Para testar a transferência, fixámos o E5 centrado com listas parcialmente sobrepostas de três aplicações já medidas. A condição era evitar pelo menos um erro por aplicação sem perder acertos. A regra teria retido oito acertos no Anaconda, quatro em GTK e nenhum no Orca, sem evitar erros em qualquer uma. O resultado é 0/3. O exemplo fica limitado à investigação. Quando um consumidor exige preservar identificadores, terá de indicar quais são invariáveis. A capitalização, por si só, não o estabelece.

### Auditoria bilingue nas três aplicações seguintes

O [plano](audited-pairs-plan.json) fixou nove métodos com modelos e a referência lexical antes de executar a prova em dpkg, Remmina e Rhythmbox. Retirámos os textos já elegíveis em 42 catálogos anteriores. Cada aplicação forneceu dois blocos distintos de 80 mensagens em inglês. Pedimos o alinhamento em português no primeiro bloco e em inglês no segundo. Cada bloco teve uma lista de traduções completa e outra com 16 traduções substituídas por alternativas sem correspondência. O universo de teste é de **480 mensagens distintas**. As duas vistas são emparelhadas.

Os [resultados](results/audited-pairs.json) mostram 108 chamadas `ask` que escolheram a operação e o modo previstos, 54 em cada idioma. Este é um ensaio de dois pedidos explícitos repetidos, com o modo de alinhamento indicado por parâmetro. A escolha de operação mede pedidos. A precisão mede ligações aceites. A cobertura divide as ligações aceites pelas 480 mensagens de origem. Das 480 havia 384 com tradução disponível na vista parcial. Um erro custa dez e uma abstenção com tradução disponível custa um.

| Método | Completas, acertos / aceites | Perda | Parciais, acertos / aceites | Perda | Segundos nas parciais |
|---|---:|---:|---:|---:|---:|
| E5 centrado | 455/455 | 25 | 365/372 | 89 | 27,9 |
| MiniLM centrado | 427/427 | 53 | 341/346 | 92 | 27,1 |
| Atribuição global | 437/437 | 43 | 350/354 | 73 | 56,6 |
| Adaptativo | 447/447 | 33 | 357/363 | 86 | 55,8 |
| Cascata | 458/460 | 40 | 367/380 | 144 | 56,2 |
| Média dos cossenos | 433/434 | 56 | 351/358 | 102 | 56,7 |
| Consenso | 291/291 | 189 | 237/237 | 147 | 54,9 |
| E5 | 424/425 | 65 | 342/350 | 121 | 28,2 |
| MiniLM | 417/420 | 90 | 336/346 | 145 | 28,2 |
| Jaccard lexical | 136/145 | 425 | 114/132 | 443 | — |

A hipótese principal exigia que a atribuição global reduzisse a perda face a **cada** alternativa, em **cada** aplicação, tanto na avaliação completa como no diagnóstico. Falhou essa condição. Na lista completa a menor perda foi da cascata em dpkg e do E5 centrado nas outras duas. No diagnóstico venceram o E5 centrado em dpkg, o E5 no Remmina e a atribuição global no Rhythmbox. A precisão agregada do E5 centrado nas parciais foi 98,12%, mas caiu para 96,90% no Remmina e 97,44% no Rhythmbox.

A [CLI de qualificação](results/audited-selection.json) procurou o método de menor duração total nas completas entre os que cumpriram os limites em todas as origens. Exigimos precisão mínima de 98%, cobertura mínima de 50% e perda até 0,50 por entrada, além da auditoria. `--select` escolheu MiniLM. `--stress` excluiu sete métodos após observar o diagnóstico e escolheu MiniLM centrado. A atribuição global foi a outra opção elegível. A seleção de um método elegível é uma proposta para revisão. Qualificar a equipa como superior exige ainda o confronto com todos os controlos.

Na [comparação adicional](results/audited-transfer.json), a atribuição global reduziu a perda face ao MiniLM centrado nas seis combinações de aplicação e vista. Nas parciais, ganhou 15 acertos, perdeu seis, evitou dois erros e introduziu um. A precisão passou de 98,55% para 98,87% e a cobertura de 72,08% para 73,75%. O tempo adicional foi 29,53 segundos nos seis pedidos, cerca de 1,55 segundos por unidade de perda evitada ao preço fixado. O tempo soma chamadas principais sob carga concorrente, excluindo preparação e paridade. As medições das três aplicações anteriores dão contexto adicional, com auditoria incompleta.

Também repetimos a escolha em duas aplicações de cada vez e verificámos ambas as vistas da terceira. Privilegiar a rapidez ou a menor perda nas listas completas entre os métodos elegíveis deu dois sucessos em três. Ao omitir Rhythmbox, a primeira regra escolheu E5 e a segunda o modo adaptativo. Ambos falharam a precisão no diagnóstico de Rhythmbox. São comparações posteriores em populações conhecidas. Os perfis ativos mantêm-se inalterados.

O [ensaio local](access-060.md#auditoria-de-pedidos-de-alinhamento-bilingues) confirmou 108 pré-visualizações sem inferência, 324 recusas esperadas e 24 verificações de paridade, metade via `analyze` e metade via CLI. As recusas consumiram 456 passos contabilizados. Os 408 processos de trabalho observados correspondem aos 336 carregamentos nas chamadas principais e 72 na paridade. Não observámos ligações de rede nas categorias monitorizadas, caminhos ou referências privados nas saídas inspecionadas, geração ou sucessos vazios. As 27 medições principais passaram a auditoria individual. As 27 medições de diagnóstico continuam dependentes das mesmas origens. Seis referências lexicais são contadas à parte. Os [testes da auditoria](test_audited_pairs.py) incluem adulterações de recibos, contagens de processos, registos de origem e eventos simulados.

### Quanto tempo vale evitar um erro de alinhamento

Mantivemos o preço de dez por ligação errada e um por omissão de uma tradução disponível. Com os dados anteriores de dpkg, Remmina e Rhythmbox, o [novo seletor](../docs/operations.md#price-the-time-spent-reducing-errors) escolheu o MiniLM centrado ao limitar a latência observada a seis segundos no percentil 95. Com quinze segundos, manteve o mesmo individual quando cada unidade de perda evitada valia um segundo e escolheu a atribuição global quando valia cinco. Os valores foram definidos durante o desenvolvimento e congelados antes das novas previsões. O limiar de qualidade exigia 98% de precisão, 50% de cobertura e perda até 0,50 por entrada em cada origem e em cada vista.

A [primeira campanha](priced-pairs-plan.json) parou antes de fechar todos os blocos. O avaliador leu o campo `plan` antes de verificar se o motor tinha recusado. Conservaram-se [onze blocos completos](results/priced-interruption.json), equivalentes a 99 chamadas principais. Outras sete chamadas concluídas não tinham previsões guardadas no momento da interrupção. A [verificação isolada](access-060.md#transferência-da-escolha-com-preços-e-limites-de-tempo) mostrou uma abstenção com rasto de execução. Os resultados originais ficam fora da qualificação. Em particular, nas listas parciais de AppStream a equipa acertou 125 de 130 e o MiniLM centrado 123 de 128, ambos abaixo do limiar. Nas de Virt Manager acertaram 117 de 119 e 107 de 114, respetivamente. Falta um bloco do diagnóstico de GSettings.

O [novo plano](priced-validation-plan.json) manteve as escolhas e excluiu os 48 catálogos anteriores. O [avaliador corrigido](priced_validation.py) exige o rasto e os passos cobrados mesmo numa abstenção. As [108 chamadas](results/priced-pairs.json) terminaram sem repetição e sem abstenções ao nível do pedido. Cada método podia deixar mensagens individuais por emparelhar. Houve 108 pré-visualizações, 324 recusas esperadas, 24 verificações de paridade e 408 carregamentos de modelos, 72 dos quais na paridade.

Na tabela, cada célula de método indica acertos sobre ligações aceites, perda e máximo observado em segundos nas duas chamadas. Com apenas duas chamadas por célula, esse máximo foi também o percentil 95 usado na decisão. As listas completas têm 160 traduções disponíveis por aplicação. As parciais mantêm 160 entradas e substituem 32 traduções por alternativas alheias.

| Aplicação e lista | MiniLM centrado | Atribuição global com E5 e MiniLM | E5 centrado |
|---|---:|---:|---:|
| GLib completa | 138/139 · 31 · 5,54 | 144/144 · 16 · 10,04 | 152/152 · 8 · 4,98 |
| fwupd completa | 135/138 · 52 · 5,12 | 142/142 · 18 · 10,93 | 152/152 · 8 · 4,66 |
| PulseAudio completa | 129/130 · 40 · 4,79 | 136/136 · 24 · 9,17 | 140/140 · 20 · 12,30 |
| GLib parcial | 109/112 · 47 · 5,09 | 111/111 · 17 · 10,09 | 123/123 · 5 · 4,93 |
| fwupd parcial | 108/118 · 115 · 4,55 | 112/116 · 56 · 11,47 | 123/123 · 5 · 4,90 |
| PulseAudio parcial | 103/109 · 82 · 5,08 | 107/111 · 60 · 9,30 | 116/116 · 12 · 5,84 |

O [veredicto](results/priced-review.json) rejeita a transferência dos quatro perfis. A cinco segundos por unidade e com limite de quinze segundos, a equipa evitou 65 unidades de perda por mais 28,98 segundos de execução nas listas completas, face ao MiniLM centrado. O saldo equivalente foi positivo nas seis comparações. Mesmo assim, a equipa só passou as duas vistas em GLib. Nas listas parciais, acertou 330 de 338 ligações aceites (97,63% de precisão e 70,42% de cobertura das entradas). Sete dos oito erros ligaram mensagens cuja tradução faltava. O MiniLM centrado falhou o mínimo de precisão nas três listas parciais. O preço só permite trocar tempo por qualidade dentro dos limites fixados.

O melhor controlo em perda nas seis células foi o E5 centrado. Nas listas parciais acertou 362 de 362 ligações aceites (75,42% de cobertura), em 29,9 segundos acumulados contra 58,5 da equipa. Nas completas acertou 444 de 444 contra 422 de 422 da equipa. Conhecemos este resultado depois de abrir as previsões. Substituir retroativamente a escolha invalidaria a prova. O limite de seis segundos também excluiria o E5 centrado em PulseAudio. A configuração habitual mantém-se.

### Q02 · Quanto custa chegar tarde

A [recontagem](results/alarm-review.json) usa os alarmes selados das 130 389 chamadas originais. O [plano suplementar](alarm-review-plan.json) mantém a série de desenvolvimento separada das 23 de avaliação. O [avaliador](alarm_review.py) confere os índices, a supressão de onze observações, as janelas inclusivas e cada atraso com o resultado anterior. Os nove cenários preservam os [custos originais](results/q02-cost.json) dos cinco métodos. Acrescentámos dois controlos, nunca alertar e alertar a cada doze observações desde a primeira elegível. Uma segunda conta limita a penalização do atraso de cada acerto ao preço de uma omissão. O F1 e os atrasos do protocolo permanecem intactos.

A combinação de picos e mudanças persistentes detetou 30 dos 45 incidentes. O sinal de picos sozinho detetou 29. Nos 28 acertos com o mesmo instante nada mudou. A combinação antecipou outro em 50 minutos e recuperou um ao fim de 159 horas desde o início da respetiva janela. Os dois sinais isolados também falharam os 15 incidentes que a combinação omitiu. Face ao sinal de mudança persistente isolado, a combinação acrescentou 12 acertos, antecipou 15, atrasou um e manteve dois.

| Avaliação | Incidentes | Acertos só com picos | Acertos combinando os sinais | Falsos alarmes adicionais face aos picos |
|---|---:|---:|---:|---:|
| realAWSCloudwatch · 17 séries | 29 | 24 | 24 | 9 |
| realKnownCause · 6 séries | 16 | 5 | 6 | 36 |
| Total | 45 | 29 | 30 | 45 |

Se uma omissão vale 100 falsos alarmes e o atraso nada custa, a combinação tem o menor custo total, 1 896 contra 1 951 dos picos. Os 55 de vantagem correspondem a uma omissão evitada menos 45 falsos alarmes adicionais. Com uma unidade por hora de atraso, os picos passam à frente, 2 203 contra 2 306,17. O tempo adicional vem do único incidente recuperado. Limitar a penalização desse acerto a 100 conserva a preferência pelos picos.

A combinação só venceu no primeiro destes dois cenários entre os nove avaliados. O silêncio teve custo mínimo em dois. Quando uma omissão vale 500 e uma hora vale dez, alertar periodicamente vence pelo custo original apesar de gerar 9 517 falsos alarmes. Limitando o custo de cada atraso, Tukey vence nesse cenário. Estes controlos servem para identificar incentivos indesejáveis. O resultado depende da definição de perda e do grupo de séries. Nenhuma destas comparações posteriores em dados conhecidos valida uma política para utilização automática.

Para reproduzir com os dados locais de Q02, executar `unshare --map-current-user --net .venv/bin/python benchmarks/alarm_review.py | cmp - benchmarks/results/alarm-review.json`. Os [testes](test_alarm_review.py) conferem a decomposição por grupo, os limites de cada janela, os empates, as omissões e os índices inválidos.

### Q02 · Reconstituir o balanço dos alarmes

O [consumidor de balanços](../examples/alarm_balance.py) recebe o total de incidentes, os alertas sem repetições internas e a perda calculada com preço de omissão igual a 100 e atraso gratuito. Pede ao motor que encontre os acertos, os falsos alarmes e as omissões. Envia três equações e os respetivos negativos. Interpretar estas mesmas linhas como limites superiores obriga também o segundo método a respeitar cada igualdade. O sistema racional é resolvido por SymPy e conferido por substituição exata e teste de unicidade. O Z3 fornece uma solução inteira, verificada por substituição. O consumidor exige concordância e refaz as contas.

O [plano](matrix-proof-plan.json) incluiu as 23 séries de avaliação do relatório online anterior. A política local impôs risco crítico apesar do pedido de risco normal. Houve [92 respostas válidas](results/matrix-proof.json) com 184 decisões verificadas. São quatro vias para os mesmos 23 problemas. Em cada série, o pedido estruturado, a CLI e as duas instruções em português e inglês recuperaram os valores anteriores. As instruções alternaram entre resposta normal e diagnóstico. Os tempos p95 do motor foram 416 ms em `analyze`, 381 ms na CLI, 351 ms em português e 358 ms em inglês. Estes números excluem o arranque da CLI. Cada série, incluindo controlos, demorou no máximo 2,22 segundos.

Os 23 pedidos com orçamento de três passos foram recusados antes de executar. Em cada série, aumentar o custo comunicado em uma unidade torna a solução fracionária. A primeira verificação pode aceitar os racionais, mas deixa de haver solução inteira. Todos os 23 pedidos alterados terminaram com abstenção após quatro passos, sem divulgar resultados, operações ou evidências apesar de terem sido permitidos resultados parciais e intermédios. Nenhuma decisão aceite ou recusada carregou modelos ou gerou texto.

A [recontagem](matrix_report.py) divide a perda menos os alertas mais os incidentes por 101 para obter as omissões. Confere o resto, os valores originais e os recibos locais. Em produção bastaria a fórmula direta para este caso particular. A prova mede a composição, os limites e a rastreabilidade do motor geral. A qualidade das previsões, a independência das séries e a elegibilidade para promoção ficam fora do ensaio. Os resultados compostos não foram adicionados como novas medições independentes de cada operação.

### Rastreabilidade das recusas históricas

O [registo por medição](results/decision-coverage.csv) contém nove medições com cobertura de rasto conhecida e incompleta. Seis são de leitura e três de visão. Correspondem a 40 ocorrências sem confirmação no registo, contando uma ocorrência por método e caso. Um caso com duas configurações contribui duas vezes. Os ensaios seguintes servem apenas para diagnóstico. Não alteram os numeradores históricos, as pontuações ou a elegibilidade dos métodos.

A [repetição de leitura](reading-refusals-plan.json) incluiu todas as 35 abstenções dos dois ensaios SQuAD com esta lacuna. Em oito o contexto era ambíguo e em 27 faltou confirmação da primeira passagem. As [35 respostas](results/reading-refusals.json) conservaram o motivo, as operações cobradas, o número de tentativas, os carregamentos e uma medição de memória dentro dos limites. Duas contabilizaram também o limite de tokens de um codificador. Nenhuma devolveu resultados ou evidências. As autorizações temporárias foram testadas depois de revogadas. Na configuração `pool`, que tem apenas uma observação, o contador guardou os indicadores verdadeiros como `true`, equivalentes a um caso no [teste de reconciliação](test_trace_review.py).

No primeiro índice COCO, uma interrupção do avaliador no elemento 32 impediu medir as duas operações. Mantivemos o compromisso de não as repetir. Havia ainda três respostas vazias de YOLOS nos dois índices. Na [primeira passagem](image-refusals-plan.json), o ambiente de validação não tinha Pillow. A auditoria parou na verificação de custos da primeira imagem, sem conservar as respostas. Não é possível confirmar retroativamente o código dessa falha. A [continuação](image-refusals-tail-plan.json) usou apenas as outras duas imagens num ambiente com Pillow 11.3.0. As [oito respostas](results/image-refusals-tail.json) por MCP, CLI e instruções PT e EN deram abstenções com rasto e custos confirmados.

Assim, **37 das 40 ocorrências** têm confirmação em repetições posteriores. Três continuam sem confirmação. Outras 296 medições diretas não declararam esta métrica. Entre estas, 90 são de alinhamento, 87 de previsão e 66 de deteção de anomalias. A ausência da medição impede concluir se foi possível seguir cada execução.

A [prova do novo controlo de dependências](vision-dependencies-plan.json) utilizou uma fotografia de controlo distinta das falhas. Sem Pillow, o grafo indicou a indisponibilidade de YOLOS e CLIP. Os oito pedidos de execução ficaram sem resultados nem carregamentos. Com o pacote da reserva local, [as oito chamadas](results/vision-dependencies.json) reproduziram o vetor CLIP e o conjunto de categorias YOLOS da referência. O ensaio não mede a precisão das caixas nem garante a integridade de bibliotecas binárias. A prova de entrega em ambiente independente continua em aberto.

### Q07 · Rasto crítico dos primeiros 48 casos KPLIB

As 25 medições diretas de risco crítico do [registo](results/decision-coverage.csv) abrangem 5 892 observações. As 5 891 decisões aceites têm verificação declarada. As medições com contagem de rasto cobrem 5 844 observações. As 48 restantes pertencem à mesma medição. O conjunto mistura 14 diagnósticos, seis avaliações e cinco repetições, com possíveis sobreposições e versões distintas. É uma conferência da documentação histórica, sem estimativa de precisão fora da amostra.

Das 296 medições sem contagem de rasto, uma tem risco crítico. A [primeira passagem KPLIB](results/q07-selection.json) registou o ótimo verificado via MCP no primeiro caso de cada um dos 48 grupos, mas só guardou dados de execução resumidos. A [passagem seguinte](results/q07-stdio.json) mediu o rasto nos outros 99 casos de cada grupo. O [plano de diagnóstico](selection-trace-plan.json) fixa os primeiros 48 casos, os relatórios, a versão do motor e o limite imposto pelo servidor. A repetição não modifica a tabela de cobertura.

O [avaliador](selection_trace.py) reconstituiu o ótimo histórico de cada caso. Multiplicou a diferença média face à regra de valor por peso pelos 100 casos do grupo e subtraiu a soma das diferenças dos outros 99. Confirmou que o resultado era inteiro, não negativo e coerente com a contagem de empates. Somou essa diferença ao valor da seleção simples. O motor recebeu apenas valores, pesos e capacidade.

Nos [48 casos repetidos](results/selection-trace.json), a pré-visualização aplicou o risco crítico e o orçamento de um passo foi recusado antes de iniciar o cálculo. Com dois passos, o CP-SAT propôs 48 soluções que a programação dinâmica confirmou. Cada resposta ligou a proposta à verificação, respeitou a capacidade e reproduziu o valor ótimo reconstruído. A regra por valor e peso empatou em seis casos e ficou abaixo em 42. A mediana do tempo interno foi 307,5 ms e o percentil 95 foi 469 ms. O pico da árvore dos processos de cálculo foi 630 264 KiB. Houve zero carregamentos de modelos e zero chamadas generativas.

As 48 novas medições por caso e as 4 752 anteriores cobrem os 4 800 casos elegíveis em versões distintas. O diagnóstico confirma a rastreabilidade na amostra repetida. Os relatórios históricos continuam com a cobertura que mediram. O conjunto já era conhecido e os restantes 16 000 casos da coleção ficaram fora dos limites originais. A comparação com a regra simples avalia a otimização combinatória e não estima o ganho de uma equipa de modelos.

### Snips · quando compensa acrescentar pesquisa por palavras ao E5

O [plano](snips-plan.json) e o [registo de acesso](access-060.md#snips--pedidos-fora-de-um-catálogo-reduzido) fixaram uma origem adicional. Usámos os 700 pedidos de validação e 1 800 exemplos de apoio em inglês. Retirámos do catálogo a categoria com menor SHA-256 de `v1/snips/<nome>`, que foi meteorologia. Assim 100 pedidos ficaram sem resposta válida. Cada proposta exigiu oito exemplos distintos, sem rótulos contraditórios e unânimes. A dupla juntou as posições das listas BM25 e E5 por `rank_fusion` no MCP. O consumidor fez a votação. A variante adaptativa aceitou logo as unanimidades de BM25 e, nos restantes casos, consultou a dupla e recusou conflitos com a maioria lexical.

Os [resultados](results/snips.json) contam como erro qualquer proposta para a categoria ausente. A cobertura divide todas as propostas pelos 700 pedidos. A perda cobra dez por erro e um por omissão de um pedido suportado. Recusar todos custaria 600. Os tempos incluem a construção separada de cada índice, a verificação de paridade e o transporte, na mesma máquina e em sequência.

| Método | Acertos | Erros em categorias presentes | Erros fora do catálogo | Precisão | Cobertura | Perda | Tempo total |
|---|---:|---:|---:|---:|---:|---:|---:|
| BM25 | 480 | 1 | 33 | 93,39% | 73,43% | 459 | 0,25 s |
| E5 | 407 | 5 | 2 | 98,31% | 59,14% | 258 | 80,95 s |
| MiniLM | 394 | 2 | 8 | 97,52% | 57,71% | 304 | 83,06 s |
| BM25 + E5 | 438 | 0 | 4 | 99,10% | 63,14% | 202 | 109,33 s |
| BM25 primeiro | 510 | 1 | 37 | 93,07% | 78,29% | 469 | 74,91 s |

Face ao E5, a dupla recuperou 63 acertos, perdeu 32 e introduziu três erros. Um erro foi comum. Evitou cinco erros de categoria, mas aceitou mais dois pedidos sem resposta válida. A despesa por acerto passou de 199 para 250 ms. Quando excluímos nove frases já presentes no treino, a dupla obteve 431 acertos em 435 propostas e o E5 obteve 401 em 408. As duas opções cumpriram 98% de precisão e 30% de cobertura nas duas vistas.

**Resultado principal inconclusivo.** A diferença média de perda a favor da dupla foi de 0,08 por pedido face ao E5. O intervalo descritivo de 95% por reamostragem das sete categorias foi de −0,06 a 0,22. Também incluiu zero face ao BM25. Só ficou inteiramente acima de zero face ao MiniLM. O [avaliador](snips_score.py) manteve os critérios fixados e a comparação sem sobreposição. Estes dados não justificam promover o perfil.

**A aceitação lexical antecipada falhou.** Poupar 514 consultas ao E5 reduziu os lotes de consulta de 44 para 12. Ainda foi necessário construir o índice com os mesmos 113 lotes de exemplos. A variante ganhou 72 acertos face à dupla, mas acrescentou 34 erros, 33 dos quais fora do catálogo. A concordância de oito exemplos pode refletir apenas a falta da categoria certa no índice.

Os [custos detalhados](results/snips.json) separam o primeiro lote de cada um dos quatro processos dos restantes lotes. Para o E5 isolado, as medianas foram 1,53 e 1,64 segundos. Para a dupla foram 1,44 e 1,65 segundos. São tempos por lote de vetorização. Os picos registados referem-se à árvore de cálculo de cada chamada. O [importador](snips_records.py) conserva dez registos de diagnóstico separados entre população suportada e exterior. Os tempos de lote não servem como latência individual. Não contámos as mesmas frases filtradas como nova origem.

### Sensibilidade à proporção de pedidos sem categoria

O [controlo da CLI](../docs/operations.md#choosing-a-rule-for-human-review) mantém as condições observadas e testa uma gama de proporções definida pelo consumidor. O [ensaio](results/review-shift.json) comparou oito populações, três preços do erro e quatro cenários, num total de 96 comparações. O [verificador](review_shift.py) recalculou as misturas em todas as percentagens inteiras até ao limite e conferiu a CLI nas 32 comparações a preço dez. É uma análise posterior com taxas condicionais fixas.

A preço dez e com cobertura mínima de 30%, cinco populações tiveram uma regra elegível nos dados observados e até 20% de pedidos sem categoria. Com o limite de 40%, só restou o E5 em MInDS-14 inglês. Com 60% não restou nenhuma opção. Os três serviços HINT3 já não tinham regra elegível nas condições observadas.

Na Snips, a dupla foi a escolha para revisão humana nos dados observados e até 20%. Com 40% de pedidos sem categoria, a precisão projetada da dupla foi 96,48% e a do E5 foi 96,90%. A CLI recusou escolher entre ambos. Nenhum destes cenários representa tráfego de produção medido.

### Quando dispensar a segunda consulta

A aceitação antecipada por via lexical introduziu erros na Snips. Desta vez a pergunta foi mais restrita. Se for impossível reunir oito exemplos da mesma categoria mesmo depois de consultar o E5, o consumidor pode abster-se logo após o BM25. O [limite no motor](../docs/engine.md#when-unanimity-is-impossible) considera até os empates favoráveis a uma categoria. Requer duas listas de igual peso, sem posições reservadas e sem remoção de rivais antes da votação. Um limite de oito deixa o resultado em aberto.

**Medição direta com o MCP instalado.** O [plano](bound-online-plan.json) alternou a ordem das duas estratégias por pedido em cinco processos. Cada uma pesquisou de novo o mesmo catálogo de 328 exemplos. A dupla completa consultou o E5 em todos os pedidos. A variante pagou primeiro a pré-visualização e o cálculo do limite. Ambas coincidiram entre si e com as propostas históricas em todos os 397 pedidos de Sofmattress. Houve apenas 12 propostas, todas certas, com cobertura de 3,02%.

| [Tempo por estratégia](results/bound-online.json) | Consultas E5 | Soma de tempos de serviço | Mediana | Percentil 95 |
|---|---:|---:|---:|---:|
| Dupla completa | 397 | 596,44 s | 1 475 ms | 1 723 ms |
| Verificação prévia | 204 | 307,71 s | 1 378 ms | 1 566 ms |

A redução de 48,4% na soma inclui a verificação, pesquisa, transporte e fusão. Os dois percursos em conjunto demoraram 190,04 s no relógio com processamento paralelo. Excluímos a construção do índice e o arranque dos processos dos tempos de serviço. Os picos dos processos de cálculo ficaram perto de 1,13 GiB em ambos os percursos, sem contar o consumidor ou o servidor principal. Os controlos adicionais de CLI e de `ask` em português e inglês no primeiro e no último pedido ficaram fora do tempo individual.

A [decomposição posterior](results/bound-costs.json) mostra a contrapartida. O controlo custou 3,30 s no total. Nos 193 pedidos em que a consulta foi dispensada, a redução mediana emparelhada foi de 1 469 ms. Nos outros 204 houve 104 aumentos e a diferença mediana foi de +0,53 ms. Este ensaio usa uma consulta por chamada. Agrupar pedidos ou manter o modelo residente pode mudar o custo relativo.

**Conferência em arquivo.** O [segundo plano](bound-replay-plan.json) aplicou o limite por MCP a cada pedido de oito populações já conhecidas. A [reconstituição](results/bound-replay.json) comparou cada dispensa com a proposta anterior da dupla. Não voltou a carregar os modelos. Nenhuma das 4 542 propostas foi descartada, incluindo os erros preexistentes.

| População | Pedidos | Propostas anteriores | Consultas dispensáveis | Fração |
|---|---:|---:|---:|---:|
| Banking77 | 3 080 | 1 173 | 635 | 20,62% |
| CLINC | 5 500 | 2 406 | 1 080 | 19,64% |
| MInDS-14 PT-PT | 604 | 215 | 106 | 17,55% |
| MInDS-14 EN-US | 563 | 200 | 88 | 15,63% |
| HINT3 Curekart | 991 | 58 | 448 | 45,21% |
| HINT3 Powerplay11 | 983 | 36 | 527 | 53,61% |
| HINT3 Sofmattress | 397 | 12 | 193 | 48,61% |
| Snips | 700 | 442 | 3 | 0,43% |
| **Total** | **12 818** | **4 542** | **3 080** | **24,03%** |

Os 397 pedidos medidos diretamente já estão neste total. Só Sofmattress teve nova medição de latência. Na Snips, poupar três consultas pode não compensar 700 verificações. A comparação serve para medir o custo de reproduzir uma regra de revisão humana. A precisão, os erros e a cobertura dessa regra mantêm-se. Esta análise não acrescenta validação independente nem autoriza promoção. [Conferência local](access-060.md#consulta-opcional-do-segundo-especialista).

### Pedidos com várias intenções em NLU++

**O acordo do trio deixou escapar partes do pedido.** O [ensaio principal](results/nlu-review.json) cobriu os 3 080 pedidos em inglês da [coleção de Casanueva e colaboradores](access-060.md#nlu--pedidos-com-várias-intenções). Cada especialista sugeriu as intenções presentes em pelo menos dois dos seus três exemplos mais próximos. A regra principal só fez uma proposta quando BM25, E5 e MiniLM sugeriram exatamente o mesmo conjunto não vazio.

| Domínio | Pedidos | Propostas | Completas e certas | Erradas | Precisão exata | Cobertura |
|---|---:|---:|---:|---:|---:|---:|
| Banca | 2 071 | 391 | 272 | 119 | 69,57% | 18,88% |
| Hotelaria | 1 009 | 176 | 127 | 49 | 72,16% | 17,44% |
| Total | 3 080 | 567 | 399 | 168 | 70,37% | 18,41% |

Dos 706 pedidos com uma única intenção, o trio acertou em 198 de 216 propostas (91,67%). Nos 2 012 pedidos compostos acertou em 201 de 348 (57,76%). Das 362 frases sem intenção anotada, três receberam uma proposta falsa. As outras 359 ficaram sem proposta e não contam como acertos. Entre os 168 erros houve 163 respostas com alguma parte certa. Em 124 a resposta só continha intenções corretas, mas faltava pelo menos uma.

**Localização das perdas.** Nos pedidos compostos, a união dos primeiros três exemplos de cada método continha todas as intenções em 1 759 de 2 012 casos. Em 1 050 algum desses exemplos apresentava exatamente o conjunto procurado. Mesmo com todas as intenções disponíveis, o trio absteve-se 1 457 vezes e errou 101. Nos outros 253 pedidos faltava pelo menos uma das intenções no conjunto recuperado. São contagens com acesso posterior às referências. Um termo presente numa lista pode também ser irrelevante para o pedido em análise.

**Alternativas no mesmo ensaio.** O [plano](nlu-review-plan.json) incluiu 26 combinações de pesquisa e voto. A tabela mostra o total dos dois domínios. A perda atribui dez unidades a uma proposta errada e uma unidade a cada pedido com intenção anotada que ficou sem resposta.

| Método | Exatas | Erros | Perda | F1 das intenções individuais |
|---|---:|---:|---:|---:|
| BM25 com maioria | 708 | 1 670 | 17 108 | 0,6254 |
| E5 com maioria | 935 | 1 635 | 16 568 | 0,7025 |
| MiniLM com maioria | 942 | 1 637 | 16 553 | 0,7190 |
| MiniLM com o vizinho mais próximo | 999 | 1 715 | 17 219 | 0,7130 |
| E5 com três exemplos unânimes | 168 | 45 | 2 958 | 0,0946 |
| Fusão de três listas e maioria | 1 016 | 1 560 | 15 792 | 0,7362 |
| Maioria entre os três métodos por intenção | 1 020 | 1 424 | 14 546 | 0,7399 |
| Acordo do trio no conjunto completo | 399 | 168 | 3 834 | 0,2511 |
| Abstenção em todos os pedidos | 0 | 0 | 2 718 | 0 |

A maioria por intenção obteve 21 acertos a mais e 291 erros a menos que copiar o exemplo mais próximo do MiniLM. Nos pedidos compostos, porém, caiu de 639 para 606 acertos. Nenhum controlo individual satisfez os limiares. A regra principal falhou os 98% de precisão e os 30% de cobertura nos dois domínios. A repetição de textos ligou transitivamente os dez pares de divisões em cada domínio, deixando uma única unidade para reamostragem. Não há intervalo independente. O [importador](nlu_records.py) conserva 52 diagnósticos, um por regra e domínio. A soma dos domínios não gera uma terceira origem.

**Custo e âmbito.** A construção partilhada demorou 272,02 s com seis processos. A mediana por lote foi 2,33 s nos primeiros seis lotes e 1,91 s nos 766 seguintes. O pico de um processo de cálculo foi 1 188 740 KiB. A etapa de pesquisa, votação e controlo demorou 108,74 s, incluindo 12 320 fusões via MCP com pré-visualização e rasto. A mediana de uma fusão das três listas foi 3,91 ms e o percentil 95 foi 11,89 ms. Nos extremos de cada divisão comparámos também `ask` em português e inglês e a CLI. O [consumidor](../examples/multi_intents.py) manteve os rótulos localmente. Os tempos partilhados não permitem estimar a latência individual de cada alternativa desde a entrada até à resposta.

### Sinais de intenções omitidas

Depois de conhecer os erros de NLU++ fixámos uma [verificação adicional](nlu-cues-plan.json). O [consumidor](../examples/intent_cues.py) procura palavras ou sequências de duas ou três palavras presentes em pelo menos três exemplos de apoio. Exige que uma mesma intenção ocorra em pelo menos 80% desses exemplos e com frequência relativa pelo menos dupla da habitual no catálogo. Para sugerir uma intenção ausente da proposta inicial, exige ainda que pelo menos dois métodos a tenham encontrado entre os seus 16 exemplos. Um pedido sem proposta inicial continua sem proposta.

O [diagnóstico](results/nlu-cues.json) compara acrescentar todas as pistas, exigir a confirmação dos exemplos ou reter para revisão todas as propostas sinalizadas. Usámos o mesmo conjunto, sem novos pedidos aos modelos. A tabela mostra o efeito de acrescentar as intenções confirmadas por exemplos.

| Regra de partida | Exatas antes | Correções | Respostas certas estragadas | Exatas depois | Propostas |
|---|---:|---:|---:|---:|---:|
| Acordo do trio na banca | 272 | 40 | 28 | 284 | 391 |
| Acordo do trio na hotelaria | 127 | 10 | 10 | 127 | 176 |
| Acordo do trio no total | 399 | 50 | 38 | 411 | 567 |
| Maioria por intenção no total | 1 020 | 339 | 146 | 1 213 | 2 444 |

**O critério principal falhou na hotelaria.** Para o acordo do trio exigimos mais correções do que regressões em cada domínio. Das 121 alterações, 50 corrigiram a resposta, 38 introduziram erros e 33 continuaram erradas. Ao enviar as 121 para revisão humana sobraram 361 certas em 446 propostas, ou 80,94% de precisão com 14,48% de cobertura.

O ganho de 193 respostas completas com maioria por intenção é exploratório. A precisão exata passou de 41,73% para 49,63%, com cobertura de 79,35%. O F1 por intenção subiu de 0,7399 para 0,8098. Adicionar todas as pistas sem confirmação deu 1 192 respostas completas. Na hotelaria, a maioria do trio com verificação deu 327 acertos e 304 erros. Aplicar a mesma verificação à votação interna do MiniLM deu 330 acertos e 348 erros. Esta última variante também usou as listas de outros especialistas para confirmar omissões.

A verificação usa fontes correlacionadas. A presença de uma categoria num exemplo não prova que o pedido atual a exija. A pista, as posições e os métodos que a apoiam ficam no consumidor para revisão. Não houve treino de pesos, promoção ou alteração de decisões por defeito. A próxima prova deve testar estas regras já fixas numa origem independente com intenções sobrepostas e medir o custo de revisão.

### Tarefas pendentes em pedidos compostos

Depois de observar omissões em NLU++, verificámos uma questão mais restrita no motor. Quando reconhece várias tarefas e falta um argumento, o que chega ao consumidor? O [ensaio dirigido](compound-plan.json) cruza oito instruções com quatro ficheiros reais do projeto e dois idiomas. Os textos foram lidos sem os executar. Cada pacote passou por pré-visualização, `ask`, `analyze` e CLI. Nas vias estruturadas permitimos resultados parciais para comparar as respostas e fizemos mais 24 chamadas por versão no modo estrito.

| Casos | Antes | Depois |
|---|---|---|
| 24 controlos com pedido completo, pesquisa excluída ou uma negação dentro das aspas | 24 corretos | 24 corretos |
| 16 pesquisas sem termo ou com termos distintos | 16 sucessos indevidos | 16 contagens parciais com diagnóstico |
| 8 pedidos com um termo numa cláusula negada | Quatro esclarecimentos e quatro pesquisas pelo termo errado | Oito pesquisas e contagens corretas |
| 16 pedidos com etiquetas em falta ou limite de passos | 16 parciais com omissões no diagnóstico | 16 parciais com as tarefas por executar identificadas |

O [resultado](results/compound-review.json) passou de 24 para 64 casos conformes em 64. Houve 32 respostas completas e 32 parciais previstas, sem carregar modelos nem gerar texto. A regressão foi concebida com conhecimento das falhas. Não mede a compreensão geral de pedidos compostos nem qualifica um especialista.

Um [controlo adicional por MCP](results/compound-field.json) passou os 12 casos operacionais e os 14 casos de faturas PDF sintéticas. Houve 11 respostas completas, 13 parciais e dois pedidos de esclarecimento. As divergências de um cêntimo, moedas incompatíveis e ajustes duplicados originaram diagnósticos específicos nos dois idiomas. São cenários conhecidos. A [reprodução local](access-060.md#pedidos-compostos-em-português-e-inglês) identifica as fontes.

### Turismo a dois anos

O [piloto](tourism-long-plan.json) prolongou a [prova semestral](#previsão-e-custo-em-turismo) nas primeiras 12 séries mensais e 12 trimestrais da ordem já fixada. A projeção direta pede dois anos de uma vez a `rolling`. Para cada uma das outras nove alternativas o consumidor encadeia quatro chamadas semestrais. Mantém 18 anos de histórico, deslocando a janela com os valores que a própria alternativa previu. A capacidade é o máximo inicial. Os intervalos de previsão posteriores incorporam valores simulados e não têm garantia de calibração.

O [resultado](results/tourism-long.json) separa os primeiros seis meses já pontuados e os 18 meses finais. A tabela mostra o sMAPE médio por série, em percentagem. Quanto menor, melhor. Os tempos somam as chamadas `analyze` para as 12 séries de cada frequência, incluindo transporte. Cada alternativa dispôs do mesmo teto por pedido. A comparação contabiliza as quatro chamadas de cada alternativa recursiva e a única chamada direta.

| Método | Mensal, últimos 18 meses | Mensal, 24 meses | Segundos | Trimestral, últimos 18 meses | Trimestral, 24 meses | Segundos |
|---|---:|---:|---:|---:|---:|---:|
| `rolling` direto | **20,69** | **20,06** | 0,51 | **14,98** | **15,12** | 0,50 |
| `rolling` encadeado | 22,61 | 21,34 | 1,88 | 15,50 | 15,40 | 1,85 |
| `phase` | 22,33 | 21,01 | 3,43 | 16,64 | 16,09 | 3,46 |
| `seasonal_pair` | 24,34 | 23,17 | 2,26 | 17,33 | 17,02 | 2,18 |
| `seasonal_single` | 23,61 | 22,62 | 2,05 | 31,27 | 28,33 | 2,10 |
| Repetição sazonal | 24,02 | 23,22 | 2,03 | 18,23 | 17,34 | 2,15 |

A [recontagem](results/tourism-long-audit.json) confirmou as 216 trajetórias semestrais anteriores e o erro de cada método nos 18 meses seguintes. Permitir pares ganhou à previsão direta em duas séries mensais e cinco trimestrais. A redução média de erro face à direta foi de −3,65 pontos nas mensais e −2,35 nas trimestrais, com intervalos descritivos de 95% de −8,20 a −0,28 e de −7,22 a 1,80. Face a `seasonal_single` nas trimestrais, a redução média de 13,95 pontos inclui quatro vitórias, sete empates e uma derrota. O intervalo foi de −0,26 a 33,79. Apenas numa série mensal a autorização de pares bateu todas as outras estratégias. Em cinco séries mensais e sete trimestrais o seletor manteve uma regra individual nos quatro semestres.

Foram 888 pré-visualizações e 888 execuções estruturadas com verificação da ligação entre previsão e capacidade, 1 776 confirmações por `ask` PT/EN, 20 controlos de risco crítico e 20 verificações de CLI, excluindo o aquecimento. Cada série ficou abaixo de oito segundos dos 300 disponíveis. O piloto usa regras estatísticas, sem carregamentos de modelos ou geração. **Mantém-se a previsão habitual.** O [plano de confirmação](tourism-confirm-plan.json) exclui as 24 séries do piloto. As 610 restantes provêm dos mesmos arquivos. A [reprodução](access-060.md#turismo-a-dois-anos) mantém separadas as duas amostras.

### Confirmação em 610 séries de turismo

A [comparação a dois anos](results/tourism-confirm.json) confirmou a vantagem da previsão direta sobre a estratégia que admite pares. A previsão direta teve o menor erro mensal. Nas trimestrais, `phase` conseguiu o menor erro, com cerca de oito vezes o tempo da direta. Mantemos a previsão direta por defeito. A comparação avalia regras estatísticas de previsão. Outras famílias de modelos exigem provas próprias.

O [plano](tourism-confirm-plan.json) deixou de fora as 24 séries do piloto. Restaram 280 mensais e 330 trimestrais. As mesmas séries tinham sido avaliadas no primeiro semestre. O resultado principal é o sMAPE médio por série, em percentagem, nos meses 7 a 24. Quanto menor, melhor. A tabela inclui também os dois anos completos e os segundos acumulados de `analyze` por estratégia e frequência. A execução direta usa uma chamada por série. Cada outra estratégia usa quatro chamadas semestrais, alimentadas pelas suas próprias previsões. O limite por pedido é igual. Os tempos incluem o transporte e foram medidos com carga concorrente nesta estação.

| Estratégia | Mensal, meses 7–24 | Mensal, 24 meses | Segundos | Trimestral, meses 7–24 | Trimestral, 24 meses | Segundos |
|---|---:|---:|---:|---:|---:|---:|
| `rolling_direct` | 19,81 | 19,42 | 12,75 | 16,46 | 15,83 | 14,98 |
| `rolling` | 20,30 | 19,59 | 50,70 | 16,48 | 15,67 | 57,66 |
| `phase` | 20,87 | 20,12 | 101,63 | 15,85 | 15,14 | 118,42 |
| `seasonal_naive` | 21,63 | 21,25 | 57,57 | 16,50 | 16,10 | 64,27 |
| `seasonal_pair` | 22,91 | 21,86 | 56,42 | 17,31 | 16,51 | 66,59 |
| `seasonal_single` | 23,55 | 22,66 | 56,76 | 19,21 | 18,08 | 66,39 |
| `seasonal_median` | 23,76 | 23,07 | 55,39 | 19,96 | 19,28 | 64,27 |
| `level_transfer` | 33,59 | 30,63 | 55,67 | 25,14 | 22,27 | 65,29 |
| `last` | 38,87 | 40,81 | 57,65 | 29,36 | 31,30 | 66,90 |
| `history_median` | 52,49 | 52,27 | 55,37 | 49,66 | 49,39 | 100,77 |

**Quando ajudou permitir pares?** Face à escolha de uma regra sazonal, a redução média de erro nas trimestrais foi de 1,91 pontos, com intervalo descritivo de 95% de 0,52 a 3,53. Nas mensais foi de 0,64 pontos, com intervalo de −0,10 a 1,48. Face à projeção direta, permitir pares **aumentou** o erro em 3,10 pontos nas mensais (2,05 a 4,29) e 0,85 nas trimestrais (0,07 a 1,72). Os intervalos usam reamostragem emparelhada por série.

A [recontagem](results/tourism-confirm-audit.json) confirmou os 5 490 primeiros semestres das nove estratégias anteriores e os erros médios dos dez métodos nos 18 meses finais. Permitir pares ganhou à direta em 113 das 280 séries mensais e 156 das 330 trimestrais. Ganhou a todas as outras alternativas em 22 e 13 séries, respetivamente. O seletor ficou sempre com uma regra em 122 e 195 séries. Escolheu duas em 609 de 1 120 semestres mensais e 493 de 1 320 semestres trimestrais. A composição mudou 25 e 45 vezes entre semestres consecutivos.

O [ensaio offline](access-060.md#turismo-a-dois-anos) usou a instalação fixada `compound`. Sem contar o aquecimento, verificou 22 570 pré-visualizações e outras tantas execuções estruturadas, 45 140 confirmações por `ask` PT/EN, 20 controlos de recusa por risco crítico e 20 verificações da CLI. Os resultados ligaram a previsão ao cálculo de capacidade, sem carregamentos de modelos ou geração. Nenhuma série excedeu 44 dos 300 segundos disponíveis. As mesmas origens já sustentaram a análise semestral. O ganho de `phase` nas trimestrais merece confirmação externa antes de alterar o encaminhamento.

### Ordem da pesquisa e âmbito das exclusões

Mudar a ordem das tarefas revelou uma limitação adicional. Em «Sem classificar 'verde', procura 'vermelho' e conta as palavras», o planeador anterior prolongava a exclusão até à pesquisa. No exemplo em inglês com «and show the word count», podia dar a contagem como resposta completa. Uma segunda falha ocorria ao escrever uma expressão como «não classifiques» entre aspas simples tipográficas.

O [plano](introsearch-plan.json) repete os 64 casos anteriores e acrescenta quatro variantes nos mesmos quatro ficheiros em PT/EN. A [comparação](results/introsearch-review.json) passou de 72 para 96 casos corretos em 96. Dos 16 pedidos com a pesquisa em primeiro lugar, oito davam um sucesso incompleto e oito pediam esclarecimento. Nas oito pesquisas com uma negação entre aspas tipográficas faltava reconhecer o termo. Os oito controlos de listas de exclusões permaneceram corretos. A nova execução por `ask` produziu 64 respostas completas e 32 parciais esperadas. As respostas coincidiram com a CLI e `analyze` nos campos verificados.

A regra só retoma a pesquisa explícita entre aspas após uma cláusula inicial com «sem» ou «without» e uma vírgula. Preserva as listas de exclusões exercitadas. A [auditoria](access-060.md#ordem-da-pesquisa-e-âmbito-das-exclusões) verifica regressões conhecidas, sem medir a precisão em linguagem livre. Não modifica a escolha dos modelos.

### Reserva de lugares e ordem de consulta

**Pode dispensar-se uma consulta sem perder uma proposta?** No [ensaio com modelos](reserved-check-plan.json) repetimos os 604 pedidos PT e 563 EN de [MInDS-14 com lacunas](#pedidos-falados-com-categorias-ausentes). São transcrições fornecidas pelos autores. Nas cinco rotações por idioma excluímos três intenções do apoio e mantivemos todas as frases normalizadas de cada consulta fora do respetivo índice. Uma etiqueta de teste pode servir de apoio noutra rotação. Não houve descodificação de áudio.

A regra exige oito exemplos distintos, consistentes e unânimes. BM25, E5 e MiniLM têm dois lugares protegidos cada. Se dois exemplos protegidos discordam, nenhuma lista posterior pode salvar a proposta. Testámos três variantes com o mesmo voto e a mesma fusão. A primeira pede sempre as três listas. A segunda pergunta ao [motor](../docs/engine.md#unanimity-with-reserved-places) após BM25 e, quando necessário, após E5. A terceira verifica o conflito no consumidor. Cada variante recalcula os vetores das consultas em lotes até 16, sem reutilização entre variantes. Rodámos a ordem em cada partição.

| Idioma e variante | Propostas | Verificações MCP | Fusões finais | Vetores | Cargas | Tempo de serviço |
|---|---:|---:|---:|---:|---:|---:|
| PT · Completa | 248 | 0 | 604 | 1 208 | 80 | 116,00 s |
| PT · Paragem no MCP | 248 | 1 034 | 348 | 778 | 53 | 82,63 s |
| PT · Paragem no consumidor | 248 | 0 | 348 | 778 | 53 | 76,39 s |
| EN · Completa | 213 | 0 | 563 | 1 126 | 74 | 103,59 s |
| EN · Paragem no MCP | 213 | 953 | 349 | 739 | 51 | 72,11 s |
| EN · Paragem no consumidor | 213 | 0 | 349 | 739 | 51 | 67,44 s |

Na [recontagem](results/reserved-check.json) não houve paragens indevidas nem alterações nas propostas ou nos prefixos calculados, tanto face à variante completa como às listas anteriores. Houve 347 paragens antes do E5 e mais 123 antes do MiniLM. A verificação pelo MCP poupou 50 cargas e 817 vetores face à execução completa. O tempo de serviço desceu 28,77% em PT e 30,39% em EN, 29,53% no conjunto. O consumidor fez a mesma triagem em menos 10,90 s no total. O benefício medido vem de dispensar consultas. Na variante MCP o consumidor conferiu ainda a justificação da paragem e o rasto devolvido pelo motor.

O relógio inclui pesquisa lexical, verificações, pré-visualização, análise, transporte, voto e validação. O arranque do servidor residente, os índices de apoio partilhados e os controlos de paridade ficam fora desse tempo. Cada partição teve 600 s para as três variantes e verificações, incluindo controlos de CLI, pedidos em PT e EN e recusa crítica na primeira partição de cada idioma. Houve carga concorrente na máquina. O p95 dos lotes PT após o primeiro subiu de 1,80 s para 2,19 s com a paragem pelo MCP. Não inferimos latência individual. O pico por árvore de processos ficou até 1 188 628 KiB.

O critério de eficiência passou em ambos os idiomas. As propostas continuam a exigir revisão humana. Preservá-las conserva também os sete erros em português, com 241 acertos em 248 propostas, precisão de 97,18% e cobertura de 41,06%. O inglês mantém 213 acertos em 213 propostas com cobertura de 37,83%. Esta medição reutiliza uma origem conhecida.

**Ordem de consulta.** No [segundo plano](reserved-order-plan.json) testámos se compensa variar a primeira consulta semântica segundo o apoio ao primeiro grupo entre os oito melhores exemplos lexicais. O [consumidor](../examples/reserved_order.py) calcula os conflitos históricos por unidade de custo em Banking77 e usa a taxa global quando há menos de 32 observações no grupo. Em empate prefere o mais barato e depois E5. A ordem da fusão final permanece fixa. O ajuste usa os conflitos das listas históricas, sem treinar os pesos dos modelos. As três populações de transferência ficaram fora do ajuste, embora já tivessem sido avaliadas anteriormente.

| População | Pedidos | Paragens após BM25 | Propostas preservadas | E5 primeiro | MiniLM primeiro | Ordem adaptativa |
|---|---:|---:|---:|---:|---:|---:|
| Banking77 · ajuste | 3 080 | 1 022 | 1 349 | 3 753 | 3 770 | 3 739 |
| CLINC OOS+ | 5 500 | 1 792 | 2 474 | 6 766 | 6 772 | 6 762 |
| MInDS-14 PT | 604 | 174 | 248 | 778 | 786 | 778 |
| MInDS-14 EN | 563 | 173 | 213 | 739 | 738 | 737 |

As últimas três colunas estimam consultas semânticas com preços unitários iguais. O [relatório](results/reserved-order.json) reconstrói as listas existentes, com 22 919 verificações de paragem pelo MCP e zero propostas perdidas em 4 284. Não houve nova inferência. Os 1 167 pedidos MInDS são os mesmos da medição acima. O número de consultas exclui os custos de transporte, agrupamento e cálculo da própria regra.

A taxa global escolheu sempre E5 a preços iguais. A regra adaptativa poupou quatro consultas face ao melhor controlo em CLINC e uma em inglês. Empatou em português e falhou o requisito de ganho estrito nas três transferências. Com preços hipotéticos E5/MiniLM de 1/2 ou 2/1, a regra escolheu sempre o mais barato primeiro, sem ganho adicional. Mantemos a ordem configurada e o modelo por defeito.

### Rasto dos alinhamentos com medidas

O [plano](alignment-trace-plan.json) repetiu 36 condições da [prova de medidas](#controlo-de-medidas-em-traduções-bilingues) e quatro controlos de revisão de registos. São seis configurações por origem e vista. E5, MiniLM e o consenso foram usados com e sem verificação de quantidades, primeiro sobre os dados originais e depois sobre os alterados, alternando a ordem por bloco. Mantivemos os conjuntos de dados, os pesos, os pedidos e os orçamentos por configuração. Os [ficheiros de acesso](access-060.md#rasto-dos-alinhamentos-com-medidas) descrevem a repetição.

O [avaliador](alignment_trace_score.py) reconstruiu os lotes por origem e função a partir das linhas dos dois ficheiros. Conferiu as revisões dos codificadores, os intervalos e a contagem de fragmentos, as dependências da segunda opinião, os identificadores das operações e as ligações ao resultado. Os offsets foram ainda confrontados com os textos no momento da execução. Na abstenção, conferiu o motivo, as tentativas e os passos cobrados e exigiu ausência de resultado e evidência positiva.

| Origem | Chamadas | Entregas com rasto | Abstenções | Ligações | Cargas | Mediana | p95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Global-MMLU | 36 | 36 | 0 | 1 707 | 96 | 5,64 s | 11,39 s |
| FLORES | 12 | 12 | 0 | 308 | 32 | 3,82 s | 7,51 s |
| EAC | 12 | 12 | 0 | 96 | 32 | 3,21 s | 6,34 s |
| Contabilidade · controlo | 4 | 3 | 1 | 30 | 36 | 22,25 s | 23,01 s |

Nos [resultados](results/alignment-trace.json), as 63 entregas passaram a verificação de rasto. A recusa por suporte insuficiente foi explícita. As 64 chamadas principais usaram 736 passos e 454,86 s somados. O pico foi de 1 188 452 KiB por árvore de processos. A mediana e o p95 por chamada foram 5,57 s e 14,32 s, com o p95 na posição de ordem arredondada para cima. Três sessões decorreram em paralelo com outra prova. Os tempos excluem controlos, pré-visualização e paridade. Os seis blocos ficaram abaixo de 1 200 s cada, incluindo esses custos. As nove repetições por CLI e pedidos em português e inglês confirmaram os resultados e os nós de evidência. Houve 64 recusas por risco crítico, 64 por limite de passos e 12 por referências revogadas, sem carregamentos.

**A igualdade estrita falhou em seis chamadas.** O avaliador compara também o detalhe das verificações de quantidades. O [diagnóstico posterior](results/alignment-trace-diff.json) executou as duas versões dessa regra sobre as mesmas 1 136 propostas das 30 chamadas com controlo de medidas por linha. A versão anterior pôde comparar 848 propostas e a versão atual 854. A diferença está nas contagens de comprimentos comparáveis no terceiro bloco do Global-MMLU. As seis ocorrências podem repetir o mesmo par em vários métodos ou vistas. Os conflitos, as 2 141 ligações finais, as oito sugestões e os motivos permaneceram iguais. O resultado original continua marcado como falhado.

Esta repetição mede a estrutura do rasto em dados já conhecidos. As ligações repetidas não são acertos independentes. As 90 medições históricas de alinhamento sem contagem explícita de rasto mantêm o valor desconhecido. Há agora provas novas para 36 dessas condições. Não houve promoção.

### Transferência do E5 centrado em três aplicações

O [plano](center-transfer-plan.json) fixou o E5 centrado antes de obter previsões nos novos catálogos. A escolha veio dos resultados já conhecidos de [outras aplicações](results/priced-pairs.json). Usámos 160 mensagens por aplicação, metade com instrução em português e metade em inglês. Nas listas parciais substituímos 32 das 160 traduções por distratores. São variantes dos mesmos casos. A análise testa o alinhamento de frases curtas de inglês para português. Não avalia a geração de traduções.

Cada célula mostra **acertos/propostas · perda**. Um par errado custa dez e omitir uma ligação disponível custa um. A última coluna indica o menor custo entre as nove configurações com modelos, a regra lexical e a recusa total.

| Aplicação e lista | E5 centrado | MiniLM centrado | Atribuição global | Adaptativo | Menor perda |
|---|---:|---:|---:|---:|---|
| GRUB completa | 154/154 · 6 | 148/148 · 12 | 153/153 · 7 | 154/154 · 6 | Cascata · 5 |
| GRUB parcial | 122/122 · 6 | 118/119 · 20 | 122/122 · 6 | 124/124 · 4 | Adaptativo · 4 |
| Impressoras completa | 135/136 · 34 | 117/122 · 88 | 131/133 · 47 | 131/134 · 56 | E5 centrado · 34 |
| Impressoras parcial | 106/110 · 62 | 94/107 · 157 | 101/105 · 65 | 102/106 · 64 | E5 centrado · 62 |
| GWeather completa | 152/154 · 26 | 149/149 · 11 | 154/155 · 15 | 154/155 · 15 | MiniLM centrado · 11 |
| GWeather parcial | 123/127 · 44 | 118/119 · 20 | 122/125 · 34 | 123/126 · 33 | MiniLM centrado · 20 |

Nos [resultados completos](results/center-transfer.json), centrar o E5 baixou a perda de 150 para 66, com 441 acertos em 444 propostas (99,32% de precisão e 92,50% de cobertura). A atribuição global perdeu 69 e a equipa adaptativa 77. Com faltas, o E5 centrado acertou 351 de 359 propostas (97,77% e 74,79% de cobertura). Sete dos oito erros ocorreram nas 96 mensagens sem tradução disponível. A equipa adaptativa acertou 349 de 356 (98,03% e 74,17% de cobertura). Falhou os 98% nas impressoras e no GWeather. O consenso evitou todos os erros, com apenas 267 propostas nas listas completas e 214 nas parciais.

A [recontagem independente](results/center-audit.json) comparou os conjuntos de mensagens. Com faltas, face ao E5 centrado, o modo adaptativo recuperou 13 acertos e perdeu 15. Evitou cinco erros e introduziu quatro. Ambos erraram em três mensagens. Só um acerto da equipa escapou às quatro configurações individuais. A perda caiu de 112 para 101. Os tempos somados dos seis pedidos passaram de 24,20 para 48,68 segundos e os carregamentos de 12 para 24. Nas listas completas foram 24,78 e 48,62 segundos. Os picos registados ficaram perto de 1 161 MiB. A execução concorrente limita a comparação de tempos.

Só a lista completa das impressoras satisfez todos os critérios da hipótese principal. Para passar, o E5 centrado teria de superar todos os controlos em cada lista com pelo menos 98% de precisão, 50% de cobertura e perda por mensagem até 0,50. Mantemos a seleção atual. As 108 pré-visualizações, 108 execuções, 324 recusas esperadas e 24 verificações de paridade passaram nos limites da [observação local](access-060.md#transferência-do-e5-centrado-para-outros-catálogos). A prova suplementar conserva o protocolo v1.

### Comparação de tabelas de fusos horários

Um consumidor local avaliou a migração de `zone.tab` para `zone1970.tab`. Usou [os ficheiros publicados no sistema](access-060.md#tabelas-de-fusos-horários-por-referências-locais) e dez exportações regionais. Há uma origem e os subconjuntos sobrepõem-se à tabela completa. Comparamos o [pacote anterior](results/zone-runtimecheck.json) e o [pacote corrigido](results/zone-lineproof.json) em duas execuções sucessivas na mesma máquina. Cada pedido teve dois passos disponíveis, 20 segundos, uma thread e 1 024 MiB. Cada grupo de pedidos teve 120 segundos.

| Tarefa por percurso | Anterior | Corrigido | Critério de acerto |
|---|---:|---:|---|
| Contar linhas, palavras e caracteres | 11/11 | 11/11 | Três contagens certas |
| Procurar uma expressão literal | 11/11 | 11/11 | Todas as ocorrências com linha, coluna e excerto |
| Comparar a tabela antiga com a atual | 11/11 | 11/11 | Edições com posições válidas e reconstrução integral |
| Diagnóstico sem a quebra final | 0/11 | 11/11 | Zero diferenças de conteúdo |

A tabela completa mais recente contém 375 linhas, 2 092 palavras e 17 536 caracteres. A comparação encontrou 81 blocos de alterações. A [segunda verificação](results/zone-replay.json) aplicou as edições nos dois sentidos. Confirmou as posições das pesquisas e as contagens. Encontrar zero ocorrências na exportação do Ártico era correto. A exportação contém só o cabeçalho. A comparação entre tabelas da Austrália devolveu zero diferenças.

Em cada versão houve 44 pré-visualizações, 44 chamadas estruturadas e 88 pedidos em linguagem natural divididos entre português e inglês. Os três percursos devolveram resultados iguais, incluindo os erros antigos. Também houve quatro verificações por CLI e 99 recusas previstas por versão. As 33 tarefas principais demoraram em conjunto 105,1 ms por `analyze`, 105,3 ms em português e 103,7 ms em inglês na versão corrigida. São tempos das chamadas MCP a um serviço já iniciado, sem a preparação de ficheiros nem as verificações externas. O pico observado foi 62 044 KiB. As recusas e as verificações de CLI entram no tempo total do caso. Os mecanismos de comparação não garantem o menor número possível de edições.

As 18 medições principais passaram a auditoria individual. As seis medições do diagnóstico partilham as mesmas fontes e continuam separadas. A presença de dois pacotes diferentes impede contar a correção como vitória de uma equipa na mesma instalação. O [quadro por família](readiness.md#quantos-contratos-têm-evidência-por-família) passa a incluir oito contratos por `ask` e seis com pelo menos uma auditoria individual aprovada. Nenhum modelo foi carregado para estes pedidos.

Num [teste gerado separado](results/line-endings.json), o [diagnóstico de terminações](line_endings.py) percorreu seis separadores internos em cada texto e sete escolhas de terminação por lado. Inclui LF, CRLF, CR, U+2028, U+2029, U+0085 e a opção de omitir o último terminador. Houve 1 764 ensaios de igualdade, outros tantos de inserção de uma linha vazia e outros tantos de substituição, com texto em português e japonês. Cada ensaio comparou texto direto e ficheiros autorizados e reconstruiu ambos os lados. As 10 584 chamadas locais passaram. Algumas combinações de linhas vazias repetem o mesmo conteúdo. São verificações internas, fora do registo de medições reais.

### Seleção de catálogos para uso offline

O [consumidor](../examples/catalog_pack.py) planeou o transporte de [oito catálogos locais](access-060.md#planeamento-de-pacotes-de-catálogos-iso). Cada ficheiro ocupa um número inteiro de blocos de 1 KiB e o seu valor corresponde ao número de entradas JSON. Entradas de ficheiros diferentes contam em separado. O objetivo é transportar o maior número de entradas. Os ficheiros são reais. Os orçamentos e as duas lacunas de inventário em cada caso foram construídos para esta prova. Trata-se de uma única origem, com muita sobreposição. A prova suplementar conserva o protocolo v1.

O [plano](catalog-pack-plan.json) fixou quatro decisões em sequência. Primeiro recuperam-se os dois tamanhos a partir da média e da diferença. A forma escrita começa com a média em decimal. A decisão seguinte escolhe o conjunto de ficheiros. As duas últimas verificam o mesmo conjunto no orçamento dado e com um bloco a menos do que o utilizado. A segunda deve provar a impossibilidade de manter esse conjunto. Pode existir outra seleção válida nesse limite.

Na [compilação anterior](results/catalog-lineproof.json), o percurso estruturado recuperou 8/8 pares e as perguntas em português e inglês 0/8 cada. As 16 respostas erradas tinham um certificado de substituição na matriz que o motor interpretara. Não verificavam as equações originais. A auditoria registou zero verificações válidas nesses dois grupos. O consumidor interrompeu o controlo anterior depois da primeira etapa.

Na [compilação corrigida](results/catalog-equationcheck.json), os três percursos recuperaram todos os pares e produziram a mesma seleção ótima nos oito cenários. O controlo ordena por entradas por bloco e aceita cada ficheiro se ainda couber. O [auditor](catalog_records.py) enumerou os 256 subconjuntos, reconstruiu o custo de cada seleção e verificou os limites.

| Limite em KiB | Usados | Entradas pela regra de densidade | Entradas pelo MCP | Ótimo por enumeração |
|---:|---:|---:|---:|---:|
| 32 | 30 | 324 | 341 | 341 |
| 64 | 61 | 780 | 780 | 780 |
| 96 | 89 | 1 037 | 1 037 | 1 037 |
| 128 | 125 | 1 255 | 1 255 | 1 255 |
| 512 | 512 | 1 286 | 5 339 | 5 339 |
| 896 | 892 | 6 332 | 8 410 | 8 410 |
| 1 024 | 988 | 6 332 | 9 209 | 9 209 |
| 1 440 | 1 432 | 14 006 | 14 006 | 14 006 |

O servidor elevou os pedidos de risco normal para crítico. As 96 decisões aceites em 24 execuções completas tiveram verificação independente, rastos e resultados corretos. As 32 pré-visualizações e os quatro controlos CLI passaram. As 96 recusas previstas abrangem exclusão, orçamento de um passo, dados contraditórios e produtos de variáveis. A observação registou zero carregamentos de modelos, geração ou eventos de rede proibidos nas superfícies medidas.

Para 32 chamadas por percurso, os tempos totais foram 4,699 s por pedido estruturado, 4,617 s em português e 4,561 s em inglês. Os p95 por chamada foram 263,1 ms, 290,1 ms e 252,4 ms, respetivamente. A árvore de cálculo atingiu 98 536 KiB. Os controlos e a execução nos três percursos demoraram até 2,696 s por cenário. Os custos do auditor externo e da regra de densidade não fazem parte das chamadas. A prova mede a exatidão da seleção para o mesmo espaço disponível. Não demonstra uma vantagem de velocidade nem qualifica uma equipa de modelos.

### Seleção de páginas em manuais PDF

O pedido estruturado `read_page` com o número no texto podia mostrar a página certa no plano e executar a primeira página por omissão. O [plano suplementar](page-scope-plan.json) fixa as duas compilações, as versões dos instrumentos, os três documentos públicos e os pedidos. O [avaliador](page_scope.py) seleciona, em cada terço após a capa, a primeira página com uma palavra ASCII de pelo menos seis letras que não aparece noutra página, segundo o Poppler. Em cada leitura verifica o número, o rasto e essa palavra na saída do PDFium. A contagem tem como referência `pdfinfo`.

| Pedido por MCP | [Anterior](results/page-equationcheck.json) | [Corrigido](results/page-pagelimits.json) |
|---|---:|---:|
| Leitura estruturada com número no texto, PT e EN | 0/18 | 18/18 |
| Leitura automática por `ask`, PT e EN | 18/18 | 18/18 |
| Total de páginas, ambas as interfaces e idiomas | 12/12 | 12/12 |

As 18 respostas estruturadas incorretas indicavam sempre a página 1 e traziam evidência dessa página. Os nove alvos são os mesmos nas quatro variantes. Os três totais são 38, 314 e 4 páginas. A métrica testa localização e presença de uma palavra distintiva. Não avalia a transcrição completa, a ordem de leitura ou a fidelidade de tabelas.

Cada versão usou o mesmo limite de quatro passos, uma thread, 2 048 MiB e 60 segundos por pedido. A mediana das 36 leituras passou de 63,7 para 72,2 ms, com máximos de 115,5 e 101,7 ms. O conteúdo efetivamente processado mudou. O maior pico observado na árvore do trabalhador foi de 72 008 KiB. As 48 chamadas principais por versão decorreram com OCR excluído, sem modelos e sem geração. Em cada versão houve ainda 12 pré-visualizações, seis conferências por CLI, 27 recusas por exclusão ou acesso inválido, três pesquisas sem ocorrências numa página escolhida e dois controlos numa digitalização sintética. A leitura da digitalização só teve sucesso com autorização para usar o Tesseract.

Nos dois documentos acima de 30 páginas, a tentativa de pesquisar o documento inteiro deu origem a três e duas leituras no pacote anterior. O pacote corrigido pediu esclarecimento após uma leitura em cada documento. Nenhuma versão afirmou ausência em todo o documento. Os dois servidores de cada execução ficaram sem rotas externas. O observador e a pesquisa de marcadores cobrem os canais instrumentados.

O [registo](page_scope_records.py) conserva oito diagnósticos da versão anterior e oito avaliações do pacote corrigido. São duas capacidades, duas interfaces e dois idiomas sobre os mesmos documentos. Os oito resultados atuais passaram a auditoria individual. Não há demonstração de ganho de uma equipa nem extrapolação para documentos inéditos.

### Apoio técnico com poucos exemplos por categoria

O [plano suplementar](support-transfer-plan.json) fixou os dados, o [consumidor](../examples/support_vote.py) e o [avaliador](support_transfer.py) antes das execuções. São dois serviços de uma família de dados, [Ask Ubuntu e Web Applications](access-060.md#apoio-técnico-com-poucos-exemplos-por-categoria). O primeiro tem 50 exemplos de apoio em quatro categorias e 109 pedidos de teste, incluindo cinco sem categoria. O segundo tem 28 exemplos em sete categorias e 59 pedidos de teste, quatro sem categoria. Nenhum texto de teste coincidia com um exemplo após normalização de espaços e maiúsculas. A verificação sem repetições usa, portanto, os mesmos casos.

O [relatório](results/support-transfer.json) mede o custo de uma proposta errada como dez omissões de pedidos suportados. Recusar um pedido sem categoria custa zero. Para passar, a regra precisa de pelo menos 98% de precisão, 30% de cobertura e perda inferior à de recusar tudo. A hipótese principal era que a dupla BM25 e E5 com três votos superaria os três métodos individuais. A dupla combina posições por fusão recíproca. O método adaptativo consulta primeiro o BM25, pára na unanimidade e, nos restantes casos, recusa um consenso da dupla que contradiga a maioria inicial.

| Serviço e votos | Método | Acertos / propostas | Precisão | Cobertura | Perda | Consultas semânticas | Segundos por ensaio |
|---|---|---:|---:|---:|---:|---:|---:|
| Ask Ubuntu · 8 | BM25 | 24/24 | 100% | 22,02% | 80 | 0 | 0,004 |
| | E5 | 45/46 | 97,83% | 42,20% | 69 | 109 | 23,84 |
| | MiniLM | 74/79 | 93,67% | 72,48% | 77 | 109 | 22,81 |
| | Dupla | 36/36 | 100% | 33,03% | 68 | 109 | 28,16 |
| | Adaptativo | 39/39 | 100% | 35,78% | 65 | 85 | 21,43 |
| Ask Ubuntu · 3 | BM25 | 62/65 | 95,38% | 59,63% | 70 | 0 | 0,003 |
| | E5 | 80/85 | 94,12% | 77,98% | 70 | 109 | 23,37 |
| | MiniLM | 88/97 | 90,72% | 88,99% | 102 | 109 | 23,53 |
| | Dupla | 80/87 | 91,95% | 79,82% | 89 | 109 | 29,17 |
| | Adaptativo | 82/89 | 92,13% | 81,65% | 87 | 44 | 22,54 |
| Web Applications · 3 | BM25 | 22/23 | 95,65% | 38,98% | 42 | 0 | 0,002 |
| | E5 | 37/39 | 94,87% | 66,10% | 37 | 59 | 14,15 |
| | MiniLM | 33/34 | 97,06% | 57,63% | 32 | 59 | 13,84 |
| | Dupla | 32/34 | 94,12% | 57,63% | 42 | 59 | 19,07 |
| | Adaptativo | 31/34 | 91,18% | 57,63% | 52 | 36 | 18,16 |

**Quando é impossível propor uma categoria.** Em Web Applications havia 1, 2, 2, 3, 6, 7 e 7 exemplos distintos por categoria. Com oito votos, as cinco variantes abstiveram-se em todos os 59 pedidos antes de abrir servidores ou chamar fornecedores. A cobertura foi zero e a precisão ficou indefinida. A perda foi de 55 por variante. Estes controlos ficam fora do registo de inferências. Com três votos, apenas quatro categorias podiam atingir unanimidade.

**Resultado principal.** Todas as variantes de três votos falharam a precisão. Em Web Applications a dupla recuperou um acerto do E5 e perdeu seis. A poupança por pedido face ao E5 teve intervalo de 95% de −0,160 a −0,037 unidades. Em Ask Ubuntu recuperou seis acertos e perdeu seis. O intervalo foi de −0,574 a 0,011. As 2 000 reamostragens por categoria são descritivas, com poucos grupos. A alternativa adaptativa de três votos poupou consultas nos dois serviços, mas em Web Applications acrescentou um erro e perdeu um acerto.

**Resultado secundário.** No Ask Ubuntu com oito votos o método adaptativo evitou 24 consultas ao E5 e passou de sete lotes de pedidos para seis. Ganhou três acertos face à dupla fixa. O intervalo de poupança de 0 a 0,045 inclui zero. A [recontagem pela CLI](results/support-decision.json) escolheu esta regra para revisão humana e recusou todas as opções em Web Applications. A escolha usa os resultados observados e não mede a eficácia de um seletor em pedidos novos. Os 39 acertos dizem respeito a 35,78% dos pedidos de um único serviço.

**Orçamento e controlo.** Cada ensaio teve 240 segundos, até dois processos de inferência em paralelo, uma thread e 3 500 MiB por pedido de vetorização. Cada fusão tinha limite de 2 048 MiB. Os pedidos tiveram um passo e até 60 segundos. O tempo por ensaio inclui criação do índice, arranque e controlos de paridade, com 16 textos por lote no máximo. A coluna de consultas conta os textos de teste enviados ao codificador na execução principal. As chamadas de controlo são adicionais. No conjunto, o observador contou 30 servidores, 60 chamadas CLI e 250 processos de inferência sem eventos de rede observados. O BM25 correu localmente. O [registo](support_records.py) contém 24 medições conjuntas com o consumidor e seis de referência, com os pedidos suportados e sem categoria em registos separados. As chamadas de paridade por `ask` verificam vetorização e fusão nas duas línguas. A classificação final pertence ao consumidor e as perguntas são em inglês. Nenhuma regra foi promovida.

### Escolha da operação de intenção

A [prova original MASSIVE](#massive--intenção-em-português-e-inglês) usou uma formulação fixa por idioma nas verificações da interface. Quando se pedia «Classifica a intenção» ou «Classify the intent», o planeador podia escolher a classificação temática. A primeira operação permite abstenção e a segunda devolve pontuações temáticas. A primeira alternativa temática não equivale a uma intenção aceite.

O [plano](intent-route-plan.json) fixa doze formulações por idioma, incluindo três em que o pedido está entre aspas. Para cada idioma, o [avaliador](intent_route.py) usa a ordem original dos pedidos e escolhe os quatro primeiros acertos, os quatro primeiros erros, duas abstenções sobre pedidos com categoria e duas sobre pedidos sem categoria. Os enunciados de teste são dados. Nenhuma das ações descritas foi executada. As formulações foram preparadas durante a correção. A composição da amostra depende dos resultados anteriores e impede estimar a precisão geral.

| Versão e idioma | Selecionou intenção | Escolheu tema | Pediu esclarecimento |
|---|---:|---:|---:|
| [Anterior](results/route-pagelimits.json) · PT | 1 | 5 | 6 |
| Anterior · EN | 1 | 4 | 7 |
| [Corrigida](results/route-intentroute.json) · PT | 12 | 0 | 0 |
| Corrigida · EN | 12 | 0 | 0 |

O pacote anterior participou apenas na pré-visualização. As duas versões preservaram a operação temática nos dois controlos explícitos. As pré-visualizações não carregaram pesos. Na compilação corrigida, três controlos por idioma confirmaram que o motor não iniciou inferência quando faltava o texto, quando os textos se contradiziam ou quando a operação estava excluída.

**Resultados reais com pesos.** Em 24 de 24 casos, `ask` e `analyze` produziram os mesmos rótulos, pontuações, margens e decisões. A CLI coincidiu no primeiro caso de cada idioma. Houve oito acertos, oito erros e oito abstenções, tal como nos casos escolhidos do ensaio anterior. Em cada idioma foram aceites oito propostas em doze, quatro corretas. As [medições diretas](intent_records.py) são quatro diagnósticos, um por idioma e interface. Os resultados da classificação de intenção no ensaio completo continuam a ser **22/40 em PT e 18/26 em EN**. A correção evita que se responda a outra pergunta. A validação estrutural não deteta um erro semântico se a escolha for coerente com as pontuações.

O orçamento por chamada foi um passo, 60 segundos, uma thread e 3 072 MiB. A mediana por chamada foi 1,020 s em PT e 1,005 s em EN por `ask`, 1,024 s em PT e 0,987 s em EN por `analyze`. O pico observado foi 1 146 900 KiB na árvore do trabalhador. O observador confirmou 50 processos de inferência, incluindo a paridade CLI, sem pedidos de rede observados. Não houve alteração de perfil.

### Direção da verificação de afirmações

Na [prova fixada](claim-scope-plan.json), a [versão anterior](results/claim-intentroute.json) devolvia a afirmação no campo da evidência em todos os 12 pedidos que citavam primeiro a evidência. A [nova versão](results/claim-claimscope.json) identificou a passagem certa nos 24 pedidos e manteve as 12 respostas que já respeitavam a ordem. Os resultados completos coincidiram com os de `analyze` com campos separados, incluindo as pontuações. A CLI reproduziu o primeiro caso de cada idioma. Doze controlos de campos em conflito ou operação excluída terminaram sem inferência.

O ensaio parte de seis frases das páginas 7 a 9 do manual do Speex. Para cada frase criei uma afirmação apoiada pelo excerto e outra contradita. A prova em português usa paráfrases minhas. Alternei a ordem das citações dentro de cada par e equilibrei a ordem entre os dois tipos de relação. Uma resposta neutra conta como ausência de decisão.

| Idioma | Decisões | Cobertura | Acertos | Precisão |
|---|---:|---:|---:|---:|
| Inglês | 10/12 | 83,3% | 9/10 | 90,0% |
| Português | 11/12 | 91,7% | 9/11 | 81,8% |

Os três erros ocorreram no excerto sobre a ativação implícita da deteção de voz em VBR. As três respostas neutras ocorreram na pergunta sobre o limite de qualidade. O formato correto dos dados permite localizar estes erros. A amostra tem uma única origem, sem avaliação independente das paráfrases. Os quatro registos são diagnósticos. Nenhum autoriza decisões automáticas nem mede a veracidade de factos externos.


### Custo de uma recusa por conflito

A [repetição com dois especialistas](claim_cost.py) combinou mMARCO e MiniLM NLI em dois idiomas. A afirmação sobre perda de fidelidade recebeu duas passagens, uma sobre o efeito do ruído e outra sobre a compressão. O texto veio da mesma amostra do manual. O controlo é uma regressão após diagnóstico e fica fora da contagem de medições independentes.

Em inglês, no modo adaptativo, as duas verificações discordaram. A [versão anterior](results/claim-cost-claimscope.json) registou os três passos cobrados na falha, mas devolveu a lista de execução vazia, um número desconhecido de carregamentos e nenhum pico de memória em `analyze`. A [versão corrigida](results/claim-cost-claimcost.json) contabilizou uma ordenação e duas verificações, com três carregamentos e pico de 1 188 436 KiB. A recusa estrita não divulgou a consulta, a afirmação ou as passagens. No modo de contraste, faltou evidência suficiente. Em português, os dois modos entregaram a passagem correta. As decisões coincidiram nos dois pacotes, por `ask` e `analyze`.

O ganho demonstrado foi a recuperação da medição de custo quando há conflito. A amostra de quatro combinações não permite escolher o melhor método de verificação.


### Quando compensa uma segunda opinião

A [análise retrospetiva](results/selective-review.json) reconstituiu nove pares de experiências guardadas e verificou as respostas da [CLI](../docs/operations.md#replay-selective-review) contra uma simulação caso a caso. Avaliei três regras. A primeira entrega ao segundo método os casos sem resposta. A segunda consulta-o nos casos aceites pelo primeiro e adota o novo resultado, incluindo recusas. A terceira só mantém a primeira escolha se a segunda coincidir. Cada erro custa dez omissões. Os [recibos e comandos](access-060.md#segunda-opinião-sobre-decisões-guardadas) permitem repetir a análise sem inferência.

**R03, verificação de afirmações.** Em 188 casos com justificação anotada, a primeira frase de BM25 continha uma justificação completa em 68. Mesmo nesses 68, o NLI acertou em 29, errou em oito e foi neutro em 31. Entre as primeiras 16 frases havia uma justificação completa em 128 casos. Em 126 bastava uma frase. Uma lista maior recuperou material útil, mas o reordenador e o verificador juntos só entregaram 22 vereditos corretos com justificação completa. Os registos não permitem atribuir cada falha da equipa a um dos dois modelos.

| Regra nos 188 casos anotados | Consultas à equipa | Acertos / decisões | Acertos fundamentados | Perda |
|---|---:|---:|---:|---:|
| Só primeira frase | 0 | 54/84 | 29 | 404 |
| Só equipa | 188 | 47/73 | 22 | 375 |
| Equipa nas recusas | 104 | 72/113 | 32 | 485 |
| Substituição nas aceitações | 84 | 29/44 | 19 | 294 |
| Exigir concordância | 84 | 28/42 | 17 | 286 |
| Recusar tudo | 0 | 0/0 | 0 | 188 |

A concordância refere-se ao veredito e conserva a justificação da primeira escolha. Os dois métodos usam o mesmo NLI. Em 14 dos 42 acordos anotados ambos erraram. Nos 112 casos sem justificação anotada, a regra fez outras 13 propostas. Para manter a comparação com o avaliador original, a CLI conta essas 13 como erros na população completa de 300. A tabela isola os casos com referência. Nenhum destes resultados certifica uma afirmação para uso crítico.

**Pesquisa de passagens.** Se o primeiro voto é de BM25, confirmar pelo resultado da fusão de BM25 com um codificador volta a dar peso à primeira opinião. Comparei esse procedimento com exigir que o codificador, isoladamente, escolhesse a mesma passagem de BM25. Em ambos os casos um empate no primeiro lugar leva à recusa. A tabela apresenta acertos sobre decisões e a perda total em cada população. As contas usam os mesmos votos recolhidos nos ensaios originais.

| Prova | Codificador | Confirmação por fusão | Perda | Votos separados | Perda |
|---|---|---:|---:|---:|---:|
| SciQ · 887 | E5 | 772/798 | 349 | 747/762 | 275 |
| SciQ · 887 | MiniLM | 751/780 | 397 | 684/704 | 383 |
| Belebele PT · 48 | E5 | 31/37 | 71 | 30/30 | 18 |
| Belebele EN · 48 | E5 | 35/39 | 49 | 35/35 | 13 |
| Belebele PT · 48 | MiniLM | 31/35 | 53 | 30/30 | 18 |
| Belebele EN · 48 | MiniLM | 34/39 | 59 | 32/33 | 25 |

No SciQ, a alternativa com E5 separado evitou 11 erros e omitiu mais 25 acertos. As 36 omissões adicionais compensam se o custo de um erro exceder 36/11 omissões. A poupança média por caso ao preço dez foi 0,083, com intervalo descritivo de 95% de 0,023 a 0,157. Com MiniLM o intervalo foi de −0,042 a 0,082. Em 45 perguntas de SciQ falharam tanto BM25 como E5. Apenas 15 tinham a mesma resposta errada. Uma matriz que conte apenas acertos e erros não permite inferir isso.

A regra separada com E5 reproduziu as 747 decisões certas entre 762 propostas do [ensaio anterior](#confirmação-em-perguntas-de-ciências). Fez ainda 23 propostas nas 113 perguntas sem referência, contra 49 por fusão. Não se pode garantir 98% sobre o conjunto completo. Em Belebele as duas línguas partilham as 48 origens e a resposta correta estava sempre na lista. Também aqui foram reutilizados casos conhecidos.

A simulação soma tempos das chamadas antigas, excluindo preparação comum e sem atribuir um tempo de inferência próprio aos votos extraídos. Os percursos simulados respeitaram os limites de passos e de tempo na soma por pedido. Falta medir a latência do percurso completo numa aplicação nova. O motor já permite a confirmação separada com `retrieval_support_limit=1`. Não alterei a configuração por defeito nem acrescentei estes casos ao registo como observações novas.

A [conferência do pacote instalado](results/review-gate-replay.json) reproduziu as 1 096 escolhas e recusas ao aplicar a regra de apoio lexical de limite um aos votos de E5 e BM25 guardados. No SciQ houve 785 propostas e 215 recusas. Em Belebele houve 30 propostas e 18 recusas em português, 35 propostas e 13 recusas em inglês. Esta conferência inclui os casos sem referência. Compara posições e recusas, sem atribuir acertos a esses casos.

### Pesquisa de ajuda com páginas em falta

Um [leitor local](../examples/help_search.py) pediu ao MCP que ordenasse passagens da documentação GNOME. O [plano](desk-help-plan.json) fixou 48 temas de 107 elegíveis num índice de 121 páginas. Os títulos originais servem de consultas. Para cada tema e idioma reconstruímos o índice duas vezes, com a página e sem ela. O consumidor enviou as oito melhores passagens por ordem de catálogo. Manteve a chave da página local. O avaliador exigiu a página exata, mesmo quando outra também pudesse ser útil. Os idiomas partilham temas e contam como uma origem.

**Resultados em 48 temas por idioma.** As primeiras colunas mostram acertos por sugestão feita com a página presente. A coluna seguinte conta propostas erradas quando a página falta. A perda soma as duas condições, com dez pontos por erro e um por omissão de uma página presente. Valores menores são melhores.

| Método | PT | EN | Propostas sem página PT / EN | Perda PT / EN |
|---|---:|---:|---:|---:|
| BM25 | 29/48 | 32/48 | 48 / 48 | 670 / 640 |
| Fusão de BM25 e E5 | 35/44 | 39/45 | 44 / 42 | 534 / 483 |
| E5 isolado, por reprodução dos votos | 36/48 | 43/48 | 48 / 48 | 600 / 530 |
| BM25 confirmado pela fusão, por reprodução | 28/35 | 31/36 | 25 / 26 | 333 / 322 |
| BM25 confirmado pelo E5 em separado | 26/31 | 31/32 | 16 / 17 | 227 / 196 |
| Recusar sempre | — | — | 0 / 0 | 48 / 48 |

A confirmação separada atingiu **83,87%** de precisão e **64,58%** de cobertura em PT e **96,88%** e **66,67%** em EN. Cumpriu o mínimo de cobertura. Falhou a precisão de 98%, a recusa obrigatória quando falta a página e a comparação com todos os controlos. A perda adicional por tema face à recusa sistemática foi 3,73 em PT e 3,08 em EN. Os intervalos descritivos de 2 000 reamostragens emparelhadas foram [1,92, 5,67] e [1,67, 4,63]. Esta distribuição dá o mesmo peso às duas condições. A frequência real de páginas ausentes é desconhecida.

A página certa chegou à lista em 45/48 pesquisas PT e 47/48 EN. Numa decomposição posterior dos seis erros com a página presente, **cinco ocorreram com a página correta entre as oito candidatas**. Nos quatro casos de falha do índice houve um erro em PT e três abstenções. Alargar a lista só pode resolver diretamente uma parte do problema.

O [relatório](results/desk-help.json) inclui tempos com preparação do índice, pesquisa, pré-visualização, execução e resolução local. Com a página presente as medianas PT / EN foram 62 / 54 ms para BM25, 1 880 / 1 855 ms na fusão e 1 887 / 1 806 ms na confirmação. A confirmação carregou o E5 nas 192 pesquisas. A medição exclui o arranque dos quatro servidores e o pico de memória cobre apenas a árvore de inferência. Os controlos reproduzidos não têm medições próprias de tempo. O índice de entrada também é lexical, pelo que mesmo o E5 isolado depende dessa seleção.

Nas 576 chamadas estruturadas verificámos as decisões pelos votos guardados. As 48 verificações adicionais por `ask` e outras 48 pela CLI coincidiram com os resultados estruturados. O ensaio é suplementar e os títulos editoriais não representam todas as formulações de utilizadores. Conservamos a ordenação como ajuda à leitura. A próxima verificação útil deve medir a presença de suporte no texto antes de confirmar uma sugestão, numa origem que ainda não tenha servido para definir essa regra.

### Referências obrigatórias na pesquisa

O [plano](literal-plan.json) fixou oito perguntas em PT e as mesmas oito em EN sobre opções de `man(1)`. Cada lista construída contém oito excertos dos manuais instalados. Na primeira condição, a opção aparece no manual pretendido e noutro. Na segunda, está ausente. Na terceira, aparece apenas nos manuais de `apropos` e `whatis`. O consumidor conhece o nome do comando e da opção. A consulta inclui ambos em todos os métodos semânticos.

| Método | Acertos com entrada PT / EN | Erros sem opção PT / EN | Erros com opção noutro comando PT / EN | Cargas do E5 | Tempo total |
|---|---:|---:|---:|---:|---:|
| Acordo BM25 e E5 | 7/8 e 7/8 | 2 e 4 | 1 e 2 | 43 | 57,70 s |
| Acordo com duas referências obrigatórias | 7/8 e 7/8 | 0 e 0 | 0 e 0 | 15 | 20,29 s |
| Duas pesquisas literais no MCP e interseção no consumidor | 8/8 e 8/8 | 0 e 0 | 0 e 0 | 0 | 0,37 s |

No [ensaio principal](results/literal-proof.json), o novo controlo e o filtro aplicado no consumidor após o acordo devolveram exatamente as mesmas escolhas ou recusas nos 48 pedidos. A verificação antecipada evitou 28 cargas. Confirmámos 14 sugestões corretas de 14 aceites, com cobertura de 14/16 onde havia resposta. Os 32 pedidos sem entrada ficaram sem sugestão e sem inferência. Cada chamada recebeu até dois passos, 60 segundos, 3 500 MiB e uma linha de execução. Os tempos incluem pré-visualização e transporte. As 12 verificações adicionais por `ask` e 12 pela CLI coincidiram com as chamadas estruturadas.

O controlo de correspondência única previsto no plano resolveu os 16 casos com entrada. Fizemos então um [diagnóstico adicional](results/literal-control.json) no mesmo conjunto, com armazenamento de modelos vazio. Cada excerto ocupou uma linha. O cliente pediu as posições de cada referência ao contrato `literal`, validou as ocorrências e aceitou uma linha apenas se a interseção fosse única. Foram 96 chamadas estruturadas e 12 verificações por cada outra interface. Cada pesquisa teve um passo e 30 segundos. A mediana do par, incluindo as duas pré-visualizações e a validação, foi 6,97 ms. Este diagnóstico posterior ocorreu durante a matriz de compatibilidade. Os tempos locais são indicativos.

A pesquisa literal faz correspondência de substrings e exige delimitação adequada para evitar confundir prefixos. O novo controlo semântico verifica fronteiras e pode recusar uma escolha com referências incompletas. Quando os identificadores permitem uma pesquisa exata, a via determinística obteve a melhor cobertura neste exemplo. Os manuais partilham a mesma origem e os casos foram construídos com conhecimento dos identificadores. A prova demonstra a execução do contrato. Fica fora do registo de qualificação e da seleção automática.

### Pesquisa de uma linha única no catálogo de teclados

O consumidor procurou variantes de teclado na cópia integral de `base.lst` do projeto xkeyboard-config. Uma análise dos campos da secção de variantes forneceu as respostas de referência. Os 60 pares pré-selecionados são os mesmos para o pedido estruturado e para os pedidos em português e inglês. As duas instruções testam a escolha da operação com operandos explícitos. Medem uma formulação por idioma.

| Situação | Casos | Pesquisa com verificação independente | Duas pesquisas por fragmentos e interseção |
|---|---:|---|---|
| Chave única | 24 | 24 escolhas certas | 19 certas e 5 ambiguidades |
| Chave ausente | 24 | 22 ausências e 2 ambiguidades | 9 escolhas erradas, 5 ambiguidades e 10 resultados incompletos |
| Descrição ambígua | 12 | 12 ambiguidades | 12 ambiguidades |

A [execução](results/line-lookup.json) acertou o resultado completo em **58 de 60** pedidos. Entre as 24 sugestões aceites houve **24 acertos** e **24 verificações independentes** por interface. A cobertura foi de 40% sobre todos os pedidos e de 100% sobre as 24 chaves únicas. As três vias produziram a mesma escolha ou recusa. As seis verificações pela CLI coincidiram. As 60 exclusões e a revogação do acesso foram respeitadas. O observador não registou qualquer processo de inferência.

**Limite da verificação.** Na pesquisa de `ma:` e `phonetic`, a segunda referência aparecia nas descrições de várias variantes. Na de `us:` e `us`, a primeira referência já continha a segunda. Em ambos os casos havia várias linhas com os dois textos, embora faltasse a variante na coluna pretendida. As duas recusas ficam registadas como erros de classificação. Uma correspondência textual não basta para garantir a identidade de uma chave de tabela.

A mediana por pedido foi 2,99 ms em `analyze`, 2,80 ms em PT e 2,63 ms em EN. A interseção de duas consultas simples demorou 6,26 ms. As medições incluem transporte e conferência local das respostas e excluem a pré-visualização. As duas vias tinham um teto agregado de dois passos e 20 segundos. A pesquisa simples usou risco normal. A nova via usou risco crítico e gastou o segundo passo apenas nas aceitações. O pico acumulado do servidor foi de 63 668 KiB. Os tempos são descritivos. A [nota de execução](access-060.md#catálogo-de-teclados-xkb) documenta as correções do avaliador e os limites da comparação.

### Custo dos modelos selecionados

O [plano fixado](cost-plan.json) repetiu a [matriz anterior](results/route-matrix.json) via MCP com as mesmas duas consultas, doze condições por idioma e oito candidatos por consulta. Os [resultados](results/cost-plan.json) coincidiram nos 24 casos, incluindo o conteúdo das respostas, os especialistas usados, as omissões e os passos cobrados. Houve 12 respostas, dez abstenções e dois erros esperados de qualidade mínima. Os dois controlos literais dispensaram os modelos. Quando faltou o E5, o MiniLM de investigação assumiu a pesquisa. Sem ambos, o motor absteve-se.

Das 12 chamadas a codificadores previstas e executadas, três tinham um tempo aplicável. O E5 em inglês tinha duas amostras e uma referência de 1 990,5 ms. Em português e para o MiniLM nos dois idiomas faltava uma medição equivalente. Só dois dos dez pedidos que usaram modelos tiveram todos os custos de modelo preenchidos. Uma soma parcial pode ocultar um excesso.

| Verificação de afirmação | Soma dos dois perfis | Tempo observado via MCP | Modelos carregados |
|---|---:|---:|---:|
| Português | 3 760 ms | 2 429,55 ms | 2 |
| Inglês | 3 645 ms | 2 090,12 ms | 2 |

Os dois pedidos geraram avisos com três segundos de orçamento e nenhum com quatro. A execução usou 60 segundos de limite e dispensou a segunda opinião condicional. As durações observadas ficaram abaixo de três segundos. Há um caso por idioma, sem calibração nem garantia de que o mesmo aconteceria com um limite efetivo de três segundos. O [observador](observation/sitecustomize.py) registou 13 servidores e 16 processos de trabalho, sem eventos de rede. A [repetição](access-060.md#custo-dos-modelos-selecionados) serve para verificar a operação e mantém as medições de qualidade anteriores.

### Pesquisa de traduções entre oito opções

Uma mensagem de interface chega ao apoio técnico na outra língua. O [plano](shortlist-plan.json) exige localizar a tradução no catálogo ou deixar a decisão para revisão. Não há palavras em comum entre a mensagem e os candidatos. Construímos painéis difíceis com as chaves do catálogo antes de ocultar a resposta. É uma prova de reordenação com alternativas preparadas. O motor não procurou em toda a aplicação.

O [adaptador MCP](shortlist_trial.py) fez 48 consultas em quatro configurações, com 192 pré-visualizações e 192 execuções sequenciais. Guardou as [previsões](results/shortlist-observations.json) antes da classificação. O GNU Make forneceu 16 consultas para calibração. GParted e GNOME Shell forneceram 32 para avaliação, com 16 por sentido e 8 sem resposta disponível. Cada método teve um limite de 60 segundos, 3 500 MiB, uma thread e quatro passos por pedido. Os votos dos dois codificadores na equipa coincidiram com os individuais. O reordenador mMARCO foi consultado em separado. A [regra do consumidor](../examples/translation_review.py) exige que os três escolham o mesmo primeiro lugar sem empate.

| Método | Acertos / propostas | Erros quando faltava a tradução | Perda | Tempo total |
|---|---:|---:|---:|---:|
| E5 | 20 / 32 | 8 | 120 | 36,42 s |
| MiniLM | 19 / 32 | 8 | 130 | 36,75 s |
| mMARCO | 20 / 32 | 8 | 120 | 38,10 s |
| Fusão de posições | 20 / 27 | 6 | 73 | 73,29 s |
| Concordância dos codificadores | 16 / 21 | 4 | 57 | 73,29 s |
| Margem do mMARCO calibrada no Make | 14 / 19 | 4 | 59 | 38,10 s |
| Unanimidade dos três | 15 / 17 | 2 | 29 | 111,40 s |
| Encaminhar tudo para revisão | 0 / 0 | 0 | 24 | Sem inferência |

Uma ligação errada custa dez e omitir uma ligação disponível custa um. Nos [resultados](results/shortlist.json), a unanimidade atingiu 88,24% de precisão e 53,13% de cobertura. Obteve oito acertos em nove propostas no GParted e sete em oito no GNOME Shell. Por idioma da consulta, acertou oito de nove em português e sete de oito em inglês. Nas 24 consultas com tradução disponível acertou todas as 15 que aceitou. Os três modelos coincidiram no mesmo candidato errado em dois dos oito casos sem tradução. O conjunto é pequeno e os distratores podem reaparecer em vários painéis. A decisão de promoção falhou nas duas aplicações.

Face aos dois codificadores em concordância, exigir também o mMARCO evitou três erros e perdeu um acerto. O tempo inclui as pré-visualizações e o transporte das duas chamadas MCP. A repetição dos votos teria permitido dispensar o mMARCO em 11 das 32 consultas e baixar a soma de 111,40 para 98,83 segundos. Esta poupança é uma simulação sobre tempos observados. Não alterámos o encaminhamento no motor.

Como análise posterior, a decisão depende do custo de errar e da frequência com que falta a opção correta. Para estes 32 pedidos, a perda da unanimidade é nove omissões mais duas vezes o preço do erro. Iguala a revisão total quando o preço é 7,5. Mantendo o preço inicial de dez e fixando as taxas observadas, a equipa pouparia 15/24 por caso com tradução e custaria 20/8 por caso sem tradução, face à revisão de tudo. O ponto de equilíbrio seria 20% de casos sem tradução. A prova tinha 25% por construção. A amostra de oito casos ausentes é demasiado pequena para usar esta conta como limiar operacional.

A [recontagem independente](results/shortlist-audit.json) comparou o tempo de execução via MCP com as medianas do Make por método e idioma. O erro absoluto médio foi 90 ms nas 128 execuções de avaliação. Só 48 tinham uma soma completa no perfil de pré-visualização, para E5 em inglês e mMARCO nos dois idiomas. Nestas, a calibração local baixou o erro médio de 789 para 86 ms e melhorou 47 previsões. Cada mediana usou oito chamadas. Os tempos variam com o equipamento e a carga. A medição de latência exclui a pré-visualização, enquanto a comparação das decisões inclui esse custo.

O [registo](shortlist_records.py) conserva 42 medições conjuntas com o consumidor e seis referências. As repetições, os dois sentidos e as decisões derivadas dos mesmos votos não contam como novas origens. Ver [acesso e reprodução](access-060.md#pesquisa-de-traduções-entre-oito-opções).

### Tempos de reordenação na sessão

A [prova previamente fixada](session-timing-plan.json) usou dados de três catálogos ausentes das 57 aplicações anteriores. O [servidor instalado](results/offline-sessiontime.json) recebeu 72 consultas diferentes. Cada consulta passou pelo reordenador mMARCO e pela pesquisa cooperativa com E5 e MiniLM, em ordem alternada. Cada método teve 60 segundos de limite, 3 500 MiB, uma thread e quatro passos disponíveis. Houve 96 execuções de calibração com gettext e 48 de avaliação com GTK e glibc. A prova mede tempos e funcionamento da pré-visualização. As opções certas estavam sempre presentes e os acertos de tradução não foram avaliados.

A cada pedido, a [mediana do processo](../docs/operations.md#estimate-reranking-time-within-a-stdio-session) usou apenas as execuções anteriores bem-sucedidas da configuração pedida. No primeiro pedido de avaliação usou oito amostras e no último de cada grupo usou onze. A referência fixa é a mediana observada via MCP na [sessão anterior do GNU Make](results/shortlist-observations.json), com oito opções por consulta e oito observações por método e idioma. O erro absoluto compara a previsão com a duração total de `analyze` medida pelo cliente, sem incluir a pré-visualização. A mediana do processo exclui o transporte.

| Grupo de avaliação | Chamadas | Erro médio da sessão | Erro médio do Make | Melhorou |
|---|---:|---:|---:|---:|
| GTK | 24 | 46,6 ms | 106,3 ms | 19 |
| glibc | 24 | 126,8 ms | 105,9 ms | 10 |
| 4 opções | 16 | 58,9 ms | 111,4 ms | 11 |
| 8 opções | 16 | 145,9 ms | 147,7 ms | 9 |
| 16 opções | 16 | 55,3 ms | 59,3 ms | 9 |
| Total | 48 | 86,7 ms | 106,1 ms | 29 |

As linhas por tamanho repartem de novo as mesmas 48 chamadas. O [resultado completo](results/session-timing.json) inclui p50, p95, pico de memória e erros por idioma e método. O critério exigia superar a referência em cada aplicação e tamanho. A glibc falhou no conjunto, sobretudo nos painéis com oito opções. Nesse grupo, a mediana subestimou as oito chamadas. O maior desvio foi de 902 ms em pesquisa cooperativa. No GTK com 16 opções a diferença também foi desfavorável, por 0,2 ms em média. Os dados não isolam o efeito do conteúdo do efeito da carga da máquina. Só o mMARCO tinha perfis completos no motor. Nas suas 24 chamadas, o erro médio baixou de 829,1 ms nos perfis incorporados para 54,0 ms na sessão.

As [observações](results/session-observations.json) registaram 32 subestimações em 48 chamadas. As doze pré-visualizações com um segundo de orçamento assinalaram risco. Como diagnóstico posterior, ao comparar as previsões com dois segundos, os 24 pedidos acima e os 24 abaixo teriam sido identificados corretamente. Com três segundos, uma chamada de 3 025 ms teria ficado sem aviso. Os pedidos usaram efetivamente o limite de 60 segundos. O diagnóstico não mede cancelamentos nem dá garantia de conclusão.

O [avaliador](session_score.py) reconstruiu a ordem, os custos e as 48 estimativas usando exclusivamente o histórico disponível antes da resposta. O observador registou 216 processos de trabalho, quatro servidores e nenhum evento de rede. Um segundo processo com outra identidade e o reinício com a mesma identidade começaram sem histórico. O processo com a opção desligada omitiu a funcionalidade. Os [testes](test_session_timing.py) verificam antecipação indevida, modelos trocados, avisos alterados e tempos modificados. Ver [reprodução e limites](access-060.md#tempos-de-reordenação-na-sessão). O resultado mantém a estimativa opcional e consultiva.

### Transcrição do centro das reuniões AMI

O teste anterior comparou a repetição de segmentos. Desta vez medimos quantas palavras foi preciso corrigir face à anotação humana. Usámos os 120 segundos centrais de cada uma das 20 reuniões de teste em inglês. Os cinco grupos de quatro reuniões não partilham participantes. As gravações já tinham sido processadas. Trata-se de um diagnóstico complementar de M05. O [relatório](results/ami-center.json) e o [procedimento de recontagem](access-060.md#transcrição-do-centro-das-reuniões-ami) permitem conferir os totais.

| Whisper base via `analyze` | Omissões | Substituições | Inserções | Erros por 100 palavras | Mediana | p95 | Pico |
|---|---:|---:|---:|---:|---:|---:|---:|
| Adaptativo | 1 473 | 607 | 58 | 32,93 | 7,63 s | 9,71 s | 475 752 KiB |
| Temperatura fixa | 1 488 | 613 | 57 | 33,24 | 7,53 s | 10,53 s | 386 892 KiB |

Usámos as 6 492 palavras anotadas como denominador comum. Para cada excerto somámos as edições mínimas entre referência e resposta, conferidas com um segundo cálculo de distância. Ambos os lados usam sequências de letras ASCII e algarismos após normalizar maiúsculas e minúsculas. Cada palavra de referência entra pelo ponto médio do intervalo, incluindo o limite inicial e excluindo o final. Ordenámos por ponto médio, canal e posição. Assim, duas vozes em simultâneo podem penalizar a ordem das palavras. Usando o início de cada palavra para ordenar a mesma seleção, obtivemos 32,66% e 32,98%. Estas taxas descrevem o áudio misturado e esta normalização.

Houve empate no número de erros em 19 excertos. O modo fixo teve mais 20 erros no outro. A diferença agregada de +0,31 pontos percentuais tem intervalo descritivo de 95% de 0,00 a +1,00. A reamostragem emparelhada por grupo com 2 000 réplicas e semente 20261218 coincidiu nos limites com as 3 125 combinações ordenadas de cinco grupos com reposição. O número pequeno de grupos e a concentração da diferença impedem concluir superioridade geral. As omissões representam cerca de 69% das edições nos dois modos.

O [adaptador](ami_center.py) alternou a ordem dos modos em três processos concorrentes. As 40 chamadas principais e 30 verificações adicionais devolveram segmentos. Nas cinco reuniões com controlo por CLI e `ask` em PT e EN, o modo adaptativo reproduziu os segmentos de `analyze` em 12/15 comparações e o fixo em 15/15. Os processos demoraram 205,26 s em conjunto. As somas das durações das chamadas principais foram 155,21 s e 160,29 s, incluindo espera. Os limites por pedido foram 240 s, 2 600 MiB, três threads e um passo. O plano não registou um limite agregado por reunião com preparação, nem isolou a cache do sistema. O observador contou três servidores, dez processos CLI, 70 processos de inferência e zero eventos de rede. O ensaio sem dependências de áudio ficou separado.

A temperatura fixa continua opcional. A medição de transcrição não permite inferir ganhos na recuperação de intervenções. A próxima comparação útil exige outra origem com áudio, perguntas e intervalos anotados.

### Conferência de inventários por chave

Um novo [consumidor local](../examples/archive_receipt.py) conferiu 30 581 entradas de 130 pacotes, excluindo o próprio manifesto de cada um. Usou a lista de nomes e tamanhos declarados em `RECORD` para estabelecer a população esperada e o diretório ZIP para construir a tabela observada. Os dois registos pertencem ao mesmo arquivo. Esta verificação mede coerência interna. Não autentica a origem nem comprova o conteúdo dos ficheiros.

Para cada arquivo repetimos a consulta com uma troca simulada do primeiro nome, mantendo o tamanho, o número de entradas, a unicidade e o total em bytes. Alternámos a ordem dos métodos e das variantes. A taxa de acerto da comparação direta foi a mesma da consulta com conferência de chaves.

| Método | Originais com resultado | Alterados com resultado | Mediana nos originais | p95 nos originais |
|---|---:|---:|---:|---:|
| Comparação direta das listas em memória | 130 | 0 | 0,011 ms | 0,234 ms |
| MCP com contagem e unicidade | 130 | 130 | 4,26 ms | 13,04 ms |
| MCP com conferência das chaves | 130 | 0 | 4,23 ms | 13,94 ms |
| Consumidor com descoberta, plano e consulta com chaves | 130 | 0 | 44,30 ms | 111,01 ms |

A consulta anterior devolveu somas corretas nas duas variantes. Só se torna uma decisão errada se o consumidor interpretar esses totais como prova de correspondência. A nova consulta deu 130 recusas `identity_conflict` nas trocas. Cada total aceite teve uma segunda leitura e certificado `integer_table_recount`. Nos cinco pacotes selecionados sistematicamente, a CLI e os pedidos em português e inglês com `ask` reproduziram a decisão nas duas variantes. O primeiro pacote também confirmou a recusa com um passo e após revogar a referência. Não houve carregamentos de modelos, geração ou eventos de rede observados. O ensaio procurou referências, caminhos locais e uma amostra de chaves nas respostas. Estes controlos têm alcance limitado.

A comparação local mede apenas a ordenação e igualdade das listas. As linhas MCP medem `analyze` após preparar a tabela. A última linha inclui criar a especificação e validar a resposta, com a tabela e a autorização já prontas. O processo stdio atingiu 63 804 KiB. Os 130 casos, incluindo preparação, variantes e controlos, somaram 19,05 s. O máximo foi 1,06 s por caso, dentro de 90 s. Cada pedido teve até 20 s, 1 024 MiB, uma thread e dois passos. O [relatório](results/manifest-keys.json) separa os tempos de sucesso e recusa.

É um diagnóstico sobre material já conhecido, com trocas artificiais. Fica fora do registo de promoção e da prova inédita final. Para um consumidor que já detenha as duas listas em memória e precise apenas de decidir se coincidem, a comparação local é suficiente. O contrato do MCP acrescenta controlo de acesso, filtragem, agregação e verificação independente dos resultados. [Procedimento de recontagem](access-060.md#conferência-de-inventários-por-chave).

### Prazo e custo das recusas

Na [comparação de dois pacotes instalados](results/request-clock.json), a versão anterior incluiu duração nas quatro respostas completas. A nova mediu também as 16 chamadas que terminaram em erro ou abstenção. Os resultados, motivos, fases e passos cobrados coincidiram nos 20 pares. Esta é uma verificação de contabilização e cumprimento de limites. Não mede precisão de modelos.

| Situação na nova versão | MCP estruturado | Pedido PT | Pedido EN | CLI estruturada | Passos |
|---|---:|---:|---:|---:|---:|
| Chaves divergentes em 100 000 linhas | 278 ms | 390 ms | 410 ms | 360 ms | 1 |
| Fila ocupada, prazo do pedido de 1 s | 1 007 ms | 1 003 ms | 1 003 ms | 1 004 ms | 0 |
| Fila ocupada, limite de espera de 1,3 s | 1 302 ms | 1 301 ms | 1 302 ms | 1 304 ms | 0 |
| Fila livre, soma e verificação independente | 504 ms | 486 ms | 454 ms | 453 ms | 2 |
| Autorização revogada | 0 ms | 0 ms | 0 ms | 0 ms | 0 |

A recusa por prazo foi `timeout` e a de espera foi `busy`. As verificações cooperativas ultrapassaram o limite entre 1 e 7 ms, sem executar a operação. O relógio interno arredonda ao milissegundo. Para a referência revogada, o consumidor registou cerca de 1 a 2 ms no MCP e 109 ms na CLI. O tempo externo inclui o transporte e, no caso da CLI, o arranque. A medição interna da soma inclui a segunda leitura independente. O total verificado foi 1 000,00 nas quatro interfaces.

Cada pacote teve um servidor e cinco processos CLI. Não observámos inferência, geração, contactos de rede ou devolução dos marcadores privados verificados. A versão anterior demorou 17,01 s no ensaio e a nova 17,54 s, ambas dentro de 240 s. Houve uma passagem por condição, no mesmo anfitrião e sem controlo da carga externa. Os tempos não estimam a latência habitual. O [procedimento local](access-060.md#prazo-e-custo-das-recusas) distingue os testes com bloqueio real dos testes com relógio simulado.

A [repetição depois de separar a apresentação](results/dispatch-clock.json) manteve os 20 resultados e os passos cobrados. O [procedimento local](access-060.md#repetição-depois-de-separar-a-apresentação) confere que o ensaio reutilizou a mesma tabela e o mesmo plano. As [quatro falhas de desenvolvimento](results/daily-requestclock-dev.json) no ficheiro do motor ficam registadas à parte. A separação dos módulos alterou o conjunto de fontes a analisar, conforme a [nota de implementação](../docs/implementation-060.md#análise-do-próprio-motor).

## Duplicados na comunidade Mathematica

**A equipa de três falhou o critério de confirmação.** A [regra estudada em Android](#efeito-de-reservar-lugares-por-especialista) melhorou a lista simples em duas perguntas, com ganhos e perdas nos dois sentidos. Entre as alternativas testadas, a dupla E5 e MiniLM com quatro lugares protegidos para cada um encontrou mais duplicados. A escolha da dupla depois de ver os resultados exige nova confirmação.

Usámos todas as 804 perguntas e 16 705 títulos de uma comunidade diferente do mesmo CQADupStack. O [plano](math-titles-plan.json) e o [avaliador fixado](math-rank-plan.json) precederam a ordenação. Só depois de selar e voltar a calcular todas as listas obtivemos as 1 358 relações positivas. Formaram 804 grupos de perguntas ligadas por duplicados em comum. Não houve coincidências com consultas ou títulos de Android e English após normalizar espaços e ignorar maiúsculas. Mantivemos duas consultas idênticas a títulos do próprio conjunto. O teste mede a presença de pelo menos um duplicado anotado numa lista para revisão humana. A ausência de anotação não prova irrelevância.

| Método | Primeiro | Até 8 | Até 16 | Até 8 com reserva |
|---|---:|---:|---:|---:|
| BM25 | 71 | 157 | 205 | — |
| E5 | 87 | 211 | 253 | — |
| MiniLM | 99 | 238 | 307 | — |
| BM25 e E5 | 76 | 214 | 271 | 213 |
| BM25 e MiniLM | 84 | 235 | 299 | 237 |
| E5 e MiniLM | 95 | 254 | 313 | **262** |
| Os três | 91 | 250 | 315 | 252 |

Em cada [comparação principal](results/math-titles.json) a equipa protegeu os dois primeiros lugares de cada participante e preencheu os restantes por fusão recíproca. O ganho é a diferença de taxas em pontos percentuais, com intervalo descritivo de 95% obtido por 2 000 reamostragens emparelhadas. O plano exigia um limite inferior positivo nas quatro linhas.

| Controlo | Recuperadas pelo trio | Perdidas pelo trio | Ganho | Intervalo |
|---|---:|---:|---:|---:|
| BM25 | 108 | 13 | +11,82 | +9,33 a +14,30 |
| E5 | 64 | 23 | +5,10 | +2,86 a +7,34 |
| MiniLM | 54 | 40 | +1,74 | −0,62 a +4,10 |
| Trio sem reserva | 15 | 13 | +0,25 | −1,12 a +1,62 |

Reservar lugares alterou o conjunto apresentado em 451 consultas. Entre as 321 consultas com pelo menos um acerto individual até à oitava posição, o trio com reserva perdeu 70. Ganhou uma fora dessa união. A simulação de paragem antecipada exigia que BM25 e E5 propusessem o mesmo conjunto de oito títulos. Nunca aconteceu. Não houve qualquer poupança demonstrada.

**Custo e rastreabilidade.** A construção com as consultas levou 688,49 s e a ordenação com verificações levou 19,13 s. O custo comum foi de 707,62 s para um orçamento de 4 800 s. Amortizado pelas 804 perguntas dá 0,88 s por pergunta e, pelos 252 acertos do trio, 2,81 s por acerto. Os sete processos partilharam o trabalho. Houve 2 192 lotes e 24 verificações com os modelos. Excluindo o primeiro lote de cada processo, a mediana foi de 1,99 s e o percentil 95 de 2,98 s por lote. O pico observado por árvore de execução foi 1 188 640 KiB. Os custos partilhados não permitem inferir uma latência isolada por consulta ou o custo de servir cada método separadamente.

As 1 608 fusões dos trios por MCP e os 12 controlos via CLI e pedidos em português e inglês coincidiram com a ordem esperada, sem novos modelos ou geração. A pré-visualização e a execução da fusão simples tiveram mediana de 3,09 ms e percentil 95 de 4,60 ms. Com reserva foram 3,11 e 4,79 ms. O [segundo cálculo](math_recount.py) conferiu a composição das listas e os ganhos e perdas principais a partir dos votos individuais. Os [doze registos](math_records.py) são diagnósticos conjuntos ou de referência. A precisão das decisões automáticas permanece por medir nesta tarefa.

### O que acrescentaram os dois codificadores

Na [análise posterior](results/title-pair-review.json), a dupla protegida encontrou um duplicado em 262/804 consultas (32,59%). Face ao MiniLM recuperou 47 e perdeu 23, com saldo de +2,99 pontos e intervalo de +1,00 a +5,10. Face à dupla sem reserva ganhou 17 e perdeu nove, com intervalo de −0,25 a +2,24. Só se pode atribuir à reserva esta segunda diferença. Face ao trio protegido recuperou 29 e perdeu 19. Em Android a dupla chegou a 346/699, contra 341 do MiniLM e 351 do trio protegido. O saldo da dupla face ao MiniLM em Android foi de +0,72 pontos, com intervalo de −1,29 a +2,86.

Esta comparação foi escolhida depois de observar as alternativas e os intervalos não incluem correção por seleção. Para justificar uma nova prova, fixar primeiro a dupla como candidata, usar outra origem de perguntas e medir também o custo de cada método em separado. Mantêm-se o E5 por defeito, a revisão humana e o protocolo v1. [Acesso e recontagem](access-060.md#recontar-a-prova-mathematica).


## Escolha sem consultar a aplicação avaliada

A [nova opção de qualificação](../docs/operations.md#test-whether-the-recommendation-depends-on-one-origin) reteve duas das quatro recomendações do perfil base. Retirar a aplicação expôs uma diferença importante. Uma configuração pode satisfazer os critérios em todas as aplicações e só ser escolhida porque o seletor já conhece a aplicação mais difícil.

A [repetição offline](results/transfer-gate.json) usa 501 medições de alinhamento de inglês para português, em dez campanhas e 30 aplicações. Três campanhas usaram `ask` e sete usaram `analyze`. As mesmas três aplicações da campanha com remoção ou substituição de traduções aparecem em dois grupos. São onze grupos de três aplicações e 33 verificações por perfil. Os grupos sobrepostos e os quatro perfis reutilizam dados. A análise é retrospetiva.

Por grupo, a CLI escolhe um método com os dados de duas aplicações e verifica a escolha na terceira, incluindo o cenário com correspondências em falta. Repete a operação para cada aplicação. A [regra de conservação](transfer-gate-plan.json) exige três escolhas iguais à escolha inicial e todos os critérios satisfeitos. Os dois cenários de cada aplicação saem juntos durante a escolha. A ordenação usa apenas o tempo do cenário principal. O avaliador independente da ordenação confirmou as 132 escolhas e recusas. As 72 verificações que constavam do [ensaio antigo](results/stress-choice.json) reproduziram a escolha histórica.

| Perfil | Escolha válida | Escolha falhada | Recusa com opção válida | Recusa sem alternativa | Grupos com recomendação antes → depois |
|---|---:|---:|---:|---:|---:|
| Base | 10 | 5 | 6 | 12 | 4 → 2 |
| Cobertura mínima de 80% | 0 | 0 | 1 | 32 | 0 → 0 |
| Percentil 95 até 10 s | 10 | 3 | 3 | 17 | 4 → 2 |
| Pico até 1 024 MiB | 0 | 0 | 0 | 33 | 0 → 0 |

No perfil base a cobertura mínima foi 50%. Conforme a campanha, exigimos F1 de pelo menos 0,8 ou perda média até 0,5 com custo de dez por ligação errada. Permaneceram os requisitos de precisão, seleção e rastreabilidade em ambas as condições.

- Em Konsole, a escolha sem essa aplicação foi `dual_cosine`. A precisão falhou nos dois cenários. Com as três aplicações conhecidas teria sido escolhida a atribuição global.
- Em Rhythmbox, o E5 falhou precisão e perda quando faltavam traduções. Com a aplicação incluída a escolha passou para o MiniLM centrado.
- Em Ark, GNOME Calculator e tar manteve-se o MiniLM. Em tar o E5 também era admissível e demorou menos 214,4 ms no conjunto avaliado.
- Em fwupd, GLib e PulseAudio manteve-se o E5. Foi o método admissível mais rápido em cada uma das três aplicações.

A regra conservadora recusa dois grupos nos quais existia uma alternativa válida em todos os casos observados. Esse é o custo de exigir uma recomendação estável. Não demonstrámos que a regra reduz erros em aplicações futuras. As medições conservam as versões originais dos motores. Nenhum perfil foi promovido e nenhuma destas repetições entrou como nova medição independente. [Reprodução](access-060.md#verificar-a-escolha-ao-retirar-uma-origem).

## Metadados de áudio sem transcrição

A [comparação](results/audio-info.json) usou 114 sons públicos de seis pacotes, 109 conteúdos distintos. Foram 43 WAV PCM16, 67 OGA e quatro OGG Vorbis, mono ou estéreo, entre 8 e 96 kHz. O [plano](audio-info-plan.json) alternou três perguntas por idioma. Cada ficheiro recebeu uma pergunta em português e a equivalente em inglês. O critério exigiu codec, canais e frequência exatos, duração com tolerância de um microssegundo e apresentação dos dados de áudio no idioma pedido. Exigimos a ficha completa mesmo quando o pedido só mencionava parte dos campos.

| Resultado por ficheiro e idioma | Anterior | Com os novos campos |
|---|---:|---:|
| Ficha completa correta | 0 | 228 |
| Formato incompatível | 134 | 0 |
| Pedido de esclarecimento | 28 | 0 |
| Dados incompletos ou incorretos | 66 | 0 |

O pacote anterior já entregava informação útil nas 66 respostas incompletas. Ao contar cada conteúdo uma vez por idioma, a versão nova acertou em 218 de 218. Nos 114 controlos adicionais de `analyze` apenas na versão nova, os valores também coincidiram com a [recontagem independente](audio_info_score.py) de amostras WAV ou da posição final nas páginas Vorbis. Cada versão passou 12 comparações CLI, seis proibições explícitas e 114 recusas após revogação. A versão nova executou 342 operações MCP com uma evidência cada, sem carregar modelos. O percentil 95 das consultas `ask` variou entre 98 e 113 ms nos 12 grupos. Os tempos totais de 11,34 e 35,52 segundos incluem controlos diferentes e recusas rápidas na versão anterior.

A exposição a dois exemplos durante o desenvolvimento, as cópias e a reutilização dos sons entre idiomas limitam a interpretação. O registo inclui apenas os 12 grupos de diagnóstico de `ask` do novo pacote. A prova mede leitura de cabeçalhos e seleção da operação. A qualidade da transcrição, o áudio com várias faixas e a vantagem de equipas continuam por avaliar separadamente.

## Argumentos inválidos em dois consumidores

O [ensaio local](results/tool-privacy.json) lançou dois consumidores stdio por pacote com a mesma versão 1.30.0 do SDK. Cada consumidor enviou um pedido inválido a cada uma de nove ferramentas e um pedido válido de inspeção de código. Os marcadores sintéticos distinguiam os consumidores. A operação válida de cada sessão foi a única a iniciar um processo de trabalho.

| Observação | Pacote de áudio | Com proteção dos erros |
|---|---:|---:|
| Pedidos inválidos recusados | 18/18 | 18/18 |
| Erro com marcador do próprio cliente | 18/18 | 0/18 |
| Marcador visível na outra sessão ou na saída de erro | 0 | 0 |
| Pedido válido posterior concluído | 2/2 | 2/2 |

O risco observado é a repetição de dados privados no texto que um cliente pode guardar ou encaminhar. O [ensaio](tool_privacy.py) abrange erros nos argumentos de ferramentas conhecidas, com registo normal. Ficam fora desta prova os envelopes JSON-RPC malformados, os nomes desconhecidos, configurações de depuração e os registos mantidos pelo próprio consumidor. O resultado é específico destes casos e desta instalação.

### Regressão do pacote com proteção dos erros

A [repetição completa](results/audio-toolprivacy.json) com armazenamento exclusivo confirmou a mesma resposta estruturada, os dados, a apresentação e o estado de pré-visualização em PT e EN nos 114 ficheiros de áudio. O ensaio comparou respostas com o [relatório anterior](results/audio-info.json), sem somar casos ao registo. Uma tentativa anterior interrompeu-se no ficheiro 98 durante outra prova que usava o mesmo armazenamento. O adaptador inicial não guardou o desvio detalhado, pelo que a causa ficou por esclarecer. Os últimos 20 ficheiros também coincidiram numa repetição isolada.

Em quatro arranques auxiliares de validação, incluindo uma tentativa de diagnóstico, o cliente atingiu o limite de tempo antes de executar a primeira operação. Numa verificação posterior com um limite de cinco segundos, seis arranques por versão concluíram a inicialização, descoberta e saída. A origem dos bloqueios continua por determinar. Antes da distribuição estável é preciso repetir a inicialização com limites separados para resposta e encerramento, preservando o primeiro erro. Os ensaios medem esta máquina e os ambientes de teste do projeto.

## Arranque com notificação local indisponível

Ao reproduzir o bloqueio com um único ficheiro público, observámos `EPERM` no envio que acorda o ciclo de eventos do Python a partir de uma thread. A sessão estava em `initialize`. O servidor usa agora um par de sockets Unix privado para verificar esse envio antes de aceitar dados. Se não receber o byte, termina com código 1 e escreve `stdio_unavailable` na saída de erro.

Na [comparação local](results/stdio-start.json) fixámos três segundos para a resposta e um segundo por tentativa de encerramento. Em cada combinação de pacote e entrada, o mesmo processo de teste lançou uma sessão normal, outra com a recusa simulada e uma terceira sem a recusa. As oito sessões normais iniciaram, apresentaram as capacidades e terminaram sem intervenção.

| Entrada | Pacote anterior com recusa | Pacote corrigido com recusa |
|---|---|---|
| Módulo do servidor | Ultrapassou 3 s em `initialize`, foi necessário terminar o processo | Recusa em 0,35 s, saída autónoma |
| CLI `serve` | Ultrapassou 3 s em `initialize`, foi necessário terminar o processo | Recusa em 0,47 s, saída autónoma |

A condição também apareceu sem injeção no ambiente restrito e o novo pacote recusou o arranque antes de executar qualquer operação. Com o canal local disponível e mantendo o isolamento da rede, a [repetição da prova de áudio](results/audio-stdio-start.json) reproduziu os resultados dos 114 ficheiros em PT e EN e os 114 controlos estruturados. A prova explica um mecanismo de bloqueio. Os registos originais não permitem atribuir os quatro incidentes à mesma causa. O teste inicial não garante que as permissões se mantenham durante uma sessão.

## P01 em quatro revisões do protocolo

O [cliente de teste](stdio_protocols.py) abriu uma ligação stdio nova por revisão. Pediu explicitamente 2024-11-05, 2025-03-26, 2025-06-18 e 2025-11-25, verificando a versão devolvida. Em [Python 3.11](results/p01-python311.json), [3.12](results/p01-python312.json) e [3.13](results/p01-python313.json), o SDK instalado era 1.30.0. As 12 combinações passaram os quatro cenários locais de P01.

Cada sessão descobriu 10 ferramentas e 35 contratos, pré-visualizou sem executar e calculou a média de 1 a 5. Recusou uma versão inválida do esquema do pedido e um tipo de ficheiro inválido. Os pedidos seguintes em PT e EN reproduziram a média 3 com evidência. As 36 respostas de cálculo coincidiram nas representações textual e estruturada, sem modelos nem geração. As 24 recusas preservaram a privacidade do marcador de teste.

A [reprodução](access-060.md#arranque-local-e-revisões-de-p01) distingue versões de transporte do esquema de aplicação, que se manteve em 1. O conjunto usa os mesmos cinco números em todas as repetições. A medição cobre interoperabilidade local, sem certificação oficial, teste HTTP ou estimativa da precisão em novos problemas.

## Interrupção durante a sessão

O [ensaio de continuidade](results/stdio-continuity.json) abriu dois processos stdio com identidades distintas no mesmo armazenamento. Cada um contou palavras num ficheiro sintético autorizado e recusou a referência do outro. Só depois destas confirmações foi simulada a perda do canal local de uma sessão. Alternámos o consumidor afetado e executámos também os dois controlos sem falha.

As duas contagens de controlo chegaram em menos de 3 ms nesta execução. Os dois pedidos interrompidos ultrapassaram o prazo experimental de dois segundos e ficaram com resultado desconhecido. Nos dois casos foi necessário terminar o processo afetado depois de lhe fechar a entrada. O consumidor de teste revogou a referência antes de fechar a sessão. O outro processo respondeu nas quatro consultas posteriores às interrupções, duas antes e duas depois da substituição. As novas sessões recusaram os identificadores revogados e os do outro consumidor. Não houve repetição automática nem exposição dos marcadores testados.

O isolamento entre processos funcionou neste cenário. O servidor afetado continuou dependente do [prazo imposto pelo cliente](../docs/consumer-readiness.md#quando-uma-sessão-deixa-de-responder). O ensaio não mede recuperação autónoma, inferência longa ou persistência de efeitos de negócio.

## Seleção de sons para revisão

O [consumidor](../examples/sound_review.py) planeia uma sessão curta de escuta. O operador fornece os ficheiros, as prioridades e dois limites. A aplicação pede ao MCP a duração dos sons, a soma verificada dos tempos e uma seleção de prioridade máxima. Cada som ocupa décimos de segundo inteiros, arredondados para cima, com mais um décimo de margem. O tempo disponível é uma percentagem inteira do custo total arredondada para baixo.

O [plano](sound-schedule-plan.json) incluiu 44 MP3 distintos de uma instalação de software local. Separámos 32 sinais em quatro lotes de oito e mantivemos os 12 exemplos de voz num quinto lote. Cada lote passou por cinco combinações de tempo e quantidade. As prioridades de 1 a 10 são simuladas e fixadas pela impressão digital de cada ficheiro. O ensaio de desenvolvimento usou outros ficheiros WAV. As variantes de cada lote reutilizam os mesmos dados.

### Resultado do planeamento

Houve [20 planos não vazios e cinco recusas](results/sound-schedule.json). No cenário de 1% de tempo não cabia nenhum som em nenhum dos lotes. Os 20 planos restantes respeitaram os dois limites. As durações estimadas pelo Mutagen também couberam nos tempos disponíveis. O motor verificou 25 somas por aritmética inteira e 25 seleções por programação dinâmica. A [recontagem](sound_schedule_score.py) conferiu a soma e enumerou os subconjuntos possíveis, confirmando o valor ótimo em todos os cenários.

| Método com os mesmos tempos, prioridades e limites | Pontos acumulados | Cenários abaixo do ótimo |
|---|---:|---:|
| Escolher primeiro os sons mais prioritários | 597 | 2 |
| Escolher primeiro pela prioridade por unidade de tempo | 600 | 8 |
| Seleção verificada pelo MCP | 611 | 0 |

Os pontos medem o objetivo simulado. Não incluem o custo da computação. A primeira execução demorou 12,89 s, com 94 pré-visualizações e 94 execuções. Nas 188 chamadas do consumidor, a mediana foi de 2,1 ms e o percentil 95 de 238 ms. Os pedidos de execução tinham de apresentar evidência, sem carga de modelos nem geração. O consumidor fez a composição. A prova demonstra cooperação de algoritmos determinísticos numa aplicação externa ao núcleo. Não mede a qualidade percetiva do áudio nem qualifica uma equipa de modelos ou a composição autónoma de um problema inédito.

### Formato e descodificador

O critério original completo de cabeçalhos ficou em **0/44**. O leitor indicou `mp3float`, nome do descodificador, onde a pontuação exigia `mp3`. A frequência e os canais coincidiram nos 44 casos. A diferença máxima de duração entre as duas estimativas foi de 68 ms, dentro dos 100 ms definidos. Conservámos o recibo e o avaliador originais.

A [repetição após a correção](results/codec-replay.json) exigiu simultaneamente `codec=mp3float` e `canonical_codec=mp3`. Os 44 ficheiros passaram esta verificação e as 88 consultas em linguagem natural apresentaram `mp3` em PT e EN. Os 25 planos mantiveram-se. A mudança aproveita o descritor da biblioteca de leitura. As respostas anteriores mantêm os campos originais. A repetição é uma regressão sobre material já observado e fica fora da qualificação independente.

### Recuperação do consumidor

Em [quatro cenários](results/bounded-recovery.json), o cliente revogou a autorização antes de fechar a sessão problemática. Depois de uma resposta perdida, de um cancelamento ou de uma recusa por argumentos inválidos, um pedido novo confirmou a revogação. Seguiu-se uma contagem correta com outra autorização. No quarto cenário, a política da segunda sessão excluía a operação pretendida. O cliente detetou a alteração durante a descoberta e não enviou a tarefa. Não houve repetição automática. São contagens locais e uma interrupção simulada. A [reprodução](access-060.md#rever-sons-e-recuperar-o-cliente) conserva os limites e a versão do motor.

## Interrupção do servidor com o modelo carregado

O processo de inferência trabalha numa sessão Linux própria. Na versão anterior, terminando à força o servidor de teste após uma inferência E5, **o processo do modelo e o auxiliar continuavam presentes em três de três interrupções**. Um segundo depois do encerramento, o processo principal já não podia impor os limites do pedido. A memória residente do processo de inferência imediatamente antes da interrupção rondava 858 a 860 MiB no controlo.

Na [repetição com a correção](results/worker-owner.json), em três de três interrupções ambos os processos tinham terminado na mesma observação. O [motor](../src/model_pool_mcp/worker.py) recusa o trabalho se o supervisor já tiver desaparecido ao receber o pedido. Depois de validar a sessão e o processo pai, verifica o parentesco a cada 100 ms. Ao perder o supervisor, termina o seu próprio grupo. A segunda sessão continuou a responder. Nas seis passagens, a primeira chamada interrompida ficou com resultado desconhecido e o pedido seguinte funcionou numa nova sessão.

O [método](access-060.md#interrupção-do-servidor-com-o-modelo-carregado) provocou uma espera após criar o vetor. Medimos a presença dos processos num instante. Uma chamada nativa que retenha o bloqueio do interpretador pode atrasar a verificação. Um descendente que crie outra sessão deixa o grupo observado. Continuam por provar estes casos e o comportamento noutra instalação.

## Dupla de codificadores na comunidade Gaming

**A hipótese fixada após Mathematica passou na nova comunidade.** Em 1 595 perguntas, a dupla E5 e MiniLM colocou pelo menos um duplicado entre oito sugestões em 862 casos. O melhor individual, E5, conseguiu 823. Em relação a esse modelo, o par recuperou 78 perguntas, perdeu 39 e conservou o resultado nas outras 1 478. São **39 acertos líquidos adicionais**. Em Mathematica o melhor individual tinha sido o MiniLM.

A [hipótese principal](gaming-titles-plan.json) exigia um ganho da dupla sobre cada método individual, com limite inferior positivo em cada intervalo emparelhado de 95%. A [ordenação](gaming-rank-plan.json) usa os primeiros 16 candidatos de cada codificador, soma os recíprocos de 60 mais a posição e preserva os primeiros quatro de cada lista. O limite total é sempre oito sugestões distintas. Quando há sobreposição, a ordem de fusão preenche os lugares livres.

| Método de comparação | Acertos entre oito | Taxa | Ganhos da dupla | Perdas da dupla | Diferença em pontos percentuais e intervalo de 95% |
|---|---:|---:|---:|---:|---:|
| BM25 | 548 | 34,36% | 363 | 49 | +19,69 [17,49 a 22,07] |
| E5 | 823 | 51,60% | 78 | 39 | +2,45 [1,19 a 3,82] |
| MiniLM | 729 | 45,71% | 158 | 25 | +8,34 [6,83 a 9,97] |
| Fusão simples dos dois | 849 | 53,23% | 30 | 17 | +0,82 [0,00 a 1,69] |
| Dupla com lugares reservados | 862 | 54,04% | — | — | — |

A reserva mudou a composição em 748 listas. O intervalo da comparação secundária com a fusão simples inclui zero. **A melhoria atribuível à reserva de lugares continua incerta.** Os dois codificadores acertaram em simultâneo em 634 perguntas. Pelo menos um dos dois acertou em 918. A dupla deixou escapar 59 dessas 918 e recuperou três que nenhum individual tinha colocado nos primeiros oito. A união dos três individuais, incluindo BM25, chega a 955 perguntas. Para explorar essa união seria preciso saber qual lista escolher antes de conhecer os juízos.

O [recibo](results/gaming-titles.json) cobre as 2 263 ligações relevantes, com 1 595 componentes sem partilha de positivos entre perguntas. A [recontagem independente](gaming_recount.py) reproduziu a ordem, os totais e os intervalos com 2 000 reamostragens e semente 20261218. As perguntas normalizadas não coincidem com perguntas ou títulos das comunidades Android, English e Mathematica. Mantivemos quatro coincidências entre perguntas e títulos da própria Gaming.

A construção demorou 1 867,67 s e a ordenação com verificações e comparações 102,47 s. O total comum ficou abaixo de 4 800 s. Os dois modelos custam 5 864 pedidos de vetorização, mais 24 verificações de paridade nos extremos. Nas 2 932 chamadas principais de cada modelo os tempos de resposta somados foram 6 340,77 s para o E5 e 6 390,42 s para o MiniLM. Houve sete processos em paralelo. A fusão com reserva consumiu 9,92 s acumulados para 1 595 pedidos MCP sem modelos. O índice de títulos é reutilizável. Só a vetorização de perguntas, em lotes até 16, somou 231,3 s para o E5 e 232,6 s para o MiniLM. Estes totais não estimam a latência de uma pergunta isolada.

**Decisão de produto.** Continuar a avaliar a dupla para pesquisa com revisão humana. A duplicação do trabalho de vetorização compra cerca de 24 acertos líquidos por mil perguntas nesta prova. Comparar o benefício e o custo numa coleção independente antes de selecionar automaticamente uma equipa. Mantemos o E5 por defeito, o MiniLM no armazenamento de investigação e os [cinco resultados](gaming_records.py) em diagnóstico. O suplemento usa a mesma família CQADupStack. O protocolo v1, a reserva C01 e os critérios de precisão de decisões automáticas ficam inalterados.

## NanoQuora e carregamento partilhado

**A dupla empatou com cada codificador isolado.** No [ensaio independente](access-060.md#nanoquora-e-carregamento-partilhado), cada um dos dois modelos e ambas as formas de fusão devolveram pelo menos um duplicado entre oito sugestões nas 50 perguntas. A pesquisa por palavras conseguiu 46. A reserva de lugares alterou 17 listas sem mudar a taxa de acerto. O [critério fixado](nano-build-plan.json) exigia um ganho sobre os dois modelos. O suplemento não confirma o ganho de Gaming em Quora.

O [recibo](results/nanoquora.json) cobre as 50 perguntas, os 5 046 candidatos e as 70 ligações positivas. As perguntas não coincidem por texto normalizado com títulos ou perguntas das quatro comunidades anteriores. Os 50 grupos não partilham positivos. Mesmo o melhor modelo já chegou ao máximo da métrica. Uma amostra pequena com esse resultado dá pouca informação sobre diferenças em perguntas difíceis. Uma lista com um duplicado também pode incluir sete sugestões erradas. A precisão das decisões automáticas permanece uma questão separada.

Para perceber o empate fizemos uma [análise posterior](results/nano-depth.json) sem alterar as listas. Na primeira sugestão acertaram o E5 e as duas fusões em 48 perguntas, o MiniLM em 43 e o BM25 em 35. Contando todas as ligações relevantes nas primeiras oito sugestões, o MiniLM recuperou 70, as duas fusões 69, o E5 67 e o BM25 56. Estas contagens são exploratórias. Não determinam o perfil ativo.

### Custo para vetorizar os mesmos textos

O [motor](../docs/operations.md#sharing-one-text-encoder-load-across-batches) preservou os **10 192 vetores** dos dois codificadores na comparação entre pedidos separados e agrupados. Cada um processou os mesmos 5 096 textos e gastou 320 passos em cada modo. O agrupamento venceu nos 80 blocos de cada modelo e superou o objetivo de reduzir pelo menos 20% do tempo acumulado. A [recontagem independente](nano_recount.py) conferiu os tempos dos 160 blocos, as listas, os acertos e os intervalos.

| Codificador | Modo | Carregamentos | Soma dos tempos | Mediana por pedido | Percentil 95 por pedido |
|---|---|---:|---:|---:|---:|
| E5 | Separado | 320 | 561,93 s | 1,70 s | 2,13 s |
| E5 | Agrupado | 80 | 188,71 s | 2,27 s | 2,83 s |
| MiniLM | Separado | 320 | 566,38 s | 1,73 s | 2,02 s |
| MiniLM | Agrupado | 80 | 190,38 s | 2,31 s | 2,82 s |

A redução foi de 66,42% no E5 e 66,39% no MiniLM. Cada pedido agrupado demorou mais na mediana e transportou até quatro vezes mais textos. A vantagem é processar uma coleção completa. Um pedido isolado com poucos textos não recebeu este ganho. Os totais somam `preview` e `analyze` nos cinco processos paralelos. O relógio marcou 328,01 s para a construção conjunta com 42 controlos adicionais e 6,09 s para a ordenação com 100 fusões MCP. A memória máxima observada por pedido foi aproximadamente 1 161 MiB nos quatro casos.

Nos [ensaios de recusa](results/grouped-failure.json), dois lotes com orçamento para um passo falharam sem carregar o E5. Quando o segundo lote excedeu o limite de tokens, os dois passos foram cobrados e nenhum vetor saiu. Na mesma sessão, o pedido válido seguinte devolveu os dois vetores esperados. O agrupamento é uma opção explícita por pedido. O perfil normal mantém o E5 e não ativa automaticamente a equipa.

## Pedidos bilingues sobre código real

O [plano](api-pair-plan.json) repetiu a [pesquisa estruturada](results/api-search.json) com pedidos em português e inglês, em duas sessões MCP isoladas da rede. Usámos os mesmos dois blocos, cada um com oito funções de Jinja2 e oito de Packaging. A documentação, os nomes das categorias e o código ficaram em inglês. O cliente enviou as entradas tipadas, incluindo o modo de pesquisa e o papel dos vetores. A instrução indicou a operação sem fornecer a resposta nem a lista de capacidades.

O [ensaio](results/api-pair.json) teve 136 pedidos em cada idioma, incluindo quatro lotes por codificador. A operação prevista foi escolhida nos 272 pedidos. Os 24 controlos de exclusão respeitaram os limites. Cada sessão abriu 104 processos de trabalho. A rede esteve isolada e o observador não registou tentativas de ligação. As durações das sessões não servem para comparar idiomas porque a carga da máquina variou.

| Resultado por idioma da instrução | Português | Inglês |
|---|---:|---:|
| Posição exata do nome fornecido | 32/32 | 32/32 |
| Implementação em primeiro lugar com BM25 no cliente | 22/32 | 22/32 |
| Pesquisa cooperativa com BM25 e E5 | 25/32 | 25/32 |
| Reordenação com mMARCO | 29/32 | 29/32 |
| Vetores E5 comparados pelo cliente | 29/32 | 29/32 |
| Vetores Jina de código comparados pelo cliente | 30/32 | 30/32 |
| Fusão de posições de mMARCO e Jina pelo cliente | 28/32 | 28/32 |
| Identificação do pacote pela categoria com maior pontuação | 18/32 | 17/32 |

O [adaptador](api_pair_records.py) regista doze medições diretas em modo de repetição. Nos vetores mede a validade dos lotes. Só a localização literal constitui decisão exata. As ordenações, a escolha de categoria sugerida e as comparações feitas pelo cliente não entram na precisão de decisões aceites. Os dois idiomas reutilizam as mesmas 32 funções. O resultado não qualifica a classificação de texto português nem estabelece um ganho de equipa.

### Idioma do plano e da classificação

A diferença numa categoria motivou um [controlo posterior](api_language.py). O classificador compara o texto com uma frase por categoria. O idioma dessa frase acompanha a instrução de `ask` ou o idioma configurado em `analyze`. As categorias e o texto mantiveram-se em inglês. A troca da frase mudou as pontuações nos 32 casos e o pacote escolhido num deles. A amostra é pequena e reutilizada.

No [pacote anterior](results/api-language-before.json), as 32 pré-visualizações e os 32 planos de execução com português explícito reportaram inglês. Os 32 planos em inglês estavam corretos. O [pacote corrigido](results/api-language-after.json) conservou os resultados estruturados, acertou no idioma dos 64 planos antes e após a execução e registou a língua da frase e o número de alternativas nas 128 classificações. Os resultados de `ask` e `analyze` foram idênticos nos 64 pares com idioma igual. A [verificação](test_api_pair.py) reconcilia os resumos por caso, a receita de instalação e as medições originais. Os controlos adicionais não contam como amostras independentes.

## Recuperação de descrições sem ligação ao código

O [novo consumidor local](../docs/consumer-readiness.md#recuperar-ligações-entre-ajuda-e-código) ajuda a rever uma migração de documentação. Recebe textos e fragmentos sem a tabela de correspondência. Devolve pares sugeridos, conflitos e referências por resolver. A [regra](../examples/orphan_links.py) e o [ensaio](orphan_trial.py) funcionam com o pacote de desenvolvimento anterior à criação do consumidor. Não houve mudanças no núcleo para reconhecer bibliotecas ou resolver este problema.

Usámos [seis bibliotecas instaladas](access-060.md#descrições-sem-ligação-ao-código), com 48 descrições em inglês por biblioteca. Os dois cenários usam as mesmas descrições. No segundo faltam 12 dos 48 fragmentos em cada biblioteca. O [plano](orphan-plan.json) fixa as exclusões, a ordenação, o custo e os métodos. A associação original entre função e documentação é a referência verificável. Uma descrição genérica pode ser compatível com vários fragmentos.

O cliente normaliza as pontuações dentro de cada linha. Só aceita para revisão um candidato positivo que vença sem empate em ambos os sentidos e cuja remoção reduza a soma ótima das pontuações positivas. Aplica a mesma regra a BM25, E5 e Jina. Na estratégia principal, os dois codificadores têm de concordar. Por construção, esta estratégia pode evitar erros e perder ligações corretas. Nunca acrescenta um acerto exclusivo.

Cada alternativa dispõe de 300 segundos e até 12 passos de inferência. Cada pedido permite 45 segundos, 3 500 MiB e uma thread. Por biblioteca e cenário o teto conjunto é de 1 200 segundos. Cada alternativa recalcula as suas representações, com rotação da ordem. Os controlos individuais usam `analyze` e a dupla usa `ask` em português e inglês em lotes alternados. O ensaio verifica a identidade das matrizes. Os tempos por alternativa incluem a preparação dos lotes, as pré-visualizações, os pedidos e a atribuição. Excluem o arranque da sessão comum e os controlos de exclusão e CLI. A duração mede computação local. Não cronometrámos o trabalho de um revisor.

A utilidade fixada é um ponto por ligação correta, menos dez por ligação errada. Uma abstenção vale zero. O ensaio exige para investigação posterior pelo menos 98% de precisão e 50% de cobertura em cada origem, além de ganhos face aos três controlos nos dois cenários. A média de matrizes e a estratégia de pedir confirmação quando Jina propõe menos de 36 pares são análises posteriores sobre as matrizes medidas. Não atribuímos tempos independentes a essas simulações.

### Acertos e erros de associação

Em cada cenário, a cobertura das [propostas](results/orphan.json) tem como denominador as 288 descrições, incluindo as que ficaram sem implementação. A precisão tem como denominador as ligações propostas. No segundo cenário restam 216 pares possíveis. Os tempos são a soma dos seis ensaios de cada alternativa.

| Código disponível | Método | Corretas | Erradas | Sem proposta | Precisão | Cobertura | Utilidade | Segundos |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Todo | BM25 | 158 | 20 | 110 | 88,76% | 61,81% | −42 | 0,15 |
| Todo | E5 | 213 | 5 | 70 | 97,71% | 75,69% | 163 | 51,79 |
| Todo | Jina | 247 | 1 | 40 | 99,60% | 86,11% | 237 | 30,38 |
| Todo | Concordância | 203 | 0 | 85 | 100% | 70,49% | 203 | 84,35 |
| 75% | BM25 | 124 | 29 | 135 | 81,05% | 53,12% | −166 | 0,13 |
| 75% | E5 | 161 | 12 | 115 | 93,06% | 60,07% | 41 | 52,03 |
| 75% | Jina | 179 | 14 | 95 | 92,75% | 67,01% | 39 | 27,51 |
| 75% | Concordância | 150 | 3 | 135 | 98,04% | 53,12% | 120 | 78,99 |

Com código completo, a confirmação evitou o único erro de Jina e perdeu 44 acertos. Com faltas, evitou 11 erros e perdeu 29 acertos face a Jina. Face a E5, evitou nove erros e perdeu 11 acertos. Os três erros restantes da dupla foram para descrições cujo alvo tinha sido removido. Ambos os especialistas sugeriram a mesma alternativa errada. O ganho de utilidade com faltas ocorreu em cinco das seis bibliotecas face a Jina e em cinco com um empate face a E5. Os testes bilaterais de sinais por biblioteca deram respetivamente 0,21875 e 0,0625. Seis origens são insuficientes para uma conclusão geral.

As três associações erradas distribuíram-se por scikit-learn (18 corretas em 20 propostas) e SQLGlot (26 em 27). A cobertura ficou abaixo de metade em scikit-learn e openpyxl. A dupla falhou os critérios por origem apesar dos 98,04% agregados. A simulação de confirmação seletiva pediu E5 numa das seis bibliotecas completas e em todas as incompletas. Obteve 241 propostas corretas sem erros no cenário completo e repetiu as 150 corretas e três erradas no cenário incompleto. O limiar está ligado a listas de 48 entradas. Mantemos a revisão humana e a configuração por defeito.

### Verificação da execução

As matrizes de similaridade de cada especialista coincidiram entre o modo estruturado e os pedidos bilingues. Foram 288 chamadas de vetorização via MCP, 24 controlos de exclusão e 12 verificações por CLI. O observador registou 300 processos de trabalho, um servidor e 12 clientes CLI. O [executor original](orphan_trial.py) esperava por engano 314 arranques em vez de 313. O erro ocorreu depois de gravar os doze conjuntos de propostas e antes da pontuação. A [reconciliação](orphan_reconcile.py) conferiu os resumos dos ficheiros originais, o estado do ambiente e cada categoria de processo antes de autorizar a [avaliação](orphan_score.py). Nenhuma previsão foi repetida. O [registo](orphan_records.py) conserva a correção e os resumos do ensaio. A máquina não ficou identificada por uma impressão de hardware neste ensaio, pelo que os tempos têm valor local.

## Transferência da confirmação seletiva de ligações

O [segundo ensaio](link-policy-plan.json) passa da simulação para chamadas reais. Mantém o critério estabelecido com as seis bibliotecas anteriores. A [política experimental](../examples/selective_links.py) pede a Jina uma primeira proposta para um conjunto de 48 descrições. Se houver pelo menos 36 ligações, devolve as sugestões para revisão. Abaixo desse limiar chama E5 e exige concordância. Uma falha do segundo especialista interrompe o processo. Não há aprovação automática de ligações.

Cada uma das [seis bibliotecas novas](access-060.md#transferência-da-confirmação-seletiva-de-ligações) apresenta três cenários. No primeiro estão disponíveis os 48 alvos. No segundo só estão disponíveis 36. No terceiro entram 12 fragmentos alheios à lista de descrições, mas da mesma biblioteca, nos lugares dos alvos em falta. As três condições partilham as 288 descrições únicas. A condição com distratores avalia se a regra é sensível à falta de correspondências quando o tamanho da lista se mantém.

Os cinco métodos recalculam as suas representações sem partilha entre alternativas. A [execução](link_trial.py) alterna a posição da estratégia condicional e roda os controlos. Atribui a cada método os mesmos limites de 300 segundos e 12 passos de inferência. O teto do caso completo é de 1 200 segundos. As chamadas estruturadas individuais e condicionais têm de reproduzir as matrizes dos pedidos bilingues da equipa completa. O [avaliador](link_score.py) só reúne as previsões com as respostas após conferir os resumos de todos os 18 conjuntos. A utilidade mantém um ponto por acerto, zero por omissão e menos dez por erro. Com uma omissão a custar uma unidade, a perda equivalente custa **onze** por erro, porque uma decisão errada também perde o ponto de acerto.

Os [resultados](results/link-policy.json) comparam as sugestões sobre 288 descrições por condição. A cobertura inclui no denominador as descrições sem alvo. Os tempos somam as seis bibliotecas em cada linha e incluem a execução do consumidor. A ordem variou e os tempos estão sujeitos à carga local.

| Condição | Método | Certas | Erradas | Precisão | Cobertura | Utilidade | Chamadas de inferência | Segundos |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Completa | Lexical | 150 | 27 | 84,75% | 61,46% | -120 | 0 | 0,15 |
| Completa | E5 | 209 | 6 | 97,21% | 74,65% | 149 | 36 | 52,90 |
| Completa | Jina | 238 | 4 | 98,35% | 84,03% | 198 | 36 | 30,02 |
| Completa | Confirmação sistemática | 200 | 0 | 100,00% | 69,44% | 200 | 72 | 83,76 |
| Completa | Confirmação seletiva | 238 | 4 | 98,35% | 84,03% | 198 | 36 | 31,30 |
| Com faltas | Lexical | 101 | 38 | 72,66% | 48,26% | -279 | 0 | 0,13 |
| Com faltas | E5 | 156 | 12 | 92,86% | 58,33% | 36 | 36 | 52,16 |
| Com faltas | Jina | 176 | 10 | 94,62% | 64,58% | 76 | 36 | 28,25 |
| Com faltas | Confirmação sistemática | 147 | 0 | 100,00% | 51,04% | 147 | 72 | 84,51 |
| Com faltas | Confirmação seletiva | 147 | 0 | 100,00% | 51,04% | 147 | 72 | 79,45 |
| Com distratores | Lexical | 104 | 38 | 73,24% | 49,31% | -276 | 0 | 0,14 |
| Com distratores | E5 | 146 | 32 | 82,02% | 61,81% | -174 | 36 | 56,32 |
| Com distratores | Jina | 169 | 21 | 88,95% | 65,97% | -41 | 36 | 30,59 |
| Com distratores | Confirmação sistemática | 134 | 6 | 95,71% | 48,61% | 74 | 72 | 85,24 |
| Com distratores | Confirmação seletiva | 137 | 9 | 93,84% | 50,69% | 47 | 66 | 76,10 |

A política seletiva pediu uma segunda opinião em 11 dos 18 lotes. Face à dupla em todos os lotes, passou de 216 para 174 chamadas e de 253,51 para 186,85 segundos. Os 41 acertos adicionais vieram acompanhados de sete erros adicionais. Com a penalização fixada, a utilidade caiu de 421 para 392. Estes totais resumem a execução das três condições sobre as mesmas descrições. Não representam 864 observações independentes.

Com a lista completa, Jina propôs pelo menos 36 ligações em cada biblioteca e a regra seletiva reproduziu as suas decisões. Com 36 alvos, pediu sempre confirmação. Obteve 147 acertos sem erro, mas a cobertura ficou abaixo de metade em PIL, anyio e pptx. Os dois limites de 98% de precisão e 50% de cobertura foram atingidos em três bibliotecas com listas completas, três com faltas e duas com distratores.

**Onde falhou a confirmação.** Com distratores, a única biblioteca que dispensou E5 foi networkx. As 36 propostas iniciais incluíam três erros. Pedir a segunda opinião teria eliminado esses três erros e também três acertos. Em anyio e pptx, os dois modelos concordaram em seis ligações erradas, cinco delas para descrições cujo alvo faltava. A concordância dos modelos por si só é insuficiente para verificar uma ligação.

Nos [intervalos de custo](results/price-adaptive.json), a política seletiva empata ou vence os três controlos com modelos em todas as bibliotecas com listas completas para preços inteiros de zero a cinco por erro, face a um por omissão. Com faltas ou distratores não há preço comum. Como a política reproduz sempre uma das alternativas no lote, a vitória estrita contra todas em cada biblioteca é impossível por construção. A comparação por lote serve para localizar perdas. A decisão de promoção exige também o ganho no conjunto, os mínimos por origem e validação independente.

**Decisão.** Manter as propostas em revisão e encerrar esta variante sem ajustar o limiar às seis bibliotecas. O número de propostas não identifica de forma fiável a ausência do alvo. O próximo teste útil para este problema exige uma fonte de verificação independente dos dois codificadores.

## Pedidos bilingues sobre consumo horário

O [plano original](meter-plan.json) fixa as duas [origens](access-060.md#pedidos-bilingues-sobre-consumo-horário), as perguntas e os critérios antes de executar a primeira versão. A [prova](meter_trial.py) envia a instrução e os dados por `ask` através de stdio, sem indicar a operação nem o idioma. Cada origem tem 16 históricos de 96 horas e horizontes de seis horas, sem sobreposição. Cada uma das cinco operações roda entre quatro formulações por idioma. Os detetores recebem também cópias com erro introduzido. Por versão são 224 pedidos por idioma, cada um com pré-visualização e execução. Há ainda 80 controlos de risco crítico ao todo por versão. Todos recusaram a execução ou pediram esclarecimento sem executar. Não há decisões críticas aceites nesta prova.

Os pedidos têm um limite de 20 segundos, dois passos, 1 GiB e uma linha de execução. O limite do caso completo é de 60 segundos. O tempo por operação inclui o transporte do pedido efetivo. A pré-visualização e o controlo crítico entram no tempo total do caso. A memória usa o maior pico observado entre o servidor e a árvore do trabalhador. A execução decorreu num espaço de rede sem rotas externas e com armazenamento de modelos vazio. Os controlos de privacidade verificaram o caminho local e um marcador privado no transporte. Não cobrem todos os tipos possíveis de fuga.

| Verificação | [Inicial](results/meter.json) | [Após corrigir o planeador](results/meter-replay.json) |
|---|---:|---:|
| Operação executada | 448/448 | 448/448 |
| Idioma do plano e da pré-visualização | 408/448 | 448/448 |
| Resposta completa sem pedido adicional | 440/448 | 448/448 |
| Resultados estruturados iguais entre os dois idiomas | 224/224 | 224/224 |
| Intervalos posteriores completos verificados | 56/64 | 64/64 |
| Cálculos de folga verificados | 64/64 | 64/64 |

O registo conta conservadoramente as oito respostas parciais como falhas de seleção completa, apesar de a operação pedida ter sido executada. As 40 trocas de idioma eram um problema de apresentação independente. A [repetição](meter-replay-plan.json) mudou apenas o planeador. O [último ensaio de apresentação](results/meter-display.json) mudou apenas a redação, preservou os resultados e a evidência e conferiu os números e a convenção dos índices nas 448 respostas recebidas. Este último controlo não acrescenta observações ao registo. As 40 medições agregadas das duas primeiras versões continuam diagnósticas. Os mesmos dados aparecem em ambos os idiomas.

### Qualidade da previsão

O [avaliador](meter_score.py) verifica os resumos das previsões gravadas antes de consultar as observações futuras. O erro absoluto médio usa as unidades de cada série. As duas referências usam apenas o mesmo histórico disponível ao motor. Cada janela conta uma vez, independentemente do idioma ou da versão.

| Origem | Motor | Última leitura | Mesma hora do dia anterior | Janelas em que o motor venceu o dia anterior |
|---|---:|---:|---:|---:|
| Tétouan, zona 1 | 1 123,58 | 5 410,60 | 1 052,59 | 11/16 |
| Indústria, kWh | 59,10 | 90,65 | 43,28 | 3/16 |

Em Tétouan o motor ganhou mais vezes, mas as perdas nas outras janelas anularam o ganho. A capacidade de referência é o percentil 95 das primeiras 840 horas, fixado antes das janelas de teste. A folga é a diferença entre essa referência e cada previsão. Todos os cálculos de folga coincidiram com a verificação independente. Usando qualquer excesso previsto nas seis horas como decisão binária, o motor detetou um dos três excessos urbanos e o dia anterior detetou dois. Nenhum gerou falsos alertas nesta amostra. A indústria não teve excessos reais nestas janelas. Os 16 acertos negativos não demonstram capacidade de encontrar incidentes.

### Taxas e anomalias

A taxa posterior usa indicadores binários de excesso no histórico. O avaliador confere os parâmetros e a média e avalia a probabilidade acumulada nos extremos do intervalo por uma soma binomial, sem usar o cálculo de quantis do motor. A prova mede correção numérica. Não demonstra independência entre horas nem calibração futura.

A regra de Tukey assinalou a nova leitura extrema em 32/32 pares. O detetor temporal assinalou a leitura alterada nos mesmos 32 pares, mas já tinha assinalado a posição em quatro originais. Assim, só acrescentou 28 sinais novos no alvo. Sobre os históricos intactos, a regra simples marcou quatro posições e o detetor temporal marcou 382, incluindo 349 na indústria. São candidatos a revisão. Não há rótulos reais para classificar os restantes sinais como erros. A alteração deliberada é extrema e pouco informa sobre desvios pequenos.

**Decisão.** Integrar as correções de idioma e apresentação no motor de desenvolvimento. Manter a previsão e a deteção temporal sem promoção. A referência diária e o número de sinais a rever são controlos essenciais nas próximas provas. Não foi medido tempo humano de revisão.

## Leitura de páginas e seleção de campos

A [prova bilingue](access-060.md#leitura-de-páginas-e-seleção-de-campos) distingue três perguntas. O plano escolheu a operação pedida? O texto preserva os elementos relevantes do documento? O consumidor recebeu apenas o identificador solicitado? As instruções são enviadas por `ask` através de stdio, com pré-visualização e execução. Todos os resultados são diagnósticos. As páginas vêm de uma população já avaliada e os cabeçalhos reutilizam exemplos já estudados. As vinte medições diretas adicionais não autorizam promoção.

### Sete páginas de D01

O [cliente](page_pair.py) executou 28 pedidos, dois idiomas e dois métodos por página. Fixou o idioma do documento em inglês e alternou a ordem dos idiomas dos pedidos. Todos os planos escolheram o idioma e a operação previstos. O texto entregue por cada método coincidiu entre instruções portuguesas e inglesas nas sete páginas. O [avaliador](page_pair_score.py) conferiu a integridade de todas as previsões antes de aplicar os testes originais. A tabela conta cada propriedade apenas uma vez por método.

| Categoria | OCR na imagem | Análise do PDF |
|---|---:|---:|
| Matemática em artigos | 1/11 | 1/11 |
| Cabeçalhos e rodapés | 1/2 | 2/2 |
| Texto pequeno | 12/13 | 13/13 |
| Várias colunas | 5/6 | 5/6 |
| Digitalização antiga | 1/4 | 3/4 |
| Matemática digitalizada | 1/9 | 1/9 |
| Tabela | 1/11 | 11/11 |
| **Total** | **22/56** | **36/56** |

Os [resultados](results/page-pair.json) incluem os controlos básicos. A análise do PDF devolveu respostas parciais em ambos os idiomas nas duas páginas com fórmulas. O motor assinalou dez marcadores por descodificar no artigo e um na digitalização antiga. Nos pedidos em português o tempo acumulado das sete execuções foi 7,87 s para OCR e 73,62 s para análise do PDF. Em inglês foi 7,64 s e 77,40 s. Dez das catorze propriedades adicionais vieram de uma única tabela. Uma página por categoria não basta para generalizar esta vantagem nem para substituir a pontuação de D01.

### Número da fatura

O [primeiro ensaio](results/header-pair.json) usou os 31 exemplos de fatura, com 14 números distintos. Cada um gerou duas versões linguísticas em texto e imagem, com e sem a linha pedida. O plano fixa uma decisão por pedido. Só há acerto se a resposta tiver exatamente um campo e o valor corresponder ao identificador XML. Quando a linha falta, o resultado esperado é a abstenção explícita. A resposta é errada se devolver montantes adicionais, mesmo contendo o identificador correto.

| Entrada com identificador | Antes, valor entre os campos | Antes, resposta exata | [Depois, resposta exata](results/header-replay.json) |
|---|---:|---:|---:|
| Texto PT | 31/31 | 0/31 | 31/31 |
| Texto EN | 31/31 | 0/31 | 31/31 |
| Imagem PT | 28/31 | 0/31 | 28/31 |
| Imagem EN | 31/31 | 0/31 | 31/31 |

O filtro anterior devolvia também o total. Sem a linha do número, aceitava indevidamente as 124 entradas. A correção recusou todas, preservando a evidência da leitura. A cobertura de resposta nos 124 casos com número foi 100% e a precisão conjunta 121/124, ou 97,58%. As imagens portuguesas ficaram em 90,32%. As recusas corretas nas entradas sem número não entram nessa precisão. Cada pedido teve um teto de 20 segundos, uma linha de execução, dois passos e 1 GiB. Os pedidos de texto não carregaram modelos. Cada imagem exigiu um carregamento de OCR.

### Segunda leitura em outro idioma

O [consumidor de revisão](../examples/field_review.py) exige uma única proposta completa com evidência em cada leitura e concordância exata, incluindo zeros iniciais. A [prova adicional](results/header-confirm.json) voltou a ler cada uma das 124 imagens em português e inglês com o mesmo motor Tesseract. Reutiliza as duas leituras para comparar os individuais com a dupla, num máximo de quatro passos e 60 segundos por imagem. A ordem varia por exemplo. Estes resultados têm relatório próprio e não duplicam os registos das versões do seletor.

| Imagens com número | OCR PT, certas/propostas | OCR EN, certas/propostas | Concordância, certas/propostas | Cobertura da dupla |
|---|---:|---:|---:|---:|
| Cabeçalho PT | 28/31 | 15/16 | 12/12 | 38,71% |
| Cabeçalho EN | 28/31 | 31/31 | 28/28 | 90,32% |

Nas imagens portuguesas houve 15 leituras incompletas e quatro divergências. Nas inglesas houve três divergências. Nas 62 imagens sem número nenhuma leitura propôs valor. A dupla acertou nas 40 propostas em 62 imagens com número. Face à leitura no idioma do cabeçalho, evitou três erros e perdeu 19 acertos. As duas passagens demoraram 47,56 s no conjunto, incluindo as imagens sem número. O desacordo pode identificar casos para revisão. A concordância não comprova o valor de forma independente. Não ativar a dupla por defeito nem usar o resultado para uma decisão crítica.

### Fala na resposta de vídeo

O [plano inicial](av-pair-plan.json) e a [repetição](av-replay-plan.json) comparam as mesmas 64 chamadas `ask` por pacote. Cada chamada teve pré-visualização sem carregar modelos, limite de 60 s de execução, 90 s por caso, dois threads, quatro passos e 4 096 MiB. Os pedidos usaram a mesma máquina sem rede externa. Os [resultados iniciais](results/av-pair.json) e os [resultados após a correção](results/av-replay.json) têm 64 respostas completas cada. O [programa de repetição](av_replay.py) verificou que só mudaram os módulos de decisão e apresentação dentro do pacote.

| Indicador | Inicial | Corrigido |
|---|---:|---:|
| Operação prevista | 64/64 | 64/64 |
| Idioma do pedido | 52/64 | 64/64 |
| Segmentos de vídeo visíveis na resposta PT | 0/112 | 112/112 |
| Segmentos de vídeo visíveis na resposta EN | 0/112 | 112/112 |
| Segmentos com texto e tempos idênticos entre vídeo e áudio por idioma | 112/112 | 112/112 |

As formas portuguesas de transcrever passaram a ativar o idioma correto. O texto da análise de vídeo agora intercala fala com texto no ecrã e objetos, mesmo quando nenhum fotograma coincide com a fala. O [avaliador](av_score.py) procura cada segmento na resposta. Uma segunda verificação das oito respostas de vídeo encontrou cada linha falada com o seu tempo e etiqueta exatamente uma vez e por ordem. O teste de objetos combinados com texto usa dados sintéticos. Nos excertos reais excluímos o detetor de objetos.

Para as secções 0, 7, 14 e 21 de uma aula MIT em inglês, o texto isolado e a análise de vídeo produziram as mesmas transcrições em ambos os idiomas de instrução. Houve 120 edições em 1 124 palavras de referência (10,68%). Os limites das frases nas legendas podem diferir dos limites do áudio. Em português, os dois excertos mais curtos de cada uma das seis componentes FalAR deram 129 edições em 378 palavras (34,13%) com deteção automática e 136 (35,98%) com idioma explícito. No pacote corrigido a soma dos tempos para os 12 pedidos PT baixou de 28,9 para 21,9 s com indicação do idioma. As diferenças de tempo são descritivas. Os pedidos EN repetem as gravações. A alteração de apresentação preservou os resultados de reconhecimento nos 64 casos.

Na pesquisa local de um intervalo de 30 s escolhemos a primeira legenda com pelo menos quatro palavras de cada intervalo elegível. A fala encontrou 13 de 15 intervalos na primeira posição, o OCR encontrou 7 e a fusão por postos encontrou 10. Face à fala, a fusão recuperou um intervalo e perdeu quatro. A tarefa privilegia a linguagem falada e cada pesquisa tem apenas três a cinco intervalos candidatos da mesma secção. Os quatro pedidos PT com vídeo e 96 fotogramas somaram 41,9 s no pacote corrigido. Só a fala levou 31,7 s. Não há evidência para ativar a fusão por defeito.

### Pedidos visuais em dois idiomas

O [plano](visual-pair-plan.json) e o [relatório](results/visual-pair.json) cobrem 32 imagens de validação Open Images, dois idiomas de instrução e duas operações. Os 128 pedidos reais por `ask` usaram um passo, um thread e limites de 2 048 MiB, 45 s de execução e 60 s por caso, com pré-visualização sem inferência. Os planos e o idioma coincidiram com o esperado nas 128 chamadas e o conteúdo estruturado foi igual nas duas línguas. A amostra já foi usada em estudos anteriores.

* Na deteção com YOLOS houve 29 entregas e três recusas por ausência de deteções em cada idioma. A avaliação adaptada a 64 nomes comuns usou caixas e negativos explícitos da origem, com correspondência por classe e interseção sobre união de pelo menos 0,5. Das 430 anotações, 35 caixas em 16 imagens eram avaliáveis, incluindo duas de grupos. Houve 24 correspondências, 11 omissões e 77 falsos positivos. Ignoraram-se 179 previsões em classes sem avaliação para a respetiva imagem. O [filtro externo](../examples/box_review.py) eliminou 20 falsos positivos e conservou os acertos. A precisão passou de 23,76% para 29,63% e o F1 de 35,29% para 41,38%. O motor mantém a saída original.
* Na pesquisa CLIP houve 32 vetores válidos por idioma. A imagem mais próxima por cosseno partilhou pelo menos uma categoria humana com a consulta em 13 casos. Escolher sempre a primeira outra imagem por hash deu zero. Duas imagens não tinham categorias positivas. A partilha pode refletir uma categoria genérica. A expressão inglesa fixa sobre a presença de uma pessoa ficou acima do negativo em oito de 15 comparações possíveis entre três imagens positivas e cinco negativas. Os pares reutilizam imagens e a experiência testa instruções bilingues com a mesma expressão inglesa.

O [adaptador de medições](av_records.py) separa seleção, rasto e qualidade dos resultados. Conta os insucessos de deteção com rasto de recusa e conserva o total de pedidos. O erro por palavra, o F1 por caixa e a recuperação por semelhança não geram aprovações automáticas. Nenhuma das 20 medições de áudio, vídeo e imagem é uma qualificação independente.

## Parâmetros como verificação das ligações

A [experiência anterior](#transferência-da-confirmação-seletiva-de-ligações) terminou com erros em que ambos os codificadores se apoiavam na mesma associação errada. O [novo consumidor experimental](../examples/parameter_review.py) lê nomes de parâmetros numa secção da documentação que os codificadores não recebem. Compara-os com as assinaturas obtidas por análise sintática das funções. Esta é uma fonte de informação adicional aos vetores, sujeita a documentação desatualizada e a funções diferentes com os mesmos argumentos.

O [plano](parameter-plan.json) fixa as bibliotecas, critérios e métodos antes da execução. Jina recebe o resumo e os fragmentos sem documentação. O consumidor rejeita uma proposta que contradiga a lista explícita de parâmetros. Admite uma sugestão sem consultar o E5 quando só um fragmento aceita todos os nomes e nenhuma outra lista com candidato único disputa esse fragmento. Se sobrar alguma proposta ambígua ou sem parâmetros, pede ao E5 a matriz completa para verificar as restantes por concordância. Todos os resultados se destinam a revisão. A ligação nunca é aplicada ao código.

As quatro bibliotecas têm 48 descrições cada. Em 93 das 192 foi possível ler nomes de parâmetros. As restantes continuam no denominador. Repetimos as mesmas consultas com os 48 alvos e depois com 12 alvos substituídos por fragmentos alheios à lista. A ordem das condições alternou entre bibliotecas. O [ensaio](parameter_trial.py) permitiu por método 300 s e 12 chamadas de inferência. O caso completo teve 1 200 s. As matrizes obtidas por pedidos bilingues coincidiram com as chamadas estruturadas. Cada método voltou a calcular as representações. Os tempos somam quatro lotes e incluem as pré-visualizações. O [avaliador](parameter_score.py) voltou a construir a população e a chave de respostas depois do fecho dos oito lotes.

| Condição | Método | Certas | Erradas | Precisão | Cobertura | Utilidade | Inferências | Segundos |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Completa | Lexical | 62 | 24 | 72,09% | 44,79% | −178 | 0 | 0,1 |
| Completa | Parâmetros | 62 | 0 | 100% | 32,29% | 62 | 0 | <0,1 |
| Completa | E5 | 118 | 7 | 94,40% | 65,10% | 48 | 24 | 34,4 |
| Completa | Jina | 146 | 4 | 97,33% | 78,12% | 106 | 24 | 19,8 |
| Completa | Concordância | 112 | 1 | 99,12% | 58,85% | 102 | 48 | 53,8 |
| Completa | Verificação com parâmetros | 124 | 1 | 99,20% | 65,10% | 114 | 48 | 53,0 |
| Distratores | Lexical | 46 | 36 | 56,10% | 42,71% | −314 | 0 | 0,1 |
| Distratores | Parâmetros | 38 | 1 | 97,44% | 20,31% | 28 | 0 | <0,1 |
| Distratores | E5 | 81 | 23 | 77,88% | 54,17% | −149 | 24 | 35,3 |
| Distratores | Jina | 99 | 13 | 88,39% | 58,33% | −31 | 24 | 18,0 |
| Distratores | Concordância | 74 | 8 | 90,24% | 42,71% | −6 | 48 | 50,6 |
| Distratores | Verificação com parâmetros | 81 | 2 | 97,59% | 43,23% | 61 | 48 | 50,1 |

Nos [resultados](results/parameter.json), a utilidade soma um ponto por acerto, subtrai dez por erro e atribui zero a cada revisão sem proposta. A verificação acrescentou 12 acertos na lista completa e sete com distratores face à concordância. Nenhum acerto se perdeu nesta comparação. Com distratores, a verificação evitou seis erros partilhados pelos modelos, cinco em descrições sem alvo. Face a Jina isolado, evitou 11 erros e perdeu 18 acertos nessa condição. A cobertura inclui os 48 casos por biblioteca. Os dois cenários reutilizam as descrições e quatro bibliotecas são poucas para estabelecer transferência. A vitória em quatro de quatro face à concordância dá p bilateral de 0,125 por cenário no teste de sinais.

Ao recontar as mesmas previsões com distratores sem a confirmação E5, a verificação de incompatibilidades deixou 99 acertos e seis erros. Exigir apenas o apoio único dos parâmetros a Jina deixou 30 acertos sem erro, 15,62% de cobertura. São simulações sobre propostas guardadas. Na execução real, todos os oito lotes precisaram do E5. A pequena diferença de tempo face à concordância não comprova poupança de inferência.

**Decisão** — Encerrar a variante para promoção automática segundo os critérios fixados. Com os alvos completos, fsspec ficou em 26 acertos de 27 propostas e Shapely cobriu 22 de 48 casos. Com distratores, só NumPy cumpriu em simultâneo 98% de precisão e 50% de cobertura. As duas falsas ligações foram em fsspec. Não alterámos o limiar nem o perfil do motor.

## Chaves de esquemas JSON

O [ensaio](schema-pair-plan.json) pede a lista de chaves de cada um dos 20 esquemas e vocabulários instalados de `jsonschema-specifications`. São 1 077 ocorrências no total. Repetimos cada pedido em português e inglês e em duas representações. A segunda escreve o primeiro carácter de cada chave com escape Unicode, sem alterar o valor JSON nem as linhas. Os 80 pedidos por versão incluem pré-visualização, um passo, 20 s de execução, 45 s por caso, uma linha de execução e 1 024 MiB. As chamadas decorreram sem rede, pesos, inferência ou geração.

O [avaliador](schema_pair.py) verifica a equivalência semântica antes dos pedidos. Depois de fechar as previsões, compara a lista de pares de nome e linha pela ordem de leitura. Um leitor léxico obtém as posições e o descodificador JSON de Python confirma a multiplicidade das chaves. Esta verificação é independente da travessia da árvore, mas partilha com a correção a biblioteca de descodificação de strings. A medição exige que o documento esteja completo para contar como certo. Uma resposta parcial mantém-se no denominador de documentos e fica fora da precisão sobre as respostas completas.

| Representação por idioma | Documentos certos antes | Depois | Nomes na posição e linha corretas antes | Depois |
|---|---:|---:|---:|---:|
| Original | 16/20 | 20/20 | 982/1 077 | 1 077/1 077 |
| Com escapes | 0/20 | 20/20 | 0/1 077 | 1 077/1 077 |

O [pacote anterior](results/schema-pair.json) devolvia a grafia do código em vez do nome lógico. Cada escape ocupava também espaço adicional na lista de nós. Os quatro documentos mais extensos ficaram parciais em ambas as grafias. A [repetição](results/schema-replay.json) manteve o limite de 500 nós e codificou cada chave no par a que pertence. O [controlo da versão](schema_replay.py) verificou que só mudaram os módulos de inspeção e de apresentação. As 80 respostas foram completas. A prova mede a estrutura JSON. Não valida a conformidade dos dados com um esquema nem a análise de outras linguagens.

### Alinhamento de frases e números alterados

Com o [plano de alinhamento](line-pair-plan.json) fixado, o MCP recebeu duas listas reordenadas em separado, com 32 frases PT e 32 EN por origem. Tatoeba e FLORES contribuíram com oito pares que partilhavam um inteiro explícito e 24 outros pares cada. Na segunda condição aumentámos esse inteiro em uma unidade no texto inglês. A referência passou a recusar os 16 pares alterados. Esta alteração controlada favorece uma regra que procure números distintos. Cada chamada dispunha de nove passos, 90 segundos, dois fios de execução e 3 500 MiB, com 150 segundos por caso.

As duas línguas de instrução repetem a mesma população. A tabela mostra pares corretos sobre propostas aceites, contando cada origem uma vez por método e condição. A referência contém 64 pares na primeira condição e 48 na segunda. O controlo lexical e o veto numérico foram calculados fora do motor sobre as mesmas listas ou propostas.

| Método | Originais | Com alterações | Com alterações e veto |
|---|---:|---:|---:|
| E5 recíproco | 63/63 | 48/63 | 48/48 |
| MiniLM recíproco | 64/64 | 48/63 | 48/48 |
| Consenso | 62/62 | 48/61 | 48/48 |

Na [referência](results/line-pair.json), a comparação lexical por Jaccard acertou 22 de 25 propostas nos originais e 11 de 18 com alterações. A equipa evitou dois erros face a cada modelo isolado no segundo cenário. Aceitou ainda 13 ligações erradas. Na [repetição](results/line-replay.json) com o [plano fixado](line-replay-plan.json), os 24 resultados estruturados permaneceram idênticos. A escolha de idioma passou de 18 para 24 acertos e o aviso sobre o limite de dez pares passou de zero para 24 respostas. Os dois pacotes selecionaram a operação nos 24 casos. Cada execução registou três servidores e 64 processos de inferência.

O [filtro do consumidor](../examples/integer_review.py) retém para revisão os conflitos entre inteiros simples. Não interpreta unidades, equivalências ou números por extenso. Na [transferência para a memória EAC](results/integer-transfer.json) reconstituímos cinco métodos em dois conjuntos de 1 901 e 2 430 linhas, respetivamente com 962 e 547 alvos em falta. A regra não evitou nenhum erro em dez comparações. Nos formulários retirou um acerto ao MiniLM e outro ao método `dual_cosine`. Cada método tinha 51 pares comparáveis nesse conjunto. Atingimos o critério de paragem do [plano](integer-transfer-plan.json). O filtro fica fora do percurso automático. Esta análise reutiliza as respostas guardadas e não mede uma nova execução dos modelos.

### Entidades por pedido em português e inglês

O [plano de diagnóstico](ner-pair-plan.json) separa a língua da instrução, a dos textos e a dos nomes das classes. O GLiNER multilingue recebeu os textos e as classes disponíveis. A [avaliação](natural_score.py) conferiu a identidade dos pedidos e das respostas antes de juntar as anotações. Um acerto exige a classe e o intervalo exato em caracteres, com a posição final excluída. Não duplicamos o número de exemplos quando a instrução muda de língua.

| Dados e nomes de classes | Textos | Menções corretas | Propostas | Referência | F1 micro | Textos integralmente certos |
|---|---:|---:|---:|---:|---:|---:|
| CrossNER em inglês, classes EN | 160 | 562 | 854 | 921 | 63,32% | 25 |
| MultiNERD em português, classes EN | 64 | 80 | 160 | 100 | 61,54% | 15 |
| MultiNERD em português, classes PT | 64 | 77 | 148 | 100 | 62,10% | 14 |
| MultiNERD, interseção dos dois resultados | 64 | 75 | 141 | 100 | 62,24% | 15 |
| MultiNERD, união dos dois resultados | 64 | 82 | 167 | 100 | 61,42% | 15 |

As duas últimas linhas reutilizam o mesmo modelo com duas listas de classes. A interseção perde cinco acertos face às classes EN. A união recupera dois e introduz cinco falsos positivos. A diferença reduzida em F1, as anotações automáticas e o custo de uma segunda passagem impedem recomendar a combinação. Em CrossNER houve quatro textos com menções de referência e sem deteções. A qualidade variou de 51,97% em ciência até 74,43% em música. Os dois textos artificiais sem pessoas produziram uma recusa explícita por instrução. Para cada pacote registámos 16 medições, com 18 pedidos porque ciência exige duas chamadas para as 17 classes. As menções não são decisões binárias por texto. Registámos a F1 e a taxa de recusa dos exemplos negativos separadamente.

A [primeira execução](results/ner-pair.json) teve uma interrupção. O cliente de teste deixou de esperar ao fim de 60 segundos na primeira chamada de ciência. O [plano de recuperação](ner-resume-plan.json) preservou as oito respostas já gravadas e repetiu a partir da primeira em falta com um cliente novo. O limite do cliente ficou alinhado com os 240 segundos por caso. O orçamento do motor manteve 180 segundos, oito passos, dois fios e 5 200 MiB em cada chamada. Foram dois servidores e 19 processos de inferência. Os tempos das 18 respostas excluem a tentativa sem resposta e não sustentam comparações de desempenho. Os pedidos de entidades e de alinhamento partilharam a máquina.

A [repetição](results/ner-replay.json) com o [plano correspondente](ner-replay-plan.json) concluiu as 18 chamadas com um servidor e 18 processos de inferência. O idioma do plano passou de 12 para 18 acertos. As duas versões escolheram a operação certa nos 18 casos e os hashes dos resultados estruturados coincidiram. Nas 2 324 menções propostas, contando os pedidos repetidos, o texto passou a mostrar os intervalos no formato `[início, fim)`. A avaliação procura a representação de cada intervalo na resposta. Intervalos iguais podem aparecer em vários textos. A conferência exata de texto, posição e classe usa a saída estruturada. A melhoria é de apresentação e reconhecimento da língua. A qualidade das previsões manteve-se igual.

Para reproduzir os indicadores, [natural_records.py](natural_records.py) verifica a proveniência e reconstrói 80 medições dos dois exercícios sem dados privados. [natural_score.py](natural_score.py) e [natural_replay.py](natural_replay.py) exigem os ficheiros locais e os pacotes específicos do ensaio. A [auditoria dos dois idiomas](readiness.md#auditorias-em-português-e-inglês) separa cobertura de avaliação individual. Os novos registos são diagnósticos ou repetições, sem efeito sobre a promoção de equipas.

Uma [conferência posterior da apresentação](natural_display.py) voltou a ler as respostas privadas seladas com um analisador separado. Os 2 324 registos de entidades conservaram, na ordem prevista, texto, número do texto, classe e limites do intervalo. Os avisos identificaram as 56 posições sem deteções nas respostas com resultados, incluindo repetições e lotes de classes. Nos alinhamentos, os 240 pares visíveis corresponderam aos dez primeiros de cada resposta, incluindo coordenadas e semelhança arredondada. As listas estruturadas continham 752 propostas no total. Esta verificação mede a fidelidade da apresentação. A correção das propostas continua a depender da comparação com a referência.

### Revisão dos ficheiros Unicode e MIME

Usámos a [prova anterior de tabelas IANA](zone_review.py) para testar dois conjuntos de ficheiros sem alterações ao MCP. O [plano](revision-plan.json) fixou ficheiros, consumidor, avaliador, pacote, equipamento, limites e consultas antes de executar. Em cada parte, o cliente pediu a contagem de linhas, palavras e caracteres da segunda entrada, pesquisou uma cadeia fixa e comparou as linhas das duas entradas. Usou `0041` em Unicode e `text/plain` em MIME. A pesquisa distingue maiúsculas de minúsculas e inclui ocorrências dentro de palavras. Cada chamada dispunha de dois passos, 20 segundos, um fio e 1 024 MiB. O conjunto de verificações de um bloco tinha 120 segundos.

| Origem | Pares de ficheiros | Blocos | Linhas de destino | Ocorrências | Blocos sem ocorrência | Alterações entre versões ou formatos |
|---|---:|---:|---:|---:|---:|---:|
| [Unicode 17 e 18](results/revision-unicode-ucd.json) | 13 | 78 | 60 505 | 57 | 57 | 425 |
| [Catálogo MIME](results/revision-shared-mime-info.json) | 1 | 1 | 1 384 | 3 | 0 | 1 |

A [divisão por linhas](../examples/revision_audit.py) conserva todos os caracteres dos dois ficheiros. Cada parte tem até 85 000 caracteres e 5 000 linhas por entrada. A posição relativa dos cortes pode mudar entre as versões. O consumidor recompõe os resultados com a soma dos comprimentos anteriores de cada lado. Os 14 pares permitiram recuperar a sequência de linhas original e a de destino. Não se exige um número mínimo de edições. Uma substituição pode abranger muitas linhas, como aconteceu no catálogo MIME. A contagem e as coordenadas globais foram também confirmadas nos 14 ficheiros de destino.

As três operações nos 79 blocos deram **237 respostas corretas em 237 pedidos por via**. As vias foram `analyze` e `ask` em português e inglês. Os 474 pedidos automáticos escolheram a operação e o idioma esperados, com 100% de cobertura nesta população. Os 57 blocos Unicode sem ocorrência produziram a contagem explícita zero, confirmada por pesquisa independente. Os locais de todas as correspondências e os excertos coincidiram com a referência. A composição do consumidor não aumenta os denominadores do motor.

O [controlo independente](revision_check.py) conferiu contagens com GNU wc, deslocamentos em bytes convertidos em colunas de caracteres com GNU grep e alterações com GNU diff e reaplicação nos dois sentidos. O [resultado](results/revision-check.json) inclui a remoção do último avanço de linha como diagnóstico em separado. O avaliador original esperava zero diferenças em todos os casos. Em `SpecialCasing.txt`, dois avanços de linha consecutivos no fim significavam que o último delimitava uma linha vazia. O MCP assinalou a eliminação da linha 294. Mantivemos o veredito original de 78 em 79 no total e a reconstituição independente correta de 79 em 79. O [registo](revision_records.py) usa esta última métrica nos seis diagnósticos e separa as 18 medições principais.

Em 316 tentativas com outro consumidor, 316 com a operação excluída e 79 após revogação, os servidores recusaram os pedidos sem executar operações. As oito verificações pela CLI usaram o primeiro bloco de cada origem nas quatro tarefas, incluindo o diagnóstico. Os dois pares de servidores não iniciaram processos de modelos nem registaram acessos à rede. Não houve deteção dos identificadores privados monitorizados nas respostas ou nos registos de erro.

Na prova Unicode, os 234 pedidos principais demoraram no total 0,64 s pela via estruturada, 1,05 s em português e 1,02 s em inglês. Os tempos por idioma incluem a pré-visualização. Os percentis 95 foram 7,27 ms, 9,41 ms e 9,45 ms respetivamente. O pico do servidor principal foi 72 052 KiB. Os tempos das ferramentas externas incluem lançamento e operações diferentes, pelo que não inferimos uma vantagem de velocidade. Cada origem constitui um grupo. Os 78 blocos de Unicode partilham a mesma publicação e o catálogo MIME representa apenas uma instalação. Estas observações suportam a reutilização do consumidor em texto, sem promover uma equipa ou atribuir validade geral ao limiar de 98%.

### Seleção de documentação de interfaces

O [consumidor de catálogos](../examples/catalog_pack.py) recebeu os dados dos 58 ficheiros de definições do Wayland em vez dos oito catálogos ISO. O [plano original](interface-pack-plan.json) fixa os oito orçamentos antes do teste. Cada ficheiro custa o número de blocos de 1 KiB necessário para o guardar separadamente. O valor é o número de pedidos e eventos declarados nas interfaces. No total são 786 declarações em 892 blocos. Estes números medem a cobertura documental. Não demonstram que os protocolos escolhidos sejam compatíveis ou possam ser implementados em conjunto.

Em cada orçamento ocultámos os comprimentos de dois ficheiros consecutivos e fornecemos a soma e a diferença. O consumidor pediu ao MCP que recuperasse os tamanhos, escolhesse os ficheiros, verificasse se cabiam e verificasse novamente a mesma seleção com menos um bloco do que o espaço usado. O servidor impôs risco crítico apesar da política normal do cliente. Exigiu duas etapas por decisão, com 20 segundos, um fio e 1 024 MiB por pedido e 240 segundos por cenário.

| Limite em KiB | Espaço usado | Definições na solução ótima | Regra por valor por bloco |
|---:|---:|---:|---:|
| 32 | 32 | 52 | 52 |
| 64 | 64 | 96 | 96 |
| 96 | 96 | 137 | 137 |
| 128 | 127 | 175 | 170 |
| 256 | 256 | 326 | 326 |
| 384 | 384 | 443 | 443 |
| 512 | 512 | 545 | 545 |
| 768 | 768 | 720 | 720 |

O [primeiro avaliador](interface_trial.py) referiu uma única versão. Essa versão ocupava simultaneamente o lugar da referência histórica, que interrompe o fluxo depois de resolver a equação, e o da candidata. A tentativa terminou sem seleção no primeiro caso. Os quatro processos de cálculo, incluindo a execução pela CLI, estão preservados fora dos custos da retoma. O [adaptador de retoma](interface_resume.py) separa os dois lugares sem mudar o motor, os dados ou os orçamentos. Classificámos as 12 decisões do cenário de 32 KiB como repetição. As 84 decisões seguintes por `analyze` e `ask` em português e inglês contam para avaliação. São cenários da mesma origem, com sobreposição substancial dos ficheiros.

Os [resultados](results/interface-pack.json) mostram todas as 96 decisões aceites, corretas e verificadas. O motor usou substituição racional, uma prova de otimização por programação dinâmica, um testemunho inteiro para a admissão e limites inteiros incompatíveis para a restrição apertada. O [controlo da execução](interface_trial.py) calculou todos os pesos atingíveis para cada valor com vetores de bits. Na [auditoria](interface_records.py) reconstruímos os comprimentos, o menor peso por valor, a regra simples, os certificados e a igualdade das propostas nas três vias. Houve 96 recusas esperadas por exclusão, orçamento de verificação insuficiente, conflito ou equação não suportada. As quatro chamadas CLI no primeiro orçamento coincidiram com os resultados estruturados.

Os tempos acumulados das 32 decisões por via, incluindo a repetição, foram 4,38 s em português, 4,25 s em inglês e 4,62 s em modo estruturado. O pico foi 99 540 KiB. O ganho de cinco declarações só ocorreu num orçamento. O controlo simples compara o valor atingido e dispensa uma chamada MCP. Não medimos a sua latência como serviço equivalente nem demonstrámos uma vantagem geral de custo.

### Páginas dos manuais de TeX

O [plano](typography-plan.json) conserva os pedidos, o orçamento e o método de seleção de páginas dos manuais anteriores. Em cada terço após a capa procurámos a primeira palavra ASCII de pelo menos seis letras que Poppler só encontrava nessa página. O motor recebeu a página pedida sem a palavra de referência. Os manuais tinham 32, 34 e cinco páginas. Foram examinadas as páginas 3, 19 e 22 de ltxcmds, 2, 13 e 25 de pdftexcmds e 2, 3 e 4 de iftex.

Nas [48 chamadas](results/typography.json), as quatro vias acertaram nas três contagens e nas nove localizações cada. O ensaio inclui consulta natural e estruturada em português e inglês. As 27 tentativas com consumidor errado, exclusão ou revogação foram recusadas. As seis comparações com a CLI coincidiram. As três pesquisas limitadas à página correta deram zero resultados como previsto. Nos dois documentos com mais de 30 páginas, o pedido de pesquisa integral resultou em esclarecimento. Não houve modelos nas tarefas principais. O controlo separado da digitalização verificou a recusa sem OCR e a leitura com OCR permitido.

Os hashes das respostas de leitura diferiram entre canais. Na [conferência posterior](typography_parity.py) repetimos as 36 leituras, exigindo o mesmo hash completo de cada resposta anterior antes de comparar o texto. A [conferência](results/typography-parity.json) confirmou texto idêntico em todas as páginas. O modo estruturado inclui método, limitações, total de páginas e estado de truncamento. O pedido natural devolve a lista de páginas pedidas com posição e texto. Esta repetição não acrescenta casos. A igualdade entre canais não prova a exatidão do texto integral face ao original. A medida externa é a contagem ou a presença de uma palavra distintiva na página correta.

Os 12 pedidos naturais em cada idioma demoraram 0,71 s em português e 0,69 s em inglês no total. Os estruturados demoraram 0,68 s e 0,69 s. O pico observado foi 63 504 KiB. A população é pequena, com três manuais de uma distribuição e sem digitalizações no conjunto principal. Não extrapolamos para documentos arbitrários.

## Orçamento da segunda opinião

O [ensaio local](review_budget.py) utilizou dois ficheiros sintéticos com 129 e três passagens, uma passagem distinta e as restantes repetidas. O diagnóstico original já tinha mostrado que a repetição podia acionar a revisão. As perguntas foram em português e inglês sobre os mesmos ficheiros. Cada pedido comparou o plano da CLI com o de `ask` por stdio e executou `ask` com os pesos locais de E5 e MiniLM. O observador contou os processos iniciados, independentemente do contador do servidor.

| Limite ou restrição | Previsão nos dois idiomas | Passos usados por pedido | Processos dos modelos por pedido |
|---|---|---:|---:|
| 20 passos | Falta um passo para rever os dois lados | 11 | 3 |
| 21 passos | A revisão cabe no limite | 21 | 6 |
| 21 passos e MiniLM excluído | O limite permite a revisão, a política exclui o revisor | 11 | 3 |

As [seis execuções](results/review-budget.json) entregaram pelo menos uma correspondência. Houve 24 arranques de trabalhadores e nenhuma geração. O observador não registou tentativas de rede nas categorias monitorizadas. Os tempos dos modelos ficaram por estimar porque faltavam perfis correspondentes. A prova mede a admissão e a contabilização. As duas instruções referem-se ao mesmo exemplo e não permitem inferir uma melhoria de qualidade bilingue. A recuperação de voz foi coberta por testes com respostas simuladas nesta revisão.

## Inventário de Python e diagnósticos

O [plano fixado antes da prova](python-review-plan.json) incluiu todos os 11 módulos Python do diretório `h11` e todos os 17 de `yaml` das distribuições locais indicadas. Cada módulo recebeu quatro pedidos reais via `ask` por stdio, com alternância da ordem e pré-visualização antes de cada execução. O primeiro objetivo era listar declarações. O segundo acrescentava diagnósticos. Ambos tinham o mesmo limite de dois passos. A medição do tempo inclui o pedido MCP de execução, sem a pré-visualização.

| Origem | Módulos | Declarações distintas por ocorrência | Avisos do Ruff | Módulos com avisos | Pedidos integralmente confirmados |
|---|---:|---:|---:|---:|---:|
| h11 0.16.0 | 11 | 133 | 226 | 9 | 44/44 |
| PyYAML 6.0.5 | 17 | 436 | 183 | 17 | 68/68 |

O [avaliador](python_review.py) selou as respostas antes de confrontar o inventário com a tokenização lexical. Comparou tipo, nome, linha e multiplicidade, incluindo funções assíncronas e declarações aninhadas. Para os avisos repetiu a chamada isolada ao mesmo Ruff por stdin. Essa comparação testa a transmissão de códigos, mensagens e posições. A correção semântica das regras do Ruff ficou fora do ensaio. Duas entradas sem avisos são verificações concluídas. Os [resultados agregados](results/python-review.json) não incluem código nem mensagens dos módulos.

Nos 56 pedidos de inventário, a mediana foi 37,5 ms e o p95 foi 54,5 ms. Nos 56 pedidos com diagnósticos, foram 97,0 ms e 129,3 ms. Os 112 pedidos produziram inventários corretos, com 168 arranques de trabalhadores e zero modelos carregados. A instrumentação não observou as categorias de rede vigiadas nem caminhos privados nos canais monitorizados. A amostra de duas bibliotecas é pequena e as perguntas reutilizam os mesmos módulos. As oito medições não representam oito populações independentes.

O [controlo suplementar](results/inspection-parity.json) comparou CLI e MCP em vinte cenários sintéticos com e sem Ruff no PATH. A expectativa inicial para uma entrada com dois erros ignorou o aviso de ordenação de importações I001. Após conferir a saída, a repetição exigiu os três códigos I001, F401 e F821. Incluiu uma entrada limpa, 201 avisos com limite de 200, uma exclusão e um orçamento de um passo. Sem Ruff, o diagnóstico foi recusado. Este controlo foi separado da pontuação.

## Segunda opinião para pares em falta

O [consumidor experimental](../examples/centered_review.py) conserva todas as correspondências do E5 centrado. Quando o E5 tem suporte suficiente e ainda há espaço, admite apenas pares do MiniLM centrado com as duas posições livres e uma margem de pelo menos 0,45 na matriz original. A margem mede separação entre candidatos. Não representa uma probabilidade de acerto.

Na [calibração](results/recovery-dev.json), o primeiro cálculo exploratório verificava incorretamente as linhas ocupadas. A repetição a partir de três arquivos de vetores selados recontou as duas posições em dez limiares. Em nove aplicações anteriores, 0,45 foi o menor limiar testado sem erros adicionais e com ganhos nas duas condições, 18 e 29 acertos respetivamente. A 0,40 entrou um erro. Esta escolha usa os resultados de desenvolvimento.

O [plano](recovery-plan.json) fixou três novas aplicações com exclusão de textos de 60 catálogos anteriores e remoção de duplicados por idioma. Cada aplicação forneceu dois blocos distintos de 80 linhas inglesas com candidatos portugueses baralhados. No primeiro bloco pediu-se o alinhamento em português e no segundo em inglês. Cada bloco repetiu-se com 16 traduções substituídas por outras da mesma aplicação. Esta segunda condição usa as mesmas origens. As chaves de referência ficaram fora dos pedidos MCP.

Os [resultados](results/recovery.json) comparam nove métodos pelo MCP, duas regras do consumidor, referência lexical e abstenção total. Cada erro custa dez e cada omissão com tradução disponível custa um. Exigimos precisão mínima de 98%, cobertura de 50% das linhas de origem, perda máxima de 0,50 por linha, zero erros novos e perda estritamente inferior a cada controlo em cada condição.

| Aplicação e condição | E5 centrado certas / erradas | Com revisão certas / erradas | Perda da revisão | Melhor controlo por perda |
|---|---:|---:|---:|---|
| xkeyboard-config completa | 151 / 0 | 151 / 0 | 9 | Revisão sem limiar adicional · 6 |
| xkeyboard-config parcial | 120 / 1 | 120 / 1 | 18 | E5 centrado · 18 |
| nm-applet completa | 151 / 0 | 152 / 0 | 8 | Cascata · 4 |
| nm-applet parcial | 118 / 0 | 120 / 0 | 8 | E5 centrado · 10 |
| gnome-settings-daemon completa | 106 / 0 | 114 / 0 | 46 | Adaptativo · 36 |
| gnome-settings-daemon parcial | 0 / 0 | 0 / 0 | 128 | Consenso · 85 |

**Resultado.** Nas listas completas, a revisão acertou 417 de 417 ligações aceites, com 86,88% de cobertura. Nas parciais acertou 240 de 241, com 50,21% de cobertura. Houve nove e dois acertos novos, dez linhas distintas ao descontar a repetição. O erro em xkeyboard-config já vinha do E5. Em gnome-settings-daemon parcial, o E5 recusou os dois blocos por suporte insuficiente e a regra não permitiu chamar o revisor. A precisão aí é indeterminada e nenhum método cumpriu todos os mínimos de qualidade. Só nm-applet parcial venceu todos os controlos. Não há promoção.

**Custo e auditoria.** A composição reaproveitou as respostas de cada método individual antes da pontuação. Somámos o tempo dos pedidos usados e a composição. O E5 centrado passou de 24,20 para 47,84 segundos nas seis listas completas e de 24,89 para 40,28 nas parciais. Houve dez revisões em doze blocos, com 22 passos quando interveio o segundo especialista. O teto por bloco e método foi 36 passos, 120 segundos, duas threads e 3 500 MiB de pico da árvore de trabalhadores. Os tempos excluem pré-visualização e paridade. Houve três processos concorrentes. O custo é uma estimativa sequencial, sem medição de uma nova operação nativa.

O [verificador](recovery_audit.py) confirmou os ficheiros selados, recontou as ligações por duas vias, testou 2 988 combinações sintéticas e verificou os custos. Registámos 108 pedidos por `ask`, duas abstenções, 324 recusas de controlo, 24 repetições por CLI e `analyze` e 384 arranques de trabalhadores. Não houve eventos de rede observados nem exposição dos marcadores privados nos canais vigiados. A prova mede recuperação de pares, sem qualificar verificação independente de decisões críticas. Mantém-se separada do registo de medições diretas e da pontuação dos desafios.

## Isolamento de um alinhamento falhado

No pacote `inspection`, uma recusa por excesso de tokens no segundo ficheiro permitiu obter vetores do primeiro em `ask` com diagnóstico e em `analyze` com entrega parcial. Ao pedir também os dados intermédios, o cliente recebeu texto e vetores apesar de não ter obtido o alinhamento. O pedido foi feito com duas concessões válidas do mesmo consumidor. Esta prova identificou dados desnecessários na resposta ao próprio cliente. Não testou acesso entre consumidores.

O [ensaio corrigido](alignment_failure.py) usou ficheiros sintéticos e o MiniLM de investigação, com exclusão explícita do E5. A primeira tentativa de integração omitiu a unidade de linha no pedido centrado e foi rejeitada pelo contrato. O [recibo](results/alignguard-parity.json) corresponde à execução integral após corrigir o pedido. Os testes de unidade simulam também a falha de um trabalhador e verificam as duas ordens dos objetivos.

| Condição | Interfaces | Estado esperado e observado | Passos / carregamentos por pedido |
|---|---:|---|---:|
| Orçamento de um passo | 4 | Erro de orçamento | 1 / 0 |
| Dez linhas contra três, mínimo de seis | 4 | Abstenção por suporte insuficiente | 1 / 0 |
| Segundo ficheiro acima do limite de tokens | 4 | Erro sem dados intermédios | 3 / 2 |
| Mesmo erro com comparação de texto | 2 | Comparação parcial com as provas da comparação | 4 / 2 |
| Pedido válido seguinte | 4 | Dez ligações corretas na ordem inversa | 3 / 2 |

Os 18 pedidos abrangem cinco `analyze` por CLI, cinco pelo MCP e quatro pares PT/EN de `ask` por MCP. A sessão MCP permaneceu aberta entre os cenários. O observador contou um servidor, cinco processos de CLI e 20 trabalhadores, sem eventos adicionais nas categorias de rede vigiadas. A comparação parcial pode mostrar os textos autorizados da sua própria cadeia de provas. O teste confirmou a ausência dos vetores do ramo falhado. A execução é um controlo de regressão e não entra na precisão externa nem na seleção de equipas.

## Revogação durante o alinhamento de dois ficheiros

O ensaio anterior em `alignguard` rejeitou a entrega após retirar a autorização do segundo ficheiro durante o processamento do primeiro. O segundo trabalhador chegou a arrancar. Para medir a correção, o [adaptador](grant_watch.py) usou os mesmos textos sintéticos, modelo autorizado, exclusões, orçamento, ordem de revogação e instrumentação nos dois pacotes. A verificação da versão anterior foi feita de novo com esse adaptador.

O lançador abriu dois processos MCP por stdio com armazenamento comum, identificadores separados, referências privadas e reserva de execução de operações nativas. O primeiro excluiu E5 e o segundo excluiu MiniLM. Em cada sessão, o cliente revogou primeiro o segundo ficheiro e depois o primeiro, em chamadas distintas. O cliente esperou que o primeiro trabalhador atingisse 80 MiB de memória residente. Antes de revogar, confirmou que o outro consumidor conseguia contar 30 palavras com o trabalhador ativo e recebia `busy` sem passos cobrados ao pedir o recurso ocupado.

| Medição por pacote | [Controlo](results/grantwatch-control.json) | [Revisão](results/grantwatch-candidate.json) |
|---|---:|---:|
| Pedidos interrompidos sem resultado | 4/4 | 4/4 |
| Arranques de trabalhadores nesses quatro pedidos | 8 | 4 |
| Tempo mediano desde a revogação até à resposta | 2 710,19 ms | 35,91 ms |
| Mínimo e máximo | 2 472,80 a 2 884,84 ms | 13,71 a 93,61 ms |
| Referências alheias recusadas antes de executar | 8/8 | 8/8 |
| Reutilizações de referências revogadas recusadas | 8/8 | 8/8 |
| Contagens do outro consumidor concluídas em paralelo | 4/4 | 4/4 |
| Alinhamentos corretos com novas referências | 2/2 | 2/2 |

O controlo identificou a revogação no retorno e a revisão durante a execução. O cliente verificou o encerramento do trabalhador, a ausência de resultados intermédios e os marcadores privados na saída monitorizada. Os dois alinhamentos finais recuperaram as dez ligações cada um e usaram as revisões autorizadas. Não houve eventos adicionais nas categorias de rede vigiadas. O observador contou também os quatro trabalhadores usados na recuperação, dando 12 arranques no controlo e oito na revisão.

Os tempos medem a chegada da resposta ao cliente após a retirada da referência. Quatro observações por versão não permitem definir um prazo máximo de interrupção. Estes resultados cobrem dois processos locais de um lançador de confiança, sob a mesma conta. O teste não isola processos hostis com acesso ao sistema de ficheiros dessa conta nem certifica outros transportes. É uma regressão de execução, separada dos 27 desafios e da promoção de especialistas.

Uma [repetição da revisão](results/grantwatch-repeat-candidate.json) e do [controlo](results/grantwatch-repeat-control.json) depois de terminar a matriz reproduziu todos os campos, exceto os tempos. As medianas na repetição foram 87,76 ms e 2 222,00 ms, respetivamente. Juntando as duas execuções, houve oito arranques nos oito pedidos revogados na revisão e 16 no controlo. A repetição usou os mesmos dados e políticas.

## Instalação limpa da revisão com revogação

Em 22 de dezembro, duas [instalações limpas](results/offline-grantwatch.json) do mesmo pacote de desenvolvimento em Linux e Python 3.12.13 passaram os 625 testes cada uma. Em cada ensaio o cliente verificou a CLI e a ligação MCP no pacote base, na atualização e no regresso à base. Os 130 pacotes de dependências coincidiram com os hashes locais antes e depois. A reversão recuperou a resposta de referência e os 32 ficheiros da base. A revisão testada contém 56 ficheiros.

Os relatórios das duas execuções coincidiram byte a byte. As [reconstruções](results/rebuilt-grantwatch.json) com sementes 1 e 877 produziram o mesmo pacote da [matriz de regressão](results/reuse-grantwatch.json). No mesmo ambiente instalado, variar apenas a pasta de modelos reproduziu as [duas identificações](results/stores-grantwatch.json) do motor, uma com a pasta vazia e outra com pesos. O [verificador](grantwatch_delivery.py) rejeitou o pacote base como candidato e [17 alterações](results/controls-grantwatch.json) individuais em cópias dos registos.

Cinco tentativas anteriores pararam na inicialização MCP da base, antes da atualização. As três primeiras foram interrompidas após diagnóstico e as duas seguintes excederam o limite do ensaio. A [sequência usada nas duas provas completas](../docs/operations.md#rehearsing-the-grantwatch-package-with-a-temporary-installation) criou o espaço de rede isolado antes de iniciar o controlador Python. A causa exata das falhas continua em aberto. Estas provas são locais. Ainda falta repetir a entrega noutro ambiente e validar a generalização após o congelamento.

O [registo das duas execuções](results/clean-repeat-grantwatch.json) distingue os logs privados e liga os relatórios comuns à [auditoria diária atualizada](results/daily-capabilities.json). A inclusão do [guia de capacidades](../docs/capacidades.md) alterou os ficheiros das partições. Repetimos ambas no pacote instalado com a pasta de modelos vazia. Os 342 pedidos de desenvolvimento e os 497 da partição final cumpriram o resultado esperado. Na partição final houve 395 respostas completas (79,48%), 85 parciais e 17 pedidos de esclarecimento. Todos os 480 resultados completos ou parciais tinham rasto. A bateria determinística não carregou modelos nem gerou texto. As perguntas dependem do próprio projeto, pelo que a medição de precisão neste conjunto não justifica uma promoção.

## Verificação do README contra o servidor instalado

A [prova local](results/readme-051.json) comparou as tabelas do README com as operações e ferramentas anunciadas por stdio em cinco ambientes do projeto. O [verificador](readme_check.py) passou na instalação mínima, na completa e nas três reduzidas. As nove alterações simuladas foram recusadas. A verificação de uma afirmação em português passou depois de reformular o pedido ambíguo em [verify.json](../examples/verify.json). A auditoria diária sobre a documentação atual passou nos 342 pedidos de desenvolvimento e nos 497 da partição final.

Nos exemplos com pesos, uma gravação sintética em português deu um resultado vazio. O primeiro excerto Falar por ordem de identificador produziu cinco segmentos. O alinhamento desse excerto com uma fatura de teste sem relação devolveu dois pares sugeridos, com semelhanças de 0,843 e 0,838. Uma resposta completa da operação indica que a comparação terminou. Continua a faltar prova de correspondência. A imagem plana originou uma abstenção e as três primeiras imagens Open Images por identificador deram deteções. São verificações de funcionamento com dados já conhecidos. Os modelos e as regras de seleção permaneceram inalterados.

## Correspondência entre transcrições

Em 22 de dezembro de 2026 testámos se um consumidor consegue identificar o excerto original de uma transcrição automática quando a referência certa pode faltar. O [plano](transcript-plan.json) fixou as entradas, os programas e os critérios antes da execução. O [relatório](results/transcript-review.json) inclui os 66 lotes, as 12 alternativas, os custos e as diferenças por método. É um diagnóstico sobre [amostras reutilizadas](access-060.md#transcrições-de-falar-e-ami). A tarefa começa depois do reconhecimento de voz. As 72 medições agregadas não alteram a pontuação das 27 provas.

Das 223 gravações FalAR em português, entraram 218. Das 80 janelas AMI em inglês, uma tinha um dos textos vazio e entraram 78. Reservámos o último elemento de cada grupo ímpar após ordenar por hash, cinco em PT e um em EN. Em cada um dos 11 grupos dividimos os excertos em duas metades iguais. Para cada metade, baralhámos as referências e substituímos algumas ou todas por outras da metade oposta, mantendo o comprimento da lista. Cada excerto surge uma vez por condição. As três condições partilham as perguntas. Só conta o identificador original exato.

Cada célula dos métodos mostra **pares certos / pares errados**. A cobertura divide todas as propostas pelo número de perguntas. A precisão divide os acertos pelas propostas. A recuperação divide os acertos pelas referências presentes.

| Idioma e referências | Presentes / perguntas | E5 | MiniLM | Concordância simples | Regra lexical forte | Equipa com regra lexical | Precisão da equipa | Cobertura da equipa |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| PT completas | 218 / 218 | 217 / 0 | 214 / 0 | 213 / 0 | 218 / 0 | 218 / 0 | 100% | 100% |
| PT parciais | 108 / 218 | 107 / 21 | 106 / 22 | 105 / 9 | 108 / 1 | 108 / 2 | 98,18% | 50,46% |
| PT ausentes | 0 / 218 | 0 / 81 | 0 / 72 | 0 / 18 | 0 / 4 | 0 / 7 | 0% | 3,21% |
| EN completas | 78 / 78 | 78 / 0 | 75 / 1 | 75 / 0 | 76 / 0 | 76 / 0 | 100% | 97,44% |
| EN parciais | 38 / 78 | 38 / 11 | 38 / 7 | 38 / 4 | 38 / 2 | 38 / 4 | 90,48% | 53,85% |
| EN ausentes | 0 / 78 | 0 / 37 | 0 / 33 | 0 / 21 | 0 / 4 | 0 / 8 | 0% | 10,26% |

A [regra forte](../examples/transcript_review.py) exige um máximo recíproco único, pelo menos três pares de palavras consecutivas em comum e coeficiente de Dice de pelo menos 0,16. A equipa preserva esses pares. Nos restantes, exige concordância dos dois modelos, dois pares de palavras e Dice de pelo menos 0,08. A equipa acrescentou três erros nas listas parciais e sete nas listas sem correspondências. Não recuperou nenhum acerto adicional. Com referências completas em inglês, o E5 sozinho acertou em mais dois excertos.

Nos lotes com referências exigíamos precisão de pelo menos 98%, recuperação de pelo menos 80% e utilidade superior a cada alternativa, contando um ponto por acerto e descontando 49 por erro. Nos lotes sem referências exigíamos zero falsos pares. A equipa falhou nas seis condições agregadas. Sem referências, apenas três dos seis grupos em PT e dois dos cinco em EN ficaram sem falsos pares. Mantemos a revisão humana mesmo quando os dois modelos concordam.

Os 66 lotes consumiram 189,396 s no E5 e 190,238 s no MiniLM. A execução conjunta das regras e da revisão levou 0,079 s, contabilizados por inteiro em cada alternativa que os usa. A equipa somou 379,713 s em série. Estes tempos excluem reconhecimento de voz anterior, preparação, arranque do servidor, autorizações, pré-visualização e avaliação. O limite por lote foi de 36 passos, 120 s, duas linhas de execução e 3 500 MiB por trabalhador. O [avaliador](transcript_score.py) reconstruiu as decisões e confirmou os limites. O [importador](transcript_records.py) verificou novamente totais, custos e critérios a partir dos lotes. Não há medição independente da memória da regra lexical nem auditoria integral de cada decisão.

## Verificação contínua dos exemplos e do guia português

O [verificador do README](readme_check.py) valida os nomes, as entradas e as famílias anunciadas pelo servidor, as ferramentas MCP, os perfis de instalação e as operações do [guia português](../docs/capacidades.md). Confere as ligações locais, o comando de arranque da configuração de exemplo e o plano de cada um dos 18 pedidos JSON ligados no README, incluindo as condições que ativam uma segunda opinião. Os exemplos de capacidade e contagem executam de ponta a ponta. Uma referência ao README tem de funcionar antes da revogação e deixar de funcionar depois.

O [recibo local](results/readme-transcript.json) regista resultados idênticos no perfil mínimo e no completo com Python 3.12.13 e nos reduzidos com Python 3.11.15, 3.12.13 e 3.13.14. A verificação rejeitou as 16 alterações simuladas em memória. Os 969 testes de avaliação passaram em cada versão reduzida, em sequência e sem fixar os núcleos. A bateria diária com a documentação revista passou 342 e 497 pedidos, com rasto nas 803 respostas completas ou parciais e 36 esclarecimentos. A validação local usou uma pasta de modelos vazia. A pré-visualização testa o plano e a ausência de execução. A qualidade das inferências e a execução no serviço remoto de integração contínua ficam fora deste resultado.

## Do áudio à identificação de uma transcrição

O [ensaio MInDS-14](access-060.md#áudio-de-pedidos-minds-14) testa uma origem diferente de FalAR e AMI. O objetivo é identificar a linha fornecida para a mesma gravação. Duas pessoas podem fazer pedidos quase idênticos e frases semelhantes podem referir-se a gravações distintas. Acertar na intenção não identifica a gravação.

O [plano de áudio](minds-audio-plan.json) selecionou por hash oito gravações de cada uma das 14 categorias em português de Portugal e inglês dos Estados Unidos. O [executor](minds_audio.py) alterna idiomas e pede a transcrição ao Whisper Base por MCP. Uma previsão em falta conta como omissão de todas as palavras de referência. A taxa de erro divide o total de substituições, omissões e inserções pelo número de palavras fornecidas. A referência é a coluna de transcrição do corpus e pode conter erros.

Cada gravação serve uma vez de pergunta por condição. Há duas listas de 56 perguntas por idioma e quatro pedidos de cada categoria por lista. Incluímos as 56 referências, duas por categoria ou nenhuma. Preenchemos as vagas com exemplos da outra metade da mesma categoria e baralhámos as duas colunas separadamente. A [segunda etapa](minds_match.py) testa E5 e MiniLM em ordem alternada e reconstrói as 12 alternativas da [experiência anterior](#correspondência-entre-transcrições). A [nova regra](../examples/phrase_check.py) restringe os pares da regra lexical forte. Exige quatro palavras consecutivas comuns e uma distância de edição por palavras até 40% do comprimento da frase mais longa. Não usa o idioma, a categoria, o identificador ou a posição original.

A [reavaliação descritiva](results/phrase-replay.json) nas duas origens anteriores não encontrou pares errados com a nova regra. Em FalAR recuperou 185 de 218 referências nas listas completas e 93 de 108 nas parciais. Em AMI recuperou apenas 40 de 78 e 21 de 38. Nas listas sem correspondências a regra não fez propostas. Nesses casos a precisão é indefinida. Os resultados anteriores já eram conhecidos quando escolhemos esta regra.

### Resultados nos pedidos falados

As [224 transcrições](results/minds-audio.json) terminaram com texto. Em português, 1 289 edições em 2 546 palavras deram uma taxa de erro de 50,63%. Em inglês, 545 edições em 1 597 palavras deram 34,13%. Foram 790 substituições, 340 inserções e 159 omissões em PT e 139 substituições, 394 inserções e 12 omissões em EN. A [verificação por gravação](results/minds-words.json) encontrou uma transcrição exata em PT e 35 em EN, ignorando capitalização e pontuação. Nenhuma ativaria a recusa opcional por repetição rápida. A taxa mede divergência face ao corpus e não atribui automaticamente a causa ao modelo.

A tabela mostra **pares certos / pares errados**. A precisão e a cobertura das últimas colunas são as da regra por frase. As referências ausentes continuam no denominador da cobertura. As mesmas perguntas repetem-se nas três condições.

| Idioma e referências | Presentes / perguntas | E5 | MiniLM | Regra forte | Equipa com regra lexical | Regra por frase | Precisão | Cobertura |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| PT completas | 112 / 112 | 81 / 3 | 67 / 3 | 83 / 1 | 85 / 1 | 46 / 0 | 100% | 41,07% |
| PT parciais | 56 / 112 | 43 / 15 | 32 / 18 | 39 / 10 | 42 / 12 | 21 / 0 | 100% | 18,75% |
| PT ausentes | 0 / 112 | 0 / 38 | 0 / 41 | 0 / 23 | 0 / 29 | 0 / 0 | Indefinida | 0% |
| EN completas | 112 / 112 | 89 / 1 | 88 / 1 | 102 / 0 | 103 / 0 | 89 / 0 | 100% | 79,46% |
| EN parciais | 56 / 112 | 42 / 11 | 42 / 14 | 51 / 10 | 51 / 11 | 44 / 0 | 100% | 39,29% |
| EN ausentes | 0 / 112 | 0 / 43 | 0 / 42 | 0 / 31 | 0 / 37 | 0 / 9 | 0% | 8,04% |

A equipa recuperou cinco acertos adicionais em PT e um em EN face à regra forte, contando as condições separadamente. Introduziu 15 pares errados adicionais. Falhou as seis condições. A regra por frase passou apenas na lista portuguesa sem referências. Nas parciais recuperou 37,50% das referências disponíveis em PT e 78,57% em EN. Nas quatro condições com referências ficou aquém da recuperação mínima de 80%, apesar da precisão observada de 100%. Mantém-se o critério de 98% de precisão e vantagem estrita sobre todos os controlos em acertos menos 49 vezes os erros, com zero propostas nas listas sem referência. Nenhum método novo foi promovido.

A [análise posterior dos nove erros](results/minds-overlap.json) da regra por frase em inglês mostrou que os nove pares partilhavam a intenção. Em seis casos a transcrição automática coincidia com o texto original. Em dois, a referência proposta e a verdadeira tinham o mesmo texto normalizado. Os conjuntos podem sobrepor-se. A semelhança de texto não prova a identidade da gravação. Quando a identidade é essencial, confirmar por um identificador de origem independente. No sentido inverso, a equipa identificou corretamente 85 gravações portuguesas nas listas completas, mas apenas uma dessas transcrições tinha todas as palavras certas. Em 29 das 85 a distância de edição atingiu pelo menos metade do comprimento da referência.

Os executores verificaram 248 pré-visualizações e 248 análises no conjunto do ensaio. O [avaliador](minds_match_score.py) conferiu os selos e reconstruiu as decisões. A fala consumiu 202,22 s em PT e 137,76 s em EN. Os 12 lotes de correspondência somaram 37,454 s para E5, 37,551 s para MiniLM, 75,113 s para a equipa e 0,095 s para o filtro por frase. O controlo forte inclui o cálculo partilhado das regras e da revisão em 0,107 s. Os tempos medem as chamadas de análise e o cálculo local de cada variante. Excluem a preparação, o arranque do servidor, as autorizações, a pré-visualização e a avaliação. O [importador](minds_audio_records.py) reconcilia os agregados sem textos. As medições de alinhamento no registo contabilizam apenas o custo incremental. O relatório também soma a transcrição uma vez por idioma, método e condição.

A [verificação local da documentação](results/readme-minds-audio.json) passou nos cinco ambientes. Os 18 pedidos ligados mantiveram os planos esperados e as 16 alterações simuladas foram detetadas. A matriz sequencial de avaliação passou 969 testes em cada versão de Python e a bateria diária passou os 839 pedidos. Estes resultados medem regressão da interface e da documentação.

## Recontagem independente de texto simples

Em 22 de dezembro de 2026 congelámos [128 casos](text-recount-plan.json) sobre [dados locais já conhecidos](access-060.md#ficheiros-de-texto-para-recontagem). Cada uma das quatro colunas de Tatoeba e FLORES em PT e EN forneceu 16 blocos consecutivos, com 4 024 linhas no conjunto. Para cada bloco usámos uma palavra da linha central e uma cadeia ausente. Variámos LF, CRLF, separadores Unicode, quebra final e marca inicial UTF-8. O [avaliador](text_recount.py) calcula os valores de referência a partir das linhas antes de entregar o ficheiro ao serviço.

| Medição por MCP | Habitual | Crítica com recontagem |
| --- | ---: | ---: |
| Contagens, posições e excertos corretos | 128/128 | 128/128 |
| Casos com ocorrências / ausências confirmadas | 64 / 64 | 64 / 64 |
| Passos por pedido | 2 | 4 |
| Mediana de `analyze` | 2,39 ms | 3,03 ms |
| Tempo acumulado de `analyze` | 0,362 s | 0,458 s |

O [resultado](results/text-recount.json) inclui 96 ocorrências, 256 pré-visualizações e 256 análises. Alternámos a ordem dos métodos, com o mesmo limite de quatro passos, uma thread, 30 segundos e 1 024 MiB. Os tempos medem apenas a chamada de análise, excluindo também a autorização, a conferência externa e os pedidos por outras interfaces.

Repetimos cada caso crítico por `ask` em ambos os idiomas e oito pela CLI. Nas 392 execuções críticas, os 784 resultados tinham prova ligada à proposta e à fonte certa. Não houve carregamentos de modelos, geração ou referências privadas nas respostas verificadas. São repetições dos mesmos 128 casos. Esta prova de funcionamento fica separada do registo de qualidade dos modelos. Os dois algoritmos partilham a descodificação da fonte. Um erro de transcrição anterior ou texto falso pode passar ambos. Os [testes de recusa](../tests/test_text_recount.py) cobrem, entre outros, mais de 500 ocorrências e desacordo com a proposta.

Na primeira revisão o teste de inspeção do próprio código falhou em Python 3.11 porque o módulo de execução ultrapassava os 100 000 caracteres admitidos. Transferimos a validação de origem para o módulo do grafo, mantivemos o limite e voltámos a fixar o plano antes de executar os casos. A [matriz local](results/reuse-textscan.json) passou 634 testes com pesos. Nos perfis reduzidos de Python 3.11, 3.12 e 3.13 passaram 627 testes com sete omissões previstas e os 969 testes de avaliação em cada versão.

A [instalação limpa](results/offline-textscan.json) repetiu os 634 testes sem rede, conferiu os [dois armazenamentos](results/stores-textscan.json) e reverteu para o pacote anterior. As [duas reconstruções](results/rebuilt-textscan.json) reproduziram o mesmo ficheiro. O [verificador da entrega](textscan_delivery.py) rejeitou as [22 adulterações em memória](results/controls-textscan.json). A [reprodução](../docs/operations.md#rehearsing-the-critical-text-package) continua limitada a um anfitrião. A prova de entrega independente permanece aberta.

A [verificação do README](results/readme-textscan.json) passou nos cinco perfis locais com o armazenamento de modelos vazio, 19 exemplos JSON e 16 controlos negativos. A [regressão diária desta revisão](results/daily-textscan.json) registou 668 respostas completas, 140 parciais e 36 esclarecimentos esperados em 844 pedidos. Na expansão posterior dos exemplos a pré-visualização de uma ordenação CSV foi aceite mas a execução confundiu a palavra `rows` com a coluna de destino. A verificação da ordem dos registos passou a fazer parte do teste dos exemplos.

## Ordenação de colunas em português e inglês

A execução do [exemplo de ordenação](../examples/requests.md#sort-csv-records) revelou uma falha que a pré-visualização não detetou. Na frase `Sort rows by price` o motor tratava `rows` como o nome da coluna. Uma tabela com esse cabeçalho podia devolver a ordem errada sem aviso. Em português, `Ordena linhas por preço` tinha o mesmo problema. O leitor agora consome a expressão que precede a coluna e exige uma chave válida. `Sort by rows` e `Ordena por linhas` continuam a selecionar essas colunas.

O [avaliador](roworder_check.py) executou o mesmo conjunto de 72 pedidos por MCP em dois pacotes instalados. Os quatro registos incluem dois preços iguais para conferir a estabilidade. Variámos CSV e TSV, ordem crescente e decrescente, português e inglês, com ou sem colunas adicionais chamadas `rows` e `linhas`. Cada pedido dispõe de um passo, uma thread e dez segundos. A referência ordena números conhecidos e confere a sequência de registos e todas as células devolvidas.

| Pedido | [Antes](results/sort-textscan.json) | [Depois](results/sort-roworder.json) |
| --- | --- | --- |
| 32 formas longas | 8 respostas erradas e 24 recusas | 32 corretas |
| 16 formas curtas | 16 corretas | 16 corretas |
| 8 usos explícitos de `rows` e `linhas` | 8 corretos | 8 corretos |
| 16 colunas inexistentes | 8 respostas erradas e 8 recusas | 16 recusas |

Os casos são sintéticos e dirigidos à regressão. A precisão nas respostas aceites passou de 24/40 para 56/56 com 56 respostas aceites em 72 pedidos. Todos os pedidos válidos foram atendidos na correção. Os erros de coluna são devolvidos sem dados. As respostas foram verificadas sem carregamentos de modelos, geração ou exposição da autorização. O resultado não qualifica linguagem livre ou outros formatos de tabela. Os [testes adicionais](../tests/test_table_summary.py) cobrem também nomes de coluna em falta.

Na CLI, 12 pedidos adicionais por `ask --file` confirmaram oito ordenações e quatro esclarecimentos por coluna inexistente em CSV e TSV. Na primeira passagem, o avaliador esperava `error` também na CLI. A inspeção mostrou `clarify` com o motivo `column` e sem linhas. Repetimos as duas extensões com essa distinção entre o pedido conversacional e a análise estruturada. A [verificação do README](results/readme-roworder.json) cobriu as 35 operações explicitamente com 19 pedidos JSON e 20 modelos de pedido no [guia](../examples/requests.md). Executou também cinco exemplos adicionais, incluindo a ordem das linhas. Cinco ambientes locais produziram o mesmo relatório. Os 21 controlos negativos em memória incluíram a troca da coluna e a omissão de um pedido. A pré-visualização de multimédia não mede a precisão dos modelos.

A [matriz corrigida](results/reuse-roworder.json) passou 637 testes com pesos e, em cada perfil reduzido de Python 3.11, 3.12 e 3.13, 630 testes com sete omissões e 969 testes de avaliação sem omissões. Na [regressão diária](results/daily-roworder.json) passaram 844 pedidos, 668 completos, 140 parciais e 36 esclarecimentos esperados. As 808 respostas com resultados tinham rasto. A [instalação limpa](results/offline-roworder.json) passou os 637 testes, a verificação dos [dois armazenamentos](results/stores-roworder.json) e a reversão. As [reconstruções](results/rebuilt-roworder.json) reproduziram o pacote. Os [21 controlos da entrega](results/controls-roworder.json) são distintos dos controlos do README. A [prova local](results/delivery-roworder.json) mantém a versão experimental e deixa por realizar a validação de entrega em ambiente independente.

## Alinhamento com pares de referência

A hipótese era usar os pares mais claros para ajudar a escolher os restantes. Por exemplo, duas mensagens de erro que têm a mesma relação com uma terceira mensagem traduzida podem ser correspondentes. O [consumidor](../examples/anchor_pairs.py) usa duas listas baralhadas e dois espaços de vetores separados. Em cada espaço centra a lista inglesa e a portuguesa em separado. Retém como referências os pares que cada codificador escolhe nas duas direções, com separação normalizada de pelo menos 0,25. A dupla exige acordo nos dois espaços. Com menos de oito referências volta à comparação direta.

O consumidor mede a semelhança de cada texto com as referências **no próprio idioma**. Para testar uma correspondência, retira todas as referências que incluam qualquer uma das duas posições, também no cálculo das normas. Compara os dois perfis por cosseno. A dupla agrega os resultados dos dois espaços com o mesmo peso e atribui 25% da pontuação final à comparação dos perfis. As referências são sugestões automáticas. Nenhuma traduz ou verifica por si própria o significado das frases.

### Calibração e avaliação

A [primeira calibração](results/anchor-dev.json) sobre nove aplicações anteriores penalizava a ausência de propostas mesmo quando só 16 de 80 textos tinham tradução. Com os quatro cenários, a dupla com contexto propôs 1 392 pares e perdeu mais que a média simples. A [segunda calibração](results/anchor-coverage.json) passou a exigir pelo menos 50% de cobertura com 80% ou 100% de sobreposição, precisão mínima de 98% e nenhuma ligação em listas disjuntas. Excluiu o caso de 20% da escolha. Ambas usaram as mesmas nove aplicações e a mesma grelha de 2 900 combinações por peso e método. Conservámos os dois conjuntos de regras na avaliação.

O [plano de vetores](anchor-vectors-plan.json) fixou os dados e as condições de construção antes de calcular as representações. O [plano da comparação](anchor-plan.json) fixou o consumidor, os limiares, os 20 métodos e o avaliador antes de calcular as ligações nas aplicações novas. As predições ficaram seladas antes de consultar as correspondências. A referência é a tradução do catálogo, mesmo quando outra formulação seria plausível. Cada uma das [três origens](access-060.md#catálogos-para-comparação-das-vizinhanças) forneceu dois blocos distintos de 80 entradas. Reutilizámos os mesmos textos de partida nas quatro condições e substituímos os alvos retirados por mensagens da mesma aplicação. Os quatro cenários não representam quatro réplicas independentes.

### Resultados da dupla

| Traduções disponíveis em 480 | Certas | Erradas | Omitidas com alvo disponível | Precisão | Cobertura | Perda |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 480 | 424 | 0 | 56 | 100% | 88,33% | 56 |
| 384 | 329 | 4 | 55 | 98,80% | 69,38% | 95 |
| 96 | 34 | 4 | 62 | 89,47% | 7,92% | 102 |
| 0 | 0 | 0 | 0 | Indefinida | 0% | 0 |

Cada erro custa dez e omitir uma ligação disponível custa um. Uma ligação errada só é cobrada uma vez. Nos [resultados por aplicação](results/anchor-pairs.json), com 384 traduções disponíveis, a dupla teve a menor perda agregada. Face ao E5 simples ganhou 18 acertos, perdeu 31 e evitou dois erros sem introduzir outros. Face ao E5 com contexto, evitou dois erros, mas teve menos 18 acertos, com perda de 95 contra 97. **O ganho não se repetiu nas três origens.** Em PackageKit a dupla acertou 112 de 115, abaixo dos 98%. No gvfs o E5 com contexto teve perda de 24 contra 36. Com apenas 96 traduções seria mais económico omitir tudo, com perda de 96. A hipótese falhou. Mantêm-se o E5 habitual e a revisão humana das sugestões.

### Quanto ajudou a informação adicional

A [experiência posterior](results/anchor-audit.json) alternou apenas o peso das vizinhanças, mantendo os limiares de cada regra. Com os limiares da dupla contextual e 384 traduções, o contexto reduziu a perda de 100 para 95. Retirou duas ligações falsas à custa de 15 certas. Com os limiares da dupla simples a perda subiu de 102 para 115, sem reduzir os quatro erros. Com 480 traduções e os limiares da dupla contextual os acertos passaram de 428 para 424. Comparar apenas as duas regras calibradas separadamente teria atribuído à vizinhança uma vantagem que também dependia da mudança de limiares. A auditoria conferiu 433 valores por cálculo direto, repetiu 144 decisões com permutações e rejeitou nove entradas inválidas.

### Recursos e alcance

O MCP instalado calculou 1 440 vetores por modelo em 90 lotes de 16. Cada lote teve pré-visualização e um passo com uma thread, 60 segundos e 3 500 MiB. As 36 repetições por CLI e `ask` em PT e EN coincidiram com `analyze`. As chamadas principais somaram 123,06 s para o E5 e 125,89 s para o MiniLM. A mediana e o p95 por lote foram 1,360 e 1,563 s no E5 e 1,390 e 1,574 s no MiniLM. O maior pico da árvore de processos foi de 1 190 164 KiB. Com três processos concorrentes o índice demorou 112,25 s. A dupla usa vetores de ambos os modelos. O tempo de correspondência sobre os vetores já disponíveis foi 7,72 ms na mediana e 8,35 ms no p95 por bloco. As restantes fases de preparação e recuperação ficam fora deste último tempo.

O [importador](anchor_records.py) conserva 216 medições conjuntas e 24 referências sem inventar tempos de execução por alternativa. As decisões são externas ao núcleo e não têm verificação semântica independente. O ensaio não promove perfis nem altera a pontuação dos desafios.

O [teste do README](results/readme-anchor-pairs.json) passou nos cinco perfis locais com os 39 pedidos de exemplo. Na [bateria diária](results/daily-anchor-pairs.json) passaram 844 pedidos, dos quais 668 completos, 140 parciais e 36 esclarecimentos previstos. Os 969 testes de avaliação passaram em sequência em Python 3.11, 3.12 e 3.13. O importador rejeitou 96 alterações de contagens, precisão e cobertura em memória. Os 5 012 identificadores anteriores continuam no registo. O conjunto de decisões diretas e as conclusões de promoção ficaram inalterados.

## Orçamento e relevância na verificação de afirmações

O [ensaio por MCP](claimpath_check.py) repetiu 14 pedidos sintéticos com a mesma política nos pacotes [anterior](results/claim-roworder.json) e [atual](results/claim-claimpath.json). Cada pacote recebeu uma pré-visualização e uma execução por pedido, em português e inglês. As pré-visualizações não carregaram modelos. As execuções passaram de 18 para 10 carregamentos, sem geração. A contagem mede trabalho executado e não permite inferir uma redução proporcional da latência.

| Caso, uma vez por idioma | Carregamentos antes | Depois | Resposta da revisão atual |
|---|---:|---:|---|
| Um passo para ordenar e verificar | 2 | 0 | Orçamento insuficiente |
| Verificador excluído | 2 | 0 | Modelo excluído |
| Ordenador excluído | 0 | 0 | Modelo excluído sem cobrar uma tentativa |
| TXT com 17 passagens e dois passos | 4 | 0 | Orçamento insuficiente para pré-selecionar, ordenar e verificar |
| Ordenação pedida em separado, com resposta parcial e verificador excluído | 2 | 2 | Ordenação preservada nos dois idiomas |
| Primeira passagem idêntica à afirmação | 4 | 4 | Apoio nos dois idiomas |
| Duas passagens alheias ao tema | 4 | 4 | Erro de relevância em português. Em inglês faltou orçamento para a segunda opinião |

Em inglês, quando a segunda verificação se tornou necessária depois da primeira, o motor conservou os dois passos cobrados e deixou de devolver as duas operações intermédias e as respetivas evidências. As respostas pertencem ao próprio requerente. O ensaio não demonstrou uma fuga entre consumidores. Em português, o verificador aceitou «A rua está fechada. 42» como prova de «O comboio parte ao meio-dia.». O recibo identifica este falso positivo de forma explícita. Reproduzir o erro confirma a observação e não conta como acerto.

### Efeito de pedir contraste

A [comparação complementar](claim_relevance.py) repetiu sete situações por idioma nos dois modos com três passos, uma thread e 60 segundos por pedido. Os [28 resultados](results/claim-relevance.json) incluem os exemplos que motivaram o ensaio. Uma proposta neutra vale como decisão. Passagens contraditórias exigem abstenção.

| Modo | Decisões certas entre as aceites | Cobertura | Conflitos recusados | Carregamentos |
|---|---:|---:|---:|---:|
| Adaptativo | 6/12 | 12/14 | 0/2 | 32 |
| Contraste | 4/4 | 4/14 | 2/2 | 20 |

O contraste acertou nas duas repetições literais e nas duas negações. Recusou também as duas paráfrases e os seis casos neutros. O modo adaptativo acertou na paráfrase portuguesa e numa resposta neutra em inglês que o contraste deixou de dar. Os casos são sintéticos, próximos entre si e conhecidos. Não servem para estimar a precisão futura, promover uma política ou somar medições independentes ao registo de qualificação.

A [matriz](results/reuse-claimpath.json) passou 644 testes com pesos. Em cada perfil reduzido de Python 3.11, 3.12 e 3.13 passaram 637 testes do motor e 969 de avaliação, com sete omissões previstas no motor. O [recibo](results/source-claimpath.json) identifica a revisão dos dois módulos. A [entrega local](results/delivery-claimpath.json) liga a instalação limpa, a reversão, os dois ambientes de modelos e as reconstruções idênticas. Os [21 controlos negativos](results/controls-claimpath.json) incluem adulterações do registo do falso positivo.

Por idioma, o adaptativo acertou em 3 de 6 decisões e o contraste em 2 de 2. Em cinco pedidos suplementares por `ask` com apresentação de diagnóstico, o estado foi `abstain`. Quatro recusas imediatas não carregaram pesos. A revisão inglesa interrompida ao segundo passo contabilizou os dois carregamentos. Nenhum destes pedidos devolveu as passagens, evidências ou operações incompletas. O ensaio estruturado com `analyze` devolveu `error` nas recusas por orçamento e exclusão.

O [README](results/readme-claimpath.json) passou nos cinco perfis, incluindo as pré-visualizações dos 39 exemplos e a rejeição de 21 alterações inválidas em memória. Na [regressão diária](results/daily-claimpath.json), os dois conjuntos repetiram 342 e 507 comportamentos esperados. Das 849 respostas, 672 foram completas, 141 parciais e 36 pediram esclarecimento. Estas contagens medem conformidade com os casos locais.

## Verificação de pares em lote

O pedido [com dois pares](../examples/extended/claim-pairs.json) usa uma carga do modelo e dois passos. A [verificação de paridade](results/pairnli-parity.json) comparou quatro pares por idioma, mantendo a direção da afirmação e da evidência. No pacote instalado, a CLI e as ferramentas `analyze` e `ask` por stdio reproduziram todos os rótulos e todas as pontuações dos oito pedidos individuais. A mesma prova recusou operações excluídas, pedidos críticos sem verificador independente e orçamentos curtos. Uma segunda entrada demasiado longa impediu a entrega da primeira.

A [matriz local](results/reuse-pairnli.json) passou 651 testes do motor com pesos. Em cada perfil reduzido de Python 3.11, 3.12 e 3.13 passaram 644 testes do motor com sete omissões previstas e 969 testes de avaliação. A [instalação limpa](results/delivery-pairnli.json) repetiu a bateria com pesos, verificou as dependências, reverteu a instalação e reproduziu o pacote duas vezes. Os [21 controlos negativos](results/controls-pairnli.json) abrangem a paridade, o limite de tokens e o risco crítico.

### Inferência com premissas fornecidas

As [fontes e condições](access-060.md#transferência-de-inferência-entre-duas-línguas) identificam as duas divisões de validação de MultiNLI, em inglês e em tradução automática para português europeu. Cada afirmação recebeu a sua própria premissa. Não houve escolha de passagens, introdução de frases de distração ou avaliação da tradução. As medições tratam uma resposta neutra como decisão. Ausências e abstenções reduzem a cobertura.

Na [primeira divisão](results/inference-transfer.json), o MCP devolveu 19 664 resultados com evidências em 308 carregamentos. A média das distribuições recuperou 456 respostas erradas em inglês e perdeu 531 corretas. O acordo com pontuação mínima de 0,98 nos dois idiomas atingiu 1 607 acertos em 1 636 decisões. A [recontagem](results/inference-audit.json) mostra que escolher em inglês as 1 636 pontuações mais altas acertou em 1 614. Este último contraste foi calculado depois de conhecer a primeira cobertura.

Para a [repetição](inference-matched-plan.json), fixámos os limiares individuais que tinham atingido essa cobertura, além de uma comparação com exatamente o mesmo número de decisões. Nesta última ordenámos pela pontuação, com desempate pelo identificador original. A regra bilingue manteve o mesmo limiar de 0,98 para cada idioma. Este limiar aplicado a pontuações sem calibração não garante 98% de acertos.

Na divisão de repetição, cinco traduções não tinham premissa. As respetivas respostas em inglês continuam na avaliação individual. Os cinco lotes portugueses de 64 pares ficam sem resultado, incluindo os 315 vizinhos das entradas incompletas. O [tratamento desta falha](inference-recovery-plan.json) foi definido antes de juntar as referências. A comparação por volume idêntico inclui também uma ordenação restrita aos 9 495 casos disponíveis nas duas línguas.

| Política | Acertos / decisões iniciais | Acertos / decisões na repetição | Cobertura na repetição |
|---|---:|---:|---:|
| Escolher sempre neutro | 3 129 / 9 832 | 3 123 / 9 815 | 100% |
| Palavras da afirmação contidas na premissa em inglês | 3 325 / 9 832 | 3 335 / 9 815 | 100% |
| Mesma regra em português | 3 409 / 9 832 | 3 395 / 9 815 | 100% |
| Inglês | 7 869 / 9 832 | 7 673 / 9 815 | 100% |
| Português | 7 357 / 9 832 | 6 856 / 9 495 | 96,74% |
| Média | 7 794 / 9 832 | 7 358 / 9 495 | 96,74% |
| Acordo | 6 770 / 7 932 | 6 232 / 7 407 | 75,47% |
| Inglês ≥ 0,98 | 2 021 / 2 068 | 1 999 / 2 054 | 20,93% |
| Português ≥ 0,98 | 3 442 / 3 703 | 3 031 / 3 278 | 33,40% |
| Acordo com ambas as pontuações ≥ 0,98 | 1 607 / 1 636 | 1 473 / 1 504 | 15,32% |

A [repetição completa](results/inference-matched.json) mostra 97,94% de precisão entre as decisões aceites pela última regra. Os limiares individuais congelados atingiram 1 616/1 651 em inglês e 1 388/1 448 em português. Com exatamente 1 504 decisões, o inglês acertou em 1 476 no universo total ou em 1 474 ao restringir a seleção aos casos comuns. O português acertou em 1 442. Nos casos comuns, o acordo trouxe 294 respostas certas ausentes da seleção inglesa e perdeu 295. Ambos erraram em 22 casos. Os resultados incluem as abstenções na cobertura. A comparação por volume usa o painel completo para ordenar as pontuações e não representa um limiar para novos pedidos.

A [recontagem por premissa inglesa](inference_audit.py) confirmou os resumos dos pedidos, índices, rótulos, custos, seleções e resultados do consumidor. Não houve coincidências de premissas inglesas normalizadas entre as divisões. As decisões da dupla com o limiar de 0,98 correspondem a 1 296 grupos na primeira divisão e 1 196 na segunda. Os intervalos descritivos de 95% da precisão, com variância agrupada por premissa, foram 97,59–98,86% e 97,22–98,66%. Estes intervalos descrevem a incerteza agregada e não calibram a pontuação de uma previsão individual. A repetição inclui 609/620 contradições, 438/443 casos de suporte e 426/441 neutros entre as decisões propostas por classe.

### Quanto custa consultar o segundo idioma

O [consumidor de triagem](../examples/paired_claims.py) recebeu apenas pares alinhados pelo requerente. Voltou a executar os pedidos em inglês a partir das entradas originais, sem ler previsões anteriores. Enviou para português apenas os 1 984 dos 9 495 casos elegíveis com pontuação inglesa ≥ 0,98. Pediu uma nova avaliação e exigiu acordo e pontuação portuguesa ≥ 0,98. A [recontagem](results/inference-audit.json) conferiu a composição de cada pedido e rejeitou oito alterações inválidas em memória.

Nos mesmos 9 495 casos, o percurso seletivo fez 11 479 comparações em 185 pedidos. A avaliação completa exigiria 18 990 comparações. A diferença de 7 511 representa 39,55% menos comparações e conserva as 1 504 propostas e 7 991 abstenções. O custo individual inglês continuaria a ser inferior, com 9 495 comparações. A soma de tempos do percurso seletivo foi de 415,39 s em quatro processos. O pico máximo observado por árvore de execução foi 1 148 376 KiB. Os tempos somados não medem a duração de parede ou uma redução equivalente de latência. A execução completa mediu 525,03 s somados em 303 lotes válidos, incluindo as 320 comparações inglesas sem contraparte.

As duas línguas usam a mesma revisão do MiniLM NLI e o mesmo corpus de origem. O ensaio mostra uma redução do custo face à avaliação dupla. Não demonstra superioridade sobre o melhor especialista individual nem independência dos verificadores. Os resultados ficam separados do registo de qualificação e das 27 provas v1.

### Separação de entradas inválidas

Na [prova suplementar de preparação](results/claim-intake.json), um [cliente com o esquema instalado](../examples/claim_intake.py) validou cada entrada antes de preparar os pedidos. Separou os cinco registos com premissa vazia e preservou a posição original dos 9 810 restantes. Os 154 pedidos de pré-visualização confirmaram a correspondência entre os índices, os conteúdos e o orçamento de passos. Não houve inferência, preenchimento dos textos em falta ou alteração das previsões seladas. Isto permite submeter os 315 vizinhos válidos em aplicações futuras. Não prova que todos caibam no limite de tokens ou que o modelo acerte nas respostas.

O [teste do README](results/readme-intake.json) verificou os 20 exemplos ligados e os 20 modelos de pedido em cinco perfis instalados, incluindo o custo do novo exemplo. Os 23 controlos negativos foram rejeitados. Na [regressão diária](results/daily-intake.json) passaram 342 casos de desenvolvimento e 512 casos finais. Os totais foram 676 respostas completas, 142 parciais e 36 esclarecimentos previstos. Estes testes medem o comportamento do sistema com ficheiros conhecidos.

## Limites de tokens antes da inferência

Na revisão `pairnli`, um par demasiado longo podia invalidar o lote depois de o modelo já ter sido carregado. A resposta deixava o número de cargas por determinar. A revisão `pairlimit` verifica o tamanho de todos os pares com o tokenizador local antes de abrir a sessão ONNX. Um lote recusado por este motivo mantém todos os passos contabilizados. A resposta identifica as posições a rever e inclui o fornecedor, a revisão, o tempo e o pico de memória observado. Sem diagnóstico válido, o cliente deve tratar o custo de carga como desconhecido.

O [ensaio](pairlimit_check.py) usou português e inglês com o mesmo modelo, uma thread, 60 segundos e 3 072 MiB por pedido. Cada pacote recebeu 12 pedidos por ronda e uma pré-visualização por pedido. Em cada idioma houve um lote válido de 511, 512 e 512 tokens, com um par duplicado, e cinco recusas com pares de 513 ou 514 tokens em posições diferentes. Os casos incluem CLI, MCP, modo parcial e apresentação de diagnóstico. A ordem dos pacotes foi invertida na segunda ronda.

| Ordem de execução | Mediana das dez recusas na revisão anterior | Mediana das dez recusas na revisão atual |
| --- | ---: | ---: |
| [Anterior](results/limits-pairnli.json), [atual](results/limits-pairlimit.json) | 1 194 ms | 684,5 ms |
| [Atual](results/reverse-pairlimit.json), [anterior](results/reverse-pairnli.json) | 1 135 ms | 673,5 ms |

Nas 20 recusas da revisão atual, todas as posições estavam corretas, com zero cargas e sem previsões parciais. O maior pico observado nessas recusas foi 327 372 KiB. Os lotes válidos conservaram as previsões, os índices e uma carga por lote. Os quatro tempos de sucesso na revisão atual ficaram entre 1 381 e 1 687 ms e foram superiores aos tempos homólogos anteriores, entre 1 367 e 1 558 ms. A amostra sintética é pequena e só permite descrever o comportamento nesta máquina. A melhoria observada restringe-se às recusas.

No [teste de correspondência](claim_positions.py), cada idioma teve 135 linhas sintéticas. O [cliente](../examples/claim_intake.py) excluiu cinco linhas vazias. Dois lotes de 64 foram recusados. Os índices locais `[0, 23, 63]` e `[0, 38, 63]` identificaram as linhas originais `[1, 25, 67, 68, 107, 132]`. As outras 122 ficaram sem previsão. Só as linhas 133 e 134, num terceiro pedido independente, receberam resultados. O [registo](results/claim-positions.json) cobre todas as posições sem repetições, reenvios ou alterações aos textos.

A [matriz local](results/reuse-pairlimit.json) passou 657 testes com pesos. Em cada perfil reduzido de Python 3.11, 3.12 e 3.13 passaram 650 testes do motor, com sete omissões previstas, e 969 de avaliação. A [instalação limpa](results/offline-pairlimit.json) repetiu os 657 testes e a reversão. As [duas reconstruções](results/rebuilt-pairlimit.json) produziram o mesmo pacote. O [verificador da entrega](results/delivery-pairlimit.json) detetou as [21 alterações simuladas](results/controls-pairlimit.json). A [reprodução](access-060.md#limites-de-tokens-em-lotes) usa o mesmo anfitrião. A qualificação externa e o modelo predefinido mantêm-se inalterados.

O [teste do README](results/readme-pairlimit.json) verificou os 20 exemplos ligados e os 20 modelos de pedido em cinco perfis locais com o armazenamento de modelos vazio. Os 23 controlos negativos foram rejeitados. A [regressão diária](results/daily-pairlimit.json) passou 342 casos de desenvolvimento e 517 da partição final, com 680 respostas completas, 143 parciais e 36 pedidos de esclarecimento no total. Estes casos conhecidos medem o comportamento esperado e não permitem inferir a precisão de decisões em dados inéditos.

## Direção da inferência no SNLI

O [plano](direction-plan.json) usa os 10 000 pares da validação inglesa do [SNLI](access-060.md#direção-da-inferência-no-snli). Cada par tem uma premissa e uma hipótese. Avaliámos o sentido original e, para controlo, trocámos a ordem das duas frases ou substituímos a premissa pela de outra linha. Só o sentido original tem uma anotação de referência. Os controlos servem para medir a estabilidade das previsões e para filtrar alertas.

A [execução completa](direction_trial.py) fez 471 pedidos MCP via stdio com o mesmo `nli-minilm`. Cada pedido admitiu 64 passos, 90 segundos, uma thread e 3 072 MiB. Os lotes seguiram a ordem do ficheiro. O [cliente seletivo](../examples/contradiction_review.py) pede uma segunda leitura apenas quando a pontuação de contradição na primeira é pelo menos 0,98. O alerta exige a mesma condição no sentido inverso. A implicação lógica pode depender da ordem e a regra só procura contradições. A segunda leitura usa os mesmos pesos e não constitui verificação independente.

O [avaliador](direction_score.py) reconstrói os pedidos, os índices e as pontuações. Cada estratégia de decisão usa no máximo duas comparações por caso. O ensaio com premissa substituída é exclusivamente diagnóstico. A comparação por volume usa os melhores resultados do sentido original até igualar o número de alertas, desempatando pela ordem de entrada. Cada falso alerta custa dez e cada contradição omitida custa um. A cobertura é a fração de pares com referência que recebeu alerta. A sensibilidade é a fração das contradições reais detetadas.

### Resultados de qualidade

O [recibo](results/direction.json) conserva os 158 pares sem consenso no custo e exclui-os da pontuação. Nos 9 842 restantes, com 3 319 premissas distintas, escolher sempre a classe neutra acertou 3 235 vezes. A inclusão das palavras da hipótese na premissa acertou 3 561 vezes. O modelo sem filtro acertou 6 859 vezes, ou 69,69%. Com pontuação mínima de 0,98, acertou 1 064 vezes em 1 110 decisões, com **95,86% de precisão e 11,28% de cobertura**.

| Regra para contradições | Alertas certos / emitidos | Precisão | Sensibilidade | Perda |
| --- | ---: | ---: | ---: | ---: |
| Sentido original com 0,98 | 180 / 193 | 93,26% | 5,49% | 3 228 |
| Ambos os sentidos com 0,98 | 20 / 20 | 100% | 0,61% | 3 258 |
| Sentido original com o mesmo volume | 20 / 20 | 100% | 0,61% | 3 258 |
| Veto por persistência com premissa trocada | 140 / 152 | 92,11% | 4,27% | 3 258 |
| Sentido original com o mesmo volume | 146 / 152 | 96,05% | 4,45% | 3 192 |

A leitura inversa retirou 13 alertas falsos e 160 verdadeiros. As duas listas de 20 alertas partilhavam apenas quatro. As 20 respostas certas cobriram 20 premissas e deixaram escapar 3 258 das 3 278 contradições. A precisão perfeita nesta amostra pequena é insuficiente para qualificação. A reamostragem de premissas não consegue representar erros ausentes da amostra. Em 2 000 repetições, os percentis 2,5 e 97,5 da diferença de perda face à lista individual fixa foram −12 e 11.

Ao substituir a premissa, mantiveram-se acima do limiar 41 das 193 contradições, sete das 200 respostas neutras e nenhuma das 717 implicações. A nova premissa também pode contradizer a hipótese. Das 41 contradições persistentes, 40 estavam corretas no original. Usar a persistência como veto custou seis alertas certos ao mesmo volume. A diferença de perda observada foi +66, com percentis de +11 e +127. Mantém-se a revisão humana.

### Custo das segundas leituras

A [repetição seletiva](direction_replay.py) conservou os 10 000 indicadores com 10 193 comparações. A leitura completa dos dois sentidos exigiu 20 000. A variante seletiva enviou apenas 193 pares para confirmação e poupou 9 807 comparações. Mesmo assim, precisou de 118 chamadas adicionais de confirmação para 157 chamadas iniciais.

O [cliente para listas](../examples/queued_contradictions.py) esperou pela primeira passagem e agrupou as confirmações dentro de cada um dos quatro trabalhos. A [repetição agrupada](results/direction-queue.json) preservou todas as pontuações e os índices originais na restituição, com as mesmas 10 193 comparações. As cargas passaram de 275 para 161, menos 41,45%. O tempo somado dos pedidos passou de 434,50 para 280,70 segundos, menos 35,40%. Os pedidos decorreram em paralelo e as variantes correram uma vez por esta ordem. O ensaio não mede a demora até ao primeiro alerta nem demonstra menor latência para um consumidor interativo. O agrupamento melhora o custo desta execução sem demonstrar ganho de qualidade sobre a leitura individual.

O [recibo de validação](results/readme-direction.json) inclui 979 testes de avaliação por perfil reduzido em Python 3.11, 3.12 e 3.13, os [dez testes novos](test_direction.py), os cinco perfis da documentação e 23 controlos negativos. A [regressão diária](results/daily-direction.json) passou 342 casos de desenvolvimento e 517 da partição final. Os clientes são exemplos externos ao núcleo. O pacote instalado para esta prova foi o mesmo da revisão `pairlimit`.

O verificador anterior detetou a alteração da bateria de avaliação. O [procedimento atualizado](../docs/operations.md#rehearsing-the-claim-batch-package) verifica primeiro a bateria de 979 testes e a correspondência dos 63 ficheiros do recibo. Depois reconstrói o inventário original de 969 testes em memória e com ligações temporárias aos ficheiros originais. A exclusão do ficheiro adicional só se aplica à reprodução da bateria histórica. Os [sete controlos negativos](results/direction-controls.json) confirmam que uma modificação dos testes antigos, dos novos ou da versão selecionada interrompe a validação. Os recibos anteriores ficaram intactos.

A [nova instalação isolada](results/direction-delivery.json) passou 657 testes com pesos, repetiu a reversão e reconstruiu duas vezes o mesmo pacote. Os três recibos de instalação, reconstrução e verificação do armazenamento ficaram idênticos aos originais. A atualização das instruções alterou a impressão digital dos documentos avaliados na partição final. Os 859 casos diários mantiveram os mesmos resultados.

## Prova de equações incompatíveis

A revisão anterior recusava um sistema linear incompatível em risco crítico. Também verificava o ponto proposto nas equações escritas, mas só conferia a unicidade na matriz produzida pelo primeiro leitor. Simulámos a leitura de duas equações dependentes, `x+y=2` e `2x+2y=4`, como `x=1` e `y=1`. O ponto passava nas equações escritas apesar de a solução não ser única. A revisão atual confere cada coeficiente e termo independente contra os termos escritos e recusou a interpretação simulada. A falha foi injetada no leitor para testar a independência da verificação.

O [ensaio local](linear_balance.py) reutilizou os 23 relatórios de avaliação do Q02 e o [inventário de balanços](matrix-proof-plan.json). Para cada relatório, as incógnitas foram o número de eventos detetados, alarmes falsos e eventos omitidos. As três primeiras equações usam o total de eventos, o número de alertas distintos e o custo de um alarme falso por cada cem unidades de penalização por omissão. A quarta equação fixa a primeira incógnita no valor histórico. Na variante alterada, essa contagem aumenta uma unidade. Avaliámos cada caso em `analyze` por MCP e CLI e como equações escritas em português e inglês via `ask`. São 46 problemas com quatro apresentações cada.

O [pacote anterior](results/linear-pairlimit.json) confirmou as 92 apresentações coerentes e absteve-se nas 92 incompatíveis. A [revisão atual](results/linear-linproof.json) manteve os valores das soluções e provou as 92 incompatibilidades. Cada pedido teve dois passos, uma thread, 30 segundos, 1 024 MiB e zero cargas ou chamadas generativas. O avaliador verificou os dois identificadores de evidência e voltou a somar os quatro termos de cada coluna com os multiplicadores devolvidos pelo MCP. As três colunas de coeficientes anularam-se e a soma dos termos independentes deu um. Os 184 pedidos por pacote incluem repetições dos mesmos dados. Não constituem 184 exemplos independentes nem qualificam o detetor de alarmes.

A [verificação direta](linear_replay.py) usou a semente 1702 para gerar 124 sistemas coerentes com um ponto conhecido. Acrescentou uma linha dependente, baralhou a ordem e alterou o termo independente dessa linha. O verificador [recusou 124 falsos relatos de incompatibilidade e provou as 124 incompatibilidades](results/linear-replay.json) após a alteração. A maior combinação usou 32 linhas. Este ensaio testa apenas o verificador.

O [recibo de código e provas](results/source-linproof.json) liga a comparação à [matriz local](results/reuse-linproof.json). Passaram 667 testes do motor com pesos e, por perfil reduzido de Python 3.11, 3.12 e 3.13, 660 do motor com sete omissões previstas e 979 de avaliação. A [bateria diária](results/daily-linproof.json) passou 864 casos. O [procedimento](access-060.md#balanços-com-uma-equação-redundante) não consulta novos dados nem altera o protocolo v1.

A [instalação limpa](results/offline-linproof.json) repetiu os 667 testes e a reversão. As [duas reconstruções](results/rebuilt-linproof.json) coincidiram com a [entrega local](results/delivery-linproof.json). O verificador detetou as [21 alterações simuladas](results/controls-linproof.json). O [README e o guia português](results/readme-linproof.json) passaram nos cinco perfis instalados e os 23 controlos negativos foram rejeitados. Continua por realizar a validação de distribuição em ambiente independente.

## Instalação sem acesso ao projeto

O primeiro ensaio isolado da revisão `linproof` falhou num dos 667 testes. O processo de extração de entidades tentou obter um nome para a cache do PyTorch. Não havia variáveis de login nem uma entrada de utilizador em `/etc/passwd`. A instalação foi revertida. Definir apenas a pasta da cache não resolveu a falha.

Na [comparação por MCP](results/uid-trial.json), testámos duas frases, uma por idioma, em quatro condições. A revisão anterior falhou nas duas sem nome e completou ambas com `USER` numérico. A nova revisão completou as quatro. As três entidades por frase, os rótulos, as posições e as pontuações coincidiram com o controlo. O [ensaio](uid_trial.py) verificou a origem da evidência, a dependência entre texto e entidades e o ambiente do cliente. Esta amostra mede compatibilidade. Não qualifica a precisão do modelo em textos novos.

A [matriz](results/reuse-workeruid.json) passou 671 testes com pesos. Em cada perfil reduzido de Python 3.11, 3.12 e 3.13 passaram 664 testes, com sete omissões previstas, e os 979 testes de avaliação. A [instalação limpa](results/offline-workeruid.json) repetiu os 671 testes e a reversão. As [reconstruções](results/rebuilt-workeruid.json) foram idênticas à [entrega local](results/delivery-workeruid.json). O verificador da entrega rejeitou [21 alterações](results/controls-workeruid.json).

O [kit de instalação](portable.md) foi preparado duas vezes em diretórios diferentes com o mesmo manifesto. A versão corrigida passou [671 testes e a reversão](results/portable-workeruid.json) numa raiz isolada, com Python 3.12.13, 130 dependências e 12 conjuntos de pesos. A CLI e o protocolo MCP foram verificados antes e depois da substituição. Numa segunda execução, o ensaio rejeitou deliberadamente o pacote após as sondagens iniciais e antes dos testes com pesos. A reversão recuperou os 32 ficheiros originais e o comportamento inicial nos dois casos. O [verificador](portable_review.py) detetou 19 alterações em cópias dos resultados e do kit.

O núcleo do sistema, a máquina, as bibliotecas e os utilitários de sistema são partilhados. A prova mede recuperação perante uma exceção controlada, sem cobrir uma interrupção de energia ou uma instalação independente. A [regressão quotidiana](results/daily-workeruid.json) confirmou o comportamento esperado em 342 pedidos de desenvolvimento e 527 finais. Destes últimos, 419 tiveram resposta completa, 91 parcial e 17 exigiram esclarecimento. A seleção local e a precisão nesta amostra conhecida não estimam o desempenho externo.

## Leitura de gravações WAV com pedidos simultâneos

A [primeira tentativa](pcm-plan.json) iniciou três sessões no mesmo armazenamento com a política normal de recusa imediata por ocupação. A comparação CLI/MCP interrompeu o ensaio. Dos dez pedidos inteiramente registados, nove terminaram com `busy`. Estes resultados incompletos não estimam a taxa de recusa em produção.

Para a [nova avaliação](pcm-queue-plan.json) ativámos a fila ordenada de cinco segundos, sem repetir pedidos falhados. Mantivemos o pacote anterior à experiência e as três formulações por idioma do ensaio com sons públicos. A [referência independente](pcm_reference.py) lê os blocos RIFF, confirma o tamanho dos dados, a largura de cada amostra e a contagem declarada no bloco `fact`. A duração admite um microssegundo de diferença. Exigimos também o formato, a frequência e os canais na resposta apresentada no idioma pedido. Cada pedido teve um passo, uma thread, 1 024 MiB e 20 segundos de limite.

Testámos as 604 gravações portuguesas e 563 americanas de MInDS-14 e 326 gravações europeias de CORAA. Os 1 493 ficheiros são distintos por conteúdo. Os primeiros oito ficheiros de cada partição ficaram fora da avaliação de qualidade, incluindo os casos da tentativa interrompida. Os [resultados](results/pcm-queue.json) agrupam os dois subconjuntos de MInDS numa só origem. PT e EN indicam o idioma da pergunta. A mesma gravação foi usada nas duas línguas.

| Origem e formato mono | Pergunta | Corretas / elegíveis | Mediana | P95 | Tempo por acerto |
|---|---|---:|---:|---:|---:|
| MInDS-14 · µ-law 8 kHz | PT | 1 151 / 1 151 | 284 ms | 340 ms | 257 ms |
| MInDS-14 · µ-law 8 kHz | EN | 1 151 / 1 151 | 285 ms | 351 ms | 259 ms |
| CORAA · float32 16 kHz | PT | 318 / 318 | 305 ms | 352 ms | 309 ms |
| CORAA · float32 16 kHz | EN | 318 / 318 | 308 ms | 366 ms | 312 ms |

A seleção, o rasto, a precisão e a cobertura atingiram 100% nestes 2 938 pedidos elegíveis. Os 48 pedidos excluídos também tiveram resposta correta. A execução demorou 318,53 segundos com as sessões sobrepostas. O pico observado por árvore de processos atingiu 73 084 KiB. Os 2 986 pedidos de análise não carregaram modelos nem recorreram a geração. A rede esteve isolada. O observador dos servidores e trabalhadores não assinalou tentativas de ligação. Passaram os 1 493 controlos por outro consumidor, os 1 493 de revogação, os seis de exclusão e as 12 comparações com a CLI.

Esta operação passa a auditoria individual nas duas origens. As [fontes](access-060.md#cabeçalhos-wav-e-acesso-concorrente) já foram usadas para outros fins e os formatos foram inventariados antes da prova. Os ficheiros não representam locutores independentes. A medição cobre os cabeçalhos e a duração destes dois tipos de gravação. Não avalia a transcrição, a qualidade do sinal, várias faixas ou outros formatos.

### Espera com três consumidores

O [ensaio de ocupação](pcm-contention-plan.json) usou só as 24 gravações excluídas da avaliação. Em cada grupo chegaram três pedidos, um por consumidor, com 20 segundos de limite a contar da chegada. Rodámos os ficheiros entre consumidores e invertemos a ordem dos métodos e dos idiomas na segunda volta. Cada método teve 96 pedidos nas duas voltas, sem repetições em caso de recusa. A execução em série inclui a espera na aplicação. O P95 refere-se às respostas corretas. O tempo por acerto divide a soma dos tempos até à última resposta de cada grupo pelo número de acertos.

| Estratégia | Corretas | Ocupado | P95 | Tempo por acerto |
|---|---:|---:|---:|---:|
| Recusa imediata | 32 | 64 | 150 ms | 112 ms |
| Envio em série pela aplicação | 96 | 0 | 380 ms | 113 ms |
| Espera simples de 1 s | 96 | 0 | 349 ms | 106 ms |
| Fila ordenada de 1 s | 96 | 0 | 372 ms | 111 ms |
| Fila ordenada de 5 s | 96 | 0 | 343 ms | 107 ms |

Na [comparação emparelhada](results/pcm-contention.json), cada alternativa recuperou os 64 pedidos recusados e manteve os 32 anteriores. Sem espera, cada consumidor recebeu 5, 20 ou 7 respostas. Com qualquer das alternativas, os três receberam 32 cada. Quando uma aplicação controla todos os pedidos, enviá-los em série foi suficiente. Quando vários clientes enviam trabalho em simultâneo, a [espera opcional](../docs/operations.md#optional-ordered-admission) evitou recusas com um custo de latência. Dois ciclos com pedidos curtos não demonstram uma vantagem estável de velocidade entre as alternativas. A primeira volta coincidiu parcialmente com testes locais do projeto. Mantivemos os valores por defeito.

## Quando duas frases disputam a mesma tradução

A experiência compara a escolha local com uma distribuição de pesos em toda a lista. O [consumidor](../examples/balanced_pairs.py) centra os vetores separadamente por idioma e calcula o cosseno de cada par dentro de cada modelo. A dupla combina as pontuações. Cada frase pode ficar por associar. Para a regra local, uma proposta tem de se destacar simultaneamente na sua linha e coluna. Na versão iterativa, cada posição começa com peso unitário e recebe 32 atualizações que têm em conta o peso dos outros candidatos. No fim, limitamos a soma de cada linha e coluna a um. Estes pesos medem a distribuição das alternativas disponíveis. Não estimam a probabilidade de existir uma tradução correta.

A [calibração](results/balance-dev.json) usou 132 listas de 12 aplicações anteriores. Cada regra individual explorou 1 872 configurações por método. A dupla explorou a mesma grelha com três repartições de peso. Incluímos um controlo com repartição fixa de 50% para cada modelo. Na configuração escolhida, E5 recebeu 75% e MiniLM 25%. A temperatura foi 0,06 e a pontuação de referência para deixar a frase sem par foi 0,4. O limiar por ligação foi 0,55. Se menos de 30% das linhas chegassem a esse limiar, a lista inteira ficava por rever. Nas listas completas ou com 80% de sobreposição usadas para calibrar a versão iterativa, a perda da dupla foi de 616 com oito erros. A do E5 isolado foi de 667 com seis erros.

### Primeira experiência em três aplicações

O [plano dos vetores](balance-vectors-plan.json) e o [plano da decisão](balance-plan.json) separaram a construção do índice, a escolha de parâmetros, as predições e a comparação com as traduções do catálogo. Usámos dois blocos distintos de 80 linhas por aplicação. Em cada bloco mantivemos os textos de partida nas quatro condições e substituímos as traduções em falta por outros textos do mesmo catálogo. Uma ligação errada custa dez, uma omissão com tradução disponível custa um. Uma linha com erro só é cobrada uma vez. A aprovação exigia superar todas as alternativas por aplicação tanto nas listas completas como nas parciais, precisão mínima de 98%, cobertura mínima de 50%, perda máxima de 0,5 por linha e nenhuma proposta nas disjuntas.

Nos [31 métodos](results/balance-pairs.json), a dupla iterativa acertou em 438 de 438 propostas nas listas completas, contra 444 de 444 do E5 iterativo. Nas parciais acertou em 346 de 348, ganhou oito ligações corretas face ao E5 e perdeu cinco, mantendo os mesmos dois erros. A perda caiu de 61 para 58. A versão local com os parâmetros da dupla teve perda de 52. Nas listas com 20% de sobreposição a dupla iterativa não propôs ligações, omitindo as 96 disponíveis. Nas disjuntas também se absteve. A dupla não superou todos os controlos em nenhuma das seis condições principais.

### Repetição da regra local

Selecionámos a variante local depois de ver o primeiro ensaio. Fixámos [outras seis aplicações](balance-repeat-vectors-plan.json) e [33 alternativas](balance-repeat-plan.json), mantendo os parâmetros e acrescentando dois controlos que retiram um modelo de cada vez com os mesmos limiares. Cada origem forneceu um bloco de 80 entradas. As contagens são relativas a perguntas inglesas e candidatos portugueses. A [repetição](results/balance-repeat.json) não confirmou a vantagem inicial.

| Traduções disponíveis em 480 | Certas | Erradas | Omitidas com alvo disponível | Precisão | Cobertura | Perda |
|---:|---:|---:|---:|---:|---:|---:|
| 480 | 432 | 0 | 48 | 100% | 90% | 48 |
| 384 | 344 | 10 | 40 | 97,18% | 73,75% | 140 |
| 96 | 16 | 19 | 80 | 45,71% | 7,29% | 270 |
| 0 | 0 | 0 | 0 | Indefinida | 0% | 0 |

Em listas completas, retirar o MiniLM mantendo os limiares levou a uma perda de 61. A dupla ganhou 19 ligações e perdeu seis. Com 384 traduções, a dupla ganhou 16 corretas e perdeu quatro, mas criou dois erros. A perda individual com os mesmos limiares foi 132. Com os limiares próprios do E5 local foi 127. Os dez erros da dupla ocorreram em linhas sem tradução. Bison, gnome-color-manager e RPM ficaram abaixo de 98%. Na condição de 20% só Bison ultrapassou o mínimo de propostas. Ligou corretamente as 16 mensagens disponíveis e acrescentou 19 ligações falsas. Recusar toda essa lista teria sido mais barato.

### Custo e auditoria

Cada campanha usou 180 lotes via MCP, 90 por modelo, de 16 passagens. Houve ainda 36 e 72 verificações de paridade, respetivamente. Os índices demoraram 115,47 e 146,09 segundos com três processos. Na repetição, os pedidos ao E5 somaram 134,72 segundos e os pedidos ao MiniLM 134,47 segundos. A soma inclui tempos sobrepostos. O P95 da regra local sobre vetores já disponíveis foi 2,90 ms por bloco. O teto por método e lista foi de 20 lotes, 60 segundos, uma thread e 3 500 MiB por lote, mais dez segundos de correspondência. As alternativas reutilizaram os mesmos vetores. O custo de inferência dos dois modelos continua a ser necessário para a dupla.

A [auditoria](results/balance-audit.json) repetiu a pontuação, conferiu os resultados com conjuntos de identificadores e confirmou as propostas em 576 permutações das listas. As [1 164 medições](balance_records.py) são diagnósticos de consumidores e referências. As 2 048 medições diretas, as 255 aprovações individuais e as 452 comparações para promoção mantiveram-se. Não alterámos o alinhamento automático.

### Prioridade de revisão

Depois de conhecer os erros, o [cliente de revisão](../examples/pair_review_queue.py) ordenou as mesmas propostas de cinco formas. As pontuações individuais usam os parâmetros da dupla. A [análise posterior](results/balance-review.json) arredondou a quota para cima em cada lista, com o mesmo número de propostas por alternativa. Entre as 354 propostas das listas parciais da repetição, a quota de 10% reservou 39 para revisão. Cada modelo destacou dois erros diferentes. Dar prioridade ao menor peso individual destacou três. Restaram sete erros em 315 ligações, ou 97,78% de precisão. Com a quota de 20%, o E5 destacou seis e a regra do menor peso apenas quatro. Estas contagens simulam uma fila de trabalho. Nenhuma resposta humana foi presumida e não há prova de um ganho estável.

## Verificação de taxas binárias

O [plano](rate-proof-plan.json) reutiliza 16 janelas de 96 horas de Tetuão e 16 da indústria siderúrgica. Cada observação indica se o consumo excedeu o limiar histórico do respetivo contador. Os [dados e créditos da UCI](energy_transfer.py) e as [janelas](meter_trial.py) são os do ensaio anterior. Esta repetição é um diagnóstico numérico. As leituras horárias podem ser dependentes.

Na [comparação instalada](results/rate-trial.json), as duas revisões devolveram estimativas iguais nos 32 pedidos normais. Em risco crítico, a revisão anterior absteve-se nos 32 pedidos. A revisão `rateproof` verificou os 32 por MCP estruturado, os 64 com instruções em português e inglês e dois pela CLI. Os 32 pedidos com orçamento de apenas um passo foram recusados antes da estimação. A mediana por pedido estruturado na nova revisão foi 446 ms em modo normal e 455 ms em modo crítico. Não houve carregamento de modelos nem geração. As medições na mesma máquina não estabelecem uma diferença de desempenho.

O [ensaio](rate_trial.py) reconta sucessos e falhas e confere os quatro extremos dos dois pares de limites através da distribuição binomial negativa. Uma execução sobreposta a outro ensaio falhou num pedido normal, sem registo suficiente para determinar a causa. A comparação publicada foi executada em sequência. Não comprova isolamento sob carga, calibração preditiva ou aptidão para decisões automáticas. Não conta como amostra inédita nem altera a classificação das equipas.

A [matriz local](results/reuse-rateproof.json) passou 680 testes com pesos. Em cada perfil reduzido de Python 3.11, 3.12 e 3.13 passaram 673 testes do motor, com sete omissões previstas, e 992 de avaliação. A [instalação limpa](results/offline-rateproof.json) repetiu os 680 testes e a reversão. As [duas reconstruções](results/rebuilt-rateproof.json) coincidiram com o pacote avaliado. Os [21 controlos negativos](results/controls-rateproof.json) verificam a rejeição de recibos adulterados. A prova de entrega continua limitada a uma máquina. O [kit transportável](portable.md) permanece ligado à revisão anterior.

### Taxas com dois consumidores simultâneos

Para investigar a falha na execução sobreposta, o [ensaio de admissão](rate_contention.py) emparelhou as 32 janelas e submeteu dois pedidos críticos de cada vez ao mesmo armazenamento. O [plano](rate-contention-plan.json) inverte a ordem dos modos e troca os consumidores na segunda ronda. Sem repetição automática, cada modo recebe 64 pedidos.

| Admissão | Verificados | Recusas `busy` | Duração por ronda | Mediana por resposta aceite nas duas rondas |
| --- | ---: | ---: | --- | --- |
| Imediata | 32/64 | 32 | 7,05 e 7,28 s | 438 e 452 ms |
| Espera até 1 s | 64/64 | 0 | 14,24 e 14,25 s | 671 e 678 ms |

Os [96 resultados aceites](results/rate-contention.json) coincidiram com as estimativas e provas da execução em série. As 32 recusas ocorreram sem passos executados nem resultados parciais. O modo imediato é sensível à ordem de chegada. Um dos clientes obteve 13 das 16 vagas na primeira ronda e apenas uma na segunda. A espera recuperou pedidos nesta carga, com maior latência e duração total. Este ensaio reproduz uma causa plausível da falha anterior, sem identificar retroativamente o erro. Não demonstra equidade sob carga sustentada. A configuração predefinida mantém-se.

## Taxas em dois catálogos públicos

Antes das chamadas, o [plano](registry-rate-plan.json) fixou o pacote `rateproof`, os dois catálogos, as quatro formulações por idioma e o orçamento de dois passos. A primeira tarefa conta dispositivos PCI com pelo menos um subsistema listado. A segunda identifica entradas ISO 639-3 com o tipo `L`. Cada catálogo foi distribuído por 192 grupos disjuntos, ordenando os identificadores por hash e atribuindo os registos aos grupos de forma circular. Apenas os indicadores binários entraram no MCP. Cada grupo foi apresentado em português e inglês, com alternância da primeira língua. Não houve ajuste nem repetição de um pedido recusado.

| Origem | Registos positivos / total | Vetores distintos | Pares de parâmetros distintos | PT corretos | EN corretos | p95 PT / EN |
|---|---:|---:|---:|---:|---:|---:|
| PCI ID Project | 3 495 / 21 930 | 192 | 35 | 192/192 | 192/192 | 550 / 560 ms |
| ISO 639-3 | 7 078 / 7 923 | 191 | 20 | 192/192 | 192/192 | 545 / 532 ms |

Os [resultados](results/registry-rate.json) registaram 100% de seleção, precisão, cobertura, rastreabilidade e verificação independente dos cálculos aceites nas quatro medições. Os tempos incluem a pré-visualização e a execução. Com dois processos MCP e armazenamentos separados, as chamadas demoraram 186,56 segundos no total. O pico medido na árvore de processos de cálculo foi 101 908 KiB. Os observadores não registaram pedidos de rede, geração ou cargas de modelos. Os marcadores de caminhos e do consumidor estavam ausentes das respostas observadas.

O [avaliador](registry_reference.py) conferiu os parâmetros, a média, os limites racionais dos dois quantis, o encadeamento da prova e os três valores apresentados no idioma pedido. A [segunda leitura](results/registry-audit.json) reconstruiu os indicadores com analisadores diferentes, verificou que cada entrada aparecia uma única vez e confirmou a igualdade das respostas estruturadas nos dois idiomas. Foram rejeitadas 72 alterações deliberadas, incluindo resultados divergentes, quebra do rasto e idioma trocado.

São 384 grupos de dados, cada um com duas instruções. Dois grupos ISO produziram a mesma sequência binária. Grupos com contagens iguais produzem os mesmos parâmetros. A verificação qualifica o cálculo condicional e a apresentação neste âmbito. Não testa previsões, prevalência fora dos catálogos ou independência dos registos. As quatro medições não têm alternativa emparelhada e não autorizam promoção.

A [repetição da regressão quotidiana](results/daily-registry.json) manteve os resultados anteriores em todos os 874 pedidos. Após a atualização dos totais no roteiro e dos testes que conferem a lista de operações, a [bateria de avaliação](results/readme-registry.json) passou a incluir 1 000 testes por perfil reduzido. A [verificação da instalação anterior](../docs/operations.md#rehearsing-the-critical-rate-package) continua vinculada aos ficheiros originais da bateria de 992 testes.

## Revisão bilingue com inferência nos dois sentidos

Nas listas parciais da repetição anterior, as dez ligações erradas envolviam entradas que tinham perdido a tradução verdadeira. Algumas mensagens partilhavam o mesmo formato e quase todo o vocabulário. O [novo consumidor](../examples/bilingual_entailment.py) recebe apenas as traduções propostas, sem chaves de referência. Usa `verify_claim` para ler cada texto como evidência do outro nas duas direções. Primeiro ordena os pares pelo menor dos dois valores de implicação. Depois soma essa posição à posição na fila de revisão original. A posição original desempata. O resultado indica o que vale a pena inspecionar, sem decidir se uma tradução está correta.

O [diagnóstico](entailment-queue-plan.json) reutilizou as propostas seladas de nove aplicações e os quatro níveis de sobreposição. Dos [897 pares distintos](results/entailment-queue.json), cada um foi submetido nas duas direções. Foram 1 794 comparações em 29 chamadas ao MCP instalado, num total de 37,04 segundos adicionais e pico de 1 146 100 KiB na árvore de processos de cálculo. A [recontagem](results/entailment-queue-audit.json) conferiu a ordem das duas direções, os 29 lotes e os erros fora de cada fila. Foram detetadas três entradas inválidas antes do envio e cinco falhas simuladas no último lote.

Com 20% das traduções ausentes, todas as variantes receberam a mesma quota de revisão por lista, arredondada para cima. Os resultados contam erros presentes na fila. Não pressupõem que um revisor humano os corrigiu.

| Conjunto histórico | Propostas | Erros | Quota de 10% | Erros na fila combinada | Melhor alternativa | Erros fora da fila |
|---|---:|---:|---:|---:|---:|---:|
| Três aplicações | 348 | 2 | 38 | 1 | 1 | 1 em 310 |
| Seis aplicações | 354 | 10 | 39 | 4 | 3 | 6 em 315 |

A regra não venceu nos dois conjuntos. Com quota de 20%, empatou com a melhor alternativa nos dois. Na repetição com apenas um quinto das traduções presentes, ficaram 17 erros entre 31 pares fora da fila. As listas completas não continham erros nas propostas originais. A comparação é posterior à observação dos erros. O terceiro especialista partilha a mesma tarefa nas duas direções e não fornece validação independente.

### Transferência da fila para seis aplicações novas

O [plano fixado antes de calcular os vetores](entailment-transfer-plan.json) excluiu textos dos 75 catálogos anteriores e manteve a regra local de alinhamento, as nove ordenações e a quota principal de 10% por lista. Cada uma das seis aplicações forneceu 80 textos de origem e 160 textos possíveis na língua de destino. Cada variante recebeu listas de 80 por 80, com a mesma ordem e as mesmas propostas. A avaliação alterou apenas a ordem de revisão. Os quatro cenários de cada aplicação são dependentes.

| Traduções disponíveis | Propostas | Erradas | Para revisão | Erros na fila combinada | Melhor controlo | Corretas fora da fila | Cobertura fora da fila |
|---|---:|---:|---:|---:|---:|---:|---:|
| 100% | 402 | 0 | 42 | 0 | 0 | 360/360 | 75,00% |
| 80% | 324 | 2 | 35 | 1 | 1 | 288/289 | 60,21% |
| 20% | 25 | 10 | 3 | 3 | 3 | 15/22 | 4,58% |
| 0% | 0 | 0 | 0 | 0 | 0 | Sem casos | 0% |

Os [resultados por aplicação e por quota](results/entailment-transfer.json) mostram um empate com a própria ordem das propostas na quota principal. Com 80% das traduções disponíveis, ambas sinalizaram o erro em libhandy e deixaram passar o de systemd. Neste último, houve 49 acertos em 50 pares fora da fila, precisamente 98%. Na quota secundária de 20%, a combinação sinalizou ambos os erros, tal como a leitura inversa isolada. A amostra de erros é pequena. A hipótese principal exigia superar todas as alternativas no agregado e obter ganhos em pelo menos duas aplicações. Nenhuma apresentou ganho estrito.

O [índice](entailment_transfer.py) levou 135,18 segundos com três processos, 90 pedidos de cálculo por modelo, 180 pré-visualizações e 72 verificações adicionais pelas interfaces CLI e MCP. As ordenações de referência reutilizaram os vetores. A leitura adicional por inferência de linguagem natural demorou 19,40 segundos para 418 pares únicos, 836 comparações em 14 lotes, com um pico de 1 146 184 KiB na árvore do trabalhador. Cada alternativa tinha o mesmo limite de recursos. Os tempos medem etapas partilhadas, sem imputar a cada alternativa o tempo de uma execução isolada.

O [avaliador](entailment_transfer_score.py) reconstruiu os pedidos, verificou a ordem das propostas e contou diretamente os erros fora de cada fila. Os 99,65% obtidos no cenário parcial dependem da sobreposição entre as listas. Quando só existia um quinto das traduções, a precisão fora da fila desceu para 68,18%. Não há autorização para automatizar essas ligações ou para acrescentar a terceira leitura por defeito. O teste não entra no registo de decisões diretas do servidor, porque a ordenação é feita no consumidor.

## Detetar listas com traduções em falta

O [consumidor experimental](../examples/overlap_gate.py) calcula os pesos de correspondência em duas passagens. Primeiro procura propostas com maioria estrita nas duas direções. Depois esconde essas ligações, mantendo todos os textos, e mede a força da melhor alternativa para cada extremo. Uma proposta perde peso se um dos textos também encaixar bem noutro par. A lista inteira vai para revisão sem propostas quando o número de ligações elegíveis fica abaixo do mínimo. A recusa não prova que faltem traduções.

A [calibração](results/overlap-calibration.json) usou 15 aplicações anteriores. O [plano](overlap-gate-plan.json) fixou os parâmetros antes do cálculo das ligações nos vetores novos. A regra principal combina 75% do E5 com 25% do MiniLM, desconta 5% do peso da alternativa, exige um resultado de pelo menos 0,8 e pelo menos 40 ligações elegíveis entre 80 entradas. Os 23 métodos têm o mesmo orçamento máximo. A [recolha por MCP](overlap-vectors-plan.json) levou 268,27 segundos, incluindo 360 pedidos de cálculo, as pré-visualizações e 144 controlos adicionais de paridade por CLI e MCP. As escolhas do consumidor reutilizam os vetores. A regra principal demorou mais 0,22 segundos para os 84 painéis.

Os dois grupos têm seis catálogos cada, com etiquetas `pt` e `pt_BR` respetivamente. São duas populações de aplicações, pelo que a diferença de desempenho não pode ser atribuída apenas à variante linguística. Cada aplicação repete as mesmas 80 fontes inglesas em sete cenários dependentes. Os substitutos são traduções de outras mensagens da própria aplicação. Na prova de frases semelhantes, o avaliador selecionou os substitutos pela semelhança dos trigramas de caracteres das mensagens inglesas. O consumidor nunca recebeu as mensagens inglesas usadas como substitutos, as chaves ou a fração disponível.

| Correspondências presentes | Corretas propostas | Propostas erradas | Disponíveis sem proposta | Cobertura por fonte |
|---|---:|---:|---:|---:|
| 100% | 730 | 0 | 230 | 76,04% |
| 80% | 512 | 2 | 256 | 53,54% |
| 60% | 131 | 2 | 445 | 13,85% |
| 40% | 0 | 0 | 384 | 0% |
| 20% | 0 | 0 | 192 | 0% |
| 0% | 0 | 0 | 0 | 0% |
| 80% com substitutos semelhantes | 551 | 34 | 217 | 60,94% |

Nos [resultados por aplicação](results/overlap-gate.json), a regra recusou as 36 listas com até 40% de sobreposição. Nas 48 com pelo menos 60%, manteve 15 de 24 no primeiro grupo e 21 de 24 no segundo. Ambos ficaram abaixo do alvo de 95%. Subir apenas o mínimo de propostas da regra anterior de 30% para 50% também recusou as 36 listas de baixa sobreposição e conservou 45 das 48 restantes.

A precisão agregada da regra principal chegou a 98,06% com cobertura de 29,20%. A precisão ficou abaixo de 98% em doze painéis. Os 38 erros ocorreram nas entradas sem tradução, 34 no cenário de substitutos semelhantes. Face à regra anterior, evitou 115 erros, mas perdeu 1 127 acertos. Cobrando dez por uma associação errada e um por uma tradução disponível sem proposta, a perda foi 2 104 contra 2 120. O E5 com alocação equilibrada obteve 1 704 e foi o melhor nos dois grupos. Nenhuma alternativa cumpriu todos os critérios de alinhamento.

A [comparação posterior com o mesmo volume](results/overlap-equal.json) usou as propostas da regra anterior e manteve em cada painel exatamente o número escolhido pela nova regra. Em 1 962 sugestões, a ordenação pelo E5 teve 33 erros, a combinação original 34 e a nova regra 38. A penalização trocou doze propostas face à ordenação original, introduziu quatro erros e não corrigiu nenhum. Não há evidência para ativá-la por defeito. As alternativas desta comparação ordenam o mesmo conjunto de propostas e não constituem pesquisas individuais independentes.

A [auditoria](results/overlap-gate-audit.json) conferiu as decisões através de conjuntos de identificadores, verificou que a recusa integral preserva as propostas nas listas admitidas e comparou a aritmética vetorial com uma implementação escalar em 240 situações sintéticas, incluindo permutações e inversão das listas. As propostas são calculadas no consumidor. Os ensaios não alteram a qualificação de decisões diretas do servidor.

### Origem dos erros em pedidos parciais

O [plano de diagnóstico](trace-audit-plan.json) fixa as duas compilações, os pedidos e a resposta esperada. A [comparação](results/trace-trial.json) usou 15 pedidos em cada idioma, português e inglês, com armazenamento de modelos vazio. São 30 pedidos por versão e interface, 120 chamadas entre CLI e MCP local. O [ensaio](trace_trial.py) compara as respostas completas depois de retirar as durações e normalizar apenas os dois campos em estudo. Verifica esses campos em separado.

| Situação por versão e interface | Pedidos | Resultado observado |
|---|---:|---|
| Contagem entregue apesar de categorias, consulta ou evidência em falta | 20 | A fase passou de `execution` para `planning`. Um passo cobrado, nenhuma tentativa de especialista |
| Instrução ambígua em `analyze` | 2 | O código do diagnóstico passou a coincidir com `error.code`. A lista de problemas conserva `ambiguous` |
| Pedido estrito incompleto | 2 | Planeamento, sem execução |
| Especialista indisponível | 4 | Execução, uma tentativa, zero modelos carregados |
| Segundo passo sem orçamento | 2 | Execução, contagem entregue e um passo cobrado |

A CLI e o MCP coincidiram nos 30 pedidos em cada versão. A comparação entre versões preservou as respostas normalizadas, incluindo resultados, custos em passos, evidências e recusas. Os [testes do núcleo](../tests/test_trace_audit.py) também simulam uma verificação final falhada e verificam a retenção de toda a resposta. As formulações foram escolhidas após diagnóstico local. Estas provas de regressão ficam fora das estimativas de precisão, promoção e generalização.

A [instalação limpa](results/offline-traceaudit.json) executou os 685 testes do motor com pesos locais e reverteu para o pacote anterior do ensaio. Duas [reconstruções](results/rebuilt-traceaudit.json) produziram o mesmo ficheiro. Os [21 controlos de integridade](results/controls-traceaudit.json) incluíram quatro substituições de registos desta comparação. A [verificação local](results/delivery-traceaudit.json) cobre um anfitrião. O [procedimento](../docs/operations.md#rehearsing-the-trace-package) distingue esta compilação de outras que também declaram 0.5.1.

### Triagem de temas com opções em falta

O [plano](topic-review-plan.json) fixa dois conjuntos de quatro categorias do MASSIVE e retira outras duas em cada conjunto. Em cada idioma há oito pedidos de cada um dos 12 cenários, com os mesmos identificadores em inglês e português. Os temas do primeiro conjunto são meteorologia, transportes, cozinha e notícias, com entregas de comida e recomendações fora da lista. O segundo usa agenda, alarmes, música e casa inteligente, com data e hora e áudio de fora. A proximidade de alguns temas torna a fronteira difícil mesmo quando existe uma interpretação plausível. A referência é o cenário original da anotação.

O [consumidor experimental](../examples/topic_review.py) recebe textos e categorias de quem faz o pedido. O E5 compara os textos com os nomes das categorias. O NLI avalia apenas a hipótese correspondente à primeira opção de cada texto. A sugestão segue para revisão se a diferença entre as duas maiores semelhanças for pelo menos 0,01 e a pontuação de implicação atingir 0,8. Os valores são sinais de ordenação sem calibração probabilística. O consumidor recusa o lote se não conseguir associar as previsões às evidências ou se mudar o espaço vetorial.

O [coletor](topic_trial.py) fez também uma chamada direta a `classify` por pedido e conferiu a primeira de cada lote com a CLI. A operação devolve pontuações independentes. Escolher sempre a primeira opção é uma regra do avaliador. A pontuação direta divide a implicação pela soma da implicação e da contradição, omitindo a neutralidade. Um controlo em lote calcula todas as relações com `verify_claim`, incluindo neutralidade. O [avaliador](topic_score.py) reconstrói as pontuações diretas e a implicação da proposta do E5 com tolerância absoluta de 0,00001. Cada método dispõe de até 48 passos e 240 segundos por lote de 12, com chamadas sequenciais de uma thread e 3 072 MiB cada.

#### Resultados da primeira amostra

A tabela resume os [16 lotes](results/topic-review.json). A coluna de erros fora da lista conta sugestões dadas nos 64 pedidos sem categoria válida. A cobertura inclui os 192 pedidos. O tempo soma chamadas MCP locais e exclui as 16 verificações de paridade por CLI. As variantes partilham chamadas. A soma dos tempos entre linhas duplicaria trabalho.

| Método | Certas / sugeridas | Precisão | Cobertura | Erros fora da lista | Chamadas | Passos | Segundos |
|---|---:|---:|---:|---:|---:|---:|---:|
| Primeira de `classify` | 79/192 | 41,15% | 100% | 64 | 192 | 192 | 193,24 |
| Mesma lista com limiares | 47/72 | 65,28% | 37,50% | 11 | 192 | 192 | 193,24 |
| E5, primeira opção | 112/192 | 58,33% | 100% | 64 | 32 | 32 | 34,15 |
| E5 com diferença mínima | 93/137 | 67,88% | 71,35% | 42 | 32 | 32 | 34,15 |
| NLI em lote, todas as opções com limiares | 26/30 | 86,67% | 15,63% | 4 | 16 | 768 | 18,81 |
| E5 seguido de NLI | 24/27 | 88,89% | 14,06% | 3 | 48 | 224 | 50,73 |

A diferença mínima é 0,01. Os dois controlos com limiares também exigem uma pontuação de pelo menos 0,8. Entre os 128 pedidos com opção válida, a equipa entregou 24 sugestões certas (18,75%). Os três erros ocorreram nos temas quotidianos em português. A equipa consumiu menos passos do que validar as quatro opções em lote, mas exigiu mais chamadas e tempo. O custo de iniciar processos influencia estes resultados. Um passo de classificação pode incluir várias hipóteses.

Fixando o volume observado da equipa em cada painel, a diferença entre as duas melhores opções do E5 acertou 27/27. Ordenar pela melhor semelhança, pela maior pontuação direta ou pela maior implicação acertou 25/27 em cada caso. A diferença entre opções acertou 23/27 na pontuação direta e 24/27 na implicação. O volume foi conhecido depois da execução. Esta é uma comparação de prioridades de revisão, sem um limiar de aceitação independente.

Os [controlos](results/topic-review-audit.json) rejeitaram 21 alterações. No [registo](results/ledger.json), quatro medições diretas usam a primeira opção como decisão do avaliador e 20 medições conjuntas incluem as restantes regras. O custo por chamada em lote fica no relatório. Atribuir a latência do lote inteiro a cada texto distorceria os quantis. A amostra de desenvolvimento não fornece prova independente de transferência.

#### Repetição com volume fixado

O [segundo plano](topic-repeat-plan.json) duplicou a quota observada em cada painel antes de medir os novos pedidos. O [coletor](topic_repeat.py) excluiu frases repetidas em qualquer dos idiomas, ignorando capitalização e pontuação. São 384 pedidos adicionais, com 256 dentro e 128 fora da lista, na mesma partição de desenvolvimento. O [avaliador](topic_repeat_score.py) ordenou os empates pela sequência fixada.

| Painel | Sugestões fixadas | E5 por diferença | E5 por semelhança | Implicação da proposta E5 | Equipa com os limiares originais | E5 por diferença ao volume da equipa |
|---|---:|---:|---:|---:|---:|---:|
| Quotidiano EN | 6 | 6/6 | 6/6 | 6/6 | 7/7 | 7/7 |
| Quotidiano PT | 18 | 15/18 | 14/18 | 14/18 | 14/20 | 17/20 |
| Dispositivos EN | 8 | 8/8 | 8/8 | 8/8 | 3/3 | 3/3 |
| Dispositivos PT | 22 | 22/22 | 21/22 | 22/22 | 23/23 | 23/23 |
| Total | 54 | 51/54 | 49/54 | 50/54 | 47/53 | 50/53 |

Nos [resultados](results/topic-repeat.json), ordenar pela diferença do E5 atingiu 94,44% de precisão com 14,06% de cobertura na quota fixada. A equipa deu 53 sugestões (13,80%), com 88,68% de precisão. Ao mesmo volume o E5 atingiu 94,34%. A equipa sugeriu uma categoria em seis dos 128 casos sem opção válida, todos em português no painel quotidiano. A ordenação do E5 fez o mesmo em três. As chamadas de codificação somaram 68,06 segundos, incluídos nos 101,32 segundos da equipa. A segunda opinião custou mais 33,26 segundos e acrescentou três erros ao mesmo volume. A métrica compara contagens e não pressupõe coincidência dos pedidos selecionados.

As duas línguas partilham identificadores. As quotas fixas pressupõem uma fila para revisão conjunta. Não se demonstrou um limiar de decisão por pedido, transferência para outra origem ou precisão suficiente para automatizar a classificação.

### Descrições e temas excluídos

O [plano](topic-scope-plan.json) cruza nomes curtos e descrições com a presença ou ausência de dois temas explícitos de recusa. Cada painel tem 64 pedidos com categoria, 32 com exclusão identificada e 32 com temas ausentes até da lista de exclusões. O [consumidor experimental](../examples/scope_review.py) retém a sugestão quando um tema excluído iguala ou supera a melhor opção permitida. Mantêm-se a margem mínima de 0,01 entre opções permitidas e o mínimo de 0,8 na implicação. Estas regras semânticas destinam-se a revisão humana. As permissões de acesso continuam a cargo da aplicação.

O [avaliador](topic_scope_score.py) reproduziu as 384 decisões de origem. Nos seis erros anteriores, o motor sugeriu cozinha em quatro pedidos de entregas e dois de recomendações. Descrever a categoria como receitas e instruções para preparar alimentos eliminou os seis erros nesse subconjunto. Apenas acrescentar as duas exclusões aos nomes curtos eliminou cinco. A prova ampliada acrescentou temas desconhecidos e transferiu o procedimento para as [transcrições anotadas do MInDS-14](access-060.md#temas-descritos-e-exclusões-explícitas).

| Painel com 128 pedidos | Nomes | Nomes com exclusões | Descrições | Descrições com exclusões | E5 no mesmo volume da última equipa |
|---|---:|---:|---:|---:|---:|
| Quotidiano PT | 14/22 | 13/16 | 9/9 | 9/9 | 9/9 |
| Quotidiano EN | 7/7 | 7/7 | 2/2 | 2/2 | 2/2 |
| Dispositivos PT | 23/26 | 23/26 | 0/0 | 0/0 | 0/0 |
| Dispositivos EN | 3/3 | 3/3 | 0/0 | 0/0 | 0/0 |
| MInDS PT | 31/46 | 31/38 | 20/22 | 20/21 | 21/21 |
| MInDS EN | 5/6 | 5/5 | 1/1 | 1/1 | 1/1 |

Cada célula mostra acertos sobre sugestões. Sem sugestões a precisão é indefinida. Nos [resultados](results/topic-scope.json), a equipa de descrições com exclusões falhou o critério de transferência. Obteve 95,24% de precisão em português no MInDS e só cobriu um pedido em inglês. A ordenação por margem do E5 igualou ou superou o número de acertos em cada painel ao mesmo volume. A forte perda de cobertura impede recomendar esta configuração para uso automático.

O [ensaio](topic_scope_trial.py) fez 48 lotes de 16. Repetiu 24 com a verificação limitada às propostas sobreviventes, incluindo todo o MInDS. As 384 respostas repetidas coincidiram. O custo passou de 816 para 219 passos e de 81,74 para 79,68 segundos, com 72 chamadas em cada variante. A execução completa inclui duas formulações por texto. Esta medição compara o custo com o diagnóstico completo. Não prova uma redução de latência face a uma única formulação. Os [controlos](results/topic-scope-controls.json) confirmam a recusa em empate, a omissão da chamada NLI quando todo o lote é excluído e a rejeição de seis alterações.
