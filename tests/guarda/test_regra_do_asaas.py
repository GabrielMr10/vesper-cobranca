import re
import tomllib
from pathlib import Path

import pytest

from ci.gitleaks import REGRA_DO_ASAAS, chaves_falsas, sem_justificativa
from tests.guarda.test_texto_versionado import versionados

RAIZ = Path(__file__).resolve().parents[2]
PREFIXO = "$" + "aact_"


def _configuracao() -> dict:
    return tomllib.loads((RAIZ / ".gitleaks.toml").read_text(encoding="utf-8"))


def _regex() -> re.Pattern[str] | None:
    regras = [r for r in _configuracao().get("rules", []) if r.get("id") == REGRA_DO_ASAAS]
    return re.compile(regras[0]["regex"]) if len(regras) == 1 else None


FORMAS = ["producao", "sandbox", "formato_antigo", "producao_sem_cifrao", "sandbox_sem_cifrao", "formato_antigo_sem_cifrao"]


def _pega(forma: str) -> bool:
    """A chave é montada aqui dentro: a asserção só vê o nome da forma, nunca a chave."""
    chave = chaves_falsas()[forma]
    # Com o "$", como num arquivo de configuração; sem ele, como no aviso do docker compose.
    texto = f"ASAAS_API_KEY='{chave}'" if chave.startswith("$") else f'The "{chave}" variable is not set.'
    regex = _regex()
    achado = regex.search(texto) if regex is not None else None
    return achado is not None and achado.group(0) == chave


def _casa(texto: str) -> bool:
    regex = _regex()
    return regex is not None and regex.search(texto) is not None


def _casa_com_corpo_de(tamanho: int, cifrao: bool) -> bool:
    return _casa(("$" if cifrao else "") + "aact_" + "a" * tamanho)


def test_a_configuracao_estende_as_regras_padrao():
    assert _configuracao().get("extend") == {"useDefault": True}


def test_a_regra_existe_uma_vez():
    assert _regex() is not None, "regra asaas-api-key ausente ou repetida"


# Alvo de dois mutantes: ci-t ([sandbox] vermelho, [producao] verde) e
# ci-v ([sandbox_sem_cifrao] vermelho, [sandbox] verde).
@pytest.mark.parametrize("forma", FORMAS)
def test_regra_pega_a_chave(forma):
    assert _pega(forma), f"a regra não pegou a chave de {forma}"


@pytest.mark.parametrize("cifrao", [True, False], ids=["com_cifrao", "sem_cifrao"])
def test_o_corpo_precisa_de_16_caracteres(cifrao):
    assert not _casa_com_corpo_de(15, cifrao)
    assert _casa_com_corpo_de(16, cifrao)


@pytest.mark.parametrize(
    "texto",
    [
        PREFIXO + "...", PREFIXO + "prod_", PREFIXO + "hmlg_",
        "aact_" + "...", "aact_" + "prod_", "aact_" + "hmlg_",
        PREFIXO + "[A-Za-z0-9]",
    ],
    ids=[
        "modelo_do_readme", "so_prefixo_de_producao", "so_prefixo_de_sandbox",
        "modelo_sem_cifrao", "so_prefixo_de_producao_sem_cifrao", "so_prefixo_de_sandbox_sem_cifrao",
        "a_propria_regex",
    ],
)
def test_modelo_e_prefixo_nao_casam(texto):
    assert not _casa(texto)


def test_nenhum_arquivo_versionado_casa_com_a_regra():
    achados = [caminho for caminho in versionados(RAIZ) if _casa((RAIZ / caminho).read_bytes().decode("utf-8"))]
    assert not achados, "arquivo com texto no formato de chave do Asaas: " + ", ".join(achados)


def test_gitleaksignore_do_repositorio_tem_justificativa():
    arquivo = RAIZ / ".gitleaksignore"
    faltando = sem_justificativa(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else []
    assert not faltando, "impressão digital sem justificativa: " + ", ".join(faltando)


# Revisão final. A chave real é base64: o corpo das chaves falsas tem de trazer cada tipo de
# caractere da classe da regra, senão estreitar a classe passaria. É o que deixa o mutante
# ci-z vermelho em test_regra_pega_a_chave.
CLASSES = {
    "maiúscula": str.isupper, "minúscula": str.islower, "dígito": str.isdigit,
    "_": "_".__eq__, "+": "+".__eq__, "/": "/".__eq__, "=": "=".__eq__, "-": "-".__eq__,
}


def test_o_corpo_das_chaves_falsas_cobre_a_classe_inteira():
    # Só os nomes das formas e das classes chegam à asserção, nunca a chave.
    faltando = {
        forma: sorted(nome for nome, tem in CLASSES.items() if not any(tem(c) for c in chave.split("aact_", 1)[1]))
        for forma, chave in chaves_falsas().items()
    }
    assert faltando == {forma: [] for forma in FORMAS}, f"classes faltando no corpo: {faltando}"
