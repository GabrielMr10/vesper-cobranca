"""Configuração lida do ambiente. A chave do Asaas fica embrulhada em `Segredo`.

O ambiente é explícito (`VESPER_AMBIENTE`, sem valor padrão) e escolhe a URL do Asaas, que vem de
uma constante, e o prefixo que a chave tem de ter. Nenhuma mensagem de erro repete o valor
recebido: alguém pode ter colado a chave na variável errada.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum, StrEnum
from types import MappingProxyType


class Ambiente(StrEnum):
    SANDBOX = "sandbox"
    PRODUCAO = "producao"


URL_DO_ASAAS: Mapping[Ambiente, str] = MappingProxyType(
    {
        Ambiente.SANDBOX: "https://api-sandbox.asaas.com/v3",
        Ambiente.PRODUCAO: "https://api.asaas.com/v3",
    }
)
URL_SANDBOX = URL_DO_ASAAS[Ambiente.SANDBOX]

# Montado em partes, como nos testes: nenhum arquivo do repositório tem texto com forma de chave.
_PREFIXO_DO_ASAAS = "$" + "aact_"
PREFIXO_DA_CHAVE: Mapping[Ambiente, str] = MappingProxyType(
    {
        Ambiente.SANDBOX: _PREFIXO_DO_ASAAS + "hmlg_",
        Ambiente.PRODUCAO: _PREFIXO_DO_ASAAS + "prod_",
    }
)
_VALORES_DO_AMBIENTE = frozenset(ambiente.value for ambiente in Ambiente)


class Modo(Enum):
    """Formato da saída e do log: texto no sandbox; JSON, só no stdout, em qualquer outro caso."""

    TEXTO = "texto"
    JSON = "json"


def modo_de_saida(ambiente: Mapping[str, str]) -> Modo:
    """Texto só com `VESPER_AMBIENTE` exatamente `sandbox`. Ausente, torto ou `producao`: JSON.

    Falha fechada também no formato: o relatório de texto tem nome e valor, e um ambiente torto
    nunca o imprime. Lê só `VESPER_AMBIENTE` e não valida: quem recusa é `ler_configuracao`."""
    return Modo.TEXTO if ambiente.get("VESPER_AMBIENTE") == Ambiente.SANDBOX.value else Modo.JSON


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
    ambiente: Ambiente
    url_banco: str = field(repr=False)  # contém a senha do banco
    asaas_url: str
    asaas_chave: Segredo
    # Remetente do e-mail: opcional (sem ele, o canal e-mail barra antes da reserva) e fora do
    # repr. Lido sem strip: quem valida é o portão do remetente, que recusa o que vier torto.
    email_remetente: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class ConfiguracaoDoBanco:
    """O que o `migrar` lê: o ambiente e a URL do banco, nada do Asaas."""

    ambiente: Ambiente
    url_banco: str = field(repr=False)  # contém a senha do banco


def ler_ambiente(ambiente: Mapping[str, str]) -> Ambiente:
    """Exatamente `sandbox` ou `producao`: sem valor padrão, sem strip, sem trocar maiúsculas."""
    valor = ambiente.get("VESPER_AMBIENTE")
    if valor is None:
        raise ConfiguracaoInvalida("VESPER_AMBIENTE não definida: use sandbox ou producao")
    if valor not in _VALORES_DO_AMBIENTE:
        raise ConfiguracaoInvalida(
            "VESPER_AMBIENTE inválida: use exatamente sandbox ou producao, em minúsculas e sem espaços"
        )
    return Ambiente(valor)


def _ler_url_banco(ambiente: Mapping[str, str]) -> str:
    url_banco = (ambiente.get("VESPER_DATABASE_URL") or "").strip()
    if not url_banco:
        raise ConfiguracaoInvalida("VESPER_DATABASE_URL não definida")
    return url_banco


def _conferir_prefixo(chave: str, ambiente: Ambiente) -> None:
    """A chave tem o prefixo do ambiente e corpo depois dele; cada outro caso tem a sua recusa."""
    prefixo = PREFIXO_DA_CHAVE[ambiente]
    if chave.startswith(prefixo) and len(chave) > len(prefixo):
        return
    for outro, prefixo_do_outro in PREFIXO_DA_CHAVE.items():
        if outro is not ambiente and chave.startswith(prefixo_do_outro) and len(chave) > len(prefixo_do_outro):
            raise ConfiguracaoInvalida(f"ASAAS_API_KEY é de {outro.value}, e VESPER_AMBIENTE é {ambiente.value}")
    tem_prefixo_novo = chave.startswith(tuple(PREFIXO_DA_CHAVE.values()))
    if chave.startswith(_PREFIXO_DO_ASAAS) and not tem_prefixo_novo and len(chave) > len(_PREFIXO_DO_ASAAS):
        raise ConfiguracaoInvalida("ASAAS_API_KEY no formato antigo: gere uma chave nova no Asaas")
    raise ConfiguracaoInvalida(
        "ASAAS_API_KEY não é uma chave do Asaas (no painel, ponha o valor entre aspas simples)"
    )


def ler_configuracao(ambiente: Mapping[str, str]) -> Configuracao:
    ambiente_lido = ler_ambiente(ambiente)
    if "ASAAS_BASE_URL" in ambiente:
        raise ConfiguracaoInvalida("ASAAS_BASE_URL não é aceita: a URL do Asaas vem de VESPER_AMBIENTE; tire a variável")
    url_banco = _ler_url_banco(ambiente)
    chave = (ambiente.get("ASAAS_API_KEY") or "").strip()
    if not chave:
        raise ConfiguracaoInvalida("ASAAS_API_KEY não definida ou vazia (no painel, ponha o valor entre aspas simples)")
    _conferir_prefixo(chave, ambiente_lido)
    return Configuracao(
        ambiente=ambiente_lido,
        url_banco=url_banco,
        asaas_url=URL_DO_ASAAS[ambiente_lido],
        asaas_chave=Segredo(chave),
        email_remetente=ambiente.get("VESPER_EMAIL_REMETENTE") or None,
    )


def ler_configuracao_do_banco(ambiente: Mapping[str, str]) -> ConfiguracaoDoBanco:
    return ConfiguracaoDoBanco(ambiente=ler_ambiente(ambiente), url_banco=_ler_url_banco(ambiente))
