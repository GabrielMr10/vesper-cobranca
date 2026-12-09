# Vesper Cobrança — Incremento 2.1 (autorização presa ao número) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a autorização de WhatsApp passa a valer só para o número que autorizou: a migração 0003
guarda o número (e revoga as autorizações antigas), `autorizar-whatsapp` pergunta e confere o
celular, e o `enviar` só envia para o número autorizado, no portão e na reserva.

**Architecture:**
- **Núcleo puro:** `portao_numero_autorizado` em `envio/portoes.py` (alvo do mutmut). A
  normalização continua sendo `celular_e164` (`envio/telefone.py`), a mesma no autorizar e no
  envio.
- **Banco:** coluna `clientes.autorizado_whatsapp_telefone`, CHECK de coerência estrito e CHECK
  de formato. A migração 0003 revoga o que já existia.
- **Autorização** (`autorizacao.py`): lê o cliente com `SELECT … FOR UPDATE`, compara o número
  digitado com o telefone do banco (os dois normalizados) e grava, tudo numa transação.
- **Comando** (`cli.py`): confere o cliente, pergunta o celular sem eco (`getpass`), recusa sem
  terminal; o leitor é injetável (`main(..., ler_celular=...)`).
- **Envio** (`envio/orquestracao.py`): portão do número logo depois do portão do telefone. O
  EXISTS da reserva ganha "número autorizado = destino" e "telefone = texto lido no início".

**Tech Stack:** Python 3.13 (uv), SQLAlchemy 2, Alembic, psycopg 3, pytest; mutmut 3.10 em
container; Postgres 17 (Docker local, service no CI); GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-08-cobranca-incremento-2-1.md`

## Global Constraints

- Tudo dos Incrementos 1 e 2 continua valendo:
  - nenhum `float` em `src/`; nenhum relógio solto;
  - `empresa_id` em toda consulta e escrita;
  - proibido afrouxar restrição/CHECK/FK ou apagar teste para uma verificação passar.
- **Nada da Meta:** nenhum token, nenhuma variável de token, nenhuma chamada; o `enviar` só
  aceita `EnviadorFalso`.
- **Telefone nunca aparece** em log, saída, detalhe de `Barrado`, mensagem de exceção ou prompt:
  nem o do Asaas, nem o autorizado, nem o digitado.
- Padrão do CHECK de formato, exatamente: `^\+55[1-9]{2}9[0-9]{8}$`.
- Motivo do portão novo, exatamente: `telefone_mudou_desde_autorizacao`, com `falha=True` (saída
  1) e detalhe `cliente=<id Asaas>`.
- **Erro de uso nunca repete o que foi digitado** (ajuste A1 da spec): só o tipo do erro e a
  linha de uso. O id do cliente segue `^cus_[A-Za-z0-9_]+$`; fora disso, erro de uso.
- O leitor do celular injetável existe só como parâmetro de `main()` (ajuste A3).
- Códigos de saída do `autorizar-whatsapp`: `0` autorizado (novo, mesmo número ou outro número);
  `2` toda recusa (cliente inexistente, sem celular válido, digitado inválido, número diferente,
  sem terminal, entrada cancelada, uso inválido); `1` só banco indisponível ou erro inesperado.
- Todo `docker compose` usa `--env-file C:/Users/gabri/AppData/Local/Temp/claude/s/424814730245/scratchpad/vazio.env`.
  Nenhum comando que imprima ambiente ou configuração resolvida. O `.env` nunca é aberto.
- Commits só na branch `feat/cobranca-autorizacao-por-numero`, cada um terminando com o trailer
  `Claude-Session`.

## Números usados nos testes

- `TELEFONE = "11999990000"` → `"+5511999990000"` (o celular do Asaas e o autorizado).
- `OUTRO_TELEFONE = "11988887777"` → `"+5511988887777"` (o celular novo).
- `FIXO = "1133334444"` (não é celular: `celular_e164` devolve `None`).

Todo teste de CA8 procura, na saída e no log, as formas `11999990000`, `+5511999990000`,
`99999-0000`, `11988887777`, `+5511988887777` e `98888-7777`.

## Review Focus

1. **O operador passa o número como argumento** (`autorizar-whatsapp cus_1 11999990000`): sai
   com 2 e não repete o número. Teste: Task 3, `test_numero_como_argumento_nao_aparece_na_saida`.
2. **O mesmo número com outra formatação** (no Asaas, ou digitado com +55, espaços, parênteses e
   hífen) continua autorizado: reautorizar mantém a data e o `enviar` envia. Testes: Task 2,
   `test_reautorizar_com_outra_formatacao_mantem_a_data`; Task 4,
   `test_telefone_so_mudou_a_formatacao_continua_autorizado`.
3. **Entrada cancelada ou vazia** (Ctrl+C, fim de entrada, Enter sem nada): código 2 e nada
   muda. Teste: Task 3, `test_entrada_cancelada_ou_vazia_nao_muda_nada`.
4. **Uma sincronização troca o telefone enquanto o operador digita:** o número digitado é
   comparado com o telefone novo. Testes: Task 3,
   `test_telefone_mudou_enquanto_o_operador_digitava`; Task 2,
   `test_telefone_trocado_por_transacao_simultanea_e_respeitado`.
5. **O mesmo `asaas_id` e o mesmo telefone em outra empresa:** autorizar ou revogar numa empresa
   não afeta a outra. Teste: Task 2, `test_isolamento_por_empresa`.

---

### Task 1: Portão do número autorizado (puro)

**Files:**
- Modify: `src/vesper_cobranca/envio/portoes.py`
- Test: `tests/unit/test_portoes.py`

**Interfaces:**
- Produces: `portao_numero_autorizado(destino: str, numero_autorizado: str | None, cliente_asaas_id: str) -> Barrado | None`.

- [ ] **Step 1: teste.**

```python
@pytest.mark.parametrize(
    "destino, autorizado, esperado",
    [
        ("+5511999990000", "+5511999990000", None),
        ("+5511988887777", "+5511999990000", Barrado("telefone_mudou_desde_autorizacao", "cliente=cus_1", True)),
        ("+5511999990000", None, Barrado("telefone_mudou_desde_autorizacao", "cliente=cus_1", True)),
    ],
)
def test_portao_numero_autorizado(destino, autorizado, esperado):
    assert portao_numero_autorizado(destino, autorizado, "cus_1") == esperado
```

- [ ] **Step 2:** `uv run pytest tests/unit/test_portoes.py -q`. Expected: FAIL (ImportError de
  `portao_numero_autorizado`).
- [ ] **Step 3:** implementar em `portoes.py`: compara as duas strings (já normalizadas);
  diferente ou `None` ⇒ o `Barrado` acima. A docstring diz que a comparação é após normalização.
- [ ] **Step 4:** `uv run pytest tests/unit -q`. Expected: PASS.
- [ ] **Step 5:** commit `feat: portão do número autorizado (puro)`.

### Task 2: Migração 0003, modelo e autorização presa ao número

**Files:**
- Create: `migrations/versions/0003_autorizacao_por_numero.py`, `tests/integracao/test_migracao_0003.py`
- Modify: `src/vesper_cobranca/db/modelos.py`, `src/vesper_cobranca/autorizacao.py`, `src/vesper_cobranca/cli.py` (ramo `autorizar-whatsapp`)
- Test: `tests/integracao/test_autorizacao.py` (reescrito), `tests/integracao/test_sincronizacao.py` (CA7), `tests/integracao/test_cli_envio.py`
- Callers: `tests/integracao/test_envio.py::_preparar`, `tests/integracao/test_concorrencia_envio.py`

**Interfaces:**
- Produces, em `modelos.py`:
  - `Cliente.autorizado_whatsapp_telefone: Mapped[str | None]` (Text, null);
  - os dois CHECKs nos `__table_args__`, com o mesmo SQL da migração.
- Produces, em `autorizacao.py`:
  - `class MotivoRecusa(Enum)`: `CLIENTE_SEM_CELULAR = "cliente_sem_celular_valido"`,
    `DIGITADO_INVALIDO = "numero_digitado_invalido"`, `NUMERO_DIFERENTE = "numero_diferente_do_asaas"`;
  - `class CelularRecusado(Exception)`, com `asaas_id` e `motivo: MotivoRecusa`. A mensagem
    nunca tem número;
  - `class Situacao(Enum)`: `NOVA = "nova"`, `MESMO_NUMERO = "mesmo_numero"`, `OUTRO_NUMERO = "outro_numero"`;
  - `ResultadoAutorizacao(asaas_id: str, situacao: Situacao, autorizado_em: datetime)` e
    `ResultadoRevogacao(asaas_id: str, mudou: bool)`, frozen. Nenhum deles carrega telefone;
  - `conferir_cliente_para_autorizar(engine, empresa_id: int, asaas_id: str) -> None`: só
    leitura; levanta `ClienteNaoEncontrado` ou `CelularRecusado(CLIENTE_SEM_CELULAR)`;
  - `autorizar_whatsapp(engine, empresa_id: int, asaas_id: str, celular_digitado: str, agora: datetime) -> ResultadoAutorizacao`;
  - `revogar_whatsapp(engine, empresa_id: int, asaas_id: str) -> ResultadoRevogacao`.
- Produces, em `cli.py`: `main(..., ler_celular: Callable[[], str] | None = None)`.

- [ ] **Step 1: testes da migração (`test_migracao_0003.py`).**
  - `test_autorizacao_antiga_sem_numero_e_revogada(banco, vesper_id, caplog)`:
    - `command.downgrade(cfg, "0002")` (upgrade de volta garantido num `finally`) e inserir, por SQL:
      - `cus_a`: autorizado em `AGORA`, `optout_whatsapp=true`, telefone `TELEFONE`;
      - `cus_b`: não autorizado.
    - `command.upgrade(cfg, "head")` com `caplog` em WARNING.
    - As duas linhas ficam `(False, None, None)`. O `optout` de `cus_a` continua `true`. Nome,
      telefone e `atualizado_em` não mudam.
    - Há um registro do logger `vesper_cobranca.migracao` com a mensagem exata
      `migracao_0003 autorizacoes_whatsapp_revogadas=1`, e nenhum número aparece no log.
  - `test_estado_incoerente_e_recusado`, parametrizado com `(autorizado, numero, em)`:
    - `(True, None, AGORA)`, `(True, "+5511999990000", None)`, `(True, None, None)`;
    - `(False, "+5511999990000", None)`, `(False, None, AGORA)`, `(False, "+5511999990000", AGORA)`.

    Todos levantam `IntegrityError`.
  - `test_estados_coerentes_sao_aceitos`: `(False, None, None)` e `(True, "+5511999990000", AGORA)`.
  - `test_numero_fora_do_formato_e_recusado`, parametrizado, com autorizado `true` e data
    preenchida: `"11999990000"`, `"5511999990000"`, `"+551199999000"`, `"+55119999900000"`,
    `"+5511899990000"`, `"+5501999990000"`, `"+5510999990000"`, `"+5520999990000"`,
    `" +5511999990000"`, `"+5511999990000\n"`, `"+55 11 99999 0000"`, `"+55１１999990000"`, `""`.
    Todos levantam `IntegrityError`.
  - `test_downgrade_para_0002_e_upgrade_de_volta(banco, vesper_id, caplog)`, com o upgrade num
    `finally`, como no teste da 0002:
    - um cliente autorizado com número; downgrade para `0002`;
    - a coluna sumiu, o CHECK antigo existe e o de formato não;
    - **nenhuma autorização sobrevive (A2):** a linha fica `(False, None)`, e o log diz
      `migracao_0003_downgrade autorizacoes_whatsapp_revogadas=1`;
    - upgrade para head: `compare_metadata(...) == []`, a linha fica `(False, None, None)` e o
      log do upgrade diz `autorizacoes_whatsapp_revogadas=0`.
- [ ] **Step 2: testes da autorização (`test_autorizacao.py`, reescrito).** O cliente `cus_1`
  tem telefone `TELEFONE`.
  - `test_autorizar_grava_numero_normalizado_e_instante`: `autorizar(..., "(11) 99999-0000", AGORA)`
    devolve `ResultadoAutorizacao("cus_1", Situacao.NOVA, AGORA)`, e a linha fica
    `(True, "+5511999990000", AGORA)`.
  - `test_reautorizar_com_o_mesmo_numero_mantem_a_data`: digitado `"+55 11 99999-0000"` em
    `DEPOIS` devolve `MESMO_NUMERO` com `AGORA`, e a linha não muda.
  - `test_reautorizar_com_outra_formatacao_mantem_a_data`: depois de autorizar, `UPDATE telefone =
    '(11) 99999-0000'`; `autorizar(TELEFONE, DEPOIS)` devolve `MESMO_NUMERO` com `AGORA`.
  - `test_reautorizar_com_outro_numero_grava_numero_e_data_novos`: autoriza `TELEFONE` em
    `AGORA`, `UPDATE telefone = OUTRO_TELEFONE`, `autorizar(OUTRO_TELEFONE, DEPOIS)`. Devolve
    `OUTRO_NUMERO` com `DEPOIS`, e a linha fica `(True, "+5511988887777", DEPOIS)`.
  - `test_recusa_nao_muda_nada`, parametrizado com `(telefone_no_banco, digitado, motivo)`:
    - `(None, TELEFONE, CLIENTE_SEM_CELULAR)`;
    - `(FIXO, FIXO, CLIENTE_SEM_CELULAR)`;
    - `(TELEFONE, FIXO, DIGITADO_INVALIDO)`;
    - `(TELEFONE, "", DIGITADO_INVALIDO)`;
    - `(TELEFONE, OUTRO_TELEFONE, NUMERO_DIFERENTE)`.

    Levanta `CelularRecusado` com esse `motivo`; a linha continua `(False, None, None)`.
  - `test_recusa_com_autorizacao_existente_nao_muda_nada`: autorizado com `TELEFONE`;
    `autorizar(OUTRO_TELEFONE, DEPOIS)` dá `NUMERO_DIFERENTE`, e a linha continua
    `(True, "+5511999990000", AGORA)`.
  - `test_conferir_cliente_para_autorizar`:
    - celular válido: `None`;
    - telefone `FIXO`: `CelularRecusado(CLIENTE_SEM_CELULAR)`;
    - `cus_nao_existe`: `ClienteNaoEncontrado`.
  - `test_revogar_limpa_flag_numero_e_data`: devolve `ResultadoRevogacao("cus_1", True)` e a linha
    fica `(False, None, None)`.
  - `test_revogar_quem_nao_esta_autorizado_nao_muda_nada`: devolve
    `ResultadoRevogacao("cus_1", False)`.
  - `test_cliente_inexistente`: autorizar e revogar levantam `ClienteNaoEncontrado`.
  - `test_isolamento_por_empresa`:
    - `cus_1` com o mesmo `TELEFONE` nas duas empresas;
    - autorizar na Vesper não toca a outra;
    - a outra autoriza em `DEPOIS`; revogar na Vesper deixa a outra em
      `(True, "+5511999990000", DEPOIS)`.
  - `test_cliente_so_de_outra_empresa_nao_e_encontrado`: mantido.
  - `test_log_sem_telefone(caplog)`:
    - roda nova, mesmo número, outro número, revogar e as três recusas;
    - nenhuma forma de número no `caplog.text`;
    - as linhas são `autorizacao_whatsapp acao=autorizar cliente=cus_1 situacao=<valor>`,
      `autorizacao_whatsapp acao=revogar cliente=cus_1 mudou=<bool>` e
      `autorizacao_whatsapp_recusada cliente=cus_1 motivo=<valor>`.
  - `test_telefone_trocado_por_transacao_simultanea_e_respeitado` (D3):
    - uma conexão abre transação e faz `UPDATE clientes SET telefone = OUTRO_TELEFONE`, sem
      commit;
    - uma thread chama `autorizar(TELEFONE, AGORA)`;
    - o teste espera, em `pg_stat_activity`, uma sessão do banco de teste com
      `wait_event_type = 'Lock'` (limite de 10 s), e então faz o commit;
    - a thread recebe `CelularRecusado(NUMERO_DIFERENTE)`, e a linha fica `(False, None, None)`.

    **Vermelho a mostrar uma vez:** sem o `FOR UPDATE`, a thread grava o número antigo.
- [ ] **Step 3: CA7 (`test_sincronizacao.py`).** `test_resync_nao_sobrescreve_autorizacao_whatsapp`
  grava a autorização com `'+5511999990000'` por SQL. Depois da resync que troca o telefone para
  `11933334444`, os três campos continuam os mesmos. `test_cliente_novo_nasce_nao_autorizado`
  confere também o número nulo.
- [ ] **Step 4: chamadores.**
  - `test_envio._preparar` e `test_concorrencia_envio` chamam `autorizar_whatsapp(banco, id,
    "cus_1", <telefone do cliente>, AGORA)`.
  - Em `test_cli_envio`:
    - `_rodar` ganha `celular=TELEFONE` e passa `ler_celular=lambda: celular`;
    - `_autorizacao` lê `(autorizado_whatsapp, autorizado_whatsapp_telefone, autorizado_whatsapp_em)`.
  - `test_autorizar_e_revogar_pelo_comando` espera as linhas exatas:
    - `Cliente cus_1 autorizado para WhatsApp em 2026-03-10 12:00 (America/Sao_Paulo)`;
    - `Cliente cus_1 já estava autorizado com este número desde 2026-03-10 12:00 (America/Sao_Paulo); nada mudou`;
    - depois de `UPDATE telefone = OUTRO_TELEFONE` e `celular=OUTRO_TELEFONE`, em `AGORA + 1 dia`:
      `Cliente cus_1 autorizado para WhatsApp em 2026-03-11 12:00 (America/Sao_Paulo). Atenção: a autorização anterior era de outro número e foi substituída`;
    - revogar: as duas linhas de hoje, e `_autorizacao(banco) == (False, None, None)`.
  - `test_recusas_pelo_comando_saem_com_2`, parametrizado com as três recusas. As linhas exatas
    são:
    - `Cliente cus_1 não tem celular válido no Asaas: corrija o telefone no Asaas e rode `vesper-cobranca planejar` antes de autorizar. Nada mudou`;
    - `O número digitado não é um celular brasileiro válido. Nada mudou`;
    - `O número digitado não é o celular do cliente cus_1 no Asaas. Se o Asaas estiver errado, corrija lá e rode `vesper-cobranca planejar` antes de autorizar. Nada mudou`.

    Código 2 e `_autorizacao` sem mudança.
- [ ] **Step 5:** `uv run pytest tests/integracao/test_migracao_0003.py tests/integracao/test_autorizacao.py -q`.
  Expected: FAIL (revisão `0003` inexistente; `ImportError` de `Situacao`).
- [ ] **Step 6: implementar.**
  - **Migração `0003`** (`down_revision = "0002"`), nesta ordem:
    1. `add_column`;
    2. `UPDATE … SET autorizado_whatsapp = false, autorizado_whatsapp_em = NULL WHERE autorizado_whatsapp RETURNING id`,
       contando as linhas;
    3. `log.warning("migracao_0003 autorizacoes_whatsapp_revogadas=%d", n)`, com
       `log = logging.getLogger("vesper_cobranca.migracao")`;
    4. `drop_constraint` do CHECK antigo e `create_check_constraint` dos dois novos:
       - `ck_clientes_autorizacao_whatsapp`:
         `(autorizado_whatsapp AND autorizado_whatsapp_em IS NOT NULL AND autorizado_whatsapp_telefone IS NOT NULL) OR (NOT autorizado_whatsapp AND autorizado_whatsapp_em IS NULL AND autorizado_whatsapp_telefone IS NULL)`;
       - `ck_clientes_autorizado_whatsapp_telefone_formato`:
         `autorizado_whatsapp_telefone IS NULL OR autorizado_whatsapp_telefone ~ '^\+55[1-9]{2}9[0-9]{8}$'`.

    O `downgrade` primeiro revoga (A2): o mesmo `UPDATE`, contando as linhas, e
    `log.warning("migracao_0003_downgrade autorizacoes_whatsapp_revogadas=%d", n)`. Depois remove
    os dois CHECKs e a coluna e recria o CHECK antigo da 0002.
  - **`autorizar_whatsapp`**, numa transação:
    1. `SELECT telefone, autorizado_whatsapp, autorizado_whatsapp_telefone, autorizado_whatsapp_em … FOR UPDATE`;
    2. sem linha: `ClienteNaoEncontrado`;
    3. `celular_e164(telefone)` é `None`: `CLIENTE_SEM_CELULAR`;
    4. `celular_e164(digitado)` é `None`: `DIGITADO_INVALIDO`;
    5. diferentes: `NUMERO_DIFERENTE`;
    6. já autorizado com o mesmo número: `MESMO_NUMERO`, sem escrita; senão, `UPDATE` de flag,
       número e data, que devolve `OUTRO_NUMERO` se já estava autorizado ou `NOVA` se não.

    Toda recusa é registrada em log antes de levantar.
  - **`conferir_cliente_para_autorizar`** reaproveita os passos 2–3 sem trava.
  - **`revogar_whatsapp`** limpa os três campos.
  - **`cli.py`**:
    - `ler_celular` padrão: `getpass.getpass(PERGUNTA_CELULAR)`, com
      `PERGUNTA_CELULAR = "Celular que o cliente autorizou (não aparece na tela): "`;
    - as três mensagens de situação e as três de recusa exatamente como no Step 4;
    - `CelularRecusado` sai com código 2.
- [ ] **Step 7: vermelho do D3.** Remover o `FOR UPDATE`, rodar
  `test_telefone_trocado_por_transacao_simultanea_e_respeitado`: FAIL (a linha ficou
  autorizada). Devolver o `FOR UPDATE`: PASS. Registrar no ledger.
- [ ] **Step 8:** `uv run pytest -q`. Expected: tudo verde, `0 skipped`.
- [ ] **Step 9:** commit `feat: autorização de WhatsApp presa ao número (migração 0003)`.

### Task 3: Entrada segura do celular no `autorizar-whatsapp`

**Files:**
- Modify: `src/vesper_cobranca/cli.py`, `README.md`
- Create: `tests/integracao/test_cli_autorizacao.py`

**Interfaces:**
- Consumes: `conferir_cliente_para_autorizar`, `autorizar_whatsapp`, `CelularRecusado` (Task 2).
- Produces: `_ler_celular_do_terminal() -> str`, que levanta `_SemTerminal` quando
  `sys.stdin.isatty()` é falso.
  - Mensagem sem terminal: `autorizar-whatsapp pergunta o celular e só roda num terminal interativo; o número não é aceito por argumento nem por entrada redirecionada. Nada mudou`.
  - Mensagem de cancelamento (`EOFError`, `KeyboardInterrupt`): `Autorização cancelada. Nada mudou`.
  - Erro de uso (A1): `Uso inválido: <tipo>`, seguido da linha de uso, nunca com o que foi
    digitado. Os tipos, por ordem de detecção na mensagem do argparse:
    - `unrecognized arguments` → `argumentos a mais`;
    - `invalid choice` → `comando desconhecido`;
    - `the following arguments are required` → `faltam argumentos`;
    - qualquer outra → `argumentos inválidos`;
    - o id fora de `^cus_[A-Za-z0-9_]+$`, conferido depois do parse →
      `id do cliente fora do formato do Asaas (cus_...)`.

- [ ] **Step 1: testes (`test_cli_autorizacao.py`).** O leitor injetado registra cada chamada.
  - `test_cliente_sem_celular_nao_pergunta_o_numero`: telefone `FIXO`, código 2, a mensagem
    `CLIENTE_SEM_CELULAR` do Task 2, o leitor nunca chamado, nada muda.
  - `test_cliente_inexistente_nao_pergunta_o_numero`: código 2, a mensagem de cliente não
    encontrado, o leitor nunca chamado.
  - `test_sem_terminal_recusa(monkeypatch)`: `sys.stdin = io.StringIO(TELEFONE + "\n")` e sem
    `ler_celular`. Código 2, a mensagem sem terminal, nada muda, nenhum número na saída.
  - `test_entrada_cancelada_ou_vazia_nao_muda_nada`, parametrizado:
    - o leitor levanta `EOFError`: mensagem de cancelamento;
    - o leitor levanta `KeyboardInterrupt`: mensagem de cancelamento;
    - o leitor devolve `""`: mensagem `DIGITADO_INVALIDO`.

    Sempre código 2 e nada muda.
  - `test_telefone_mudou_enquanto_o_operador_digitava`: o leitor faz `UPDATE telefone =
    OUTRO_TELEFONE` e devolve `TELEFONE`. Código 2, mensagem `NUMERO_DIFERENTE`, nada muda.
  - `test_numero_em_qualquer_posicao_nao_aparece(argv, tipo, capsys, caplog)` (A1),
    parametrizado com `N` em `"11999990000"`, `"+5511999990000"` e `"(11) 99999-0000"`, em cada
    posição:
    - `[N]` → `comando desconhecido`;
    - `[N, "planejar"]` → `comando desconhecido`;
    - `["planejar", N]`, `["enviar", N]`, `["autorizar-whatsapp", "cus_1", N]` e
      `["revogar-whatsapp", "cus_1", N]` → `argumentos a mais`;
    - `["autorizar-whatsapp", N]`, `["revogar-whatsapp", N]` e
      `["autorizar-whatsapp", "--", N]` → `id do cliente fora do formato do Asaas (cus_...)`;
    - `[]` e `["autorizar-whatsapp"]` (sem o número) → `faltam argumentos`.

    Código 2; as linhas são `Uso inválido: <tipo>` e a linha de uso; nenhuma forma de número na
    saída, no `capsys` nem no log; o leitor nunca é chamado; nada muda no banco.
  - `test_leitor_do_terminal_usa_getpass(monkeypatch)`: `sys.stdin` com `isatty() == True` e
    `getpass.getpass` falso, que guarda o prompt. Devolve o valor, o prompt é
    `PERGUNTA_CELULAR`, e ele não tem dígitos.
  - `test_executar_chama_main_sem_leitor(monkeypatch)` (A3): troca `cli.main` por um espião;
    `executar()` chama `main()` sem nenhum argumento (logo sem `ler_celular`).
  - `test_executar_le_o_celular_pelo_terminal(monkeypatch, banco, url_banco)` (A3):
    - `load_dotenv`, `find_dotenv` e `configurar_log` de `cli` viram no-op (o `.env` real nunca é
      lido);
    - o ambiente tem só as variáveis do teste, mais `VESPER_CELULAR=11999990000` e
      `CELULAR=11999990000`, para mostrar que variável nenhuma é lida;
    - **sem terminal:** `sys.stdin = io.StringIO(TELEFONE + "\n")` e
      `sys.argv = ["vesper-cobranca", "autorizar-whatsapp", "cus_1"]`. `executar()` termina com
      `SystemExit(2)`, a mensagem sem terminal e nada muda;
    - **com terminal:** um `sys.stdin` com `isatty() == True` e um `getpass.getpass` falso que
      devolve `TELEFONE` e guarda o prompt. `executar()` termina com `SystemExit(0)`, o
      `getpass` foi chamado uma vez com `PERGUNTA_CELULAR`, e o cliente fica autorizado com
      `+5511999990000`.
  - `test_saida_e_log_sem_telefone_em_todos_os_ramos(capsys, caplog)`: roda cada ramo do
    `autorizar-whatsapp` e do `revogar-whatsapp` com `caplog` em DEBUG. Nenhuma forma de número
    aparece na saída, no `capsys` nem no log.
- [ ] **Step 2:** `uv run pytest tests/integracao/test_cli_autorizacao.py -q`. Expected: FAIL
  (o leitor é chamado antes de conferir o cliente; sem terminal ainda chama o `getpass`; o erro
  de uso repete o número; um número no lugar do id cai em "cliente não encontrado" com o
  número).
- [ ] **Step 3: implementar.**
  - **Ordem do ramo `autorizar-whatsapp`:**
    1. `conferir_cliente_para_autorizar`;
    2. ler o celular;
    3. `autorizar_whatsapp`.
  - **Leitura do celular:** `EOFError` ou `KeyboardInterrupt` vira cancelamento, com código 2.
    `_SemTerminal` também sai com código 2.
  - **Erros de uso (A1):** `_Argumentos.error` nunca guarda a mensagem do argparse, só o tipo
    detectado. `main` imprime `Uso inválido: <tipo>` e a linha de uso. O formato do id é
    conferido logo depois do parse.
  - **README:** o `autorizar-whatsapp` pergunta o celular, que precisa ser o do Asaas (se o Asaas
    estiver errado, corrigir lá e rodar `planejar`); reautorizar; revogar; só em terminal; a
    migração revoga as autorizações antigas.
- [ ] **Step 4:** `uv run pytest -q`. Expected: tudo verde, `0 skipped`.
- [ ] **Step 5:** commit `feat: autorizar-whatsapp pergunta o celular sem eco e nunca o mostra`.

### Task 4: O `enviar` confere o número no portão e na reserva

**Files:**
- Modify: `src/vesper_cobranca/envio/orquestracao.py`, `docs/adr/0002-envio-no-maximo-uma-vez.md`, `README.md`
- Test: `tests/integracao/test_envio.py`, `tests/integracao/test_cli_envio.py`

**Interfaces:**
- Consumes: `portao_numero_autorizado` (Task 1); `autorizar_whatsapp`, com o celular (Task 2).
- Produces:
  - `_LembreteDoDia.autorizado_telefone: str | None`;
  - `_reservar(engine, empresa_id, lembrete_id, modelo, hoje, agora, destino: str, telefone_lido: str) -> int | Barrado`;
  - constantes de detalhe do `AUTORIZACAO_MUDOU`: `NUMERO_AUTORIZADO_MUDOU = "numero_autorizado_mudou"`
    e `TELEFONE_MUDOU = "telefone_mudou"`.

  `_por_que_nao_reservou` devolve, nesta ordem, o detalhe `nao_autorizado`, `optout_whatsapp`,
  `numero_autorizado_mudou`, `telefone_mudou` ou `None`.

- [ ] **Step 1: testes (`test_envio.py`).** O hook `fake.ao_consultar_cobranca` roda entre os
  portões e a reserva. `UPDATE clientes SET telefone = …` faz o papel da sincronização.
  - `test_telefone_mudou_depois_da_autorizacao_nao_envia` (CA1; vermelho de a e c):
    - autoriza `TELEFONE` e faz `UPDATE telefone = OUTRO_TELEFONE`; `_enviar` devolve:
      - `enviador.chamadas == []`;
      - `_motivos(relatorio) == [("pay_1", "telefone_mudou_desde_autorizacao", "cliente=cus_1")]`;
      - `relatorio.houve_falha is True`;
      - `_consultas_desde(fake, antes) == []`;
      - `_envios(banco) == []`.
  - `test_reautorizado_com_o_numero_novo_volta_a_receber`: o mesmo preparo do teste acima, um
    `_enviar` barrado e, em seguida, `autorizar(OUTRO_TELEFONE, …)`. O próximo `_enviar` manda uma
    mensagem com `telefone == "+5511988887777"`.
  - `test_telefone_so_mudou_a_formatacao_continua_autorizado`: `UPDATE telefone = '(11) 99999-0000'`;
    envia para `"+5511999990000"`.
  - `test_telefone_virou_invalido_cai_em_telefone_invalido`: `UPDATE telefone = FIXO`; o motivo é
    `telefone_invalido` (o portão do telefone vem antes do portão do número).
  - `test_revogado_durante_a_execucao_nao_recebe`: mantido (forma 1).
  - `test_reautorizado_com_outro_numero_durante_a_execucao_nao_envia` (forma 1):
    - hook: `UPDATE telefone = OUTRO_TELEFONE` e `autorizar(OUTRO_TELEFONE)`;
    - resultado: `chamadas == []`, motivo
      `("pay_1", "autorizacao_mudou_antes_da_reserva", "numero_autorizado_mudou")` e
      `houve_falha is False`.
  - `test_numero_autorizado_muda_e_o_telefone_volta_durante_a_execucao_nao_envia` (forma 1, N1;
    vermelho de b):
    - hook: `UPDATE telefone = OUTRO_TELEFONE`, `autorizar(OUTRO_TELEFONE)` e
      `UPDATE telefone = TELEFONE`;
    - resultado: `chamadas == []` e o mesmo motivo do teste anterior.
  - `test_telefone_muda_durante_a_execucao_nao_envia` (forma 2; vermelho de d):
    - hook: `UPDATE telefone = OUTRO_TELEFONE`;
    - resultado: `chamadas == []`, motivo
      `("pay_1", "autorizacao_mudou_antes_da_reserva", "telefone_mudou")` e
      `houve_falha is False`;
    - um segundo `_enviar` dá `telefone_mudou_desde_autorizacao` e `houve_falha is True`.
  - `test_relatorio_e_log_sem_telefone`: ganha o caso `telefone_mudou_desde_autorizacao`, e
    nenhuma forma dos dois números aparece.
- [ ] **Step 2: teste da CLI (`test_cli_envio.py`).**
  `test_telefone_mudou_no_asaas_sai_com_1_ate_reautorizar` (vermelho de a, com `assert 0 == 1`):
  1. preparar e autorizar `TELEFONE`;
  2. `fake.adicionar_cliente("cus_1", nome="Ana", telefone=OUTRO_TELEFONE, email=…)` e
     `planejar`;
  3. `enviar` sai com 1, e uma linha termina em `telefone_mudou_desde_autorizacao | cliente=cus_1`;
  4. `autorizar-whatsapp` com `celular=OUTRO_TELEFONE` sai com 0;
  5. `enviar` sai com 0, com 1 enviado;
  6. nenhuma forma de número aparece na saída.
- [ ] **Step 3:** `uv run pytest tests/integracao/test_envio.py tests/integracao/test_cli_envio.py -q`.
  Expected: FAIL nos testes novos (envia para o número novo; a corrida envia).
- [ ] **Step 4: implementar.**
  - `_lembretes_do_dia` lê `cliente.autorizado_whatsapp_telefone`.
  - `_processar` chama `portao_numero_autorizado(telefone, lembrete.autorizado_telefone,
    lembrete.cliente_asaas_id)` logo depois de `portao_telefone`.
  - O EXISTS de `_reservar` ganha `cliente.autorizado_whatsapp_telefone == destino` e
    `cliente.telefone == telefone_lido`.
  - `_por_que_nao_reservou` lê também esses dois campos e devolve o detalhe na ordem do bloco
    Interfaces.
  - Atualizar a docstring do módulo, a do `_reservar` e o ADR-0002 (as condições da reserva e a
    corrida N1).
  - README: o portão novo e a saída 1.
- [ ] **Step 5:** `uv run pytest -q`. Expected: tudo verde, `0 skipped`.
- [ ] **Step 6:** commit `feat: enviar só para o número autorizado (portão e reserva)`.

### Task 5: P1, mutantes do número e patches refeitos

**Files:**
- Modify: `provas/rodar_provas.py`, `provas/mutantes/envio-ca1-sem-autorizacao.patch`, e os
  patches antigos que deixarem de aplicar
- Create: `provas/mutantes/numero-a-portao-so-flag.patch`, `numero-b-reserva-sem-numero.patch`,
  `numero-c-sem-conferencia-do-numero.patch`, `numero-d-reserva-sem-telefone.patch`
- Saídas: `provas/saidas/*`

**Interfaces:**
- Consumes: os testes do Task 4 (nomes exatos) e `tests/unit/test_portoes.py::test_portao_numero_autorizado`.

Cada patch é gerado editando o código, com `git diff > provas/mutantes/<nome>.patch` e
`git checkout` do arquivo; a linha mudada leva o comentário `# MUTANTE: …`. O sintoma declarado
é o trecho que aparece na mensagem de asserção. Se a mensagem real divergir, ajustar o sintoma
ao texto real que mostra o bug, nunca a um texto genérico, e registrar a decisão no ledger.

| Mutante | Bug | Vermelhos | Sintoma | Verdes com o mutante |
|---|---|---|---|---|
| `envio-ca1-sem-autorizacao` (N3) | sem portão de autorização, sem portão do número e sem o EXISTS da reserva | `test_envio.py::test_cliente_nao_autorizado_nao_recebe` | `Left contains one more item: MensagemWhatsApp(` | `test_portao_autorizacao`, `test_portao_numero_autorizado` |
| `numero-a-portao-so-flag` | `_processar` não chama `portao_numero_autorizado` | `test_envio.py::test_telefone_mudou_depois_da_autorizacao_nao_envia`, `test_cli_envio.py::test_telefone_mudou_no_asaas_sai_com_1_ate_reautorizar` | `'autorizacao_mudou_antes_da_reserva'`, `assert 0 == 1` | `test_portao_numero_autorizado` |
| `numero-b-reserva-sem-numero` | o EXISTS sem `autorizado_whatsapp_telefone == destino` | `test_envio.py::test_numero_autorizado_muda_e_o_telefone_volta_durante_a_execucao_nao_envia` | `MensagemWhatsApp(telefone='+5511999990000'` | `test_telefone_mudou_depois_da_autorizacao_nao_envia`, `test_telefone_muda_durante_a_execucao_nao_envia`, `test_reautorizado_com_outro_numero_durante_a_execucao_nao_envia` |
| `numero-c-sem-conferencia-do-numero` | os dois de cima juntos | `test_envio.py::test_telefone_mudou_depois_da_autorizacao_nao_envia` | `MensagemWhatsApp(telefone='+5511988887777'` | `test_portao_numero_autorizado` |
| `numero-d-reserva-sem-telefone` (N4) | o EXISTS sem `cliente.telefone == telefone_lido` | `test_envio.py::test_telefone_muda_durante_a_execucao_nao_envia` | `MensagemWhatsApp(telefone='+5511999990000'` | `test_reautorizado_com_outro_numero_durante_a_execucao_nao_envia` |

- [ ] **Step 1:** gerar os cinco patches; acrescentar as entradas em `MUTANTES`.
- [ ] **Step 2:** `git apply --check` em todos os patches. Cada um que falhar é regenerado com o
  mesmo bug no código novo e registrado no ledger.
- [ ] **Step 3:** `uv run python provas/rodar_provas.py`. Expected: código 0, `18/18 OK` (14 antigos, com o `envio-ca1` refeito, e 4 novos).
- [ ] **Step 4:** commit `test: P1 do número autorizado (a, b, c, d) e patches refeitos`.

### Task 6: P2, mutmut com o portão novo

**Files:** `provas/saidas/mutmut.txt`, `provas/saidas/mutmut-justificativas.md`

- [ ] **Step 1:** `pwsh provas/mutmut/rodar.ps1`, o container com `TZ=America/Sao_Paulo`.
  Expected: todos os mutantes de `portao_numero_autorizado` `killed`; nenhum sobrevivente novo.
  Os dois equivalentes antigos (`status_8`, `janela_18`) continuam justificados.
- [ ] **Step 2:** sobrevivente novo: matar com um teste (VERMELHO→VERDE) ou justificar a
  equivalência em `mutmut-justificativas.md`. Sem justificativa: não pronto.
- [ ] **Step 3:** commit `test: P2 (mutmut) com o portão do número autorizado`.

### Task 7: Revisão final, verificação do zero e PR

- [ ] **Step 1: revisão final.** Um revisor novo, no modelo mais capaz, revisa o branch inteiro
  pelo superpowers:requesting-code-review. Ele recebe a spec, este plano, o Review Focus e as
  linhas `Ruling:` do ledger. Cada achado crítico ou importante é corrigido com teste
  VERMELHO→VERDE; os menores vão para o PR.
- [ ] **Step 2: verificação do zero.**
  1. `docker compose --env-file <vazio> down -v` e `up -d --wait`;
  2. `uv sync --frozen`;
  3. `uv run pytest` → tudo verde, `0 skipped`;
  4. `uv run python provas/rodar_provas.py` → código 0;
  5. push e `gh run watch` verde, guardando o link.
- [ ] **Step 3: corpo do PR**, no formato da spec (seções 1–7): a tabela CA1–CA8, P1 com os
  vermelhos e os verdes, P2 por status e justificativas, a contagem do CI e o teste
  deselecionado por nome, P4 declarada, os VÃOS da spec e os achados menores. Termina com o link
  da sessão.
- [ ] **Step 4:** `gh pr create --base main --head feat/cobranca-autorizacao-por-numero --title "Cobrança — incremento 2.1: autorização de WhatsApp presa ao número" --body-file <arquivo>`.
  **Sem merge.**
