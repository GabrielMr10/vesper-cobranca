"""P4 — teste MANUAL contra o sandbox do Asaas (rede real e escrita autorizada). Fora do CI.

Rodar:  docker compose up -d --wait
        uv run pytest -m sandbox tests/sandbox -v -s
A chave vem de ASAAS_API_KEY (ambiente ou .env, lido por este processo). Sem chave o teste FALHA
(nunca é pulado). O resultado, incluindo a limpeza, vai para provas/saidas/sandbox.txt.
"""

import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from dotenv import find_dotenv, load_dotenv

from tests.sandbox.escrita_sandbox import PREFIXO, EscritaSandbox, gerar_cpf_ficticio
from vesper_cobranca.asaas.api import ApiAsaas
from vesper_cobranca.config import URL_SANDBOX, Ambiente, ConfiguracaoInvalida, Segredo, ler_configuracao
from vesper_cobranca.planejamento import planejar
from vesper_cobranca.regra import Canal, Etapa
from vesper_cobranca.relogio import RelogioDoSistema, hoje_em_sao_paulo

pytestmark = pytest.mark.sandbox

SAIDA = Path(__file__).resolve().parents[2] / "provas" / "saidas" / "sandbox.txt"
VALOR_CENTAVOS = 12990


def _chave_do_sandbox() -> Segredo:
    load_dotenv(find_dotenv(usecwd=True))
    # As mesmas conferências do programa: VESPER_AMBIENTE=sandbox, sem ASAAS_BASE_URL e a chave com o
    # prefixo do sandbox. A mensagem do erro nunca repete valor recebido.
    try:
        configuracao = ler_configuracao(os.environ)
    except ConfiguracaoInvalida as erro:
        pytest.fail(
            f"{erro}. Ajuste o .env (modelo em .env.exemplo), com a chave do SANDBOX do Asaas, e rode "
            "de novo. Este teste nunca é pulado.",
            pytrace=False,
        )
    if configuracao.ambiente is not Ambiente.SANDBOX:
        pytest.fail("VESPER_AMBIENTE precisa ser sandbox neste teste", pytrace=False)
    return configuracao.asaas_chave


class TransporteQueConta(httpx.BaseTransport):
    """Transporte real que só anota método, caminho e offset (nunca cabeçalhos)."""

    def __init__(self) -> None:
        self._real = httpx.HTTPTransport()
        self.requisicoes: list[tuple[str, str, str | None]] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requisicoes.append((request.method, request.url.path, request.url.params.get("offset")))
        return self._real.handle_request(request)

    def close(self) -> None:
        self._real.close()


class LeitorQuePagaAntesDeConsultar:
    """Leitor de verdade; antes da consulta de reconfirmação da cobrança-alvo, paga-a no sandbox."""

    def __init__(self, api: ApiAsaas, escrita: EscritaSandbox, alvo: str) -> None:
        self._api = api
        self._escrita = escrita
        self._alvo = alvo
        self.pagou = False

    def listar_clientes(self):
        return self._api.listar_clientes()

    def listar_cobrancas(self, vencimento_de, vencimento_ate):
        return self._api.listar_cobrancas(vencimento_de, vencimento_ate)

    def obter_cobranca(self, asaas_id: str):
        if asaas_id == self._alvo and not self.pagou:
            self._escrita.confirmar_pagamento(asaas_id)
            self.pagou = True
        return self._api.obter_cobranca(asaas_id)


@pytest.fixture(scope="module")
def cenario():
    chave = _chave_do_sandbox()
    escrita = EscritaSandbox(URL_SANDBOX, chave)
    hoje = hoje_em_sao_paulo(RelogioDoSistema().agora())
    marca = uuid.uuid4().hex[:8]
    registro = [
        "P4 — teste manual contra o sandbox do Asaas",
        f"executado em (UTC): {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        f"hoje em America/Sao_Paulo: {hoje.isoformat()}",
        "",
    ]
    cliente_id: str | None = None
    cobrancas: dict[str, str] = {}
    try:
        try:
            cliente_id = escrita.criar_cliente(
                f"{PREFIXO} {marca}", gerar_cpf_ficticio(), f"teste-vesper-{marca}@example.com", "11900000000"
            )
            registro.append(f"criado: cliente {PREFIXO} {marca} ({cliente_id}), notificationDisabled=true")
            for nome, vencimento in (("A", hoje + timedelta(days=3)), ("B", hoje + timedelta(days=3)), ("C", hoje)):
                cobrancas[nome] = escrita.criar_cobranca(cliente_id, vencimento, VALOR_CENTAVOS)
                registro.append(f"criada: cobrança {nome} ({cobrancas[nome]}) vencimento {vencimento.isoformat()}")
        except Exception as erro:
            registro.append(f"ERRO ao criar o cenário: {erro}")
            raise
        yield {
            "escrita": escrita,
            "chave": chave,
            "hoje": hoje,
            "cliente": cliente_id,
            "cobrancas": dict(cobrancas),
            "registro": registro,
        }
    finally:
        registro += ["", "Limpeza (sempre executada, mesmo se o teste falhar):"]
        for nome, cobranca_id in cobrancas.items():
            try:
                ok = escrita.apagar_cobranca(cobranca_id)
            except Exception as erro:  # noqa: BLE001 — a limpeza segue para os próximos
                escrita.erros[f"apagar_cobranca {cobranca_id}"] = type(erro).__name__
                ok = False
            erro = "" if ok else f" — {escrita.erros.get(f'apagar_cobranca {cobranca_id}', '?')}"
            registro.append(f"  cobrança {nome} ({cobranca_id}): {'apagada' if ok else 'NÃO apagada'}{erro}")
        if cliente_id is not None:
            try:
                ok = escrita.apagar_cliente(cliente_id)
            except Exception as erro:  # noqa: BLE001
                escrita.erros[f"apagar_cliente {cliente_id}"] = type(erro).__name__
                ok = False
            erro = "" if ok else f" — {escrita.erros.get(f'apagar_cliente {cliente_id}', '?')}"
            registro.append(f"  cliente ({cliente_id}): {'apagado' if ok else 'NÃO apagado'}{erro}")
        escrita.fechar()
        SAIDA.parent.mkdir(parents=True, exist_ok=True)
        SAIDA.write_text("\n".join(registro) + "\n", encoding="utf-8", newline="\n")
        print("\n".join(registro))


def test_sandbox_ponta_a_ponta(cenario, banco, vesper_id, caplog, capsys):
    caplog.set_level(logging.DEBUG)  # httpx e httpcore em DEBUG: a chave não pode aparecer
    escrita: EscritaSandbox = cenario["escrita"]
    ids: dict[str, str] = cenario["cobrancas"]
    registro: list[str] = cenario["registro"]

    assert escrita.ler_cliente(cenario["cliente"])["notificationDisabled"] is True

    contador = TransporteQueConta()
    api = ApiAsaas(URL_SANDBOX, cenario["chave"], transporte=contador, tamanho_pagina=2)
    leitor = LeitorQuePagaAntesDeConsultar(api, escrita, ids["B"])
    try:
        relatorio = planejar(banco, leitor, RelogioDoSistema(), vesper_id)
    finally:
        api.fechar()

    nossos = set(ids.values())
    lista = sorted(
        (linha.cobranca_asaas_id, linha.etapa, linha.canal)
        for linha in relatorio.lista_do_dia
        if linha.cobranca_asaas_id in nossos
    )
    nao_planejadas = [n for n in relatorio.nao_planejadas if n.cobranca_asaas_id in nossos]
    paginas_de_cobrancas = [
        offset for metodo, caminho, offset in contador.requisicoes if (metodo, caminho) == ("GET", "/v3/payments")
    ]
    paginas_de_clientes = [
        offset for metodo, caminho, offset in contador.requisicoes if (metodo, caminho) == ("GET", "/v3/customers")
    ]
    nome = {v: k for k, v in ids.items()}
    registro += [
        "",
        "Planejamento (filtrado pelas nossas cobranças):",
        *(f"  na lista: {nome[c]} {etapa.value} {canal.value}" for c, etapa, canal in lista),
        *(f"  não planejada: {nome[n.cobranca_asaas_id]} {n.motivo} {n.detalhe}" for n in nao_planejadas),
        f"  B paga pelo endpoint do sandbox antes da reconfirmação: {leitor.pagou}",
        f"  páginas de cobranças lidas (tamanho 2): {len(paginas_de_cobrancas)} offsets={paginas_de_cobrancas}",
        f"  páginas de clientes lidas (tamanho 2): {len(paginas_de_clientes)}",
        f"  requisições ao Asaas: {len(contador.requisicoes)}, todas GET: "
        f"{all(m == 'GET' for m, _, _ in contador.requisicoes)}",
    ]

    capturado = capsys.readouterr()
    chave = cenario["chave"].revelar()
    vazou = any(chave in texto for texto in (caplog.text, capturado.out, capturado.err))
    registro.append(f"  chave apareceu em log/saída (DEBUG httpx/httpcore): {vazou}")

    assert relatorio.hoje == cenario["hoje"]
    assert lista == sorted(
        [
            (ids["A"], Etapa.D_MENOS_3, Canal.EMAIL),
            (ids["A"], Etapa.D_MENOS_3, Canal.WHATSAPP),
            (ids["C"], Etapa.D0, Canal.EMAIL),
            (ids["C"], Etapa.D0, Canal.WHATSAPP),
        ]
    )
    assert [(n.cobranca_asaas_id, n.motivo) for n in nao_planejadas] == [(ids["B"], "paga_na_checagem")]
    assert leitor.pagou
    assert len(paginas_de_cobrancas) > 1
    assert all(m == "GET" for m, _, _ in contador.requisicoes)
    assert not vazou, "a chave do Asaas apareceu em log ou saída"
