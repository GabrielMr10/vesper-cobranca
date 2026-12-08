"""Sincronização só-leitura com o Asaas: clientes (todos) e cobranças da janela de hoje±3.

Tudo ou nada: as duas listagens são lidas por inteiro ANTES de abrir transação; qualquer falha
do Asaas (inclusive paginação que para no meio) => nada é gravado. Opt-out nunca é sobrescrito.
"""

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine

from vesper_cobranca.asaas.api import LeitorAsaas
from vesper_cobranca.asaas.erros import FalhaAsaas
from vesper_cobranca.asaas.modelos import Rejeitado
from vesper_cobranca.db.modelos import Cliente, Cobranca
from vesper_cobranca.status import mapear_status

log = logging.getLogger(__name__)

DIAS_DA_JANELA = 3  # D-3 .. D+3


class FalhaSincronizacao(Exception):
    def __init__(self, motivo: str) -> None:
        super().__init__(motivo)
        self.motivo = motivo


@dataclass(frozen=True)
class ResultadoSincronizacao:
    ids_cobrancas: tuple[str, ...]
    rejeitados: tuple[Rejeitado, ...]
    desconhecidos: tuple[str, ...]


def sincronizar(
    engine: Engine, leitor: LeitorAsaas, empresa_id: int, hoje: date, agora: datetime
) -> ResultadoSincronizacao:
    janela = timedelta(days=DIAS_DA_JANELA)
    try:
        clientes = leitor.listar_clientes()
        cobrancas = leitor.listar_cobrancas(hoje - janela, hoje + janela)
    except FalhaAsaas as falha:
        log.error("sincronizacao_falhou motivo=%s (nada foi gravado)", falha.motivo)
        raise FalhaSincronizacao(falha.motivo) from None

    rejeitados = [*clientes.rejeitados, *cobrancas.rejeitados]
    desconhecidos: list[str] = []
    linhas_cobrancas: list[dict] = []

    with engine.begin() as conexao:
        if clientes.itens:
            tabela = pg_insert(Cliente.__table__)
            conexao.execute(
                tabela.on_conflict_do_update(
                    index_elements=["empresa_id", "asaas_id"],
                    set_={
                        "nome": tabela.excluded.nome,
                        "telefone": tabela.excluded.telefone,
                        "email": tabela.excluded.email,
                        "atualizado_em": tabela.excluded.atualizado_em,
                    },
                ),
                [
                    {
                        "empresa_id": empresa_id,
                        "asaas_id": c.asaas_id,
                        "nome": c.nome,
                        "telefone": c.telefone,
                        "email": c.email,
                        "atualizado_em": agora,
                    }
                    for c in sorted(clientes.itens, key=lambda c: c.asaas_id)
                ],
            )

        # Só clientes da listagem ATUAL: um cliente que sumiu do Asaas não pode ser resolvido
        # pelo que ficou no banco (contato antigo); a cobrança dele vira `cliente_ausente`.
        listados = {c.asaas_id for c in clientes.itens}
        necessarios = {c.cliente_asaas_id for c in cobrancas.itens} & listados
        ids_clientes: dict[str, int] = {}
        if necessarios:
            consulta = sa.select(Cliente.asaas_id, Cliente.id).where(
                Cliente.empresa_id == empresa_id, Cliente.asaas_id.in_(necessarios)
            )
            ids_clientes = {asaas_id: cliente_id for asaas_id, cliente_id in conexao.execute(consulta)}

        for cobranca in sorted(cobrancas.itens, key=lambda c: c.asaas_id):
            cliente_id = ids_clientes.get(cobranca.cliente_asaas_id)
            if cliente_id is None:
                rejeitados.append(Rejeitado(cobranca.asaas_id, "cliente_ausente"))
                continue
            status = mapear_status(
                cobranca.status_asaas, apagada=cobranca.apagada, cobranca_id=cobranca.asaas_id
            )
            if status.desconhecido:
                desconhecidos.append(cobranca.asaas_id)
            linhas_cobrancas.append(
                {
                    "empresa_id": empresa_id,
                    "asaas_id": cobranca.asaas_id,
                    "cliente_id": cliente_id,
                    "valor_centavos": cobranca.valor_centavos,
                    "vencimento": cobranca.vencimento,
                    "status_asaas": cobranca.status_asaas,
                    "status_interno": status.interno.value,
                    "atualizado_em": agora,
                }
            )

        if linhas_cobrancas:
            tabela = pg_insert(Cobranca.__table__)
            conexao.execute(
                tabela.on_conflict_do_update(
                    index_elements=["empresa_id", "asaas_id"],
                    set_={
                        campo: getattr(tabela.excluded, campo)
                        for campo in (
                            "cliente_id",
                            "valor_centavos",
                            "vencimento",
                            "status_asaas",
                            "status_interno",
                            "atualizado_em",
                        )
                    },
                ),
                linhas_cobrancas,
            )

    for rejeitado in rejeitados:
        log.warning("registro_rejeitado asaas_id=%s motivo=%s", rejeitado.asaas_id, rejeitado.motivo)
    return ResultadoSincronizacao(
        ids_cobrancas=tuple(linha["asaas_id"] for linha in linhas_cobrancas),
        rejeitados=tuple(rejeitados),
        desconhecidos=tuple(desconhecidos),
    )
