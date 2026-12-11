# Produção, parte 2a — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** o agendador e o banco aguentam um `planejar` preso, uma consulta presa e uma falha
passageira; o superusuário sai da rede; o log do Postgres para de guardar dado pessoal.

**Architecture:**
- **Processo filho:** o `planejar` agendado roda por `processo.rodar_com_limite`, com um
  `PGAPPNAME` por rodada. Passou do limite, o filho morre e as sessões dele no banco caem.
- **Nova tentativa:** só para a falha geral (código 1); o `planejar` concluído com falhas
  parciais sai com 3. Continua uma linha por dia em `execucoes_agendadas`, agora com a coluna
  `tentativa`. A nova tentativa é tomada por um UPDATE condicional atômico.
- **Banco:** os limites vão por `ALTER DATABASE` no `migrar`. O `pg_hba` e a verbosidade do log
  ficam no init e no `command` do Postgres, conferidos pela guarda do compose e pela prova do
  zero.

**Tech Stack:** Python 3.13, SQLAlchemy 2, Alembic, psycopg 3, httpx, PostgreSQL 17.12, Docker e
Compose, uv 0.13.13, pytest, mutmut 3.10, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-11-producao-parte-2a.md`

## Global Constraints

- **Ambiente e segredos:**
  - não abrir o `.env`;
  - nunca rodar comando que imprima ambiente ou configuração resolvida (`env`, `printenv`, `set`,
    `docker compose config`, `docker inspect`, `docker history`). `command -v`, nunca `which`;
  - todo `docker compose` leva `--env-file` com um arquivo vazio fora do repositório.
- **Asaas:** nenhuma chamada, nem de produção nem do sandbox. Nenhuma chave real; a chave falsa
  vem só de `ci.gitleaks.chaves_falsas()`, montada na hora.
- **Valores sorteados:** senha, URL com senha ou marcador nunca entram numa expressão ou mensagem
  de `assert`, nem num id de `parametrize`. Compare num booleano antes.
- **Texto:**
  - caracteres invisíveis só como escape;
  - arquivo com escape passa por script Python ou heredoc com aspas, nunca pelo Write/Edit (eles
    decodificam a barra-u);
  - sempre LF;
  - a palavra `token` não aparece em `.py` de `src`.
- **Código:** relógio injetado; fuso America/Sao_Paulo; nada de float; `empresa_id` em tudo.
- **Proibido afrouxar CHECK, FK ou teste.** Mudar o texto esperado de um evento que mudou de
  formato (ganhou `tentativa=`) não é afrouxar, nem o código esperado de 1 para 3 na falha
  parcial (decisão 5 do dono); tirar uma conferência é.
- **Escopo:** só os sete itens da spec. O que crescer além disso para e vai ao dono.
- **Commit:**
  - a guarda roda antes de cada um: `git add`, depois
    `uv run --frozen pytest tests/guarda -q -p no:cacheprovider`, depois o commit;
  - a mensagem termina com
    `Claude-Session: https://claude.ai/code/session_012E9xy7cEEMzXm8zqA6f936`.
- **P1 e mutmut:**
  - nunca rodam juntos, e nada toca a árvore durante uma P1;
  - antes de cronometrar a P1, conferir que o notebook está na tomada e que o Postgres responde
    (`pg_isready`);
  - antes de uma P1 inteira, conferir que todo patch aplica e desfaz (`git apply`,
    `git apply -R`, `git diff --quiet`).
- **Mutante novo da P1:**
  - nome com prefixo `prod-`;
  - patch LF feito com `git diff` sobre a árvore limpa (o gerador da parte 1 faz isso);
  - entrada em `MUTANTES` com o texto do bug, os vermelhos, o sintoma medido ao provar e os
    `verdes_com_mutante` quando houver;
  - prova: `uv run --frozen python provas/rodar_provas.py <nome>` tem de dar
    "OK (vermelho com o mutante, verde sem ele)".
- **Sem merge.** O PR fica aberto para o dono.

## Review Focus

1. **Reinício do contêiner entre tentativas.** Ele roda a próxima tentativa na hora da regra,
   lida do banco, uma vez só. Depois da tentativa 4, ou de um 124, não roda. Testes na Tarefa 5
   (unidade e integração).
2. **Nova tentativa que cairia no dia seguinte de São Paulo.** É descartada com
   `motivo=fim_do_dia`, e o dia seguinte roda às 08:05. Teste na Tarefa 5.
3. **Dois agendadores na hora da nova tentativa.** Só um roda. O que perde não fica girando sem
   dormir. Testes nas Tarefas 2 e 5.
4. **Filho morto com a sessão presa num comando.** A sessão dele cai, e as outras do mesmo papel
   ficam. Teste na Tarefa 3.
5. **Fim do horário de verão** (a hora 23 de 2019-02-16 se repete). Os 30 minutos são reais e a
   tentativa roda no mesmo dia. Teste na Tarefa 5.

---

### Task 1: Migração 0006 — a coluna `tentativa`

**Files:**
- Create: `migrations/versions/0006_tentativa_do_agendador.py`
- Modify: `src/vesper_cobranca/db/modelos.py` (`ExecucaoAgendada`)
- Test: `tests/integracao/test_migracao_0006.py`

**Interfaces:**
- Produces: a coluna `execucoes_agendadas.tentativa` (`smallint NOT NULL DEFAULT 1`) e
  `CHECK (tentativa BETWEEN 1 AND 4)` com o nome `ck_execucoes_agendadas_tentativa`. A revisão é
  `"0006"`, e a anterior, `"0005"`.

- [ ] **Step 1: Escrever os testes**, no padrão de `test_migracao_0005.py` (`_inserir`,
  `_recusado_por`, `config_alembic`):
  - `test_linha_nova_nasce_na_tentativa_1`: insere sem `tentativa`; `SELECT tentativa` dá `1`.
  - `test_tentativa_fora_de_1_a_4_e_recusada`, parametrizado com 0 e 5:
    `_recusado_por(banco, "ck_execucoes_agendadas_tentativa", tentativa=t)`.
  - `test_tentativa_de_1_a_4_e_aceita`, parametrizado com 1 e 4.
  - `test_downgrade_tira_a_coluna_e_o_upgrade_poe_1_nas_linhas_antigas`:
    1. `downgrade` para `"0005"`;
    2. insere uma linha;
    3. `upgrade` para `"head"`;
    4. a linha tem `tentativa == 1`. Depois do downgrade, a coluna não existe em
       `information_schema.columns`.
- [ ] **Step 2: Rodar e ver falhar.**
  - Rode: `uv run --frozen pytest tests/integracao/test_migracao_0006.py -q -p no:cacheprovider`
  - Esperado: FAIL, com a coluna `tentativa` inexistente.
- [ ] **Step 3: Implementar a migração e o modelo.**
  - `op.add_column` com `server_default=sa.text("1")` e `op.create_check_constraint`.
  - O downgrade faz `op.drop_column`. A docstring da migração diz o porquê (VÃO 15, spec 3.1).
  - O modelo ganha `tentativa: Mapped[int]` (`sa.SmallInteger`, `server_default="1"`) e o
    `CheckConstraint` em `__table_args__`.
- [ ] **Step 4: Rodar e ver passar.**
  - Rode: `uv run --frozen pytest tests/integracao/test_migracao_0006.py
    tests/integracao/test_migracao_0005.py tests/integracao/test_migracao.py -q -p no:cacheprovider`
  - Esperado: PASS, inclusive `test_modelos_batem_com_a_migracao`.
- [ ] **Step 5: Commit**, com `feat: coluna tentativa na linha do dia do agendador (0006)`.

### Task 2: O diário no banco — `situacao` e `retomar`

**Files:**
- Modify: `src/vesper_cobranca/agendador.py` (só constantes e o tipo `Situacao`, sem mudar o
  laço)
- Modify: `src/vesper_cobranca/db/agendamento.py`
- Test: `tests/integracao/test_diario.py` (novo)

**Interfaces:**
- Consumes: a coluna `tentativa` (Task 1).
- Produces, em `agendador.py`:
  - `CODIGO_QUE_REPETE = 1`;
  - `MAXIMO_DE_TENTATIVAS = 4`;
  - `ESPACO_ENTRE_TENTATIVAS = timedelta(minutes=30)`;
  - `@dataclass(frozen=True) class Situacao: tentativa: int; terminada_em: datetime | None;
    codigo: int | None`.
- Produces, em `DiarioNoBanco`:
  - `situacao(dia: date) -> Situacao`, que levanta se a linha não existe, como o `terminou`;
  - `retomar(dia: date, agora: datetime) -> int | None`, com o UPDATE da spec 3.3 numa
    transação própria. Os parâmetros vêm das constantes acima, e `fim_ate` é
    `agora.astimezone(timezone.utc) - ESPACO_ENTRE_TENTATIVAS`.
  - O `terminou` fica até a Task 5.

- [ ] **Step 1: Escrever os testes.** O diário abre o banco com `url_banco`, o papel do sistema
  de teste, que tem só a lista medida. A linha é posta pelo `banco`, o superusuário de teste.
  `FIM` é 08:10 de `DIA` em São Paulo.
  - `test_situacao_le_a_linha`: com a linha (2, `FIM`, 1), `situacao(DIA) == Situacao(2, FIM,
    1)`. Compare `terminada_em` como instante.
  - `test_retomar_toma_a_falha_1_trinta_minutos_depois_do_fim`:
    - `retomar(DIA, FIM + 30 min) == 2`;
    - a linha fica com `tentativa` 2, `iniciada_em` igual ao `agora`, `terminada_em` nulo e
      `codigo` nulo.
  - `test_retomar_recusa`, parametrizado com os ids `sem-termino`, `codigo-0`, `codigo-2`,
    `codigo-124`, `tentativa-4` e `fim-ha-29min59s`:
    - devolve `None`;
    - a linha fica como estava.
  - `test_dois_retomar_ao_mesmo_tempo_so_um_toma`: duas threads com `threading.Barrier(2)`; os
    resultados ordenados são `[2, None]`.
  - `test_retomar_preso_por_outro_espera`, parametrizado com `("commit", None)` e
    `("rollback", 2)`:
    1. outra conexão faz o mesmo UPDATE e segura a transação;
    2. a thread do `retomar` fica bloqueada (o `_esperar_alguem_bloqueado` de
       `test_agendar.py`);
    3. a outra conexão confirma ou desfaz;
    4. a thread devolve o esperado.
- [ ] **Step 2: Rodar e ver falhar.**
  - Rode: `uv run --frozen pytest tests/integracao/test_diario.py -q -p no:cacheprovider`
  - Esperado: FAIL, com `AttributeError: 'DiarioNoBanco' object has no attribute 'situacao'`.
- [ ] **Step 3: Implementar** as constantes, o `Situacao`, o `situacao` e o `retomar`. A
  docstring de `db/agendamento.py` ganha um parágrafo sobre o `retomar`: por que o UPDATE
  condicional dá "só um toma", e que não há consulta antes.
- [ ] **Step 4: Rodar e ver passar.**
  - Rode: `uv run --frozen pytest tests/integracao/test_diario.py tests/integracao/test_agendar.py
    -q -p no:cacheprovider`
  - Esperado: PASS.
- [ ] **Step 5: Commit**, com `feat: diário com a situação do dia e a nova tentativa atômica`.

### Task 3: Processo filho com tempo máximo (M5)

**Files:**
- Create: `src/vesper_cobranca/processo.py`
- Modify:
  - `src/vesper_cobranca/db/agendamento.py` (`encerrar_sessoes`);
  - `src/vesper_cobranca/agendador.py` (`TEMPO_MAXIMO_DO_PLANEJAR_S`);
  - `src/vesper_cobranca/cli.py` (o executor padrão do `_agendar`, e sai o
    `_planejar_em_outro_processo`).
- Test:
  - `tests/integracao/test_processo.py` (novo);
  - `tests/unit/test_agendador.py` (a conta);
  - `tests/integracao/test_agendar.py` (a ligação no `cli`).

**Interfaces:**
- Produces, em `processo.py`:
  - `CODIGO_TEMPO_ESGOTADO = 124`;
  - `PREFIXO_DO_NOME = "vesper-planejar-"`;
  - `rodar_com_limite(comando: Sequence[str], limite_s: int, encerrar_sessoes: Callable[[str],
    int]) -> int`.
- Produces também:
  - `agendamento.encerrar_sessoes(engine: Engine, nome: str) -> int`;
  - `agendador.TEMPO_MAXIMO_DO_PLANEJAR_S = 4_740`.
- O `cli.py` importa `rodar_com_limite` pelo nome (`from vesper_cobranca.processo import
  rodar_com_limite`), para o teste trocá-lo em `vesper_cobranca.cli`. O executor padrão é
  `lambda: rodar_com_limite(["vesper-cobranca", "planejar"], TEMPO_MAXIMO_DO_PLANEJAR_S,
  lambda nome: encerrar_sessoes(engine, nome))`.

- [ ] **Step 1: Escrever o teste da conta** em `tests/unit/test_agendador.py`:

```python
def test_tempo_maximo_e_3_vezes_o_pior_caso_de_50_clientes_e_50_cobrancas():
    timeout = inspect.signature(ApiAsaas.__init__).parameters["timeout_s"].default
    conexao = inspect.signature(criar_engine).parameters["timeout_conexao_s"].default
    paginas = math.ceil(50 / LIMITE_DE_PAGINA_DO_ASAAS)
    requisicoes = paginas + paginas + 50  # clientes, cobranças da janela, uma reconsulta cada
    medido = 1 + 2  # banco e processamento (0,47 s), subida do processo (2 s): 2026-12-11
    pior = requisicoes * 3 * timeout + conexao + medido  # conectar, enviar, ler: 10 s cada
    assert (requisicoes, pior) == (52, 1573)
    assert TEMPO_MAXIMO_DO_PLANEJAR_S == max(300, math.ceil(3 * pior / 60) * 60) == 4740
```

- [ ] **Step 2: Escrever os testes do processo**, em `tests/integracao/test_processo.py`.
  - **O filho preso:** um script curto. Ele conecta com o psycopg pelo conninfo que recebe numa
    variável de ambiente do teste (posta com `monkeypatch.setenv`; o `rodar_com_limite` herda o
    ambiente) e roda `SELECT pg_sleep(30)`.
  - `test_filho_preso_e_morto_no_limite_com_124_e_a_sessao_dele_cai(banco, url_banco,
    monkeypatch, caplog)`:
    1. Abre uma sessão testemunha, com o mesmo papel e `application_name='testemunha'`.
    2. `rodar_com_limite([sys.executable, "-c", FILHO_PRESO], 6, encerrar)`. O `encerrar`
       anota o nome e chama `encerrar_sessoes(criar_engine(url_banco), nome)`.
    3. Confere:
       - o código é `CODIGO_TEMPO_ESGOTADO`, em menos de 20 s;
       - um nome só foi anotado, e ele começa com `PREFIXO_DO_NOME`;
       - o `encerrar` devolveu 1;
       - nenhuma linha de `pg_stat_activity` tem esse nome (lido pelo `banco`);
       - a testemunha ainda responde `SELECT 1`;
       - o log tem `planejar_filho_encerrado sessoes=1` em WARNING.
  - `test_filho_que_termina_devolve_o_codigo_dele_e_nao_encerra_nada`: o filho faz
    `sys.exit(3)`. O resultado é 3, e o `encerrar` não é chamado.
  - `test_cada_rodada_tem_um_nome_proprio(capfd)`:
    - o filho imprime `os.environ["PGAPPNAME"]`, e o teste roda duas vezes;
    - os dois nomes casam com `vesper-planejar-[0-9a-f]{32}` e são diferentes.
- [ ] **Step 3: Escrever o teste da ligação**, em `test_agendar.py`:
  `test_agendar_sem_planejar_injetado_usa_o_filho_com_o_tempo_maximo`.
  - Troca `vesper_cobranca.cli.rodar_com_limite` por um registrador que devolve 0.
  - Roda o `agendar` pelo `main`, sem `executar_planejar`.
  - Confere:
    - o registrador recebeu `(["vesper-cobranca", "planejar"], TEMPO_MAXIMO_DO_PLANEJAR_S)`;
    - o `encerrar` recebido devolve 0 para `"vesper-planejar-ninguem"`.
- [ ] **Step 4: Rodar e ver falhar.**
  - Rode: `uv run --frozen pytest tests/integracao/test_processo.py
    tests/unit/test_agendador.py -q -p no:cacheprovider`
  - Esperado: FAIL na importação (`processo`, `TEMPO_MAXIMO_DO_PLANEJAR_S`).
- [ ] **Step 5: Implementar.**
  - **`rodar_com_limite`:**
    - `subprocess.Popen(comando, env={**os.environ, "PGAPPNAME": nome})`, com
      `nome = PREFIXO_DO_NOME + uuid.uuid4().hex`;
    - `wait(timeout=limite_s)`;
    - no `TimeoutExpired`: `kill()`, `wait()`, `encerrar_sessoes(nome)`, o WARNING e `return
      CODIGO_TEMPO_ESGOTADO`.
  - **`encerrar_sessoes`:**
    - `SELECT count(*) FILTER (WHERE encerrada) FROM (SELECT pg_terminate_backend(pid, 5000)
      AS encerrada FROM pg_stat_activity WHERE application_name = :nome AND usename =
      current_user AND pid <> pg_backend_pid()) AS s`;
    - uma transação própria.
  - **A constante:** `TEMPO_MAXIMO_DO_PLANEJAR_S`, com o comentário que aponta a conta (spec,
    seção 1).
  - **O `cli`:** a ligação, e a docstring do `_agendar` diz o limite.
- [ ] **Step 6: Rodar e ver passar.**
  - Rode: `uv run --frozen pytest tests/integracao/test_processo.py tests/unit/test_agendador.py
    tests/integracao/test_agendar.py -q -p no:cacheprovider`
  - Esperado: PASS.
- [ ] **Step 7: Commit**, com `feat: tempo máximo do planejar agendado, com as sessões do filho
  encerradas`.
- [ ] **Step 8: Mutantes da P1.** Gerar, provar um a um e fazer commit com `test: mutantes da P1
  do tempo máximo`.

| Mutante | Bug | Vermelho |
|---|---|---|
| `prod-filho-sem-limite` | `wait(timeout=limite_s)` vira `wait()` | `test_filho_preso_e_morto_no_limite...` (sai 0 depois de 30 s) |
| `prod-filho-sem-encerrar-sessoes` | o `TimeoutExpired` não chama `encerrar_sessoes` | o mesmo teste (a sessão fica) |
| `prod-filho-encerra-sessoes-de-outros` | o SQL perde `application_name = :nome AND` | o mesmo teste (a testemunha cai) |
| `prod-tempo-maximo-menor` | `4_740` vira `180` | `test_tempo_maximo_e_3_vezes...` |

### Task 4: Código 3 para o `planejar` concluído com falhas parciais

**Files:**
- Modify: `src/vesper_cobranca/cli.py` (`CODIGO_FALHA_PARCIAL`, o retorno do `planejar`, a
  docstring com os códigos)
- Test: `tests/integracao/test_cli.py`, `tests/integracao/test_log_saneado.py`

**Interfaces:**
- Produces: `cli.CODIGO_FALHA_PARCIAL = 3`. O `planejar` devolve 3 quando o relatório tem
  `houve_falha`. `FalhaSincronizacao`, `OperationalError` e erro inesperado continuam em 1 (spec,
  seção 3.6).

- [ ] **Step 1: Mudar os testes da falha parcial.**
  - Em `test_cli.py`, passam a esperar `CODIGO_FALHA_PARCIAL`, com `sai_com_3` no nome quando o
    nome diz o código:
    - `test_falha_do_asaas_na_checagem_sai_com_1_e_registra_motivo`;
    - `test_status_desconhecido_sai_com_1`;
    - `test_registro_sujo_nao_derruba_a_execucao_nem_vaza_contato`;
    - `test_id_fora_do_formato_do_asaas_nao_chega_ao_terminal`;
    - `test_id_com_marcador_nao_aparece_no_planejar`;
    - `test_segunda_barreira_no_planejar_sai_sem_o_id`.
  - Em `test_log_saneado.py`, os três `planejar` que terminam com falha parcial.
  - Continuam com `CODIGO_FALHA`: a paginação que para (sincronização), o banco indisponível e o
    erro inesperado.
  - Novo: `test_cliente_rejeitado_sai_com_3_e_as_outras_cobrancas_sao_planejadas`, com um cliente
    sem id válido e uma cobrança boa de outro cliente: código 3, a cobrança boa na lista,
    `registro_rejeitado` em "Não planejadas".
- [ ] **Step 2: Rodar e ver falhar.**
  - Rode: `uv run --frozen pytest tests/integracao/test_cli.py tests/integracao/test_log_saneado.py
    -q -p no:cacheprovider`
  - Esperado: FAIL nos testes mudados, com `assert 1 == 3`, e na importação de
    `CODIGO_FALHA_PARCIAL`.
- [ ] **Step 3: Implementar.** `CODIGO_FALHA_PARCIAL = 3` ao lado dos outros, e
  `return CODIGO_FALHA_PARCIAL if relatorio.houve_falha else CODIGO_OK`. A docstring do topo diz
  os quatro códigos e por que a parcial não tem nova tentativa.
- [ ] **Step 4: Rodar e ver passar.**
  - Rode: o mesmo comando do Step 2.
  - Esperado: PASS.
- [ ] **Step 5: Commit**, com `feat: planejar concluído com falhas parciais sai com 3`.
- [ ] **Step 6: Mutante da P1.** `prod-planejar-parcial-com-1`: o retorno volta a
  `CODIGO_FALHA`. Vermelho: os testes do Step 1. Gerar, provar e fazer commit.

### Task 5: Agendador — novas tentativas, o 124 e os níveis (VÃO 15, M4)

**Files:**
- Modify:
  - `src/vesper_cobranca/agendador.py` (o protocolo `Diario`, o laço, os eventos e a docstring);
  - `src/vesper_cobranca/db/agendamento.py` (sai o `terminou`);
  - `src/vesper_cobranca/cli.py` (a docstring do topo: o `agendar` com tentativas e limite).
- Test:
  - `tests/unit/test_agendador.py`: o `Mundo` guarda `Situacao` por dia e imita o `retomar` do
    banco; o `executar` tira os códigos de uma lista `codigos`;
  - `tests/integracao/test_agendar.py`: o falso `Planejar` ganha `codigos` (uma sequência) e
    anota o `tempo.instante` de cada chamada.

**Interfaces:**
- Consumes:
  - `Situacao`, as constantes e `DiarioNoBanco.situacao`/`retomar` (Task 2);
  - `cli.CODIGO_FALHA_PARCIAL` (Task 4), só nos testes;
  - `CODIGO_TEMPO_ESGOTADO` e `TEMPO_MAXIMO_DO_PLANEJAR_S` (Task 3).
- Produces:
  - `Diario` com `reservar`, `retomar`, `terminar` e `situacao`;
  - `nova_tentativa_em(dia: date, situacao: Situacao) -> datetime | None`, que é pura. Devolve
    `None`, salvo quando o código é 1, a tentativa é menor que 4, a linha tem término, e o
    término (em UTC) mais 30 min cai no mesmo dia de São Paulo.
  - Os eventos da spec 3.5, no formato `evento chave=valor`.
- Regra do laço: depois de um `retomar` que não tomou, o agendador relê a situação e só segue o
  dia se a próxima tentativa for **depois** da que perdeu. Senão, emite
  `planejar_agendado_sem_termino` (linha sem término) ou `planejar_agendado_ja_rodou` e larga o
  dia. Assim ele nunca gira sem dormir.

- [ ] **Step 1: Escrever os testes de unidade.** `DIA` é 2026-03-10, e os horários são de São
  Paulo.
  - `test_nova_tentativa_em_so_para_codigo_1`, parametrizado com 0, 2, 3, 124 e -9: `None`.
    Com 1: o término mais 30 min.
  - `test_nova_tentativa_em_para_na_tentativa_4`: `Situacao(4, FIM, 1)` dá `None`.
  - `test_nova_tentativa_em_nao_passa_do_dia`: término às 23:40 dá `None`.
  - `test_falha_1_tenta_de_novo_30_minutos_depois_do_fim`:
    - `codigos=[1, 0]`;
    - as execuções são `[08:05, 08:35]`;
    - a linha final é `Situacao(2, 08:35, 0)`;
    - o log tem `planejar_agendado_nova_tentativa dia=2026-03-10 tentativa=2
      em=2026-03-10T11:35:00+00:00`.
  - `test_acorda_exatamente_na_hora_da_nova_tentativa`: a segunda execução é às 08:35:00 em
    ponto.
  - `test_quatro_falhas_param_na_quarta`:
    - as execuções são `[08:05, 08:35, 09:05, 09:35]`;
    - há um WARNING `planejar_agendado_sem_nova_tentativa dia=2026-03-10 tentativa=4
      motivo=limite`.
  - `test_codigo_diferente_de_1_nao_repete`, parametrizado com 3, 124, 2, -9 e 0:
    - uma execução só, até as 12:00;
    - `("retomar", DIA)` nunca aparece nas chamadas.
  - `test_tempo_esgotado_emite_aviso`: um WARNING `planejar_agendado_tempo_esgotado
    dia=2026-03-10 tentativa=1 limite_s=4740`.
  - `test_termino_diferente_de_0_sai_em_warning`, parametrizado com 1, 2, 3, 124 e -9: o registro
    `planejar_agendado_terminado dia=2026-03-10 tentativa=1 codigo=<c>` tem `levelno ==
    WARNING`. `test_termino_0_sai_em_info` confere INFO.
  - `test_falha_as_2340_nao_tenta_no_dia_seguinte`:
    - o mundo começa às 23:40 de `DIA`, sem linha, com `codigos=[1, 0]`, e vai até as 09:00 do
      dia seguinte;
    - as execuções são `[DIA 23:40, DIA+1 08:05]`;
    - o log tem `motivo=fim_do_dia`.
  - `test_fim_do_horario_de_verao_conta_30_minutos_reais`:
    - o mundo começa em 2019-02-16 às 23:40, na primeira vez da hora, em -02:00;
    - `codigos=[1, 0]`;
    - a segunda execução é 30 min reais depois (comparando em UTC) e ainda no dia 2019-02-16 de
      São Paulo.
  - `test_reinicio_com_falha_1_retoma_na_hora_da_regra`: com
    `linhas={DIA: Situacao(1, 08:10, 1)}` e início às 08:20, as execuções são `[08:40]`.
  - `test_reinicio_depois_da_quarta_falha_nao_roda`:
    - com `Situacao(4, 09:35, 1)`, nenhuma execução;
    - o log tem `planejar_agendado_ja_rodou dia=2026-03-10 tentativa=4 codigo=1`.
  - `test_nova_tentativa_tomada_por_outro_larga_o_dia`:
    - um gancho põe a linha sem término antes do `retomar`;
    - nenhuma execução, e há um WARNING `planejar_agendado_sem_termino`;
    - o laço dorme. O `LIMITE_DE_VOLTAS` pega o giro.
  - **Os testes que já existem** passam a esperar os eventos com `tentativa=`, por exemplo
    `planejar_agendado_sem_termino dia=2026-03-10 tentativa=1`. O `Mundo` perde o `terminou`.
- [ ] **Step 2: Escrever os testes de integração** (`test_agendar.py`).
  - `test_falha_1_tenta_de_novo_e_grava_a_tentativa`: com `codigos=[1, 0]` e início às 08:00, há
    2 chamadas, às 08:05 e às 08:35. A linha termina com `tentativa` 2 e `codigo` 0.
  - `test_tempo_esgotado_nao_repete`: com `codigos=[124]`, 1 chamada; a linha fica com
    `tentativa` 1 e `codigo` 124.
  - `test_falha_parcial_nao_repete`: com `codigos=[CODIGO_FALHA_PARCIAL]` até as 12:00, 1
    chamada; a linha fica com `tentativa` 1 e `codigo` 3, e o término sai em WARNING.
  - `test_reinicio_entre_tentativas_roda_uma_vez_na_hora`: a linha tem `codigo` 1, `tentativa` 1
    e término às 08:10; o início é às 08:20. Há 1 chamada, às 08:40.
  - `test_dois_agendar_na_hora_da_nova_tentativa_so_um_chama`: a mesma linha, com duas threads
    às 09:00 e barreira. Há 1 chamada, e a linha fica com `tentativa` 2 e `codigo` 0.
  - `test_nova_tentativa_presa_por_outro_agendar_espera`, parametrizado com `("commit", 0)` e
    `("rollback", 1)`:
    1. outra conexão faz o UPDATE do `retomar` e segura a transação;
    2. o `agendar` às 09:00 fica bloqueado;
    3. o número de chamadas é o esperado, e nenhum ERROR sai no log.
  - **Os testes que já existem** passam a esperar os eventos novos, e o `_linhas` passa a ler
    também a `tentativa`.
- [ ] **Step 3: Rodar e ver falhar.**
  - Rode: `uv run --frozen pytest tests/unit/test_agendador.py tests/integracao/test_agendar.py
    -q -p no:cacheprovider`
  - Esperado: FAIL nos testes novos e nos de mensagem com `tentativa=`.
- [ ] **Step 4: Implementar.**
  - **O laço** guarda `tratado` e `retomar_em`. O sono é `min(60, segundos até min(próximas
    08:05, retomar_em))`, e `retomar_em` só vale enquanto o dia de São Paulo é o `tratado`.
  - **`_rodar_tentativa(dia, tentativa)`:**
    1. emite o evento iniciado;
    2. `executar()`;
    3. `terminar`;
    4. emite tempo esgotado (124) e terminado, com o nível pelo código;
    5. calcula a próxima tentativa, com os eventos `nova_tentativa` ou `sem_nova_tentativa`.
  - **A docstring do módulo** fica atualizada: o VÃO 15 deixa de estar aberto.
  - **O `terminou`** sai de `DiarioNoBanco`.
- [ ] **Step 5: Rodar e ver passar.**
  - Rode: `uv run --frozen pytest tests/unit tests/integracao/test_agendar.py
    tests/integracao/test_diario.py -q -p no:cacheprovider`
  - Esperado: PASS.
- [ ] **Step 6: Commit**, com `feat: nova tentativa do planejar agendado só para código 1, e
  término diferente de 0 em WARNING`.
- [ ] **Step 7: Mutantes da P1.** Gerar, provar e fazer commit com `test: mutantes da P1 da nova
  tentativa`.

| Mutante | Bug | Vermelho |
|---|---|---|
| `prod-agenda-repete-124` | `nova_tentativa_em` aceita também o 124 | `test_nova_tentativa_em_so_para_codigo_1[124]`, `test_codigo_diferente_de_1_nao_repete[124]` |
| `prod-agenda-repete-sem-espaco` | `nova_tentativa_em` não soma os 30 min | `test_falha_1_tenta_de_novo_30_minutos_depois_do_fim` |
| `prod-agenda-repete-sem-limite` | `nova_tentativa_em` ignora o máximo | `test_nova_tentativa_em_para_na_tentativa_4`, `test_quatro_falhas_param_na_quarta` |
| `prod-agenda-retoma-sem-condicao` | o UPDATE do `retomar` fica só com a chave do dia | `test_diario.py::test_retomar_recusa`, `test_dois_retomar_ao_mesmo_tempo_so_um_toma` |
| `prod-agenda-repete-outro-dia` | `nova_tentativa_em` sem a conferência do dia | `test_nova_tentativa_em_nao_passa_do_dia`, `test_falha_as_2340...` |
| `prod-agenda-falha-em-info` | o terminado sai sempre em INFO | `test_termino_diferente_de_0_sai_em_warning` |
| `prod-agenda-repete-parcial` | `nova_tentativa_em` aceita também o 3 | `test_nova_tentativa_em_so_para_codigo_1[3]`, `test_codigo_diferente_de_1_nao_repete[3]` |

### Task 6: Limites do banco

**Files:**
- Create: `src/vesper_cobranca/db/limites.py`
- Modify:
  - `src/vesper_cobranca/cli.py` (`_migrar`);
  - `provas/producao/prova_do_zero.py` (o evento `limites_aplicados` entra no conjunto
    esperado).
- Test:
  - `tests/integracao/test_limites.py` (novo, no padrão de `test_papeis.py`, com
    `banco_com_papeis` e o `migrar` como dono);
  - `tests/integracao/test_migrar.py`.

**Interfaces:**
- Produces:
  - `LIMITES: Mapping[str, str] = MappingProxyType({"statement_timeout": "30s",
    "lock_timeout": "5s", "idle_in_transaction_session_timeout": "60s"})`;
  - `aplicar_limites(conexao: Connection) -> None`. O nome do banco vem de `current_database()`
    e entra citado como identificador; os valores vêm só de `LIMITES`.
- O `migrar` emite `limites_aplicados statement_timeout=30s lock_timeout=5s
  idle_in_transaction_session_timeout=60s`. A linha final termina em
  `; limites do banco aplicados`.

- [ ] **Step 1: Escrever os testes.**
  - `test_o_sistema_abre_a_sessao_com_os_tres_limites`: como o sistema,
    `SELECT name, setting FROM pg_settings WHERE name IN (...)` dá
    `{"idle_in_transaction_session_timeout": "60000", "lock_timeout": "5000",
    "statement_timeout": "30000"}`.
  - `test_consulta_do_sistema_presa_num_lock_e_cortada`:
    - o superusuário de teste segura `LOCK TABLE clientes IN ACCESS EXCLUSIVE MODE` numa
      transação, com um `threading.Timer(20, ...)` que desfaz como rede de segurança e um
      `finally` que desfaz;
    - como o sistema, `SELECT count(*) FROM clientes`: `_tipo_do_erro` dá `"LockNotAvailable"`.
  - `test_migrar_de_novo_nao_duplica_os_limites`:
    - roda o `migrar` de novo;
    - a linha de `pg_db_role_setting` do banco (com `setrole = 0`) tem `sorted(setconfig) ==
      ["idle_in_transaction_session_timeout=60s", "lock_timeout=5s",
      "statement_timeout=30s"]`.
  - Em `test_migrar.py`, `test_migrar_aplica_e_concede` passa a esperar `limites_aplicados` e a
    linha final nova.
- [ ] **Step 2: Rodar e ver falhar.**
  - Rode: `uv run --frozen pytest tests/integracao/test_limites.py tests/integracao/test_migrar.py
    -q -p no:cacheprovider`
  - Esperado: FAIL, com o `ModuleNotFoundError` de `vesper_cobranca.db.limites`.
- [ ] **Step 3: Implementar** o `limites.py` e a chamada no `_migrar`, na mesma transação das
  permissões, depois delas. A docstring do módulo diz que os limites **não são barreira de
  segurança**, só robustez: qualquer sessão os muda para si com `SET` (decisão 1 do dono).
- [ ] **Step 4: Rodar e ver passar.**
  - Rode: o mesmo comando do Step 2, mais `tests/integracao/test_papeis.py`.
  - Esperado: PASS.
- [ ] **Step 5: Commit**, com `feat: limites do banco pelo migrar (statement, lock, transação
  parada)`.
- [ ] **Step 6: Mutantes da P1.** Gerar, provar e fazer commit.

| Mutante | Bug | Vermelho |
|---|---|---|
| `prod-banco-sem-lock-timeout` | sai a entrada `lock_timeout` de `LIMITES` | `test_consulta_do_sistema_presa_num_lock_e_cortada` (passa depois de 20 s, sem erro) |
| `prod-migrar-sem-limites` | o `_migrar` não chama `aplicar_limites` | `test_o_sistema_abre_a_sessao_com_os_tres_limites` |

### Task 7: O superusuário fora da rede (VÃO 12)

**Files:**
- Create: `docker/producao/postgres-init/02-rede.sh` (com `git add --chmod=+x`)
- Modify: `provas/producao/prova_do_zero.py`
- Test: `tests/guarda/test_producao.py`

**Interfaces:**
- Produces: a linha `host all vesper_super all reject` no `pg_hba.conf`, logo antes da regra da
  imagem.
- Na prova do zero:
  - `MEDIDAS_DO_HBA`, as linhas não comentadas esperadas;
  - `COMO_SUPER`, o script que tenta entrar como o superusuário pela rede interna;
  - `Prova.docker(..., entrada: str | None = None)`, que passa a aceitar texto na entrada padrão
    (a Task 8 usa).

- [ ] **Step 1: Escrever a conferência da prova do zero e medir.**
  - **A conferência:** lê as linhas não comentadas do `pg_hba.conf` (`compose exec -T postgres
    sh -c 'grep -v "^#" "$PGDATA/pg_hba.conf" | grep -v "^[[:space:]]*$"'`). Normaliza os
    espaços e compara com `MEDIDAS_DO_HBA`.
  - **Rodar a prova do zero antes do `02-rede.sh`:** a conferência falha e mostra as linhas da
    imagem. Registre-as no ledger e escreva `MEDIDAS_DO_HBA`: as linhas medidas, com a `reject`
    logo antes de `host all all all scram-sha-256`.
- [ ] **Step 2: Escrever o resto da prova e as guardas.**
  - **`COMO_SUPER`.** Roda na imagem do sistema, na rede interna, com a senha do superusuário
    só no ambiente. Conecta com `psycopg.connect(host="postgres", user="vesper_super",
    dbname="vesper", password=..., connect_timeout=10)` e espera um `OperationalError` com
    `pg_hba.conf rejects connection`. Imprime `super-recusado-pelo-pg_hba`.
  - **Conferências no log do Postgres:**
    - nenhuma linha com `rejects connection for host "127.0.0.1"` ou `"::1"`;
    - ao menos uma com `rejects connection` e `user "vesper_super"`.
  - **Guarda** `test_02_rede_e_executavel`: o modo no git é `100755`, como o do `01-papeis.sh`.
  - **Guarda** `test_02_rede_poe_o_reject_do_superusuario_antes_da_regra_da_imagem`: as linhas
    não comentadas do script são exatamente as esperadas (a conferência da regra uma vez, o
    `sed -i` com o `i` de inserir antes, a conferência da linha nova).
- [ ] **Step 3: Rodar e ver falhar.**
  - Rode: `uv run --frozen pytest tests/guarda/test_producao.py -q -p no:cacheprovider`
  - Esperado: FAIL, porque o `02-rede.sh` não existe.
- [ ] **Step 4: Implementar o `02-rede.sh`** (spec, seção 4). Ele usa `$PGDATA` e
  `$POSTGRES_USER`, sem `set -u` nem `exit`, e o último comando dá o código, como no
  `01-papeis.sh`. Os comentários dizem o que foi medido e quando.
- [ ] **Step 5: Rodar a guarda e a prova do zero e ver passar.**
  - Rode: `uv run --frozen pytest tests/guarda -q -p no:cacheprovider`, e depois
    `PYTHONIOENCODING=utf-8 uv run --frozen python provas/producao/prova_do_zero.py`. A saída da
    prova vai para o scratchpad.
  - Esperado: a guarda em PASS, e a prova com `prova do zero: ok`, com as três conferências
    novas em `ok`.
- [ ] **Step 6: Commit**, com `feat: o superusuário do Postgres não entra pela rede (VÃO 12)`.
- [ ] **Step 7: Mutante da P1.** `prod-hba-sem-reject`: sai a linha do `sed` do `02-rede.sh`. O
  vermelho é `test_02_rede_poe_o_reject...`. Gerar, provar e fazer commit.

### Task 8: Log do Postgres sem dado pessoal e `start_period` (M8, M10)

**Files:**
- Modify:
  - `compose.producao.yml` (o `command` e o `start_period` do `postgres`, com comentários);
  - `ci/producao.py` (`COMANDOS["postgres"]`, `SAUDE_DO_POSTGRES` e a regra que o confere);
  - `provas/producao/prova_do_zero.py`.
- Test:
  - `tests/ci/test_compose_de_producao.py` (o `BOM` atualizado, mais os casos ruins);
  - `tests/guarda/test_producao.py`, que roda as regras no compose real.

**Interfaces:**
- Produces, em `ci/producao.py`:
  - `COMANDOS["postgres"] = ["postgres", "-c", "log_error_verbosity=terse"]`;
  - `SAUDE_DO_POSTGRES = {"test": [...o de hoje...], "interval": "5s", "timeout": "3s",
    "retries": 30, "start_period": "60s"}`;
  - a regra `saude`, que aponta `postgres: healthcheck diferente de ...` quando o healthcheck do
    `postgres` não é exatamente esse.

- [ ] **Step 1: Escrever os testes.**
  - **Em `RUINS`:**
    - na regra que confere o `command`, o `postgres` sem `command` e o `postgres` com
      `log_error_verbosity=default`;
    - na regra `saude`: sem `start_period`, com `start_period: 10s` e sem `healthcheck`.
  - **O `BOM`** ganha o `command` e o `start_period`.
  - **`test_ha_uma_regra_por_chave`** passa a ter a chave `saude`.
- [ ] **Step 2: Rodar e ver falhar.**
  - Rode: `uv run --frozen pytest tests/ci/test_compose_de_producao.py tests/guarda -q -p
    no:cacheprovider`
  - Esperado: FAIL.
- [ ] **Step 3: Implementar** a regra e as constantes, e mudar o compose.
- [ ] **Step 4: Rodar e ver passar.**
  - Rode: o mesmo comando do Step 2.
  - Esperado: PASS.
- [ ] **Step 5: A prova do zero**, conforme a spec 6 e 7.
  - **O início vira:**
    1. `compose build`;
    2. `compose up -d --wait postgres`, cronometrado. A conferência é "postgres saudável em
       N s, abaixo do start_period de 60 s";
    3. `compose up -d migracoes`, e daqui segue o fluxo de hoje.
  - **Os marcadores:** dois, sorteados (`MARCADOR` mais 12 dígitos), fora do formato
    `^\+55[1-9]{2}9[0-9]{8}$`.
  - **Controle:**
    - `compose exec -T postgres psql -U vesper_super -d vesper -v ON_ERROR_STOP=0`, pela
      entrada padrão;
    - `SET log_error_verbosity = default;` e um `INSERT` em `clientes` com
      `autorizado_whatsapp = true`, `autorizado_whatsapp_em = now()` e o número autorizado como
      `$1`, com `\bind '<marcador 1>' \g`.
  - **Prova:** `COMO_SISTEMA_MARCADOR`, o mesmo `INSERT` pelo psycopg como `vesper_sistema` na
    rede interna. Ele espera `psycopg.errors.CheckViolation` e imprime `check-recusado`.
  - **Conferências no log do Postgres:**
    - há uma linha com `DETAIL:`, `Failing row contains` e o marcador 1;
    - o marcador 2 não aparece em linha nenhuma;
    - há ao menos 2 linhas com `violates check constraint
      "ck_clientes_autorizado_whatsapp_telefone_formato"`.
  - **Também:** os três valores dos limites lidos como `vesper_sistema` (`COMO_SISTEMA` ganha
    um `SHOW` de cada um).
- [ ] **Step 6: Rodar a prova do zero inteira.**
  - Rode: `PYTHONIOENCODING=utf-8 uv run --frozen python provas/producao/prova_do_zero.py`
  - Esperado: `prova do zero: ok`. A saída vai para o scratchpad.
- [ ] **Step 7: Commit**, com `feat: log do Postgres sem DETAIL e start_period no healthcheck`.
- [ ] **Step 8: Mutantes da P1.** Gerar, provar e fazer commit.

| Mutante | Bug | Vermelho |
|---|---|---|
| `prod-postgres-sem-terse` | o `postgres` perde o `command` no compose | `tests/guarda/test_producao.py` (a regra do `command`) |
| `prod-postgres-sem-start-period` | o healthcheck perde o `start_period` | `tests/guarda/test_producao.py` (a regra `saude`) |

### Task 9: Documentos

**Files:**
- Modify:
  - `docs/producao/runbook.md`;
  - `docs/adr/0001-idempotencia-e-falha-fechada.md`;
  - `docs/adr/0005-segredos-no-painel.md`;
  - `README.md`.

- [ ] **Step 1: Runbook.**
  - A linha do topo passa a "depois que as partes 2a, 2b e 2c estiverem no `main`".
  - O passo 10 espera `planejar_agendado_terminado dia=... tentativa=1 codigo=0`.
  - O "Pare e registre" ganha a spec 5 (com o código 3) e troca a linha do
    `planejar_agendado_sem_termino`, que hoje cita o VÃO 15.
  - VÃO 12: fechado (2026-12-11, parte 2a), com o que ficou: o socket local continua.
  - VÃO 15: fechado, com a regra.
  - Entram os VÃOS 21 a 25 da spec, e o cabeçalho dos VÃOS diz de onde eles vêm.
- [ ] **Step 2: ADRs.**
  - ADR-0001: a nota "(2026-12-11)" da spec 3.6, com a regra nova (falha geral com 1 e nova
    tentativa; falha parcial com 3, sem ela), logo depois do item "Lembrete cancelado por
    falha transitória". Os trechos que dizem "o comando sai com código 1" na falha parcial
    ficam como registro, e a nota aponta a mudança.
  - README: os trechos do `planejar` com código 1 na falha parcial (registro rejeitado, id
    fora do formato) passam a dizer 3.
  - ADR-0005: a nota "(2026-12-11)" na linha 76: o VÃO 12 foi fechado pelo `02-rede.sh`.
- [ ] **Step 3: Conferir** os links novos e as linhas com mais de 100 caracteres.
  - Rode: `uv run --frozen pytest tests/guarda -q -p no:cacheprovider`
  - Esperado: PASS.
- [ ] **Step 4: Commit**, com `docs: runbook e ADRs da parte 2a`.

### Task 10: Fechamento

- [ ] **Step 1: Suíte inteira e guarda.**
  - Rode: `uv run --frozen pytest -q -p no:cacheprovider`
  - Esperado: tudo verde; conte e anote o número de testes.
- [ ] **Step 2: mutmut.**
  - Rode: `provas/mutmut/rodar.ps1`.
  - Sobrevivente no `agendador.py`: um teste que o mata, ou uma regra no ledger com o porquê.
- [ ] **Step 3: P1 duas vezes, com o tempo medido.**
  1. Confira a tomada e o `pg_isready`.
  2. Confira o aplica e desfaz de todos os patches.
  3. Rode `PYTHONIOENCODING=utf-8 uv run --frozen python provas/rodar_provas.py` duas vezes,
     anotando o tempo de cada uma.
  4. Faça commit de `provas/saidas` com `test: saídas da P1 com os mutantes da parte 2a`.
  - Se passar de 30 min, diga no PR.
- [ ] **Step 4: Prova do zero de novo**, sobre a árvore final. A saída vai para o scratchpad.
- [ ] **Step 5: gitleaks** sobre um clone novo (`ci.gitleaks instalar` e `varrer`).
- [ ] **Step 6: Revisão final** por um revisor novo, no modelo mais capaz.
  - Use o pacote do `review-package`, a spec, o plano, este Review Focus e as regras do ledger.
  - Crítico e importante entram numa só passada de correção, cada uma com o teste que falha
    antes. Menor vai para o ledger e para o PR.
- [ ] **Step 7: Push e CI.**
  - `git push -u origin feat/producao-parte-2a`.
  - CI verde no push e no pull_request.
  - PR aberto para `main`, com o corpo: os sete itens, a conta do tempo máximo, as decisões, os
    tempos da P1, o mutmut, a prova do zero e as regras tomadas.
  - **Sem merge.**
