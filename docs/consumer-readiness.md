# Preparação da fase 8

A fase 8 requer autorização separada para cada integração. Esta especificação serve para avaliar compatibilidade local antes de ligar qualquer aplicação. O motor continua utilizável sozinho.

## Contrato de entrada

O operador cria um processo stdio por consumidor e define a identidade local, o diretório de execução, as exclusões, o limite de passos e o risco mínimo. Processos que partilham o armazenamento de modelos partilham também a admissão. A fronteira pressupõe operadores locais de confiança. Clientes com acesso irrestrito à mesma conta necessitam de isolamento adicional.

Na versão em desenvolvimento, o operador pode [impedir modelos e dependências por consumidor](operations.md#local-consumer-boundaries-in-the-development-build). Confirmar `admission.exclude_models` e `admission.minimum_quality` antes de admitir pedidos. O catálogo físico pode incluir um modelo vedado. A lista `ready` já desconta essas exclusões e a pré-visualização aplica os limites do pedido. A [prova local](../benchmarks/results/launcher-scope.json) manteve dois clientes ligados ao mesmo armazenamento com permissões opostas.

1. Descobrir em `capabilities` as versões do esquema e da política, os contratos e `admission`. Recusar uma versão incompatível ou uma capacidade indisponível. A presença de uma família não qualifica todos os seus modelos.
2. Emitir referências temporárias apenas para os ficheiros aprovados, no contexto do consumidor. Conservar os identificadores opacos apenas em memória. Revogar após uso.
3. Pedir `preview` com as entradas reais e a política pretendida. Verificar os passos obrigatórios, os condicionais, as exclusões, os limites e a presença de um verificador quando aplicável. A estimativa de custo é consultiva.
4. Submeter `analyze` para operações estruturadas ou `ask` para instruções. Associar os identificadores de evidência ao pedido que os produziu. Manter a origem, a revisão e a representação dos índices. Vetores de espaços diferentes permanecem separados.
5. Validar o estado final, a presença dos campos requeridos, a ligação à evidência e a verificação independente nas decisões críticas. O consumidor conserva a responsabilidade por ações externas.

| Estado | Comportamento esperado |
|---|---|
| `ok` | Conferir o contrato e a prova antes de usar o resultado |
| `partial` | Separar operações bem-sucedidas de lacunas. Suspender decisões que dependam de informação em falta |
| `clarify` | Obter os dados em falta sem inventar entradas |
| `abstain` | Preservar a recusa e o motivo. Uma segunda tentativa não pode baixar as garantias |
| `error` | Registar a fase e o código saneados. Considerar nova tentativa apenas para erro transitório, com orçamento restante e autorização do protocolo |

## Quando uma sessão deixa de responder

O servidor verifica as notificações locais no arranque. Uma falha posterior pode impedir a entrega de uma resposta. O [ensaio com dois clientes](../benchmarks/qualification-060.md#interrupção-durante-a-sessão) mostra por que motivo cada consumidor precisa de um prazo próprio.

1. Definir o prazo de resposta segundo o orçamento da tarefa. Separar o tempo de encerramento do processo. O prazo de dois segundos usado no ensaio aplica-se apenas à contagem sintética.
2. Se o prazo terminar, conservar o identificador do pedido, a fase e a indicação de resultado desconhecido. Não assumir que o trabalho ficou por executar nem repetir automaticamente o pedido.
3. Revogar as referências temporárias associadas, fechar a entrada e aguardar a saída. Se o processo stdio pertencer exclusivamente ao consumidor e permanecer bloqueado, terminar apenas esse processo. Verificar a sua saída.
4. Abrir uma sessão nova, confirmar as capacidades e a política e pedir nova autorização para ficheiros quando necessário. Reavaliar o orçamento e a possibilidade de duplicação antes de uma nova tentativa.

O [cliente de exemplo](../examples/bounded_client.py) usa uma chamada de cada vez por processo. Guarda a descrição dos contratos e os limites de admissão da primeira sessão. Quando a ligação se perde, revoga as referências registadas com `lease`, tenta cancelar a chamada pendente e limita o encerramento. Se a saída ficar por confirmar ou a revogação falhar, bloqueia novas chamadas. O pedido explícito seguinte só avança depois de confirmar de novo os contratos e a política. O [ensaio local](../benchmarks/results/bounded-recovery.json) cobre perda de resposta, cancelamento, rejeição de argumentos e alteração de política. Não garante a saída de todos os processos de inferência numa interrupção forçada.

Na [prova com o E5 carregado](../benchmarks/qualification-060.md#interrupção-do-servidor-com-o-modelo-carregado), o motor corrigido encerrou o processo de inferência e um auxiliar do mesmo grupo nas três interrupções forçadas. A verificação depende de o processo de inferência poder executar código Python. Um auxiliar que mude de sessão exige supervisão própria.

## Critérios por consumidor

| Consumidor futuro | Responsabilidade fora do núcleo | Verificação antes de ativar |
|---|---|---|
| Agente conversacional | Diálogo, contexto, autorizações e execução de ações | Comparar o mesmo agente com e sem MCP nas [provas P02 e P03](../benchmarks/agent-files.json), com ambientes isolados |
| Aplicação automatizada | Ciclo de vida dos dados, relógio, idempotência e decisão final | Repetir um pedido imobilizado com as mesmas entradas. Ensaiar alteração de política, cancelamento e revogação |
| Aplicação de leitura | Indicação dos documentos e apresentação das fontes | Verificar [leitura offline](../benchmarks/results/reading-rehearsal.json), perda de uma fonte e abstenção |
| Aplicação de comparação | População, moeda, comparabilidade e tratamento de empates | Rever [agregados independentes](../examples/offline_quotes.py) e recusar cobertura incompleta |

Para cada ativação futura, guardar no projeto a revisão do adaptador, a versão do contrato, a política, o universo elegível, a cobertura, os custos e os erros por família. O registo partilhado exclui referências, nomes de ficheiros, texto, áudio, imagens, credenciais e conversas. A reversão consiste em retirar a configuração específica no consumidor, encerrar a sessão e revogar as referências. A remoção de dados exige decisão própria.

## Ensaios existentes e limites

Os [testes de dois clientes](../tests/test_consumers.py) e a [prova de contenção](../benchmarks/results/isolation.json) cobrem permissões distintas, cancelamento e recuperação. A [verificação de ficheiros dos modelos](../benchmarks/results/profile-audit.json) usa uma instalação local de confiança. As provas de integração com serviços externos, autenticação remota e quotas rígidas permanecem em aberto. Nenhum destes ensaios autoriza uma ligação real.

### Recuperar ligações entre ajuda e código

O [cliente local](../examples/help_repair.py) lê descrições soltas e fragmentos de código. E5 e Jina ordenam os candidatos em representações separadas. A [regra de associação](../examples/orphan_links.py) exige que os dois modelos proponham o mesmo par, que cada lado prefira o outro e que retirar o par reduza a pontuação da melhor atribuição global. Todas as propostas ficam para revisão humana.

A partir da raiz do projeto, usar um Python com as dependências locais do MCP e os dois modelos disponíveis. O exemplo abaixo mantém a configuração de armazenamento da sessão.

```sh
MODEL_POOL_CONSUMER=help-review PYTHONPATH="$PWD/src" .venv/bin/python -m examples.help_repair <<'JSON'
{
  "descriptions": [
    "Return the number of characters in a string.",
    "Find the largest integer in a sequence.",
    "Return a list of words in reverse order."
  ],
  "snippets": [
    "def maximum(values): return max(values)",
    "def length(text): return len(text)",
    "def roots(number): return math.sqrt(number)",
    "def reverse_words(text): return text.split()[::-1]"
  ]
}
JSON
```

Cada lista admite de 2 a 48 entradas distintas. Cada descrição pode ter até 260 bytes UTF-8 e cada fragmento até 400. O limite do documento JSON é 128 KiB. O cliente usa uma sessão local, até 12 pedidos de vetores além das pré-visualizações e um limite total de 300 segundos para o trabalho. O encerramento da sessão pode consumir tempo adicional.

Os índices começam em zero. `proposals` contém os pares sugeridos, `unresolved` as descrições sem proposta e `unlinked_snippets` os fragmentos sem par. Em `conflicts` ficam as descrições para as quais cada especialista propôs um fragmento diferente. O rasto liga cada lote à respetiva chamada e evidência através do papel, índice inicial e tamanho. A saída não contém código nem vetores. O cliente termina com 0 se houver sugestões, 2 se todos os pares forem recusados e 1 em caso de falha. Não altera ficheiros nem executa o código recebido.

No [ensaio local](../benchmarks/qualification-060.md#recuperação-de-descrições-sem-ligação-ao-código), o exemplo acima propôs os pares 1 → 0 e 2 → 3 e assinalou conflito na descrição 0. Com apenas os dois primeiros fragmentos, absteve-se em todas as descrições. Com dois candidatos, a normalização por linha pode igualar as pontuações dos vencedores de linhas diferentes. Nesse caso, a preferência no sentido inverso pode empatar. Não interpretar a falta de proposta como prova de que o fragmento não existe.
