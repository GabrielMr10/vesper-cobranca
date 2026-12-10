# Spec — Vesper Cobrança: lembrete por e-mail com enviador FALSO

Junta o prompt do dono de 2026-12-09, as respostas às duas rodadas de perguntas do mesmo dia e as
decisões que tomei ao desenhar. Estas estão na seção "Pontos para aprovação" e mudam se o dono
disser. Nada aqui abre conexão de rede: o enviador de e-mail é falso, e nenhum SMTP existe.

## Objetivo

Mandar o lembrete de cobrança também por e-mail, nos mesmos dias do WhatsApp (D-3, D0, D+3), como
um canal independente: falha ou bloqueio num canal não afeta o outro. Texto puro. A autorização é
própria e presa ao **endereço**, como o número no 2.1: se o e-mail do cliente mudar no Asaas
depois da autorização, não envia. O envio continua **falso**: a mensagem é montada inteira, e o
enviador falso só guarda os bytes.

## Regras que continuam valendo

- Relógio injetado, fuso America/Sao_Paulo, nenhum relógio solto; nada de float.
- `empresa_id` em toda tabela, consulta e escrita.
- Falha fechada: na dúvida, não envia.
- Logs e saída só com ids: nunca telefone, e-mail, nome, corpo de mensagem ou segredo.
- Todo `docker compose` com `--env-file` apontando para um arquivo vazio. Nunca rodar comando que
  imprima variáveis de ambiente ou configuração resolvida. O `.env` não é aberto. Para achar um
  programa, `command -v`, nunca `which`.
- Nenhuma chamada ao sandbox e nenhuma conexão de rede.
- Nenhuma conexão de banco aberta durante chamadas de rede.
- Todo caractere invisível ou parecido com outro aparece em código, teste e documento só como
  escape (`\u202e`, `\x1b`).
- Proibido afrouxar CHECK, FK ou teste para algo passar.
- A palavra `token` não aparece em nenhum `.py` de `src`, nem em comentário (guarda de hoje).
- Onde existe `time.tzset`, os testes rodam em Asia/Tokyo (`tests/conftest.py`).

## Decisões do dono (2026-12-09)

Do prompt:
1. O e-mail sai nos mesmos dias do WhatsApp, como canal independente.
2. Texto puro, sem HTML.
3. Autorização própria, presa ao endereço. Reautorizar com outro endereço é um consentimento novo.

Da primeira rodada de perguntas:
- **Módulo novo para o e-mail.** O caminho do WhatsApp não muda. Um teste de paridade roda os
  mesmos cenários nos dois canais e exige o mesmo resultado e o mesmo motivo.
- **O e-mail não tem prévia.** Os testes leem os bytes guardados pelo enviador falso. A prévia do
  WhatsApp fica como está neste PR e vai aos VÃOS com prazo.
- **Apóstrofo fora,** junto com as aspas. A recusa aparece na hora do `autorizar-email`; não é
  silenciosa.
- **Aceitas, como propostas:**
  - (3) o `enviar` roda os dois canais, cada um com a própria proteção contra erro;
  - (4) o endereço comparado é o do banco, gravado na última sincronização, como o telefone no
    2.1;
  - (6) a parte local é comparada exatamente; só o domínio vai para minúsculas;
  - (7) domínio em punycode (`xn--`) é recusado;
  - (8) nome acima de 100 caracteres vira saudação genérica, e "domínio com ponto" é um ponto
    seguido de duas letras;
  - (9) a variável `VESPER_EMAIL_REMETENTE`;
  - (10) o `Date` vem do relógio injetado, e o corpo é UTF-8 em quoted-printable;
  - (11) o texto do opt-out convida a responder, com o processo manual nos VÃOS;
  - (12) a medição dos lembretes de dias anteriores.
- **Ajustes do dono:**
  - (9) a falta de remetente é conferida **antes da reserva**. O lembrete continua disponível, e
    uma execução posterior no mesmo dia, já com o remetente, envia. O remetente passa pela mesma
    validação de endereço;
  - (10) o `Message-ID` existe, e montá-lo não toca em DNS, com teste que falha se o código chamar
    `socket.getfqdn` ou qualquer resolução de nome;
  - (3) a proteção contra erro de cada canal registra só tipo, arquivo, linha e função, como a
    última barreira de hoje, nunca o valor.

Da segunda rodada:
- **`Message-ID` = `<secrets.token_hex(16)@domínio do remetente>`,** sem relógio e sem número do
  processo. O `email.utils.make_msgid` lê `time.time()`, `os.getpid()` e `random.getrandbits`, e
  por isso não é usado. Testes: o formato exato com `fullmatch` (32 hexadecimais minúsculos, `@`,
  o domínio do remetente já validado), dois envios geram ids diferentes, e o teste de DNS.
  **Conflito achado depois (E0), resolvido pelo dono com a opção (a):** a guarda de hoje
  `tests/unit/test_sem_meta.py::test_unico_token_em_src_e_o_header_do_asaas` recusa a palavra
  `token` em qualquer `.py` de `src`, inclusive em comentário. `secrets.token_hex` a reprova.
- **Paridade com tabela de tradução.** Dois motivos do WhatsApp têm o canal no nome. O teste aceita
  exatamente estes dois pares e falha se aparecer um terceiro:
  - `telefone_mudou_desde_autorizacao` corresponde a `email_mudou_desde_autorizacao`;
  - `optout_whatsapp` corresponde a `optout_email`.
- **Ordem dos portões do WhatsApp:** envio anterior, depois autorização e opt-out num portão só
  (a autorização primeiro), depois o resto.
- **A guarda das variáveis lidas** (`tests/unit/test_sem_meta.py`) ganha `VESPER_EMAIL_REMETENTE`
  e continua exigindo o conjunto exato.

## O que existe hoje (medido no `main` `8907430`)

- **Lembretes de e-mail já são planejados.** `regra.etapas_de_hoje` acrescenta `Canal.EMAIL`
  quando o cliente tem e-mail e não pediu opt-out. Por isso o `planejar` grava lembretes de e-mail
  desde o Incremento 1, para todo cliente com e-mail, autorizado ou não.
- **O envio ignora esses lembretes.** `envio/orquestracao.py` lê só os lembretes do canal
  `whatsapp`; os de e-mail ficam em `planejado` para sempre.
- **Na base local,** contando só números:
  - no `vesper_teste` há 1 lembrete de e-mail e 1 de WhatsApp em `planejado`, com data anterior a
    hoje. São sobras da última rodada da suíte;
  - o banco `vesper` não tem tabelas.

  Não há dado real a tratar; o comportamento com lembretes antigos é provado por teste (item 10).
- **Nada grava `optout_email`:** nem a sincronização, nem um comando.
- **"No máximo uma vez por (lembrete, canal)" já vale no banco.** `envios` tem UNIQUE
  (`lembrete_id`), cada lembrete tem um canal só, e a reserva copia o canal do lembrete.
- **O cliente falso dos testes tem e-mail** (`tests/fakes/respostas/cliente.json`, domínio
  `example.com`). Os testes do `enviar` pela linha de comando já têm lembretes de e-mail no banco,
  que hoje não aparecem na saída.
- **Regex do Postgres 17.12** (`en_US.utf8`), medido com `psql` no container do compose:
  - `[a-z]` não casa `\u00e9`, `\u0430` (cirílico), `\u212a` (Kelvin), `\u017f` (s longo) nem
    `\uff41` (largura total);
  - `[0-9]` não casa `\u0661`;
  - `$` não casa antes de um `\n` final;
  - a comparação distingue maiúsculas de minúsculas.

  As faixas são por código de caractere, e o CHECK pode usar as mesmas classes ASCII do Python.

## Escopo

### 1. Endereço de e-mail (`src/vesper_cobranca/envio/endereco.py`, módulo puro)

`endereco_email(valor: object) -> str | None` devolve o endereço normalizado, ou `None` se o valor
não é um endereço aceito. É a única regra de endereço do projeto. Ela vale para:
- o e-mail do cliente lido do banco, no envio e na autorização;
- o e-mail digitado no `autorizar-email`;
- o remetente.

Regra:
- **Tipo.** Valor que não é `str` dá `None`.
- **Padrão.** `fullmatch` de um padrão compilado sem flag (nunca `match`, `$`, `\w`, `\d` nem
  `IGNORECASE`):
  - **parte local:** `[A-Za-z0-9_+-]+(?:\.[A-Za-z0-9_+-]+)*`. São letras ASCII, dígitos e `_`, `+`
    e `-`, com o ponto só entre dois desses: nada de ponto no começo, no fim ou dois seguidos;
  - um `@`;
  - **domínio:** um ou mais rótulos `[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?`, cada um
    seguido de `.`, e no fim um rótulo de 2 a 63 letras, `[A-Za-z]{2,63}`. O domínio precisa de
    pelo menos um ponto (`localhost` não serve), e o último rótulo não tem dígito.
- **Tamanho.** Parte local de até 64 caracteres; endereço de até 254. Depois do padrão, tudo é
  ASCII, e caractere e byte se equivalem.
- **Punycode.** Nenhum rótulo do domínio começa com `xn--`, conferido depois das minúsculas.
- **Resultado.** `parte local + "@" + domínio.lower()`. As minúsculas vêm **depois** do
  `fullmatch`: antes dele, o Kelvin (`\u212a`) viraria `k`.

Dois endereços são o mesmo quando as formas normalizadas são iguais. A parte local é comparada
exatamente: `Maria@example.com` e `maria@example.com` são endereços diferentes.

Recusados. Os testes levam o marcador `Mq7Zx9Kd` (`M` abaixo) para conferir que o valor nunca é
repetido. Todos ficam em `tests/enderecos_externos.py`:

| Caso | Valor (como no código) |
|---|---|
| `cr` | `M@example.com\r` |
| `lf` | `M@example.com\n` |
| `crlf_bcc` | `M@example.com\r\nBcc: outro@example.com` |
| `bcc_sozinho` | `Bcc: M@example.com` |
| `nul` | `M\x00@example.com` |
| `espaco` | `M @example.com` |
| `tab` | `M\t@example.com` |
| `aspas` | `"M"@example.com` |
| `apostrofo` | `M'x@example.com` |
| `comentario` | `M(x)@example.com` |
| `dois_arrobas` | `M@x@example.com` |
| `lista_virgula` | `M@example.com, outro@example.com` |
| `lista_ponto_e_virgula` | `M@example.com;outro@example.com` |
| `nome_de_exibicao` | `Ana <M@example.com>` |
| `angulos` | `<M@example.com>` |
| `ponto_no_fim` | `M@example.com.` |
| `ponto_no_fim_da_parte_local` | `M.@example.com` |
| `ponto_no_comeco` | `.M@example.com` |
| `ponto_duplo` | `M..x@example.com` |
| `sem_ponto_no_dominio` | `M@localhost` |
| `dominio_com_acento` | `M@exempl\u00f3.com` |
| `punycode` | `M@xn--exmplo-bva.com` |
| `punycode_no_meio` | `M@mail.xn--exmplo-bva.com` |
| `local_com_acento` | `M\u00e9@example.com` |
| `arroba_largura_total` | `M\uff20example.com` |
| `cirilico_no_dominio` | `M@ex\u0430mple.com` |
| `cirilico_na_parte_local` | `M\u043e@example.com` |
| `grego` | `M@ex\u03bfmple.com` |
| `kelvin` | `M@\u212aexample.com` |
| `s_longo` | `M\u017f@example.com` |
| `digito_arabe` | `M\u0661@example.com` |
| `letra_largura_total` | `M\uff41@example.com` |
| `rlo` | `M\u202e@example.com` |
| `largura_zero` | `M\u200b@example.com` |
| `ip_literal` | `M@[127.0.0.1]` |
| `tld_numerico` | `M@example.123` |
| `hifen_no_fim_do_rotulo` | `M@exemplo-.com` |
| `hifen_no_comeco_do_rotulo` | `M@-exemplo.com` |
| `rotulo_vazio` | `M@exemplo..com` |
| `percentual` | `M%x@example.com` |
| `exclamacao` | `M!x@example.com` |
| `barra` | `M/x@example.com` |
| `local_65` | `M` seguido de 57 letras `a`, `@example.com` (parte local de 65) |
| `total_255` | parte local de 64 com `M`, `@` e um domínio de 190 caracteres |
| `rotulo_64` | `M@` seguido de 64 letras `a` e `.com` |

Sem marcador possível: o texto vazio, `@`, `M@` e `@example.com`. Valor que não é texto: `None`,
`0`, `True`, uma lista e `b"a@example.com"`.

Aceitos, com a forma normalizada:

| Valor | Normalizado |
|---|---|
| `ana@example.com` | igual |
| `ana.souza@example.com` | igual |
| `ana+cobranca@example.com.br` | igual |
| `ana_souza-1@sub.example.org` | igual |
| `Ana@Example.COM` | `Ana@example.com` |
| `a@b.co` | igual |
| parte local de 64 | igual |
| endereço de 254 (parte local de 64, domínio de 189) | igual |
| rótulo de 63 letras | igual |

### 2. Migração 0004 e o modelo

Migração escrita à mão, `migrations/versions/0004_autorizacao_de_email.py`, com downgrade
testado. Ela acrescenta três colunas a `clientes`:

| Coluna | Tipo | Nulo | Padrão |
|---|---|---|---|
| `autorizado_email` | boolean | não | `false` |
| `autorizado_email_em` | timestamptz | sim | — |
| `autorizado_email_endereco` | text | sim | — |

CHECKs:
- **`ck_clientes_autorizacao_email` (coerência estrita).** `true` exige endereço e data
  preenchidos; `false` exige os dois nulos.
- **`ck_clientes_autorizado_email_endereco_formato`.** O endereço é nulo ou cumpre a mesma regra
  do item 1 na forma **normalizada**, com o domínio já em minúsculas:
  - `char_length` até 254, e `char_length(split_part(endereco, '@', 1))` até 64;
  - a regex `^[A-Za-z0-9_+-]+(\.[A-Za-z0-9_+-]+)*@([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$`;
  - nenhum rótulo do domínio começa com `xn--`: `split_part(endereco, '@', 2) !~ '(^|\.)xn--'`.

  A consequência é que toda saída de `endereco_email` passa no CHECK, e um domínio com maiúscula
  não passa.

O upgrade não tem autorização antiga a revogar, porque as colunas são novas. O downgrade conta as
autorizações de e-mail, registra `migracao_0004_downgrade autorizacoes_email_removidas=<n>` em
WARNING no logger `vesper_cobranca.migracao` e remove os CHECKs e as colunas. Um upgrade depois
disso recria tudo com todos os clientes não autorizados.

`db/modelos.py` ganha as colunas e os CHECKs, no mesmo texto da migração. A sincronização nunca
toca nesses três campos, e um teste prova isso.

### 3. Autorização: `autorizar-email <id>` e `revogar-email <id>`

Módulo novo, `src/vesper_cobranca/autorizacao_email.py`, no desenho de `autorizacao.py`, que não
muda. Ele reaproveita `ClienteNaoEncontrado` e `ResultadoRevogacao`.

- `conferir_cliente_para_autorizar_email(engine, empresa_id, asaas_id)`. Antes de perguntar, o
  cliente existe e o e-mail dele no banco passa em `endereco_email`. Senão: `ClienteNaoEncontrado`
  ou `EmailRecusado(CLIENTE_SEM_EMAIL)`, e nada é perguntado.
- **O endereço é perguntado,** sem eco (`getpass`). Nunca vem na linha de comando, nunca aparece
  na saída nem no log. Sem terminal interativo (entrada redirecionada), sai com código 2 e nada
  muda. Entrada cancelada (EOF, Ctrl+C) também sai com código 2 e nada muda.
- `autorizar_email(engine, empresa_id, asaas_id, email_digitado, agora)` roda numa transação, com
  a linha do cliente lida de novo e travada (`SELECT … FOR UPDATE`):
  - o e-mail do cliente no banco precisa passar em `endereco_email`; senão, `CLIENTE_SEM_EMAIL`;
  - o digitado precisa passar em `endereco_email`; senão, `DIGITADO_INVALIDO`;
  - o digitado normalizado precisa ser igual ao do banco normalizado; senão, `EMAIL_DIFERENTE`;
  - já autorizado com o **mesmo** endereço: mantém a data e devolve `MESMO_ENDERECO`;
  - já autorizado com **outro** endereço: é um consentimento novo, com endereço e data novos, e
    devolve `OUTRO_ENDERECO`;
  - sem autorização anterior: grava endereço e data, e devolve `NOVA`.
  Toda recusa sai com código 2 e não muda nada.
- `revogar_email(engine, empresa_id, asaas_id)` limpa flag, endereço e data.
- **Valores dos motivos de recusa:** `cliente_sem_email_valido`, `email_digitado_invalido` e
  `email_diferente_do_asaas`. `EmailRecusado` traz só o id do Asaas e o motivo, nunca o endereço.
- **Log:** `autorizacao_email_recusada cliente=<id> motivo=<motivo>`,
  `autorizacao_email acao=autorizar cliente=<id> situacao=<situacao>` e
  `autorizacao_email acao=revogar cliente=<id> mudou=<bool>`.

Textos da saída. `{cliente}` é o id e `{quando}` é `AAAA-MM-DD HH:MM (America/Sao_Paulo)`:
- **Pergunta:** `E-mail que o cliente autorizou (não aparece na tela): `
- **Sem terminal:** `autorizar-email pergunta o e-mail e só roda num terminal interativo; o e-mail
  não é aceito por argumento nem por entrada redirecionada. Nada mudou`
- **Cancelada:** `Autorização cancelada. Nada mudou` (o texto de hoje)
- **`CLIENTE_SEM_EMAIL`:** `Cliente {cliente} não tem e-mail aceito para envio no Asaas. Aceitos:
  letras sem acento, dígitos e . _ + - antes do @, e domínio sem acento. Corrija o e-mail no Asaas
  e rode `vesper-cobranca planejar` antes de autorizar. Nada mudou`
- **`DIGITADO_INVALIDO`:** `O e-mail digitado não está no formato aceito: letras sem acento,
  dígitos e . _ + - antes do @, e domínio sem acento. Nada mudou`
- **`EMAIL_DIFERENTE`:** `O e-mail digitado não é o e-mail do cliente {cliente} no Asaas
  (maiúsculas e minúsculas antes do @ contam). Se o Asaas estiver errado, corrija lá e rode
  `vesper-cobranca planejar` antes de autorizar. Nada mudou`
- **`NOVA`:** `Cliente {cliente} autorizado para e-mail em {quando}`
- **`MESMO_ENDERECO`:** `Cliente {cliente} já estava autorizado com este e-mail desde {quando}; nada mudou`
- **`OUTRO_ENDERECO`:** `Cliente {cliente} autorizado para e-mail em {quando}. Atenção: a
  autorização anterior era de outro e-mail e foi substituída`
- **Revogação feita:** `Autorização de e-mail do cliente {cliente} revogada`
- **Revogação sem efeito:** `Cliente {cliente} não estava autorizado para e-mail; nada mudou`

É assim que a recusa do apóstrofo aparece: um cliente com `o'neil@...` no Asaas é recusado já na
conferência, antes da pergunta, com a mensagem de `CLIENTE_SEM_EMAIL`. Um apóstrofo digitado cai
em `DIGITADO_INVALIDO`.

Linha de comando:
- **Formato do id.** O id dos dois comandos segue o formato de hoje (`cus_...`); fora dele é erro
  de uso, sem o valor.
- **Erros de uso.** Nenhum repete o que foi digitado. Há teste parametrizado com um endereço em
  cada posição possível da linha de comando.
- **Leitor injetável.** O leitor do e-mail injetável existe só como parâmetro de `main()`
  (`ler_email`). O ponto de entrada real (`executar`) usa sempre a leitura pelo terminal, e um
  teste prova isso.

### 4. Remetente (`VESPER_EMAIL_REMETENTE`)

- **Leitura.** `ler_configuracao` lê a variável, que é opcional. `Configuracao` ganha
  `email_remetente: str | None`, com `repr=False`. Ausente ou vazia, o campo fica `None`. O valor
  é guardado sem `strip`: um `\n` no fim é um remetente inválido, não um remetente aparado.
- **Validação.** A validação mora no portão puro `portao_remetente`, e não em `ler_configuracao`.
  Remetente ruim nunca para o comando nem o canal de WhatsApp.
- **Na mensagem.** O remetente é a forma normalizada de `endereco_email`, sem nome de exibição.
  O domínio dele vai no `Message-ID`.
- **Sem eco.** O valor nunca aparece em saída, log ou exceção.

### 5. Envio de e-mail: portões e reserva

Módulo novo, `src/vesper_cobranca/envio/orquestracao_email.py`. Ele reaproveita, sem mudar:
- `ForaDaJanela`, `NaoEnviado` e `_concluir`, de `envio/orquestracao.py`;
- `Barrado`, `FORA_DA_JANELA`, `RESERVADO_POR_OUTRA`, `LEMBRETE_MUDOU`,
  `barrado_por_envio_anterior`, `portao_cliente` e `portao_link`, de `envio/portoes.py`;
- `dentro_da_janela`, `decidir_com_checagem` e `validar_parametro`.

Os portões novos são puros e ficam em `src/vesper_cobranca/envio/portoes_email.py`.

Fluxo de `enviar_lembretes_email`:
1. Fora da janela 08:00–20:00 de São Paulo, levanta `ForaDaJanela` antes de tocar no banco ou no
   Asaas.
2. Lê os lembretes de hoje com `canal = 'email'`, `status = 'planejado'` e
   `data_planejada = hoje`, junto com:
   - o cliente: nome, e-mail, autorização, endereço autorizado e opt-out;
   - o envio anterior, se houver.
3. Para cada lembrete, nesta ordem (a do WhatsApp, com o remetente antes da reconsulta):

| # | Portão | Motivo | Detalhe | Falha |
|---|---|---|---|---|
| 1 | envio anterior | `ja_enviado`, `falhou_antes`, `pendente_sem_confirmacao` | como no WhatsApp | não, não, sim |
| 2 | autorização | `nao_autorizado` | — | não |
| 2 | opt-out | `optout_email` | — | não |
| 3 | endereço válido (o e-mail atual do cliente) | `email_invalido` | — | sim |
| 4 | endereço atual = endereço autorizado | `email_mudou_desde_autorizacao` | `cliente=<id Asaas>` | sim |
| 5 | remetente | `remetente_nao_configurado`, `remetente_invalido` | — | sim |
| 6 | reconsulta no Asaas | os da checagem (`paga`, `falha_consulta` …) e `etapa_mudou` | como no WhatsApp | como no WhatsApp |
| 7 | a cobrança ainda é do cliente | `cliente_divergente` | — | sim |
| 8 | link | `link_invalido` | `ausente` ou `fora_do_permitido` | sim |
| 9 | nome | `parametro_invalido` | o de `validar_parametro(1, nome)` | sim |
| 10 | montagem (a segunda conferência do item 6) | `mensagem_invalida` | `remetente`, `destino` ou `assunto` | sim |
| 11 | janela, de novo | `fora_da_janela` | — | sim |
| 12 | reserva | `reservado_por_outra_execucao`, `lembrete_mudou_antes_da_reserva`, `autorizacao_mudou_antes_da_reserva` | detalhes abaixo | não |
| 13 | envio | `falha_no_envio` | o motivo do enviador, ou `erro_inesperado:<tipo>` | sim |

   - **Reconsulta.** Usa `ClienteParaRegra(telefone=None, email=<destino>, optout_whatsapp=True,
     optout_email=False)` e confere que a decisão traz `LembreteDoDia(etapa, Canal.EMAIL)`. Isso é
     `portao_checagem_email`, igual a `portao_checagem` com o canal do e-mail.
   - **Montagem.** A mensagem é montada depois do portão 9 e antes da janela, com o relógio
     injetado (item 6). A segunda conferência da montagem levanta `MensagemRecusada(campo)`, que
     vira o barrado do portão 10, e o canal segue para o próximo lembrete. Qualquer outra exceção
     da montagem sobe para a proteção do canal. Nos dois casos, nada é reservado.
   - **Reserva.** É condicional, como a do WhatsApp: um `INSERT … SELECT` com `FOR SHARE` no
     lembrete e `ON CONFLICT (lembrete_id) DO NOTHING`. Ela só reserva se, lidos de novo:
     - o lembrete ainda é `email`, `planejado` e de hoje;
     - o cliente ainda tem `autorizado_email` verdadeiro e `optout_email` falso;
     - `autorizado_email_endereco` é igual ao destino;
     - `clientes.email` é o mesmo texto lido no início.
   - **Por que não reservou.** Os detalhes de `autorizacao_mudou_antes_da_reserva` são
     `nao_autorizado`, `optout_email`, `endereco_autorizado_mudou` e `email_mudou`.
4. Barrar num portão não grava nada em `envios`.

Relatório: `RelatorioDeEnvioEmail(hoje, enviados, nao_enviados, houve_falha)`. `EnviadoEmail` tem
`lembrete_id`, `cobranca_asaas_id`, `etapa`, `modelo` e `id_provedor`, e não tem prévia.
`NaoEnviado` é o do WhatsApp. Quando a reconsulta recusa o id da cobrança (fora do formato), o id
não aparece no relatório nem no log, como no WhatsApp.

Nome do modelo por etapa (vai em `envios.modelo`, que é NOT NULL): `email_lembrete_vencimento`
(D-3), `email_vencimento_hoje` (D0) e `email_fatura_em_aberto` (D+3).

### 6. Mensagem

Montagem com `email.message.EmailMessage` e `email.policy.SMTP` (linhas em CRLF). Módulos novos:
- `src/vesper_cobranca/envio/modelos_email.py`, com os textos e a regra do nome;
- `src/vesper_cobranca/envio/mensagem_email.py`, com a montagem.

#### Cabeçalhos

Exatamente estes oito, cada um uma vez, e nenhum outro:

| Cabeçalho | Valor |
|---|---|
| `From` | o remetente normalizado, sem nome de exibição |
| `To` | o endereço autorizado, sem nome de exibição |
| `Subject` | o texto fixo da etapa, com o valor e o vencimento formatados por nós |
| `Date` | `email.utils.format_datetime` do instante do relógio injetado, em São Paulo |
| `Message-ID` | `<` + `f"{secrets.randbits(128):032x}"` + `@` + domínio do remetente + `>` (E0, opção (a), aprovada pelo dono) |
| `MIME-Version` | `1.0` |
| `Content-Type` | `text/plain; charset="utf-8"` |
| `Content-Transfer-Encoding` | `quoted-printable` |

Regras dos cabeçalhos:
- **Nenhum texto livre do Asaas entra em cabeçalho.** O nome do cliente nunca entra.
- **Assuntos em ASCII.** O valor (`R$ 1.234,56`, de `formatar_reais`) e o vencimento
  (`dd/mm/aaaa`) são ASCII. Os textos fixos foram escritos sem acento, então o `Subject` não vira
  encoded-word.
- **Dobra de linha.** Um valor grande pode dobrar a linha do `Subject` em CRLF seguido de espaço.
  Isso é dobra legítima, não um cabeçalho novo, e um teste com valor grande confere.
- **Segunda conferência.** A montagem confere de novo que remetente e destino são a própria forma
  normalizada (`endereco_email(x) == x`) e que o assunto é ASCII imprimível. Senão, levanta
  `MensagemRecusada(campo)`, subclasse de `ValueError`, com o nome do campo e sem o valor.
- **Instante sem fuso.** É recusado, como em `dentro_da_janela`.
- **Sem rede.** Nada na montagem chama `socket`. `make_msgid` não aparece em `src`.

#### Corpo

Texto puro em UTF-8, codificado em quoted-printable. Nada de HTML e nada de multipart. O corpo é
montado assim, com uma linha em branco entre os blocos:
1. a saudação;
2. a frase da etapa;
3. a chamada e o link, em duas linhas;
4. o rodapé;
5. a assinatura.

O nome entra só na saudação, por concatenação, depois de todas as substituições. Um nome com
`{{4}}` no texto nunca é trocado.

**Nome** (`escolher_nome(nome) -> str | NomeGenerico`):
1. **Validação do WhatsApp.** `validar_parametro(1, nome)`, a mesma do WhatsApp. Se falhar, o
   portão 9 barra com `parametro_invalido`, como no WhatsApp. Barra quem tem:
   - quebra de linha, tab ou mais de 4 espaços seguidos;
   - caractere de controle, de formatação (bidi, largura zero), surrogate, de uso privado ou não
     atribuído.
2. **Saudação genérica, motivo `longo`.** Nome com mais de 100 caracteres (pontos de código).
3. **Saudação genérica, motivo `parece_link`.** Nome com aparência de link. A busca é feita no
   texto normalizado em NFKC, que traz as formas de largura total para ASCII. Parece link quem
   tem:
   - `://`;
   - `www.`, sem distinguir maiúsculas;
   - `@`;
   - um ponto (`.` ou `\u3002`) com um caractere que não é espaço antes e duas letras logo
     depois, em qualquer alfabeto (`str.isalpha`).

   Assim, `exemplo.com`, `Ana.Paula` e
   `\u043f\u0440\u0438\u043c\u0435\u0440.\u0440\u0444` (um domínio
   cirílico) viram genérico; `J. Silva` e `Maria Ltda.` não.
4. **O nome, como veio.** Fora desses casos.

Quando o nome é trocado, o log registra `envio_email_nome_generico lembrete=<n> motivo=<longo|parece_link>`,
sem o valor.

#### Textos (aprovados pelo dono em 2026-12-09, com o rodapé de três linhas)

`{valor}` vem de `formatar_reais` (ex.: `R$ 1.234,56`), `{vencimento}` é `dd/mm/aaaa` e `{link}`
é o `invoiceUrl` já aprovado pelo `portao_link`. O rodapé e a assinatura são iguais nas três
etapas:

```
Se já pagou, desconsidere esta mensagem.
Nosso link de pagamento é sempre do Asaas. Desconfie de qualquer outro.
Se tiver dúvidas ou não quiser mais receber estes lembretes por e-mail, responda a esta mensagem.

Vesper
```

**D-3, `email_lembrete_vencimento`**

Assunto: `Lembrete: fatura da Vesper de {valor} vence em {vencimento}`

```
Olá, {nome}!

Passando para lembrar que a fatura da Vesper no valor de {valor} vence em {vencimento}.

Você pode pagar por este link:
{link}

Se já pagou, desconsidere esta mensagem.
Nosso link de pagamento é sempre do Asaas. Desconfie de qualquer outro.
Se tiver dúvidas ou não quiser mais receber estes lembretes por e-mail, responda a esta mensagem.

Vesper
```

Saudação genérica: `Olá!`

**D0, `email_vencimento_hoje`**

Assunto: `Sua fatura da Vesper de {valor} vence hoje, {vencimento}`

```
Olá, {nome}!

A fatura da Vesper no valor de {valor} vence hoje, {vencimento}.

Link para pagamento:
{link}

Se já pagou, desconsidere esta mensagem.
Nosso link de pagamento é sempre do Asaas. Desconfie de qualquer outro.
Se tiver dúvidas ou não quiser mais receber estes lembretes por e-mail, responda a esta mensagem.

Vesper
```

Saudação genérica: `Olá!`

**D+3, `email_fatura_em_aberto`**

Assunto: `Fatura da Vesper de {valor} vencida em {vencimento}`

```
Olá, {nome}.

Ainda não identificamos o pagamento da fatura da Vesper no valor de {valor}, que venceu em {vencimento}.

Para pagar, use este link:
{link}

Se já pagou, desconsidere esta mensagem.
Nosso link de pagamento é sempre do Asaas. Desconfie de qualquer outro.
Se tiver dúvidas ou não quiser mais receber estes lembretes por e-mail, responda a esta mensagem.

Vesper
```

Saudação genérica: `Olá.`

Os mesmos textos ficam em `docs/modelos-email.md`, e um teste garante que não divergem do código,
como em `docs/modelos-whatsapp.md`. O teste compara o corpo inteiro de cada etapa, rodapé
incluído, e também o rodapé sozinho, com as três linhas acima.

**O rodapé promete o que o código garante.** A frase "Nosso link de pagamento é sempre do Asaas"
só é verdade porque o `portao_link` aceita apenas os hosts de `HOSTS_DE_FATURA`, que hoje são só
`sandbox.asaas.com`. Um teste confere que todo host em todo valor de `HOSTS_DE_FATURA` é
`asaas.com` ou termina em `.asaas.com`. Se alguém acrescentar ali um host de fora, o teste fica
vermelho, e o rodapé precisa mudar junto.

### 7. Enviador falso de e-mail (`src/vesper_cobranca/envio/enviador_email.py`)

- **`MensagemEmail(remetente, destinatario, dados)`.** Os três campos têm `repr=False`. `dados` são
  os bytes da mensagem inteira (`as_bytes()` com a política SMTP). Remetente e destinatário vão à
  parte porque o envio real precisa deles fora da mensagem.
- **`EnviadorEmail`.** Protocol com `enviar(mensagem: MensagemEmail) -> str`. Se não enviou,
  levanta `FalhaEnviador`, a mesma do WhatsApp.
- **`EnviadorEmailFalso(falhar_quando=None)`.**
  - Guarda toda chamada em `chamadas`, inclusive as que falham.
  - Devolve `falso-email-<n>`.
  - Tem uma trava, como o do WhatsApp.
  - Não abre conexão nem resolve nome.
  - Os testes inspecionam `chamadas[i].dados`.

### 8. `enviar` com os dois canais

- **Enviadores.** O comando `enviar` roda o WhatsApp e depois o e-mail. `main()` ganha
  `enviador_email: EnviadorEmail | None`, e só `EnviadorEmailFalso` exato é aceito; nem subclasse.
  Com qualquer outro enviador, nos dois canais, sai com código 2 antes de tudo, como hoje.
- **Janela no começo.** Fora da janela, o WhatsApp levanta `ForaDaJanela`. O comando sai com
  código 2, com a mensagem de hoje, e o e-mail não roda: a janela é a mesma para os dois.
- **Proteção por canal.** Cada canal roda dentro da própria proteção:
  - `OperationalError` registra `banco_indisponivel canal=<canal> erro=<tipo>` e imprime
    `Banco de dados indisponível no canal <WhatsApp|e-mail>: confira VESPER_DATABASE_URL e se o
    Postgres está no ar`;
  - qualquer outra exceção registra
    `erro_inesperado canal=<canal> tipo=<tipo> arquivo=<arquivo> linha=<n> funcao=<função>`, com
    `local_do_erro`, sem mensagem nem traceback, e imprime
    `Erro inesperado no canal <WhatsApp|e-mail> (<tipo>): canal interrompido; o que já foi enviado
    está registrado na tabela envios`;
  - em ambos os casos, o outro canal roda normalmente.
- **Janela fechada entre os canais.** Se o WhatsApp rodou e a janela fechou antes do e-mail
  começar, o e-mail levanta `ForaDaJanela`. A seção do e-mail imprime
  `Fora da janela de envio (08:00–20:00, America/Sao_Paulo): agora são HH:MM. Nenhum e-mail foi enviado.`
  e a saída é 1.
- **Saída.** O cabeçalho `ENVIO FALSO — nenhuma mensagem saiu`, depois a seção do WhatsApp (a de
  hoje, com prévia), uma linha em branco e a seção do e-mail:

```
Lembretes de e-mail de 2026-03-10 (America/Sao_Paulo)

Enviados
<lembrete> | <cobrança> | <etapa> | <modelo> | <id do provedor>

Não enviados
<lembrete> | <cobrança> | <etapa> | <motivo> | <detalhe>

Resumo: <n> enviados, <n> não enviados
```

  Sem itens, a lista mostra `(nenhum)`, como no WhatsApp. A seção do e-mail não tem prévia,
  endereço nem nome.

Códigos de saída do `enviar`:

| Situação | Código |
|---|---|
| tudo certo nos dois canais, inclusive bloqueios legítimos | 0 |
| falha em qualquer canal: `houve_falha`, erro inesperado ou banco indisponível num canal, janela fechada entre os canais | 1 |
| fora da janela no começo | 2, e nenhum canal roda |
| enviador que não é o falso, em qualquer canal | 2, antes de tudo |

**Testes de hoje que mudam,** conferidos linha a linha pela conferência do construtor. Nenhum
perde asserção; todos continuam exatos:
- **Saída inteira do `enviar`** (`tests/integracao/test_cli_envio.py`):
  `test_saida_lista_enviados_e_nao_enviados_sem_telefone` e `test_saida_sem_lembretes` ganham a
  seção do e-mail no fim.
- **`test_codigo_0_com_bloqueios_legitimos`** compara `linhas[-4:]`, que passam a ser as do
  e-mail. A comparação passa a ser a das linhas da seção do WhatsApp, mais a seção do e-mail
  inteira.
- **`test_codigo_1_quando_o_enviador_falha`** compara `linhas[-1]` com o resumo e passaria por
  coincidência, lendo o resumo do e-mail. Passa a conferir o resumo da seção do WhatsApp e a seção
  do e-mail.
- **Os dois testes do id fora do formato** (`test_cli_envio.py::test_id_fora_do_formato_no_banco_nao_consulta_nem_envia`
  e `test_log_saneado.py::test_id_fora_do_formato_no_banco_nao_chega_ao_log`). Sem mudança,
  ficariam vermelhos:
  - o cliente falso tem e-mail, então o lembrete de e-mail da mesma cobrança para em
    `nao_autorizado`, antes da reconsulta;
  - pelos portões anteriores à reconsulta, o id aparece, como no WhatsApp (VÃO do PR dos ids);
  - o marcador iria para a saída e para o log.

  Decisão E12: nesses testes o cliente é autorizado também para e-mail, com o remetente
  configurado. Assim os dois canais chegam à reconsulta e escondem o id. As listas exatas ganham
  as linhas do e-mail, e `MARCADOR not in` continua valendo para a saída e o log inteiros.
- **`tests/integracao/test_migracao_0003.py::test_downgrade_para_0002_revoga_e_o_upgrade_volta_ao_esquema`**
  compara a lista exata de avisos depois do downgrade para 0002. O caminho agora passa pelo
  downgrade da 0004, e a lista ganha `migracao_0004_downgrade autorizacoes_email_removidas=0`
  antes do aviso da 0003.
- **Sem mudança:** `test_janela_de_ponta_a_ponta` e `test_comando_so_aceita_o_enviador_falso`. Os
  dois só comparam a saída inteira nos casos de código 2, em que o e-mail não roda.

O cliente falso não tem autorização de e-mail, então os lembretes de e-mail dos testes de saída
saem como `nao_autorizado`, e os códigos de saída não mudam. A mensagem de erro inesperado do
`enviar` passa a ser a da proteção por canal; o teste que a conferir muda junto.

### 9. Logs e saída

Só ids, nunca endereço, nome, corpo ou remetente. Eventos novos:
- `envio_email_registrado lembrete=<n> modelo=<m> id_provedor=<id>`
- `envio_email_nao_realizado lembrete=<n> cobranca=<id> motivo=<m> detalhe=<d>`
- `envio_email_concluido hoje=<data> enviados=<n> nao_enviados=<n> falha=<bool>`
- `envio_email_nome_generico lembrete=<n> motivo=<longo|parece_link>`
- e os da autorização (item 3).

Exceções novas (`EmailRecusado`, `MensagemRecusada`) não recebem o valor.

### 10. Lembretes de e-mail de dias anteriores

O planejamento cria lembretes de e-mail desde o Incremento 1. Os de dias anteriores ficam em
`planejado` e continuam assim:
- o envio lê só `data_planejada = hoje`;
- nada é enviado com atraso;
- nada muda de status;
- nada entra no relatório.

Um teste de integração com lembretes de e-mail de ontem e de anteontem, de cliente autorizado,
prova isso. A medição da base local está em "O que existe hoje".

## Fora de escopo (vai aos VÃOS)

- provedor real de e-mail e qualquer SMTP;
- SPF, DKIM e DMARC;
- subdomínio de envio;
- processar a resposta e o descadastro;
- domínio internacionalizado;
- mudanças no caminho do WhatsApp (nenhum arquivo do envio de WhatsApp muda, salvo a linha de
  comando, item 8).

Se algo disso parecer necessário: parar e perguntar.

## Pontos para aprovação (decididos por mim ao desenhar; mudam se o dono disser)

- **E0. Como gerar os 32 hexadecimais do `Message-ID` (decidido pelo dono: opção (a)).** A decisão foi
  `secrets.token_hex(16)`, mas a guarda de hoje recusa a palavra `token` em `src`. As saídas:
  - **(a), recomendada:** `f"{secrets.randbits(128):032x}"`. São os mesmos 128 bits do mesmo
    gerador do módulo `secrets` e o mesmo formato (32 hexadecimais minúsculos, com zeros à
    esquerda), sem relógio e sem número do processo. A guarda fica como está. Os testes não
    mudam: formato exato com `fullmatch`, ids diferentes e o teste de DNS;
  - **(b):** manter `secrets.token_hex(16)` e abrir na guarda uma exceção exata para esse nome.
    É afrouxar uma guarda, então não faço sem a sua palavra.

  O plano segue (a). Se o dono escolher (b), muda só a linha do `Message-ID` e a guarda.
- **E1. Onde o remetente é conferido.** Na resposta anterior eu disse "uma vez, no começo do canal
  de e-mail". Proponho outra coisa: o remetente é lido uma vez no começo e conferido **em cada
  lembrete, depois dos portões do endereço** (portão 5), ainda antes da reconsulta e da reserva.
  Motivo:
  - o `planejar` cria lembrete de e-mail para todo cliente com e-mail, autorizado ou não;
  - com a conferência no começo, todo `enviar` sem remetente sairia com 1, mesmo sem nenhum
    cliente autorizado para e-mail;
  - assim, só quem receberia de fato fica com `remetente_*` (saída 1); o resto continua
    `nao_autorizado` (saída 0);
  - os testes de saída do `enviar` mantêm os códigos.

  Continua valendo o que o dono pediu: nada é consultado no Asaas, nada é reservado, e uma
  execução posterior, já com o remetente, envia.
- **E2. Remetente sem `strip`.** Vazio é não configurado. Um `\n` no fim é inválido. Remetente
  ruim nunca para o comando nem o WhatsApp.
- **E3. Assuntos sem acento,** para o `Subject` sair em ASCII puro e os bytes serem conferíveis
  sem decodificar encoded-word.
- **E4. A regra do nome do item 6.** A medida é em pontos de código, e a busca de link usa NFKC e
  `str.isalpha` nas duas letras depois do ponto. Essa busca serve só para **recusar**: alargá-la
  só troca mais nomes pela saudação genérica.
- **E5. O domínio exige pelo menos um ponto,** e o último rótulo é de letras: recusa `localhost`,
  IP e TLD numérico.
- **E6. Os textos da linha de comando dos itens 3 e 8 e a regra da janela que fecha entre os
  canais** (saída 1).
- **E7. Os detalhes da reserva do e-mail:** `endereco_autorizado_mudou` e `email_mudou`.
- **E8. Os nomes dos modelos,** o id `falso-email-<n>` e a assinatura `Vesper` no fim do corpo.
- **E9. O downgrade da 0004 remove as colunas e informa a quantidade.** Um upgrade seguinte começa
  sem nenhuma autorização de e-mail.
- **E10. A montagem confere de novo os endereços e o assunto** e levanta `MensagemRecusada`
  (subclasse de `ValueError`) sem o valor: é a defesa em profundidade contra injeção de cabeçalho.
  Medido no Python 3.13 do projeto: a biblioteca `email` recusa sozinha CR ou LF no meio de um
  cabeçalho, mas aceita uma lista (`a@example.com, b@example.com` vira dois destinatários) e um
  LF no fim, que entra no `To` como palavra codificada e estraga o endereço. Os dois só são pegos
  por esta conferência. No envio, a recusa vira `mensagem_invalida` (E13).
- **E11. A guarda de rede.** `src` não importa `smtplib`, `socket`, `imaplib` nem `poplib`, e não
  usa `make_msgid`. Um teste lê a AST, como as guardas de hoje.
- **E12. Os dois testes do id fora do formato** (item 8) ganham a autorização de e-mail e o
  remetente, e não um cliente sem e-mail. Assim a garantia de que o id não é repetido passa a
  valer para os dois canais, e as listas exatas ganham as linhas do e-mail. A outra saída, tirar
  o e-mail do cliente nesses testes, deixaria o canal de e-mail sem essa prova.
- **E13. Montagem recusada vira barrado,** `mensagem_invalida`, com o campo no detalhe, e o canal
  segue para o próximo lembrete. A segunda conferência só dispara por um bug nosso, porque os
  portões 3 a 5 já entregam a forma normalizada. Mesmo assim, um lembrete ruim não interrompe os
  outros.

## Critérios de aceite (todos com evidência)

- **CA1 (endereço).** Cada caso da tabela de recusados dá `None`, e os sem marcador e os que não
  são texto também. Cada aceito dá a forma normalizada da tabela. O `kelvin` não vira `k`.
- **CA2 (migração).** Testes da migração e do CHECK:
  - inserção direta de endereço fora da forma normalizada é recusada pelo CHECK. Os casos:
    domínio com maiúscula, `a..b@example.com`, `punycode`, `local_65`, `total_255`, `lf`,
    `local_com_acento`, `cirilico_no_dominio` e `kelvin`;
  - estados incoerentes são recusados e os coerentes aceitos;
  - o downgrade para 0003 remove as colunas, informa a quantidade e nenhuma autorização sobrevive
    ao upgrade seguinte;
  - a sincronização não toca nos três campos.
- **CA3 (autorização).**
  - **Autorizar:** `NOVA`, `MESMO_ENDERECO` (data mantida) e `OUTRO_ENDERECO` (endereço e data
    novos).
  - **Recusas:** cada motivo de recusa, com código 2 e nada mudando.
  - **Antes da pergunta:** cliente inexistente ou sem e-mail aceito não chega à pergunta. Um
    cliente com apóstrofo no e-mail recebe a mensagem de `CLIENTE_SEM_EMAIL`.
  - **Leitura:** sem terminal sai com código 2, e a entrada cancelada também.
  - **E-mail mudou enquanto o operador digitava:** comparado com o novo.
  - **Revogar:** limpa os três campos.
  - **Sem eco:** o marcador nunca aparece na saída, no log, nas exceções nem no banco.
  - **Erros de uso:** com um endereço em cada posição da linha de comando, ele não aparece.
  - **Leitor:** o `executar` usa a leitura do terminal.
- **CA4 (portões e reserva do envio).**
  - **Portões:** para cada portão da tabela do item 5, o motivo, o detalhe e a falha da tabela,
    nada gravado em `envios` e o enviador não chamado.
  - **E-mail trocado no Asaas depois da autorização:** não envia, com
    `email_mudou_desde_autorizacao | cliente=cus_1` e saída 1. Reautorizado com o endereço novo,
    volta a enviar.
  - **Corridas:** cada uma com o detalhe certo e sem enviar:
    - reautorizado com outro endereço durante a execução;
    - o e-mail muda durante a execução;
    - o endereço autorizado muda e o e-mail volta;
    - o lembrete é cancelado entre a seleção e a reserva;
    - outra execução reserva primeiro.
  - **No máximo uma vez:** a reexecução não reenvia (`ja_enviado`), e o `pendente` deixado por
    queda não é reenviado.
  - **Janela:** no começo, nada é consultado; fechando no meio, `fora_da_janela`.
- **CA5 (remetente).**
  - **Ausente ou inválido:** os lembretes de quem receberia saem `remetente_nao_configurado` ou
    `remetente_invalido`, com saída 1. Nada é gravado em `envios`, nenhuma requisição sai para o
    Asaas, e o WhatsApp roda igual.
  - **Inválidos testados:** os casos `crlf_bcc`, `lista_virgula`, `nome_de_exibicao` e `lf` da
    tabela, e um domínio sem ponto.
  - **Depois, no mesmo dia, com o remetente:** os mesmos lembretes são enviados.
  - **Domínio em maiúsculas:** o remetente sai normalizado no `From` e no `Message-ID`.
- **CA6 (mensagem, nos bytes de `chamadas[i].dados`).** Lida de volta com
  `email.message_from_bytes(..., policy=email.policy.default)` e também nos bytes crus:
  - **Cabeçalhos:** exatamente os oito do item 6, cada um uma vez.
  - **`From` e `To`:** os endereços puros.
  - **`Subject`:** exato por etapa.
  - **`Date`:** exatamente o instante do relógio injetado, em `-0300`.
  - **`Message-ID`:**
    - casa com `fullmatch` em `<[0-9a-f]{32}@` + domínio do remetente + `>`;
    - dois envios dão ids diferentes;
    - com `socket.getfqdn`, `gethostname`, `gethostbyname`, `gethostbyname_ex`, `gethostbyaddr`,
      `getaddrinfo` e `getnameinfo` trocados por funções que falham, a montagem passa sem chamar
      nenhuma.
  - **Corpo:** `text/plain`, `utf-8`, `quoted-printable`, sem multipart e sem HTML; decodificado,
    é exatamente o texto da etapa, com o nome ou com a saudação genérica.
  - **Valor grande:** dobra o `Subject` e continua com oito cabeçalhos.
- **CA7 (injeção de cabeçalho).** Nenhum cabeçalho extra aparece nos bytes, e nenhum `Bcc`, `Cc`
  ou `Reply-To`, em nenhum destes casos:
  - CR, LF, `\r\nBcc:` e `Bcc:` no e-mail do Asaas: recusado, `email_invalido`;
  - os mesmos no e-mail digitado: `DIGITADO_INVALIDO`;
  - os mesmos no remetente: `remetente_invalido`;
  - os mesmos no nome: barrado ou trocado pela saudação genérica;
  - os mesmos em qualquer valor que chegue perto de cabeçalho, inclusive a montagem chamada
    direto: `MensagemRecusada` sem o valor. No envio, isso é `mensagem_invalida`, e os outros
    lembretes seguem.
- **CA8 (nome).**
  - **Saudação genérica, `parece_link`, com log sem o valor:**
    - URLs em várias formas: `https://`, `http://`, `www.` maiúsculo e minúsculo, domínio puro e
      domínio com subdomínio;
    - um e-mail;
    - largura total (`\uff57\uff57\uff57\uff0e…`);
    - ponto ideográfico (`\u3002`);
    - domínio cirílico.
  - **Barrado, `parametro_invalido`:** bidi, controle, largura zero e quebra de linha.
  - **Tamanho:** 100 caracteres passam; 101 e um nome enorme (10.000) viram genérico, `longo`.
  - **Nomes legítimos:** os de `tests/textos_externos.py::LEGITIMOS` saem iguais.
- **CA9 (canais independentes).** Pela linha de comando:
  - falha do enviador de WhatsApp: o e-mail é enviado, saída 1;
  - bloqueio no WhatsApp (telefone inválido): o e-mail é enviado;
  - erro inesperado no canal de WhatsApp: o e-mail é enviado, com a linha da proteção e saída 1;
  - e o contrário: com falha, bloqueio ou erro inesperado no e-mail, o WhatsApp é enviado e
    registrado, e a seção dele aparece.
- **CA10 (logs e saída).** Com o marcador nos valores ruins (endereço do Asaas, digitado,
  remetente e nome), ele não aparece:
  - no terminal;
  - no log, nas linhas do handler real e nos argumentos dos registros;
  - em `str`, `repr` e `args` das exceções;
  - no `NaoEnviado`;
  - nas tabelas `clientes` e `envios` (para o digitado).

  O endereço bom do cliente e o remetente também não aparecem no log nem no terminal.
- **CA11 (lembretes antigos).** Os de ontem e anteontem, de cliente autorizado: não são lidos nem
  enviados, continuam `planejado` e não aparecem no relatório.
- **CA12 (paridade).** Cenários rodados no WhatsApp e no e-mail com o mesmo banco:
  - feliz;
  - fora da janela no começo (as duas funções levantam `ForaDaJanela`);
  - fora da janela no meio;
  - sem autorização;
  - opt-out;
  - contato diferente do autorizado;
  - reconsulta falhando;
  - cobrança paga;
  - envio anterior;
  - reserva feita por outra execução.

  Os dois canais dão o mesmo resultado (enviado ou não), o mesmo motivo depois da tabela de
  tradução, o mesmo detalhe, a mesma falha e o mesmo `houve_falha`. A tabela tem exatamente os
  dois pares.
- **CA13 (WhatsApp sem mudança).**
  `git diff main -- src/vesper_cobranca/envio/orquestracao.py src/vesper_cobranca/envio/portoes.py src/vesper_cobranca/envio/enviador.py src/vesper_cobranca/envio/modelos.py src/vesper_cobranca/autorizacao.py`
  sai vazio. Todo teste de WhatsApp de hoje continua verde. Só mudam os testes de hoje listados no
  item 8, e só para acrescentar o que o canal de e-mail e a 0004 trazem.
- **CA14 (guardas).** A guarda de rede (E11) e a das variáveis lidas, com
  `VESPER_EMAIL_REMETENTE`. A guarda do relógio solto passa nos módulos novos.

## Provas exigidas

- **P1.** Mutação manual: com cada bug, o alvo fica vermelho por asserção e mostra o sintoma
  declarado; sem o bug, fica verde. Quarenta e um mutantes novos, `email-a` a `email-ao`. O texto exato
  de cada sintoma, como o pytest o escreve, é fixado ao ver o vermelho e vai para
  `provas/rodar_provas.py`.

  | Mutante | Bug | Sintoma |
  |---|---|---|
  | `email-a-match-com-cifrao` | `match` com `$` no lugar de `fullmatch` | `lf` aceito |
  | `email-b-w-na-parte-local` | `\w` na classe da parte local | `local_com_acento` aceito |
  | `email-c-ignorecase` | `IGNORECASE` no padrão | `kelvin` aceito, de volta com `k` |
  | `email-d-local-65` | limite da parte local 65 | `local_65` aceito |
  | `email-e-total-255` | limite total 255 | `total_255` aceito |
  | `email-f-aceita-punycode` | sem a recusa de `xn--` | `punycode` aceito |
  | `email-g-dominio-sem-minusculas` | domínio sem `lower()` | `Ana@Example.COM` volta igual |
  | `email-h-ponto-solto` | ponto dentro da classe da parte local | `ponto_duplo` aceito |
  | `email-i-sem-check-de-formato` | a 0004 sem o CHECK de formato | inserção direta com domínio maiúsculo aceita |
  | `email-j-check-de-coerencia-frouxo` | coerência sem o endereço | flag verdadeira com endereço nulo aceita |
  | `email-k-autoriza-sem-comparar` | autorizar não compara com o e-mail do banco | outro endereço autorizado |
  | `email-l-reautorizacao-mantem-o-antigo` | outro endereço mantém endereço e data | consentimento novo não grava |
  | `email-m-sem-releitura` | autorizar compara com o e-mail lido antes da pergunta | e-mail que mudou durante a digitação é autorizado |
  | `email-n-sem-autorizacao` | nenhuma conferência de autorização, nem no portão nem na reserva | não autorizado recebe |
  | `email-o-optout-ignorado` | opt-out ignorado no portão e na reserva | quem pediu opt-out recebe |
  | `email-p-sem-conferencia-do-endereco` | sem o portão 4 e sem a conferência na reserva | endereço trocado no Asaas recebe |
  | `email-q-reserva-sem-endereco-autorizado` | reserva sem `autorizado_email_endereco = destino` | mensagem para endereço que já não é o autorizado |
  | `email-r-reserva-sem-email-lido` | reserva sem `clientes.email = lido` | mensagem para o endereço antigo |
  | `email-s-reconsulta-ignorada` | o resultado da reconsulta é ignorado (sem `portao_checagem_email`) | quem pagou recebe |
  | `email-t-checagem-do-whatsapp` | `portao_checagem_email` procura o lembrete de WhatsApp | autorizado não recebe (`etapa_mudou`) |
  | `email-u-sem-janela-no-comeco` | sem a janela no começo | envia às 21h |
  | `email-v-sem-janela-antes-da-reserva` | sem a segunda conferência da janela | envia depois das 20h |
  | `email-w-reserva-sem-status` | reserva sem `status = planejado` | lembrete cancelado é enviado |
  | `email-x-reserva-sem-on-conflict` | reserva sem `ON CONFLICT DO NOTHING` | a corrida vira erro, não `reservado_por_outra_execucao` |
  | `email-y-sem-envio-anterior` | sem `barrado_por_envio_anterior` | `pendente` sai sem falha |
  | `email-z-lembrete-de-outro-dia` | leitura sem `data_planejada = hoje` | o lembrete de ontem entra no relatório e é reconsultado no Asaas |
  | `email-aa-remetente-depois-da-reserva` | remetente conferido depois da reserva | o lembrete é consumido e a execução seguinte não envia |
  | `email-ab-remetente-sem-validacao` | remetente sem validação | sai `mensagem_invalida` (a segunda conferência pega) no lugar de `remetente_invalido` |
  | `email-ac-link-sem-validacao` | sem `portao_link` | link de outro host no corpo |
  | `email-ad-nome-sem-validacao` | sem `validar_parametro` no nome | caractere proibido no corpo |
  | `email-ae-nome-com-cara-de-link` | sem a busca de link | URL no corpo |
  | `email-af-nome-sem-limite` | sem o limite de 100 | nome de 101 no corpo |
  | `email-ag-nome-no-assunto` | nome no `Subject` | `Subject` diferente do fixo |
  | `email-ah-nome-no-to` | `To` com nome de exibição | `To` com o nome |
  | `email-ai-message-id-com-make-msgid` | `make_msgid()` sem domínio | `socket.getfqdn` chamado |
  | `email-aj-message-id-fixo` | token fixo | dois envios com o mesmo id |
  | `email-ak-date-sem-o-relogio` | `formatdate()` sem o instante | `Date` diferente do relógio injetado |
  | `email-al-html` | `subtype="html"` | `Content-Type` `text/html` |
  | `email-am-endereco-no-log` | log com o destino | endereço no log |
  | `email-an-canais-sem-protecao` | `enviar` sem a proteção por canal | erro no WhatsApp impede o e-mail, e erro no e-mail some com a seção do WhatsApp |
  | `email-ao-montagem-sem-segunda-conferencia` | `montar_mensagem` sem a segunda conferência | a montagem chamada direto aceita um `To` com dois endereços |

  Sobre `email-s` e `email-z`, como a conferência do construtor mostrou:
  - **`email-s`:** tirar a chamada da reconsulta inteira não manda nada. Sem ela não há
    `invoiceUrl`, e o lembrete cai em `link_invalido | ausente`, como no `envio-ca3-sem-consulta`
    do WhatsApp. O bug que entrega para quem pagou é ignorar o resultado.
  - **`email-z`:** sem o filtro do dia, o lembrete de ontem não chega a ser enviado, porque a
    reserva confere o dia e a reconsulta recalcula a etapa. O sintoma alcançável é ele aparecer
    no relatório e gerar consulta ao Asaas, o que a CA11 proíbe.

  Regras dos alvos:
  - **Nenhum caractere parecido com outro nas saídas.** Os alvos de validação usam a letra
    acentuada e o Kelvin, e guardam o resultado numa variável antes do `assert`. Assim o valor de
    entrada não vai para a saída do pytest, que é versionada. O pytest mostra controle e bidi como
    escape.
  - **Camadas.** Os mutantes que tiram portão e reserva juntos (`email-n`, `email-o`, `email-p`)
    mostram o bug de não chamar; os que tiram só a reserva (`email-q`, `email-r`, `email-w`,
    `email-x`) são vermelhos num teste de corrida. Os testes unitários dos portões continuam
    verdes com eles.
  - **Patches antigos.** Os 64 mutantes de hoje continuam. Todo patch antigo que deixar de aplicar
    (os de `cli.py` e dos testes do `enviar` são os candidatos) é regenerado com o mesmo bug, com
    a linha antiga e a nova lado a lado no relatório. A P1 inteira termina com código 0, com 105
    mutantes.
  - **`ids-i` e `ids-j` mantêm o mesmo alvo e o mesmo sintoma depois do E12** (condição do dono,
    mostrada no relatório):
    - `ids-i`: alvo
      `test_cli_envio.py::test_id_fora_do_formato_no_banco_nao_consulta_nem_envia[barra]`, sintoma
      `| pay_Mq7Zx9Kd/x | D0 | id_fora_do_formato | -' != '`. A asserção da linha do lembrete de
      WhatsApp fica igual e em primeiro lugar no teste, e a do lembrete de e-mail vem numa
      asserção separada, depois. O patch mexe só em `orquestracao.py`, que não muda (CA13).
    - `ids-j`: alvo `tests/unit/test_checagem.py::test_id_fora_do_formato_nao_planeja_e_nao_repete_o_id`,
      que o E12 não toca, sintoma `asaas_id: 'pay_Mq7Zx9Kd/x' != None`. O verde com o mutante
      continua sendo o alvo do `ids-i`. Por isso o canal de e-mail esconde o id pelo motivo
      `id_fora_do_formato`, como o WhatsApp, e não pelo id que volta na decisão: com a checagem
      repetindo o id, a linha do e-mail continua com o `-`.
    - O relatório mostra, para os dois, o alvo, o sintoma e os verdes antes e depois, lado a lado.
- **P2.** mutmut no container, com `TZ=America/Sao_Paulo`, nos módulos novos que não precisam de
  banco:
  - entram `envio/endereco.py`, `envio/modelos_email.py`, `envio/mensagem_email.py`,
    `envio/portoes_email.py` e `envio/enviador_email.py`;
  - `autorizacao_email.py` e `envio/orquestracao_email.py` precisam do Postgres e ficam com a P1 e
    os testes de integração, como os do WhatsApp.

  Sobrevivente só com justificativa de equivalência. O mutmut só muta funções: o padrão do
  endereço é constante do módulo e é provado pela P1 (`email-a` a `email-h`).
- **P3.** CI verde do zero.
- **P4.** Nenhuma chamada ao sandbox e nenhuma conexão de rede neste PR; declarado.
- **P5.** Nenhum teste pulado.

## Relatório final (descrição do PR), no formato de sempre

1. O que foi feito.
2. Tabela CA1–CA14.
3. P1, com os patches antigos regenerados lado a lado.
4. P2.
5. CI (P3–P5).
6. VÃOS DECLARADOS, com pelo menos:
   - **fora de escopo:** provedor real, SMTP, SPF, DKIM, DMARC, subdomínio de envio, resposta,
     descadastro e domínio internacionalizado;
   - **o opt-out é manual:** alguém lê a caixa do remetente e roda `revogar-email`. Nada grava
     `optout_email`, e a linha "responda a esta mensagem" só funciona com essa caixa lida;
   - **prévia do WhatsApp, com prazo:** ela imprime nome e link do cliente; em produção a saída
     vira log, então ela sai ou fica desligada por padrão **antes do envio real**;
   - **troca entre o `planejar` e o `enviar`:** o endereço comparado é o do banco, da última
     sincronização. Uma troca no Asaas nesse intervalo só é vista no `planejar` seguinte, como o
     telefone no 2.1;
   - **a parte local é comparada exatamente:** `Maria@` e `maria@` são diferentes, e a recusa
     aparece no `autorizar-email`;
   - **endereços legítimos recusados:** com apóstrofo, aspas ou outro caractere fora de
     `A-Z a-z 0-9 . _ + -`, com domínio internacionalizado ou sem ponto. A recusa aparece no
     `autorizar-email`;
   - **o `FOR UPDATE` da autorização** não tem teste de concorrência, só o da releitura, como no
     2.1;
   - **o `Message-ID`** é aleatório e não é guardado no banco;
   - **a busca de link no nome** troca nomes como `Ana.Paula` pela saudação genérica, e o limite
     de 100 é em pontos de código, não em grafemas;
   - **lembretes de e-mail sem autorização** aparecem todo dia no `enviar` como `nao_autorizado`;
   - **nenhum histórico de consentimento.**
7. O que quebra se estiver errado.

## Git

A spec e o plano vão num commit com push na branch `feat/email-falso`, e o trabalho para até a
aprovação do dono. Depois vêm:
- TDD tarefa por tarefa;
- uma revisão final por um revisor novo;
- a verificação do zero, a P1, o mutmut e o CI verde;
- o push e o PR para `main` com o relatório.

**Sem merge.**
