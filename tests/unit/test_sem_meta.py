"""CA8: neste incremento nada fala com a Meta e nenhum segredo novo entra no código."""

import ast
from collections.abc import Iterator, Mapping
from pathlib import Path

from vesper_cobranca.config import URL_SANDBOX, ler_configuracao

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


class _AmbienteEspiao(Mapping[str, str]):
    def __init__(self, valores: dict[str, str]) -> None:
        self._valores = valores
        self.lidas: set[str] = set()

    def __getitem__(self, chave: str) -> str:
        self.lidas.add(chave)
        return self._valores[chave]

    def __iter__(self) -> Iterator[str]:
        self.lidas.add("<todas as chaves>")
        return iter(self._valores)

    def __len__(self) -> int:
        return len(self._valores)


def test_configuracao_le_so_as_variaveis_conhecidas():
    ambiente = _AmbienteEspiao(
        {
            "VESPER_DATABASE_URL": "postgresql+psycopg://u:s@127.0.0.1:5434/x",
            "ASAAS_API_KEY": "chave-de-teste",
            "ASAAS_BASE_URL": URL_SANDBOX,
            "WHATSAPP_TOKEN": "nao-pode-ser-lido",
            "META_ACCESS_TOKEN": "nao-pode-ser-lido",
        }
    )
    ler_configuracao(ambiente)
    assert ambiente.lidas == {"VESPER_DATABASE_URL", "ASAAS_API_KEY", "ASAAS_BASE_URL"}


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
