"""Montagem do e-mail: exatamente oito cabeçalhos, texto puro em UTF-8, nenhuma consulta de rede.

`From`, `To`, `Subject`, `Date`, `Message-ID`, `MIME-Version`, `Content-Type` e
`Content-Transfer-Encoding`, na política SMTP (linhas em CRLF). Nenhum texto livre do Asaas entra
em cabeçalho: o nome do cliente fica só no corpo.

- `Date`: o instante do relógio injetado, em São Paulo.
- `Message-ID`: 128 bits do gerador do módulo `secrets` em 32 hexadecimais minúsculos, `@`, e o
  domínio do remetente. Sem relógio, sem número do processo e sem nome de máquina; por isso não
  usa `email.utils.make_msgid`, que lê os três.
- Segunda conferência (defesa em profundidade): remetente e destino precisam ser a própria forma
  normalizada de `endereco_email`, e o assunto, ASCII imprimível. A biblioteca `email` recusa
  sozinha CR ou LF no meio de um cabeçalho, mas aceita uma lista de endereços e um LF no fim (que
  entra no `To` como palavra codificada). `MensagemRecusada` diz só o campo, nunca o valor.
"""

import email.policy
import email.utils
import secrets
from datetime import datetime
from email.message import EmailMessage

from vesper_cobranca.envio.endereco import dominio_do_endereco, endereco_email
from vesper_cobranca.envio.enviador_email import MensagemEmail
from vesper_cobranca.relogio import FUSO_SP


class MensagemRecusada(ValueError):
    """Um campo da mensagem fora da forma aceita. A mensagem diz qual, nunca o valor."""

    def __init__(self, campo: str) -> None:
        super().__init__(f"{campo} fora da forma aceita")
        self.campo = campo


def _message_id(remetente: str) -> str:
    return f"<{secrets.randbits(128):032x}@{dominio_do_endereco(remetente)}>"


def montar_mensagem(remetente: str, destino: str, assunto: str, corpo: str, agora: datetime) -> MensagemEmail:
    if agora.tzinfo is None or agora.utcoffset() is None:
        raise ValueError("instante sem fuso horário: impossível escrever o Date")
    if endereco_email(remetente) != remetente:
        raise MensagemRecusada("remetente")
    if endereco_email(destino) != destino:
        raise MensagemRecusada("destino")
    if not (assunto.isascii() and assunto.isprintable()):
        raise MensagemRecusada("assunto")

    mensagem = EmailMessage(policy=email.policy.SMTP)
    mensagem["From"] = remetente
    mensagem["To"] = destino
    mensagem["Subject"] = assunto
    mensagem["Date"] = email.utils.format_datetime(agora.astimezone(FUSO_SP))
    mensagem["Message-ID"] = _message_id(remetente)
    mensagem.set_content(corpo, subtype="plain", charset="utf-8", cte="quoted-printable")
    return MensagemEmail(remetente, destino, mensagem.as_bytes())
