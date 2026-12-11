"""CA8: neste incremento nada fala com a Meta e nenhum segredo novo entra no código."""

import ast
from pathlib import Path

from tests.fakes.ambiente import AmbienteEspiao, chave_falsa
from vesper_cobranca.config import URL_SANDBOX, ler_configuracao, ler_configuracao_do_banco

SRC = Path(__file__).resolve().parents[2] / "src"


def _arquivos_de_src() -> list[Path]:
    return [p for p in SRC.rglob("*") if p.is_file() and "__pycache__" not in p.parts]


def _py_de_src() -> list[Path]:
    return [p for p in _arquivos_de_src() if p.suffix == ".py"]


def test_ha_codigo_para_verificar():
    assert len(_py_de_src()) >= 20  # o guarda não pode passar por não achar nada


def test_src_nao_menciona_a_meta():
    achados = [
        p.relative_to(SRC).as_posix()
        for p in _arquivos_de_src()
        if b"facebook.com" in p.read_bytes().lower()  # cobre graph.facebook.com
    ]
    assert achados == []


def test_unico_token_em_src_e_o_header_do_asaas():
    achados = [
        p.relative_to(SRC).as_posix()
        for p in _py_de_src()
        if "token" in p.read_text(encoding="utf-8").lower().replace("access_token", "")
    ]
    assert achados == []


# E-mail falso (E11): o envio de e-mail não abre rede. Nada em src importa os módulos de rede de
# e-mail nem usa make_msgid (que consulta o nome da máquina sem domínio e lê relógio e processo).
_REDE_DE_EMAIL = frozenset({"smtplib", "socket", "imaplib", "poplib"})


def test_src_nao_abre_rede_de_email():
    achados = []
    for p in _py_de_src():
        for no in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(no, ast.Import):
                modulos = [apelido.name for apelido in no.names]
            elif isinstance(no, ast.ImportFrom):
                modulos = [no.module or ""]
                if any(apelido.name == "make_msgid" for apelido in no.names):
                    achados.append((p.relative_to(SRC).as_posix(), "make_msgid"))
            else:
                modulos = []
            achados += [(p.relative_to(SRC).as_posix(), m) for m in modulos if m.split(".")[0] in _REDE_DE_EMAIL]
            if (isinstance(no, ast.Name) and no.id == "make_msgid") or (
                isinstance(no, ast.Attribute) and no.attr == "make_msgid"
            ):
                achados.append((p.relative_to(SRC).as_posix(), "make_msgid"))
    assert achados == []


def test_configuracao_le_so_as_variaveis_conhecidas():
    ambiente = AmbienteEspiao(
        {
            "VESPER_AMBIENTE": "sandbox",
            "VESPER_DATABASE_URL": "postgresql+psycopg://u:s@127.0.0.1:5434/x",
            "ASAAS_API_KEY": chave_falsa("sandbox"),
            "WHATSAPP_TOKEN": "nao-pode-ser-lido",
            "META_ACCESS_TOKEN": "nao-pode-ser-lido",
        }
    )
    ler_configuracao(ambiente)
    # ASAAS_BASE_URL é lida só para recusar: a URL vem de VESPER_AMBIENTE.
    assert ambiente.lidas == {
        "VESPER_AMBIENTE",
        "VESPER_DATABASE_URL",
        "ASAAS_API_KEY",
        "ASAAS_BASE_URL",
        "VESPER_EMAIL_REMETENTE",
    }


def test_configuracao_do_banco_le_so_ambiente_e_url():
    ambiente = AmbienteEspiao(
        {
            "VESPER_AMBIENTE": "producao",
            "VESPER_DATABASE_URL": "postgresql+psycopg://u:s@127.0.0.1:5434/x",
            "ASAAS_API_KEY": chave_falsa("producao"),
            "ASAAS_BASE_URL": URL_SANDBOX,
            "VESPER_EMAIL_REMETENTE": "nao-pode-ser-lido@example.com",
        }
    )
    ler_configuracao_do_banco(ambiente)
    assert ambiente.lidas == {"VESPER_AMBIENTE", "VESPER_DATABASE_URL"}


def _le_ambiente(arvore: ast.AST) -> bool:
    for no in ast.walk(arvore):
        if isinstance(no, ast.Attribute) and no.attr in {"environ", "getenv", "environb", "getenvb"}:
            return True
        if isinstance(no, ast.Name) and no.id in {"environ", "getenv"}:
            return True
        if isinstance(no, ast.ImportFrom) and no.module == "os":
            if any(alias.name in {"environ", "getenv", "environb", "getenvb"} for alias in no.names):
                return True
    return False


def test_ambiente_so_e_lido_no_cli():
    leem = {
        p.relative_to(SRC).as_posix()
        for p in _py_de_src()
        if _le_ambiente(ast.parse(p.read_text(encoding="utf-8")))
    }
    assert leem == {"vesper_cobranca/cli.py"}


def test_migrar_le_so_ambiente_e_url():
    import io

    from vesper_cobranca.cli import CODIGO_USO, main

    ambiente = AmbienteEspiao(
        {
            "VESPER_AMBIENTE": "producao",
            "VESPER_DATABASE_URL": "nao-e-uma-url",  # ArgumentError: recusa sem abrir rede
            "ASAAS_API_KEY": "nao-lida",
            "ASAAS_BASE_URL": "nao-lida",
            "VESPER_EMAIL_REMETENTE": "nao-lida",
        }
    )
    assert main(["migrar"], ambiente=ambiente, saida=io.StringIO()) == CODIGO_USO
    assert ambiente.lidas == {"VESPER_AMBIENTE", "VESPER_DATABASE_URL"}
