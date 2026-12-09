# Segurança — PR dos ids do Asaas: formato validado na sincronização e na reconsulta, e id codificado no caminho da URL

Data: 2026-12-09. Branch `feat/seguranca-ids-asaas`, a partir da main `afdcefa` (o PR #4 já
entrou). Um PR para `main`, **sem merge**. Depois do merge deste vem o PR B (CI e dependências),
com spec e plano próprios.

## Objetivo

Hoje o id que vem do Asaas é aceito como qualquer texto e vai cru para a URL da reconsulta.
Conferido na main `afdcefa`:
- `asaas/modelos.py`: `cliente_de_json` e `cobranca_de_json` aceitam em `id` e `customer` qualquer
  texto não vazio e sem NUL;
- `asaas/api.py`, `obter_cobranca`: monta `f"payments/{asaas_id}"` sem codificar;
- `asaas/api.py`, `_listar`: quando recusa um registro, põe o id bruto dele no `Rejeitado`, e esse
  id vai para o terminal e para o log;
- `checagem.py`: chama `obter_cobranca` com o id lido do banco.

Medido em 2026-12-09, sem rede, com o httpx 0.29.0, `MockTransport` e a base
`https://api-sandbox.asaas.com/v3`. O caminho que sai hoje, sem validação nem codificação
(`X` é um texto qualquer):

| Id | Caminho que sai (`request.url.raw_path`) | O que muda |
|---|---|---|
| `pay_X/x` | `/v3/payments/pay_X/x` | outro recurso |
| `pay_X?x=1` | `/v3/payments/pay_X?x=1` | o resto vira consulta |
| `pay_X#x` | `/v3/payments/pay_X` | o resto some |
| `../customers/X` | `/v3/customers/X` | outra rota |
| `..` | `/v3` | a raiz da API |
| `.` | `/v3/payments` | a listagem |
| com ESC, NUL, `\r` ou `\n` | nenhum: o httpx levanta `InvalidURL` | ver abaixo |

O `InvalidURL` não é `TransportError` (medido), e `ApiAsaas._get` só trata `TimeoutException` e
`TransportError`. Pela leitura do código (não medi de ponta a ponta), a exceção chega à última
barreira do `cli.py` (`erro_inesperado`), e o comando inteiro para: um registro ruim impede o
planejamento de todos.

Este PR fecha isso em duas camadas independentes:
1. **validação do formato**, na sincronização e de novo antes do GET da reconsulta;
2. **codificação do id como segmento de caminho**, mesmo já validado.

E o valor fora do formato deixa de ser repetido: não aparece em saída, log, exceção nem
`Rejeitado`.

## Regras que continuam valendo

Todas as dos incrementos anteriores:
- relógio injetado, fuso de São Paulo, nenhum `float`, `empresa_id` em toda consulta, falha fechada;
- log e saída sem telefone, e-mail ou segredo;
- `docker compose` sempre com `--env-file` vazio; nunca imprimir variáveis de ambiente nem
  configuração resolvida; não abrir o `.env`;
- o fuso dos testes continua forçado (Asia/Tokyo onde existe `time.tzset`);
- proibido afrouxar CHECK, FK ou teste para algo passar;
- todo caractere invisível em código, teste ou documento é escrito como escape (`\u202e`,
  `\x1b`), nunca literal. A guarda do PR #4 confere.

E uma própria deste PR: **nenhuma chamada nova ao sandbox.** Os ids medidos já estão em
`provas/saidas/sandbox.txt` (execução de 2026-12-08).

O envio continua **FALSO**. Nada de produção, Meta ou e-mail.

## O que a documentação do Asaas diz

Li em 2026-12-09 a entrada do changelog "Alteração no formato dos identificadores de cobranças":
<https://docs.asaas.com/changelog/altera%C3%A7%C3%A3o-no-formato-dos-identificadores-de-cobran%C3%A7as>.
O que consta, com o texto da página:

- **Formato das cobranças:**
  - "Formato atual:" `pay_a1B2c3D4e5F6g7H8` (o antigo, sem o segmento numérico);
  - "Novo formato:" `pay_1_a1B2c3D4e5F6g7`;
  - "O segmento numérico poderá variar de 0 a 9.";
  - "Ele identifica a célula em que a cobrança foi criada, e a integração não deve interpretar o
    seu valor.";
  - "O tamanho total do identificador permanece o mesmo, com 20 caracteres."
- **Datas:** "Sandbox a partir de 9 de novembro de 2026" e "Produção entre 23 e 27 de novembro de
  2026". A página traz a nota "changelog atualizado em 30/11/2026, às 17:20 (horário de
  Brasília)" e não diz o que mudou nessa atualização.
- **Recomendação:** "os identificadores devem ser tratados como valores opacos", sem depender da
  estrutura interna ou de um formato específico.
- **Lista "Recomendamos verificar se sua integração:"**
  - "Aceita o caractere underscore (`_`) nos identificadores de cobranças.";
  - "Utiliza expressões regulares ou validações que consideram apenas letras e números após o
    prefixo `pay_`.";
  - "Realiza extração ou manipulação de partes do identificador com base em posições fixas.";
  - "Armazena os identificadores em campos com restrições sobre os caracteres permitidos."

**A faixa "1 a 9".** O texto atual diz "0 a 9". Uma versão anterior dizia "1 a 9": é o que o dono
registrou em 2026-12-09, e o resumo de um buscador que consultei no mesmo dia também trazia "de 1
a 9". Eu não li a versão anterior: a página não diz o que mudou na atualização de 30/11/2026, e o
arquivo da web recusou a leitura. Os três ids de cobrança medidos no sandbox têm o segmento `0`
(`pay_0_…`), o que bate com o texto atual.

**O que não consta:**
- nenhuma expressão regular, conjunto de caracteres ou tamanho máximo para o id da cobrança. A
  página só diz que os ids novos "poderão conter" o `_` e que o total é de 20 caracteres;
- nenhum formato para o id do cliente. As páginas de referência
  (<https://docs.asaas.com/reference/recuperar-uma-unica-cobranca> e
  <https://docs.asaas.com/reference/recuperar-um-unico-cliente>) descrevem o parâmetro `id` só
  como "Identificador único" e trazem exemplos: `pay_080225913252`, `pay_pBtDdshgBD2Rt`,
  `cus_000005401844`, `cus_G7Dvo4iphUNk` e `cus_000000004085`.

**Ids medidos no sandbox** (`provas/saidas/sandbox.txt`): `pay_0_rieelhiy4gi079`,
`pay_0_rfsv75taqwa77m` e `pay_0_so5na829q2lgg8`, com 20 caracteres cada, e `cus_000010298402`,
com 16.

## Decisão do formato (dono, 2026-12-09)

Lista de caracteres permitidos, não formato exato:
- **cobrança:** `pay_` seguido de `[A-Za-z0-9_]{1,64}`;
- **cliente:** `cus_` seguido de `[A-Za-z0-9_]{1,64}`.

Motivo: barra todo caractere que altera a URL ou o terminal e aceita os formatos conhecidos (o
antigo, o novo, os exemplos da documentação e os medidos). O formato exato só foi medido no
sandbox; se a produção for diferente, o sistema pararia de enviar.

**Risco aceito, registrado:** a lista ainda é uma validação de formato, e o Asaas recomenda
tratar o id como valor opaco. Se um dia o Asaas usar um caractere fora da lista (um hífen, por
exemplo), os registros com ele são rejeitados e o comando sai com falha. A falha é visível
(`registro_rejeitado`, saída 1), nunca silenciosa, mas esses clientes ficam sem lembrete até o
código mudar.

## Escopo

1. **Sincronização.** O `id` do cliente e o `id` e o `customer` da cobrança têm de estar no
   formato. Fora dele, o registro é rejeitado e não entra no banco.
   - Quando o problema é o id, `Rejeitado.asaas_id` fica `None`.
   - O motivo nunca contém o valor.
2. **Reconsulta.** O id é validado antes do GET. Fora do formato: nenhuma requisição, nenhum
   lembrete (falha fechada) e nenhum eco do valor.
3. **Segunda camada.** O id entra na URL codificado como segmento de caminho
   (`quote(valor, safe="")`), mesmo já validado.
4. **Os testes do PR #4 que usavam o id do Asaas como veículo** do texto malicioso (48 casos)
   ganham um veículo novo, sem perder caso nem garantia.

## Fora de escopo (vai aos VÃOS)

- **CHECK de formato no banco.** As colunas `clientes.asaas_id` e `cobrancas.asaas_id` continuam
  `text` sem restrição. O próprio changelog do Asaas pede para revisar quem "Armazena os
  identificadores em campos com restrições sobre os caracteres permitidos": isso entra na decisão
  futura sobre o CHECK.
- **Id de cliente digitado na CLI.** `autorizar-whatsapp` e `revogar-whatsapp` já recusam o id
  fora de `cus_[A-Za-z0-9_]+` (`_ID_DO_CLIENTE` em `cli.py`, com `fullmatch`, sem limite de
  tamanho), como erro de uso e sem eco. O id vai ao banco por parâmetro e não entra em URL. Não
  muda neste PR; unificar com o formato daqui é candidato.
- **Linhas já gravadas no banco com id fora do formato.** Só entram por uma sincronização
  anterior a este PR ou por escrita direta no banco.
  - O id da **cobrança** é coberto pela reconsulta (escopo 2).
  - Os portões do `enviar` que vêm antes da reconsulta (envio anterior, autorização, telefone,
    número autorizado) continuam mostrando o id lido do banco, com o saneamento do PR #4.
  - O id do **cliente** lido do banco não entra em URL nenhuma. Ele aparece no detalhe
    `cliente=<id>` do motivo `telefone_mudou_desde_autorizacao`, também com o saneamento do PR #4.
- **Texto visível vindo de fora** (decidido no PR #4): `chave=valor` no log, `" | "` no terminal
  e link no nome do cliente continuam com os destinos já registrados.
- **Surrogate isolado vindo do JSON do Asaas.** Agora é recusado pelo formato (não está na
  lista), mas o caminho inteiro com ele não foi medido de ponta a ponta.
- Envio real, Meta, e-mail, produção e o PR B.

## Desenho (aceito pelo dono em 2026-12-09, com três condições)

### Onde fica cada coisa

- **`src/vesper_cobranca/asaas/ids.py`** (novo, puro): a única definição do formato.
  - `id_de_cobranca_valido(valor: object) -> bool` e `id_de_cliente_valido(valor: object) -> bool`;
  - um valor que não é `str` é inválido (devolve `False`, sem exceção);
  - os dois padrões são compilados sem nenhuma flag e usados só com `fullmatch`.
- **`asaas/erros.py`:** `IdForaDoFormato(FalhaAsaas)`, com o motivo fixo `id_fora_do_formato`. A
  exceção não recebe o valor.
- **`asaas/api.py`:** a validação da reconsulta, a função `segmento_de_caminho` e o `Rejeitado`
  sem o id bruto.
- **`asaas/modelos.py`:** a validação da sincronização, dentro de `cliente_de_json` e
  `cobranca_de_json`.
- **`checagem.py`, `planejamento.py`, `envio/orquestracao.py`:** o `-` no lugar do id quando a
  reconsulta o recusa.

Um nome só em todo lugar: `id_fora_do_formato` (a exceção e o motivo da checagem) e
`id fora do formato` (o texto do registro rejeitado).

### Cuidados com a regex (cada um com teste e com mutante na P1)

Medido em 2026-12-09 com o Python 3.13.13:

| Cuidado | Medição |
|---|---|
| `fullmatch`, nunca `$` | `re.match(padrão + "$", "pay_1\n")` casa; `re.fullmatch(padrão, "pay_1\n")` não |
| classe ASCII explícita, nunca `\w` nem `\d` | `\w` casa `\u00e9` e `\uff41`; `\d` casa `\u0661` |
| sem `IGNORECASE` | com a flag, `[A-Za-z0-9_]` casa `\u212a` (sinal de Kelvin) e `\u017f` (s longo) |

Com `fullmatch`, um `$` a mais no padrão não muda nada (`re.fullmatch(padrão + "$", "pay_1\n")`
também não casa). Por isso o mutante da P1 é a troca do `fullmatch` por `match` com `$`, que é
o erro de verdade.

O prefixo também é sensível a maiúsculas: `PAY_1` e `Pay_1` são recusados.

### Sincronização

- A ordem das conferências do `id` e do `customer` mantém as mensagens de hoje e acrescenta uma:
  1. não é texto, ou é vazio: `<campo> ausente ou inválido` (como hoje);
  2. tem NUL: `<campo> contém caractere nulo` (como hoje);
  3. fora do formato: `<campo> fora do formato` (novo).
- Em `_listar`, o `Rejeitado.asaas_id` é o id do registro **só se ele estiver no formato** daquela
  listagem (cliente em `customers`, cobrança em `payments`). Senão é `None`, qualquer que seja o
  motivo da rejeição.
- Cobrança com `id` bom e `customer` ruim: `Rejeitado("<id da cobrança>", "customer fora do
  formato")`. O valor do `customer` não aparece.
- A detecção de paginação que não avança (`paginacao_inconsistente`) continua usando o id bruto
  de cada registro, só em memória. Ele nunca é impresso. Sem isso, uma página inteira de ids
  ruins com `hasMore=true` pararia a sincronização à toa.
- O que sai:
  - terminal: `- | registro_rejeitado | id fora do formato`;
  - log: `registro_rejeitado asaas_id=None motivo=id fora do formato`;
  - código de saída 1, como todo registro rejeitado hoje.

### Reconsulta

- `ApiAsaas.obter_cobranca` confere o id com `id_de_cobranca_valido` **antes** de montar a URL.
  Fora do formato, levanta `IdForaDoFormato`, e nenhuma requisição sai.
- A validação da reconsulta fica **num lugar só**, o mais perto da URL. Ela cobre o `planejar` e
  o `enviar`, e o teste "remova só esta camada" fica limpo.
- A resposta da reconsulta passa por `cobranca_de_json`, então um `id` ou `customer` fora do
  formato na resposta vira `resposta_invalida` (falha fechada, como qualquer resposta inválida
  hoje).
- Depois deste PR, o `planejar` só reconsulta ids que a sincronização acabou de validar (as
  candidatas saem de `sincronizacao.ids_cobrancas`). Quem pode trazer um id ruim até a reconsulta
  é o `enviar`, que lê do banco os lembretes já planejados.

### Segunda camada

- `segmento_de_caminho(valor: str) -> str`, em `asaas/api.py`: devolve `quote(valor, safe="")`.
- **Três valores a codificação não segura** (medido): o `quote` não toca em ponto, e o httpx
  resolve o segmento.

  | Valor | `quote(valor, safe="")` | Caminho que sairia |
  |---|---|---|
  | vazio | vazio | `/v3/payments/` |
  | `.` | `.` | `/v3/payments` |
  | `..` | `..` | `/v3` |

  Para esses três, `segmento_de_caminho` levanta `IdForaDoFormato`, e nenhuma requisição sai.
- Trocar o ponto por `%2E` não serve: o httpx mantém `%2E%2E` no caminho (medido), mas o que o
  servidor faz com isso não dá para medir sem o sandbox.
- Um valor que o UTF-8 não codifica (surrogate isolado) faz o `quote` levantar
  `UnicodeEncodeError` (medido). `segmento_de_caminho` transforma isso em `IdForaDoFormato`.

### Como a codificação é testada sozinha

Todo id aceito pela validação só tem caracteres que o `quote` não muda. Então, pela API pública,
tirar a codificação não muda nenhum comportamento: o mutante "sem a codificação" seria
equivalente. Para a segunda camada ter prova própria:
- **teste direto** de `segmento_de_caminho`, com o valor exato de cada caso;
- **teste da camada isolada:** o teste desliga **só a validação** (troca
  `vesper_cobranca.asaas.api.id_de_cobranca_valido` por uma função que aceita tudo), chama
  `obter_cobranca` com cada id ruim e confere `request.url.raw_path` do que chegou ao
  `MockTransport`. O `.path` não serve: vem decodificado.

Caminhos exatos (medidos; `M` é o marcador `Mq7Zx9Kd`):

| Id | `raw_path` com a codificação |
|---|---|
| `pay_M/x` | `/v3/payments/pay_M%2Fx` |
| `pay_M?x=1` | `/v3/payments/pay_M%3Fx%3D1` |
| `pay_M#x` | `/v3/payments/pay_M%23x` |
| `../customers/M` | `/v3/payments/..%2Fcustomers%2FM` |
| `pay_M%2Fx` | `/v3/payments/pay_M%252Fx` |
| `pay_M%00` | `/v3/payments/pay_M%2500` |
| `pay_M x` | `/v3/payments/pay_M%20x` |
| `pay_M\x` (uma barra invertida) | `/v3/payments/pay_M%5Cx` |
| `pay_M\x1b[2J` | `/v3/payments/pay_M%1B%5B2J` |
| `pay_M\x00` | `/v3/payments/pay_M%00` |
| `pay_M\r` | `/v3/payments/pay_M%0D` |
| `pay_M\n` | `/v3/payments/pay_M%0A` |
| `pay_M\u0661` | `/v3/payments/pay_M%D9%A1` |
| `pay_M\uff41` | `/v3/payments/pay_M%EF%BD%81` |
| `pay_M\u212a` | `/v3/payments/pay_M%E2%84%AA` |
| `pay_M\u017f` | `/v3/payments/pay_M%C5%BF` |

Com a validação desligada e sem a codificação, o primeiro caso sairia como
`/v3/payments/pay_M/x`: é o sintoma do mutante (c) da P1.

### Sem eco na reconsulta

- `decidir_com_checagem` trata `IdForaDoFormato` à parte: a `Decisao` sai com `asaas_id=None`,
  o motivo novo `Motivo.ID_FORA_DO_FORMATO` (`id_fora_do_formato`), sem detalhe e com
  `falha=True`. O log da checagem sai `cobranca_nao_planejada cobranca=None
  motivo=id_fora_do_formato detalhe=None`.
- **`enviar`:** quando o motivo é `id_fora_do_formato`, a linha e o log saem sem o id:
  - terminal: `<lembrete> | - | D0 | id_fora_do_formato | -`;
  - log: `envio_nao_realizado lembrete=<n> cobranca=None motivo=id_fora_do_formato detalhe=None`;
  - o operador acha a linha pelo número do lembrete, que já está nas duas saídas;
  - é falha (saída 1), nada é gravado em `envios` e o enviador não é chamado.
- **`planejar`:** a linha sai `- | id_fora_do_formato | cobranca_interna=<n>`, com o número
  interno da cobrança no banco. Esse caminho só é alcançado se a validação da sincronização
  falhar; é a segunda barreira.
- **Condição do dono (2):** o `-` aparece **só** quando o id está fora do formato. Um id válido
  continua aparecendo como hoje, em todos os outros motivos (`falha_na_consulta`,
  `paga_na_checagem` e os demais). Os dois casos têm teste.
- **Um id ruim não para os outros:** os demais lembretes do mesmo `enviar` seguem normalmente.

## Os 48 casos do PR #4 que usavam o id do Asaas como veículo

Cinco funções de teste do PR #4 punham o texto malicioso no id de uma cobrança vinda do Asaas,
para provar o saneamento do terminal e do log. Com a validação, esse id é rejeitado na
sincronização e não chega mais à saída por esse caminho. Os testes ficariam vermelhos por
desenho, não por defeito.

**Condição do dono (1), 2026-12-09:**
- veículo novo, com os mesmos caracteres maliciosos e o sintoma esperado, caso a caso;
- o número de casos não diminui sem justificativa;
- o mutante (d) do PR #4 continua morto, com o mesmo sintoma;
- nos portões antes da reconsulta o id do banco ainda chega à saída, então ali o veículo continua
  sendo o id, gravado direto no banco pelo teste, no terminal e no log.

**O veículo novo.** O teste planeja com `pay_1`, que é válido. Depois troca o `asaas_id` da
cobrança direto no banco (`UPDATE cobrancas SET asaas_id = …`), como uma linha antiga teria. Por
fim roda o `enviar` com o cliente **não autorizado**: o portão `nao_autorizado` vem antes da
reconsulta, e o id lido do banco chega ao terminal e ao log.

Os dois sintomas, com `<ID>` na última coluna da tabela dos 48:
- **T (terminal):** a linha `<lembrete> | <ID> | D0 | nao_autorizado | -`, e nenhuma linha da
  saída com caractere barrado;
- **L (log, no handler real):** a mensagem `envio_nao_realizado lembrete=<n> cobranca=<ID>
  motivo=nao_autorizado detalhe=None`, e toda linha física começando com o carimbo e o nível.

Nos dois, nenhuma requisição a `/payments/` sai durante o `enviar`.

| | Teste de hoje (PR #4) | Casos | Como era | Como fica | Casos depois |
|---|---|---|---|---|---|
| A | `test_cli.py::test_id_externo_sai_marcado` | 14 | Asaas, `planejar`, terminal | A2 (padrão T) e A1 (abaixo) | 28 |
| B | `test_log_saneado.py::test_linhas_de_log_saem_escapadas` | 14 | Asaas, `planejar`, log | B1, com o mesmo nome (padrão L), e B2 (abaixo) | 28 |
| C | `test_log_saneado.py::test_id_fora_do_ascii_sai_escapado_no_log` | 7 | Asaas, `planejar` e `enviar`, log | mesmo nome e mesma asserção (padrão L); só o preparo muda | 7 |
| D | `test_log_saneado.py::test_texto_legitimo_sai_igual_no_log` | 6 | Asaas, `planejar`, log | mesmo nome (padrão L): o id sai igual | 6 |
| E | `test_cli_envio.py::test_id_da_cobranca_sai_marcado_no_enviar` | 7 | Asaas, `planejar` e `enviar`, terminal | mesmo nome e mesma asserção (padrão T); só o preparo muda | 7 |
| | **Total** | **48** | | | **76** |

- **A2:** `test_cli_envio.py::test_id_do_banco_sai_marcado_no_enviar`, com os 14 textos.
- **A1 e B2, a afirmação mais forte no caminho do Asaas.** Os mesmos 14 ids, chegando do Asaas
  como antes:
  - A1, `test_cli.py::test_id_fora_do_formato_do_asaas_nao_chega_ao_terminal`: a saída tem a linha
    `- | registro_rejeitado | id fora do formato` e não tem `pay_` em lugar nenhum;
  - B2, `test_log_saneado.py::test_id_fora_do_formato_do_asaas_nao_chega_ao_log`: o log tem
    `registro_rejeitado asaas_id=None motivo=id fora do formato` e não tem `pay_` em lugar nenhum.

  A cobrança maliciosa é a única do teste, então qualquer `pay_` na saída seria eco.
- **Mutante (d) do PR #4** (`texto-d-log-sem-saneamento`): o alvo continua
  `test_linhas_de_log_saem_escapadas[achado]`, agora o B1. O sintoma é o mesmo: o ESC de verdade
  (`\x1b[2J`) no diff, porque o ESC cru do id chegou à linha de log. O verde com o mutante também
  é o mesmo (`test_cli.py::test_nome_externo_sai_marcado[achado]`).

### Os 48, caso a caso

A tabela foi gerada a partir de `tests/textos_externos.py`, sem transcrição à mão. A coluna do
id usa a escrita do código Python.

| # | Teste de hoje | Id malicioso (como no código) | Veículo novo | Sintoma esperado: o id na linha |
|---|---|---|---|---|
| 1 | A[achado] | `pay_Guto\x1b[2J\x1b]0;x\x07 \u202eLTDA` | banco, `enviar`, terminal (T) | `pay_Guto?[2J?]0;x? ?LTDA` |
| 2 | A[esc_csi] | `pay_Ana\x1b[31mVermelha` | banco, `enviar`, terminal (T) | `pay_Ana?[31mVermelha` |
| 3 | A[bel] | `pay_Ana\x07` | banco, `enviar`, terminal (T) | `pay_Ana?` |
| 4 | A[csi_8_bits] | `pay_Ana\x9b2J` | banco, `enviar`, terminal (T) | `pay_Ana?2J` |
| 5 | A[rlo] | `pay_Ana \u202eLTDA` | banco, `enviar`, terminal (T) | `pay_Ana ?LTDA` |
| 6 | A[isolados] | `pay_Ana\u2066a\u2067b\u2068c\u2069` | banco, `enviar`, terminal (T) | `pay_Ana?a?b?c?` |
| 7 | A[largura_zero] | `pay_A\u200bn\u200ca\u200d` | banco, `enviar`, terminal (T) | `pay_A?n?a?` |
| 8 | A[bom] | `pay_\ufeffAna` | banco, `enviar`, terminal (T) | `pay_?Ana` |
| 9 | A[tag] | `pay_Ana\U000e0067` | banco, `enviar`, terminal (T) | `pay_Ana?` |
| 10 | A[uso_privado] | `pay_Ana\ue000` | banco, `enviar`, terminal (T) | `pay_Ana?` |
| 11 | A[nao_atribuido] | `pay_Ana\U0001fae9` | banco, `enviar`, terminal (T) | `pay_Ana?` |
| 12 | A[tab_quebra] | `pay_Ana\tMaria\nSouza` | banco, `enviar`, terminal (T) | `pay_Ana?Maria?Souza` |
| 13 | A[separadores] | `pay_Ana\u2028Maria\u2029Souza` | banco, `enviar`, terminal (T) | `pay_Ana?Maria?Souza` |
| 14 | A[barra_invertida] | `pay_Ana\\u202eLTDA` | banco, `enviar`, terminal (T) | `pay_Ana\u202eLTDA` |
| 15 | B[achado] | `pay_Guto\x1b[2J\x1b]0;x\x07 \u202eLTDA` | banco, `enviar`, log (L) | `pay_Guto\u001b[2J\u001b]0;x\u0007 \u202eLTDA` |
| 16 | B[esc_csi] | `pay_Ana\x1b[31mVermelha` | banco, `enviar`, log (L) | `pay_Ana\u001b[31mVermelha` |
| 17 | B[bel] | `pay_Ana\x07` | banco, `enviar`, log (L) | `pay_Ana\u0007` |
| 18 | B[csi_8_bits] | `pay_Ana\x9b2J` | banco, `enviar`, log (L) | `pay_Ana\u009b2J` |
| 19 | B[rlo] | `pay_Ana \u202eLTDA` | banco, `enviar`, log (L) | `pay_Ana \u202eLTDA` |
| 20 | B[isolados] | `pay_Ana\u2066a\u2067b\u2068c\u2069` | banco, `enviar`, log (L) | `pay_Ana\u2066a\u2067b\u2068c\u2069` |
| 21 | B[largura_zero] | `pay_A\u200bn\u200ca\u200d` | banco, `enviar`, log (L) | `pay_A\u200bn\u200ca\u200d` |
| 22 | B[bom] | `pay_\ufeffAna` | banco, `enviar`, log (L) | `pay_\ufeffAna` |
| 23 | B[tag] | `pay_Ana\U000e0067` | banco, `enviar`, log (L) | `pay_Ana\U000e0067` |
| 24 | B[uso_privado] | `pay_Ana\ue000` | banco, `enviar`, log (L) | `pay_Ana\ue000` |
| 25 | B[nao_atribuido] | `pay_Ana\U0001fae9` | banco, `enviar`, log (L) | `pay_Ana\U0001fae9` |
| 26 | B[tab_quebra] | `pay_Ana\tMaria\nSouza` | banco, `enviar`, log (L) | `pay_Ana\u0009Maria\u000aSouza` |
| 27 | B[separadores] | `pay_Ana\u2028Maria\u2029Souza` | banco, `enviar`, log (L) | `pay_Ana\u2028Maria\u2029Souza` |
| 28 | B[barra_invertida] | `pay_Ana\\u202eLTDA` | banco, `enviar`, log (L) | `pay_Ana\\u202eLTDA` |
| 29 | C[U+202E] | `pay_1\u202e` | banco, `enviar`, log (L) | `pay_1\u202e` |
| 30 | C[U+200B] | `pay_1\u200b` | banco, `enviar`, log (L) | `pay_1\u200b` |
| 31 | C[U+2066] | `pay_1\u2066` | banco, `enviar`, log (L) | `pay_1\u2066` |
| 32 | C[U+FEFF] | `pay_1\ufeff` | banco, `enviar`, log (L) | `pay_1\ufeff` |
| 33 | C[U+E0067] | `pay_1\U000e0067` | banco, `enviar`, log (L) | `pay_1\U000e0067` |
| 34 | C[U+E000] | `pay_1\ue000` | banco, `enviar`, log (L) | `pay_1\ue000` |
| 35 | C[U+1FAE9] | `pay_1\U0001fae9` | banco, `enviar`, log (L) | `pay_1\U0001fae9` |
| 36 | D[João da Conceição] | `pay_João da Conceição` | banco, `enviar`, log (L) | igual ao id, sem mudança |
| 37 | D[Ana-Maria D'Ávila] | `pay_Ana-Maria D'Ávila` | banco, `enviar`, log (L) | igual ao id, sem mudança |
| 38 | D[Zoë Ñúñez] | `pay_Zoë Ñúñez` | banco, `enviar`, log (L) | igual ao id, sem mudança |
| 39 | D[Café ☕] | `pay_Café ☕` | banco, `enviar`, log (L) | igual ao id, sem mudança |
| 40 | D[Café ☕\ufe0f] | `pay_Café ☕\ufe0f` | banco, `enviar`, log (L) | igual ao id, sem mudança |
| 41 | D[Bia 🙂] | `pay_Bia 🙂` | banco, `enviar`, log (L) | igual ao id, sem mudança |
| 42 | E[U+202E] | `pay_1\u202e` | banco, `enviar`, terminal (T) | `pay_1?` |
| 43 | E[U+200B] | `pay_1\u200b` | banco, `enviar`, terminal (T) | `pay_1?` |
| 44 | E[U+2066] | `pay_1\u2066` | banco, `enviar`, terminal (T) | `pay_1?` |
| 45 | E[U+FEFF] | `pay_1\ufeff` | banco, `enviar`, terminal (T) | `pay_1?` |
| 46 | E[U+E0067] | `pay_1\U000e0067` | banco, `enviar`, terminal (T) | `pay_1?` |
| 47 | E[U+E000] | `pay_1\ue000` | banco, `enviar`, terminal (T) | `pay_1?` |
| 48 | E[U+1FAE9] | `pay_1\U0001fae9` | banco, `enviar`, terminal (T) | `pay_1?` |

Notas:
- **A[barra_invertida] e B[barra_invertida]:** o id tem o texto literal `\u202e` (uma barra
  invertida de verdade e cinco letras), sem nenhum caractere barrado. No terminal ele sai igual,
  com uma barra. No log, a barra sai dobrada.
- **D:** texto legítimo. O id sai igual, sem marcador e sem escape. No caso 40 o U+FE0F fica no
  lugar: ele não é das categorias barradas.

## Critérios de aceite

Os ids ruins dos testes levam o marcador `Mq7Zx9Kd` (`M` abaixo), para conferir que o valor não é
repetido:

| Caso | Id de cobrança (como no código) |
|---|---|
| `esc` | `pay_M\x1b[2J` |
| `barra` | `pay_M/x` |
| `interrogacao` | `pay_M?x=1` |
| `cerquilha` | `pay_M#x` |
| `sobe_um_nivel` | `../customers/M` |
| `dois_pontos_no_fim` | `pay_M..` |
| `percentual_2f` | `pay_M%2Fx` |
| `percentual_00` | `pay_M%00` |
| `espaco` | `pay_M x` |
| `barra_invertida` | `pay_M\\x` |
| `nulo` | `pay_M\x00` |
| `cr` | `pay_M\r` |
| `quebra_no_fim` | `pay_M\n` |
| `longo_65` | `pay_M` seguido de 57 letras `a` (65 depois do prefixo) |
| `prefixo_trocado` | `cus_M` (e `pay_M` no id do cliente) |
| `maiusculo` | `PAY_M` |
| `digito_unicode` | `pay_M\u0661` |
| `largura_total` | `pay_M\uff41` |
| `kelvin` | `pay_M\u212a` |
| `s_longo` | `pay_M\u017f` |
| `hifen` | `pay_M-x` |
| `ponto` | `pay_M.x` |

Para o id do cliente valem os mesmos casos, com `cus_` no lugar de `pay_`.

Sem marcador possível: `pay_` sozinho, o texto vazio, `.` e `..`. Valor que não é texto: `None`,
`0`, `12`, `True`, uma lista e um objeto.

- **CA1 (sincronização).** Para cada caso da tabela, no `id` do cliente, no `id` da cobrança e no
  `customer`:
  - o registro é rejeitado com `<campo> fora do formato` (no caso `nulo`, com a mensagem de hoje,
    `<campo> contém caractere nulo`) e não entra no banco;
  - `Rejeitado.asaas_id` é `None` quando o id é o problema. Com o `customer` ruim, é o id válido
    da cobrança;
  - os outros registros da mesma listagem entram normalmente, e uma página só de ids ruins não
    interrompe a paginação;
  - a saída do `planejar` é 1.
- **CA2 (reconsulta).**
  - `obter_cobranca` com id fora do formato levanta `IdForaDoFormato`, e **zero requisições**
    chegam ao `MockTransport`. Vale para a tabela, para os sem marcador e para os que não são
    texto.
  - A contagem usa um registro de **toda** requisição recebida. Hoje o `FakeAsaas` só guarda
    em `requisicoes` as de rota conhecida, e um id com `/` cairia fora dela: o fake ganha a
    lista `recebidas`, preenchida antes do roteamento.
  - No `enviar`, com o id ruim gravado no banco e o cliente autorizado: zero requisições a
    `/payments/`, o enviador não é chamado, nada é gravado em `envios`, a saída é 1 e os outros
    lembretes seguem.
  - Uma resposta da reconsulta com `id` ou `customer` fora do formato é `resposta_invalida`.
- **CA3 (segunda camada).**
  - Com a validação desligada no teste, o `raw_path` que chega é exatamente o da tabela da seção
    "Como a codificação é testada sozinha".
  - Vazio, `.` e `..` não geram requisição.
  - Com tudo ligado, o caminho de um id válido é `/v3/payments/<id>`, byte a byte.
- **CA4 (regex).** São recusados: `pay_1\n`; `pay_\u00e9`, `pay_\uff41` e `pay_\u0661`;
  `pay_\u212a` e `pay_\u017f`; `PAY_1` e `Pay_1`; `pay_` sozinho; 65 caracteres depois do prefixo.
  São aceitos 1 e 64 caracteres.
- **CA5 (sem eco).** O marcador não aparece:
  - no terminal;
  - no log: nas linhas do handler real e na mensagem e nos argumentos dos registros;
  - em `str`, `repr` e `args` das exceções (`RegistroInvalido`, `IdForaDoFormato`);
  - no `Rejeitado` e na `Decisao`;
  - nas tabelas `clientes` e `cobrancas`.

  Nos casos sem marcador possível, o que se confere é a rejeição e as zero requisições.

  E o par da condição 2: no `enviar`, o id fora do formato sai `-`, e um id válido com a consulta
  falhando sai como hoje (`<lembrete> | pay_1 | D0 | falha_na_consulta | timeout`).
- **CA6 (formatos conhecidos continuam aceitos).**
  - os medidos no sandbox: `pay_0_rieelhiy4gi079`, `pay_0_rfsv75taqwa77m`, `pay_0_so5na829q2lgg8`
    e `cus_000010298402`;
  - os da documentação: `pay_a1B2c3D4e5F6g7H8`, `pay_1_a1B2c3D4e5F6g7`, `pay_080225913252`,
    `pay_pBtDdshgBD2Rt`, `cus_000005401844`, `cus_G7Dvo4iphUNk` e `cus_000000004085`;
  - os dos testes atuais (`pay_1`, `pay_0000`, `pay_modelo`, `cus_1`, `cus_modelo`): fora os 48
    casos da seção anterior, nenhum teste existente muda por causa do formato.
- **CA7 (garantias do PR #4).** Os 48 casos viram 76, com os mesmos caracteres. O mutante (d) do
  PR #4 continua vermelho com o mesmo sintoma.

## Provas exigidas

- **P1.** Mutação manual, vermelho por asserção do teste-alvo com o sintoma declarado e verde sem
  o bug. Nove mutantes novos:

  | Mutante | Bug | Sintoma | Continua verde com o mutante |
  |---|---|---|---|
  | `ids-a` | sincronização sem a validação do formato | o id ruim entra no banco | o teste das zero requisições da reconsulta |
  | `ids-b` | reconsulta sem a validação | a requisição sai | o teste da codificação e o da sincronização |
  | `ids-c` | sem a codificação do segmento | o caminho cru sai: `/v3/payments/pay_Mq7Zx9Kd/x` | o teste das zero requisições |
  | `ids-d` | `match` com `$` no lugar de `fullmatch` | `pay_1\n` é aceito | o teste do `\w` |
  | `ids-e` | `\w` no lugar da classe ASCII | `pay_\u00e9` é aceito | o teste do `$` |
  | `ids-f` | limite 65 no lugar de 64 | o id de 65 caracteres é aceito | o teste dos 64 caracteres |
  | `ids-g` | `IGNORECASE` acrescentado | `PAY_1` é aceito | o teste do `\w` |
  | `ids-h` | `Rejeitado` volta a levar o id bruto | o marcador aparece no `Rejeitado` | o teste de que o modelo rejeita o registro |
  | `ids-i` | eco na reconsulta | o marcador aparece na saída do `enviar` | o teste das zero requisições |

  O texto exato de cada sintoma, como o pytest o escreve, é fixado ao ver o vermelho e vai para
  `provas/rodar_provas.py`.

  Os alvos de `ids-e` e `ids-g` são a letra acentuada e o prefixo maiúsculo, e não a letra de
  largura total e o sinal de Kelvin: o pytest escreve o valor na saída, e a saída da P1 é
  versionada. Assim nenhum caractere parecido com outro entra em `provas/saidas`. A largura
  total, o Kelvin e o s longo continuam nos testes (CA4).

  Cada camada tem um teste que fica vermelho quando **só ela** sai: `ids-a`, `ids-b` e `ids-c`.
  A coluna do verde mostra que as outras camadas continuam de pé.

  Os 23 mutantes de hoje continuam. Treze patches antigos tocam `planejamento.py` ou
  `envio/orquestracao.py`, que este PR muda: todo patch que deixar de aplicar é regenerado com o
  mesmo bug. A P1 inteira termina com código 0, com 32 mutantes.

  **Revisão final (2026-12-09): 33 mutantes.** O `ids-i` do plano juntava dois bugs: a
  checagem passando o id recusado à `Decisao`, e o `enviar` usando sempre o id do lembrete.
  O alvo dele só provava o segundo: só com o primeiro, a linha do `enviar` continua com o
  `-`. O mutante foi dividido:
  - `ids-i` ficou com o eco no `enviar`, com o alvo e o sintoma da tabela;
  - `ids-j` é o eco na `Decisao`. Alvo:
    `test_checagem.py::test_id_fora_do_formato_nao_planeja_e_nao_repete_o_id`. Sintoma: a
    decisão volta com o id. Continua verde com o mutante: o teste do `enviar` e o das zero
    requisições.
- **P2.** mutmut no container, com `TZ=America/Sao_Paulo`, nos módulos alterados que não precisam
  de banco:
  - entram `asaas/ids.py`, `asaas/erros.py`, `asaas/modelos.py` e `asaas/api.py`;
  - `checagem.py` já estava;
  - `planejamento.py` e `envio/orquestracao.py` precisam do Postgres, que o container não tem.
    Continuam com a P1 e os testes de integração, como hoje.

  Sobrevivente só com justificativa de equivalência. Duas observações:
  - `asaas/api.py` e `asaas/modelos.py` entram no mutmut pela primeira vez. Podem aparecer
    sobreviventes em código antigo; cada um ganha um teste novo (vermelho primeiro, contra o
    mutante aplicado à mão) ou a justificativa;
  - o mutmut só muta funções. Os dois padrões da regex são constantes do módulo e não têm
    mutante; quem os prova é a P1 (`ids-d` a `ids-g`) e os testes de limite.
- **P3.** CI verde do zero.
- **P4.** Nenhuma chamada ao sandbox neste PR; declarado. Os ids medidos são os de
  `provas/saidas/sandbox.txt`.
- **P5.** Nenhum teste pulado.

## Relatório final (descrição do PR), no formato de sempre

1. O que foi feito. 2. Tabela CA1–CA7. 3. P1. 4. P2. 5. CI (P3–P5). 6. VÃOS DECLARADOS, com pelo
menos:
- **a lista de caracteres é uma validação de formato**, e o Asaas recomenda tratar o id como
  valor opaco. Um caractere novo no id rejeita os registros, com falha visível, até o código
  mudar;
- **CHECK de formato no banco:** não existe. O changelog do Asaas pede para revisar campos com
  restrição de caracteres, e isso entra na decisão futura;
- **id de cliente digitado na CLI:** tem a regex própria (`cus_[A-Za-z0-9_]+`, sem limite de
  tamanho) e vai ao banco por parâmetro;
- **linhas antigas no banco com id fora do formato:** a reconsulta recusa a cobrança; os portões
  anteriores a ela e o detalhe `cliente=<id>` continuam mostrando o id lido do banco, com o
  saneamento do PR #4;
- **o `-` no lugar do id:** o operador acha a linha pelo número do lembrete (`enviar`) ou pelo
  `cobranca_interna` (`planejar`);
- **`.`, `..` e vazio** são recusados pela segunda camada. O que o servidor do Asaas faz com
  `%2E%2E`, ou com qualquer caminho codificado, não foi medido (nenhuma chamada nova ao sandbox);
- **a faixa "1 a 9" de uma versão anterior do changelog** não foi lida por mim;
- **o formato do id do cliente não consta** na documentação: a regra do `cus_` vem dos exemplos
  e do id medido;
- **o `InvalidURL` de ponta a ponta** (o comando parar com `erro_inesperado`) é leitura do
  código, não medição;
- **o mutmut não muta as constantes da regex**; a prova delas é a P1;
- **surrogate isolado** vindo do JSON: recusado pelo formato, sem medição de ponta a ponta;
- **texto visível vindo de fora:** continua como decidido no PR #4.

7. O que quebra se estiver errado.

## Git

A spec e o plano vão num commit com push, e o trabalho para até a aprovação do dono. Depois vêm:
- a execução nativa, tarefa por tarefa, com TDD;
- uma revisão final por um revisor novo;
- a suíte completa em ambiente limpo, a P1, o mutmut e o CI verde;
- o push da branch e o PR para `main` com o relatório.

**Sem merge.**
