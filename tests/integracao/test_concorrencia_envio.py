"""CA4: duas execuções SIMULTÂNEAS de enviar chamam o enviador exatamente uma vez por lembrete.

As duas execuções compartilham um único enviador falso. A barreira no Asaas falso prende as duas
a cada re-checagem, então elas chegam juntas à reserva de cada lembrete. Repetido 50 vezes.
"""

import threading
from collections import Counter
from datetime import date, datetime, timezone

import pytest
import sqlalchemy as sa

from tests.fakes.asaas_fake import FakeAsaas
from tests.fakes.relogio import RelogioFixo
from vesper_cobranca.asaas.api import ApiAsaas
from vesper_cobranca.autorizacao import autorizar_whatsapp
from vesper_cobranca.config import URL_SANDBOX, Segredo
from vesper_cobranca.envio.enviador import EnviadorFalso
from vesper_cobranca.envio.link import HOSTS_DE_FATURA
from vesper_cobranca.envio.orquestracao import RelatorioDeEnvio, enviar_lembretes
from vesper_cobranca.planejamento import planejar

HOJE = date(2026, 3, 10)
AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)  # 12:00 em São Paulo
RODADAS = 50
LINKS = [f"https://sandbox.asaas.com/i/pay_{i}" for i in range(4)]


def _api(fake: FakeAsaas) -> ApiAsaas:
    return ApiAsaas(URL_SANDBOX, Segredo("chave-de-teste"), transporte=fake.transporte())


@pytest.mark.parametrize("rodada", range(RODADAS))
def test_duas_execucoes_simultaneas_enviam_uma_vez_cada(banco, vesper_id, rodada):
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1")
    for i, link in enumerate(LINKS):
        fake.adicionar_cobranca(f"pay_{i}", "cus_1", HOJE, invoiceUrl=link)  # 4 lembretes de WhatsApp
    planejar(banco, _api(fake), RelogioFixo(AGORA), vesper_id)
    autorizar_whatsapp(banco, vesper_id, "cus_1", "11999990000", AGORA)  # o celular do Asaas falso

    barreira = threading.Barrier(2, timeout=10)
    fake.ao_consultar_cobranca = lambda _asaas_id: barreira.wait()
    enviador = EnviadorFalso()  # um só, compartilhado: conta as chamadas das duas execuções
    resultados: dict[int, RelatorioDeEnvio] = {}
    erros: dict[int, BaseException] = {}

    def executar(numero: int) -> None:
        try:
            resultados[numero] = enviar_lembretes(
                banco, _api(fake), enviador, RelogioFixo(AGORA), vesper_id, HOSTS_DE_FATURA[URL_SANDBOX]
            )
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
    assert Counter(m.parametros[3] for m in enviador.chamadas) == Counter(LINKS)
    with banco.connect() as conexao:
        status = conexao.execute(sa.text("SELECT status FROM envios ORDER BY id")).scalars().all()
    assert status == ["enviado"] * 4
    assert sum(len(r.enviados) for r in resultados.values()) == 4
    perdedores = [n.motivo for r in resultados.values() for n in r.nao_enviados]
    assert perdedores == ["reservado_por_outra_execucao"] * 4
