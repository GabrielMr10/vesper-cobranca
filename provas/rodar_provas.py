"""P1 — prova por mutação manual (vermelho → verde).

Para cada mutante em provas/mutantes/<nome>.patch:
  1. exige árvore limpa (nada modificado fora de provas/saidas);
  2. `git apply --check` e `git apply` do patch (o bug entra no código);
  3. roda cada teste-alvo separadamente: TEM de falhar (vermelho). Saída 0 (passou), 5 (nenhum
     teste coletado) ou outra que não 1 (erro de coleta/uso) NÃO contam como prova;
  4. roda os `verdes_com_mutante`, se houver: TÊM de passar mesmo com o bug;
  5. `git apply -R` (sempre, em `finally`), e roda os testes de novo: TÊM de passar (verde).
Saídas completas em provas/saidas/<nome>-vermelho.txt e <nome>-verde.txt; resumo em
provas/saidas/resumo.txt. Termina com código ≠ 0 se qualquer expectativa falhar.

Uso: uv run python provas/rodar_provas.py [nome ...]
"""

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
MUTANTES_DIR = RAIZ / "provas" / "mutantes"
SAIDAS_DIR = RAIZ / "provas" / "saidas"

PLANEJAMENTO = "tests/integracao/test_planejamento.py"
CONCORRENCIA = "tests/integracao/test_concorrencia.py::test_duas_execucoes_simultaneas_nao_duplicam"


@dataclass(frozen=True)
class Mutante:
    bug: str
    vermelhos: tuple[str, ...]
    verdes_com_mutante: tuple[str, ...] = ()


MUTANTES: dict[str, Mutante] = {
    "ca1-sem-checagem": Mutante(
        "planejar usa a decisão do banco e não chama decidir_com_checagem",
        (f"{PLANEJAMENTO}::test_pagou_entre_sincronizacao_e_checagem_nao_entra_na_lista",),
    ),
    "ca1-regra-cobra-paga": Mutante(
        "a regra usa `status != CANCELADA` no lugar de COBRAVEIS",
        (
            "tests/unit/test_regra.py::test_paga_cancelada_bloqueada_nao_geram_etapa",
            f"{PLANEJAMENTO}::test_pagou_antes_da_sincronizacao_nao_e_consultado",
        ),
        # A checagem tem barreira própria para paga: mesmo com a regra quebrada, não planeja.
        verdes_com_mutante=("tests/unit/test_checagem.py::test_paga_na_checagem_nao_planeja",),
    ),
    "ca3-desconhecido-em-aberto": Mutante(
        "mapear_status devolve EM_ABERTO para status desconhecido ou ausente",
        ("tests/unit/test_status.py::test_desconhecido_ou_ausente_bloqueia_com_alerta",),
    ),
    "ca4-sem-restricao-unica": Mutante(
        "sem a UNIQUE (migração + modelo) e INSERT simples no lugar do ON CONFLICT",
        (f"{PLANEJAMENTO}::test_rodar_duas_vezes_nao_duplica",),
    ),
    "ca4-consulta-depois-insere": Mutante(
        "SELECT-se-existe + INSERT no lugar do ON CONFLICT (restrição mantida)",
        (CONCORRENCIA,),
        verdes_com_mutante=(f"{PLANEJAMENTO}::test_rodar_duas_vezes_nao_duplica",),
    ),
    "ca4-consulta-depois-insere-sem-restricao": Mutante(
        "SELECT-se-existe + INSERT, e sem a UNIQUE",
        (CONCORRENCIA,),
    ),
    "ca5-data-em-utc": Mutante(
        "hoje_em_sao_paulo usa a data em UTC",
        (
            "tests/unit/test_relogio.py::test_hoje_em_sao_paulo_na_fronteira_do_fuso",
            "tests/integracao/test_cli.py::test_fronteira_do_fuso_de_ponta_a_ponta",
        ),
    ),
}


def _git(*argumentos: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *argumentos], cwd=RAIZ, capture_output=True, text=True, encoding="utf-8"
    )


def _arvore_limpa() -> bool:
    estado = _git("status", "--porcelain", "--untracked-files=no", "--", ".", ":(exclude)provas/saidas")
    return estado.returncode == 0 and estado.stdout.strip() == ""


def _pytest(alvo: str) -> tuple[int, str]:
    comando = [sys.executable, "-m", "pytest", alvo, "-q", "-p", "no:cacheprovider", "--tb=short"]
    rodada = subprocess.run(
        comando, cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    texto = f"$ pytest {alvo}\n(código de saída {rodada.returncode})\n{rodada.stdout}{rodada.stderr}\n"
    return rodada.returncode, texto


def provar(nome: str, mutante: Mutante) -> list[str]:
    """Devolve a lista de problemas (vazia = prova válida)."""
    patch = MUTANTES_DIR / f"{nome}.patch"
    problemas: list[str] = []
    if not _arvore_limpa():
        return [f"{nome}: árvore suja antes de aplicar o mutante"]
    checagem = _git("apply", "--check", str(patch))
    if checagem.returncode != 0:
        return [f"{nome}: patch não aplica: {checagem.stderr.strip()}"]

    vermelho = [f"MUTANTE {nome}: {mutante.bug}\n\n== Com o mutante: estes testes TÊM de FALHAR ==\n"]
    _git("apply", str(patch))
    try:
        for alvo in mutante.vermelhos:
            codigo, texto = _pytest(alvo)
            vermelho.append(texto)
            if codigo != 1:
                problemas.append(f"{nome}: {alvo} deveria FALHAR com o mutante (código {codigo})")
        if mutante.verdes_com_mutante:
            vermelho.append("== Com o mutante: estes testes continuam PASSANDO (o bug escapa deles) ==\n")
        for alvo in mutante.verdes_com_mutante:
            codigo, texto = _pytest(alvo)
            vermelho.append(texto)
            if codigo != 0:
                problemas.append(f"{nome}: {alvo} deveria PASSAR com o mutante (código {codigo})")
    finally:
        desfeito = _git("apply", "-R", str(patch))
        if desfeito.returncode != 0 or not _arvore_limpa():
            raise SystemExit(f"{nome}: FALHA AO DESFAZER O MUTANTE — confira `git status` antes de seguir")
    (SAIDAS_DIR / f"{nome}-vermelho.txt").write_text("".join(vermelho), encoding="utf-8", newline="\n")

    verde = [f"MUTANTE {nome} DESFEITO: os mesmos testes TÊM de PASSAR ==\n"]
    for alvo in (*mutante.vermelhos, *mutante.verdes_com_mutante):
        codigo, texto = _pytest(alvo)
        verde.append(texto)
        if codigo != 0:
            problemas.append(f"{nome}: {alvo} deveria PASSAR sem o mutante (código {codigo})")
    (SAIDAS_DIR / f"{nome}-verde.txt").write_text("".join(verde), encoding="utf-8", newline="\n")
    return problemas


def main(nomes: list[str]) -> int:
    desconhecidos = [nome for nome in nomes if nome not in MUTANTES]
    if desconhecidos:
        print(f"mutantes desconhecidos: {desconhecidos}; conhecidos: {sorted(MUTANTES)}")
        return 2
    SAIDAS_DIR.mkdir(parents=True, exist_ok=True)
    resumo: list[str] = []
    todos_os_problemas: list[str] = []
    for nome in nomes or list(MUTANTES):
        problemas = provar(nome, MUTANTES[nome])
        todos_os_problemas += problemas
        linha = f"{nome}: {'OK (vermelho com o mutante, verde sem ele)' if not problemas else 'FALHOU'}"
        resumo.append(linha)
        print(linha, flush=True)
        for problema in problemas:
            print(f"  - {problema}", flush=True)
    texto = "\n".join([*resumo, "", *(f"- {p}" for p in todos_os_problemas)]).rstrip() + "\n"
    if not nomes:
        (SAIDAS_DIR / "resumo.txt").write_text(texto, encoding="utf-8", newline="\n")
    return 1 if todos_os_problemas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
