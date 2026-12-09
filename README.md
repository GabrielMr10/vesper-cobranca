# Vesper Cobrança

Sistema de cobrança próprio da Vesper: lembretes de pagamento (WhatsApp e e-mail, com a
marca Vesper) para as cobranças emitidas no Asaas, no lugar das notificações pagas do Asaas.

O desenvolvimento acontece em incrementos, cada um em sua própria branch e PR.
O primeiro incremento ("saber o que cobrar") descobre, a cada dia, quais cobranças devem
receber qual lembrete, sem enviar nada. O segundo ("enviar os lembretes do dia") envia os
lembretes de WhatsApp, por enquanto com um enviador **falso**.

A branch `main` recebe código apenas por PR revisado.

## Configuração: a chave do Asaas vai entre aspas simples

Copie `.env.exemplo` para `.env` (o `.env` nunca é versionado) e grave a chave do Asaas
**entre aspas simples**: `ASAAS_API_KEY='$aact_...'`.

A chave do Asaas começa com `$`, e o Docker Compose lê o `.env` da pasta do projeto sozinho,
em qualquer comando `docker compose`, tratando `$texto` como variável. Sem aspas simples, ele
imprime a chave num aviso ("The ... variable is not set") no terminal. Com aspas simples, o
Compose não interpreta o `$`, e o programa lê o valor literal. Para o Compose nem abrir o `.env`,
use `docker compose --env-file <arquivo vazio> ...`.

## Envio (falso) por WhatsApp

**Nada chama a Meta neste incremento.** O comando `enviar` usa um enviador falso: ele registra o
que seria enviado, e nenhuma mensagem sai. O número, o token e o webhook da Meta ainda não
existem. Os modelos de mensagem (rascunho) estão em `docs/modelos-whatsapp.md`.

Comandos:

- `vesper-cobranca autorizar-whatsapp <id do cliente no Asaas>`: registra que o cliente autorizou
  receber lembretes por WhatsApp **neste número**, com a data e hora. A autorização vale só para
  o número que autorizou.
  - O comando **pergunta** o celular que o cliente autorizou. A digitação não aparece na tela, e
    o número nunca vem na linha de comando nem aparece na saída ou no log. O comando só roda num
    terminal interativo: com a entrada redirecionada (`echo … | …`), ele recusa.
  - O número digitado tem de ser o celular do cliente no Asaas (a comparação é feita depois de
    normalizar, então a formatação não importa). Se for diferente, ou se o cliente não tiver
    celular válido, o comando recusa com código 2 e nada muda. **Se o número do Asaas estiver
    errado, corrija no Asaas e rode `vesper-cobranca planejar` antes de autorizar.**
  - Autorizar de novo com o mesmo número mantém a data original. Com outro número (o celular
    mudou no Asaas), é um novo consentimento: número e data novos substituem os anteriores.
  - O id segue o formato do Asaas (`cus_…`). O cliente precisa já estar no banco (rode
    `vesper-cobranca planejar` antes).
- `vesper-cobranca revogar-whatsapp <id do cliente no Asaas>`: remove a autorização, o número e a
  data. Não há histórico de consentimento.
- Erros de uso dizem só o tipo do erro e mostram a linha de uso; nunca repetem o que foi
  digitado.
- A migração 0003 (`uv run alembic upgrade head`, com `VESPER_DATABASE_URL` apontando para o banco) **revoga todas as autorizações anteriores**, que não
  tinham número, e avisa quantas revogou. Cada cliente precisa ser autorizado de novo. O
  downgrade da 0003 também revoga todas.
- `vesper-cobranca enviar` (sem argumentos): envia os lembretes de WhatsApp planejados para hoje.
  A saída começa sempre com `ENVIO FALSO — nenhuma mensagem saiu`.

Janela: só das **08:00 às 20:00 de America/Sao_Paulo** (20:00 já está fora). Fora dela, nada é
consultado nem enviado e o comando sai com código 2. Se a janela fecha no meio da execução, os
lembretes que faltam ficam como `fora_da_janela`.

Portões, nesta ordem, antes de cada envio:

1. o lembrete ainda não tem envio registrado (nunca se envia duas vezes, nem o que falhou);
2. o cliente está autorizado e não pediu para sair do WhatsApp (opt-out);
3. o telefone é um celular brasileiro válido, normalizado para `+55DD9XXXXXXXX`;
4. o telefone (normalizado) é **o número que autorizou**. Se o celular mudou no Asaas depois da
   autorização, o motivo é `telefone_mudou_desde_autorizacao`, com o detalhe `cliente=<id>`, e a
   saída é 1: alguém precisa reautorizar (com o número novo) ou revogar;
5. a cobrança é consultada **de novo** no Asaas: paga, cancelada, apagada, bloqueada, não
   encontrada ou com vencimento remarcado não recebe;
6. o link da fatura é `https` num domínio de fatura do Asaas;
7. nenhum parâmetro da mensagem é vazio, tem quebra de linha, tab ou mais de 4 espaços seguidos,
   ou tem caractere de controle, de formatação, surrogate, de uso privado ou não atribuído. O
   motivo é `parametro_invalido`, e o detalhe traz o código do primeiro caractere proibido
   (`{{1}} contém caractere proibido U+202E`), nunca o valor;
8. o corpo montado, com os parâmetros, tem até 1024 unidades UTF-16 (um emoji fora do BMP conta
   2). Acima disso, o motivo é `corpo_acima_do_limite`, com o detalhe `<tamanho> de 1024`. É uma
   regra assumida: a Meta confirma 1024 para o texto do modelo, não para o corpo montado;
9. a janela ainda está aberta e o lembrete é reservado no banco (um envio por lembrete). A
   reserva confere de novo a autorização, o número autorizado e o telefone: se algo mudou durante
   a execução, o motivo é `autorizacao_mudou_antes_da_reserva`.

Códigos de saída do `enviar`: 0 quando tudo saiu ou só houve bloqueios legítimos (não autorizado,
opt-out, paga, cancelada, já enviado...); 1 quando algo falhou (consulta ao Asaas, enviador,
telefone que mudou desde a autorização, telefone, link ou parâmetro inválido de cliente autorizado,
id de cobrança fora do formato,
corpo acima do limite, janela que fechou no meio, envio `pendente` sem confirmação); 2 para uso ou configuração errados, ou fora da janela no início.

A saída e o log nunca trazem o telefone. O link da fatura aparece só na prévia do texto, que
existe apenas no modo falso; no envio real, o link não poderá ir para a saída nem para o log.

## Texto vindo de fora

Nome, ids e qualquer outro texto vindo do Asaas ou do banco nunca chegam crus ao terminal, ao log
ou à mensagem de WhatsApp. São barrados os caracteres das categorias Unicode Cc (controle), Cf
(formatação: inversão de direção, largura zero, BOM, tags), Cs (surrogate), Co (uso privado), Cn
(não atribuído), Zl e Zp (os separadores de linha e de parágrafo, U+2028 e U+2029, que um
visualizador de log no navegador trata como quebra de linha). Nada é removido em silêncio:

- **terminal:** cada caractere barrado aparece como `?`. Tab, quebra de linha, U+2028 e U+2029
  também;
- **log:** cada caractere barrado aparece como escape (`\u202e`, ou `\U000e0067` acima de U+FFFF),
  e toda barra invertida sai dobrada. O texto literal `\u202e` aparece como `\\u202e` e nunca se
  confunde com o escape. Cada linha física do log é um registro;
- **WhatsApp:** um parâmetro com caractere barrado não envia (portão 7).

O banco guarda o texto como o Asaas mandou. Um emoji composto (com o ZWJ, U+200D, ou uma bandeira
de subdivisão) aparece com `?`, e o cliente com esse emoji no nome não recebe WhatsApp. Um emoji
mais novo que o Unicode do Python em uso (15.1 no 3.13) conta como não atribuído.

O repositório tem uma guarda (`tests/guarda/test_texto_versionado.py`). Ela falha se algum
arquivo versionado tiver um desses caracteres **literal**, apontando arquivo, linha, coluna e
`U+XXXX`. Em código, teste ou documento, escreva sempre o escape (`\u202e`, `\x1b`).

## Ids do Asaas

O id de cobrança e o id de cliente só entram no sistema se estiverem no formato:

- cobrança: `pay_` seguido de 1 a 64 caracteres entre letras sem acento, dígitos e `_`;
- cliente: `cus_` seguido de 1 a 64 caracteres entre letras sem acento, dígitos e `_`.

É uma lista de caracteres permitidos, não o formato exato. A documentação do Asaas não define o
formato: o
[changelog dos identificadores](https://docs.asaas.com/changelog/altera%C3%A7%C3%A3o-no-formato-dos-identificadores-de-cobran%C3%A7as)
mostra `pay_1_a1B2c3D4e5F6g7` como exemplo e pede para tratar o id como valor opaco.

O formato é conferido em dois lugares. Em nenhum dos dois o valor recusado é repetido no terminal
ou no log:

- **sincronização:** o `id` do cliente e o `id` e o `customer` da cobrança. Fora do formato, o
  registro não entra no banco e o `planejar` sai com código 1. A linha em "Não planejadas" é
  `- | registro_rejeitado | id fora do formato`. Quando o problema é o `customer`, ela traz o id
  da cobrança: `pay_2 | registro_rejeitado | customer fora do formato`;
- **reconsulta:** antes de qualquer requisição ao Asaas. No `enviar`, é o portão 5: uma cobrança
  já gravada com id fora do formato que chega a ele não é consultada nem enviada, e o comando sai
  com código 1. A linha em "Não enviados" é `<lembrete> | - | D0 | id_fora_do_formato | -`: o
  número do lembrete acha a cobrança no banco.

**O que ainda mostra o id lido do banco.** Uma linha antiga, já gravada com id fora do formato,
pode parar num portão anterior à reconsulta. O cliente não autorizado, que é o estado inicial de
todo cliente, é o caso comum: a linha sai `<lembrete> | <id> | D0 | nao_autorizado | -`, com o id
lido do banco e saneado como todo texto de fora (seção acima), e o código de saída é 0. O
detalhe `cliente=<id>` do portão 4 também traz o id do cliente como está no banco, saneado.

Mesmo validado, o id vai para a URL codificado como um segmento de caminho.

**Risco aceito.** Se o Asaas passar a usar um caractere fora da lista (um hífen, por exemplo), as
cobranças novas com ele são rejeitadas e ficam sem lembrete até o código mudar. Se o caractere
vier no id de um **cliente**, todas as cobranças desse cliente são rejeitadas (`customer fora do
formato`). Cada etapa (3 dias antes, no dia e 3 dias depois do vencimento) só é planejada no dia
exato dela: as etapas cujo dia passar nesse intervalo não são planejadas depois.

A falha aparece na saída, no log (`registro_rejeitado`) e no código 1, mas só para quem olhar: em
produção, `registro_rejeitado` precisa virar alerta. Dois limites do que aparece:

- a linha não diz qual é o registro, nem se é cliente ou cobrança, porque o valor recusado não é
  repetido;
- um cliente rejeitado deixa o `planejar` com código 1 em toda execução, porque a listagem de
  clientes não tem janela de datas. Uma cobrança rejeitada faz o mesmo enquanto o vencimento
  estiver na janela de 7 dias. Esse 1 constante pode esconder outra falha de quem acompanha só o
  código de saída.
