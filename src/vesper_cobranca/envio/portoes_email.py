"""Portões do envio de e-mail (puros), no desenho de `envio/portoes.py`, que não muda.

Cada portão passa (None ou o valor normalizado) ou barra. `Barrado.falha` decide o código de
saída: True = falha ou dado ruim de cliente autorizado (saída 1); False = bloqueio legítimo
(saída 0). Barrar num portão não grava nada em `envios`. O detalhe nunca contém endereço, nome ou
valor de parâmetro. Os portões neutros (envio anterior, cliente, link) são os do WhatsApp.
"""

from vesper_cobranca.checagem import Decisao, Motivo
from vesper_cobranca.envio.endereco import endereco_email
from vesper_cobranca.envio.modelos import ParametroInvalido
from vesper_cobranca.envio.modelos_email import NomeGenerico, escolher_nome
from vesper_cobranca.envio.portoes import Barrado
from vesper_cobranca.regra import Canal, Etapa, LembreteDoDia

REMETENTE_NAO_CONFIGURADO = Barrado("remetente_nao_configurado", None, True)
REMETENTE_INVALIDO = Barrado("remetente_invalido", None, True)


def portao_autorizacao_email(autorizado: bool, optout_email: bool) -> Barrado | None:
    if not autorizado:
        return Barrado("nao_autorizado", None, False)
    if optout_email:
        return Barrado("optout_email", None, False)
    return None


def portao_endereco(email: str | None) -> str | Barrado:
    normalizado = endereco_email(email)
    if normalizado is None:
        return Barrado("email_invalido", None, True)  # nunca o endereço no detalhe
    return normalizado


def portao_endereco_autorizado(
    destino: str, endereco_autorizado: str | None, cliente_asaas_id: str
) -> Barrado | None:
    """O e-mail de destino é o endereço que autorizou? Os dois já vêm normalizados.

    Diferente (o e-mail mudou no Asaas depois da autorização) é falha: alguém precisa reautorizar
    ou revogar. O detalhe diz qual cliente, nunca o endereço.
    """
    if destino != endereco_autorizado:
        return Barrado("email_mudou_desde_autorizacao", f"cliente={cliente_asaas_id}", True)
    return None


def portao_remetente(remetente: str | None) -> str | Barrado:
    """O remetente configurado, normalizado. Ausente ou fora da regra barra, sem o valor."""
    if not remetente:
        return REMETENTE_NAO_CONFIGURADO
    normalizado = endereco_email(remetente)
    if normalizado is None:
        return REMETENTE_INVALIDO
    return normalizado


def portao_checagem_email(decisao: Decisao, etapa: Etapa) -> Barrado | None:
    """Re-checagem no Asaas: a cobrança ainda pede ESTE lembrete de e-mail hoje?"""
    if decisao.motivo is Motivo.SEM_ETAPA_APOS_CHECAGEM:
        return Barrado("etapa_mudou", decisao.detalhe, False)
    if decisao.motivo is not None:
        return Barrado(decisao.motivo.value, decisao.detalhe, decisao.falha)
    if LembreteDoDia(etapa, Canal.EMAIL) not in decisao.lembretes:
        assert decisao.atual is not None  # sem motivo, a checagem sempre traz a cobrança atual
        return Barrado("etapa_mudou", f"vencimento={decisao.atual.vencimento.isoformat()}", False)
    return None


def portao_nome(nome: str) -> str | NomeGenerico | Barrado:
    """O nome da saudação, o motivo da saudação genérica, ou barrado pela validação do WhatsApp."""
    try:
        return escolher_nome(nome)
    except ParametroInvalido as erro:
        return Barrado("parametro_invalido", str(erro), True)
