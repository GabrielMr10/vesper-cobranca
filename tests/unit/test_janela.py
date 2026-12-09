"""CA2: janela de envio 08:00 (inclusive) a 20:00 (exclusive), sempre no horário de São Paulo."""

from datetime import datetime, time, timedelta, timezone, tzinfo

import pytest

from vesper_cobranca.envio.janela import FIM, INICIO, dentro_da_janela

UTC = timezone.utc


@pytest.mark.parametrize(
    "instante_utc, esperado",
    [
        (datetime(2026, 3, 10, 10, 59, tzinfo=UTC), False),  # 07:59 em SP
        (datetime(2026, 3, 10, 10, 59, 59, 999999, tzinfo=UTC), False),  # 07:59:59.999999
        (datetime(2026, 3, 10, 11, 0, tzinfo=UTC), True),  # 08:00
        (datetime(2026, 3, 10, 22, 59, tzinfo=UTC), True),  # 19:59
        (datetime(2026, 3, 10, 22, 59, 59, 999999, tzinfo=UTC), True),  # 19:59:59.999999
        (datetime(2026, 3, 10, 23, 0, tzinfo=UTC), False),  # 20:00
        (datetime(2026, 3, 11, 2, 0, tzinfo=UTC), False),  # 23:00 do dia 10 em SP
    ],
)
def test_dentro_da_janela(instante_utc, esperado):
    assert dentro_da_janela(instante_utc) is esperado


def test_instante_em_outro_fuso_e_convertido():
    tokyo = timezone(timedelta(hours=9))
    assert dentro_da_janela(datetime(2026, 3, 10, 20, 0, tzinfo=tokyo)) is True  # 08:00 em SP


def test_instante_sem_fuso_e_recusado():
    with pytest.raises(ValueError) as erro:
        dentro_da_janela(datetime(2026, 3, 10, 12, 0))
    assert str(erro.value) == "instante sem fuso horário: impossível saber a hora em São Paulo"


class _FusoSemDeslocamento(tzinfo):
    """tzinfo presente, mas sem deslocamento: para o Python, o instante é ingênuo."""

    def utcoffset(self, dt):
        return None


def test_fuso_sem_deslocamento_e_recusado():
    with pytest.raises(ValueError) as erro:
        dentro_da_janela(datetime(2026, 3, 10, 12, 0, tzinfo=_FusoSemDeslocamento()))
    assert str(erro.value) == "instante sem fuso horário: impossível saber a hora em São Paulo"


def test_limites_da_janela():
    assert (INICIO, FIM) == (time(8, 0), time(20, 0))
