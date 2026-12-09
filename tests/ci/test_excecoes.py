from datetime import date

import pytest

from ci.excecoes import Excecao, ExcecaoInvalida, ler_excecoes, problemas_de_validade

ID = 'id = "PYSEC-2019-179"\n'
PACOTE = 'pacote = "flask"\n'
JUSTIFICATIVA = 'justificativa = "Só no ambiente de teste, sem entrada externa."\n'
VALIDADE = "validade = 2026-12-31\n"
BOA = "[[excecao]]\n" + ID + PACOTE + JUSTIFICATIVA + VALIDADE
E = Excecao("PYSEC-2019-179", "flask", "Só no ambiente de teste, sem entrada externa.", date(2026, 12, 31))


def motivo_da_recusa(texto: str) -> str | None:
    try:
        ler_excecoes(texto)
    except ExcecaoInvalida as erro:
        return str(erro)
    return None


def test_arquivo_sem_excecao():
    assert ler_excecoes("") == ()
    assert ler_excecoes("# só um comentário\n") == ()


def test_excecao_boa_e_lida():
    assert ler_excecoes(BOA) == (E,)


# Alvo do mutante ci-p.
def test_excecao_sem_justificativa_e_recusada():
    assert motivo_da_recusa(BOA.replace(JUSTIFICATIVA, "")) == "exceção 1: campo faltando: justificativa"


RUINS = [
    ("justificativa_em_branco", BOA.replace(JUSTIFICATIVA, 'justificativa = "      "\n'), "exceção 1: justificativa com menos de 20 caracteres"),
    ("justificativa_curta", BOA.replace(JUSTIFICATIVA, 'justificativa = "aceito o risco"\n'), "exceção 1: justificativa com menos de 20 caracteres"),
    ("sem_validade", BOA.replace(VALIDADE, ""), "exceção 1: campo faltando: validade"),
    ("validade_em_texto", BOA.replace(VALIDADE, 'validade = "2026-12-31"\n'), "exceção 1: validade não é uma data"),
    ("validade_com_hora", BOA.replace(VALIDADE, "validade = 2026-12-31T10:00:00\n"), "exceção 1: validade não é uma data"),
    ("sem_id", BOA.replace(ID, ""), "exceção 1: campo faltando: id"),
    ("id_fora_do_formato", BOA.replace(ID, 'id = "qualquer coisa"\n'), "exceção 1: id fora do formato"),
    ("sem_pacote", BOA.replace(PACOTE, ""), "exceção 1: campo faltando: pacote"),
    ("pacote_em_branco", BOA.replace(PACOTE, 'pacote = "  "\n'), "exceção 1: pacote em branco"),
    ("pacote_que_nao_e_texto", BOA.replace(PACOTE, "pacote = 5\n"), "exceção 1: pacote em branco"),
    ("campo_a_mais", BOA + 'dono = "alguém"\n', "exceção 1: campo desconhecido: dono"),
    ("id_repetido", BOA + BOA, "exceção 2: id repetido"),
    ("toml_quebrado", "[[excecao]\n", "arquivo de exceções inválido"),
    ("chave_estranha_no_topo", 'outra = "x"\n', "arquivo de exceções inválido"),
]


@pytest.mark.parametrize(("texto", "motivo"), [(t, m) for _, t, m in RUINS], ids=[i for i, _, _ in RUINS])
def test_excecao_ruim_e_recusada(texto, motivo):
    assert motivo_da_recusa(texto) == motivo


# Alvo do mutante ci-o.
def test_excecao_vencida_reprova():
    assert problemas_de_validade([E], date(2027, 1, 1)) == [
        "exceção vencida: PYSEC-2019-179 (flask), validade 2026-12-31"
    ]


VALIDADES = [
    ("vespera", date(2026, 12, 30), []),
    ("ultimo_dia", date(2026, 12, 31), []),
    ("a_90_dias", date(2026, 10, 2), []),
    ("a_91_dias", date(2026, 10, 1), ["exceção com validade além de 90 dias: PYSEC-2019-179 (flask), validade 2026-12-31"]),
]


@pytest.mark.parametrize(("hoje", "esperado"), [(h, e) for _, h, e in VALIDADES], ids=[i for i, _, _ in VALIDADES])
def test_validade(hoje, esperado):
    assert problemas_de_validade([E], hoje) == esperado
