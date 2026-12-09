import hashlib
import io
import json
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

from ci import gitleaks
from ci.gitleaks import (
    avaliar_varredura,
    CONFIGURACAO, SO_NO_MERGE, HashDiferente, SemBinario, avaliar_prova, chaves_falsas, comando_da_varredura,
    conferir_sha256, endereco, instalar, montar_repositorio_da_prova, plataforma, sem_justificativa,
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


# Alvo dos mutantes ci-s e ci-ad. Sem o --diff-merges=first-parent, o git log não mostra o que
# muda dentro de um commit de merge, e o gitleaks não vê o que entrou só ali.
def test_comando_da_varredura():
    assert comando_da_varredura(Path("g"), Path("r")) == [
        "g", "git", "--config", str(CONFIGURACAO), "--redact", "--no-banner",
        "--log-opts=--all --diff-merges=first-parent", "--exit-code", "1", "r",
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


def _git_da_prova(repositorio: Path, *argumentos: str) -> list[str]:
    saida = subprocess.run(["git", *argumentos], cwd=repositorio, check=True, capture_output=True, text=True).stdout
    return [linha for linha in saida.split("\n") if linha]


# A prova da regra com o binário de verdade (provar-regra, no CI) só pega a chave SO_NO_MERGE se a
# varredura enxergar o commit de merge. Aqui se confere que ela entra só por ele. Só nomes de
# arquivo entram nas asserções.
def test_na_prova_uma_chave_so_entra_pelo_commit_de_merge(tmp_path):
    montar_repositorio_da_prova(tmp_path, chaves_falsas())
    arquivos = {f"{nome}.txt" for nome in TODAS}
    pais = _git_da_prova(tmp_path, "rev-list", "--parents", "-n", "1", "HEAD")[0].split()[1:]
    na_ponta = set(_git_da_prova(tmp_path, "ls-tree", "--name-only", "HEAD")) & arquivos
    fora_dos_merges = set(_git_da_prova(tmp_path, "log", "--all", "--no-merges", "--name-only", "--format=")) & arquivos
    assert SO_NO_MERGE in TODAS
    assert len(pais) == 2
    assert na_ponta == arquivos
    assert fora_dos_merges == arquivos - {f"{SO_NO_MERGE}.txt"}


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


# Alvo do mutante ci-ac. O docker compose imprime a chave sem o "$"; a conferência é pelo que vem
# depois do "aact_", então a chave também não pode aparecer sem o prefixo.
IMPRESSAS = {
    "sem_cifrao": lambda chave: chave.removeprefix("$"),
    "sem_prefixo": lambda chave: chave.partition("aact_")[2],
}


@pytest.mark.parametrize("como", sorted(IMPRESSAS))
@pytest.mark.parametrize("onde", ["saida", "relatorio"])
@pytest.mark.parametrize("forma", ["formato_antigo", "producao", "sandbox"])
def test_chave_com_cifrao_impressa_sem_ele_reprova(forma, onde, como):
    chaves = chaves_falsas()
    impressa = IMPRESSAS[como](chaves[forma])
    completo = _relatorio(*TODAS)
    saida = "variable is not set: " + impressa if onde == "saida" else ""
    relatorio = completo.replace("REDACTED", impressa, 1) if onde == "relatorio" else completo
    codigo, linhas = avaliar_prova(1, saida, relatorio, chaves)
    assert (codigo, linhas) == (1, ["a saída ou o relatório traz uma chave em claro"])


def test_gitleaksignore_exige_justificativa():
    texto = "# justificativa: exemplo de documentação, não é segredo\naaa:arquivo.md:regra:3\n\nbbb:outro.md:regra:9\n# comentário solto\nccc:x:y:1\n"
    assert sem_justificativa(texto) == ["bbb:outro.md:regra:9", "ccc:x:y:1"]
    assert sem_justificativa("") == []


# Revisão final: quando a varredura acha algo, o log diz onde e dá a impressão digital (que é o
# que entra no .gitleaksignore), e nunca o segredo, o trecho, a linha, o autor ou a mensagem.
ACHADO = {
    "RuleID": "generic-api-key", "File": "config.txt", "StartLine": 3,
    "Commit": "7b64ebca415e58cb9c6add184fedd2d711e1e9b0",
    "Fingerprint": "7b64ebca415e58cb9c6add184fedd2d711e1e9b0:config.txt:generic-api-key:3",
    "Secret": "SEGREDO-X", "Match": "TRECHO-X", "Line": "LINHA-X",
    "Author": "AUTOR-X", "Email": "EMAIL-X", "Message": "MENSAGEM-X",
}
# Revisão. A impressão digital com o commit não serve para o merge de teste do pull request, cujo
# SHA muda a cada push: a linha traz também a forma sem o commit.
LINHA_DO_ACHADO = (
    "achado: regra generic-api-key em config.txt:3 (commit 7b64ebca415e); "
    "impressão digital: 7b64ebca415e58cb9c6add184fedd2d711e1e9b0:config.txt:generic-api-key:3; "
    "sem o commit: config.txt:generic-api-key:3"
)
# A saída do gitleaks 8.30.1 (no stderr, com as cores), medida.
INF = "\x1b[90m6:55PM\x1b[0m \x1b[32mINF\x1b[0m \x1b[1m{}\x1b[0m\n"
ERR = "\x1b[90m6:55PM\x1b[0m \x1b[31mERR\x1b[0m \x1b[1m{}\x1b[0m\n"
LOG_BOM = INF.format("110 commits scanned.") + INF.format("scanned ~2 bytes (2 bytes) in 240ms") + INF.format("no leaks found")
# Quando o git log recusa a opção (um git sem --diff-merges, ou um espaço duplo no --log-opts), o
# gitleaks registra o erro, varre 0 commits, sai com 0 e grava "[]".
LOG_DO_GIT_QUE_RECUSOU = (
    ERR.format("[git] fatal: invalid value for '--diff-merges': 'inexistente'")
    + "\x1b[90m6:55PM\x1b[0m \x1b[31mERR\x1b[0m \x1b[36merror=\x1b[0m\x1b[31m\x1b[1m\"stderr is not empty\"\x1b[0m\x1b[0m\n"
    + INF.format("0 commits scanned.") + INF.format("scanned ~0 bytes (0) in 362ms") + INF.format("no leaks found")
)
ERRO_NO_LOG = "varredura reprovada: o gitleaks registrou erro (ERR) ao ler o histórico"
NENHUM_COMMIT = "varredura reprovada: nenhum commit varrido"


def test_varredura_sem_achado():
    assert avaliar_varredura(0, "[]", LOG_BOM) == (0, ["varredura: nenhum achado"])


def test_achado_sai_com_o_lugar_e_a_impressao_digital():
    assert avaliar_varredura(1, json.dumps([ACHADO]), LOG_BOM) == (1, [LINHA_DO_ACHADO, "varredura reprovada: 1 achado(s)"])


def test_achado_nao_mostra_segredo_trecho_autor_nem_mensagem():
    _, linhas = avaliar_varredura(1, json.dumps([ACHADO]), LOG_BOM)
    vistos = [valor for valor in ("SEGREDO-X", "TRECHO-X", "LINHA-X", "AUTOR-X", "EMAIL-X", "MENSAGEM-X") if valor in "\n".join(linhas)]
    assert vistos == []


def test_nome_de_arquivo_com_caractere_de_controle_sai_escapado():
    achado = dict(ACHADO, File="a\x1b[31m.txt", Fingerprint="x:a\x1b[31m.txt:r:1")
    _, linhas = avaliar_varredura(1, json.dumps([achado]), LOG_BOM)
    assert "\x1b" not in linhas[0] and "a\\u001b[31m.txt" in linhas[0]


VARREDURAS_RUINS = [
    ("codigo_estranho", 126, "[]", ["varredura reprovada: o gitleaks saiu com 126"]),
    ("sem_relatorio", 0, None, ["varredura reprovada: o gitleaks não gravou o relatório"]),
    ("relatorio_ilegivel", 1, "não é json", ["varredura reprovada: relatório ilegível"]),
    ("lista_de_texto", 1, '["x"]', ["varredura reprovada: relatório ilegível"]),
    ("achado_com_codigo_zero", 0, json.dumps([ACHADO]), [LINHA_DO_ACHADO, "varredura reprovada: 1 achado(s)"]),
    ("codigo_um_sem_achado", 1, "[]", ["varredura reprovada: o gitleaks saiu com 1 sem achado no relatório"]),
]


@pytest.mark.parametrize(("codigo", "relatorio", "linhas"), [c[1:] for c in VARREDURAS_RUINS], ids=[c[0] for c in VARREDURAS_RUINS])
def test_varredura_reprovada(codigo, relatorio, linhas):
    assert avaliar_varredura(codigo, relatorio, LOG_BOM) == (1, linhas)


# Revisão. Código 0 e relatório "[]" não bastam: a saída do gitleaks tem de mostrar commits
# varridos e nenhum erro.
LOGS_RUINS = [
    ("git_recusou_a_opcao", LOG_DO_GIT_QUE_RECUSOU, ERRO_NO_LOG),
    ("erro_com_commits_varridos", LOG_BOM + ERR.format("[git] fatal: bad object"), ERRO_NO_LOG),
    ("nenhum_commit_varrido", INF.format("0 commits scanned.") + INF.format("no leaks found"), NENHUM_COMMIT),
    ("sem_a_contagem", INF.format("no leaks found"), NENHUM_COMMIT),
    ("saida_vazia", "", NENHUM_COMMIT),
]


@pytest.mark.parametrize(("log", "linha"), [c[1:] for c in LOGS_RUINS], ids=[c[0] for c in LOGS_RUINS])
def test_saida_do_gitleaks_sem_commit_varrido_ou_com_erro_reprova(log, linha):
    assert avaliar_varredura(0, "[]", log) == (1, [linha])


def test_achado_sai_mesmo_com_erro_na_saida():
    assert avaliar_varredura(1, json.dumps([ACHADO]), LOG_DO_GIT_QUE_RECUSOU) == (
        1, [LINHA_DO_ACHADO, "varredura reprovada: 1 achado(s)"],
    )


def _gitleaks_falso(monkeypatch, codigo: int, log: str) -> None:
    def rodar(comando, **_):
        Path(comando[comando.index("--report-path") + 1]).write_bytes(b"[]\n")
        return subprocess.CompletedProcess(comando, codigo, "", log)

    monkeypatch.setattr(gitleaks.subprocess, "run", rodar)


# Revisão. Alvo do mutante ci-ae: o varrer volta a aprovar quando o git recusa a opção.
def test_varrer_reprova_quando_o_git_recusa_a_opcao(monkeypatch, capsys):
    _gitleaks_falso(monkeypatch, 0, LOG_DO_GIT_QUE_RECUSOU)
    codigo = gitleaks.main(["varrer", "g", "r"])
    ultima = capsys.readouterr().out.rstrip("\n").rsplit("\n", 1)[-1]
    assert (codigo, ultima) == (1, ERRO_NO_LOG)


def test_varrer_mostra_a_saida_do_gitleaks_e_aprova(monkeypatch, capsys):
    _gitleaks_falso(monkeypatch, 0, LOG_BOM)
    codigo = gitleaks.main(["varrer", "g", "r"])
    saida = capsys.readouterr().out
    assert (codigo, saida) == (0, LOG_BOM + "varredura: nenhum achado\n")

