"""Saída única (CA1): o cli.py só escreve no terminal por `_escrever`, a guarda da linha.

Um `print` ou um `.write` fora dele levaria texto externo cru ao terminal, sem a marcação.
"""

import ast
import inspect
import io

import vesper_cobranca.cli as cli


def _nome(funcao: ast.expr) -> str | None:
    if isinstance(funcao, ast.Name) and funcao.id == "print":
        return "print"
    if isinstance(funcao, ast.Attribute) and funcao.attr in ("write", "writelines"):
        return f".{funcao.attr}"
    return None


def test_cli_so_escreve_pelo_ponto_unico() -> None:
    arvore = ast.parse(inspect.getsource(cli))
    escrever = [no for no in ast.walk(arvore) if isinstance(no, ast.FunctionDef) and no.name == "_escrever"]
    assert len(escrever) == 1, "_escrever precisa existir, uma vez só"
    dentro = {id(no) for no in ast.walk(escrever[0])}

    fora: list[str] = []
    writes = 0
    for no in ast.walk(arvore):
        if not isinstance(no, ast.Call) or (nome := _nome(no.func)) is None:
            continue
        if id(no) in dentro:
            writes += nome == ".write"
        else:
            fora.append(f"{nome} fora de _escrever na linha {no.lineno}")

    assert fora == []
    assert writes == 1


def test_escrever_marca_a_linha_inteira() -> None:
    # A guarda da linha protege a linha que esquecer o `_texto`: marca o que chegou cru.
    destino = io.StringIO()
    cli._escrever(destino, "a\x1b[2J\u202eb\U000e0067\u2028c")
    assert destino.getvalue() == "a?[2J?b??c\n"


def test_relatorio_do_enviar_nao_tem_forma_json() -> None:
    # Em produção o `enviar` recusa antes; se alguém chamar o relatório em JSON, ele recusa em vez
    # de imprimir o texto com a prévia (falha fechada). A forma JSON fica para a parte 3.
    from datetime import datetime, timezone

    import pytest

    from tests.fakes.relogio import RelogioFixo
    from vesper_cobranca.config import Modo

    destino = io.StringIO()
    saida = cli._Saida(destino, Modo.JSON, RelogioFixo(datetime(2026, 3, 10, 15, tzinfo=timezone.utc)))
    for imprimir in (cli._imprimir_envio, cli._imprimir_envio_email):
        with pytest.raises(RuntimeError, match="forma JSON"):
            imprimir(object(), saida)
    assert destino.getvalue() == ""
