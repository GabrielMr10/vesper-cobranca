r"""Textos do lembrete por e-mail (texto puro, pt_BR) e a regra do nome do cliente.

Os mesmos textos estão em docs/modelos-email.md (um teste garante que não divergem). Aprovados
pelo dono em 2026-12-09, com o rodapé de três linhas.

Marcadores: {{1}} nome (só na saudação), {{2}} valor (R$ 1.234,56), {{3}} vencimento
(dd/mm/aaaa). O assunto é ASCII: valor e vencimento são formatados por nós, e o texto fixo não tem
acento, então o `Subject` nunca vira encoded-word. O nome nunca entra em cabeçalho.

O nome do cliente (`escolher_nome`), nesta ordem:
1. a validação do WhatsApp (`validar_parametro`): se falhar, o envio é barrado;
2. acima de `LIMITE_DO_NOME` pontos de código, saudação genérica (`longo`);
3. com cara de link, saudação genérica (`parece_link`), procurada no texto em NFKC (que traz as
   formas de largura total para ASCII): `://`, `www.`, `@`, ou um ponto (`.` ou `\u3002`) com um
   caractere que não é espaço antes e duas letras de qualquer alfabeto logo depois.
"""

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import Enum
from types import MappingProxyType

from vesper_cobranca.dinheiro import formatar_reais
from vesper_cobranca.envio.modelos import validar_parametro
from vesper_cobranca.regra import Etapa

LIMITE_DO_NOME = 100

RODAPE = (
    "Se já pagou, desconsidere esta mensagem.\n"
    "Nosso link de pagamento é sempre do Asaas. Desconfie de qualquer outro.\n"
    "Se tiver dúvidas ou não quiser mais receber estes lembretes por e-mail, responda a esta mensagem."
)
ASSINATURA = "Vesper"

_PONTOS = ".\u3002"  # o ponto e o ponto ideográfico (o NFKC não o traz para ".")
_VALOR_E_VENCIMENTO = re.compile(r"\{\{([23])\}\}")


class NomeGenerico(Enum):
    LONGO = "longo"
    PARECE_LINK = "parece_link"


@dataclass(frozen=True)
class ModeloEmail:
    nome: str
    assunto: str
    saudacao: str
    saudacao_generica: str
    frase: str
    chamada: str


MODELO_EMAIL_POR_ETAPA: Mapping[Etapa, ModeloEmail] = MappingProxyType(
    {
        Etapa.D_MENOS_3: ModeloEmail(
            nome="email_lembrete_vencimento",
            assunto="Lembrete: fatura da Vesper de {{2}} vence em {{3}}",
            saudacao="Olá, {{1}}!",
            saudacao_generica="Olá!",
            frase="Passando para lembrar que a fatura da Vesper no valor de {{2}} vence em {{3}}.",
            chamada="Você pode pagar por este link:",
        ),
        Etapa.D0: ModeloEmail(
            nome="email_vencimento_hoje",
            assunto="Sua fatura da Vesper de {{2}} vence hoje, {{3}}",
            saudacao="Olá, {{1}}!",
            saudacao_generica="Olá!",
            frase="A fatura da Vesper no valor de {{2}} vence hoje, {{3}}.",
            chamada="Link para pagamento:",
        ),
        Etapa.D_MAIS_3: ModeloEmail(
            nome="email_fatura_em_aberto",
            assunto="Fatura da Vesper de {{2}} vencida em {{3}}",
            saudacao="Olá, {{1}}.",
            saudacao_generica="Olá.",
            frase="Ainda não identificamos o pagamento da fatura da Vesper no valor de {{2}}, que venceu em {{3}}.",
            chamada="Para pagar, use este link:",
        ),
    }
)


def _parece_link(texto: str) -> bool:
    if "://" in texto or "www." in texto.casefold() or "@" in texto:
        return True
    for i, caractere in enumerate(texto):
        if caractere in _PONTOS and i > 0 and not texto[i - 1].isspace():
            depois = texto[i + 1 : i + 3]
            if len(depois) == 2 and depois.isalpha():
                return True
    return False


def escolher_nome(nome: str) -> str | NomeGenerico:
    """O nome que vai na saudação, ou o motivo da saudação genérica.

    Levanta `ParametroInvalido` (posição 1, sem o valor) quando a validação do WhatsApp recusa.
    """
    validar_parametro(1, nome)
    if len(nome) > LIMITE_DO_NOME:
        return NomeGenerico.LONGO
    if _parece_link(unicodedata.normalize("NFKC", nome)):
        return NomeGenerico.PARECE_LINK
    return nome


def _valor_e_vencimento(texto: str, valor: str, vencimento: str) -> str:
    """Troca {{2}} e {{3}} numa passada só, sobre o texto do modelo (nada é re-substituído)."""
    return _VALOR_E_VENCIMENTO.sub(lambda achado: valor if achado.group(1) == "2" else vencimento, texto)


def renderizar_assunto(modelo: ModeloEmail, valor: str, vencimento: str) -> str:
    return _valor_e_vencimento(modelo.assunto, valor, vencimento)


def renderizar_corpo(
    modelo: ModeloEmail, nome: str | NomeGenerico, valor: str, vencimento: str, link: str
) -> str:
    """O corpo em texto puro. O nome entra só na saudação, por uma troca sobre o texto do modelo."""
    saudacao = modelo.saudacao_generica if isinstance(nome, NomeGenerico) else modelo.saudacao.replace("{{1}}", nome)
    blocos = (
        saudacao,
        _valor_e_vencimento(modelo.frase, valor, vencimento),
        modelo.chamada + "\n" + link,
        RODAPE,
        ASSINATURA,
    )
    return "\n\n".join(blocos) + "\n"


def montar_assunto(modelo: ModeloEmail, valor_centavos: int, vencimento: date) -> str:
    return renderizar_assunto(modelo, formatar_reais(valor_centavos), f"{vencimento:%d/%m/%Y}")


def montar_corpo(
    modelo: ModeloEmail, nome: str | NomeGenerico, valor_centavos: int, vencimento: date, link: str
) -> str:
    return renderizar_corpo(modelo, nome, formatar_reais(valor_centavos), f"{vencimento:%d/%m/%Y}", link)
