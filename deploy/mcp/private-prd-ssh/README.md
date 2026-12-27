# Endpoint SSH privado do Model Pool em PRD

O worker PRD do Knowledge Base usa o alias `pdkp-model-pool:2222` do Airflow Manager. O gateway encaminha para um endereço privado da VPS na mesma porta. A revisão do endereço de bind e da origem efetiva do gateway precede a preparação. O perfil PRD usa os caminhos `/etc/model-pool-mcp/prd-ssh` e `/run/model-pool-mcp-prd-ssh`, uma chave de host própria e dois homes privados.

## Entradas a confirmar

O ficheiro privado de preparação tem os seguintes campos. Usar valores observados ou reservados pelo operador da VPS. O renderer não escolhe endereços, portas de retorno ou chaves.

| Campo | Valor necessário |
| --- | --- |
| `listen_ipv4`, `gateway_ipv4` | IPv4 privado do listener PRD e IPv4 de origem que o SSH observa do gateway PRD |
| `dev_listen_ipv4` | IPv4 do listener DEV já ativo na porta 2222 |
| `return_ports`, `dev_return_ports` | Objetos com `home` e `personal`. Atribuir números distintos nos quatro retornos de loopback, fora da porta 2222 |
| `public_keys` | Chaves públicas Ed25519 PRD em `host`, `home` e `personal`, uma por identidade |
| `dev_fingerprints` | Impressões digitais SHA-256 das três chaves DEV em `host`, `home` e `personal` |

Conferir os listeners existentes e as portas reservadas no host, incluindo as que estão inativas em `PermitListen`. As contas esperadas pelo consumidor são `pdkp_home_mcp_eval_prd` e `pdkp_personal_mcp_eval_prd`. Confirmar UIDs e homes distintos.

Para contas novas na mesma VPS, a janela de custódia deve seguir o procedimento DEV já verificado, com contas de sistema, `/bin/sh` e o marcador `*` no campo da palavra-passe (`useradd --system --shell /bin/sh --password '*'`). O marcador impede login por palavra-passe. Um prefixo `!` pode fazer o OpenSSH Linux com `UsePAM no` rejeitar a conta antes da chave pública. Confirmar também que a conta está dentro da validade e que a shell executa o `ForceCommand`. Manter as chaves autorizadas exclusivamente no diretório deste listener e preservar a configuração global de SSH. [Estado das contas em shadow](https://man7.org/linux/man-pages/man5/shadow.5@@shadow-utils.html) · [Marcador de conta bloqueada no OpenSSH Linux](https://github.com/openssh/openssh-portable/blob/master/configure.ac)

O operador guarda as chaves privadas de cliente nos volumes Airflow dos domínios e a chave privada de host no listener PRD. Comparar a chave pública correspondente ao `HostKey` com `public_keys.host` e fixar a sua impressão digital no `known_hosts` do worker para `[pdkp-model-pool]:2222`.

```bash
umask 077
python3 render.py sshd_config < "$REVIEWED_PRD_INPUTS" > "$PRIVATE_STAGE/sshd_config"
python3 render.py home < "$REVIEWED_PRD_INPUTS" > "$PRIVATE_STAGE/pdkp_home_mcp_eval_prd"
python3 render.py personal < "$REVIEWED_PRD_INPUTS" > "$PRIVATE_STAGE/pdkp_personal_mcp_eval_prd"
```

Publicar apenas o resultado de validação. Os parâmetros físicos e os ficheiros renderizados ficam na custódia da operação. As entradas públicas `authorized_keys` são mantidas pelo administrador e legíveis pelo respetivo utilizador. A chave de host e o diretório de configuração ficam protegidos pelo administrador.

## Ativação revista na VPS

1. Instalar o pacote Model Pool assinado e os artefactos locais E5 e mMARCO verificados em cada home, com o instalador oficial. Registar o SHA do pacote e dos modelos. Colocar um `postgres-provider.json` regular, privado e pertencente ao leitor, com exatamente uma entrada `pdkp-home-e5-prd-v1` ou `pdkp-personal-e5-prd-v1`, a respetiva credencial reader PRD e TLS `verify-full`. O Model Pool 0.5.1 aceita um objeto JSON ou uma lista com esse único objeto. O wrapper valida o ID, escolhe a store da conta e fixa `MODEL_POOL_CONSUMER` ao nome efetivo do utilizador. O hostname libpq corresponde ao certificado do PostgreSQL. O retorno SSH usa a porta de loopback designada por domínio.
2. Na janela autorizada, instalar os ficheiros renderizados no diretório PRD, `launch-stdio` em `/usr/local/libexec/model-pool-prd-stdio` e a unidade `model-pool-mcp-prd-ssh.service`. Aplicar `sshd -t -f` ao ficheiro instalado e `sshd -T -C user=...,addr=...,host=...` para ambos os utilizadores, a origem aprovada e um utilizador sem acesso. Conferir as contas, `ForceCommand`, `PermitListen`, a recusa da outra porta, ausência de encaminhamento local e `GatewayPorts no`. Confirmar o destino de reversão antes de iniciar a unidade.
3. Após activar, confirmar o listener e a ACL do gateway PRD, o handshake e o host key pelo worker. Verificar os dois providers separadamente, E5 de 384 dimensões e reranking mMARCO com a fixture revista. Confirmar a recusa de chave e porta do outro domínio. O forward termina no worker, pelo que o PostgreSQL deve confirmar a origem HBA observada desse lado. Registar os recibos no projeto. Para reverter, suspender o binding PRD pelo fluxo GitOps e parar a unidade PRD, preservando a custódia.

Testes offline com chaves e identidades sintéticas

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s deploy/mcp/private-prd-ssh -p 'test_*.py'
```
