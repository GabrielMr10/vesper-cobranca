"""Portões do envio (puros). Cada portão passa (None ou o valor normalizado) ou barra.

`Barrado.falha` decide o código de saída: True = falha ou dado ruim de cliente autorizado
(saída 1); False = bloqueio legítimo (saída 0). Barrar num portão não grava nada em `envios`.
O detalhe nunca contém telefone, link ou valor de parâmetro.
"""

from dataclasses import dataclass
from datetime import date

from vesper_cobranca.checagem import Decisao, Motivo
from vesper_cobranca.envio.link import problema_no_link
from vesper_cobranca.envio.modelos import (
    LIMITE_DO_CORPO,
    ModeloWhatsApp,
    ParametroInvalido,
    montar_parametros,
    renderizar,
    unidades_utf16,
)
from vesper_cobranca.envio.telefone import celular_e164
from vesper_cobranca.regra import Canal, Etapa, LembreteDoDia


@dataclass(frozen=True)
class Barrado:
    motivo: str
    detalhe: str | None
    falha: bool


FORA_DA_JANELA = Barrado("fora_da_janela", None, True)
RESERVADO_POR_OUTRA = Barrado("reservado_por_outra_execucao", None, False)
LEMBRETE_MUDOU = Barrado("lembrete_mudou_antes_da_reserva", None, False)


def portao_autorizacao(autorizado: bool, optout_whatsapp: bool) -> Barrado | None:
    if not autorizado:
        return Barrado("nao_autorizado", None, False)
    if optout_whatsapp:
        return Barrado("optout_whatsapp", None, False)
    return None


def portao_telefone(telefone: str | None) -> str | Barrado:
    e164 = celular_e164(telefone)
    if e164 is None:
        return Barrado("telefone_invalido", None, True)  # nunca os dígitos no detalhe
    return e164


def portao_numero_autorizado(
    destino: str, numero_autorizado: str | None, cliente_asaas_id: str
) -> Barrado | None:
    """O número de destino é o número que autorizou? Os dois já vêm normalizados (E.164).

    Diferente (o celular mudou no Asaas depois da autorização) é falha: alguém precisa
    reautorizar ou revogar. O detalhe diz qual cliente, nunca o número.
    """
    if destino != numero_autorizado:
        return Barrado("telefone_mudou_desde_autorizacao", f"cliente={cliente_asaas_id}", True)
    return None


def portao_checagem(decisao: Decisao, etapa: Etapa) -> Barrado | None:
    """Re-checagem no Asaas: a cobrança ainda pede ESTE lembrete de WhatsApp hoje?"""
    if decisao.motivo is Motivo.SEM_ETAPA_APOS_CHECAGEM:
        return Barrado("etapa_mudou", decisao.detalhe, False)
    if decisao.motivo is not None:
        return Barrado(decisao.motivo.value, decisao.detalhe, decisao.falha)
    if LembreteDoDia(etapa, Canal.WHATSAPP) not in decisao.lembretes:
        assert decisao.atual is not None  # sem motivo, a checagem sempre traz a cobrança atual
        return Barrado("etapa_mudou", f"vencimento={decisao.atual.vencimento.isoformat()}", False)
    return None


def portao_cliente(cliente_do_lembrete: str, cliente_consultado: str) -> Barrado | None:
    """A cobrança consultada ainda é do cliente do lembrete? Senão, o link dela iria para outro."""
    if cliente_consultado != cliente_do_lembrete:
        return Barrado("cliente_divergente", None, True)
    return None


def portao_link(link: str | None, hosts: frozenset[str]) -> Barrado | None:
    problema = problema_no_link(link, hosts)
    if problema is not None:
        return Barrado("link_invalido", problema, True)
    return None


def portao_parametros(
    nome: str, valor_centavos: int, vencimento: date, link: str
) -> tuple[str, str, str, str] | Barrado:
    try:
        return montar_parametros(nome, valor_centavos, vencimento, link)
    except ParametroInvalido as erro:
        return Barrado("parametro_invalido", str(erro), True)


def portao_corpo(modelo: ModeloWhatsApp, parametros: tuple[str, str, str, str]) -> Barrado | None:
    """Corpo montado acima de 1024 unidades UTF-16 não envia (regra assumida). O detalhe traz só o
    tamanho, nunca o texto."""
    tamanho = unidades_utf16(renderizar(modelo, parametros))
    if tamanho > LIMITE_DO_CORPO:
        return Barrado("corpo_acima_do_limite", f"{tamanho} de {LIMITE_DO_CORPO}", True)
    return None


def barrado_por_envio_anterior(status: str, motivo: str | None) -> Barrado:
    """Já existe linha em `envios` para o lembrete: no máximo uma vez, nunca reenviar."""
    if status == "enviado":
        return Barrado("ja_enviado", None, False)
    if status == "falhou":
        return Barrado("falhou_antes", motivo, False)
    if status == "pendente":
        return Barrado("pendente_sem_confirmacao", None, True)
    raise ValueError(f"status de envio desconhecido: {status!r}")
