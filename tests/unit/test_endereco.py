r"""Regra do endereço de e-mail: só ASCII, `fullmatch`, sem punycode, domínio em minúsculas.

Nos recusados, o teste guarda só se o valor foi aceito (um booleano) antes do `assert`, para o
valor de entrada, com o marcador e os caracteres parecidos com outros, não ir à saída do pytest.
"""

import re

import pytest

from tests.enderecos_externos import (
    ACEITOS,
    DOMINIO_189,
    DOMINIO_190,
    LOCAL_64,
    NAO_TEXTO,
    NAO_TEXTO_IDS,
    RECUSADOS,
    SEM_MARCADOR,
    SEM_MARCADOR_IDS,
)
from vesper_cobranca.envio import endereco
from vesper_cobranca.envio.endereco import (
    LIMITE_DA_PARTE_LOCAL,
    LIMITE_DO_ENDERECO,
    dominio_do_endereco,
    endereco_email,
)


@pytest.mark.parametrize("caso", RECUSADOS)
def test_endereco_recusado(caso):
    aceito = endereco_email(RECUSADOS[caso]) is not None
    assert aceito is False, f"endereço aceito no caso {caso}"  # o id do caso, nunca o valor


@pytest.mark.parametrize("valor", SEM_MARCADOR, ids=SEM_MARCADOR_IDS)
def test_sem_marcador_e_recusado(valor):
    aceito = endereco_email(valor) is not None
    assert aceito is False


@pytest.mark.parametrize("valor", NAO_TEXTO, ids=NAO_TEXTO_IDS)
def test_nao_texto_e_recusado(valor):
    aceito = endereco_email(valor) is not None
    assert aceito is False


@pytest.mark.parametrize("caso", ACEITOS)
def test_endereco_aceito(caso):
    valor, normalizado = ACEITOS[caso]
    assert endereco_email(valor) == normalizado


def test_dominio_vai_para_minusculas():
    resultado = endereco_email("Ana@Example.COM")
    assert resultado == "Ana@example.com"


def test_parte_local_nao_muda():
    assert endereco_email("Maria@example.com") == "Maria@example.com"
    assert endereco_email("Maria@example.com") != endereco_email("maria@example.com")


def test_tamanhos_dos_casos_de_limite():
    assert len(RECUSADOS["local_65"].split("@")[0]) == 65
    assert len(RECUSADOS["total_255"]) == 255
    assert len(ACEITOS["total_254"][0]) == 254
    assert len(LOCAL_64) == 64
    assert (len(DOMINIO_189), len(DOMINIO_190)) == (189, 190)
    assert len(RECUSADOS["rotulo_64"].split("@")[1].split(".")[0]) == 64


def test_limites_exatos():
    assert (LIMITE_DA_PARTE_LOCAL, LIMITE_DO_ENDERECO) == (64, 254)
    assert endereco_email("a" * 64 + "@example.com") is not None
    assert endereco_email("a" * 65 + "@example.com") is None
    assert endereco_email(LOCAL_64 + "@" + DOMINIO_189) is not None
    assert endereco_email(LOCAL_64 + "@" + DOMINIO_190) is None
    assert endereco_email("a@" + "b" * 63 + ".com") is not None
    assert endereco_email("a@" + "b" * 64 + ".com") is None


def test_padrao_compilado_sem_flag():
    padrao = endereco._ENDERECO
    assert padrao.flags == re.UNICODE  # o padrão de str sem nenhuma flag
    assert "\\w" not in padrao.pattern
    assert "\\d" not in padrao.pattern
    assert "$" not in padrao.pattern


def test_dominio_do_endereco():
    assert dominio_do_endereco("a@b.example") == "b.example"
    assert dominio_do_endereco("cobranca@vesper.example") == "vesper.example"
