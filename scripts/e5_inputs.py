"""Fixed synthetic inputs shared by E5 qualification runs."""

TEXTS = tuple(
    text
    for pt, en in (
        ("gestão de memória", "memory management"),
        ("planeamento de tarefas", "task scheduling"),
        ("monitorização de processos", "process monitoring"),
        ("validação de entradas", "input validation"),
        ("auditoria de custos", "cost accounting"),
        ("processamento numérico", "numerical processing"),
        ("análise de resultados", "result analysis"),
        ("recuperação de falhas", "failure recovery"),
    )
    for text in (
        (
            "O relatório técnico aborda " + pt + " em pedidos de computação. "
            "O estudo descreve os dados de entrada e compara os resultados repetidos. "
            "O operador regista também os recursos usados e os limites das medições."
        ),
        (
            "The technical report covers " + en + " for compute requests. "
            "The study describes the inputs and compares the repeated results. "
            "The operator also records resource use and the limits of the measurements."
        ),
    )
)


def fixture_texts(size, repetitions):
    return tuple(" ".join([text] * repetitions) for text in TEXTS[:size])
