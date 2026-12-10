"""Configuração lida do ambiente. A chave do Asaas fica embrulhada em `Segredo`."""

from collections.abc import Mapping
from dataclasses import dataclass, field

URL_SANDBOX = "https://api-sandbox.asaas.com/v3"


class ConfiguracaoInvalida(Exception):
    """Configuração ausente ou proibida. A mensagem nunca contém valores sensíveis."""


class Segredo:
    """Valor sensível que não aparece em repr/str/log. Só `revelar()` devolve o conteúdo."""

    __slots__ = ("_valor",)

    def __init__(self, valor: str) -> None:
        self._valor = valor

    def revelar(self) -> str:
        return self._valor

    def __repr__(self) -> str:
        return "Segredo(***)"

    __str__ = __repr__


@dataclass(frozen=True)
class Configuracao:
    url_banco: str = field(repr=False)  # contém a senha do banco
    asaas_url: str
    asaas_chave: Segredo
    # Remetente do e-mail: opcional (sem ele, o canal e-mail barra antes da reserva) e fora do
    # repr. Lido sem strip: quem valida é o portão do remetente, que recusa o que vier torto.
    email_remetente: str | None = field(default=None, repr=False)


def ler_configuracao(ambiente: Mapping[str, str]) -> Configuracao:
    url_banco = (ambiente.get("VESPER_DATABASE_URL") or "").strip()
    if not url_banco:
        raise ConfiguracaoInvalida("VESPER_DATABASE_URL não definida")
    chave = (ambiente.get("ASAAS_API_KEY") or "").strip()
    if not chave:
        raise ConfiguracaoInvalida("ASAAS_API_KEY não definida")
    asaas_url = (ambiente.get("ASAAS_BASE_URL") or URL_SANDBOX).strip().rstrip("/")
    if asaas_url != URL_SANDBOX:
        # Não ecoa o valor recebido: alguém pode ter colado a chave na variável errada.
        raise ConfiguracaoInvalida(
            f"ASAAS_BASE_URL precisa ser o sandbox ({URL_SANDBOX}); "
            "produção está fora do escopo deste incremento"
        )
    return Configuracao(
        url_banco=url_banco,
        asaas_url=asaas_url,
        asaas_chave=Segredo(chave),
        email_remetente=ambiente.get("VESPER_EMAIL_REMETENTE") or None,
    )
