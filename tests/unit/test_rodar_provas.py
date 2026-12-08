"""P1 endurecida: um mutante só conta como vermelho por falha de ASSERÇÃO na execução do teste."""

import json

import pytest

from provas.rodar_provas import classificar_vermelho


def _falha(fase="call", tipo="AssertionError", assercao=True, nodeid="tests/x.py::test_a"):
    return {"nodeid": nodeid, "fase": fase, "tipo": tipo, "assercao": assercao}


@pytest.mark.parametrize(
    "codigo, falhas, valido",
    [
        (1, [_falha()], True),
        (1, [_falha(), _falha(nodeid="tests/x.py::test_b")], True),
        (1, [_falha(tipo="Failed")], True),  # pytest.fail / pytest.raises que não levantou
        (0, [], False),
        (0, [_falha()], False),
        (2, [_falha()], False),
        (5, [], False),  # nenhum teste coletado
        (1, [], False),
        (1, [_falha(fase="setup", tipo="OperationalError", assercao=False)], False),
        (1, [_falha(fase="teardown", tipo="AssertionError")], False),
        (1, [_falha(fase="coleta", tipo="erro_de_coleta", assercao=False)], False),
        (1, [_falha(tipo="RuntimeError", assercao=False)], False),
        (1, [_falha(), _falha(tipo="IntegrityError", assercao=False)], False),  # uma ruim basta
    ],
)
def test_classificar_vermelho(codigo, falhas, valido):
    problema = classificar_vermelho(codigo, falhas)
    if valido:
        assert problema is None
    else:
        assert isinstance(problema, str) and problema


def test_problema_diz_o_tipo_e_a_fase():
    problema = classificar_vermelho(1, [_falha(fase="setup", tipo="OperationalError", assercao=False)])
    assert problema is not None
    assert "setup" in problema and "OperationalError" in problema


def test_coletor_registra_fase_e_tipo(pytester, tmp_path, monkeypatch):
    destino = tmp_path / "falhas.jsonl"
    monkeypatch.setenv("PROVA_FALHAS", str(destino))
    pytester.makepyfile(
        test_alvo="""
        import pytest

        @pytest.fixture
        def quebrada():
            raise RuntimeError("na fixture")

        def test_assercao():
            assert 1 == 2

        def test_fixture(quebrada):
            pass

        def test_erro():
            raise RuntimeError("no teste")

        def test_fail():
            pytest.fail("falhou")

        def test_passa():
            pass

        @pytest.mark.skip(reason="pulado")
        def test_pulado():
            assert False

        @pytest.mark.xfail(strict=False)
        def test_falha_esperada():
            assert False
        """
    )
    resultado = pytester.runpytest("-p", "provas.coletor_de_falhas", "-p", "no:cacheprovider")
    resultado.assert_outcomes(passed=1, failed=3, errors=1, skipped=1, xfailed=1)
    registros = [json.loads(linha) for linha in destino.read_text(encoding="utf-8").splitlines()]
    assert sorted((r["nodeid"], r["fase"], r["tipo"], r["assercao"]) for r in registros) == [
        ("test_alvo.py::test_assercao", "call", "AssertionError", True),
        ("test_alvo.py::test_erro", "call", "RuntimeError", False),
        ("test_alvo.py::test_fail", "call", "Failed", True),
        ("test_alvo.py::test_fixture", "setup", "RuntimeError", False),
    ]


def test_coletor_registra_erro_de_coleta(pytester, tmp_path, monkeypatch):
    destino = tmp_path / "falhas.jsonl"
    monkeypatch.setenv("PROVA_FALHAS", str(destino))
    pytester.makepyfile(test_quebrado="import modulo_que_nao_existe\n\ndef test_a():\n    pass\n")
    pytester.runpytest("-p", "provas.coletor_de_falhas", "-p", "no:cacheprovider")
    registros = [json.loads(linha) for linha in destino.read_text(encoding="utf-8").splitlines()]
    assert [(r["fase"], r["assercao"]) for r in registros] == [("coleta", False)]


def test_coletor_sem_destino_nao_grava_nada(pytester, monkeypatch):
    monkeypatch.delenv("PROVA_FALHAS", raising=False)
    pytester.makepyfile(test_alvo="def test_a():\n    assert False\n")
    resultado = pytester.runpytest("-p", "provas.coletor_de_falhas", "-p", "no:cacheprovider")
    resultado.assert_outcomes(failed=1)
