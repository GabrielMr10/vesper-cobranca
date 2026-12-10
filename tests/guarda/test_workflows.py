from pathlib import Path

import pytest
import yaml

from ci.workflows import REGRAS, comandos, problemas

RAIZ = Path(__file__).resolve().parents[2]
PASTA = RAIZ / ".github" / "workflows"


def arquivos_de_workflow(pasta: Path) -> list[Path]:
    return sorted(p for p in pasta.iterdir() if p.suffix in (".yml", ".yaml"))


def test_ha_workflow_para_conferir():
    assert arquivos_de_workflow(PASTA), "nenhum workflow encontrado"


def test_as_duas_extensoes_sao_lidas(tmp_path):
    for nome in ("a.yml", "b.yaml", "c.txt"):
        (tmp_path / nome).write_text("x: 1\n", encoding="utf-8")
    assert [p.name for p in arquivos_de_workflow(tmp_path)] == ["a.yml", "b.yaml"]


@pytest.mark.parametrize("regra", sorted(REGRAS))
def test_workflows_do_repositorio(regra):
    achados = [
        achado
        for arquivo in arquivos_de_workflow(PASTA)
        for achado in problemas(regra, arquivo.name, arquivo.read_text(encoding="utf-8"))
    ]
    assert not achados, "\n".join(achados)


# Alvo do mutante ci-u. Sem o fetch-depth: 0, a varredura só veria o último commit.
def test_o_job_que_varre_segredos_baixa_o_historico_inteiro():
    dados = yaml.safe_load((PASTA / "ci.yml").read_text(encoding="utf-8"))
    jobs = {
        nome: job
        for nome, job in dados["jobs"].items()
        if any("ci.gitleaks varrer" in str(passo.get("run", "")) for passo in job["steps"])
    }
    assert list(jobs) == ["segredos"], "a varredura de segredos tem de estar no job segredos, e só nele"
    profundidades = [
        passo.get("with", {}).get("fetch-depth")
        for passo in jobs["segredos"]["steps"]
        if str(passo.get("uses", "")).startswith("actions/checkout@")
    ]
    assert profundidades == [0], f"checkout do job segredos sem fetch-depth: 0 ({profundidades})"


# Revisão final. Alvo do mutante ci-x. Um "|| true", um passo apagado ou um comando trocado
# deixariam a auditoria ou a varredura verdes sem conferir nada, e nenhuma das regras veria.
# Mudar um comando de propósito é mudar também esta lista, no mesmo PR, à vista de quem revisa.
COMANDOS = {
    "testes": [
        'if [ -n "${ASAAS_API_KEY:-}" ]; then\n'
        '  echo "ASAAS_API_KEY definida no CI: proibido (o CI não fala com o Asaas)"\n'
        "  exit 1\n"
        "fi",
        "uv sync --locked",
        "uv run --frozen pytest",
        "set +e\n"
        "uv run --frozen pytest --collect-only -q -m sandbox\n"
        "rc=$?\n"
        "# 5 = nenhum teste coletado (antes de existirem testes de sandbox)\n"
        'if [ "$rc" -ne 0 ] && [ "$rc" -ne 5 ]; then exit "$rc"; fi',
    ],
    "auditoria": ["uv run --frozen --group auditoria python -m ci.auditar"],
    "imagem": [
        "uv run --frozen pytest tests/guarda/test_producao.py -q -p no:cacheprovider",
        "docker build --file docker/producao/Dockerfile --tag vesper-cobranca:ci .",
        "uv run --frozen python -m ci.imagem conferir vesper-cobranca:ci",
    ],
    "segredos": [
        'uv run --frozen python -m ci.gitleaks instalar "$RUNNER_TEMP/gitleaks"',
        'uv run --frozen python -m ci.gitleaks varrer "$RUNNER_TEMP/gitleaks/gitleaks" .',
        'uv run --frozen python -m ci.gitleaks provar-regra "$RUNNER_TEMP/gitleaks/gitleaks"',
    ],
}


def test_os_jobs_rodam_os_comandos_combinados():
    lidos = comandos((PASTA / "ci.yml").read_text(encoding="utf-8"))
    assert lidos == COMANDOS, "os comandos dos jobs mudaram: confira se alguma trava foi desligada"
