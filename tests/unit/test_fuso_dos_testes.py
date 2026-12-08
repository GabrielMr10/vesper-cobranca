"""Os testes rodam com o fuso da máquina fora de São Paulo e fora de UTC (ver tests/conftest.py).

Código que usa o fuso da máquina (`astimezone()` sem argumento, `astimezone(None)`) no lugar de
America/Sao_Paulo só falha se a máquina dos testes não estiver em São Paulo, e o erro "usou UTC"
só aparece fora de UTC. Onde existe `time.tzset` (Linux, macOS, a CI e o container do mutmut) a
sessão inteira roda em Asia/Tokyo. No Windows não há `time.tzset`: a suíte local roda no fuso da
máquina e não pega esse tipo de bug; a CI é a referência.
"""

import sys
import time
from datetime import datetime, timedelta, timezone

from tests.fuso_local import forcar_fuso_local
from vesper_cobranca.relogio import FUSO_SP

INSTANTES = (
    datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc),
    datetime(2026, 7, 15, 12, 0, tzinfo=timezone.utc),
)


def _deslocamento_local(instante: datetime) -> timedelta | None:
    return instante.astimezone().utcoffset()


def test_fuso_local_dos_testes_nao_e_sao_paulo_nem_utc():
    if not hasattr(time, "tzset"):
        # Sem tzset o fuso do processo não pode ser trocado: só o Windows chega aqui.
        assert sys.platform == "win32"
        return
    for instante in INSTANTES:
        local = _deslocamento_local(instante)
        assert local != instante.astimezone(FUSO_SP).utcoffset(), f"fuso local = São Paulo em {instante}"
        assert local != timedelta(0), f"fuso local = UTC em {instante}"


def test_forcar_fuso_local_restaura_o_fuso_anterior():
    if not hasattr(time, "tzset"):
        assert sys.platform == "win32"
        return
    antes = _deslocamento_local(INSTANTES[0])
    restaurar = forcar_fuso_local("UTC")
    try:
        assert _deslocamento_local(INSTANTES[0]) == timedelta(0)
    finally:
        restaurar()
    assert _deslocamento_local(INSTANTES[0]) == antes
