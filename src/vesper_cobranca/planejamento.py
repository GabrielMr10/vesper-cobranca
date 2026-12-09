"""Planejamento do dia: sincroniza, decide, reconfirma no Asaas e grava sem duplicar.

Fluxo (todo acesso ao banco restrito a `empresa_id`):
1. hoje = data em São Paulo pelo relógio injetado; sincronização tudo-ou-nada.
2. Candidatas = cobranças sincronizadas que a regra (dados do banco) lembraria hoje.
3. Cada candidata é consultada DE NOVO no Asaas (sem conexão de banco aberta durante a rede).
4. Uma transação: insere o plano (ON CONFLICT DO NOTHING), cancela o que estava planejado
   para hoje e saiu do plano, atualiza as cobranças com os dados frescos.
Ver docs/adr/0001-idempotencia-e-falha-fechada.md.
"""

import logging
from dataclasses import dataclass
from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, Engine

from vesper_cobranca.asaas.api import LeitorAsaas
from vesper_cobranca.checagem import Decisao, decidir_com_checagem
from vesper_cobranca.db.modelos import Cliente, Cobranca, LembretePlanejado
from vesper_cobranca.regra import Canal, ClienteParaRegra, CobrancaParaRegra, Etapa, etapas_de_hoje
from vesper_cobranca.relogio import Relogio, hoje_em_sao_paulo
from vesper_cobranca.sincronizacao import sincronizar
from vesper_cobranca.status import StatusInterno

log = logging.getLogger(__name__)

PLANEJADO = "planejado"
CANCELADO = "cancelado"

ChaveLembrete = tuple[int, str, str]  # (cobranca_id, etapa, canal)


@dataclass(frozen=True)
class LinhaDoDia:
    cobranca_asaas_id: str
    cliente_nome: str
    valor_centavos: int
    vencimento: date
    etapa: Etapa
    canal: Canal
    novo: bool


@dataclass(frozen=True)
class NaoPlanejada:
    cobranca_asaas_id: str | None
    motivo: str
    detalhe: str | None


@dataclass(frozen=True)
class RelatorioDoDia:
    hoje: date
    lista_do_dia: tuple[LinhaDoDia, ...]
    nao_planejadas: tuple[NaoPlanejada, ...]
    cancelados: int
    houve_falha: bool


@dataclass(frozen=True)
class _Candidata:
    cobranca_id: int
    asaas_id: str
    cliente: ClienteParaRegra


def planejar(engine: Engine, leitor: LeitorAsaas, relogio: Relogio, empresa_id: int) -> RelatorioDoDia:
    agora = relogio.agora()
    hoje = hoje_em_sao_paulo(agora)
    sincronizacao = sincronizar(engine, leitor, empresa_id, hoje, agora)

    nao_planejadas = [
        NaoPlanejada(r.asaas_id, "registro_rejeitado", r.motivo) for r in sincronizacao.rejeitados
    ]
    desconhecidos = set(sincronizacao.desconhecidos)

    with engine.connect() as conexao:
        linhas = _cobrancas_sincronizadas(conexao, empresa_id, sincronizacao.ids_cobrancas)
    candidatas: list[_Candidata] = []
    for linha in linhas:
        if linha.asaas_id in desconhecidos:
            nao_planejadas.append(NaoPlanejada(linha.asaas_id, "status_desconhecido", linha.status_asaas))
            continue
        cliente = ClienteParaRegra(
            telefone=linha.telefone,
            email=linha.email,
            optout_whatsapp=linha.optout_whatsapp,
            optout_email=linha.optout_email,
        )
        cobranca = CobrancaParaRegra(linha.vencimento, StatusInterno(linha.status_interno))
        if etapas_de_hoje(cobranca, cliente, hoje):
            candidatas.append(_Candidata(linha.id, linha.asaas_id, cliente))

    # Rede: nenhuma conexão de banco aberta aqui.
    decisoes = [
        (candidata.cobranca_id, decidir_com_checagem(leitor, candidata.asaas_id, candidata.cliente, hoje))
        for candidata in candidatas
    ]
    for cobranca_id, decisao in decisoes:
        if decisao.motivo is None:
            continue
        if decisao.asaas_id is None:
            # A reconsulta recusou o id (fora do formato). Segunda barreira: só acontece se a
            # validação da sincronização falhar. O id não é repetido; o número interno acha a
            # linha no banco.
            detalhe: str | None = f"cobranca_interna={cobranca_id}"
        else:
            detalhe = decisao.detalhe
        nao_planejadas.append(NaoPlanejada(decisao.asaas_id, decisao.motivo.value, detalhe))

    plano: list[ChaveLembrete] = [
        (cobranca_id, lembrete.etapa.value, lembrete.canal.value)
        for cobranca_id, decisao in decisoes
        for lembrete in decisao.lembretes
    ]

    with engine.begin() as conexao:
        novos = _inserir_plano(conexao, empresa_id, plano, hoje, agora)
        cancelados = _cancelar_fora_do_plano(conexao, empresa_id, plano, hoje)
        _atualizar_cobrancas_consultadas(conexao, empresa_id, decisoes, agora)
        lista = _lista_do_dia(conexao, empresa_id, hoje, novos)
        absorvidos = _absorvidos(conexao, empresa_id, plano, novos, hoje)

    # Lembretes decididos que a restrição única absorveu sem estarem na lista de hoje: etapa já
    # usada em outro dia (vencimento remarcado) ou cancelada hoje (cancelado é terminal). O
    # comportamento é o aceito no ADR-0001; aqui ele só deixa de ser silencioso.
    # Só entra aqui quem tem lembrete no plano, e a decisão sem id (fora do formato) não tem.
    asaas_por_cobranca = {
        cobranca_id: decisao.asaas_id for cobranca_id, decisao in decisoes if decisao.asaas_id is not None
    }
    for linha in sorted(absorvidos, key=lambda l: (asaas_por_cobranca[l.cobranca_id], l.etapa, l.canal)):
        asaas_id = asaas_por_cobranca[linha.cobranca_id]
        chave = f"{linha.etapa}/{linha.canal}"
        if linha.data_planejada == hoje:
            motivo, detalhe = "cancelado_hoje", chave
        else:
            motivo = "etapa_ja_usada"
            detalhe = f"{chave} em {linha.data_planejada.isoformat()} ({linha.status})"
        log.warning("lembrete_nao_replanejado cobranca=%s motivo=%s detalhe=%s", asaas_id, motivo, detalhe)
        nao_planejadas.append(NaoPlanejada(asaas_id, motivo, detalhe))

    houve_falha = (
        any(decisao.falha for _, decisao in decisoes)
        or bool(sincronizacao.rejeitados)
        or bool(sincronizacao.desconhecidos)
    )
    log.info(
        "planejamento_concluido hoje=%s na_lista=%d novos=%d cancelados=%d nao_planejadas=%d falha=%s",
        hoje.isoformat(),
        len(lista),
        len(novos),
        cancelados,
        len(nao_planejadas),
        houve_falha,
    )
    return RelatorioDoDia(hoje, lista, tuple(nao_planejadas), cancelados, houve_falha)


def _cobrancas_sincronizadas(conexao: Connection, empresa_id: int, ids: tuple[str, ...]) -> list:
    if not ids:
        return []
    consulta = (
        sa.select(
            Cobranca.id,
            Cobranca.asaas_id,
            Cobranca.vencimento,
            Cobranca.status_asaas,
            Cobranca.status_interno,
            Cliente.telefone,
            Cliente.email,
            Cliente.optout_whatsapp,
            Cliente.optout_email,
        )
        .join(
            Cliente,
            sa.and_(Cliente.id == Cobranca.cliente_id, Cliente.empresa_id == Cobranca.empresa_id),
        )
        .where(Cobranca.empresa_id == empresa_id, Cobranca.asaas_id.in_(ids))
    )
    return sorted(conexao.execute(consulta).all(), key=lambda linha: linha.asaas_id)


def _inserir_plano(
    conexao: Connection, empresa_id: int, plano: list[ChaveLembrete], hoje: date, agora: datetime
) -> set[ChaveLembrete]:
    if not plano:
        return set()
    tabela = LembretePlanejado.__table__
    comando = (
        pg_insert(tabela)
        .values(
            [
                {
                    "empresa_id": empresa_id,
                    "cobranca_id": cobranca_id,
                    "etapa": etapa,
                    "canal": canal,
                    "data_planejada": hoje,
                    "status": PLANEJADO,
                    "criado_em": agora,
                }
                for cobranca_id, etapa, canal in plano
            ]
        )
        .on_conflict_do_nothing(index_elements=["cobranca_id", "etapa", "canal"])
        .returning(tabela.c.cobranca_id, tabela.c.etapa, tabela.c.canal)
    )
    return {(linha.cobranca_id, linha.etapa, linha.canal) for linha in conexao.execute(comando)}


def _cancelar_fora_do_plano(
    conexao: Connection, empresa_id: int, plano: list[ChaveLembrete], hoje: date
) -> int:
    lembrete = LembretePlanejado
    condicoes = [
        lembrete.empresa_id == empresa_id,
        lembrete.data_planejada == hoje,
        lembrete.status == PLANEJADO,
    ]
    if plano:
        condicoes.append(sa.tuple_(lembrete.cobranca_id, lembrete.etapa, lembrete.canal).not_in(plano))
    resultado = conexao.execute(sa.update(lembrete).where(*condicoes).values(status=CANCELADO))
    return resultado.rowcount


def _absorvidos(
    conexao: Connection, empresa_id: int, plano: list[ChaveLembrete], novos: set[ChaveLembrete], hoje: date
) -> list:
    """Linhas já existentes para chaves do plano que não estão `planejado` hoje."""
    ausentes = [chave for chave in plano if chave not in novos]
    if not ausentes:
        return []
    lembrete = LembretePlanejado
    consulta = sa.select(
        lembrete.cobranca_id, lembrete.etapa, lembrete.canal, lembrete.data_planejada, lembrete.status
    ).where(
        lembrete.empresa_id == empresa_id,
        sa.tuple_(lembrete.cobranca_id, lembrete.etapa, lembrete.canal).in_(ausentes),
        sa.not_(sa.and_(lembrete.data_planejada == hoje, lembrete.status == PLANEJADO)),
    )
    return list(conexao.execute(consulta).all())


def _atualizar_cobrancas_consultadas(
    conexao: Connection, empresa_id: int, decisoes: list[tuple[int, Decisao]], agora: datetime
) -> None:
    for cobranca_id, decisao in decisoes:
        if decisao.atual is None or decisao.status_atual is None:
            continue  # consulta falhou: nada a atualizar
        conexao.execute(
            sa.update(Cobranca)
            .where(Cobranca.id == cobranca_id, Cobranca.empresa_id == empresa_id)
            .values(
                status_asaas=decisao.atual.status_asaas,
                status_interno=decisao.status_atual.interno.value,
                vencimento=decisao.atual.vencimento,
                valor_centavos=decisao.atual.valor_centavos,
                atualizado_em=agora,
            )
        )


def _lista_do_dia(
    conexao: Connection, empresa_id: int, hoje: date, novos: set[ChaveLembrete]
) -> tuple[LinhaDoDia, ...]:
    lembrete = LembretePlanejado
    consulta = (
        sa.select(
            lembrete.cobranca_id,
            lembrete.etapa,
            lembrete.canal,
            Cobranca.asaas_id,
            Cobranca.valor_centavos,
            Cobranca.vencimento,
            Cliente.nome,
        )
        .join(
            Cobranca,
            sa.and_(Cobranca.id == lembrete.cobranca_id, Cobranca.empresa_id == lembrete.empresa_id),
        )
        .join(
            Cliente,
            sa.and_(Cliente.id == Cobranca.cliente_id, Cliente.empresa_id == Cobranca.empresa_id),
        )
        .where(
            lembrete.empresa_id == empresa_id,
            lembrete.data_planejada == hoje,
            lembrete.status == PLANEJADO,
        )
    )
    linhas = sorted(conexao.execute(consulta).all(), key=lambda l: (l.asaas_id, l.etapa, l.canal))
    return tuple(
        LinhaDoDia(
            cobranca_asaas_id=linha.asaas_id,
            cliente_nome=linha.nome,
            valor_centavos=linha.valor_centavos,
            vencimento=linha.vencimento,
            etapa=Etapa(linha.etapa),
            canal=Canal(linha.canal),
            novo=(linha.cobranca_id, linha.etapa, linha.canal) in novos,
        )
        for linha in linhas
    )
