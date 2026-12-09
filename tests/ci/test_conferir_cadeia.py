"""A conferência da cadeia, com respostas montadas: nenhum teste daqui usa a rede."""

import json
from datetime import date

from ci.conferir_cadeia import Item, Resposta, conferir, itens_fixados, linha, relatorio

S, T, U = "a" * 40, "b" * 40, "c" * 40
D, E = "d" * 64, "e" * 64
API = "https://api.github.com"
REF = f"{API}/repos/actions/checkout/git/ref/tags/v7.0.1"
REPO = f"{API}/repos/actions/checkout"
CHECKOUT = Item("action", "actions/checkout", "v7.0.1", S)
SETUP_UV = Item("action", "astral-sh/setup-uv", "v10.4.2", S)

POSTGRES = Item("imagem", "postgres:17.12", "", f"sha256:{D}")
TOKEN_DO_HUB = "https://auth.docker.io/token?service=registry.docker.io&scope=repository:library/postgres:pull"
HUB = "https://registry-1.docker.io/v2/library/postgres/manifests/"
IMAGEM_DO_UV = Item("imagem", "ghcr.io/astral-sh/uv:0.13.13", "", f"sha256:{D}")
TOKEN_DO_GHCR = "https://ghcr.io/token?service=ghcr.io&scope=repository:astral-sh/uv:pull"
GHCR = "https://ghcr.io/v2/astral-sh/uv/manifests/"

GITLEAKS = Item("binario", "gitleaks", "8.30.1 linux_x64", D)
CHECKSUMS = "https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_checksums.txt"
UV = Item("binario", "uv", "0.13.13 x86_64-unknown-linux-gnu", D)
RELEASE_DO_UV = f"{API}/repos/astral-sh/uv/releases/tags/0.13.13"


def em_json(corpo: object, status: int = 200) -> Resposta:
    return Resposta(status, {}, json.dumps(corpo).encode())


def objeto(tipo: str, sha: str) -> Resposta:
    return em_json({"object": {"type": tipo, "sha": sha}})


def com_digest(digest: str) -> Resposta:
    return Resposta(200, {"docker-content-digest": digest}, b"")


OFICIAL = em_json({"fork": False, "full_name": "actions/checkout"})
TOKEN = em_json({"token": "ficha-de-teste"})


class Rede:
    """Responde o que foi montado; o que não foi montado é 404. Guarda os pedidos feitos."""

    def __init__(self, respostas: dict[tuple[str, str], Resposta]) -> None:
        self.respostas = respostas
        self.pedidos: list[tuple[str, str, dict[str, str]]] = []

    def __call__(self, metodo: str, endereco: str, cabecalhos) -> Resposta:
        self.pedidos.append((metodo, endereco, dict(cabecalhos)))
        return self.respostas.get((metodo, endereco), Resposta(404, {}, b""))


# --- actions


def test_tag_leve():
    rede = Rede({("GET", REF): objeto("commit", S), ("GET", REPO): OFICIAL})
    assert conferir(CHECKOUT, rede) == (True, "tag leve; não é fork")


def test_tag_anotada_e_seguida_ate_o_commit():
    rede = Rede({
        ("GET", REF): objeto("tag", T),
        ("GET", f"{REPO}/git/tags/{T}"): objeto("tag", U),
        ("GET", f"{REPO}/git/tags/{U}"): objeto("commit", S),
        ("GET", REPO): OFICIAL,
    })
    assert conferir(CHECKOUT, rede) == (True, "tag anotada; não é fork")


# O commit impostor: um SHA de 40 caracteres que não é o commit da tag no repositório oficial.
def test_sha_que_nao_e_o_da_tag():
    rede = Rede({("GET", REF): objeto("commit", U), ("GET", REPO): OFICIAL})
    assert conferir(CHECKOUT, rede) == (False, f"a tag v7.0.1 aponta para {U}")


def test_tag_que_nao_existe():
    assert conferir(CHECKOUT, Rede({})) == (False, "tag não encontrada")


def test_repositorio_que_e_fork():
    rede = Rede({("GET", REF): objeto("commit", S), ("GET", REPO): em_json({"fork": True, "full_name": "actions/checkout"})})
    assert conferir(CHECKOUT, rede) == (False, "o repositório é um fork")


def test_repositorio_com_outro_nome():
    rede = Rede({("GET", REF): objeto("commit", S), ("GET", REPO): em_json({"fork": False, "full_name": "outro/checkout"})})
    assert conferir(CHECKOUT, rede) == (False, "o repositório responde por outro nome: outro/checkout")


def test_cadeia_de_tags_sem_fim():
    def so_tags(metodo: str, endereco: str, cabecalhos) -> Resposta:
        return objeto("tag", T)

    assert conferir(CHECKOUT, so_tags) == (False, "resposta inesperada (200)")


def test_objeto_que_nao_e_commit():
    rede = Rede({("GET", REF): objeto("tree", S), ("GET", REPO): OFICIAL})
    assert conferir(CHECKOUT, rede) == (False, "resposta inesperada (200)")


def test_api_fora_do_ar():
    assert conferir(CHECKOUT, Rede({("GET", REF): em_json({}, status=500)})) == (False, "resposta inesperada (500)")


def test_corpo_que_nao_e_json():
    assert conferir(CHECKOUT, Rede({("GET", REF): Resposta(200, {}, b"<html>")})) == (False, "resposta inesperada (200)")


def test_rede_sem_resposta():
    def sem_rede(metodo: str, endereco: str, cabecalhos) -> Resposta:
        raise OSError("sem rede")

    assert conferir(CHECKOUT, sem_rede) == (False, "sem resposta")


def test_action_fora_do_formato_nao_vira_pedido():
    rede = Rede({})
    assert conferir(Item("action", "actions/checkout", "", S), rede) == (False, "tag fora do formato")
    assert conferir(Item("action", "../outro", "v1", S), rede) == (False, "repositório fora do formato")
    assert rede.pedidos == []


# --- imagens


def test_imagem_com_a_tag_no_lugar():
    rede = Rede({
        ("GET", TOKEN_DO_HUB): TOKEN,
        ("HEAD", HUB + f"sha256:{D}"): com_digest(f"sha256:{D}"),
        ("HEAD", HUB + "17.12"): com_digest(f"sha256:{D}"),
    })
    assert conferir(POSTGRES, rede) == (True, "existe em docker.io/library/postgres; a tag aponta para ele")
    autorizacoes = [cabecalhos.get("Authorization") for metodo, _, cabecalhos in rede.pedidos if metodo == "HEAD"]
    assert autorizacoes == ["Bearer ficha-de-teste", "Bearer ficha-de-teste"]


def test_imagem_com_a_tag_andada():
    rede = Rede({
        ("GET", TOKEN_DO_HUB): TOKEN,
        ("HEAD", HUB + f"sha256:{D}"): com_digest(f"sha256:{D}"),
        ("HEAD", HUB + "17.12"): com_digest(f"sha256:{E}"),
    })
    assert conferir(POSTGRES, rede) == (True, "existe em docker.io/library/postgres; a tag andou: há imagem mais nova")


def test_imagem_com_a_tag_ilegivel():
    rede = Rede({("GET", TOKEN_DO_HUB): TOKEN, ("HEAD", HUB + f"sha256:{D}"): com_digest(f"sha256:{D}")})
    assert conferir(POSTGRES, rede) == (True, "existe em docker.io/library/postgres; a tag não foi lida (404)")


def test_digest_que_nao_existe():
    rede = Rede({("GET", TOKEN_DO_HUB): TOKEN})
    assert conferir(POSTGRES, rede) == (False, "o digest não existe em docker.io/library/postgres")


def test_registro_que_recusa_o_digest():
    rede = Rede({("GET", TOKEN_DO_HUB): TOKEN, ("HEAD", HUB + f"sha256:{D}"): Resposta(429, {}, b"")})
    assert conferir(POSTGRES, rede) == (False, "resposta inesperada (429)")


def test_token_recusado():
    assert conferir(POSTGRES, Rede({("GET", TOKEN_DO_HUB): em_json({}, status=500)})) == (False, "resposta inesperada (500)")


def test_imagem_do_ghcr():
    rede = Rede({
        ("GET", TOKEN_DO_GHCR): TOKEN,
        ("HEAD", GHCR + f"sha256:{D}"): com_digest(f"sha256:{D}"),
        ("HEAD", GHCR + "0.13.13"): com_digest(f"sha256:{D}"),
    })
    assert conferir(IMAGEM_DO_UV, rede) == (True, "existe em ghcr.io/astral-sh/uv; a tag aponta para ele")


def test_imagem_fora_do_formato_nao_vira_pedido():
    rede = Rede({})
    assert conferir(Item("imagem", "postgres:17", "", ""), rede) == (False, "imagem fora do formato")
    assert conferir(Item("imagem", "outro.registro/x:1", "", f"sha256:{D}"), rede) == (False, "registro desconhecido")
    assert rede.pedidos == []


# --- binários


def test_gitleaks_contra_os_checksums():
    corpo = f"{D}  gitleaks_8.30.1_linux_x64.tar.gz\n{E}  gitleaks_8.30.1_windows_x64.zip\n".encode()
    assert conferir(GITLEAKS, Rede({("GET", CHECKSUMS): Resposta(200, {}, corpo)})) == (True, "checksums do release oficial")


def test_gitleaks_com_outro_sha256():
    corpo = f"{E}  gitleaks_8.30.1_linux_x64.tar.gz\n".encode()
    assert conferir(GITLEAKS, Rede({("GET", CHECKSUMS): Resposta(200, {}, corpo)})) == (False, "o SHA-256 oficial é outro")


def test_gitleaks_fora_dos_checksums():
    corpo = f"{D}  gitleaks_8.30.1_darwin_arm64.tar.gz\n".encode()
    assert conferir(GITLEAKS, Rede({("GET", CHECKSUMS): Resposta(200, {}, corpo)})) == (False, "resposta inesperada (200)")


def _release(digest: str) -> Resposta:
    return em_json({"assets": [
        {"name": "uv-aarch64-unknown-linux-gnu.tar.gz", "digest": f"sha256:{E}"},
        {"name": "uv-x86_64-unknown-linux-gnu.tar.gz", "digest": digest},
    ]})


def test_uv_contra_o_release():
    assert conferir(UV, Rede({("GET", RELEASE_DO_UV): _release(f"sha256:{D}")})) == (True, "digest do release oficial")


def test_uv_com_outro_sha256():
    assert conferir(UV, Rede({("GET", RELEASE_DO_UV): _release(f"sha256:{E}")})) == (False, "o SHA-256 oficial é outro")


def test_uv_sem_o_arquivo_no_release():
    assert conferir(UV, Rede({("GET", RELEASE_DO_UV): em_json({"assets": []})})) == (False, "resposta inesperada (200)")


def test_item_desconhecido():
    assert conferir(Item("binario", "outro", "1.0 x", D), Rede({})) == (False, "item desconhecido")
    assert conferir(Item("pacote", "outro", "1.0", D), Rede({})) == (False, "item desconhecido")


# --- linhas, relatório e leitura do repositório


def test_linhas():
    assert linha(Item("action", "actions/checkout", "v7.0.1", S)) == f"action actions/checkout v7.0.1 {S}"
    assert linha(Item("imagem", "postgres:17.12", "", f"sha256:{D}")) == f"imagem postgres:17.12@sha256:{D}"
    assert linha(Item("binario", "gitleaks", "8.30.1 linux_x64", D)) == f"binario gitleaks 8.30.1 linux_x64 {D}"


def test_relatorio_com_um_item_errado_da_codigo_1():
    so_o_checkout = Rede({("GET", REF): objeto("commit", S), ("GET", REPO): OFICIAL})
    codigo, linhas = relatorio([CHECKOUT, SETUP_UV], so_o_checkout, date(2026, 12, 9))
    assert codigo == 1
    assert linhas == [
        "Conferência da cadeia de suprimentos do CI em 2026-12-09 (America/Sao_Paulo)",
        f"action actions/checkout v7.0.1 {S} OK (tag leve; não é fork)",
        f"action astral-sh/setup-uv v10.4.2 {S} FALHOU (tag não encontrada)",
    ]


def test_relatorio_com_tudo_certo_da_codigo_0():
    rede = Rede({("GET", REF): objeto("commit", S), ("GET", REPO): OFICIAL})
    codigo, linhas = relatorio([CHECKOUT], rede, date(2026, 12, 9))
    assert (codigo, len(linhas)) == (0, 2)


def test_itens_fixados_de_uma_pasta_montada(tmp_path):
    passos = (
        f"      - uses: actions/checkout@{S} # v7.0.1\n"
        f"      - uses: astral-sh/setup-uv@{S} # v10.4.2\n"
        f'        with:\n          version: "0.13.13"\n          checksum: "{D}"\n'
    )
    workflow = (
        "jobs:\n  testes:\n    services:\n      postgres:\n"
        f"        image: postgres:17.12@sha256:{D}\n    steps:\n{passos}"
        f"  auditoria:\n    steps:\n{passos}"
    )
    arquivos = {
        ".github/workflows/ci.yml": workflow,
        "docker-compose.yml": f"services:\n  postgres:\n    image: postgres:17.12@sha256:{D}\n",
        "provas/mutmut/Dockerfile": (
            f"FROM python:3.13.18-slim@sha256:{D}\n"
            f"COPY --from=ghcr.io/astral-sh/uv:0.13.13@sha256:{D} /uv /usr/local/bin/uv\n"
        ),
    }
    for nome, conteudo in arquivos.items():
        (tmp_path / nome).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / nome).write_bytes(conteudo.encode())

    # O checkout dos dois jobs aparece uma vez; a ordem é actions, imagens, binários.
    assert [(item.tipo, item.nome, item.versao) for item in itens_fixados(tmp_path)] == [
        ("action", "actions/checkout", "v7.0.1"),
        ("action", "astral-sh/setup-uv", "v10.4.2"),
        ("imagem", "postgres:17.12", ""),
        ("imagem", "python:3.13.18-slim", ""),
        ("imagem", "ghcr.io/astral-sh/uv:0.13.13", ""),
        ("binario", "gitleaks", "8.30.1 linux_x64"),
        ("binario", "gitleaks", "8.30.1 windows_x64"),
        ("binario", "uv", "0.13.13 x86_64-unknown-linux-gnu"),
    ]


def test_imagem_sem_digest_vira_item_sem_valor(tmp_path):
    arquivos = {
        ".github/workflows/ci.yml": "jobs:\n  testes:\n    steps: []\n",
        "docker-compose.yml": "services:\n  postgres:\n    image: postgres:17\n",
        "provas/mutmut/Dockerfile": "FROM scratch\n",
    }
    for nome, conteudo in arquivos.items():
        (tmp_path / nome).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / nome).write_bytes(conteudo.encode())
    imagens = [item for item in itens_fixados(tmp_path) if item.tipo == "imagem"]
    assert imagens == [Item("imagem", "postgres:17", "", ""), Item("imagem", "scratch", "", "")]
