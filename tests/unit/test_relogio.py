from datetime import date, datetime, timedelta, timezone

import pytest

from vesper_cobranca.relogio import RelogioDoSistema, hoje_em_sao_paulo

UTC = timezone.utc


@pytest.mark.parametrize(
    "instante, esperado",
    [
        (datetime(2026, 3, 10, 23, 59, tzinfo=UTC), date(2026, 3, 10)),  # 20:59 SP
        (datetime(2026, 3, 11, 0, 0, tzinfo=UTC), date(2026, 3, 10)),  # 21:00 SP = meia-noite UTC
        (datetime(2026, 3, 11, 2, 59, tzinfo=UTC), date(2026, 3, 10)),  # 23:59 SP
        (datetime(2026, 3, 11, 3, 0, tzinfo=UTC), date(2026, 3, 11)),  # 00:00 SP
    ],
    ids=["20h59-SP", "21h00-SP-meia-noite-UTC", "23h59-SP", "00h00-SP"],
)
def test_hoje_em_sao_paulo_na_fronteira_do_fuso(instante, esperado):
    assert hoje_em_sao_paulo(instante) == esperado


def test_hoje_em_sao_paulo_aceita_instante_em_outro_fuso():
    # 00:30 em Lisboa (UTC+0 em março) = 21:30 do dia anterior em São Paulo.
    lisboa = timezone(timedelta(hours=0))
    assert hoje_em_sao_paulo(datetime(2026, 3, 11, 0, 30, tzinfo=lisboa)) == date(2026, 3, 10)


def test_hoje_em_sao_paulo_recusa_datetime_ingenuo():
    with pytest.raises(ValueError):
        hoje_em_sao_paulo(datetime(2026, 3, 10, 12, 0))


def test_relogio_do_sistema_devolve_instante_com_fuso_utc():
    agora = RelogioDoSistema().agora()
    assert agora.utcoffset() == timedelta(0)
