# Segurança — PR A: nenhum texto vindo de fora chega cru ao terminal, ao log ou ao WhatsApp

Data: 2026-12-08. Branch `feat/seguranca-texto-externo`, a partir da main `b0e277f` (o PR #3 já
entrou). Um PR para `main`, **sem merge**. O PR B (CI e dependências) vem depois do merge deste,
com spec e plano próprios.

## Objetivo

Achado da revisão independente, medido: `_texto()` em `cli.py` só junta espaços. Um nome do Asaas
como `"Guto\x1b[2J\x1b]0;x\x07 ‮LTDA"` chega intacto à saída:
- o ESC com `[2J` limpa a tela;
- o OSC terminado em BEL troca o título do terminal;
- o U+202E inverte a direção do texto que vem depois.

Este PR fecha isso no terminal, no log e nos parâmetros do WhatsApp. Também fecha parte do M5 do
PR #2: o parâmetro com caractere de controle e o corpo longo demais.

## Regras que continuam valendo

Todas as dos incrementos anteriores:
- relógio injetado, fuso de São Paulo, nenhum `float`, `empresa_id` em toda consulta, falha fechada;
- log e saída sem telefone, e-mail ou segredo;
- `docker compose` sempre com `--env-file` vazio; nunca imprimir variáveis de ambiente nem
  configuração resolvida; não abrir o `.env`;
- o fuso dos testes continua forçado (Asia/Tokyo onde existe `time.tzset`);
- proibido afrouxar CHECK, FK ou teste para algo passar.

O envio continua **FALSO**. Nada de produção, Meta ou e-mail.

## Escopo

1. **Módulo puro de saneamento** (`src/vesper_cobranca/saneamento.py`):
   - barra os caracteres das categorias Unicode **Cc** (controle), **Cf** (formatação: inversão de
     direção, largura zero, BOM, tags), **Cs** (surrogate), **Co** (uso privado) e **Cn** (não
     atribuído);
   - junta os espaços;
   - acentos, ç e emoji simples continuam iguais.
2. **Terminal:** todo texto externo impresso por `planejar`, `enviar`, `autorizar-whatsapp` e
   `revogar-whatsapp` passa por ele (nome, ids e qualquer valor vindo do Asaas ou do banco).
3. **Log:** todo valor externo em linha de log passa por ele.
4. **WhatsApp:**
   - um parâmetro com caractere barrado é `parametro_invalido`;
   - um corpo montado acima de 1024 não envia, com motivo próprio, conferido **antes** da reserva.

## Fora de escopo

- **Sanear na entrada.** A sincronização continua gravando o texto como o Asaas mandou; o
  saneamento é na saída, e o WhatsApp recusa em vez de alterar.
- **Achado medido, para decisão do dono.** Um id de cobrança vindo do Asaas com caractere de
  controle ASCII (ESC, BEL) vai para a URL da reconsulta (`payments/{id}`).
  - O httpx levanta `InvalidURL` (medido) e `ApiAsaas._get` só trata `TimeoutException` e
    `TransportError`. Pelo código, o `planejar` para com `erro_inesperado` (saída 1).
  - Um id com `/` ou `?` mudaria o caminho ou a consulta da reconsulta (não medido).
  - Nada disso imprime texto cru, então o CA1 vale. A correção natural é validar o formato do id
    na sincronização, rejeitando o registro. Fica para um PR próprio, ou entra neste se o dono
    pedir.
- **Surrogate isolado vindo do JSON do Asaas (Cs).** O Postgres não guarda; o comportamento da
  sincronização com ele não foi medido.
- Envio real, Meta, e-mail, produção e o PR B.

## Decisões do dono (2026-12-08)

- **Categorias barradas:** Cc, Cf, Cs, Co e Cn (reforço A7), pela tabela do Python 3.13, que é o
  Unicode 15.1 (medido: `unicodedata.unidata_version == "15.1.0"`).
- **Nada é removido em silêncio** (reforço A3):
  - **terminal:** cada caractere barrado vira `?`;
  - **log:** cada caractere barrado vira o escape do Python:
    - `\uXXXX` (4 dígitos hexadecimais, minúsculos) até U+FFFF, por exemplo `\u001b` e `‮`;
    - `\UXXXXXXXX` (8 dígitos) acima, por exemplo `\U000e0067`.

    A tentativa fica visível, as palavras não se juntam, e uma linha de log nunca vira duas.
- **Duas camadas** (A3):
  - **camada do valor:** todo valor externo passa por `para_terminal` ou `para_log`, que marcam o
    caractere barrado e depois juntam os espaços (`" ".join(texto.split())`). O espaço não
    separável, U+2028 e U+2029 viram um espaço comum (A4);
  - **guarda da linha:** toda linha escrita no terminal e toda linha de log passa de novo pela
    marcação, sem juntar espaços. Assim um valor que alguém esqueça de sanear no futuro também
    não sai cru;
  - **terminal:** `cli.py` escreve só por um ponto, `_escrever(destino, linha)`. Um teste lê o
    `cli.py` pela AST e falha se houver `print` ou `.write` fora dele;
  - **log:** `configurar_log` passa a montar o próprio handler (no lugar do `basicConfig`), com o
    formatador `FormatoDeLogSaneado`. O formatador saneia uma **cópia** do registro: cada argumento
    texto passa por `para_log`, e a linha formatada inteira por `escapar_para_log`. Isso cobre
    todas as chamadas de log de hoje (`log.info`, `log.warning`, `log.error`, `log.log`) e as
    futuras.
- **Emoji composto** (A1, regra estrita): o ZWJ (U+200D) e as tags das bandeiras de subdivisão
  (U+E0020–U+E007F) são Cf.
  - No terminal, 👩‍💻 sai como `👩?💻`.
  - No WhatsApp, um nome com esses emojis é `parametro_invalido` e o cliente não recebe.
  - Vai aos VÃOS.
- **Parâmetro do WhatsApp:** um caractere barrado é `parametro_invalido`, com o detalhe
  `{{n}} contém caractere proibido U+XXXX`. O detalhe traz o código do primeiro caractere barrado,
  nunca o valor. As checagens de hoje (vazio, quebra de linha, tab, mais de 4 espaços) vêm antes e
  mantêm as mensagens.
- **Corpo montado** (A2):
  - o corpo é o texto do modelo com os parâmetros trocados (`renderizar`);
  - acima de **1024 unidades UTF-16** (um caractere acima de U+FFFF, como a maioria dos emoji,
    conta 2) o motivo é `corpo_acima_do_limite`, com o detalhe `<tamanho> de 1024`;
  - é falha (saída 1), conferida depois dos parâmetros e antes da reconferência da janela e da
    reserva;
  - **regra assumida.** As páginas oficiais lidas em 2026-12-08 não confirmam:
    - a referência de mensagens (`/docs/whatsapp/cloud-api/reference/messages/`), como foi lida,
      não traz limite para o parâmetro de texto;
    - a página de erros traz o 132005, "Translated text is too long", sem número;
    - não há nada sobre a unidade de contagem.

    O que está confirmado (PR #2) é o limite de 1024 do **texto do modelo**.
- **CA1 por linha** (A5): o critério vale para cada linha; a quebra que separa as linhas não conta.
- **M9** (A6): o id da cobrança passa a sair saneado no `planejar` e no `enviar`.

## Pontos para aprovação (decididos por mim ao desenhar; mudam se o dono disser)

- **N1. Tab e quebra de linha** num valor externo viram `?` no terminal (hoje viram espaço) e
  `\u0009` ou `\u000a` no log. É consequência direta do reforço A3: são Cc. A garantia de não
  forjar linha continua.
- **N2. A barra invertida não é escapada no log.** Um texto que já traga a sequência literal
  `‮` fica igual ao escape de um U+202E verdadeiro.
  - A alternativa é escapar `\` como `\\`, o que dobra toda barra invertida dos logs.
  - Recomendo não escapar, como no pedido; vai aos VÃOS.
- **N3. Valor só com caracteres barrados** sai com um `?` por caractere, não como `-`. O `-`
  continua só para valor ausente ou vazio.
- **N4. Mutante extra (d):** saneamento desligado no log, nas duas camadas. Vai além do pedido,
  como o `envio-ca3-consulta-ignorada` no PR #2.
- **N5. O `-h` do argparse** continua escrevendo direto no stdout. Ele só tem texto do código.
- **N6. O caplog dos testes vê o registro original**, porque o formatador saneia uma cópia. Por
  isso o CA2 é testado no handler real de `configurar_log`, escrevendo num `StringIO`.
- **N7. `FormatoDeLogSaneado` fica em `saneamento.py`**, junto do resto, e entra no mutmut.

## Critérios de aceite

- **CA1.** Nenhuma linha da saída dos quatro comandos contém caractere Cc, Cf, Cs, Co ou Cn, e
  cada caractere barrado aparece como `?`.
  - **Textos maliciosos parametrizados:**
    - ESC/CSI (`\x1b[2J`, `\x1b[31m`), OSC terminado em BEL (`\x1b]0;x\x07`), BEL e o CSI de 8
      bits (U+009B);
    - U+202E, U+2066–U+2069, U+200B–U+200D e U+FEFF;
    - uma tag (U+E0067), uso privado (U+E000) e um não atribuído (U+1FAE9);
    - tab com quebra de linha, e o exemplo do achado.
  - **Em nome e em ids:**
    - `planejar`: lista do dia e registro rejeitado;
    - `enviar`: linha de não enviado;
    - `autorizar-whatsapp` e `revogar-whatsapp`: um id com caractere barrado é erro de uso,
      sem eco.
  - **Os dois que não chegam ao banco:**
    - **NUL:** a sincronização já rejeita o registro (`name contém caractere nulo`, teste existente);
    - **surrogate:** só entra no teste do módulo.
  - **Saída única:** o teste da AST.
- **CA2.** O mesmo vale para cada linha do log no handler real: nenhum caractere barrado, cada um
  como escape, e toda linha física começa com o carimbo de data e o nível. Uma linha nunca se
  parte em duas.
- **CA3.** Um parâmetro com caractere barrado dá `parametro_invalido` com `U+XXXX`. Um corpo
  montado acima de 1024 unidades UTF-16 dá `corpo_acima_do_limite`. Nos dois casos:
  - o enviador não é chamado e nada é gravado em `envios` (não reserva);
  - o motivo sai no relatório e no log, e a saída é 1;
  - o corpo com exatamente 1024 unidades envia, e com 1025 não;
  - um emoji fora do BMP conta 2: 1024 caracteres que somam 1025 unidades não enviam.
- **CA4.** Texto legítimo passa igual no terminal, no log e nos parâmetros enviados:
  - "João da Conceição", "Ana-Maria D'Ávila", "Zoë Ñúñez";
  - "Café ☕" e "Bia 🙂", com e sem U+FE0F.

## Provas exigidas

- **P1.** Mutação manual, vermelho por asserção do teste-alvo com o sintoma declarado e verde sem o
  bug:
  - **(a)** saneamento desligado na saída, nas duas camadas. Sintoma: o caractere cru no diff
    (`\x1b[2J`);
  - **(b)** parâmetro sem a checagem de categorias. Sintoma: a mensagem sai
    (`MensagemWhatsApp(` a mais);
  - **(c)** limite de 1024 desligado. Sintoma: a mensagem sai;
  - **(d)** saneamento desligado no log, nas duas camadas (N4). Sintoma: o caractere cru no diff.

  Todo patch antigo que deixar de aplicar é regenerado com o mesmo bug. A P1 inteira termina com
  código 0, com 22 mutantes.
- **P2.** mutmut com `saneamento.py`, no container com `TZ=America/Sao_Paulo`. Sobrevivente sem
  justificativa = não pronto.
- **P3.** CI verde do zero. **P4:** não há envio real; declarado. **P5:** nenhum teste pulado.

## Relatório final (descrição do PR), no formato de sempre

1. O que foi feito. 2. Tabela CA1–CA4. 3. P1. 4. P2. 5. CI (P3–P5). 6. VÃOS DECLARADOS, com pelo
menos:
- **o banco guarda o texto cru.** O saneamento é na saída, e o WhatsApp recusa em vez de alterar;
- **emoji composto** (ZWJ, tags de bandeira) vira `?` no terminal e escape no log; no WhatsApp, o
  cliente com esse emoji no nome não recebe (A1);
- **emoji novo** (Unicode 16 em diante, de 2024) conta como não atribuído no Python 3.13 (Unicode
  15.1): vira `?` e `parametro_invalido`. Muda quando o projeto trocar de Python;
- **marcas de direção** (U+200E, U+200F) viram `?`: um nome que mistura escrita da direita para a
  esquerda pode aparecer diferente;
- **acentos empilhados** ("zalgo", categoria Mn) passam;
- **o `?` do terminal é ambíguo** com um `?` verdadeiro, e no log a sequência literal `‮` fica
  igual ao escape (N2);
- **o limite de 1024 no corpo montado** e a contagem em UTF-16 são **assumidos** (A2). Como são
  mais estritos que o mínimo, podem barrar uma mensagem que a Meta aceitaria (só com nome acima de
  uns 700 caracteres);
- **o `-h`** escreve direto no stdout (N5);
- **tab e quebra de linha** em texto externo viram `?` no terminal, onde antes viravam espaço (N1).

7. O que quebra se estiver errado.

## Git

Spec e plano primeiro, com commit e push só deles, e espera a aprovação. Depois, a execução nativa
tarefa por tarefa, uma revisão final por um revisor novo, o push da branch e o PR para `main` com o
relatório. **Sem merge.**
