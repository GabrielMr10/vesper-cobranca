"""Segredos do banco de produção: as três senhas e os verificadores SCRAM-SHA-256 do Postgres.

O contêiner do Postgres recebe o verificador do dono e o do sistema, não as senhas deles. O
verificador é o valor que o próprio Postgres guarda em `pg_authid`
(`SCRAM-SHA-256$<iterações>:<sal>$<StoredKey>:<ServerKey>`). Para entrar seria preciso a
`ClientKey`, que não sai da `StoredKey` (RFC 5802). Com senha aleatória de 256 bits, nem a
adivinhação offline anda.

As senhas são 64 dígitos hexadecimais minúsculos. Nenhuma precisa de escape numa URL, e o SASLprep
do Postgres não as altera.
"""

import base64
import hashlib
import hmac
import os
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field

ITERACOES = 4096  # o padrão do Postgres (scram_iterations)
BYTES_DO_SAL = 16  # o tamanho do sal que o Postgres gera
BITS_DA_SENHA = 256
_SENHA = re.compile(r"[0-9a-f]{64}")
_HOST_DO_BANCO = "postgres:5432/vesper"  # o serviço do compose de produção


def _b64(dados: bytes) -> str:
    return base64.b64encode(dados).decode("ascii")


def verificador_scram(senha: str, *, sal: bytes, iteracoes: int = ITERACOES) -> str:
    """O verificador SCRAM-SHA-256 da senha, no formato do `pg_authid` do Postgres 17."""
    salgada = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), sal, iteracoes)
    chave_do_cliente = hmac.new(salgada, b"Client Key", hashlib.sha256).digest()
    chave_do_servidor = hmac.new(salgada, b"Server Key", hashlib.sha256).digest()
    guardada = hashlib.sha256(chave_do_cliente).digest()
    return f"SCRAM-SHA-256${iteracoes}:{_b64(sal)}${_b64(guardada)}:{_b64(chave_do_servidor)}"


@dataclass(frozen=True)
class SegredosDoBanco:
    """As três senhas (fora do `repr`) e os sais dos dois verificadores."""

    senha_super: str = field(repr=False)
    senha_dono: str = field(repr=False)
    senha_sistema: str = field(repr=False)
    sal_dono: bytes
    sal_sistema: bytes

    def __post_init__(self) -> None:
        for senha in (self.senha_super, self.senha_dono, self.senha_sistema):
            if not _SENHA.fullmatch(senha):
                raise ValueError("cada senha do banco tem 64 dígitos hexadecimais minúsculos")
        for sal in (self.sal_dono, self.sal_sistema):
            if len(sal) != BYTES_DO_SAL:
                raise ValueError(f"cada sal tem {BYTES_DO_SAL} bytes")


def sortear_segredos(
    sortear_bits: Callable[[int], int] = secrets.randbits,
    sortear_sal: Callable[[int], bytes] = os.urandom,
) -> SegredosDoBanco:
    """Três senhas de 256 bits em hexadecimal e um sal para cada verificador."""
    super_, dono, sistema = (f"{sortear_bits(BITS_DA_SENHA):064x}" for _ in range(3))
    return SegredosDoBanco(super_, dono, sistema, sortear_sal(BYTES_DO_SAL), sortear_sal(BYTES_DO_SAL))


def linhas_para_o_painel(segredos: SegredosDoBanco) -> list[str]:
    """As linhas para o ambiente do serviço no painel. Os valores com `$` vão entre aspas simples,
    que o Compose lê literalmente; a chave do Asaas de produção também tem `$`."""
    dono = verificador_scram(segredos.senha_dono, sal=segredos.sal_dono)
    sistema = verificador_scram(segredos.senha_sistema, sal=segredos.sal_sistema)
    return [
        f"VESPER_SUPER_SENHA={segredos.senha_super}",
        f"VESPER_DONO_VERIFICADOR='{dono}'",
        f"VESPER_SISTEMA_VERIFICADOR='{sistema}'",
        f"VESPER_DONO_URL=postgresql+psycopg://vesper_dono:{segredos.senha_dono}@{_HOST_DO_BANCO}",
        f"VESPER_SISTEMA_URL=postgresql+psycopg://vesper_sistema:{segredos.senha_sistema}@{_HOST_DO_BANCO}",
        "ASAAS_API_KEY='cole aqui a chave de producao'",
    ]
