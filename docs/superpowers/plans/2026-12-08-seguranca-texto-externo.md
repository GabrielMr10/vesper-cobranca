# Vesper Cobrança — Segurança, PR A (texto externo saneado) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** nenhum texto vindo de fora (Asaas ou banco) chega cru ao terminal, ao log ou à mensagem
de WhatsApp. No terminal, cada caractere barrado vira `?`; no log, vira escape, com a barra
invertida dobrada; no WhatsApp, o parâmetro é recusado, e o corpo montado acima de 1024 não envia.
Uma guarda impede caractere invisível literal em qualquer arquivo versionado.

**Architecture:**
- **Guarda** (`tests/guarda/test_texto_versionado.py`): varre o `git ls-files`. Vem primeiro, para
  conferir tudo o que as tarefas seguintes gravarem.
- **Núcleo puro** (`src/vesper_cobranca/saneamento.py`, alvo do mutmut): a regra das categorias, a
  junção dos espaços, a marcação para o terminal, o escape para o log e o formatador de log.
- **Terminal** (`cli.py`): a camada do valor (`_texto`) e um ponto único de escrita
  (`_escrever`), que é a guarda da linha. Um teste de AST garante o ponto único.
- **Log** (`cli.py`): `configurar_log` monta o handler com `FormatoDeLogSaneado`. O formatador
  junta os espaços dos argumentos de uma cópia do registro e escapa a linha inteira uma vez só.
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
- **Nenhum caractere invisível literal** em código, teste ou documento: sempre o escape (`\u202e`,
  `\x1b`). As ferramentas Write e Edit transformam `\u` + 4 dígitos hexadecimais no caractere
  literal, então arquivo com esse escape vai por heredoc com delimitador entre aspas simples. A
  guarda roda antes de cada commit. Todo arquivo é gravado com LF.
- **Categorias barradas, exatamente:** `frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})`,
  por `unicodedata.category`. Zl e Zp (U+2028 e U+2029) entraram por decisão do dono em
  2026-12-09, depois da revisão final.
- **Marcador no terminal:** `?`, um por caractere barrado.
- **Escape no log:**
  - `\u` + 4 dígitos hexadecimais minúsculos até U+FFFF; `\U` + 8 dígitos acima;
  - toda barra invertida dobrada (`\\`);
  - aplicado uma vez só, na linha inteira.
- **Motivos e detalhes, exatamente:**
  - `parametro_invalido`, com o detalhe `{{n}} contém caractere proibido U+XXXX`
    (`f"U+{ord(c):04X}"`, o primeiro caractere barrado);
  - `corpo_acima_do_limite`, com o detalhe `f"{tamanho} de {LIMITE_DO_CORPO}"`, `falha=True`.
- **Limite do corpo:** `LIMITE_DO_CORPO = 1024`, em unidades UTF-16: um caractere acima de U+FFFF
  conta 2.
- **Saída única:** `cli.py` só escreve por `_escrever`.
- **Linhas nos testes:** toda conferência de caractere barrado quebra o texto com `split("\n")`,
  nunca com `splitlines()`, que esconderia `\x0b`, `\x0c`, `\x1c`–`\x1e` e `\x85`.
- **Commits** terminam com `Claude-Session: https://claude.ai/code/session_012E9xy7cEEMzXm8zqA6f936`.
  **PR sem merge.**

## Review Focus

1. **Nome legítimo com espaço não separável ou espaços duplos** (cadastro do Asaas): no
   terminal e no log sai com um espaço comum, sem marcador; no WhatsApp, o envio acontece
   normalmente. Testes: Task 2, `test_juntar_espacos`; Task 5,
   `test_nome_com_espaco_nao_separavel_envia`. O U+2028 saiu deste item: é barrado (`?` e
   `\u2028`), e no WhatsApp sempre foi recusado como quebra de linha (regra do PR #2).
2. **Valor só com caracteres barrados** (`"\u200b"`): no terminal sai `?`, não `-`; no WhatsApp, o
   motivo é `contém caractere proibido U+200B`, não `vazio`. Testes: Task 2,
   `test_valor_so_com_barrados`; Task 5, `test_parametro_com_caractere_proibido`.
3. **Linha de log futura com o valor externo já formatado** (f-string, sem argumentos): a guarda da
   linha escapa assim mesmo, e a barra invertida sai dobrada uma vez só. Teste: Task 2,
   `test_formato_de_log_saneia_mensagem_sem_argumentos`.
4. **Registro de log com argumentos em dicionário** (`log.info("%(id)s", {"id": x})`): saneado.
   Teste: Task 2, `test_formato_de_log_saneia_argumentos_em_dicionario`.
5. **Emoji perto do limite:** 1024 caracteres que somam 1025 unidades UTF-16 não enviam. Testes:
   Task 5, `test_portao_corpo` (caso `emoji_passa_do_limite`) e
   `test_corpo_acima_do_limite_nao_envia_nem_reserva`.

---

### Task 1: Guarda contra caractere invisível literal nos arquivos versionados

**Files:**
- Create: `tests/guarda/__init__.py` (vazio) e `tests/guarda/test_texto_versionado.py`

**Interfaces:**
- Produces (no próprio módulo de teste, sem importar o código do projeto):
  - `CATEGORIAS = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})` e
    `PERMITIDOS = frozenset("\t\n")`;
  - `RAIZ = Path(__file__).resolve().parents[2]`;
  - `versionados(raiz: Path) -> list[str]`: `git ls-files -z`, com `check=True`. Erro do git
    derruba o teste (falha fechada);
  - `achados(raiz: Path) -> list[str]`, para cada arquivo de `versionados(raiz)`, lido da árvore
    de trabalho em bytes:
    - nome com caractere barrado → `f"{nome_marcado}: nome com U+XXXX"`. O nome é mostrado com
      `?` no lugar do barrado;
    - bytes fora do UTF-8 (estrito, sem `utf-8-sig`) → `f"{caminho}: não é UTF-8 (byte {n})"`;
    - caractere barrado no conteúdo → `f"{caminho}:{linha}:{coluna}: U+{ord(c):04X}"`. Linha e
      coluna começam em 1, e as linhas vêm de `split("\n")`.

- [ ] **Step 1: testes.** Um auxiliar `_repositorio(tmp_path, nome, conteudo: bytes)` roda
  `git -c init.defaultBranch=main init -q`, grava o arquivo e roda `git add`. Nenhum commit; nada
  sai de `tmp_path`.
  - `test_guarda_aponta_arquivo_linha_e_codigo`:
    - com `"linha 1\nAna \u202eLTDA\n"` em `a.md`: `achados(tmp_path) == ["a.md:2:5: U+202E"]`;
    - regravado como `"linha 1\nAna LTDA\n"`: `achados(tmp_path) == []`.
  - `test_guarda_nao_tem_excecao`, parametrizado (conteúdo → achado):
    - `"x\r\n"` → `"a.md:1:2: U+000D"`;
    - `"\ufeffx\n"` → `"a.md:1:1: U+FEFF"`;
    - `"x\x00\n"` → `"a.md:1:2: U+0000"`;
    - `"x\x0by\n"` → `"a.md:1:2: U+000B"`;
    - `"x\ue000\n"` → `"a.md:1:2: U+E000"`;
    - `"x\U000e0067\n"` → `"a.md:1:2: U+E0067"`;
    - `"x\U0001fae9\n"` → `"a.md:1:2: U+1FAE9"`.
  - `test_guarda_aceita_tab_quebra_e_texto_legitimo`: `"\tJoão D'Ávila 🙂 Café ☕\ufe0f\n"` → `[]`.
  - `test_guarda_acusa_arquivo_fora_do_utf8`: `b"Jo\xe3o\n"` → `["a.md: não é UTF-8 (byte 2)"]`.
  - `test_guarda_acusa_nome_de_arquivo`: o arquivo `"a\u202e.md"` com `"x\n"` →
    `["a?.md: nome com U+202E"]`.
  - `test_repositorio_sem_caractere_invisivel_literal`: `len(versionados(RAIZ)) > 100`, para a
    guarda nunca passar no vazio, e `achados(RAIZ) == []`.
- [ ] **Step 2:** `uv run pytest tests/guarda -q -p no:cacheprovider`. Expected: FAIL
  (`NameError: name 'achados' is not defined`).
- [ ] **Step 3: implementar** `versionados` e `achados`.
- [ ] **Step 4:** `uv run pytest -q -p no:cacheprovider`. Expected: tudo verde, `0 skipped`.
- [ ] **Step 5:** commit `test: guarda contra caractere invisível literal nos arquivos versionados`.

### Task 2: Módulo de saneamento (puro)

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
  - `juntar_espacos(valor: str) -> str`: camada do valor. Junta cada sequência de espaços que
    **não** são barrados (`c.isspace() and not barrado(c)`) num espaço comum e tira as pontas. Os
    espaços barrados (tab, quebra de linha, CR, `\x0b`, `\x0c`, `\x1c`–`\x1f`, `\x85`) ficam,
    para a marcação mostrá-los;
  - `marcar_para_terminal(linha: str) -> str`: barrado vira `?`, sem juntar espaços;
  - `escapar_para_log(linha: str) -> str`: `\` vira `\\` e barrado vira `escape(c)`, sem juntar.
    Não é idempotente: aplicar uma vez só;
  - `para_terminal(valor: str) -> str`: `marcar_para_terminal(juntar_espacos(valor))`;
  - `class FormatoDeLogSaneado(logging.Formatter)`. O `format(record)` copia o registro com
    `copy.copy`. Na cópia, cada argumento `str` (em tupla ou em dicionário) passa por
    `juntar_espacos`. Formata a cópia com o `format` da classe base e devolve
    `escapar_para_log(texto)`. O registro original não muda.
- Produces (`tests/textos_externos.py`):
  - `MALICIOSOS: dict[str, tuple[str, str, str]]`: id → (cru, terminal, log). O log é o resultado
    de `"%s"` com o valor cru, escrito à mão como string crua, nunca calculado pela função. São 13
    casos:

    | id | cru | terminal | log |
    |---|---|---|---|
    | `achado` | `"Guto\x1b[2J\x1b]0;x\x07 \u202eLTDA"` | `"Guto?[2J?]0;x? ?LTDA"` | `r"Guto\u001b[2J\u001b]0;x\u0007 \u202eLTDA"` |
    | `esc_csi` | `"Ana\x1b[31mVermelha"` | `"Ana?[31mVermelha"` | `r"Ana\u001b[31mVermelha"` |
    | `bel` | `"Ana\x07"` | `"Ana?"` | `r"Ana\u0007"` |
    | `csi_8_bits` | `"Ana\x9b2J"` | `"Ana?2J"` | `r"Ana\u009b2J"` |
    | `rlo` | `"Ana \u202eLTDA"` | `"Ana ?LTDA"` | `r"Ana \u202eLTDA"` |
    | `isolados` | `"Ana\u2066a\u2067b\u2068c\u2069"` | `"Ana?a?b?c?"` | `r"Ana\u2066a\u2067b\u2068c\u2069"` |
    | `largura_zero` | `"A\u200bn\u200ca\u200d"` | `"A?n?a?"` | `r"A\u200bn\u200ca\u200d"` |
    | `bom` | `"\ufeffAna"` | `"?Ana"` | `r"\ufeffAna"` |
    | `tag` | `"Ana\U000e0067"` | `"Ana?"` | `r"Ana\U000e0067"` |
    | `uso_privado` | `"Ana\ue000"` | `"Ana?"` | `r"Ana\ue000"` |
    | `nao_atribuido` | `"Ana\U0001fae9"` | `"Ana?"` | `r"Ana\U0001fae9"` |
    | `tab_quebra` | `"Ana\tMaria\nSouza"` | `"Ana?Maria?Souza"` | `r"Ana\u0009Maria\u000aSouza"` |
    | `barra_invertida` | `"Ana\\u202eLTDA"` | `"Ana\\u202eLTDA"` | `r"Ana\\u202eLTDA"` |

    No `barra_invertida`, o cru e o terminal têm uma barra (o texto literal `\u202e`), e o log tem
    duas;
  - `IDS_FORA_DO_ASCII = ("\u202e", "\u200b", "\u2066", "\ufeff", "\U000e0067", "\ue000",
    "\U0001fae9")`: caracteres barrados que podem ir na URL da reconsulta. Controle ASCII na URL
    é assunto do PR dos ids;
  - `LEGITIMOS = ("João da Conceição", "Ana-Maria D'Ávila", "Zoë Ñúñez", "Café ☕",
    "Café ☕\ufe0f", "Bia 🙂")`;
  - `linhas_com_barrado(texto: str) -> list[str]`: as linhas de `texto.split("\n")` que têm algum
    caractere barrado, mostradas com `ascii()`. Os testes das Tasks 3 e 4 conferem `== []`.

- [ ] **Step 1: testes** (`tests/unit/test_saneamento.py`).
  - `test_categorias_barradas`:
    `CATEGORIAS_BARRADAS == frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})`.
    Depois, parametrizado:
    - `barrado` verdadeiro para `\x00`, `\x1b`, `\x7f`, `\x9b` (Cc); `\u00ad`, `\u200b`,
      `\u200d`, `\u202e`, `\u2066`, `\ufeff`, `\U000e0067` (Cf); `\ud800` (Cs); `\ue000`,
      `\U000f0000` (Co); `\uffff`, `\U0001fae9` (Cn); `\u2028` (Zl), `\u2029` (Zp);
    - falso para `a`, `Ç`, `ã`, `\u0303` (Mn), `\ufe0f` (Mn), `🙂`, `☕`, `'`, `-`, `\\`, `" "`,
      `\u00a0`, `\u3000`.
  - `test_escape`: `\x1b` → `r"\u001b"`, `\u202e` → `r"\u202e"`, `\uffff` → `r"\uffff"`,
    `\ud800` → `r"\ud800"`, `\U000e0067` → `r"\U000e0067"`, `\U000f0000` → `r"\U000f0000"`.
  - `test_primeiro_barrado`: `"Ana"` → `None`; `"A\u200bn\x1b"` → `"\u200b"`.
  - `test_juntar_espacos`:
    - `juntar_espacos("  Ana \u00a0 Maria\u3000Souza ")` == `"Ana Maria Souza"`;
    - `juntar_espacos("Ana\u2028Maria\u2029Souza")` == `"Ana\u2028Maria\u2029Souza"` (barrados:
      ficam, para a marcação);
    - `juntar_espacos("Ana \t Maria\n")` == `"Ana \t Maria\n"`;
    - `juntar_espacos("")` == `""`.
  - `test_guardas_de_linha_nao_juntam_espacos`:
    - `marcar_para_terminal("Ana  Maria\x1b\n")` == `"Ana  Maria??"`;
    - `escapar_para_log("Ana  Maria\x1b\n\\")` == `r"Ana  Maria\u001b\u000a\\"`.
  - `test_para_terminal`, parametrizado sobre `MALICIOSOS`: compara com a coluna terminal.
  - `test_formato_de_log`, parametrizado sobre `MALICIOSOS`: um registro com `msg="%s"` e
    `args=(cru,)`, formatado por `FormatoDeLogSaneado("%(message)s")`, dá a coluna log.
  - `test_valor_so_com_barrados`: `para_terminal("\u200b")` == `"?"`; o formato de log com
    `"\u200b"` dá `r"\u200b"`.
  - `test_texto_legitimo_passa_igual`, parametrizado sobre `LEGITIMOS`: igual em
    `juntar_espacos`, `marcar_para_terminal`, `escapar_para_log`, `para_terminal` e no formato de
    log.
  - `test_emoji_composto_e_marcado` (VÃO A1):
    - `para_terminal("👩\u200d💻")` == `"👩?💻"`;
    - a bandeira da Inglaterra
      (`"\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f"`) → `"🏴??????"`.
  - `test_emoji_do_unicode_16_conta_como_nao_atribuido` (VÃO):
    `unicodedata.unidata_version == "15.1.0"` e `para_terminal("\U0001fae9")` == `"?"`.
  - `test_formato_de_log_saneia_argumentos`: o registro com
    `msg="evento id=%s n=%d"`, `args=("Ana\x1b \u00a0x", 3)` dá `r"evento id=Ana\u001b x n=3"`.
    O `record.args` original continua com o texto cru.
  - `test_formato_de_log_saneia_argumentos_em_dicionario`: com `msg="id=%(id)s"` e
    `args={"id": "Ana\u202e"}`, o resultado é `r"id=Ana\u202e"`.
  - `test_formato_de_log_saneia_mensagem_sem_argumentos`: `msg="evento id=Ana\x1b[2J C:\\x"` sem
    argumentos dá `r"evento id=Ana\u001b[2J C:\\x"`.
  - `test_formato_de_log_distingue_escape_de_texto_literal` (N2):
    - o argumento `"Ana\u202e"` dá `r"Ana\u202e"`;
    - o argumento `"Ana\\u202e"` dá `r"Ana\\u202e"`;
    - os dois resultados são diferentes.
  - `test_formato_de_log_nunca_parte_a_linha`: um registro com `exc_info` (de um `ValueError`
    levantado e pego) formata para um texto sem `"\n"`, com `\u000a` no lugar.
- [ ] **Step 2:** `uv run pytest tests/unit/test_saneamento.py -q`. Expected: FAIL
  (`ModuleNotFoundError: vesper_cobranca.saneamento`).
- [ ] **Step 3: implementar `saneamento.py`.**
  - `barrado` usa `unicodedata.category(caractere) in CATEGORIAS_BARRADAS`.
  - `escape` monta `digitos = f"{ord(c):04x}"` e escolhe pelo `len(digitos) == 4` (`\u`) ou não
    (`\U` + `f"{ord(c):08x}"`). Assim os testes de U+FFFF e U+E0067 matam as mutações da
    fronteira, sem um mutante equivalente em U+10000.
  - Docstring do módulo: as categorias, os dois marcadores, as duas camadas, o escape uma vez só
    e "o banco guarda o texto cru".
- [ ] **Step 4:** `uv run pytest -q -p no:cacheprovider`. Expected: tudo verde, `0 skipped`,
  inclusive a guarda.
- [ ] **Step 5:** acrescentar `"src/vesper_cobranca/saneamento.py"` ao `only_mutate`, com o
  comentário `# Segurança, PR A: saneamento do texto externo`.
- [ ] **Step 6:** commit `feat: módulo de saneamento do texto externo (puro)`.

### Task 3: Terminal — camada do valor e ponto único de escrita

**Files:**
- Modify: `src/vesper_cobranca/cli.py`
- Create: `tests/unit/test_cli_saida_unica.py`
- Test: `tests/integracao/test_cli.py`, `tests/integracao/test_cli_envio.py`,
  `tests/integracao/test_cli_autorizacao.py`

**Interfaces:**
- Consumes: `para_terminal` e `marcar_para_terminal` (Task 2); `MALICIOSOS`, `IDS_FORA_DO_ASCII`,
  `LEGITIMOS` e `linhas_com_barrado`.
- Produces:
  - `_texto(valor: str | None) -> str`: `para_terminal(valor or "") or "-"`;
  - `_escrever(destino: TextIO, linha: str) -> None`: escreve `marcar_para_terminal(linha) + "\n"`;
  - `_imprimir` e `_imprimir_envio` escrevem linha a linha.

- [ ] **Step 1: testes.**
  - `test_cli_saida_unica.py::test_cli_so_escreve_pelo_ponto_unico` lê o fonte de
    `vesper_cobranca.cli` pela AST. Toda chamada `print(...)` e todo atributo `.write(...)` fica
    dentro da função `_escrever`, e `_escrever` tem exatamente um `.write`. Mensagem de falha:
    `f"{nome} fora de _escrever na linha {no.lineno}"`.
  - `test_cli.py::test_nome_externo_sai_marcado`, parametrizado sobre `MALICIOSOS` (ids dos
    casos como ids do pytest):
    - **preparação:** o cliente `cus_1` com o nome cru e a cobrança `pay_1` de hoje; roda o
      `planejar`;
    - **asserções:**
      - `codigo == CODIGO_OK`;
      - `f"pay_1 | {terminal} | R$ 1.234,50 | {HOJE.isoformat()} | D0 | whatsapp | novo"` está nas
        linhas;
      - `linhas_com_barrado(saida) == []`.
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
        `f"{lembrete_id} | pay_1? | D0 | nao_autorizado | -"` está na saída;
      - nenhum barrado;
      - a saída é `CODIGO_OK`, porque é um bloqueio legítimo.
  - `test_cli_autorizacao.py::test_id_com_caractere_barrado_e_erro_de_uso_sem_eco`,
    parametrizado sobre `MALICIOSOS`, para `autorizar-whatsapp` e `revogar-whatsapp` com o id
    `"cus_1" + cru`: o código é 2 e as linhas são exatamente
    `["Uso inválido: id do cliente fora do formato do Asaas (cus_...)", USO]`. O leitor não é
    chamado.
- [ ] **Step 2:** rodar os quatro arquivos. Expected:
  - FAIL no teste de AST (os `print` de hoje) e nos casos com caractere cru;
  - `test_id_com_caractere_barrado_e_erro_de_uso_sem_eco` pode já passar, porque a regex do id já
    barra: fica como trava (ruling no ledger);
  - `test_texto_legitimo_sai_igual` passa (fixa o CA4).
- [ ] **Step 3: implementar.**
  - Criar `_escrever` e trocar todo `print(..., file=destino)` por ele, inclusive em
    `_uso_invalido` e nas recusas.
  - `_imprimir` e `_imprimir_envio` escrevem cada linha.
  - A prévia continua quebrada por `splitlines()`: é texto do modelo, e cada pedaço passa pela
    guarda da linha.
  - Os ids `item.cobranca_asaas_id`, `enviado.cobranca_asaas_id` e `nao.cobranca_asaas_id` passam
    por `_texto` (M9). `falha.motivo` também.
  - Atualizar a docstring do módulo: códigos de saída, saída única e marcador `?`.
- [ ] **Step 4:** `uv run pytest -q -p no:cacheprovider`. Expected: tudo verde, `0 skipped`.
- [ ] **Step 5:** commit `feat: saída do terminal marca o texto externo (duas camadas)`.

### Task 4: Log — formatador saneado no handler real

**Files:**
- Modify: `src/vesper_cobranca/cli.py` (`configurar_log`) e
  `tests/integracao/test_cli_autorizacao.py` (o stub de `configurar_log` passa a aceitar
  argumentos)
- Create: `tests/integracao/test_log_saneado.py`

**Interfaces:**
- Consumes: `FormatoDeLogSaneado` e `escape` (Task 2).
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
  - **Auxiliar `_linhas_fisicas(fluxo) -> list[str]`:**
    - quebra `fluxo.getvalue()` com `split("\n")`, sem a última vazia;
    - confere que toda linha casa com
      `^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} (INFO|WARNING|ERROR) ` e que
      `linhas_com_barrado` é `[]`;
    - devolve as linhas.
  - **Auxiliar `_mensagem(linha) -> str`:** `linha.split(" ", 4)[4]` (data, hora, nível, logger,
    mensagem).
  - `test_configurar_log_usa_o_formato_saneado`:
    - o handler devolvido escreve no `fluxo` e tem formatador `FormatoDeLogSaneado`;
    - o raiz está em INFO e o `httpx` em WARNING.
  - `test_linhas_de_log_saem_escapadas`, parametrizado sobre `MALICIOSOS`:
    - **preparação:** o `planejar` com a cobrança `"pay_" + cru` de cliente inexistente;
    - **asserções:**
      - a única linha com `registro_rejeitado` tem `_mensagem(linha) ==
        f"registro_rejeitado asaas_id=pay_{log} motivo=cliente_ausente"`;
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

### Task 5: WhatsApp — caractere proibido no parâmetro e corpo acima de 1024

**Files:**
- Modify: `src/vesper_cobranca/envio/modelos.py`, `src/vesper_cobranca/envio/portoes.py`,
  `src/vesper_cobranca/envio/orquestracao.py`, `docs/modelos-whatsapp.md`, `README.md`
- Test: `tests/unit/test_modelos_whatsapp.py`, `tests/unit/test_portoes.py`,
  `tests/integracao/test_envio.py`, `tests/integracao/test_cli_envio.py`

**Interfaces:**
- Consumes: `primeiro_barrado` (Task 2).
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
      `("\u202eAna", "U+202E")`, `("Ana\u2066", "U+2066")`, `("A\u200bna", "U+200B")`,
      `("A\u200dna", "U+200D")`, `("\ufeffAna", "U+FEFF")`, `("Ana\U000e0067", "U+E0067")`,
      `("Ana\ue000", "U+E000")`, `("Ana\U0001fae9", "U+1FAE9")`, `("Ana\ud800", "U+D800")`,
      `("Ana\x00", "U+0000")`, `("\u200b", "U+200B")`;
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
  - `test_envio.py::test_nome_com_espaco_nao_separavel_envia`: `"Ana\u00a0Maria"` envia, com o
    parâmetro igual.
  - `test_cli_envio.py::test_texto_externo_proibido_ou_longo_sai_com_1`, parametrizado em:
    - `caractere`: a linha `… | parametro_invalido | {{1}} contém caractere proibido U+202E`;
    - `corpo`: a linha `… | corpo_acima_do_limite | 1025 de 1024`.

    Nos dois casos, o código é `CODIGO_FALHA`, `linhas_com_barrado(saida) == []`, e o log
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
  - **README:** uma seção nova, "Texto vindo de fora" (os marcadores, a barra dobrada no log e a
    guarda), e os motivos novos na lista dos portões, com saída 1.
- [ ] **Step 4:** `uv run pytest -q -p no:cacheprovider`. Expected: tudo verde, `0 skipped`.
- [ ] **Step 5:** commit
  `feat: parâmetro com caractere proibido e corpo acima de 1024 não enviam`.

### Task 6: P1 — os mutantes do texto externo e da guarda

**Files:**
- Create: `provas/mutantes/texto-a-saida-sem-saneamento.patch`,
  `texto-b-parametro-sem-categorias.patch`, `texto-c-sem-limite-do-corpo.patch`,
  `texto-d-log-sem-saneamento.patch` e `texto-e-guarda-desligada.patch`
- Modify: `provas/rodar_provas.py` (`MUTANTES` e a gravação das saídas),
  `tests/unit/test_rodar_provas.py`, e todo patch antigo que deixar de aplicar
- Generated: `provas/saidas/*`

**Interfaces:**
- Consumes: `barrado` e `escape` (Task 2).
- Produces: `rodar_provas._para_arquivo(texto: str) -> str`: cada caractere barrado, exceto tab e
  quebra de linha, vira `escape(c)`; a barra invertida não muda. Toda saída gravada em
  `provas/saidas` (vermelho, verde e resumo) passa por ela.

- [ ] **Step 1:** teste `test_rodar_provas.py::test_saida_gravada_escapa_caractere_barrado`:
  `_para_arquivo("a\x1b\tb\n\u202e\\")` == `"a" + "\\u001b" + "\tb\n" + "\\u202e" + "\\"`.
  Vermelho (a função não existe), implementar, verde.
- [ ] **Step 2:** conferir com `git apply --check` quais patches antigos ainda aplicam. Regenerar
  os que não aplicarem com o mesmo bug, a partir do código novo.
- [ ] **Step 3: gerar os 5 patches** com a árvore limpa: editar, `git diff`, restaurar.
  - **(a)** `_texto` volta a `" ".join((valor or "-").split()) or "-"`, e `_escrever` escreve a
    linha sem `marcar_para_terminal`;
  - **(b)** `validar_parametro` sem a checagem de `primeiro_barrado`;
  - **(c)** `_processar` sem a chamada a `portao_corpo`;
  - **(d)** `FormatoDeLogSaneado.format` devolve `super().format(record)`, sem cópia, sem junção e
    sem escape;
  - **(e)** a guarda nunca acha caractere barrado no conteúdo nem no nome (o predicado devolve
    `False`).
- [ ] **Step 4: entradas em `MUTANTES`**, com constantes novas `CLI = "tests/integracao/test_cli.py"`,
  `LOG = "tests/integracao/test_log_saneado.py"` e `GUARDA = "tests/guarda/test_texto_versionado.py"`:

  | mutante | vermelhos | sintomas | verdes com o mutante |
  |---|---|---|---|
  | `texto-a-saida-sem-saneamento` | `{CLI}::test_nome_externo_sai_marcado[achado]` | `"\\x1b[2J"` | `tests/unit/test_saneamento.py::test_para_terminal` |
  | `texto-b-parametro-sem-categorias` | `{ENVIO}::test_nome_com_caractere_proibido_nao_envia_nem_reserva[achado]` | `"Left contains one more item: MensagemWhatsApp("` | `{ENVIO}::test_nome_com_quebra_de_linha_nao_envia` |
  | `texto-c-sem-limite-do-corpo` | `{ENVIO}::test_corpo_acima_do_limite_nao_envia_nem_reserva[acima]` | o mesmo | `tests/unit/test_portoes.py::test_portao_corpo` |
  | `texto-d-log-sem-saneamento` | `{LOG}::test_linhas_de_log_saem_escapadas[achado]` | `"\\x1b[2J"` | `{CLI}::test_nome_externo_sai_marcado[achado]` |
  | `texto-e-guarda-desligada` | `{GUARDA}::test_guarda_aponta_arquivo_linha_e_codigo` | `"Right contains one more item: 'a.md:2:5: U+202E'"` | `{GUARDA}::test_repositorio_sem_caractere_invisivel_literal` |

  Se o texto real do sintoma diferir (por exemplo, pela forma como o pytest mostra o ESC), usar
  o texto real que mostra o bug e registrar um ruling.
- [ ] **Step 5:** `uv run pytest tests/unit/test_rodar_provas.py tests/guarda -q`. Expected:
  PASS. Depois, commit dos patches e do `rodar_provas.py`: a P1 exige a árvore limpa fora de
  `provas/saidas`.
- [ ] **Step 6:** `uv run python provas/rodar_provas.py`. Expected: código 0 e 23 linhas
  `OK (vermelho com o mutante, verde sem ele)`. Depois, a guarda continua verde com as saídas
  novas.
- [ ] **Step 7:** commit `docs: saídas da P1 com os mutantes do texto externo (23/23)`.

### Task 7: P2 — mutmut com o módulo de saneamento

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
  contagem e os sobreviventes. A guarda continua verde. Commit
  `test: P2 (mutmut) com o módulo de saneamento`.

### Task 8: Revisão final, verificação do zero e PR

- [ ] **Step 1: revisão final.** Um revisor novo, no modelo mais capaz, revisa o branch inteiro
  pelo superpowers:requesting-code-review. Ele recebe a spec, este plano, o Review Focus e as
  linhas `Ruling:` do ledger. Cada achado crítico ou importante é corrigido com teste
  VERMELHO→VERDE; os menores vão para o PR.
- [ ] **Step 2: verificação do zero.**
  1. `docker compose --env-file <vazio> down -v` e `up -d --wait`;
  2. `uv sync --frozen`;
  3. `uv run pytest` → tudo verde, `0 skipped`, com a guarda;
  4. `uv run python provas/rodar_provas.py` → código 0, 23/23;
  5. push e `gh run watch` verde, guardando o link.
- [ ] **Step 3: corpo do PR** no formato da spec (seções 1–7):
  - a tabela CA1–CA5;
  - a P1 com os vermelhos e os verdes;
  - a P2 por status, com as justificativas;
  - a contagem do CI e o teste deselecionado, por nome;
  - a P4 declarada;
  - os VÃOS da spec e os achados menores.

  O corpo é gravado por heredoc e passa pela mesma varredura antes do `gh pr create`. Termina com
  o link da sessão.
- [ ] **Step 4:** `gh pr create --base main --head feat/seguranca-texto-externo --title "Segurança — PR A: texto vindo de fora nunca chega cru ao terminal, ao log ou ao WhatsApp" --body-file <arquivo>`.
  **Sem merge.**
