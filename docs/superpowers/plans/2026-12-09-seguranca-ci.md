# Vesper Cobrança — Segurança, PR B: CI e cadeia de dependências Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** cada action, imagem e binário do CI fica fixado pelo conteúdo e conferido na fonte
oficial; o token do CI só lê; vulnerabilidade conhecida e segredo no histórico reprovam o CI; e
uma guarda, com mutante na P1, impede que cada trava volte atrás.

**Architecture:**
- **Ferramentas do CI** num pacote Python novo, `ci/`, fora de `src/`: regras dos workflows,
  leitura das imagens, exceções da auditoria, auditoria, gitleaks e conferência da cadeia. Cada
  uma é função com teste; o acesso à rede e ao relógio entra por parâmetro.
- **Guarda** em `tests/guarda`: aplica as regras aos arquivos de verdade do repositório.
- **Workflow** `.github/workflows/ci.yml` com três jobs: `testes`, `auditoria`, `segredos`.
- **Evidência** em `provas/saidas`: a conferência da cadeia e as duas provas locais.

**Tech Stack:** Python 3.13, uv 0.13, pytest, PyYAML (só `safe_load`), pip-audit 2.10, gitleaks
8.30.1 (binário), GitHub Actions, Dependabot, Docker.

**Spec:** `docs/superpowers/specs/2026-12-09-seguranca-ci.md`

**Aprovação:** o dono aprovou em 2026-12-09, com D1 a D10 como recomendados e dois acréscimos
(A1 e A2 na spec), já incorporados às Tasks 5, 7 e 8.

## Global Constraints

- Tudo dos incrementos anteriores continua valendo: relógio injetado, fuso de São Paulo, falha
  fechada, log e saída sem segredo, proibido afrouxar CHECK, FK ou teste para algo passar.
- **Docker e ambiente:** todo `docker compose` com `--env-file` apontando para um arquivo vazio.
  Nunca rodar comando que imprima variáveis de ambiente ou configuração resolvida (`env`,
  `printenv`, `set`, `docker compose config`, `docker inspect`). Não abrir o `.env`.
- **Nenhuma chamada ao sandbox.** Envio FALSO.
- **Nunca uma chave, nem falsa, no repositório.**
  - A chave falsa só existe em tempo de execução, montada por concatenação
    (`"$" + "aact_" + "prod_" + ...`). Nenhum literal, comentário ou documento traz o prefixo
    seguido de 16 ou mais caracteres de corpo.
  - **Nenhuma asserção recebe a chave falsa**, nem como argumento, nem como variável da
    expressão. Quando a asserção falha, o pytest mostra o valor de cada argumento e de cada
    variável dela, e a saída da P1 é versionada: a chave entraria no repositório. A chave é
    montada dentro de um auxiliar que recebe o nome da forma (`producao`, `sandbox`,
    `formato_antigo`, e os mesmos três com `_sem_cifrao`) e devolve um booleano ou um resultado sem a chave. Os ids e os valores de
    `parametrize` também são só os nomes.
  - Mensagem de achado nunca traz o trecho que casou; traz só o caminho do arquivo.
- **gitleaks local só no modo `git`, sobre um clone em pasta temporária.** Nunca o modo `dir`,
  nunca a pasta do projeto: o `.env` não pode ficar ao alcance da ferramenta.
- **Digest de imagem** é lido do registro por HTTP. Nunca `docker inspect`.
- **YAML só com `yaml.safe_load`.**
- **Regex:** só `fullmatch`, nunca `$` sozinho; classes ASCII explícitas, nunca `\w` nem `\d`;
  sem flag.
- **Nenhum teste do pytest usa a rede.** Ferramenta que fala com a rede recebe a função de
  acesso por parâmetro, e o teste passa uma resposta montada.
- **Nenhum teste do pytest depende da data de hoje.** A validade das exceções contra o dia de
  hoje é conferida pelo job do CI, não pela suíte.
- **Valores fixados** (medidos em 2026-12-09; a Task 6 confere de novo e registra):

  | O que | Valor |
  |---|---|
  | `actions/checkout` | `3d3c42e5aac5ba805825da76410c181273ba90b1` com o comentário `# v7.0.1` |
  | `astral-sh/setup-uv` | `36300bab3f61b84e19f32b6bd26b7897f3c7e951` com o comentário `# v10.4.2` |
  | uv | `0.13.13`, `checksum` `f5721ccf97321af0b405ca7d615a830a332848e3dfb293bcd93e95c829ab37a9` |
  | Imagem do uv | `ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af` |
  | Postgres | `postgres:17.12@sha256:97fb53376be3e4fb1a8a61421daa69dcc3bf2fa39bda3259f5245f9a455af1a9` |
  | Python do mutmut | `python:3.13.18-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7` |
  | gitleaks 8.30.1, Linux x64 | `gitleaks_8.30.1_linux_x64.tar.gz`, SHA-256 `551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb` |
  | gitleaks 8.30.1, Windows x64 | `gitleaks_8.30.1_windows_x64.zip`, SHA-256 `d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e` |

- **Se o CI recusar um valor fixado** (o `checksum` do uv, por exemplo): achar a causa
  (superpowers:systematic-debugging). Nunca tirar a trava para o CI passar.
- **Segredo real achado no histórico:** parar e avisar o dono. Não reescrever histórico.
- **Teste-alvo de mutante falha por asserção com a mensagem do problema:**
  `assert not achados, "\n".join(achados)`. Onde o código levanta exceção, um auxiliar do teste
  devolve o motivo (ou `None`), e a asserção compara o motivo.
- **Ids de caso em ASCII simples** em todo `parametrize`.
- **Arquivos:** as ferramentas Write e Edit transformam `\u` + 4 dígitos hexadecimais no
  caractere literal; arquivo com esse escape vai por heredoc com delimitador entre aspas
  simples. Todo arquivo é gravado com LF. No Windows, evidência nunca é gravada por
  redirecionamento do shell: a ferramenta grava o arquivo (`write_bytes`). A guarda
  (`tests/guarda`) roda antes de cada commit.
- **P1 e P2 nunca ao mesmo tempo.**
- **Push:** a branch `feat/seguranca-ci` é desta tarefa. Há push ao fim das Tasks 2, 4 e 5,
  para ver o CI com cada job novo. O PR só é aberto na Task 9. **Sem merge.**
- **Commits** terminam com `Claude-Session: https://claude.ai/code/session_012E9xy7cEEMzXm8zqA6f936`.

## Review Focus

1. **O `on:` do YAML.** O PyYAML lê a chave `on` como o booleano `True`. O gatilho pode vir
   como texto (`on: push`), lista ou objeto. A regra dos gatilhos lê as três formas e a chave
   `True`. Teste: Task 1, casos `prt_em_lista`, `prt_texto`, `on_texto`, `on_lista`.
2. **O último dia da validade, em São Paulo.** Às 23h30 de São Paulo do último dia, em UTC já é
   o dia seguinte; a exceção ainda vale. Teste: Task 4, `test_hoje_e_o_dia_de_sao_paulo` e
   `test_validade`.
3. **Formas do Dockerfile.** `FROM --platform=... imagem AS estágio`, `from` minúsculo,
   `FROM <estágio>`, `COPY --from=<estágio>`, `COPY --from=0`, continuação de linha que começa
   com `FROM`, e imagem vinda de variável. Teste: Task 3, `test_imagens_do_dockerfile`.
4. **O pip-audit que não audita.** Pacote pulado, relatório ilegível, erro ao rodar e a mesma
   vulnerabilidade repetida no relatório (medido: `flask==0.5` devolve cada id mais de uma
   vez). Tudo o que não for um relatório completo reprova; o repetido conta uma vez. Teste:
   Task 4, `test_relatorio_ilegivel_reprova`, `test_pacote_pulado_reprova`,
   `test_erro_do_pip_audit_reprova`, `test_vulnerabilidade_sem_excecao_reprova`.
5. **O arquivo baixado do gitleaks.** Membro a mais, caminho com `../` e binário numa subpasta:
   só o binário da raiz do arquivo é extraído, e só depois de o SHA-256 bater. Teste: Task 5,
   `test_instalar_extrai_so_o_binario` e `test_instalar_nao_extrai_quando_o_sha256_nao_bate`.

---

### Task 1: PyYAML, o pacote `ci` e as regras dos workflows

**Files:**
- Modify: `pyproject.toml` (`dev = ["pytest>=8", "pyyaml>=6"]`), `uv.lock` (`uv lock`)
- Create: `ci/__init__.py` (vazio), `ci/workflows.py`, `ci/yaml_seguro.py`,
  `tests/ci/__init__.py` (vazio), `tests/ci/test_regras_de_workflow.py`,
  `tests/ci/test_yaml_seguro.py`, `tests/guarda/test_yaml_seguro.py`

**Interfaces:**
- Produces (`ci.workflows`):

```python
ACTIONS_PERMITIDAS = frozenset({"actions/checkout", "astral-sh/setup-uv"})
GATILHOS_PERMITIDOS = frozenset({"push", "pull_request", "schedule"})

@dataclass(frozen=True)
class Uso:
    repositorio: str  # "actions/checkout": os dois primeiros segmentos do que vem antes do @
    sha: str          # o que vem depois do @
    tag: str          # "v7.0.1", do comentário da linha; "" se não houver

def usos(texto: str) -> list[Uso]                      # das linhas `uses:` do texto, na ordem
def imagens(texto: str) -> list[str]                   # services.*.image e container, de todo job
def versao_do_uv(texto: str) -> list[tuple[str, str]]  # (version, checksum) de cada passo com setup-uv
REGRAS: dict[str, Callable[[str, str], list[str]]]     # nome da regra -> regra(nome_do_arquivo, texto)
def problemas(regra: str, nome: str, texto: str) -> list[str]
```

- As oito regras e o texto exato de cada problema (`{nome}` é o nome do arquivo; passo conta
  de 1):

| Regra | Problema |
|---|---|
| toda regra | `{nome}: YAML inválido` (não é YAML, tem mais de um documento ou não é objeto no topo) |
| `uses_por_sha` | `{nome}: uses fora do padrão (SHA de 40 caracteres e a tag no comentário): {valor ou linha}` e `{nome}: uses fora de linha própria` |
| `actions_permitidas` | `{nome}: action fora da lista permitida: {dono/repo}` |
| `permissions` | `{nome}: permissions ausente no topo`; `{nome}: permissions do topo diferente de contents: read`; `{nome}: job {job} com permissão de escrita ({chave}: {valor})`; `{nome}: job {job} com permissions em texto ({valor})` |
| `gatilhos` | `{nome}: sem gatilho`; `{nome}: gatilho não permitido: {gatilho}`; `{nome}: o texto pull_request_target aparece no arquivo` |
| `run_sem_expressao` | `{nome}: expressão ${{ }} dentro de run (job {job}, passo {n})` |
| `checkout_sem_credencial` | `{nome}: checkout sem persist-credentials: false (job {job}, passo {n})` |
| `uv_fixado` | `{nome}: setup-uv sem versão exata do uv (job {job}, passo {n})`; `{nome}: setup-uv sem checksum de 64 hexadecimais (job {job}, passo {n})`; `{nome}: setup-uv com cache (job {job}, passo {n})` |
| `imagens_por_digest` | `{nome}: imagem sem tag e digest: {imagem}` |

- `uses_por_sha`, em três conferências:
  1. cada valor de `uses` do YAML (de passo e de job) casa por inteiro com
     `dono/repo[/caminho]@<40 de [0-9a-f]>`;
  2. cada linha do texto que começa com `uses:` (com ou sem o `- ` da lista) casa por inteiro
     com `<referência>@<40 de [0-9a-f]>`, espaços, `#`, espaços e `v<número>[.<número>[.<número>]]`;
  3. o número de linhas `uses:` do texto é igual ao número de valores de `uses` do YAML. Se
     não for: `uses fora de linha própria`.
- `permissions` de job só é aceito como objeto, e sem valor `write`. O topo tem de ser
  exatamente `{"contents": "read"}`.
- `checkout_sem_credencial` exige o booleano `False` do YAML. O texto `"false"` é recusado.
- `uv_fixado`: `version` casa por inteiro com `<número>.<número>.<número>`; `checksum` com 64
  de `[0-9a-f]`; `enable-cache` é o booleano `False`.
- Produces (`ci.yaml_seguro`):
  `usos_inseguros(codigo: str) -> list[str]`, com `PERMITIDOS = frozenset({"safe_load", "YAMLError"})`.
  Lê a árvore sintática. Devolve `linha {n}: yaml.{nome}` para todo atributo do módulo `yaml`
  (importado com qualquer apelido) e todo nome de `from yaml import ...` fora de `PERMITIDOS`,
  ordenado por linha e nome.

- [ ] **Step 1: PyYAML no grupo `dev` e o lock**

Run: `uv lock` e `uv sync --frozen`
Expected: o `uv.lock` ganha `pyyaml`; `uv run python -c "import yaml; print(yaml.__version__)"`
imprime a versão.

- [ ] **Step 2: Escrever os testes das regras (`tests/ci/test_regras_de_workflow.py`)**

```python
import pytest

from ci.workflows import REGRAS, Uso, imagens, problemas, usos, versao_do_uv

S = "a" * 40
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
}


def troca(velho: str, novo: str) -> str:
    assert BOM.count(velho) == 1, velho
    return BOM.replace(velho, novo)


def test_as_oito_regras_existem():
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
```

- [ ] **Step 3: Rodar e ver falhar**

Run: `uv run pytest tests/ci/test_regras_de_workflow.py -q -p no:cacheprovider`
Expected: erro de coleta, `ModuleNotFoundError: No module named 'ci'`.

- [ ] **Step 4: Implementar `ci/__init__.py` e `ci/workflows.py`**

O YAML entra só por `yaml.safe_load`, dentro de um `try` que transforma `yaml.YAMLError` em
`YAML inválido`. A chave dos gatilhos é procurada como `"on"` e como `True`. Também é `YAML inválido` o que
não tem a forma de um workflow: sem `jobs`, job que não é objeto, passo que não é objeto.

- [ ] **Step 5: Rodar e ver passar**

Run: `uv run pytest tests/ci/test_regras_de_workflow.py -q -p no:cacheprovider`
Expected: todos passam (1 + 8 + 49 + 8 + 56 + 1 = 123).

- [ ] **Step 6: Escrever os testes do YAML seguro**

`tests/ci/test_yaml_seguro.py`:

```python
import pytest

from ci.yaml_seguro import usos_inseguros

INSEGUROS = [
    ("load", "import yaml\nyaml.load(x)\n", ["linha 2: yaml.load"]),
    ("load_com_loader", "import yaml\nyaml.load(x, Loader=yaml.SafeLoader)\n", ["linha 2: yaml.SafeLoader", "linha 2: yaml.load"]),
    ("apelido", "import yaml as y\ny.unsafe_load(x)\n", ["linha 2: yaml.unsafe_load"]),
    ("full_load", "import yaml\nyaml.full_load(x)\n", ["linha 2: yaml.full_load"]),
    ("load_all", "import yaml\nyaml.load_all(x)\n", ["linha 2: yaml.load_all"]),
    ("safe_load_all", "import yaml\nyaml.safe_load_all(x)\n", ["linha 2: yaml.safe_load_all"]),
    ("sem_chamar", "import yaml\nf = yaml.load\n", ["linha 2: yaml.load"]),
    ("from_load", "from yaml import load\n", ["linha 1: yaml.load"]),
    ("from_loader", "from yaml import safe_load, Loader\n", ["linha 1: yaml.Loader"]),
    ("from_estrela", "from yaml import *\n", ["linha 1: yaml.*"]),
]
SEGUROS = [
    ("safe_load", "import yaml\nyaml.safe_load(x)\n"),
    ("yaml_error", "import yaml\ntry:\n    pass\nexcept yaml.YAMLError:\n    pass\n"),
    ("from_safe_load", "from yaml import safe_load\n"),
    ("so_em_texto", "# yaml.load(x)\nx = 'yaml.load'\n"),
    ("outro_objeto", "carga = object()\ncarga.load(1)\n"),
]


@pytest.mark.parametrize(("codigo", "esperado"), [(c, e) for _, c, e in INSEGUROS], ids=[i for i, _, _ in INSEGUROS])
def test_uso_inseguro_e_apontado(codigo, esperado):
    assert usos_inseguros(codigo) == esperado


@pytest.mark.parametrize("codigo", [c for _, c in SEGUROS], ids=[i for i, _ in SEGUROS])
def test_uso_seguro_passa(codigo):
    assert usos_inseguros(codigo) == []
```

`tests/guarda/test_yaml_seguro.py`:

```python
from pathlib import Path

from ci.yaml_seguro import usos_inseguros
from tests.guarda.test_texto_versionado import versionados

RAIZ = Path(__file__).resolve().parents[2]


def test_nenhum_carregamento_inseguro_de_yaml():
    achados = [
        f"{caminho}: {uso}"
        for caminho in versionados(RAIZ)
        if caminho.endswith(".py")
        for uso in usos_inseguros((RAIZ / caminho).read_text(encoding="utf-8"))
    ]
    assert not achados, "\n".join(achados)
```

- [ ] **Step 7: Rodar e ver falhar; implementar `ci/yaml_seguro.py`; rodar e ver passar**

Run: `uv run pytest tests/ci tests/guarda -q -p no:cacheprovider`
Expected: primeiro `ModuleNotFoundError: No module named 'ci.yaml_seguro'`; depois da
implementação, todos passam.

- [ ] **Step 8: Suíte, guarda e commit**

Run: `uv run pytest -q -p no:cacheprovider`
Expected: tudo verde, 0 pulados.

```bash
git add pyproject.toml uv.lock ci tests/ci tests/guarda/test_yaml_seguro.py
git commit -m "feat: regras da guarda dos workflows e a conferência do YAML seguro"
```

---

### Task 2: O workflow endurecido (itens 1, 2, 3 e 5, e o Postgres do CI)

**Files:**
- Create: `tests/guarda/test_workflows.py`
- Modify: `.github/workflows/ci.yml`

**Interfaces:**
- Consumes: `ci.workflows.REGRAS`, `ci.workflows.problemas`.
- Produces: `tests/guarda/test_workflows.py::test_workflows_do_repositorio[<regra>]`, um caso por
  regra. São os alvos dos mutantes `ci-a` a `ci-h` e `ci-m` (Task 8).

- [ ] **Step 1: Escrever o teste dos workflows de verdade**

```python
from pathlib import Path

import pytest

from ci.workflows import REGRAS, problemas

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
```

- [ ] **Step 2: Rodar e ver falhar pelo motivo certo**

Run: `uv run pytest tests/guarda/test_workflows.py -q -p no:cacheprovider`
Expected: 5 vermelhos e 5 verdes. Vermelhos, com o workflow de hoje:
- `[uses_por_sha]`: duas linhas, `actions/checkout@v4` e `astral-sh/setup-uv@v6`;
- `[permissions]`: `ci.yml: permissions ausente no topo`;
- `[checkout_sem_credencial]`: `(job testes, passo 1)`;
- `[uv_fixado]`: os três problemas, `(job testes, passo 2)`;
- `[imagens_por_digest]`: `ci.yml: imagem sem tag e digest: postgres:17`.

Verdes: `[actions_permitidas]`, `[gatilhos]`, `[run_sem_expressao]` e os dois testes de arquivo.

- [ ] **Step 3: Reescrever o começo do `ci.yml`**

Do `name:` até o segundo passo do job `testes`, exatamente:

```yaml
name: CI

on:
  push:
    branches: ["**"]
  pull_request:
  schedule:
    # Segunda-feira, 10h23 UTC (7h23 em São Paulo): a auditoria e a varredura rodam sem push.
    - cron: "23 10 * * 1"

# O token do CI só lê. Nenhum job pede mais do que isto.
permissions:
  contents: read

jobs:
  testes:
    runs-on: ubuntu-latest
    timeout-minutes: 20
    services:
      postgres:
        image: postgres:17.12@sha256:97fb53376be3e4fb1a8a61421daa69dcc3bf2fa39bda3259f5245f9a455af1a9
        env:
          POSTGRES_USER: vesper
          POSTGRES_PASSWORD: vesper
          POSTGRES_DB: vesper_teste
        ports:
          - 5434:5432
        options: >-
          --health-cmd "pg_isready -U vesper -d vesper_teste"
          --health-interval 2s
          --health-timeout 3s
          --health-retries 30
    env:
      VESPER_TEST_DATABASE_URL: postgresql+psycopg://vesper:vesper@127.0.0.1:5434/vesper_teste
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false

      - uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2
        with:
          version: "0.13.13"
          checksum: "f5721ccf97321af0b405ca7d615a830a332848e3dfb293bcd93e95c829ab37a9"
          python-version: "3.13"
          enable-cache: false
```

Os quatro passos seguintes (a recusa da `ASAAS_API_KEY`, `uv sync --frozen`, `uv run pytest` e a
coleta do marcador `sandbox`) ficam como estão.

- [ ] **Step 4: Rodar e ver passar**

Run: `uv run pytest tests/guarda/test_workflows.py -q -p no:cacheprovider`
Expected: 10 passam.

- [ ] **Step 5: Suíte, commit, push e o CI**

Run: `uv run pytest -q -p no:cacheprovider`
Expected: tudo verde, 0 pulados.

```bash
git add tests/guarda/test_workflows.py .github/workflows/ci.yml
git commit -m "ci: actions por SHA, token só de leitura, checkout sem credencial e uv fixado"
git push -u origin feat/seguranca-ci
```

Run: `gh run watch --exit-status` (a execução de push do commit)
Expected: verde. É a primeira execução com `checkout` v7, `setup-uv` v10, o `checksum` e a
imagem por digest. Se algo for recusado, vale a regra das Global Constraints: achar a causa.

---

### Task 3: Imagens por digest no compose e no Dockerfile (item 4)

**Files:**
- Create: `ci/imagens.py`, `tests/ci/test_imagens.py`, `tests/guarda/test_imagens_fixadas.py`
- Modify: `docker-compose.yml`, `provas/mutmut/Dockerfile`

**Interfaces:**
- Consumes: `ci.workflows.imagens`, `ci.workflows.versao_do_uv`.
- Produces (`ci.imagens`):

```python
def por_digest(referencia: str) -> bool            # nome:tag@sha256:<64 de [0-9a-f]>, por inteiro
def imagens_do_compose(texto: str) -> list[str]    # o `image` de cada serviço; sem `image`: "<serviço>: sem image"
def imagens_do_dockerfile(texto: str) -> list[str] # FROM e COPY --from=, na ordem, sem estágios nem índices
def sem_digest(referencias: list[str]) -> list[str]
```

- `imagens_do_dockerfile` junta primeiro as linhas continuadas com `\`, ignora comentário, lê
  `FROM` sem diferenciar maiúscula de minúscula, pula `--platform=...`, guarda o nome depois de
  `AS` como estágio, e não devolve referência que seja um estágio já declarado ou um número.
  O `from=` de um `RUN --mount=` é lido do mesmo jeito.

- [ ] **Step 1: Escrever os testes (`tests/ci/test_imagens.py`)**

```python
import pytest

from ci.imagens import imagens_do_compose, imagens_do_dockerfile, por_digest, sem_digest

D = "b" * 64
REFERENCIAS = [
    ("postgres", f"postgres:17.12@sha256:{D}", True),
    ("uv", f"ghcr.io/astral-sh/uv:0.13.13@sha256:{D}", True),
    ("python", f"python:3.13.18-slim@sha256:{D}", True),
    ("so_tag", "postgres:17.12", False),
    ("so_digest", f"postgres@sha256:{D}", False),
    ("digest_de_63", f"postgres:17.12@sha256:{D[:63]}", False),
    ("digest_de_65", f"postgres:17.12@sha256:{D}0", False),
    ("digest_maiusculo", f"postgres:17.12@sha256:{D.upper()}", False),
    ("sha512", f"postgres:17.12@sha512:{D}", False),
    ("quebra_no_fim", f"postgres:17.12@sha256:{D}\n", False),
    ("variavel", "${IMAGEM}", False),
    ("vazio", "", False),
]
DOCKERFILE = (
    "# comentário: FROM python:3\n"
    f"FROM --platform=linux/amd64 python:3.13.18-slim@sha256:{D} AS base\n"
    "from base as outro\n"
    f"COPY --from=ghcr.io/astral-sh/uv:0.13.13@sha256:{D} /uv /usr/local/bin/uv\n"
    "COPY --from=base /a /b\n"
    "COPY --from=0 /a /b\n"
    "COPY pyproject.toml ./\n"
    "RUN echo um \\\n"
    "FROM dois\n"
    "FROM ${IMAGEM}\n"
)


@pytest.mark.parametrize(("referencia", "esperado"), [(r, e) for _, r, e in REFERENCIAS], ids=[i for i, _, _ in REFERENCIAS])
def test_por_digest(referencia, esperado):
    assert por_digest(referencia) is esperado


def test_imagens_do_dockerfile():
    assert imagens_do_dockerfile(DOCKERFILE) == [
        f"python:3.13.18-slim@sha256:{D}",
        f"ghcr.io/astral-sh/uv:0.13.13@sha256:{D}",
        "${IMAGEM}",
    ]


# O `RUN --mount=...,from=<imagem>` também traz uma imagem de fora.
def test_imagem_de_mount_tambem_e_lida():
    texto = (
        f"FROM python:3.13.18-slim@sha256:{D} AS base\n"
        "RUN --mount=type=bind,from=base,target=/a true\n"
        "RUN --mount=type=cache,target=/c --mount=type=bind,from=alpine:3.20,target=/b true\n"
    )
    assert imagens_do_dockerfile(texto) == [f"python:3.13.18-slim@sha256:{D}", "alpine:3.20"]


def test_imagens_do_compose():
    texto = "services:\n  postgres:\n    image: postgres:17.12\n  outro:\n    build: .\n"
    assert imagens_do_compose(texto) == ["postgres:17.12", "outro: sem image"]


def test_sem_digest():
    assert sem_digest([f"postgres:17.12@sha256:{D}", "postgres:17.12", "outro: sem image"]) == ["postgres:17.12", "outro: sem image"]
```

- [ ] **Step 2: Rodar e ver falhar; implementar `ci/imagens.py`; rodar e ver passar**

Run: `uv run pytest tests/ci/test_imagens.py -q -p no:cacheprovider`
Expected: primeiro `ModuleNotFoundError: No module named 'ci.imagens'`; depois, 16 passam.

- [ ] **Step 3: Escrever a guarda das imagens (`tests/guarda/test_imagens_fixadas.py`)**

```python
from pathlib import Path

from ci.imagens import imagens_do_compose, imagens_do_dockerfile, sem_digest
from ci.workflows import imagens, versao_do_uv

RAIZ = Path(__file__).resolve().parents[2]
UV = "ghcr.io/astral-sh/uv:"


def _texto(caminho: str) -> str:
    return (RAIZ / caminho).read_text(encoding="utf-8")


def test_ha_imagens_para_conferir():
    assert len(imagens_do_compose(_texto("docker-compose.yml"))) == 1
    assert len(imagens_do_dockerfile(_texto("provas/mutmut/Dockerfile"))) == 2


def test_compose_so_tem_imagem_por_digest():
    ruins = sem_digest(imagens_do_compose(_texto("docker-compose.yml")))
    assert not ruins, "docker-compose.yml: imagem sem tag e digest: " + ", ".join(ruins)


def test_dockerfile_so_tem_imagem_por_digest():
    ruins = sem_digest(imagens_do_dockerfile(_texto("provas/mutmut/Dockerfile")))
    assert not ruins, "provas/mutmut/Dockerfile: imagem sem tag e digest: " + ", ".join(ruins)


def test_postgres_do_ci_e_do_compose_sao_a_mesma_imagem():
    do_ci = imagens(_texto(".github/workflows/ci.yml"))
    do_compose = imagens_do_compose(_texto("docker-compose.yml"))
    assert do_ci == do_compose, f"CI: {do_ci}; compose: {do_compose}"


def test_uv_do_ci_e_do_dockerfile_sao_a_mesma_versao():
    do_ci = sorted({versao for versao, _ in versao_do_uv(_texto(".github/workflows/ci.yml"))})
    do_dockerfile = [
        r[len(UV):].split("@")[0] for r in imagens_do_dockerfile(_texto("provas/mutmut/Dockerfile")) if r.startswith(UV)
    ]
    assert do_ci == do_dockerfile, f"CI: {do_ci}; Dockerfile: {do_dockerfile}"
```

- [ ] **Step 4: Rodar e ver falhar pelo motivo certo**

Run: `uv run pytest tests/guarda/test_imagens_fixadas.py -q -p no:cacheprovider`
Expected: 4 vermelhos e 1 verde (`test_ha_imagens_para_conferir`):
- compose: `imagem sem tag e digest: postgres:17`;
- Dockerfile: `python:3.13-slim, ghcr.io/astral-sh/uv:0.13.6`;
- mesma imagem: `CI: ['postgres:17.12@sha256:97fb...']; compose: ['postgres:17']`;
- mesma versão: `CI: ['0.13.13']; Dockerfile: ['0.13.6']`.

- [ ] **Step 5: Fixar as imagens**

- `docker-compose.yml`: `image: postgres:17.12@sha256:97fb53376be3e4fb1a8a61421daa69dcc3bf2fa39bda3259f5245f9a455af1a9`
- `provas/mutmut/Dockerfile`:
  - `FROM python:3.13.18-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7`
  - `COPY --from=ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af /uv /usr/local/bin/uv`

- [ ] **Step 6: Rodar e ver passar, e conferir que as imagens servem**

Run: `uv run pytest tests/guarda/test_imagens_fixadas.py -q -p no:cacheprovider`
Expected: 5 passam.

Run: `docker compose --env-file <arquivo vazio> down -v`, depois
`docker compose --env-file <arquivo vazio> up -d --wait`, depois
`uv run pytest -q -p no:cacheprovider`
Expected: o container fica `Healthy`; a suíte fica verde, 0 pulados.

Run: `docker build -f provas/mutmut/Dockerfile -t vesper-mutmut .`
Expected: constrói. O mutmut inteiro roda na Task 9.

- [ ] **Step 7: Commit**

```bash
git add ci/imagens.py tests/ci/test_imagens.py tests/guarda/test_imagens_fixadas.py docker-compose.yml provas/mutmut/Dockerfile
git commit -m "ci: imagens por digest no compose e no Dockerfile do mutmut"
```

---

### Task 4: Auditoria das dependências e exceções com validade (item 6)

**Files:**
- Modify: `pyproject.toml` (`auditoria = ["pip-audit>=2.10"]` em `[dependency-groups]`),
  `uv.lock`, `.github/workflows/ci.yml` (job `auditoria`)
- Create: `ci/excecoes.py`, `ci/auditar.py`, `ci/excecoes-da-auditoria.toml`,
  `tests/ci/test_excecoes.py`, `tests/ci/test_auditar.py`,
  `tests/guarda/test_excecoes_do_repositorio.py`, `provas/saidas/auditoria-local.txt`

**Interfaces:**
- Consumes: `vesper_cobranca.relogio` (`Relogio`, `RelogioDoSistema`, `FUSO_SP`).
- Produces (`ci.excecoes`):

```python
VALIDADE_MAXIMA_EM_DIAS = 90

@dataclass(frozen=True)
class Excecao:
    id: str
    pacote: str
    justificativa: str
    validade: date

class ExcecaoInvalida(ValueError): ...   # str(erro) é o motivo

def ler_excecoes(texto: str) -> tuple[Excecao, ...]
def problemas_de_validade(excecoes: Sequence[Excecao], hoje: date) -> list[str]
```

- Motivos de `ExcecaoInvalida`, exatamente (`{n}` é a posição da entrada, de 1):
  `arquivo de exceções inválido` (TOML quebrado, ou chave no topo que não seja `excecao`);
  `exceção {n}: campo faltando: {campo}`; `exceção {n}: campo desconhecido: {campo}`;
  `exceção {n}: id fora do formato` (o id casa por inteiro com
  `(PYSEC|GHSA|CVE)-[A-Za-z0-9-]{1,40}`); `exceção {n}: pacote em branco` (vazio, só espaços ou
  fora do tipo texto); `exceção {n}: justificativa com menos de 20 caracteres`
  (conta depois de tirar os espaços das pontas); `exceção {n}: validade não é uma data` (só a
  data do TOML; texto e data com hora são recusados); `exceção {n}: id repetido`.
- A leitura para no primeiro motivo. Em cada entrada, a ordem é: campo desconhecido; campo
  faltando (o primeiro, na ordem `id`, `pacote`, `justificativa`, `validade`); formato do id;
  pacote; justificativa; validade; id repetido.
- A data com hora do TOML chega como `datetime`, que é subclasse de `date`: a conferência é
  pelo tipo exato.
- `problemas_de_validade`, exatamente:
  `exceção vencida: {id} ({pacote}), validade {AAAA-MM-DD}` quando `hoje > validade`;
  `exceção com validade além de 90 dias: {id} ({pacote}), validade {AAAA-MM-DD}` quando
  `validade - hoje` passa de 90 dias.
- Produces (`ci.auditar`):

```python
def sem_marcadores(requisitos: str) -> str     # tira o " ; <marcador>" de cada linha de requisito
def hoje_em_sao_paulo(relogio: Relogio) -> date
def executar(requisitos: str, excecoes: str, hoje: date, auditar: Callable[[str], str]) -> tuple[int, list[str]]
def main(argumentos: Sequence[str] | None = None) -> int
```

- `auditar(requisitos_sem_marcadores)` devolve o texto do relatório JSON do pip-audit. O de
  verdade grava o arquivo numa pasta temporária e roda
  `python -m pip_audit --require-hashes --disable-pip --progress-spinner off -f json -o <saída> -r <arquivo>`.
- Formato do relatório (medido com o pip-audit 2.10.1): objeto com `dependencies`; cada
  dependência tem `name`, `version` e `vulns`; cada vulnerabilidade tem `id`, `fix_versions` e
  `aliases`. Dependência pulada traz `skip_reason` no lugar de `version` e `vulns`.
- Linhas de `executar`, exatamente, nesta ordem:
  1. se o arquivo de exceções for inválido: `auditoria reprovada: {motivo}`, e mais nada;
  2. se o pip-audit não rodar: `auditoria reprovada: o pip-audit não rodou`; relatório fora do
     formato: `auditoria reprovada: relatório ilegível`; dependência pulada:
     `auditoria reprovada: pacote pulado pelo pip-audit: {nome}`. Nos três casos, mais nada;
  3. as de `problemas_de_validade`;
  4. `vulnerabilidade sem exceção: {pacote} {versão} {id} (corrigida em: {versões separadas por vírgula, ou "sem correção"})`,
     em ordem de pacote e id, cada id uma vez por pacote;
  5. `exceção sem uso: {id} ({pacote})`;
  6. `auditoria reprovada` (código 1) ou
     `auditoria aprovada: {n} pacotes, {m} exceções em uso` (código 0).
- A exceção cobre a vulnerabilidade quando o pacote é o mesmo (comparado em minúsculas) e o `id`
  da exceção é o `id` da vulnerabilidade ou um dos `aliases`. Exceção vencida não cobre, e
  também não entra em "sem uso": ela já aparece como vencida.
- O pip-audit sai com código 1 quando acha vulnerabilidade. Com o relatório gravado, isso não é
  erro: quem decide é a leitura do relatório. Sem relatório, ou com outro código, o `auditar`
  de verdade levanta exceção, e o `executar` responde `o pip-audit não rodou`.
- `main`: `python -m ci.auditar [--requisitos ARQUIVO] [--excecoes ARQUIVO]`. Sem
  `--requisitos`, exporta com
  `uv export --frozen --all-groups --no-emit-project --no-header --no-annotate --format requirements-txt`.
  Sem `--excecoes`, usa `ci/excecoes-da-auditoria.toml`. Imprime as linhas e devolve o código.

- [ ] **Step 1: O grupo `auditoria` e o lock**

Run: `uv lock`, depois `uv sync --frozen --group auditoria`
Expected: `uv run --frozen --group auditoria python -m pip_audit --version` imprime `pip-audit 2.10.x`.

- [ ] **Step 2: Escrever os testes das exceções (`tests/ci/test_excecoes.py`)**

```python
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
```

- [ ] **Step 3: Rodar e ver falhar; implementar `ci/excecoes.py`; rodar e ver passar**

Run: `uv run pytest tests/ci/test_excecoes.py -q -p no:cacheprovider`
Expected: primeiro `ModuleNotFoundError: No module named 'ci.excecoes'`; depois, 22 passam.

- [ ] **Step 4: Escrever os testes da auditoria (`tests/ci/test_auditar.py`)**

```python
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
    assert executar("x", "", HOJE, lambda _: relatorio(LIMPO)) == (0, ["auditoria aprovada: 1 pacotes, 0 exceções em uso"])


# Alvo do mutante ci-q. O relatório repete cada id, como o pip-audit faz com o flask 0.5.
def test_vulnerabilidade_sem_excecao_reprova():
    assert executar("x", "", HOJE, lambda _: relatorio(LIMPO, FLASK, SEM_CORRECAO)) == (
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
    assert executar("x", excecoes, HOJE, lambda _: relatorio(FLASK)) == (0, ["auditoria aprovada: 1 pacotes, 2 exceções em uso"])


def test_excecao_de_outro_pacote_nao_cobre():
    excecoes = excecao("PYSEC-2018-66", pacote="jinja2") + excecao("PYSEC-2019-179")
    assert executar("x", excecoes, HOJE, lambda _: relatorio(FLASK)) == (
        1,
        [
            "vulnerabilidade sem exceção: flask 0.5 PYSEC-2018-66 (corrigida em: 0.12.3)",
            "exceção sem uso: PYSEC-2018-66 (jinja2)",
            "auditoria reprovada",
        ],
    )


def test_excecao_vencida_nao_cobre():
    excecoes = excecao("PYSEC-2018-66", validade="2026-12-08") + excecao("PYSEC-2019-179")
    assert executar("x", excecoes, HOJE, lambda _: relatorio(FLASK)) == (
        1,
        [
            "exceção vencida: PYSEC-2018-66 (flask), validade 2026-12-08",
            "vulnerabilidade sem exceção: flask 0.5 PYSEC-2018-66 (corrigida em: 0.12.3)",
            "auditoria reprovada",
        ],
    )


def test_excecao_sem_uso_reprova():
    assert executar("x", excecao("PYSEC-2018-66"), HOJE, lambda _: relatorio(LIMPO)) == (
        1,
        ["exceção sem uso: PYSEC-2018-66 (flask)", "auditoria reprovada"],
    )


def test_arquivo_de_excecoes_invalido_reprova_sem_auditar():
    chamadas = []
    codigo, saida = executar("x", '[[excecao]]\nid = "PYSEC-2018-66"\n', HOJE, lambda r: chamadas.append(r) or relatorio(LIMPO))
    assert (codigo, saida, chamadas) == (1, ["auditoria reprovada: exceção 1: campo faltando: pacote"], [])


@pytest.mark.parametrize(
    "texto",
    ["", "não é json", "[]", '{"dependencies": "x"}', '{"dependencies": [{"name": "a"}]}', '{"dependencies": [{"name": "a", "version": "1", "vulns": [{}]}]}'],
    ids=["vazio", "nao_e_json", "lista_no_topo", "dependencies_em_texto", "sem_versao", "vulnerabilidade_sem_id"],
)
def test_relatorio_ilegivel_reprova(texto):
    assert executar("x", "", HOJE, lambda _: texto) == (1, ["auditoria reprovada: relatório ilegível"])


def test_pacote_pulado_reprova():
    pulado = {"name": "estranho", "skip_reason": "motivo do pip-audit"}
    assert executar("x", "", HOJE, lambda _: relatorio(LIMPO, pulado)) == (1, ["auditoria reprovada: pacote pulado pelo pip-audit: estranho"])


def test_erro_do_pip_audit_reprova():
    def auditar(_: str) -> str:
        raise OSError("sem rede")

    assert executar("x", "", HOJE, auditar) == (1, ["auditoria reprovada: o pip-audit não rodou"])


def test_hoje_e_o_dia_de_sao_paulo():
    class RelogioFixo:
        def agora(self) -> datetime:
            return datetime(2027, 1, 1, 2, 30, tzinfo=timezone.utc)  # 23h30 de 31/12 em São Paulo

    assert hoje_em_sao_paulo(RelogioFixo()) == date(2026, 12, 31)
```

- [ ] **Step 5: Rodar e ver falhar; implementar `ci/auditar.py`; rodar e ver passar**

Run: `uv run pytest tests/ci/test_auditar.py -q -p no:cacheprovider`
Expected: primeiro `ModuleNotFoundError: No module named 'ci.auditar'`; depois, 18 passam.

- [ ] **Step 6: O arquivo de exceções e a guarda dele**

`ci/excecoes-da-auditoria.toml`, só comentários (o formato de uma entrada, como na spec, e a
frase "Exceção vencida, sem uso ou com validade além de 90 dias reprova o CI.").

`tests/guarda/test_excecoes_do_repositorio.py`:

```python
from pathlib import Path

from ci.excecoes import ler_excecoes

RAIZ = Path(__file__).resolve().parents[2]


def test_o_arquivo_de_excecoes_do_repositorio_e_valido():
    texto = (RAIZ / "ci" / "excecoes-da-auditoria.toml").read_text(encoding="utf-8")
    assert isinstance(ler_excecoes(texto), tuple)
```

A validade contra o dia de hoje não entra na suíte (Global Constraints): quem confere é o job.

- [ ] **Step 7: Medir com o pip-audit de verdade e gravar a prova local**

Numa pasta temporária fora do repositório (`$PROVA`), com um script que grava a evidência por
`write_bytes`, com LF. Quatro execuções, cada uma com o comando, a saída e o código:

| | Comando | Expected |
|---|---|---|
| 1 | `uv run --frozen --group auditoria python -m ci.auditar` | código 0; `auditoria aprovada: {n} pacotes, 0 exceções em uso` |
| 2 | `... -m ci.auditar --requisitos $PROVA/vulneravel.txt --excecoes $PROVA/vazio.toml` | código 1; as quatro linhas de `flask 0.5` (`PYSEC-2018-66`, `PYSEC-2019-179`, `PYSEC-2023-62`, `PYSEC-2026-2151`, medido em 2026-12-09); `auditoria reprovada` |
| 3 | o mesmo, com `--excecoes $PROVA/validas.toml` (as quatro, validade daqui a 30 dias) | código 0; `auditoria aprovada: 1 pacotes, 4 exceções em uso` |
| 4 | o mesmo, com `--excecoes $PROVA/vencidas.toml` (validade ontem) | código 1; quatro linhas `exceção vencida: ...` |

`$PROVA/vulneravel.txt` tem uma linha:
`flask==0.5 --hash=sha256:20e176b1db0e2bfe92d869f7b5d0ee3e5d6cb60e793755aaf2284bd78a6202ea`
(o hash do `Flask-0.5.tar.gz`, lido de `https://pypi.org/pypi/flask/0.5/json`).

Se o relatório de verdade tiver formato diferente do descrito nas Interfaces, o teste e o
código mudam para o formato medido, com registro (`Ruling`).

A evidência vai para `provas/saidas/auditoria-local.txt`.

- [ ] **Step 8: O job `auditoria` no `ci.yml`**

Depois do job `testes`, exatamente:

```yaml
  auditoria:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false

      - uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2
        with:
          version: "0.13.13"
          checksum: "f5721ccf97321af0b405ca7d615a830a332848e3dfb293bcd93e95c829ab37a9"
          python-version: "3.13"
          enable-cache: false

      - name: Auditoria das dependências do uv.lock (todos os grupos, todas as plataformas)
        run: uv run --frozen --group auditoria python -m ci.auditar
```

- [ ] **Step 9: Suíte, guarda, commit, push e o CI**

Run: `uv run pytest -q -p no:cacheprovider`
Expected: tudo verde, 0 pulados.

```bash
git add pyproject.toml uv.lock ci tests/ci tests/guarda/test_excecoes_do_repositorio.py .github/workflows/ci.yml provas/saidas/auditoria-local.txt
git commit -m "ci: auditoria do uv.lock com exceções justificadas e com validade"
git push
```

Run: `gh run watch --exit-status`
Expected: verde nos dois jobs. No log do job `auditoria`, o número de pacotes é o mesmo da
execução 1 do Step 7: prova que os pacotes só do Windows também são auditados no Linux.

---

### Task 5: Segredos — gitleaks fixado, regra do Asaas e a prova (item 7)

**Files:**
- Create: `.gitleaks.toml`, `ci/gitleaks.py`, `tests/ci/test_gitleaks.py`,
  `tests/guarda/test_regra_do_asaas.py`, `provas/saidas/gitleaks-local.txt`
- Create, só se houver falso positivo: `.gitleaksignore`
- Modify: `.github/workflows/ci.yml` (job `segredos`), `tests/guarda/test_workflows.py` (a
  guarda do histórico inteiro)

**Interfaces:**
- Produces (`ci.gitleaks`), só com a biblioteca padrão:

```python
VERSAO = "8.30.1"
BINARIOS = {  # plataforma -> (arquivo do release, SHA-256, nome do binário dentro do arquivo)
    "linux_x64": ("gitleaks_8.30.1_linux_x64.tar.gz", "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb", "gitleaks"),
    "windows_x64": ("gitleaks_8.30.1_windows_x64.zip", "d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e", "gitleaks.exe"),
}
REGRA_DO_ASAAS = "asaas-api-key"
CONFIGURACAO = Path(__file__).resolve().parents[1] / ".gitleaks.toml"

class HashDiferente(Exception): ...          # str(erro) == "SHA-256 diferente do versionado"
class SemBinario(Exception): ...             # plataforma sem binário, ou arquivo sem o binário na raiz

def plataforma(sistema: str, maquina: str) -> str      # ("Linux", "x86_64") -> "linux_x64"; ("Windows", "AMD64") -> "windows_x64"
def endereco(plataforma: str) -> str                   # https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/<arquivo>
def conferir_sha256(conteudo: bytes, esperado: str) -> None
def instalar(destino: Path, plataforma: str, baixar: Callable[[str], bytes]) -> Path
def comando_da_varredura(binario: Path, repositorio: Path, relatorio: Path | None = None) -> list[str]
def chaves_falsas() -> dict[str, str]                  # seis: três formas, com e sem o "$"; montadas por concatenação
def avaliar_prova(codigo: int, saida: str, relatorio: str, chaves: Mapping[str, str]) -> tuple[int, list[str]]
def sem_justificativa(texto_do_gitleaksignore: str) -> list[str]
def main(argumentos: Sequence[str] | None = None) -> int
```

- `SemBinario`, exatamente: `sem binário para {sistema} {maquina}` e
  `o arquivo não traz {nome do binário} na raiz`.
- `instalar` baixa, chama `conferir_sha256` **antes de abrir o arquivo**, e extrai só o membro
  da raiz com o nome do binário (arquivo comum; nunca `extractall`). Devolve o caminho do
  binário em `destino`.
- `comando_da_varredura`, exatamente:
  `[binario, "git", "--config", CONFIGURACAO, "--redact", "--no-banner", "--log-opts=--all", "--exit-code", "1"]`,
  mais `["--report-format", "json", "--report-path", relatorio]` quando há relatório, e o
  repositório por último. Tudo como texto.
- `chaves_falsas` devolve seis chaves, cada uma com um corpo diferente:
  - três com o `$`: `"$" + "aact_" + <"prod_", "hmlg_" ou nada> + <corpo de 24 caracteres de base64>`,
    com os nomes `producao`, `sandbox` e `formato_antigo`;
  - três sem o `$`, como o `docker compose` imprime (acréscimo A1 do dono), com os nomes
    `producao_sem_cifrao`, `sandbox_sem_cifrao` e `formato_antigo_sem_cifrao`.
- `avaliar_prova` recebe o código de saída do gitleaks, o que ele escreveu e o relatório JSON
  (lista de achados com `RuleID` e `File`; a prova grava cada chave no arquivo
  `<forma>.txt`: com o `$`, na linha `ASAAS_API_KEY=<chave>`; sem ele, no texto do aviso do
  `docker compose`, `The "<chave>" variable is not set.`). As conferências são feitas nesta ordem, e
  a primeira que falhar encerra, com uma linha só e código 1:
  - `o gitleaks não apontou nada (código {codigo})`, quando o código não é 1;
  - `relatório ilegível`;
  - `a saída ou o relatório traz uma chave em claro`, se qualquer chave aparecer em `saida` ou
    em `relatorio`;
  - `regra asaas-api-key: não detectou: {formas, em ordem alfabética, separadas por vírgula}`.

  Se todas passarem: `regra asaas-api-key: {n} de {n} chaves falsas detectadas; saída redigida`
  (código 0), com `n` igual ao número de chaves recebidas. Nenhuma linha traz a chave.
- `sem_justificativa`: no `.gitleaksignore`, toda linha de impressão digital (linha que não é
  vazia nem comentário) tem na linha de cima um comentário que começa com `# justificativa:`.
  Devolve as impressões digitais sem ela.
- `main`: `instalar <destino>`, `varrer <binario> <repositorio>` (devolve o código do gitleaks)
  e `provar-regra <binario>`. O `provar-regra` cria um repositório git numa pasta temporária
  (`tempfile.TemporaryDirectory`), grava as seis chaves, faz o commit com
  `git -c user.name=prova -c user.email=prova@example.invalid`, roda o comando da varredura com
  relatório e imprime as linhas de `avaliar_prova`.

- [ ] **Step 1: Escrever os testes do gitleaks (`tests/ci/test_gitleaks.py`)**

```python
import hashlib
import io
import json
import tarfile
import zipfile
from pathlib import Path

import pytest

from ci import gitleaks
from ci.gitleaks import (
    CONFIGURACAO, HashDiferente, SemBinario, avaliar_prova, chaves_falsas, comando_da_varredura,
    conferir_sha256, endereco, instalar, plataforma, sem_justificativa,
)


def motivo(funcao) -> str | None:
    try:
        funcao()
    except (HashDiferente, SemBinario) as erro:
        return f"{type(erro).__name__}: {erro}"
    return None


def _tar(membros: dict[str, bytes]) -> bytes:
    saida = io.BytesIO()
    with tarfile.open(fileobj=saida, mode="w:gz") as arquivo:
        for nome, conteudo in membros.items():
            info = tarfile.TarInfo(nome)
            info.size = len(conteudo)
            arquivo.addfile(info, io.BytesIO(conteudo))
    return saida.getvalue()


def _zip(membros: dict[str, bytes]) -> bytes:
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as arquivo:
        for nome, conteudo in membros.items():
            arquivo.writestr(nome, conteudo)
    return saida.getvalue()


MEMBROS = {"README.md": b"leia", "../fora.txt": b"fora", "sub/{nome}": b"outro", "{nome}": b"binario"}


def _com_o_sha256_de(monkeypatch, plataforma_: str, conteudo: bytes) -> None:
    arquivo, _, nome = gitleaks.BINARIOS[plataforma_]
    monkeypatch.setitem(gitleaks.BINARIOS, plataforma_, (arquivo, hashlib.sha256(conteudo).hexdigest(), nome))


def test_plataforma():
    assert plataforma("Linux", "x86_64") == "linux_x64"
    assert plataforma("Windows", "AMD64") == "windows_x64"
    assert motivo(lambda: plataforma("Darwin", "arm64")) == "SemBinario: sem binário para Darwin arm64"


def test_endereco_e_o_release_oficial():
    assert endereco("linux_x64") == "https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz"
    assert endereco("windows_x64") == "https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_windows_x64.zip"


def test_sha256_certo_passa():
    assert conferir_sha256(b"abc", hashlib.sha256(b"abc").hexdigest()) is None


# Alvo do mutante ci-r.
def test_arquivo_com_outro_sha256_e_recusado():
    assert motivo(lambda: conferir_sha256(b"abc", "0" * 64)) == "HashDiferente: SHA-256 diferente do versionado"


def test_instalar_nao_extrai_quando_o_sha256_nao_bate(tmp_path):
    destino = tmp_path / "destino"
    conteudo = _tar({"gitleaks": b"binario"})
    assert motivo(lambda: instalar(destino, "linux_x64", lambda _: conteudo)) == "HashDiferente: SHA-256 diferente do versionado"
    assert not destino.exists() or list(destino.iterdir()) == []


@pytest.mark.parametrize(("plataforma_", "empacotar"), [("linux_x64", _tar), ("windows_x64", _zip)], ids=["tar", "zip"])
def test_instalar_extrai_so_o_binario(tmp_path, monkeypatch, plataforma_, empacotar):
    nome = gitleaks.BINARIOS[plataforma_][2]
    conteudo = empacotar({caminho.format(nome=nome): dados for caminho, dados in MEMBROS.items()})
    _com_o_sha256_de(monkeypatch, plataforma_, conteudo)
    destino = tmp_path / "pasta" / "destino"
    pedidos = []

    binario = instalar(destino, plataforma_, lambda url: pedidos.append(url) or conteudo)

    assert pedidos == [endereco(plataforma_)]
    assert binario == destino / nome
    assert binario.read_bytes() == b"binario"
    assert [p.name for p in destino.iterdir()] == [nome]
    assert not (tmp_path / "pasta" / "fora.txt").exists()


def test_arquivo_sem_o_binario_na_raiz_e_recusado(tmp_path, monkeypatch):
    conteudo = _tar({"sub/gitleaks": b"outro", "README.md": b"leia"})
    _com_o_sha256_de(monkeypatch, "linux_x64", conteudo)
    assert motivo(lambda: instalar(tmp_path / "d", "linux_x64", lambda _: conteudo)) == "SemBinario: o arquivo não traz gitleaks na raiz"


# Alvo do mutante ci-s.
def test_comando_da_varredura():
    assert comando_da_varredura(Path("g"), Path("r")) == [
        "g", "git", "--config", str(CONFIGURACAO), "--redact", "--no-banner", "--log-opts=--all", "--exit-code", "1", "r",
    ]
    assert comando_da_varredura(Path("g"), Path("r"), Path("s.json"))[-5:] == ["--report-format", "json", "--report-path", "s.json", "r"]


def _forma_de(chave: str) -> str:
    cifrao = chave.startswith("$")
    resto = chave[1:] if cifrao else chave
    if not resto.startswith("aact_") or len(resto) < len("aact_") + 16:
        return "fora_do_formato"
    corpo = resto[len("aact_"):]
    forma = "producao" if corpo.startswith("prod_") else "sandbox" if corpo.startswith("hmlg_") else "formato_antigo"
    return forma if cifrao else forma + "_sem_cifrao"


TODAS = ["formato_antigo", "formato_antigo_sem_cifrao", "producao", "producao_sem_cifrao", "sandbox", "sandbox_sem_cifrao"]


# A chave nunca entra numa asserção: na falha, o pytest mostraria o valor dela.
def test_chaves_falsas_tem_as_tres_formas_com_e_sem_o_cifrao():
    chaves = chaves_falsas()
    formas = {nome: _forma_de(chave) for nome, chave in chaves.items()}
    diferentes = len(set(chaves.values()))
    assert formas == {nome: nome for nome in TODAS}
    assert diferentes == 6


def _relatorio(*formas: str) -> str:
    return json.dumps([{"RuleID": "asaas-api-key", "File": f"{forma}.txt", "Secret": "REDACTED"} for forma in formas])


def _avaliar(codigo: int, saida: str, relatorio: str) -> tuple[int, list[str]]:
    return avaliar_prova(codigo, saida, relatorio, chaves_falsas())


def test_prova_aprovada():
    assert _avaliar(1, "6 leaks found", _relatorio(*TODAS)) == (
        0, ["regra asaas-api-key: 6 de 6 chaves falsas detectadas; saída redigida"],
    )


PROVAS_RUINS = [
    ("codigo_zero", 0, "no leaks found", "[]", "o gitleaks não apontou nada (código 0)"),
    ("relatorio_quebrado", 1, "", "não é json", "relatório ilegível"),
    ("faltou_uma", 1, "", _relatorio(*[f for f in TODAS if f != "sandbox_sem_cifrao"]), "regra asaas-api-key: não detectou: sandbox_sem_cifrao"),
    ("outra_regra", 1, "", json.dumps([{"RuleID": "generic-api-key", "File": "producao.txt"}]), "regra asaas-api-key: não detectou: " + ", ".join(TODAS)),
]


@pytest.mark.parametrize(("codigo", "saida", "relatorio", "linha"), [c[1:] for c in PROVAS_RUINS], ids=[c[0] for c in PROVAS_RUINS])
def test_prova_reprovada(codigo, saida, relatorio, linha):
    assert _avaliar(codigo, saida, relatorio) == (1, [linha])


@pytest.mark.parametrize("onde", ["saida", "relatorio"])
def test_chave_em_claro_reprova(onde):
    chaves = chaves_falsas()
    completo = _relatorio(*TODAS)
    saida = "variable is not set: " + chaves["sandbox_sem_cifrao"] if onde == "saida" else ""
    relatorio = completo.replace("REDACTED", chaves["sandbox_sem_cifrao"], 1) if onde == "relatorio" else completo
    codigo, linhas = avaliar_prova(1, saida, relatorio, chaves)
    assert (codigo, linhas) == (1, ["a saída ou o relatório traz uma chave em claro"])


def test_gitleaksignore_exige_justificativa():
    texto = "# justificativa: exemplo de documentação, não é segredo\naaa:arquivo.md:regra:3\n\nbbb:outro.md:regra:9\n# comentário solto\nccc:x:y:1\n"
    assert sem_justificativa(texto) == ["bbb:outro.md:regra:9", "ccc:x:y:1"]
    assert sem_justificativa("") == []
```

- [ ] **Step 2: Rodar e ver falhar; implementar `ci/gitleaks.py`; rodar e ver passar**

Run: `uv run pytest tests/ci/test_gitleaks.py -q -p no:cacheprovider`
Expected: primeiro `ImportError` (o módulo `ci.gitleaks` não existe); depois, 18 passam.

- [ ] **Step 3: Escrever a guarda da regra do Asaas (`tests/guarda/test_regra_do_asaas.py`)**

```python
import re
import tomllib
from pathlib import Path

import pytest

from ci.gitleaks import REGRA_DO_ASAAS, chaves_falsas, sem_justificativa
from tests.guarda.test_texto_versionado import versionados

RAIZ = Path(__file__).resolve().parents[2]
PREFIXO = "$" + "aact_"


def _configuracao() -> dict:
    return tomllib.loads((RAIZ / ".gitleaks.toml").read_text(encoding="utf-8"))


def _regex() -> re.Pattern[str] | None:
    regras = [r for r in _configuracao().get("rules", []) if r.get("id") == REGRA_DO_ASAAS]
    return re.compile(regras[0]["regex"]) if len(regras) == 1 else None


FORMAS = ["producao", "sandbox", "formato_antigo", "producao_sem_cifrao", "sandbox_sem_cifrao", "formato_antigo_sem_cifrao"]


def _pega(forma: str) -> bool:
    """A chave é montada aqui dentro: a asserção só vê o nome da forma, nunca a chave."""
    chave = chaves_falsas()[forma]
    # Com o "$", como num arquivo de configuração; sem ele, como no aviso do docker compose.
    texto = f"ASAAS_API_KEY='{chave}'" if chave.startswith("$") else f'The "{chave}" variable is not set.'
    regex = _regex()
    achado = regex.search(texto) if regex is not None else None
    return achado is not None and achado.group(0) == chave


def _casa(texto: str) -> bool:
    regex = _regex()
    return regex is not None and regex.search(texto) is not None


def _casa_com_corpo_de(tamanho: int, cifrao: bool) -> bool:
    return _casa(("$" if cifrao else "") + "aact_" + "a" * tamanho)


def test_a_configuracao_estende_as_regras_padrao():
    assert _configuracao().get("extend") == {"useDefault": True}


def test_a_regra_existe_uma_vez():
    assert _regex() is not None, "regra asaas-api-key ausente ou repetida"


# Alvo de dois mutantes: ci-t ([sandbox] vermelho, [producao] verde) e
# ci-v ([sandbox_sem_cifrao] vermelho, [sandbox] verde).
@pytest.mark.parametrize("forma", FORMAS)
def test_regra_pega_a_chave(forma):
    assert _pega(forma), f"a regra não pegou a chave de {forma}"


@pytest.mark.parametrize("cifrao", [True, False], ids=["com_cifrao", "sem_cifrao"])
def test_o_corpo_precisa_de_16_caracteres(cifrao):
    assert not _casa_com_corpo_de(15, cifrao)
    assert _casa_com_corpo_de(16, cifrao)


@pytest.mark.parametrize(
    "texto",
    [
        PREFIXO + "...", PREFIXO + "prod_", PREFIXO + "hmlg_",
        "aact_" + "...", "aact_" + "prod_", "aact_" + "hmlg_",
        PREFIXO + "[A-Za-z0-9]",
    ],
    ids=[
        "modelo_do_readme", "so_prefixo_de_producao", "so_prefixo_de_sandbox",
        "modelo_sem_cifrao", "so_prefixo_de_producao_sem_cifrao", "so_prefixo_de_sandbox_sem_cifrao",
        "a_propria_regex",
    ],
)
def test_modelo_e_prefixo_nao_casam(texto):
    assert not _casa(texto)


def test_nenhum_arquivo_versionado_casa_com_a_regra():
    achados = [caminho for caminho in versionados(RAIZ) if _casa((RAIZ / caminho).read_bytes().decode("utf-8"))]
    assert not achados, "arquivo com texto no formato de chave do Asaas: " + ", ".join(achados)


def test_gitleaksignore_do_repositorio_tem_justificativa():
    arquivo = RAIZ / ".gitleaksignore"
    faltando = sem_justificativa(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else []
    assert not faltando, "impressão digital sem justificativa: " + ", ".join(faltando)
```

- [ ] **Step 4: Rodar e ver falhar; criar o `.gitleaks.toml`; rodar e ver passar**

Run: `uv run pytest tests/guarda/test_regra_do_asaas.py -q -p no:cacheprovider`
Expected: primeiro, falha por `FileNotFoundError` do `.gitleaks.toml`. Depois de criar o arquivo
(o conteúdo da spec: `[extend] useDefault = true` e a regra `asaas-api-key` com a regex
`\$?aact_[A-Za-z0-9_+/=-]{16,}` em texto literal do TOML, entre três aspas simples, e
`keywords = ["aact_"]`), 19 passam.

- [ ] **Step 5: Provas locais com o binário de verdade (Windows x64)**

Numa pasta temporária fora do repositório (`$PROVA`), com a evidência gravada por `write_bytes`:

| | Comando | Expected |
|---|---|---|
| 1 | `uv run python -m ci.gitleaks instalar $PROVA/gitleaks` | código 0; imprime o caminho do binário |
| 2 | um script de poucas linhas que chama `instalar` com um `baixar` que troca o último byte do arquivo baixado | `HashDiferente: SHA-256 diferente do versionado`; a pasta de destino fica vazia |
| 3 | `git clone --quiet --no-local . $PROVA/clone`, depois `uv run python -m ci.gitleaks varrer $PROVA/gitleaks/gitleaks.exe $PROVA/clone` | código 0; nenhum achado |
| 4 | `uv run python -m ci.gitleaks provar-regra $PROVA/gitleaks/gitleaks.exe` | código 0; `regra asaas-api-key: 6 de 6 chaves falsas detectadas; saída redigida` |

- Se a execução 3 apontar algo:
  - **segredo real: parar e avisar o dono** (Global Constraints);
  - falso positivo: a impressão digital entra no `.gitleaksignore`, com a linha
    `# justificativa: ...` acima, e isso é registrado (`Ruling`).
- Se o formato do relatório de verdade for diferente (`RuleID`, `File`), o teste e o código
  mudam para o formato medido, com registro.
- Se o Windows bloquear o binário, não contornar: a prova local passa para um container com a
  imagem do Python por digest, e isso é registrado.

A evidência vai para `provas/saidas/gitleaks-local.txt`. Antes do `git add`, a guarda
`test_nenhum_arquivo_versionado_casa_com_a_regra` tem de passar com o arquivo já na área de
preparação.

- [ ] **Step 6: A guarda do histórico inteiro e o job `segredos` no `ci.yml`**

Primeiro o teste, em `tests/guarda/test_workflows.py` (com `import yaml` no topo):

```python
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
```

Run: `uv run pytest tests/guarda/test_workflows.py -q -p no:cacheprovider`
Expected: o teste novo falha com `a varredura de segredos tem de estar no job segredos`; os
outros 10 passam.

Depois o job, logo depois do job `auditoria`, exatamente:

```yaml
  segredos:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          fetch-depth: 0
          persist-credentials: false

      - uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2
        with:
          version: "0.13.13"
          checksum: "f5721ccf97321af0b405ca7d615a830a332848e3dfb293bcd93e95c829ab37a9"
          python-version: "3.13"
          enable-cache: false

      - name: Instalar o gitleaks (versão fixada, SHA-256 conferido)
        run: uv run --frozen python -m ci.gitleaks instalar "$RUNNER_TEMP/gitleaks"

      - name: Varrer o histórico inteiro (saída redigida)
        run: uv run --frozen python -m ci.gitleaks varrer "$RUNNER_TEMP/gitleaks/gitleaks" .

      - name: Provar a regra do Asaas com chaves falsas montadas na hora
        run: uv run --frozen python -m ci.gitleaks provar-regra "$RUNNER_TEMP/gitleaks/gitleaks"
```

Run: `uv run pytest tests/guarda/test_workflows.py -q -p no:cacheprovider`
Expected: 11 passam.

- [ ] **Step 7: Suíte, guarda, commit, push e o CI**

Run: `uv run pytest -q -p no:cacheprovider`
Expected: tudo verde, 0 pulados.

```bash
git add .gitleaks.toml ci/gitleaks.py tests/ci/test_gitleaks.py tests/guarda/test_regra_do_asaas.py tests/guarda/test_workflows.py .github/workflows/ci.yml provas/saidas/gitleaks-local.txt
git commit -m "ci: varredura de segredos com o gitleaks fixado e a regra das chaves do Asaas"
git push
```

Run: `gh run watch --exit-status`
Expected: verde nos três jobs. No log do job `segredos`: nenhum achado no histórico, e a linha
`regra asaas-api-key: 6 de 6 chaves falsas detectadas; saída redigida`.

---

### Task 6: Conferência da cadeia e a guarda cruzada (item 1, D5)

**Files:**
- Create: `ci/conferir_cadeia.py`, `tests/ci/test_conferir_cadeia.py`,
  `tests/guarda/test_cadeia_conferida.py`, `provas/saidas/cadeia-de-suprimentos.txt`

**Interfaces:**
- Consumes: `ci.workflows.usos`, `ci.workflows.imagens`, `ci.workflows.versao_do_uv`,
  `ci.imagens.imagens_do_compose`, `ci.imagens.imagens_do_dockerfile`, `ci.gitleaks.BINARIOS`,
  `ci.gitleaks.VERSAO`.
- Produces (`ci.conferir_cadeia`), só com a biblioteca padrão para a rede:

```python
@dataclass(frozen=True)
class Item:
    tipo: str     # "action" | "imagem" | "binario"
    nome: str     # "actions/checkout" | "postgres:17.12" | "gitleaks" | "uv"
    versao: str   # a tag da action; "" na imagem; "8.30.1 linux_x64" no binário
    valor: str    # o SHA de 40, "sha256:<64>" da imagem, ou o SHA-256 do binário

@dataclass(frozen=True)
class Resposta:
    status: int
    cabecalhos: Mapping[str, str]   # nomes em minúsculas
    corpo: bytes

Obter = Callable[[str, str, Mapping[str, str]], Resposta]   # (método, endereço, cabeçalhos)

def linha(item: Item) -> str
def itens_fixados(raiz: Path) -> tuple[Item, ...]            # sem repetição, na ordem: actions, imagens, binários
def conferir(item: Item, obter: Obter) -> tuple[bool, str]   # (certo, detalhe)
def relatorio(itens: Sequence[Item], obter: Obter, hoje: date) -> tuple[int, list[str]]
def main(argumentos: Sequence[str] | None = None) -> int     # --saida ARQUIVO grava com LF
```

- `linha`, exatamente:
  - `action actions/checkout v7.0.1 <sha>`;
  - `imagem postgres:17.12@sha256:<digest>` (a referência como está escrita no arquivo);
  - `binario gitleaks 8.30.1 linux_x64 <sha256>` e
    `binario uv 0.13.13 x86_64-unknown-linux-gnu <sha256>`.
- `conferir`, por tipo:
  - **action:** `GET https://api.github.com/repos/{repo}/git/ref/tags/{tag}`. Enquanto o objeto
    for `tag`, `GET .../git/tags/{sha}` (no máximo 5 vezes). O commit final tem de ser o valor.
    Depois `GET https://api.github.com/repos/{repo}`: `fork` tem de ser `false` e `full_name`,
    o repositório (sem diferenciar maiúsculas). Detalhes: `tag leve; não é fork` ou
    `tag anotada; não é fork`. Falhas: `tag não encontrada`,
    `a tag {tag} aponta para {sha}`, `o repositório é um fork`,
    `o repositório responde por outro nome: {full_name}`;
  - **imagem:** o registro e o repositório saem do nome (`postgres` e `python` são
    `docker.io/library/...`; `ghcr.io/astral-sh/uv` é do `ghcr.io`). Pede o token anônimo,
    depois `HEAD /v2/{repo}/manifests/{digest}`: 200 é certo. Depois
    `HEAD /v2/{repo}/manifests/{tag}`: o detalhe diz `a tag aponta para ele` ou
    `a tag andou: há imagem mais nova`. Falha: `o digest não existe em {registro}/{repo}`;
  - **binário:** o gitleaks contra `gitleaks_8.30.1_checksums.txt` do release oficial; o uv
    contra o campo `digest` do arquivo `uv-x86_64-unknown-linux-gnu.tar.gz` em
    `GET https://api.github.com/repos/astral-sh/uv/releases/tags/{versão}`. Detalhes:
    `checksums do release oficial` e `digest do release oficial`. Falha:
    `o SHA-256 oficial é outro`.
  - resposta que não seja 200 onde se espera 200, ou corpo ilegível: falha com
    `resposta inesperada ({status})`. Nunca conta como certo.
  - outros detalhes de falha: `tag fora do formato`, `repositório fora do formato`,
    `imagem fora do formato`, `registro desconhecido` (nenhum deles vira pedido à rede),
    `item desconhecido` e `sem resposta` (erro de rede). Tag de imagem que não responde 200 é
    informação: `a tag não foi lida ({status})`.
- `relatorio`: a primeira linha é
  `Conferência da cadeia de suprimentos do CI em {AAAA-MM-DD} (America/Sao_Paulo)`; depois uma
  linha por item, `{linha(item)} OK ({detalhe})` ou `{linha(item)} FALHOU ({detalhe})`. Código 1
  se algum falhar.

- [ ] **Step 1: Escrever os testes (`tests/ci/test_conferir_cadeia.py`)**

As respostas vêm de um dicionário `{(método, endereço): Resposta}`; endereço que não está nele
devolve 404. Casos, cada um com a asserção sobre `conferir(item, obter)`:

| Teste | Respostas montadas | Esperado |
|---|---|---|
| `test_tag_leve` | `ref/tags/v7.0.1` com `{"object": {"type": "commit", "sha": S}}`; o repositório com `fork: false` | `(True, "tag leve; não é fork")` |
| `test_tag_anotada_e_seguida_ate_o_commit` | `ref` com `type: tag`, sha `T`; `git/tags/T` com `type: tag`, sha `U`; `git/tags/U` com `type: commit`, sha `S` | `(True, "tag anotada; não é fork")` |
| `test_sha_que_nao_e_o_da_tag` | a tag aponta para `"c" * 40`; o item traz `S` | `(False, "a tag v7.0.1 aponta para cccc...")` (o SHA inteiro) |
| `test_tag_que_nao_existe` | nenhuma | `(False, "tag não encontrada")` |
| `test_repositorio_que_e_fork` | tag certa; `fork: true` | `(False, "o repositório é um fork")` |
| `test_repositorio_com_outro_nome` | tag certa; `full_name: "outro/checkout"` | `(False, "o repositório responde por outro nome: outro/checkout")` |
| `test_cadeia_de_tags_sem_fim` | toda tag aponta para outra tag | `(False, "resposta inesperada (200)")` |
| `test_imagem_com_a_tag_no_lugar` | token; `HEAD` do digest 200; `HEAD` da tag com `docker-content-digest` igual | `(True, "existe em docker.io/library/postgres; a tag aponta para ele")` |
| `test_imagem_com_a_tag_andada` | idem, com outro digest na tag | `(True, "existe em docker.io/library/postgres; a tag andou: há imagem mais nova")` |
| `test_digest_que_nao_existe` | token; `HEAD` do digest 404 | `(False, "o digest não existe em docker.io/library/postgres")` |
| `test_imagem_do_ghcr` | token do `ghcr.io`; `HEAD` 200 | `(True, "existe em ghcr.io/astral-sh/uv; ...")` |
| `test_gitleaks_contra_os_checksums` | o texto dos checksums com as duas linhas | `(True, "checksums do release oficial")` |
| `test_gitleaks_com_outro_sha256` | os checksums com outro valor | `(False, "o SHA-256 oficial é outro")` |
| `test_uv_contra_o_release` | o release com o arquivo e `digest: "sha256:<valor>"` | `(True, "digest do release oficial")` |
| `test_api_fora_do_ar` | 500 no primeiro pedido | `(False, "resposta inesperada (500)")` |

E mais três:

```python
def test_linhas():
    assert linha(Item("action", "actions/checkout", "v7.0.1", S)) == f"action actions/checkout v7.0.1 {S}"
    assert linha(Item("imagem", "postgres:17.12", "", f"sha256:{D}")) == f"imagem postgres:17.12@sha256:{D}"
    assert linha(Item("binario", "gitleaks", "8.30.1 linux_x64", D)) == f"binario gitleaks 8.30.1 linux_x64 {D}"


def test_relatorio_com_um_item_errado_da_codigo_1():
    itens = [Item("action", "actions/checkout", "v7.0.1", S), Item("action", "astral-sh/setup-uv", "v10.4.2", S)]
    codigo, linhas = relatorio(itens, obter_com_so_o_checkout_certo, date(2026, 12, 9))
    assert codigo == 1
    assert linhas == [
        "Conferência da cadeia de suprimentos do CI em 2026-12-09 (America/Sao_Paulo)",
        f"action actions/checkout v7.0.1 {S} OK (tag leve; não é fork)",
        f"action astral-sh/setup-uv v10.4.2 {S} FALHOU (tag não encontrada)",
    ]


def test_itens_fixados_de_uma_pasta_montada(tmp_path):
    # um ci.yml com o checkout em dois jobs, um compose e um Dockerfile, montados em tmp_path:
    # o checkout aparece uma vez; a ordem é actions, imagens, binários.
    ...
    assert [(i.tipo, i.nome, i.versao) for i in itens_fixados(tmp_path)] == [
        ("action", "actions/checkout", "v7.0.1"),
        ("action", "astral-sh/setup-uv", "v10.4.2"),
        ("imagem", "postgres:17.12", ""),
        ("imagem", "python:3.13.18-slim", ""),
        ("imagem", "ghcr.io/astral-sh/uv:0.13.13", ""),
        ("binario", "gitleaks", "8.30.1 linux_x64"),
        ("binario", "gitleaks", "8.30.1 windows_x64"),
        ("binario", "uv", "0.13.13 x86_64-unknown-linux-gnu"),
    ]
```

- [ ] **Step 2: Rodar e ver falhar; implementar `ci/conferir_cadeia.py`; rodar e ver passar**

Run: `uv run pytest tests/ci/test_conferir_cadeia.py -q -p no:cacheprovider`
Expected: primeiro `ModuleNotFoundError`; depois, 32 passam: os 18 do quadro e mais 14, escritos na
execução (item fora do formato, que nem vira pedido; registro desconhecido; rede sem resposta;
tag de imagem que não foi lida; objeto que não é commit; arquivo fora dos checksums; imagem sem
digest lida do repositório).

- [ ] **Step 3: Escrever a guarda cruzada (`tests/guarda/test_cadeia_conferida.py`)**

```python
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
```

Run: `uv run pytest tests/guarda/test_cadeia_conferida.py -q -p no:cacheprovider`
Expected: o primeiro passa; o segundo falha com `sem conferência:` e os oito itens.

- [ ] **Step 4: Rodar a conferência de verdade e gravar a evidência**

Run: `uv run python -m ci.conferir_cadeia --saida provas/saidas/cadeia-de-suprimentos.txt`
Expected: código 0; oito linhas `OK`. Os pedidos ao GitHub vão sem token (limite de 60 por
hora; são menos de 10).

- Se um item der `FALHOU`: parar e achar a causa. Um valor fixado que não bate com a fonte
  oficial não é corrigido copiando o valor novo sem entender por que mudou.
- Se uma imagem der `a tag andou`: é informação. O digest fixado continua valendo; subir para o
  novo é outra mudança, com outra conferência.

Run: `uv run pytest tests/guarda -q -p no:cacheprovider`
Expected: tudo verde.

- [ ] **Step 5: Suíte e commit**

```bash
git add ci/conferir_cadeia.py tests/ci/test_conferir_cadeia.py tests/guarda/test_cadeia_conferida.py provas/saidas/cadeia-de-suprimentos.txt
git commit -m "ci: conferência de SHAs, digests e SHA-256 nas fontes oficiais, com a evidência"
```

---

### Task 7: Dependabot e README (item 8)

**Files:**
- Create: `.github/dependabot.yml`, `tests/guarda/test_dependabot.py`
- Modify: `README.md` (seção nova "Segurança do CI e das dependências")

- [ ] **Step 1: Escrever o teste (`tests/guarda/test_dependabot.py`)**

```python
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[2]
SEMANAL = {"interval": "weekly"}
ESPERADO = {
    ("github-actions", "/"): (None, {"github-actions": {"patterns": ["*"]}}),
    ("uv", "/"): (None, {"uv": {"patterns": ["*"]}}),
    ("docker", "/provas/mutmut"): (
        [{"dependency-name": "python", "update-types": ["version-update:semver-major", "version-update:semver-minor"]}],
        {"docker": {"patterns": ["*"]}},
    ),
    ("docker-compose", "/"): (
        [{"dependency-name": "postgres", "update-types": ["version-update:semver-major"]}],
        {"docker-compose": {"patterns": ["*"]}},
    ),
}


def test_dependabot_semanal_e_agrupado():
    dados = yaml.safe_load((RAIZ / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    assert dados["version"] == 2
    entradas = {(e["package-ecosystem"], e["directory"]): e for e in dados["updates"]}
    assert len(entradas) == len(dados["updates"]) == 4
    assert sorted(entradas) == sorted(ESPERADO)
    for chave, (ignore, grupos) in ESPERADO.items():
        entrada = entradas[chave]
        assert entrada["schedule"] == SEMANAL, chave
        assert entrada["groups"] == grupos, chave
        assert entrada.get("ignore") == ignore, chave
        assert set(entrada) <= {"package-ecosystem", "directory", "schedule", "groups", "ignore"}, chave
```

- [ ] **Step 2: Rodar e ver falhar; criar o `.github/dependabot.yml`; rodar e ver passar**

Run: `uv run pytest tests/guarda/test_dependabot.py -q -p no:cacheprovider`
Expected: primeiro `FileNotFoundError`; depois, passa. O arquivo começa com um comentário:
"PR do Dependabot nunca é incorporado automaticamente: passa por revisão humana, e a
conferência da cadeia é rodada de novo. O diff de provas/saidas/cadeia-de-suprimentos.txt é
revisado em todo PR."

- [ ] **Step 3: A seção do README**

"## Segurança do CI e das dependências", com:
- o que está fixado e onde (tabela: o quê, arquivo, quem atualiza, como conferir);
- como atualizar o que o Dependabot não atualiza: a imagem do Postgres no workflow, a versão e
  o `checksum` do uv, a versão e os SHA-256 do gitleaks;
- depois de qualquer atualização: `uv run python -m ci.conferir_cadeia --saida provas/saidas/cadeia-de-suprimentos.txt`.
  Sem isso, a guarda fica vermelha, inclusive no PR do Dependabot;
- as exceções da auditoria: o formato, a validade de até 90 dias, e o que reprova;
- o que fazer quando o gitleaks aponta algo: não colar o segredo em lugar nenhum, trocar a
  chave, e só então tratar o histórico, com aprovação do dono;
- **a evidência da conferência é autodeclarada** (acréscimo A2 do dono): a guarda vê a linha
  `OK`, e não prova que a ferramenta a escreveu. O diff de
  `provas/saidas/cadeia-de-suprimentos.txt` é revisado em todo PR, inclusive nos do Dependabot;
- **PR do Dependabot nunca é incorporado automaticamente.**

- [ ] **Step 4: Suíte, guarda e commit**

```bash
git add .github/dependabot.yml tests/guarda/test_dependabot.py README.md
git commit -m "ci: Dependabot semanal e agrupado, e a seção de segurança do CI no README"
```

---

### Task 8: P1 — os vinte e dois mutantes do CI

**Files:**
- Create: `provas/mutantes/ci-a-action-por-tag.patch` até `ci-v-regra-do-asaas-exige-cifrao.patch`
- Modify: `provas/rodar_provas.py` (vinte e duas entradas em `MUTANTES`, e as constantes dos alvos)
- Regenerado pela execução: `provas/saidas/ci-*-vermelho.txt`, `ci-*-verde.txt`, `resumo.txt`

**Interfaces:**
- Consumes: os testes das Tasks 1 a 6 (o de `ci-u` entra na Task 5). `W` abaixo é
  `tests/guarda/test_workflows.py::test_workflows_do_repositorio`.

| Mutante | Mudança | Vermelho | Sintoma (o texto exato é fixado ao ver o vermelho) | Continua verde |
|---|---|---|---|---|
| `ci-a-action-por-tag` | no job `testes`, o checkout vira `actions/checkout@v7` | `W[uses_por_sha]` | `ci.yml: uses fora do padrão` | `W[permissions]` |
| `ci-b-sem-permissions` | sai o bloco `permissions` do topo | `W[permissions]` | `ci.yml: permissions ausente no topo` | `W[uses_por_sha]` |
| `ci-c-pull-request-target` | entra `pull_request_target:` no `on:` | `W[gatilhos]` | `ci.yml: gatilho não permitido: pull_request_target` | `W[permissions]` |
| `ci-d-github-event-no-run` | entra um passo com `run: echo "${{ github.event.pull_request.title }}"` | `W[run_sem_expressao]` | `ci.yml: expressão ${{ }} dentro de run` | `W[gatilhos]` |
| `ci-e-job-com-escrita` | o job `testes` ganha `permissions: contents: write` | `W[permissions]` | `job testes com permissão de escrita (contents: write)` | `W[uses_por_sha]` |
| `ci-f-checkout-com-credencial` | sai o `with` do checkout do job `testes` | `W[checkout_sem_credencial]` | `checkout sem persist-credentials: false (job testes, passo 1)` | `W[uses_por_sha]` |
| `ci-g-uv-sem-versao` | sai o `version` do `setup-uv` do job `testes` | `W[uv_fixado]` | `setup-uv sem versão exata do uv (job testes, passo 2)` | `W[uses_por_sha]` |
| `ci-h-postgres-do-ci-sem-digest` | a imagem do `services` fica `postgres:17.12` | `W[imagens_por_digest]` | `ci.yml: imagem sem tag e digest: postgres:17.12` | `W[uses_por_sha]` |
| `ci-i-compose-sem-digest` | a imagem do compose fica `postgres:17.12` | `test_imagens_fixadas.py::test_compose_so_tem_imagem_por_digest` | `docker-compose.yml: imagem sem tag e digest: postgres:17.12` | `::test_dockerfile_so_tem_imagem_por_digest` |
| `ci-j-dockerfile-sem-digest` | o `FROM` fica `python:3.13.18-slim` | `::test_dockerfile_so_tem_imagem_por_digest` | `imagem sem tag e digest: python:3.13.18-slim` | `::test_compose_so_tem_imagem_por_digest` |
| `ci-k-uv-do-dockerfile-sem-digest` | o `COPY --from=` fica `ghcr.io/astral-sh/uv:0.13.13` | `::test_dockerfile_so_tem_imagem_por_digest` | `imagem sem tag e digest: ghcr.io/astral-sh/uv:0.13.13` | `::test_uv_do_ci_e_do_dockerfile_sao_a_mesma_versao` |
| `ci-l-sha-nao-conferido` | no job `testes`, o último caractere do SHA do checkout muda | `test_cadeia_conferida.py::test_tudo_o_que_esta_fixado_esta_na_conferencia` | `sem conferência: action actions/checkout v7.0.1` | `W[uses_por_sha]` |
| `ci-m-action-fora-da-lista` | entra um passo `uses: outro-dono/outra-action@<40 hexadecimais> # v1.0.0` | `W[actions_permitidas]` | `ci.yml: action fora da lista permitida: outro-dono/outra-action` | `W[uses_por_sha]` |
| `ci-n-yaml-load` | em `ci/workflows.py`, `yaml.safe_load(texto)` vira `yaml.load(texto, Loader=yaml.SafeLoader)` | `tests/guarda/test_yaml_seguro.py::test_nenhum_carregamento_inseguro_de_yaml` | `ci/workflows.py: linha` e `yaml.load` | `W[uses_por_sha]` |
| `ci-o-excecao-vencida-aceita` | em `ci/excecoes.py`, `hoje > validade` vira `hoje < validade` | `tests/ci/test_excecoes.py::test_excecao_vencida_reprova` | a lista esperada contra `[]` | `::test_excecao_boa_e_lida` |
| `ci-p-excecao-sem-justificativa` | `justificativa` sai dos campos obrigatórios e passa a valer vazia | `::test_excecao_sem_justificativa_e_recusada` | `None == 'exceção 1: campo faltando: justificativa'` | `::test_excecao_vencida_reprova` |
| `ci-q-achado-ignorado` | em `ci/auditar.py`, as vulnerabilidades sem exceção deixam de entrar no resultado | `tests/ci/test_auditar.py::test_vulnerabilidade_sem_excecao_reprova` | `(0, ['auditoria aprovada` | `::test_lock_limpo_aprova` |
| `ci-r-gitleaks-sem-sha256` | `conferir_sha256` devolve sem comparar | `tests/ci/test_gitleaks.py::test_arquivo_com_outro_sha256_e_recusado` | `None == 'HashDiferente: SHA-256 diferente do versionado'` | `::test_sha256_certo_passa` |
| `ci-s-varredura-sem-redact` | o comando perde o `--redact` | `::test_comando_da_varredura` | a lista sem `'--redact'` | `::test_endereco_e_o_release_oficial` |
| `ci-t-regra-do-asaas-so-producao` | no `.gitleaks.toml`, a regex vira `\$?aact_prod_[A-Za-z0-9_+/=-]{16,}` | `tests/guarda/test_regra_do_asaas.py::test_regra_pega_a_chave[sandbox]` | `a regra não pegou a chave de sandbox` | `::test_regra_pega_a_chave[producao]` |
| `ci-u-historico-raso` | sai o `fetch-depth: 0` do checkout do job `segredos` | `tests/guarda/test_workflows.py::test_o_job_que_varre_segredos_baixa_o_historico_inteiro` | `checkout do job segredos sem fetch-depth: 0` | `W[checkout_sem_credencial]` |
| `ci-v-regra-do-asaas-exige-cifrao` | no `.gitleaks.toml`, a regex volta a `\$aact_[A-Za-z0-9_+/=-]{16,}`, com o `$` obrigatório | `tests/guarda/test_regra_do_asaas.py::test_regra_pega_a_chave[sandbox_sem_cifrao]` | `a regra não pegou a chave de sandbox_sem_cifrao` | `::test_regra_pega_a_chave[sandbox]` |

- O mutante `ci-n` usa `Loader=yaml.SafeLoader` de propósito: o comportamento não muda, e por
  isso `W[uses_por_sha]` continua verde. O que fica vermelho é só a guarda do YAML seguro.
- Nenhum vermelho pode trazer uma chave na saída (Global Constraints). O alvo de `ci-t` falha
  com a frase do `assert`, e o pytest mostra `_pega('sandbox')`: o argumento é o nome da forma,
  não a chave. Conferir no arquivo de saída antes do commit; a guarda
  `test_nenhum_arquivo_versionado_casa_com_a_regra` confere de novo.

- [ ] **Step 1: Para cada mutante, na ordem da tabela**

Aplicar a mudança à mão, rodar o alvo e ver o vermelho por asserção; anotar o texto exato;
rodar o "continua verde"; gerar o patch com `git diff`; desfazer com `git checkout`.

- [ ] **Step 2: As vinte e duas entradas em `provas/rodar_provas.py`**

Cada uma com `bug`, `vermelhos`, `sintomas` (o texto anotado) e `verdes_com_mutante`.

Run: `uv run pytest tests/unit/test_rodar_provas.py -q -p no:cacheprovider`
Expected: passa.

- [ ] **Step 3: Commit dos patches e a P1 inteira**

```bash
git add provas/mutantes provas/rodar_provas.py
git commit -m "test: os vinte e dois mutantes do CI na P1"
```

Run: `uv run python provas/rodar_provas.py`
Expected: código 0, 55/55 OK. Em cada saída, N = M em
`falhas de asserção com o sintoma esperado [...]: N (de M falhas)`. Os 33 de antes não mudam de
alvo nem de sintoma; nenhum patch antigo toca arquivo deste PR.

- [ ] **Step 4: Commit das saídas**

Run: `uv run pytest tests/guarda -q -p no:cacheprovider`
Expected: verde, com as saídas novas na área de preparação.

```bash
git add provas/saidas
git commit -m "test: P1 com os vinte e dois mutantes do CI (55 no total)"
```

---

### Task 9: Revisão final, verificação do zero e o PR

**Files:**
- Regenerados: `provas/saidas/*` (P1, mutmut, conferência)

- [ ] **Step 1: Revisão final por um revisor novo**

Com o pacote de revisão do branch (`review-package`), a spec, o plano, o Review Focus e as
decisões registradas. O revisor não recebe o histórico da sessão.

- [ ] **Step 2: Tratar os achados numa passada só**

Achado crítico ou importante: um teste que o reproduz, vermelho, depois verde, e a suíte
inteira. Achado menor: vai ao relatório.

**Feito na execução (revisão final, 2026-12-09).** O revisor novo achou 0 críticos, 5
importantes e 21 menores. A passada de correção, cada uma com o teste vermelho antes:

- `uses_por_sha` confere, um por um, que cada `uses` lido do YAML é o de uma linha `uses:` (um
  `uses` escondido mais uma linha-isca davam a mesma contagem);
- nona regra, `sem_desligamento` (nenhum `if` nem `continue-on-error` em job ou passo), e a
  guarda `test_os_jobs_rodam_os_comandos_combinados`, que fixa os comandos dos três jobs;
- a auditoria reprova relatório vazio ou sem algum dos pacotes pedidos;
- as chaves falsas trazem no corpo um caractere de cada tipo da classe da regra;
- `varrer` imprime, por achado, regra, arquivo, linha, commit e impressão digital, e nunca o
  segredo, o trecho, o autor ou a mensagem;
- README: o nome do arquivo do gitleaks sai de `VERSAO`; a imagem do uv no Dependabot fica como
  não confirmada.

A P1 ganha cinco mutantes (`ci-w`, `ci-x`, `ci-y`, `ci-z`, `ci-aa`) e fica com **60**. Onde a
tabela abaixo diz 55/55, vale 60/60.

- [ ] **Step 3: Verificação do zero**

Nesta ordem, com o `--env-file` vazio:

| Comando | Expected |
|---|---|
| `docker compose --env-file <vazio> down -v` e `up -d --wait` | `Healthy`, com a imagem por digest |
| `uv sync --frozen` | sem mudança no lock |
| `uv run pytest -q -p no:cacheprovider` | tudo verde, 0 pulados, 1 fora da seleção (o de sandbox) |
| `uv run python provas/rodar_provas.py` | código 0, 55/55 |
| `powershell -NoProfile -File provas/mutmut/rodar.ps1` (nunca junto com a P1) | 1005 mutantes, 999 mortos, 6 sobreviventes, os mesmos seis equivalentes |
| `uv run --frozen --group auditoria python -m ci.auditar` | código 0 |
| `uv run python -m ci.conferir_cadeia --saida provas/saidas/cadeia-de-suprimentos.txt` | código 0, oito `OK` |
| `uv run pytest tests/guarda -q -p no:cacheprovider` | verde |

- [ ] **Step 4: Commit das saídas, push e CI**

Run: `git push`, depois `gh run watch --exit-status`
Expected: verde nos três jobs, nas execuções de push e de pull request (depois de aberto o PR).

- [ ] **Step 5: Abrir o PR para `main`, com o relatório de 1 a 7**

Com os VÃOS da spec, as decisões registradas, o valor de `allow_auto_merge` lido pela API e a
lista de conferência antes do merge (skill `engineering:deploy-checklist`, adaptada):
- **antes do merge:** CI verde nos três jobs; revisão feita; evidências versionadas;
- **na primeira semana:** o primeiro PR do Dependabot (o que ele mudou e o que ficou vermelho) e
  a primeira execução agendada;
- **como desfazer:** reverter o PR. Nenhuma migração, nenhum dado.

**Sem merge.**
