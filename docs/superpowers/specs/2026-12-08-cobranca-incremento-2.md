# Spec — Vesper Cobrança, Incremento 2: "enviar os lembretes do dia por WhatsApp" (ENVIO FALSO)

Junta o prompt do dono, as 9 recomendações aprovadas, os três acréscimos e os adendos, todos de
2026-12-08. Em caso de conflito, vale a seção "Decisões de alinhamento". As pendências P-A e
P-B foram respondidas pelo dono na aprovação do plano (seção "Pendências respondidas").

## Objetivo
O Incremento 1 (em `main`) planeja os lembretes do dia em `lembretes_planejados`. Este incremento
decide e registra o **envio** dos lembretes de WhatsApp de hoje. O único enviador é um **falso**,
que só registra as chamadas, e **nada chama a Meta**.

O número de envio, o token e o endereço do webhook ainda não foram decididos; é uma decisão da
plataforma Vesper. Por isso este incremento não tem token, nem variável de token, nem chamada à
Meta. O e-mail fica para um incremento próprio.

## Regras que continuam valendo (do Incremento 1)
- Mesma stack: Python 3.13, uv, PostgreSQL 17, SQLAlchemy 2 + Alembic, psycopg 3, httpx, pytest.
- Relógio injetado (`Relogio`), fuso America/Sao_Paulo, nenhum relógio solto na lógica.
- Nada de float: dinheiro em centavos (`int`) ou `Decimal`.
- `empresa_id` em tudo: toda tabela nova, consulta e escrita; FKs compostas por empresa.
- Falha fechada: na dúvida, não envia.
- Logs sem telefone, sem e-mail e sem segredo. Formato `evento chave=valor`.
- Todo `docker compose` roda com `--env-file` apontando para um arquivo vazio.
- Nunca rodar comando que imprima variáveis de ambiente ou configuração resolvida (`env`,
  `printenv`, `set`, `Get-ChildItem env:`, `docker compose config`, `docker inspect`).
- O `.env` não é aberto por Claude Code.
- Nenhuma conexão de banco aberta durante chamadas de rede (ADR-0001, item 5).

## Escopo
1. **Migração 0002**, escrita à mão e com downgrade testado:
   - `clientes.autorizado_whatsapp` (bool, not null, default false) e
     `clientes.autorizado_whatsapp_em` (timestamptz, null);
   - tabela `envios`: `empresa_id`, `lembrete_id` (UNIQUE), `canal`, `modelo`, `status`
     (`pendente`, `enviado`, `falhou`), `motivo`, `id_provedor` (null), `criado_em`,
     `atualizado_em`, com FK composta por empresa, como no Incremento 1;
   - a sincronização nunca sobrescreve `autorizado_whatsapp` nem `autorizado_whatsapp_em`.
2. **Comandos de autorização:**
   - `vesper-cobranca autorizar-whatsapp <id do cliente no Asaas>`;
   - `vesper-cobranca revogar-whatsapp <id do cliente no Asaas>`.

   Eles gravam ou limpam `autorizado_whatsapp` e `autorizado_whatsapp_em`.
3. **Comando `vesper-cobranca enviar`** (sem parâmetros), para os lembretes com `canal = whatsapp`,
   `status = planejado` e `data_planejada = hoje` em São Paulo:
   - **a) Janela de envio:** só envia com o relógio entre 08:00 (inclusive) e 20:00 (exclusive),
     horário de São Paulo. Fora dela, nada é enviado, a mensagem é clara e o código é 2.
   - **b) Portões**, nesta ordem e por lembrete. Se qualquer um falhar, o lembrete não é enviado e
     o motivo é registrado:
     1. cliente com `autorizado_whatsapp = true` e `optout_whatsapp = false`;
     2. telefone válido em formato brasileiro, normalizado para E.164;
     3. **consulta de novo no Asaas** logo antes de enviar, reaproveitando a checagem do
        Incremento 1. Cobrança paga, cancelada, bloqueada, apagada, não encontrada ou com falha na
        consulta não é enviada. Com o vencimento atual, a etapa de hoje tem de continuar a mesma;
        se mudou, o motivo é `etapa_mudou`;
     4. link da fatura (`invoiceUrl` da cobrança consultada) com https e domínio do Asaas.
        Ausente ou fora disso, não envia.
   - **c) Reserva antes de enviar:** `INSERT` em `envios` com status `pendente` e
     `ON CONFLICT (lembrete_id) DO NOTHING`. Só quem reservou chama o enviador. Depois, a reserva
     vira `enviado` (com `id_provedor`) ou `falhou` (com motivo). A garantia é **"no máximo uma
     vez"**: um envio `pendente` ou `falhou` nunca é reenviado automaticamente, nem na
     reexecução. Isso é declarado.
   - **d) Modelo por etapa:**
     - D-3 → `vesper_lembrete_vencimento`;
     - D0 → `vesper_vencimento_hoje`;
     - D+3 → `vesper_fatura_em_aberto`.

     Os parâmetros, nesta ordem, são `{{1}}` nome do cliente, `{{2}}` valor (`R$ 1.234,56`),
     `{{3}}` vencimento (`dd/mm/aaaa`) e `{{4}}` link. Nenhum parâmetro pode ser vazio nem ter
     quebra de linha, tab ou mais de 4 espaços seguidos.
   - **e) Saída:** começa com `ENVIO FALSO — nenhuma mensagem saiu` e lista os enviados e os não
     enviados (com motivo), **sem telefone**.
4. **Enviador:** interface `EnviadorWhatsApp` (Protocol). A única implementação é o
   `EnviadorFalso`, que registra as chamadas e pode simular falha. O comando só aceita o falso.
5. **Modelos:** os três modelos ficam como rascunho em `docs/modelos-whatsapp.md` (categoria
   Utilidade, idioma `pt_BR`), e o mesmo texto fica no código para montar a pré-visualização.
   `[contato]` continua como marcador, a ser preenchido ao criar os modelos na Meta.

   O texto de cada modelo está abaixo. As quebras de linha seguem a leitura da P-A, aprovada.

   **vesper_lembrete_vencimento**
   ```text
   Olá, {{1}}! Passando para lembrar que a fatura da Vesper no valor de {{2}} vence em {{3}}. Você pode pagar por este link: {{4}}
   Se já pagou, desconsidere esta mensagem. Dúvidas ou para não receber estes lembretes, fale com a Vesper pelo [contato].
   ```

   **vesper_vencimento_hoje**
   ```text
   Olá, {{1}}! A fatura da Vesper no valor de {{2}} vence hoje, {{3}}.
   Link para pagamento: {{4}}
   Se já pagou, desconsidere esta mensagem. Dúvidas ou para não receber estes lembretes, fale com a Vesper pelo [contato].
   ```

   **vesper_fatura_em_aberto**
   ```text
   Olá, {{1}}. Ainda não identificamos o pagamento da fatura da Vesper no valor de {{2}}, que venceu em {{3}}. Para pagar, use este link: {{4}}
   Se já pagou, desconsidere esta mensagem. Dúvidas ou para não receber estes lembretes, fale com a Vesper pelo [contato].
   ```

## Fora de escopo (não fazer)
- Cliente HTTP da Meta, token, webhook, número real e criação dos modelos na Meta.
- E-mail, agendador, produção, IA e Pix.
- Mudança na regra de planejamento do Incremento 1.

Se algo disso parecer necessário, **parar e perguntar**.

## Decisões de alinhamento (aprovadas em 2026-12-08)
1. **Portão que barra não grava em `envios`.** O motivo vai para a saída e para o log. A
   reexecução avalia o lembrete de novo: um cliente autorizado às 10h recebe na execução das
   11h. Só a reserva cria linha em `envios`.
2. **Códigos de saída.**
   - **0** para bloqueio legítimo: não autorizado, opt-out, paga, cancelada, apagada, bloqueada
     conhecida, `etapa_mudou`, já enviado antes e reservado por outra execução.
   - **1** para falha: consulta falhou, não encontrada, status desconhecido e enviador falhou.
   - **1** também para dado ruim de cliente autorizado: telefone, link ou parâmetro inválido.
   - **2** para uso ou configuração inválida e para fora da janela no início.
3. **A janela é conferida no início e de novo antes de cada reserva.** No início, fora da janela
   dá código 2 e nada é consultado nem enviado. Se a janela fechar no meio da execução, o que
   sobrar sai com motivo `fora_da_janela` e código 1, porque o lembrete de hoje se perde.
4. **Link: lista exata de hosts, ligada ao ambiente.** Com a API do sandbox, só o host de fatura do
   sandbox; o de produção só quando produção existir. O host do sandbox foi **medido**:
   `sandbox.asaas.com` (P-B).
5. **Telefone: só celular brasileiro.** DDD válido + 9 + 8 dígitos, com ou sem `55`/`+55` e
   pontuação, normalizado para `+55DD9XXXXXXXX`. Fixo, número estrangeiro ou DDD inexistente
   saem como `telefone_invalido`.
6. **CA8 sem grep ingênuo por "token"**, porque o `src/` já tem `access_token`, o header do Asaas.
   Em vez disso:
   - uma lista fechada das variáveis de ambiente lidas (`VESPER_DATABASE_URL`, `ASAAS_API_KEY`,
     `ASAAS_BASE_URL`);
   - nenhuma outra ocorrência de "token" em `src/` além de `access_token`;
   - nenhuma ocorrência de `graph.facebook.com` nem de `facebook.com` em `src/`.
7. **Autorização.**
   - Autorizar quem já está autorizado mantém a data original e avisa.
   - Cliente que não está no banco faz o comando sair com código 2 e a mensagem "rode `planejar`
     antes".
   - `revogar` põe `false` e apaga a data.
   - Cada evento vai para o log só com o id do Asaas.
   - **VÃO declarado:** não há histórico de consentimento, e a revogação apaga a data da
     autorização (adendo do dono).
8. **Dados da mensagem.** Valor, vencimento e link vêm da cobrança consultada na hora, que é a
   fonte da verdade. O nome vem do banco. O `enviar` só grava em `envios`: não cancela lembretes
   nem atualiza cobranças, porque isso continua sendo trabalho do `planejar`.
9. **Pré-visualização.** Cada enviado mostra o texto montado (nome, valor, data e link; sem
   telefone). Isso existe **só no modo falso**. **VÃO declarado:** no envio real, o link da fatura
   não pode ir para log nem para a saída, porque dá acesso à fatura do cliente (adendo do dono).

**Acréscimos aprovados:**
- **P1 endurecido:** o vermelho só vale se for uma falha de asserção do teste-alvo, na fase de
  execução do teste. Erro de coleta, erro de fixture e erro de ambiente não contam. Isso fecha o
  achado M8 do Incremento 1.
- **mutmut ampliado:** além de janela, portões e parâmetros, inclui telefone e link.
- **Modelos sem divergência:** um teste garante que o texto em `docs/modelos-whatsapp.md` é
  idêntico ao do código.

## Documentação conferida (2026-12-08): hipótese × confirmado

| Ponto | Fonte oficial | Situação |
|---|---|---|
| Host do `invoiceUrl` em produção | Exemplos de `invoiceUrl` nas referências "Create new payment" e "Retrieve a single payment" (`https://www.asaas.com/i/080225913252`) e no guia "Redirection after payment" (`https://www.asaas.com/i/IDENTIFIER?autoRedirect=true`) | Só aparece em exemplo; a documentação não diz que é o domínio de produção |
| Host do `invoiceUrl` no sandbox | Não consta em nenhuma página lida. A página "Sandbox" cita `sandbox.asaas.com` só para criar conta | **Medido** em 2026-12-08T16:47:52Z: `https://sandbox.asaas.com/i/...`, com 1 GET só de leitura da cobrança `pay_0_rieelhiy4gi079` pelo `ApiAsaas` (`provas/medir_host_fatura.py` → `provas/saidas/host-fatura-sandbox.txt`) |
| Parâmetro sem quebra de linha, tab ou mais de 4 espaços seguidos | **Não consta** nas páginas oficiais da Meta lidas (códigos de erro, fundamentos de modelos, componentes). Vem da documentação da Twilio e de relatos de integradores | **Assumida, não confirmada** |
| Parâmetro vazio proibido; tamanho máximo de parâmetro | Não consta nas páginas oficiais lidas | **Assumida** |
| Corpo do modelo com até 1024 caracteres | Página de componentes: "Maximum of 1024 characters." | Confirmado (para o corpo do modelo) |
| Variável no início ou no fim do corpo é proibida | Erro 2388299: "Variables cannot be at the start or end of the template." | Confirmado; os três modelos respeitam, e há teste |
| Parâmetros numerados a partir de 1, na ordem do texto | Página de componentes | Confirmado; há teste |
| Lembrete de pagamento como Utilidade | O exemplo oficial mais próximo está nas diretrizes de Utilidade ("Reminder: Your monthly payment for {{service}} will be billed on {{date}}…"). Não há menção explícita a "lembrete de pagamento" | A Meta pode reclassificar: declarado |
| `pt_BR` = português do Brasil | Página de idiomas suportados: "Portuguese (BR) \| `pt_BR`" | Confirmado |

## Pendências respondidas (aprovação do plano, 2026-12-08)
- **P-A, quebras de linha dos modelos: aprovada como está.** Os textos colados vieram quebrados a
  cada ~70 caracteres. Uma quebra no meio da frase é só a largura da mensagem e foi removida; uma
  quebra entre frases é intencional e foi mantida. No `vesper_fatura_em_aberto`,
  "use este link: {{4}}" fica na mesma linha, como no `vesper_lembrete_vencimento`.
- **P-B, host do link no sandbox: opção (a), medido antes da Task 1.**
  - **Como:** um único GET, só de leitura, da cobrança `pay_0_rieelhiy4gi079` (a "B" do
    Incremento 1), feito pelo `ApiAsaas` com a chave lida do `.env` pelo programa. Sem abrir o
    `.env` e sem docker compose.
  - **O que foi gravado:** só o esquema, o host e o 1º segmento do caminho, nunca o link inteiro.
  - **Resultado:** `https://sandbox.asaas.com/i/...`, igual à hipótese, então o plano não muda.
  - **Evidência:** `provas/saidas/host-fatura-sandbox.txt`.
  - **Continua sem medição:** o host de produção (`www.asaas.com`, que aparece só em exemplo na
    documentação). Ele não é habilitado neste incremento.

## Critérios de aceite (todos com evidência)
- **CA1.** Só envia para cliente autorizado e sem opt-out. Todo cliente começa não autorizado, e
  a sincronização não muda isso.
- **CA2.** Janela: 07:59 não envia, 08:00 envia, 19:59 envia e 20:00 não envia, sempre no horário
  de São Paulo com o servidor em UTC.
- **CA3.** Quem pagou não recebe, mesmo que tenha pagado depois do `planejar`. A consulta ao Asaas
  é feita logo antes de cada envio, e uma falha na consulta impede o envio.
- **CA4.** O mesmo lembrete nunca é enviado duas vezes. Em duas execuções, inclusive simultâneas
  (barreira, 50 rodadas ou mais), o enviador falso recebe exatamente 1 chamada por lembrete.
- **CA5.** Modelo certo por etapa e parâmetros exatos (nome, valor, data e link). Parâmetro
  inválido impede o envio.
- **CA6.** Se o enviador falha, aquele envio fica `falhou` com motivo, os outros seguem, a saída
  é 1 e a reexecução não reenvia.
- **CA7.** Não envia lembrete cancelado, de outro dia, de e-mail nem de outra empresa. O
  isolamento é testado com uma segunda empresa.
- **CA8.** Nenhuma chamada à Meta e nenhum segredo novo: não existe token nem variável de token,
  e `graph.facebook.com` não aparece em `src/`.

## Provas exigidas (relato de "passou" não é aceito)
- **P1.** Mutação manual, com saída VERMELHA com o bug e VERDE sem ele, para:
  - CA1: sem o portão de autorização;
  - CA2: janela com `<=` em 20:00, e janela calculada em UTC;
  - CA3: sem a consulta antes de enviar;
  - CA4: reserva "consulta e depois insere", e reserva sem UNIQUE.

  O vermelho tem de ser falha de asserção do teste-alvo, não erro de ambiente.
- **P2.** mutmut nos módulos novos de lógica pura: janela, portões, montagem de parâmetros,
  telefone e link. Sobrevivente sem justificativa significa "não pronto".
- **P3.** CI verde do zero.
- **P4.** Não há teste contra a Meta neste incremento, e isso é declarado.
- **P5.** Nenhum teste pulado.

## Relatório final (descrição do PR), no mesmo formato do Incremento 1
1. O que foi feito (até 10 linhas).
2. Tabela CA1–CA8.
3. P1.
4. P2.
5. CI.
6. VÃOS DECLARADOS. Inclui pelo menos:
   - "no máximo uma vez";
   - regras da Meta assumidas e não medidas;
   - domínios do link;
   - lembretes de e-mail ficam planejados sem envio;
   - não há histórico de consentimento, e a revogação apaga a data;
   - no envio real, o link não pode ir para log nem para a saída.
7. O que quebra se estiver errado.

## Git
Branch `feat/cobranca-incremento-2`, a partir de `main`. Ao final: commit e push da branch e PR
para `main` com o relatório. **Sem merge.**
