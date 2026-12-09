import json
from datetime import date, datetime, timezone

import pytest

from ci.auditar import executar, hoje_em_sao_paulo, sem_marcadores

HOJE = date(2026, 12, 9)
LIMPO = {"name": "httpx", "version": "0.29.0", "vulns": []}
V179 = {"id": "PYSEC-2019-179", "fix_versions": ["1.0"], "aliases": ["GHSA-5wv5-4vpf-pj6m", "CVE-2019-1010083"], "description": "d"}
V66 = {"id": "PYSEC-2018-66", "fix_versions": ["0.12.3"], "aliases": ["CVE-2018-1000656", "GHSA-562c-5r94-xh97"], "description": "d"}
FLASK = {"name": "flask", "version": "0.5", "vulns": [V179, V66, V179, V66]}
SEM_CORRECAO = {"name": "outro", "version": "1.0", "vulns": [{"id": "GHSA-aaaa-bbbb-cccc", "fix_versions": [], "aliases": [], "description": "d"}]}


def relatorio(*dependencias) -> str:
    return json.dumps({"dependencies": list(dependencias), "fixes": []})


def pedidos(*dependencias) -> str:
    """Os requisitos que o lock exportaria para estas dependências."""
    return "".join(f"{d['name']}=={d['version']} \\\n    --hash=sha256:{'a' * 64}\n" for d in dependencias)


def excecao(id_: str, validade: str = "2026-12-31", pacote: str = "flask") -> str:
    return (
        f'[[excecao]]\nid = "{id_}"\npacote = "{pacote}"\n'
        f'justificativa = "Só no ambiente de teste, sem entrada externa."\nvalidade = {validade}\n'
    )


def test_sem_marcadores():
    entrada = "colorama==0.4.6 ; sys_platform == 'win32' \\\n    --hash=sha256:aa\nhttpx==0.29.0 \\\n    --hash=sha256:bb\n"
    assert sem_marcadores(entrada) == "colorama==0.4.6 \\\n    --hash=sha256:aa\nhttpx==0.29.0 \\\n    --hash=sha256:bb\n"


def test_o_arquivo_auditado_vai_sem_marcadores():
    recebidos = []

    def auditar(requisitos: str) -> str:
        recebidos.append(requisitos)
        return relatorio(LIMPO)

    executar("colorama==0.4.6 ; sys_platform == 'win32'\n", "", HOJE, auditar)
    assert recebidos == ["colorama==0.4.6\n"]


def test_lock_limpo_aprova():
    assert executar(pedidos(LIMPO), "", HOJE, lambda _: relatorio(LIMPO)) == (0, ["auditoria aprovada: 1 pacotes, 0 exceções em uso"])


# Alvo do mutante ci-q. O relatório repete cada id, como o pip-audit faz com o flask 0.5.
def test_vulnerabilidade_sem_excecao_reprova():
    assert executar(pedidos(LIMPO, FLASK, SEM_CORRECAO), "", HOJE, lambda _: relatorio(LIMPO, FLASK, SEM_CORRECAO)) == (
        1,
        [
            "vulnerabilidade sem exceção: flask 0.5 PYSEC-2018-66 (corrigida em: 0.12.3)",
            "vulnerabilidade sem exceção: flask 0.5 PYSEC-2019-179 (corrigida em: 1.0)",
            "vulnerabilidade sem exceção: outro 1.0 GHSA-aaaa-bbbb-cccc (corrigida em: sem correção)",
            "auditoria reprovada",
        ],
    )


def test_excecao_valida_aprova_pelo_id_e_pelo_apelido():
    excecoes = excecao("PYSEC-2018-66") + excecao("CVE-2019-1010083")
    assert executar(pedidos(FLASK), excecoes, HOJE, lambda _: relatorio(FLASK)) == (0, ["auditoria aprovada: 1 pacotes, 2 exceções em uso"])


def test_excecao_de_outro_pacote_nao_cobre():
    excecoes = excecao("PYSEC-2018-66", pacote="jinja2") + excecao("PYSEC-2019-179")
    assert executar(pedidos(FLASK), excecoes, HOJE, lambda _: relatorio(FLASK)) == (
        1,
        [
            "vulnerabilidade sem exceção: flask 0.5 PYSEC-2018-66 (corrigida em: 0.12.3)",
            "exceção sem uso: PYSEC-2018-66 (jinja2)",
            "auditoria reprovada",
        ],
    )


def test_excecao_vencida_nao_cobre():
    excecoes = excecao("PYSEC-2018-66", validade="2026-12-08") + excecao("PYSEC-2019-179")
    assert executar(pedidos(FLASK), excecoes, HOJE, lambda _: relatorio(FLASK)) == (
        1,
        [
            "exceção vencida: PYSEC-2018-66 (flask), validade 2026-12-08",
            "vulnerabilidade sem exceção: flask 0.5 PYSEC-2018-66 (corrigida em: 0.12.3)",
            "auditoria reprovada",
        ],
    )


def test_excecao_sem_uso_reprova():
    assert executar(pedidos(LIMPO), excecao("PYSEC-2018-66"), HOJE, lambda _: relatorio(LIMPO)) == (
        1,
        ["exceção sem uso: PYSEC-2018-66 (flask)", "auditoria reprovada"],
    )


def test_arquivo_de_excecoes_invalido_reprova_sem_auditar():
    chamadas = []
    codigo, saida = executar(pedidos(LIMPO), '[[excecao]]\nid = "PYSEC-2018-66"\n', HOJE, lambda r: chamadas.append(r) or relatorio(LIMPO))
    assert (codigo, saida, chamadas) == (1, ["auditoria reprovada: exceção 1: campo faltando: pacote"], [])


@pytest.mark.parametrize(
    "texto",
    ["", "não é json", "[]", '{"dependencies": "x"}', '{"dependencies": [{"name": "a"}]}', '{"dependencies": [{"name": "a", "version": "1", "vulns": [{}]}]}'],
    ids=["vazio", "nao_e_json", "lista_no_topo", "dependencies_em_texto", "sem_versao", "vulnerabilidade_sem_id"],
)
def test_relatorio_ilegivel_reprova(texto):
    assert executar(pedidos(LIMPO), "", HOJE, lambda _: texto) == (1, ["auditoria reprovada: relatório ilegível"])


def test_pacote_pulado_reprova():
    pulado = {"name": "estranho", "skip_reason": "motivo do pip-audit"}
    assert executar(pedidos(LIMPO) + "estranho==1.0\n", "", HOJE, lambda _: relatorio(LIMPO, pulado)) == (1, ["auditoria reprovada: pacote pulado pelo pip-audit: estranho"])


def test_erro_do_pip_audit_reprova():
    def auditar(_: str) -> str:
        raise OSError("sem rede")

    assert executar(pedidos(LIMPO), "", HOJE, auditar) == (1, ["auditoria reprovada: o pip-audit não rodou"])


# Revisão final: tudo o que não for um relatório completo reprova, também o vazio e o parcial.
def test_relatorio_vazio_reprova():
    assert executar(pedidos(LIMPO), "", HOJE, lambda _: relatorio()) == (1, ["auditoria reprovada: o relatório não traz: httpx"])


# Alvo do mutante ci-y.
def test_relatorio_incompleto_reprova():
    assert executar(pedidos(LIMPO, FLASK), "", HOJE, lambda _: relatorio(LIMPO)) == (
        1, ["auditoria reprovada: o relatório não traz: flask"],
    )


def test_nome_do_pacote_comparado_pela_forma_normalizada():
    pedido = {"name": "PyYAML", "version": "6.0.4", "vulns": []}
    no_relatorio = {"name": "pyyaml", "version": "6.0.4", "vulns": []}
    assert executar(pedidos(pedido), "", HOJE, lambda _: relatorio(no_relatorio)) == (
        0, ["auditoria aprovada: 1 pacotes, 0 exceções em uso"],
    )


def test_sem_pacote_para_auditar_reprova_sem_auditar():
    chamadas = []
    codigo, saida = executar("", "", HOJE, lambda r: chamadas.append(r) or relatorio())
    assert (codigo, saida, chamadas) == (1, ["auditoria reprovada: nenhum pacote para auditar"], [])


def test_hoje_e_o_dia_de_sao_paulo():
    class RelogioFixo:
        def agora(self) -> datetime:
            return datetime(2027, 1, 1, 2, 30, tzinfo=timezone.utc)  # 23h30 de 31/12 em São Paulo

    assert hoje_em_sao_paulo(RelogioFixo()) == date(2026, 12, 31)
