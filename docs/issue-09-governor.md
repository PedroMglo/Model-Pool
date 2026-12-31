# Resource Governor · #9

Base local `6fd84504876dc05f49118263b4d5f7b45c094af1`. O caminho de
execução partilha o supervisor RSS, os limites cgroup v2 e a fila por
store. Um launcher Fedora pode optar pelo lock partilhado antes de
criar um worker E5 CPU. O pedido tem de corresponder a um envelope
medido por modelo, revisão, ONNX Runtime, threads e forma de entrada.
O worker herda o descritor. Uma falha do supervisor ou o fecho do
processo que o lançou deixam o lock ocupado enquanto o worker o
detém. A contenção entre stores devolve `busy` imediatamente. A fila
por store conserva a espera e o cancelamento já existentes.

Na revisão conjunta com o manifesto e o router #3/#4 passaram os 843
testes do Model Pool com 28 skips opcionais, os 1 048 testes de
benchmarks, o smoke stdio e os 12 testes pgvector. A repetição E5
confirmou a paridade entre a via base e a via com Governor.

`MODEL_POOL_GOVERNOR_FILE` é o caminho absoluto para o JSON do launcher.
O esquema 1 recebe `host_policy: "fedora"`, `lock` com um caminho
absoluto para um inode regular já criado e `profiles` com um ou mais
envelopes `EmbeddingProfile`. Todos os launchers participantes devem
referenciar o mesmo inode. Um diretório administrado pelo operador deve
impedir que um participante remova ou substitua o lock. O launcher
recusa configuração inválida, artefactos ou formas sem perfil e a
contenção do lock. Os perfis de ensaio foram guardados fora do checkout.

## Evidência Fedora

O coletor obteve 12 de 12 amostras locais. A mediana do tempo de parede
foi de 101,1 ms incluindo o intervalo de 100 ms entre contadores de CPU.
A mediana do tempo de processo foi de 1,1 ms. Recolheu MemAvailable, a
margem efetiva dos ancestrais cgroup v2, swap, PSI e, quando solicitada,
a margem do filesystem de staging. A janela dá uma amostra pontual.

Python 3.12.13, E5 aberto `614241f622f53c4eeff9890bdc4f31cfecc418b3`,
ONNX Runtime 1.32.0, FP32 CPU e duas threads. Três workers frios por
batch mediram picos de árvore até 1 186 016 KiB e CPU de árvore até
11,329% da CPU do host em janelas de aproximadamente 100 ms. O
envelope provisório do ensaio usou 1 564 MiB e 16,994% de CPU para
até 16 entradas curtas. A via governada reproduziu os vetores
384d com erro máximo absoluto zero em 1 e 16 entradas. Foram duas
repetições por configuração e tamanho.

| Batch | Mediana stdio da via base | Mediana stdio com lock e amostragem |
|---|---:|---:|
| 1 | 1,037 s | 1,068 s |
| 16 | 1,069 s | 1,186 s |

As medições são de screening no Fedora. O p95, formas maiores,
saturação, GPU e interferência com Qwen continuam por medir no
hardware e janelas apropriados. O dispositivo NVIDIA estava
inacessível nesta sessão. O teste de contenda verificou a
retenção da reserva até saída do filho com um segundo descritor
independente, usando uma identidade.

## Evidência Contabo

Em 31 de dezembro, SentinelX leu 6 vCPU, 11 967 MiB de RAM,
8 099 MiB de MemAvailable, swap zero e 147 604 MiB livres na
partição raiz. O limite de reserva de 3 GiB incide por volta de
74,3% de RAM usada num host desse tamanho. As duas leituras de
contadores deram 16,42% CPU ativa incluindo tempo indisponível
por steal, 0,11% iowait e steal zero no intervalo. O PSI CPU
`some avg10` variou entre 1,53% e 3,51%, e o PSI memory manteve-se
a zero nas duas leituras. São observações de um único período.
O Docker, o runner Airflow e o listener DEV estavam ativos. A
identidade de monitorização não teve acesso ao socket Docker,
pelo que saúde e limites dos containers de PostgreSQL e Airflow
ficaram por confirmar.

O perfil Contabo existe no avaliador de replay e aplica os
limiares provisórios do roadmap. O feed de serviços críticos e
carga previsível, a histerese persistida, os limites dos cgroups
dos workers e a cobertura entre identidades, LLM e fases locais
do HPC têm gates em aberto. A janela de 7–14 dias de shadow no
#44 começa depois de os consumidores do Mesh entrarem em produção
e a Contabo apresentar o seu consumo habitual. A janela serve
para reconciliar a saúde dos serviços e qualificar limites e
rollback por workload antes da ativação.
