"""Comandos `vesper-cobranca`:

- `planejar`: mostra e grava o que cobrar hoje (não envia nada);
- `enviar`: envia os lembretes de WhatsApp e depois os de e-mail de hoje, pelos enviadores FALSOS
  (nada chama a Meta nem servidor de e-mail); cada canal roda com a própria proteção. Em produção,
  recusa com código 2 antes de abrir o banco e o Asaas;
- `autorizar-whatsapp <id>` e `revogar-whatsapp <id>`: autorização de WhatsApp do cliente;
- `autorizar-email <id>` e `revogar-email <id>`: autorização de e-mail do cliente, presa ao
  endereço;
- `segredos-do-banco`: sorteia as senhas do banco de produção e imprime as linhas para o painel.
  Roda na máquina do operador, só com `VESPER_AMBIENTE=sandbox`, e não lê mais nada;
- `migrar`: em produção, o passo à parte das migrações, como o papel dono. Aplica o Alembic e
  concede ao papel do sistema só a lista medida. Lê só `VESPER_AMBIENTE` e `VESPER_DATABASE_URL`;
- `agendar`: o processo do serviço agendador. Roda o `planejar` às 08:05 de São Paulo, uma vez
  por dia, com a reserva do dia no banco (`agendador.py`), num processo filho com tempo máximo
  (`processo.py`). Falha geral (1) tem até 3 novas tentativas no mesmo dia, 30 minutos depois do
  fim da anterior. SIGTERM pede para parar entre as voltas.

Códigos de saída: 0 = tudo certo (inclui bloqueios legítimos do envio); 1 = alguma falha (Asaas,
banco, enviador, dado ruim de cliente autorizado; no `enviar`, também registro rejeitado, status
desconhecido, erro num canal ou a janela fechada entre os canais); 2 = uso ou configuração
errados, cliente inexistente, ou `enviar` fora da janela de envio no começo; 3 = o `planejar`
chegou ao fim com falhas parciais (reconsulta de uma cobrança, registro rejeitado, status
desconhecido).

No `planejar`, o 1 é a falha geral: a sincronização ou o plano não chegou ao fim (o plano é uma
transação só), e o agendador tenta de novo no mesmo dia. O 3 não tem nova tentativa: a cobrança
cuja reconsulta falhou já teve os lembretes de hoje cancelados (terminal, ADR-0001), e uma nova
rodada só reconsultaria as outras. Um erro inesperado depois de gravado o plano ainda sai com 1.

Saída única: tudo o que vai ao terminal passa por `_escrever`, que troca cada caractere de
controle, de formatação, surrogate, de uso privado ou não atribuído por `?`. Texto vindo do Asaas
ou do banco passa antes por `_texto` (espaços juntos e a mesma marcação). Só o `-h` do argparse
escreve direto, e ele só tem texto do código.

Formato: texto só com `VESPER_AMBIENTE` exatamente `sandbox`; em qualquer outro caso (produção,
ausente, torto), a saída e o log saem em JSON, uma linha por evento, no stdout, sem nome,
telefone, e-mail nem valor (`_Saida`). O relatório do `enviar` não tem forma JSON nesta parte.
"""

import argparse
import getpass
import logging
import os
import re
import signal
import sys
import threading
import traceback
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import timezone
from pathlib import Path
from typing import NoReturn, TextIO

import httpx
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from dotenv import find_dotenv, load_dotenv
from sqlalchemy import Engine
from sqlalchemy.exc import ArgumentError, OperationalError

from vesper_cobranca.agendador import TEMPO_MAXIMO_DO_PLANEJAR_S
from vesper_cobranca.agendador import rodar as rodar_o_agendador
from vesper_cobranca.asaas.api import ApiAsaas
from vesper_cobranca.autorizacao import (
    CelularRecusado,
    ClienteNaoEncontrado,
    MotivoRecusa,
    Situacao,
    autorizar_whatsapp,
    conferir_cliente_para_autorizar,
    revogar_whatsapp,
)
from vesper_cobranca.autorizacao_email import (
    EmailRecusado,
    MotivoRecusaEmail,
    SituacaoEmail,
    autorizar_email,
    conferir_cliente_para_autorizar_email,
    revogar_email,
)
from vesper_cobranca.config import (
    Ambiente,
    ConfiguracaoInvalida,
    Modo,
    ler_configuracao,
    ler_configuracao_do_banco,
    modo_de_saida,
)
from vesper_cobranca.db.agendamento import DiarioNoBanco, encerrar_sessoes
from vesper_cobranca.db.empresa import EmpresaNaoEncontrada, obter_empresa_id
from vesper_cobranca.db.limites import LIMITES, aplicar_limites
from vesper_cobranca.db.permissoes import PAPEL_DO_SISTEMA, PERMISSOES, aplicar_permissoes
from vesper_cobranca.db.scram import SegredosDoBanco, linhas_para_o_painel, sortear_segredos
from vesper_cobranca.db.sessao import criar_engine
from vesper_cobranca.dinheiro import formatar_reais
from vesper_cobranca.envio.enviador import EnviadorFalso, EnviadorWhatsApp
from vesper_cobranca.envio.enviador_email import EnviadorEmail, EnviadorEmailFalso
from vesper_cobranca.envio.janela import FIM, INICIO
from vesper_cobranca.envio.link import HOSTS_DE_FATURA
from vesper_cobranca.envio.orquestracao import ForaDaJanela, RelatorioDeEnvio, enviar_lembretes
from vesper_cobranca.envio.orquestracao_email import RelatorioDeEnvioEmail, enviar_lembretes_email
from vesper_cobranca.planejamento import RelatorioDoDia, planejar
from vesper_cobranca.processo import rodar_com_limite
from vesper_cobranca.relogio import FUSO_SP, Relogio, RelogioDoSistema
from vesper_cobranca.saneamento import (
    FormatoDeLogJson,
    FormatoDeLogSaneado,
    escapar_para_log,
    juntar_espacos,
    linha_json,
    marcar_para_terminal,
    para_terminal,
)
from vesper_cobranca.sincronizacao import FalhaSincronizacao

CODIGO_OK = 0
CODIGO_FALHA = 1
CODIGO_USO = 2
CODIGO_FALHA_PARCIAL = 3

PERGUNTA_CELULAR = "Celular que o cliente autorizou (não aparece na tela): "
SEM_TERMINAL = (
    "autorizar-whatsapp pergunta o celular e só roda num terminal interativo; o número não é "
    "aceito por argumento nem por entrada redirecionada. Nada mudou"
)
AUTORIZACAO_CANCELADA = "Autorização cancelada. Nada mudou"
PERGUNTA_EMAIL = "E-mail que o cliente autorizou (não aparece na tela): "
SEM_TERMINAL_EMAIL = (
    "autorizar-email pergunta o e-mail e só roda num terminal interativo; o e-mail não é aceito "
    "por argumento nem por entrada redirecionada. Nada mudou"
)
# Formato do id de cliente do Asaas. Fora dele é erro de uso, sem repetir o valor: um celular
# digitado no lugar do id não pode voltar em "cliente <número> não encontrado".
_ID_DO_CLIENTE = re.compile(r"cus_[A-Za-z0-9_]+")
_COMANDOS_DE_AUTORIZACAO = ("autorizar-whatsapp", "revogar-whatsapp", "autorizar-email", "revogar-email")
_RECUSA = {
    MotivoRecusa.CLIENTE_SEM_CELULAR: (
        "Cliente {cliente} não tem celular válido no Asaas: corrija o telefone no Asaas e rode "
        "`vesper-cobranca planejar` antes de autorizar. Nada mudou"
    ),
    MotivoRecusa.DIGITADO_INVALIDO: "O número digitado não é um celular brasileiro válido. Nada mudou",
    MotivoRecusa.NUMERO_DIFERENTE: (
        "O número digitado não é o celular do cliente {cliente} no Asaas. Se o Asaas estiver errado, "
        "corrija lá e rode `vesper-cobranca planejar` antes de autorizar. Nada mudou"
    ),
}

_FORMATO_ACEITO = "letras sem acento, dígitos e . _ + - antes do @, e domínio sem acento"
_RECUSA_EMAIL = {
    MotivoRecusaEmail.CLIENTE_SEM_EMAIL: (
        "Cliente {cliente} não tem e-mail aceito para envio no Asaas. Aceitos: " + _FORMATO_ACEITO + "."
        " Corrija o e-mail no Asaas e rode `vesper-cobranca planejar` antes de autorizar. Nada mudou"
    ),
    MotivoRecusaEmail.DIGITADO_INVALIDO: (
        "O e-mail digitado não está no formato aceito: " + _FORMATO_ACEITO + ". Nada mudou"
    ),
    MotivoRecusaEmail.EMAIL_DIFERENTE: (
        "O e-mail digitado não é o e-mail do cliente {cliente} no Asaas (maiúsculas e minúsculas "
        "antes do @ contam). Se o Asaas estiver errado, corrija lá e rode `vesper-cobranca planejar` "
        "antes de autorizar. Nada mudou"
    ),
}

CABECALHO_ENVIO_FALSO = "ENVIO FALSO — nenhuma mensagem saiu"
ENVIAR_RECUSADO_EM_PRODUCAO = (
    "enviar recusado em producao: os enviadores deste incremento são falsos. Nada foi reservado"
)
SEGREDOS_FORA_DO_SANDBOX = (
    "segredos-do-banco recusado fora do sandbox: as senhas iriam ao log de produção. Rode na sua "
    "máquina, com VESPER_AMBIENTE=sandbox. Nada foi sorteado"
)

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
    """Só o TIPO do erro de uso. A mensagem do argparse repete o que foi digitado (pode ser um
    celular) e nunca é guardada nem mostrada."""

    def __init__(self, tipo: str) -> None:
        super().__init__(tipo)
        self.tipo = tipo


def _tipo_do_erro_de_uso(mensagem: str) -> str:
    # Pelo começo da mensagem, que é do argparse; o resto pode ser texto digitado.
    if mensagem.startswith("unrecognized arguments:"):
        return "argumentos a mais"
    if mensagem.startswith("the following arguments are required:"):
        return "faltam argumentos"
    if re.match(r"argument [a-z_]+: invalid choice:", mensagem):
        return "comando desconhecido"
    return "argumentos inválidos"


class _SemTerminal(Exception):
    pass


class _Argumentos(argparse.ArgumentParser):
    """argparse que devolve o erro em vez de encerrar o processo (main sempre retorna um código)."""

    def error(self, message: str) -> NoReturn:
        raise _UsoInvalido(_tipo_do_erro_de_uso(message)) from None


def _analisador() -> _Argumentos:
    analisador = _Argumentos(
        prog="vesper-cobranca",
        description="Planeja os lembretes de cobrança de hoje, envia os de WhatsApp e de e-mail (envio "
        "falso) e registra as autorizações de WhatsApp e de e-mail.",
    )
    comandos = analisador.add_subparsers(dest="comando", required=True, metavar="comando")
    comandos.add_parser(
        "planejar",
        help="sincroniza com o Asaas (sandbox, só leitura) e grava a lista do dia",
        description="Sincroniza com o Asaas (sandbox, só leitura), reconfirma cada cobrança e grava "
        "os lembretes de hoje (America/Sao_Paulo). Não envia nada.",
    )
    comandos.add_parser(
        "enviar",
        help="envia os lembretes de WhatsApp e de e-mail de hoje (ENVIO FALSO: nada chama a Meta "
        "nem servidor de e-mail)",
        description="Envia os lembretes de WhatsApp e depois os de e-mail planejados para hoje, das "
        "08:00 às 20:00 de America/Sao_Paulo, só para clientes autorizados em cada canal, depois de "
        "reconferir cada cobrança no Asaas. O e-mail usa o remetente de VESPER_EMAIL_REMETENTE. "
        "Neste incremento o envio é FALSO: nenhuma mensagem sai.",
    )
    for nome, ajuda in (
        ("autorizar-whatsapp", "registra que o cliente autorizou receber lembretes por WhatsApp"),
        ("revogar-whatsapp", "remove a autorização de WhatsApp do cliente"),
        ("autorizar-email", "registra que o cliente autorizou receber lembretes por e-mail"),
        ("revogar-email", "remove a autorização de e-mail do cliente"),
    ):
        subcomando = comandos.add_parser(nome, help=ajuda, description=ajuda[0].upper() + ajuda[1:] + ".")
        subcomando.add_argument("asaas_id", help="id do cliente no Asaas (ex.: cus_000005219613)")
    comandos.add_parser(
        "agendar",
        help="roda o planejar às 08:05 de America/Sao_Paulo, uma vez por dia (o serviço agendador)",
        description="Processo de longa duração: às 08:05 de America/Sao_Paulo reserva o dia no banco "
        "e roda o planejar num processo filho; um reinício no mesmo dia não roda de novo. Não envia "
        "nada.",
    )
    comandos.add_parser(
        "migrar",
        help="aplica as migrações como o papel dono e concede ao papel do sistema só o medido",
        description="Passo à parte das migrações em produção: roda o Alembic com o alembic.ini da "
        "pasta atual, como o papel dono (recusa o superusuário e o papel do sistema), e concede ao "
        "papel do sistema só a lista medida de permissões.",
    )
    comandos.add_parser(
        "segredos-do-banco",
        help="sorteia as senhas do banco de produção e imprime as linhas para o painel",
        description="Sorteia as três senhas do banco de produção (256 bits cada) e imprime as linhas "
        "para o ambiente do serviço no painel: a senha do superusuário, os verificadores SCRAM do "
        "dono e do sistema e as duas URLs. Roda na sua máquina, só com VESPER_AMBIENTE=sandbox.",
    )
    return analisador


def _campo_json(valor: object) -> object:
    """O saneamento do log num campo de texto do JSON: espaços juntos e barrados como escape."""
    return escapar_para_log(juntar_espacos(valor)) if isinstance(valor, str) else valor


@dataclass(frozen=True)
class _Saida:
    """A saída do comando no formato do ambiente.

    Em `TEXTO`, `linha` escreve a linha de hoje. Em `JSON`, cada linha vira um evento `saida` com a
    `mensagem`, e `evento` escreve um evento próprio. Os textos levam o saneamento do log, e o
    `momento` é do relógio injetado, em UTC. Tudo passa por `_escrever`: a linha JSON é só ASCII e
    sai intacta da marcação.
    """

    destino: TextIO
    modo: Modo
    relogio: Relogio

    def linha(self, texto: str) -> None:
        if self.modo is Modo.TEXTO:
            _escrever(self.destino, texto)
        else:
            self.evento("saida", mensagem=texto)

    def evento(self, nome: str, **campos: object) -> None:
        momento = self.relogio.agora().astimezone(timezone.utc).isoformat(timespec="milliseconds")
        cabecalho: dict[str, object] = {"momento": momento, "nivel": "INFO", "origem": __name__, "evento": nome}
        _escrever(self.destino, linha_json(cabecalho | {chave: _campo_json(valor) for chave, valor in campos.items()}))


def main(
    argv: Sequence[str] | None = None,
    *,
    ambiente: Mapping[str, str] | None = None,
    relogio: Relogio | None = None,
    transporte: httpx.BaseTransport | None = None,
    saida: TextIO | None = None,
    enviador: EnviadorWhatsApp | None = None,
    enviador_email: EnviadorEmail | None = None,
    ler_celular: Callable[[], str] | None = None,
    ler_email: Callable[[], str] | None = None,
    sortear: Callable[[], SegredosDoBanco] | None = None,
    papel_do_sistema: str = PAPEL_DO_SISTEMA,
    executar_planejar: Callable[[], int] | None = None,
    dormir: Callable[[int], None] | None = None,
    deve_parar: Callable[[], bool] | None = None,
) -> int:
    """`ler_celular` e `ler_email` existem só para os testes injetarem o que o operador digitaria;
    `sortear`, o sorteio dos segredos do banco; `papel_do_sistema`, o papel de teste do `migrar`;
    `executar_planejar`, `dormir` e `deve_parar`, o mundo do `agendar`. O ponto de entrada real
    (`executar`) nunca os passa: celular e e-mail são sempre lidos do terminal, sem eco."""
    lido: Mapping[str, str] = os.environ if ambiente is None else ambiente
    relogio_em_uso: Relogio = RelogioDoSistema() if relogio is None else relogio
    # O formato vem antes de tudo, até do erro de uso: em produção nada sai em texto.
    escrita = _Saida(sys.stdout if saida is None else saida, modo_de_saida(lido), relogio_em_uso)
    analisador = _analisador()
    try:
        argumentos = analisador.parse_args(argv)
    except _UsoInvalido as erro:
        return _uso_invalido(erro.tipo, analisador, escrita)
    except SystemExit as encerramento:  # --help
        return int(encerramento.code or 0)
    comando: str = argumentos.comando
    if comando in _COMANDOS_DE_AUTORIZACAO and not _ID_DO_CLIENTE.fullmatch(
        argumentos.asaas_id
    ):
        return _uso_invalido("id do cliente fora do formato do Asaas (cus_...)", analisador, escrita)
    if comando == "segredos-do-banco":
        # Antes de qualquer configuração: o comando lê só VESPER_AMBIENTE (pelo modo).
        return _segredos_do_banco(escrita, sortear_segredos if sortear is None else sortear)
    if comando == "migrar":
        # Antes da configuração completa: o migrar não lê a chave do Asaas.
        return _migrar(lido, escrita, papel_do_sistema)

    if comando == "enviar":
        escrita.linha(CABECALHO_ENVIO_FALSO)
        if enviador is None:
            enviador = EnviadorFalso()
        if enviador_email is None:
            enviador_email = EnviadorEmailFalso()
        # Nem subclasse: nada real neste incremento, em nenhum dos dois canais.
        if type(enviador) is not EnviadorFalso or type(enviador_email) is not EnviadorEmailFalso:
            escrita.linha("Só o enviador falso é aceito neste incremento")
            return CODIGO_USO

    try:
        configuracao = ler_configuracao(lido)
    except ConfiguracaoInvalida as erro:
        escrita.linha(f"Configuração inválida: {erro}")
        return CODIGO_USO
    # Antes do banco e do Asaas: em produção o enviar não reserva nada enquanto um dos enviadores
    # for o falso. A parte 3 troca só a aceitação do enviador real; esta condição fica.
    if (
        comando == "enviar"
        and configuracao.ambiente is Ambiente.PRODUCAO
        and (type(enviador) is EnviadorFalso or type(enviador_email) is EnviadorEmailFalso)
    ):
        escrita.linha(ENVIAR_RECUSADO_EM_PRODUCAO)
        return CODIGO_USO
    try:
        engine = criar_engine(configuracao.url_banco)
    except ArgumentError:
        escrita.linha("Configuração inválida: VESPER_DATABASE_URL não é uma URL de banco válida")
        return CODIGO_USO

    api: ApiAsaas | None = None
    try:
        with engine.connect() as conexao:
            empresa_id = obter_empresa_id(conexao)
        if comando == "agendar":
            _agendar(engine, empresa_id, lido, relogio_em_uso, dormir, deve_parar, executar_planejar)
            return CODIGO_OK
        if comando == "autorizar-whatsapp":
            # Antes de perguntar: ninguém digita o número de um cliente inexistente ou sem celular.
            conferir_cliente_para_autorizar(engine, empresa_id, argumentos.asaas_id)
            try:
                celular = (_ler_celular_do_terminal if ler_celular is None else ler_celular)()
            except _SemTerminal:
                escrita.linha(SEM_TERMINAL)
                return CODIGO_USO
            except (EOFError, KeyboardInterrupt):
                escrita.linha(AUTORIZACAO_CANCELADA)
                return CODIGO_USO
            autorizado = autorizar_whatsapp(
                engine, empresa_id, argumentos.asaas_id, celular, relogio_em_uso.agora()
            )
            cliente = _texto(autorizado.asaas_id)
            quando = f"{autorizado.autorizado_em.astimezone(FUSO_SP):%Y-%m-%d %H:%M} ({FUSO_SP.key})"
            if autorizado.situacao is Situacao.MESMO_NUMERO:
                escrita.linha(
                    f"Cliente {cliente} já estava autorizado com este número desde {quando}; nada mudou",
                )
            elif autorizado.situacao is Situacao.OUTRO_NUMERO:
                escrita.linha(
                    f"Cliente {cliente} autorizado para WhatsApp em {quando}. Atenção: a autorização "
                    "anterior era de outro número e foi substituída",
                )
            else:
                escrita.linha(f"Cliente {cliente} autorizado para WhatsApp em {quando}")
            return CODIGO_OK
        if comando == "revogar-whatsapp":
            revogado = revogar_whatsapp(engine, empresa_id, argumentos.asaas_id)
            if revogado.mudou:
                escrita.linha(f"Autorização de WhatsApp do cliente {_texto(revogado.asaas_id)} revogada")
            else:
                escrita.linha(f"Cliente {_texto(revogado.asaas_id)} não estava autorizado; nada mudou")
            return CODIGO_OK

        if comando == "autorizar-email":
            # Antes de perguntar: ninguém digita o e-mail de um cliente inexistente ou sem e-mail aceito.
            conferir_cliente_para_autorizar_email(engine, empresa_id, argumentos.asaas_id)
            try:
                email = (_ler_email_do_terminal if ler_email is None else ler_email)()
            except _SemTerminal:
                escrita.linha(SEM_TERMINAL_EMAIL)
                return CODIGO_USO
            except (EOFError, KeyboardInterrupt):
                escrita.linha(AUTORIZACAO_CANCELADA)
                return CODIGO_USO
            autorizado_email = autorizar_email(
                engine, empresa_id, argumentos.asaas_id, email, relogio_em_uso.agora()
            )
            cliente = _texto(autorizado_email.asaas_id)
            quando = f"{autorizado_email.autorizado_em.astimezone(FUSO_SP):%Y-%m-%d %H:%M} ({FUSO_SP.key})"
            if autorizado_email.situacao is SituacaoEmail.MESMO_ENDERECO:
                escrita.linha(
                    f"Cliente {cliente} já estava autorizado com este e-mail desde {quando}; nada mudou",
                )
            elif autorizado_email.situacao is SituacaoEmail.OUTRO_ENDERECO:
                escrita.linha(
                    f"Cliente {cliente} autorizado para e-mail em {quando}. Atenção: a autorização "
                    "anterior era de outro e-mail e foi substituída",
                )
            else:
                escrita.linha(f"Cliente {cliente} autorizado para e-mail em {quando}")
            return CODIGO_OK
        if comando == "revogar-email":
            revogado_email = revogar_email(engine, empresa_id, argumentos.asaas_id)
            if revogado_email.mudou:
                escrita.linha(f"Autorização de e-mail do cliente {_texto(revogado_email.asaas_id)} revogada")
            else:
                escrita.linha(
                    f"Cliente {_texto(revogado_email.asaas_id)} não estava autorizado para e-mail; nada mudou",
                )
            return CODIGO_OK

        api = ApiAsaas(configuracao.asaas_url, configuracao.asaas_chave, transporte=transporte)
        if comando == "enviar":
            assert enviador is not None and enviador_email is not None
            hosts = HOSTS_DE_FATURA[configuracao.asaas_url]
            # Canal WhatsApp, com a própria proteção. Fora da janela no começo: nenhum canal roda.
            try:
                envio = enviar_lembretes(engine, api, enviador, relogio_em_uso, empresa_id, hosts)
            except ForaDaJanela as fora:
                escrita.linha(
                    f"Fora da janela de envio ({INICIO:%H:%M}–{FIM:%H:%M}, {FUSO_SP.key}): "
                    f"agora são {fora.agora_sp:%H:%M}. Nada foi enviado.",
                )
                return CODIGO_USO
            except Exception as erro:  # noqa: BLE001 — a barreira do canal: o e-mail roda igual
                _erro_no_canal("whatsapp", erro, escrita)
                falhou_whatsapp = True
            else:
                _imprimir_envio(envio, escrita)
                falhou_whatsapp = envio.houve_falha

            # Canal e-mail, com a própria proteção. A janela pode ter fechado entre os canais.
            escrita.linha("")
            try:
                envio_email = enviar_lembretes_email(
                    engine, api, enviador_email, relogio_em_uso, empresa_id, hosts, configuracao.email_remetente
                )
            except ForaDaJanela as fora:
                escrita.linha(
                    f"Fora da janela de envio ({INICIO:%H:%M}–{FIM:%H:%M}, {FUSO_SP.key}): "
                    f"agora são {fora.agora_sp:%H:%M}. Nenhum e-mail foi enviado.",
                )
                falhou_email = True
            except Exception as erro:  # noqa: BLE001 — a barreira do canal
                _erro_no_canal("email", erro, escrita)
                falhou_email = True
            else:
                _imprimir_envio_email(envio_email, escrita)
                falhou_email = envio_email.houve_falha
            return CODIGO_FALHA if falhou_whatsapp or falhou_email else CODIGO_OK

        relatorio = planejar(engine, api, relogio_em_uso, empresa_id)
    except CelularRecusado as recusa:
        escrita.linha(_RECUSA[recusa.motivo].format(cliente=_texto(recusa.asaas_id)))
        return CODIGO_USO
    except EmailRecusado as recusa:
        escrita.linha(_RECUSA_EMAIL[recusa.motivo].format(cliente=_texto(recusa.asaas_id)))
        return CODIGO_USO
    except ClienteNaoEncontrado as erro:
        escrita.linha(
            f"Cliente {_texto(erro.asaas_id)} não encontrado no banco: rode `vesper-cobranca planejar` antes",
        )
        return CODIGO_USO
    except EmpresaNaoEncontrada as erro:
        escrita.linha(f"Banco não preparado: {erro}")
        return CODIGO_USO
    except FalhaSincronizacao as falha:
        escrita.linha(f"Sincronização falhou (motivo={_texto(falha.motivo)}): nada foi planejado")
        return CODIGO_FALHA
    except OperationalError as erro:
        # Sem str(erro): não arriscar ecoar parâmetros de conexão.
        log.error("banco_indisponivel erro=%s", type(erro.orig or erro).__name__)
        escrita.linha(
            "Banco de dados indisponível: confira VESPER_DATABASE_URL e se o Postgres está no ar",
        )
        return CODIGO_FALHA
    except Exception as erro:  # noqa: BLE001 — última barreira
        _registrar_erro_inesperado(erro)
        consequencia = (
            "o que já foi enviado está registrado na tabela envios"
            if comando == "enviar"
            else "nada foi enviado"
        )
        escrita.linha(
            f"Erro inesperado ({type(erro).__name__}): execução interrompida; {consequencia}",
        )
        return CODIGO_FALHA
    finally:
        if api is not None:
            api.fechar()
        engine.dispose()

    _imprimir(relatorio, escrita)
    return CODIGO_FALHA_PARCIAL if relatorio.houve_falha else CODIGO_OK


_NOME_DO_CANAL = {"whatsapp": "WhatsApp", "email": "e-mail"}


def _erro_no_canal(canal: str, erro: Exception, escrita: _Saida) -> None:
    """A proteção de um canal do `enviar`: registra e mostra o erro, e o outro canal segue.

    Como a última barreira do `main`: sem str(erro) nem traceback (podem conter dados de clientes
    ou parâmetros de conexão); do erro inesperado, só tipo, arquivo, linha e função.
    """
    nome = _NOME_DO_CANAL[canal]
    if isinstance(erro, OperationalError):
        log.error("banco_indisponivel canal=%s erro=%s", canal, type(erro.orig or erro).__name__)
        escrita.linha(
            f"Banco de dados indisponível no canal {nome}: confira VESPER_DATABASE_URL e se o "
            "Postgres está no ar",
        )
        return
    arquivo, linha, funcao = local_do_erro(erro) or ("desconhecido", 0, "desconhecido")
    log.error(
        "erro_inesperado canal=%s tipo=%s arquivo=%s linha=%d funcao=%s",
        canal,
        type(erro).__name__,
        arquivo,
        linha,
        funcao,
    )
    escrita.linha(
        f"Erro inesperado no canal {nome} ({type(erro).__name__}): canal interrompido; o que já foi "
        "enviado está registrado na tabela envios",
    )


def _agendar(
    engine: Engine,
    empresa_id: int,
    ambiente: Mapping[str, str],
    relogio: Relogio,
    dormir: Callable[[int], None] | None,
    deve_parar: Callable[[], bool] | None,
    executar_planejar: Callable[[], int] | None,
) -> None:
    """O serviço agendador. Sem `deve_parar` injetado (produção), o SIGTERM pede para parar: o
    pedido vale entre as voltas, nunca no meio do `planejar`, e acorda o sono na hora.

    Sem `executar_planejar` injetado, o `planejar` roda num processo filho, com o ambiente e o
    stdout herdados (o log JSON do filho segue no mesmo fluxo, e uma falha dele não derruba o
    agendador), e com tempo máximo: passado `TEMPO_MAXIMO_DO_PLANEJAR_S`, o filho morre, as
    sessões dele no banco caem e o código é 124."""
    parar = threading.Event()
    if deve_parar is None:
        signal.signal(signal.SIGTERM, lambda _sinal, _quadro: parar.set())

    def dormir_ate_parar(segundos: int) -> None:
        parar.wait(segundos)

    rodar_o_agendador(
        relogio,
        dormir_ate_parar if dormir is None else dormir,
        parar.is_set if deve_parar is None else deve_parar,
        DiarioNoBanco(engine, empresa_id),
        executar_planejar
        if executar_planejar is not None
        else lambda: rodar_com_limite(
            ["vesper-cobranca", "planejar"],
            TEMPO_MAXIMO_DO_PLANEJAR_S,
            lambda nome: encerrar_sessoes(engine, nome),
            ambiente=ambiente,
        ),
    )


def _registrar_erro_inesperado(erro: BaseException) -> None:
    """Sem traceback nem str(erro): a mensagem pode conter dados de clientes ou da conexão. Só o
    tipo e o lugar (arquivo, linha, função) no código do projeto."""
    arquivo, linha, funcao = local_do_erro(erro) or ("desconhecido", 0, "desconhecido")
    log.error(
        "erro_inesperado tipo=%s arquivo=%s linha=%d funcao=%s",
        type(erro).__name__,
        arquivo,
        linha,
        funcao,
    )


def _migrar(ambiente: Mapping[str, str], escrita: _Saida, papel_do_sistema: str) -> int:
    """O passo das migrações: só como o dono, e só se o papel do sistema existe."""
    try:
        configuracao = ler_configuracao_do_banco(ambiente)
        engine = criar_engine(configuracao.url_banco)
    except ConfiguracaoInvalida as erro:
        escrita.linha(f"Configuração inválida: {erro}")
        return CODIGO_USO
    except ArgumentError:
        escrita.linha("Configuração inválida: VESPER_DATABASE_URL não é uma URL de banco válida")
        return CODIGO_USO
    try:
        with engine.connect() as conexao:
            papel, superusuario = conexao.execute(
                sa.text("SELECT current_user, rolsuper FROM pg_roles WHERE rolname = current_user")
            ).one()
            sistema_existe = conexao.execute(
                sa.text("SELECT count(*) FROM pg_roles WHERE rolname = :papel"), {"papel": papel_do_sistema}
            ).scalar_one()
        if superusuario or papel == papel_do_sistema:
            quem = "superusuário" if superusuario else "o papel do sistema"
            log.warning("migrar_recusado papel=%s", "superusuario" if superusuario else "sistema")
            escrita.linha(f"migrar recusado: rode como o dono (VESPER_DONO_URL), não como {quem}. Nada foi migrado")
            return CODIGO_USO
        if not sistema_existe:
            log.error("papel_do_sistema_ausente papel=%s", papel_do_sistema)
            escrita.linha(
                f"O papel do sistema {papel_do_sistema} não existe no banco: confira o init do Postgres. "
                "Nada foi migrado"
            )
            return CODIGO_FALHA
        alembic = Config("alembic.ini")  # o da pasta atual: /app na imagem
        alembic.set_main_option("sqlalchemy.url", configuracao.url_banco.replace("%", "%%"))
        command.upgrade(alembic, "head")
        with engine.begin() as conexao:
            revisao = conexao.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one()
            log.info("migracao_concluida revisao=%s", revisao)
            aplicar_permissoes(conexao, papel_do_sistema)
            aplicar_limites(conexao)
        log.info("permissoes_aplicadas papel=%s tabelas=%d", papel_do_sistema, len(PERMISSOES))
        log.info("limites_aplicados %s", " ".join(f"{nome}={valor}" for nome, valor in LIMITES.items()))
        escrita.linha(
            f"Migrações aplicadas até {revisao}; permissões do papel {papel_do_sistema} concedidas; "
            "limites do banco aplicados"
        )
        return CODIGO_OK
    except OperationalError as erro:
        log.error("banco_indisponivel erro=%s", type(erro.orig or erro).__name__)
        # O psycopg não dá o SQLSTATE da recusa do login (medido): a mesma linha cobre os dois.
        escrita.linha(
            "Banco de dados indisponível ou login recusado: confira VESPER_DATABASE_URL e se o Postgres está "
            "no ar. No primeiro deploy, confira o init do Postgres (runbook da produção, passo 9)"
        )
        return CODIGO_FALHA
    except Exception as erro:  # noqa: BLE001 — última barreira do migrar
        _registrar_erro_inesperado(erro)
        escrita.linha(f"Erro inesperado ({type(erro).__name__}): migração interrompida")
        return CODIGO_FALHA
    finally:
        engine.dispose()


def _segredos_do_banco(escrita: _Saida, sortear: Callable[[], SegredosDoBanco]) -> int:
    """As linhas do painel, só em texto: em JSON as senhas iriam ao log de produção."""
    if escrita.modo is not Modo.TEXTO:
        escrita.linha(SEGREDOS_FORA_DO_SANDBOX)
        return CODIGO_USO
    for linha in linhas_para_o_painel(sortear()):
        escrita.linha(linha)
    return CODIGO_OK


def _uso_invalido(tipo: str, analisador: argparse.ArgumentParser, escrita: _Saida) -> int:
    escrita.linha(f"Uso inválido: {tipo}")
    escrita.linha(analisador.format_usage().rstrip())
    return CODIGO_USO


def _ler_celular_do_terminal() -> str:
    """Lê o celular sem eco: o número não aparece na tela nem fica no histórico do terminal.

    Só num terminal interativo: entrada redirecionada (`echo … | vesper-cobranca …`) deixaria o
    número no histórico do shell, e o getpass, sem terminal, leria a entrada com aviso.
    """
    if sys.stdin is None or not sys.stdin.isatty():
        raise _SemTerminal
    return getpass.getpass(PERGUNTA_CELULAR)


def _ler_email_do_terminal() -> str:
    """Lê o e-mail sem eco, como o celular: só num terminal interativo, nunca por pipe."""
    if sys.stdin is None or not sys.stdin.isatty():
        raise _SemTerminal
    return getpass.getpass(PERGUNTA_EMAIL)


def _texto(valor: str | None) -> str:
    """Camada do valor: espaços juntos e cada caractere barrado como `?`; `-` se ausente ou vazio."""
    return para_terminal(valor or "") or "-"


def _escrever(destino: TextIO, linha: str) -> None:
    """Único ponto de escrita no terminal (guarda da linha): nada sai sem a marcação.

    Um teste lê este módulo pela AST e falha com qualquer `print` ou `.write` fora daqui.
    """
    destino.write(marcar_para_terminal(linha) + "\n")


def _imprimir(relatorio: RelatorioDoDia, saida: _Saida) -> None:
    if saida.modo is Modo.JSON:
        _imprimir_em_json(relatorio, saida)
        return
    linhas = [
        f"Lembretes planejados para {relatorio.hoje.isoformat()} ({FUSO_SP.key}) — nada foi enviado"
    ]
    for item in relatorio.lista_do_dia:
        linhas.append(
            " | ".join(
                (
                    _texto(item.cobranca_asaas_id),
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
    for linha in linhas:
        saida.linha(linha)


def _imprimir_em_json(relatorio: RelatorioDoDia, saida: _Saida) -> None:
    """O relatório do `planejar` em produção: ids, datas, etapa e canal. Nunca nome nem valor."""
    for item in relatorio.lista_do_dia:
        saida.evento(
            "lembrete_do_dia",
            cobranca=item.cobranca_asaas_id,
            vencimento=item.vencimento.isoformat(),
            etapa=item.etapa.value,
            canal=item.canal.value,
            novo=item.novo,
        )
    for nao in relatorio.nao_planejadas:
        saida.evento("nao_planejada", cobranca=nao.cobranca_asaas_id, motivo=nao.motivo, detalhe=nao.detalhe)
    saida.evento(
        "resumo_do_planejar",
        data=relatorio.hoje.isoformat(),
        na_lista=len(relatorio.lista_do_dia),
        novos=sum(1 for item in relatorio.lista_do_dia if item.novo),
        cancelados=relatorio.cancelados,
        nao_planejadas=len(relatorio.nao_planejadas),
        falha=relatorio.houve_falha,
    )


def _sem_forma_json(saida: _Saida) -> None:
    """O relatório do `enviar` tem prévia da mensagem: em JSON, recusa em vez de imprimir o texto.
    Em produção o `enviar` recusa antes; a forma JSON do relatório fica para a parte 3."""
    if saida.modo is not Modo.TEXTO:
        raise RuntimeError("o relatório do enviar não tem forma JSON nesta parte")


def _imprimir_envio(relatorio: RelatorioDeEnvio, saida: _Saida) -> None:
    """Saída do `enviar` (o cabeçalho ENVIO FALSO já saiu). Nunca o telefone; o link só na prévia."""
    _sem_forma_json(saida)
    linhas = [f"Lembretes de WhatsApp de {relatorio.hoje.isoformat()} ({FUSO_SP.key})", "", "Enviados"]
    for enviado in relatorio.enviados:
        linhas.append(
            " | ".join(
                (
                    str(enviado.lembrete_id),
                    _texto(enviado.cobranca_asaas_id),
                    enviado.etapa.value,
                    enviado.modelo,
                    _texto(enviado.id_provedor),
                )
            )
        )
        linhas += [f"    {linha}" for linha in enviado.previa.splitlines()]
    if not relatorio.enviados:
        linhas.append("(nenhum)")

    linhas += ["", "Não enviados"]
    for nao in relatorio.nao_enviados:
        linhas.append(
            " | ".join(
                (
                    str(nao.lembrete_id),
                    _texto(nao.cobranca_asaas_id),
                    nao.etapa.value,
                    nao.motivo,
                    _texto(nao.detalhe),
                )
            )
        )
    if not relatorio.nao_enviados:
        linhas.append("(nenhum)")

    linhas += [
        "",
        f"Resumo: {len(relatorio.enviados)} enviados, {len(relatorio.nao_enviados)} não enviados",
    ]
    for linha in linhas:
        saida.linha(linha)


def configurar_log(fluxo: TextIO | None = None, modo: Modo = Modo.TEXTO) -> logging.Handler:
    """Log em `fluxo`, nível INFO; httpx só a partir de WARNING.

    Em `TEXTO`, `evento chave=valor`, no stderr por padrão. Em `JSON` (produção), uma linha JSON
    por registro, sem traceback, no stdout por padrão: o mesmo fluxo da saída do comando, que o
    painel lê. Os dois formatadores saneiam a mensagem inteira: cada caractere barrado vira escape
    (`\\u202e`) e a barra invertida sai dobrada, então texto vindo de fora nunca forja nem parte
    uma linha de log.
    """
    if modo is Modo.JSON:
        handler = logging.StreamHandler(sys.stdout if fluxo is None else fluxo)
        handler.setFormatter(FormatoDeLogJson())
    else:
        handler = logging.StreamHandler(sys.stderr if fluxo is None else fluxo)
        handler.setFormatter(FormatoDeLogSaneado("%(asctime)s %(levelname)s %(name)s %(message)s"))
    raiz = logging.getLogger()
    raiz.addHandler(handler)
    raiz.setLevel(logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return handler


def executar() -> None:
    """Ponto de entrada do console script. Único lugar que lê o .env e configura o logging."""
    load_dotenv(find_dotenv(usecwd=True))
    configurar_log(modo=modo_de_saida(os.environ))
    sys.exit(main())


def _imprimir_envio_email(relatorio: RelatorioDeEnvioEmail, saida: _Saida) -> None:
    """Seção do e-mail no `enviar`. Sem prévia, sem endereço, sem nome e sem remetente: só ids."""
    _sem_forma_json(saida)
    linhas = [f"Lembretes de e-mail de {relatorio.hoje.isoformat()} ({FUSO_SP.key})", "", "Enviados"]
    for enviado in relatorio.enviados:
        linhas.append(
            " | ".join(
                (
                    str(enviado.lembrete_id),
                    _texto(enviado.cobranca_asaas_id),
                    enviado.etapa.value,
                    enviado.modelo,
                    _texto(enviado.id_provedor),
                )
            )
        )
    if not relatorio.enviados:
        linhas.append("(nenhum)")

    linhas += ["", "Não enviados"]
    for nao in relatorio.nao_enviados:
        linhas.append(
            " | ".join(
                (
                    str(nao.lembrete_id),
                    _texto(nao.cobranca_asaas_id),
                    nao.etapa.value,
                    nao.motivo,
                    _texto(nao.detalhe),
                )
            )
        )
    if not relatorio.nao_enviados:
        linhas.append("(nenhum)")

    linhas += [
        "",
        f"Resumo: {len(relatorio.enviados)} enviados, {len(relatorio.nao_enviados)} não enviados",
    ]
    for linha in linhas:
        saida.linha(linha)
