"""Leitor HTTP do Asaas: somente GET, somente as duas URLs da constante, sem retry, falhas tipadas.

A chave vai no header `access_token` (nunca na URL) e não é registrada em log.
Corpo lido com `json_sem_float` (valores monetários como Decimal).
"""

from collections.abc import Callable
from datetime import date
from typing import Any, Protocol, TypeVar
from urllib.parse import quote

import httpx

from vesper_cobranca.asaas.erros import CobrancaNaoEncontrada, FalhaAsaas, IdForaDoFormato
from vesper_cobranca.asaas.ids import id_de_cliente_valido, id_de_cobranca_valido
from vesper_cobranca.asaas.modelos import (
    ClienteAsaas,
    CobrancaAsaas,
    Listagem,
    RegistroInvalido,
    Rejeitado,
    cliente_de_json,
    cobranca_de_json,
)
from vesper_cobranca.config import URL_DO_ASAAS, ConfiguracaoInvalida, Segredo
from vesper_cobranca.dinheiro import json_sem_float

USER_AGENT = "vesper-cobranca/0.1"
# Só as URLs que o ambiente escolhe (sandbox e produção), nunca texto livre.
URLS_PERMITIDAS = frozenset(URL_DO_ASAAS.values())
LIMITE_DE_PAGINA_DO_ASAAS = 100

T = TypeVar("T")


class LeitorAsaas(Protocol):
    def listar_clientes(self) -> Listagem[ClienteAsaas]: ...

    def listar_cobrancas(self, vencimento_de: date, vencimento_ate: date) -> Listagem[CobrancaAsaas]: ...

    def obter_cobranca(self, asaas_id: str) -> CobrancaAsaas: ...


class ApiAsaas(LeitorAsaas):
    def __init__(
        self,
        url_base: str,
        chave: Segredo,
        *,
        transporte: httpx.BaseTransport | None = None,
        tamanho_pagina: int = LIMITE_DE_PAGINA_DO_ASAAS,
        timeout_s: int = 10,
    ) -> None:
        url = url_base.rstrip("/")
        if url not in URLS_PERMITIDAS:
            raise ConfiguracaoInvalida("só as URLs do Asaas de sandbox e de produção são permitidas")
        if not 1 <= tamanho_pagina <= LIMITE_DE_PAGINA_DO_ASAAS:
            raise ValueError("tamanho_pagina deve estar entre 1 e 100")
        self._tamanho_pagina = tamanho_pagina
        self._http = httpx.Client(
            base_url=url,
            headers={
                "access_token": chave.revelar(),
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
            },
            timeout=httpx.Timeout(timeout_s),
            transport=transporte,
            follow_redirects=False,
        )

    def fechar(self) -> None:
        self._http.close()

    # ---- leitura ---------------------------------------------------------------------------
    def listar_clientes(self) -> Listagem[ClienteAsaas]:
        return self._listar("customers", {}, cliente_de_json, id_de_cliente_valido)

    def listar_cobrancas(self, vencimento_de: date, vencimento_ate: date) -> Listagem[CobrancaAsaas]:
        filtros = {
            "dueDate[ge]": vencimento_de.isoformat(),
            "dueDate[le]": vencimento_ate.isoformat(),
        }
        return self._listar("payments", filtros, cobranca_de_json, id_de_cobranca_valido)

    def obter_cobranca(self, asaas_id: str) -> CobrancaAsaas:
        # Primeira camada, o mais perto da URL: id fora do formato não gera requisição. Vale para
        # o `planejar` e para o `enviar`, que lê do banco lembretes de linhas antigas.
        if not id_de_cobranca_valido(asaas_id):
            raise IdForaDoFormato()
        # Segunda camada, independente da primeira: o id vai codificado como um segmento.
        caminho = f"payments/{segmento_de_caminho(asaas_id)}"
        try:
            corpo = self._get(caminho, {})
        except FalhaAsaas as falha:
            if falha.motivo == "http_404":
                raise CobrancaNaoEncontrada() from None
            raise
        try:
            return cobranca_de_json(corpo)
        except RegistroInvalido:
            raise FalhaAsaas("resposta_invalida") from None

    # ---- internos --------------------------------------------------------------------------
    def _get(self, caminho: str, parametros: dict[str, Any]) -> Any:
        try:
            resposta = self._http.get(caminho, params=parametros)
        except httpx.TimeoutException:
            raise FalhaAsaas("timeout") from None
        except httpx.TransportError:
            raise FalhaAsaas("erro_de_rede") from None
        if resposta.status_code != 200:
            raise FalhaAsaas(f"http_{resposta.status_code}")
        try:
            return json_sem_float(resposta.content)
        except ValueError:
            raise FalhaAsaas("json_malformado") from None

    def _listar(
        self,
        caminho: str,
        filtros: dict[str, str],
        converter: Callable[[Any], T],
        id_valido: Callable[[object], bool],
    ) -> Listagem[T]:
        itens: list[T] = []
        rejeitados: list[Rejeitado] = []
        vistos: set[str] = set()
        ids_brutos_vistos: set[str] = set()
        offset = 0
        while True:
            corpo = self._get(caminho, {**filtros, "offset": offset, "limit": self._tamanho_pagina})
            if (
                not isinstance(corpo, dict)
                or not isinstance(corpo.get("data"), list)
                or not isinstance(corpo.get("hasMore"), bool)
            ):
                raise FalhaAsaas("resposta_invalida")
            pagina = corpo["data"]
            # O progresso da paginação usa o id bruto, só em memória: uma página inteira de ids
            # fora do formato não é "paginação que não avança". Ele nunca é impresso.
            ids_da_pagina = {i for i in map(_id_do_registro, pagina) if i is not None}
            progrediu = not ids_da_pagina <= ids_brutos_vistos
            ids_brutos_vistos |= ids_da_pagina
            for registro in pagina:
                try:
                    item = converter(registro)
                except RegistroInvalido as erro:
                    # O `Rejeitado` vai para o terminal e para o log: só leva um id no formato.
                    bruto = _id_do_registro(registro)
                    rejeitados.append(Rejeitado(bruto if id_valido(bruto) else None, str(erro)))
                    continue
                asaas_id = item.asaas_id  # type: ignore[attr-defined]
                if asaas_id in vistos:
                    continue
                vistos.add(asaas_id)
                itens.append(item)
            if not corpo["hasMore"]:
                return Listagem(tuple(itens), tuple(rejeitados))
            if not pagina or not progrediu:
                # hasMore=true sem registro novo (vazia ou repetida): servidor ignorando o offset;
                # seguir seria laço infinito gastando a cota de requisições da conta.
                raise FalhaAsaas("paginacao_inconsistente")
            offset += len(pagina)


def segmento_de_caminho(valor: str) -> str:
    """Segunda camada: o valor como UM segmento de caminho, com tudo codificado (`safe=""`).

    Vale mesmo para um id já validado. Três valores a codificação não segura, porque o `quote`
    não mexe em ponto e o httpx resolve o segmento: vazio, `.` e `..` sairiam como
    `/v3/payments/`, `/v3/payments` e `/v3`. Eles são recusados aqui, e também o valor que o
    UTF-8 não codifica (surrogate isolado). A exceção não leva o valor.
    """
    try:
        segmento = quote(valor, safe="")
    except UnicodeEncodeError:
        raise IdForaDoFormato() from None
    if segmento in ("", ".", ".."):
        raise IdForaDoFormato()
    return segmento


def _id_do_registro(registro: Any) -> str | None:
    if isinstance(registro, dict) and isinstance(registro.get("id"), str):
        return registro["id"]
    return None
