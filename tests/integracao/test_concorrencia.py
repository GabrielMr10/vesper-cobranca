"""CA4: duas execuções SIMULTÂNEAS de planejar não duplicam lembretes e terminam sem erro.

A barreira no Asaas falso prende as duas execuções a cada consulta, então elas saem da última
consulta juntas e chegam juntas à gravação. Repetido 50 vezes.
"""

import threading
from datetime import date, datetime, timezone

import pytest
import sqlalchemy as sa

from tests.fakes.asaas_fake import FakeAsaas
from tests.fakes.relogio import RelogioFixo
from vesper_cobranca.asaas.api import ApiAsaas
from vesper_cobranca.config import URL_SANDBOX, Segredo
from vesper_cobranca.planejamento import planejar

HOJE = date(2026, 3, 10)
AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)
RODADAS = 50


@pytest.mark.parametrize("rodada", range(RODADAS))
def test_duas_execucoes_simultaneas_nao_duplicam(banco, vesper_id, rodada):
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1")
    for i in range(4):
        fake.adicionar_cobranca(f"pay_{i}", "cus_1", HOJE)  # 4 cobranças em D0 => 8 lembretes
    barreira = threading.Barrier(2, timeout=10)
    fake.ao_consultar_cobranca = lambda _asaas_id: barreira.wait()

    resultados: dict[int, object] = {}
    erros: dict[int, BaseException] = {}

    def executar(numero: int) -> None:
        api = ApiAsaas(URL_SANDBOX, Segredo("chave-de-teste"), transporte=fake.transporte())
        try:
            resultados[numero] = planejar(banco, api, RelogioFixo(AGORA), vesper_id)
        except BaseException as erro:  # noqa: BLE001 - o teste precisa ver qualquer erro
            erros[numero] = erro
            barreira.abort()

    threads = [threading.Thread(target=executar, args=(n,)) for n in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert not any(t.is_alive() for t in threads), "execução travada"
    assert erros == {}, f"execuções terminaram com erro: {erros!r}"
    with banco.connect() as conexao:
        total = conexao.execute(sa.text("SELECT count(*) FROM lembretes_planejados")).scalar_one()
        duplicados = conexao.execute(
            sa.text(
                "SELECT cobranca_id, etapa, canal, count(*) FROM lembretes_planejados "
                "GROUP BY cobranca_id, etapa, canal HAVING count(*) > 1"
            )
        ).all()
    assert duplicados == []
    assert total == 8
    novos = sum(linha.novo for r in resultados.values() for linha in r.lista_do_dia)
    assert novos == 8  # cada lembrete foi criado por exatamente uma das execuções
