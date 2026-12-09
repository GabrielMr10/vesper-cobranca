"""Asaas falso para os testes: um httpx.MockTransport com estado em memória.

Os corpos seguem a forma documentada (tests/fakes/respostas/*.json, copiados da referência
oficial em 2026-12-08 com dados fictícios). Isso é HIPÓTESE sobre a API real, não gravação:
está declarado nos vãos do relatório.

Valores monetários saem como número JSON a partir do texto (Decimal), nunca via float.
"""

import copy
import json
import re
import threading
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

import httpx

RESPOSTAS = Path(__file__).parent / "respostas"
PREFIXO = "/v3"

Rota = Literal["clientes", "cobrancas", "cobranca"]
TipoFalha = Literal[
    "timeout",
    "erro_de_rede",
    "http_500",
    "http_401",
    "http_429",
    "json_malformado",
    "hasmore_sem_dados",
    "envelope_invalido",
]

_MARCA = "@@NUMERO@@"


def _carregar_modelo(nome: str) -> dict[str, Any]:
    texto = (RESPOSTAS / nome).read_text(encoding="utf-8")
    return json.loads(texto, parse_float=Decimal)


def _para_json(objeto: Any) -> bytes:
    """json.dumps que emite Decimal como número JSON literal (sem passar por float)."""

    def marcar(valor: Any) -> Any:
        if isinstance(valor, Decimal):
            return f"{_MARCA}{valor}{_MARCA}"
        if isinstance(valor, dict):
            return {chave: marcar(v) for chave, v in valor.items()}
        if isinstance(valor, list):
            return [marcar(v) for v in valor]
        return valor

    texto = json.dumps(marcar(objeto), ensure_ascii=False)
    texto = re.sub(f'"{_MARCA}([^"]+){_MARCA}"', r"\1", texto)
    return texto.encode("utf-8")


def _erro(status: int, codigo: str, descricao: str) -> httpx.Response:
    corpo = {"errors": [{"code": codigo, "description": descricao}]}
    return httpx.Response(status, content=_para_json(corpo), headers={"Content-Type": "application/json"})


class FakeAsaas:
    def __init__(self) -> None:
        self._clientes: dict[str, dict[str, Any]] = {}
        self._cobrancas: dict[str, dict[str, Any]] = {}
        self._removidas: set[str] = set()
        self._falhas: list[dict[str, Any]] = []
        self._chamadas: dict[tuple[str, str | None], int] = {}
        self._trava = threading.Lock()
        self.requisicoes: list[httpx.Request] = []  # só as de rota conhecida
        self.recebidas: list[httpx.Request] = []  # tudo o que chegou, antes do roteamento
        self.ao_consultar_cobranca: Callable[[str], None] | None = None
        self.ao_listar: Callable[[Rota, int], None] | None = None

    # ---- estado ----------------------------------------------------------------------------
    def adicionar_cliente(
        self,
        asaas_id: str,
        nome: str = "Cliente Teste",
        telefone: str | None = "11999990000",
        email: str | None = "cliente@example.com",
    ) -> None:
        registro = _carregar_modelo("cliente.json")
        registro.update(id=asaas_id, name=nome, mobilePhone=telefone, email=email)
        with self._trava:
            self._clientes[asaas_id] = registro

    def adicionar_cobranca(
        self,
        asaas_id: str,
        cliente: str,
        vencimento: date,
        status: str | None = "PENDING",
        valor: str = "100.00",
        apagada: bool = False,
        **extras: Any,
    ) -> None:
        registro = _carregar_modelo("cobranca.json")
        registro.update(
            id=asaas_id,
            customer=cliente,
            value=Decimal(valor),
            dueDate=vencimento.isoformat(),
            originalDueDate=vencimento.isoformat(),
            status=status,
            deleted=apagada,
        )
        if status is None:
            del registro["status"]
        registro.update(extras)
        with self._trava:
            self._cobrancas[asaas_id] = registro

    def alterar_cobranca(self, asaas_id: str, **campos: Any) -> None:
        with self._trava:
            self._cobrancas[asaas_id].update(campos)

    def remover_cliente(self, asaas_id: str) -> None:
        """Some da listagem de clientes (cliente apagado no Asaas)."""
        with self._trava:
            del self._clientes[asaas_id]

    def remover_cobranca(self, asaas_id: str) -> None:
        with self._trava:
            self._removidas.add(asaas_id)

    def falhar(
        self,
        rota: Rota,
        tipo: TipoFalha,
        *,
        na_chamada: int = 1,
        cobranca_id: str | None = None,
    ) -> None:
        with self._trava:
            self._falhas.append(
                {"rota": rota, "tipo": tipo, "na_chamada": na_chamada, "cobranca_id": cobranca_id}
            )

    def transporte(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._responder)

    # ---- servidor --------------------------------------------------------------------------
    def _responder(self, request: httpx.Request) -> httpx.Response:
        with self._trava:
            self.recebidas.append(request)
        caminho = request.url.path
        if not caminho.startswith(PREFIXO + "/"):
            return _erro(404, "not_found", "endpoint inexistente")
        partes = caminho[len(PREFIXO) + 1 :].split("/")

        if request.method == "GET" and partes == ["customers"]:
            rota: Rota = "clientes"
            alvo = None
        elif request.method == "GET" and partes == ["payments"]:
            rota = "cobrancas"
            alvo = None
        elif request.method == "GET" and len(partes) == 2 and partes[0] == "payments":
            rota = "cobranca"
            alvo = partes[1]
        else:
            return _erro(404, "not_found", "endpoint inexistente no fake")

        # Ganchos fora da trava: podem bloquear (barreira) ou alterar o estado.
        if alvo is not None and self.ao_consultar_cobranca is not None:
            self.ao_consultar_cobranca(alvo)

        with self._trava:
            self.requisicoes.append(request)
            chamada = self._contar(rota, alvo)
        if rota != "cobranca" and self.ao_listar is not None:
            self.ao_listar(rota, chamada)

        with self._trava:
            falha = self._falha_para(rota, alvo, chamada)
            if falha is not None:
                return self._produzir_falha(falha, request)
            if rota == "clientes":
                return self._listar(list(self._clientes.values()), request)
            if rota == "cobrancas":
                return self._listar(self._cobrancas_filtradas(request), request)
            return self._obter_cobranca(alvo)

    def _contar(self, rota: str, alvo: str | None) -> int:
        chave = (rota, alvo)
        self._chamadas[chave] = self._chamadas.get(chave, 0) + 1
        return self._chamadas[chave]

    def _falha_para(self, rota: str, alvo: str | None, chamada: int) -> dict[str, Any] | None:
        for falha in self._falhas:
            if falha["rota"] != rota or falha["na_chamada"] != chamada:
                continue
            if falha["cobranca_id"] is not None and falha["cobranca_id"] != alvo:
                continue
            return falha
        return None

    def _produzir_falha(self, falha: dict[str, Any], request: httpx.Request) -> httpx.Response:
        tipo = falha["tipo"]
        if tipo == "timeout":
            raise httpx.ReadTimeout("tempo esgotado (simulado)", request=request)
        if tipo == "erro_de_rede":
            raise httpx.ConnectError("conexão recusada (simulado)", request=request)
        if tipo == "http_500":
            return _erro(500, "internal_error", "Erro interno (simulado)")
        if tipo == "http_401":
            return _erro(401, "invalid_access_token", "Chave de API inválida (simulado)")
        if tipo == "http_429":
            return _erro(429, "rate_limit_exceeded", "Limite de requisições atingido (simulado)")
        if tipo == "json_malformado":
            return httpx.Response(200, content=b'{"object": "list", "data": [{"id": ')
        if tipo == "hasmore_sem_dados":
            corpo = {"object": "list", "hasMore": True, "totalCount": 999, "limit": 100,
                     "offset": 0, "data": []}
            return httpx.Response(200, content=_para_json(corpo))
        if tipo == "envelope_invalido":
            return httpx.Response(200, content=_para_json({"object": "list", "itens": []}))
        raise AssertionError(f"tipo de falha desconhecido no fake: {tipo}")

    def _cobrancas_filtradas(self, request: httpx.Request) -> list[dict[str, Any]]:
        de = request.url.params.get("dueDate[ge]")
        ate = request.url.params.get("dueDate[le]")
        resultado = []
        for registro in self._cobrancas.values():
            # Hipótese: a listagem não devolve cobranças removidas.
            if registro.get("deleted") is True or registro["id"] in self._removidas:
                continue
            vencimento = registro.get("dueDate")
            if isinstance(vencimento, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", vencimento):
                if de is not None and vencimento < de:
                    continue
                if ate is not None and vencimento > ate:
                    continue
            resultado.append(registro)
        return resultado

    def _listar(self, registros: list[dict[str, Any]], request: httpx.Request) -> httpx.Response:
        ordenados = sorted(registros, key=lambda r: str(r.get("id")))
        offset = int(request.url.params.get("offset", "0"))
        limite = int(request.url.params.get("limit", "10"))
        pagina = ordenados[offset : offset + limite]
        corpo = {
            "object": "list",
            "hasMore": offset + limite < len(ordenados),
            "totalCount": len(ordenados),
            "limit": limite,
            "offset": offset,
            "data": copy.deepcopy(pagina),
        }
        return httpx.Response(200, content=_para_json(corpo), headers={"Content-Type": "application/json"})

    def _obter_cobranca(self, asaas_id: str | None) -> httpx.Response:
        if asaas_id not in self._cobrancas or asaas_id in self._removidas:
            return _erro(404, "not_found", "Cobrança não encontrada")
        corpo = copy.deepcopy(self._cobrancas[asaas_id])
        return httpx.Response(200, content=_para_json(corpo), headers={"Content-Type": "application/json"})
