"""Envio dos lembretes de WhatsApp do dia: portões, re-checagem no Asaas, reserva e envio.

Fluxo (todo acesso ao banco restrito a `empresa_id`; nenhuma conexão aberta durante a rede):
1. Fora da janela 08:00–20:00 de São Paulo => ForaDaJanela, antes de tocar no banco ou no Asaas.
2. Lê os lembretes `whatsapp`/`planejado` de hoje, com o envio anterior (se houver).
3. Por lembrete, em ordem: envio anterior (nunca reenviar), autorização e opt-out, telefone,
   número autorizado = destino (a autorização vale só para o número que autorizou), re-checagem
   no Asaas (a cobrança ainda é do mesmo cliente), link, parâmetros (sem caractere barrado),
   corpo montado até 1024 unidades UTF-16, janela de novo, reserva
   `pendente` condicional (lidos de novo do banco: o lembrete ainda `planejado`, o cliente ainda
   autorizado e sem opt-out, o número autorizado ainda o destino e o telefone ainda o texto lido
   no início), envio, e `enviado`/`falhou`.
Barrar num portão não grava em `envios`. Logs e relatório nunca trazem telefone; o link só
aparece na prévia, que só existe no modo falso. Ver docs/adr/0002-envio-no-maximo-uma-vez.md.
"""

import logging
from dataclasses import dataclass
from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, Engine

from vesper_cobranca.asaas.api import LeitorAsaas
from vesper_cobranca.checagem import Motivo, decidir_com_checagem
from vesper_cobranca.db.modelos import Cliente, Cobranca, Envio, LembretePlanejado
from vesper_cobranca.envio.enviador import EnviadorWhatsApp, FalhaEnviador, MensagemWhatsApp
from vesper_cobranca.envio.janela import dentro_da_janela
from vesper_cobranca.envio.modelos import IDIOMA, MODELO_POR_ETAPA, renderizar
from vesper_cobranca.envio.portoes import (
    FORA_DA_JANELA,
    LEMBRETE_MUDOU,
    RESERVADO_POR_OUTRA,
    Barrado,
    barrado_por_envio_anterior,
    portao_autorizacao,
    portao_checagem,
    portao_cliente,
    portao_corpo,
    portao_link,
    portao_numero_autorizado,
    portao_parametros,
    portao_telefone,
)
from vesper_cobranca.regra import Canal, ClienteParaRegra, Etapa
from vesper_cobranca.relogio import FUSO_SP, Relogio, hoje_em_sao_paulo

log = logging.getLogger(__name__)

PLANEJADO = "planejado"
PENDENTE = "pendente"
ENVIADO = "enviado"
FALHOU = "falhou"
FALHA_NO_ENVIO = "falha_no_envio"
AUTORIZACAO_MUDOU = "autorizacao_mudou_antes_da_reserva"
# Detalhes de AUTORIZACAO_MUDOU além de nao_autorizado e optout_whatsapp:
NUMERO_AUTORIZADO_MUDOU = "numero_autorizado_mudou"  # reautorizado com outro número
TELEFONE_MUDOU = "telefone_mudou"  # a sincronização mudou o telefone durante a execução


@dataclass(frozen=True)
class Enviado:
    lembrete_id: int
    cobranca_asaas_id: str
    etapa: Etapa
    modelo: str
    id_provedor: str
    previa: str  # texto renderizado (com o link): só existe no modo falso


@dataclass(frozen=True)
class NaoEnviado:
    lembrete_id: int
    cobranca_asaas_id: str | None  # None só quando a reconsulta recusou o id (fora do formato)
    etapa: Etapa
    motivo: str
    detalhe: str | None


@dataclass(frozen=True)
class RelatorioDeEnvio:
    hoje: date
    enviados: tuple[Enviado, ...]
    nao_enviados: tuple[NaoEnviado, ...]
    houve_falha: bool


class ForaDaJanela(Exception):
    def __init__(self, agora_sp: datetime) -> None:
        super().__init__(f"fora da janela de envio: agora são {agora_sp:%H:%M} em São Paulo")
        self.agora_sp = agora_sp


@dataclass(frozen=True)
class _LembreteDoDia:
    lembrete_id: int
    etapa: Etapa
    cobranca_asaas_id: str
    cliente_asaas_id: str
    nome: str
    telefone: str | None
    autorizado: bool
    autorizado_telefone: str | None
    optout_whatsapp: bool
    envio_status: str | None
    envio_motivo: str | None


def enviar_lembretes(
    engine: Engine,
    leitor: LeitorAsaas,
    enviador: EnviadorWhatsApp,
    relogio: Relogio,
    empresa_id: int,
    hosts_de_fatura: frozenset[str],
) -> RelatorioDeEnvio:
    agora = relogio.agora()
    if not dentro_da_janela(agora):
        raise ForaDaJanela(agora.astimezone(FUSO_SP))
    hoje = hoje_em_sao_paulo(agora)

    with engine.connect() as conexao:
        lembretes = _lembretes_do_dia(conexao, empresa_id, hoje)

    enviados: list[Enviado] = []
    nao_enviados: list[NaoEnviado] = []
    houve_falha = False
    for lembrete in lembretes:
        resultado = _processar(engine, leitor, enviador, relogio, empresa_id, hosts_de_fatura, hoje, lembrete)
        if isinstance(resultado, Enviado):
            log.info(
                "envio_registrado lembrete=%d modelo=%s id_provedor=%s",
                resultado.lembrete_id,
                resultado.modelo,
                resultado.id_provedor,
            )
            enviados.append(resultado)
            continue
        houve_falha = houve_falha or resultado.falha
        # Sem eco: o id que a reconsulta recusou (fora do formato) não é repetido no log nem na
        # saída. O operador acha a linha pelo número do lembrete. Em todo outro motivo, o id
        # aparece como sempre.
        cobranca = (
            None if resultado.motivo == Motivo.ID_FORA_DO_FORMATO.value else lembrete.cobranca_asaas_id
        )
        log.log(
            logging.WARNING if resultado.falha else logging.INFO,
            "envio_nao_realizado lembrete=%d cobranca=%s motivo=%s detalhe=%s",
            lembrete.lembrete_id,
            cobranca,
            resultado.motivo,
            resultado.detalhe,
        )
        nao_enviados.append(
            NaoEnviado(
                lembrete.lembrete_id,
                cobranca,
                lembrete.etapa,
                resultado.motivo,
                resultado.detalhe,
            )
        )

    log.info(
        "envio_concluido hoje=%s enviados=%d nao_enviados=%d falha=%s",
        hoje.isoformat(),
        len(enviados),
        len(nao_enviados),
        houve_falha,
    )
    return RelatorioDeEnvio(hoje, tuple(enviados), tuple(nao_enviados), houve_falha)


def _lembretes_do_dia(conexao: Connection, empresa_id: int, hoje: date) -> list[_LembreteDoDia]:
    lembrete, cobranca, cliente, envio = LembretePlanejado, Cobranca, Cliente, Envio
    consulta = (
        sa.select(
            lembrete.id,
            lembrete.etapa,
            cobranca.asaas_id,
            cliente.asaas_id,
            cliente.nome,
            cliente.telefone,
            cliente.autorizado_whatsapp,
            cliente.autorizado_whatsapp_telefone,
            cliente.optout_whatsapp,
            envio.status,
            envio.motivo,
        )
        .join(
            cobranca,
            sa.and_(cobranca.id == lembrete.cobranca_id, cobranca.empresa_id == lembrete.empresa_id),
        )
        .join(
            cliente,
            sa.and_(cliente.id == cobranca.cliente_id, cliente.empresa_id == cobranca.empresa_id),
        )
        .outerjoin(
            envio, sa.and_(envio.lembrete_id == lembrete.id, envio.empresa_id == lembrete.empresa_id)
        )
        .where(
            lembrete.empresa_id == empresa_id,
            lembrete.canal == Canal.WHATSAPP.value,
            lembrete.status == PLANEJADO,
            lembrete.data_planejada == hoje,
        )
        .order_by(lembrete.id)
    )
    return [
        _LembreteDoDia(
            lembrete_id=linha[0],
            etapa=Etapa(linha[1]),
            cobranca_asaas_id=linha[2],
            cliente_asaas_id=linha[3],
            nome=linha[4],
            telefone=linha[5],
            autorizado=linha[6],
            autorizado_telefone=linha[7],
            optout_whatsapp=linha[8],
            envio_status=linha[9],
            envio_motivo=linha[10],
        )
        for linha in conexao.execute(consulta)
    ]


def _processar(
    engine: Engine,
    leitor: LeitorAsaas,
    enviador: EnviadorWhatsApp,
    relogio: Relogio,
    empresa_id: int,
    hosts_de_fatura: frozenset[str],
    hoje: date,
    lembrete: _LembreteDoDia,
) -> Enviado | Barrado:
    if lembrete.envio_status is not None:
        return barrado_por_envio_anterior(lembrete.envio_status, lembrete.envio_motivo)

    barrado = portao_autorizacao(lembrete.autorizado, lembrete.optout_whatsapp)
    if barrado is not None:
        return barrado
    telefone = portao_telefone(lembrete.telefone)
    if isinstance(telefone, Barrado):
        return telefone
    barrado = portao_numero_autorizado(telefone, lembrete.autorizado_telefone, lembrete.cliente_asaas_id)
    if barrado is not None:
        return barrado
    assert lembrete.telefone is not None  # portao_telefone barra o telefone ausente

    # Rede: nenhuma conexão de banco aberta aqui. Só o canal WhatsApp interessa à regra.
    cliente = ClienteParaRegra(telefone=telefone, email=None, optout_whatsapp=False, optout_email=True)
    decisao = decidir_com_checagem(leitor, lembrete.cobranca_asaas_id, cliente, hoje)
    barrado = portao_checagem(decisao, lembrete.etapa)
    if barrado is not None:
        return barrado
    atual = decisao.atual
    assert atual is not None  # checagem sem motivo sempre traz a cobrança consultada
    barrado = portao_cliente(lembrete.cliente_asaas_id, atual.cliente_asaas_id)
    if barrado is not None:
        return barrado

    link = atual.link_fatura
    barrado = portao_link(link, hosts_de_fatura)
    if barrado is not None:
        return barrado
    assert link is not None  # portao_link barra o link ausente
    parametros = portao_parametros(lembrete.nome, atual.valor_centavos, atual.vencimento, link)
    if isinstance(parametros, Barrado):
        return parametros
    modelo = MODELO_POR_ETAPA[lembrete.etapa]
    barrado = portao_corpo(modelo, parametros)
    if barrado is not None:
        return barrado

    if not dentro_da_janela(relogio.agora()):
        return FORA_DA_JANELA

    reserva = _reservar(
        engine,
        empresa_id,
        lembrete.lembrete_id,
        modelo.nome,
        hoje,
        relogio.agora(),
        destino=telefone,
        telefone_lido=lembrete.telefone,
    )
    if isinstance(reserva, Barrado):
        return reserva

    # Rede: nenhuma conexão de banco aberta aqui. A reserva já está gravada (`pendente`).
    try:
        id_provedor = enviador.enviar(MensagemWhatsApp(telefone, modelo.nome, IDIOMA, parametros))
    except FalhaEnviador as falha:
        motivo = falha.motivo
    except Exception as erro:  # nunca a mensagem: pode trazer o telefone
        motivo = f"erro_inesperado:{type(erro).__name__}"
    else:
        _concluir(engine, empresa_id, reserva, ENVIADO, id_provedor, None, relogio.agora())
        return Enviado(
            lembrete.lembrete_id,
            lembrete.cobranca_asaas_id,
            lembrete.etapa,
            modelo.nome,
            id_provedor,
            renderizar(modelo, parametros),
        )
    _concluir(engine, empresa_id, reserva, FALHOU, None, motivo, relogio.agora())
    return Barrado(FALHA_NO_ENVIO, motivo, True)


def _reservar(
    engine: Engine,
    empresa_id: int,
    lembrete_id: int,
    modelo: str,
    hoje: date,
    agora: datetime,
    *,
    destino: str,
    telefone_lido: str,
) -> int | Barrado:
    """Reserva condicional: só se o lembrete ainda está `planejado` para hoje e ninguém reservou, e
    se o cliente, lido de novo agora (não na leitura do início), ainda está autorizado, sem opt-out,
    com o número autorizado igual ao destino desta mensagem e com o telefone igual ao texto lido no
    início. A conferência do número pega a reautorização com outro número; a do telefone pega a
    sincronização que muda o telefone durante a execução (o número antigo continuaria autorizado,
    mas talvez já não seja do cliente).

    A UNIQUE (lembrete_id) com ON CONFLICT DO NOTHING decide entre execuções simultâneas; o
    FOR SHARE segura o lembrete contra um `planejar` que o cancele durante a reserva. A autorização
    entra por EXISTS, então o FOR SHARE continua só no lembrete (nada de trava em cobrancas, que o
    `planejar` atualiza na mesma transação em que mexe nos lembretes).
    """
    lembrete, cobranca, cliente = LembretePlanejado, Cobranca, Cliente
    cliente_autorizado = sa.exists().where(
        cobranca.id == lembrete.cobranca_id,
        cobranca.empresa_id == lembrete.empresa_id,
        cliente.id == cobranca.cliente_id,
        cliente.empresa_id == cobranca.empresa_id,
        cliente.autorizado_whatsapp.is_(True),
        cliente.optout_whatsapp.is_(False),
        cliente.autorizado_whatsapp_telefone == destino,
        cliente.telefone == telefone_lido,
    )
    origem = (
        sa.select(
            lembrete.empresa_id,
            lembrete.id,
            lembrete.canal,
            sa.literal(modelo, sa.Text),
            sa.literal(PENDENTE, sa.Text),
            sa.literal(agora, sa.DateTime(timezone=True)),
            sa.literal(agora, sa.DateTime(timezone=True)),
        )
        .where(
            lembrete.id == lembrete_id,
            lembrete.empresa_id == empresa_id,
            lembrete.canal == Canal.WHATSAPP.value,
            lembrete.status == PLANEJADO,
            lembrete.data_planejada == hoje,
            cliente_autorizado,
        )
        .with_for_update(read=True)
    )
    inserir = (
        pg_insert(Envio)
        .from_select(
            ["empresa_id", "lembrete_id", "canal", "modelo", "status", "criado_em", "atualizado_em"],
            origem,
        )
        .on_conflict_do_nothing(index_elements=["lembrete_id"])
        .returning(Envio.id)
    )
    with engine.begin() as conexao:
        envio_id = conexao.execute(inserir).scalar_one_or_none()
        if envio_id is not None:
            return envio_id
        return _por_que_nao_reservou(conexao, empresa_id, lembrete_id, hoje, destino, telefone_lido)


def _por_que_nao_reservou(
    conexao: Connection, empresa_id: int, lembrete_id: int, hoje: date, destino: str, telefone_lido: str
) -> Barrado:
    """O INSERT condicional não inseriu: outra execução reservou, o lembrete mudou ou a
    autorização mudou (flag, opt-out, número autorizado ou telefone)."""
    ja_existe = conexao.execute(
        sa.select(Envio.id).where(Envio.lembrete_id == lembrete_id, Envio.empresa_id == empresa_id)
    ).first()
    if ja_existe is not None:
        return RESERVADO_POR_OUTRA
    lembrete, cobranca, cliente = LembretePlanejado, Cobranca, Cliente
    autorizacao = conexao.execute(
        sa.select(
            cliente.autorizado_whatsapp,
            cliente.optout_whatsapp,
            cliente.autorizado_whatsapp_telefone,
            cliente.telefone,
        )
        .join(
            cobranca,
            sa.and_(cobranca.cliente_id == cliente.id, cobranca.empresa_id == cliente.empresa_id),
        )
        .join(
            lembrete,
            sa.and_(lembrete.cobranca_id == cobranca.id, lembrete.empresa_id == cobranca.empresa_id),
        )
        .where(
            lembrete.id == lembrete_id,
            lembrete.empresa_id == empresa_id,
            lembrete.status == PLANEJADO,
            lembrete.data_planejada == hoje,
        )
    ).first()
    if autorizacao is None:
        return LEMBRETE_MUDOU
    barrado = portao_autorizacao(autorizacao[0], autorizacao[1])
    if barrado is not None:
        detalhe: str | None = barrado.motivo
    elif autorizacao[2] != destino:
        detalhe = NUMERO_AUTORIZADO_MUDOU
    elif autorizacao[3] != telefone_lido:
        detalhe = TELEFONE_MUDOU
    else:
        detalhe = None
    return Barrado(AUTORIZACAO_MUDOU, detalhe, False)


def _concluir(
    engine: Engine,
    empresa_id: int,
    envio_id: int,
    status: str,
    id_provedor: str | None,
    motivo: str | None,
    agora: datetime,
) -> None:
    with engine.begin() as conexao:
        conexao.execute(
            sa.update(Envio)
            .where(Envio.id == envio_id, Envio.empresa_id == empresa_id, Envio.status == PENDENTE)
            .values(status=status, id_provedor=id_provedor, motivo=motivo, atualizado_em=agora)
        )
