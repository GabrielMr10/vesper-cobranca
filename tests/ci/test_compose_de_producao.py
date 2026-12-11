"""Regras do compose de produção (``compose.producao.yml``), com exemplos bons e ruins.

Cada regra recebe o texto do compose de produção e o do de desenvolvimento, e devolve um problema
por item, todos começando com ``compose.producao.yml:``. Os casos ruins mudam uma cópia do bom e
voltam como JSON, que também é YAML: o ``yaml`` só é usado com ``safe_load`` no repositório.
"""

import copy
import json

import pytest
import yaml

from ci.producao import REGRAS_DO_COMPOSE

D = "d" * 64
POSTGRES = f"postgres:17.12@sha256:{D}"
DEV = f"""services:
  postgres:
    image: {POSTGRES}
    environment:
      POSTGRES_USER: vesper
"""
BOM = f"""services:
  postgres:
    image: {POSTGRES}
    command: ["postgres", "-c", "log_error_verbosity=terse"]
    environment:
      POSTGRES_USER: vesper_super
      POSTGRES_DB: vesper
      POSTGRES_PASSWORD: ${{VESPER_SUPER_SENHA}}
      VESPER_DONO_VERIFICADOR: ${{VESPER_DONO_VERIFICADOR}}
      VESPER_SISTEMA_VERIFICADOR: ${{VESPER_SISTEMA_VERIFICADOR}}
    volumes:
      - dados_postgres:/var/lib/postgresql/data
      - ./docker/producao/postgres-init:/docker-entrypoint-initdb.d:ro
    networks: [interna]
    healthcheck:
      test: ["CMD", "pg_isready", "-h", "127.0.0.1", "-U", "vesper_super", "-d", "vesper"]
      interval: 5s
      timeout: 3s
      retries: 30
      start_period: 60s
    security_opt: ["no-new-privileges:true"]
    restart: unless-stopped
  migracoes:
    build:
      context: .
      dockerfile: docker/producao/Dockerfile
    command: ["vesper-cobranca", "migrar"]
    environment:
      VESPER_AMBIENTE: producao
      VESPER_DATABASE_URL: ${{VESPER_DONO_URL}}
    networks: [interna]
    depends_on:
      postgres:
        condition: service_healthy
    restart: "no"
    read_only: true
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
  sistema:
    build:
      context: .
      dockerfile: docker/producao/Dockerfile
    command: ["vesper-cobranca", "agendar"]
    environment:
      VESPER_AMBIENTE: producao
      VESPER_DATABASE_URL: ${{VESPER_SISTEMA_URL}}
      ASAAS_API_KEY: ${{ASAAS_API_KEY}}
    networks: [interna, saida]
    depends_on:
      migracoes:
        condition: service_completed_successfully
    restart: unless-stopped
    read_only: true
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
networks:
  interna:
    internal: true
  saida: {{}}
volumes:
  dados_postgres: {{}}
"""


def _mudar(mudanca):
    def montar() -> str:
        dados = copy.deepcopy(yaml.safe_load(BOM))
        mudanca(dados)
        return json.dumps(dados)

    return montar


def _s(nome):
    return lambda dados: dados["services"][nome]


def _por(servico, chave, valor):
    return _mudar(lambda d: d["services"][servico].__setitem__(chave, valor))


def _sem(servico, chave):
    return _mudar(lambda d: d["services"][servico].pop(chave))


def _env(servico, nome, valor):
    return _mudar(lambda d: d["services"][servico]["environment"].__setitem__(nome, valor))


RUINS = {
    "digest": {
        "imagem-so-tag": _por("postgres", "image", "postgres:17.12"),
        "build-em-outro-dockerfile": _por("sistema", "build", {"context": ".", "dockerfile": "Dockerfile"}),
        "build-em-outro-contexto": _por("migracoes", "build", {"context": "docker", "dockerfile": "docker/producao/Dockerfile"}),
        "build-curto": _por("migracoes", "build", "."),
        "sem-image-nem-build": _sem("postgres", "image"),
        "build-e-image": _por("sistema", "image", POSTGRES),
    },
    "proibidas": {
        "ports": _por("postgres", "ports", ["127.0.0.1:5432:5432"]),
        "container-name": _por("sistema", "container_name", "vesper"),
        "env-file": _por("sistema", "env_file", [".env"]),
        "network-mode-host": _por("migracoes", "network_mode", "host"),
        "privileged": _por("postgres", "privileged", True),
        "secrets": _por("sistema", "secrets", ["asaas"]),
        "chave-fora-da-lista": _por("sistema", "pid", "host"),
        "secrets-no-topo": _mudar(lambda d: d.__setitem__("secrets", {"asaas": {"file": ".env"}})),
    },
    "redes": {
        "postgres-na-saida": _por("postgres", "networks", ["interna", "saida"]),
        "migracoes-na-saida": _por("migracoes", "networks", ["interna", "saida"]),
        "sistema-sem-saida": _por("sistema", "networks", ["interna"]),
        "interna-sem-internal": _mudar(lambda d: d["networks"].__setitem__("interna", {})),
        "interna-com-internal-falso": _mudar(lambda d: d["networks"].__setitem__("interna", {"internal": False})),
        "rede-a-mais": _mudar(lambda d: d["networks"].__setitem__("outra", {})),
        "sem-networks": _sem("postgres", "networks"),
    },
    "volume": {
        "init-gravavel": _por("postgres", "volumes", ["dados_postgres:/var/lib/postgresql/data", "./docker/producao/postgres-init:/docker-entrypoint-initdb.d"]),
        "dados-em-pasta": _por("postgres", "volumes", ["./dados:/var/lib/postgresql/data", "./docker/producao/postgres-init:/docker-entrypoint-initdb.d:ro"]),
        "volume-no-sistema": _por("sistema", "volumes", ["./:/app"]),
        "volume-a-mais-no-topo": _mudar(lambda d: d["volumes"].__setitem__("outro", {})),
    },
    "segredos_por_servico": {
        "chave-nas-migracoes": _env("migracoes", "ASAAS_API_KEY", "${ASAAS_API_KEY}"),
        "url-do-dono-no-sistema": _env("sistema", "VESPER_DATABASE_URL", "${VESPER_DONO_URL}"),
        "mesma-variavel-em-dois-servicos": _env("sistema", "SENHA_DO_BANCO", "${VESPER_SUPER_SENHA}"),
        "variavel-no-command": _por("sistema", "command", ["sh", "-c", "vesper-cobranca agendar $ASAAS_API_KEY"]),
        "variavel-com-padrao": _env("sistema", "ASAAS_API_KEY", "${ASAAS_API_KEY:-nada}"),
        "variavel-fora-do-painel": _env("sistema", "VESPER_EMAIL_REMETENTE", "${HOME}"),
        "ambiente-de-sandbox": _env("sistema", "VESPER_AMBIENTE", "sandbox"),
        "falta-a-chave": _mudar(lambda d: d["services"]["sistema"]["environment"].pop("ASAAS_API_KEY")),
        "variavel-no-healthcheck": _mudar(lambda d: d["services"]["sistema"].__setitem__("healthcheck", {"test": ["CMD", "echo", "${ASAAS_API_KEY}"]})),
    },
    "dependencias": {
        "sistema-sem-esperar-migracoes": _por("sistema", "depends_on", {"migracoes": {"condition": "service_started"}}),
        "sistema-com-lista": _por("sistema", "depends_on", ["migracoes"]),
        "migracoes-sem-postgres-saudavel": _por("migracoes", "depends_on", ["postgres"]),
        "migracoes-que-reiniciam": _por("migracoes", "restart", "on-failure"),
        "sistema-sem-restart": _sem("sistema", "restart"),
        "sistema-com-outro-comando": _por("sistema", "command", ["vesper-cobranca", "planejar"]),
        "migracoes-sem-comando": _sem("migracoes", "command"),
        "postgres-com-depends": _por("postgres", "depends_on", {"sistema": {"condition": "service_started"}}),
        "postgres-sem-command": _sem("postgres", "command"),
        "postgres-com-verbosity-default": _por("postgres", "command", ["postgres", "-c", "log_error_verbosity=default"]),
    },
    "saude": {
        "sem-start-period": _mudar(lambda d: d["services"]["postgres"]["healthcheck"].pop("start_period")),
        "start-period-de-10s": _mudar(lambda d: d["services"]["postgres"]["healthcheck"].__setitem__("start_period", "10s")),
        "sem-healthcheck": _sem("postgres", "healthcheck"),
    },
    "mesmo_postgres": {
        "outro-digest": _por("postgres", "image", "postgres:17.12@sha256:" + "e" * 64),
        "outra-tag": _por("postgres", "image", f"postgres:17.11@sha256:{D}"),
    },
    "endurecimento": {
        "sistema-sem-read-only": _sem("sistema", "read_only"),
        "migracoes-read-only-falso": _por("migracoes", "read_only", False),
        "read-only-em-texto": _por("sistema", "read_only", "true"),
        "sistema-sem-cap-drop": _sem("sistema", "cap_drop"),
        "migracoes-cap-parcial": _por("migracoes", "cap_drop", ["NET_RAW"]),
        "cap-add-no-postgres": _por("postgres", "cap_add", ["NET_ADMIN"]),
        "sistema-sem-security-opt": _sem("sistema", "security_opt"),
        "postgres-sem-security-opt": _sem("postgres", "security_opt"),
        "nnp-falso": _por("migracoes", "security_opt", ["no-new-privileges:false"]),
        "security-opt-a-mais": _por("sistema", "security_opt", ["no-new-privileges:true", "seccomp:unconfined"]),
        "tmpfs-fora-da-lista": _por("sistema", "tmpfs", ["/tmp:noexec,nosuid,nodev"]),
        "tmpfs-no-postgres": _por("postgres", "tmpfs", ["/tmp"]),
    },
}
CASOS = [(regra, caso) for regra, casos in RUINS.items() for caso in casos]
TORTOS = {
    "yaml-quebrado": "services: [\n",
    "lista": "- a\n- b\n",
    "sem-services": "networks: {}\n",
    "servico-que-nao-e-mapa": "services:\n  postgres: 3\n",
    "vazio": "",
}


def test_ha_uma_regra_por_chave():
    esperadas = [
        "digest", "proibidas", "redes", "volume", "segredos_por_servico", "dependencias", "mesmo_postgres", "endurecimento",
        "saude",
    ]
    assert sorted(REGRAS_DO_COMPOSE) == sorted(esperadas)


@pytest.mark.parametrize(("regra", "caso"), CASOS, ids=[f"{regra}-{caso}" for regra, caso in CASOS])
def test_regra_aponta(regra, caso):
    problemas = REGRAS_DO_COMPOSE[regra](RUINS[regra][caso](), DEV)
    apontou = len(problemas) >= 1 and all(problema.startswith("compose.producao.yml:") for problema in problemas)
    assert apontou, problemas


@pytest.mark.parametrize("regra", sorted(REGRAS_DO_COMPOSE))
def test_regra_aceita_o_bom(regra):
    assert REGRAS_DO_COMPOSE[regra](BOM, DEV) == []


@pytest.mark.parametrize("regra", sorted(REGRAS_DO_COMPOSE))
def test_regra_aceita_o_bom_em_json(regra):
    assert REGRAS_DO_COMPOSE[regra](_mudar(lambda d: None)(), DEV) == []


def test_ambiente_em_lista_vale_como_mapa():
    def em_lista(dados):
        servico = dados["services"]["sistema"]
        servico["environment"] = [f"{nome}={valor}" for nome, valor in servico["environment"].items()]

    assert REGRAS_DO_COMPOSE["segredos_por_servico"](_mudar(em_lista)(), DEV) == []


def test_redes_em_mapa_valem_como_lista():
    texto = _por("sistema", "networks", {"interna": {}, "saida": None})()
    assert REGRAS_DO_COMPOSE["redes"](texto, DEV) == []


def test_cada_variavel_do_painel_em_um_servico_so():
    problemas = REGRAS_DO_COMPOSE["segredos_por_servico"](RUINS["segredos_por_servico"]["mesma-variavel-em-dois-servicos"](), DEV)
    assert "compose.producao.yml: VESPER_SUPER_SENHA aparece em 2 serviços: postgres, sistema" in problemas


@pytest.mark.parametrize("caso", sorted(TORTOS))
@pytest.mark.parametrize("regra", sorted(REGRAS_DO_COMPOSE))
def test_yaml_torto_falha_fechado(regra, caso):
    problemas = REGRAS_DO_COMPOSE[regra](TORTOS[caso], DEV)
    assert len(problemas) == 1 and problemas[0].startswith("compose.producao.yml:"), problemas


def test_compose_de_desenvolvimento_torto_falha_fechado():
    # Só a regra do Postgres lê o compose de desenvolvimento.
    problemas = REGRAS_DO_COMPOSE["mesmo_postgres"](BOM, "services: [\n")
    assert problemas == ["compose.producao.yml: o compose de desenvolvimento não deu para ler"]


def test_servico_a_mais_falha_fechado():
    texto = _mudar(lambda d: d["services"].__setitem__("adminer", {"image": POSTGRES}))()
    problemas = REGRAS_DO_COMPOSE["digest"](texto, DEV)
    assert problemas == ["compose.producao.yml: os serviços têm de ser postgres, migracoes, sistema, cada um um mapa"]
