"""Verificador SCRAM-SHA-256 do Postgres (RFC 5802 e 7677) e o sorteio dos segredos do banco.

A conta é conferida contra o exemplo da seção 3 da RFC 7677 (senha `pencil`), copiado da página
do rfc-editor.org: o `ServerKey` do verificador reproduz a assinatura do servidor (`v=`), e a
prova do cliente (`p=`) leva de volta ao `StoredKey`.
"""

import base64
import hashlib
import hmac
import re

import pytest

from vesper_cobranca.db.scram import (
    SegredosDoBanco,
    linhas_para_o_painel,
    sortear_segredos,
    verificador_scram,
)

# RFC 7677, seção 3: "The username 'user' and password 'pencil' are being used."
SAL_DA_RFC = "W22ZaJ0SNY7soEsUEjb6gQ=="
NONCE = "rOprNGfwEbeRWgbNEkqO%hvYDpWUa2RaTCAfuxFIlj)hNlF$k0"
MENSAGEM_DA_TROCA = (
    "n=user,r=rOprNGfwEbeRWgbNEkqO,"  # client-first-message-bare
    f"r={NONCE},s={SAL_DA_RFC},i=4096,"  # server-first-message
    f"c=biws,r={NONCE}"  # client-final-message-without-proof
)
PROVA_DO_CLIENTE = "dHzbZapWIk4jUhN+Ute9ytag9zjfMHgsqmmiz7AndVQ="
ASSINATURA_DO_SERVIDOR = "6rriTRBi23WpRR/wtup+mMhUZUn/dB5nLTJRsjl95G4="

FORMATO = re.compile(r"SCRAM-SHA-256\$4096:[A-Za-z0-9+/]{22}==\$[A-Za-z0-9+/]{43}=:[A-Za-z0-9+/]{43}=")
_PARTES = re.compile(r"SCRAM-SHA-256\$(\d+):([^$]+)\$([^:]+):(.+)")


def _hmac(chave: bytes, texto: str) -> bytes:
    return hmac.new(chave, texto.encode("ascii"), hashlib.sha256).digest()


def test_verificador_reproduz_o_exemplo_da_rfc_7677():
    verificador = verificador_scram("pencil", sal=base64.b64decode(SAL_DA_RFC))
    iteracoes, sal, stored, server = _PARTES.fullmatch(verificador).groups()
    assert (iteracoes, sal) == ("4096", SAL_DA_RFC)

    assinatura = _hmac(base64.b64decode(server), MENSAGEM_DA_TROCA)
    assert base64.b64encode(assinatura).decode() == ASSINATURA_DO_SERVIDOR

    assinatura_do_cliente = _hmac(base64.b64decode(stored), MENSAGEM_DA_TROCA)
    prova = base64.b64decode(PROVA_DO_CLIENTE)
    chave_do_cliente = bytes(a ^ b for a, b in zip(prova, assinatura_do_cliente, strict=True))
    assert hashlib.sha256(chave_do_cliente).digest() == base64.b64decode(stored)


def test_iteracoes_entram_na_conta_e_no_texto():
    sal = bytes(16)
    outro = verificador_scram("pencil", sal=sal, iteracoes=4097)
    assert outro.startswith("SCRAM-SHA-256$4097:")
    assert outro.split("$", 2)[2] != verificador_scram("pencil", sal=sal).split("$", 2)[2]


def test_formato_do_verificador():
    assert FORMATO.fullmatch(verificador_scram("f" * 64, sal=bytes(range(16))))


def test_senhas_sorteadas_tem_256_bits_em_hexadecimal():
    pedidos_de_bits: list[int] = []
    pedidos_de_sal: list[int] = []
    valores = iter([1, 2**256 - 1, 2**255])

    def bits(n: int) -> int:
        pedidos_de_bits.append(n)
        return next(valores)

    def sal(n: int) -> bytes:
        pedidos_de_sal.append(n)
        return bytes([len(pedidos_de_sal)]) * n

    segredos = sortear_segredos(sortear_bits=bits, sortear_sal=sal)
    assert pedidos_de_bits == [256, 256, 256]
    assert pedidos_de_sal == [16, 16]
    assert segredos.senha_super == "0" * 63 + "1"
    assert segredos.senha_dono == "f" * 64
    assert segredos.senha_sistema == "8" + "0" * 63
    assert (segredos.sal_dono, segredos.sal_sistema) == (b"\x01" * 16, b"\x02" * 16)


def test_sorteio_de_verdade_da_senhas_diferentes():
    segredos = sortear_segredos()
    senhas = {segredos.senha_super, segredos.senha_dono, segredos.senha_sistema}
    assert len(senhas) == 3
    assert all(re.fullmatch(r"[0-9a-f]{64}", senha) for senha in senhas)
    assert segredos.sal_dono != segredos.sal_sistema
    assert len(segredos.sal_dono) == len(segredos.sal_sistema) == 16


def test_senhas_fora_do_repr():
    segredos = SegredosDoBanco("1" * 64, "2" * 64, "3" * 64, bytes(16), bytes(16))
    texto = repr(segredos)
    assert "1" * 64 not in texto and "2" * 64 not in texto and "3" * 64 not in texto


def test_linhas_do_painel():
    super_, dono, sistema = "1" * 64, "2" * 64, "3" * 64
    sal_dono, sal_sistema = bytes([7]) * 16, bytes([9]) * 16
    segredos = SegredosDoBanco(super_, dono, sistema, sal_dono, sal_sistema)
    assert linhas_para_o_painel(segredos) == [
        f"VESPER_SUPER_SENHA={super_}",
        f"VESPER_DONO_VERIFICADOR='{verificador_scram(dono, sal=sal_dono)}'",
        f"VESPER_SISTEMA_VERIFICADOR='{verificador_scram(sistema, sal=sal_sistema)}'",
        f"VESPER_DONO_URL=postgresql+psycopg://vesper_dono:{dono}@postgres:5432/vesper",
        f"VESPER_SISTEMA_URL=postgresql+psycopg://vesper_sistema:{sistema}@postgres:5432/vesper",
        "ASAAS_API_KEY='cole aqui a chave de producao'",
    ]


@pytest.mark.parametrize("senha", ["", "1" * 63, "1" * 65, "G" * 64, "A" * 64], ids=["vazia", "curta", "longa", "nao-hex", "maiuscula"])
def test_segredos_recusam_senha_fora_do_formato(senha):
    with pytest.raises(ValueError, match="64 dígitos hexadecimais"):
        SegredosDoBanco(senha, "2" * 64, "3" * 64, bytes(16), bytes(16))


@pytest.mark.parametrize("posicao", [0, 1, 2], ids=["super", "dono", "sistema"])
def test_cada_senha_e_conferida(posicao):
    senhas = ["1" * 64, "2" * 64, "3" * 64]
    senhas[posicao] = "x"
    with pytest.raises(ValueError, match="64 dígitos hexadecimais"):
        SegredosDoBanco(*senhas, bytes(16), bytes(16))


def test_mensagem_exata_da_senha_fora_do_formato():
    with pytest.raises(ValueError) as erro:
        SegredosDoBanco("x", "2" * 64, "3" * 64, bytes(16), bytes(16))
    assert str(erro.value) == "cada senha do banco tem 64 dígitos hexadecimais minúsculos"


@pytest.mark.parametrize("tamanho", [0, 15, 17], ids=["vazio", "curto", "longo"])
def test_segredos_recusam_sal_fora_do_tamanho(tamanho):
    with pytest.raises(ValueError, match="16 bytes"):
        SegredosDoBanco("1" * 64, "2" * 64, "3" * 64, bytes(tamanho), bytes(16))
    with pytest.raises(ValueError, match="16 bytes"):
        SegredosDoBanco("1" * 64, "2" * 64, "3" * 64, bytes(16), bytes(tamanho))
