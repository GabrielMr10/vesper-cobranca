"""Fuso local do processo durante os testes. Só funciona onde existe `time.tzset` (Linux, macOS)."""

import os
import time
from collections.abc import Callable

# Nem UTC nem São Paulo: um código que use o fuso da máquina em vez de America/Sao_Paulo falha
# em qualquer máquina, inclusive numa que esteja em São Paulo ou em UTC.
FUSO_DOS_TESTES = "Asia/Tokyo"


def forcar_fuso_local(nome: str) -> Callable[[], None]:
    """Troca o fuso local do processo (TZ + tzset) e devolve a função que restaura o anterior."""
    anterior = os.environ.get("TZ")
    os.environ["TZ"] = nome
    time.tzset()

    def restaurar() -> None:
        if anterior is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = anterior
        time.tzset()

    return restaurar
