"""Comando `vesper-cobranca planejar`: mostra e grava o que cobrar hoje. NÃO envia nada.

Códigos de saída: 0 = tudo certo; 1 = alguma falha (Asaas, banco, registro rejeitado, status
desconhecido) — o que deu para planejar com segurança foi gravado; 2 = uso ou configuração errados.
"""

import argparse
import logging
import os
import sys
import traceback
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import NoReturn, TextIO

import httpx
from dotenv import find_dotenv, load_dotenv
from sqlalchemy.exc import ArgumentError, OperationalError

from vesper_cobranca.asaas.api import ApiAsaas
from vesper_cobranca.config import ConfiguracaoInvalida, ler_configuracao
from vesper_cobranca.db.empresa import EmpresaNaoEncontrada, obter_empresa_id
from vesper_cobranca.db.sessao import criar_engine
from vesper_cobranca.dinheiro import formatar_reais
from vesper_cobranca.planejamento import RelatorioDoDia, planejar
from vesper_cobranca.relogio import FUSO_SP, Relogio, RelogioDoSistema
from vesper_cobranca.sincronizacao import FalhaSincronizacao

CODIGO_OK = 0
CODIGO_FALHA = 1
CODIGO_USO = 2

log = logging.getLogger(__name__)

_PACOTE = Path(__file__).resolve().parent  # src/vesper_cobranca


def local_do_erro(erro: BaseException) -> tuple[str, int, str] | None:
    """Onde o erro aconteceu no código do projeto: (arquivo relativo, linha, função).

    É o quadro mais profundo do traceback que pertence a `vesper_cobranca`; se o erro nasceu
    numa biblioteca, é a linha do projeto que a chamou. Não usa a mensagem da exceção, o texto
    da linha nem variáveis (podem conter dados de clientes). None se nenhum quadro é do projeto.
    """
    local: tuple[str, int, str] | None = None
    for quadro, linha in traceback.walk_tb(erro.__traceback__):
        arquivo = Path(quadro.f_code.co_filename).resolve()
        if arquivo.is_relative_to(_PACOTE):
            relativo = Path(_PACOTE.name) / arquivo.relative_to(_PACOTE)
            local = (relativo.as_posix(), linha, quadro.f_code.co_qualname)
    return local


class _UsoInvalido(Exception):
    pass


class _Argumentos(argparse.ArgumentParser):
    """argparse que devolve o erro em vez de encerrar o processo (main sempre retorna um código)."""

    def error(self, message: str) -> NoReturn:
        raise _UsoInvalido(message)


def _analisador() -> _Argumentos:
    analisador = _Argumentos(
        prog="vesper-cobranca",
        description="Planeja os lembretes de cobrança de hoje (não envia nada).",
    )
    comandos = analisador.add_subparsers(dest="comando", required=True, metavar="planejar")
    comandos.add_parser(
        "planejar",
        help="sincroniza com o Asaas (sandbox, só leitura) e grava a lista do dia",
        description="Sincroniza com o Asaas (sandbox, só leitura), reconfirma cada cobrança e grava "
        "os lembretes de hoje (America/Sao_Paulo). Não envia nada.",
    )
    return analisador


def main(
    argv: Sequence[str] | None = None,
    *,
    ambiente: Mapping[str, str] | None = None,
    relogio: Relogio | None = None,
    transporte: httpx.BaseTransport | None = None,
    saida: TextIO | None = None,
) -> int:
    destino: TextIO = sys.stdout if saida is None else saida
    analisador = _analisador()
    try:
        analisador.parse_args(argv)
    except _UsoInvalido as erro:
        print(f"Uso inválido: {erro}", file=destino)
        print(analisador.format_usage().rstrip(), file=destino)
        return CODIGO_USO
    except SystemExit as encerramento:  # --help
        return int(encerramento.code or 0)

    try:
        configuracao = ler_configuracao(os.environ if ambiente is None else ambiente)
        engine = criar_engine(configuracao.url_banco)
    except ConfiguracaoInvalida as erro:
        print(f"Configuração inválida: {erro}", file=destino)
        return CODIGO_USO
    except ArgumentError:
        print("Configuração inválida: VESPER_DATABASE_URL não é uma URL de banco válida", file=destino)
        return CODIGO_USO

    api: ApiAsaas | None = None
    try:
        with engine.connect() as conexao:
            empresa_id = obter_empresa_id(conexao)
        api = ApiAsaas(configuracao.asaas_url, configuracao.asaas_chave, transporte=transporte)
        relatorio = planejar(
            engine, api, RelogioDoSistema() if relogio is None else relogio, empresa_id
        )
    except EmpresaNaoEncontrada as erro:
        print(f"Banco não preparado: {erro}", file=destino)
        return CODIGO_USO
    except FalhaSincronizacao as falha:
        print(f"Sincronização falhou (motivo={falha.motivo}): nada foi planejado", file=destino)
        return CODIGO_FALHA
    except OperationalError as erro:
        # Sem str(erro): não arriscar ecoar parâmetros de conexão.
        log.error("banco_indisponivel erro=%s", type(erro.orig or erro).__name__)
        print(
            "Banco de dados indisponível: confira VESPER_DATABASE_URL e se o Postgres está no ar",
            file=destino,
        )
        return CODIGO_FALHA
    except Exception as erro:  # noqa: BLE001 — última barreira
        # Sem traceback nem str(erro): a mensagem pode conter dados de clientes.
        arquivo, linha, funcao = local_do_erro(erro) or ("desconhecido", 0, "desconhecido")
        log.error(
            "erro_inesperado tipo=%s arquivo=%s linha=%d funcao=%s",
            type(erro).__name__,
            arquivo,
            linha,
            funcao,
        )
        print(
            f"Erro inesperado ({type(erro).__name__}): execução interrompida; nada foi enviado",
            file=destino,
        )
        return CODIGO_FALHA
    finally:
        if api is not None:
            api.fechar()
        engine.dispose()

    _imprimir(relatorio, destino)
    return CODIGO_FALHA if relatorio.houve_falha else CODIGO_OK


def _texto(valor: str | None) -> str:
    """Uma linha só: nome vindo do Asaas não pode quebrar ou forjar linhas da saída."""
    return " ".join((valor or "-").split()) or "-"


def _imprimir(relatorio: RelatorioDoDia, saida: TextIO) -> None:
    linhas = [
        f"Lembretes planejados para {relatorio.hoje.isoformat()} ({FUSO_SP.key}) — nada foi enviado"
    ]
    for item in relatorio.lista_do_dia:
        linhas.append(
            " | ".join(
                (
                    item.cobranca_asaas_id,
                    _texto(item.cliente_nome),
                    formatar_reais(item.valor_centavos),
                    item.vencimento.isoformat(),
                    item.etapa.value,
                    item.canal.value,
                    "novo" if item.novo else "já existia",
                )
            )
        )
    if not relatorio.lista_do_dia:
        linhas.append("(nenhum lembrete para hoje)")

    linhas += ["", "Não planejadas"]
    for nao in relatorio.nao_planejadas:
        linhas.append(f"{_texto(nao.cobranca_asaas_id)} | {nao.motivo} | {_texto(nao.detalhe)}")
    if not relatorio.nao_planejadas:
        linhas.append("(nenhuma)")

    novos = sum(1 for item in relatorio.lista_do_dia if item.novo)
    linhas += [
        "",
        f"Resumo: {len(relatorio.lista_do_dia)} na lista, {novos} novos, "
        f"{relatorio.cancelados} cancelados, {len(relatorio.nao_planejadas)} não planejadas",
    ]
    print("\n".join(linhas), file=saida)


def configurar_log() -> None:
    """Log em stderr, nível INFO, `evento chave=valor`; httpx só a partir de WARNING."""
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)


def executar() -> None:
    """Ponto de entrada do console script. Único lugar que lê o .env e configura o logging."""
    load_dotenv(find_dotenv(usecwd=True))
    configurar_log()
    sys.exit(main())
