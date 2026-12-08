"""Link da fatura (invoiceUrl do Asaas): só https e só os hosts de fatura do ambiente em uso.

O host do sandbox foi MEDIDO (provas/saidas/host-fatura-sandbox.txt). O de produção não é
habilitado neste incremento. O caminho do link não é conferido (declarado no relatório).
"""

from collections.abc import Mapping
from types import MappingProxyType
from urllib.parse import urlsplit

from vesper_cobranca.config import URL_SANDBOX

HOSTS_DE_FATURA: Mapping[str, frozenset[str]] = MappingProxyType(
    {URL_SANDBOX: frozenset({"sandbox.asaas.com"})}
)

AUSENTE = "ausente"
FORA_DO_PERMITIDO = "fora_do_permitido"


def problema_no_link(link: str | None, hosts: frozenset[str]) -> str | None:
    """None se o link pode ir na mensagem; senão o problema (sem repetir o link)."""
    if not link:
        return AUSENTE
    if any(caractere.isspace() or not caractere.isprintable() for caractere in link):
        return FORA_DO_PERMITIDO
    try:
        partes = urlsplit(link)
        porta = partes.port  # porta não numérica levanta ValueError
    except ValueError:
        return FORA_DO_PERMITIDO
    if partes.scheme != "https":
        return FORA_DO_PERMITIDO
    if partes.username is not None or partes.password is not None:
        return FORA_DO_PERMITIDO
    if porta is not None:
        return FORA_DO_PERMITIDO
    if partes.hostname not in hosts:
        return FORA_DO_PERMITIDO
    return None
