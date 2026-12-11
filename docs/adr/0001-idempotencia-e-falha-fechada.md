# ADR-0001: Idempotência pela restrição do banco e falha fechada no planejamento

**Status:** Aceito
**Data:** 2026-12-08
**Decisores:** Gabriel Meira (dono do produto), com implementação de Claude Code

## Contexto

O incremento 1 da Vesper Cobrança responde a uma única pergunta: **o que cobrar hoje**. Ele não
envia nada. A cada execução, `vesper-cobranca planejar`:

1. sincroniza do Asaas (sandbox, só leitura) os clientes e as cobranças de hoje−3 a hoje+3;
2. decide, por uma regra pura, quais lembretes (D-3, D0, D+3 × WhatsApp/e-mail) cabem hoje;
3. **consulta de novo** no Asaas cada cobrança candidata, porque a consulta é a fonte da verdade
   para status e vencimento;
4. grava o plano em `lembretes_planejados`.

As forças em jogo:

- **Ninguém pode ser cobrado do que já pagou.** Um lembrete indevido custa mais do que um lembrete
  que falta, pois gera atrito com o cliente final da empresa e reclamação.
- **A execução pode rodar duas vezes no mesmo dia**, por cron duplicado, reexecução manual ou duas
  máquinas ao mesmo tempo. O resultado não pode ter lembrete duplicado (CA4).
- **O Asaas pode falhar**: timeout, 5xx, 429, JSON malformado, paginação que para no meio.
- A unicidade exigida pela spec é **(cobrança, etapa, canal)**, sem a data.
- O sistema hoje atende uma só empresa (Vesper), mas toda tabela já carrega `empresa_id`.

## Decisão

1. **A idempotência vem da restrição do banco**, não de uma trava da aplicação.
   `UNIQUE (cobranca_id, etapa, canal)` (`uq_lembrete_cobranca_etapa_canal`) mais
   `INSERT … ON CONFLICT (cobranca_id, etapa, canal) DO NOTHING RETURNING`. Duas execuções
   simultâneas que tentam o mesmo lembrete se serializam no índice único do Postgres: uma insere,
   a outra não insere nada e não dá erro. O `RETURNING` diz qual execução criou cada linha (campo
   `novo` da lista do dia). Não há `SELECT` antes do `INSERT` (check-then-insert), nem
   `pg_advisory_lock`, nem tabela de travas.
2. **Falha fechada.** Na dúvida, não se planeja:
   - se a sincronização falha, nada é gravado (tudo ou nada: as duas listagens completas são lidas
     antes de abrir a transação) e o comando sai com código 1;
   - se a consulta de uma cobrança falha (timeout, 5xx, 404, resposta inválida, id divergente),
     aquela cobrança não é planejada, as outras seguem e o comando sai com código 1;
   - status desconhecido ou ausente vira `bloqueada`, não é planejado e o comando sai com código 1;
   - cobrança apagada no Asaas vira `cancelada` e não é planejada.
3. **O plano do dia é recalculado a cada execução e o que saiu dele é cancelado.** Na mesma
   transação da inserção, todo lembrete `planejado` com `data_planejada = hoje` que não está no
   plano recalculado passa a `cancelado`. Isso cobre quem pagou depois da 1ª execução, a consulta
   que falhou agora, o vencimento remarcado e o opt-out novo.
4. **`cancelado` é terminal.** Um lembrete cancelado nunca volta a `planejado`, porque o `ON CONFLICT
   DO NOTHING` não o toca.
5. **Nenhuma chamada de rede com transação ou conexão de banco aberta.** A sequência é: sincronizar
   (rede, depois uma transação), ler as candidatas (conexão curta), consultar no Asaas (sem
   conexão), gravar (uma transação que insere, cancela e atualiza as cobranças). Uma transação
   aberta durante um timeout de 10 s seguraria locks e conexões.
6. **Toda leitura e escrita é filtrada por `empresa_id`**, e FKs compostas
   `(empresa_id, id)` impedem que um lembrete aponte para a cobrança de outra empresa.

## Opções consideradas

### Opção A: restrição única + `ON CONFLICT DO NOTHING` (escolhida)

| Dimensão | Avaliação |
|----------|-----------|
| Complexidade | Baixa: um índice e uma cláusula |
| Custo | Nenhum além do índice |
| Concorrência | Correta por construção: o Postgres serializa no índice único |
| Familiaridade | Alta: padrão comum em Postgres |

**Prós:** não depende de a aplicação lembrar de travar; vale também para inserções feitas fora do
código, como um script manual; provado com 50 rodadas concorrentes e por mutantes (sem a restrição,
o teste de concorrência fica vermelho).
**Contras:** a unicidade sem data é rígida (ver consequências).

### Opção B: consultar antes de inserir (check-then-insert)

| Dimensão | Avaliação |
|----------|-----------|
| Complexidade | Baixa |
| Concorrência | **Incorreta**: duas execuções leem "não existe" e as duas inserem |

**Prós:** intuitiva.
**Contras:** corrida clássica. Passa no teste sequencial e falha no concorrente. É exatamente o
mutante `ca4-consulta-depois-insere-sem-restricao` da prova P1.

### Opção C: trava consultiva (`pg_advisory_lock`) ou tabela de execução

| Dimensão | Avaliação |
|----------|-----------|
| Complexidade | Média: adquirir, soltar, tratar a trava órfã |
| Concorrência | Correta enquanto todo caminho de escrita lembrar de travar |

**Prós:** serializa a execução inteira.
**Contras:** a segurança passa a depender de disciplina do código e não do esquema. Também
acrescenta um modo de falha (trava presa) sem ganho sobre A.

## Análise de trade-offs

A opção A põe a garantia onde ela não pode ser esquecida: no esquema. O preço é que a unicidade
que a spec pede, **(cobrança, etapa, canal) sem data**, também vale para reagendamentos. Ela foi
aceita para este incremento, com a pendência registrada abaixo. Sobre a falha fechada: deixar de
lembrar uma cobrança num dia de instabilidade do Asaas custa menos do que lembrar quem já pagou, e
o código de saída 1 garante que alguém fique sabendo.

## Consequências

- **Mais fácil:** reexecutar o comando quantas vezes quiser no mesmo dia. O resultado converge para
  o plano atual, sem duplicar.
- **Mais fácil:** provar a idempotência com testes: o sequencial (`test_rodar_duas_vezes_nao_duplica`),
  o concorrente com barreira repetido 50 vezes (`test_duas_execucoes_simultaneas_nao_duplicam`) e os
  mutantes de P1.
- **Lembrete cancelado por falha transitória não volta no mesmo dia.** Se a consulta de uma
  cobrança falhar numa reexecução, os lembretes de hoje dessa cobrança viram `cancelado`, e uma
  terceira execução bem-sucedida não os replaneja (`cancelado` é terminal e a restrição impede uma
  nova linha). Isso é aceito: é falha fechada, e o código 1 avisa. Na execução seguinte, o
  lembrete aparece em "Não planejadas" com motivo `cancelado_hoje`; não some em silêncio.
- **(2026-12-11, produção parte 2a) Falha geral sai com 1; falha parcial, com 3.** O código 1
  fica para a falha geral: a sincronização ou o planejamento não chegou ao fim (falha da
  sincronização, banco indisponível, erro inesperado). O `planejar` concluído com falhas parciais
  (reconsulta que falhou, id divergente ou fora do formato, status desconhecido, registro
  rejeitado na sincronização) sai com 3 (`CODIGO_FALHA_PARCIAL`). O agendador tenta de novo só o
  1, até 4 vezes no dia: a cobrança cuja reconsulta falhou já teve os lembretes de hoje
  cancelados, e `cancelado` é terminal, então uma nova rodada não a recupera e, num dia de Asaas
  instável, cancelaria mais. Os trechos deste ADR que dizem "código 1" para a falha parcial ficam
  como registro do incremento 1; a regra vigente é esta.
- **PENDÊNCIA OBRIGATÓRIA antes de vender o sistema para outra empresa: o vencimento remarcado não
  replaneja uma etapa já usada.** Como a unicidade é (cobrança, etapa, canal) sem data, se uma
  cobrança teve D0 planejado e depois foi remarcada para outro dia, o novo D0 não é planejado, pois
  o `ON CONFLICT` o descarta. O caso aparece em "Não planejadas" com motivo `etapa_ja_usada` e a
  data em que a etapa foi usada, então ele fica visível no relatório. Para a Vesper, com volume baixo e acompanhamento direto, isso é aceito
  neste incremento. Antes de outra empresa usar o sistema, a decisão precisa ser revista, por exemplo
  incluindo o vencimento na chave de unicidade, e isso exige nova spec e nova migração.
- **Assimetria declarada: falha na sincronização × falha na consulta.** Se a **sincronização**
  falhar numa reexecução, nada é gravado e os lembretes já planejados no dia **continuam
  `planejado`**. Se a **consulta** de uma cobrança falhar, os lembretes de hoje dessa cobrança são
  **cancelados**. A assimetria é aceita e declarada, sem mudança de código neste incremento: nos dois
  casos o comando sai com código 1, e nada é enviado no incremento 1.
- **A revisitar:** quando houver envio (incremento futuro), o envio deve ler só os lembretes
  `planejado` de hoje e marcar o estado do envio numa coluna ou tabela própria, sem reaproveitar
  `cancelado`. **O envio também precisa consultar a cobrança de novo logo antes de enviar.** Entre
  a consulta do planejamento e a gravação há uma janela: com duas execuções simultâneas, uma pode
  ver "paga" e cancelar, enquanto a outra, que viu "em aberto" segundos antes, grava `planejado`
  depois. Neste incremento nada é enviado, então a janela não tem efeito.

## Itens de ação

1. [x] Restrição `uq_lembrete_cobranca_etapa_canal` e FKs compostas por empresa (migração 0001).
2. [x] `planejar` com inserção idempotente, cancelamento do dia e atualização das cobranças numa
   única transação.
3. [x] Teste de concorrência com barreira, 50 rodadas.
4. [ ] Mutantes de CA4 em P1 (sem restrição; check-then-insert; check-then-insert sem restrição).
5. [ ] **Antes de vender para outra empresa:** rever a unicidade sem data (pendência acima).
