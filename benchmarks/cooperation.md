# Cooperação entre especialistas · 0.5.1

Medições locais de 18 de dezembro de 2026, com as [regras v1](v1/protocolo.md). Os resultados identificam vantagens e limites de cada método. Nenhuma destas equipas foi promovida a fornecedor qualificado. O transporte usa stdio, com modelos locais e sem geração. As simulações diretas do núcleo aparecem separadas das chamadas ao servidor. Cada relatório inclui a identificação da execução correspondente. Os ensaios decorreram em revisões sucessivas da árvore de trabalho.

## Q01 · Antecipar sobrecarga em Portugal

Fonte de Artur Trindade, [ElectricityLoadDiagrams20112014, UCI, 2015](https://doi.org/10.24432/C58C86), CC BY 4.0. O [inventário](uci-files.json) atribuiu 74 clientes ao desenvolvimento e 296 à avaliação antes de medir resultados. Destes, 3 e 18, respetivamente, não tiveram consumo positivo em 2013. Ficaram sem capacidade simulada. Cada cliente elegível forneceu 1 460 origens de seis horas em 2014. Usámos o ano da marca temporal do ficheiro, incluindo a meia-noite de 1 de janeiro e excluindo a marca de 2015. Preservámos os zeros e a convenção original de 96 medições diárias, incluindo os dias de mudança de hora.

O objetivo principal é detetar se o maior valor das 24 medições seguintes ultrapassa o percentil 95 do próprio cliente em 2013. É uma simulação de capacidade, sem contratos reais. A escolha da combinação para picos baseou-se no desenvolvimento. O histórico de cada pedido só contém as 672 medições anteriores.

| Previsor | F1 | Erro médio do pico (kW) | Falsos alertas | Omissões |
|---|---:|---:|---:|---:|
| Último valor | 0,423 | 217,65 | 1 308 | 49 294 |
| Véspera à mesma hora | 0,703 | 73,27 | 20 142 | 20 136 |
| Véspera corrigida pela mudança de nível | 0,728 | 68,78 | 20 726 | 17 165 |
| Dias análogos ponderados pela distância recente | 0,733 | 61,55 | 9 968 | 22 817 |
| Quatro especialistas com seleção pelo erro médio, `phase` | 0,694 | 69,50 | 10 112 | 26 388 |
| Correção de nível e dias análogos, `phase_peak` | **0,743** | **59,83** | 10 849 | 21 362 |

A combinação para picos recuperou 1 455 excessos face aos dias análogos e acrescentou 881 falsos alertas. O ganho de F1 teve intervalo empírico de 95% de +0,0059 a +0,0136 em 2 000 reamostragens emparelhadas por cliente. A melhoria do erro do pico face aos análogos é incerta. No erro médio de todas as medições, os análogos isolados ganharam por 54,81 contra 55,65 kW. A banda da equipa cobriu 81,7% das medições. Não a usar como garantia de 90%.

O [relatório quantitativo](results/quantitative.json) cobre as 405 880 origens de avaliação e 103 660 de desenvolvimento com a mesma função vetorizada do motor. A passagem por MCP verificou a primeira origem de cada cliente elegível, em três modos, num total de 1 047 pedidos que também incluíram estatística, valores atípicos e capacidade. Conferimos a previsão dos modos novos com o cálculo em lote e os passos de excesso com as previsões. O modo habitual `rolling` venceu nessa amostra da meia-noite de Ano Novo (F1 de 0,783 contra 0,609 de `phase_peak` em avaliação). Não se mediu `rolling` nas outras origens. O modo habitual continua ativo por omissão.

## Q02 · Alertas causais

O [inventário NAB](nab-files.json) reúne 24 séries de [realKnownCause e realAWSCloudwatch](https://github.com/numenta/NAB/tree/ea702d75cc2258d9d7dd35ca8e5e2539d71f3140/data). A série EC2 de desenvolvimento teve três acertos e nenhum falso alarme com `latest`. As 23 restantes ficaram reservadas para avaliação. São 130 389 chamadas reais ao MCP no conjunto, após 288 observações de aquecimento por série. A referência Tukey foi recalculada com o algoritmo original. Cada alternativa aplicou a mesma pausa de 11 observações. As datas foram ordenadas de forma estável para corrigir uma inversão de relógio na temperatura industrial. A taxa diária inclui o intervalo nominal final de cada série. As anotações só entram depois de gravar os alertas.

| Método | Incidentes em 45 | Falsos alarmes | Falsos/dia | F1 local |
|---|---:|---:|---:|---:|
| Tukey retrospetivo aplicado à janela corrente | 39 | 3 295 | 3,60 | 0,023 |
| Referência de mediana e MAD | 40 | 3 760 | 4,11 | 0,021 |
| Pico isolado | 29 | 351 | 0,38 | 0,136 |
| Desvio persistente | 18 | 151 | 0,16 | 0,168 |
| Um dos dois sinais, `latest` | 30 | 396 | 0,43 | 0,127 |

O modo novo reduziu em 88% os falsos alarmes face a Tukey e perdeu nove deteções. O atraso mediano entre o início da janela e o primeiro acerto passou de 2 h 35 min para 8 h 20 min entre eventos detetados. As populações de acertos diferem. Nenhum destes métodos serve por si só para acionar uma intervenção crítica. O resultado depende da tolerância a omissões e falsos alarmes. Os sinais partilham a referência histórica. O [relatório por série](results/q02-online.json) e os intervalos no relatório quantitativo mostram por que não se deve promover a combinação só com base no desenvolvimento.

## Q07 · Otimização e prova independente

O [KPLIB de likr](https://github.com/likr/kplib/tree/c5bea0df8169749caaba5ce7dfcf21437aa1ca5c), CC BY 4.0, contém instâncias geradas. Das 20 800, excluímos 15 600 com mais de 100 artigos e 400 que excediam os limites numéricos. O CP-SAT propôs a seleção. Um programa dinâmico separado verificou os índices, a capacidade e o valor ótimo sem confiar no estado devolvido pelo solucionador.

Os 4 800 ótimos elegíveis foram confirmados, incluindo 3 474 acima do antigo limite de trabalho do verificador. A referência gulosa por valor/peso igualou 1 044 ótimos. O ensaio completo chamou diretamente o solucionador e verificador do projeto. Uma instância por grupo passou adicionalmente pelo MCP com risco crítico, 48 em 48 verificadas. O [relatório por grupo](results/q07-selection.json) separa a latência do núcleo e os pedidos reais.

O verificador usa dois vetores de 32 bits no percurso grande. O limite de 100 valores até um milhão dá uma soma máxima de 100 milhões. Os dois vetores juntos usam até 8 000 008 bytes, além do interpretador e da biblioteca. O orçamento, cancelamento e prazo continuam ativos.

## Verificar afirmações com fontes em conflito

Há três papéis distintos. Em documentos com mais de 16 passagens, E5 reduz a lista de candidatos. O mMARCO reordena os candidatos com a consulta. O MiniLM de inferência textual compara cada passagem selecionada com a afirmação. Um único carregamento serve até três passagens e até três verificações entre pares. Uma passagem sem palavras relevantes em comum com a afirmação pode impedir uma decisão quando a sua pontuação de reordenação fica até dois pontos abaixo da melhor com correspondência lexical. Nunca pode sustentar sozinha uma resposta.

O verificador recusa decidir perante oposição entre vereditos, contradição direta entre fontes ou estados opostos detetados por uma regra bilingue limitada. Por exemplo, a regra pode travar descrições de uma entidade como ativa e inativa. Exige contexto lexical partilhado, números coincidentes e ausência de negação explícita. Não decide a relação correta nem distingue todos os sujeitos, idiomas ou instantes. Uma revisão não é independente só por consultar outra passagem com o mesmo modelo.

Nos primeiros 12 controlos bilingues, o modelo confundiu um texto sobre um sensor com uma refutação sobre consumo elétrico. O filtro lexical levou o resultado de [8/12](results/contrast-before.json) para [12/12](results/contrast.json). Num [segundo lote](results/contrast-transfer.json), o primeiro resultado foi 7/12. Proximidade na pesquisa e confronto entre passagens recuperaram dois conflitos, chegando a [9/12](results/contrast-pairs.json). A mesma rede chegou a considerar que uma loja aberta e fechada no mesmo dia confirmava a mesma afirmação. Esse erro motivou a regra de veto. Estes lotes passaram a ser casos de regressão. Não demonstram generalização para SciFact, arquivos financeiros ou perguntas sem resposta.

A última [repetição do segundo lote](results/contrast-transfer-release.json) acertou 10/12. As duas falhas foram abstenções sobre paráfrases com pouca sobreposição lexical. O [primeiro lote repetido](results/contrast-review-release.json) permite verificar se a correção prejudicou as decisões anteriores. O próximo teste independente precisa de anotações novas e deve manter as perguntas de avaliação fora da afinação.

## Verificação da entrega

O pacote 0.5.1 instalado no ambiente do projeto corresponde aos 32 ficheiros de código e configuração do módulo. O wheel local tem SHA-256 `8adfc21fdf5e2d747c2402cac110b13aace9164dd7109c63df3b0bd751e6bd2b`. A versão 0.5.0 continua disponível para reversão. Não se alteraram pesos nem serviços globais.

Passaram 75 testes da aplicação com o perfil local completo, oito testes do programa de avaliação e os [quatro cenários locais de protocolo](results/stdio-051.json). Na [auditoria diária](results/daily-051.json) passaram 430 verificações. Houve 340 respostas completas, 60 parciais e 30 pedidos de esclarecimento previstos pelo avaliador, sem geração nem carregamentos de modelos. Esta auditoria utiliza material do projeto já estudado e não substitui os desafios externos.

## Reprodução local

Os dados e os registos extensos ficam em `artifacts/benchmarks/v1/`, sob gestão do projeto. Manter os arquivos e manifestos enquanto as provas forem reproduzidas. Os ficheiros públicos referidos acima são os únicos materiais necessários para os ensaios quantitativos. A preparação do ambiente é separada da inferência. Os comandos abaixo assumem o ambiente instalado e os dados disponíveis.

- Q01 usa o arquivo [UCI original](https://archive.ics.uci.edu/static/public/321/electricityloaddiagrams20112014.zip) em `Q01/uci.zip`. A preparação lê uma única entrada pelo nome, confirma a grelha temporal e gera as duas matrizes locais. Conferir os hashes em [uci-files.json](uci-files.json).
- Q02 usa a revisão e licença de [q02.json](v1/q02.json) e os caminhos de [nab-files.json](nab-files.json) sob `Q02/`. A série de desenvolvimento tem o nome local `latency.csv`. O arquivo integral ficou incompleto aos 30 MB e não é utilizado. Os 23 CSV de avaliação foram adquiridos separadamente e validados contra os objetos Git.
- Q07 usa a árvore Git recursiva em `Q07/tree.json` e apenas os diretórios de 50 e 100 artigos em `Q07/kplib/`. O avaliador valida cada objeto e calcula a identificação do inventário. A revisão está no [relatório](results/q07-selection.json).
- As tarefas em paralelo usam processos e servidores com diretórios temporários próprios, sem pesos. Os ensaios de texto usam o perfil local completo. Os tempos variam com a concorrência. A avaliação textual é sintética. Os marcadores e as citações das fontes no caderno permanecem inalterados.

Na raiz do projeto, com os dados já preparados, executar os comandos pela ordem indicada. As saídas extensas são locais. Escolher uma nova pasta de execução para preservar medições anteriores antes de repetir as redireções de Q01.

```bash
.venv/bin/python benchmarks/check.py --stdio
.venv/bin/python -m unittest discover -s benchmarks
.venv/bin/python benchmarks/electricity.py
.venv/bin/python benchmarks/phase_review.py dev --jobs 6 --stdio > artifacts/benchmarks/v1/Q01/dev-final.json
.venv/bin/python benchmarks/phase_review.py evaluation --jobs 6 --stdio > artifacts/benchmarks/v1/Q01/evaluation-final.json
.venv/bin/python benchmarks/summarize.py
.venv/bin/python benchmarks/nab_online.py --jobs 6
.venv/bin/python benchmarks/selection_review.py
.venv/bin/python benchmarks/contrast_review.py
.venv/bin/python benchmarks/contrast_transfer.py
```

O resumo lê os dois ficheiros locais de Q01 e a medição de Q02 guardada em `results/q02-online.json`. É possível reproduzir os resultados funcionais sem igualdade de tempos nem de hashes de ambiente. O histórico de execuções preserva os hashes originais. A qualificação ainda exige provas de robustez e de paridade entre idiomas, interfaces e consumidores. Nenhum resultado foi enviado a uma classificação externa.
