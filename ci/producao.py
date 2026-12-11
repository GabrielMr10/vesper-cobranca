"""Regras do Dockerfile de produção (``docker/producao/Dockerfile``), do ignore dele e do compose
de produção (``compose.producao.yml``).

Cada regra lê o texto do Dockerfile e devolve um problema por item, todos começando com
``Dockerfile:``; o ignore tem a sua, com ``Dockerfile.dockerignore:``. O texto do problema nunca
repete um valor que possa ser segredo: só o nome da variável ou a forma do achado.

As instruções vêm de ``ci.imagens.instrucoes`` (linhas continuadas já juntas, comentários fora).

O compose é lido com ``yaml.safe_load``. YAML torto, raiz que não é mapa, ``services`` ausente ou
serviços diferentes de ``postgres``, ``migracoes`` e ``sistema`` fazem cada regra devolver um
problema só (falha fechada). Chave duplicada não precisa de conferência à parte: o PyYAML fica
com a última, e o Compose recusa o arquivo.
"""

from __future__ import annotations

import fnmatch
import re
import tomllib
from collections.abc import Callable, Iterator

import yaml

from ci.gitleaks import CONFIGURACAO, REGRA_DO_ASAAS
from ci.imagens import imagens_do_dockerfile, instrucoes, por_digest, sem_digest

NOMES_DE_SEGREDO = ("KEY", "SECRET", "SENHA", "PASSWORD", "PASSWD", "TOKEN", "CREDENCIAL", "DATABASE_URL", "ASAAS")
ESQUEMAS_DE_URL = ("http://", "https://", "git@", "ssh://")
USUARIOS_ROOT = frozenset({"root", "0"})
# O que o ignore não pode liberar: o .env que o Easypanel grava na pasta do build, e as variações.
ENV_DE_PROVA = (".env", ".env.producao", ".env.local", "docker/producao/.env", "a/b/.env")


def _digest(texto: str) -> list[str]:
    return [f"Dockerfile: imagem sem tag e digest: {referencia}" for referencia in sem_digest(imagens_do_dockerfile(texto))]


def _usuario(texto: str) -> list[str]:
    etapas: list[list[list[str]]] = []
    for palavras in instrucoes(texto):
        if palavras[0].upper() == "FROM":
            etapas.append([])
        elif etapas:
            etapas[-1].append(palavras)
    usuarios = [palavras[1] for palavras in etapas[-1] if palavras[0].upper() == "USER" and len(palavras) > 1] if etapas else []
    if not usuarios:
        return ["Dockerfile: a última etapa não tem USER"]
    usuario = usuarios[-1].split(":", 1)[0]
    if usuario.lower() in USUARIOS_ROOT:
        return [f"Dockerfile: a última etapa roda como root (USER {usuarios[-1]})"]
    return []


def _add_de_url(texto: str) -> list[str]:
    problemas: list[str] = []
    for palavras in instrucoes(texto):
        if palavras[0].upper() != "ADD":
            continue
        for argumento in palavras[1:]:
            esquema = next((e for e in ESQUEMAS_DE_URL if argumento.lower().startswith(e)), None)
            if esquema is not None:
                problemas.append(f"Dockerfile: ADD de URL ({esquema})")
    return problemas


def _nomes_declarados(palavras: list[str]) -> list[str]:
    """Os nomes de um ``ARG`` ou ``ENV``: ``NOME=valor`` em cada par, ou o ``ENV NOME valor`` antigo."""
    argumentos = palavras[1:]
    if not argumentos:
        return []
    if palavras[0].upper() == "ENV" and "=" not in argumentos[0]:
        return [argumentos[0]]
    return [argumento.split("=", 1)[0] for argumento in argumentos if palavras[0].upper() == "ARG" or "=" in argumento]


def _regex_do_asaas() -> re.Pattern[str]:
    regras = [r for r in tomllib.loads(CONFIGURACAO.read_text(encoding="utf-8")).get("rules", []) if r.get("id") == REGRA_DO_ASAAS]
    if len(regras) != 1:
        raise ValueError(f"a regra {REGRA_DO_ASAAS} não está uma vez só no .gitleaks.toml")
    return re.compile(regras[0]["regex"])


def _segredo(texto: str) -> list[str]:
    problemas: list[str] = []
    for palavras in instrucoes(texto):
        comando = palavras[0].upper()
        if comando not in {"ARG", "ENV"}:
            continue
        for nome in _nomes_declarados(palavras):
            if any(marca in nome.upper() for marca in NOMES_DE_SEGREDO):
                problemas.append(f"Dockerfile: {comando} com nome de segredo: {nome}")
    if _regex_do_asaas().search(texto):
        problemas.append("Dockerfile: texto que a regra do Asaas do gitleaks pega")
    return problemas


def _expose(texto: str) -> list[str]:
    return [
        f"Dockerfile: EXPOSE não é permitido ({' '.join(palavras[1:])})"
        for palavras in instrucoes(texto)
        if palavras[0].upper() == "EXPOSE"
    ]


REGRAS_DO_DOCKERFILE: dict[str, Callable[[str], list[str]]] = {
    "digest": _digest,
    "usuario": _usuario,
    "add_de_url": _add_de_url,
    "segredo": _segredo,
    "expose": _expose,
}


def regras_do_ignore(texto: str) -> list[str]:
    """As regras do ignore, na ordem, sem comentários nem linhas em branco."""
    return [limpa for linha in texto.split("\n") if (limpa := linha.strip()) and not limpa.startswith("#")]


def problemas_do_ignore(texto: str) -> list[str]:
    regras = regras_do_ignore(texto)
    problemas: list[str] = []
    if not regras or regras[0] != "*":
        problemas.append("Dockerfile.dockerignore: a primeira regra não é *")
    for regra in regras:
        if not regra.startswith("!"):
            continue
        padrao = regra[1:].strip().strip("/")
        if any(fnmatch.fnmatchcase(caminho, padrao) for caminho in ENV_DE_PROVA):
            problemas.append(f"Dockerfile.dockerignore: libera um .env ({regra})")
    return problemas


# ---- compose de produção ------------------------------------------------------------------------

PREFIXO_DO_COMPOSE = "compose.producao.yml: "
SERVICOS = ("postgres", "migracoes", "sistema")
ENDURECIDOS = ("migracoes", "sistema")
BUILD = {"context": ".", "dockerfile": "docker/producao/Dockerfile"}
CHAVES_PROIBIDAS = ("ports", "container_name", "env_file", "secrets", "network_mode", "privileged")
CHAVES_PERMITIDAS = frozenset(
    {"image", "build", "command", "environment", "volumes", "networks", "healthcheck", "depends_on", "restart"}
    | {"read_only", "cap_drop", "security_opt", "tmpfs"}
)
TOPO_PERMITIDO = frozenset({"services", "networks", "volumes"})
VARIAVEIS_DO_PAINEL = (
    "VESPER_SUPER_SENHA",
    "VESPER_DONO_VERIFICADOR",
    "VESPER_SISTEMA_VERIFICADOR",
    "VESPER_DONO_URL",
    "VESPER_SISTEMA_URL",
    "ASAAS_API_KEY",
)
AMBIENTE_ESPERADO = {
    "postgres": {
        "POSTGRES_USER": "vesper_super",
        "POSTGRES_DB": "vesper",
        "POSTGRES_PASSWORD": "${VESPER_SUPER_SENHA}",
        "VESPER_DONO_VERIFICADOR": "${VESPER_DONO_VERIFICADOR}",
        "VESPER_SISTEMA_VERIFICADOR": "${VESPER_SISTEMA_VERIFICADOR}",
    },
    "migracoes": {"VESPER_AMBIENTE": "producao", "VESPER_DATABASE_URL": "${VESPER_DONO_URL}"},
    "sistema": {
        "VESPER_AMBIENTE": "producao",
        "VESPER_DATABASE_URL": "${VESPER_SISTEMA_URL}",
        "ASAAS_API_KEY": "${ASAAS_API_KEY}",
    },
}
REDES_ESPERADAS = {"postgres": ["interna"], "migracoes": ["interna"], "sistema": ["interna", "saida"]}
VOLUMES_DO_POSTGRES = [
    "dados_postgres:/var/lib/postgresql/data",
    "./docker/producao/postgres-init:/docker-entrypoint-initdb.d:ro",
]
DEPENDENCIAS = {
    "postgres": None,
    "migracoes": {"postgres": {"condition": "service_healthy"}},
    "sistema": {"migracoes": {"condition": "service_completed_successfully"}},
}
# O postgres sobe com log_error_verbosity=terse (M8, parte 2a): sem DETAIL, HINT, QUERY e CONTEXT
# no log, e o "Failing row contains" com os valores da linha é DETAIL. Só o superusuário muda o
# parâmetro, por isso ele vai na linha de comando do servidor, não no ALTER DATABASE do migrar.
COMANDOS = {
    "postgres": ["postgres", "-c", "log_error_verbosity=terse"],
    "migracoes": ["vesper-cobranca", "migrar"],
    "sistema": ["vesper-cobranca", "agendar"],
}
# O healthcheck do postgres inteiro (M10, parte 2a): as falhas durante o start_period (o init do
# primeiro deploy) não contam nas 30 tentativas.
SAUDE_DO_POSTGRES = {
    "test": ["CMD", "pg_isready", "-h", "127.0.0.1", "-U", "vesper_super", "-d", "vesper"],
    "interval": "5s",
    "timeout": "3s",
    "retries": 30,
    "start_period": "60s",
}
RESTART = {"postgres": "unless-stopped", "migracoes": "no", "sistema": "unless-stopped"}
SEM_NOVOS_PRIVILEGIOS = ["no-new-privileges:true"]
# Os caminhos que a prova do zero mediu pedindo escrita com read_only. Medido em 2026-12-10: o
# migrar e o enviar recusado rodam sem escrever; nenhum tmpfs.
TMPFS_MEDIDOS: frozenset[str] = frozenset()
OPCOES_DO_TMPFS = "noexec,nosuid,nodev"
_REFERENCIA = re.compile(r"(?<!\$)\$(?:\{([A-Za-z_][A-Za-z0-9_]*)([^}]*)\}|([A-Za-z_][A-Za-z0-9_]*))")


class _ComposeInvalido(Exception):
    """O texto não é um compose de produção que as regras consigam ler."""


def _carregar(texto: str) -> dict:
    try:
        dados = yaml.safe_load(texto)
    except yaml.YAMLError:
        raise _ComposeInvalido("o YAML não deu para ler") from None
    if not isinstance(dados, dict):
        raise _ComposeInvalido("a raiz não é um mapa")
    servicos = dados.get("services")
    if not isinstance(servicos, dict):
        raise _ComposeInvalido("sem services")
    if sorted(servicos) != sorted(SERVICOS) or not all(isinstance(s, dict) for s in servicos.values()):
        raise _ComposeInvalido(f"os serviços têm de ser {', '.join(SERVICOS)}, cada um um mapa")
    return dados


def _regra_do_compose(regra: Callable[[dict, str], list[str]]) -> Callable[[str, str], list[str]]:
    def conferir(producao: str, desenvolvimento: str) -> list[str]:
        try:
            dados = _carregar(producao)
        except _ComposeInvalido as erro:
            return [PREFIXO_DO_COMPOSE + str(erro)]
        return [PREFIXO_DO_COMPOSE + problema for problema in regra(dados, desenvolvimento)]

    return conferir


def _servicos(dados: dict) -> Iterator[tuple[str, dict]]:
    for nome in SERVICOS:
        yield nome, dados["services"][nome]


def _c_digest(dados: dict, _desenvolvimento: str) -> list[str]:
    problemas: list[str] = []
    for nome, servico in _servicos(dados):
        if nome == "postgres":
            imagem = servico.get("image")
            if imagem is None:
                problemas.append(f"{nome}: sem image")
            elif not por_digest(str(imagem)):
                problemas.append(f"{nome}: imagem sem tag e digest: {imagem}")
            if "build" in servico:
                problemas.append(f"{nome}: build não é permitido")
            continue
        if servico.get("build") != BUILD:
            problemas.append(f"{nome}: build não é contexto . com docker/producao/Dockerfile")
        if "image" in servico:
            problemas.append(f"{nome}: image junto do build")
    return problemas


def _c_proibidas(dados: dict, _desenvolvimento: str) -> list[str]:
    problemas = [f"chave proibida no topo: {chave}" for chave in dados if chave not in TOPO_PERMITIDO]
    for nome, servico in _servicos(dados):
        for chave in servico:
            if chave in CHAVES_PROIBIDAS:
                problemas.append(f"{nome}: chave proibida: {chave}")
            elif chave not in CHAVES_PERMITIDAS:
                problemas.append(f"{nome}: chave fora da lista: {chave}")
    return problemas


def _nomes_das_redes(valor: object) -> list[str] | None:
    if valor is None:
        return []
    if isinstance(valor, list) and all(isinstance(item, str) for item in valor):
        return sorted(valor)
    if isinstance(valor, dict):
        return sorted(str(chave) for chave in valor)
    return None


def _c_redes(dados: dict, _desenvolvimento: str) -> list[str]:
    problemas: list[str] = []
    redes = dados.get("networks")
    if not isinstance(redes, dict) or sorted(redes) != ["interna", "saida"]:
        problemas.append("as redes do topo têm de ser interna e saida")
    else:
        if redes["interna"] != {"internal": True}:
            problemas.append("a rede interna não é internal: true")
        if redes["saida"] not in (None, {}):
            problemas.append("a rede saida tem opções")
    for nome, servico in _servicos(dados):
        if _nomes_das_redes(servico.get("networks")) != REDES_ESPERADAS[nome]:
            problemas.append(f"{nome}: redes diferentes de {', '.join(REDES_ESPERADAS[nome])}")
    return problemas


def _c_volume(dados: dict, _desenvolvimento: str) -> list[str]:
    problemas: list[str] = []
    if dados.get("volumes") not in ({"dados_postgres": None}, {"dados_postgres": {}}):
        problemas.append("o único volume do topo é dados_postgres")
    for nome, servico in _servicos(dados):
        volumes = servico.get("volumes")
        if nome == "postgres":
            if volumes != VOLUMES_DO_POSTGRES:
                problemas.append(f"{nome}: volumes diferentes do de dados e do init só leitura")
        elif volumes is not None:
            problemas.append(f"{nome}: volume não é permitido")
    return problemas


def _ambiente(valor: object) -> dict[str, object] | None:
    if valor is None:
        return {}
    if isinstance(valor, dict):
        return {str(chave): item for chave, item in valor.items()}
    if isinstance(valor, list) and all(isinstance(item, str) for item in valor):
        return {item.split("=", 1)[0]: (item.split("=", 1)[1] if "=" in item else None) for item in valor}
    return None


def _textos(valor: object) -> Iterator[str]:
    if isinstance(valor, str):
        yield valor
    elif isinstance(valor, dict):
        for chave, item in valor.items():
            yield str(chave)
            yield from _textos(item)
    elif isinstance(valor, list):
        for item in valor:
            yield from _textos(item)


def _c_segredos(dados: dict, _desenvolvimento: str) -> list[str]:
    problemas: list[str] = []
    onde: dict[str, set[str]] = {variavel: set() for variavel in VARIAVEIS_DO_PAINEL}
    for nome, servico in _servicos(dados):
        ambiente = _ambiente(servico.get("environment"))
        esperado = AMBIENTE_ESPERADO[nome]
        if ambiente is None:
            problemas.append(f"{nome}: environment não é mapa nem lista")
        elif ambiente != esperado:
            a_mais = sorted(set(ambiente) - set(esperado))
            a_menos = sorted(set(esperado) - set(ambiente))
            outros = sorted(chave for chave in set(ambiente) & set(esperado) if ambiente[chave] != esperado[chave])
            problemas.append(
                f"{nome}: variáveis diferentes das esperadas (a mais: {a_mais}; a menos: {a_menos}; outro valor: {outros})"
            )
        for chave, valor in servico.items():
            for texto in _textos(valor):
                for achado in _REFERENCIA.finditer(texto):
                    variavel = achado.group(1) or achado.group(3)
                    if variavel not in onde:
                        problemas.append(f"{nome}: variável fora do painel: {variavel}")
                        continue
                    onde[variavel].add(nome)
                    if chave == "command":
                        problemas.append(f"{nome}: variável no command: {variavel}")
                    elif chave != "environment":
                        problemas.append(f"{nome}: variável fora do environment: {variavel}")
                    if achado.group(0) != "${" + variavel + "}":
                        problemas.append(f"{nome}: {variavel} não está inteira, como ${{{variavel}}}")
    for variavel, servicos in onde.items():
        if len(servicos) != 1:
            problemas.append(f"{variavel} aparece em {len(servicos)} serviços: {', '.join(sorted(servicos))}")
    return problemas


def _c_dependencias(dados: dict, _desenvolvimento: str) -> list[str]:
    problemas: list[str] = []
    for nome, servico in _servicos(dados):
        if servico.get("depends_on") != DEPENDENCIAS[nome]:
            problemas.append(f"{nome}: depends_on diferente de {DEPENDENCIAS[nome]}")
        if servico.get("command") != COMANDOS[nome]:
            problemas.append(f"{nome}: command diferente de {COMANDOS[nome]}")
        if servico.get("restart") != RESTART[nome]:
            problemas.append(f"{nome}: restart diferente de {RESTART[nome]}")
    return problemas


def _c_saude(dados: dict, _desenvolvimento: str) -> list[str]:
    saude = dados["services"]["postgres"].get("healthcheck")
    if saude != SAUDE_DO_POSTGRES:
        return [f"postgres: healthcheck diferente de {SAUDE_DO_POSTGRES}"]
    return []


def _c_mesmo_postgres(dados: dict, desenvolvimento: str) -> list[str]:
    try:
        servicos = yaml.safe_load(desenvolvimento)["services"]
        do_desenvolvimento = servicos["postgres"]["image"]
    except (yaml.YAMLError, TypeError, KeyError):
        return ["o compose de desenvolvimento não deu para ler"]
    da_producao = dados["services"]["postgres"].get("image")
    if da_producao != do_desenvolvimento:
        return [f"postgres: imagem {da_producao} diferente da do desenvolvimento ({do_desenvolvimento})"]
    return []


def _tmpfs(valor: object) -> list[object]:
    if valor is None:
        return []
    return valor if isinstance(valor, list) else [valor]


def _c_endurecimento(dados: dict, _desenvolvimento: str) -> list[str]:
    problemas: list[str] = []
    for nome, servico in _servicos(dados):
        if nome in ENDURECIDOS:
            if servico.get("read_only") is not True:
                problemas.append(f"{nome}: read_only não é true")
            if servico.get("cap_drop") != ["ALL"]:
                problemas.append(f"{nome}: cap_drop não é [ALL]")
        if servico.get("security_opt") != SEM_NOVOS_PRIVILEGIOS:
            problemas.append(f"{nome}: security_opt não é [no-new-privileges:true]")
        if "cap_add" in servico:
            problemas.append(f"{nome}: cap_add não é permitido")
        for item in _tmpfs(servico.get("tmpfs")):
            caminho, _, opcoes = str(item).partition(":")
            if nome not in ENDURECIDOS or caminho not in TMPFS_MEDIDOS or opcoes != OPCOES_DO_TMPFS:
                problemas.append(f"{nome}: tmpfs fora da lista medida: {item}")
    return problemas


REGRAS_DO_COMPOSE: dict[str, Callable[[str, str], list[str]]] = {
    "digest": _regra_do_compose(_c_digest),
    "proibidas": _regra_do_compose(_c_proibidas),
    "redes": _regra_do_compose(_c_redes),
    "volume": _regra_do_compose(_c_volume),
    "segredos_por_servico": _regra_do_compose(_c_segredos),
    "dependencias": _regra_do_compose(_c_dependencias),
    "mesmo_postgres": _regra_do_compose(_c_mesmo_postgres),
    "endurecimento": _regra_do_compose(_c_endurecimento),
    "saude": _regra_do_compose(_c_saude),
}
