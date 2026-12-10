"""Linha antiga no banco: o teste grava o id da cobrança direto na tabela.

Depois da validação do formato, um id fora dele não entra mais pela sincronização. Só existe no
banco por uma sincronização anterior à validação ou por escrita direta. Os testes que precisam
de um id assim (o texto malicioso do PR #4 e o id fora do formato na reconsulta) planejam com
um id válido e trocam o valor aqui.
"""

import sqlalchemy as sa
from sqlalchemy.engine import Engine

from tests.fakes.asaas_fake import FakeAsaas


def lembrete_de_whatsapp(banco: Engine, asaas_id: str) -> int:
    """O id do lembrete de WhatsApp da cobrança."""
    with banco.connect() as conexao:
        return conexao.execute(
            sa.text(
                "SELECT l.id FROM lembretes_planejados l JOIN cobrancas c ON c.id = l.cobranca_id "
                "WHERE c.asaas_id = :a AND l.canal = 'whatsapp'"
            ),
            {"a": asaas_id},
        ).scalar_one()


def lembrete_de_email_da_mesma_cobranca(banco: Engine, lembrete_whatsapp: int) -> int:
    """O id do lembrete de e-mail da cobrança do lembrete de WhatsApp dado (vale depois da troca
    do id da cobrança, que não muda o `cobranca_id`)."""
    with banco.connect() as conexao:
        return conexao.execute(
            sa.text(
                "SELECT e.id FROM lembretes_planejados e JOIN lembretes_planejados w "
                "ON w.cobranca_id = e.cobranca_id AND w.empresa_id = e.empresa_id "
                "WHERE w.id = :w AND e.canal = 'email' AND e.etapa = w.etapa"
            ),
            {"w": lembrete_whatsapp},
        ).scalar_one()


def trocar_id_da_cobranca(banco: Engine, de: str, para: str) -> None:
    with banco.begin() as conexao:
        resultado = conexao.execute(
            sa.text("UPDATE cobrancas SET asaas_id = :para WHERE asaas_id = :de"), {"de": de, "para": para}
        )
        assert resultado.rowcount == 1


def consultas_de_cobranca(fake: FakeAsaas, desde: int = 0) -> list[bytes]:
    """O caminho cru de toda requisição a `/payments/<algo>` recebida a partir de `desde`.

    Usa `fake.recebidas` (tudo o que chegou ao transporte), e não `fake.requisicoes`, que só
    guarda rota conhecida: um id com `/` cairia fora dela.
    """
    return [r.url.raw_path for r in fake.recebidas[desde:] if b"/payments/" in r.url.raw_path]
