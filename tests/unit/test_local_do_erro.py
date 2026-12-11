"""Erro inesperado: o log diz ONDE no código do projeto (arquivo, linha, função), sem mensagem
nem variáveis — a mensagem pode carregar dados de clientes (revisão final, I2)."""

from pathlib import Path

import httpx
import pytest

import vesper_cobranca
from vesper_cobranca.asaas.api import ApiAsaas
from vesper_cobranca.cli import local_do_erro
from vesper_cobranca.config import URL_SANDBOX, ConfiguracaoInvalida, Segredo, ler_configuracao

PACOTE = Path(vesper_cobranca.__file__).resolve().parent


def _linha(arquivo: str, trecho: str) -> int:
    linhas = (PACOTE / arquivo).read_text(encoding="utf-8").splitlines()
    [numero] = [i for i, texto in enumerate(linhas, start=1) if trecho in texto]
    return numero


def test_erro_levantado_no_proprio_projeto():
    with pytest.raises(ConfiguracaoInvalida) as erro:
        ler_configuracao({"VESPER_AMBIENTE": "sandbox", "VESPER_DATABASE_URL": "postgresql+psycopg://u:SENHA@h/x"})
    assert local_do_erro(erro.value) == (
        "vesper_cobranca/config.py",
        _linha("config.py", 'raise ConfiguracaoInvalida("ASAAS_API_KEY não definida ou vazia'),
        "ler_configuracao",
    )


def test_erro_nascido_numa_biblioteca_aponta_a_linha_do_projeto_que_a_chamou():
    def explodir(request: httpx.Request) -> httpx.Response:
        raise RuntimeError("dado-sensivel ana@example.com")

    api = ApiAsaas(URL_SANDBOX, Segredo("chave"), transporte=httpx.MockTransport(explodir))
    with pytest.raises(RuntimeError) as erro:
        api.listar_clientes()
    assert local_do_erro(erro.value) == (
        "vesper_cobranca/asaas/api.py",
        _linha("asaas/api.py", "resposta = self._http.get(caminho, params=parametros)"),
        "ApiAsaas._get",
    )


def test_erro_sem_nenhum_quadro_do_projeto():
    with pytest.raises(ZeroDivisionError) as erro:
        1 / 0
    assert local_do_erro(erro.value) is None


def test_resultado_nao_carrega_mensagem_nem_caminho_absoluto():
    def explodir(request: httpx.Request) -> httpx.Response:
        raise RuntimeError("dado-sensivel ana@example.com")

    api = ApiAsaas(URL_SANDBOX, Segredo("chave"), transporte=httpx.MockTransport(explodir))
    with pytest.raises(RuntimeError) as erro:
        api.listar_clientes()
    texto = repr(local_do_erro(erro.value))
    assert "ana@example.com" not in texto
    assert str(PACOTE.parent) not in texto and "\\" not in texto
