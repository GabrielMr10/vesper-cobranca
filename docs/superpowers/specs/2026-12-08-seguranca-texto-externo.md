# Segurança — PR A: nenhum texto vindo de fora chega cru ao terminal, ao log ou ao WhatsApp

Data: 2026-12-08, revista em 2026-12-09 com os ajustes do dono. Branch
`feat/seguranca-texto-externo`, a partir da main `b0e277f` (o PR #3 já entrou). Um PR para `main`,
**sem merge**. Depois do merge deste vêm, nesta ordem, o PR dos ids do Asaas e o PR B (CI e
dependências), cada um com spec e plano próprios.

## Objetivo

Achado da revisão independente, medido: `_texto()` em `cli.py` só junta espaços. Um nome do Asaas
como `"Guto\x1b[2J\x1b]0;x\x07 \u202eLTDA"` chega intacto à saída:
- o ESC com `[2J` limpa a tela;
- o OSC terminado em BEL troca o título do terminal;
- o U+202E inverte a direção do texto que vem depois.

Este PR fecha isso no terminal, no log e nos parâmetros do WhatsApp. Também fecha parte do M5 do
PR #2: o parâmetro com caractere de controle e o corpo longo demais.

A revisão do dono achou ainda caracteres invisíveis **literais** na primeira versão desta spec e do
plano: o padrão "Trojan Source", em que o que se lê não é o que existe. A causa foi medida: a
ferramenta de escrita que usei transforma a sequência de texto `\u202e` no caractere de verdade.
Os dois documentos foram reescritos com escapes, e este PR ganha uma guarda para o repositório
inteiro (escopo 5).

## Regras que continuam valendo

Todas as dos incrementos anteriores:
- relógio injetado, fuso de São Paulo, nenhum `float`, `empresa_id` em toda consulta, falha fechada;
- log e saída sem telefone, e-mail ou segredo;
- `docker compose` sempre com `--env-file` vazio; nunca imprimir variáveis de ambiente nem
  configuração resolvida; não abrir o `.env`;
- o fuso dos testes continua forçado (Asia/Tokyo onde existe `time.tzset`);
- proibido afrouxar CHECK, FK ou teste para algo passar.

E uma nova: todo caractere invisível em código, teste ou documento é escrito como escape
(`\u202e`, `\x1b`), nunca literal.

O envio continua **FALSO**. Nada de produção, Meta ou e-mail.

## Escopo

1. **Módulo puro de saneamento** (`src/vesper_cobranca/saneamento.py`):
   - barra os caracteres das categorias Unicode **Cc** (controle), **Cf** (formatação: inversão de
     direção, largura zero, BOM, tags), **Cs** (surrogate), **Co** (uso privado), **Cn** (não
     atribuído), **Zl** (separador de linha, U+2028) e **Zp** (separador de parágrafo, U+2029);
   - junta os espaços;
   - acentos, ç e emoji simples continuam iguais.
2. **Terminal:** todo texto externo impresso por `planejar`, `enviar`, `autorizar-whatsapp` e
   `revogar-whatsapp` passa por ele (nome, ids e qualquer valor vindo do Asaas ou do banco).
3. **Log:** todo valor externo em linha de log passa por ele.
4. **WhatsApp:**
   - um parâmetro com caractere barrado é `parametro_invalido`;
   - um corpo montado acima de 1024 não envia, com motivo próprio, conferido **antes** da reserva.
5. **Guarda do repositório:** um teste varre todos os arquivos versionados (`git ls-files`) e
   falha se houver caractere literal das categorias Cc (exceto tab e quebra de linha), Cf, Cs,
   Co, Cn, Zl ou Zp, apontando arquivo, linha e `U+XXXX`. Sem lista de exceções.

## Fora de escopo

- **Sanear na entrada.** A sincronização continua gravando o texto como o Asaas mandou; o
  saneamento é na saída, e o WhatsApp recusa em vez de alterar.
- **ids do Asaas na URL da reconsulta.** Um id de cobrança com caractere de controle ASCII (ESC,
  BEL) vai para a URL `payments/{id}`. O httpx levanta `InvalidURL` (medido), e `ApiAsaas._get` só
  trata `TimeoutException` e `TransportError`; pelo código, o `planejar` para com
  `erro_inesperado` (saída 1). Um id com `/` ou `?` mudaria o caminho ou a consulta (não medido).
  Nada disso imprime texto cru, então o CA1 vale. **Decidido pelo dono em 2026-12-09:** PR próprio
  (`feat/seguranca-ids-asaas`), depois do merge deste e antes do PR B.
- **Surrogate isolado vindo do JSON do Asaas (Cs).** O Postgres não guarda; o comportamento da
  sincronização com ele não foi medido.
- **Texto visível vindo de fora** (decisão do dono em 2026-12-09, depois da revisão final). Este
  PR trata só caractere invisível e de controle. Ficam para depois, e vão aos VÃOS:
  - `chave=valor` dentro de um valor do log: será resolvido no incremento de produção, com logs
    em JSON;
  - `" | "` num valor, fingindo uma coluna no terminal: aceito, porque só o operador vê;
  - link no nome do cliente chegando à mensagem: será barrado no incremento de envio real, antes
    de qualquer envio de verdade.
- **Homóglifos.** A guarda olha só as categorias barradas. Um caractere visível parecido com outro
  passa, por exemplo os dígitos de largura total (U+FF11, U+FF15) usados de propósito em
  `test_telefone.py` e `test_migracao_0003.py`.
- Envio real, Meta, e-mail, produção, o PR dos ids e o PR B.

## Decisões do dono (2026-12-08 e 2026-12-09)

- **Categorias barradas:** Cc, Cf, Cs, Co e Cn (reforço A7), pela tabela do Python 3.13, que é o
  Unicode 15.1 (medido: `unicodedata.unidata_version == "15.1.0"`).
  - **Zl e Zp também** (U+2028 e U+2029; decisão do dono em 2026-12-09, depois da revisão final).
    Um visualizador de log no navegador trata os dois como quebra de linha, então um valor com
    eles forjaria uma linha no log. Eles viram `?` no terminal e `\u2028` ou `\u2029` no log, nas
    duas camadas, inclusive nos caminhos que pulam a camada do valor. A guarda do repositório
    também os acusa.
- **Nada é removido em silêncio** (reforço A3):
  - **terminal:** cada caractere barrado vira `?`;
  - **log:** cada caractere barrado vira o escape do Python:
    - `\uXXXX` (4 dígitos hexadecimais, minúsculos) até U+FFFF, por exemplo `\u001b` e `\u202e`;
    - `\UXXXXXXXX` (8 dígitos) acima, por exemplo `\U000e0067`;
  - **no log, toda barra invertida vem dobrada** (`\\`), como no `repr` (ajuste do dono ao N2, em
    2026-12-09). O texto literal `\u202e` sai `\\u202e` e nunca se confunde com o escape de um
    U+202E verdadeiro.

  A tentativa fica visível, as palavras não se juntam, e uma linha de log nunca vira duas.
- **Duas camadas** (A3):
  - **camada do valor:** todo valor externo junta os espaços que não são barrados
    (`juntar_espacos`). O espaço comum, o espaço não separável e os outros espaços não barrados
    viram um espaço comum (A4). Tab, quebra de linha, os outros espaços da categoria Cc, U+2028 e
    U+2029 não se juntam: são barrados, e a marcação os mostra (N1). No terminal, a camada do
    valor também marca (`para_terminal`);
  - **guarda da linha:** toda linha escrita no terminal passa de novo pela marcação. Toda linha de
    log passa pelo escape **uma vez só**, na linha inteira: dobrar a barra invertida não pode
    acontecer duas vezes, senão a barra do próprio escape seria dobrada (`\u202e` viraria
    `\\u202e`). A linha inteira cobre o argumento, a mensagem e o texto de exceção;
  - **terminal:** `cli.py` escreve só por um ponto, `_escrever(destino, linha)`. Um teste lê o
    `cli.py` pela AST e falha se houver `print` ou `.write` fora dele;
  - **log:** `configurar_log` passa a montar o próprio handler (no lugar do `basicConfig`), com o
    formatador `FormatoDeLogSaneado`. O formatador trabalha numa **cópia** do registro: junta os
    espaços de cada argumento texto, formata a cópia e escapa a linha inteira. Isso cobre todas as
    chamadas de log de hoje (`log.info`, `log.warning`, `log.error`, `log.log`) e as futuras.
- **Emoji composto** (A1, regra estrita): o ZWJ (U+200D) e as tags das bandeiras de subdivisão
  (U+E0020–U+E007F) são Cf.
  - No terminal, `"👩\u200d💻"` sai como `👩?💻`.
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
  - **regra assumida** (aprovada assim em 2026-12-09). As páginas oficiais lidas em 2026-12-08 não
    confirmam:
    - a referência de mensagens (`/docs/whatsapp/cloud-api/reference/messages/`), como foi lida,
      não traz limite para o parâmetro de texto;
    - a página de erros traz o 132005, "Translated text is too long", sem número;
    - não há nada sobre a unidade de contagem.

    O que está confirmado (PR #2) é o limite de 1024 do **texto do modelo**.
- **CA1 por linha** (A5): o critério vale para cada linha; a quebra que separa as linhas não conta.
- **M9** (A6): o id da cobrança passa a sair saneado no `planejar` e no `enviar`.
- **Guarda do repositório** (pedido do dono em 2026-12-09):
  - lê os arquivos da árvore de trabalho, na lista do `git ls-files`, e confere também o nome de
    cada arquivo;
  - quebra a linha só em `\n`. O `splitlines` do Python quebraria também em `\x0b`, `\x0c`,
    `\x1c`–`\x1e`, `\x85`, U+2028 e U+2029, e eles sumiriam da conferência;
  - todo arquivo versionado tem de ser UTF-8. Hoje não há binário; um arquivo fora do UTF-8 é um
    achado (`não é UTF-8`), não uma exceção;
  - o CR conta como qualquer Cc. O `.gitattributes` já tem `* text=auto eol=lf`, então o checkout
    grava LF também no Windows. Quatro arquivos da minha árvore estavam com CRLF por escrita minha
    em modo texto; o índice já tinha LF, e eles foram normalizados sem mudança no git;
  - fica em `tests/guarda/`, fora de `tests/unit`, porque o mutmut roda numa cópia sem git;
  - a prova é um repositório criado em `tmp_path` com o U+202E literal, nunca versionado neste: a
    guarda acusa, e sem o caractere fica verde. Entra na P1 como o mutante (e), guarda desligada.
- **Saídas da P1:** o executor da P1 grava em `provas/saidas` cada caractere barrado (exceto tab e
  quebra de linha) como escape, sem dobrar a barra invertida, porque é evidência e não log. Sem
  isso, a seção "Captured log" de um teste vermelho gravaria o ESC cru num arquivo versionado, e a
  guarda falharia.

## Pontos aprovados (2026-12-09)

- **N1.** Tab e quebra de linha num valor externo viram `?` no terminal (antes viravam espaço) e
  `\u0009` ou `\u000a` no log.
- **N2, mudado pelo dono.** A barra invertida é dobrada no log (decisão acima).
- **N3.** Valor só com caracteres barrados sai com um `?` por caractere, não como `-`. O `-`
  continua só para valor ausente ou vazio.
- **N4.** Mutante extra (d): saneamento desligado no log.
- **N5.** O `-h` do argparse continua escrevendo direto no stdout; só tem texto do código.
- **N6.** O caplog dos testes vê o registro original, porque o formatador trabalha numa cópia. Por
  isso o CA2 é testado no handler real de `configurar_log`, escrevendo num `StringIO`.
- **N7.** `FormatoDeLogSaneado` fica em `saneamento.py` e entra no mutmut.
- As três precisões (escape `\U` acima de U+FFFF; emoji do Unicode 16 como Cn; tab e quebra de
  linha como marcador) e o 1024 como regra assumida.

## Critérios de aceite

- **CA1.** Nenhuma linha da saída dos quatro comandos contém caractere Cc, Cf, Cs, Co, Cn, Zl ou
  Zp, e cada caractere barrado aparece como `?`.
  - **Textos maliciosos parametrizados:**
    - ESC/CSI (`\x1b[2J`, `\x1b[31m`), OSC terminado em BEL (`\x1b]0;x\x07`), BEL e o CSI de 8
      bits (`\x9b`);
    - U+202E, U+2066–U+2069, U+200B–U+200D e U+FEFF;
    - os separadores de linha e de parágrafo (U+2028 e U+2029);
    - uma tag (U+E0067), uso privado (U+E000) e um não atribuído (U+1FAE9);
    - tab com quebra de linha, o texto literal `\u202e` (com a barra) e o exemplo do achado.
  - **Em nome e em ids:**
    - `planejar`: lista do dia e registro rejeitado;
    - `enviar`: linha de não enviado;
    - `autorizar-whatsapp` e `revogar-whatsapp`: um id com caractere barrado é erro de uso,
      sem eco.
  - **Os dois que não chegam ao banco:**
    - **NUL:** a sincronização já rejeita o registro (`name contém caractere nulo`, teste existente);
    - **surrogate:** só entra no teste do módulo.
  - **Saída única:** o teste da AST.
- **CA2.** O mesmo vale para cada linha do log no handler real:
  - nenhum caractere barrado; cada um sai como escape;
  - toda barra invertida sai dobrada: o texto literal `\u202e` sai `\\u202e`, e o U+202E
    verdadeiro sai `\u202e`;
  - toda linha física começa com o carimbo de data e o nível. Uma linha nunca se parte em duas;
  - isso vale também para quem quebra a linha em U+2028 e U+2029 (visualizadores de log no
    navegador). Os dois saem como escape em todo caminho: argumento, mensagem já formatada
    (f-string), argumento que não é texto e texto de exceção.
- **CA3.** Um parâmetro com caractere barrado dá `parametro_invalido` com `U+XXXX`. Um corpo
  montado acima de 1024 unidades UTF-16 dá `corpo_acima_do_limite`. Nos dois casos:
  - o enviador não é chamado e nada é gravado em `envios` (não reserva);
  - o motivo sai no relatório e no log, e a saída é 1;
  - o corpo com exatamente 1024 unidades envia, e com 1025 não;
  - um emoji fora do BMP conta 2: 1024 caracteres que somam 1025 unidades não enviam.
- **CA4.** Texto legítimo passa igual no terminal, no log e nos parâmetros enviados:
  - "João da Conceição", "Ana-Maria D'Ávila", "Zoë Ñúñez";
  - "Café ☕" e "Bia 🙂", com e sem U+FE0F.
- **CA5.** A guarda falha se um arquivo versionado tiver caractere literal Cc (exceto tab e quebra
  de linha), Cf, Cs, Co, Cn, Zl ou Zp, apontando `arquivo:linha:coluna: U+XXXX`.
  - Num repositório criado em `tmp_path`: com o U+202E literal fica vermelha, e sem ele fica verde.
  - O CR, o BOM, o NUL, o tab vertical, U+2028 e U+2029 também são acusados; tab e quebra de
    linha passam.
  - Um arquivo fora do UTF-8 e um nome de arquivo com caractere barrado são acusados.
  - O repositório deste PR passa.

## Provas exigidas

- **P1.** Mutação manual, vermelho por asserção do teste-alvo com o sintoma declarado e verde sem o
  bug:
  - **(a)** saneamento desligado na saída, nas duas camadas. Sintoma: o caractere cru no diff
    (`\x1b[2J`);
  - **(b)** parâmetro sem a checagem de categorias. Sintoma: a mensagem sai
    (`MensagemWhatsApp(` a mais);
  - **(c)** limite de 1024 desligado. Sintoma: a mensagem sai;
  - **(d)** saneamento desligado no log (N4). Sintoma: o caractere cru no diff;
  - **(e)** guarda desligada. Sintoma: a guarda não acusa o U+202E do repositório de teste
    (`Right contains one more item: 'a.md:2:5: U+202E'`).

  Todo patch antigo que deixar de aplicar é regenerado com o mesmo bug. A P1 inteira termina com
  código 0, com 23 mutantes.
- **P2.** mutmut com `saneamento.py`, no container com `TZ=America/Sao_Paulo`. Sobrevivente sem
  justificativa = não pronto.
- **P3.** CI verde do zero. **P4:** não há envio real; declarado. **P5:** nenhum teste pulado.

## Relatório final (descrição do PR), no formato de sempre

1. O que foi feito. 2. Tabela CA1–CA5. 3. P1. 4. P2. 5. CI (P3–P5). 6. VÃOS DECLARADOS, com pelo
menos:
- **o banco guarda o texto cru.** O saneamento é na saída, e o WhatsApp recusa em vez de alterar;
- **emoji composto** (ZWJ, tags de bandeira) vira `?` no terminal e escape no log; no WhatsApp, o
  cliente com esse emoji no nome não recebe (A1);
- **emoji novo** (Unicode 16 em diante, de 2024) conta como não atribuído no Python 3.13 (Unicode
  15.1): vira `?` e `parametro_invalido`. Muda quando o projeto trocar de Python;
- **marcas de direção** (U+200E, U+200F) viram `?`: um nome que mistura escrita da direita para a
  esquerda pode aparecer diferente;
- **acentos empilhados** ("zalgo", categoria Mn) passam;
- **o `?` do terminal é ambíguo** com um `?` verdadeiro. No log não há ambiguidade (N2);
- **toda barra invertida do log sai dobrada**, inclusive a de um caminho do Windows num detalhe de
  erro;
- **o limite de 1024 no corpo montado** e a contagem em UTF-16 são **assumidos** (A2). Como são
  mais estritos que o mínimo, podem barrar uma mensagem que a Meta aceitaria (só com nome acima de
  uns 700 caracteres);
- **o `-h`** escreve direto no stdout (N5);
- **tab e quebra de linha** em texto externo viram `?` no terminal, onde antes viravam espaço (N1);
- **a guarda vê só o que está versionado:** um arquivo novo só é conferido depois do `git add`
  (o CI vê tudo o que foi enviado);
- **homóglifos passam pela guarda**, como os dígitos de largura total dos testes de telefone;
- **texto visível vindo de fora passa** (decisão do dono em 2026-12-09):
  - `chave=valor` dentro de um valor do log: será resolvido no incremento de produção, com logs
    em JSON;
  - `" | "` fingindo coluna no terminal: aceito (só o operador vê);
  - link no nome do cliente chegando à mensagem: será barrado no incremento de envio real, antes
    de qualquer envio de verdade.

7. O que quebra se estiver errado.

## Git

A spec e o plano revistos com os ajustes do dono (2026-12-09) vão num commit com push. Depois vêm:
- a execução nativa, tarefa por tarefa;
- uma revisão final por um revisor novo;
- o push da branch e o PR para `main` com o relatório.

**Sem merge.**
