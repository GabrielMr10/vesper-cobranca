"""Enviador de WhatsApp: a interface e a única implementação deste incremento, a falsa.

Nada aqui chama a Meta. O enviador real (Cloud API) depende de número, credencial e webhook
que ainda não existem; quando vier, implementa o mesmo Protocol.
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class MensagemWhatsApp:
    telefone_e164: str = field(repr=False)  # nunca em repr, log ou saída
    modelo: str
    idioma: str
    parametros: tuple[str, str, str, str]


class FalhaEnviador(Exception):
    """O provedor recusou ou não respondeu. O motivo não traz dados do cliente."""

    def __init__(self, motivo: str) -> None:
        super().__init__(motivo)
        self.motivo = motivo


class EnviadorWhatsApp(Protocol):
    def enviar(self, mensagem: MensagemWhatsApp) -> str:
        """Envia e devolve o id do provedor; levanta FalhaEnviador se não enviou."""
        ...


class EnviadorFalso:
    """Registra toda chamada (inclusive as que falham) e não envia nada."""

    def __init__(self, *, falhar_quando: Callable[[MensagemWhatsApp], bool] | None = None) -> None:
        self._falhar_quando = falhar_quando
        self._trava = threading.Lock()
        self._aceitas = 0
        self.chamadas: list[MensagemWhatsApp] = []

    def enviar(self, mensagem: MensagemWhatsApp) -> str:
        with self._trava:
            self.chamadas.append(mensagem)
            if self._falhar_quando is not None and self._falhar_quando(mensagem):
                raise FalhaEnviador("falha_simulada")
            self._aceitas += 1
            return f"falso-{self._aceitas}"
