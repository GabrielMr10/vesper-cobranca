# Spec — Vesper Cobrança, Incremento 1: "saber o que cobrar" (sem enviar nada)

Consolidação do prompt original + respostas de alinhamento (A–E, ajustes 1–12, adendos)
+ mudança de escopo, todos de 2026-12-08. Em caso de conflito, vale a seção "Decisões".

## Objetivo
A Vesper recebe pelo Asaas. Este incremento descobre, a cada dia, quais cobranças devem
receber qual lembrete. NADA é enviado. O envio será outro comando, em outro incremento.
O sistema é usado só pela Vesper, mas o modelo já nasce com `empresa_id` em todas as tabelas
(a Vesper é a única empresa, criada pela migração). Sem cadastro de empresas, login, painel ou
chave do Asaas por empresa: uma única chave, lida do .env.

## Stack e ambiente
- Python 3.13 (local e CI). PostgreSQL 17, SQLAlchemy 2.0 + Alembic, pytest. Sem FastAPI.
- Postgres local via Docker; no CI, service container.
- Dinheiro sempre em centavos (int) ou Decimal. Nunca float.
- Fuso America/Sao_Paulo. "Agora" injetado; nenhum datetime.now() solto na lógica.
- Chave do Asaas só por variável de ambiente (.env no .gitignore); nunca em log nem no repo.
  A leitura do .env pelo Claude Code está bloqueada: quem lê a chave é o programa.
- Desenvolvimento em Windows (PowerShell); CI em Linux. Dependência `tzdata`.
  `.gitattributes` com `* text=auto eol=lf`. Testes passam nos dois.
- Ferramenta que não funcione no 3.13: não trocar versão; declarar e perguntar.

## Escopo
1. Modelo (migração Alembic). Toda tabela tem `empresa_id` obrigatório:
   - empresas (seed: Vesper, a única).
   - clientes: id Asaas, nome, telefone, e-mail, optout_whatsapp, optout_email.
     Único (empresa_id, id Asaas).
   - cobrancas: id Asaas, cliente, valor_centavos, vencimento (date), status_asaas,
     status_interno, atualizado_em. Único (empresa_id, id Asaas).
   - lembretes_planejados: cobranca_id, etapa (D-3, D0, D+3), canal (whatsapp, email),
     data_planejada, status (planejado, cancelado), criado_em. Único (cobranca_id, etapa, canal).
   - Coerência entre empresas garantida pelo banco: cobrança → (empresa, cliente) e
     lembrete → (empresa, cobrança) por chave estrangeira composta. Toda consulta filtra por empresa.
2. Sincronização com o Asaas SANDBOX, só leitura: clientes e cobranças, paginação completa.
3. Mapeamento de status (tabela aprovada, decisão B).
4. Regra dos lembretes (função pura): (cobrança, cliente, hoje) → etapas de HOJE.
   D-3 = vencimento − 3 dias corridos; D0 = vencimento; D+3 = vencimento + 3.
   Só a etapa de hoje (D-3 perdido não é planejado atrasado). em_aberto e vencida são
   cobráveis; a etapa vem só da data. Paga/cancelada/bloqueada → nada. Opt-out do canal → nada
   naquele canal.
5. Checagem antes de planejar: para cada cobrança que a regra lembraria hoje, consultar DE NOVO
   a cobrança no Asaas. A consulta é a fonte da verdade para status E vencimento; se o vencimento
   mudou, a regra roda de novo com a data nova. Paga/cancelada → não planeja. Apagada ou não
   encontrada → não planeja e registra o motivo. Falha (timeout, 5xx, JSON malformado) → não
   planeja e registra o motivo (falha fechada).
6. Comando `vesper-cobranca planejar` (sem parâmetros): data = hoje em São Paulo pelo relógio
   injetado; grava em lembretes_planejados; imprime o resumo; não envia nada. Duas execuções no
   mesmo dia não duplicam nada.

## Fora de escopo
Enviar WhatsApp/e-mail; webhooks; IA; interface; split; Pix na mensagem; produção do Asaas;
cadastro de empresas, login, painel, chave do Asaas por empresa; tabela de auditoria. Se algo disso parecer necessário: parar e perguntar.

## Decisões de alinhamento
- **A (Git):** commit inicial em `main` só com .gitignore, .gitattributes e README; push de main.
  Nenhum código em main. Trabalho em `feat/cobranca-incremento-1`; PR para main, sem merge.
- **B (status):** tabela abaixo. Confirmar os 14 status na referência oficial (confirmados em
  2026-12-08 em docs.asaas.com/reference/retrieve-a-single-payment: exatamente estes 14) e
  declarar o que não for confirmado. Teste em tabela cobrindo cada status, um por um, mais um
  inventado e um ausente.

  | interno | Asaas |
  |---|---|
  | em_aberto | PENDING |
  | vencida | OVERDUE |
  | paga | RECEIVED, CONFIRMED, RECEIVED_IN_CASH, DUNNING_RECEIVED |
  | cancelada | REFUNDED; qualquer status com `deleted=true` |
  | bloqueada (conhecido; log WARNING com motivo) | REFUND_REQUESTED, REFUND_IN_PROGRESS, CHARGEBACK_REQUESTED, CHARGEBACK_DISPUTE, AWAITING_CHARGEBACK_REVERSAL, DUNNING_REQUESTED, AWAITING_RISK_ANALYSIS |
  | bloqueada (desconhecido/ausente; log ERROR de alerta) | qualquer outro valor, inclusive ausente |

- **C (comando):** sem `--dry-run` e sem `--data`.
- **D (mutmut):** em container Linux com Python 3.13; Dockerfile/comando no repositório.
  Escopo: regra, checagem, mapeamento de status, conversão de dinheiro. Relatório separa mortos,
  sobreviventes, timeouts e "sem teste"; "sem teste" conta como não provado.
- **E (sandbox):** escrita autorizada só no teste de integração marcado e manual, com travas:
  só o endereço do sandbox; pagar só via "(Apenas sandbox) Confirmar o pagamento"
  (`POST /v3/sandbox/payment/{id}/confirm`); proibido "confirmar recebimento em dinheiro";
  dados fictícios com prefixo TESTE-VESPER e `notificationDisabled=true` no cliente; apagar o que
  criou ao final, mesmo se o teste falhar, e relatar se a limpeza funcionou.
- **Ajustes 1–12** (aceitos): JSON → Decimal → centavos, mais de 2 casas bloqueia; sync nunca
  sobrescreve opt-out; sem contato no canal = sem etapa naquele canal; telefone = `mobilePhone`;
  ordem sync → regra → checagem → grava; falha de sync em qualquer página desfaz tudo e nada é
  planejado; janela de sync = vencimento em [hoje−3, hoje+3]; rerun cancela lembrete de quem
  pagou (cancelado nunca volta a planejado); idempotência pela restrição única + ON CONFLICT DO
  NOTHING; códigos de saída 0/1/2; trava de sandbox, chave nunca impressa, User-Agent genérico;
  respostas falsas baseadas na doc (hipótese declarada); motivo = log + resumo (sem tabela).
- **Adendo CA4:** além do mutante "sem restrição única", mutante "consulta se existe e depois
  insere" — só falha com execuções simultâneas; mostrar o teste de concorrência VERMELHO. O teste
  força colisão (barreira) e repete (≥ 50). Critério: nenhum duplicado E as duas execuções
  terminam sem erro.
- **Escopo de empresa (decisão final, revertendo a remoção anterior):** `empresa_id` obrigatório
  em todas as tabelas; tabela `empresas` com seed da Vesper como única empresa; chaves únicas
  (empresa_id, id do Asaas). Uso só pela Vesper: sem cadastro de empresas, login, painel ou chave
  por empresa; uma única chave do Asaas, lida do .env.

- **Aprovação final (2026-12-08):** plano aprovado; FKs compostas e testes de isolamento entre
  empresas aprovados; decisões 1–7 aprovadas:
  1. Cobrança não encontrada na consulta → não planeja, saída 1; `deleted=true` → não planeja, saída 0.
  2. Falha na consulta numa reexecução cancela o lembrete planejado do dia (cancelado é terminal).
  3. Vencimento remarcado não replaneja etapa já usada (unicidade da spec). Aceito para agora;
     **pendência obrigatória antes de vender o sistema para outra empresa** (ADR + vãos).
  4. `notificationDisabled` do Asaas não é opt-out.
  5. Sandbox: CPF fictício com dígitos válidos; se o Asaas recusar apagar a cobrança paga, ela
     fica com prefixo TESTE-VESPER, é relatada e não é estornada.
  6. Concorrência: barreira no fake a cada consulta; 3 mutantes de CA4.
  7. A suíte falha se houver skip/xfail; `sandbox` é desselecionado. Adendo: o relatório mostra
     quantos testes rodaram no CI e quantos ficaram de fora pelo marcador; os de fora devem ser só
     os de sandbox, listados por nome.
- **Vão declarado (sem mudar código):** se a sincronização falhar numa reexecução, os lembretes já
  planejados no dia continuam "planejado", diferente da falha na consulta, que cancela (ADR + vãos).
- **Regra permanente:** em nenhuma hipótese remover `empresa_id` (ou afrouxar restrição, ou apagar
  teste) para fazer uma verificação passar.
- **Execução:** nativa, tarefa por tarefa, com revisão final na tarefa 15. Sair do plano ou do
  escopo → parar e perguntar.

## Critérios de aceite (todos obrigatórios, com evidência)
- CA1. Quem já pagou nunca entra na lista do dia, inclusive se pagou entre a sincronização e a checagem.
- CA2. Opt-out respeitado por canal.
- CA3. Status desconhecido ou ausente bloqueia a cobrança.
- CA4. Rodar "planejar" duas vezes, inclusive duas execuções simultâneas, não duplica lembretes.
- CA5. Fronteira de fuso: cobrança que vence "hoje" em São Paulo é D0 mesmo com o servidor em UTC.
  Testar 20:59, 21:00 (meia-noite UTC), 23:59 e 00:00 de São Paulo.
- CA6. D-3 perdido não é planejado atrasado.
- CA7. Falha do Asaas (timeout, 500, JSON malformado, paginação que para no meio) => não planeja
  aquela cobrança, registra o motivo, e o comando termina com código ≠ 0.
- CA8. Nenhum float no caminho do dinheiro.
- CA9. A chave do Asaas não aparece em nenhum log nem saída de teste.

## Provas exigidas
- P1. Mutação manual para CA1, CA3, CA4 (dois mutantes, ver adendo) e CA5: saída VERMELHA com o
  bug, VERDE sem ele; as duas no relatório.
- P2. mutmut nos módulos da decisão D; sobrevivente sem justificativa = não pronto.
- P3. CI no GitHub Actions do zero (Postgres em container, sem estado local, sem rede para o
  Asaas; respostas gravadas/fakes). Link/log da execução verde.
- P4. Teste de integração contra o sandbox: separado do CI, marcado, manual. Dizer se rodou e o
  resultado.
- P5. Nenhum teste pulado (skip/xfail) sem constar no relatório com o motivo.

## Relatório final (descrição do PR)
1. O que foi feito (≤ 10 linhas). 2. Tabela CA1–CA9: critério | teste | evidência.
3. Saídas vermelho/verde (P1). 4. Resultado do mutmut (P2). 5. CI (P3) e sandbox (P4).
6. VÃOS DECLARADOS (não coberto; hipótese vs medição; toda suposição sobre a API do Asaas).
7. O que quebra se este código estiver errado.
