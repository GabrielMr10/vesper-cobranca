from pathlib import Path

from ci.excecoes import ler_excecoes

RAIZ = Path(__file__).resolve().parents[2]


def test_o_arquivo_de_excecoes_do_repositorio_e_valido():
    texto = (RAIZ / "ci" / "excecoes-da-auditoria.toml").read_text(encoding="utf-8")
    assert isinstance(ler_excecoes(texto), tuple)
