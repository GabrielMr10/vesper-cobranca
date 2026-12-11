"""Conferência da imagem construída, com um ``docker`` falso.

O falso responde a cada chamada pelo primeiro argumento depois de ``run`` que não é opção, e
guarda o que recebeu: os argumentos e o ambiente do subprocesso, para conferir que a chave falsa
vai só no ambiente.
"""

import json

from ci.gitleaks import chaves_falsas
from ci.imagem import conferir, main

TAG = "vesper-cobranca:teste"
LINHA_JSON = json.dumps({"momento": "x", "nivel": "INFO", "origem": "vesper_cobranca.cli", "evento": "saida", "mensagem": "enviar recusado"})


class Docker:
    def __init__(self, *, uid="10001\n", env_existe=False, enviar=(2, LINHA_JSON + "\n")) -> None:
        self.uid = uid
        self.env_existe = env_existe
        self.enviar = enviar
        self.chamadas: list[tuple[list[str], dict | None]] = []

    def __call__(self, argumentos, ambiente=None):
        self.chamadas.append((list(argumentos), None if ambiente is None else dict(ambiente)))
        if "id" in argumentos:
            return 0, self.uid
        if "sh" in argumentos:
            return (0, "") if not self.env_existe else (1, "")
        return self.enviar


def test_conferir_passa():
    docker = Docker()
    assert conferir(TAG, docker) == []
    assert len(docker.chamadas) == 3


def test_conferir_aponta_root():
    assert conferir(TAG, Docker(uid="0\n")) == ["a imagem roda como root (id -u deu 0)"]


def test_conferir_aponta_uid_que_nao_e_numero():
    assert conferir(TAG, Docker(uid="")) == ["id -u não deu um número: ''"]


def test_conferir_aponta_env_no_app():
    assert conferir(TAG, Docker(env_existe=True)) == ["/app/.env existe na imagem"]


def test_conferir_aponta_enviar_que_nao_recusa():
    assert conferir(TAG, Docker(enviar=(0, LINHA_JSON + "\n"))) == ["enviar em produção saiu com 0, não com 2"]


def test_conferir_aponta_linha_que_nao_e_json():
    problemas = conferir(TAG, Docker(enviar=(2, LINHA_JSON + "\nTraceback (most recent call last):\n")))
    assert problemas == ["enviar em produção imprimiu linha que não é JSON (linha 2)"]


def test_conferir_aponta_enviar_sem_saida():
    assert conferir(TAG, Docker(enviar=(2, ""))) == ["enviar em produção não imprimiu nada"]


def test_conferir_nunca_chama_inspect_nem_history():
    docker = Docker()
    conferir(TAG, docker)
    proibidos = {"inspect", "history", "config", "save", "export"}
    usados = [sorted(proibidos & set(argumentos)) for argumentos, _ in docker.chamadas]
    assert usados == [[], [], []]
    assert all(argumentos[:2] == ["run", "--rm"] and "--network" in argumentos for argumentos, _ in docker.chamadas)
    assert all(argumentos[argumentos.index("--network") + 1] == "none" for argumentos, _ in docker.chamadas)


def test_a_chave_falsa_vai_so_no_ambiente():
    docker = Docker()
    conferir(TAG, docker)
    chave = chaves_falsas()["producao"]
    nos_argumentos = any(chave in argumento for argumentos, _ in docker.chamadas for argumento in argumentos)
    argumentos, ambiente = docker.chamadas[2]
    no_ambiente = ambiente is not None and ambiente.get("ASAAS_API_KEY") == chave
    assert (nos_argumentos, no_ambiente) == (False, True)
    assert argumentos[argumentos.index("-e", argumentos.index("ASAAS_API_KEY") - 1) + 1] == "ASAAS_API_KEY"
    assert argumentos[-2:] == ["vesper-cobranca", "enviar"]


def test_main_imprime_conferida_e_sai_com_0(capsys):
    assert main(["conferir", TAG], docker=Docker()) == 0
    assert capsys.readouterr().out == "imagem conferida: " + TAG + "\n"


def test_main_imprime_cada_problema_e_sai_com_1(capsys):
    assert main(["conferir", TAG], docker=Docker(uid="0\n", env_existe=True)) == 1
    assert capsys.readouterr().out.splitlines() == [
        "a imagem roda como root (id -u deu 0)",
        "/app/.env existe na imagem",
    ]


def test_main_recusa_uso_errado(capsys):
    assert main([], docker=Docker()) == 2
    assert main(["outra", TAG], docker=Docker()) == 2


def test_conferir_aponta_chave_na_saida():
    chave = chaves_falsas()["producao"]
    linha = json.dumps({"evento": "saida", "mensagem": chave})
    problemas = conferir(TAG, Docker(enviar=(2, linha + "\n")))
    assert problemas == ["a chave falsa apareceu na saída do enviar"]
