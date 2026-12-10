# ADR-0003: Sem webhook do Asaas; a reconsulta antes de cada envio barra quem pagou

**Status:** Aceito
**Data:** 2026-12-10
**Decisores:** Gabriel Meira (dono do produto), com implementação de Claude Code

## Contexto

O risco que um webhook do Asaas resolveria é o de lembrar de pagar quem já pagou: entre o
`planejar` da manhã e o `enviar`, o cliente paga, e o lembrete sai mesmo assim. As forças:

- **Cobrar quem pagou é o pior erro do produto.** Irrita o cliente final e desacredita a empresa
  que cobra.
- **Um webhook pede uma porta aberta.** O Asaas teria de alcançar um endpoint HTTPS público do
  sistema, com o token do webhook conferido, fila, idempotência por evento e reprocessamento do
  que chegou fora de ordem ou não chegou.
- **O servidor de produção não recebe conexão** (ADR-0004): no firewall da Hostinger só a porta
  do SSH fica aberta, e as portas 80 e 443 ficam fechadas.
- **O sistema já consulta o Asaas** no `planejar`, para cada cobrança que a régua lembraria hoje,
  e de novo no `enviar`, para cada lembrete, imediatamente antes da reserva
  (`src/vesper_cobranca/checagem.py`).

## Decisão

1. **Nenhum webhook do Asaas.** O sistema só abre conexões para fora; não há endpoint que o
   Asaas chame.
2. **A reconsulta antes de cada envio é a defesa.** O `enviar` consulta a cobrança no Asaas
   antes de reservar o envio. Se ela está paga, o lembrete não sai, com o motivo
   `paga_na_checagem` (`Motivo.PAGA` em `checagem.py`). Se a consulta falha, não sai também
   (falha fechada, ADR-0001).

### Evidência

- `src/vesper_cobranca/checagem.py`: `decidir_com_checagem` consulta de novo e devolve
  `Motivo.PAGA` quando o status do Asaas mapeia para paga.
- `test_pagou_depois_do_planejar_nao_recebe`, em `tests/integracao/test_envio.py` (WhatsApp) e em
  `tests/integracao/test_envio_email.py` (e-mail): o cliente paga depois do `planejar`, e o
  `enviar` não chama o enviador.
- Os mutantes da P1 que desligam ou ignoram a reconsulta ficam vermelhos nesses testes
  (`provas/rodar_provas.py`):
  - `envio-ca3-sem-consulta`: o envio decide com os dados do banco, sem consultar;
  - `envio-ca3-consulta-ignorada`: consulta e não aplica a decisão (quem pagou recebe);
  - `email-s-reconsulta-ignorada`: o mesmo no canal de e-mail.

## Opções consideradas

### Opção A: reconsulta antes de cada envio, sem webhook (escolhida)

| Dimensão | Avaliação |
|----------|-----------|
| Complexidade | Baixa: já existe e tem prova |
| Superfície de ataque | Nenhuma porta de entrada |
| Atualidade | O status é o do instante do envio |
| Dependência | O Asaas precisa responder no momento do envio |

**Prós:** nenhuma porta aberta; nenhum estado a reconciliar; o status usado é o mais recente
possível.
**Contras:** uma consulta por lembrete; se o Asaas não responde, nada sai.

### Opção B: webhook do Asaas atualizando o banco

| Dimensão | Avaliação |
|----------|-----------|
| Complexidade | Alta: endpoint público, token, fila, idempotência, reprocessamento |
| Superfície de ataque | Uma porta HTTPS aberta para a internet |
| Atualidade | Depende da entrega do evento, que pode atrasar ou falhar |

**Prós:** menos consultas ao Asaas.
**Contras:** um evento atrasado ou perdido deixa o banco desatualizado, e a reconsulta continuaria
necessária para não cobrar quem pagou. Abre a porta que o ADR-0004 fecha.

### Opção C: as duas coisas

Soma a complexidade e a porta aberta da B sem tirar a reconsulta da A, que continua sendo a
última defesa.

## Consequências

- **Dependência do Asaas no momento do envio.** Se ele não responde, o lembrete não sai e o
  relatório mostra `falha_na_consulta`. Perder um lembrete é aceitável; cobrar quem pagou, não.
- **Nenhuma porta de entrada no servidor.** O firewall deixa só o SSH, e o painel é acessado por
  túnel SSH (runbook).
- **Uma consulta por lembrete** conta no limite de requisições do Asaas. Com o volume de hoje,
  isso não pesa. O que pode ser revisto: um webhook, se o volume crescer, sem tirar a reconsulta.

## Itens de ação

1. [x] Reconsulta antes de cada envio, com os testes e os mutantes acima (incrementos 2 e 3).
2. [x] Firewall só com o SSH e o painel por túnel, no runbook (`docs/producao/runbook.md`).
