"""Esquema: empresa_id obrigatório, seed da Vesper, unicidades e coerência entre empresas."""

from datetime import date, datetime, timezone

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy.exc import IntegrityError

from tests.integracao.conftest import config_alembic, url_de_teste
from vesper_cobranca.db.empresa import EmpresaNaoEncontrada, obter_empresa_id
from vesper_cobranca.db.modelos import Base

AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)
TABELAS = {"empresas", "clientes", "cobrancas", "lembretes_planejados"}


def _cliente(conexao, empresa_id, asaas_id="cus_1") -> int:
    return conexao.execute(
        sa.text(
            "INSERT INTO clientes (empresa_id, asaas_id, nome, atualizado_em) "
            "VALUES (:e, :a, 'Ana', :t) RETURNING id"
        ),
        {"e": empresa_id, "a": asaas_id, "t": AGORA},
    ).scalar_one()


def _cobranca(conexao, empresa_id, cliente_id, asaas_id="pay_1", valor=10000, status="em_aberto") -> int:
    return conexao.execute(
        sa.text(
            "INSERT INTO cobrancas (empresa_id, asaas_id, cliente_id, valor_centavos, vencimento, "
            "status_asaas, status_interno, atualizado_em) "
            "VALUES (:e, :a, :c, :v, :d, 'PENDING', :s, :t) RETURNING id"
        ),
        {"e": empresa_id, "a": asaas_id, "c": cliente_id, "v": valor, "d": date(2026, 3, 13), "s": status, "t": AGORA},
    ).scalar_one()


def _lembrete(conexao, empresa_id, cobranca_id, etapa="D0", canal="email", status="planejado") -> int:
    return conexao.execute(
        sa.text(
            "INSERT INTO lembretes_planejados (empresa_id, cobranca_id, etapa, canal, data_planejada, "
            "status, criado_em) VALUES (:e, :c, :et, :ca, :d, :s, :t) RETURNING id"
        ),
        {"e": empresa_id, "c": cobranca_id, "et": etapa, "ca": canal, "d": date(2026, 3, 13), "s": status, "t": AGORA},
    ).scalar_one()


def test_upgrade_cria_tabelas_com_empresa_e_seed_da_vesper(banco):
    inspetor = sa.inspect(banco)
    assert TABELAS <= set(inspetor.get_table_names())
    for tabela in ("clientes", "cobrancas", "lembretes_planejados"):
        colunas = {c["name"]: c for c in inspetor.get_columns(tabela)}
        assert "empresa_id" in colunas, tabela
        assert colunas["empresa_id"]["nullable"] is False, tabela
    with banco.connect() as conexao:
        empresas = conexao.execute(sa.text("SELECT slug, nome FROM empresas")).all()
    assert [tuple(e) for e in empresas] == [("vesper", "Vesper")]


def test_modelos_batem_com_a_migracao(banco):
    with banco.connect() as conexao:
        diferencas = compare_metadata(MigrationContext.configure(conexao), Base.metadata)
    assert diferencas == []


def test_mesmo_id_asaas_em_empresas_diferentes_e_permitido(banco, vesper_id, outra_empresa_id):
    with banco.begin() as conexao:
        c1 = _cliente(conexao, vesper_id, "cus_1")
        c2 = _cliente(conexao, outra_empresa_id, "cus_1")
        _cobranca(conexao, vesper_id, c1, "pay_1")
        _cobranca(conexao, outra_empresa_id, c2, "pay_1")
        total = conexao.execute(sa.text("SELECT count(*) FROM cobrancas WHERE asaas_id = 'pay_1'")).scalar_one()
    assert total == 2


def test_mesmo_id_asaas_de_cliente_na_mesma_empresa_e_recusado(banco, vesper_id):
    with pytest.raises(IntegrityError, match="uq_clientes_empresa_asaas"):
        with banco.begin() as conexao:
            _cliente(conexao, vesper_id, "cus_1")
            _cliente(conexao, vesper_id, "cus_1")


def test_mesmo_id_asaas_de_cobranca_na_mesma_empresa_e_recusado(banco, vesper_id):
    with pytest.raises(IntegrityError, match="uq_cobrancas_empresa_asaas"):
        with banco.begin() as conexao:
            cliente = _cliente(conexao, vesper_id)
            _cobranca(conexao, vesper_id, cliente, "pay_1")
            _cobranca(conexao, vesper_id, cliente, "pay_1")


def test_cobranca_nao_aponta_para_cliente_de_outra_empresa(banco, vesper_id, outra_empresa_id):
    with banco.begin() as conexao:
        cliente_da_outra = _cliente(conexao, outra_empresa_id)
    with pytest.raises(IntegrityError, match="fk_cobrancas_cliente_mesma_empresa"):
        with banco.begin() as conexao:
            _cobranca(conexao, vesper_id, cliente_da_outra)


def test_lembrete_nao_aponta_para_cobranca_de_outra_empresa(banco, vesper_id, outra_empresa_id):
    with banco.begin() as conexao:
        cliente_da_outra = _cliente(conexao, outra_empresa_id)
        cobranca_da_outra = _cobranca(conexao, outra_empresa_id, cliente_da_outra)
    with pytest.raises(IntegrityError, match="fk_lembretes_cobranca_mesma_empresa"):
        with banco.begin() as conexao:
            _lembrete(conexao, vesper_id, cobranca_da_outra)


def test_restricao_unica_do_lembrete(banco, vesper_id):
    with banco.begin() as conexao:
        cliente = _cliente(conexao, vesper_id)
        cobranca = _cobranca(conexao, vesper_id, cliente)
        _lembrete(conexao, vesper_id, cobranca, "D0", "email")
        _lembrete(conexao, vesper_id, cobranca, "D0", "whatsapp")  # outro canal: permitido
    with pytest.raises(IntegrityError, match="uq_lembrete_cobranca_etapa_canal"):
        with banco.begin() as conexao:
            _lembrete(conexao, vesper_id, cobranca, "D0", "email", status="cancelado")


@pytest.mark.parametrize(
    "campo, valor, restricao",
    [
        ("etapa", "D+1", "ck_lembretes_etapa"),
        ("canal", "sms", "ck_lembretes_canal"),
        ("status_lembrete", "enviado", "ck_lembretes_status"),
        ("status_interno", "pendente", "ck_cobrancas_status_interno"),
        ("valor_centavos", 0, "ck_cobrancas_valor_positivo"),
        ("valor_centavos", -100, "ck_cobrancas_valor_positivo"),
    ],
)
def test_checks_recusam_valores_fora_do_dominio(banco, vesper_id, campo, valor, restricao):
    with pytest.raises(IntegrityError, match=restricao):
        with banco.begin() as conexao:
            cliente = _cliente(conexao, vesper_id)
            if campo == "status_interno":
                _cobranca(conexao, vesper_id, cliente, status=valor)
            elif campo == "valor_centavos":
                _cobranca(conexao, vesper_id, cliente, valor=valor)
            else:
                cobranca = _cobranca(conexao, vesper_id, cliente)
                if campo == "etapa":
                    _lembrete(conexao, vesper_id, cobranca, etapa=valor)
                elif campo == "canal":
                    _lembrete(conexao, vesper_id, cobranca, canal=valor)
                else:
                    _lembrete(conexao, vesper_id, cobranca, status=valor)


def test_optouts_nascem_falsos(banco, vesper_id):
    with banco.begin() as conexao:
        cliente = _cliente(conexao, vesper_id)
        linha = conexao.execute(
            sa.text("SELECT optout_whatsapp, optout_email FROM clientes WHERE id = :i"), {"i": cliente}
        ).one()
    assert tuple(linha) == (False, False)


def test_obter_empresa_id_da_vesper(banco):
    with banco.connect() as conexao:
        esperado = conexao.execute(sa.text("SELECT id FROM empresas WHERE slug = 'vesper'")).scalar_one()
        assert obter_empresa_id(conexao) == esperado


def test_empresa_inexistente_levanta(banco):
    with banco.connect() as conexao:
        with pytest.raises(EmpresaNaoEncontrada):
            obter_empresa_id(conexao, "nao-existe")


def test_downgrade_e_upgrade_de_novo(banco):
    cfg = config_alembic(url_de_teste())
    command.downgrade(cfg, "base")
    assert TABELAS.isdisjoint(sa.inspect(banco).get_table_names())
    command.upgrade(cfg, "head")
    assert TABELAS <= set(sa.inspect(banco).get_table_names())
    with banco.connect() as conexao:
        assert obter_empresa_id(conexao) > 0
