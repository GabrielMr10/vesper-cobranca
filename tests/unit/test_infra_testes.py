"""Garantias da própria suíte: sem rede real (P3) e sem testes pulados (P5)."""

from pathlib import Path

import httpx
import pytest

CONFTEST_RAIZ = Path(__file__).resolve().parents[1] / "conftest.py"


def test_rede_real_bloqueada():
    # Endereço local e porta fechada: sem o bloqueio, o erro seria ConnectError.
    with pytest.raises(RuntimeError, match="rede real bloqueada"):
        httpx.get("http://127.0.0.1:9/")


def _rodar_suite_interna(pytester: pytest.Pytester, corpo_do_teste: str) -> pytest.RunResult:
    pytester.makeconftest(CONFTEST_RAIZ.read_text(encoding="utf-8"))
    pytester.makepyfile(test_interno=corpo_do_teste)
    return pytester.runpytest_inprocess("-p", "no:cacheprovider")


def test_teste_pulado_derruba_a_suite(pytester: pytest.Pytester):
    resultado = _rodar_suite_interna(
        pytester,
        "import pytest\n"
        "def test_ok():\n    pass\n"
        "def test_pulado():\n    pytest.skip('motivo qualquer')\n",
    )
    assert resultado.ret == 1
    resultado.stdout.fnmatch_lines(["*TESTES PULADOS OU XFAIL*test_pulado*"])


def test_xfail_derruba_a_suite(pytester: pytest.Pytester):
    resultado = _rodar_suite_interna(
        pytester,
        "import pytest\n"
        "@pytest.mark.xfail(reason='qualquer')\n"
        "def test_esperado_falhar():\n    assert False\n",
    )
    assert resultado.ret == 1
    resultado.stdout.fnmatch_lines(["*TESTES PULADOS OU XFAIL*test_esperado_falhar*"])


def test_suite_sem_pulos_passa(pytester: pytest.Pytester):
    resultado = _rodar_suite_interna(pytester, "def test_ok():\n    pass\n")
    assert resultado.ret == 0
