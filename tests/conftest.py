"""Regras globais da suíte.

1. Rede real proibida (CI sem rede para o Asaas): qualquer requisição feita pelo transporte
   HTTP real do httpx levanta erro. Só os testes marcados `sandbox` (manuais) podem usar rede.
2. Nenhum teste pulado ou xfail: se houver, a sessão termina com código 1 e lista os nomes.
3. Fuso da máquina fora de São Paulo e de UTC: onde existe `time.tzset` (Linux, macOS, CI,
   container do mutmut), a sessão inteira roda com TZ=Asia/Tokyo, restaurado no fim. Assim um
   código que use o fuso da máquina no lugar de America/Sao_Paulo falha mesmo numa máquina em
   São Paulo. No Windows não há `time.tzset` e a suíte local não pega esse bug: a CI é a
   referência (tests/unit/test_fuso_dos_testes.py).
"""

import time
from collections.abc import Callable

import httpx
import pytest

from tests.fuso_local import FUSO_DOS_TESTES, forcar_fuso_local

_pulados_ou_xfail: list[str] = []
_restaurar_fuso: list[Callable[[], None]] = []


def pytest_configure(config: pytest.Config) -> None:  # noqa: ARG001 - assinatura do pytest
    # Antes da coleta: nenhum módulo de teste foi importado ainda.
    if hasattr(time, "tzset"):
        _restaurar_fuso.append(forcar_fuso_local(FUSO_DOS_TESTES))


def pytest_unconfigure(config: pytest.Config) -> None:  # noqa: ARG001 - assinatura do pytest
    while _restaurar_fuso:
        _restaurar_fuso.pop()()


def _rede_proibida(self, request):  # noqa: ARG001 - assinatura do httpx
    raise RuntimeError("rede real bloqueada nos testes")


@pytest.fixture(autouse=True)
def _bloquear_rede_real(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if request.node.get_closest_marker("sandbox") is None:
        monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _rede_proibida)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if report.skipped or hasattr(report, "wasxfail"):
        if report.nodeid not in _pulados_ou_xfail:
            _pulados_ou_xfail.append(report.nodeid)


def pytest_collectreport(report: pytest.CollectReport) -> None:
    # Skip no nível do módulo (pytest.skip(allow_module_level=True)) também conta.
    if report.skipped and report.nodeid not in _pulados_ou_xfail:
        _pulados_ou_xfail.append(report.nodeid)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if _pulados_ou_xfail and exitstatus == pytest.ExitCode.OK:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter) -> None:
    if _pulados_ou_xfail:
        terminalreporter.section("TESTES PULADOS OU XFAIL (proibido sem constar no relatório)")
        for nodeid in _pulados_ou_xfail:
            terminalreporter.write_line(f"TESTES PULADOS OU XFAIL: {nodeid}")
