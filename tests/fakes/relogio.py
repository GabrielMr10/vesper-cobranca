from datetime import datetime


class RelogioFixo:
    """Relógio falso: devolve sempre o mesmo instante (com fuso)."""

    def __init__(self, instante: datetime) -> None:
        if instante.tzinfo is None:
            raise ValueError("RelogioFixo exige instante com fuso")
        self.instante = instante

    def agora(self) -> datetime:
        return self.instante
