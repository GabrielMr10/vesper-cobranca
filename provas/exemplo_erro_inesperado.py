"""Exemplo real da linha de log de erro inesperado (revisão final, I2).

Roda o comando de verdade (`main`, com o log configurado como no console script) contra o banco
de TESTE, com um transporte que levanta RuntimeError cuja mensagem tem um e-mail fictício.
Mostra que o log diz onde o erro aconteceu (arquivo, linha, função) e não traz a mensagem.

Uso: uv run python provas/exemplo_erro_inesperado.py   (Postgres de teste no ar, migrado)
Saída: provas/saidas/erro-inesperado-exemplo.txt
"""

import contextlib
import io
import os
import sys
from pathlib import Path

import httpx

from vesper_cobranca.cli import configurar_log, main

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from ci.gitleaks import chaves_falsas  # noqa: E402 - a raiz entra no caminho logo acima

SAIDA = RAIZ / "provas" / "saidas" / "erro-inesperado-exemplo.txt"
URL_TESTE = os.environ.get(
    "VESPER_TEST_DATABASE_URL", "postgresql+psycopg://vesper:vesper@127.0.0.1:5434/vesper_teste"
)
DADO_SENSIVEL = "cliente.ficticia@example.com"


def explodir(request: httpx.Request) -> httpx.Response:
    raise RuntimeError(f"falha interna simulada com {DADO_SENSIVEL}")


def rodar() -> int:
    erro_padrao = io.StringIO()
    saida_padrao = io.StringIO()
    with contextlib.redirect_stderr(erro_padrao):
        configurar_log()
        codigo = main(
            ["planejar"],
            ambiente={
                "VESPER_AMBIENTE": "sandbox",
                "VESPER_DATABASE_URL": URL_TESTE,
                "ASAAS_API_KEY": chaves_falsas()["sandbox"],  # falsa, montada agora
            },
            transporte=httpx.MockTransport(explodir),
            saida=saida_padrao,
        )
    texto = (
        f"$ vesper-cobranca planejar   (transporte que levanta RuntimeError com '{DADO_SENSIVEL}')\n"
        f"código de saída: {codigo}\n\n"
        f"== stdout ==\n{saida_padrao.getvalue()}\n"
        f"== stderr (log) ==\n{erro_padrao.getvalue()}"
    )
    vazou = DADO_SENSIVEL in saida_padrao.getvalue() or DADO_SENSIVEL in erro_padrao.getvalue()
    texto += f"\no dado sensível da mensagem apareceu na saída ou no log: {vazou}\n"
    SAIDA.write_text(texto, encoding="utf-8", newline="\n")
    print(texto)
    return 0 if codigo == 1 and not vazou and "erro_inesperado tipo=RuntimeError arquivo=" in texto else 1


if __name__ == "__main__":
    sys.exit(rodar())
