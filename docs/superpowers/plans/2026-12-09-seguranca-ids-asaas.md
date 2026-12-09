# Vesper Cobrança — Segurança, PR dos ids do Asaas Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** o id do Asaas só entra no sistema e na URL da reconsulta se estiver no formato. Fora
dele, o registro é rejeitado na sincronização, a reconsulta não faz requisição e o valor não é
repetido em saída, log, exceção nem `Rejeitado`. Mesmo validado, o id vai para a URL codificado
como segmento de caminho.

**Architecture:**
- **Formato** (`src/vesper_cobranca/asaas/ids.py`, novo, puro, alvo do mutmut): a única definição
  dos dois padrões, usada pela sincronização e pela reconsulta.
- **Sincronização** (`asaas/modelos.py` e `_listar` em `asaas/api.py`): `id` e `customer` fora do
  formato rejeitam o registro; o `Rejeitado` só leva id que está no formato.
- **Reconsulta** (`ApiAsaas.obter_cobranca`): valida antes de montar a URL, num lugar só, e
  levanta `IdForaDoFormato` sem o valor.
- **Segunda camada** (`segmento_de_caminho` em `asaas/api.py`): `quote(valor, safe="")`, e recusa
  vazio, `.` e `..`.
- **Sem eco** (`checagem.py`, `planejamento.py`, `envio/orquestracao.py`): o `-` no lugar do id
  só quando a reconsulta o recusa.
- **Testes do PR #4** que usavam o id do Asaas como veículo: o veículo passa a ser o id gravado
  direto no banco, antes de a validação existir.

**Tech Stack:** Python 3.13, uv, httpx 0.29, SQLAlchemy 2, psycopg 3, pytest; mutmut 3.10 em
container; Postgres 17 (Docker local, service no CI); GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-09-seguranca-ids-asaas.md`

## Global Constraints

- Tudo dos incrementos anteriores continua valendo:
  - nenhum `float`, nenhum relógio solto, `empresa_id` em toda consulta e escrita, falha fechada;
  - log e saída sem telefone, e-mail ou segredo;
  - proibido afrouxar CHECK, FK ou teste para algo passar.
- **Docker:** todo `docker compose` com `--env-file` apontando para um arquivo vazio. Nunca rodar
  comando que imprima variáveis de ambiente ou configuração resolvida. Não abrir o `.env`.
- **Nenhuma chamada ao sandbox.** Os ids medidos são os de `provas/saidas/sandbox.txt`.
- **Envio FALSO:** nada chama a Meta; nenhum token.
- **Nenhum caractere invisível literal** em código, teste ou documento: sempre o escape
  (`\u202e`, `\x1b`). As ferramentas Write e Edit transformam `\u` + 4 dígitos hexadecimais no
  caractere literal, então arquivo com esse escape vai por heredoc com delimitador entre aspas
  simples. A guarda (`tests/guarda`) roda antes de cada commit. Todo arquivo é gravado com LF.
- **Formato, exatamente:** `pay_[A-Za-z0-9_]{1,64}` e `cus_[A-Za-z0-9_]{1,64}`, compilados sem
  flag e usados só com `fullmatch`. Nunca `$`, `\w`, `\d` nem `IGNORECASE`.
- **Textos, exatamente:**
  - registro rejeitado: `id fora do formato` e `customer fora do formato`;
  - exceção e motivo da checagem: `id_fora_do_formato`;
  - detalhe no `planejar`: `cobranca_interna=<n>`.
- **O valor fora do formato nunca entra** em mensagem, exceção, log, `Rejeitado`, `Decisao` ou
  saída. As exceções novas não recebem o valor.
- **Marcador dos testes:** `MARCADOR = "Mq7Zx9Kd"`.
- **Zero requisições** se confere num registro de tudo o que chegou ao transporte
  (`fake.recebidas`, ou um `MockTransport` que anota e responde 404), nunca em
  `fake.requisicoes`, que só guarda rota conhecida. O caminho se confere em
  `request.url.raw_path`, nunca em `.path`.
- **Ids de caso em ASCII simples** em todo `parametrize` (lição do PR #4: o mutmut marcou como
  suspeitos os testes cujo id vinha de `ascii()`).
- **Teste-alvo de mutante falha por asserção.** A exceção esperada é capturada
  (`pytest.raises(FalhaAsaas)`), e o que distingue o bug é conferido com `assert` depois.
- **P1 e P2 nunca ao mesmo tempo:** a P1 aplica patches na árvore, e a imagem do mutmut copia a
  árvore.
- **Commits** terminam com `Claude-Session: https://claude.ai/code/session_012E9xy7cEEMzXm8zqA6f936`.
  **PR sem merge.**

## Review Focus

1. **Linha antiga no banco e o `planejar` seguinte.** Uma cobrança já gravada com id fora do
   formato tem um lembrete planejado para hoje. No `planejar` seguinte, esse lembrete é cancelado
   (a cobrança não entra no plano) e a lista do dia não traz o id. É leitura do código; se o
   teste mostrar outra coisa, vira decisão registrada. Teste: Task 6,
   `test_planejar_seguinte_cancela_o_lembrete_da_linha_antiga`.
2. **Resposta da reconsulta com `id` ou `customer` fora do formato:** `resposta_invalida`, nenhum
   lembrete, sem eco. Teste: Task 4,
   `test_resposta_com_id_ou_customer_fora_do_formato_e_resposta_invalida`.
3. **Um id ruim entre bons no `enviar`:** os outros lembretes são enviados. Teste: Task 6,
   `test_um_id_fora_do_formato_nao_para_os_outros`.
4. **Página só de ids ruins com `hasMore=true`:** a paginação segue, os ruins viram rejeitados e
   o registro bom da página seguinte entra. Teste: Task 3,
   `test_pagina_so_de_ids_ruins_nao_interrompe_a_paginacao`.
5. **Cliente com id ruim e a cobrança dele:** o cliente é rejeitado sem id, e a cobrança cai por
   `customer fora do formato`, com o id dela e sem o do cliente. Teste: Task 3,
   `test_cliente_com_id_ruim_e_a_cobranca_dele`.

---

### Task 1: Formato dos ids (módulo puro) e os ids de teste

**Files:**
- Create: `src/vesper_cobranca/asaas/ids.py`, `tests/ids_externos.py`,
  `tests/unit/test_ids_asaas.py`
- Modify: `pyproject.toml` (`[tool.mutmut] only_mutate`: acrescenta
  `src/vesper_cobranca/asaas/ids.py`)

**Interfaces:**
- Produces (`vesper_cobranca.asaas.ids`):
  - `id_de_cobranca_valido(valor: object) -> bool`;
  - `id_de_cliente_valido(valor: object) -> bool`;
  - os dois padrões como constantes do módulo. Um valor que não é `str` devolve `False`.
- Produces (`tests/ids_externos.py`, sem importar o código do projeto):

```python
MARCADOR = "Mq7Zx9Kd"

COBRANCAS_ACEITAS = (
    "pay_0_rieelhiy4gi079", "pay_0_rfsv75taqwa77m", "pay_0_so5na829q2lgg8",  # medidos no sandbox
    "pay_a1B2c3D4e5F6g7H8", "pay_1_a1B2c3D4e5F6g7", "pay_080225913252", "pay_pBtDdshgBD2Rt",  # documentação
    "pay_1", "pay_0000", "pay_modelo",  # testes atuais
    "pay__", "pay_a", "pay_" + "a" * 64,  # limites
)
CLIENTES_ACEITOS = (
    "cus_000010298402",  # medido no sandbox
    "cus_000005401844", "cus_G7Dvo4iphUNk", "cus_000000004085",  # documentação
    "cus_1", "cus_modelo",  # testes atuais
    "cus_9", "cus_" + "9" * 64,  # limites
)


def fora_do_formato(prefixo: str) -> dict[str, str]:
    """Os ids ruins de um tipo (`pay_` ou `cus_`), todos com o marcador."""
    outro = "cus_" if prefixo == "pay_" else "pay_"
    base = prefixo + MARCADOR
    return {
        "esc": base + "\x1b[2J",
        "barra": base + "/x",
        "interrogacao": base + "?x=1",
        "cerquilha": base + "#x",
        "sobe_um_nivel": "../customers/" + MARCADOR,
        "dois_pontos_no_fim": base + "..",
        "percentual_2f": base + "%2Fx",
        "percentual_00": base + "%00",
        "espaco": base + " x",
        "barra_invertida": base + "\\x",
        "nulo": base + "\x00",
        "cr": base + "\r",
        "quebra_no_fim": base + "\n",
        "longo_65": base + "a" * 57,
        "prefixo_trocado": outro + MARCADOR,
        "maiusculo": prefixo.upper() + MARCADOR,
        "digito_unicode": base + "\u0661",
        "largura_total": base + "\uff41",
        "kelvin": base + "\u212a",
        "s_longo": base + "\u017f",
        "hifen": base + "-x",
        "ponto": base + ".x",
    }


SEM_MARCADOR = ("", ".", "..")  # e o prefixo sozinho, que cada teste acrescenta
NAO_TEXTO = (None, 0, 12, True, ["pay_1"], {"id": "pay_1"})
NAO_VAI_AO_BANCO = frozenset({"nulo"})  # o Postgres recusa NUL em text
```

- [ ] **Step 1: testes** (`tests/unit/test_ids_asaas.py`), todos com `is True` ou `is False`:
  - `test_ids_conhecidos_sao_aceitos`: cada id de `COBRANCAS_ACEITAS` em
    `id_de_cobranca_valido` e cada um de `CLIENTES_ACEITOS` em `id_de_cliente_valido` dão `True`;
  - `test_um_tipo_nao_vale_pelo_outro`: `id_de_cobranca_valido("cus_1")` e
    `id_de_cliente_valido("pay_1")` dão `False`;
  - `test_fora_do_formato_e_recusado`, parametrizado pelos 22 casos, nos dois tipos:
    `id_de_cobranca_valido(fora_do_formato("pay_")[caso])` e
    `id_de_cliente_valido(fora_do_formato("cus_")[caso])` dão `False`;
  - `test_sem_marcador_e_recusado`: `""`, `"."`, `".."`, `"pay_"` e `"cus_"` dão `False` nos dois;
  - `test_nao_texto_e_recusado`: cada valor de `NAO_TEXTO` dá `False` nos dois, sem exceção;
  - `test_limite`, parametrizado (id do caso → sufixo → esperado), nos dois prefixos:
    `zero` → `""` → `False`; `um` → `"a"` → `True`; `sessenta_e_quatro` → `"a" * 64` → `True`;
    `sessenta_e_cinco` → `"a" * 65` → `False`;
  - `test_cuidados_da_regex`, parametrizado (id do caso → valor), todos `False` em
    `id_de_cobranca_valido`:
    - `cifrao` → `"pay_1\n"`;
    - `w_acento` → `"pay_\u00e9"`; `w_largura_total` → `"pay_\uff41"`; `d_unicode` →
      `"pay_\u0661"`;
    - `ignorecase_kelvin` → `"pay_\u212a"`; `ignorecase_s_longo` → `"pay_\u017f"`;
    - `prefixo_maiusculo` → `"PAY_1"`; `prefixo_misto` → `"Pay_1"`.
- [ ] **Step 2:** `uv run pytest tests/unit/test_ids_asaas.py -q -p no:cacheprovider`. Expected:
  FAIL (`ModuleNotFoundError: No module named 'vesper_cobranca.asaas.ids'`).
- [ ] **Step 3: implementar** `ids.py` e acrescentar o arquivo ao `only_mutate`.
- [ ] **Step 4:** `uv run pytest -q -p no:cacheprovider`. Expected: tudo verde, `0 skipped`.
- [ ] **Step 5:** commit `feat: formato dos ids do Asaas (pay_ e cus_) num módulo puro`.

### Task 2: Veículo novo dos 48 casos do PR #4 (id gravado direto no banco)

Estes testes continuam provando o saneamento do PR #4, que já existe. Por isso nascem verdes; o
vermelho deles é mostrado com os mutantes do próprio PR #4 (Step 3). A tabela dos 48 casos está
na spec.

**Files:**
- Create: `tests/integracao/id_no_banco.py`
- Modify: `tests/fakes/asaas_fake.py`, `tests/integracao/test_cli_envio.py`,
  `tests/integracao/test_log_saneado.py`

**Interfaces:**
- Produces (`tests/integracao/id_no_banco.py`):
  - `lembrete_de_whatsapp(banco: Engine, asaas_id: str) -> int`: o id do lembrete de WhatsApp da
    cobrança;
  - `trocar_id_da_cobranca(banco: Engine, de: str, para: str) -> None`:
    `UPDATE cobrancas SET asaas_id = :para WHERE asaas_id = :de`, com `rowcount == 1` conferido.
- Produces (`FakeAsaas`): `recebidas: list[httpx.Request]`, preenchida no começo de
  `_responder`, antes do roteamento, sob a trava. `requisicoes` não muda.

O preparo comum, em cada teste: planejar com `pay_1` (cliente sem autorização), guardar
`lembrete = lembrete_de_whatsapp(banco, "pay_1")`, guardar `antes = len(fake.recebidas)`, trocar
o id no banco e rodar o `enviar`. Em todos: o código é `CODIGO_OK`, e
`[r for r in fake.recebidas[antes:] if b"/payments/" in r.url.raw_path] == []`.

- [ ] **Step 1: testes.**
  - `test_cli_envio.py::test_id_da_cobranca_sai_marcado_no_enviar` (E, os 7 de
    `IDS_FORA_DO_ASCII`): id novo `"pay_1" + caractere`; a mesma asserção de hoje,
    `f"{lembrete} | pay_1? | D0 | nao_autorizado | -" in saida.split("\n")`.
  - `test_cli_envio.py::test_id_do_banco_sai_marcado_no_enviar` (A2, novo, os 14 de
    `MALICIOSOS`): id novo `"pay_" + cru`;
    `f"{lembrete} | pay_{terminal} | D0 | nao_autorizado | -" in saida.split("\n")` e
    `linhas_com_barrado(saida) == []`.
  - `test_log_saneado.py::test_linhas_de_log_saem_escapadas` (B1, os 14): id novo `"pay_" + cru`;
    `[linha] = _com_evento(fluxo, "envio_nao_realizado")`;
    `_mensagem(linha) == f"envio_nao_realizado lembrete={lembrete} cobranca=pay_{log} motivo=nao_autorizado detalhe=None"`;
    `_linhas_fisicas(fluxo)`.
  - O corpo antigo desse teste (o caminho do Asaas) continua, com o nome
    `test_registro_rejeitado_sai_escapado_no_log` e a mesma asserção, até a Task 3.
  - `test_log_saneado.py::test_id_fora_do_ascii_sai_escapado_no_log` (C, os 7): id novo
    `"pay_1" + caractere`; a mesma asserção de hoje (`endswith`).
  - `test_log_saneado.py::test_texto_legitimo_sai_igual_no_log` (D, os 6): id novo
    `"pay_" + texto`;
    `_mensagem(linha) == f"envio_nao_realizado lembrete={lembrete} cobranca=pay_{texto} motivo=nao_autorizado detalhe=None"`.
  - `test_cli.py::test_id_externo_sai_marcado` (A, caminho do Asaas) não muda nesta tarefa.
- [ ] **Step 2:**
  `uv run pytest tests/integracao/test_cli_envio.py tests/integracao/test_log_saneado.py -q -p no:cacheprovider`.
  Expected: PASS, com 14 + 7 casos novos ou refeitos no primeiro arquivo e 14 + 14 + 7 + 6 no
  segundo.
- [ ] **Step 3: o vermelho, com os mutantes do PR #4.** Depois de cada um, `git apply -R` do
  mesmo patch.
  - `git apply provas/mutantes/texto-d-log-sem-saneamento.patch`, e rodar
    `test_linhas_de_log_saem_escapadas[achado]` e `test_id_fora_do_ascii_sai_escapado_no_log`.
    Expected: FAIL por asserção, com o ESC de verdade no diff do primeiro.
  - `git apply provas/mutantes/texto-a-saida-sem-saneamento.patch`, e rodar
    `test_id_do_banco_sai_marcado_no_enviar[achado]` e
    `test_id_da_cobranca_sai_marcado_no_enviar`. Expected: FAIL por asserção.
  - `git status --short` mostra só os arquivos desta tarefa.
- [ ] **Step 4:** `uv run pytest -q -p no:cacheprovider`. Expected: tudo verde, `0 skipped`.
- [ ] **Step 5:** commit `test: o id gravado no banco como veículo do texto malicioso (48 casos do PR #4)`.

### Task 3: Sincronização — formato de `id` e `customer`, e `Rejeitado` sem o id bruto

**Files:**
- Modify: `src/vesper_cobranca/asaas/modelos.py`, `src/vesper_cobranca/asaas/api.py`
- Test: `tests/unit/test_modelos_asaas.py`, `tests/unit/test_api_asaas.py`,
  `tests/integracao/test_sincronizacao.py`, `tests/integracao/test_cli.py`,
  `tests/integracao/test_log_saneado.py`

**Interfaces:**
- Consumes: `id_de_cobranca_valido` e `id_de_cliente_valido` (Task 1); `fake.recebidas` (Task 2).
- Produces:
  - `cliente_de_json` e `cobranca_de_json` levantam `RegistroInvalido("id fora do formato")` e
    `RegistroInvalido("customer fora do formato")`. As conferências de hoje vêm antes e mantêm as
    mensagens (`<campo> ausente ou inválido`, `<campo> contém caractere nulo`);
  - `_listar` recebe também a função do formato daquela listagem
    (`id_valido: Callable[[object], bool]`). O `Rejeitado.asaas_id` é o id do registro se
    `id_valido` o aceita, senão `None`. O conjunto que detecta paginação sem avanço continua com
    o id bruto;
  - `modelos.py` e `api.py` importam as funções do formato **pelo nome**
    (`from vesper_cobranca.asaas.ids import id_de_cliente_valido, id_de_cobranca_valido`). Os
    testes das Tasks 5 e 6 desligam uma camada de cada vez, trocando
    `vesper_cobranca.asaas.api.id_de_cobranca_valido` ou
    `vesper_cobranca.asaas.modelos.id_de_cobranca_valido`.

Nas mensagens esperadas abaixo, o caso `nulo` é o único diferente: `<campo> contém caractere
nulo`, a regra de hoje, que vem antes.

- [ ] **Step 1: testes.**
  - `test_modelos_asaas.py`:
    - `test_cliente_com_id_fora_do_formato_e_rejeitado`, pelos 22 casos de
      `fora_do_formato("cus_")`: `RegistroInvalido`, com `str(erro.value) == "id fora do formato"`
      e `MARCADOR not in str(erro.value) + repr(erro.value) + repr(erro.value.args)`;
    - `test_cobranca_com_id_fora_do_formato_e_rejeitada`, pelos 22 de `fora_do_formato("pay_")`:
      o mesmo;
    - `test_cobranca_com_customer_fora_do_formato_e_rejeitada`, pelos 22 de
      `fora_do_formato("cus_")`: `"customer fora do formato"`, e o mesmo do marcador;
    - `test_id_sem_marcador_e_rejeitado`: `"pay_"`, `"."` e `".."` dão `"id fora do formato"`;
      `""` continua `"id ausente ou inválido"`;
    - `test_ids_conhecidos_sao_convertidos`: cada id de `COBRANCAS_ACEITAS` com o `customer`
      `"cus_000010298402"`, e cada id de `CLIENTES_ACEITOS`, convertem sem erro.
  - `test_api_asaas.py`:
    - `test_id_fora_do_formato_vira_rejeitado_sem_o_id`, pelas duas listagens e pelos 22 casos: o
      fake tem um registro bom e um ruim; `itens` só traz o bom;
      `listagem.rejeitados == (Rejeitado(None, "id fora do formato"),)`;
      `MARCADOR not in repr(listagem)`;
    - `test_customer_fora_do_formato_rejeita_a_cobranca_com_o_id_dela`:
      `listagem.rejeitados == (Rejeitado("pay_1", "customer fora do formato"),)`;
    - `test_id_que_nao_e_texto_continua_rejeitado_sem_id`, pelos valores de `NAO_TEXTO` (postos
      com `fake.alterar_cobranca("pay_1", id=valor)`):
      `listagem.rejeitados == (Rejeitado(None, "id ausente ou inválido"),)`, como hoje;
    - `test_pagina_so_de_ids_ruins_nao_interrompe_a_paginacao`: `tamanho_pagina=2`, duas
      cobranças ruins (`barra` e `hifen`) e `pay_zz`, que o fake ordena por último. Nenhuma
      `FalhaAsaas`; `[c.asaas_id for c in listagem.itens] == ["pay_zz"]`; dois rejeitados com
      `asaas_id is None`.
  - `test_sincronizacao.py`:
    - `test_id_fora_do_formato_nao_entra_no_banco`, pelos dois tipos (`cobranca` e `cliente`) e
      pelos 22 casos. O fake tem o cliente `cus_1`, a cobrança boa `pay_1` e o registro ruim
      daquele tipo:
      - a lista dos `asaas_id` da tabela daquele tipo com `strpos(asaas_id, 'Mq7Zx9Kd') > 0` é
        `[]` (a lista, e não a contagem, para o vermelho mostrar o id que entrou);
      - `cus_1` e `pay_1` estão no banco;
      - `Rejeitado(None, <mensagem>) in resultado.rejeitados`;
      - `MARCADOR not in caplog.text` e em nenhum `str(registro.args)`.
    - `test_cliente_com_id_ruim_e_a_cobranca_dele` (Review Focus 5): o cliente
      `fora_do_formato("cus_")["barra"]` e a cobrança `pay_1` com esse `customer`.
      `resultado.rejeitados == (Rejeitado(None, "id fora do formato"), Rejeitado("pay_1", "customer fora do formato"))`;
      nenhuma linha em `clientes` nem em `cobrancas`; o marcador fora do log.
  - `test_cli.py`: `test_id_fora_do_formato_do_asaas_nao_chega_ao_terminal` (A1, os 14 de
    `MALICIOSOS`) entra no lugar de `test_id_externo_sai_marcado`, que afirma o contrário e não
    pode ficar verde junto. O fake tem o cliente `cus_1` e só a cobrança `"pay_" + cru`:
    - `codigo == CODIGO_FALHA`;
    - `"- | registro_rejeitado | id fora do formato" in saida.split("\n")`;
    - `"pay_" not in saida` e `linhas_com_barrado(saida) == []`;
    - `[r for r in fake.recebidas if b"/payments/" in r.url.raw_path] == []`.
  - `test_cli.py`: `test_id_com_marcador_nao_aparece_no_planejar`, pelos três campos e pelos 22
    casos. O fake tem `cus_1`, `pay_1` e o registro ruim do campo. Em todos,
    `codigo == CODIGO_FALHA` e `MARCADOR not in saida`. A linha esperada, em
    `saida.split("\n")`:
    - `id` do cliente (um cliente a mais, sem cobrança) e `id` da cobrança:
      `- | registro_rejeitado | id fora do formato`;
    - `customer` (a cobrança `pay_2` com o `customer` ruim):
      `pay_2 | registro_rejeitado | customer fora do formato`.
  - `test_log_saneado.py`: `test_id_fora_do_formato_do_asaas_nao_chega_ao_log` (B2, os 14) entra
    no lugar de `test_registro_rejeitado_sai_escapado_no_log`, pelo mesmo motivo:
    - `[linha] = _com_evento(fluxo, "registro_rejeitado")`;
    - `_mensagem(linha) == "registro_rejeitado asaas_id=None motivo=id fora do formato"`;
    - `"pay_" not in fluxo.getvalue()`; `_linhas_fisicas(fluxo)`.
  - `test_log_saneado.py`: `test_id_com_marcador_do_asaas_nao_chega_ao_log`, pelos 22 casos de
    `fora_do_formato("pay_")`, com `cus_1`, `pay_1` e a cobrança ruim: a única mensagem de
    `registro_rejeitado` é a do B2, e `MARCADOR not in fluxo.getvalue()`.
- [ ] **Step 2:**
  `uv run pytest tests/unit/test_modelos_asaas.py tests/unit/test_api_asaas.py tests/integracao/test_sincronizacao.py tests/integracao/test_cli.py tests/integracao/test_log_saneado.py -q -p no:cacheprovider`.
  Expected: FAIL nos testes novos (`DID NOT RAISE` nos de modelo; o id com o marcador no
  `Rejeitado`, no banco e na saída nos demais).
- [ ] **Step 3: implementar** em `modelos.py` e em `_listar`.
- [ ] **Step 4:** `uv run pytest -q -p no:cacheprovider`. Expected: tudo verde, `0 skipped`.
  Qualquer outro teste que ficar vermelho por causa do formato é um achado: a spec diz que só os
  48 casos mudam (CA6).
- [ ] **Step 5:** commit `feat: id e customer fora do formato rejeitam o registro, sem eco do valor`.

### Task 4: Reconsulta — validação antes do GET

**Files:**
- Modify: `src/vesper_cobranca/asaas/erros.py`, `src/vesper_cobranca/asaas/api.py`
- Test: `tests/unit/test_api_asaas.py`

**Interfaces:**
- Consumes: `id_de_cobranca_valido` (Task 1).
- Produces:
  - `IdForaDoFormato(FalhaAsaas)`, em `asaas/erros.py`: construtor sem argumentos,
    `motivo == "id_fora_do_formato"`. A lista de motivos na docstring de `FalhaAsaas` ganha o novo;
  - `ApiAsaas.obter_cobranca` levanta `IdForaDoFormato` antes de qualquer requisição quando
    `id_de_cobranca_valido(asaas_id)` é falso.
- Produces (no próprio `test_api_asaas.py`): `_api_que_anota() -> tuple[ApiAsaas, list[httpx.Request]]`,
  uma `ApiAsaas` sobre um `httpx.MockTransport` que guarda **toda** requisição e responde 404.

- [ ] **Step 1: testes.**
  - `test_obter_cobranca_com_id_fora_do_formato_nao_faz_requisicao`, pelos 22 casos de
    `fora_do_formato("pay_")`, por `"pay_"`, `""`, `"."`, `".."` e pelos valores de `NAO_TEXTO`,
    com `_api_que_anota()`:

    ```python
    with pytest.raises(FalhaAsaas) as erro:
        api.obter_cobranca(valor)
    assert (erro.value.motivo, [r.url.raw_path for r in vistas]) == ("id_fora_do_formato", [])
    assert isinstance(erro.value, IdForaDoFormato)
    assert MARCADOR not in str(erro.value) + repr(erro.value) + repr(erro.value.args)
    ```

  - `test_obter_cobranca_com_id_conhecido_pede_o_caminho_exato`, por `COBRANCAS_ACEITAS`, com
    `_api_que_anota()`: levanta `CobrancaNaoEncontrada` (o 404), e
    `[r.url.raw_path for r in vistas] == [b"/v3/payments/" + valor.encode("ascii")]`.
  - `test_resposta_com_id_ou_customer_fora_do_formato_e_resposta_invalida` (Review Focus 2), pelos
    campos `id` e `customer`, com o `FakeAsaas`: a cobrança `pay_1` é alterada com
    `fake.alterar_cobranca("pay_1", **{campo: fora_do_formato(...)["barra"]})`;
    `obter_cobranca("pay_1")` levanta `FalhaAsaas` com `motivo == "resposta_invalida"`, e o
    marcador não está em `str`, `repr` nem `args` do erro.
- [ ] **Step 2:** `uv run pytest tests/unit/test_api_asaas.py -q -p no:cacheprovider`. Expected:
  FAIL (`ImportError: cannot import name 'IdForaDoFormato'`).
- [ ] **Step 3: implementar** a exceção e a conferência em `obter_cobranca`.
- [ ] **Step 4:** `uv run pytest -q -p no:cacheprovider`. Expected: tudo verde, `0 skipped`.
- [ ] **Step 5:** commit `feat: a reconsulta recusa id fora do formato antes de qualquer requisição`.

### Task 5: Segunda camada — o id como segmento de caminho codificado

**Files:**
- Modify: `src/vesper_cobranca/asaas/api.py`, `tests/ids_externos.py`
- Test: `tests/unit/test_api_asaas.py`

**Interfaces:**
- Consumes: `IdForaDoFormato` e `_api_que_anota` (Task 4).
- Produces:
  - `segmento_de_caminho(valor: str) -> str`, em `asaas/api.py`: `quote(valor, safe="")`.
    Levanta `IdForaDoFormato` se o resultado é `""`, `"."` ou `".."`, ou se o `quote` levanta
    `UnicodeEncodeError`;
  - `obter_cobranca` monta o caminho com `segmento_de_caminho(asaas_id)`;
  - `tests/ids_externos.py` ganha a tabela medida (caso → segmento codificado):

```python
SEGMENTOS = {
    "esc": "pay_" + MARCADOR + "%1B%5B2J",
    "barra": "pay_" + MARCADOR + "%2Fx",
    "interrogacao": "pay_" + MARCADOR + "%3Fx%3D1",
    "cerquilha": "pay_" + MARCADOR + "%23x",
    "sobe_um_nivel": "..%2Fcustomers%2F" + MARCADOR,
    "dois_pontos_no_fim": "pay_" + MARCADOR + "..",
    "percentual_2f": "pay_" + MARCADOR + "%252Fx",
    "percentual_00": "pay_" + MARCADOR + "%2500",
    "espaco": "pay_" + MARCADOR + "%20x",
    "barra_invertida": "pay_" + MARCADOR + "%5Cx",
    "nulo": "pay_" + MARCADOR + "%00",
    "cr": "pay_" + MARCADOR + "%0D",
    "quebra_no_fim": "pay_" + MARCADOR + "%0A",
    "longo_65": "pay_" + MARCADOR + "a" * 57,
    "prefixo_trocado": "cus_" + MARCADOR,
    "maiusculo": "PAY_" + MARCADOR,
    "digito_unicode": "pay_" + MARCADOR + "%D9%A1",
    "largura_total": "pay_" + MARCADOR + "%EF%BD%81",
    "kelvin": "pay_" + MARCADOR + "%E2%84%AA",
    "s_longo": "pay_" + MARCADOR + "%C5%BF",
    "hifen": "pay_" + MARCADOR + "-x",
    "ponto": "pay_" + MARCADOR + ".x",
}
```

- [ ] **Step 1: testes.**
  - `test_segmento_de_caminho`, pelos 22 casos:
    `segmento_de_caminho(fora_do_formato("pay_")[caso]) == SEGMENTOS[caso]`.
  - `test_segmento_de_caminho_recusa_o_que_a_codificacao_nao_segura`, por `""`, `"."`, `".."` e
    `"pay_\ud800"`: `IdForaDoFormato`.
  - `test_codificacao_segura_o_id_mesmo_sem_a_validacao`, pelos 22 casos. O teste desliga **só a
    validação**:

    ```python
    monkeypatch.setattr("vesper_cobranca.asaas.api.id_de_cobranca_valido", lambda valor: True)
    api, vistas = _api_que_anota()
    with pytest.raises(FalhaAsaas):
        api.obter_cobranca(fora_do_formato("pay_")[caso])
    assert [r.url.raw_path for r in vistas] == [b"/v3/payments/" + SEGMENTOS[caso].encode("ascii")]
    ```

  - `test_sem_a_validacao_vazio_e_ponto_nao_saem`, por `""`, `"."` e `".."`, com a validação
    desligada do mesmo jeito: `IdForaDoFormato`, e `vistas == []`.
- [ ] **Step 2:** `uv run pytest tests/unit/test_api_asaas.py -q -p no:cacheprovider`. Expected:
  FAIL (`ImportError: cannot import name 'segmento_de_caminho'`).
- [ ] **Step 3: implementar** `segmento_de_caminho` e usá-la em `obter_cobranca`.
- [ ] **Step 4:** `uv run pytest -q -p no:cacheprovider`. Expected: tudo verde, `0 skipped`.
- [ ] **Step 5:** commit `feat: o id entra na URL da reconsulta codificado como segmento`.

### Task 6: Sem eco na reconsulta — checagem, `planejar` e `enviar`

**Files:**
- Modify: `src/vesper_cobranca/checagem.py`, `src/vesper_cobranca/planejamento.py`,
  `src/vesper_cobranca/envio/orquestracao.py`
- Test: `tests/unit/test_checagem.py`, `tests/integracao/test_cli_envio.py`,
  `tests/integracao/test_log_saneado.py`, `tests/integracao/test_planejamento.py`,
  `tests/integracao/test_cli.py`

**Interfaces:**
- Consumes: `IdForaDoFormato` (Task 4); `lembrete_de_whatsapp` e `trocar_id_da_cobranca` (Task 2).
- Produces:
  - `Motivo.ID_FORA_DO_FORMATO = "id_fora_do_formato"`;
  - `Decisao.asaas_id: str | None`. Com `IdForaDoFormato`, `decidir_com_checagem` devolve
    `Decisao(None, (), Motivo.ID_FORA_DO_FORMATO, None, True, None, None)`;
  - `planejar`: para a decisão com `asaas_id is None`, a linha é
    `NaoPlanejada(None, "id_fora_do_formato", f"cobranca_interna={cobranca_id}")`;
  - `NaoEnviado.cobranca_asaas_id: str | None`. Em `enviar_lembretes`, quando
    `resultado.motivo == Motivo.ID_FORA_DO_FORMATO.value`, o log `envio_nao_realizado` e o
    `NaoEnviado` levam `None` no lugar do id. Em todo outro motivo, o id do lembrete, como hoje.
  - A decisão sem id não tem lembretes, então não entra em `absorvidos`. Nenhuma ordenação do
    `planejar` pode comparar `None` com texto: o teste da segunda barreira roda com uma
    cobrança boa junto.

`ID_RUIM` abaixo é `fora_do_formato("pay_")["barra"]`.

- [ ] **Step 1: testes.**
  - `test_checagem.py`:
    - `test_id_fora_do_formato_nao_planeja_e_nao_repete_o_id`, com
      `LeitorStub(erro=IdForaDoFormato())`:
      `decidir_com_checagem(leitor, ID_RUIM, CLIENTE, HOJE) == Decisao(None, (), Motivo.ID_FORA_DO_FORMATO, None, True, None, None)`;
      a única mensagem do log é
      `"cobranca_nao_planejada cobranca=None motivo=id_fora_do_formato detalhe=None"`;
      `MARCADOR not in caplog.text` e em nenhum `str(registro.args)`;
    - `test_id_valido_continua_na_decisao_quando_a_consulta_falha`, com
      `LeitorStub(erro=FalhaAsaas("timeout"))`: `decisao.asaas_id == "pay_1"`,
      `decisao.motivo is Motivo.FALHA_CONSULTA` e `decisao.detalhe == "timeout"`;
    - `test_checagem_com_a_api_de_verdade_nao_faz_requisicao`: com a `ApiAsaas` sobre um
      transporte que anota tudo e responde 404 (como o `_api_que_anota` da Task 4), a mesma
      `Decisao` do primeiro teste e nenhuma requisição.
  - `test_cli_envio.py` (cliente **autorizado**, para o lembrete chegar à reconsulta):
    - `test_id_fora_do_formato_no_banco_nao_consulta_nem_envia`, pelos 21 casos que o banco guarda
      (os 22 menos `NAO_VAI_AO_BANCO`). Preparo da Task 2, com a autorização:
      - `codigo == CODIGO_FALHA`;
      - `f"{lembrete} | - | D0 | id_fora_do_formato | -" in saida.split("\n")`;
      - `MARCADOR not in saida`;
      - `[r for r in fake.recebidas[antes:] if b"/payments/" in r.url.raw_path] == []`;
      - `_envios(banco) == []`;
      - `enviador.chamadas == []`, com `enviador = EnviadorFalso()` passado ao `_rodar_cru`.
    - `test_id_valido_continua_aparecendo_quando_a_consulta_falha` (o par da condição 2):
      `fake.falhar("cobranca", "timeout", na_chamada=2, cobranca_id="pay_1")` (a primeira consulta
      foi a do `planejar`); `f"{lembrete} | pay_1 | D0 | falha_na_consulta | timeout" in linhas` e
      `codigo == CODIGO_FALHA`.
    - `test_um_id_fora_do_formato_nao_para_os_outros` (Review Focus 3): `pay_1` e `pay_2`
      planejados e autorizados; só `pay_1` é trocado por `ID_RUIM`. O lembrete de `pay_2` sai nos
      enviados, `_envios(banco) == ["enviado"]` e `codigo == CODIGO_FALHA`.
  - `test_log_saneado.py`: `test_id_fora_do_formato_no_banco_nao_chega_ao_log`, pelos mesmos 21
    casos, com o cliente autorizado. O `_rodar` deste arquivo passa a repassar `ler_celular`
    (o telefone do cliente no fake), como o de `test_cli_envio.py`, para rodar o
    `autorizar-whatsapp cus_1`:
    - as mensagens de `envio_nao_realizado` e de `cobranca_nao_planejada` são exatamente
      `f"envio_nao_realizado lembrete={lembrete} cobranca=None motivo=id_fora_do_formato detalhe=None"`
      e `"cobranca_nao_planejada cobranca=None motivo=id_fora_do_formato detalhe=None"`;
    - `MARCADOR not in fluxo.getvalue()`; `_linhas_fisicas(fluxo)`.
  - `test_planejamento.py`:
    - `test_segunda_barreira_no_planejar`: o teste desliga **só a validação da sincronização**
      (`monkeypatch.setattr("vesper_cobranca.asaas.modelos.id_de_cobranca_valido", lambda valor: True)`).
      O fake tem `cus_1`, a cobrança boa `pay_1` e a cobrança `ID_RUIM`, as duas vencendo hoje.
      Com `n` lido de `cobrancas.id` da linha ruim:
      - `relatorio.nao_planejadas == (NaoPlanejada(None, "id_fora_do_formato", f"cobranca_interna={n}"),)`;
      - a lista do dia só traz `pay_1`, e só a cobrança `pay_1` tem lembrete gravado;
      - `relatorio.houve_falha is True`;
      - `[r.url.raw_path for r in fake.recebidas if b"/payments/" in r.url.raw_path] == [b"/v3/payments/pay_1"]`.
    - `test_planejar_seguinte_cancela_o_lembrete_da_linha_antiga` (Review Focus 1): planejar com
      `pay_1`; trocar o id no banco por `ID_RUIM`; planejar de novo com o mesmo fake. O lembrete
      da linha antiga fica `cancelado`, `relatorio.cancelados` conta os dela, e
      `MARCADOR not in repr(relatorio)`. Se o comportamento for outro, registrar a decisão antes
      de seguir.
  - `test_cli.py`: `test_segunda_barreira_no_planejar_sai_sem_o_id`, com o preparo de
    `test_segunda_barreira_no_planejar`:
    `f"- | id_fora_do_formato | cobranca_interna={n}" in saida.split("\n")`,
    `MARCADOR not in saida` e `codigo == CODIGO_FALHA`.
- [ ] **Step 2:**
  `uv run pytest tests/unit/test_checagem.py tests/integracao/test_cli_envio.py tests/integracao/test_log_saneado.py tests/integracao/test_planejamento.py -q -p no:cacheprovider`.
  Expected: FAIL (`AttributeError`, porque `Motivo` não tem `ID_FORA_DO_FORMATO`; nos testes do
  `enviar`, a linha sai com `falha_na_consulta | id_fora_do_formato` e com o id).
- [ ] **Step 3: implementar** nos três módulos. Em `decidir_com_checagem`, o `except
  IdForaDoFormato` vem antes dos outros dois.
- [ ] **Step 4:** `uv run pytest -q -p no:cacheprovider`. Expected: tudo verde, `0 skipped`.
- [ ] **Step 5:** commit `feat: o id fora do formato não é repetido quando a reconsulta o recusa`.

### Task 7: P1 — os nove mutantes dos ids

**Files:**
- Create: `provas/mutantes/ids-*.patch` (nove)
- Modify: `provas/rodar_provas.py`; os patches antigos que deixarem de aplicar; `provas/saidas/*`

**Interfaces:**
- Consumes: os testes das Tasks 1 a 6, pelos nomes abaixo.

`API` é `tests/unit/test_api_asaas.py`, `IDS` é `tests/unit/test_ids_asaas.py`, `SINC` é
`tests/integracao/test_sincronizacao.py` e `CLI_ENVIO` é `tests/integracao/test_cli_envio.py`.

| Mutante | Bug, exatamente | Vermelho | Verde com o mutante |
|---|---|---|---|
| `ids-a-sincronizacao-sem-validacao` | `cliente_de_json` e `cobranca_de_json` sem a conferência do formato | `SINC::test_id_fora_do_formato_nao_entra_no_banco`, caso `barra` da cobrança | `API::test_obter_cobranca_com_id_fora_do_formato_nao_faz_requisicao[barra]` |
| `ids-b-reconsulta-sem-validacao` | `obter_cobranca` sem a conferência do id | `API::test_obter_cobranca_com_id_fora_do_formato_nao_faz_requisicao[barra]` | `API::test_codificacao_segura_o_id_mesmo_sem_a_validacao[barra]` e o caso `barra` da cobrança em `SINC::test_id_fora_do_formato_nao_entra_no_banco` |
| `ids-c-sem-codificacao` | `obter_cobranca` monta `f"payments/{asaas_id}"`, sem `segmento_de_caminho` | `API::test_codificacao_segura_o_id_mesmo_sem_a_validacao[barra]` | `API::test_obter_cobranca_com_id_fora_do_formato_nao_faz_requisicao[barra]` |
| `ids-d-match-com-cifrao` | os dois padrões com `$` no fim e `match` no lugar de `fullmatch` | `IDS::test_cuidados_da_regex[cifrao]` | `IDS::test_cuidados_da_regex[w_acento]` |
| `ids-e-w-no-lugar-da-classe` | `\w` no lugar de `[A-Za-z0-9_]` nos dois padrões | `IDS::test_cuidados_da_regex[w_acento]` | `IDS::test_cuidados_da_regex[cifrao]` |
| `ids-f-limite-65` | `{1,65}` no lugar de `{1,64}` nos dois padrões | `IDS::test_limite`, caso `sessenta_e_cinco` | `IDS::test_limite`, caso `sessenta_e_quatro` |
| `ids-g-ignorecase` | `re.IGNORECASE` nos dois padrões | `IDS::test_cuidados_da_regex[prefixo_maiusculo]` | `IDS::test_cuidados_da_regex[w_acento]` |
| `ids-h-rejeitado-com-id-bruto` | `_listar` põe o id bruto do registro no `Rejeitado` | `API::test_id_fora_do_formato_vira_rejeitado_sem_o_id`, caso `barra` das cobranças | `tests/unit/test_modelos_asaas.py::test_cobranca_com_id_fora_do_formato_e_rejeitada[barra]` |
| `ids-i-eco-na-reconsulta` | a checagem passa o id a `_nao_planejar`, e `enviar_lembretes` usa sempre o id do lembrete | `CLI_ENVIO::test_id_fora_do_formato_no_banco_nao_consulta_nem_envia[barra]` | `API::test_obter_cobranca_com_id_fora_do_formato_nao_faz_requisicao[barra]` |

Sintomas a declarar (o texto exato vem do vermelho visto; estes são os esperados):
- `ids-a`: `pay_Mq7Zx9Kd/x` na lista de ids do banco, que devia estar vazia;
- `ids-b`: `/v3/payments/pay_Mq7Zx9Kd%2Fx` (a requisição saiu, codificada);
- `ids-c`: `/v3/payments/pay_Mq7Zx9Kd/x` (o caminho cru);
- `ids-d`: `id_de_cobranca_valido('pay_1\n')`;
- `ids-e`: `id_de_cobranca_valido('pay_` seguido da letra `\u00e9`;
- `ids-f`: o id de 65 letras aceito;
- `ids-g`: `id_de_cobranca_valido('PAY_1')`;
- `ids-h`: `Rejeitado(asaas_id='pay_Mq7Zx9Kd/x'`;
- `ids-i`: `pay_Mq7Zx9Kd/x | D0 | id_fora_do_formato`.

- [ ] **Step 1:** para cada mutante, aplicar o bug à mão, gravar o patch com `git diff` e
  desfazer com `git checkout`. Acrescentar as nove entradas em `MUTANTES`, com o bug, o vermelho,
  o sintoma e o verde da tabela. Commit (o executor exige a árvore limpa).
- [ ] **Step 2:** `uv run python provas/rodar_provas.py <nome>` para cada um dos nove. Expected:
  código 0. Onde o sintoma declarado não bater com a mensagem vista, corrigir o sintoma para o
  texto exato da asserção (nunca o teste), e rodar de novo.
- [ ] **Step 3: os 23 antigos.** `git apply --check` em cada patch de `provas/mutantes`. Treze
  tocam `planejamento.py` ou `envio/orquestracao.py`. Todo patch que não aplicar é regenerado com
  o **mesmo bug** sobre o código novo.
- [ ] **Step 4:** `uv run pytest tests/unit/test_rodar_provas.py -q -p no:cacheprovider`.
  Expected: PASS.
- [ ] **Step 5:** `uv run python provas/rodar_provas.py`. Expected: código 0, 32 de 32, e em cada
  vermelho o número de falhas igual ao de falhas com o sintoma. O mutante
  `texto-d-log-sem-saneamento` continua com o alvo `test_linhas_de_log_saem_escapadas[achado]` e
  o sintoma do ESC de verdade.
- [ ] **Step 6:** `uv run pytest tests/guarda -q -p no:cacheprovider` (as saídas são versionadas).
  Commit `test: P1 com os nove mutantes dos ids (32 no total)`.

### Task 8: P2 — mutmut nos módulos alterados

**Files:**
- Modify: `pyproject.toml` (`only_mutate`: acrescenta `asaas/erros.py`, `asaas/modelos.py` e
  `asaas/api.py`; `asaas/ids.py` entrou na Task 1), `provas/mutmut/dentro_do_container.sh` (o
  cabeçalho com os arquivos e a listagem final dos mutantes deste PR),
  `provas/saidas/mutmut.txt`, `provas/saidas/mutmut-justificativas.md`

- [ ] **Step 1:** acrescentar os três arquivos e rodar
  `powershell -NoProfile -File provas/mutmut/rodar.ps1`. Nunca junto com a P1.
- [ ] **Step 2:** para cada mutante que não morreu:
  - **não equivalente:** aplicar o mutante à mão, escrever o teste em `tests/unit`, ver o teste
    vermelho, desfazer o mutante, ver o teste verde. `asaas/api.py` e `asaas/modelos.py` entram
    no mutmut pela primeira vez, então isso vale também para código antigo deles;
  - **equivalente:** a justificativa, com o diff, em `mutmut-justificativas.md`;
  - **suspeito:** achar a causa antes de seguir (no PR #4 foram os ids de caso).
- [ ] **Step 3:** rodar de novo até sobrarem só equivalentes justificados. Expected: os dois
  equivalentes de sempre (`status.x_mapear_status__mutmut_8` e
  `janela.x_dentro_da_janela__mutmut_18`) e os novos justificados, se houver.
- [ ] **Step 4:** a seção nova de `mutmut-justificativas.md`: as rodadas, o total contra os 627
  do PR #4, os mutantes de `ids.py` e das funções novas com o status, e a nota de que os dois
  padrões são constantes do módulo, sem mutante, provados pela P1.
- [ ] **Step 5:** `uv run pytest -q -p no:cacheprovider` e a guarda. Commit
  `test: P2 com os módulos do Asaas no mutmut`.

### Task 9: Documentação, revisão final, verificação do zero e PR

**Files:**
- Modify: `README.md` (seção nova "Ids do Asaas", depois de "Texto vindo de fora"),
  `provas/saidas/*`

- [ ] **Step 1: README.** A seção diz o formato aceito, onde ele é conferido (sincronização e
  reconsulta), o que o operador vê (`- | registro_rejeitado | id fora do formato`, e
  `id_fora_do_formato` no `enviar`) e o risco aceito, com o link do changelog do Asaas. O teste
  "documento = código" que existir continua verde.
- [ ] **Step 2: revisão final** por um revisor novo, no modelo mais capaz, com a spec, este plano,
  o Review Focus e as decisões registradas durante a execução. Achado crítico ou importante: um
  teste que o reproduz, vermelho, depois verde, e a suíte inteira. Achado menor: vai ao relatório.
- [ ] **Step 3: verificação do zero**, nesta ordem, com o arquivo de ambiente vazio:
  - `docker compose --env-file <vazio> down -v` e `up -d --wait`;
  - `uv sync --frozen`;
  - `uv run pytest -q -p no:cacheprovider`. Expected: tudo verde, `0 skipped`, só o teste do
    sandbox fora da seleção;
  - `uv run python provas/rodar_provas.py`. Expected: código 0, 32 de 32;
  - o mutmut (Task 8, Step 1). Expected: só equivalentes justificados;
  - a guarda e a varredura de caracteres nos arquivos versionados.
- [ ] **Step 4:** commit das saídas, push da branch e PR para `main` com o relatório de 1 a 7 da
  spec, incluindo os VÃOS. CI verde. **Sem merge.**
