# Inteligência documental e multimodal · validação pública

23 de dezembro de 2026 · [resultados agregados](results/generic-multimodal-v2.json)
· [perguntas complexas](complex-report.md) · [reprodução](reproduce-intelligence.md)

O ponto de partida é a recuperação com uma representação adequada à
fonte. Na avaliação em PT e EN, o E5 Small recuperou o documento certo
em 74 de 78 pedidos. A melhor combinação chegou a 77 com maior custo.
A pesquisa visual em português dependeu muito do vocabulário. Na
verificação textual com SciFact, só três de 35 referências que o NLI
assinalou como contraditórias corresponderam às anotações. **Manter as
capacidades experimentais e apresentar os excertos para revisão.**

## Fontes, execução e PostgreSQL

O ensaio usou o protocolo MCP por stdio, modelos locais em CPU e clientes
separados para aquisição, preparação e avaliação. A inferência pode
decorrer sem rede. Os pedidos de pesquisa ao PostgreSQL usam o adaptador
opcional e um leitor autorizado. A preparação de tabelas ocorre fora
do MCP. O núcleo desconhece a configuração de cada base. Não existe
dependência do arquivo privado, de integrações pessoais ou de geração
de respostas.

| Projeção pública | Registos | Dimensão |
| --- | ---: | ---: |
| Pirá, excertos de dois métodos de segmentação | 1 729 | 384 |
| SciFact, frases | 936 | 384 |
| COCO, fotografias, cópias e consultas | 120 | 512 |
| ESC-10, exemplos acústicos | 60 | 58 |

No ambiente de referência existente e no descartável, as quatro
projeções coincidiram com os valores esperados. Foram conferidos
2 845 registos, os campos de origem, intervalos, anotações e
1 088 280 coordenadas em precisão float32. Os cinco controlos de
incompatibilidade foram recusados. Testámos filtros temporais antes do
limite, abstenção em âmbito vazio e fusão entre rankings independentes.

A comparação entre ambientes eliminou tempos e consumo. Coincidiram 696
resultados por pergunta e método em Pirá, 128 avaliações de afirmações,
384 controlos de recuperação e os agregados de 312 pesquisas visuais e
80 acústicas. A duração foi 505,1 s no descartável e 588,2 s no servidor
existente. Os picos de RSS das árvores dos clientes e dos processos MCP
foram 1 430 320 e 1 420 548 KiB. Os processos PostgreSQL são externos à
medição. O teste valida as projeções públicas. A qualidade das coleções
preexistentes pertence a uma avaliação separada.

## Leitura e representação de documentos

* Um cliente local comparou originais por hash e texto de referência
  fornecido pelo operador, sem integrar a aplicação de arquivo. As
  medições privadas ficam fora do repositório. Acordo entre dois sistemas
  de extração não equivale a uma transcrição humana de referência.
* Na [primeira prova](document-knowledge-pilot.md) o Docling colocou
  3 de 9 células nas posições esperadas. A
  [prova pública anterior](public-qualification-report.md) também
  encontrou limitações de estrutura. A grelha opcional baseada em
  coordenadas de texto nativo recuperou 9/9 na primeira tabela e
  25/25 na tabela regular do W3C, contra 19/25 do Docling nessa tabela.
  Seis grelhas adicionais forneceram 156/156 células. Das 17 entradas
  houve oito reconstruções e nove abstenções. Foram recusados seis
  casos com linhas irregulares e três com alinhamento, tamanho ou
  número de colunas insuficientemente determinados. A mediana foi
  74 ms e o p95 foi 122 ms. O modo exige texto nativo em linhas
  regulares. Não resolve tabelas digitalizadas ou estruturas arbitrárias.
* Nas folhas de cálculo, `read_sheet` mantém coordenadas, visibilidade e
  a expressão literal das fórmulas, com continuação explícita. A
  [campanha com várias fontes](complex-report.md) mede seleção de linhas
  e meses. A leitura de fórmulas não calcula os seus valores.

### CSV e pesquisa PT/EN

A edição de [Pirá da C4AI](https://github.com/C4AI/Pira/tree/4666d88f1ecec8c3662de3ffaa0d313d924529c2/Data)
forneceu os CSV de teste e validação. O operador escolheu colunas e
filtros. A leitura dos 101 registos selecionados passou pelo próprio MCP,
em seis chamadas `analyze` com `rows`. O cliente conservou os intervalos
de linhas físicas. `chunk_v1`, `embed_chunks_v1` e `analyze` com `embed`
produziram os excertos e os vetores das perguntas. As duas projeções
de origem, com leitura externa e depois interna, coincidiram nos 1 729
excertos vetorizados e nas 92 variantes de pergunta. Usámos 71 conteúdos
em duas línguas, 39 pares de perguntas com referência utilizável e
um subconjunto de 36 pares com paráfrases. A avaliação usa o documento
de origem no top 4 e uma lista preliminar de 16. Os textos em português
incluem traduções.

| Estratégia | Acertos PT | Acertos EN | MRR PT / EN | p50 PT / EN em ms |
| --- | ---: | ---: | ---: | ---: |
| Pesquisa lexical | 28 | 31 | 0,596 / 0,705 | 91 / 92 |
| Densa com cortes fixos | 36 | 36 | 0,795 / 0,829 | 95 / 93 |
| Densa recursiva | 37 | 37 | 0,846 / 0,865 | 96 / 97 |
| Densa noutra língua | 35 | 38 | 0,737 / 0,857 | 95 / 100 |
| Densa com prioridade a documentos distintos | 37 | 39 | 0,850 / 0,889 | 102 / 104 |
| Híbrida | 36 | 36 | 0,801 / 0,850 | 107 / 110 |
| Híbrida com reordenação | 38 | 39 | 0,906 / 0,962 | 1 539 / 1 523 |

A reordenação ganhou cinco casos, sem perdas nessa amostra, ao custo de
mais 1 416 ms na mediana das diferenças emparelhadas. Um cliente que só
reordenou quando os primeiros documentos das duas listas discordaram
fez 42 reordenações em 78. Recuperou os mesmos 77 documentos e poupou
48,76 s no total, embora a chamada adicional aumentasse a mediana. A
fusão com uma segunda formulação empatou a 69/72 com a pesquisa densa,
com um ganho e uma perda. Não inferir daqui uma melhoria universal.

O [ensaio de segmentação semântica](results/pira-segmentation-v1.json)
usou o mesmo E5 em 1 803 unidades para definir fronteiras. Gerou 1 017
excertos, com 29 cargas para as unidades e 16 para os excertos. A
preparação levou cerca de 110 s. A divisão recursiva havia consumido
cerca de 68 s com 15 cargas para 936 excertos. A pesquisa semântica e
a sua variante de diversidade por MMR acertaram 75/78, a seleção por
documentos distintos chegou a 76/78 e empatou com a divisão recursiva
com a mesma regra. Não há vantagem demonstrada em mudar o método base.

## Evidências e afirmações

Usámos a [tarefa SciFact](https://aclanthology.org/2020.emnlp-main.609/)
com 96 afirmações que apontam para uma frase anotada, das quais 67 têm
suporte e 29 são contraditórias. Os 32 controlos sem anotação foram
incluídos nas decisões. Uma afirmação sem anotação pode ter apoio fora
do universo de avaliação.

| Pesquisa | Frases anotadas no top 4 em 96 | Precisão@4 | MRR | nDCG@4 | p50 / p95 em ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Lexical | 57 | 0,148 | 0,457 | 0,492 | 91 / 113 |
| Densa | 78 | 0,203 | 0,646 | 0,688 | 96 / 139 |
| Híbrida | 75 | 0,195 | 0,579 | 0,630 | 100 / 129 |
| Híbrida, reordenação e NLI | 80 | 0,208 | 0,723 | 0,751 | 2 483 / 3 157 |

A última linha inclui o custo do NLI. A posição é determinada antes
desse passo. O NLI fez corresponder às anotações 10 de 14 citações
consideradas de suporte e 3 de 35 consideradas contraditórias. Ao
nível das afirmações, acertou em 11/67 decisões de suporte e 5/29 de
contradição. Absteve-se em 26/32 controlos sem informação. Os 192
controlos de revisão, citação ou ausência na lista foram recusados.

O [reconto por posição](results/scifact-scope-v1.json) restringiu a
verificação aos dois primeiros resultados. Manteve 74/96 frases
anotadas, 10/10 citações de suporte e 3/18 contraditórias. Mesmo
limitando o ensaio à única frase de referência, quando recuperada,
apenas 13 de 80 pares tiveram uma decisão conclusiva. O custo de reduzir
falsas contradições inclui mais abstenções e perda de cobertura.

O [teste português](results/inferbr-claims-v1.json) usou 1 705 pares do
[InferBR](https://huggingface.co/datasets/hapaxlegomenon/InferBR/tree/304b2ca358c4f315a908b69d3d0c607ee101176d).
A [criação automática do conjunto](https://aclanthology.org/2024.lrec-main.793/)
limita a transferência. A classe de maior pontuação acertou 1 247 vezes.
A regra de evidência v1 absteve-se 681 vezes. Das 524 decisões de
suporte, 438 coincidiram com as etiquetas. Das 500 contradições,
365 coincidiram. A repetição com citação explícita coincidiu nas 64
decisões verificadas. Estas pontuações não constituem probabilidades de
verdade. Para valores com unidades e referências precisas, consultar a
[comparação determinística](complex-report.md#cruzar-registos-documentos-som-e-imagem).

## Pesquisa visual e cópias

Analisámos dois grupos de 48 imagens do [COCO 2017](https://cocodataset.org/#download),
com seis classes por grupo, oito exemplos por classe e vocabulários
distintos. Os ficheiros originais ficam com os respetivos créditos no
corpus local. A tarefa imagem → texto usa descrições de uma lista
fechada. O detector beneficia de uma correspondência bilingue fornecida
pelo cliente entre essas descrições e classes COCO.

| Primeira descrição correta em 48 | PT inicial | PT novo | EN inicial | EN novo |
| --- | ---: | ---: | ---: | ---: |
| CLIP local | 30 | 9 | 44 | 43 |
| SigLIP2 int8 externo | 34 | 36 | 42 | 44 |
| Detector com vocabulário fechado | 46 | 43 | 46 | 43 |
| CLIP e detector, fusão de posições | 47 | 45 | 47 | 46 |

Na consulta texto → imagem em português o Recall@8 de CLIP foi 0,458
e 0,229. A fusão atingiu 1,000 e 0,896. A identificação de uma descrição
não garante localização rigorosa. Na correspondência espacial com IoU
mínima de 0,5, houve 53 acertos em 62 previsões e 62 objetos de referência
no primeiro conjunto. No segundo houve 80 acertos em 180 previsões e
107 objetos de referência.

O único candidato adicional foi a
[exportação ONNX de SigLIP2](https://huggingface.co/onnx-community/siglip2-base-patch16-224-ONNX/tree/dedd1e35000301332db9d8d769b3c0f9d5af72ad),
com 412 402 716 bytes, estudada fora do catálogo ativo após a quebra
em português. A árvore do cliente chegou a 651 728 KiB no segundo grupo.
A sessão externa reutilizou o modelo. Os tempos não são comparáveis
a uma carga isolada por pedido. O resultado motiva testar outros conceitos,
frases longas e objetos fora da lista antes de considerar um adaptador.

O descritor `image_signature` encontrou o original em primeiro lugar
em 96/96 cópias reduzidas e recomprimidas. CLIP e a fusão acertaram
95/96. As distribuições de semelhança das cópias e das restantes imagens
sobrepõem-se em alguns testes. Não foi definido limiar para decidir que
duas imagens são a mesma, nem para as eliminar.

## Localização audiovisual

O [ensaio temporal](results/timed-evidence-v1.json) voltou a observar
três vídeos públicos de 30, 62 e 27 s. O alinhamento usa os tempos reais
e a revisão da fonte. Em quatro configurações, os 196 fotogramas
observados ligaram-se ao segundo correto de áudio. Uma revisão diferente
não produziu ligação. Dois segundos sem sinal utilizável no fim da
segunda gravação passaram a lacunas explícitas. A alternativa estrita
continua a recusar o lote incompleto. Não foi usada transcrição nesta prova.

| Seleção | Fotogramas detalhados | Indicações OCR em 14 | Acertos temporais OCR e E5 / CLIP / fusão em 28 | Segundos de análise por minuto |
| --- | ---: | ---: | ---: | ---: |
| Uniforme | 72 | 10 | 20 / 19 / 18 | 12,84 |
| Por cena | 28 | 6 | 14 / 12 / 15 | 6,03 |
| Adaptativa | 48 | 8 | 16 / 16 / 15 | 13,20 |
| Adaptativa com deduplicação | 48 | 8 | 16 / 16 / 15 | 8,24 |

Todas as configurações descodificaram 2 855 imagens e inspecionaram
476 amostras leves. A deteção sensível encontrou 25 de 30 cortes, com
25 deteções. A redução de trabalho ocorreu nas operações detalhadas.
A deduplicação não eliminou imagens nesta amostra. Os tempos de análise
excluem a indexação de OCR e a pesquisa. Houve outra carga no anfitrião.
A diferença de tempo entre as duas linhas adaptativas não demonstra
aceleração. A consulta única de vídeo usa amostragem uniforme para
favorecer a cobertura nesta opção experimental.

## Semelhança acústica

Os [ficheiros ESC-10](https://github.com/karolpiczak/ESC-50/tree/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6)
permitiram testar intervalos conhecidos. A textura de 58 dimensões
preservou itens, ordem e vetores ao passar de 140 chamadas para sete
lotes. O tempo de observação passou de 35,08 s para 7,32 s. O
[primeiro estudo do codificador](results/acoustic-encoder-v1.json)
manteve os mesmos 60 exemplos e 40 consultas por condição. A média dos
estados do codificador de fala recuperou primeiro uma gravação da classe
certa em 31 casos alinhados e 26 deslocados. A textura conseguiu 22 e 17.

A [replicação](results/acoustic-disjoint-v1.json) excluiu todas as
gravações originais do piloto. Em cinco grupos equilibrados cada uma das
50 consultas pesquisa 40 exemplos de outros grupos. Para simular um
desvio removeu-se o primeiro segundo e acrescentou-se um segundo de
silêncio. O [percurso efetivo por MCP e pgvector](results/acoustic-service-v1.json)
repetiu o teste. Os 200 vetores produzidos no serviço coincidiram com
a referência externa. Nas duas tabelas isoladas, as 28 500 coordenadas
dos 100 vetores de índice coincidiram. As 300 consultas preservaram a
ordem dos primeiros três resultados comparativamente à coleção em memória.
Cinco pedidos incompatíveis foram recusados.

| Processamento | Primeira classe correta, alinhada / deslocada | nDCG@3, alinhado / deslocado | Mediana de pesquisa alinhada |
| --- | ---: | ---: | ---: |
| Textura | 30 / 29 | 0,567 / 0,519 | 15,8 ms |
| Média do codificador | 37 / 34 | 0,648 / 0,552 | 16,6 ms |
| Fusão independente | 37 / 36 | 0,660 / 0,636 | 28,3 ms |

Gerar cada vetor isoladamente levou 117/162 ms de p50/p95 para textura
e 396/461 ms para o codificador. A nova opção exige cinco segundos
completos e mantém uma identidade própria. A estimativa de evento por
proximidade não identifica um interveniente nem confirma o significado
do som. [Decisão de arquitetura](../docs/adr/0008-acoustic-projections.md).

## Entidades e pesquisa entre línguas

Usámos os testes paralelos [português](https://github.com/UniversalNER/UNER_Portuguese-PUD/tree/cda2cf86b68d45e896aab97ceca5e91d43a86db7)
e [inglês](https://github.com/UniversalNER/UNER_English-PUD/tree/07ea0553144e3fcf3d6633efe2a075b725a0d262)
do [UniversalNER](https://aclanthology.org/2024.naacl-long.243/).
Cada um contém 1 000 frases. Fixámos o texto publicado, os intervalos de
caracteres e três classes, pessoa, organização e localização. Os
[resultados da extração](results/uner-entities-v1.json) exigem limites e
classe exatos. O GLiNER acertou 920 de 1 099 anotações PT e 821 de 1 075 EN.

| Língua e instrução | Precisão | Recall | F1 |
| --- | ---: | ---: | ---: |
| PT, classes em inglês | 0,543 | 0,837 | 0,659 |
| PT, classes traduzidas | 0,544 | 0,813 | 0,652 |
| PT, interseção dos dois pedidos | 0,562 | 0,803 | 0,661 |
| PT, união dos pedidos | 0,527 | 0,847 | 0,650 |
| EN, classes em inglês | 0,453 | 0,764 | 0,569 |

Em 240 de 408 frases PT e 289 de 415 frases EN sem entidades anotadas
o modelo indicou pelo menos uma. Tratar estas menções como sugestões.
Foram confirmadas as coordenadas e a proveniência de 117 menções em 64
frases devolvidas por `knowledge_v1`. O estudo completo de extração em
CPU demorou 658 s com 2 983 096 KiB de RSS de pico.

Na [pesquisa de frases equivalentes](results/uner-retrieval-v1.json) cada
consulta procurou a outra versão entre 1 000 candidatas. Preparámos
4 000 linhas em duas tabelas pgvector descartáveis. Ambos os espaços têm
384 dimensões. O prefixo de E5 depende do papel da entrada e a codificação
MiniLM é simétrica. Cada vetor manteve o seu identificador e revisão.
O MCP recusou os três controlos incompatíveis e o cliente reproduziu
as 2 000 fusões a partir das listas independentes de 16 posições.

| Método | PT → EN, 1.º / top 4 | EN → PT, 1.º / top 4 | Mediana PT → EN | p95 PT → EN |
| --- | ---: | ---: | ---: | ---: |
| Texto integral lexical | 332 / 445 | 279 / 444 | 17,5 ms | 24,2 ms |
| E5 | 952 / 980 | 998 / 1 000 | 30,0 ms | 42,5 ms |
| MiniLM | 999 / 999 | 998 / 999 | 29,9 ms | 42,8 ms |
| Fusão de E5 e MiniLM | 984 / 1 000 | 998 / 1 000 | 54,6 ms | 76,4 ms |
| E5 com voto por menções | 950 / 981 | 995 / 999 | 30,0 ms | 42,5 ms |

As 8 000 consultas por stdio demoraram 275,3 s. A preparação dos vetores
de passagem e pergunta demorou 100,4 s para E5 e 98,1 s para MiniLM.
O voto reutilizou as previsões anteriores e não exigiu pesquisa adicional.
Perdeu sete primeiros lugares e ganhou cinco em PT → EN. Não justifica
carregar o extrator para este objetivo. A fusão melhorou a cobertura
a quatro posições com quase o dobro da latência. As traduções de frases
curtas têm correspondência direta e podem ocorrer nos dados de treino.
O resultado não estabelece superioridade em perguntas sobre documentos
longos, nem justifica trocar o modelo predefinido.

## Carga concorrente e limites

Na [prova com dois clientes](results/evidence-concurrency-v1.json), os
64 vetores E5 mantiveram-se idênticos com agrupamentos de 1, 4, 16 e
64. As cargas diminuíram de 64 para 16, 4 e 1. Os tempos totais foram
69,36, 21,23, 5,58 e 2,32 s. O serviço liberta o trabalhador após cada
pedido. Não se justifica manter os pesos residentes para este padrão.

Os 24 pedidos em série terminaram. Com dois clientes simultâneos e
admissão imediata, 12 terminaram e 12 receberam `busy`. Com fila limitada
a 10 s, todos terminaram. A mediana de `knowledge_v1` subiu de 2,17 s
para 3,32 s e o p95 de 2,51 para 4,17 s. A estabilidade da decisão
observada mede repetibilidade e inclui um conflito incorreto. Estes
dados não qualificam a sua exatidão.

A memória é RSS agregado de processos, amostrado a cada 250 ms pelo
cliente, ou pico indicado pelo supervisor quando identificado. O agregado
pode contar páginas partilhadas mais de uma vez. A leitura de VRAM é da
placa inteira, tipicamente 2 MiB antes e durante, ou indisponível. Um
valor ausente não foi convertido em zero. Não se comparou aceleração
GPU nem se alteraram as políticas de admissão por defeito.
