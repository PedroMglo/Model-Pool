# Validação local dos trilhos de especialistas · #42

Base de Model Pool `6fd84504876dc05f49118263b4d5f7b45c094af1` em 31 de
dezembro de 2026. A prova correu em Fedora com Python 3.12.13, numa store
de ensaio com referências locais aos pesos já instalados. Os trabalhos
do consumidor Knowledge e os serviços de produção ficaram fora das
execuções de teste.

| Issue | Prova local | Gate aberto |
|---|---|---|
| #3 | Rota explícita e regras de idioma nos testes CLI/MCP. Recusa de representação incompatível antes do worker. | Aceitação ponta a ponta pelo consumidor real. |
| #4 | Manifesto experimental ONNX de texto, troca e reversão, recusa por hash, licença, formato e representação. E5 real PT/EN pelo MCP. | Outros adapters e qualificação independente por workload e backend. |
| #6 | PDF nativo, digitalizado, híbrido e branco, OCR PT/EN, intervalos e referências de páginas, Docling e inspeção de código. Dois PDFs sintéticos novos com cabeçalho fundido e uma célula vazia passaram a verificação de página, colunas e quantidades. | Corpus independente com tabelas e layouts complexos e prova do consumidor. |
| #7 | Recuperação com conflito e NLI real, abstenção, ACL, revogação e referências nos testes locais. | Qualificação independente PT/EN de quantidades, contradições e evidência em situações novas. |
| #8 | Screening frio E5 FP32 CPU, batch 1 e 16, concordância de vetores, RSS e custo de admissão no Fedora. | Carga longa, percentis, interferência, GPU e perfis Contabo qualificados. |
| #13 | 12 conjuntos verificados contra hashes, incluindo modelos de layout, código, voz e visão. A suíte mantém controlos de espaço e symlinks. | Instalação física no SSD adiada pelo proprietário. A montagem está visível, a execução física continua sujeita a autorização. |
| #14 | Prova local com pesos reais de PDF, OCR, embeddings, NLI, reranking, NER e multimodal. | Aceitação do perfil 0.5.1 pelo consumidor e qualificação completa das capacidades experimentais. |
| #15 | Ambiente Python reutilizado e workloads CPU isolados com locks próprios. | Instalação física, GPU e concorrência com Qwen residente. A sessão não tem acesso ao dispositivo NVIDIA. |
| #16 | Regressões da campanha e ensaios dirigidos com modalidades existentes. Pirá, GNOME Help, índices por representação e checkpoints foram preservados. | Generalização em novas fontes e contextos longos antes de qualquer promoção. |
| #21 | 12 testes pgvector numa instância descartável sem rede, incluindo papel SELECT-only, conflitos, filtros, revisão, stdio e PDF → E5 → pgvector → evidência. | A criação, a operação e a validação do consumidor [Knowledge #25](https://github.com/PedroMglo-Labs/knowledge-base/issues/25) continuam gates separados. |

O caso irregular usou Docling 2.69.1, Heron
`8f39ad3c0b4c58e9c2d2c84a38465abf757272d8` e TableFormer
`2199320848bb9a8a519d22e4b528185a4f9a6f64`. Os PDFs foram gerados
pelo harness e têm SHA-256 `9fef233dbd8ca0c29581c34807ff8433798f2669492ee6b8a01776e786d535ee`
e `865c04a9e5d690e9e0614e155910b7414af775d298439dbfc7d71ed316ca0756`
para PT e EN respetivamente.

A prova de contexto longo usou segmentos sintéticos de 7 370 e
7 010 caracteres em PT e EN. A via direta recusou ambos com
`token_limit`. O chunker devolveu 18 segmentos por idioma com
offsets exatos e cobertura completa. E5 produziu 18 vetores de 384
dimensões por pedido segmentado. O pedido de codificação para um
índice incompatível foi recusado antes de abrir o worker.

A prova pgvector fixou a mesma imagem da CI
`sha256:daa6fb8da6420762abb3c120329cc5718851dc0eedff0e7cfbdbf88f0d3dd5a2`.
O escritor de teste usou SQL da fixture. A pesquisa real passou pelo
adapter Postgres e pelo MCP com um papel SELECT-only. Os dados
sintéticos e os limites de execução pertencem a este ensaio.
Uma relação separada com 10 004 linhas confirmou filtragem por
idioma e domínio antes do limite e isolamento da representação no
canal denso. As 18 pesquisas controladas, em três repetições por
idioma e estratégia, devolveram o primeiro resultado esperado.
As seis medianas do candidato final variaram de 8,8 ms a 22,8 ms. O caso usa vetores
sintéticos de baixa dimensão.

A tag local já assinada `v0.5.1` foi verificada e o commit
`669bdd58bbd1` passou 23 testes locais com pesos reais. No
consumidor, a evidência DEV está registada no Knowledge #25. O
último registo PRD ainda aponta para as duas releases Sqitch,
quatro acessos à projeção de embeddings, montagens Drive e provas
dos dois domínios. Consultar o
[registo operacional do Knowledge #25](https://github.com/PedroMglo-Labs/knowledge-base/issues/25#issuecomment-8146301466).

O [PR #30](https://github.com/PedroMglo/Model-Pool/pull/30) também
passou a validação de sintaxe e um ensaio da chamada de readiness
a partir de um diretório alheio. O comando de teste confirmou a
mudança para o diretório do candidato, usando um executável de
ensaio e sem chamar o instalador.

Os trilhos #9 e #45 têm worktrees e evidência próprios. #44
depende da admissão e da prontidão validadas, equivalência da
carga #18, shadow de 7–14 dias e autorização do canário.
O proprietário confirmou que a janela na Contabo aguarda os
consumidores do Mesh em produção e o seu consumo habitual.
Mantêm-se diferidos #11, #17, #20, #43 e Coucou #10, pela sequência
e gates do roadmap.
