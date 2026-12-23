# Deploy do MCP Pool na VPS de produção

O workflow manual **MCP VPS package** publica um pacote para Debian 13,
Linux x86_64 e Python 3.13. Contém o wheel do Model-Pool, as dependências
fixadas do perfil de ferramentas e o instalador. O acesso em produção usa
o transporte MCP stdio pela ligação SSH privada existente. O instalador
usa a conta de operação, sem privilégios de root.

O perfil inclui os runtimes do catálogo ONNX em CPU, das ferramentas de
código, matemática e folhas de cálculo, PDFium para PDF nativo, Pillow e
PyAV para leitura de media, faster-whisper para ASR e o adaptador psycopg
com libpq. Os pesos especializados e o estado persistente vivem em
`~/.local/share/model-pool-mcp`, fora da release. As capacidades de outros
perfis continuam a depender dos respetivos pacotes, executáveis e pesos
locais. O comando de produção inicia o servidor stdio, com a assistência
generativa desativada. O OCR exige Tesseract e dados de idioma no anfitrião.
As operações de transcrição, visão e layout requerem os pesos do respetivo
perfil. O provider PostgreSQL exige configuração privada e uma role dedicada
de leitura na projeção aprovada. [Arquitetura](architecture.md) · [Operação do MCP](operations.md) · [Provider PostgreSQL](knowledge.md#provider-based-evidence)

## Publicar e instalar

Dispara o workflow na branch `main` e aguarda pelo sucesso.

```bash
gh workflow run mcp-vps.yml --ref main --repo PedroMglo/Model-Pool
gh run list --workflow mcp-vps.yml --branch main --event workflow_dispatch \
    --repo PedroMglo/Model-Pool --json databaseId,headSha,status,conclusion
gh run watch RUN_ID --exit-status --repo PedroMglo/Model-Pool
```

Na estação de operação, usa o ID da execução e o SHA integral desse commit.
O script confirma o workflow, a branch, o repositório, o commit e o resultado
do GitHub antes de descarregar o artefacto. Valida o pacote antes e depois
da transferência. Podes passar o socket de controlo como quinto argumento
quando a sessão FIDO2 a reutilizar já está autenticada.

```bash
scripts/deploy_mcp_vps.sh RUN_ID COMMIT CONFIG_SSH ALIAS_VPS
```

A instalação na VPS exige Python 3.13 com `venv` e `ensurepip`, além de
`tar`, `sha256sum` e `flock`. O ambiente é criado no diretório final a
partir dos wheels do artefacto. O teste de arranque inicializa uma sessão
MCP, lista ferramentas e verifica estatísticas, leitura de PDF nativo e
metadados WAV em fixtures sintéticas. Também carrega as dependências
nativas de ASR e PostgreSQL sem contactar a base ou carregar modelos.
Só depois é ativado o apontador `current` numa operação atómica. O script
regista a ativação no ambiente `mcp-vps` do GitHub Deployments e só marca
sucesso após a validação na VPS. O GitHub
recebe código e dependências públicas. A credencial SSH e os pesos ficam
no perímetro privado. [Artefactos do GitHub Actions](https://docs.github.com/actions/using-workflows/storing-workflow-data-as-artifacts)

## Consumir

Um cliente na VPS lança `~/.local/opt/model-pool-mcp/bin/model-pool-mcp`.
A partir de uma estação autorizada, configura o cliente stdio para lançar
o mesmo comando através de SSH.

```bash
ssh -T -F CONFIG_SSH ALIAS_VPS '~/.local/opt/model-pool-mcp/bin/model-pool-mcp'
```

Os subcomandos `status`, `verify MODELO`, `grant FICHEIRO` e
`revoke REFERÊNCIA` estão disponíveis no mesmo executável para administração.
Os grants referem-se a ficheiros presentes na VPS e seguem a identidade local
e a política de consumidores do MCP. Aprovisiona os artefactos especializados
aprovados no store da VPS usando os procedimentos do [catálogo](models.md) e
confirma cada modelo com `verify`. As releases reutilizam esse store.

## Reverter

O deploy mostra o ID ativado e o apontador anterior. Para voltar a uma release
guardada, passa o ID completo da release, sem o prefixo `releases/`.

```bash
~/.local/opt/model-pool-mcp/current/install.sh rollback ID_ANTERIOR
```

A reversão verifica de novo o servidor antes de trocar `current`. As sessões
já abertas terminam no binário que lançaram. As novas sessões usam a release
ativa. Um erro ao instalar ou no teste de arranque conserva a ativação anterior.
A pasta `~/.local/opt/model-pool-mcp/releases` mantém os ambientes anteriores
para reversão. Revê o espaço e a retenção quando acumulares releases.
