"""Modelos de mensagem do WhatsApp (rascunho, categoria Utilidade, pt_BR) e seus parâmetros.

O mesmo texto está em docs/modelos-whatsapp.md (um teste garante que não divergem).
"[contato]" é marcador: será preenchido ao criar os modelos na Meta.

Parâmetros, nesta ordem: {{1}} nome, {{2}} valor (R$ 1.234,56), {{3}} vencimento (dd/mm/aaaa),
{{4}} link. Regras assumidas (não estão nas páginas oficiais da Meta; ver as specs):
- nenhum parâmetro vazio, com quebra de linha, tab ou mais de 4 espaços seguidos;
- nenhum parâmetro com caractere de controle, de formatação, surrogate, de uso privado ou não
  atribuído (categorias Cc, Cf, Cs, Co e Cn; os separadores U+2028 e U+2029, das categorias Zl e
  Zp, já caem em "quebra de linha"); o detalhe traz o código do primeiro, nunca o valor;
- o corpo montado, com os parâmetros, até 1024 unidades UTF-16 (`LIMITE_DO_CORPO`).
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType

from vesper_cobranca.dinheiro import formatar_reais
from vesper_cobranca.regra import Etapa
from vesper_cobranca.saneamento import primeiro_barrado

CATEGORIA = "Utilidade"
IDIOMA = "pt_BR"

_RODAPE = (
    "Se já pagou, desconsidere esta mensagem. Dúvidas ou para não receber estes lembretes, "
    "fale com a Vesper pelo [contato]."
)


@dataclass(frozen=True)
class ModeloWhatsApp:
    nome: str
    texto: str


MODELO_POR_ETAPA: Mapping[Etapa, ModeloWhatsApp] = MappingProxyType(
    {
        Etapa.D_MENOS_3: ModeloWhatsApp(
            "vesper_lembrete_vencimento",
            "Olá, {{1}}! Passando para lembrar que a fatura da Vesper no valor de {{2}} vence em "
            "{{3}}. Você pode pagar por este link: {{4}}\n" + _RODAPE,
        ),
        Etapa.D0: ModeloWhatsApp(
            "vesper_vencimento_hoje",
            "Olá, {{1}}! A fatura da Vesper no valor de {{2}} vence hoje, {{3}}.\n"
            "Link para pagamento: {{4}}\n" + _RODAPE,
        ),
        Etapa.D_MAIS_3: ModeloWhatsApp(
            "vesper_fatura_em_aberto",
            "Olá, {{1}}. Ainda não identificamos o pagamento da fatura da Vesper no valor de {{2}}, "
            "que venceu em {{3}}. Para pagar, use este link: {{4}}\n" + _RODAPE,
        ),
    }
)

# Tudo o que str.splitlines() trata como quebra de linha.
_QUEBRAS_DE_LINHA = frozenset(
    "\n\r\v\f"
    "\N{INFORMATION SEPARATOR FOUR}\N{INFORMATION SEPARATOR THREE}\N{INFORMATION SEPARATOR TWO}"
    "\N{NEXT LINE}\N{LINE SEPARATOR}\N{PARAGRAPH SEPARATOR}"
)
_ESPACOS_DEMAIS = re.compile(" {5,}")  # só U+0020 conta (declarado)
_MARCADOR = re.compile(r"\{\{([1-4])\}\}")
# Regra assumida (ver a spec do PR A de segurança): o corpo montado, com os parâmetros, até 1024
# unidades UTF-16. A Meta confirma 1024 para o texto do modelo; a unidade de contagem não.
LIMITE_DO_CORPO = 1024


class ParametroInvalido(ValueError):
    """Parâmetro que a Meta recusaria. A mensagem diz qual e por quê, nunca o valor."""

    def __init__(self, posicao: int, problema: str) -> None:
        super().__init__(f"{{{{{posicao}}}}} {problema}")
        self.posicao = posicao
        self.problema = problema


def validar_parametro(posicao: int, valor: str) -> None:
    if not valor.strip():
        raise ParametroInvalido(posicao, "vazio")
    if any(caractere in _QUEBRAS_DE_LINHA for caractere in valor):
        raise ParametroInvalido(posicao, "contém quebra de linha")
    if "\t" in valor:
        raise ParametroInvalido(posicao, "contém tab")
    if _ESPACOS_DEMAIS.search(valor):
        raise ParametroInvalido(posicao, "tem mais de 4 espaços seguidos")
    proibido = primeiro_barrado(valor)
    if proibido is not None:
        raise ParametroInvalido(posicao, f"contém caractere proibido U+{ord(proibido):04X}")


def montar_parametros(
    nome: str, valor_centavos: int, vencimento: date, link: str
) -> tuple[str, str, str, str]:
    parametros = (nome, formatar_reais(valor_centavos), f"{vencimento:%d/%m/%Y}", link)
    for posicao, valor in enumerate(parametros, start=1):
        validar_parametro(posicao, valor)
    return parametros


def unidades_utf16(texto: str) -> int:
    """Tamanho em UTF-16: um caractere acima de U+FFFF conta 2. Sem codificar (surrogate não quebra)."""
    return sum(2 if ord(caractere) > 0xFFFF else 1 for caractere in texto)


def renderizar(modelo: ModeloWhatsApp, parametros: tuple[str, str, str, str]) -> str:
    """Pré-visualização: troca {{1}}..{{4}} numa passada só (um parâmetro nunca é re-substituído)."""
    return _MARCADOR.sub(lambda achado: parametros[int(achado.group(1)) - 1], modelo.texto)
