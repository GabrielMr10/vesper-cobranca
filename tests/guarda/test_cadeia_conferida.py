from pathlib import Path

from ci.conferir_cadeia import itens_fixados, linha

RAIZ = Path(__file__).resolve().parents[2]
EVIDENCIA = RAIZ / "provas" / "saidas" / "cadeia-de-suprimentos.txt"


def test_o_repositorio_tem_oito_itens_fixados():
    assert len(itens_fixados(RAIZ)) == 8


# Alvo do mutante ci-l.
def test_tudo_o_que_esta_fixado_esta_na_conferencia():
    conferidas = EVIDENCIA.read_text(encoding="utf-8").split("\n") if EVIDENCIA.exists() else []
    faltando = [linha(item) for item in itens_fixados(RAIZ) if not any(c.startswith(linha(item) + " OK (") for c in conferidas)]
    assert not faltando, "sem conferência: " + "; ".join(faltando)
