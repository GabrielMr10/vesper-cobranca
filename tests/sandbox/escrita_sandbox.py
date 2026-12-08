"""Escrita no SANDBOX do Asaas, só para o teste manual marcado `sandbox` (P4). Nunca em produção.

Travas (autorização do dono do produto):
- só o endereço do sandbox;
- pagar só pelo endpoint "(Apenas sandbox) Confirmar o pagamento"; "receber em dinheiro"
  (receiveInCash) é recusado antes de qualquer requisição;
- dados fictícios com prefixo TESTE-VESPER e notificações do Asaas desligadas no cliente;
- quem cria apaga (o teste chama apagar_* em `finally` e registra o resultado).
"""

import json
import random
import uuid
from datetime import date
from typing import Any

import httpx

from vesper_cobranca.asaas.api import USER_AGENT
from vesper_cobranca.config import URL_SANDBOX, Segredo

PREFIXO = "TESTE-VESPER"
_MARCA_DO_VALOR = "__valor_numerico__"


class FalhaEscritaSandbox(Exception):
    pass


def gerar_cpf_ficticio() -> str:
    """CPF aleatório com dígitos verificadores válidos (o Asaas exige cpfCnpj para criar cliente)."""
    while True:
        base = [random.randint(0, 9) for _ in range(9)]
        if len(set(base)) > 1:
            break
    for tamanho in (9, 10):
        soma = sum(d * peso for d, peso in zip(base, range(tamanho + 1, 1, -1)))
        base.append((soma * 10) % 11 % 10)
    return "".join(map(str, base))


def _valor_json(centavos: int) -> str:
    """Número JSON a partir dos centavos, sem passar por float: 12990 -> 129.90."""
    if centavos <= 0:
        raise ValueError("valor deve ser positivo")
    return f"{centavos // 100}.{centavos % 100:02d}"


class EscritaSandbox:
    def __init__(
        self, url_base: str, chave: Segredo, *, transporte: httpx.BaseTransport | None = None
    ) -> None:
        if url_base.rstrip("/") != URL_SANDBOX:
            raise ValueError(f"a escrita de teste só é permitida no sandbox ({URL_SANDBOX})")
        self._http = httpx.Client(
            base_url=URL_SANDBOX,
            headers={
                "access_token": chave.revelar(),
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            timeout=20,
            follow_redirects=False,
            transport=transporte,
        )
        self.erros: dict[str, str] = {}  # operação -> "http_400 codigo: descrição" (nunca a chave)

    def fechar(self) -> None:
        self._http.close()

    # ---- operações -------------------------------------------------------------------------
    def criar_cliente(self, nome: str, cpf: str, email: str, celular: str) -> str:
        corpo = {
            "name": nome,
            "cpfCnpj": cpf,
            "email": email,
            "mobilePhone": celular,
            "notificationDisabled": True,
            "externalReference": f"{PREFIXO}-{uuid.uuid4()}",
        }
        return self._exigir("criar_cliente", self._requisitar("POST", "/customers", corpo))["id"]

    def criar_cobranca(self, cliente_id: str, vencimento: date, valor_centavos: int) -> str:
        corpo = {
            "customer": cliente_id,
            "billingType": "BOLETO",
            "value": _MARCA_DO_VALOR,
            "dueDate": vencimento.isoformat(),
            "description": f"{PREFIXO} cobrança de teste automatizado (pode apagar)",
            "externalReference": f"{PREFIXO}-{uuid.uuid4()}",
        }
        texto = json.dumps(corpo, ensure_ascii=False).replace(
            f'"{_MARCA_DO_VALOR}"', _valor_json(valor_centavos)
        )
        resposta = self._requisitar("POST", "/payments", conteudo=texto.encode("utf-8"))
        return self._exigir("criar_cobranca", resposta)["id"]

    def confirmar_pagamento(self, cobranca_id: str) -> None:
        """(Apenas sandbox) Confirmar o pagamento. Nunca 'receber em dinheiro'."""
        self._exigir("confirmar_pagamento", self._requisitar("POST", f"/sandbox/payment/{cobranca_id}/confirm"))

    def ler_cliente(self, cliente_id: str) -> dict[str, Any]:
        return self._exigir("ler_cliente", self._requisitar("GET", f"/customers/{cliente_id}"))

    def apagar_cobranca(self, cobranca_id: str) -> bool:
        return self._apagar(f"apagar_cobranca {cobranca_id}", f"/payments/{cobranca_id}")

    def apagar_cliente(self, cliente_id: str) -> bool:
        return self._apagar(f"apagar_cliente {cliente_id}", f"/customers/{cliente_id}")

    # ---- internos --------------------------------------------------------------------------
    def _requisitar(
        self,
        metodo: str,
        caminho: str,
        corpo: dict[str, Any] | None = None,
        *,
        conteudo: bytes | None = None,
    ) -> httpx.Response:
        if "receiveincash" in caminho.lower():
            raise ValueError("proibido: 'confirmar recebimento em dinheiro' (receiveInCash)")
        if corpo is not None:
            conteudo = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        return self._http.request(metodo, caminho, content=conteudo)

    def _descrever_erro(self, resposta: httpx.Response) -> str:
        try:
            erros = resposta.json().get("errors", [])
            detalhes = "; ".join(f"{e.get('code')}: {e.get('description')}" for e in erros)
        except (ValueError, AttributeError):
            detalhes = "(corpo não é JSON)"
        return f"http_{resposta.status_code} {detalhes}".strip()

    def _exigir(self, operacao: str, resposta: httpx.Response) -> dict[str, Any]:
        if resposta.status_code != 200:
            descricao = self._descrever_erro(resposta)
            self.erros[operacao] = descricao
            raise FalhaEscritaSandbox(f"{operacao}: {descricao}")
        return resposta.json()

    def _apagar(self, operacao: str, caminho: str) -> bool:
        try:
            resposta = self._requisitar("DELETE", caminho)
        except httpx.HTTPError as erro:
            self.erros[operacao] = type(erro).__name__
            return False
        try:
            apagado = resposta.status_code == 200 and resposta.json().get("deleted") is True
        except (ValueError, AttributeError):
            apagado = False
        if apagado:
            return True
        self.erros[operacao] = self._descrever_erro(resposta)
        return False
