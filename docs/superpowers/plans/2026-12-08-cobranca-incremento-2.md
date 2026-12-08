# Vesper Cobrança — Incremento 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** comandos `vesper-cobranca autorizar-whatsapp`, `revogar-whatsapp` e `enviar`. O
`enviar` passa cada lembrete de WhatsApp de hoje por janela, portões, reconsulta ao Asaas e
reserva "no máximo uma vez", e entrega a um **enviador falso**. Nada chama a Meta.

**Architecture:**
- **Núcleo puro** em `src/vesper_cobranca/envio/`, sem banco nem rede: janela, telefone, link,
  modelos/parâmetros, portões e enviador. É o alvo do mutmut.
- **Orquestração** em `envio/orquestracao.py`, com conexões curtas e nenhuma conexão aberta
  durante a rede:
  1. lê os lembretes do dia;
  2. passa os portões e a reconsulta, reaproveitando `decidir_com_checagem` do Incremento 1;
  3. reserva com `INSERT … SELECT … ON CONFLICT (lembrete_id) DO NOTHING RETURNING`;
  4. chama o enviador;
  5. grava `enviado` ou `falhou`.
- **Idempotência** pelo banco (`UNIQUE (lembrete_id)`), como no ADR-0001. A decisão "no máximo
  uma vez" fica registrada no ADR-0002.

**Tech Stack:** Python 3.13 (uv), SQLAlchemy 2, Alembic, psycopg 3, httpx (MockTransport), pytest;
mutmut 3.10 em container; Postgres 17 (Docker local, service no CI); GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-08-cobranca-incremento-2.md`

## Global Constraints

- Tudo do Incremento 1 continua valendo:
  - Python `>=3.13,<3.14`;
  - nenhum `float` em `src/` (teste AST);
  - nenhum relógio solto (teste AST), fuso `ZoneInfo("America/Sao_Paulo")`;
  - `empresa_id` em toda tabela, consulta e escrita, com FKs compostas;
  - proibido remover `empresa_id`, afrouxar restrição/CHECK/FK ou apagar teste para uma
    verificação passar.
- **Nada da Meta:**
  - nenhum cliente HTTP da Meta;
  - nenhum token nem variável de token;
  - `graph.facebook.com` e `facebook.com` não aparecem em `src/`;
  - o comando só aceita `EnviadorFalso`.
- Variáveis de ambiente lidas pelo programa: só `VESPER_DATABASE_URL`, `ASAAS_API_KEY` e
  `ASAAS_BASE_URL`.
- Janela: `08:00 <= hora_SP < 20:00`.
- Códigos de saída:
  - `0` ok;
  - `1` falha (consulta, não encontrada, status desconhecido, enviador, dado inválido de cliente
    autorizado, janela que fecha no meio);
  - `2` uso/configuração, fora da janela no início, cliente inexistente na autorização.
- **Sem dados sensíveis:**
  - logs e saída nunca têm telefone nem e-mail;
  - logs nunca têm o link da fatura;
  - o link só aparece na pré-visualização do modo falso.
- Mensagem de exceção nunca carrega o valor de um parâmetro, o telefone ou o link.
- Todo `docker compose` usa `--env-file <arquivo vazio>`. Nenhum comando que imprima ambiente ou
  configuração resolvida. O `.env` nunca é aberto.
- Commits só na branch `feat/cobranca-incremento-2`, cada um terminando com o trailer
  `Claude-Session`.

## Estratégia de testes

| Camada | O que cobre | Onde |
|---|---|---|
| Unitário (puro, rápido, alvo do mutmut) | janela, telefone, link, modelos e parâmetros, portões, enviador falso, classificador da P1, ausência da Meta | `tests/unit/` |
| Integração (Postgres real) | migração 0002 e downgrade, autorização, orquestração (CA1, CA3, CA5–CA7), concorrência (CA4), comando (CA2, saída, códigos) | `tests/integracao/` |
| Provas | P1 (mutantes manuais, vermelho só por asserção), P2 (mutmut) | `provas/` |
| Ponta a ponta contra a Meta | **não existe** neste incremento (P4, declarado) | — |

## Review Focus

1. **Link falsificado ou estranho:**
   - `https://sandbox.asaas.com@evil.com/…`, `https://sandbox.asaas.com.evil.com/…`;
   - `user@host`, porta explícita, `http://`, espaço ou quebra no link;
   - `invoiceUrl` que não é texto.

   Esperado: `link_invalido`, nunca envia e nunca derruba a execução. Testes nas Tasks 4 e 9.
2. **Parâmetro com separador de linha incomum** (`\r`, ` `, `\x85`) ou nome só de espaços.
   Esperado: `parametro_invalido` sem ecoar o valor. Testes na Task 5.
3. **Telefone com dígitos Unicode** (`５５…`), com zero à esquerda (`011…`), fixo, ou DDD
   inexistente. Esperado: `telefone_invalido`. Testes na Task 3.
4. **Lembrete cancelado por um `planejar` concorrente** entre a seleção e a reserva. Esperado: a
   reserva condicional não acha o lembrete `planejado`, então não envia (motivo
   `lembrete_mudou_antes_da_reserva`). Teste na Task 9.
5. **Enviador que levanta exceção inesperada** (não `FalhaEnviador`), com o telefone na mensagem.
   Esperado: aquele envio fica `falhou` (motivo `erro_inesperado:<Tipo>`), os outros seguem, a
   saída é 1 e o telefone não aparece no log. Teste na Task 9.

## Pendências do dono (spec, P-A e P-B)
- **P-A, quebras de linha dos modelos:** a Task 5 usa o texto da spec. Se o dono ajustar, só a
  Task 5 muda.
- **P-B, host do link no sandbox:** sem resposta, `HOSTS_DE_FATURA` usa `sandbox.asaas.com` como
  hipótese declarada. Se o dono autorizar a medição, a Task 4 ganha um passo: um GET só de
  leitura da cobrança `pay_0_rieelhiy4gi079` pelo programa, com o resultado em
  `provas/saidas/host-da-fatura.txt`, mostrando só o host.

---

### Task 1: Migração 0002, modelos e a sincronização que não toca a autorização

**Files:**
- Create: `migrations/versions/0002_envio_whatsapp.py`, `tests/integracao/test_migracao_0002.py`
- Modify: `src/vesper_cobranca/db/modelos.py`, `tests/integracao/conftest.py` (TRUNCATE inclui
  `envios`), `tests/integracao/test_sincronizacao.py`

**Interfaces (produz):**
- `Cliente.autorizado_whatsapp: bool` (server_default false) e
  `Cliente.autorizado_whatsapp_em: datetime | None`.
  - CHECK `ck_clientes_autorizacao_whatsapp`:
    `(autorizado_whatsapp AND autorizado_whatsapp_em IS NOT NULL) OR (NOT autorizado_whatsapp AND autorizado_whatsapp_em IS NULL)`.
- `LembretePlanejado` ganha `UniqueConstraint("empresa_id", "id", name="uq_lembretes_empresa_id")`.
- `class Envio(Base)`, `__tablename__ = "envios"`:
  - **Colunas:**
    - `id` (BigInteger, Identity, PK);
    - `empresa_id` (FK `fk_envios_empresa`);
    - `lembrete_id` (BigInteger, not null);
    - `canal`, `modelo`, `status` (Text, not null);
    - `motivo`, `id_provedor` (Text, null);
    - `criado_em`, `atualizado_em` (timestamptz, not null).
  - **Restrições:**
    - `uq_envios_lembrete` (`lembrete_id`);
    - `fk_envios_lembrete_mesma_empresa` (`empresa_id`, `lembrete_id`) →
      `lembretes_planejados(empresa_id, id)`;
    - `ck_envios_canal` (`canal IN ('whatsapp','email')`);
    - `ck_envios_status` (`status IN ('pendente','enviado','falhou')`);
    - `ck_envios_enviado_tem_id` (`status <> 'enviado' OR id_provedor IS NOT NULL`);
    - `ck_envios_falhou_tem_motivo` (`status <> 'falhou' OR motivo IS NOT NULL`).
- `downgrade()` desfaz tudo na ordem inversa.

- [ ] **Step 1: testes da migração (falham):**
  - `test_autorizacao_nasce_falsa_e_sem_data`: um INSERT de cliente sem as colunas novas resulta
    em `(False, None)`.
  - `test_autorizacao_incoerente_e_recusada`: `autorizado_whatsapp=true` com `_em` nulo levanta
    `IntegrityError`.
  - `test_um_envio_por_lembrete`: o segundo INSERT com o mesmo `lembrete_id` levanta
    `IntegrityError`.
  - `test_envio_nao_aponta_para_lembrete_de_outra_empresa` (usa `outra_empresa_id`): levanta
    `IntegrityError`.
  - `test_status_e_coerencia_do_envio`: parametrizado com `('xyz', None, None)`,
    `('enviado', None, None)` e `('falhou', None, None)`; todos levantam `IntegrityError`.
  - `test_downgrade_para_0001_e_upgrade_de_volta`:
    - depois de `command.downgrade(cfg, "0001")`, o inspector não vê `envios`, `clientes` não tem
      as 2 colunas e `uq_lembretes_empresa_id` não existe;
    - `command.upgrade(cfg, "head")` roda em `finally`;
    - depois do upgrade, `compare_metadata` volta a `[]`.
- [ ] **Step 2:** `uv run pytest tests/integracao/test_migracao_0002.py -q`. Expected: falhas
  (coluna e tabela inexistentes).
- [ ] **Step 3:** escrever `0002_envio_whatsapp.py` à mão (`revision="0002"`,
  `down_revision="0001"`) e o modelo `Envio` e as colunas em `db/modelos.py`. No conftest,
  `TRUNCATE envios, lembretes_planejados, cobrancas, clientes RESTART IDENTITY CASCADE`.
- [ ] **Step 4: teste de CA1 na sincronização.**
  `test_sincronizacao.py::test_resync_nao_sobrescreve_autorizacao_whatsapp`:
  1. sincroniza;
  2. faz `UPDATE` de autorizado=true, `_em=T`;
  3. sincroniza de novo (nome e telefone mudados no fake).

  Esperado: autorizado continua `(True, T)`, e o nome foi atualizado. Ele deve passar sem mudança
  de código, porque o upsert só seta nome, telefone, e-mail e atualizado_em. É prova de
  regressão: anotar no ledger que já nasce verde.
- [ ] **Step 5:** `uv run pytest -q`. Expected: tudo verde, incluindo
  `test_modelos_batem_com_a_migracao`.
- [ ] **Step 6:** commit `feat: migração 0002 (autorização de WhatsApp e tabela envios)`.

### Task 2: Janela de envio (pura)

**Files:** Create `src/vesper_cobranca/envio/__init__.py`, `src/vesper_cobranca/envio/janela.py`,
`tests/unit/test_janela.py`

**Interfaces:** `INICIO = time(8, 0)`, `FIM = time(20, 0)`,
`def dentro_da_janela(agora: datetime) -> bool`. Levanta `ValueError` para instante sem fuso.
Converte para `FUSO_SP` e compara `INICIO <= hora < FIM`.

- [ ] **Step 1:** `test_dentro_da_janela`, parametrizado com instantes em **UTC**. O horário de
  São Paulo é UTC−3, sem horário de verão.

  | Instante (UTC) | Horário em SP | Esperado |
  |---|---|---|
  | 2026-03-10 10:59 | 07:59 | False |
  | 10:59:59.999999 | 07:59:59.999999 | False |
  | 11:00 | 08:00 | True |
  | 22:59 | 19:59 | True |
  | 22:59:59.999999 | 19:59:59.999999 | True |
  | 23:00 | 20:00 | False |
  | 2026-03-11 02:00 | 23:00 | False |

  Também:
  - `test_instante_em_outro_fuso_e_convertido`: 2026-03-10 20:00+09:00 (08:00 em SP) dá True;
  - `test_instante_sem_fuso_e_recusado`: levanta `ValueError`.
- [ ] **Step 2:** rodar. Expected: FAIL (módulo inexistente).
- [ ] **Step 3:** implementar.
- [ ] **Step 4:** rodar. Expected: PASS.
- [ ] **Step 5:** commit `feat: janela de envio 08:00–20:00 em São Paulo`.

### Task 3: Telefone celular brasileiro → E.164 (puro)

**Files:** Create `src/vesper_cobranca/envio/telefone.py`, `tests/unit/test_telefone.py`

**Interfaces:**
- `DDDS_VALIDOS: frozenset[str]`: os 67 DDDs, ou seja 11–19, 21, 22, 24, 27, 28, 31–35, 37, 38,
  41–49, 51, 53–55, 61–69, 71, 73–75, 77, 79, 81–89 e 91–99.
- `def celular_e164(telefone: str | None) -> str | None`. Algoritmo:
  1. aceita só os caracteres `0-9`, espaço, `()`, `-`, `.` e um `+` inicial;
  2. remove a pontuação;
  3. se sobrarem 13 dígitos começando por `55`, remove o `55`;
  4. exige 11 dígitos ASCII (`re.fullmatch(r"[0-9]{11}")`), DDD em `DDDS_VALIDOS` e terceiro
     dígito `9`;
  5. devolve `"+55" + dígitos`.

- [ ] **Step 1: `test_formatos_aceitos`.** Todos estes dão `"+5511999990000"`: `"11999990000"`,
  `"(11) 99999-0000"`, `"+55 11 99999-0000"`, `"55 11 99999 0000"`, `"5511999990000"` e
  `"11.99999.0000"`. Além disso, `"21987654321"` dá `"+5521987654321"`.
- [ ] **Step 2: `test_formatos_recusados`.** Todos estes dão `None`:

  | Valor | Por quê |
  |---|---|
  | `None`, `""`, `"   "` | vazio |
  | `"1133334444"` | fixo |
  | `"11899990000"` | terceiro dígito não é 9 |
  | `"20999990000"` | DDD 20 não existe |
  | `"+1 415 555 0100"` | estrangeiro |
  | `"011999990000"` | zero à esquerda |
  | `"119999900001"` | 12 dígitos |
  | `"11 99999-000a"` | letra |
  | `"５５11999990000"` | dígitos de largura total |
  | `"11999990000 ramal 2"` | texto extra |
  | `"++5511999990000"` | `+` repetido |

  Também `test_lista_de_ddds`: `len(DDDS_VALIDOS) == 67`; `"20"`, `"23"`, `"25"`, `"26"`, `"29"`,
  `"30"`, `"36"`, `"39"`, `"40"`, `"50"`, `"52"`, `"56"`, `"60"`, `"70"`, `"72"`, `"76"`, `"78"`,
  `"80"` e `"90"` não estão na lista; `"11"`, `"55"`, `"99"` estão.
- [ ] **Step 3:** rodar (FAIL), implementar, rodar (PASS).
- [ ] **Step 4:** commit `feat: telefone celular brasileiro normalizado para E.164`.

### Task 4: Link da fatura (puro) e `invoiceUrl` na cobrança consultada

**Files:**
- Create: `src/vesper_cobranca/envio/link.py`, `tests/unit/test_link.py`
- Modify: `src/vesper_cobranca/asaas/modelos.py`, `tests/unit/test_modelos_asaas.py`

**Interfaces:**
- `HOSTS_DE_FATURA: Mapping[str, frozenset[str]] = {URL_SANDBOX: frozenset({"sandbox.asaas.com"})}`.
  O host do sandbox é **hipótese** (P-B).
- `def problema_no_link(link: str | None, hosts: frozenset[str]) -> str | None`. Devolve `None`
  quando o link é aceito, `"ausente"` quando é `None` ou vazio, e `"fora_do_permitido"` em
  qualquer outro caso. Regras:
  - `urlsplit(link).scheme == "https"`;
  - `hostname` (minúsculo) em `hosts`;
  - sem `username` nem `password`;
  - `port is None`;
  - nenhum caractere de espaço ou controle no link.

  Não confere o caminho (declarado).
- `CobrancaAsaas` ganha `link_fatura: str | None = None`, no fim. `cobranca_de_json` lê
  `invoiceUrl` de forma **tolerante**: texto sem NUL vira o link; ausente, não-texto ou com NUL
  vira `None`, **sem rejeitar o registro**. Assim o planejamento do Incremento 1 não muda.

- [ ] **Step 1: `test_problema_no_link`, parametrizado com `hosts={"sandbox.asaas.com"}`.**
  - Aceitos (`None`): `https://sandbox.asaas.com/i/abc123` e `HTTPS://SANDBOX.ASAAS.COM/i/abc`.
  - `"ausente"`: `None` e `""`.
  - `"fora_do_permitido"`:
    - `http://sandbox.asaas.com/i/x`;
    - `https://www.asaas.com/i/x` (produção não vale no sandbox);
    - `https://sandbox.asaas.com.evil.com/i/x`;
    - `https://evil.com/sandbox.asaas.com/i/x`;
    - `https://sandbox.asaas.com@evil.com/i/x`;
    - `https://user@sandbox.asaas.com/i/x`;
    - `https://sandbox.asaas.com:8443/i/x`;
    - `https://sandbox.asaas.com/i/x y`;
    - `"https://sandbox.asaas.com/i/x\n"`;
    - `javascript:alert(1)`;
    - `//sandbox.asaas.com/i/x`.

  Também `test_hosts_por_ambiente`: `HOSTS_DE_FATURA == {URL_SANDBOX: frozenset({"sandbox.asaas.com"})}`.
- [ ] **Step 2:** em `test_modelos_asaas.py`:
  - `test_cobranca_le_invoice_url`: o modelo `cobranca.json` dá `link_fatura == "https://sandbox.asaas.com/i/exemplo"`;
  - `test_invoice_url_estranho_nao_rejeita_a_cobranca`: os valores `123`, `{}`, `None`, ausente e
    `"https://x\x00"` dão `link_fatura is None`, e o registro é aceito.
- [ ] **Step 3:** rodar (FAIL), implementar, rodar a suíte inteira. Os testes do Incremento 1
  que comparam um `CobrancaAsaas` ou uma `Decisao` inteira passam a esperar o `link_fatura` do
  modelo JSON. Atualizar só essa expectativa, sem afrouxar nada (anotar no ledger).
- [ ] **Step 4 (só se o dono autorizar a P-B, opção a):** o comando de medição está descrito na
  seção de pendências. Gravar só o host em `provas/saidas/host-da-fatura.txt`; se divergir de
  `sandbox.asaas.com`, ajustar `HOSTS_DE_FATURA` e o teste.
- [ ] **Step 5:** commit `feat: link da fatura validado por https e host do Asaas`.

### Task 5: Modelos de WhatsApp e parâmetros (puro) e `docs/modelos-whatsapp.md`

**Files:** Create `src/vesper_cobranca/envio/modelos.py`, `docs/modelos-whatsapp.md`,
`tests/unit/test_modelos_whatsapp.py`

**Interfaces:**
- `@dataclass(frozen=True) class ModeloWhatsApp: nome: str; texto: str`; `CATEGORIA = "Utilidade"`;
  `IDIOMA = "pt_BR"`.
- `MODELO_POR_ETAPA: Mapping[Etapa, ModeloWhatsApp]`, com os textos exatos da spec (Escopo,
  item 5).
- `class ParametroInvalido(ValueError)`. A mensagem é `"{{N}} <problema>"`, em que o problema é
  `vazio`, `contém quebra de linha`, `contém tab` ou `tem mais de 4 espaços seguidos`. **Nunca
  contém o valor.**
- `def validar_parametro(posicao: int, valor: str) -> None`. Vazio = `valor.strip() == ""`. Quebra
  de linha = qualquer um de `\n \r \v \f \x1c \x1d \x1e \x85    `. Espaços = `" {5,}"`,
  só U+0020 (declarado).
- `def montar_parametros(nome: str, valor_centavos: int, vencimento: date, link: str) -> tuple[str, str, str, str]`:
  devolve `(nome, formatar_reais(valor_centavos), f"{vencimento:%d/%m/%Y}", link)` e valida os 4.
- `def renderizar(modelo: ModeloWhatsApp, parametros: tuple[str, str, str, str]) -> str`: troca
  `{{1}}`…`{{4}}`.
- `docs/modelos-whatsapp.md` tem, para cada modelo:
  - um cabeçalho `## <nome>`;
  - as linhas `Categoria: Utilidade` e `Idioma: pt_BR`;
  - o texto num bloco ```` ```text ````;
  - a lista dos parâmetros;
  - a nota sobre `[contato]`.

- [ ] **Step 1: testes.**
  - `test_modelo_por_etapa`: D-3 → `vesper_lembrete_vencimento`, D0 → `vesper_vencimento_hoje`,
    D+3 → `vesper_fatura_em_aberto`.
  - `test_textos_exatos`: literais copiados da spec.
  - `test_documento_igual_ao_codigo`: lê os blocos ```` ```text ```` de cada `## <nome>` e compara
    com o código; também confere `Categoria: Utilidade` e `Idioma: pt_BR`.
  - `test_regras_da_meta_nos_modelos`:
    - `{{1}}`…`{{4}}` aparecem uma vez cada, em ordem;
    - o texto não começa nem termina com variável;
    - tem até 1024 caracteres;
    - contém `[contato]`.
  - `test_montar_parametros`: `("Ana Souza", 123456, date(2026,3,10), "https://sandbox.asaas.com/i/abc")`
    dá `("Ana Souza", "R$ 1.234,56", "10/03/2026", "https://sandbox.asaas.com/i/abc")`.
  - `test_renderizar_d0`: a string completa e exata.
  - `test_parametro_invalido`, parametrizado:

    | Valor | Mensagem |
    |---|---|
    | `""`, `"   "` | `{{1}} vazio` |
    | `"Ana\nSouza"`, `"Ana\rSouza"`, `"Ana Souza"`, `"Ana\x85Souza"` | `{{1}} contém quebra de linha` |
    | `"Ana\tSouza"` | `{{1}} contém tab` |
    | `"Ana     Souza"` (5 espaços) | `{{1}} tem mais de 4 espaços seguidos` |

    Em todos, o valor não aparece em `str(erro)`.
  - `test_quatro_espacos_e_aceito`.
  - `test_link_invalido_aponta_o_parametro_4`: `montar_parametros(..., link="https://x/\n")`
    levanta com a mensagem `{{4}} contém quebra de linha`.
- [ ] **Step 2:** rodar (FAIL), implementar, rodar (PASS).
- [ ] **Step 3:** commit `feat: modelos de WhatsApp e montagem dos parâmetros`.

### Task 6: Portões (puros) e classificação de falha

**Files:** Create `src/vesper_cobranca/envio/portoes.py`, `tests/unit/test_portoes.py`

**Interfaces (consome Tasks 3–5 e `checagem.Decisao`):**
- `@dataclass(frozen=True) class Barrado: motivo: str; detalhe: str | None; falha: bool`.
- `portao_autorizacao(autorizado: bool, optout_whatsapp: bool) -> Barrado | None`: devolve
  `nao_autorizado` (falha False), que tem precedência, ou `optout_whatsapp` (False).
- `portao_telefone(telefone: str | None) -> str | Barrado`: devolve o E.164 ou
  `Barrado("telefone_invalido", None, True)`. O detalhe é sempre `None`: nunca dígitos.
- `portao_checagem(decisao: Decisao, etapa: Etapa) -> Barrado | None`:
  - `SEM_ETAPA_APOS_CHECAGEM` dá `("etapa_mudou", decisao.detalhe, False)`;
  - outro motivo dá `(decisao.motivo.value, decisao.detalhe, decisao.falha)`;
  - motivo `None` sem `LembreteDoDia(etapa, Canal.WHATSAPP)` em `decisao.lembretes` dá
    `("etapa_mudou", f"vencimento={atual.vencimento.isoformat()}", False)`.
- `portao_link(link: str | None, hosts: frozenset[str]) -> Barrado | None`: devolve
  `("link_invalido", problema, True)`.
- `portao_parametros(nome, valor_centavos, vencimento, link) -> tuple[str, str, str, str] | Barrado`:
  devolve `("parametro_invalido", str(erro), True)`.
- `barrado_por_envio_anterior(status: str, motivo: str | None) -> Barrado`:
  - `enviado` dá `("ja_enviado", None, False)`;
  - `falhou` dá `("falhou_antes", motivo, False)`;
  - `pendente` dá `("pendente_sem_confirmacao", None, True)`.
- `FORA_DA_JANELA = Barrado("fora_da_janela", None, True)`,
  `RESERVADO_POR_OUTRA = Barrado("reservado_por_outra_execucao", None, False)` e
  `LEMBRETE_MUDOU = Barrado("lembrete_mudou_antes_da_reserva", None, False)`.

- [ ] **Step 1: testes.**
  - `test_portao_autorizacao`: as 4 combinações.
  - `test_portao_telefone`.
  - `test_portao_checagem`, com uma `Decisao` montada à mão para cada caso:

    | Caso | Esperado |
    |---|---|
    | paga | `("paga_na_checagem", "RECEIVED", False)` |
    | falha na consulta | `falha=True` |
    | não encontrada | `falha=True` |
    | bloqueada desconhecida | `falha=True` |
    | bloqueada conhecida | `falha=False` |
    | apagada | `falha=False` |
    | sem etapa | `etapa_mudou` com detalhe `vencimento=…` |
    | lembretes com D0 e etapa D-3 | `etapa_mudou` |
    | `(D0, whatsapp)` e etapa D0 | `None` |
  - `test_portao_link`.
  - `test_portao_parametros`.
  - `test_envio_anterior`.
  - `test_constantes`: os três `Barrado` acima, com o `falha` de cada um.
- [ ] **Step 2:** rodar (FAIL), implementar, rodar (PASS).
- [ ] **Step 3:** commit `feat: portões do envio e classificação de falha`.

### Task 7: Enviador (Protocol) e enviador falso

**Files:** Create `src/vesper_cobranca/envio/enviador.py`, `tests/unit/test_enviador_falso.py`

**Interfaces:**
- `@dataclass(frozen=True) class MensagemWhatsApp`, com os campos:
  - `telefone_e164: str = field(repr=False)`;
  - `modelo: str`;
  - `idioma: str`;
  - `parametros: tuple[str, str, str, str]`.
- `class FalhaEnviador(Exception)`, com o atributo `motivo: str` (sem dados do cliente).
- `class EnviadorWhatsApp(Protocol): def enviar(self, mensagem: MensagemWhatsApp) -> str`. Devolve
  o id do provedor.
- `class EnviadorFalso`:
  - construtor `__init__(self, *, falhar_quando: Callable[[MensagemWhatsApp], bool] | None = None)`;
  - `chamadas: list[MensagemWhatsApp]`, protegida por `threading.Lock`;
  - `enviar()` registra **toda** chamada, inclusive as que falham;
  - se `falhar_quando(m)`, levanta `FalhaEnviador("falha_simulada")`;
  - senão, devolve `f"falso-{n}"`, com `n` sequencial a partir de 1.

- [ ] **Step 1: testes.**
  - `test_registra_e_devolve_ids_sequenciais`.
  - `test_simula_falha_e_registra_a_chamada`.
  - `test_repr_da_mensagem_nao_mostra_o_telefone`.
  - `test_falso_e_um_enviador_whatsapp`: confere a assinatura com o Protocol.
  - `test_registro_seguro_entre_threads`: 2 threads × 500 chamadas dão 1000 chamadas e ids
    únicos.
- [ ] **Step 2:** rodar (FAIL), implementar, rodar (PASS).
- [ ] **Step 3:** commit `feat: interface do enviador de WhatsApp e enviador falso`.

### Task 8: Autorização (autorizar e revogar)

**Files:** Create `src/vesper_cobranca/autorizacao.py`, `tests/integracao/test_autorizacao.py`

**Interfaces:**
- `class ClienteNaoEncontrado(Exception)`, com o atributo `asaas_id`.
- `@dataclass(frozen=True) class ResultadoAutorizacao: asaas_id: str; mudou: bool; autorizado_em: datetime | None`.
- `autorizar_whatsapp(engine, empresa_id: int, asaas_id: str, agora: datetime) -> ResultadoAutorizacao`.
  Faz `UPDATE … WHERE empresa_id AND asaas_id AND NOT autorizado_whatsapp RETURNING`. Se não
  atualizou nada, faz um SELECT:
  - sem linha → `ClienteNaoEncontrado`;
  - já autorizado → `mudou=False` com a data original.
- `revogar_whatsapp(engine, empresa_id: int, asaas_id: str) -> ResultadoAutorizacao`: põe
  `false` e `NULL`, com a mesma lógica de "mudou".
- Log `autorizacao_whatsapp acao=<autorizar|revogar> cliente=<asaas_id> mudou=<bool>`, sem
  contato.

- [ ] **Step 1: testes.**
  - `test_autorizar_grava_flag_e_instante`.
  - `test_autorizar_de_novo_mantem_a_data_original`.
  - `test_revogar_apaga_flag_e_data`.
  - `test_revogar_quem_nao_esta_autorizado_nao_muda_nada`.
  - `test_cliente_inexistente`: `ClienteNaoEncontrado`, para autorizar e para revogar.
  - `test_isolamento_por_empresa`: o mesmo `asaas_id` em `outra_empresa_id` não é afetado.
  - `test_log_sem_contato`: o telefone e o e-mail do cliente não aparecem em `caplog`.
- [ ] **Step 2:** rodar (FAIL), implementar, rodar (PASS).
- [ ] **Step 3:** commit `feat: autorizar e revogar o WhatsApp de um cliente`.

### Task 9: Orquestração do envio e ADR-0002

**Files:**
- Create: `src/vesper_cobranca/envio/orquestracao.py`, `tests/integracao/test_envio.py`,
  `docs/adr/0002-envio-no-maximo-uma-vez.md`
- Modify: `tests/fakes/relogio.py` (se precisar de um relógio controlado por função)

**Interfaces:**
- `@dataclass(frozen=True) class Enviado: lembrete_id: int; cobranca_asaas_id: str; etapa: Etapa; modelo: str; id_provedor: str; previa: str`.
- `@dataclass(frozen=True) class NaoEnviado: lembrete_id: int; cobranca_asaas_id: str; etapa: Etapa; motivo: str; detalhe: str | None`.
- `@dataclass(frozen=True) class RelatorioDeEnvio: hoje: date; enviados: tuple[Enviado, ...]; nao_enviados: tuple[NaoEnviado, ...]; houve_falha: bool`.
- `class ForaDaJanela(Exception)`, com o atributo `agora_sp: datetime`.
- `enviar_lembretes(engine, leitor: LeitorAsaas, enviador: EnviadorWhatsApp, relogio: Relogio, empresa_id: int, hosts_de_fatura: frozenset[str]) -> RelatorioDeEnvio`.

**Algoritmo:**
1. `agora = relogio.agora()`. Fora da janela, levanta `ForaDaJanela` antes de qualquer acesso ao
   banco ou ao Asaas.
2. `hoje = hoje_em_sao_paulo(agora)`.
3. Numa conexão curta, lê os lembretes `empresa_id`, `canal='whatsapp'`, `status='planejado'` e
   `data_planejada=hoje`, com JOIN em `cobrancas` e `clientes` e LEFT JOIN em `envios`, tudo
   filtrado por `empresa_id`, em ordem de `lembrete.id`.
4. Um lembrete que já tem linha em `envios` vira `barrado_por_envio_anterior`, sem consulta.
5. Para cada um dos outros, na ordem:
   1. `portao_autorizacao`;
   2. `portao_telefone`;
   3. `decidir_com_checagem(leitor, asaas_id, ClienteParaRegra(telefone=e164, email=None, optout_whatsapp=False, optout_email=True), hoje)`,
      sem conexão aberta, e depois `portao_checagem`;
   4. `portao_link(decisao.atual.link_fatura, hosts_de_fatura)`;
   5. `portao_parametros(nome do banco, atual.valor_centavos, atual.vencimento, link)`;
   6. a janela de novo, com `relogio.agora()`; se fechou, `FORA_DA_JANELA`;
   7. reserva numa transação curta:
      `INSERT INTO envios (...) SELECT ... FROM lembretes_planejados WHERE id=:l AND empresa_id=:e AND status='planejado' AND data_planejada=:hoje AND canal='whatsapp' ON CONFLICT (lembrete_id) DO NOTHING RETURNING id`.
      Se não voltar linha e existir envio para o lembrete, é `RESERVADO_POR_OUTRA`; senão,
      `LEMBRETE_MUDOU`;
   8. `enviador.enviar(MensagemWhatsApp(e164, modelo.nome, IDIOMA, parametros))`, sem conexão
      aberta;
   9. numa transação curta, `UPDATE envios`:
      - sucesso → `enviado`, com `id_provedor`;
      - `FalhaEnviador` → `falhou`, com o motivo dela;
      - qualquer outra `Exception` → `falhou`, com `erro_inesperado:<Tipo>`.

      Em todos os casos, `atualizado_em = relogio.agora()`.
6. Logs:
   - `envio_registrado lembrete=… modelo=… id_provedor=…`;
   - `envio_nao_realizado lembrete=… cobranca=… motivo=… detalhe=…`.

   Nunca com telefone nem link.
7. `houve_falha` é verdadeiro se algum `Barrado.falha` ou algum envio `falhou`.

**Testes**, todos com `HOJE=2026-03-10` e o relógio às 12:00 em SP (15:00 UTC). O plano do dia
é montado com `planejar` sobre o `FakeAsaas`, e o cliente é autorizado com `autorizar_whatsapp`.

- [ ] **Step 1: testes de CA1, CA5 e CA7.**
  - `test_cliente_nao_autorizado_nao_recebe`: 0 chamadas, `nao_autorizado`,
    `houve_falha=False`.
  - `test_optout_whatsapp_nao_recebe_mesmo_autorizado`.
  - `test_autorizado_recebe_modelo_e_parametros_exatos`:
    - D0 → `vesper_vencimento_hoje`;
    - parâmetros `("Cliente Teste", "R$ 100,00", "10/03/2026", "https://sandbox.asaas.com/i/exemplo")`;
    - `telefone_e164 == "+5511999990000"`;
    - `envios` tem `enviado`, `falso-1` e o modelo certo;
    - `previa` é o texto renderizado.
  - `test_modelo_por_etapa`: parametrizado com D-3 e D+3.
  - `test_nao_envia_cancelado_outro_dia_email_nem_outra_empresa`. Monta por SQL:
    - um lembrete cancelado;
    - um lembrete com `data_planejada` de ontem;
    - os lembretes de e-mail (que ficam sem linha em `envios`);
    - cliente, cobrança e lembrete `planejado` de hoje em `outra_empresa_id`, com cliente
      autorizado.

    Esperado: nenhuma chamada para eles e nenhuma linha em `envios` fora da Vesper.
- [ ] **Step 2: testes de CA3 e dos portões de dado.**
  - `test_pagou_depois_do_planejar_nao_recebe`:
    - `fake.alterar_cobranca(status="RECEIVED")` depois do planejar;
    - esperado: 0 chamadas e `NaoEnviado` com motivo `paga_na_checagem` e detalhe `RECEIVED`;
    - exatamente 1 `GET /v3/payments/<id>` feito pelo `enviar`.
  - `test_falha_na_consulta_nao_envia`: timeout dá `falha_na_consulta`, `houve_falha=True` e 0
    chamadas.
  - `test_vencimento_remarcado_da_etapa_mudou`.
  - `test_telefone_invalido_nao_envia_e_conta_falha`.
  - `test_link_ausente_ou_fora_do_dominio_nao_envia`, parametrizado.
  - `test_nome_com_quebra_de_linha_nao_envia`: dá `parametro_invalido` com detalhe
    `{{1}} contém quebra de linha`.
- [ ] **Step 3: testes de CA6, do CA4 sequencial e do Review Focus 4 e 5.**
  - `test_falha_do_enviador_marca_falhou_e_os_outros_seguem`:
    - `falhar_quando` só para `pay_1`;
    - esperado: `pay_1` `falhou` com `falha_simulada`, `pay_2` `enviado`, `houve_falha=True`;
    - a reexecução não chama o enviador para nenhum dos dois, e `pay_1` aparece como
      `falhou_antes`.
  - `test_erro_inesperado_do_enviador_marca_falhou_sem_vazar_telefone`: a exceção
    `RuntimeError("+5511999990000")` dá `falhou` com `erro_inesperado:RuntimeError`, e o telefone
    não aparece em `caplog`.
  - `test_reexecucao_nao_reenvia`: duas execuções dão 1 chamada por lembrete; a segunda reporta
    `ja_enviado`.
  - `test_pendente_deixado_por_queda_nao_e_reenviado`: um `INSERT` de `pendente` à mão dá 0
    chamadas, `pendente_sem_confirmacao` e `houve_falha=True`.
  - `test_lembrete_cancelado_entre_selecao_e_reserva_nao_e_enviado`: o
    `fake.ao_consultar_cobranca` faz `UPDATE` do lembrete para `cancelado`; esperado: 0 chamadas
    e `lembrete_mudou_antes_da_reserva`.
- [ ] **Step 4: testes da janela.**
  - `test_fora_da_janela_no_inicio_nao_consulta_nem_envia`: `ForaDaJanela`,
    `fake.requisicoes == []` e 0 chamadas.
  - `test_janela_que_fecha_no_meio`:
    - o relógio devolve 19:59 em SP enquanto `len(enviador.chamadas) == 0`, e 20:00 depois;
    - com 2 lembretes, o 1º é `enviado` e o 2º fica com `fora_da_janela`;
    - `houve_falha=True`.
  - `test_relatorio_e_log_sem_telefone`.
- [ ] **Step 5:** rodar (FAIL), implementar, rodar a suíte inteira (PASS).
- [ ] **Step 6: ADR-0002 "Envio no máximo uma vez, com reserva pelo banco"** (skill
  engineering:architecture), no formato do ADR-0001.
  - **Opções:**
    - **A:** reservar e depois enviar, no máximo uma vez (escolhida);
    - **B:** enviar e depois registrar, com risco de duplicar se cair entre os dois;
    - **C:** reenvio automático de `falhou`/`pendente`, pelo menos uma vez.
  - **Consequências:**
    - `pendente` significa "pode ter saído ou não", e alguém confere à mão;
    - `falhou` não volta;
    - a reserva condicional fecha a corrida com o `planejar`.
- [ ] **Step 7:** commit `feat: envio dos lembretes de WhatsApp com portões e reserva (enviador falso)`.

### Task 10: Concorrência do envio (CA4, 50 rodadas)

**Files:** Create `tests/integracao/test_concorrencia_envio.py`

- [ ] **Step 1: `test_duas_execucoes_simultaneas_enviam_uma_vez_cada`**, parametrizado com
  `range(50)`.
  - **Preparação:**
    - 4 cobranças em D0, cada uma com `invoiceUrl=f"https://sandbox.asaas.com/i/pay_{i}"`;
    - cliente autorizado;
    - um `planejar` antes.
  - **Execução:**
    - duas threads rodam `enviar_lembretes` com **um único** `EnviadorFalso` compartilhado;
    - uma barreira `Barrier(2, timeout=10)` em `fake.ao_consultar_cobranca`;
    - um erro numa thread aborta a barreira, como no Incremento 1.
  - **Asserções:**
    - nenhuma thread viva;
    - `erros == {}`;
    - `Counter(m.parametros[3] for m in enviador.chamadas)` tem exatamente 1 para cada um dos 4
      links;
    - `envios` tem 4 linhas, todas `enviado`;
    - a soma de `enviados` dos dois relatórios é 4.
- [ ] **Step 2:** rodar. Expected: PASS nas 50. É o alvo dos mutantes de CA4 na Task 13.
- [ ] **Step 3:** commit `test: duas execuções simultâneas de enviar não duplicam (50 rodadas)`.

### Task 11: Comandos `enviar`, `autorizar-whatsapp` e `revogar-whatsapp`

**Files:**
- Modify: `src/vesper_cobranca/cli.py`, `README.md`
- Create: `tests/integracao/test_cli_envio.py`

**Interfaces:**
- `main(argv=None, *, ambiente=None, relogio=None, transporte=None, saida=None, enviador: EnviadorWhatsApp | None = None) -> int`.
  - Subcomandos: `planejar` (inalterado), `enviar` (sem argumentos), `autorizar-whatsapp <id>`
    e `revogar-whatsapp <id>`.
  - Um `enviador` que não seja `EnviadorFalso` dá código 2, com a mensagem
    `Só o enviador falso é aceito neste incremento`, e nada é chamado. Sem `enviador`, o comando
    cria um `EnviadorFalso()`.
  - Os hosts vêm de `HOSTS_DE_FATURA[configuracao.asaas_url]`.
  - O tratamento de erro do Incremento 1 (configuração, banco, empresa, barreira final com o
    local do erro) vale para todos os subcomandos.
- **Saída de `enviar`** (exata). A 1ª linha sai sempre que o subcomando é válido:
  ```
  ENVIO FALSO — nenhuma mensagem saiu
  Lembretes de WhatsApp de 2026-03-10 (America/Sao_Paulo)

  Enviados
  <lembrete_id> | <pay_id> | <etapa> | <modelo> | <id_provedor>
      <cada linha da prévia, recuada 4 espaços>
  (nenhum)

  Não enviados
  <lembrete_id> | <pay_id> | <etapa> | <motivo> | <detalhe ou ->
  (nenhum)

  Resumo: N enviados, M não enviados
  ```
  Fora da janela no início, depois do cabeçalho:
  `Fora da janela de envio (08:00–20:00, America/Sao_Paulo): agora são HH:MM. Nada foi enviado.`
  O código é 2.
- **Mensagens de autorização:**
  - `Cliente <id> autorizado para WhatsApp em AAAA-MM-DD HH:MM (America/Sao_Paulo)`;
  - `Cliente <id> já estava autorizado desde AAAA-MM-DD HH:MM (America/Sao_Paulo); nada mudou`;
  - `Autorização de WhatsApp do cliente <id> revogada`;
  - `Cliente <id> não estava autorizado; nada mudou`.

  Tudo isso sai com código 0. `Cliente <id> não encontrado no banco: rode \`vesper-cobranca planejar\` antes`
  sai com código 2.

- [ ] **Step 1: testes.**
  - `test_janela_de_ponta_a_ponta`, parametrizado:

    | Instante (UTC) | Código | Chamadas |
    |---|---|---|
    | 10:59 | 2 | 0 |
    | 11:00 | 0 | 1 |
    | 22:59 | 0 | 1 |
    | 23:00 | 2 | 0 |

    A 1ª linha é sempre o cabeçalho, e fora da janela aparece o texto acima.
  - `test_saida_lista_enviados_e_nao_enviados_sem_telefone`: as linhas exatas; nem o telefone
    nem os seus dígitos aparecem em stdout ou em `caplog`; o link não aparece em `caplog`.
  - `test_codigo_1_quando_o_enviador_falha` e `test_codigo_0_com_bloqueios_legitimos`.
  - `test_comando_so_aceita_o_enviador_falso`.
  - `test_enviar_nao_aceita_argumentos` (código 2).
  - `test_autorizar_e_revogar_pelo_comando` e `test_cliente_inexistente_sai_com_2`.
  - `test_chave_nao_aparece_na_saida_do_enviar`, com o canário do Incremento 1.
- [ ] **Step 2:** rodar (FAIL), implementar, rodar a suíte inteira (PASS).
- [ ] **Step 3:** README: uma seção "Envio (falso) por WhatsApp" com os 3 comandos, a janela, os
  portões e a frase "nada chama a Meta neste incremento".
- [ ] **Step 4:** commit `feat: comandos enviar, autorizar-whatsapp e revogar-whatsapp`.

### Task 12: CA8 — nada da Meta, nenhum segredo novo

**Files:** Create `tests/unit/test_sem_meta.py`

- [ ] **Step 1: testes.**
  - `test_src_nao_menciona_a_meta`: em todo arquivo de `src/`, `graph.facebook.com` e
    `facebook.com` não aparecem, sem diferenciar maiúsculas.
  - `test_unico_token_em_src_e_o_header_do_asaas`: em cada `.py` de `src/`,
    `texto.lower().replace("access_token", "")` não contém `token`.
  - `test_configuracao_le_so_as_variaveis_conhecidas`: um `Mapping` espião registra as chaves
    lidas por `ler_configuracao`, e o resultado é
    `{"VESPER_DATABASE_URL", "ASAAS_API_KEY", "ASAAS_BASE_URL"}`.
  - `test_ambiente_so_e_lido_no_cli`: pelo AST, `os.environ` e `getenv` aparecem só em `cli.py`.
- [ ] **Step 2:** rodar. Expected: PASS, porque o código das tasks anteriores já cumpre. Para
  provar que o guarda funciona, plantar `"graph.facebook.com"` num arquivo temporário de `src/`,
  ver o teste ficar VERMELHO, remover e anotar no ledger.
- [ ] **Step 3:** commit `test: nenhuma chamada à Meta e nenhum token (CA8)`.

### Task 13: P1 endurecida e mutantes do Incremento 2

**Files:**
- Create: `provas/__init__.py`, `provas/coletor_de_falhas.py`, `tests/unit/test_rodar_provas.py`,
  `provas/mutantes/envio-*.patch` (7)
- Modify: `provas/rodar_provas.py`, `provas/saidas/*`

**Interfaces:**
- **Plugin `provas/coletor_de_falhas.py`**, carregado com `-p provas.coletor_de_falhas` só pelo
  executor. Grava uma linha JSON por falha no arquivo de `$PROVA_FALHAS`, com os campos:
  - `nodeid`;
  - `fase`: `setup`, `call`, `teardown` ou `coleta`;
  - `tipo`: o nome da exceção;
  - `assercao`: `excinfo.errisinstance((AssertionError, pytest.fail.Exception))`.
- `classificar_vermelho(codigo: int, falhas: Sequence[Mapping[str, object]]) -> str | None`:
  devolve `None` (vermelho válido) só se `codigo == 1`, `falhas` não está vazia e toda falha tem
  `fase == "call"` e `assercao`. Senão, devolve o texto do problema.
- `_pytest(alvo)` passa a devolver `(codigo, texto, falhas)`, e a saída vermelha mostra
  `falhas de asserção: N`.

**Mutantes novos** (nome: bug → vermelhos | verdes com o mutante):

| Mutante | Bug injetado | Vermelhos | Verdes com o mutante |
|---|---|---|---|
| `envio-ca1-sem-autorizacao` | remove a chamada de `portao_autorizacao` na orquestração | `test_envio.py::test_cliente_nao_autorizado_nao_recebe` | `test_portoes.py::test_portao_autorizacao` |
| `envio-ca2-janela-ate-20h-inclusive` | `<` vira `<=` em `FIM` | `test_janela.py::test_dentro_da_janela`, `test_cli_envio.py::test_janela_de_ponta_a_ponta` | — |
| `envio-ca2-janela-em-utc` | compara `agora.time()` sem converter para SP | os mesmos dois | — |
| `envio-ca3-sem-consulta` | **não consulta**: monta a `Decisao` com os dados do banco (`link_fatura=None`) | `test_envio.py::test_pagou_depois_do_planejar_nao_recebe` (motivo e contagem de GET) | — |
| `envio-ca3-consulta-ignorada` | consulta, mas não aplica `portao_checagem` (quem pagou recebe) | o mesmo teste (0 chamadas) | — |
| `envio-ca4-reserva-consulta-depois-insere` | SELECT em `envios` e depois um INSERT simples (UNIQUE mantida) | `test_concorrencia_envio.py::test_duas_execucoes_simultaneas_enviam_uma_vez_cada` | `test_envio.py::test_reexecucao_nao_reenvia` |
| `envio-ca4-sem-unique` | sem `uq_envios_lembrete` (migração e modelo) e INSERT sem `ON CONFLICT` | o mesmo teste | `test_envio.py::test_reexecucao_nao_reenvia` |

O mutante `envio-ca3-consulta-ignorada` vai além do pedido. Ele existe porque, sem a consulta,
não há link e o envio já seria barrado por `link_invalido`. O mutante "sem consulta" prova o
motivo; este prova que quem pagou não recebe.

- [ ] **Step 1: testes do classificador.** `test_classificar_vermelho`, parametrizado:

  | Caso | Esperado |
  |---|---|
  | asserção na fase `call` | válido |
  | código 0 | problema |
  | código 2 | problema |
  | código 1 sem falhas | problema |
  | falha em `setup` | problema |
  | `RuntimeError` em `call` | problema |
  | `pytest.fail` em `call` | válido |

  Também `test_coletor_registra_fase_e_tipo` (pytester): um teste com `assert`, um com erro de
  fixture e um com `RuntimeError` geram os 3 registros certos.
- [ ] **Step 2:** rodar (FAIL), implementar, rodar (PASS).
- [ ] **Step 3:** escrever os 7 patches. Cada um aplica com `git apply --check` sobre `HEAD`.
  Acrescentar os mutantes ao `MUTANTES`.
- [ ] **Step 4:** com o banco de teste no ar, rodar `uv run python provas/rodar_provas.py`.
  Expected: código 0 e os **14** mutantes OK (os 7 do Incremento 1, revalidados com a regra
  nova, e os 7 novos).
- [ ] **Step 5:** commit `test: P1 endurecida (só vermelho por asserção) e mutantes do envio`.

### Task 14: P2 — mutmut nos módulos novos

**Files:** Modify `pyproject.toml` (`[tool.mutmut].only_mutate`),
`provas/saidas/mutmut.txt`, `provas/saidas/mutmut-justificativas.md`

- [ ] **Step 1:** acrescentar a `only_mutate`:
  - `src/vesper_cobranca/envio/janela.py`;
  - `telefone.py`;
  - `link.py`;
  - `modelos.py`;
  - `portoes.py`.

  Os 4 módulos do Incremento 1 ficam. `orquestracao.py` e `enviador.py` ficam fora, porque não
  são lógica pura; a P1 e a integração os cobrem.
- [ ] **Step 2:** `provas/mutmut/rodar.ps1`. Expected: 0 "sem teste", 0 timeout.
- [ ] **Step 3:** para cada sobrevivente, escrever o teste que o mata ou justificá-lo como
  equivalente em `mutmut-justificativas.md`, numa seção "Incremento 2".
- [ ] **Step 4:** rodar de novo até zerar os sobreviventes sem justificativa.
- [ ] **Step 5:** commit `test: mutmut dos módulos do envio (P2)`.

### Task 15: Revisão final, verificação do zero e PR

- [ ] **Step 1:** revisão final do branch inteiro por um revisor novo, no modelo mais capaz,
  usando superpowers:requesting-code-review. O revisor recebe a spec, o plano, o Review Focus e
  as linhas `Ruling:` do ledger. Cada achado crítico ou importante é corrigido com teste
  VERMELHO→VERDE; os menores vão para o PR.
- [ ] **Step 2: verificação do zero.**
  1. `docker compose --env-file <vazio> down -v`;
  2. `docker compose --env-file <vazio> up -d --wait`;
  3. `uv sync --frozen`;
  4. `uv run pytest` → tudo verde, `0 skipped`;
  5. `uv run python provas/rodar_provas.py` → código 0;
  6. push;
  7. `gh run watch` verde, guardando o link.
- [ ] **Step 3: corpo do PR**, no formato da spec (seções 1–7). Inclui:
  - a tabela CA1–CA8;
  - a P1 com os vermelhos (asserção) e os verdes;
  - o mutmut por status e as justificativas;
  - a contagem do CI e os testes deselecionados por nome;
  - P4 declarada (sem teste contra a Meta);
  - os VÃOS: "no máximo uma vez"; regras da Meta assumidas × confirmadas (tabela da spec);
    domínios do link (P-B); e-mail planejado sem envio; sem histórico de consentimento e
    revogação apaga a data; no envio real o link não vai para log nem saída; pré-visualização só
    no modo falso; só celular brasileiro; o `enviar` depende do `planejar` do dia; portão que
    barra não é persistido; janela que fecha no meio perde o lembrete do dia; o log
    `cobranca_nao_planejada` da checagem aparece também no `enviar`; escala (um GET por
    lembrete, em sequência); os achados menores da revisão.

  O corpo termina com o link da sessão.
- [ ] **Step 4:** `gh pr create --base main --head feat/cobranca-incremento-2 --title "Cobrança — incremento 2: enviar os lembretes de WhatsApp (envio falso)" --body-file <arquivo>`.
  **Sem merge.**
