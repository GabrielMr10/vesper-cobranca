# Vesper Cobrança — Segurança, PR A (texto externo saneado) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** nenhum texto vindo de fora (Asaas ou banco) chega cru ao terminal, ao log ou à mensagem
de WhatsApp. No terminal, cada caractere barrado vira `?`; no log, vira escape; no WhatsApp, o
parâmetro é recusado. O corpo montado acima de 1024 não envia.

**Architecture:**
- **Núcleo puro** (`src/vesper_cobranca/saneamento.py`, alvo do mutmut): a regra das categorias, a
  marcação para o terminal, o escape para o log e o formatador de log saneado.
- **Terminal** (`cli.py`): a camada do valor (`_texto`) e um ponto único de escrita
  (`_escrever`), que é a guarda da linha. Um teste de AST garante o ponto único.
- **Log** (`cli.py`): `configurar_log` monta o handler com `FormatoDeLogSaneado`, que saneia uma
  cópia do registro (argumentos e linha inteira).
- **WhatsApp** (`envio/modelos.py`, `envio/portoes.py`, `envio/orquestracao.py`): a categoria
  barrada no `validar_parametro` e o portão novo `portao_corpo`, antes da janela e da reserva.

**Tech Stack:** Python 3.13 (Unicode 15.1), uv, SQLAlchemy 2, psycopg 3, pytest; mutmut 3.10 em
container; Postgres 17 (Docker local, service no CI); GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-08-seguranca-texto-externo.md`

## Global Constraints

- Tudo dos incrementos anteriores continua valendo:
  - nenhum `float`, nenhum relógio solto, `empresa_id` em toda consulta e escrita, falha fechada;
  - log e saída sem telefone, e-mail ou segredo;
  - proibido afrouxar CHECK, FK ou teste para algo passar.
- **Docker:** todo `docker compose` com `--env-file` apontando para um arquivo vazio. Nunca rodar
  comando que imprima variáveis de ambiente ou configuração resolvida. Não abrir o `.env`. Testes
  que chamam `executar` fazem stub de `load_dotenv`, `find_dotenv` e `configurar_log`.
- **Envio FALSO:** nada chama a Meta; nenhum token.
- **Categorias barradas, exatamente:** `frozenset({"Cc", "Cf", "Cs", "Co", "Cn"})`, por
  `unicodedata.category`.
- **Marcador no terminal:** `?`, um por caractere barrado.
- **Escape no log:** `\u` + 4 dígitos hexadecimais minúsculos até U+FFFF; `\U` + 8 dígitos acima.
  A barra invertida não é escapada (N2).
- **Motivos e detalhes, exatamente:**
  - `parametro_invalido`, com o detalhe `{{n}} contém caractere proibido U+XXXX`
    (`f"U+{ord(c):04X}"`, o primeiro caractere barrado);
  - `corpo_acima_do_limite`, com o detalhe `f"{tamanho} de {LIMITE_DO_CORPO}"`, `falha=True`.
- **Limite do corpo:** `LIMITE_DO_CORPO = 1024`, em unidades UTF-16: um caractere acima de U+FFFF
  conta 2.
- **Saída única:** `cli.py` só escreve por `_escrever`.
- **Commits** terminam com `Claude-Session: https://claude.ai/code/session_012E9xy7cEEMzXm8zqA6f936`.
  **PR sem merge.**

## Review Focus

1. **Nome legítimo com espaço não separável, espaços duplos ou U+2028** (cadastro do Asaas): no
   terminal sai com um espaço comum, sem `?`; no WhatsApp, o envio acontece normalmente. Teste:
   Task 1, `test_para_terminal_junta_espacos_de_todo_tipo`; Task 4,
   `test_nome_com_espaco_nao_separavel_envia`.
2. **Valor só com caracteres barrados** (`"​"`): no terminal sai `?`, não `-`; no WhatsApp, o
   motivo é `contém caractere proibido U+200B`, não `vazio`. Testes: Task 1,
   `test_valor_so_com_barrados`; Task 4, `test_parametro_com_caractere_proibido`.
3. **Linha de log futura com o valor externo já formatado** (f-string, sem argumentos): a guarda da
   linha escapa assim mesmo. Teste: Task 1, `test_formato_de_log_saneia_mensagem_sem_argumentos`.
4. **Registro de log com argumentos em dicionário** (`log.info("%(id)s", {"id": x})`): saneado.
   Teste: Task 1, `test_formato_de_log_saneia_argumentos_em_dicionario`.
5. **Emoji perto do limite:** 1024 caracteres que somam 1025 unidades UTF-16 não enviam. Testes:
   Task 4, `test_portao_corpo` (caso `emoji_passa_do_limite`) e
   `test_corpo_acima_do_limite_nao_envia_nem_reserva`.

---

### Task 1: Módulo de saneamento (puro)

**Files:**
- Create: `src/vesper_cobranca/saneamento.py`, `tests/unit/test_saneamento.py`,
  `tests/textos_externos.py`
- Modify: `pyproject.toml` (`[tool.mutmut] only_mutate`)

**Interfaces:**
- Produces (`vesper_cobranca.saneamento`):
  - `CATEGORIAS_BARRADAS: frozenset[str]` e `MARCADOR = "?"`;
  - `barrado(caractere: str) -> bool`;
  - `escape(caractere: str) -> str`, por exemplo `"\x1b"` → `\u001b` e `"\U000e0067"` →
    `\U000e0067`;
  - `primeiro_barrado(texto: str) -> str | None`;
  - `marcar_para_terminal(linha: str) -> str`: guarda da linha; barrado vira `?`, sem juntar
    espaços;
  - `escapar_para_log(linha: str) -> str`: guarda da linha; barrado vira escape, sem juntar;
  - `para_terminal(valor: str) -> str`: camada do valor; marca e depois
    `" ".join(texto.split())`;
  - `para_log(valor: str) -> str`: camada do valor; escapa e depois junta;
  - `class FormatoDeLogSaneado(logging.Formatter)`. O `format(record)` copia o registro com
    `copy.copy`; na cópia, cada argumento `str` (em tupla ou em dicionário) passa por `para_log`;
    formata a cópia com o `format` da classe base e devolve `escapar_para_log(texto)`. O registro
    original não muda.
- Produces (`tests/textos_externos.py`):
  - `MALICIOSOS: dict[str, tuple[str, str, str]]`: id → (cru, terminal, log). O log é escrito
    à mão, como string crua, nunca calculado pela função. São 12 casos:

    | id | cru | terminal | log |
    |---|---|---|---|
    | `achado` | `"Guto\x1b[2J\x1b]0;x\x07 ‮LTDA"` | `"Guto?[2J?]0;x? ?LTDA"` | `r"Guto\u001b[2J\u001b]0;x\u0007 ‮LTDA"` |
    | `esc_csi` | `"Ana\x1b[31mVermelha"` | `"Ana?[31mVermelha"` | `r"Ana\u001b[31mVermelha"` |
    | `bel` | `"Ana\x07"` | `"Ana?"` | `r"Ana\u0007"` |
    | `csi_8_bits` | `"Ana\x9b2J"` | `"Ana?2J"` | `r"Ana\u009b2J"` |
    | `rlo` | `"Ana ‮LTDA"` | `"Ana ?LTDA"` | `r"Ana ‮LTDA"` |
    | `isolados` | `"Ana⁦a⁧b⁨c⁩"` | `"Ana?a?b?c?"` | `r"Ana⁦a⁧b⁨c⁩"` |
    | `largura_zero` | `"A​n‌a‍"` | `"A?n?a?"` | `r"A​n‌a‍"` |
    | `bom` | `"﻿Ana"` | `"?Ana"` | `r"﻿Ana"` |
    | `tag` | `"Ana\U000e0067"` | `"Ana?"` | `r"Ana\U000e0067"` |
    | `uso_privado` | `"Ana"` | `"Ana?"` | `r"Ana"` |
    | `nao_atribuido` | `"Ana\U0001fae9"` | `"Ana?"` | `r"Ana\U0001fae9"` |
    | `tab_quebra` | `"Ana\tMaria\nSouza"` | `"Ana?Maria?Souza"` | `r"Ana\u0009Maria\u000aSouza"` |
  - `IDS_FORA_DO_ASCII = ("‮", "​", "⁦", "﻿", "\U000e0067", "",
    "\U0001fae9")`: caracteres barrados que podem ir na URL da reconsulta. Controle ASCII na URL
    é o achado fora do escopo da spec;
  - `LEGITIMOS = ("João da Conceição", "Ana-Maria D'Ávila", "Zoë Ñúñez", "Café ☕",
    "Café ☕️", "Bia 🙂")`.

- [ ] **Step 1: testes** (`tests/unit/test_saneamento.py`).
  - `test_categorias_barradas`, parametrizado:
    - verdadeiro para `\x00`, `\x1b`, `\x7f`, `\x9b` (Cc); `­`, `​`, `‍`, `‮`,
      `⁦`, `﻿`, `\U000e0067` (Cf); `\ud800` (Cs); ``, `\U000f0000` (Co);
      `￿`, `\U0001fae9` (Cn);
    - falso para `a`, `Ç`, `ã`, `̃` (Mn), `️` (Mn), `🙂`, `☕`, `'`, `-`, `" "`,
      ` `, ` `, ` `.
  - `test_escape`: `\x1b` → `r"\u001b"`, `‮` → `r"‮"`, `￿` → `r"￿"`,
    `\ud800` → `r"\ud800"`, `\U000e0067` → `r"\U000e0067"`, `\U000f0000` → `r"\U000f0000"`.
  - `test_primeiro_barrado`: `"Ana"` → `None`; `"A​n\x1b"` → `"​"`.
  - `test_guardas_de_linha_nao_juntam_espacos`:
    - `marcar_para_terminal("Ana  Maria\x1b\n")` == `"Ana  Maria??"`;
    - `escapar_para_log("Ana  Maria\x1b\n")` == `r"Ana  Maria\u001b\u000a"`.
  - `test_para_terminal` e `test_para_log`, parametrizados sobre `MALICIOSOS`, comparam com as
    colunas terminal e log.
  - `test_para_terminal_junta_espacos_de_todo_tipo`:
    `para_terminal("  Ana   Maria Souza  ")` == `"Ana Maria Souza"`; o mesmo
    em `para_log`.
  - `test_valor_so_com_barrados`: `para_terminal("​")` == `"?"`;
    `para_log("​")` == `r"​"`.
  - `test_texto_legitimo_passa_igual`, parametrizado sobre `LEGITIMOS`: igual nas 4 funções.
  - `test_emoji_composto_e_marcado` (VÃO A1):
    - `para_terminal("👩‍💻")` == `"👩?💻"`;
    - a bandeira da Inglaterra (`"\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f"`)
      → `"🏴??????"`.
  - `test_emoji_do_unicode_16_conta_como_nao_atribuido` (VÃO):
    `unicodedata.unidata_version == "15.1.0"` e `para_terminal("\U0001fae9")` == `"?"`.
  - `test_formato_de_log_saneia_argumentos`: o registro com
    `msg="evento id=%s n=%d"`, `args=("Ana\x1b  x", 3)`, formatado com `"%(message)s"`,
    dá `r"evento id=Ana\u001b x n=3"`. O `record.args` original continua com o texto cru.
  - `test_formato_de_log_saneia_argumentos_em_dicionario`: com `msg="id=%(id)s"` e
    `args={"id": "Ana‮"}`, o resultado é `r"id=Ana‮"`.
  - `test_formato_de_log_saneia_mensagem_sem_argumentos`: `msg="evento id=Ana\x1b[2J"` sem
    argumentos dá `r"evento id=Ana\u001b[2J"`.
  - `test_formato_de_log_nunca_parte_a_linha`: um registro com `exc_info` (de um `ValueError`
    levantado e pego) formata para um texto sem `"\n"`, com `\u000a` no lugar.
- [ ] **Step 2:** `uv run pytest tests/unit/test_saneamento.py -q`. Expected: FAIL
  (`ModuleNotFoundError: vesper_cobranca.saneamento`).
- [ ] **Step 3: implementar `saneamento.py`.**
  - `barrado` usa `unicodedata.category(caractere) in CATEGORIAS_BARRADAS`.
  - `escape` monta `digitos = f"{ord(c):04x}"` e escolhe pelo `len(digitos) == 4` (`\u`) ou não
    (`\U` + `f"{ord(c):08x}"`). Assim os testes de U+FFFF e U+E0067 matam as mutações da
    fronteira, sem um mutante equivalente em U+10000.
  - Docstring do módulo: as categorias, os dois marcadores, as duas camadas e "o banco guarda o
    texto cru".
- [ ] **Step 4:** `uv run pytest tests/unit -q`. Expected: PASS.
- [ ] **Step 5:** acrescentar `"src/vesper_cobranca/saneamento.py"` ao `only_mutate`, com o
  comentário `# Segurança, PR A: saneamento do texto externo`.
- [ ] **Step 6:** commit `feat: módulo de saneamento do texto externo (puro)`.

### Task 2: Terminal — camada do valor e ponto único de escrita

**Files:**
- Modify: `src/vesper_cobranca/cli.py`
- Create: `tests/unit/test_cli_saida_unica.py`
- Test: `tests/integracao/test_cli.py`, `tests/integracao/test_cli_envio.py`,
  `tests/integracao/test_cli_autorizacao.py`

**Interfaces:**
- Consumes: `para_terminal` e `marcar_para_terminal` (Task 1); `MALICIOSOS`, `IDS_FORA_DO_ASCII`
  e `LEGITIMOS`.
- Produces:
  - `_texto(valor: str | None) -> str`: `para_terminal(valor or "") or "-"`;
  - `_escrever(destino: TextIO, linha: str) -> None`: escreve `marcar_para_terminal(linha) + "\n"`;
  - `_imprimir` e `_imprimir_envio` escrevem linha a linha.

- [ ] **Step 1: testes.**
  - `test_cli_saida_unica.py::test_cli_so_escreve_pelo_ponto_unico` lê o fonte de
    `vesper_cobranca.cli` pela AST. Toda chamada `print(...)` e todo atributo `.write(...)` fica
    dentro da função `_escrever`, e `_escrever` tem exatamente um `.write`. Mensagem de falha:
    `f"{nome} fora de _escrever na linha {no.lineno}"`.
  - `test_cli.py::test_nome_externo_sai_marcado`, parametrizado sobre `MALICIOSOS`:
    - **preparação:** o cliente `cus_1` com o nome cru e a cobrança `pay_1` de hoje; roda o `planejar`;
    - **asserções:**
      - `codigo == CODIGO_OK`;
      - `f"pay_1 | {terminal} | R$ 1.234,50 | {HOJE.isoformat()} | D0 | whatsapp | novo"` está nas
        linhas;
      - `_sem_barrados(saida)`, o auxiliar novo: nenhum caractere de `saida.splitlines()` é
        barrado.
  - `test_cli.py::test_id_externo_sai_marcado`, parametrizado sobre `MALICIOSOS`: uma cobrança
    `"pay_" + cru` de um cliente que não existe. A linha
    `f"pay_{terminal} | registro_rejeitado | cliente_ausente"` está na saída, sem barrados, e a
    saída é `CODIGO_FALHA`. Nenhuma requisição à cobrança.
  - `test_cli.py::test_texto_legitimo_sai_igual`, parametrizado sobre `LEGITIMOS`: a linha da
    lista do dia traz o nome igual.
  - `test_cli_envio.py::test_id_da_cobranca_sai_marcado_no_enviar` (M9), parametrizado sobre
    `IDS_FORA_DO_ASCII`:
    - **preparação:** `_preparar(url_banco, "pay_1" + c, autorizar=False)`; roda o `enviar`;
    - **asserções:**
      - a linha
        `f"{_lembrete_id(banco, 'pay_1' + c)} | pay_1? | D0 | nao_autorizado | -"` está na saída;
      - nenhum barrado;
      - a saída é `CODIGO_OK`, porque é um bloqueio legítimo.
  - `test_cli_autorizacao.py::test_id_com_caractere_barrado_e_erro_de_uso_sem_eco`,
    parametrizado sobre `MALICIOSOS`, para `autorizar-whatsapp` e `revogar-whatsapp` com o id
    `"cus_1" + cru`: o código é 2 e as linhas são exatamente
    `["Uso inválido: id do cliente fora do formato do Asaas (cus_...)", USO]`. O leitor não é
    chamado.
- [ ] **Step 2:** rodar os quatro arquivos. Expected:
  - FAIL no teste de AST (os `print` de hoje) e nos `[*]` com caractere cru;
  - `test_id_com_caractere_barrado_e_erro_de_uso_sem_eco` pode já passar, porque a regex do id já
    barra: fica como trava (ruling no ledger);
  - `test_texto_legitimo_sai_igual` passa (fixa o CA4).
- [ ] **Step 3: implementar.**
  - Criar `_escrever` e trocar todo `print(..., file=destino)` por ele, inclusive em
    `_uso_invalido` e nas recusas.
  - `_imprimir` e `_imprimir_envio` escrevem cada linha.
  - A prévia continua quebrada por `splitlines()`.
  - Os ids `item.cobranca_asaas_id`, `enviado.cobranca_asaas_id` e `nao.cobranca_asaas_id` passam
    por `_texto` (M9). `falha.motivo` também.
  - Atualizar a docstring do módulo: códigos de saída, saída única e marcador `?`.
- [ ] **Step 4:** `uv run pytest -q -p no:cacheprovider`. Expected: tudo verde, `0 skipped`.
- [ ] **Step 5:** commit `feat: saída do terminal marca o texto externo (duas camadas)`.

### Task 3: Log — formatador saneado no handler real

**Files:**
- Modify: `src/vesper_cobranca/cli.py` (`configurar_log`)
- Create: `tests/integracao/test_log_saneado.py`
- Modify: `tests/integracao/test_cli_autorizacao.py` (o stub de `configurar_log` passa a aceitar
  argumentos)

**Interfaces:**
- Consumes: `FormatoDeLogSaneado` (Task 1).
- Produces: `configurar_log(fluxo: TextIO | None = None) -> logging.Handler`. Ele cria um
  `StreamHandler(fluxo or sys.stderr)` com
  `FormatoDeLogSaneado("%(asctime)s %(levelname)s %(name)s %(message)s")`, adiciona ao logger
  raiz, põe o raiz em `INFO` e o `httpx` em `WARNING`, e devolve o handler. `executar` continua
  chamando `configurar_log()`.

- [ ] **Step 1: testes** (`test_log_saneado.py`).
  - **Fixture `log_real`:**
    - guarda o nível do raiz e o do `httpx`;
    - `fluxo = io.StringIO()`; `handler = configurar_log(fluxo)`;
    - devolve o `fluxo`;
    - no fim, remove o handler e restaura os níveis.
  - **Auxiliar `_linhas_fisicas(fluxo)`:** confere que toda linha casa com
    `^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} (INFO|WARNING|ERROR) ` e que nenhum caractere é
    barrado.
  - `test_configurar_log_usa_o_formato_saneado`:
    - o handler devolvido escreve no `fluxo` e tem formatador `FormatoDeLogSaneado`;
    - o raiz está em INFO e o `httpx` em WARNING.
  - `test_linhas_de_log_saem_escapadas`, parametrizado sobre `MALICIOSOS`:
    - **preparação:** o `planejar` com a cobrança `"pay_" + cru` de cliente inexistente;
    - **asserções:**
      - uma linha termina com `f"registro_rejeitado asaas_id=pay_{log} motivo=cliente_ausente"`;
      - `_linhas_fisicas` passa.
  - `test_id_fora_do_ascii_sai_escapado_no_log`, parametrizado sobre `IDS_FORA_DO_ASCII`:
    - **preparação:** o `enviar` de um lembrete de cliente não autorizado, com a cobrança
      `"pay_1" + c`;
    - **asserções:** a linha `envio_nao_realizado` traz
      `f"cobranca=pay_1{escape(c)} motivo=nao_autorizado detalhe=None"`, e `_linhas_fisicas`
      passa.
  - `test_texto_legitimo_sai_igual_no_log`, parametrizado sobre `LEGITIMOS`: uma cobrança
    `"pay_" + texto` de cliente inexistente; a linha traz `asaas_id=pay_{texto}` igual.
- [ ] **Step 2:** `uv run pytest tests/integracao/test_log_saneado.py -q`. Expected: FAIL
  (`configurar_log` não aceita `fluxo`).
- [ ] **Step 3: implementar `configurar_log` e ajustar o stub** para `lambda *_, **__: None`.
- [ ] **Step 4:** `uv run pytest -q -p no:cacheprovider`. Expected: tudo verde, `0 skipped`.
- [ ] **Step 5:** commit `feat: log escapa o texto externo (formatador saneado no handler)`.

### Task 4: WhatsApp — caractere proibido no parâmetro e corpo acima de 1024

**Files:**
- Modify: `src/vesper_cobranca/envio/modelos.py`, `src/vesper_cobranca/envio/portoes.py`,
  `src/vesper_cobranca/envio/orquestracao.py`, `docs/modelos-whatsapp.md`, `README.md`
- Test: `tests/unit/test_modelos_whatsapp.py`, `tests/unit/test_portoes.py`,
  `tests/integracao/test_envio.py`, `tests/integracao/test_cli_envio.py`

**Interfaces:**
- Consumes: `primeiro_barrado` (Task 1).
- Produces:
  - `modelos.LIMITE_DO_CORPO = 1024`;
  - `modelos.unidades_utf16(texto: str) -> int`: soma 2 por caractere acima de U+FFFF e 1 pelos
    outros, sem codificar, para não quebrar com surrogate;
  - `portoes.portao_corpo(modelo: ModeloWhatsApp, parametros: tuple[str, str, str, str]) ->
    Barrado | None`;
  - `_processar` chama `portao_corpo` logo depois de `portao_parametros`, antes de
    `dentro_da_janela` e de `_reservar`.

- [ ] **Step 1: testes.**
  - `test_modelos_whatsapp.py::test_parametro_com_caractere_proibido`, parametrizado em
    (valor, código) e nas posições 1 a 4:
    - os pares: `("Ana\x1b[2J", "U+001B")`, `("Ana\x07", "U+0007")`, `("Ana\x9b", "U+009B")`,
      `("‮Ana", "U+202E")`, `("Ana⁦", "U+2066")`, `("A​na", "U+200B")`,
      `("A‍na", "U+200D")`, `("﻿Ana", "U+FEFF")`, `("Ana\U000e0067", "U+E0067")`,
      `("Ana", "U+E000")`, `("Ana\U0001fae9", "U+1FAE9")`, `("Ana\ud800", "U+D800")`,
      `("Ana\x00", "U+0000")`, `("​", "U+200B")`;
    - a asserção: `str(erro.value) == f"{{{{{posicao}}}}} contém caractere proibido {codigo}"`.

    As mensagens de hoje (quebra de linha, tab, espaços, vazio) continuam iguais: os testes
    existentes não mudam.
  - `test_modelos_whatsapp.py::test_unidades_utf16`: `""` → 0, `"Ana"` → 3, `"ç"` → 1, `"🙂"` → 2,
    `"\U000e0067"` → 2, `"\ud800"` → 1.
  - `test_modelos_whatsapp.py::test_modelos_cabem_no_limite`:
    `unidades_utf16(m.texto) <= LIMITE_DO_CORPO` para os 3 modelos.
  - `test_portoes.py::test_portao_corpo`, parametrizado:
    - `no_limite` (o nome de `"A" * k` dá 1024 unidades) → `None`;
    - `acima` (1025) → `Barrado("corpo_acima_do_limite", "1025 de 1024", True)`;
    - `emoji_passa_do_limite`: a quantidade de caracteres do corpo é 1024, mas um `🙂` no nome leva
      a 1025 unidades → o mesmo `Barrado`.

    O `k` sai de `unidades_utf16(renderizar(modelo, ("", valor, data, link)))`.
  - `test_envio.py::test_nome_com_caractere_proibido_nao_envia_nem_reserva`, parametrizado sobre
    `achado` (`U+001B`), `rlo` (`U+202E`), `largura_zero` (`U+200B`) e `nao_atribuido`
    (`U+1FAE9`), na ordem:
    1. `enviador.mensagens == []`;
    2. `_motivos(relatorio) == [("pay_1", "parametro_invalido", f"{{{{1}}}} contém caractere proibido {codigo}")]`;
    3. `relatorio.houve_falha is True`;
    4. `_envios(banco) == []`.
  - `test_envio.py::test_corpo_acima_do_limite_nao_envia_nem_reserva`, parametrizado:
    - `acima`: nome de `"A"` com 1025 unidades;
    - `emoji_passa_do_limite`: 1024 caracteres com um `🙂`.

    As asserções seguem a mesma ordem, com
    `("pay_1", "corpo_acima_do_limite", "1025 de 1024")`.
  - `test_envio.py::test_corpo_no_limite_envia`: 1024 unidades → `len(enviador.mensagens) == 1`.
  - `test_envio.py::test_texto_legitimo_vai_igual_no_parametro`, parametrizado sobre
    `LEGITIMOS`: `enviador.mensagens[0].parametros[0] == nome`.
  - `test_envio.py::test_nome_com_espaco_nao_separavel_envia`: `"Ana Maria"` envia, com o
    parâmetro igual.
  - `test_cli_envio.py::test_texto_externo_proibido_ou_longo_sai_com_1`, parametrizado em:
    - `caractere`: a linha `… | parametro_invalido | {{1}} contém caractere proibido U+202E`;
    - `corpo`: a linha `… | corpo_acima_do_limite | 1025 de 1024`.

    Nos dois casos, o código é `CODIGO_FALHA`, nenhum caractere barrado aparece na saída, e o log
    (caplog) traz `motivo=parametro_invalido` ou `motivo=corpo_acima_do_limite`.
- [ ] **Step 2:** rodar os quatro arquivos. Expected: FAIL (ImportError de `LIMITE_DO_CORPO`,
  `unidades_utf16` e `portao_corpo`; depois as mensagens enviadas).
- [ ] **Step 3: implementar.**
  - **`validar_parametro`:** depois das checagens de hoje, `primeiro_barrado(valor)`; se houver,
    `ParametroInvalido(posicao, f"contém caractere proibido U+{ord(c):04X}")`.
  - **`portao_corpo`:** conta as unidades de `renderizar(modelo, parametros)`; acima do limite,
    devolve o `Barrado`.
  - **`_processar`:** `modelo = MODELO_POR_ETAPA[...]` sobe para antes da janela e chama o
    portão.
  - **Docstrings:** a do módulo `orquestracao` ganha o portão na ordem.
  - **`docs/modelos-whatsapp.md`:** as regras assumidas ganham "corpo montado (com os parâmetros)
    até 1024 unidades UTF-16" e "nenhum caractere de controle, formatação, surrogate, uso privado
    ou não atribuído em parâmetro".
  - **README:** uma seção nova, "Texto vindo de fora", e os motivos novos na lista dos portões,
    com saída 1.
- [ ] **Step 4:** `uv run pytest -q -p no:cacheprovider`. Expected: tudo verde, `0 skipped`.
- [ ] **Step 5:** commit
  `feat: parâmetro com caractere proibido e corpo acima de 1024 não enviam`.

### Task 5: P1 — os mutantes do texto externo

**Files:**
- Create: `provas/mutantes/texto-a-saida-sem-saneamento.patch`,
  `texto-b-parametro-sem-categorias.patch`, `texto-c-sem-limite-do-corpo.patch` e
  `texto-d-log-sem-saneamento.patch`
- Modify: `provas/rodar_provas.py` (`MUTANTES`) e todo patch antigo que deixar de aplicar
- Generated: `provas/saidas/*`

- [ ] **Step 1:** conferir com `git apply --check` quais patches antigos ainda aplicam. Regenerar
  os que não aplicarem com o mesmo bug, a partir do código novo.
- [ ] **Step 2: gerar os 4 patches** com a árvore limpa: editar, `git diff`, restaurar.
  - **(a)** `_texto` volta a `" ".join((valor or "-").split()) or "-"`, e `_escrever` escreve a
    linha sem `marcar_para_terminal`;
  - **(b)** `validar_parametro` sem a checagem de `primeiro_barrado`;
  - **(c)** `_processar` sem a chamada a `portao_corpo`;
  - **(d)** `FormatoDeLogSaneado.format` devolve `super().format(record)` sem cópia, sem
    `para_log` e sem `escapar_para_log`.
- [ ] **Step 3: entradas em `MUTANTES`**, com constantes novas `CLI = "tests/integracao/test_cli.py"`
  e `LOG = "tests/integracao/test_log_saneado.py"`:

  | mutante | vermelhos | sintomas | verdes com o mutante |
  |---|---|---|---|
  | `texto-a-saida-sem-saneamento` | `{CLI}::test_nome_externo_sai_marcado[achado]` | `"\\x1b[2J"` | `tests/unit/test_saneamento.py::test_para_terminal` |
  | `texto-b-parametro-sem-categorias` | `{ENVIO}::test_nome_com_caractere_proibido_nao_envia_nem_reserva[achado]` | `"Left contains one more item: MensagemWhatsApp("` | `{ENVIO}::test_nome_com_quebra_de_linha_nao_envia` |
  | `texto-c-sem-limite-do-corpo` | `{ENVIO}::test_corpo_acima_do_limite_nao_envia_nem_reserva[acima]` | o mesmo | `tests/unit/test_portoes.py::test_portao_corpo` |
  | `texto-d-log-sem-saneamento` | `{LOG}::test_linhas_de_log_saem_escapadas[achado]` | `"\\x1b[2J"` | `{CLI}::test_nome_externo_sai_marcado[achado]` |

  Se o texto real do sintoma diferir (por exemplo, pela forma como o pytest mostra o ESC), usar
  o texto real que mostra o bug e registrar um ruling.
- [ ] **Step 3b:** `uv run pytest tests/unit/test_rodar_provas.py -q`. Expected: PASS. Depois,
  commit dos patches e do `rodar_provas.py`: a P1 exige a árvore limpa fora de `provas/saidas`.
- [ ] **Step 4:** `uv run python provas/rodar_provas.py`. Expected: código 0 e 22 linhas
  `OK (vermelho com o mutante, verde sem ele)`.
- [ ] **Step 5:** commit `docs: saídas da P1 com os mutantes do texto externo (22/22)`.

### Task 6: P2 — mutmut com o módulo de saneamento

- [ ] **Step 1:** acrescentar ao `provas/mutmut/dentro_do_container.sh` a listagem dos mutantes
  de `saneamento` (`grep "x_.*saneamento\|saneamento\.x_"` sobre `mutmut results --all true`) e a
  linha "Arquivos mutados" com `saneamento.py`.
- [ ] **Step 2:** `powershell -File provas/mutmut/rodar.ps1`, com o container em
  `TZ=America/Sao_Paulo`. Expected:
  - nenhum "sem teste" nem timeout;
  - os únicos sobreviventes são os 2 equivalentes já justificados, ou um sobrevivente novo com
    justificativa escrita.

  Um sobrevivente sem justificativa pede teste novo, primeiro vermelho contra o mutante e depois
  verde.
- [ ] **Step 3:** seção "Segurança, PR A" em `provas/saidas/mutmut-justificativas.md`, com a
  contagem e os sobreviventes. Commit `test: P2 (mutmut) com o módulo de saneamento`.

### Task 7: Revisão final, verificação do zero e PR

- [ ] **Step 1: revisão final.** Um revisor novo, no modelo mais capaz, revisa o branch inteiro
  pelo superpowers:requesting-code-review. Ele recebe a spec, este plano, o Review Focus e as
  linhas `Ruling:` do ledger. Cada achado crítico ou importante é corrigido com teste
  VERMELHO→VERDE; os menores vão para o PR.
- [ ] **Step 2: verificação do zero.**
  1. `docker compose --env-file <vazio> down -v` e `up -d --wait`;
  2. `uv sync --frozen`;
  3. `uv run pytest` → tudo verde, `0 skipped`;
  4. `uv run python provas/rodar_provas.py` → código 0, 22/22;
  5. push e `gh run watch` verde, guardando o link.
- [ ] **Step 3: corpo do PR** no formato da spec (seções 1–7):
  - a tabela CA1–CA4;
  - a P1 com os vermelhos e os verdes;
  - a P2 por status, com as justificativas;
  - a contagem do CI e o teste deselecionado, por nome;
  - a P4 declarada;
  - os VÃOS da spec, o achado fora do escopo (id com controle ASCII) e os achados menores.

  Termina com o link da sessão.
- [ ] **Step 4:** `gh pr create --base main --head feat/seguranca-texto-externo --title "Segurança — PR A: texto vindo de fora nunca chega cru ao terminal, ao log ou ao WhatsApp" --body-file <arquivo>`.
  **Sem merge.**
