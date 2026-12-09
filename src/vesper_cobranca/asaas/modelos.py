"""Conversão estrita dos objetos JSON do Asaas. Qualquer campo essencial inválido rejeita o registro."""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Generic, TypeVar

from vesper_cobranca.asaas.ids import id_de_cliente_valido, id_de_cobranca_valido
from vesper_cobranca.dinheiro import ValorInvalido, para_centavos

T = TypeVar("T")

_DATA_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")


class RegistroInvalido(ValueError):
    pass


@dataclass(frozen=True)
class ClienteAsaas:
    asaas_id: str
    nome: str
    telefone: str | None  # mobilePhone do Asaas; o fixo (phone) não recebe WhatsApp
    email: str | None


@dataclass(frozen=True)
class CobrancaAsaas:
    asaas_id: str
    cliente_asaas_id: str
    valor_centavos: int
    vencimento: date
    status_asaas: str | None
    apagada: bool
    link_fatura: str | None = None  # invoiceUrl; só o envio (incremento 2) usa


@dataclass(frozen=True)
class Rejeitado:
    asaas_id: str | None
    motivo: str


@dataclass(frozen=True)
class Listagem(Generic[T]):
    itens: tuple[T, ...]
    rejeitados: tuple[Rejeitado, ...]


def _objeto(dados: Any) -> Mapping[str, Any]:
    if not isinstance(dados, Mapping):
        raise RegistroInvalido("registro não é um objeto JSON")
    return dados


def _sem_nulo(valor: str, campo: str) -> str:
    """O Postgres recusa NUL em text: um registro assim derrubaria a gravação de todos."""
    if "\x00" in valor:
        raise RegistroInvalido(f"{campo} contém caractere nulo")
    return valor


def _texto_obrigatorio(dados: Mapping[str, Any], campo: str) -> str:
    valor = dados.get(campo)
    if not isinstance(valor, str) or not valor.strip():
        raise RegistroInvalido(f"{campo} ausente ou inválido")
    return _sem_nulo(valor, campo)


def _id(dados: Mapping[str, Any], campo: str, valido: Callable[[object], bool]) -> str:
    """Id do Asaas: texto, sem NUL e no formato. A mensagem nunca repete o valor recusado."""
    valor = _texto_obrigatorio(dados, campo)
    if not valido(valor):
        raise RegistroInvalido(f"{campo} fora do formato")
    return valor


def _texto_opcional(dados: Mapping[str, Any], campo: str) -> str | None:
    valor = dados.get(campo)
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise RegistroInvalido(f"{campo} inválido")
    return _sem_nulo(valor, campo).strip() or None


def _data(dados: Mapping[str, Any], campo: str) -> date:
    valor = dados.get(campo)
    if not isinstance(valor, str) or not _DATA_ISO.fullmatch(valor):
        raise RegistroInvalido(f"{campo} ausente ou fora do formato AAAA-MM-DD")
    try:
        return date.fromisoformat(valor)
    except ValueError:
        raise RegistroInvalido(f"{campo} não é uma data válida") from None


def _link_tolerante(dados: Mapping[str, Any]) -> str | None:
    """invoiceUrl só serve ao envio, que barra link ausente ou inválido. Um valor estranho vira
    None em vez de rejeitar a cobrança: o planejamento do incremento 1 não muda por causa dele."""
    valor = dados.get("invoiceUrl")
    if not isinstance(valor, str) or not valor or "\x00" in valor:
        return None
    return valor


def cliente_de_json(dados: Any) -> ClienteAsaas:
    registro = _objeto(dados)
    return ClienteAsaas(
        asaas_id=_id(registro, "id", id_de_cliente_valido),
        nome=_texto_obrigatorio(registro, "name"),
        telefone=_texto_opcional(registro, "mobilePhone"),
        email=_texto_opcional(registro, "email"),
    )


def cobranca_de_json(dados: Any) -> CobrancaAsaas:
    registro = _objeto(dados)
    asaas_id = _id(registro, "id", id_de_cobranca_valido)
    cliente = _id(registro, "customer", id_de_cliente_valido)
    try:
        valor_centavos = para_centavos(registro.get("value"))
    except ValorInvalido as erro:
        raise RegistroInvalido(f"value inválido: {erro}") from None
    vencimento = _data(registro, "dueDate")
    status = registro.get("status")
    if status is not None and not isinstance(status, str):
        raise RegistroInvalido("status inválido")
    if status is not None:
        _sem_nulo(status, "status")
    apagada = registro.get("deleted", False)
    if not isinstance(apagada, bool):
        raise RegistroInvalido("deleted inválido")
    return CobrancaAsaas(
        asaas_id=asaas_id,
        cliente_asaas_id=cliente,
        valor_centavos=valor_centavos,
        vencimento=vencimento,
        status_asaas=status,
        apagada=apagada,
        link_fatura=_link_tolerante(registro),
    )
