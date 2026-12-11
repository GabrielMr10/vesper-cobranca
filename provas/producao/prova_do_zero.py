"""Prova local do zero do compose de produção (seção 6 da spec). Roda uma vez, para o PR:

    uv run --frozen python provas/producao/prova_do_zero.py

- Os valores do painel são sorteados agora (``sortear_segredos``) e vão só no ambiente dos
  subprocessos do ``docker``: nunca num argumento, nunca na saída. A chave do Asaas é a falsa de
  produção, montada na hora. Toda saída do ``docker`` passa por ``_limpo`` antes de ser mostrada.
- O projeto é ``vesper-prod-teste``, sempre com ``--env-file`` apontando para um arquivo vazio: o
  compose não lê nenhum ``.env``.
- O serviço ``sistema`` nunca sobe com o agendador (chamaria o Asaas de produção): só roda por
  ``docker compose run --rm --no-deps``, com outro comando.
- Nada de ``docker inspect``, ``docker compose config`` ou o que mais imprima o ambiente: o
  endurecimento é lido de dentro de cada contêiner, no ``/proc/1/status`` e no ``/proc/net/route``.
- No fim, sempre, ``down -v``.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "src"))

from ci.gitleaks import chaves_falsas  # noqa: E402
from vesper_cobranca.db.scram import linhas_para_o_painel, sortear_segredos  # noqa: E402

PROJETO = "vesper-prod-teste"
ARQUIVO = "compose.producao.yml"
IMAGEM_DO_SISTEMA = f"{PROJETO}-sistema"
REDE_INTERNA = f"{PROJETO}_interna"
CAP_ZERADA = "0000000000000000"

# Lido de dentro do contêiner: privilégios, rota padrão e se a raiz, o /app e o /tmp aceitam escrita.
SONDA = (
    'grep -E "^(NoNewPrivs|CapEff):" /proc/1/status; '
    'if awk \'NR>1 && $2=="00000000"{achou=1} END{exit !achou}\' /proc/net/route; '
    "then echo rota-padrao; else echo sem-rota-padrao; fi; "
    "for lugar in / /app /tmp; do if touch $lugar/prova 2>/dev/null; then echo grava:$lugar; "
    "else echo recusa:$lugar; fi; done"
)
COMO_SISTEMA = """
import os, psycopg
url = os.environ["VESPER_DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)
with psycopg.connect(url, autocommit=True, connect_timeout=10) as conexao:
    print("usuario", conexao.execute("SELECT current_user").fetchone()[0])
    try:
        conexao.execute("CREATE TABLE prova_ddl (x int)")
        print("create-aceito")
    except psycopg.errors.InsufficientPrivilege:
        print("create-recusado")
    print("empresas", conexao.execute("SELECT count(*) FROM empresas").fetchone()[0])
    for limite in ("statement_timeout", "lock_timeout", "idle_in_transaction_session_timeout"):
        print(limite, conexao.execute("SHOW " + limite).fetchone()[0])
"""
# M8: um marcador sorteado faz o papel do dado pessoal, no número autorizado, fora do formato
# E.164 do CHECK. O controle (superusuário, verbosity default) mostra que o DETAIL o levaria ao
# log; a prova (o sistema pela rede, como em produção) mostra que com terse ele não aparece.
INSERIR_COM_MARCADOR = (
    "INSERT INTO clientes (empresa_id, asaas_id, nome, atualizado_em, autorizado_whatsapp, "
    "autorizado_whatsapp_em, autorizado_whatsapp_telefone) "
    "SELECT id, 'cus_prova_marcador', 'Prova do marcador', now(), true, now(), {} FROM empresas LIMIT 1"
)
RESTRICAO_DO_NUMERO = "ck_clientes_autorizado_whatsapp_telefone_formato"
# 'default' entre aspas é o valor do enum; sem aspas, DEFAULT volta ao padrão da sessão, que é o
# terse da linha de comando (medido em 2026-12-11: sem aspas, o DETAIL não sai).
CONTROLE_DO_MARCADOR = (
    "SET log_error_verbosity = 'default';\n"
    + INSERIR_COM_MARCADOR.format("$1")
    + " \\bind '{marcador}' \\g\n"
)
COMO_SISTEMA_MARCADOR = f"""
import os, psycopg
url = os.environ["VESPER_DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)
with psycopg.connect(url, autocommit=True, connect_timeout=10) as conexao:
    try:
        conexao.execute({INSERIR_COM_MARCADOR.format("%s")!r}, (os.environ["MARCADOR"],))
        print("check-aceito")
    except psycopg.errors.CheckViolation:
        print("check-recusado")
"""
# O superusuário pela rede interna, com a senha só no ambiente: a linha reject do pg_hba recusa.
# Só o tipo do erro sai, nunca a mensagem inteira.
COMO_SUPER = """
import os, psycopg
try:
    psycopg.connect(
        host="postgres", user="vesper_super", dbname="vesper",
        password=os.environ["VESPER_SUPER_SENHA"], connect_timeout=10,
    ).close()
    print("super-aceito")
except psycopg.OperationalError as erro:
    print("super-recusado-pelo-pg_hba" if "pg_hba.conf rejects connection" in str(erro) else "outro-erro")
"""
# As linhas não comentadas do pg_hba.conf, lidas de dentro do contêiner do postgres.
LER_O_HBA = 'grep -v "^#" "$PGDATA/pg_hba.conf" | grep -v "^[[:space:]]*$"'
# Medidas em 2026-12-11 (postgres:17.12), com os espaços normalizados: as seis do initdb, o
# reject do 02-rede.sh e a regra da imagem.
MEDIDAS_DO_HBA = [
    "local all all trust",
    "host all all 127.0.0.1/32 trust",
    "host all all ::1/128 trust",
    "local replication all trust",
    "host replication all 127.0.0.1/32 trust",
    "host replication all ::1/128 trust",
    "host all vesper_super all reject",
    "host all all all scram-sha-256",
]


class Prova:
    def __init__(self) -> None:
        segredos = sortear_segredos()
        self.valores: dict[str, str] = {}
        for linha in linhas_para_o_painel(segredos):
            nome, _, valor = linha.partition("=")
            self.valores[nome] = valor[1:-1] if valor.startswith("'") and valor.endswith("'") else valor
        self.valores["ASAAS_API_KEY"] = chaves_falsas()["producao"]
        segredos_soltos = [segredos.senha_super, segredos.senha_dono, segredos.senha_sistema]
        self._segredos = sorted({*self.valores.values(), *segredos_soltos}, key=len, reverse=True)
        self._pasta = tempfile.TemporaryDirectory(prefix="prova-do-zero-")
        self.vazio = Path(self._pasta.name) / "vazio.env"
        self.vazio.write_bytes(b"")
        self.ambiente = {**os.environ, **self.valores}
        self.falhas = 0

    def _limpo(self, texto: str) -> str:
        for segredo in self._segredos:
            texto = texto.replace(segredo, "<segredo>")
        return texto

    def docker(
        self,
        *argumentos: str,
        ambiente: dict[str, str] | None = None,
        limite: int = 900,
        entrada: str | None = None,
    ) -> tuple[int, str]:
        resultado = subprocess.run(
            ["docker", *argumentos],
            cwd=RAIZ,
            env=self.ambiente if ambiente is None else ambiente,
            input=entrada,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=limite,
        )
        return resultado.returncode, self._limpo(resultado.stdout + resultado.stderr)

    def compose(self, *argumentos: str, limite: int = 900, entrada: str | None = None) -> tuple[int, str]:
        # --progress quiet: sem as linhas de progresso do compose, a saída é só a do contêiner.
        base = ("compose", "--progress", "quiet", "-f", ARQUIVO, "--env-file", str(self.vazio), "-p", PROJETO)
        return self.docker(*base, *argumentos, limite=limite, entrada=entrada)

    def conferir(self, ok: bool, descricao: str, detalhe: str = "") -> bool:
        if ok:
            print(f"ok    {descricao}")
        else:
            self.falhas += 1
            print(f"FALHA {descricao}")
            for linha in detalhe.strip().splitlines()[-25:]:
                print(f"      {linha}")
        return ok

    def fechar(self) -> None:
        self.compose("down", "-v", "--remove-orphans")
        self._pasta.cleanup()


def _sonda(saida: str) -> dict[str, str]:
    lido: dict[str, str] = {}
    for linha in saida.splitlines():
        if linha.startswith(("NoNewPrivs:", "CapEff:")):
            nome, _, valor = linha.partition(":")
            lido[nome] = valor.strip()
        elif linha in ("rota-padrao", "sem-rota-padrao"):
            lido["rota"] = linha
        elif linha.startswith(("grava:", "recusa:")):
            acao, _, lugar = linha.partition(":")
            lido[lugar] = acao
    return lido


def _eventos(saida: str) -> tuple[list[str], list[str]]:
    eventos: list[str] = []
    tortas: list[str] = []
    for linha in saida.splitlines():
        if not linha.strip():
            continue  # o compose run termina com uma linha vazia; o ci.imagem confere sem o compose
        try:
            evento = json.loads(linha)
        except ValueError:
            tortas.append(linha)
            continue
        eventos.append(str(evento.get("evento")) if isinstance(evento, dict) else "")
    return eventos, tortas


def _escrita_pedida(*saidas: str) -> list[str]:
    """As linhas em que algo pediu escrita no sistema de arquivos só de leitura."""
    return [linha.strip() for saida in saidas for linha in saida.splitlines() if "Read-only file system" in linha]


def _so_no_postgres(texto: str) -> list[str]:
    """Os serviços, fora o postgres, que citam o superusuário ou a senha dele."""
    servicos = yaml.safe_load(texto)["services"]
    return [nome for nome, servico in servicos.items() if nome != "postgres" and ("vesper_super" in str(servico) or "VESPER_SUPER_SENHA" in str(servico))]


def rodar(prova: Prova) -> None:
    prova.compose("down", "-v", "--remove-orphans")

    codigo, saida = prova.compose("build")
    if not prova.conferir(codigo == 0, "imagens construídas (build)", saida):
        return
    comeco = time.monotonic()
    codigo, saida = prova.compose("up", "-d", "--wait", "postgres")
    segundos = time.monotonic() - comeco
    if not prova.conferir(
        codigo == 0 and segundos < 60,
        f"postgres saudável em {segundos:.0f} s com o volume vazio, abaixo do start_period de 60 s",
        saida,
    ):
        return
    codigo, saida = prova.compose("up", "-d", "migracoes")
    if not prova.conferir(codigo == 0, "migrações iniciadas (up -d migracoes)", saida):
        return
    codigo, saida = prova.compose("wait", "migracoes")
    fim = (saida.strip().splitlines() or [""])[-1]
    terminou_com_0 = fim == "0" or fim.endswith("exited with status code 0")
    prova.conferir(codigo == 0 and terminou_com_0, "migrações terminaram com código 0", saida)
    _, logs = prova.compose("logs", "--no-color", "--no-log-prefix", "migracoes")
    eventos, tortas = _eventos(logs)
    prova.conferir(
        {"migracao_concluida", "permissoes_aplicadas", "limites_aplicados"} <= set(eventos) and not tortas,
        "log das migrações só em JSON, com migracao_concluida, permissoes_aplicadas e limites_aplicados",
        logs,
    )

    _, saida = prova.compose("exec", "-T", "postgres", "sh", "-c", 'grep -E "^NoNewPrivs:" /proc/1/status')
    prova.conferir(_sonda(saida).get("NoNewPrivs") == "1", "postgres: NoNewPrivs 1", saida)

    _, saida = prova.compose("exec", "-T", "postgres", "sh", "-c", LER_O_HBA)
    hba = [" ".join(linha.split()) for linha in saida.strip().splitlines()]
    prova.conferir(hba == MEDIDAS_DO_HBA, "pg_hba: o reject do superusuário logo antes da regra da imagem", saida)

    for servico, rota in (("migracoes", "sem-rota-padrao"), ("sistema", "rota-padrao")):
        codigo, saida = prova.compose("run", "--rm", "--no-deps", "--build", "-T", "--entrypoint", "sh", servico, "-c", SONDA)
        lido = _sonda(saida)
        prova.conferir(
            codigo == 0 and lido.get("NoNewPrivs") == "1" and lido.get("CapEff") == CAP_ZERADA,
            f"{servico}: NoNewPrivs 1 e CapEff zerado",
            saida,
        )
        prova.conferir(
            [lido.get(lugar) for lugar in ("/", "/app", "/tmp")] == ["recusa"] * 3,
            f"{servico}: raiz, /app e /tmp recusam escrita (read_only, sem tmpfs)",
            saida,
        )
        prova.conferir(lido.get("rota") == rota, f"{servico}: {rota.replace('-', ' ')}", saida)

    codigo, enviar = prova.compose("run", "--rm", "--no-deps", "-T", "sistema", "vesper-cobranca", "enviar")
    eventos, tortas = _eventos(enviar)
    prova.conferir(codigo == 2 and eventos and not tortas, "enviar em produção recusado com código 2, só JSON", enviar)

    escrita = _escrita_pedida(logs, enviar)
    prova.conferir(not escrita, "nada pediu escrita (tmpfs medidos: nenhum)", "\n".join(escrita))

    ambiente = {**prova.ambiente, "VESPER_DATABASE_URL": prova.valores["VESPER_SISTEMA_URL"]}
    codigo, saida = prova.docker(
        "run", "--rm", "--network", REDE_INTERNA, "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges:true", "-e", "VESPER_DATABASE_URL",
        "--entrypoint", "python", IMAGEM_DO_SISTEMA, "-c", COMO_SISTEMA,
        ambiente=ambiente,
    )
    linhas = saida.strip().splitlines()
    prova.conferir(
        codigo == 0
        and linhas
        == [
            "usuario vesper_sistema",
            "create-recusado",
            "empresas 1",
            "statement_timeout 30s",
            "lock_timeout 5s",
            "idle_in_transaction_session_timeout 1min",
        ],
        "como vesper_sistema pela rede interna: CREATE TABLE recusado, SELECT em empresas aceito, os três limites",
        saida,
    )

    controle, marcador = (f"MARCADOR{secrets.randbelow(10**12):012d}" for _ in range(2))
    codigo, saida = prova.compose(
        "exec", "-T", "postgres", "psql", "-U", "vesper_super", "-d", "vesper", "-v", "ON_ERROR_STOP=0",
        entrada=CONTROLE_DO_MARCADOR.format(marcador=controle),
    )
    prova.conferir(
        codigo == 0 and f'violates check constraint "{RESTRICAO_DO_NUMERO}"' in saida,
        "controle do marcador: o superusuário, com verbosity default, viola o CHECK do número",
        saida,
    )
    codigo, saida = prova.docker(
        "run", "--rm", "--network", REDE_INTERNA, "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges:true", "-e", "VESPER_DATABASE_URL", "-e", "MARCADOR",
        "--entrypoint", "python", IMAGEM_DO_SISTEMA, "-c", COMO_SISTEMA_MARCADOR,
        ambiente={**ambiente, "MARCADOR": marcador},
    )
    prova.conferir(
        codigo == 0 and saida.strip().splitlines() == ["check-recusado"],
        "prova do marcador: como vesper_sistema, o CHECK do número recusa",
        saida,
    )

    codigo, saida = prova.docker(
        "run", "--rm", "--network", REDE_INTERNA, "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges:true", "-e", "VESPER_SUPER_SENHA",
        "--entrypoint", "python", IMAGEM_DO_SISTEMA, "-c", COMO_SUPER,
    )
    prova.conferir(
        codigo == 0 and saida.strip().splitlines() == ["super-recusado-pelo-pg_hba"],
        "como vesper_super pela rede interna: recusado pelo pg_hba",
        saida,
    )
    _, log_do_postgres = prova.compose("logs", "--no-color", "--no-log-prefix", "postgres")
    linhas_do_log = log_do_postgres.splitlines()
    prova.conferir(
        any("DETAIL:" in linha and "Failing row contains" in linha and controle in linha for linha in linhas_do_log),
        "controle: com verbosity default, o DETAIL leva o marcador 1 ao log",
        log_do_postgres,
    )
    prova.conferir(
        not [linha for linha in linhas_do_log if marcador in linha],
        "prova: com terse, o marcador 2 não aparece em linha nenhuma do log",
        "\n".join(linha for linha in linhas_do_log if marcador in linha),
    )
    prova.conferir(
        sum(f'violates check constraint "{RESTRICAO_DO_NUMERO}"' in linha for linha in linhas_do_log) >= 2,
        "as duas violações ficam no log, com o nome da restrição",
        log_do_postgres,
    )
    recusas = [linha for linha in linhas_do_log if "rejects connection" in linha]
    prova.conferir(
        not [linha for linha in recusas if 'host "127.0.0.1"' in linha or 'host "::1"' in linha],
        "o healthcheck pelo loopback nunca é recusado",
        "\n".join(recusas),
    )
    prova.conferir(
        any('user "vesper_super"' in linha for linha in recusas),
        "o log do postgres registra a recusa do vesper_super",
        "\n".join(recusas) or log_do_postgres,
    )

    fora = _so_no_postgres((RAIZ / ARQUIVO).read_text(encoding="utf-8"))
    prova.conferir(fora == [], "o superusuário só aparece no postgres", ", ".join(fora))


def main() -> int:
    prova = Prova()
    try:
        rodar(prova)
    finally:
        prova.fechar()
    print("prova do zero: ok" if prova.falhas == 0 else f"prova do zero: FALHOU ({prova.falhas})")
    return 0 if prova.falhas == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
