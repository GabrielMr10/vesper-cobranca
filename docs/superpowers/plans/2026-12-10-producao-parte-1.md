# Produção, parte 1 — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** deixar o Vesper Cobrança pronto para a VPS de produção: ambiente explícito, `enviar`
travado, log só em JSON, imagem e compose próprios, papéis do banco com o mínimo, agendamento do
`planejar`, CI e runbook. Nenhum envio real.

**Architecture:**
- **Código:** o `config.py` passa a decidir URL e chave pelo `VESPER_AMBIENTE`. O `cli.py` ganha
  o modo JSON, a trava do `enviar` e três subcomandos (`migrar`, `segredos-do-banco`, `agendar`).
- **Banco:** os papéis nascem de um `.psql` rodado pelo init do Postgres, e as permissões medidas
  vêm de `db/permissoes.py`.
- **Imagem e deploy:** `docker/producao/` e `compose.producao.yml`, conferidos por guardas em
  `ci/producao.py`.

**Tech Stack:** Python 3.13, SQLAlchemy 2, Alembic, psycopg 3, httpx, PostgreSQL 17.12, Docker e
Compose, uv 0.13.13, pytest, mutmut 3.10, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-10-producao-parte-1.md`

## Global Constraints

- Não abrir o `.env`. Nunca rodar comando que imprima ambiente ou configuração resolvida (`env`,
  `printenv`, `set`, `docker compose config`, `docker inspect`, `docker history`). `command -v`,
  nunca `which`.
- Todo `docker compose` com `--env-file` apontando para um arquivo vazio no scratchpad da sessão,
  fora do repositório.
- Nenhuma chamada ao Asaas, de produção ou sandbox. Nenhuma chave real. Chave falsa só de
  `ci.gitleaks.chaves_falsas()`, montada na hora; nenhum arquivo do repositório contém texto que
  a regra do Asaas pegue.
- O valor sorteado de chave, senha ou marcador nunca vai para uma mensagem de `assert`: compara
  num booleano antes, para não parar nas saídas da P1.
- Caracteres invisíveis só como escape. Arquivo com escape passa por script Python ou heredoc
  com aspas, nunca pelo Write/Edit (eles decodificam a barra-u).
- Sempre LF. A palavra `token` não aparece em `.py` de `src`.
- Relógio injetado; fuso America/Sao_Paulo; nada de float; `empresa_id` em tudo.
- Proibido afrouxar CHECK, FK ou teste.
- A guarda roda antes de cada commit: `git add`, depois
  `uv run --frozen pytest tests/guarda -q -p no:cacheprovider`, depois o commit.
- Mensagem de commit termina com
  `Claude-Session: https://claude.ai/code/session_012E9xy7cEEMzXm8zqA6f936`.
- P1 e mutmut nunca rodam juntos, e nada toca a árvore durante uma P1.
- Antes de cronometrar a P1, conferir que o notebook está na tomada.
- Mutante novo da P1: nome com prefixo `prod-`, patch LF feito com `git diff` sobre a árvore
  limpa, entrada em `MUTANTES` com o texto do bug, os vermelhos, o sintoma e os
  `verdes_com_mutante` quando houver. Prova por mutante: `uv run --frozen python
  provas/rodar_provas.py <nome>`, que tem de dar "OK (vermelho com o mutante, verde sem ele)".
- P1 e P2 foram decididas pelo dono em 2026-12-10: verificadores SCRAM e agendador próprio, com a
  reserva do dia no banco. Os acréscimos da aprovação (endurecimento do compose e SSH no
  runbook) estão nas Tarefas 9 e 12.

## Review Focus

1. **Chave com o `$` comido pela interpolação do Compose** (o painel sem aspas simples). Ela
   chega como `aact_prod_…` ou vazia. Tem de ser recusada antes de qualquer requisição, e a
   mensagem lembra as aspas simples. Teste na Tarefa 2.
2. **Contêiner que reinicia** (deploy, queda ou ciclo de reinícios) depois das 08:05 roda o
   `planejar` na hora, uma vez. Não roda de novo no mesmo dia de São Paulo, nem depois de uma
   rodada sem término. Testes na Tarefa 7.
3. **Dia de mudança de horário em São Paulo** (dado histórico do `zoneinfo`, 2018-11-04). A
   próxima execução cai nas 08:05 locais certas. Teste na Tarefa 7.
4. **Primeira subida do Postgres demorando.** As migrações só começam com o servidor de verdade no
   ar (healthcheck por TCP). Prova local na Tarefa 9.
5. **`autorizar-*` por `docker exec -it` em modo JSON.** A pergunta vai para o terminal
   (`getpass`), e o resultado sai como evento JSON, sem o número nem o e-mail. Teste na Tarefa 3.

---

### Task 1: Testes com ambiente explícito e chave falsa por ambiente

Prepara a suíte para a Tarefa 2 sem mudar comportamento.

**Files:**
- Create: `tests/fakes/ambiente.py`
- Modify:
  - **ambiente montado à mão:** `tests/integracao/test_cli.py`, `test_cli_autorizacao.py`,
    `test_cli_autorizacao_email.py`, `test_cli_envio.py`, `test_log_saneado.py`,
    `test_segredo.py`, `tests/unit/test_config.py`, `test_local_do_erro.py`, `test_sem_meta.py`,
    `provas/exemplo_erro_inesperado.py`;
  - **`ASAAS_BASE_URL` explícita:** `tests/sandbox/test_sandbox_asaas.py`. Só o texto; ele não
    roda.

**Interfaces:**
- Produces:
  - `chave_falsa(forma: str) -> str`: `ci.gitleaks.chaves_falsas()[forma]`, com as formas
    `producao`, `sandbox` e `formato_antigo`, com e sem cifrão;
  - `ambiente_de_teste(url_banco: str, *, ambiente: str = "sandbox", **extras: str) -> dict[str, str]`:
    devolve `VESPER_AMBIENTE`, `VESPER_DATABASE_URL` e `ASAAS_API_KEY` com a chave falsa do
    ambiente, mais os extras;
  - `corpo_da_chave(chave: str) -> str`: o trecho depois do prefixo, que serve de marcador.

- [ ] **Step 1:** Trocar cada `{"VESPER_DATABASE_URL": …, "ASAAS_API_KEY": "chave-de-teste"}` por
  `ambiente_de_teste(...)`. Os testes que hoje passam `ASAAS_BASE_URL` de propósito ficam como
  estão até a Tarefa 2.
- [ ] **Step 2:** Rodar a suíte. Run: `uv run --frozen pytest -q -p no:cacheprovider`.
  Expected: `2492 passed, 1 deselected`. O `config.py` ainda ignora `VESPER_AMBIENTE`, e a chave
  falsa passa pelo `strip`.
- [ ] **Step 3:** Commit `test: ambiente de teste com VESPER_AMBIENTE e chave falsa por
  ambiente`.

### Task 2: Ambiente explícito no `config.py`

**Files:**
- Modify: `src/vesper_cobranca/config.py`, `tests/unit/test_config.py`,
  `tests/unit/test_sem_meta.py`, `tests/integracao/test_cli.py`, `.env.exemplo`, `README.md`,
  `pyproject.toml` (o `only_mutate` ganha `config.py`), `provas/rodar_provas.py`
- Create: seis patches em `provas/mutantes/`

**Interfaces:**
- Consumes: Tarefa 1.
- Produces:
  - `class Ambiente(StrEnum)` com `SANDBOX = "sandbox"` e `PRODUCAO = "producao"`;
  - `URL_DO_ASAAS: Mapping[Ambiente, str]` e `PREFIXO_DA_CHAVE: Mapping[Ambiente, str]`;
  - `ler_ambiente(ambiente: Mapping[str, str]) -> Ambiente`;
  - `Configuracao.ambiente: Ambiente`;
  - `ler_configuracao_do_banco(ambiente: Mapping[str, str]) -> ConfiguracaoDoBanco`, com
    `ambiente` e `url_banco` (o `url_banco` fora do `repr`), para a Tarefa 6.

- [ ] **Step 1: testes que falham** (`tests/unit/test_config.py`):
  - **Ambiente:**
    - `test_ambiente_ausente_falha`: `ConfiguracaoInvalida` com "VESPER_AMBIENTE não definida";
    - `test_ambiente_torto_falha[valor]` com `""`, `" producao"`, `"producao "`, `"PRODUCAO"`,
      `"Sandbox"`, `"prod"` e `"sandbox\n"`: "VESPER_AMBIENTE inválida", e o valor não está em
      `str(erro)`;
    - `test_url_vem_do_ambiente[sandbox|producao]`: `asaas_url` é
      `"https://api-sandbox.asaas.com/v3"` ou `"https://api.asaas.com/v3"`.
  - **URL:** `test_asaas_base_url_definida_e_recusada[valor]` com a URL do sandbox, a de
    produção, `""` e uma URL com marcador. A mensagem é "ASAAS_BASE_URL não é aceita", e o
    marcador está ausente (num booleano).
  - **Chave:**
    - `test_chave_do_outro_ambiente_e_recusada[producao-com-sandbox|sandbox-com-producao]`:
      "ASAAS_API_KEY é de sandbox, e VESPER_AMBIENTE é producao", e o contrário;
    - `test_chave_no_formato_antigo_e_recusada[sandbox|producao]`: "formato antigo";
    - `test_texto_que_nao_e_chave_do_asaas[...]`: só o prefixo, sem o cifrão (a forma
      `*_sem_cifrao`) e `"chave-de-teste"`. A mensagem é "ASAAS_API_KEY não é uma chave do Asaas
      (no painel, ponha o valor entre aspas simples)";
    - `test_nenhuma_recusa_traz_a_chave[...]`: para cada recusa de chave,
      `corpo_da_chave(chave)` não está em `str(erro)` nem em `repr(erro)` (booleano antes do
      `assert`).
  - **Banco:** `test_configuracao_do_banco_le_ambiente_e_url`; e
    `test_configuracao_do_banco_falha_sem_ambiente`.
  - **Guarda exata** (`tests/unit/test_sem_meta.py`):
    - `test_configuracao_le_so_as_variaveis_conhecidas`: as cinco da spec;
    - `test_configuracao_do_banco_le_so_ambiente_e_url`: `{"VESPER_AMBIENTE", "VESPER_DATABASE_URL"}`.
  - **Integração** (`tests/integracao/test_cli.py`):
    `test_configuracao_invalida_nao_abre_rede_nem_banco[...]`, com ambiente torto, URL definida e
    chave do outro ambiente. Sai com código 2, e `fake.recebidas == []`.
- [ ] **Step 2:** Rodar `uv run --frozen pytest tests/unit/test_config.py tests/unit/test_sem_meta.py -q`.
  Expected: os novos falham com `DID NOT RAISE` ou `AttributeError: Ambiente`.
- [ ] **Step 3: implementar, nesta ordem dentro de `ler_configuracao`:**
  1. `ler_ambiente`, sem `strip` nem `lower`;
  2. `"ASAAS_BASE_URL" in ambiente` recusa;
  3. a URL do banco, como hoje;
  4. a chave com `strip`, conferida contra `PREFIXO_DA_CHAVE`:
     - começa com o prefixo do outro ambiente: "é de …";
     - começa com `"$" + "aact_"` sem `prod_` nem `hmlg_`: formato antigo;
     - senão, "não é uma chave do Asaas", e também quando falta corpo depois do prefixo;
  5. o remetente, como hoje.

  `URL_SANDBOX` fica como alias de `URL_DO_ASAAS[Ambiente.SANDBOX]`.
- [ ] **Step 4:** Tirar o `ASAAS_BASE_URL` dos testes que o passavam e trocar
  `test_asaas_base_url` antigos pelos novos. No `.env.exemplo`, sai a linha e entra
  `VESPER_AMBIENTE=sandbox`, com um comentário. No README, a seção de configuração diz o mesmo.
- [ ] **Step 5:** Run: `uv run --frozen pytest -q -p no:cacheprovider`. Expected: tudo verde.
- [ ] **Step 6: mutantes da P1**, cada um com o patch e a entrada em `MUTANTES`:
  - `prod-ambiente-com-padrao` (ausente vira sandbox): vermelho em
    `test_ambiente_ausente_falha`, sintoma `DID NOT RAISE`;
  - `prod-ambiente-com-strip` (`.strip().lower()`): vermelho em
    `test_ambiente_torto_falha[ producao]` e `[PRODUCAO]`, sintoma `DID NOT RAISE`;
  - `prod-url-sobrescrevivel` (`ASAAS_BASE_URL` igual à do ambiente é aceita): vermelho em
    `test_asaas_base_url_definida_e_recusada[sandbox]`;
  - `prod-chave-sem-conferencia`: vermelho em `test_chave_do_outro_ambiente_e_recusada`;
  - `prod-chave-antiga-aceita`: vermelho em `test_chave_no_formato_antigo_e_recusada`;
  - `prod-chave-ecoada` (a mensagem leva `chave[-8:]`): vermelho em
    `test_nenhuma_recusa_traz_a_chave`, sintoma "a chave apareceu na mensagem".

  Rodar cada um com `provas/rodar_provas.py <nome>`. Expected: OK.
- [ ] **Step 7:** Commit `feat: VESPER_AMBIENTE escolhe a URL e a chave do Asaas`.

### Task 3: Saída e log em JSON

**Files:**
- Modify:
  - `src/vesper_cobranca/saneamento.py`, `src/vesper_cobranca/cli.py`;
  - `tests/unit/test_saneamento.py`, `tests/unit/test_cli_saida_unica.py` (se mudar a
    contagem de `.write`; o ponto único continua `_escrever`);
  - `provas/rodar_provas.py`.
- Create:
  - `tests/unit/test_modo_de_saida.py`, `tests/integracao/test_log_json.py`;
  - quatro patches em `provas/mutantes/`.

**Interfaces:**
- Produces:
  - `linha_json(campos: Mapping[str, object]) -> str`: `json.dumps(campos, ensure_ascii=True,
    separators=(",", ":"))`;
  - `class FormatoDeLogJson(logging.Formatter)`;
  - `class Modo(Enum)` com `TEXTO` e `JSON`;
  - `modo_de_saida(ambiente: Mapping[str, str]) -> Modo`;
  - `configurar_log(fluxo: TextIO | None = None, modo: Modo = Modo.TEXTO) -> logging.Handler`.
    Com `TEXTO` vai ao stderr, como hoje; com `JSON` vai ao stdout.

- [ ] **Step 1: testes que falham:**
  - **Modo:** `test_texto_so_com_sandbox_exato[...]`. `"sandbox"` dá `TEXTO`; `"producao"`,
    ausente, `" sandbox"` e `"SANDBOX"` dão `JSON`.
  - **Formatador:**
    - `test_log_json_uma_linha_por_registro`: um registro com argumentos que trazem `"\x1b"`,
      `"\u202e"` e quebra de linha (escapes no fonte) dá uma linha. O `json.loads` funciona, as
      chaves são exatamente `{"momento", "nivel", "origem", "evento", "mensagem"}`, e o `evento`
      é a primeira palavra;
    - `test_log_json_sem_traceback`: um registro com `exc_info` não tem "Traceback", e as chaves
      são as mesmas;
    - `test_log_json_mesmo_saneamento`: a `mensagem` é igual à linha do `FormatoDeLogSaneado`,
      sem o prefixo de hora, nível e nome.
  - **Ponta a ponta** (`tests/integracao/test_log_json.py`). Asaas falso com marcador no nome, no
    telefone, no e-mail e no valor; `VESPER_AMBIENTE=producao` e a chave falsa de produção;
    `configurar_log(StringIO, Modo.JSON)`:
    - `test_planejar_em_json_sem_dado_pessoal`;
    - `test_autorizar_em_json_sem_numero_nem_email`, com `ler_celular` e `ler_email` injetados
      com os marcadores;
    - `test_revogar_em_json`;
    - `test_enviar_recusado_em_json` (depende da Tarefa 4; entra lá).

    Em todos, nenhum marcador no stdout nem no log (booleano), `json.loads` em cada linha,
    `capsys.readouterr().err == ""`, e o `resumo_do_planejar` com os números certos.
  - **Relatório do enviar:** `test_relatorio_do_enviar_nao_tem_forma_json`. `_imprimir_envio` e
    `_imprimir_envio_email` com `Modo.JSON` levantam `RuntimeError`.
- [ ] **Step 2:** Rodar os testes novos. Expected: falham por `ImportError: Modo` ou
  `linha_json`.
- [ ] **Step 3: implementar.**
  - O `main` calcula o modo no começo, antes do `parse_args`, com o mesmo mapeamento que
    passaria à configuração.
  - Uma função `_saida(destino, modo, relogio, texto=None, **evento)` monta a linha. Com `TEXTO`,
    é o texto; com `JSON`, é o `linha_json` com `momento=relogio.agora()` em UTC ISO. Ela chama
    `_escrever`, que continua sendo o único `.write`. A linha JSON é ASCII e passa intacta pela
    marcação.
  - O `_imprimir` ganha o ramo JSON com os eventos `lembrete_do_dia`, `nao_planejada` e
    `resumo_do_planejar`.
  - O `executar` chama `configurar_log(modo=modo_de_saida(os.environ))` depois do `load_dotenv`.
- [ ] **Step 4:** Run: suíte inteira. Expected: verde. O modo `TEXTO` não muda nenhuma saída de
  hoje.
- [ ] **Step 5: mutantes:**
  - `prod-log-texto-em-producao` (o `configurar_log` ignora o modo): vermelho em
    `test_planejar_em_json_sem_dado_pessoal`, sintoma `JSONDecodeError` dentro do `assert`.
    Escrever o teste para virar `AssertionError` com "linha que não é JSON";
  - `prod-relatorio-com-nome` (o `lembrete_do_dia` leva `cliente_nome`): sintoma "dado pessoal
    no stdout";
  - `prod-json-com-traceback`: vermelho em `test_log_json_sem_traceback`;
  - `prod-texto-com-ambiente-invalido` (`modo_de_saida` devolve `TEXTO` quando não é
    `producao`): vermelho em `test_texto_so_com_sandbox_exato`.
- [ ] **Step 6:** Commit `feat: em produção a saída e o log saem só em JSON, sem dado pessoal`.

### Task 4: `enviar` travado em produção

**Files:**
- Modify: `src/vesper_cobranca/cli.py`, `tests/integracao/test_cli_envio.py`,
  `tests/integracao/test_log_json.py`, `provas/rodar_provas.py`
- Create: dois patches

**Interfaces:**
- Consumes: `Configuracao.ambiente` (Tarefa 2) e o modo JSON (Tarefa 3).

- [ ] **Step 1: testes que falham:**
  - `test_enviar_em_producao_recusa_sem_reservar`. Lembretes planejados por um `planejar` em
    sandbox com o mesmo banco; depois, `enviar` com `ambiente="producao"`. O resultado tem de
    ser:
    - código 2;
    - `SELECT count(*) FROM envios` = 0;
    - todo lembrete com `status = 'planejado'`;
    - nenhuma requisição nova no falso, conferida pelo tamanho de `recebidas` antes e depois;
    - uma linha JSON com "enviar recusado em producao".
  - `test_enviar_recusado_em_json`: no `tests/integracao/test_log_json.py`, com os marcadores.
- [ ] **Step 2:** Run. Expected: código 0 ou 1 em vez de 2, ou linhas em `envios`.
- [ ] **Step 3: implementar.**
  - **Onde:** entre `ler_configuracao` e `criar_engine`.
  - **Condição:** `configuracao.ambiente is Ambiente.PRODUCAO and (type(enviador) is
    EnviadorFalso or type(enviador_email) is EnviadorEmailFalso)`.
  - **Saída:** a mensagem da spec e `CODIGO_USO`.
- [ ] **Step 4:** Run: suíte. Expected: verde.
- [ ] **Step 5: mutantes:**
  - `prod-enviar-roda` (sem a trava): sintoma `assert 0 == 2` ou "linhas em envios";
  - `prod-enviar-recusa-tarde` (a trava depois do canal WhatsApp): sintoma "linhas em envios".
- [ ] **Step 6:** Commit `feat: em produção o enviar recusa enquanto os enviadores forem falsos`.

### Task 5: Verificador SCRAM e `segredos-do-banco`

**Files:**
- Create: `src/vesper_cobranca/db/scram.py`, `tests/unit/test_scram.py`,
  `tests/unit/test_cli_segredos.py`
- Modify: `src/vesper_cobranca/cli.py`, `pyproject.toml` (o `only_mutate` ganha
  `db/scram.py`)

**Interfaces:**
- Produces:
  - `verificador_scram(senha: str, *, sal: bytes, iteracoes: int = 4096) -> str`, com o formato
    `SCRAM-SHA-256$<i>:<sal b64>$<StoredKey b64>:<ServerKey b64>` (RFC 5802 e 7677, com o
    `pg_authid` do Postgres 17);
  - `@dataclass(frozen=True) SegredosDoBanco` com `senha_super`, `senha_dono`, `senha_sistema`,
    `sal_dono` e `sal_sistema`, as senhas fora do `repr`;
  - `sortear_segredos(sortear_bits: Callable[[int], int] = secrets.randbits, sortear_sal: Callable[[int], bytes] = os.urandom) -> SegredosDoBanco`.
    As senhas saem de `f"{sortear_bits(256):064x}"`;
  - `linhas_para_o_painel(segredos: SegredosDoBanco) -> list[str]`.

- [ ] **Step 1: testes que falham:**
  - **Conta conferida contra a RFC 7677:** `test_verificador_reproduz_o_exemplo_da_rfc_7677`.
    Com senha `pencil`, sal `W22ZaJ0SNY7soEsUEjb6gQ==` e 4096 iterações:
    - o `ServerKey` do verificador reproduz a `ServerSignature` da seção 3 da RFC sobre o
      `AuthMessage` de lá;
    - `sha256(ClientProof XOR HMAC(StoredKey, AuthMessage)) == StoredKey`.

    O implementador copia os valores da página da RFC (rfc-editor.org/rfc/rfc7677, seção 3) e
    confere cada um.
  - **Formato e sorteio:**
    - `test_formato_do_verificador`: `fullmatch` de
      `SCRAM-SHA-256\$4096:[A-Za-z0-9+/]{22}==\$[A-Za-z0-9+/]{43}=:[A-Za-z0-9+/]{43}=`;
    - `test_senhas_sorteadas_tem_256_bits_em_hexadecimal`, com o sorteio injetado.
  - **Linhas do painel:** `test_linhas_do_painel`. São seis, nesta ordem:
    - `VESPER_SUPER_SENHA=<hex>`;
    - `VESPER_DONO_VERIFICADOR='SCRAM-…'` e `VESPER_SISTEMA_VERIFICADOR='SCRAM-…'`;
    - `VESPER_DONO_URL=postgresql+psycopg://vesper_dono:<hex>@postgres:5432/vesper` e
      `VESPER_SISTEMA_URL=…vesper_sistema…`;
    - `ASAAS_API_KEY='cole aqui a chave de producao'`.

    Só os valores com `$` vão entre aspas simples.
  - **Comando:**
    - `test_segredos_do_banco_imprime_as_linhas_em_sandbox`, pelo `main`, com o sorteio
      injetado por parâmetro de teste;
    - `test_segredos_do_banco_recusa_em_json`: código 2, e nenhuma linha com 64 dígitos
      hexadecimais.
  - **Guarda exata:** `test_segredos_do_banco_le_so_o_ambiente`, que lê só `{"VESPER_AMBIENTE"}`.
- [ ] **Step 2:** Run. Expected: `ImportError`.
- [ ] **Step 3:** Implementar com `hashlib.pbkdf2_hmac("sha256", …)` e `hmac`. O subcomando
  `segredos-do-banco` roda antes de `ler_configuracao`.
- [ ] **Step 4:** Run: suíte. Expected: verde.
- [ ] **Step 5:** Commit `feat: segredos-do-banco gera as senhas e os verificadores SCRAM para o
  painel`. A cobertura é do mutmut, no fechamento.

### Task 6: Papéis, permissões medidas e `migrar`

**Files:**
- Create:
  - `docker/producao/postgres-init/papeis.psql`, `docker/producao/postgres-init/01-papeis.sh`;
  - `src/vesper_cobranca/db/permissoes.py`;
  - `tests/integracao/psql.py`, `tests/integracao/test_papeis.py`, `tests/integracao/test_migrar.py`;
  - sete patches.
- Modify:
  - `src/vesper_cobranca/cli.py`, `tests/integracao/conftest.py`;
  - `tests/unit/test_sem_meta.py`, `tests/guarda/test_producao.py` (criado aqui, cresce nas
    Tarefas 8 e 9);
  - `provas/rodar_provas.py`.

**Interfaces:**
- Consumes: `ler_configuracao_do_banco` (Tarefa 2), `verificador_scram` (Tarefa 5), o modo
  JSON (Tarefa 3).
- Produces:
  - `PAPEL_DONO = "vesper_dono"`, `PAPEL_DO_SISTEMA = "vesper_sistema"`;
  - `PERMISSOES: Mapping[str, tuple[str, ...]]`, com `empresas: ("SELECT",)` e as outras quatro
    tabelas com `("SELECT", "INSERT", "UPDATE")`. A Tarefa 7 acrescenta `execucoes_agendadas`;
  - `aplicar_permissoes(conexao: Connection, papel: str = PAPEL_DO_SISTEMA) -> None`;
  - `executar_psql(conexao, texto: str, variaveis: Mapping[str, str]) -> None`, no teste. Troca
    `:'x'` por `psycopg.sql.Literal` e `:"x"` por `psycopg.sql.Identifier`, e roda comando a
    comando.

- [ ] **Step 1: `papeis.psql` e `01-papeis.sh`, como na seção 4 da spec.**
  - **Variáveis:** `banco`, `dono`, `sistema`, `verificador_dono`, `verificador_sistema`.
  - **O `.sh`:** passa os nomes constantes e os verificadores de `$VESPER_DONO_VERIFICADOR` e
    `$VESPER_SISTEMA_VERIFICADOR`, com `psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER"
    --dbname "$POSTGRES_DB" -v … -f /docker-entrypoint-initdb.d/papeis.psql`. Não usa `set -u`
    nem `exit`, porque a imagem pode carregá-lo com `source`.
  - **Bit de execução:** `git update-index --chmod=+x`.
- [ ] **Step 2: guardas** (`tests/guarda/test_producao.py`):
  - `test_papeis_psql_so_usa_variaveis_citadas`: nenhuma linha começa com `\`, e toda referência
    `:` é `:'nome'` ou `:"nome"`;
  - `test_nomes_dos_papeis_batem`: as constantes do `.sh` são iguais a `PAPEL_DONO` e
    `PAPEL_DO_SISTEMA`.
- [ ] **Step 3: testes que falham** (`tests/integracao/test_papeis.py`).
  - **Fixture de módulo:**
    - recria `vesper_papeis_teste`;
    - cria os papéis `vesper_dono_papeis_teste` e `vesper_sistema_papeis_teste` pelo `papeis.psql`,
      com verificadores de senhas sorteadas;
    - antes do `papeis.psql`, devolve o padrão do cluster (`GRANT CONNECT ON DATABASE postgres,
      template1 TO PUBLIC`), para o teste não depender do que outra rodada deixou;
    - roda `migrar` como o dono, pelo `main`, com `ambiente="producao"`;
    - no fim, `DROP DATABASE`, `DROP ROLE` e o padrão do cluster de volta.
  - **Testes:**
    - `test_o_sistema_entra_com_a_senha_do_verificador`: a prova do SCRAM;
    - `test_o_sistema_nao_consegue[caso]`, com os casos da seção 4. Cada um espera
      `psycopg.errors.InsufficientPrivilege` ou `OperationalError` na conexão. O teste converte a
      exceção em nome de tipo e compara com o esperado, para virar `AssertionError`;
    - `test_o_dono_nao_e_superusuario`.
- [ ] **Step 4: testes que falham** (`tests/integracao/test_migrar.py`):
  - `test_migrar_aplica_e_concede` (eventos `migracao_concluida` e `permissoes_aplicadas` em
    JSON);
  - `test_migrar_recusa_superusuario` (código 2, nada migrado);
  - `test_migrar_falha_sem_o_papel_do_sistema` (código 1);
  - `test_migrar_e_idempotente`.
- [ ] **Step 5:** Run os dois arquivos. Expected: falham por `ImportError` ou comando
  desconhecido.
- [ ] **Step 6: implementar.**
  - **`aplicar_permissoes`:**
    - `REVOKE ALL ON ALL TABLES IN SCHEMA public FROM <papel>` e o mesmo para as sequências;
    - um `GRANT` por tabela da lista, com `psycopg.sql.Identifier`.
  - **`migrar`, no `cli`:**
    - recusa se `rolsuper` ou se o `current_user` é o papel do sistema;
    - roda `alembic.command.upgrade(Config("alembic.ini"), "head")` com a URL na opção (o `%`
      dobrado, como no conftest);
    - aplica as permissões e emite os eventos.
- [ ] **Step 7: suficiência medida.**
  - Na `tests/integracao/conftest.py`, a fixture de sessão cria ou atualiza o papel
    `vesper_sistema_teste` com senha sorteada e dá `CONNECT` no `vesper_teste`. Depois do
    `upgrade`, dá `USAGE` no `public` recriado e chama `aplicar_permissoes(..., "vesper_sistema_teste")`.
  - `url_banco` passa a devolver a URL desse papel.
  - Run: `uv run --frozen pytest tests/integracao -q -p no:cacheprovider`.
  - Expected: verde. Se algum teste der `InsufficientPrivilege`, registrar a operação e a
    tabela, e a lista muda só se o código de fato faz aquilo (VÃO 10 da spec, a sequência
    identity).
  - Registrar o resultado no ledger para o PR.
- [ ] **Step 8:** Guarda exata `test_migrar_le_so_ambiente_e_url`.
- [ ] **Step 9:** Run: suíte. Expected: verde.
- [ ] **Step 10: mutantes**, cada patch com sintoma nomeado pelo caso do
  `test_o_sistema_nao_consegue` ou pelo teste do `cli`:
  - `prod-papel-com-delete` (`DELETE` e `TRUNCATE` na lista);
  - `prod-papel-sem-update-envios` (vermelho num teste do `enviar` do `cli`: o primeiro que
    reserva);
  - `prod-temp-nao-revogado` (sem o `REVOKE ALL ON DATABASE`);
  - `prod-create-no-public` (`GRANT CREATE ON SCHEMA public`);
  - `prod-privilegio-padrao-amplo`: o `papeis.psql` ganha `ALTER DEFAULT PRIVILEGES FOR ROLE
    <dono> GRANT USAGE ON SCHEMAS` e `GRANT SELECT ON TABLES` ao sistema. Fica vermelho nos casos
    do esquema `outro` e de `alembic_version`;
  - `prod-connect-em-outro-banco` (sem o `REVOKE CONNECT` em `postgres` e `template1`): vermelho
    no caso da conexão ao banco `postgres`;
  - `prod-migrar-como-superusuario` (sem a recusa).
- [ ] **Step 11:** Commit `feat: papéis do banco com o mínimo medido e o comando migrar`.

### Task 7: Agendador do `planejar`, com a reserva do dia no banco

**Files:**
- Create:
  - `migrations/versions/0005_execucoes_agendadas.py`;
  - `src/vesper_cobranca/db/agendamento.py`, `src/vesper_cobranca/agendador.py`;
  - `tests/unit/test_agendador.py`, `tests/integracao/test_agendar.py`,
    `tests/integracao/test_migracao_0005.py`;
  - quatro patches.
- Modify:
  - `src/vesper_cobranca/db/modelos.py` (o modelo `ExecucaoAgendada`),
    `src/vesper_cobranca/db/permissoes.py` (`PERMISSOES` ganha a tabela);
  - `src/vesper_cobranca/cli.py`, `tests/integracao/conftest.py` (o TRUNCATE ganha a tabela);
  - `pyproject.toml` (o `only_mutate` ganha `agendador.py`), `provas/rodar_provas.py`.

**Interfaces:**
- Consumes: `Relogio`, `FUSO_SP`, `hoje_em_sao_paulo`, `ler_configuracao`, `obter_empresa_id`,
  `PERMISSOES` (Tarefa 6).
- Produces:
  - **migração 0005:** a tabela `execucoes_agendadas`, com as colunas:
    - `id` identity e `empresa_id`, com FK para `empresas`;
    - `tarefa`, texto, com CHECK `tarefa IN ('planejar')`;
    - `dia`, date, o dia de São Paulo;
    - `iniciada_em`, timestamptz;
    - `terminada_em`, timestamptz nula, e `codigo`, integer nulo.

    Restrições: `UNIQUE (empresa_id, tarefa, dia)` e CHECK
    `(terminada_em IS NULL) = (codigo IS NULL)`. O downgrade remove a tabela;
  - **`agendador`:**
    - `HORARIO = time(8, 5)`;
    - `proxima_execucao(agora: datetime) -> datetime`;
    - `class Diario(Protocol)`, com `reservar(dia: date, agora: datetime) -> bool`,
      `terminar(dia: date, agora: datetime, codigo: int) -> None` e `terminou(dia: date) -> bool`;
    - `rodar(relogio: Relogio, dormir: Callable[[float], None], deve_parar: Callable[[], bool],
      diario: Diario, executar: Callable[[], int]) -> None`;
  - **`db.agendamento`:**
    - `TAREFA_PLANEJAR = "planejar"`;
    - `class DiarioNoBanco`, que implementa `Diario`, com
      `__init__(self, engine: Engine, empresa_id: int, tarefa: str = TAREFA_PLANEJAR)`;
    - `reservar` faz `INSERT ... ON CONFLICT (empresa_id, tarefa, dia) DO NOTHING RETURNING id`
      numa transação própria, e cada chamada usa a sua;
  - **eventos de log** (logger `vesper_cobranca.agendador`): `agendador_iniciado`,
    `planejar_agendado_iniciado dia=`, `planejar_agendado_terminado dia= codigo=`,
    `planejar_agendado_ja_rodou dia=` e `planejar_agendado_sem_termino dia=`.

- [ ] **Step 1: testes que falham.**
  - **Unitários** (`tests/unit/test_agendador.py`). Usam relógio falso que anda a cada `dormir` e
    um `Diario` em memória que guarda a ordem das chamadas:
    - `test_proxima_execucao_[antes|depois|exatamente]_das_0805`;
    - `test_proxima_execucao_no_dia_da_mudanca_de_horario`, em 2018-11-04 em São Paulo, quando
      0h virou 1h;
    - `test_sobe_antes_das_0805_espera`;
    - `test_sobe_depois_das_0805_reserva_e_roda_uma_vez`;
    - `test_roda_uma_vez_por_dia_em_tres_dias`;
    - `test_dia_ja_terminado_nao_chama_e_emite_ja_rodou`;
    - `test_dia_reservado_sem_termino_nao_chama_e_emite_o_aviso`;
    - `test_reserva_vem_antes_do_planejar_e_o_termino_depois`;
    - `test_grava_o_codigo_de_saida[0|1|2]`;
    - `test_relogio_que_volta_nao_repete_o_dia`;
    - `test_nunca_dorme_mais_de_60_segundos`;
    - `test_para_quando_pedem_sem_cortar_o_planejar`.
  - **Integração** (`tests/integracao/test_agendar.py`). Rodam pelo `main(["agendar"], ...)`, com
    `executar_planejar`, `dormir` e `deve_parar` injetados e o banco de teste no papel do sistema:
    - `test_dois_agendar_no_mesmo_dia_o_segundo_nao_chama_o_planejar`;
    - `test_no_dia_seguinte_chama`;
    - `test_dois_agendar_ao_mesmo_tempo_so_um_chama`:
      - duas threads, cada uma com o seu engine, e uma barreira antes da reserva;
      - o `planejar` falso demora meio segundo e conta as chamadas sob trava;
      - Expected: 1 chamada;
    - `test_reserva_presa_por_outro_agendar_espera_e_nao_chama`. O teste é determinístico:
      - o teste abre uma transação que insere a linha do dia e não confirma;
      - um `agendar` numa thread fica esperando a linha única;
      - o teste confirma, e o `agendar` não chama nem levanta erro.

      Com `ROLLBACK` no lugar da confirmação, o `agendar` chama uma vez;
    - `test_reinicio_depois_de_rodada_sem_termino_nao_chama`: a linha é gravada direto, sem
      término, e o `agendar` emite `planejar_agendado_sem_termino`;
    - `test_planejar_a_mao_nao_toca_a_tabela`;
    - `test_agendar_confere_a_configuracao_ao_subir`: configuração torta dá código 2, sem dormir,
      sem reservar e sem chamar.
  - **Migração** (`tests/integracao/test_migracao_0005.py`):
    - a linha única recusa o segundo INSERT do mesmo dia;
    - o CHECK recusa término sem código e código sem término;
    - `tarefa` fora da lista é recusada;
    - o downgrade remove a tabela.
- [ ] **Step 2:** Run. Expected: `ImportError` e tabela inexistente.
- [ ] **Step 3: implementar.**
  - **Banco:** a migração 0005, o modelo, e `PERMISSOES` com
    `execucoes_agendadas: ("SELECT", "INSERT", "UPDATE")`. O TRUNCATE da conftest ganha a tabela.
  - **`rodar`:**
    - guarda em memória o último dia que já tratou, só para não ir ao banco a cada minuto. A
      garantia é a linha;
    - quando `agora_sp >= 08:05` e o dia ainda não foi tratado, chama `reservar`. Se reservou,
      chama `executar` e depois `terminar` com o código;
    - se não reservou, `terminou` decide entre `planejar_agendado_ja_rodou` e
      `planejar_agendado_sem_termino`;
    - dorme `min(60, segundos até a próxima)`.
  - **No `cli`, `agendar`:**
    - lê a configuração inteira, obtém o `empresa_id` e monta o `DiarioNoBanco`;
    - instala o tratamento de SIGTERM, que liga `deve_parar`;
    - o `executar` padrão é `subprocess.run(["vesper-cobranca", "planejar"]).returncode`, sem
      capturar a saída. O filho herda o stdout e o ambiente.

    O `dormir` padrão passa pela regra do `test_sem_relogio_solto`. Se ela barrar `time.sleep`,
    o lugar permitido é o `relogio.py`, ao lado do `RelogioDoSistema`.
- [ ] **Step 4:** Run: suíte. Expected: verde.
- [ ] **Step 5: mutantes:**
  - `prod-agenda-fora-da-hora` (`>=` vira `<`): vermelho em `test_sobe_antes_das_0805_espera`;
  - `prod-agenda-sem-reserva` (chama o `planejar` mesmo quando `reservar` devolve falso):
    vermelho em `test_dois_agendar_no_mesmo_dia_o_segundo_nao_chama_o_planejar`;
  - `prod-agenda-reserva-consulta-depois-insere` (`SELECT` e depois `INSERT` simples, com a
    `UNIQUE` mantida): vermelho em `test_reserva_presa_por_outro_agendar_espera_e_nao_chama`,
    com o sintoma `UniqueViolation`; o teste em sequência fica verde com ele;
  - `prod-agenda-retoma-sem-termino` (`ON CONFLICT ... DO UPDATE ... WHERE terminada_em IS NULL
    RETURNING id`, que retoma a rodada sem término): vermelho em
    `test_reinicio_depois_de_rodada_sem_termino_nao_chama`.
- [ ] **Step 6:** Commit `feat: agendar roda o planejar às 08:05 de São Paulo, uma vez por dia,
  com a reserva no banco`.

### Task 8: Imagem do sistema e a guarda dela

**Files:**
- Create:
  - `docker/producao/Dockerfile`, `docker/producao/Dockerfile.dockerignore`;
  - `ci/producao.py`, `ci/imagem.py`;
  - `tests/ci/test_producao.py`, `tests/ci/test_imagem.py`;
  - seis patches.
- Modify:
  - `tests/guarda/test_producao.py`, `tests/guarda/test_imagens_fixadas.py`;
  - `.github/dependabot.yml`, `tests/guarda/test_dependabot.py`;
  - `provas/rodar_provas.py`.

**Interfaces:**
- Consumes: `ci.imagens.imagens_do_dockerfile`, `sem_digest`; `ci.gitleaks` (a regex do
  Asaas).
- Produces:
  - **`ci.producao`:** `REGRAS_DO_DOCKERFILE: dict[str, Callable[[str], list[str]]]` com as
    chaves `digest`, `usuario`, `add_de_url`, `segredo`, `expose`; `problemas_do_ignore(texto:
    str) -> list[str]`;
  - **`ci.imagem`:** `conferir(tag: str, docker: Callable[[list[str], Mapping[str, str] | None], tuple[int, str]]) -> list[str]`
    e `main(argv) -> int`.

- [ ] **Step 1: testes de regra com exemplos bons e ruins** (`tests/ci/test_producao.py`):
  - `test_regra_aponta[regra-caso]`: cada regra devolve um problema que começa com
    `Dockerfile:` para cada exemplo ruim;
  - `test_regra_aceita_o_bom[regra]`.
  - **Exemplos ruins:**
    - `FROM python:3.13`;
    - `COPY --from=ghcr.io/astral-sh/uv:0.13.13`;
    - `USER root`, `USER 0`, `USER 0:0`, e sem `USER` na última etapa;
    - `ADD https://…`;
    - `ARG ASAAS_API_KEY`, `ENV VESPER_SENHA=x`;
    - `EXPOSE 8000`;
    - um ignore sem `*` e um com `!.env`.
- [ ] **Step 2: conferência da imagem** (`tests/ci/test_imagem.py`). Com um `docker` falso:
  - `test_conferir_aponta_root` (`id -u` → `0`);
  - `test_conferir_aponta_env_no_app`;
  - `test_conferir_aponta_enviar_que_nao_recusa` (código 0 ou linha não JSON);
  - `test_conferir_passa`;
  - `test_conferir_nunca_chama_inspect_nem_history`.
- [ ] **Step 3:** Run. Expected: `ImportError`.
- [ ] **Step 4: implementar.**
  - **Regras:** pela leitura de instruções do `ci/imagens.py`.
  - **`ci.imagem.conferir`:**
    - `docker run --rm --network none --entrypoint id <tag> -u`;
    - `docker run --rm --network none --entrypoint sh <tag> -c "test ! -e /app/.env"`;
    - `docker run --rm --network none -e VESPER_AMBIENTE=producao -e
      VESPER_DATABASE_URL=postgresql+psycopg://x:y@127.0.0.1:1/x -e ASAAS_API_KEY <tag>
      vesper-cobranca enviar`. Aqui a chave falsa vai só no ambiente do subprocesso, nunca no
      argumento. Espera código 2 e só linhas JSON.
- [ ] **Step 5: Dockerfile e ignore,** como a seção 5 da spec. O ignore é:
  - `*`;
  - `!pyproject.toml`, `!uv.lock`, `!.python-version`, `!README.md`, `!src/`, `!alembic.ini`,
    `!migrations/`;
  - `**/__pycache__`.
- [ ] **Step 6: guardas** (`tests/guarda/test_producao.py`):
  - `test_dockerfile_de_producao[regra]` e `test_ignore_de_producao`;
  - em `test_imagens_fixadas.py`, `test_uv_do_ci_e_da_imagem_de_producao_sao_a_mesma_versao` e
    `test_python_da_imagem_de_producao_e_o_da_p2`.
- [ ] **Step 7: construir e conferir localmente** (rede só para os registros de imagem e o
  PyPI):
  - `docker build --file docker/producao/Dockerfile --tag vesper-cobranca:local .`. Expected:
    sucesso;
  - `uv run --frozen python -m ci.imagem conferir vesper-cobranca:local`. Expected: "imagem
    conferida", código 0.
- [ ] **Step 8: dependabot.** Uma entrada `docker` em `/docker/producao` com o `ignore` do
  Python igual ao da P2, e o `ESPERADO` atualizado (cinco entradas).
- [ ] **Step 9: mutantes,** todos no arquivo, com vermelho em `test_dockerfile_de_producao[<regra>]`
  e sintoma igual ao texto do problema:
  - `prod-imagem-sem-digest`, `prod-imagem-root`, `prod-imagem-add-url`;
  - `prod-imagem-arg-segredo` (`ARG ASAAS_API_KEY`, sem valor);
  - `prod-imagem-expose`;
  - `prod-ignore-aberto` (vermelho em `test_ignore_de_producao`).
- [ ] **Step 10:** Commit `feat: imagem de produção com guarda e conferência`.

### Task 9: Compose de produção e a prova do zero

**Files:**
- Create: `compose.producao.yml`, `provas/producao/prova_do_zero.py`, catorze patches
- Modify: `ci/producao.py`, `tests/ci/test_producao.py`, `tests/guarda/test_producao.py`,
  `provas/rodar_provas.py`

**Interfaces:**
- Produces: `REGRAS_DO_COMPOSE: dict[str, Callable[[str, str], list[str]]]`, que recebe o texto
  do compose de produção e o de desenvolvimento. As chaves são `digest`, `proibidas`, `redes`,
  `volume`, `segredos_por_servico`, `dependencias`, `mesmo_postgres` e `endurecimento`.

- [ ] **Step 1: testes de regra** com exemplos ruins:
  - `ports`, `container_name`, `env_file`, `network_mode: host`, `privileged`;
  - `postgres` na rede `saida`; `interna` sem `internal: true`;
  - `ASAAS_API_KEY` nas `migracoes`; `${VESPER_DONO_URL}` no `sistema`; a mesma variável do
    painel em dois serviços; variável em `command`;
  - imagem sem digest; sistema sem `service_completed_successfully`;
  - Postgres diferente do de desenvolvimento;
  - endurecimento:
    - `sistema` sem `read_only` e `migracoes` com `read_only: false`;
    - `cap_drop` ausente, `[NET_RAW]` no lugar de `[ALL]`, e `cap_add` em qualquer serviço;
    - `security_opt` ausente no `sistema` e no `postgres`, ou com `no-new-privileges:false`;
    - `tmpfs` num caminho que não está na lista medida.
- [ ] **Step 2:** Run. Expected: falham.
- [ ] **Step 3:** Implementar as regras com `yaml.safe_load`, e falha fechada para YAML torto.
  Escrever o `compose.producao.yml` da seção 6 da spec, com:
  - `command: ["vesper-cobranca", "agendar"]` no sistema;
  - o healthcheck `pg_isready -h 127.0.0.1 -U vesper_super -d vesper`;
  - o endurecimento.

  A lista de `tmpfs` medidos começa vazia e só cresce pelo Step 5.
- [ ] **Step 4:** Guarda `test_compose_de_producao[regra]` no arquivo real. Run. Expected:
  verde.
- [ ] **Step 5: prova do zero** (`provas/producao/prova_do_zero.py`).
  - **Valores:** sorteia as senhas com `sortear_segredos` e põe os valores no ambiente do
    subprocesso, sem imprimir. O projeto é `vesper-prod-teste`, sempre com o `--env-file` vazio.
  - **Sobe** `postgres` e `migracoes` e espera as migrações terminarem com código 0.
  - **Mede o endurecimento antes:** sobe as `migracoes` e roda o `enviar` com `read_only`. Se
    algo pedir escrita, o erro diz o caminho. Esse caminho entra como `tmpfs`
    (`noexec,nosuid,nodev`), com o motivo no ledger e no PR. Se nada pedir, nenhum `tmpfs`.
  - **Confere:**
    - de dentro dos contêineres, sem `docker inspect`:
      - `NoNewPrivs: 1` nos três;
      - `CapEff: 0000000000000000` em `migracoes` e `sistema`;
      - `touch /x` falha neles;

      Lidos com `docker compose exec` e `docker compose run --rm --no-deps --entrypoint sh`;
    - com uma conexão como sistema pela rede interna, por um contêiner da imagem com
      `--network vesper-prod-teste_interna`: `CREATE TABLE` recusado e `SELECT` em `empresas`
      aceito;
    - `docker compose run --rm --no-deps sistema vesper-cobranca enviar`: código 2;
    - o superusuário não está em nenhum serviço além do Postgres (lido do arquivo).
  - **No fim:** `down -v` e uma linha de resultado.
  - **Nunca** sobe o serviço `sistema` com o agendador, para não chamar o Asaas.

  Run uma vez. Expected: "prova do zero: ok". Guardar a saída no scratchpad para o PR.
- [ ] **Step 6: mutantes** no arquivo, com vermelho em `test_compose_de_producao[<regra>]`:
  - `prod-compose-porta`, `prod-compose-postgres-na-saida`, `prod-compose-rede-aberta`;
  - `prod-compose-chave-nas-migracoes`, `prod-compose-url-do-dono-no-sistema`;
  - `prod-compose-env-file`, `prod-compose-sem-digest`, `prod-compose-sem-esperar-migracoes`;
  - `prod-compose-sistema-gravavel`, `prod-compose-migracoes-gravavel` (`read_only: false`);
  - `prod-compose-sistema-com-capacidades` (sem `cap_drop`), `prod-compose-migracoes-cap-parcial`
    (`[NET_RAW]`);
  - `prod-compose-sistema-sem-nnp`, `prod-compose-postgres-sem-nnp`.
- [ ] **Step 7:** Commit `feat: compose de produção, cada contêiner com os próprios segredos`.

### Task 10: CI

**Files:**
- Modify: `.github/workflows/ci.yml`, `tests/guarda/test_workflows.py`,
  `provas/rodar_provas.py`
- Create: dois patches

- [ ] **Step 1: o teste falha primeiro.** `COMANDOS` muda:
  - `"testes"` passa a ter `"uv sync --locked"`;
  - entra `"imagem"`, com:
    - `uv run --frozen pytest tests/guarda/test_producao.py -q -p no:cacheprovider`;
    - `docker build --file docker/producao/Dockerfile --tag vesper-cobranca:ci .`;
    - `uv run --frozen python -m ci.imagem conferir vesper-cobranca:ci`.

  Run `tests/guarda/test_workflows.py`. Expected: vermelho em
  `test_os_jobs_rodam_os_comandos_combinados`.
- [ ] **Step 2:** Mudar o `ci.yml`.
  - **Job `imagem`:** `timeout-minutes: 20`, com o checkout e o setup-uv iguais aos outros
    jobs.
  - **Job `testes`:** `uv sync --locked`.

  Run: `tests/guarda`. Expected: verde, com todas as regras dos workflows valendo para o job
  novo.
- [ ] **Step 3: mutantes:**
  - `prod-ci-frozen` (o `--locked` volta a `--frozen`);
  - `prod-ci-imagem-sem-conferencia` (sai o passo do `ci.imagem`).

  Os dois ficam vermelhos em `test_os_jobs_rodam_os_comandos_combinados`, com o sintoma da
  mensagem de hoje.
- [ ] **Step 4:** Commit `ci: uv sync --locked e o job da imagem de produção`.

### Task 11: ADRs 0003, 0004 e 0005

**Files:**
- Create: `docs/adr/0003-sem-webhook-do-asaas.md`, `docs/adr/0004-servidor-proprio.md`,
  `docs/adr/0005-segredos-no-painel.md`

- [ ] **Step 1:** Escrever no formato dos ADRs 0001 e 0002: status, data, decisores, contexto,
  decisão, opções, consequências.
  - **Evidência do 0003:**
    - `checagem.py` (`Motivo.PAGA`);
    - os dois `test_pagou_depois_do_planejar_nao_recebe`;
    - os mutantes `envio-ca3-sem-consulta`, `envio-ca3-consulta-ignorada` e
      `email-s-reconsulta-ignorada`. Conferidos em `MUTANTES`: os três desligam ou ignoram a
      reconsulta, e ficam vermelhos no `test_pagou_depois_do_planejar_nao_recebe` do seu canal.
  - **Links** da spec.
- [ ] **Step 2:** Guarda e commit `docs: ADRs da produção (webhook, servidor, segredos)`.

### Task 12: Runbook

**Files:**
- Create: `docs/producao/runbook.md`
- Modify: `README.md` (um link)

- [ ] **Step 1:** Usar o skill `engineering:deploy-checklist` para a forma: antes de começar,
  passos, conferência de cada passo, como desligar.
- [ ] **Step 2:** Escrever os passos 1 a 12 da seção 11 da spec.
  - **SSH:** não depende de a chave desligar a senha. O sshd desliga a senha e o root, o
    `sshd -T` confere, e uma conexão nova forçando senha tem de ser recusada antes de fechar a
    sessão atual.
  - **Endurecimento:** conferido de dentro dos contêineres, sem `docker inspect`.
  - **`.env.exemplo`:** o Easypanel não copia esse arquivo para o editor de ambiente.
  - **Citações:** cada afirmação sobre a Hostinger, o Easypanel, o Asaas e o Ubuntu leva link,
    conferido na página por um agente `web-fetch` antes do commit. O que não estiver documentado
    vai como VÃO.
- [ ] **Step 3:** Guarda e commit `docs: runbook da produção, parte 1`.

### Task 13: Fechamento

- [ ] **Step 1: mutmut** pelo `provas/mutmut/rodar.ps1`, com os módulos novos no `only_mutate`.
  Expected: nenhum mutante sobrevivente sem justificativa. Se houver, um teste novo, como nos
  PRs anteriores.
- [ ] **Step 2: suíte.** Run: `uv run --frozen pytest -q -p no:cacheprovider`. Expected: verde,
  com o total anotado.
- [ ] **Step 3: P1 completa duas vezes seguidas,** na tomada e com o tempo medido. Expected: as
  duas com o total novo e os resumos iguais. Registrar o tempo contra os 22,6 a 27,6 min de
  hoje; se passar de 30 min, avisar o dono (o gatilho do PR da pasta compartilhada).
- [ ] **Step 4: saídas da P1.** Grep por caminho local e pelo corpo das chaves falsas. Depois
  `git add provas/saidas`, a guarda e o commit.
- [ ] **Step 5: gitleaks** num clone temporário. Expected: nenhum achado.
- [ ] **Step 6: revisão final por revisor novo,** no modelo mais capaz, pelo
  `superpowers:requesting-code-review`, com a spec, o plano e o ledger. Os achados entram por
  `superpowers:receiving-code-review`, e cada correção segue RED→GREEN com a suíte verde.
- [ ] **Step 7: verificação do zero.** Num clone limpo:
  - `uv sync --locked`;
  - a suíte;
  - o build da imagem e o `ci.imagem conferir`;
  - a prova do zero do compose.
- [ ] **Step 8:** Push, PR para `main` com o resumo curto e os vermelhos antes de cada correção,
  e o CI acompanhado até verde. **Sem merge.**
