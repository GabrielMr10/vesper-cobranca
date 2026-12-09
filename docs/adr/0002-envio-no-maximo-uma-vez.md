# ADR-0002: Envio no máximo uma vez, com reserva pelo banco

**Status:** Aceito
**Data:** 2026-12-08
**Decisores:** Gabriel Meira (dono do produto), com implementação de Claude Code

## Contexto

O incremento 2 envia os lembretes de WhatsApp do dia. Neste incremento o enviador é **falso**:
nada chama a Meta. Mesmo assim, a garantia de entrega fica decidida agora, porque o enviador real
só vai trocar a implementação do `EnviadorWhatsApp`. A cada execução, `vesper-cobranca enviar`:

1. lê os lembretes `whatsapp` em estado `planejado` com `data_planejada = hoje` (São Paulo);
2. passa cada um pelos portões: autorização e opt-out, telefone, número autorizado igual ao
   destino (Incremento 2.1), **re-checagem no Asaas**, link e parâmetros;
3. chama o enviador e registra o resultado em `envios`.

As forças em jogo:

- **Mensagem duplicada é pior do que mensagem que falta.** Duas cobranças iguais no WhatsApp do
  cliente final irritam, geram reclamação e podem levar a Meta a restringir o número.
- **A execução pode rodar duas vezes ao mesmo tempo**, por cron duplicado, reexecução manual ou
  duas máquinas. Cada lembrete recebe no máximo uma chamada ao enviador (CA4).
- **O processo pode cair em qualquer ponto**, inclusive entre a chamada ao provedor e a gravação
  do resultado. Nesse ponto não há como saber se a mensagem saiu.
- **O `planejar` pode rodar ao mesmo tempo** e cancelar um lembrete (quem pagou, vencimento
  remarcado, opt-out novo).
- O provedor real ainda não existe, então ninguém sabe se ele oferece chave de idempotência.

## Decisão

1. **Reservar antes de enviar.** Antes de chamar o enviador, grava-se em `envios` uma linha
   `pendente`. `UNIQUE (lembrete_id)` (`uq_envios_lembrete`) mais
   `INSERT … SELECT … ON CONFLICT (lembrete_id) DO NOTHING RETURNING id`: só a execução que
   recebeu o `id` chama o enviador. Duas execuções simultâneas se serializam no índice único do
   Postgres, sem `SELECT` antes do `INSERT` (check-then-insert) e sem trava na aplicação.
2. **A reserva é condicional.** O `SELECT` da reserva só devolve linha se o lembrete ainda está
   `planejado`, é `whatsapp`, é de hoje e é da empresa, **e se o cliente ainda está autorizado e
   sem opt-out, com o número autorizado igual ao destino desta mensagem e com o telefone igual ao
   texto lido no início** (Incremento 2.1). Tudo isso é lido de novo do banco nesse instante (não na
   leitura do início da execução).
   Ele usa `FOR SHARE`, que segura o lembrete contra um `planejar` que o cancele no meio da
   reserva; a autorização entra por `EXISTS`, então a trava fica só no lembrete. Se nada foi
   inserido, há três casos, e em todos o lembrete não é enviado:
   - existe envio para o lembrete: `reservado_por_outra_execucao`;
   - o lembrete mudou: `lembrete_mudou_antes_da_reserva`;
   - a autorização mudou durante a execução: `autorizacao_mudou_antes_da_reserva`, com o detalhe:
     - `nao_autorizado` ou `optout_whatsapp`: revogado ou com opt-out;
     - `numero_autorizado_mudou`: reautorizado com outro número;
     - `telefone_mudou`: a sincronização mudou o telefone (o número antigo continuaria autorizado,
       mas talvez já não seja do cliente). A execução seguinte barra no portão, com
       `telefone_mudou_desde_autorizacao`.

   A conferência do número na reserva é a única que pega um caso: durante a execução, o
   telefone muda, o cliente é reautorizado com o número novo e o telefone volta ao texto antigo.
3. **Depois do envio, a linha vira `enviado` ou `falhou`.** O resultado é `enviado` com o
   `id_provedor`, ou `falhou` com o motivo: o da `FalhaEnviador`, ou `erro_inesperado:<Tipo>`
   para qualquer outra exceção. A mensagem da exceção nunca é gravada nem logada, porque pode
   trazer o telefone.
4. **No máximo uma vez.** Uma linha `pendente` ou `falhou` **nunca** é reenviada automaticamente.
   - Na reexecução, `pendente` aparece como `pendente_sem_confirmacao` e conta como falha
     (saída 1), porque alguém precisa conferir.
   - Na reexecução, `falhou` aparece como `falhou_antes`.
5. **Um portão que barra não grava nada em `envios`.** O lembrete é reavaliado na próxima
   execução. Assim, quem foi autorizado depois ou teve o telefone corrigido recebe no mesmo dia,
   se ainda estiver na janela.
6. **Nenhuma conexão de banco aberta durante a rede.** A consulta ao Asaas e a chamada ao
   enviador acontecem fora de transação. A reserva e a conclusão são transações curtas e
   separadas.
7. **Toda leitura e escrita é filtrada por `empresa_id`.** A FK composta
   `(empresa_id, lembrete_id)` impede que um envio aponte para o lembrete de outra empresa.

## Opções consideradas

### Opção A: reservar e depois enviar, no máximo uma vez (escolhida)

| Dimensão | Avaliação |
|----------|-----------|
| Complexidade | Baixa: um índice único, uma reserva e uma atualização |
| Duplicação | Impossível por construção: só quem reservou chama o enviador |
| Perda | Possível: uma queda entre a reserva e o envio deixa `pendente` sem mensagem |
| Familiaridade | Alta: o mesmo padrão do ADR-0001 |

**Prós:** a duplicação é a falha mais cara e fica impossível. É provado por 50 rodadas
concorrentes e por mutantes: sem a UNIQUE, ou com consulta antes de inserir, o teste de
concorrência fica vermelho.
**Contras:** um `pendente` deixado por queda exige conferência manual. Uma falha passageira do
provedor não é reenviada.

### Opção B: enviar e depois registrar

| Dimensão | Avaliação |
|----------|-----------|
| Complexidade | Baixa |
| Duplicação | **Possível**: duas execuções enviam antes de qualquer uma registrar, e uma queda entre o envio e o registro faz a reexecução enviar de novo |

**Prós:** nenhuma mensagem se perde por queda antes do envio.
**Contras:** troca a falha barata (faltar) pela cara (duplicar).

### Opção C: reenvio automático de `falhou` e `pendente` (pelo menos uma vez)

| Dimensão | Avaliação |
|----------|-----------|
| Complexidade | Média: política de tentativas, espera entre elas e limite |
| Duplicação | **Possível**: um `pendente` pode já ter saído, e um timeout do provedor pode esconder um envio que aconteceu |

**Prós:** recupera falhas passageiras sem intervenção.
**Contras:** sem chave de idempotência no provedor, "pelo menos uma vez" significa "às vezes duas".
Pode ser revisto quando o enviador real existir e se o provedor oferecer essa chave.

## Análise de trade-offs

O que decide é o custo assimétrico. Um lembrete que falta custa pouco: o cliente ainda recebe a
fatura do Asaas, e os outros lembretes da régua (D-3, D0, D+3) continuam. Um lembrete duplicado
custa atrito com o cliente final e risco para a reputação do número na Meta. A opção A aceita a
perda rara, numa queda exatamente entre a reserva e o envio, para tornar a duplicação impossível.

## Consequências

- **`pendente` significa "pode ter saído ou não".** Alguém confere à mão (no provedor, quando ele
  existir) e decide. Neste incremento não há comando para isso: a linha fica como está. O
  relatório a mostra, com saída 1, nas execuções **do mesmo dia** do lembrete; a partir do dia
  seguinte ela não aparece mais (o `enviar` só lê os lembretes de hoje) e só a tabela `envios`
  a guarda.
- **`falhou` não volta.** Para reenviar, seria preciso uma ação manual que ainda não existe.
  Declarado como vão.
- **A reserva condicional fecha a corrida com o `planejar`, com a revogação, com a reautorização
  e com a sincronização.** Um lembrete cancelado, um cliente revogado, com opt-out ou reautorizado
  com outro número, ou um telefone que mudou, entre a seleção e a reserva, não é enviado. Um
  cancelamento ou uma revogação que chega **depois** da reserva não impede o envio já reservado:
  a re-checagem no Asaas, feita imediatamente antes, é a última defesa para o pagamento, e para
  a revogação o intervalo é o da reserva até a chamada ao enviador.
- **A janela é conferida de novo antes de cada reserva.** Se ela fecha no meio da execução, os
  lembretes restantes ficam com `fora_da_janela` e a saída é 1.
- **O que pode ser revisto:** a opção C, quando houver enviador real com chave de idempotência, e
  um comando para resolver `pendente` e `falhou` à mão.

## Itens de ação

1. [x] UNIQUE `uq_envios_lembrete` e reserva condicional com `ON CONFLICT DO NOTHING` (migração 0002).
2. [x] Teste de concorrência com barreira e 50 rodadas (`tests/integracao/test_concorrencia_envio.py`).
3. [x] Mutantes: reserva com consulta antes de inserir e sem a UNIQUE (`provas/rodar_provas.py`).
   No Incremento 2.1: reserva sem conferir o número e sem conferir o telefone.
4. [ ] Quando o enviador real existir: verificar se o provedor tem chave de idempotência e rever a
   opção C.
5. [ ] Comando para resolver `pendente` e `falhou` à mão (fora deste incremento).
