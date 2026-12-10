"""Envio dos lembretes de e-mail do dia: portões, re-checagem no Asaas, montagem, reserva e envio.

No desenho de `envio/orquestracao.py`, que não muda. Fluxo (todo acesso ao banco restrito a
`empresa_id`; nenhuma conexão aberta durante a rede):
1. Fora da janela 08:00–20:00 de São Paulo => ForaDaJanela, antes de tocar no banco ou no Asaas.
2. Lê os lembretes `email`/`planejado` de hoje, com o envio anterior (se houver).
3. Por lembrete, em ordem: envio anterior (nunca reenviar), autorização e opt-out, endereço
   válido, endereço = endereço autorizado (a autorização vale só para o endereço que autorizou),
   remetente, re-checagem no Asaas (a cobrança ainda é do mesmo cliente), link, nome, montagem
   da mensagem, janela de novo, reserva `pendente` condicional (lidos de novo do banco: o lembrete
   ainda `planejado`, o cliente ainda autorizado e sem opt-out, o endereço autorizado ainda o
   destino e o e-mail ainda o texto lido no início), envio, e `enviado`/`falhou`.
Barrar num portão não grava em `envios`. Logs e relatório nunca trazem endereço, nome, corpo ou
remetente. Não há prévia: o texto só existe nos bytes entregues ao enviador.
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
from vesper_cobranca.envio.enviador import FalhaEnviador
from vesper_cobranca.envio.enviador_email import EnviadorEmail
from vesper_cobranca.envio.janela import dentro_da_janela
from vesper_cobranca.envio.mensagem_email import MensagemRecusada, montar_mensagem
from vesper_cobranca.envio.modelos_email import MODELO_EMAIL_POR_ETAPA, NomeGenerico, montar_assunto, montar_corpo
from vesper_cobranca.envio.orquestracao import (
    AUTORIZACAO_MUDOU,
    ENVIADO,
    FALHA_NO_ENVIO,
    FALHOU,
    PENDENTE,
    PLANEJADO,
    ForaDaJanela,
    NaoEnviado,
    _concluir,
)
from vesper_cobranca.envio.portoes import (
    FORA_DA_JANELA,
    LEMBRETE_MUDOU,
    RESERVADO_POR_OUTRA,
    Barrado,
    barrado_por_envio_anterior,
    portao_cliente,
    portao_link,
)
from vesper_cobranca.envio.portoes_email import (
    portao_autorizacao_email,
    portao_checagem_email,
    portao_endereco,
    portao_endereco_autorizado,
    portao_nome,
    portao_remetente,
)
from vesper_cobranca.regra import Canal, ClienteParaRegra, Etapa
from vesper_cobranca.relogio import FUSO_SP, Relogio, hoje_em_sao_paulo

log = logging.getLogger(__name__)

MENSAGEM_INVALIDA = "mensagem_invalida"
# Detalhes de AUTORIZACAO_MUDOU além de nao_autorizado e optout_email:
ENDERECO_AUTORIZADO_MUDOU = "endereco_autorizado_mudou"  # reautorizado com outro endereço
EMAIL_MUDOU = "email_mudou"  # a sincronização mudou o e-mail durante a execução


@dataclass(frozen=True)
class EnviadoEmail:
    lembrete_id: int
    cobranca_asaas_id: str
    etapa: Etapa
    modelo: str
    id_provedor: str


@dataclass(frozen=True)
class RelatorioDeEnvioEmail:
    hoje: date
    enviados: tuple[EnviadoEmail, ...]
    nao_enviados: tuple[NaoEnviado, ...]
    houve_falha: bool


@dataclass(frozen=True)
class _LembreteDoDia:
    lembrete_id: int
    etapa: Etapa
    cobranca_asaas_id: str
    cliente_asaas_id: str
    nome: str
    email: str | None
    autorizado: bool
    autorizado_endereco: str | None
    optout_email: bool
    envio_status: str | None
    envio_motivo: str | None


def enviar_lembretes_email(
    engine: Engine,
    leitor: LeitorAsaas,
    enviador: EnviadorEmail,
    relogio: Relogio,
    empresa_id: int,
    hosts_de_fatura: frozenset[str],
    remetente: str | None,
) -> RelatorioDeEnvioEmail:
    agora = relogio.agora()
    if not dentro_da_janela(agora):
        raise ForaDaJanela(agora.astimezone(FUSO_SP))
    hoje = hoje_em_sao_paulo(agora)

    with engine.connect() as conexao:
        lembretes = _lembretes_do_dia(conexao, empresa_id, hoje)

    enviados: list[EnviadoEmail] = []
    nao_enviados: list[NaoEnviado] = []
    houve_falha = False
    for lembrete in lembretes:
        resultado = _processar(
            engine, leitor, enviador, relogio, empresa_id, hosts_de_fatura, remetente, hoje, lembrete
        )
        if isinstance(resultado, EnviadoEmail):
            log.info(
                "envio_email_registrado lembrete=%d modelo=%s id_provedor=%s",
                resultado.lembrete_id,
                resultado.modelo,
                resultado.id_provedor,
            )
            enviados.append(resultado)
            continue
        houve_falha = houve_falha or resultado.falha
        # Sem eco: o id que a reconsulta recusou (fora do formato) não é repetido no log nem no
        # relatório. A decisão é pelo motivo, como no WhatsApp, e nunca pelo id que volta na
        # decisão. Em todo outro motivo, o id aparece como sempre.
        cobranca = (
            None if resultado.motivo == Motivo.ID_FORA_DO_FORMATO.value else lembrete.cobranca_asaas_id
        )
        log.log(
            logging.WARNING if resultado.falha else logging.INFO,
            "envio_email_nao_realizado lembrete=%d cobranca=%s motivo=%s detalhe=%s",
            lembrete.lembrete_id,
            cobranca,
            resultado.motivo,
            resultado.detalhe,
        )
        nao_enviados.append(
            NaoEnviado(lembrete.lembrete_id, cobranca, lembrete.etapa, resultado.motivo, resultado.detalhe)
        )

    log.info(
        "envio_email_concluido hoje=%s enviados=%d nao_enviados=%d falha=%s",
        hoje.isoformat(),
        len(enviados),
        len(nao_enviados),
        houve_falha,
    )
    return RelatorioDeEnvioEmail(hoje, tuple(enviados), tuple(nao_enviados), houve_falha)


def _lembretes_do_dia(conexao: Connection, empresa_id: int, hoje: date) -> list[_LembreteDoDia]:
    lembrete, cobranca, cliente, envio = LembretePlanejado, Cobranca, Cliente, Envio
    consulta = (
        sa.select(
            lembrete.id,
            lembrete.etapa,
            cobranca.asaas_id,
            cliente.asaas_id,
            cliente.nome,
            cliente.email,
            cliente.autorizado_email,
            cliente.autorizado_email_endereco,
            cliente.optout_email,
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
            lembrete.canal == Canal.EMAIL.value,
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
            email=linha[5],
            autorizado=linha[6],
            autorizado_endereco=linha[7],
            optout_email=linha[8],
            envio_status=linha[9],
            envio_motivo=linha[10],
        )
        for linha in conexao.execute(consulta)
    ]


def _processar(
    engine: Engine,
    leitor: LeitorAsaas,
    enviador: EnviadorEmail,
    relogio: Relogio,
    empresa_id: int,
    hosts_de_fatura: frozenset[str],
    remetente_configurado: str | None,
    hoje: date,
    lembrete: _LembreteDoDia,
) -> EnviadoEmail | Barrado:
    if lembrete.envio_status is not None:
        return barrado_por_envio_anterior(lembrete.envio_status, lembrete.envio_motivo)

    barrado = portao_autorizacao_email(lembrete.autorizado, lembrete.optout_email)
    if barrado is not None:
        return barrado
    destino = portao_endereco(lembrete.email)
    if isinstance(destino, Barrado):
        return destino
    barrado = portao_endereco_autorizado(destino, lembrete.autorizado_endereco, lembrete.cliente_asaas_id)
    if barrado is not None:
        return barrado
    assert lembrete.email is not None  # portao_endereco barra o e-mail ausente
    # O remetente vem antes da reconsulta: sem ele, nada é consultado nem reservado, e uma
    # execução posterior no mesmo dia, já com o remetente, envia.
    remetente = portao_remetente(remetente_configurado)
    if isinstance(remetente, Barrado):
        return remetente

    # Rede: nenhuma conexão de banco aberta aqui. Só o canal e-mail interessa à regra.
    cliente = ClienteParaRegra(telefone=None, email=destino, optout_whatsapp=True, optout_email=False)
    decisao = decidir_com_checagem(leitor, lembrete.cobranca_asaas_id, cliente, hoje)
    barrado = portao_checagem_email(decisao, lembrete.etapa)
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
    nome = portao_nome(lembrete.nome)
    if isinstance(nome, Barrado):
        return nome
    if isinstance(nome, NomeGenerico):
        log.info("envio_email_nome_generico lembrete=%d motivo=%s", lembrete.lembrete_id, nome.value)

    modelo = MODELO_EMAIL_POR_ETAPA[lembrete.etapa]
    assunto = montar_assunto(modelo, atual.valor_centavos, atual.vencimento)
    corpo = montar_corpo(modelo, nome, atual.valor_centavos, atual.vencimento, link)
    try:
        mensagem = montar_mensagem(remetente, destino, assunto, corpo, relogio.agora())
    except MensagemRecusada as erro:  # a segunda conferência; qualquer outro erro sobe
        return Barrado(MENSAGEM_INVALIDA, erro.campo, True)

    if not dentro_da_janela(relogio.agora()):
        return FORA_DA_JANELA

    reserva = _reservar(
        engine,
        empresa_id,
        lembrete.lembrete_id,
        modelo.nome,
        hoje,
        relogio.agora(),
        destino=destino,
        email_lido=lembrete.email,
    )
    if isinstance(reserva, Barrado):
        return reserva

    # Rede: nenhuma conexão de banco aberta aqui. A reserva já está gravada (`pendente`).
    try:
        id_provedor = enviador.enviar(mensagem)
    except FalhaEnviador as falha:
        motivo = falha.motivo
    except Exception as erro:  # nunca a mensagem: pode trazer o endereço
        motivo = f"erro_inesperado:{type(erro).__name__}"
    else:
        _concluir(engine, empresa_id, reserva, ENVIADO, id_provedor, None, relogio.agora())
        return EnviadoEmail(
            lembrete.lembrete_id, lembrete.cobranca_asaas_id, lembrete.etapa, modelo.nome, id_provedor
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
    email_lido: str,
) -> int | Barrado:
    """Reserva condicional, como a do WhatsApp: só se o lembrete ainda está `planejado` para hoje
    e ninguém reservou, e se o cliente, lido de novo agora, ainda está autorizado, sem opt-out,
    com o endereço autorizado igual ao destino desta mensagem e com o e-mail igual ao texto lido no
    início. A conferência do endereço pega a reautorização com outro endereço; a do e-mail pega a
    sincronização que muda o e-mail durante a execução.

    A UNIQUE (lembrete_id) com ON CONFLICT DO NOTHING decide entre execuções simultâneas; o
    FOR SHARE segura o lembrete contra um `planejar` que o cancele durante a reserva. A autorização
    entra por EXISTS, então o FOR SHARE continua só no lembrete.
    """
    lembrete, cobranca, cliente = LembretePlanejado, Cobranca, Cliente
    cliente_autorizado = sa.exists().where(
        cobranca.id == lembrete.cobranca_id,
        cobranca.empresa_id == lembrete.empresa_id,
        cliente.id == cobranca.cliente_id,
        cliente.empresa_id == cobranca.empresa_id,
        cliente.autorizado_email.is_(True),
        cliente.optout_email.is_(False),
        cliente.autorizado_email_endereco == destino,
        cliente.email == email_lido,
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
            lembrete.canal == Canal.EMAIL.value,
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
        return _por_que_nao_reservou(conexao, empresa_id, lembrete_id, hoje, destino, email_lido)


def _por_que_nao_reservou(
    conexao: Connection, empresa_id: int, lembrete_id: int, hoje: date, destino: str, email_lido: str
) -> Barrado:
    """O INSERT condicional não inseriu: outra execução reservou, o lembrete mudou ou a
    autorização mudou (flag, opt-out, endereço autorizado ou e-mail)."""
    ja_existe = conexao.execute(
        sa.select(Envio.id).where(Envio.lembrete_id == lembrete_id, Envio.empresa_id == empresa_id)
    ).first()
    if ja_existe is not None:
        return RESERVADO_POR_OUTRA
    lembrete, cobranca, cliente = LembretePlanejado, Cobranca, Cliente
    autorizacao = conexao.execute(
        sa.select(
            cliente.autorizado_email,
            cliente.optout_email,
            cliente.autorizado_email_endereco,
            cliente.email,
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
            lembrete.canal == Canal.EMAIL.value,
            lembrete.status == PLANEJADO,
            lembrete.data_planejada == hoje,
        )
    ).first()
    if autorizacao is None:
        return LEMBRETE_MUDOU
    barrado = portao_autorizacao_email(autorizacao[0], autorizacao[1])
    if barrado is not None:
        detalhe: str | None = barrado.motivo
    elif autorizacao[2] != destino:
        detalhe = ENDERECO_AUTORIZADO_MUDOU
    elif autorizacao[3] != email_lido:
        detalhe = EMAIL_MUDOU
    else:
        detalhe = None
    return Barrado(AUTORIZACAO_MUDOU, detalhe, False)
