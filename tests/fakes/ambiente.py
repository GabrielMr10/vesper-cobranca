"""Ambiente de teste do `cli`: `VESPER_AMBIENTE` explícito e a chave falsa daquele ambiente.

A chave sai de `ci.gitleaks.chaves_falsas()`, montada na hora: nenhum arquivo do repositório tem
texto com forma de chave. Ela casa com a regra do Asaas do gitleaks, então nunca entra numa
mensagem de `assert` nem num id de `parametrize`. Compare num booleano antes do `assert`, ou a
chave para nas saídas da P1 e o job de segredos reprova o repositório.
"""

from ci.gitleaks import chaves_falsas

_MARCAS = ("prod_", "hmlg_")


def chave_falsa(forma: str) -> str:
    """`producao`, `sandbox` ou `formato_antigo`, cada uma também com o sufixo `_sem_cifrao`."""
    return chaves_falsas()[forma]


def corpo_da_chave(chave: str) -> str:
    """O trecho depois do prefixo: o marcador que não pode aparecer em saída, log nem exceção."""
    _, separador, resto = chave.partition("aact_")
    if not separador:
        raise ValueError("não é uma chave falsa do Asaas")
    for marca in _MARCAS:
        if resto.startswith(marca):
            return resto[len(marca) :]
    return resto


def ambiente_de_teste(url_banco: str, *, ambiente: str = "sandbox", **extras: str) -> dict[str, str]:
    """O mínimo que o `main` lê, no ambiente pedido; `extras` acrescenta ou troca variáveis."""
    return {
        "VESPER_AMBIENTE": ambiente,
        "VESPER_DATABASE_URL": url_banco,
        "ASAAS_API_KEY": chave_falsa(ambiente),
        **extras,
    }
