# Seleção de especialistas e manifesto · #3 e #4

A revisão candidata parte de `6fd84504876dc05f49118263b4d5f7b45c094af1`.
O router e o adapter ONNX existentes servem o subconjunto inicial de
embeddings de texto CPU FP32 com 384 dimensões. O manifesto dessa
família usa `MODEL_POOL_SPECIALIST_REGISTRY`, um caminho absoluto
para um ficheiro regular privado e controlado pelo operador.

O documento JSON aceita `schema_version: 1`, uma lista `models` e
`default_embedding` opcional. Cada candidato declara um ID com
prefixo `local-`, origem de pesos, SHA de revisão completo, licença
permitida, idiomas, `adapter: "onnx-cpu"`, `capability: "embed"`,
representação suportada, pico estimado em MiB, `enabled` e
`artifacts` com tamanho e SHA-256 por ficheiro. A validação exige
um dos formatos do adapter já suportados e pesos autocontidos.
O operador confirma as condições de uso, licença e perfil
antes de aprovar bytes para execução.

`default_embedding` escolhe explicitamente um candidato ativado.
Omissão do campo devolve a seleção automática ao catálogo
empacotado. A configuração inválida produz `invalid_config`.
O snapshot da configuração acompanha todos os passos de uma
execução. O manifesto inclui os hashes esperados e a execução
verifica os bytes instalados. Os candidatos externos começam
com qualidade experimental. As políticas e exclusões existentes
podem recusar o candidato selecionado.

A representação identifica revisão, semântica de pooling e
impressão dos artefactos externos. Para pesquisa num índice já
existente, fornecer `inputs.expected_embedding_representation`
no pedido estruturado, ou `expected_representation` na ferramenta
MCP `embed`. A execução recusa a divergência com
`representation_mismatch` antes de abrir o worker. Cada representação
tem o seu espaço no consumidor. Alterar o catálogo requer rever
as referências no consumidor antes de indexar.

## Evidência Fedora

E5 aberto, revisão `614241f622f53c4eeff9890bdc4f31cfecc418b3`,
Python 3.12.13, ONNX Runtime 1.32.0, Tokenizers 0.22.2, CPU FP32,
duas threads. Usou-se uma cópia reflink dos artefactos instalados,
com textos sintéticos PT/EN e três chamadas MCP stdio frias por
batch e configuração. Os vetores unitários tiveram dimensão 384
e erro máximo absoluto zero entre o alias e o empacotado.

| Batch | Empacotado mediana e pico | Alias externo mediana e pico |
|---|---:|---:|
| 1 | 1,065 s · 1 185 900 KiB | 1,463 s · 1 720 708 KiB |
| 16 | 1,097 s · 1 186 104 KiB | 1,471 s · 1 720 144 KiB |

O alias usa verificação adicional e carrega o grafo autocontido
em memória. O ensaio cobre a configuração e o contrato de
representação. A validação de outros adapters, o ganho de pesos
diferentes em corpus independente e o custo admissível na
Contabo continuam por qualificar.
