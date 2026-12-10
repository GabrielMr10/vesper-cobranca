"""Roda um arquivo .psql como o `psql -v` faria: `:'x'` vira texto citado e `:"x"` vira
identificador citado, comando a comando.

Só serve para arquivos que a guarda de `tests/guarda/test_producao.py` aceita: nenhum comando de
barra, só as duas formas de variável e comentários só em linha inteira.
"""

import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import psycopg
import sqlalchemy as sa
from psycopg import sql

from vesper_cobranca.db.scram import sortear_segredos, verificador_scram

RAIZ = Path(__file__).resolve().parents[2]
PAPEIS_PSQL = RAIZ / "docker" / "producao" / "postgres-init" / "papeis.psql"

_VARIAVEL = re.compile(r""":'([a-z_]+)'|:"([a-z_]+)\"""")


def _comandos(texto: str) -> list[str]:
    sem_comentarios = "\n".join(linha for linha in texto.split("\n") if not linha.lstrip().startswith("--"))
    return [comando.strip() for comando in sem_comentarios.split(";") if comando.strip()]


def executar_psql(conexao: psycopg.Connection, texto: str, variaveis: Mapping[str, str]) -> None:
    for comando in _comandos(texto):
        partes: list[sql.Composable] = []
        fim = 0
        for achado in _VARIAVEL.finditer(comando):
            partes.append(sql.SQL(comando[fim : achado.start()]))
            literal, identificador = achado.groups()
            partes.append(sql.Literal(variaveis[literal]) if literal else sql.Identifier(variaveis[identificador]))
            fim = achado.end()
        partes.append(sql.SQL(comando[fim:]))
        conexao.execute(sql.Composed(partes))


def conninfo(url: str, *, usuario: str | None = None, senha: str | None = None, banco: str | None = None) -> str:
    """A URL do SQLAlchemy como conninfo do psycopg, trocando o que for pedido."""
    alvo = sa.engine.make_url(url).set(drivername="postgresql")
    if usuario is not None:
        alvo = alvo.set(username=usuario, password=senha)
    if banco is not None:
        alvo = alvo.set(database=banco)
    return alvo.render_as_string(hide_password=False)


def url_sqlalchemy(url: str, *, usuario: str, senha: str, banco: str) -> str:
    return sa.engine.make_url(url).set(username=usuario, password=senha, database=banco).render_as_string(
        hide_password=False
    )


@dataclass(frozen=True)
class BancoComPapeis:
    """Um banco de teste com o dono e o sistema criados pelo `papeis.psql` de produção."""

    banco: str
    dono: str
    sistema: str
    senha_dono: str = field(repr=False)
    senha_sistema: str = field(repr=False)
    verificador_sistema: str = field(repr=False)
    url_super: str = field(repr=False)  # o superusuário de teste, já neste banco

    @property
    def url_dono(self) -> str:
        return url_sqlalchemy(self.url_super, usuario=self.dono, senha=self.senha_dono, banco=self.banco)

    @property
    def url_sistema(self) -> str:
        return url_sqlalchemy(self.url_super, usuario=self.sistema, senha=self.senha_sistema, banco=self.banco)

    def conectar(self, quem: str, *, senha: str | None = None, banco: str | None = None) -> psycopg.Connection:
        """Uma conexão em autocommit como `super`, `dono` ou `sistema`."""
        if quem == "super":
            info = conninfo(self.url_super)
        else:
            usuario = self.dono if quem == "dono" else self.sistema
            padrao = self.senha_dono if quem == "dono" else self.senha_sistema
            info = conninfo(self.url_super, usuario=usuario, senha=padrao if senha is None else senha)
        if banco is not None:
            info = conninfo(info, banco=banco)
        return psycopg.connect(info, autocommit=True)


def _limpar(conexao: psycopg.Connection, banco: str, *papeis: str) -> None:
    conexao.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(banco)))
    for papel in papeis:
        conexao.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(papel)))
    # O padrão do cluster: o papeis.psql tira o CONNECT do PUBLIC em postgres e template1. Volta
    # antes e depois, para nenhum teste depender do que outra rodada deixou.
    conexao.execute("GRANT CONNECT ON DATABASE postgres, template1 TO PUBLIC")


@contextmanager
def banco_com_papeis(url_super: str, nome: str, *, verificador_dono: str | None = None) -> Iterator[BancoComPapeis]:
    """Cria `vesper_<nome>_teste` e os papéis `vesper_dono_<nome>_teste` e
    `vesper_sistema_<nome>_teste` pelo `papeis.psql`, com senhas sorteadas; no fim, apaga tudo."""
    banco, dono, sistema = f"vesper_{nome}_teste", f"vesper_dono_{nome}_teste", f"vesper_sistema_{nome}_teste"
    segredos = sortear_segredos()
    verificadores = {
        "verificador_dono": verificador_scram(segredos.senha_dono, sal=segredos.sal_dono),
        "verificador_sistema": verificador_scram(segredos.senha_sistema, sal=segredos.sal_sistema),
    }
    if verificador_dono is not None:
        verificadores["verificador_dono"] = verificador_dono
    with psycopg.connect(conninfo(url_super), autocommit=True) as conexao:
        _limpar(conexao, banco, dono, sistema)
        conexao.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(banco)))
    url_do_banco = sa.engine.make_url(url_super).set(database=banco).render_as_string(hide_password=False)
    try:
        with psycopg.connect(conninfo(url_do_banco), autocommit=True) as conexao:
            variaveis = {"banco": banco, "dono": dono, "sistema": sistema, **verificadores}
            executar_psql(conexao, PAPEIS_PSQL.read_text(encoding="utf-8"), variaveis)
        yield BancoComPapeis(
            banco,
            dono,
            sistema,
            segredos.senha_dono,
            segredos.senha_sistema,
            verificadores["verificador_sistema"],
            url_do_banco,
        )
    finally:
        with psycopg.connect(conninfo(url_super), autocommit=True) as conexao:
            _limpar(conexao, banco, dono, sistema)
