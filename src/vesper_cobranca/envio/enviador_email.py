"""Enviador de e-mail: a interface e a única implementação deste incremento, a falsa.

Nada aqui abre conexão: não há SMTP nem provedor. O enviador falso só guarda os bytes da
mensagem já montada. O enviador real, quando vier, implementa o mesmo Protocol.
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from vesper_cobranca.envio.enviador import FalhaEnviador


@dataclass(frozen=True)
class MensagemEmail:
    """A mensagem pronta. Nenhum campo aparece em repr, log ou saída."""

    remetente: str = field(repr=False)
    destinatario: str = field(repr=False)
    dados: bytes = field(repr=False)


class EnviadorEmail(Protocol):
    def enviar(self, mensagem: MensagemEmail) -> str:
        """Envia e devolve o id do provedor; levanta FalhaEnviador se não enviou."""
        ...


class EnviadorEmailFalso:
    """Registra toda chamada (inclusive as que falham) e não envia nada."""

    def __init__(self, *, falhar_quando: Callable[[MensagemEmail], bool] | None = None) -> None:
        self._falhar_quando = falhar_quando
        self._trava = threading.Lock()
        self._aceitas = 0
        self.chamadas: list[MensagemEmail] = []

    def enviar(self, mensagem: MensagemEmail) -> str:
        with self._trava:
            self.chamadas.append(mensagem)
            if self._falhar_quando is not None and self._falhar_quando(mensagem):
                raise FalhaEnviador("falha_simulada")
            self._aceitas += 1
            return f"falso-email-{self._aceitas}"
