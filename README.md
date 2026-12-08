# Vesper Cobrança

Sistema de cobrança próprio da Vesper: lembretes de pagamento (WhatsApp e e-mail, com a
marca Vesper) para as cobranças emitidas no Asaas, no lugar das notificações pagas do Asaas.

O desenvolvimento acontece em incrementos, cada um em sua própria branch e PR.
O primeiro incremento ("saber o que cobrar") descobre, a cada dia, quais cobranças devem
receber qual lembrete, sem enviar nada.

A branch `main` recebe código apenas por PR revisado.

## Configuração: a chave do Asaas vai entre aspas simples

Copie `.env.exemplo` para `.env` (o `.env` nunca é versionado) e grave a chave do Asaas
**entre aspas simples**: `ASAAS_API_KEY='$aact_...'`.

A chave do Asaas começa com `$`, e o Docker Compose lê o `.env` da pasta do projeto sozinho,
em qualquer comando `docker compose`, tratando `$texto` como variável. Sem aspas simples, ele
imprime a chave num aviso ("The ... variable is not set") no terminal. Com aspas simples, o
Compose não interpreta o `$`, e o programa lê o valor literal. Para o Compose nem abrir o `.env`,
use `docker compose --env-file <arquivo vazio> ...`.
