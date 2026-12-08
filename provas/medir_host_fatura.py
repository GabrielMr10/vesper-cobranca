"""P-B (Incremento 2): mede o host do `invoiceUrl` no SANDBOX do Asaas.

Faz UM único GET, só de leitura, da cobrança de teste que ficou no sandbox no Incremento 1,
pelo próprio programa (`ApiAsaas`, com a chave lida do .env pelo programa). Imprime e grava só
o esquema, o host e o primeiro segmento do caminho do link (ex.: https://HOST/i/...), nunca o
link inteiro: o link dá acesso à fatura.

Uso: uv run python provas/medir_host_fatura.py
Saída: provas/saidas/host-fatura-sandbox.txt
"""

import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import find_dotenv, load_dotenv

from vesper_cobranca.asaas.api import ApiAsaas
from vesper_cobranca.asaas.erros import FalhaAsaas
from vesper_cobranca.config import ConfiguracaoInvalida, ler_configuracao

RAIZ = Path(__file__).resolve().parents[1]
SAIDA = RAIZ / "provas" / "saidas" / "host-fatura-sandbox.txt"
COBRANCA = "pay_0_rieelhiy4gi079"  # cobrança "B" do teste de sandbox do Incremento 1


def parte_segura(link: str) -> tuple[str, str, str]:
    """(esquema, host, 1º segmento do caminho). Nada além disso sai daqui."""
    partes = urlsplit(link)
    segmentos = [s for s in partes.path.split("/") if s]
    return partes.scheme, partes.hostname or "", segmentos[0] if segmentos else ""


def main() -> int:
    load_dotenv(find_dotenv(usecwd=True))
    try:
        configuracao = ler_configuracao(os.environ)
    except ConfiguracaoInvalida as erro:
        print(f"Configuração inválida: {erro}")
        return 2
    executado_em = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    api = ApiAsaas(configuracao.asaas_url, configuracao.asaas_chave)
    try:
        corpo = api._get(f"payments/{COBRANCA}", {})  # o único GET desta medição
    except FalhaAsaas as falha:
        print(f"GET falhou: motivo={falha.motivo}")
        return 1
    finally:
        api.fechar()

    link = corpo.get("invoiceUrl") if isinstance(corpo, dict) else None
    if not isinstance(link, str) or not link:
        print("GET ok, mas a resposta não trouxe invoiceUrl em texto")
        return 1
    esquema, host, segmento = parte_segura(link)
    resumo = f"{esquema}://{host}/{segmento}/..."
    texto = (
        "P-B — host do invoiceUrl no sandbox do Asaas (MEDIDO)\n"
        f"executado em (UTC): {executado_em}\n"
        f"requisição: 1 GET {configuracao.asaas_url}/payments/{COBRANCA} (só leitura), via ApiAsaas\n"
        f"invoiceUrl (só esquema, host e 1º segmento do caminho): {resumo}\n"
        f"host medido: {host}\n"
    )
    if link in texto:
        print("recusado: o resumo conteria o link inteiro")
        return 1
    SAIDA.write_text(texto, encoding="utf-8", newline="\n")
    print(texto, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
