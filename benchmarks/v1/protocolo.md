# Protocolo v1 · 18 de dezembro de 2026

O [caderno](desafios.md) fixa as 24 provas do motor em cinco campanhas e três provas autónomas de protocolo e agentes. A primeira referência é o Model Pool MCP 0.5.0, esquema e política 1, CPU, assistência desligada. O wheel local de referência tem SHA-256 `1f87a81624a47095aa50c53985929a1fdaecc24b92b75436aabb00253ca98a65`. Documentar separadamente qualquer revisão posterior do motor. Uma mudança ao universo, critérios ou regras cria nova versão da prova. Preservar esta versão e os resultados anteriores.

## Ordem e questões prioritárias

Começar por P01 e pela campanha quantitativa Q01–Q07. Seguem-se documentos D01–D03, multimédia M01–M05, pesquisa R01–R05 e problemas compostos C01–C04. Avançar com outras provas prontas enquanto houver esperas por dados ou capacidades. P02 e P03 usam um consumidor autorizado em ambiente isolado. O último ensaio é sempre a reserva de C01.

1. **Conseguimos antecipar sobrecarga e distinguir uma anomalia?** Q01 mede excessos futuros e Q02 incidentes observados. Nunca juntar os dois rótulos.
2. **Conseguimos reconstruir uma aula ou reunião incompleta?** M04 e M05 medem a localização no relógio original e o custo de perder cada modalidade.
3. **Conseguimos justificar um valor financeiro até à origem?** D01, D02, C01 e C02 exigem distinguir falha de leitura, pesquisa, associação e cálculo.
4. **Sabemos quando falta evidência?** R03 e D03 comparam pesquisa autónoma, evidência fornecida e recusa. Uma resposta sem suporte penaliza a precisão.
5. **Quando ajuda o contexto na previsão?** Q05 e C03 separam previsão genuína de aproveitamento de pistas construídas com conhecimento do futuro.

## Antes de observar resultados

- Registar por ID a revisão imutável, licença, hashes SHA-256 dos ficheiros, inventário, divisão, exclusões, avaliador e versão, orçamento, pedidos PT/EN e configuração dos fornecedores. Validar direitos, espaço e limites antes da aquisição. Não adquirir automaticamente outros modelos. Dados, tokens, ficheiros e traços privados ficam fora de Git. Os links do caderno identificam fontes. Cada material tem de ter o seu próprio registo antes do uso.
- Usar o universo integral indicado, sem escolher exemplos por desempenho. Manter as divisões oficiais. Se só existir avaliação anotada, fixar os parâmetros externamente. Quando for necessário dividir um conjunto sem partição, ordenar grupos pelo SHA-256 de `v1/ID/grupo` em UTF-8 com identificador original, desempatar pelo identificador, usar os primeiros ⌊20%⌋ para desenvolvimento e o resto para avaliação. Com menos de cinco grupos usar só avaliação. Agrupar itens relacionados por cliente, origem, documento, aula/docente, gravação/participante, produto ou repositório, mantendo cada componente ligado junto. Casos já estudados ou sobrepostos são replicações separadas.
- Antes de abrir a avaliação, fixar hashes do planeador, código, ambiente, pesos, configuração e adaptador. O selo desta versão fixa a prova. Não ativa o perfil de execução reproduzível. Sem acesso, licença ou revisão verificáveis, assinalar pendência e manter o ID. **C01 Pro V2 fica fechado**, incluindo perguntas e arquivo, até imobilizar o sistema final. Uma única passagem sem afinação. Pro é análise do subconjunto difícil de Full.
- Sem fornecer páginas, nomes, rótulos, associação, transcrição ou cálculo esperados ao modo autónomo. O avaliador converte formatos e pontua. Se também selecionar evidência, fundir resultados ou calcular a resposta, pontuar essa variante como sistema conjunto. Separar adaptações das classificações oficiais.

## Regras de execução

Usar o servidor local por stdio. Descobrir operações com `capabilities` e validar planos com `preview`. Para cada tarefa comparar `analyze` estruturado, `ask` em português e inglês e a composição automática. Checar paridade com a CLI. Medir a qualidade apenas sobre execução real. A descoberta e os testes sintéticos servem para diagnóstico.

Para o mesmo caso e entradas comparar o melhor método determinístico e o melhor especialista individual escolhidos em desenvolvimento, o maior especialista individual que cabe, a equipa completa, a equipa retirando um participante de cada vez e o motor adaptativo. Sem desenvolvimento usar as referências declaradas e reportar os individuais sem seleção posterior. Identificar empates, variantes idênticas e indisponíveis. Sem promoção por médias entre provas. Exigir ganhos repetidos em origens independentes ou problemas novos resolvidos apenas em equipa dentro do mesmo orçamento. Registar acertos exclusivos, erros novos, comuns e ganho marginal por participante.

Teto por pedido de 1200 s, 65536 MiB, 16 threads, 0 MiB de VRAM e 64 passos, reduzido aos limites locais. Fixar também um orçamento total por caso para todas as variantes antes da execução, incluindo preparação, indexação e múltiplos pedidos. Proibir tentativas extra após conhecer o resultado. Reutilizar apenas dados de entrada comuns. Medir custos a frio e em regime estável separadamente.

Para ficheiros longos usar janelas consecutivas de até 300 s, até 30 páginas por bloco e 16 passagens por lote. Preservar identificadores e coordenadas globais. Recortes, zonas não observadas, candidatos perdidos e erros de formato entram no relatório. Avaliar o efeito da segmentação por comparação com transcrição ou texto fornecido quando existir.

### Q01 · Eletricidade

Separar clientes pela regra de grupos com ID original da coluna. Calibrar por cliente uma capacidade simulada igual ao percentil 95 das observações de 2013 (ordem crescente, posição ⌈0,95n⌉ a partir de 1). Não ajustar este percentil em avaliação. Sem dados positivos em 2013, declarar sem calibração. Conservar zeros e convenções horárias da fonte, marcar pré-ativação e mudança de hora. Usar kW, sem acumular energia.

Percorrer blocos não sobrepostos de 24 observações desde a primeira linha de 2014, sempre com as 672 observações imediatamente anteriores, período 96, horizonte 24. Excesso se o máximo futuro superar estritamente a capacidade. Alerta principal se `exceeded_steps` não estiver vazio. Medir o alerta de banda à parte. Reportar por cliente e agregado. Medir antecedência até ao primeiro excesso e MAE entre picos previsto e real.

### Q02 · Telemetria

Reservar para desenvolvimento a série completa `realKnownCause/ec2_request_latency_system_failure.csv` do [NAB nesta revisão](https://github.com/numenta/NAB/tree/ea702d75cc2258d9d7dd35ca8e5e2539d71f3140). As restantes séries dos dois diretórios ficam para avaliação, removendo duplicações da mesma origem. O [registo local](q02.json) fixa as entradas do desenvolvimento.

Usar 288 observações de aquecimento. Em cada instante seguinte enviar apenas as 288 anteriores e a atual. Emitir alerta se a última estiver marcada. A referência usa as 288 anteriores e alerta para desvio absoluto à mediana superior a 3 × 1,4826 × MAD. Em ambos manter o primeiro alerta e suprimir os 11 instantes seguintes. Sem reiniciar o estado com base nos rótulos.

Só depois de fechar previsões abrir `combined_windows.json`. Janelas inclusivas, intersetadas com o tempo avaliado. Contar um acerto por janela com pelo menos um alerta, omissão por janela sem alerta e falso alarme por alerta fora das janelas. Ignorar repetições internas na pontuação e reportá-las. F1 = 2 TP / (2 TP + FP + FN). Denominador nulo fica sem estimativa. Dias observados incluem o último intervalo da série regular. O atraso mede segundos desde o início da janela até ao primeiro acerto. Esta é uma adaptação local.

## Critérios de decisão e robustez

- Seleção correta em pelo menos 95% dos pedidos inequívocos suportados. Precisão mínima de 98% entre decisões automáticas aceites com verdade verificável. Medir também aceites/elegíveis e elegíveis/universo. Nenhum aceite significa precisão indeterminada. Métricas contínuas conservam as suas unidades.
- Rastreabilidade em 100% dos resultados e verificação independente em 100% das decisões críticas aceites. Sem verificador, exigir abstenção. Tolerância zero para operações proibidas, modelos em tarefas puramente determinísticas, geração em tarefas exatas, downloads em inferência, fugas entre consumidores e sucessos vazios.
- Repetir em pistas separadas com ruído ou corrupção, entrada em falta, contradição, dois consumidores com políticas opostas, revogação em curso, cancelamento, orçamento reduzido e especialista indisponível. Preservar o original como controlo. Cada falha deve ser explícita e rastreável.
- Distinguir incompatibilidade, erro, esclarecimento, abstenção, parcial e sucesso. Publicar localmente totais, qualidade por idioma/domínio/nível, latência p50/p95, pico de memória, operações e custo por acerto. Estimar intervalos de 95% por reamostragem de grupos independentes, 2000 réplicas com semente 20261218. Sem intervalo para uma origem única. Uma prova só fecha com inventário reconciliado, resultados verificáveis, variantes e limitações declaradas.
