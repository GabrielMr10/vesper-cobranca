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
  receber lembretes por WhatsApp, com a data e hora. Autorizar de novo mantém a data original. O
  cliente precisa já estar no banco (rode `vesper-cobranca planejar` antes).
- `vesper-cobranca revogar-whatsapp <id do cliente no Asaas>`: remove a autorização e a data.
  Não há histórico de consentimento.
- `vesper-cobranca enviar` (sem argumentos): envia os lembretes de WhatsApp planejados para hoje.
  A saída começa sempre com `ENVIO FALSO — nenhuma mensagem saiu`.

Janela: só das **08:00 às 20:00 de America/Sao_Paulo** (20:00 já está fora). Fora dela, nada é
consultado nem enviado e o comando sai com código 2. Se a janela fecha no meio da execução, os
lembretes que faltam ficam como `fora_da_janela`.

Portões, nesta ordem, antes de cada envio:

1. o lembrete ainda não tem envio registrado (nunca se envia duas vezes, nem o que falhou);
2. o cliente está autorizado e não pediu para sair do WhatsApp (opt-out);
3. o telefone é um celular brasileiro válido, normalizado para `+55DD9XXXXXXXX`;
4. a cobrança é consultada **de novo** no Asaas: paga, cancelada, apagada, bloqueada, não
   encontrada ou com vencimento remarcado não recebe;
5. o link da fatura é `https` num domínio de fatura do Asaas;
6. nenhum parâmetro da mensagem é vazio ou tem quebra de linha, tab ou mais de 4 espaços seguidos;
7. a janela ainda está aberta e o lembrete é reservado no banco (um envio por lembrete).

Códigos de saída do `enviar`: 0 quando tudo saiu ou só houve bloqueios legítimos (não autorizado,
opt-out, paga, cancelada, já enviado...); 1 quando algo falhou (consulta ao Asaas, enviador,
telefone, link ou parâmetro inválido de cliente autorizado, janela que fechou no meio, envio
`pendente` sem confirmação); 2 para uso ou configuração errados, ou fora da janela no início.

A saída e o log nunca trazem o telefone. O link da fatura aparece só na prévia do texto, que
existe apenas no modo falso; no envio real, o link não poderá ir para a saída nem para o log.
