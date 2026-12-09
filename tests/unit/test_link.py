"""Link da fatura (invoiceUrl): só https e só os hosts de fatura do ambiente em uso."""

import pytest

from vesper_cobranca.config import URL_SANDBOX
from vesper_cobranca.envio.link import HOSTS_DE_FATURA, problema_no_link

HOSTS = frozenset({"sandbox.asaas.com"})


@pytest.mark.parametrize(
    "link, esperado",
    [
        ("https://sandbox.asaas.com/i/abc123", None),
        ("HTTPS://SANDBOX.ASAAS.COM/i/abc", None),
        (None, "ausente"),
        ("", "ausente"),
        ("http://sandbox.asaas.com/i/x", "fora_do_permitido"),
        ("https://www.asaas.com/i/x", "fora_do_permitido"),  # produção não vale no sandbox
        ("https://sandbox.asaas.com.evil.com/i/x", "fora_do_permitido"),
        ("https://evil.com/sandbox.asaas.com/i/x", "fora_do_permitido"),
        ("https://sandbox.asaas.com@evil.com/i/x", "fora_do_permitido"),
        ("https://user@sandbox.asaas.com/i/x", "fora_do_permitido"),
        ("https://user:senha@sandbox.asaas.com/i/x", "fora_do_permitido"),
        ("https://sandbox.asaas.com:8443/i/x", "fora_do_permitido"),
        ("https://sandbox.asaas.com:443/i/x", "fora_do_permitido"),
        ("https://sandbox.asaas.com/i/x y", "fora_do_permitido"),
        ("https://sandbox.asaas.com/i/x\n", "fora_do_permitido"),
        ("https://sandbox.asaas.com/i/x\t", "fora_do_permitido"),
        ("https://sandbox.asaas.com/i/\x07x", "fora_do_permitido"),
        ("https://sandbox.asaas.com/i/\u2028x", "fora_do_permitido"),
        ("javascript:alert(1)", "fora_do_permitido"),
        ("//sandbox.asaas.com/i/x", "fora_do_permitido"),
        ("https:///i/x", "fora_do_permitido"),
        ("https://sandbox.asaas.com:abc/i/x", "fora_do_permitido"),  # porta inválida não derruba
    ],
)
def test_problema_no_link(link, esperado):
    assert problema_no_link(link, HOSTS) == esperado


def test_sem_hosts_nada_passa():
    assert problema_no_link("https://sandbox.asaas.com/i/abc", frozenset()) == "fora_do_permitido"


def test_hosts_por_ambiente():
    assert HOSTS_DE_FATURA == {URL_SANDBOX: frozenset({"sandbox.asaas.com"})}
