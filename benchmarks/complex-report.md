# Uma pergunta com várias fontes · qualificação experimental

23 de dezembro de 2026 · [protocolo e critérios](complex-plan.md) ·
[contratos](../docs/knowledge.md) · [comparação multimodal](generic-multimodal-report.md)

**A pergunta e os ficheiros bastam para obter pistas com referências.**
Uma decisão que exija uma condição específica em cada fonte precisa de
critérios de cobertura. Num ensaio bilingue com quatro ficheiros, os dois
métodos de pesquisa recusaram apenas 4 de 12 pedidos problemáticos sem
condições explícitas. Quando o consumidor declarou as condições, cada
método recusou os 12. Este resultado tem um âmbito restrito.

Os ensaios usam o MCP por stdio com pesos locais em CPU. As pesquisas
PostgreSQL usaram duas bases isoladas no mesmo serviço de ensaio. Só o
cliente de avaliação preparou as tabelas. O serviço de inferência leu
projeções autorizadas. Não houve geração externa. Medimos cobertura das
fontes e, onde há regras e resultados de referência, o efeito nas decisões.
As variantes linguísticas das perguntas construídas partilham a mesma
situação. Não são observações independentes.

## Uma chamada com ficheiros locais

A [primeira série](results/source-questions-v1.json) alternou os dois
métodos em 20 perguntas, com cinco excertos disponíveis para revisão.
Os documentos incluíram declarações de transporte, um preçário, um
manual, um aviso digitalizado, gravações e vídeos. O critério exige o
excerto certo na fonte, localização e modalidade indicadas.

| Referências completas | Lexical | Híbrida |
| --- | ---: | ---: |
| Quatro fontes, incluindo mês e linha do preçário | 0/6 | 0/6 |
| Porta de embarque no vídeo e no áudio | 3/5 | 3/5 |
| Texto visível no instante anotado de filmagens públicas | 2/6 | 5/6 |
| Recusas nas perguntas sem referência | 3/3 | 3/3 |

A folha perdeu sempre o lugar no conjunto de candidatos. A ordem global
favorecia os muitos registos do CSV. A [segunda série](results/source-selection-v1.json)
mediu seis pedidos novos com quatro fontes e quatro controlos. A opção
`per_source` reserva lugares antes da fusão, usa o título da folha e
preserva identificadores compostos. Os três fatores foram testados em
conjunto. As referências completas subiram de 0 para 5 com pesquisa
lexical e de 0 para 3 com pesquisa híbrida. Com `per_source` ambos os
métodos recusaram os dois códigos ausentes, mas aceitaram duas tarifas
ausentes. O nome de um produto na declaração era insuficiente para
garantir um preço na folha.

A [terceira série](results/source-requirements-v1.json) repetiu quatro
variantes em 24 perguntas. Os seis pedidos positivos novos e os seis
negativos foram feitos em PT e EN. Só foram fornecidos termos já presentes
na pergunta, associados pelo consumidor às fontes que lhes correspondiam.
Nenhum número de linha, preço, página ou solução foi entregue ao ranking.

| Pesquisa por fonte | Completas e aceites em 12 | Recusas corretas em 12 | Recall@5 | p50 / p95 por pergunta |
| --- | ---: | ---: | ---: | ---: |
| Lexical | 10 | 4 | 0,958 | 1,27 / 1,70 s |
| Lexical com condições | 12 | 12 | 1,000 | 1,29 / 1,74 s |
| Híbrida | 4 | 4 | 0,833 | 9,15 / 10,20 s |
| Híbrida com condições | 12 | 12 | 1,000 | 3,50 / 3,95 s |

A redução de candidatos ocorre antes do cálculo de embeddings. O
consumidor pode exigir o código no CSV, o produto e mês na mesma linha
e título, o mês no manual e a zona no aviso. Um preço duplicado provocou
recusa mesmo com limite de resultados. A verificação é lexical. Uma
negação, um nome de coluna ou uma fórmula continuam a exigir leitura
do conteúdo. Os controlos incluem duas regressões já conhecidas. A
generalização a outros ficheiros e condições implícitas permanece aberta.

## Quando o parágrafo contém as palavras mas falta a resposta

Em [SQuAD 2.0](https://aclanthology.org/P18-2124/) há perguntas sem
resposta construídas para parecerem plausíveis. Cruzámos a [versão
inglesa](https://rajpurkar.github.io/SQuAD-explorer/) com uma
[tradução portuguesa](https://github.com/cjaniake/squad_v2.0_pt/tree/14c1f2107cf5d81af607f1207a5c45d21da4ecdd).
Cada par identifica o mesmo parágrafo e uma pergunta de cada tipo.
Em dois dos 1 204 parágrafos faltava uma resposta positiva com posição
exata nas duas versões. Os restantes produziram 4 808 pedidos reais
por stdio. A tradução partilha os rótulos do original.

Reservámos 218 pares por língua, em sete artigos, para a calibração.
Nos outros 28 artigos, cada coluna usa 984 perguntas de cada tipo.
Uma referência positiva exige que o excerto inclua a resposta na
posição anotada. O falso contacto conta perguntas impossíveis
aceites pelo critério de pesquisa. O MCP não gerou respostas.

| Critério | PT, referência positiva | PT, falso contacto | EN, referência positiva | EN, falso contacto |
| --- | ---: | ---: | ---: | ---: |
| Contacto lexical | 932 | 910 | 955 | 919 |
| Pelo menos metade dos termos | 750 | 701 | 814 | 749 |
| Pelo menos três quartos | 357 | 284 | 409 | 354 |
| Todos os termos | 136 | 74 | 173 | 115 |
| mMARCO com limiar conservador | 37 | 4 | 54 | 16 |

O [ensaio de contacto](results/answerability-v1.json) mediu uma mediana
de 5,51 ms por chamada lexical com um único parágrafo. A revisão externa
com o modelo já carregado demorou mais 40,14 ms de mediana. Em 52
comparações, ordem e valores coincidiram com a execução supervisionada.
O mMARCO melhorou o primeiro excerto nos casos com contacto lexical,
de 848 para 877 acertos PT e de 891 para 921 EN. Usar o seu valor bruto
para autorizar uma resposta falhou o [critério fixado](complex-plan.md#can-a-relevant-paragraph-support-an-answer)
de pelo menos 25% de referências positivas com no máximo 5% de falsos
contactos em cada língua. Manter a distinção entre relevância e suporte.

### Leitura extrativa opcional em avaliação externa

Em [4 808 novas chamadas](results/extractive-review-v1.json), verificámos
a mesma cobertura e os mesmos acertos por posição. O cliente aplicou o
[leitor XLM-RoBERTa quantizado](https://huggingface.co/onnx-community/xlm-roberta-base-squad2-distilled-ONNX/tree/484112fae76dde6ad01b640192d559cbc2d488e1)
apenas onde havia contacto. Foram avaliados 9 225 pares de pergunta e
excerto. O cliente pode apontar para uma sequência do excerto, com
até 30 tokens, ou abster-se. A seleção usa a diferença de pontuação
entre a melhor sequência e a opção vazia. O [modelo de origem](https://huggingface.co/deepset/xlm-roberta-base-squad2-distilled)
já foi avaliado em SQuAD 2.0. Este teste não demonstra generalização.

| Língua e critério | Aceites com resposta disponível | Sequência exata | Alguma sobreposição | Aceites sem resposta disponível |
| --- | ---: | ---: | ---: | ---: |
| PT, diferença positiva | 738 | 192 | 611 | 289 |
| PT, limiar conservador | 159 | 49 | 147 | 14 |
| EN, diferença positiva | 814 | 622 | 741 | 265 |
| EN, limiar conservador | 252 | 229 | 251 | 22 |

Cada grupo de teste contém 984 perguntas positivas e 984 negativas.
Com o limiar conservador, 147 citações PT partilhavam algum texto com
a referência, mas só 49 tinham os limites exatos. Uma interseção pode
omitir uma negação ou unidade. A mediana do leitor foi 52,68 ms e o
p95 foi 108,26 ms por pergunta revista no cliente com o modelo já
carregado. As medianas de inferência excluem o acesso ao MCP. Houve
concorrência no anfitrião e o tempo total inclui espera de admissão.
Nenhum método cumpriu os dois critérios nas duas línguas. Este leitor
fica fora do catálogo e do serviço.

## Procurar duas fontes numa coleção inteira

Usámos a [partição de validação de HotpotQA](https://huggingface.co/datasets/hotpotqa/hotpot_qa/tree/1908d6afbbead072334abe2965f91bd2709910ab/distractor)
de [Yang et al.](https://hotpotqa.github.io/). Cada pesquisa viu toda a
coleção do respetivo ensaio. Nenhuma recebeu os dez documentos associados
à pergunta. O êxito completo exige cobrir cada carácter das frases
anotadas através dos intervalos dos primeiros quatro excertos.
Recall e precisão medem os documentos. MRR e nDCG também dependem da
posição. O conjunto preliminar corresponde a 16 candidatos no máximo.

| [Piloto](results/hotpot-pilot-v1.json) · 1 975 títulos, 2 244 excertos e 475 referências | Completas em 200 | Recall@4 | Precisão@4 | MRR | nDCG@4 | p50 / p95 em ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Pesquisa textual PostgreSQL | 35 | 0,435 | 0,218 | 0,526 | 0,405 | 30 / 38 |
| E5 Small | 152 | 0,873 | 0,436 | 0,934 | 0,853 | 44 / 64 |
| Híbrida | 93 | 0,690 | 0,345 | 0,788 | 0,657 | 63 / 85 |
| Híbrida reordenada | 140 | 0,840 | 0,420 | 0,935 | 0,831 | 1 628 / 1 787 |
| Segunda pesquisa por referência literal no cliente | 170 | 0,918 | 0,459 | 0,865 | 0,850 | 54 / 87 |

Para a [replicação independente](results/hotpot-links-v1.json)
excluímos os títulos anteriores e perguntas repetidas. O cliente marcou
referências literais em 1 653 de 4 354 excertos de 3 914 títulos. Havia
957 frases de apoio. `knowledge_v1.follow_references` parte de dois
resultados, admite até quatro destinos e dois excertos por destino.
Mantém os filtros, o fornecedor e o orçamento de candidatos. A proveniência
inclui o texto da referência e a revisão do destino.

| Pesquisa | Completas em 400 | Frases cobertas | Recall@4 | MRR | nDCG@4 | p50 / p95 em ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| E5 Small | 313 | 849 | 0,885 | 0,931 | 0,865 | 68 / 90 |
| E5 com diversidade de documentos | 312 | 846 | 0,885 | 0,931 | 0,865 | 69 / 91 |
| Um salto | 346 | 875 | 0,925 | 0,856 | 0,853 | 75 / 119 |
| Um salto e diversidade | 345 | 872 | 0,923 | 0,856 | 0,854 | 78 / 120 |

O salto recuperou 40 casos adicionais e perdeu sete. Nas perguntas
que precisavam de uma fonte intermédia passou de 125 para 161 acertos
em 200. Nas comparações diretas caiu de 188 para 185. A classificação
prosseguiu sem conhecer o tipo da pergunta. A primeira posição perdeu
qualidade e a opção fica desligada por defeito. A existência de uma
referência literal não valida a relação semântica entre fontes.

## Cruzar registos, documentos, som e imagem

O [gerador](complex_sources.py) criou 11 fontes com 133 registos,
incluindo 114 códigos semelhantes, três folhas mensais, dois PDF,
um aviso em PNG, um vídeo de 24 s e cinco gravações. As duas bases
receberam quatro projeções separadas. A aplicação de ensaio formulou
20 casos individuais e seis comparações, cada um em PT e EN. Usou
[critérios de referência](../tests/fixtures/knowledge/transfers.csv)
e [regras do consumidor](transfer_rules.py). O MCP não conhece estas
regras. O cálculo exige preço, quantidade, manuseamento, suplemento,
crédito e confirmação da porta de embarque pelo painel e pela voz.

| [Resultados](results/cross-source-v1.json) | Todas as fontes em 52 | Autorizações corretas em 24 | Decisões exatas em 52 | p50 / p95 em ms |
| --- | ---: | ---: | ---: | ---: |
| Lexical | 0 | 0 | 14 | 32 / 46 |
| Densa | 1 | 0 | 14 | 40 / 52 |
| Híbrida | 0 | 0 | 14 | 43 / 59 |
| Híbrida reordenada | 0 | 0 | 14 | 1 455 / 1 819 |
| Híbrida com ranking visual | 0 | 0 | 14 | 54 / 74 |
| Código exato e pesquisas orientadas pelos campos | 40 | 24 | 42 | 81 / 177 |
| Mesmo percurso com NLI | 40 | 24 | 42 | 1 123 / 1 355 |

Nenhum dos 28 pedidos que exigiam recusa foi autorizado. A recuperação
orientada usou 252 chamadas para 52 perguntas. Com 50 perguntas com
referências, o Recall@16 foi 0,974, a precisão 0,480, o MRR 1,000 e o
nDCG 0,983. Os 48 preços e 48 valores de porta disponíveis coincidiram.
As 14 situações incompletas foram reconhecidas. Apenas quatro de 14
conflitos foram classificados como tal. A transcrição alterou dois nomes
de cidades e dez decisões passaram de conflito a informação insuficiente.
O NLI reviu 48 acordos e não recuperou esses dez conflitos.

* **Fala.** A [experiência de vocabulário](results/speech-terms-v1.json)
  incluiu 72 gravações sintetizadas, as cinco originais do ensaio e
  quatro excertos públicos. A réplica externa coincidiu com a descodificação
  fixa em 81/81. Uma lista de nomes melhorou alguns resultados em inglês,
  mas introduziu seis nomes indevidos, cinco em português e um num excerto
  AMI. A opção foi rejeitada. O WER pode ultrapassar 100% por inserções.
* **Valores.** Na [comparação de campos citados](results/quantity-evidence-v1.json)
  o OCR reproduziu 53 de 56 campos presentes. As 64 decisões com unidades
  e separadores declarados incluíram 32 igualdades, 16 diferenças e 16
  abstenções corretas. O NLI textual acertou 26 e fez 12 confirmações
  indevidas. A mediana por conjunto de quatro verificações foi 2,9 ms
  para a comparação decimal e 1 049 ms para o NLI. Cabe ao consumidor
  garantir sujeito, período e unidade. A prova não inclui conversão de
  unidades nem interpretação de valores implícitos.

## Tabelas e narrativa em relatórios reais

Usámos a edição de [TAT-QA](https://github.com/NExTplusplus/TAT-QA/tree/870accc41953dcde885aabeb963d94aabdc0fbc3)
de [Zhu et al.](https://aclanthology.org/2021.acl-long.254/). Cada pergunta
recebeu o filtro do relatório original. Os três grupos somam 5 006
perguntas e 26 698 pesquisas. As distribuições e os critérios diferem.
O teste de recuperação não pontua a resposta aritmética.

* A [partição de desenvolvimento](results/tatqa-dev-v1.json) tem 1 668
  perguntas e 278 relatórios sem mapeamento de células. O critério mais
  fraco de tocar em todas as partes pedidas foi satisfeito em 1 617
  perguntas pela pesquisa densa sobre texto contínuo. Com linhas e
  parágrafos isolados houve 1 339 acertos.
* A [primeira amostra com mapeamentos](results/tatqa-mapped-v1.json)
  contém 1 669 perguntas, 2 285 intervalos de células e 558 intervalos
  de parágrafos. O critério exige cada intervalo completo, incluindo
  valores partidos entre excertos. Com texto contínuo e limite de
  520 caracteres, a pesquisa densa cobriu tudo em 1 618 casos, a lexical
  em 1 565 e a híbrida em 1 603. A pesquisa densa com linhas isoladas
  chegou a 1 003. O cliente verificou o canal de cada resultado híbrido.
  Um resultado só lexical pode não transportar metadados de embedding.
* A [nova amostra](results/tatqa-context-v1.json) também vem do ficheiro
  de treino, sem treino ou ajuste de pesos. Excluiu tabelas, perguntas
  e parágrafos longos repetidos entre os grupos segundo o protocolo.
  Inclui 2 218 intervalos de células e 597 de parágrafos, além de 491
  referências sem coordenadas exatas. A coluna de 900 caracteres soma
  apenas o prefixo de excertos inteiros que cabe nesse orçamento, sem
  cortar texto e cobrando sobreposições.

| Estratégia densa · nova amostra | Completas@4 em 1 669 | Até 900 caracteres | Tabela e texto até 900 em 484 | nDCG@4 |
| --- | ---: | ---: | ---: | ---: |
| Texto contínuo de 520 | 1 610 | 1 285 | 276 | 0,891 |
| Texto contínuo de 440 | 1 593 | 1 379 | 337 | 0,871 |
| Tabela e narrativa separadas, 440 | 1 555 | 1 317 | 282 | 0,869 |
| Separadas com prioridade a grupos distintos | 1 583 | 1 406 | 356 | 0,878 |

Face a 440 contínuo, a última opção ganhou 126 casos e perdeu 99 com
orçamento limitado. Nas perguntas só de texto passou de 383 para 369 em
422. O ganho justifica testar a opção em consultas mistas com pouco espaço.
Para a cobertura sem esse limite, 520 contínuo foi melhor.

## Recursos e reprodução

Os JSON ligados acima conservam contagens, p50, p95, RAM e amostras da
memória da placa quando disponíveis. A série de 40 chamadas com ficheiros
durou 541,6 s e atingiu 1 344 012 KiB de RSS agregado. A de 96 chamadas
durou 376,7 s e atingiu 1 343 700 KiB. No primeiro ensaio de relatórios
com mapeamentos a preparação atingiu 1 532 352 KiB e a fase de pesquisa
331 208 KiB. O processo PostgreSQL é externo a essa árvore. A amostragem
da placa é global. Todos os motores desta série correram em CPU.

Seguir o [guia de reprodução](reproduce-intelligence.md) com fontes
verificadas e bases descartáveis. Os resultados ligados a esta página
incluem êxitos e regressões. Ficam por qualificar tabelas com outra
estrutura, condições implícitas de transferência, nomes em fala natural
e identificação de perguntas que precisem de seguir referências.
