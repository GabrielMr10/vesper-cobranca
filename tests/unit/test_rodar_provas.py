"""P1 endurecida: um mutante só conta como vermelho por falha de ASSERÇÃO na execução do teste,
e cada falha tem de trazer o sintoma esperado daquele mutante (não um erro qualquer embrulhado)."""

import json
import os
import py_compile
import subprocess
import sys

import pytest

from provas.rodar_provas import MUTANTES, _para_arquivo, _pytest, classificar_vermelho

SINTOMAS = ("assert 0 == 2",)


def _falha(
    fase="call", tipo="AssertionError", assercao=True, nodeid="tests/x.py::test_a", mensagem="assert 0 == 2"
):
    return {"nodeid": nodeid, "fase": fase, "tipo": tipo, "assercao": assercao, "mensagem": mensagem}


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
        # asserção sem o sintoma esperado: ex. a CLI saiu com 1 (banco fora do ar), não com 0
        (1, [_falha(mensagem="assert 1 == 2")], False),
        (1, [_falha(), _falha(mensagem="assert 1 == 2")], False),
        (1, [_falha(mensagem="AssertionError: assert 0 == 2\n  +  where 0 = f()")], True),
    ],
)
def test_classificar_vermelho(codigo, falhas, valido):
    problema = classificar_vermelho(codigo, falhas, SINTOMAS)
    if valido:
        assert problema is None
    else:
        assert isinstance(problema, str) and problema


def test_problema_diz_o_tipo_e_a_fase():
    problema = classificar_vermelho(
        1, [_falha(fase="setup", tipo="OperationalError", assercao=False)], SINTOMAS
    )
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


def test_qualquer_um_dos_sintomas_vale_e_sem_sintoma_nada_vale():
    sintomas = ("assert 0 == 2", "assert 2 == 0")
    assert classificar_vermelho(1, [_falha(mensagem="assert 2 == 0")], sintomas) is None
    problema = classificar_vermelho(1, [_falha(mensagem="assert 1 == 0")], sintomas)
    assert problema is not None and "sintoma" in problema
    assert classificar_vermelho(1, [_falha()], ()) is not None


def test_todo_mutante_declara_o_sintoma_esperado():
    assert MUTANTES
    for nome, mutante in MUTANTES.items():
        assert mutante.sintomas, nome
        assert all(sintoma.strip() for sintoma in mutante.sintomas), nome


def test_coletor_registra_a_mensagem_da_falha(pytester, tmp_path, monkeypatch):
    destino = tmp_path / "falhas.jsonl"
    monkeypatch.setenv("PROVA_FALHAS", str(destino))
    pytester.makepyfile(test_alvo="def test_a():\n    assert 0 == 2\n")
    pytester.runpytest("-p", "provas.coletor_de_falhas", "-p", "no:cacheprovider")
    registros = [json.loads(linha) for linha in destino.read_text(encoding="utf-8").splitlines()]
    assert len(registros) == 1
    assert "assert 0 == 2" in registros[0]["mensagem"]


def test_erro_de_ambiente_numa_thread_embrulhado_em_assercao_nao_vale(pytester, tmp_path, monkeypatch):
    """O teste de concorrência guarda o erro de cada execução e faz `assert erros == {}`: um erro de
    ambiente (banco fora do ar) vira AssertionError na fase call. Só o sintoma do mutante vale."""
    destino = tmp_path / "falhas.jsonl"
    monkeypatch.setenv("PROVA_FALHAS", str(destino))
    pytester.makepyfile(
        test_alvo="""
        import threading

        def _executar(erro):
            erros = {}

            def trabalho():
                try:
                    raise erro
                except BaseException as capturado:
                    erros[1] = capturado

            thread = threading.Thread(target=trabalho)
            thread.start()
            thread.join()
            assert erros == {}, f"execuções terminaram com erro: {erros!r}"

        def test_ambiente():
            _executar(ConnectionError("conexão recusada"))

        def test_dominio():
            _executar(RuntimeError("(psycopg.errors.UniqueViolation) duplicate key"))
        """
    )
    pytester.runpytest("-p", "provas.coletor_de_falhas", "-p", "no:cacheprovider")
    registros = {
        json.loads(linha)["nodeid"].split("::")[1]: json.loads(linha)
        for linha in destino.read_text(encoding="utf-8").splitlines()
    }
    assert registros["test_ambiente"]["assercao"] is True  # o coletor sozinho não distingue
    assert classificar_vermelho(1, [registros["test_ambiente"]], ("UniqueViolation",)) is not None
    assert classificar_vermelho(1, [registros["test_dominio"]], ("UniqueViolation",)) is None


def test_saida_gravada_escapa_caractere_barrado():
    # Segurança, PR A: a seção "Captured log" de um vermelho traz o texto cru; a guarda do
    # repositório recusaria o ESC literal num arquivo versionado. Tab e quebra de linha ficam.
    assert _para_arquivo("a\x1b\tb\n\u202e\\") == "a" + "\\u001b" + "\tb\n" + "\\u202e" + "\\"


def test_cada_execucao_roda_o_codigo_novo_mesmo_com_pyc_de_mesmo_tamanho_e_hora(tmp_path, monkeypatch):
    """O Python reaproveita o .pyc quando a fonte tem o mesmo tamanho e a mesma hora de modificação,
    contada em segundos: duas versões de mesmo tamanho gravadas no mesmo segundo (um mutante que troca
    254 por 255 e a restauração) fariam o teste rodar o código da outra. Cada execução de teste da P1
    usa um cache de bytecode novo."""
    # Na própria P1 este teste roda numa execução que já tem as duas variáveis, postas pelo
    # rodar_provas.py de antes do mutante. Sem limpá-las, o pytest de dentro herdaria o prefixo novo
    # e o mutante que desfaz a correção passaria; e o controle abaixo veria 255 e quebraria sempre.
    for variavel in ("PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX"):
        monkeypatch.delenv(variavel, raising=False)
    (tmp_path / "pytest.ini").write_bytes(b"[pytest]\n")  # o pytest de dentro fica nesta pasta
    # O nome não pode ser test_*.py nem conftest.py: o pytest reescreveria o módulo e conferiria o
    # .pyc pelo hash, e este teste passaria mesmo sem a correção.
    modulo = tmp_path / "modulo_da_prova_do_bytecode.py"
    teste = tmp_path / "test_prova_do_bytecode.py"
    teste.write_bytes(
        b"import modulo_da_prova_do_bytecode as modulo\n\n\n"
        b"def test_valor():\n    assert modulo.VALOR == 255\n"
    )
    hora = 1_700_000_000
    modulo.write_bytes(b"VALOR = 254\n")
    os.utime(modulo, (hora, hora))
    py_compile.compile(
        str(modulo),
        cfile=str(tmp_path / "__pycache__" / f"{modulo.stem}.{sys.implementation.cache_tag}.pyc"),
        doraise=True,
        invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP,
    )
    modulo.write_bytes(b"VALOR = 255\n")  # mesmo tamanho
    os.utime(modulo, (hora, hora))  # mesma hora

    # Sem a correção, o Python roda o código velho. Sem check=True: o erro do subprocesso traria o
    # caminho de tmp_path para as saídas da P1; a asserção sobre a saída já falha sozinha.
    importa = "import sys; sys.path.insert(0, sys.argv[1]); import modulo_da_prova_do_bytecode as m; print(m.VALOR)"
    velho = subprocess.run([sys.executable, "-c", importa, str(tmp_path)], capture_output=True, text=True)
    assert velho.stdout.strip() == "254"

    # Só o nodeid (relativo a tmp_path), a fase, o tipo e a mensagem de cada falha: o texto inteiro
    # traria o caminho de tmp_path para as saídas da P1.
    codigo, _, falhas = _pytest(str(teste))
    resumo = "\n".join(
        f"{falha.get('nodeid')} ({falha.get('fase')}, {falha.get('tipo')}): {falha.get('mensagem')}"
        for falha in falhas
    )
    assert codigo == 0, f"o pytest de dentro saiu com {codigo} (254 = rodou o .pyc do código velho):\n{resumo}"
