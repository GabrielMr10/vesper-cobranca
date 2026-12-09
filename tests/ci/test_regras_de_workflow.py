import pytest

from ci.workflows import REGRAS, Uso, comandos, imagens, problemas, usos, versao_do_uv

S = "a" * 40
OUTRO = "c" * 40  # um SHA que ninguém conferiu
ISCA = f"uses: actions/checkout@{S} # v7.0.1\n"
D = "b" * 64
ON = 'on:\n  push:\n    branches: ["**"]\n  pull_request:\n  schedule:\n    - cron: "23 10 * * 1"\n'
PERMISSIONS = "permissions:\n  contents: read\n"
CHECKOUT = f"      - uses: actions/checkout@{S} # v7.0.1\n"
CREDENCIAL = "        with:\n          persist-credentials: false\n"
SETUP = f"      - uses: astral-sh/setup-uv@{S} # v10.4.2\n"
VERSAO = '          version: "0.13.13"\n'
CHECKSUM = f'          checksum: "{D}"\n'
CACHE = "          enable-cache: false\n"
IMAGEM = f"        image: postgres:17.12@sha256:{D}\n"
RUNS_ON = "    runs-on: ubuntu-latest\n"
PASSO = "      - name: Testes\n"
RUN = "        run: uv run pytest\n"
BOM = (
    "name: CI\n" + ON + PERMISSIONS + "jobs:\n  testes:\n" + RUNS_ON
    + "    services:\n      postgres:\n" + IMAGEM
    + "    steps:\n" + CHECKOUT + CREDENCIAL + SETUP + "        with:\n" + VERSAO + CHECKSUM + CACHE
    + PASSO + RUN
)
NOMES = {
    "uses_por_sha", "actions_permitidas", "permissions", "gatilhos",
    "run_sem_expressao", "checkout_sem_credencial", "uv_fixado", "imagens_por_digest",
    "sem_desligamento",
}


def troca(velho: str, novo: str) -> str:
    assert BOM.count(velho) == 1, velho
    return BOM.replace(velho, novo)


def test_as_nove_regras_existem():
    assert set(REGRAS) == NOMES


@pytest.mark.parametrize("regra", sorted(NOMES))
def test_workflow_bom_passa(regra):
    assert problemas(regra, "ci.yml", BOM) == []


# (regra, id, texto, trecho que a mensagem tem de trazer)
RUINS = [
    ("uses_por_sha", "tag", troca(CHECKOUT, "      - uses: actions/checkout@v7\n"), "uses fora do padrão"),
    ("uses_por_sha", "branch", troca(CHECKOUT, "      - uses: actions/checkout@main\n"), "uses fora do padrão"),
    ("uses_por_sha", "sha_de_7", troca(CHECKOUT, f"      - uses: actions/checkout@{S[:7]} # v7.0.1\n"), "uses fora do padrão"),
    ("uses_por_sha", "sha_de_39", troca(CHECKOUT, f"      - uses: actions/checkout@{S[:39]} # v7.0.1\n"), "uses fora do padrão"),
    ("uses_por_sha", "sha_de_41", troca(CHECKOUT, f"      - uses: actions/checkout@{S}a # v7.0.1\n"), "uses fora do padrão"),
    ("uses_por_sha", "sha_maiusculo", troca(CHECKOUT, f"      - uses: actions/checkout@{S.upper()} # v7.0.1\n"), "uses fora do padrão"),
    ("uses_por_sha", "sem_comentario", troca(CHECKOUT, f"      - uses: actions/checkout@{S}\n"), "uses fora do padrão"),
    ("uses_por_sha", "comentario_sem_versao", troca(CHECKOUT, f"      - uses: actions/checkout@{S} # checkout\n"), "uses fora do padrão"),
    ("uses_por_sha", "docker", troca(CHECKOUT, "      - uses: docker://alpine:3.20\n"), "uses fora do padrão"),
    ("uses_por_sha", "local", troca(CHECKOUT, "      - uses: ./.github/actions/x\n"), "uses fora do padrão"),
    ("uses_por_sha", "de_job", BOM + "  outro:\n    uses: actions/checkout/.github/workflows/x.yml@v1\n", "uses fora do padrão"),
    ("uses_por_sha", "em_linha", troca(PASSO, f'      - {{uses: "actions/checkout@{S}"}}\n' + PASSO), "uses fora de linha própria"),
    # Revisão final: o uses de verdade escrito de um jeito que nenhuma linha começa com "uses:", e uma
    # linha-isca bem formada noutro lugar. A contagem bate; o SHA que roda não é o da linha.
    (
        "uses_por_sha", "escondido_com_isca_no_env",
        troca(CHECKOUT, f'      - "uses": actions/checkout@{OUTRO}\n').replace(RUNS_ON, RUNS_ON + "    env:\n      " + ISCA),
        "uses fora de linha própria",
    ),
    (
        "uses_por_sha", "em_fluxo_com_isca_no_run",
        troca(CHECKOUT + CREDENCIAL, f'      - {{uses: "actions/checkout@{OUTRO}", with: {{persist-credentials: false}}}}\n')
        .replace(RUN, "        run: |\n          uv run pytest\n          " + ISCA),
        "uses fora de linha própria",
    ),
    (
        "uses_por_sha", "espaco_antes_dos_dois_pontos_com_isca_no_with",
        troca(CHECKOUT + CREDENCIAL, f"      - uses : actions/checkout@{OUTRO}\n" + CREDENCIAL + "          " + ISCA),
        "uses fora de linha própria",
    ),
    ("actions_permitidas", "outro_dono", troca(SETUP, f"      - uses: outro-dono/setup-uv@{S} # v10.4.2\n"), "action fora da lista permitida: outro-dono/setup-uv"),
    ("actions_permitidas", "nome_parecido", troca(CHECKOUT, f"      - uses: action/checkout@{S} # v7.0.1\n"), "action fora da lista permitida: action/checkout"),
    ("permissions", "ausente", troca(PERMISSIONS, ""), "permissions ausente no topo"),
    ("permissions", "write_all", troca(PERMISSIONS, "permissions: write-all\n"), "permissions do topo diferente de contents: read"),
    ("permissions", "read_all", troca(PERMISSIONS, "permissions: read-all\n"), "permissions do topo diferente de contents: read"),
    ("permissions", "vazio", troca(PERMISSIONS, "permissions: {}\n"), "permissions do topo diferente de contents: read"),
    ("permissions", "a_mais", troca(PERMISSIONS, PERMISSIONS + "  pull-requests: write\n"), "permissions do topo diferente de contents: read"),
    ("permissions", "contents_write", troca(PERMISSIONS, "permissions:\n  contents: write\n"), "permissions do topo diferente de contents: read"),
    ("permissions", "job_com_escrita", troca(RUNS_ON, RUNS_ON + "    permissions:\n      contents: write\n"), "job testes com permissão de escrita (contents: write)"),
    ("permissions", "job_em_texto", troca(RUNS_ON, RUNS_ON + "    permissions: write-all\n"), "job testes com permissions em texto (write-all)"),
    ("gatilhos", "prt_como_chave", troca("  pull_request:\n", "  pull_request:\n  pull_request_target:\n"), "gatilho não permitido: pull_request_target"),
    ("gatilhos", "prt_em_lista", troca(ON, "on: [push, pull_request_target]\n"), "gatilho não permitido: pull_request_target"),
    ("gatilhos", "prt_texto", troca(ON, "on: pull_request_target\n"), "gatilho não permitido: pull_request_target"),
    ("gatilhos", "prt_so_no_comentario", troca("name: CI\n", "name: CI\n# nunca usar pull_request_target\n"), "o texto pull_request_target aparece no arquivo"),
    ("gatilhos", "workflow_run", troca("  pull_request:\n", '  pull_request:\n  workflow_run:\n    workflows: ["CI"]\n'), "gatilho não permitido: workflow_run"),
    ("gatilhos", "sem_on", troca(ON, ""), "sem gatilho"),
    ("run_sem_expressao", "github_event", troca(RUN, '        run: echo "${{ github.event.pull_request.title }}"\n'), "expressão ${{ }} dentro de run (job testes, passo 3)"),
    ("run_sem_expressao", "head_ref", troca(RUN, "        run: echo ${{ github.head_ref }}\n"), "expressão ${{ }} dentro de run (job testes, passo 3)"),
    ("run_sem_expressao", "sem_espaco", troca(RUN, "        run: echo ${{github.event.issue.title}}\n"), "expressão ${{ }} dentro de run (job testes, passo 3)"),
    ("run_sem_expressao", "em_bloco", troca(RUN, "        run: |\n          uv run pytest\n          echo ${{ github.ref_name }}\n"), "expressão ${{ }} dentro de run (job testes, passo 3)"),
    ("checkout_sem_credencial", "sem_with", troca(CREDENCIAL, ""), "checkout sem persist-credentials: false (job testes, passo 1)"),
    ("checkout_sem_credencial", "true", troca(CREDENCIAL, "        with:\n          persist-credentials: true\n"), "checkout sem persist-credentials: false (job testes, passo 1)"),
    ("checkout_sem_credencial", "texto", troca(CREDENCIAL, '        with:\n          persist-credentials: "false"\n'), "checkout sem persist-credentials: false (job testes, passo 1)"),
    ("checkout_sem_credencial", "outra_chave", troca(CREDENCIAL, "        with:\n          fetch-depth: 0\n"), "checkout sem persist-credentials: false (job testes, passo 1)"),
    ("uv_fixado", "sem_version", troca(VERSAO, ""), "setup-uv sem versão exata do uv (job testes, passo 2)"),
    ("uv_fixado", "latest", troca(VERSAO, '          version: "latest"\n'), "setup-uv sem versão exata do uv (job testes, passo 2)"),
    ("uv_fixado", "faixa", troca(VERSAO, '          version: ">=0.13"\n'), "setup-uv sem versão exata do uv (job testes, passo 2)"),
    ("uv_fixado", "dois_numeros", troca(VERSAO, '          version: "0.13"\n'), "setup-uv sem versão exata do uv (job testes, passo 2)"),
    ("uv_fixado", "sem_checksum", troca(CHECKSUM, ""), "setup-uv sem checksum de 64 hexadecimais (job testes, passo 2)"),
    ("uv_fixado", "checksum_curto", troca(CHECKSUM, f'          checksum: "{D[:63]}"\n'), "setup-uv sem checksum de 64 hexadecimais (job testes, passo 2)"),
    ("uv_fixado", "cache_ligado", troca(CACHE, "          enable-cache: true\n"), "setup-uv com cache (job testes, passo 2)"),
    ("uv_fixado", "cache_ausente", troca(CACHE, ""), "setup-uv com cache (job testes, passo 2)"),
    ("imagens_por_digest", "so_tag", troca(IMAGEM, "        image: postgres:17.12\n"), "imagem sem tag e digest: postgres:17.12"),
    ("imagens_por_digest", "so_digest", troca(IMAGEM, f"        image: postgres@sha256:{D}\n"), "imagem sem tag e digest: postgres@sha256:"),
    ("imagens_por_digest", "digest_curto", troca(IMAGEM, f"        image: postgres:17.12@sha256:{D[:63]}\n"), "imagem sem tag e digest: postgres:17.12@sha256:"),
    ("imagens_por_digest", "container_texto", troca(RUNS_ON, RUNS_ON + "    container: ubuntu:24.04\n"), "imagem sem tag e digest: ubuntu:24.04"),
    ("imagens_por_digest", "container_objeto", troca(RUNS_ON, RUNS_ON + "    container:\n      image: ubuntu:24.04\n"), "imagem sem tag e digest: ubuntu:24.04"),
    # Revisão final: um passo ou um job de segurança não pode ser desligado sem a guarda ver.
    ("sem_desligamento", "passo_que_nao_reprova", troca(RUN, RUN + "        continue-on-error: true\n"), "passo com continue-on-error (job testes, passo 3)"),
    ("sem_desligamento", "passo_com_if", troca(RUN, RUN + "        if: false\n"), "passo com if (job testes, passo 3)"),
    ("sem_desligamento", "job_que_nao_reprova", troca(RUNS_ON, RUNS_ON + "    continue-on-error: true\n"), "job testes com continue-on-error"),
    ("sem_desligamento", "job_com_if", troca(RUNS_ON, RUNS_ON + "    if: github.event_name == 'never'\n"), "job testes com if"),
]


@pytest.mark.parametrize(("regra", "texto", "trecho"), [(r, t, m) for r, _, t, m in RUINS], ids=[f"{r}-{i}" for r, i, _, _ in RUINS])
def test_workflow_ruim_e_apontado(regra, texto, trecho):
    achados = problemas(regra, "ci.yml", texto)
    assert any(trecho in achado for achado in achados), achados
    assert all(achado.startswith("ci.yml: ") for achado in achados), achados


# O que parece ruim e é aceito.
ACEITOS = [
    ("gatilhos", "on_texto", troca(ON, "on: push\n")),
    ("gatilhos", "on_lista", troca(ON, "on: [push, pull_request]\n")),
    ("permissions", "job_so_com_leitura", troca(RUNS_ON, RUNS_ON + "    permissions:\n      contents: read\n")),
    ("permissions", "job_sem_nenhuma", troca(RUNS_ON, RUNS_ON + "    permissions: {}\n")),
    ("run_sem_expressao", "expressao_no_env", troca(PASSO, PASSO + "        env:\n          TITULO: ${{ github.event.pull_request.title }}\n")),
    ("run_sem_expressao", "variavel_do_shell", troca(RUN, '        run: echo "$RUNNER_TEMP ${HOME}"\n')),
    ("actions_permitidas", "caminho_dentro_do_repo", troca(CHECKOUT, f"      - uses: actions/checkout/sub/pasta@{S} # v7.0.1\n")),
    ("uses_por_sha", "versao_de_um_numero", troca(CHECKOUT, f"      - uses: actions/checkout@{S} # v7\n")),
]


@pytest.mark.parametrize(("regra", "texto"), [(r, t) for r, _, t in ACEITOS], ids=[f"{r}-{i}" for r, i, _ in ACEITOS])
def test_o_que_parece_ruim_e_e_aceito(regra, texto):
    assert problemas(regra, "ci.yml", texto) == []


INVALIDOS = [
    ("quebrado", "a: [1"),
    ("dois_documentos", "a: 1\n---\nb: 2\n"),
    ("lista_no_topo", "- a\n- b\n"),
    ("vazio", ""),
    ("sem_jobs", "name: CI\n"),
    ("job_em_texto", "jobs:\n  a: texto\n"),
    ("passo_em_texto", "jobs:\n  a:\n    steps:\n      - texto\n"),
]


@pytest.mark.parametrize("texto", [t for _, t in INVALIDOS], ids=[i for i, _ in INVALIDOS])
@pytest.mark.parametrize("regra", sorted(NOMES))
def test_yaml_invalido_e_problema_em_toda_regra(regra, texto):
    assert problemas(regra, "ci.yml", texto) == ["ci.yml: YAML inválido"]


def test_leituras_usadas_pela_guarda_e_pela_conferencia():
    assert usos(BOM) == [Uso("actions/checkout", S, "v7.0.1"), Uso("astral-sh/setup-uv", S, "v10.4.2")]
    assert imagens(BOM) == [f"postgres:17.12@sha256:{D}"]
    assert versao_do_uv(BOM) == [("0.13.13", D)]


# O `run` de cada passo, inteiro: é com ele que a guarda vê um "|| true" ou um passo que sumiu.
def test_comandos_por_job():
    texto = troca(RUN, "        run: |\n          uv run pytest || true\n") + "  outro:\n    steps:\n      - run: '  echo oi  '\n      - name: sem run\n"
    assert comandos(texto) == {"testes": ["uv run pytest || true"], "outro": ["echo oi"]}
    assert comandos(BOM)["testes"] == ["uv run pytest"]
    with pytest.raises(ValueError, match="YAML inválido"):
        comandos("- lista\n")
