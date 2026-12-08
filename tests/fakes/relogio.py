from collections.abc import Callable
from datetime import datetime


class RelogioFixo:
    """Relógio falso: devolve sempre o mesmo instante (com fuso)."""

    def __init__(self, instante: datetime) -> None:
        if instante.tzinfo is None:
            raise ValueError("RelogioFixo exige instante com fuso")
        self.instante = instante

    def agora(self) -> datetime:
        return self.instante


class RelogioDeFuncao:
    """Relógio falso que pergunta a uma função a cada leitura (ex.: a janela que fecha no meio)."""

    def __init__(self, funcao: Callable[[], datetime]) -> None:
        self._funcao = funcao

    def agora(self) -> datetime:
        instante = self._funcao()
        if instante.tzinfo is None:
            raise ValueError("RelogioDeFuncao exige instante com fuso")
        return instante
