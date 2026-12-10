# Vesper Cobrança — Lembrete por e-mail com enviador FALSO Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** o lembrete de cobrança sai também por e-mail (D-3, D0, D+3), com autorização presa ao
endereço, num canal independente do WhatsApp, montado inteiro com `EmailMessage` e entregue a um
enviador falso que só guarda os bytes.

**Architecture:** módulos novos, sem tocar no caminho do WhatsApp:
- regra pura do endereço em `envio/endereco.py`;
- migração 0004, com as colunas e os CHECKs;
- autorização em `autorizacao_email.py`;
- textos e regra do nome em `envio/modelos_email.py`;
- montagem em `envio/mensagem_email.py` e enviador falso em `envio/enviador_email.py`;
- portões puros em `envio/portoes_email.py` e orquestração em `envio/orquestracao_email.py`.

A orquestração reaproveita `ForaDaJanela`, `NaoEnviado`, `_concluir`, `Barrado` e os portões
neutros do WhatsApp. A linha de comando ganha `autorizar-email` e `revogar-email`, e o `enviar`
passa a rodar os dois canais, cada um com a própria proteção contra erro.

**Tech Stack:** Python 3.13, uv, SQLAlchemy 2, psycopg 3, Alembic, Postgres 17, pytest, a
biblioteca `email` (política SMTP). mutmut 3.10 no container.

**Spec:** `docs/superpowers/specs/2026-12-09-email-falso.md`

## Global Constraints

- **Regras de sempre:**
  - nenhum `float` e nenhum relógio solto;
  - `empresa_id` em toda consulta e escrita;
  - falha fechada;
  - proibido afrouxar CHECK, FK ou teste para algo passar.
- **Log e saída só com ids.** Nunca telefone, endereço de e-mail (do cliente, digitado ou
  remetente), nome, corpo ou segredo. Exceções novas não recebem o valor.
- **Docker:** todo `docker compose` com `--env-file` apontando para o arquivo vazio do scratchpad
  (`vazio.env`, 0 bytes). Nunca rodar comando que imprima variáveis de ambiente ou configuração
  resolvida. Não abrir o `.env`. Para achar um programa, `command -v`, nunca `which`.
- **Nenhuma chamada ao sandbox e nenhuma conexão de rede.** Nada em `src` importa `smtplib`,
  `socket`, `imaplib` ou `poplib`, nem usa `make_msgid`.
- **A palavra `token` não aparece em `src`,** nem em comentário ou docstring. É a guarda
  `test_unico_token_em_src_e_o_header_do_asaas`. O `Message-ID` usa
  `f"{secrets.randbits(128):032x}"` (ponto E0 da spec, pendente do dono).
- **O caminho do WhatsApp não muda.** `git diff main` vazio em:
  - `src/vesper_cobranca/envio/orquestracao.py`;
  - `src/vesper_cobranca/envio/portoes.py`;
  - `src/vesper_cobranca/envio/enviador.py`;
  - `src/vesper_cobranca/envio/modelos.py`;
  - `src/vesper_cobranca/autorizacao.py`.

  Só `cli.py`, `config.py` e `db/modelos.py` mudam entre os arquivos existentes de `src`.
- **Nenhum caractere invisível ou parecido com outro literal** em código, teste ou documento:
  sempre o escape (`\u202e`, `\x1b`). As ferramentas Write e Edit transformam `\u` com 4
  hexadecimais no caractere literal. Arquivo com esse escape é gravado por heredoc com delimitador
  entre aspas simples, ou com um marcador trocado por script depois. A guarda (`tests/guarda`)
  roda antes de cada commit, depois do `git add`. Todo arquivo é gravado com LF.
- **Endereço, exatamente:**
  - o padrão é `([A-Za-z0-9_+-]+(?:\.[A-Za-z0-9_+-]+)*)@((?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63})`,
    compilado sem flag e usado só com `fullmatch`. Nunca `match`, `$`, `\w`, `\d` nem
    `IGNORECASE`;
  - parte local até 64, endereço até 254;
  - nenhum rótulo `xn--`;
  - o resultado é a parte local mais `@` mais o domínio em minúsculas, depois do `fullmatch`.
- **Motivos e detalhes, exatamente os da tabela do item 5 da spec.** Entre eles:
  - `nao_autorizado` e `optout_email`;
  - `email_invalido`;
  - `email_mudou_desde_autorizacao`, com detalhe `cliente=<id>`;
  - `remetente_nao_configurado` e `remetente_invalido`;
  - os detalhes de reserva `endereco_autorizado_mudou` e `email_mudou`.
- **Modelos:** `email_lembrete_vencimento` (D-3), `email_vencimento_hoje` (D0) e
  `email_fatura_em_aberto` (D+3). O id do enviador falso é `falso-email-<n>`.
- **Textos** do corpo, do assunto e da linha de comando: exatamente os da spec, itens 3, 6 e 8.
- **Marcador dos testes:** `MARCADOR = "Mq7Zx9Kd"`, de `tests/ids_externos.py`.
- **Endereços de teste** só em domínios reservados: `example.com`, `example.org` e
  `vesper.example`. O remetente dos testes é `cobranca@vesper.example`. O e-mail do cliente falso
  é `cliente@example.com`, o padrão de `FakeAsaas.adicionar_cliente`.
- **Ids de caso em ASCII simples** em todo `parametrize`.
- **Teste-alvo de mutante falha por asserção.** Nos alvos da validação, o resultado vai para uma
  variável antes do `assert`, para o valor de entrada não ir à saída do pytest.
- **P1 e P2 nunca ao mesmo tempo,** e nada mais mexe na árvore enquanto a P1 roda.
- **Comandos de teste:**
  - `uv run --frozen pytest <alvo> -q -p no:cacheprovider`;
  - os de integração precisam do Postgres no ar
    (`docker compose --env-file <vazio.env> up -d --wait`).
- **Commits** terminam com `Claude-Session: https://claude.ai/code/session_012E9xy7cEEMzXm8zqA6f936`.
  **PR sem merge.**

## Review Focus

1. **O cliente falso tem e-mail (`cliente@example.com`).** Todo teste do `enviar` pela linha de
   comando passa a ter lembretes de e-mail na seção nova, como `nao_autorizado`. Quem lê a saída
   inteira precisa vê-los listados um a um, com o mesmo código de saída de antes. Teste: Task 9,
   os testes de saída atualizados.
2. **A janela fecha entre os canais** (WhatsApp às 19:59:59, e-mail às 20:00): a seção do e-mail
   mostra a linha de fora da janela, nada é consultado para o e-mail, e a saída é 1. Teste:
   Task 9, `test_janela_fecha_entre_os_canais`.
3. **Valor de cobrança grande dobra a linha do `Subject`:** continua com oito cabeçalhos e nenhum
   cabeçalho novo. Teste: Task 6, `test_valor_grande_dobra_o_assunto_sem_cabecalho_novo`.
4. **O domínio do e-mail no Asaas mudou só de maiúsculas depois da autorização:** continua
   autorizado e recebe. Teste: Task 8, `test_dominio_so_mudou_maiusculas_continua_autorizado`.
5. **Cliente autorizado para os dois canais, com o telefone inválido:** o WhatsApp barra com
   `telefone_invalido`, e o e-mail sai. Teste: Task 9,
   `test_bloqueio_no_whatsapp_nao_impede_o_email`.

---

### Task 1: Endereço de e-mail (módulo puro) e a tabela de casos

**Files:**
- Create: `src/vesper_cobranca/envio/endereco.py`, `tests/enderecos_externos.py`,
  `tests/unit/test_endereco.py`
- Modify: `pyproject.toml` (`only_mutate` ganha `src/vesper_cobranca/envio/endereco.py`)

**Interfaces:**
- Produces:
  - `endereco_email(valor: object) -> str | None`;
  - `dominio_do_endereco(endereco: str) -> str`: o texto depois do `@`, para endereço já
    normalizado;
  - `LIMITE_DA_PARTE_LOCAL = 64` e `LIMITE_DO_ENDERECO = 254`;
  - em `tests/enderecos_externos.py`:
    - `RECUSADOS: dict[str, str]`, a tabela da spec, item 1, com o marcador;
    - `SEM_MARCADOR: tuple[str, ...]` e `NAO_TEXTO: tuple[object, ...]`;
    - `ACEITOS: dict[str, tuple[str, str]]`, com o id do caso, o valor e o normalizado;
    - `EMAIL = "cliente@example.com"` e `OUTRO_EMAIL = "outro@example.com"`;
    - `REMETENTE = "cobranca@vesper.example"`;
    - `INJECAO = ("cr", "lf", "crlf_bcc", "bcc_sozinho")`: os casos de cabeçalho, usados nas
      outras tarefas.

- [ ] **Step 1: tabela de casos.** Gravar `tests/enderecos_externos.py` por heredoc, com os
  escapes como no código.
  - `local_65` é `MARCADOR + "a" * 57 + "@example.com"`.
  - `total_255` é uma parte local de 64 com o marcador, `@`, e `"b" * 63 + "." + "c" * 63 + "." +
    "d" * 58 + ".com"`.
  - O aceito de 254 é igual, com `"d" * 57`.
  - `rotulo_64` é `MARCADOR + "@" + "a" * 64 + ".com"`.

  Um teste confere os tamanhos (`len`) desses quatro.
- [ ] **Step 2: testes que falham.** Em `tests/unit/test_endereco.py`:
  - `test_endereco_recusado[<caso>]`, para cada chave de `RECUSADOS`:
    `resultado = endereco_email(RECUSADOS[caso])` e `assert resultado is None`;
  - `test_sem_marcador_e_nao_texto_sao_recusados`;
  - `test_endereco_aceito[<caso>]`: `resultado == normalizado`;
  - `test_dominio_vai_para_minusculas`: `resultado = endereco_email("Ana@Example.COM")` e
    `assert resultado == "Ana@example.com"`;
  - `test_parte_local_nao_muda`: `endereco_email("Maria@example.com") != endereco_email("maria@example.com")`;
  - `test_limites_exatos`: parte local 64 aceita e 65 recusada, endereço 254 aceito e 255
    recusado, rótulo 63 aceito e 64 recusado;
  - `test_padrao_compilado_sem_flag`: `_ENDERECO.flags == re.UNICODE` (o padrão de str sem flag),
    e o texto do padrão não contém `\w`, `\d` nem `$`;
  - `test_dominio_do_endereco`: `dominio_do_endereco("a@b.example") == "b.example"`.
- [ ] **Step 3:** rodar `uv run --frozen pytest tests/unit/test_endereco.py -q -p no:cacheprovider`.
  Expected: FAIL na importação (`endereco` não existe).
- [ ] **Step 4: implementação.** `endereco_email` em `src/vesper_cobranca/envio/endereco.py`, com
  o padrão das Global Constraints em `_ENDERECO`. A ordem:
  1. `isinstance(valor, str)`;
  2. `fullmatch`;
  3. os tamanhos;
  4. `dominio = grupo 2 .lower()`;
  5. nenhum rótulo `startswith("xn--")`.

  O docstring do módulo diz a regra e o porquê das minúsculas depois do `fullmatch`.
- [ ] **Step 5:** rodar o mesmo comando. Expected: PASS. Acrescentar o arquivo a `only_mutate`
  no `pyproject.toml`.
- [ ] **Step 6: commit.** `git add` dos quatro arquivos, depois a guarda
  (`uv run --frozen pytest tests/guarda -q -p no:cacheprovider`), e o commit
  `feat: regra do endereço de e-mail (só ASCII, fullmatch, sem punycode)`.

### Task 2: Migração 0004, o modelo e a sincronização sem tocar na autorização

**Files:**
- Create: `migrations/versions/0004_autorizacao_de_email.py`,
  `tests/integracao/test_migracao_0004.py`
- Modify: `src/vesper_cobranca/db/modelos.py` (classe `Cliente`: três colunas e dois CHECKs),
  `tests/integracao/test_sincronizacao.py`, `tests/integracao/test_migracao_0003.py`

**Interfaces:**
- Consumes: `endereco_email` e `ACEITOS` / `RECUSADOS` (Task 1).
- Produces: as colunas `clientes.autorizado_email` (bool, não nulo, padrão `false`),
  `autorizado_email_em` (timestamptz, nulo) e `autorizado_email_endereco` (text, nulo). Os CHECKs:
  - `ck_clientes_autorizacao_email`:
    `(autorizado_email AND autorizado_email_em IS NOT NULL AND autorizado_email_endereco IS NOT NULL) OR (NOT autorizado_email AND autorizado_email_em IS NULL AND autorizado_email_endereco IS NULL)`;
  - `ck_clientes_autorizado_email_endereco_formato`:
    `autorizado_email_endereco IS NULL OR (char_length(autorizado_email_endereco) <= 254 AND char_length(split_part(autorizado_email_endereco, '@', 1)) <= 64 AND autorizado_email_endereco ~ '^[A-Za-z0-9_+-]+(\.[A-Za-z0-9_+-]+)*@([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$' AND split_part(autorizado_email_endereco, '@', 2) !~ '(^|\.)xn--')`.

  O texto é o mesmo na migração e em `db/modelos.py`.

- [ ] **Step 1: testes que falham.** Em `tests/integracao/test_migracao_0004.py`, no padrão de
  `test_migracao_0003.py`:
  - `test_clientes_existentes_ficam_sem_autorizacao_de_email`: depois do upgrade, os três campos
    são `false`, nulo e nulo;
  - `test_endereco_fora_do_formato_e_recusado[<caso>]`: um `UPDATE` direto com flag, data e o
    endereço levanta `IntegrityError` com o nome do CHECK de formato na mensagem. Os casos são os
    da CA2 da spec: `Ana@Example.COM`, `a..b@example.com` e os de `RECUSADOS` `punycode`,
    `local_65`, `total_255`, `lf`, `local_com_acento`, `cirilico_no_dominio` e `kelvin`;
  - `test_toda_saida_de_endereco_email_passa_no_check`: cada normalizado de `ACEITOS` é aceito;
  - `test_estado_incoerente_e_recusado[...]` e `test_estados_coerentes_sao_aceitos[...]`;
  - `test_downgrade_para_0003_remove_e_o_upgrade_volta_sem_autorizacao`:
    - com um cliente autorizado, o downgrade para `0003` remove as três colunas;
    - registra em WARNING `migracao_0004_downgrade autorizacoes_email_removidas=1`, e a linha não
      tem o endereço;
    - o upgrade para `head` traz as colunas com o cliente não autorizado.

  Em `tests/integracao/test_sincronizacao.py`, `test_sincronizacao_nao_toca_na_autorizacao_de_email`:
  com o cliente autorizado direto no banco, um `planejar` com o e-mail trocado no Asaas falso
  mantém flag, data e endereço.

  Em `tests/integracao/test_migracao_0003.py`, `test_downgrade_para_0002_revoga_e_o_upgrade_volta_ao_esquema`:
  a lista exata de avisos depois do downgrade passa a ser
  `["migracao_0004_downgrade autorizacoes_email_removidas=0", "migracao_0003_downgrade autorizacoes_whatsapp_revogadas=1"]`.
  Rodar antes da implementação para ver o teste de hoje ainda verde, e depois dela para ver o
  vermelho que a lista nova corrige.
- [ ] **Step 2:** rodar os dois arquivos. Expected: FAIL (as colunas não existem).
- [ ] **Step 3: implementação.**
  - A migração `0004` (`down_revision = "0003"`): no upgrade, `add_column` e
    `create_check_constraint`; no downgrade, conta com `SELECT count(*) … WHERE autorizado_email`,
    faz o `log.warning` no logger `vesper_cobranca.migracao` e remove os CHECKs e as colunas.
  - O modelo `Cliente`, com um comentário de que só os comandos de e-mail mudam esses campos.
- [ ] **Step 4:** rodar de novo. Expected: PASS. Depois a suíte de integração inteira
  (`tests/integracao`). Expected: tudo verde, porque os testes da 0003 sobem até `head`.
- [ ] **Step 5: commit.** `feat: migração 0004 com a autorização de e-mail presa ao endereço`.

### Task 3: Autorização de e-mail (módulo)

**Files:**
- Create: `src/vesper_cobranca/autorizacao_email.py`, `tests/integracao/test_autorizacao_email.py`

**Interfaces:**
- Consumes: `endereco_email` (Task 1); as colunas (Task 2); `ClienteNaoEncontrado` e
  `ResultadoRevogacao`, de `vesper_cobranca.autorizacao`.
- Produces:
  - `class MotivoRecusaEmail(Enum)`, com `CLIENTE_SEM_EMAIL = "cliente_sem_email_valido"`,
    `DIGITADO_INVALIDO = "email_digitado_invalido"` e
    `EMAIL_DIFERENTE = "email_diferente_do_asaas"`;
  - `class EmailRecusado(Exception)`: `__init__(self, asaas_id: str, motivo: MotivoRecusaEmail)`,
    com a mensagem `cliente=<id> motivo=<valor>`;
  - `class SituacaoEmail(Enum)`, com `NOVA = "nova"`, `MESMO_ENDERECO = "mesmo_endereco"` e
    `OUTRO_ENDERECO = "outro_endereco"`;
  - `@dataclass(frozen=True) ResultadoAutorizacaoEmail(asaas_id: str, situacao: SituacaoEmail, autorizado_em: datetime)`;
  - `conferir_cliente_para_autorizar_email(engine: Engine, empresa_id: int, asaas_id: str) -> None`;
  - `autorizar_email(engine: Engine, empresa_id: int, asaas_id: str, email_digitado: str, agora: datetime) -> ResultadoAutorizacaoEmail`;
  - `revogar_email(engine: Engine, empresa_id: int, asaas_id: str) -> ResultadoRevogacao`.

- [ ] **Step 1: testes que falham.** Cliente `cus_1` gravado pelo `planejar` com o Asaas falso,
  como em `test_autorizacao.py`:
  - `test_autoriza_com_o_email_do_asaas`: `NOVA`, e os três campos gravados com o endereço
    normalizado;
  - `test_mesmo_endereco_mantem_a_data`: autorizar de novo com outro `agora` devolve
    `MESMO_ENDERECO` com a data antiga, e o banco não muda;
  - `test_reautorizar_com_outro_endereco_e_consentimento_novo`: o e-mail do banco muda,
    autorizar com o novo devolve `OUTRO_ENDERECO`, e o endereço e a data gravados são os novos;
  - `test_email_diferente_e_recusado`: `EmailRecusado(EMAIL_DIFERENTE)`, e os três campos seguem
    nulos;
  - `test_parte_local_com_outra_caixa_e_recusada`: Asaas `Cliente@example.com` e digitado
    `cliente@example.com` dão `EMAIL_DIFERENTE`;
  - `test_dominio_em_maiusculas_autoriza_normalizado`: Asaas `cliente@EXAMPLE.com` e digitado
    `cliente@example.COM` autorizam, com `cliente@example.com` gravado;
  - `test_digitado_invalido_e_recusado_sem_eco[<caso>]`, para `RECUSADOS` inteiro:
    - `DIGITADO_INVALIDO`, nada muda;
    - o marcador não aparece em `str`, `repr` nem `args` da exceção, nem no `caplog`, nem nas
      linhas da tabela `clientes`;
  - `test_cliente_sem_email_aceito_e_recusado[apostrofo|sem_email|vazio|lista_virgula]`, nos dois
    pontos: `conferir_cliente_para_autorizar_email` e `autorizar_email` levantam
    `CLIENTE_SEM_EMAIL`;
  - `test_cliente_inexistente`: `ClienteNaoEncontrado` nos três;
  - `test_revogar_limpa_os_tres_campos` e `test_revogar_sem_autorizacao_nao_muda`
    (`mudou is False`);
  - `test_autorizacao_de_email_nao_toca_no_whatsapp`: os campos do WhatsApp continuam iguais
    depois de autorizar e revogar o e-mail;
  - `test_log_so_com_id`: as linhas do `caplog` são exatamente as do item 3 da spec.
- [ ] **Step 2:** rodar `tests/integracao/test_autorizacao_email.py`. Expected: FAIL na
  importação.
- [ ] **Step 3: implementação** no desenho de `autorizacao.py`. Uma função lê o cliente com o
  e-mail já conferido por `endereco_email`, com `travar: bool`. `autorizar_email` a chama com
  `travar=True` dentro de `engine.begin()`. A comparação é entre as formas normalizadas.
- [ ] **Step 4:** rodar de novo. Expected: PASS.
- [ ] **Step 5: commit.** `feat: autorização de e-mail presa ao endereço`.

### Task 4: Linha de comando, `autorizar-email` e `revogar-email`

**Files:**
- Modify: `src/vesper_cobranca/cli.py`
- Create: `tests/integracao/test_cli_autorizacao_email.py`

**Interfaces:**
- Consumes: Task 3.
- Produces:
  - `main(..., ler_email: Callable[[], str] | None = None)`;
  - as constantes `PERGUNTA_EMAIL` e `SEM_TERMINAL_EMAIL` e o dicionário `_RECUSA_EMAIL`, com os
    textos do item 3 da spec;
  - `_ler_email_do_terminal() -> str`, igual a `_ler_celular_do_terminal`: levanta `_SemTerminal`
    sem terminal e usa `getpass.getpass(PERGUNTA_EMAIL)`;
  - os subcomandos `autorizar-email` e `revogar-email`, com o argumento `asaas_id`, e
    `_ID_DO_CLIENTE.fullmatch` para os quatro comandos de autorização.

- [ ] **Step 1: testes que falham,** espelhando `tests/integracao/test_cli_autorizacao.py`:
  - **sem pergunta:** `test_cliente_sem_email_aceito_nao_pergunta` (o leitor falha se chamado;
    saída exata de `CLIENTE_SEM_EMAIL`; código 2) e `test_cliente_inexistente_nao_pergunta`;
  - **leitura:** `test_sem_terminal_recusa` (com `sys.stdin` sem terminal; saída
    `SEM_TERMINAL_EMAIL`; código 2) e `test_entrada_cancelada_ou_vazia_nao_muda_nada[eof|ctrl_c|vazia]`
    (a vazia cai em `DIGITADO_INVALIDO`);
  - **textos exatos:** `test_autoriza_e_mostra_a_data`, `test_mesmo_endereco_avisa_e_nao_muda` e
    `test_outro_endereco_avisa_a_substituicao`, cada um com a linha exata da spec e código 0;
  - `test_email_diferente_mostra_a_dica_da_caixa`: a linha exata de `EMAIL_DIFERENTE`, código 2;
  - `test_email_mudou_enquanto_o_operador_digitava`: o leitor troca `clientes.email` para
    `OUTRO_EMAIL` e devolve `EMAIL`. Dá `EMAIL_DIFERENTE`, código 2, e nada gravado;
  - `test_revogar_email_e_revogar_sem_autorizacao`: as duas linhas exatas;
  - **sem eco:** `test_digitado_com_marcador_nao_aparece[<caso de INJECAO e lista_virgula>]`: nem
    na saída, nem no `caplog`;
  - **erros de uso:** `test_email_em_qualquer_posicao_nao_aparece[...]`. É o mesmo desenho de
    `test_numero_em_qualquer_posicao_nao_aparece`, com `EMAIL` no lugar do número, nos dois
    comandos novos e em cada posição;
  - **leitor:** `test_executar_usa_o_terminal_para_o_email`, que espelha o teste do `executar`
    do arquivo de hoje.
- [ ] **Step 2:** rodar o arquivo novo. Expected: FAIL (comando desconhecido).
- [ ] **Step 3: implementação** em `cli.py`, seguindo os ramos de `autorizar-whatsapp` e
  `revogar-whatsapp`. Um `except EmailRecusado` ao lado do `except CelularRecusado`, com
  `_RECUSA_EMAIL[recusa.motivo].format(cliente=_texto(recusa.asaas_id))` e código 2. O docstring
  do módulo e o `description` do analisador citam os comandos novos.
- [ ] **Step 4:** rodar o arquivo novo e `tests/integracao/test_cli_autorizacao.py`. Expected:
  PASS nos dois.
- [ ] **Step 5: commit.** `feat: comandos autorizar-email e revogar-email`.

### Task 5: Textos do e-mail e a regra do nome

**Files:**
- Create: `src/vesper_cobranca/envio/modelos_email.py`, `docs/modelos-email.md`,
  `tests/unit/test_modelos_email.py`
- Modify: `pyproject.toml` (`only_mutate`)

**Interfaces:**
- Consumes: `validar_parametro` e `ParametroInvalido`, de `envio/modelos.py`; `formatar_reais`;
  `Etapa`.
- Produces:
  - `LIMITE_DO_NOME = 100`;
  - `class NomeGenerico(Enum)`, com `LONGO = "longo"` e `PARECE_LINK = "parece_link"`;
  - `@dataclass(frozen=True) ModeloEmail(nome: str, assunto: str, saudacao: str, saudacao_generica: str, frase: str, chamada: str)`:
    - `assunto` e `frase` usam `{{2}}` (valor) e `{{3}}` (vencimento);
    - `saudacao` usa `{{1}}` (nome);
  - `MODELO_EMAIL_POR_ETAPA: Mapping[Etapa, ModeloEmail]` (`MappingProxyType`);
  - `RODAPE`, as três linhas aprovadas, unidas por `\n`, e `ASSINATURA = "Vesper"`:
    `Se já pagou, desconsidere esta mensagem.`,
    `Nosso link de pagamento é sempre do Asaas. Desconfie de qualquer outro.` e
    `Se tiver dúvidas ou não quiser mais receber estes lembretes por e-mail, responda a esta mensagem.`;
  - `escolher_nome(nome: str) -> str | NomeGenerico`: levanta `ParametroInvalido` (posição 1)
    quando `validar_parametro` recusa;
  - `renderizar_assunto(modelo: ModeloEmail, valor: str, vencimento: str) -> str`;
  - `renderizar_corpo(modelo: ModeloEmail, nome: str | NomeGenerico, valor: str, vencimento: str, link: str) -> str`;
  - `montar_assunto(modelo, valor_centavos: int, vencimento: date) -> str` e
    `montar_corpo(modelo, nome: str | NomeGenerico, valor_centavos: int, vencimento: date, link: str) -> str`.
    Formatam com `formatar_reais` e `f"{vencimento:%d/%m/%Y}"` e chamam os de cima.

- [ ] **Step 1: testes que falham.**
  - `test_modelo_por_etapa`: os três nomes.
  - `test_textos_exatos[D-3|D0|D+3]`: valor 123456, vencimento 13/03/2026 e link
    `https://sandbox.asaas.com/i/exemplo`. O assunto e o corpo são exatamente os da spec, item 6,
    com o nome `Ana`.
  - `test_saudacao_generica[...]`: o corpo com `NomeGenerico.LONGO` começa com `Olá!` (ou
    `Olá.` no D+3), seguido de uma linha em branco.
  - `test_documento_igual_ao_codigo`: para cada modelo, a seção `## <nome>` de
    `docs/modelos-email.md` tem:
    - a linha `Assunto: ` + `renderizar_assunto(modelo, "{valor}", "{vencimento}")`;
    - um bloco ```` ```text ```` igual a
      `renderizar_corpo(modelo, "{nome}", "{valor}", "{vencimento}", "{link}")`;
    - a linha `Saudação genérica: ` + a saudação genérica.

    O documento também tem, antes das etapas, um bloco ```` ```text ```` com o rodapé e a
    assinatura, igual a `RODAPE + "\n\n" + ASSINATURA`.
  - `test_rodape_exato`: `RODAPE` é exatamente as três linhas aprovadas, e `ASSINATURA == "Vesper"`.
  - `test_rodape_so_promete_o_que_o_portao_do_link_garante`: todo host em todo valor de
    `HOSTS_DE_FATURA` (de `envio/link.py`) é `asaas.com` ou termina em `.asaas.com`.
  - `test_assunto_e_ascii_imprimivel[0|1|123456789012]`: `isascii()` e `isprintable()` nos três
    modelos.
  - `test_nome_que_parece_link_vira_generico[<caso>]`. O resultado é `NomeGenerico.PARECE_LINK`
    para:
    - `https://exemplo.com`, `Ana http://x.example`, `www.exemplo.com` e `WWW.EXEMPLO.COM`;
    - `exemplo.com`, `Ana exemplo.com.br` e `ana@example.com`;
    - `Ana.Paula` (o custo declarado);
    - largura total, `\uff57\uff57\uff57\uff0e\uff45\uff58\uff0e\uff43\uff4f\uff4d`;
    - ponto ideográfico, `exemplo\u3002com`;
    - cirílico, `\u043f\u0440\u0438\u043c\u0435\u0440.\u0440\u0444`;
    - `Ana Bcc: x@example.com`.
  - `test_nome_legitimo_passa_igual[...]`: `LEGITIMOS` de `tests/textos_externos.py`, `J. Silva`,
    `Maria Ltda.` e `São Paulo Comércio`.
  - `test_nome_barrado_pela_validacao_do_whatsapp[<caso>]`: levanta `ParametroInvalido`, e
    `str(erro)` não tem o nome. Os casos são `rlo`, `achado`, `largura_zero`, `tab_quebra` e
    `separadores` de `MALICIOSOS`, mais `Ana\r\nBcc: x@example.com` e cinco espaços seguidos.
  - `test_limite_do_nome`: 100 caracteres passam igual; 101 e 10.000 dão `NomeGenerico.LONGO`; 50
    emojis fora do BMP passam (são 50 pontos de código).
  - `test_validacao_vem_antes_do_tamanho`: 101 caracteres com `\u202e` levantam
    `ParametroInvalido`.
  - `test_nome_com_marcador_de_substituicao_fica_literal`: o nome `{{4}} {{2}}` aparece igual na
    saudação, e o resto do corpo não muda.
- [ ] **Step 2:** rodar `tests/unit/test_modelos_email.py`. Expected: FAIL na importação.
- [ ] **Step 3: implementação.**
  - A saudação é `modelo.saudacao.replace("{{1}}", nome)` (uma passada, sobre o texto do
    modelo), ou a genérica. Assunto e frase trocam `{{2}}` e `{{3}}` numa passada só, como
    `renderizar` do WhatsApp.
  - O corpo é `"\n\n".join((saudacao, frase, chamada + "\n" + link, RODAPE, ASSINATURA)) + "\n"`.
  - `escolher_nome` segue a ordem da spec:
    1. `validar_parametro(1, nome)`;
    2. `len(nome) > LIMITE_DO_NOME` dá `LONGO`;
    3. `_parece_link(unicodedata.normalize("NFKC", nome))` dá `PARECE_LINK`;
    4. senão, o nome.
  - `_parece_link` procura:
    - `"://"`, `"www."` em `casefold()`, ou `"@"`;
    - um ponto em `".\u3002"` na posição `i > 0`, com `not texto[i-1].isspace()` e
      `texto[i+1:i+3]` de tamanho 2 com `isalpha()`.
  - `docs/modelos-email.md` vai por heredoc, no formato de `docs/modelos-whatsapp.md`.
- [ ] **Step 4:** rodar de novo. Expected: PASS. Acrescentar o arquivo a `only_mutate`.
- [ ] **Step 5: commit.** `feat: textos do lembrete por e-mail e a regra do nome`.

### Task 6: Montagem da mensagem, enviador falso e guarda de rede

**Files:**
- Create: `src/vesper_cobranca/envio/enviador_email.py`,
  `src/vesper_cobranca/envio/mensagem_email.py`, `tests/unit/test_mensagem_email.py`,
  `tests/unit/test_enviador_email_falso.py`
- Modify: `tests/unit/test_sem_meta.py` (guarda de rede), `pyproject.toml` (`only_mutate`)

**Interfaces:**
- Consumes: `endereco_email` e `dominio_do_endereco` (Task 1); `FalhaEnviador`, de
  `envio/enviador.py`; `FUSO_SP`.
- Produces:
  - `@dataclass(frozen=True) MensagemEmail(remetente: str, destinatario: str, dados: bytes)`, com
    `field(repr=False)` nos três;
  - `class EnviadorEmail(Protocol)`, com `enviar(self, mensagem: MensagemEmail) -> str`;
  - `class EnviadorEmailFalso`:
    - `__init__(self, *, falhar_quando: Callable[[MensagemEmail], bool] | None = None)`;
    - `chamadas: list[MensagemEmail]`;
    - `enviar` devolve `f"falso-email-{n}"` e levanta `FalhaEnviador("falha_simulada")`;
    - tem uma trava;
  - `montar_mensagem(remetente: str, destino: str, assunto: str, corpo: str, agora: datetime) -> MensagemEmail`
    em `mensagem_email.py`;
  - `class MensagemRecusada(ValueError)`: `__init__(self, campo: str)`, com o campo `remetente`,
    `destino` ou `assunto`, mensagem `<campo> fora da forma aceita` e o atributo `campo`. Nunca
    recebe o valor.

- [ ] **Step 1: testes que falham.** Remetente `REMETENTE`, destino `EMAIL`, `agora` =
  `datetime(2026, 3, 10, 15, 0, tzinfo=UTC)`. Cada teste lê os bytes de volta com
  `email.message_from_bytes(m.dados, policy=email.policy.default)`.
  - `test_cabecalhos_exatos`: `sorted(msg.keys())` é a lista ordenada dos oito do item 6 da spec,
    sem repetição.
  - `test_cabecalhos_nos_bytes_crus`: o bloco antes de `\r\n\r\n`, sem as dobras, tem exatamente
    oito linhas, e nenhuma começa com `Bcc`, `Cc` ou `Reply-To`.
  - `test_from_e_to_sao_os_enderecos_puros`: as linhas cruas `From: cobranca@vesper.example` e
    `To: cliente@example.com`.
  - `test_to_e_o_endereco_sem_nome`: `msg["To"].addresses[0].display_name == ""`.
  - `test_date_vem_do_relogio`: `msg["Date"] == "Tue, 10 Mar 2026 12:00:00 -0300"`.
  - `test_instante_sem_fuso_e_recusado`: `ValueError`.
  - `test_message_id_no_formato`:
    `re.fullmatch(r"<[0-9a-f]{32}@vesper\.example>", msg["Message-ID"])`. Com o remetente
    `Cobranca@vesper.example`, o domínio continua o do remetente.
  - `test_dois_envios_tem_message_id_diferentes`.
  - `test_montagem_nao_consulta_nome_de_maquina`: `monkeypatch` troca por funções que levantam
    `AssertionError` em `socket.getfqdn`, `gethostname`, `gethostbyname`, `gethostbyname_ex`,
    `gethostbyaddr`, `getaddrinfo` e `getnameinfo`. A montagem passa, e uma lista de chamadas
    fica vazia.
  - `test_corpo_e_texto_puro`:
    - `get_content_type() == "text/plain"`, charset `utf-8`, CTE `quoted-printable`;
    - `not msg.is_multipart()`;
    - `msg.get_content() == corpo`;
    - `b"text/html"` não está nos bytes.
  - `test_valor_grande_dobra_o_assunto_sem_cabecalho_novo`: um assunto de 90 caracteres dá
    `msg["Subject"]` igual a ele e oito cabeçalhos.
  - `test_montagem_recusa_endereco_nao_normalizado[remetente|destino]-[<caso>]`: para
    `INJECAO`, `lista_virgula`, `nome_de_exibicao`, `Ana@Example.COM` e o endereço com LF no fim
    (`lf_no_fim`), dá `MensagemRecusada` com
    `campo` certo, e o marcador não aparece em `str(erro)` nem em `erro.args`.
  - `test_montagem_recusa_assunto_fora_do_ascii[cr|lf|acento]`: `MensagemRecusada("assunto")`, sem
    o valor.

  Em `test_enviador_email_falso.py`:
  - `test_guarda_toda_chamada_e_numera_os_ids`;
  - `test_falha_simulada_tambem_e_guardada`;
  - `test_repr_nao_mostra_enderecos_nem_bytes`;
  - `test_chamadas_simultaneas_nao_perdem_registro`, no desenho do teste do enviador do WhatsApp.

  Em `test_sem_meta.py`, `test_src_nao_abre_rede_de_email`: a AST de cada `.py` de `src` não tem
  `import`/`from` de `smtplib`, `socket`, `imaplib` ou `poplib`, nem o nome ou atributo
  `make_msgid`.
- [ ] **Step 2:** rodar os três arquivos. Expected: FAIL na importação; a guarda passa, porque
  `src` ainda não tem nada disso.
- [ ] **Step 3: implementação de `montar_mensagem`.**
  1. Recusar instante sem fuso.
  2. Conferir `endereco_email(remetente) == remetente` e `endereco_email(destino) == destino`.
  3. Conferir o assunto com `isascii()` e `isprintable()`.
  4. Montar o `EmailMessage(policy=email.policy.SMTP)` e preencher `From`, `To`, `Subject`,
     `Date` (`email.utils.format_datetime(agora.astimezone(FUSO_SP))`) e `Message-ID`
     (`f"<{secrets.randbits(128):032x}@{dominio_do_endereco(remetente)}>"`).
  5. `set_content(corpo, subtype="plain", charset="utf-8", cte="quoted-printable")`.
  6. Devolver `MensagemEmail(remetente, destino, msg.as_bytes())`.

  As conferências dos passos 2 e 3 levantam `MensagemRecusada(<campo>)`.
- [ ] **Step 4:** rodar de novo. Expected: PASS. Acrescentar os dois arquivos a `only_mutate`.
- [ ] **Step 5: commit.** `feat: montagem do e-mail e enviador falso, sem rede`.

### Task 7: Portões do e-mail (puros)

**Files:**
- Create: `src/vesper_cobranca/envio/portoes_email.py`, `tests/unit/test_portoes_email.py`
- Modify: `pyproject.toml` (`only_mutate`)

**Interfaces:**
- Consumes: `Barrado`, de `envio/portoes.py`; `Decisao` e `Motivo`; `endereco_email`;
  `escolher_nome`, `NomeGenerico` e `ParametroInvalido`.
- Produces:
  - `REMETENTE_NAO_CONFIGURADO = Barrado("remetente_nao_configurado", None, True)` e
    `REMETENTE_INVALIDO = Barrado("remetente_invalido", None, True)`;
  - `portao_autorizacao_email(autorizado: bool, optout_email: bool) -> Barrado | None`. Dá
    `nao_autorizado` antes de `optout_email`, os dois com falha `False`;
  - `portao_endereco(email: str | None) -> str | Barrado`. Dá `email_invalido`, falha `True`;
  - `portao_endereco_autorizado(destino: str, endereco_autorizado: str | None, cliente_asaas_id: str) -> Barrado | None`.
    Dá `email_mudou_desde_autorizacao`, `cliente=<id>`, falha `True`;
  - `portao_remetente(remetente: str | None) -> str | Barrado`. `None` ou `""` dá
    `REMETENTE_NAO_CONFIGURADO`, um valor recusado por `endereco_email` dá `REMETENTE_INVALIDO`, e
    um valor aceito dá a forma normalizada;
  - `portao_checagem_email(decisao: Decisao, etapa: Etapa) -> Barrado | None`: o corpo de
    `portao_checagem` com `Canal.EMAIL`;
  - `portao_nome(nome: str) -> str | NomeGenerico | Barrado`. `ParametroInvalido` dá
    `Barrado("parametro_invalido", str(erro), True)`.

- [ ] **Step 1: testes que falham.**
  - `test_portao_autorizacao_email[...]`: os quatro estados.
  - `test_portao_endereco`: o aceito devolve o normalizado; `None`, `""` e cada caso de
    `INJECAO` dão `email_invalido`, com o detalhe `None`.
  - `test_portao_endereco_autorizado`: igual passa; diferente ou `None` barra com
    `cliente=cus_1`.
  - `test_portao_remetente[...]`:
    - `None` e `""` dão não configurado;
    - `INJECAO`, `lista_virgula`, `nome_de_exibicao`, `sem_ponto_no_dominio` e `REMETENTE + "\n"`
      dão inválido;
    - `Cobranca@Vesper.Example` dá `Cobranca@vesper.example`.
  - `test_portao_checagem_email`: decisão sem motivo e com `LembreteDoDia(etapa, Canal.EMAIL)`
    passa; só com o de WhatsApp dá `etapa_mudou`; e os motivos da checagem passam adiante como em
    `test_portoes.py`.
  - `test_portao_nome`: um legítimo, `NomeGenerico.PARECE_LINK`, `NomeGenerico.LONGO` e o barrado
    com `parametro_invalido`, cujo detalhe não tem o nome.
- [ ] **Step 2:** rodar `tests/unit/test_portoes_email.py`. Expected: FAIL na importação.
- [ ] **Step 3: implementação.** As funções acima, puras, com o docstring do módulo igual ao de
  `envio/portoes.py`, adaptado.
- [ ] **Step 4:** rodar de novo. Expected: PASS. Acrescentar o arquivo a `only_mutate`.
- [ ] **Step 5: commit.** `feat: portões puros do envio de e-mail`.

### Task 8: Orquestração do envio de e-mail

**Files:**
- Create: `src/vesper_cobranca/envio/orquestracao_email.py`, `tests/integracao/test_envio_email.py`

**Interfaces:**
- Consumes: Tasks 1, 3, 5, 6 e 7, e de `envio/orquestracao.py`: `ForaDaJanela`, `NaoEnviado`,
  `_concluir`, `PLANEJADO`, `PENDENTE`, `ENVIADO`, `FALHOU`, `FALHA_NO_ENVIO` e
  `AUTORIZACAO_MUDOU`. De `envio/portoes.py`: `FORA_DA_JANELA`, `RESERVADO_POR_OUTRA`,
  `LEMBRETE_MUDOU`, `barrado_por_envio_anterior`, `portao_cliente` e `portao_link`.
- Produces:
  - `@dataclass(frozen=True) EnviadoEmail(lembrete_id: int, cobranca_asaas_id: str, etapa: Etapa, modelo: str, id_provedor: str)`;
  - `@dataclass(frozen=True) RelatorioDeEnvioEmail(hoje: date, enviados: tuple[EnviadoEmail, ...], nao_enviados: tuple[NaoEnviado, ...], houve_falha: bool)`;
  - `ENDERECO_AUTORIZADO_MUDOU = "endereco_autorizado_mudou"` e `EMAIL_MUDOU = "email_mudou"`;
  - `enviar_lembretes_email(engine: Engine, leitor: LeitorAsaas, enviador: EnviadorEmail, relogio: Relogio, empresa_id: int, hosts_de_fatura: frozenset[str], remetente: str | None) -> RelatorioDeEnvioEmail`.

- [ ] **Step 1: testes que falham.** Auxiliares no desenho de `tests/integracao/test_envio.py`:
  - `_preparar(banco, empresa_id, *cobrancas, autorizar=True, nome=..., email=EMAIL)`: Asaas
    falso, `planejar` e `autorizar_email`;
  - `_enviar(..., relogio=None, remetente=REMETENTE)`;
  - `_motivos(relatorio)`, `_envios(banco)` e `_mensagens(enviador)`, que lê os bytes de volta.

  As corridas usam `fake.ao_consultar_cobranca`, como no WhatsApp. Testes:
  - `test_nao_autorizado_nao_recebe` e `test_optout_email_nao_recebe_mesmo_autorizado`;
  - `test_autorizado_recebe_a_mensagem_exata`:
    - assunto e corpo decodificado exatos da spec (D0, nome `Cliente Teste`);
    - `From` e `To` puros;
    - `envios` com `('pay_1', <empresa>, 'email', 'email_vencimento_hoje', 'enviado', None, 'falso-email-1')`;
  - `test_modelo_e_assunto_por_etapa[D-3|D0|D+3]`;
  - `test_email_invalido_no_banco_nao_envia[<caso de INJECAO>|lista_virgula|nome_de_exibicao|apostrofo]`.
    O e-mail do Asaas falso é trocado depois da autorização, seguido de outro `planejar`. Dá
    `email_invalido`, saída com falha, e o marcador fora do relatório e do `caplog`;
  - `test_email_mudou_depois_da_autorizacao_nao_envia`:
    `("pay_1", "email_mudou_desde_autorizacao", "cliente=cus_1")`, `houve_falha` verdadeiro, e
    `OUTRO_EMAIL` fora do `caplog`;
  - `test_reautorizado_com_o_endereco_novo_volta_a_receber`;
  - `test_dominio_so_mudou_maiusculas_continua_autorizado`;
  - `test_sem_remetente_nada_reserva_e_depois_envia`:
    - com `remetente=None`, sai `remetente_nao_configurado`, nada em `envios` e nenhuma requisição
      a `/payments/` (`fake.recebidas`);
    - depois, com `REMETENTE`, no mesmo dia, sai enviado;
  - `test_sem_remetente_nao_autorizado_continua_nao_autorizado`: sai `nao_autorizado`, sem falha;
  - `test_remetente_invalido_nao_envia[<caso>]`: os casos de `portao_remetente`;
  - `test_remetente_com_dominio_maiusculo_sai_normalizado`;
  - **o resto da tabela do item 5:**
    - `test_pagou_depois_do_planejar_nao_recebe`;
    - `test_falha_na_consulta_nao_envia`;
    - `test_cobranca_de_outro_cliente_no_asaas_nao_envia`;
    - `test_link_ausente_ou_fora_do_dominio_nao_envia[ausente|outro_host]`;
  - `test_nome_com_caractere_proibido_nao_envia_nem_reserva[rlo|achado|largura_zero|tab_quebra]`;
  - `test_nome_com_cara_de_link_recebe_saudacao_generica[...]`, com o log
    `envio_email_nome_generico lembrete=<n> motivo=parece_link` e sem o nome no `caplog`;
  - `test_nome_acima_do_limite_vira_saudacao_generica`;
  - `test_falha_do_enviador_marca_falhou_e_os_outros_seguem`;
  - `test_mensagem_recusada_na_montagem_nao_reserva_e_os_outros_seguem`. Um `monkeypatch` de
    `orquestracao_email.montar_mensagem` levanta `MensagemRecusada("destino")` só no primeiro
    lembrete. O primeiro sai `("pay_1", "mensagem_invalida", "destino")` com falha, sem linha em
    `envios`, e o segundo é enviado;
  - `test_reexecucao_nao_reenvia` e `test_pendente_deixado_por_queda_nao_e_reenviado`;
  - **corridas:**
    - `test_lembrete_cancelado_entre_selecao_e_reserva_nao_e_enviado`;
    - `test_revogado_durante_a_execucao_nao_recebe`;
    - `test_optout_durante_a_execucao_nao_recebe`;
    - `test_reautorizado_com_outro_endereco_durante_a_execucao_nao_envia`, com o detalhe
      `endereco_autorizado_mudou`;
    - `test_endereco_autorizado_muda_e_o_email_volta_durante_a_execucao_nao_envia`;
    - `test_email_muda_durante_a_execucao_nao_envia`, com o detalhe `email_mudou`;
    - `test_reservado_por_outra_execucao_entre_selecao_e_reserva`;
  - **janela:** `test_fora_da_janela_no_inicio_nao_consulta_nem_envia[07:59|20:00]` e
    `test_janela_que_fecha_no_meio`;
  - **outros dias:** `test_lembrete_de_dia_anterior_nao_e_enviado`. Lembretes de e-mail de ontem
    e de anteontem, inseridos direto, de cliente autorizado: continuam `planejado`, ficam fora do
    relatório, nenhuma requisição a `/payments/` sai para eles, e o enviador não é chamado;
  - `test_relatorio_e_log_sem_email`: nem `EMAIL` nem `REMETENTE` aparecem no `caplog` (texto e
    argumentos) nem no `repr` do relatório;
  - `test_whatsapp_nao_e_tocado`: o lembrete e os envios de WhatsApp continuam iguais.
- [ ] **Step 2:** rodar `tests/integracao/test_envio_email.py`. Expected: FAIL na importação.
- [ ] **Step 3: implementação** no desenho de `envio/orquestracao.py`, com a ordem da tabela do
  item 5 da spec:
  - `_lembretes_do_dia` filtra `canal == Canal.EMAIL.value`;
  - `_processar` chama os portões; a reconsulta usa
    `ClienteParaRegra(telefone=None, email=destino, optout_whatsapp=True, optout_email=False)`;
  - a montagem: `montar_assunto`, `montar_corpo` e `montar_mensagem` com `relogio.agora()`, antes
    da segunda conferência da janela. `MensagemRecusada` vira
    `Barrado("mensagem_invalida", erro.campo, True)`; qualquer outra exceção sobe;
  - `_reservar` é o `INSERT … SELECT` condicional, com o `EXISTS` das quatro condições do item 5,
    o `FOR SHARE` e o `ON CONFLICT`;
  - `_por_que_nao_reservou` devolve os detalhes do item 5;
  - sem eco do id: no relatório e no log, `cobranca` é `None` quando o motivo é
    `id_fora_do_formato`, e o id do lembrete em todo outro motivo. Decide pelo motivo, como
    `orquestracao.py:145`, e nunca pelo id que volta na decisão. É o que mantém o verde do
    `ids-j` (spec, P1);
  - os logs são exatamente os do item 9.
- [ ] **Step 4:** rodar de novo e depois `tests/integracao/test_envio.py`. Expected: PASS nos dois.
- [ ] **Step 5: commit.** `feat: envio de e-mail com os portões do WhatsApp e reserva própria`.

### Task 9: Remetente na configuração e o `enviar` com os dois canais

**Files:**
- Modify: `src/vesper_cobranca/config.py`, `src/vesper_cobranca/cli.py`,
  `tests/unit/test_config.py`, `tests/unit/test_sem_meta.py`,
  `tests/integracao/test_cli_envio.py`, `tests/integracao/test_log_saneado.py` (os dois
  `_linha_antiga` ganham `autorizar_email: bool = False`)

**Interfaces:**
- Consumes: Task 8; `EnviadorEmail` e `EnviadorEmailFalso` (Task 6).
- Produces:
  - `Configuracao.email_remetente: str | None = field(default=None, repr=False)`, lido de
    `VESPER_EMAIL_REMETENTE` sem `strip`; vazio vira `None`;
  - `main(..., enviador_email: EnviadorEmail | None = None)`;
  - `_imprimir_envio_email(relatorio: RelatorioDeEnvioEmail, saida: TextIO) -> None`.

- [ ] **Step 1: testes que falham.**
  - `test_config.py`:
    - `test_remetente_e_opcional`;
    - `test_remetente_sem_strip`: `"a@b.example\n"` fica igual;
    - `test_repr_nao_mostra_o_remetente`.
  - `test_sem_meta.py`: o conjunto de `test_configuracao_le_so_as_variaveis_conhecidas` ganha
    `VESPER_EMAIL_REMETENTE`.
  - **Atualizar os testes de hoje** da lista da spec (item 8). Nenhuma asserção sai:
    - `test_saida_lista_enviados_e_nao_enviados_sem_telefone` e `test_saida_sem_lembretes`:
      acrescentar à lista esperada a linha em branco e a seção do e-mail exata. Com o cliente
      falso sem autorização de e-mail, são as linhas `nao_autorizado`;
    - `test_codigo_0_com_bloqueios_legitimos`: em vez de `linhas[-4:]`, a fatia da seção do
      WhatsApp (do cabeçalho dela até o resumo dela) e a seção do e-mail inteira, as duas exatas;
    - `test_codigo_1_quando_o_enviador_falha`: o resumo conferido é o da seção do WhatsApp, e a
      seção do e-mail é conferida exata;
    - os dois testes do id fora do formato (E12): `_linha_antiga(..., autorizar=True, autorizar_email=True)`
      e o remetente no ambiente. A asserção de hoje, a da linha do lembrete de WhatsApp, fica
      igual, caractere por caractere, e continua a primeira depois do código de saída. Logo depois
      dela, uma asserção nova e separada:
      `[linha for linha in saida.split("\n") if linha.startswith(f"{lembrete_email} | ")] == [f"{lembrete_email} | - | D0 | id_fora_do_formato | -"]`.
      Assim o alvo e o sintoma do `ids-i` não mudam. As listas do log ganham
      `envio_email_nao_realizado lembrete=<n> cobranca=None motivo=id_fora_do_formato detalhe=None`
      e a segunda `cobranca_nao_planejada`. `MARCADOR not in` continua sobre a saída e o log
      inteiros, e as zero requisições também.

    Rodar cada um antes da implementação, para ver o vermelho pelo motivo certo.
  - Testes novos em `test_cli_envio.py`, com o ambiente de teste ganhando `VESPER_EMAIL_REMETENTE`
    só onde o caso pede. O e-mail é autorizado pelo `autorizar-email` com `ler_email`:
    - `test_saida_do_email_lista_enviados_sem_endereco_nem_nome`: as linhas exatas, e nem `EMAIL`
      nem `REMETENTE` nem o nome na saída ou no `caplog`;
    - `test_falha_do_whatsapp_nao_impede_o_email`: `falhar_quando` no enviador de WhatsApp; o
      e-mail é enviado, saída 1;
    - `test_bloqueio_no_whatsapp_nao_impede_o_email`: telefone inválido no Asaas falso;
    - `test_erro_inesperado_no_whatsapp_nao_impede_o_email`:
      - `monkeypatch` de `cli.enviar_lembretes` levanta `RuntimeError(MARCADOR)`;
      - a linha `Erro inesperado no canal WhatsApp (RuntimeError): canal interrompido; o que já foi enviado está registrado na tabela envios`;
      - o log `erro_inesperado canal=whatsapp tipo=RuntimeError …`, sem o marcador;
      - o e-mail é enviado, saída 1;
    - `test_erro_inesperado_no_email_mantem_o_whatsapp`: o mesmo com `cli.enviar_lembretes_email`.
      A seção do WhatsApp aparece inteira, o envio de WhatsApp está em `envios`, saída 1;
    - `test_banco_indisponivel_num_canal_nao_impede_o_outro[whatsapp|email]`: `OperationalError`
      com o marcador nos parâmetros; a linha do item 8, sem o marcador;
    - `test_falha_e_bloqueio_do_email_nao_impedem_o_whatsapp`;
    - `test_janela_fecha_entre_os_canais`: `RelogioDeFuncao` dá 19:59 no WhatsApp e 20:00 no
      e-mail. A linha `Fora da janela de envio (08:00–20:00, America/Sao_Paulo): agora são 20:00. Nenhum e-mail foi enviado.`,
      nenhuma requisição para o e-mail, saída 1;
    - `test_sem_remetente_autorizado_sai_1_e_nao_autorizado_sai_0`;
    - `test_comando_so_aceita_o_enviador_de_email_falso`: com uma subclasse, código 2, nenhum
      canal roda e nenhuma requisição sai;
    - `test_remetente_nunca_aparece_na_saida_nem_no_log`.
- [ ] **Step 2:** rodar os arquivos. Expected: FAIL nos novos e nos atualizados (a seção do e-mail
  não existe).
- [ ] **Step 3: implementação.**
  - `ler_configuracao` lê a variável.
  - No `main`, o `enviar` confere os dois enviadores antes de ler a configuração.
  - O WhatsApp roda como hoje; se levantar `ForaDaJanela`, imprime a mensagem de hoje e devolve
    2, sem rodar o e-mail.
  - Cada canal fica num `try` próprio, com `except OperationalError` e `except Exception`. Os logs
    e as linhas são os do item 8 da spec, com `local_do_erro`.
  - A seção do WhatsApp é impressa logo depois do canal dele, antes de o e-mail começar.
  - O `ForaDaJanela` do e-mail imprime a linha da janela fechada entre os canais.
  - O código final é 1 se qualquer canal falhou.
  - O docstring do módulo e a ajuda do `enviar` citam o e-mail.
- [ ] **Step 4:** rodar `tests/unit` e `tests/integracao`. Expected: tudo verde. Conferir o CA13:
  `git diff main --stat -- <os cinco arquivos do WhatsApp>` vazio.
- [ ] **Step 5: commit.** `feat: enviar roda WhatsApp e e-mail, cada canal com a própria proteção`.

### Task 10: Paridade entre os canais

**Files:**
- Create: `tests/integracao/test_paridade_dos_canais.py`

**Interfaces:**
- Consumes: `enviar_lembretes` e `enviar_lembretes_email`.

- [ ] **Step 1: o teste.** `TRADUCAO = {"telefone_mudou_desde_autorizacao": "email_mudou_desde_autorizacao", "optout_whatsapp": "optout_email"}`.
  - `test_tabela_de_traducao_tem_exatamente_dois_pares`.
  - `test_mesmo_resultado_nos_dois_canais[<cenario>]`, com os cenários da CA12. Para cada um:
    1. preparar o cliente autorizado nos dois canais;
    2. aplicar o cenário aos dois contatos ao mesmo tempo (trocar o telefone **e** o e-mail no
       cenário do contato diferente; opt-out nos dois; o envio anterior e a reserva de outra
       execução nos dois lembretes);
    3. rodar `enviar_lembretes` e `enviar_lembretes_email`.

    Comparar `(enviado ou não, TRADUCAO.get(motivo, motivo), detalhe, falha)` por lembrete, e
    `houve_falha`. No cenário fora da janela no começo, as duas funções levantam `ForaDaJanela`
    com o mesmo `agora_sp`.
- [ ] **Step 2:** rodar. Expected: PASS. É teste de caracterização das Tasks 8 e 9. Para ver que
  ele pega divergência: trocar à mão, na árvore, `"nao_autorizado"` por `"nao_autorizado_email"`
  em `portoes_email.py`, ver o vermelho e desfazer.
- [ ] **Step 3: commit.** `test: paridade dos motivos entre WhatsApp e e-mail`.

### Task 11: P1 — os quarenta e um mutantes do e-mail

**Files:**
- Create: `provas/mutantes/email-*.patch` (41)
- Modify: `provas/rodar_provas.py` (`MUTANTES` e constantes de alvo), `provas/saidas/*`; patches
  antigos que deixarem de aplicar

**Interfaces:**
- Consumes: os testes das Tasks 1 a 9.

Os alvos, um por mutante. O nome do mutante é o da tabela da spec, e o sintoma exato é fixado ao
ver o vermelho:

| Mutante | Alvo |
|---|---|
| `email-a` | `tests/unit/test_endereco.py::test_endereco_recusado[lf]` |
| `email-b` | `…::test_endereco_recusado[local_com_acento]` |
| `email-c` | `…::test_endereco_recusado[kelvin]` |
| `email-d` | `…::test_endereco_recusado[local_65]` |
| `email-e` | `…::test_endereco_recusado[total_255]` |
| `email-f` | `…::test_endereco_recusado[punycode]` |
| `email-g` | `…::test_dominio_vai_para_minusculas` |
| `email-h` | `…::test_endereco_recusado[ponto_duplo]` |
| `email-i` | `tests/integracao/test_migracao_0004.py::test_endereco_fora_do_formato_e_recusado[dominio_maiusculo]` |
| `email-j` | `…::test_estado_incoerente_e_recusado[<flag verdadeira, endereço nulo>]` |
| `email-k` | `tests/integracao/test_autorizacao_email.py::test_email_diferente_e_recusado` |
| `email-l` | `…::test_reautorizar_com_outro_endereco_e_consentimento_novo` |
| `email-m` | `tests/integracao/test_cli_autorizacao_email.py::test_email_mudou_enquanto_o_operador_digitava` |
| `email-n` | `tests/integracao/test_envio_email.py::test_nao_autorizado_nao_recebe` |
| `email-o` | `…::test_optout_email_nao_recebe_mesmo_autorizado` |
| `email-p` | `…::test_email_mudou_depois_da_autorizacao_nao_envia` |
| `email-q` | `…::test_endereco_autorizado_muda_e_o_email_volta_durante_a_execucao_nao_envia` |
| `email-r` | `…::test_email_muda_durante_a_execucao_nao_envia` |
| `email-s` | `…::test_pagou_depois_do_planejar_nao_recebe` |
| `email-t` | `…::test_autorizado_recebe_a_mensagem_exata` |
| `email-u` | `…::test_fora_da_janela_no_inicio_nao_consulta_nem_envia[20:00]` |
| `email-v` | `…::test_janela_que_fecha_no_meio` |
| `email-w` | `…::test_lembrete_cancelado_entre_selecao_e_reserva_nao_e_enviado` |
| `email-x` | `…::test_reservado_por_outra_execucao_entre_selecao_e_reserva` |
| `email-y` | `…::test_pendente_deixado_por_queda_nao_e_reenviado` |
| `email-z` | `…::test_lembrete_de_dia_anterior_nao_e_enviado` |
| `email-aa` | `…::test_sem_remetente_nada_reserva_e_depois_envia` |
| `email-ab` | `…::test_remetente_invalido_nao_envia[lista_virgula]` |
| `email-ac` | `…::test_link_ausente_ou_fora_do_dominio_nao_envia[outro_host]` |
| `email-ad` | `…::test_nome_com_caractere_proibido_nao_envia_nem_reserva[rlo]` |
| `email-ae` | `tests/unit/test_modelos_email.py::test_nome_que_parece_link_vira_generico[https]` |
| `email-af` | `…::test_limite_do_nome` |
| `email-ag` | `tests/integracao/test_envio_email.py::test_autorizado_recebe_a_mensagem_exata` |
| `email-ah` | `tests/unit/test_mensagem_email.py::test_to_e_o_endereco_sem_nome` |
| `email-ai` | `…::test_montagem_nao_consulta_nome_de_maquina` |
| `email-aj` | `…::test_dois_envios_tem_message_id_diferentes` |
| `email-ak` | `…::test_date_vem_do_relogio` |
| `email-al` | `…::test_corpo_e_texto_puro` |
| `email-am` | `tests/integracao/test_envio_email.py::test_relatorio_e_log_sem_email` |
| `email-an` | `tests/integracao/test_cli_envio.py::test_erro_inesperado_no_whatsapp_nao_impede_o_email` e `…::test_erro_inesperado_no_email_mantem_o_whatsapp` |
| `email-ao` | `tests/unit/test_mensagem_email.py::test_montagem_recusa_endereco_nao_normalizado[destino-lista_virgula]` |

O alvo do `email-ao` é o caso `lista_virgula`. Medido no Python 3.13 do projeto: sem a segunda
conferência, a biblioteca `email` recusa CR ou LF no meio do valor, mas aceita a lista (dois
destinatários). Também aceita um LF no fim, que vira palavra codificada dentro do `To`
(`b@example.=?utf-8?q?com=0A?=`). Os dois só são pegos pela segunda conferência.

`email-ag` e `email-t` têm o mesmo alvo e sintomas diferentes: o `Subject` diferente do fixo, num,
e `etapa_mudou` com o enviador não chamado, no outro.

Continua verde com o mutante (`verdes_com_mutante`):
- `email-n`, `email-o` e `email-p`: o teste unitário do portão correspondente em
  `test_portoes_email.py`;
- `email-q`, `email-r`, `email-w` e `email-x`: o teste do portão e o teste simples (sem corrida)
  do mesmo assunto;
- `email-ai`: `test_message_id_no_formato` não serve como verde, porque o domínio muda. O verde é
  `test_corpo_e_texto_puro`.

- [ ] **Step 1:** para cada mutante, com a árvore limpa: aplicar o bug, gravar
  `git diff > provas/mutantes/<nome>.patch`, desfazer e acrescentar a entrada em `MUTANTES`.
  Rodar `uv run --frozen python provas/rodar_provas.py <nome>`. Expected: o alvo vermelho por
  asserção e verde sem o patch. Ajustar o sintoma ao texto exato do pytest.
- [ ] **Step 2:** rodar a P1 inteira, `uv run --frozen python provas/rodar_provas.py`, sem nada
  mais mexendo na árvore. Expected: código 0, 105 de 105. `ids-i` e `ids-j` com a entrada em
  `MUTANTES` sem nenhuma mudança: mesmo alvo, mesmo sintoma, mesmos verdes. Para o relatório,
  guardar a linha de cada um na saída da P1 de `main` (`provas/saidas` em `8907430`) e na desta
  branch, lado a lado. Um patch antigo que deixar de aplicar é
  regenerado com o mesmo bug, e a linha antiga e a nova vão para o relatório.
- [ ] **Step 3:** conferir as saídas versionadas: a guarda passa, e nenhum caractere parecido com
  outro aparece em `provas/saidas`.
- [ ] **Step 4: commit.** `test: P1 com os quarenta e um mutantes do e-mail (105 no total)`.

### Task 12: P2 — mutmut nos módulos novos

**Files:**
- Modify: `pyproject.toml` (os cinco já entraram nas Tasks 1, 5, 6 e 7),
  `provas/mutmut/dentro_do_container.sh` (o cabeçalho com os arquivos e a listagem dos mutantes
  deste PR), `provas/saidas/mutmut.txt`, `provas/saidas/mutmut-justificativas.md`

- [ ] **Step 1:** rodar `powershell -NoProfile -File provas/mutmut/rodar.ps1`. Nunca junto com a
  P1.
- [ ] **Step 2:** para cada mutante que não morreu:
  - **não equivalente:** aplicar à mão, escrever o teste em `tests/unit`, ver vermelho, desfazer
    e ver verde;
  - **equivalente:** a justificativa, com o diff, em `mutmut-justificativas.md`.
- [ ] **Step 3:** rodar de novo até sobrarem só equivalentes justificados. Expected: os dois
  equivalentes de sempre e os novos justificados.
- [ ] **Step 4:** a seção nova de `mutmut-justificativas.md`, com as rodadas, o total e a nota de
  que o padrão do endereço é constante do módulo, provada pela P1.
- [ ] **Step 5:** a suíte e a guarda. Commit `test: P2 com os módulos do e-mail no mutmut`.

### Task 13: Documentação, revisão final, verificação do zero e PR

**Files:**
- Modify: `README.md` (seção nova "E-mail (envio falso)"), `provas/saidas/*`

- [ ] **Step 1: README.** A seção diz:
  - os comandos `autorizar-email` e `revogar-email`;
  - a variável `VESPER_EMAIL_REMETENTE` (endereço puro, sem nome);
  - o formato de endereço aceito e o que o operador vê em cada recusa;
  - a ordem dos portões e os motivos novos;
  - que os canais são independentes;
  - que o opt-out é manual (`revogar-email`).
- [ ] **Step 2: revisão final** por um revisor novo, no modelo mais capaz, com a spec, este
  plano, o Review Focus e as decisões registradas. Achado crítico ou importante: teste que o
  reproduz, vermelho, depois verde, e a suíte inteira. Achado menor: vai ao relatório.
- [ ] **Step 3: verificação do zero,** nesta ordem, com o arquivo de ambiente vazio:
  1. `docker compose --env-file <vazio.env> down -v` e `up -d --wait`;
  2. `uv sync --frozen`;
  3. `uv run --frozen pytest -q -p no:cacheprovider`. Expected: tudo verde, `0 skipped`, só o
     teste do sandbox fora da seleção;
  4. `uv run --frozen python provas/rodar_provas.py`. Expected: código 0, 105 de 105;
  5. o mutmut (Task 12, Step 1). Expected: só equivalentes justificados;
  6. a guarda, a varredura de caracteres nos arquivos versionados e o CA13 (`git diff main` vazio
     nos cinco arquivos do WhatsApp).
- [ ] **Step 4:** commit das saídas, push da branch e PR para `main` com o relatório de 1 a 7 da
  spec, incluindo os VÃOS. CI verde. **Sem merge.**
