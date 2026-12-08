# Vesper Cobrança — Incremento 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** comando `vesper-cobranca planejar` que sincroniza o Asaas (sandbox, só leitura), decide os lembretes de hoje (D-3/D0/D+3 × whatsapp/email), reconfirma cada cobrança no Asaas e grava em `lembretes_planejados` sem duplicar e sem enviar nada.

**Architecture:** núcleo puro (fuso, dinheiro, status, regra) sem banco nem rede; um leitor HTTP só-GET do Asaas atrás de um `Protocol`; checagem = consulta + regra de novo com dados frescos; orquestração em `planejamento.py` com três transações curtas (sync / gravação) e nenhuma conexão aberta durante chamadas de rede. Idempotência garantida pelo banco (UNIQUE + `ON CONFLICT DO NOTHING`). Toda dúvida = não planeja (falha fechada). Toda tabela tem `empresa_id` (a Vesper é a única empresa, criada pela migração); a coerência entre empresas é garantida por chave estrangeira composta e toda consulta filtra por empresa.

**Tech Stack:** Python 3.13 (uv), SQLAlchemy 2.0, Alembic, psycopg 3, httpx (MockTransport nos testes), tzdata, python-dotenv, pytest; mutmut 3 em container Linux; Postgres 17 (Docker local / service no CI); GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-08-cobranca-incremento-1.md`

## Global Constraints

- Python `>=3.13,<3.14` (`.python-version` = `3.13`); nunca trocar a versão por conta própria.
- Nenhum `float` em `src/` (nem literal, nem `float(...)`, nem `.json()` do httpx) — verificado por teste AST (Task 3).
- Nenhum `datetime.now`/`date.today`/`time.time` em `src/` fora de `RelogioDoSistema.agora` — verificado por teste AST (Task 2).
- Fuso sempre `ZoneInfo("America/Sao_Paulo")`; nunca offset fixo.
- Única URL do Asaas aceita: `https://api-sandbox.asaas.com/v3` (trava em `ApiAsaas` e nos helpers de escrita do sandbox).
- Cliente HTTP de produção só faz `GET`. Escrita no Asaas existe apenas em `tests/sandbox/`.
- Chave: variável `ASAAS_API_KEY`, sempre embrulhada em `Segredo`; header `access_token`; `User-Agent: vesper-cobranca/0.1`.
- Banco: `VESPER_DATABASE_URL` (app) e `VESPER_TEST_DATABASE_URL` (testes, default `postgresql+psycopg://vesper:vesper@localhost:5434/vesper_teste`).
- Empresa: `empresa_id` NOT NULL em `clientes`, `cobrancas` e `lembretes_planejados`; a empresa em uso é resolvida pelo slug `EMPRESA_PADRAO = "vesper"` (seed da migração); toda consulta e todo UPDATE/INSERT filtra ou grava `empresa_id`. Sem cadastro de empresas, login, painel ou chave por empresa: uma única `ASAAS_API_KEY`.
- Proibido remover `empresa_id`, afrouxar restrição/CHECK/FK ou apagar teste para fazer uma verificação passar; se uma verificação contradiz a spec, parar e perguntar.
- Códigos de saída: `0` ok; `1` qualquer falha do Asaas, cobrança não encontrada, registro rejeitado ou status desconhecido; `2` uso/configuração inválida.
- Nenhum teste com skip/xfail; marcador `sandbox` é desselecionado por padrão (`-m "not sandbox"`) e isso vai declarado no relatório.
- Identificadores e mensagens em português; logs no formato `evento chave=valor`, sem telefone/e-mail nem chave.
- Commits só na branch `feat/cobranca-incremento-1` (exceto o commit inicial da Task 1).

## Review Focus

1. **Cobrança cujo cliente não veio na listagem de clientes** (cliente apagado, conta trocada): esperado = cobrança rejeitada com motivo `cliente_ausente`, demais seguem, saída 1. Teste na Task 9.
2. **`hasMore: true` com `data: []`** (Asaas inconsistente): esperado = `FalhaAsaas("paginacao_inconsistente")`, nunca laço infinito. Teste na Task 6.
3. **`value` estranho** (string `"10.00"`, `true`, `1.005`, `0`, negativo, `NaN`): esperado = registro rejeitado, nada gravado para ele. Testes nas Tasks 3 e 6.
4. **401/429 na checagem** (chave revogada, limite de 25 mil req/12h): esperado = não planeja, motivo `falha_na_consulta` com detalhe `http_401`/`http_429`, saída 1, chave ausente das saídas. Testes nas Tasks 6, 7 e 11.
5. **Consulta devolve outra cobrança ou `dueDate` inválido**: esperado = falha fechada (`falha_na_consulta`, detalhe `id_divergente`/`resposta_invalida`). Teste na Task 7.

---

### Task 1: Repositório, esqueleto do projeto e CI verde desde o início

**Files:**
- Create (em `main`): `.gitignore`, `.gitattributes`, `README.md`
- Create (na branch): `pyproject.toml`, `.python-version`, `uv.lock`, `docker-compose.yml`, `.env.exemplo`, `src/vesper_cobranca/__init__.py`, `tests/__init__.py`, `tests/conftest.py`, `tests/unit/test_pacote.py`, `.github/workflows/ci.yml`, `docs/superpowers/specs/…`, `docs/superpowers/plans/…`

**Interfaces:**
- Produces: pacote `vesper_cobranca` (layout `src/`), script `vesper-cobranca = "vesper_cobranca.cli:executar"` (o módulo nasce na Task 11), marcador pytest `sandbox`, fixture autouse que bloqueia rede real, guarda que falha a sessão se houver skip/xfail.

- [ ] **Step 1: Commit inicial em main.** `git symbolic-ref HEAD refs/heads/main`; criar `.gitignore` (`.env`, `.venv/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`, `mutants/`, `*.egg-info/`, `dist/`, `build/`, `.coverage`), `.gitattributes` (`* text=auto eol=lf`), `README.md` (o que é o projeto, 5–10 linhas, sem código); `git add` só esses três; `git commit -m "chore: commit inicial"`; `git push -u origin main`.
- [ ] **Step 2: Branch.** `git switch -c feat/cobranca-incremento-1`.
- [ ] **Step 3: pyproject.** `requires-python = ">=3.13,<3.14"`; deps: `sqlalchemy>=2.0`, `alembic`, `psycopg[binary]>=3.2`, `httpx`, `tzdata`, `python-dotenv`; grupo `dev`: `pytest`; grupo `mutacao`: `mutmut>=3` (só usado no container). `[tool.pytest.ini_options]`: `testpaths=["tests"]`, `addopts = "-m 'not sandbox' --strict-markers -ra"`, `markers = ["sandbox: manual, rede e escrita no sandbox do Asaas"]`. `uv python pin 3.13`; `uv sync`.
- [ ] **Step 4: docker-compose.yml** com `postgres:17`, usuário/senha/banco `vesper`/`vesper`/`vesper_teste` (credencial só local, declarada), porta `5434:5432`, healthcheck `pg_isready`. `.env.exemplo` com `VESPER_DATABASE_URL=`, `ASAAS_API_KEY=`, `ASAAS_BASE_URL=https://api-sandbox.asaas.com/v3`.
- [ ] **Step 5: tests/conftest.py.** (a) fixture autouse que faz `monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _proibido)` levantando `RuntimeError("rede real bloqueada nos testes")`, exceto para itens com marcador `sandbox`; (b) `pytest_runtest_logreport` + `pytest_sessionfinish` que forçam `session.exitstatus = 1` e imprimem os nomes se algum relatório for `skipped` ou `xfail`.
- [ ] **Step 6: teste mínimo** `tests/unit/test_pacote.py::test_pacote_importa` (`import vesper_cobranca`; `assert vesper_cobranca.__version__ == "0.1.0"`). Rodar `uv run pytest` → 1 passed.
- [ ] **Step 7: CI.** `.github/workflows/ci.yml`: `on: push` (todas as branches) e `pull_request`; `ubuntu-latest`; service `postgres:17` (mesmas credenciais, porta `5434:5432`, health-cmd `pg_isready`); env `VESPER_TEST_DATABASE_URL`; passos: checkout, `astral-sh/setup-uv` com `python-version: "3.13"`, `uv sync --frozen`, passo que falha se `ASAAS_API_KEY` estiver definida, `uv run pytest` (o resumo mostra `N passed, M deselected`), e um passo final `uv run pytest --collect-only -q -m sandbox` que lista por nome os testes deixados de fora pelo marcador (só coleta, não executa). Nenhum secret.
- [ ] **Step 8: Commit e push** (`git add` dos arquivos acima; `git commit -m "chore: esqueleto do projeto e CI"`; `git push -u origin feat/cobranca-incremento-1`). Verificar: `gh run watch` → verde.

---

### Task 2: Relógio e fuso (CA5 no núcleo)

**Files:**
- Create: `src/vesper_cobranca/relogio.py`, `tests/fakes/__init__.py`, `tests/fakes/relogio.py`
- Test: `tests/unit/test_relogio.py`, `tests/unit/test_sem_relogio_solto.py`

**Interfaces:**
- Produces: `FUSO_SP: ZoneInfo`; `class Relogio(Protocol): def agora(self) -> datetime`; `class RelogioDoSistema` (único `datetime.now(timezone.utc)` do código); `def hoje_em_sao_paulo(agora: datetime) -> date` (levanta `ValueError` se `agora` for ingênuo); `tests.fakes.relogio.RelogioFixo(instante: datetime)`.

- [ ] **Step 1: Testes que falham.**

```python
UTC = timezone.utc
@pytest.mark.parametrize("instante, esperado", [
    (datetime(2026, 3, 10, 23, 59, tzinfo=UTC), date(2026, 3, 10)),  # 20:59 SP
    (datetime(2026, 3, 11, 0, 0, tzinfo=UTC),  date(2026, 3, 10)),  # 21:00 SP = meia-noite UTC
    (datetime(2026, 3, 11, 2, 59, tzinfo=UTC), date(2026, 3, 10)),  # 23:59 SP
    (datetime(2026, 3, 11, 3, 0, tzinfo=UTC),  date(2026, 3, 11)),  # 00:00 SP
])
def test_hoje_em_sao_paulo_na_fronteira_do_fuso(instante, esperado):
    assert hoje_em_sao_paulo(instante) == esperado

def test_hoje_em_sao_paulo_recusa_datetime_ingenuo():
    with pytest.raises(ValueError): hoje_em_sao_paulo(datetime(2026, 3, 10, 12, 0))
```
`test_sem_relogio_solto.py::test_nenhum_relogio_solto_em_src`: percorre a AST de `src/**/*.py` e falha em `*.now(`, `*.today(`, `*.utcnow(`, `time.time(` fora de `relogio.py::RelogioDoSistema.agora`.
- [ ] **Step 2:** `uv run pytest tests/unit/test_relogio.py tests/unit/test_sem_relogio_solto.py -v` → FAIL (ImportError).
- [ ] **Step 3:** implementar `relogio.py` (`agora.astimezone(FUSO_SP).date()`) e `RelogioFixo`.
- [ ] **Step 4:** mesmo comando → PASS.
- [ ] **Step 5:** commit `feat: relógio injetável e data de hoje em São Paulo`.

---

### Task 3: Dinheiro sem float (CA8)

**Files:**
- Create: `src/vesper_cobranca/dinheiro.py`
- Test: `tests/unit/test_dinheiro.py`, `tests/unit/test_sem_float.py`

**Interfaces:**
- Produces: `class ValorInvalido(ValueError)`; `def json_sem_float(texto: str | bytes) -> Any` (`json.loads` com `parse_float=Decimal` e `parse_constant` que levanta `ValueError` para NaN/Infinity); `def para_centavos(valor: object) -> int` (aceita `int` não-bool ou `Decimal`; exige > 0 e no máximo 2 casas; senão `ValorInvalido`); `def formatar_reais(centavos: int) -> str` (`"R$ 1.234,56"`).

- [ ] **Step 1: Testes que falham.**

```python
def test_json_sem_float_le_numero_como_decimal():
    assert json_sem_float('{"value": 0.1}')["value"] == Decimal("0.1")
def test_json_sem_float_recusa_nan():  # e "Infinity"
    with pytest.raises(ValueError): json_sem_float('{"value": NaN}')
@pytest.mark.parametrize("entrada, centavos", [
    (Decimal("129.9"), 12990), (Decimal("0.1") + Decimal("0.2"), 30),
    (Decimal("10.00"), 1000), (10, 1000), (Decimal("0.01"), 1)])
def test_para_centavos_exato(entrada, centavos): assert para_centavos(entrada) == centavos
@pytest.mark.parametrize("ruim", [Decimal("1.005"), Decimal("0"), Decimal("-5"), 0, -1,
                                  True, "10.00", None, Decimal("NaN"), 10.0])
def test_para_centavos_recusa(ruim):
    with pytest.raises(ValorInvalido): para_centavos(ruim)
@pytest.mark.parametrize("c, texto", [(1, "R$ 0,01"), (12990, "R$ 129,90"), (123456, "R$ 1.234,56")])
def test_formatar_reais(c, texto): assert formatar_reais(c) == texto
```
(o `10.0` acima vive só no teste; o teste AST olha apenas `src/`.)
`test_sem_float.py::test_src_nao_usa_float`: AST de `src/**/*.py`; falha em `Name(id="float")`, `Constant` do tipo float e chamada de atributo `.json(`.
- [ ] **Step 2:** rodar os dois arquivos → FAIL.
- [ ] **Step 3:** implementar `dinheiro.py` (centavos = `valor * 100`, exigir `== valor_quantizado` e `as_integer_ratio` inteiro).
- [ ] **Step 4:** → PASS.
- [ ] **Step 5:** commit `feat: conversão de dinheiro sem float`.

---

### Task 4: Mapeamento de status (CA3)

**Files:**
- Create: `src/vesper_cobranca/status.py`
- Test: `tests/unit/test_status.py`

**Interfaces:**
- Produces: `class StatusInterno(StrEnum)`: `EM_ABERTO="em_aberto"`, `VENCIDA="vencida"`, `PAGA="paga"`, `CANCELADA="cancelada"`, `BLOQUEADA="bloqueada"`; `COBRAVEIS: frozenset[StatusInterno] = {EM_ABERTO, VENCIDA}`; `MAPA_STATUS_ASAAS: Mapping[str, StatusInterno]` (os 14); `@dataclass(frozen=True) class StatusMapeado: interno: StatusInterno; desconhecido: bool`; `def mapear_status(status_asaas: str | None, *, apagada: bool, cobranca_id: str) -> StatusMapeado`.
- Logs (logger `vesper_cobranca.status`): WARNING `status_conhecido_nao_cobravel cobranca=… status=…`; ERROR `status_desconhecido cobranca=… status=…` (ausente aparece como `status=<ausente>`).

- [ ] **Step 1: Testes que falham.** A tabela do teste é escrita à mão (é a especificação), não importada do código:

```python
ESPERADO = {"PENDING": EM_ABERTO, "OVERDUE": VENCIDA, "RECEIVED": PAGA, "CONFIRMED": PAGA,
    "RECEIVED_IN_CASH": PAGA, "DUNNING_RECEIVED": PAGA, "REFUNDED": CANCELADA,
    "REFUND_REQUESTED": BLOQUEADA, "REFUND_IN_PROGRESS": BLOQUEADA,
    "CHARGEBACK_REQUESTED": BLOQUEADA, "CHARGEBACK_DISPUTE": BLOQUEADA,
    "AWAITING_CHARGEBACK_REVERSAL": BLOQUEADA, "DUNNING_REQUESTED": BLOQUEADA,
    "AWAITING_RISK_ANALYSIS": BLOQUEADA}
def test_tabela_cobre_exatamente_os_14_status_documentados():
    assert len(ESPERADO) == 14 and set(MAPA_STATUS_ASAAS) == set(ESPERADO)
@pytest.mark.parametrize("status, interno", sorted(ESPERADO.items()))
def test_cada_status_documentado(status, interno, caplog):
    r = mapear_status(status, apagada=False, cobranca_id="pay_1")
    assert r == StatusMapeado(interno, desconhecido=False)
    # bloqueados conhecidos: 1 WARNING status_conhecido_nao_cobravel; demais: nenhum log ≥ WARNING
@pytest.mark.parametrize("status", ["PAGO_POR_MARCIANOS", None, "", "pending", " PENDING"])
def test_desconhecido_ou_ausente_bloqueia_com_alerta(status, caplog):
    assert mapear_status(status, apagada=False, cobranca_id="pay_1") == StatusMapeado(BLOQUEADA, True)
    assert "status_desconhecido" in caplog.text and caplog.records[-1].levelname == "ERROR"
@pytest.mark.parametrize("status", ["PENDING", "OVERDUE", "RECEIVED", None])
def test_apagada_e_cancelada(status):
    assert mapear_status(status, apagada=True, cobranca_id="pay_1").interno == CANCELADA
def test_cobraveis_sao_so_em_aberto_e_vencida():
    assert COBRAVEIS == {EM_ABERTO, VENCIDA}
```
- [ ] **Step 2:** → FAIL. **Step 3:** implementar (busca exata no dicionário; sem `strip`/`upper`). **Step 4:** → PASS.
- [ ] **Step 5:** commit `feat: mapeamento dos 14 status do Asaas com bloqueio de desconhecidos`.

---

### Task 5: Regra dos lembretes (CA2, CA5, CA6)

**Files:**
- Create: `src/vesper_cobranca/regra.py`
- Test: `tests/unit/test_regra.py`

**Interfaces:**
- Consumes: `StatusInterno`, `COBRAVEIS` (Task 4).
- Produces: `class Etapa(StrEnum)`: `D_MENOS_3="D-3"`, `D0="D0"`, `D_MAIS_3="D+3"`; `class Canal(StrEnum)`: `WHATSAPP="whatsapp"`, `EMAIL="email"`; `@dataclass(frozen=True) CobrancaParaRegra(vencimento: date, status: StatusInterno)`; `@dataclass(frozen=True) ClienteParaRegra(telefone: str | None, email: str | None, optout_whatsapp: bool, optout_email: bool)`; `@dataclass(frozen=True, order=True) LembreteDoDia(etapa: Etapa, canal: Canal)`; `def etapas_de_hoje(cobranca: CobrancaParaRegra, cliente: ClienteParaRegra, hoje: date) -> tuple[LembreteDoDia, ...]` (ordenada; vazia quando nada).

- [ ] **Step 1: Testes que falham** (V = 2026-03-13; cliente completo sem opt-out salvo indicação):
  - `test_etapa_vem_so_da_data` parametrizado em `hoje - V` ∈ {−4…+4}: só −3 → `D-3`, 0 → `D0`, +3 → `D+3` (cada uma com os 2 canais); os outros 6 dias → `()`.
  - `test_d_menos_3_perdido_nao_e_planejado_atrasado` (CA6): `hoje = V − 2` e `V − 1` → `()`.
  - `test_em_aberto_e_vencida_sao_cobraveis` parametrizado nos dois status em V+3 → `D+3`; e `VENCIDA` em V−3 → `D-3` (etapa só pela data).
  - `test_paga_cancelada_bloqueada_nao_geram_etapa` parametrizado × {V−3, V, V+3} → `()`.
  - `test_optout_por_canal` (CA2): optout_whatsapp → só `EMAIL`; optout_email → só `WHATSAPP`; ambos → `()`.
  - `test_sem_contato_sem_canal`: telefone `None`/`""`/`"  "` → sem `WHATSAPP`; email idem → sem `EMAIL`.
  - `test_fronteira_do_fuso_d0` (CA5): para os 4 instantes da Task 2, `etapas_de_hoje(CobrancaParaRegra(date(2026,3,10), EM_ABERTO), cliente, hoje_em_sao_paulo(instante))` → `D0` nos três primeiros, `()` às 00:00 de 11/03.
- [ ] **Step 2:** → FAIL. **Step 3:** implementar (`(hoje - vencimento).days` ∈ {−3: D-3, 0: D0, 3: D+3}; status ∉ `COBRAVEIS` → `()`). **Step 4:** → PASS.
- [ ] **Step 5:** commit `feat: regra pura das etapas do dia`.

---

### Task 6: Configuração, leitor HTTP do Asaas e fake (CA7 na rede, CA9 na base)

**Files:**
- Create: `src/vesper_cobranca/config.py`, `src/vesper_cobranca/asaas/__init__.py`, `asaas/erros.py`, `asaas/modelos.py`, `asaas/api.py`, `tests/fakes/asaas_fake.py`, `tests/fakes/respostas/cliente.json`, `tests/fakes/respostas/cobranca.json`
- Test: `tests/unit/test_config.py`, `tests/unit/test_modelos_asaas.py`, `tests/unit/test_api_asaas.py`

**Interfaces:**
- Consumes: `json_sem_float`, `para_centavos`, `ValorInvalido` (Task 3).
- Produces:
  - `config.py`: `URL_SANDBOX = "https://api-sandbox.asaas.com/v3"`; `class Segredo` (`revelar() -> str`; `__repr__`/`__str__` → `"Segredo(***)"`); `class ConfiguracaoInvalida(Exception)`; `@dataclass(frozen=True) Configuracao(url_banco: str, asaas_url: str, asaas_chave: Segredo)`; `def ler_configuracao(ambiente: Mapping[str, str]) -> Configuracao` (exige `VESPER_DATABASE_URL` e `ASAAS_API_KEY` não vazias; `ASAAS_BASE_URL` opcional, `rstrip("/")` ≠ `URL_SANDBOX` → `ConfiguracaoInvalida`).
  - `asaas/erros.py`: `class FalhaAsaas(Exception)` com atributo `motivo: str` ∈ {`timeout`, `erro_de_rede`, `http_<código>`, `json_malformado`, `resposta_invalida`, `paginacao_inconsistente`}; `class CobrancaNaoEncontrada(FalhaAsaas)` (motivo `http_404`).
  - `asaas/modelos.py`: `class RegistroInvalido(ValueError)`; `@dataclass(frozen=True) ClienteAsaas(asaas_id: str, nome: str, telefone: str | None, email: str | None)` (telefone = `mobilePhone`; `phone` ignorado); `@dataclass(frozen=True) CobrancaAsaas(asaas_id: str, cliente_asaas_id: str, valor_centavos: int, vencimento: date, status_asaas: str | None, apagada: bool)`; `def cliente_de_json(d: Mapping[str, Any]) -> ClienteAsaas`; `def cobranca_de_json(d: Mapping[str, Any]) -> CobrancaAsaas` (`RegistroInvalido` se faltar/estiver inválido `id`, `customer`, `value`, `dueDate`; `status` pode faltar → `None`; `deleted` ausente → `False`, não-bool → inválido); `@dataclass(frozen=True) Rejeitado(asaas_id: str | None, motivo: str)`; `@dataclass(frozen=True) Listagem(Generic[T]): itens: tuple[T, ...]; rejeitados: tuple[Rejeitado, ...]`.
  - `asaas/api.py`: `class LeitorAsaas(Protocol)` com `listar_clientes() -> Listagem[ClienteAsaas]`, `listar_cobrancas(vencimento_de: date, vencimento_ate: date) -> Listagem[CobrancaAsaas]`, `obter_cobranca(asaas_id: str) -> CobrancaAsaas`; `class ApiAsaas(LeitorAsaas)`: `__init__(self, url_base: str, chave: Segredo, *, transporte: httpx.BaseTransport | None = None, tamanho_pagina: int = 100, timeout_s: int = 10)` (levanta `ConfiguracaoInvalida` se `url_base != URL_SANDBOX`; `1 <= tamanho_pagina <= 100`).
  - `tests/fakes/asaas_fake.py`: `class FakeAsaas` com `adicionar_cliente(asaas_id, nome="Cliente Teste", telefone="11999990000", email="cliente@example.com") -> None`, `adicionar_cobranca(asaas_id, cliente, vencimento: date, status: str | None = "PENDING", valor: str = "100.00", apagada: bool = False, **extras) -> None`, `alterar_cobranca(asaas_id, **campos) -> None`, `remover_cobranca(asaas_id) -> None` (passa a dar 404), `falhar(rota: Literal["clientes", "cobrancas", "cobranca"], tipo: Literal["timeout", "http_500", "http_401", "http_429", "json_malformado"], *, na_chamada: int = 1, cobranca_id: str | None = None) -> None`, `ao_consultar_cobranca: Callable[[str], None] | None`, `requisicoes: list[httpx.Request]`, `transporte() -> httpx.MockTransport`. Corpos montados a partir de `respostas/*.json` (forma copiada da doc oficial); `value` emitido como número JSON a partir do texto, nunca via float. Lista respeita `offset`, `limit`, `dueDate[ge]`, `dueDate[le]`, ordena por id e devolve `object/hasMore/totalCount/limit/offset/data`.

- [ ] **Step 1: Testes que falham.**
  - `test_config.py`: `test_le_configuracao_valida` (default de URL = `URL_SANDBOX`); `test_recusa_url_de_producao` (`https://api.asaas.com/v3` → `ConfiguracaoInvalida`, mensagem sem a chave); `test_exige_chave_e_banco`; `test_segredo_nao_aparece_em_repr_str_nem_na_configuracao` (`"CANARIO" not in repr(cfg)` e `str(cfg)`).
  - `test_modelos_asaas.py`: `test_cobranca_de_json_valida` (`value` `Decimal("129.9")` → 12990; `dueDate` → `date`); `test_cobranca_de_json_sem_status_vira_none`; parametrizado `test_cobranca_invalida_e_rejeitada` (sem `id`; sem `customer`; `value` `"10.00"`, `true`, `Decimal("1.005")`, `0`, `-1`; `dueDate` `"13/03/2026"`; `deleted` `"sim"`); `test_cliente_usa_mobile_phone_e_ignora_phone`.
  - `test_api_asaas.py` (todos via `FakeAsaas().transporte()`):
    - `test_paginacao_completa_de_cobrancas`: 250 cobranças → 3 requisições com `offset` 0/100/200, `limit=100`, `dueDate[ge]`/`dueDate[le]` em `YYYY-MM-DD`; 250 itens.
    - `test_paginacao_completa_de_clientes` (idem, 101 clientes → 2 páginas).
    - `test_registro_invalido_vira_rejeitado_e_o_resto_segue`.
    - `test_hasmore_sem_dados_e_paginacao_inconsistente` → `FalhaAsaas("paginacao_inconsistente")`.
    - parametrizado `test_falha_em_qualquer_pagina_interrompe_a_listagem` × {timeout, http_500, json_malformado} × página {1, 2} → `FalhaAsaas` com o motivo.
    - parametrizado `test_obter_cobranca_falhas` × {timeout→`timeout`, http_500→`http_500`, http_401→`http_401`, http_429→`http_429`, json_malformado→`json_malformado`}; `test_obter_cobranca_404_levanta_nao_encontrada`; `test_obter_cobranca_apagada_vem_com_apagada_true`; `test_obter_cobranca_com_registro_invalido_e_resposta_invalida` (`dueDate` `"13/03/2026"` → `FalhaAsaas("resposta_invalida")`, Review Focus 5).
    - `test_so_faz_get_com_headers_certos`: todas as `requisicoes` com `method == "GET"`, `access_token == "CANARIO"`, `User-Agent == "vesper-cobranca/0.1"`, e `"CANARIO" not in str(req.url)`.
    - `test_api_recusa_url_que_nao_e_sandbox`.
- [ ] **Step 2:** → FAIL. **Step 3:** implementar `config.py`, `asaas/*`, `FakeAsaas` (httpx `Client` com `base_url`, `Timeout(timeout_s)`, sem retry; corpo lido com `json_sem_float(resposta.content)`; qualquer `httpx.TimeoutException` → `timeout`, outro `httpx.TransportError` → `erro_de_rede`; status ≥ 400 → `http_<código>`; envelope sem `data`/`hasMore` → `resposta_invalida`; offset avança por `len(data)`). **Step 4:** → PASS.
- [ ] **Step 5:** commit `feat: leitor só-GET do Asaas com paginação e falhas tipadas`.

---

### Task 7: Checagem antes de planejar (CA1, CA7 por cobrança, adendo do vencimento)

**Files:**
- Create: `src/vesper_cobranca/checagem.py`
- Test: `tests/unit/test_checagem.py`

**Interfaces:**
- Consumes: `LeitorAsaas`, `CobrancaAsaas`, `FalhaAsaas`, `CobrancaNaoEncontrada` (Task 6); `mapear_status`, `StatusMapeado`, `StatusInterno` (Task 4); `etapas_de_hoje`, `CobrancaParaRegra`, `ClienteParaRegra`, `LembreteDoDia` (Task 5).
- Produces: `class Motivo(StrEnum)`: `PAGA="paga_na_checagem"`, `CANCELADA="cancelada_na_checagem"`, `BLOQUEADA="bloqueada_na_checagem"`, `APAGADA="apagada_no_asaas"`, `NAO_ENCONTRADA="nao_encontrada_no_asaas"`, `FALHA_CONSULTA="falha_na_consulta"`, `SEM_ETAPA_APOS_CHECAGEM="sem_etapa_apos_checagem"`; `@dataclass(frozen=True) Decisao(asaas_id: str, lembretes: tuple[LembreteDoDia, ...], motivo: Motivo | None, detalhe: str | None, falha: bool, atual: CobrancaAsaas | None, status_atual: StatusMapeado | None)`; `def decidir_com_checagem(leitor: LeitorAsaas, asaas_id: str, cliente: ClienteParaRegra, hoje: date) -> Decisao`.
- Regras: `falha=True` para `NAO_ENCONTRADA`, `FALHA_CONSULTA` e `BLOQUEADA` com `desconhecido`; `APAGADA` (`deleted=true`) não é falha. Toda decisão sem lembrete loga WARNING `cobranca_nao_planejada cobranca=… motivo=… detalhe=…`.

- [ ] **Step 1: Testes que falham** (leitor = stub simples com `obter_cobranca` configurável; V = 2026-03-13, hoje = V):
  - parametrizado `test_paga_na_checagem_nao_planeja` × {RECEIVED, CONFIRMED, RECEIVED_IN_CASH, DUNNING_RECEIVED} → `lembretes == ()`, `motivo == PAGA`, `falha is False`.
  - `test_cancelada_na_checagem` (REFUNDED); `test_apagada_no_asaas` (`apagada=True`, status PENDING) → `APAGADA`, `falha is False`.
  - `test_nao_encontrada` (stub levanta `CobrancaNaoEncontrada`) → `NAO_ENCONTRADA`, `falha is True`.
  - parametrizado `test_falha_na_consulta_nao_planeja` × motivos {timeout, http_500, json_malformado, http_401, http_429} → `FALHA_CONSULTA`, `detalhe == motivo`, `falha is True`, `atual is None`.
  - `test_status_desconhecido_na_checagem_bloqueia_e_conta_como_falha`; `test_status_bloqueado_conhecido_nao_e_falha` (CHARGEBACK_DISPUTE).
  - `test_vencimento_novo_e_fonte_da_verdade`: banco dizia V (D0 hoje); Asaas diz V+1 → `()`, `SEM_ETAPA_APOS_CHECAGEM`; Asaas diz hoje+3 → `D-3` planejado com a data nova.
  - `test_id_divergente_e_falha` (stub devolve outro id) → `FALHA_CONSULTA`, `detalhe == "id_divergente"`.
  - `test_em_aberto_confirmado_planeja` (PENDING, V) → `D0` × 2 canais, `motivo is None`.
- [ ] **Step 2:** → FAIL. **Step 3:** implementar (captura só `FalhaAsaas`; exceção inesperada propaga). **Step 4:** → PASS.
- [ ] **Step 5:** commit `feat: checagem no Asaas antes de planejar (falha fechada)`.

---

### Task 8: Modelo de dados e migração

**Files:**
- Create: `src/vesper_cobranca/db/__init__.py`, `db/modelos.py`, `db/sessao.py`, `db/empresa.py`, `alembic.ini`, `migrations/env.py`, `migrations/script.py.mako`, `migrations/versions/0001_esquema_inicial.py`, `tests/integracao/__init__.py`, `tests/integracao/conftest.py`
- Test: `tests/integracao/test_migracao.py`

**Interfaces:**
- Produces: `db.modelos`: `Base`, `Empresa`, `Cliente`, `Cobranca`, `LembretePlanejado` (SQLAlchemy 2.0 `Mapped`); `db.sessao.criar_engine(url: str) -> Engine`; `db.empresa`: `EMPRESA_PADRAO = "vesper"`, `class EmpresaNaoEncontrada(Exception)`, `def obter_empresa_id(conexao: Connection, slug: str = EMPRESA_PADRAO) -> int`; `migrations/env.py` lê a URL de `config.get_main_option("sqlalchemy.url")` ou, se vazia, de `VESPER_DATABASE_URL`. Fixtures em `tests/integracao/conftest.py`: `engine` (escopo sessão: `DROP SCHEMA public CASCADE; CREATE SCHEMA public;` e `alembic upgrade head` em `VESPER_TEST_DATABASE_URL`), `banco` (função: `TRUNCATE lembretes_planejados, cobrancas, clientes RESTART IDENTITY CASCADE` e `DELETE FROM empresas WHERE slug <> 'vesper'`; devolve o engine), `vesper_id` (id da Vesper via `obter_empresa_id`) e `outra_empresa_id` (cria `slug='outra-teste'` só para o teste).
- Esquema (nomes exatos):
  - `empresas`: `id` bigint identity PK; `slug` text not null `UNIQUE (uq_empresas_slug)`; `nome` text not null. Seed na migração: `('vesper', 'Vesper')`.
  - `clientes`: `id` bigint identity PK; `empresa_id` FK `empresas.id` not null; `asaas_id` text not null; `UNIQUE (empresa_id, asaas_id)` nomeada `uq_clientes_empresa_asaas`; `UNIQUE (empresa_id, id)` (alvo da FK composta); `nome` text not null; `telefone` text null; `email` text null; `optout_whatsapp` bool not null default false; `optout_email` bool not null default false; `atualizado_em` timestamptz not null.
  - `cobrancas`: `id` PK; `empresa_id` FK `empresas.id` not null; `asaas_id` text not null; `UNIQUE (empresa_id, asaas_id)` nomeada `uq_cobrancas_empresa_asaas`; `UNIQUE (empresa_id, id)`; `cliente_id` not null com `FOREIGN KEY (empresa_id, cliente_id) REFERENCES clientes (empresa_id, id)`; `valor_centavos` bigint not null `CHECK (> 0)`; `vencimento` date not null; `status_asaas` text null; `status_interno` text not null `CHECK IN ('em_aberto','vencida','paga','cancelada','bloqueada')`; `atualizado_em` timestamptz not null.
  - `lembretes_planejados`: `id` PK; `empresa_id` FK `empresas.id` not null; `cobranca_id` not null com `FOREIGN KEY (empresa_id, cobranca_id) REFERENCES cobrancas (empresa_id, id)`; `etapa` `CHECK IN ('D-3','D0','D+3')`; `canal` `CHECK IN ('whatsapp','email')`; `data_planejada` date not null; `status` `CHECK IN ('planejado','cancelado')`; `criado_em` timestamptz not null; `UNIQUE (cobranca_id, etapa, canal)` nomeada `uq_lembrete_cobranca_etapa_canal`.

- [ ] **Step 1: Testes que falham.** `test_upgrade_cria_tabelas_com_empresa_e_seed_da_vesper` (inspector: `empresas`, `clientes`, `cobrancas`, `lembretes_planejados`; `empresa_id` NOT NULL nas três últimas; exatamente uma empresa, `slug == "vesper"`); `test_mesmo_id_asaas_em_empresas_diferentes_e_permitido` e `test_mesmo_id_asaas_na_mesma_empresa_e_recusado` (clientes e cobranças); `test_cobranca_nao_aponta_para_cliente_de_outra_empresa` e `test_lembrete_nao_aponta_para_cobranca_de_outra_empresa` (→ `IntegrityError`); `test_restricao_unica_do_lembrete` (inserir 2× a mesma tripla → `IntegrityError`); `test_checks_recusam_valores_fora_do_dominio` (etapa `"D+1"`, canal `"sms"`, status interno `"pendente"`, `valor_centavos = 0`); `test_obter_empresa_id_da_vesper` e `test_empresa_inexistente_levanta` (`EmpresaNaoEncontrada`); `test_downgrade_e_upgrade_de_novo` (`downgrade base` → sem tabelas → `upgrade head` → seed presente).
- [ ] **Step 2:** `docker compose up -d --wait`; `uv run pytest tests/integracao/test_migracao.py -v` → FAIL.
- [ ] **Step 3:** implementar modelos + migração escrita à mão (não autogerada), nomes acima. **Step 4:** → PASS.
- [ ] **Step 5:** commit `feat: esquema inicial com empresa (seed Vesper), clientes, cobrancas, lembretes_planejados`.

---

### Task 9: Sincronização (só leitura, tudo ou nada)

**Files:**
- Create: `src/vesper_cobranca/sincronizacao.py`
- Test: `tests/integracao/test_sincronizacao.py`

**Interfaces:**
- Consumes: `LeitorAsaas`, `Listagem`, `Rejeitado`, `FalhaAsaas` (Task 6); `mapear_status` (Task 4); modelos (Task 8).
- Produces: `class FalhaSincronizacao(Exception)` (atributo `motivo: str`); `@dataclass(frozen=True) ResultadoSincronizacao(ids_cobrancas: tuple[str, ...], rejeitados: tuple[Rejeitado, ...], desconhecidos: tuple[str, ...])`; `def sincronizar(engine: Engine, leitor: LeitorAsaas, empresa_id: int, hoje: date, agora: datetime) -> ResultadoSincronizacao`.
- Comportamento: busca **as duas listagens inteiras antes de abrir transação** (janela `hoje−3 … hoje+3`); qualquer `FalhaAsaas` → `FalhaSincronizacao`, nada escrito. Depois, uma transação: upsert de clientes por `(empresa_id, asaas_id)` (`ON CONFLICT DO UPDATE` de `nome`, `telefone`, `email`, `atualizado_em` — **nunca** `optout_*`), upsert de cobranças por `(empresa_id, asaas_id)` (status via `mapear_status`; cliente resolvido só dentro da mesma empresa), ambos em ordem de `asaas_id`. Cobrança cujo cliente não existe na empresa → `Rejeitado(id, "cliente_ausente")`, não gravada.

- [ ] **Step 1: Testes que falham** (`FakeAsaas` + fixture `banco`; hoje = 2026-03-10):
  - `test_sincroniza_clientes_e_cobrancas_da_janela` (cobranças com vencimento 03-06…03-14: só 03-07…03-13 gravadas; `valor_centavos`, `status_interno`, `atualizado_em == agora`).
  - `test_resync_atualiza_sem_duplicar` (2 execuções → mesmas contagens; status atualizado).
  - `test_resync_nao_sobrescreve_optout` (marcar `optout_whatsapp=True` via SQL, sincronizar de novo → continua `True`).
  - parametrizado `test_falha_no_meio_da_paginacao_nao_grava_nada` × {timeout, http_500, json_malformado} na 2ª página (150 cobranças) → `FalhaSincronizacao`; tabelas continuam vazias (e, numa 2ª variante, com o conteúdo anterior intacto).
  - `test_status_desconhecido_grava_bloqueada_e_reporta` (`desconhecidos == ("pay_x",)`).
  - `test_cobranca_de_cliente_ausente_e_rejeitada` (Review Focus 1).
  - `test_registro_invalido_e_rejeitado_e_o_resto_e_gravado`.
  - `test_sincronizacao_nao_toca_dados_de_outra_empresa` (`outra_empresa_id` com cliente e cobrança de mesmos `asaas_id` e outros valores → continuam idênticos após sincronizar a Vesper; a cobrança da Vesper aponta para o cliente da Vesper).
- [ ] **Step 2:** → FAIL. **Step 3:** implementar (`sqlalchemy.dialects.postgresql.insert(...).on_conflict_do_update(index_elements=["empresa_id", "asaas_id"], set_=…)`). **Step 4:** → PASS.
- [ ] **Step 5:** commit `feat: sincronização só-leitura com o Asaas`.

---

### Task 10: Planejamento e gravação idempotente (CA1, CA4) + ADR

**Files:**
- Create: `src/vesper_cobranca/planejamento.py`, `docs/adr/0001-idempotencia-e-falha-fechada.md`
- Test: `tests/integracao/test_planejamento.py`, `tests/integracao/test_concorrencia.py`

**Interfaces:**
- Consumes: `sincronizar`, `FalhaSincronizacao` (Task 9); `decidir_com_checagem`, `Decisao`, `Motivo` (Task 7); `etapas_de_hoje`, `ClienteParaRegra`, `CobrancaParaRegra` (Task 5); `Relogio`, `hoje_em_sao_paulo` (Task 2).
- Produces: `@dataclass(frozen=True) LinhaDoDia(cobranca_asaas_id: str, cliente_nome: str, valor_centavos: int, vencimento: date, etapa: Etapa, canal: Canal, novo: bool)`; `@dataclass(frozen=True) NaoPlanejada(cobranca_asaas_id: str | None, motivo: str, detalhe: str | None)`; `@dataclass(frozen=True) RelatorioDoDia(hoje: date, lista_do_dia: tuple[LinhaDoDia, ...], nao_planejadas: tuple[NaoPlanejada, ...], cancelados: int, houve_falha: bool)`; `def planejar(engine: Engine, leitor: LeitorAsaas, relogio: Relogio, empresa_id: int) -> RelatorioDoDia` (propaga `FalhaSincronizacao`).
- Algoritmo (todo SELECT/INSERT/UPDATE abaixo restrito a `empresa_id`):
  1. `agora = relogio.agora()`; `hoje = hoje_em_sao_paulo(agora)`; `sincronizar(engine, leitor, empresa_id, hoje, agora)`.
  2. Ler do banco as cobranças da empresa com `asaas_id` em `ids_cobrancas`, com seus clientes, em ordem de `asaas_id`; candidatas = as que `etapas_de_hoje` (dados do banco) lembraria hoje. Só elas são consultadas de novo (sem conexão aberta durante a rede).
  3. Para cada candidata: `decidir_com_checagem`.
  4. **Uma transação de gravação**, nesta ordem: (a) `INSERT … ON CONFLICT (cobranca_id, etapa, canal) DO NOTHING RETURNING` dos lembretes decididos (ordem de `asaas_id`, etapa, canal), `status='planejado'`, `data_planejada=hoje`, `criado_em=agora`; (b) `UPDATE` para `cancelado` de todo lembrete `planejado` com `data_planejada = hoje` que não esteja no plano final (cobre: pagou depois da 1ª execução, consulta falhou agora, vencimento mudou, opt-out novo); (c) atualizar `status_asaas`, `status_interno`, `vencimento`, `valor_centavos`, `atualizado_em` das cobranças consultadas com sucesso.
  5. `lista_do_dia` = lembretes `planejado` de hoje após a gravação (`novo` = veio do `RETURNING`); `houve_falha` = alguma `Decisao.falha` ou `rejeitados` ou `desconhecidos`.
- ADR: contexto, decisão (idempotência pela restrição + ON CONFLICT, sem trava de aplicação; falha fechada; cancelado é terminal; gravação sem rede no meio), consequências (lembrete cancelado por falha transitória não volta no mesmo dia; vencimento remarcado não replaneja etapa já usada por causa da unicidade da spec — **pendência obrigatória antes de vender o sistema para outra empresa**; se a **sincronização** falhar numa reexecução, os lembretes já planejados no dia continuam `planejado`, diferente da falha na **consulta**, que cancela — assimetria aceita e declarada, sem mudança de código).

- [ ] **Step 1: Testes que falham** (`FakeAsaas` + `RelogioFixo` + fixture `banco`; hoje = 2026-03-10 12:00 SP):
  - `test_planeja_d0_d_menos_3_d_mais_3_do_dia` (3 cobranças, uma por etapa → 6 lembretes, `data_planejada == hoje`).
  - `test_pagou_entre_sincronizacao_e_checagem_nao_entra_na_lista` (CA1): `fake.ao_consultar_cobranca` muda `pay_1` para `RECEIVED` na 1ª consulta → `pay_1` fora de `lista_do_dia` e sem linha no banco; `NaoPlanejada("pay_1", "paga_na_checagem", None)`.
  - `test_pagou_antes_da_sincronizacao_nao_e_consultado` (nenhuma requisição `GET /payments/pay_1`).
  - `test_segunda_execucao_cancela_quem_pagou_depois_da_primeira` (CA1; a linha passa a `cancelado`, `cancelados == 2`).
  - `test_optout_respeitado_por_canal_de_ponta_a_ponta` (CA2).
  - `test_d_menos_3_perdido_nao_e_planejado_no_dia_seguinte` (CA6: relógio em V−2 → nenhum lembrete).
  - `test_falha_na_checagem_nao_planeja_aquela_e_planeja_as_outras` (CA7: timeout só em `pay_2`; `houve_falha`).
  - `test_falha_na_checagem_em_reexecucao_cancela_o_planejado_do_dia`.
  - `test_status_desconhecido_na_sincronizacao_nao_planeja_e_marca_falha` (CA3).
  - `test_rodar_duas_vezes_nao_duplica` (CA4 sequencial: 2ª execução → mesmas linhas, todas `novo=False`).
  - `test_planejamento_isola_empresas`: `outra_empresa_id` tem cobrança D0 com o mesmo `asaas_id` e um lembrete `planejado` de hoje; após `planejar` da Vesper (onde essa cobrança está paga) o lembrete da outra empresa continua `planejado`, nenhum lembrete novo é criado para ela e `lista_do_dia` só tem linhas da Vesper.
  - `test_concorrencia.py::test_duas_execucoes_simultaneas_nao_duplicam` parametrizado `rodada in range(50)` (CA4): 4 cobranças em D0 (8 lembretes); `FakeAsaas.ao_consultar_cobranca` espera numa `threading.Barrier(2, timeout=10)` a cada consulta, forçando as duas execuções a chegarem juntas à gravação; duas threads chamam `planejar` (cada uma com seu próprio `ApiAsaas` sobre o mesmo fake). Asserções: nenhuma thread levantou exceção; `SELECT count(*) FROM lembretes_planejados == 8`; `SELECT … GROUP BY cobranca_id, etapa, canal HAVING count(*) > 1` vazio.
- [ ] **Step 2:** → FAIL. **Step 3:** implementar `planejamento.py` e escrever o ADR. **Step 4:** `uv run pytest tests/integracao -v` → PASS (as 50 rodadas).
- [ ] **Step 5:** commit `feat: planejamento idempotente com checagem e cancelamento do dia`.

---

### Task 11: Comando `vesper-cobranca planejar` (CA5, CA7, CA9 de ponta a ponta)

**Files:**
- Create: `src/vesper_cobranca/cli.py`
- Test: `tests/integracao/test_cli.py`, `tests/integracao/test_segredo.py`

**Interfaces:**
- Consumes: `ler_configuracao`, `ConfiguracaoInvalida` (Task 6); `ApiAsaas` (Task 6); `criar_engine`, `obter_empresa_id`, `EmpresaNaoEncontrada` (Task 8); `planejar`, `RelatorioDoDia` (Task 10); `formatar_reais` (Task 3); `RelogioDoSistema` (Task 2).
- Produces: `CODIGO_OK = 0`, `CODIGO_FALHA = 1`, `CODIGO_USO = 2`; `def main(argv: Sequence[str] | None = None, *, ambiente: Mapping[str, str] | None = None, relogio: Relogio | None = None, transporte: httpx.BaseTransport | None = None, saida: TextIO | None = None) -> int`; `def executar() -> None` (único lugar que chama `load_dotenv()` e `sys.exit(main())`; configura `logging` para stderr, nível INFO).
- Saída (stdout): cabeçalho `Lembretes planejados para AAAA-MM-DD (America/Sao_Paulo) — nada foi enviado`; uma linha por item da `lista_do_dia` (`id cobrança | nome | R$ valor | vencimento | etapa | canal | novo/já existia`); bloco `Não planejadas` (`id | motivo | detalhe`); `Resumo: N na lista, X novos, Y cancelados, Z não planejadas`. `FalhaSincronizacao` → mensagem `Sincronização falhou (motivo=…): nada foi planejado` e código 1. `ConfiguracaoInvalida`, `EmpresaNaoEncontrada` (migração não aplicada) ou argumentos errados (`argparse`, único subcomando `planejar`, sem opções) → código 2. A empresa é sempre `obter_empresa_id(conexao)` (Vesper); não há opção para escolher outra.

- [ ] **Step 1: Testes que falham.**
  - `test_cli.py`: `test_planejar_imprime_resumo_e_grava` (código 0); `test_planejar_nao_aceita_data_nem_dry_run` (`["planejar", "--data", "2026-03-10"]` e `["planejar", "--dry-run"]` → 2); `test_sem_subcomando_da_uso`; parametrizado `test_fronteira_do_fuso_de_ponta_a_ponta` (CA5) com os 4 instantes da Task 2 e cobrança vencendo 2026-03-10: D0 gravado com `data_planejada = 2026-03-10` nos três primeiros, nenhum D0 às 00:00 de 11/03; parametrizado `test_falha_do_asaas_sai_com_1_e_registra_motivo` (CA7) × {timeout na checagem, http_500 na checagem, json_malformado na checagem, paginação parando na 2ª página} → código 1, motivo no stdout e no log, nenhum lembrete da cobrança afetada (no caso da paginação, nenhum lembrete); `test_status_desconhecido_sai_com_1` (CA3); `test_url_de_producao_sai_com_2`; `test_sem_empresa_vesper_sai_com_2`.
  - `test_segredo.py::test_chave_nunca_aparece_em_log_nem_saida` (CA9): `ASAAS_API_KEY = "CANARIO-chave-asaas-7f3e"`; `caplog.set_level(DEBUG)` (inclui loggers `httpx`/`httpcore`); cenários sucesso, 401, 500, timeout, JSON malformado, paginação interrompida, URL de produção; asserção: o canário não está em `capsys` (out/err), em `caplog.text`, nem em `str()`/`repr()` de exceções capturadas; e o fake recebeu `access_token == canário` (o teste não é vazio).
- [ ] **Step 2:** → FAIL. **Step 3:** implementar `cli.py`. **Step 4:** `uv run pytest` (suíte inteira) → PASS, 0 skipped.
- [ ] **Step 5:** commit `feat: comando vesper-cobranca planejar`; push; `gh run watch` → verde.

---

### Task 12: P1 — provas por mutação manual (vermelho/verde)

**Files:**
- Create: `provas/mutantes/*.patch`, `provas/rodar_provas.py`, `provas/saidas/*.txt`

**Interfaces:**
- Produces: `uv run python provas/rodar_provas.py [nome…]` — cada mutante declara `vermelhos` (testes que devem falhar com o bug) e, opcionalmente, `verdes_com_mutante` (testes que devem continuar passando com o bug, para mostrar que só a concorrência o pega). Para cada mutante: exige árvore limpa, `git apply --check`, `git apply`, roda os testes, salva `provas/saidas/<nome>-vermelho.txt`, `git apply -R` (sempre, em `finally`), roda de novo, salva `<nome>-verde.txt`; termina com código ≠ 0 se algum vermelho passou, algum `verdes_com_mutante` falhou ou algum verde final falhou.

| mutante | bug introduzido | testes-alvo (esperado VERMELHO) |
|---|---|---|
| `ca1-sem-checagem` | `planejar` usa a decisão do banco e não chama `decidir_com_checagem` | `test_pagou_entre_sincronizacao_e_checagem_nao_entra_na_lista` |
| `ca1-regra-cobra-paga` | regra usa `status != CANCELADA` no lugar de `COBRAVEIS` | `test_paga_cancelada_bloqueada_nao_geram_etapa`, `test_paga_na_checagem_nao_planeja` |
| `ca3-desconhecido-em-aberto` | `mapear_status` devolve `EM_ABERTO` para desconhecido/ausente | `test_desconhecido_ou_ausente_bloqueia_com_alerta` |
| `ca4-sem-restricao-unica` | remove a UNIQUE (migração + modelo) e o ON CONFLICT (INSERT simples) | `test_rodar_duas_vezes_nao_duplica` |
| `ca4-consulta-depois-insere` | troca ON CONFLICT por SELECT-se-existe + INSERT (restrição mantida) | `test_duas_execucoes_simultaneas_nao_duplicam` (vermelho por erro); mostrar também `test_rodar_duas_vezes_nao_duplica` **verde** com este mutante |
| `ca4-consulta-depois-insere-sem-restricao` | idem, sem a UNIQUE | `test_duas_execucoes_simultaneas_nao_duplicam` (vermelho por duplicado) |
| `ca5-data-em-utc` | `hoje_em_sao_paulo` usa `agora.astimezone(timezone.utc).date()` | `test_hoje_em_sao_paulo_na_fronteira_do_fuso`, `test_fronteira_do_fuso_de_ponta_a_ponta` |

- [ ] **Step 1:** para cada linha: editar o código, `git diff > provas/mutantes/<nome>.patch`, `git checkout -- .`.
- [ ] **Step 2:** escrever `rodar_provas.py`; rodar tudo. Esperado: 7 vermelhos e 7 verdes, script com código 0.
- [ ] **Step 3:** commit `test: provas por mutação manual (P1)` com patches e saídas.

---

### Task 13: P2 — mutmut em container Linux

**Files:**
- Create: `provas/mutmut/Dockerfile`, `provas/mutmut/rodar.ps1`, `provas/mutmut/rodar.sh`, `provas/saidas/mutmut.txt`
- Modify: `pyproject.toml` (`[tool.mutmut]`), testes unitários para matar sobreviventes

**Interfaces:**
- `[tool.mutmut]`: `paths_to_mutate` = `src/vesper_cobranca/regra.py`, `checagem.py`, `status.py`, `dinheiro.py`; testes só de `tests/unit` (sem Postgres no container). Confirmar os nomes das chaves na versão instalada antes de usar.
- Dockerfile: `FROM python:3.13-slim`, instala uv, `uv sync --frozen --group mutacao`, copia o repositório, `CMD` roda `mutmut run` e depois o resumo por status. `rodar.ps1`/`rodar.sh`: `docker build -f provas/mutmut/Dockerfile -t vesper-mutmut .` + `docker run --rm vesper-mutmut`, gravando em `provas/saidas/mutmut.txt`.

- [ ] **Step 1:** rodar `provas/mutmut/rodar.ps1`. Se o mutmut não funcionar no 3.13: **parar e perguntar**.
- [ ] **Step 2:** classificar: mortos / sobreviventes / timeouts / sem teste / suspeitos. Para cada sobrevivente ou "sem teste": escrever o teste que o mata (ciclo TDD: o teste falha contra o mutante e passa contra o original) ou registrar a justificativa de equivalência em `provas/saidas/mutmut-justificativas.md`.
- [ ] **Step 3:** repetir até zero sobreviventes sem justificativa e zero "sem teste".
- [ ] **Step 4:** commit `test: mutmut nos módulos de regra, checagem, status e dinheiro (P2)`.

---

### Task 14: P4 — teste manual contra o sandbox

**Files:**
- Create: `tests/sandbox/__init__.py`, `tests/sandbox/escrita_sandbox.py`, `tests/sandbox/test_sandbox_asaas.py`, `provas/saidas/sandbox.txt`
- Test: `tests/unit/test_escrita_sandbox_travas.py` (roda no CI)

**Interfaces:**
- `escrita_sandbox.py`: `class EscritaSandbox(url_base: str, chave: Segredo)` (recusa URL ≠ `URL_SANDBOX`; recusa qualquer caminho contendo `receiveInCash`) com `criar_cliente(nome: str, cpf: str, email: str, celular: str) -> str` (envia `notificationDisabled: true`, `externalReference` `TESTE-VESPER-<uuid>`), `criar_cobranca(cliente_id: str, vencimento: date, valor_centavos: int) -> str` (`billingType` `BOLETO`; `value` montado como número JSON a partir dos centavos, sem float), `confirmar_pagamento(cobranca_id: str) -> None` (`POST /sandbox/payment/{id}/confirm`), `apagar_cobranca(id) -> bool`, `apagar_cliente(id) -> bool`, `ler_cliente(id) -> dict`; `def gerar_cpf_ficticio() -> str` (dígitos verificadores válidos, aleatório).

- [ ] **Step 1: testes das travas (CI):** `test_recusa_url_de_producao`, `test_recusa_receive_in_cash`, `test_cpf_ficticio_tem_digitos_validos`.
- [ ] **Step 2: teste sandbox** (`@pytest.mark.sandbox`; a chave vem do ambiente/`.env` carregado pelo processo; sem chave → **falha** com mensagem clara, nunca skip). Fixture de módulo cria cliente `TESTE-VESPER <uuid>` e três cobranças: A (hoje+3), B (hoje+3), C (hoje); no teardown (sempre, em `finally`) apaga cobranças e cliente e escreve o resultado de cada exclusão em `provas/saidas/sandbox.txt`. Teste: `test_sandbox_ponta_a_ponta` — confirma `notificationDisabled is True`; roda `planejar` com `ApiAsaas(tamanho_pagina=2)` envolto num leitor que, antes de consultar B, chama `confirmar_pagamento(B)`; asserções (filtradas pelos nossos ids): A → `D-3` × 2 canais; C → `D0` × 2; B ausente da lista com `paga_na_checagem`; as listagens fizeram mais de uma página.
- [ ] **Step 3:** `docker compose up -d --wait`; `uv run pytest -m sandbox tests/sandbox -v -s`. Registrar resultado e limpeza (a doc não diz se cobrança paga pode ser apagada; se o Asaas recusar, ela fica identificada por TESTE-VESPER e isso vai ao relatório; não estornar).
- [ ] **Step 4:** commit `test: integração manual com o sandbox do Asaas (P4)`.

---

### Task 15: Revisão, verificação final e PR

- [ ] **Step 1:** superpowers:requesting-code-review sobre o diff `main...feat/cobranca-incremento-1`; corrigir ou declarar cada achado (com teste quando for bug).
- [ ] **Step 2:** verificação do zero: `docker compose down -v; docker compose up -d --wait; uv sync --frozen; uv run pytest` → tudo verde, `0 skipped`; `uv run python provas/rodar_provas.py` → código 0; push; `gh run watch` → verde; guardar o link do run.
- [ ] **Step 3:** escrever o corpo do PR no formato da spec (seções 1–7), com: tabela CA1–CA9 apontando os testes acima; saídas de `provas/saidas/` (trechos relevantes); mutmut por status; link do CI com **quantos testes rodaram no CI e quantos ficaram de fora pelo marcador**, e a lista por nome dos de fora (do passo `--collect-only -m sandbox`), conferindo que são só os de `tests/sandbox/`; resultado do sandbox e da limpeza; VÃOS (inclui: respostas falsas baseadas na doc; comportamento não documentado de GET de cobrança apagada; `dueDate[ge]/[le]` inclusivos; offset pode pular registro se a lista mudar durante a paginação; **PENDÊNCIA OBRIGATÓRIA antes de vender para outra empresa:** vencimento remarcado não replaneja etapa já usada (unicidade `cobranca_id, etapa, canal`); lembrete cancelado por falha transitória na consulta não volta; se a sincronização falhar numa reexecução, os lembretes já planejados no dia continuam `planejado` (diferente da falha na consulta, que cancela); `notificationDisabled` do Asaas não é opt-out; opt-out só editável por SQL; banco não separa sandbox de produção — usar banco novo em produção; marcador `sandbox` desselecionado no CI).
- [ ] **Step 4:** `gh pr create --base main --head feat/cobranca-incremento-1 --title "Cobrança — incremento 1: saber o que cobrar" --body-file <arquivo>`. Não fazer merge.
