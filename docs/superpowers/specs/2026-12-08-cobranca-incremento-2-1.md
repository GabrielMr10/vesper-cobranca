# Spec — Vesper Cobrança, Incremento 2.1: autorização de WhatsApp presa ao NÚMERO

Junta o prompt do dono (achado M10 do PR #2), as respostas 1–7 de 2026-12-08, os três detalhes
que propus depois delas e os pontos N1–N8. O dono aprovou tudo em 2026-12-08, com os três ajustes
da seção "Ajustes do dono na aprovação", que **prevalecem** sobre N2 e N8 e sobre qualquer outro
trecho desta spec.

## Objetivo
Hoje a autorização de WhatsApp vale para o **cliente**. Se o celular muda no Asaas, o número novo
recebe sem nunca ter autorizado. Decisão do dono: a autorização passa a valer **só para o número
que autorizou**. Um assunto só. O envio continua **falso**; nada chama a Meta.

## Regras que continuam valendo (Incrementos 1 e 2)
- Relógio injetado, fuso America/Sao_Paulo, nenhum relógio solto; nada de float.
- `empresa_id` em toda tabela, consulta e escrita.
- Falha fechada: na dúvida, não envia.
- Logs e saída sem telefone, sem e-mail e sem segredo (formato `evento chave=valor`).
- Todo `docker compose` com `--env-file` apontando para um arquivo vazio; nunca rodar comando que
  imprima variáveis de ambiente ou configuração resolvida; o `.env` não é aberto.
- Nenhuma conexão de banco aberta durante chamadas de rede.
- Onde existe `time.tzset`, os testes rodam em Asia/Tokyo (`tests/conftest.py`).
- Proibido afrouxar restrição, CHECK ou FK, remover `empresa_id` ou apagar teste para uma
  verificação passar.

## Escopo
1. **Migração 0003**, escrita à mão, com downgrade testado:
   - `clientes.autorizado_whatsapp_telefone` (text, null): o número autorizado, em E.164.
   - CHECK de coerência **estrito** (resposta 1), substitui `ck_clientes_autorizacao_whatsapp`:
     `true` exige número e data preenchidos; `false` exige os dois nulos.
   - CHECK de formato `ck_clientes_autorizado_whatsapp_telefone_formato`: número nulo ou
     `^\+55[1-9]{2}9[0-9]{8}$` (nenhum DDD tem zero; celular começa com 9). Toda saída de
     `celular_e164` casa com esse padrão.
   - Autorizações existentes não têm número: a migração as **revoga** (flag `false`, data e
     número nulos) e informa a quantidade. Não deduz o número a partir do telefone atual.
2. **`autorizar-whatsapp <id Asaas>`** (respostas 2 e 4):
   - o comando **pergunta** o celular de forma interativa; o número nunca vem na linha de
     comando, nunca aparece na saída nem no log;
   - normaliza o número digitado com a mesma regra do envio (`celular_e164`) e o compara com o
     telefone do cliente no banco, também normalizado;
   - recusa com **código 2, sem mudar nada**, se o cliente não tem celular válido, se o número
     digitado não é celular válido ou se os dois são diferentes;
   - grava o número normalizado e a data;
   - já autorizado com o **mesmo** número: mantém a data original e avisa;
   - já autorizado com **outro** número: é um novo consentimento; grava o número novo e a data
     nova, e avisa.
3. **`revogar-whatsapp`**: limpa flag, número e data.
4. **`enviar`, portão do número autorizado:** só envia se o número de destino (o telefone atual,
   normalizado) for **igual** ao número autorizado. Diferente: não envia, motivo
   `telefone_mudou_desde_autorizacao`, **saída 1** (alguém precisa reautorizar ou revogar).
5. **Reserva:** o EXISTS da reserva (PR #2) passa a exigir também:
   - o número autorizado é o número de destino desta mensagem (item 5 do prompt);
   - `clientes.telefone` é o mesmo texto lido no início da execução (resposta 2).

   Qualquer um que falhe: não reserva, não envia.
6. **A sincronização nunca toca** nenhum campo de autorização (flag, data, número).

## Fora de escopo
Envio real, Meta, e-mail, histórico de consentimento, mudanças na janela ou nos modelos. Se algo
disso parecer necessário: parar e perguntar.

## Decisões (respostas do dono, 2026-12-08)
1. CHECK estrito (true ⇒ número e data; false ⇒ os dois nulos) e CHECK de formato
   `^\+55[1-9]{2}9[0-9]{8}$`, testado com valores fora do formato.
2. A reserva também exige `clientes.telefone` igual ao texto lido no início. O CA6 ganha essa
   segunda forma da corrida.
3. P1 ganha o mutante (c), sem as duas conferências do número, com o sintoma "mensagem para o
   número novo". (a) e (b) ficam com os sintomas reais deles. O patch
   `envio-ca1-sem-autorizacao` é refeito.
4. `autorizar-whatsapp <id>` pergunta o celular (não vem na linha de comando); normaliza;
   diferente do telefone do banco normalizado ⇒ código 2 e nada muda; nunca mostra o número; nos
   testes a entrada é injetada. VÃO: se o número do Asaas estiver errado, corrigir no Asaas e
   sincronizar antes de autorizar.
5. Ordem dos portões no `enviar`: envio anterior → autorização e opt-out → celular válido →
   **número autorizado = destino** → consulta ao Asaas → (o resto, como no Incremento 2).
6. A migração informa a quantidade revogada numa linha de log, sem telefone.
7. A comparação do número fica num portão puro em `envio/portoes.py`, alvo do mutmut.

Os três detalhes que propus depois das respostas:
- **D1.** O celular é lido sem eco (`getpass`). Erro de digitação cai em "número diferente"
  (código 2).
- **D2.** Sem terminal interativo (entrada redirecionada, como `echo … | vesper-cobranca …`), o
  comando recusa com código 2 e nada muda.
- **D3.** A leitura do telefone do cliente e a gravação ficam numa transação só, com a linha do
  cliente travada (`SELECT … FOR UPDATE`). Se uma sincronização mudar o telefone enquanto o
  operador digita, o número digitado é comparado com o telefone **novo**; se não bater, código 2.

## Pontos para aprovação (decididos por mim ao desenhar; mudam se o dono disser)
- **N1. Onde o mutante (b) aparece.** Com a conferência do telefone na reserva (resposta 2), o
  número autorizado só fica diferente do destino **sem o telefone mudar** num caso que os
  comandos permitem: durante a execução, o telefone muda, o cliente é reautorizado com o número
  novo e o telefone **volta** ao texto antigo. Só a conferência do número na reserva pega esse
  caso; o teste de CA6 o reproduz, e é ele o vermelho de (b). O sintoma real de (b) é a mensagem
  saindo para um número que já não é o autorizado; não há motivo nem código de saída a comparar,
  porque o lembrete é enviado.
- **N2. Erro de uso não repete argumentos.** Hoje `autorizar-whatsapp cus_1 11999990000` sai com
  "Uso inválido: unrecognized arguments: 11999990000", e o número aparece na saída (fere o CA8).
  O erro de "argumentos a mais" passa a dizer só `argumentos a mais (não mostrados)`, em todos os
  comandos. Os outros erros de uso continuam iguais.
- **N3. Novo `envio-ca1-sem-autorizacao`.** Com o número na história, um cliente nunca
  autorizado (número nulo) é barrado também pelo portão do número, com
  `telefone_mudou_desde_autorizacao`. Para continuar provando "não autorizado recebe", o mutante
  tira **todas** as conferências de autorização: portão de autorização, portão do número e o
  EXISTS da reserva. Vermelho e sintoma continuam os mesmos.
- **N4. Mutante extra (d):** reserva sem conferir o telefone. Vermelho no teste da segunda forma
  da corrida (o telefone muda durante a execução), com a mensagem saindo para o telefone antigo.
- **N5. Quem reautorizar.** O `telefone_mudou_desde_autorizacao` traz no detalhe
  `cliente=<id Asaas>`, para o operador saber qual cliente reautorizar ou revogar. Nunca o número.
- **N6. Conferência antes de perguntar.** Antes de pedir o número, o comando confere que o
  cliente existe e tem celular válido no banco. Assim ninguém digita o número de um cliente
  inexistente ou sem celular. Depois da digitação, tudo é conferido de novo, com a linha travada
  (D3).
- **N7. Aviso da migração.** Uma linha de log em nível WARNING no logger
  `vesper_cobranca.migracao`: `migracao_0003 autorizacoes_whatsapp_revogadas=<n>`. Sem
  configuração de log (o Alembic deste projeto não configura), o Python mostra WARNING no stderr,
  então o operador vê a linha ao rodar `alembic upgrade head`.
- **N8. Downgrade.** Volta ao esquema da 0002 mantendo flag e data (o CHECK antigo aceita) e
  perde o número. Um upgrade depois disso revoga de novo, pela regra do item 1.

## Ajustes do dono na aprovação (2026-12-08)
- **A1 (amplia N2).** **Nenhum** erro de uso repete o que foi digitado, em todos os comandos e
  tipos de erro (argumentos a mais, comando desconhecido, argumento faltando etc.). A mensagem
  diz só o tipo do erro e mostra a linha de uso, sem os valores. Teste parametrizado com um
  número de celular em cada posição possível da linha de comando: o número nunca aparece na
  saída nem no log.
  - Consequência que decidi: um número no lugar do id (`autorizar-whatsapp 11999990000`) não é
    erro para o argparse e cairia em "cliente 11999990000 não encontrado". Por isso o id do
    cliente passa a ter de seguir o formato do Asaas, `cus_` seguido de letras, dígitos ou `_`;
    fora disso, é erro de uso, sem o valor.
- **A2 (substitui N8).** O downgrade da 0003 também **revoga** as autorizações (flag `false`,
  data nula), além de remover o número. Com o código anterior, flag e data sem número voltariam a
  valer para o cliente, que é o buraco que o M10 fecha. O downgrade informa a quantidade revogada
  como o upgrade. Teste do downgrade: nenhuma autorização sobrevive.
- **A3.** O leitor do celular injetável existe **só** como parâmetro de `main()`. Nenhum
  argumento, variável de ambiente ou arquivo ativa outro leitor. Um teste prova que o ponto de
  entrada real (`executar`) usa sempre a leitura pelo terminal.

## Critérios de aceite (todos com evidência)
- **CA1.** Telefone mudou no Asaas depois da autorização: não envia, motivo
  `telefone_mudou_desde_autorizacao`, saída 1, até reautorizar. Reautorizado com o número novo,
  volta a enviar.
- **CA2.** Autorizar sem celular válido é recusado (código 2) e nada muda: cliente sem celular
  válido no banco, número digitado inválido, número diferente, sem terminal, entrada cancelada.
- **CA3.** Reautorizar: o mesmo número mantém a data; um número diferente grava número e data
  novos. O mesmo número com outra formatação conta como o mesmo.
- **CA4.** Revogar limpa flag, número e data.
- **CA5.** Migração: autorizações antigas sem número ficam revogadas, e a quantidade é informada;
  os CHECKs recusam os estados incoerentes e os números fora do formato; o downgrade para 0002
  revoga as autorizações (nenhuma sobrevive) e o upgrade de novo deixa o esquema igual ao dos
  modelos (A2).
- **CA6.** Corrida entre os portões e a reserva, a mensagem não sai:
  - **forma 1, o número autorizado muda:** revogação; reautorização com outro número; e
    reautorização com outro número seguida da volta do telefone ao texto antigo (N1);
  - **forma 2, o telefone do cliente muda** (uma sincronização) e a autorização fica como
    estava.
- **CA7.** A sincronização não altera nenhum campo de autorização, nem quando muda o telefone.
- **CA8.** Nenhum log ou saída com telefone, inclusive o autorizado e o digitado: em todos os
  ramos de `autorizar-whatsapp` e `revogar-whatsapp`, em **todo** erro de uso, com o número em
  qualquer posição da linha de comando (A1), no `enviar` com `telefone_mudou_desde_autorizacao` e
  nos avisos da migração. O ponto de entrada real (`executar`) lê o celular sempre pelo terminal,
  sem eco; nenhum argumento, variável de ambiente ou arquivo troca o leitor (A3).

## Provas exigidas
- **P1.** Mutação manual, vermelho por asserção do teste-alvo com o sintoma declarado e verde
  sem o bug:
  - **(a)** o portão confere só a flag, sem o número. Sintomas: o motivo vira
    `autorizacao_mudou_antes_da_reserva` (a reserva barra) e a CLI sai com 0 no lugar de 1;
  - **(b)** a reserva não confere o número. Sintoma: a mensagem sai para o número que já não é o
    autorizado (N1);
  - **(c)** sem as duas conferências do número. Sintoma: a mensagem sai para o número novo;
  - **(d)** a reserva não confere o telefone (N4). Sintoma: a mensagem sai para o telefone antigo;
  - `envio-ca1-sem-autorizacao` refeito (N3), e todo patch antigo que deixar de aplicar é
    regenerado com o mesmo bug. A P1 inteira (Incrementos 1, 2 e 2.1) termina com código 0.
- **P2.** mutmut com o portão novo, no container com `TZ=America/Sao_Paulo`. Sobrevivente sem
  justificativa = não pronto.
- **P3.** CI verde do zero. **P4:** não há envio real; declarado. **P5:** nenhum teste pulado.

## Relatório final (descrição do PR), mesmo formato dos anteriores
1. O que foi feito. 2. Tabela CA1–CA8. 3. P1. 4. P2. 5. CI (P3–P5). 6. VÃOS DECLARADOS, com pelo
menos:
- a migração **revoga** as autorizações existentes (todo cliente precisa reautorizar), com a
  quantidade informada;
- a comparação é feita **após normalização** (o mesmo número com outra formatação continua
  autorizado);
- continua **sem histórico de consentimento** (reautorizar com outro número substitui o anterior;
  revogar apaga número e data);
- se o número do Asaas estiver errado, corrigir no Asaas e sincronizar antes de autorizar;
- a conferência do telefone na reserva compara o texto: uma mudança só de formatação durante a
  execução barra aquela execução, e a seguinte envia;
- o CHECK de formato aceita DDDs sem zero que não existem (ex.: 23); a normalização é mais
  estrita (os 67 DDDs);
- `autorizar-whatsapp` só roda em terminal interativo;
- o número autorizado fica gravado no banco, como `clientes.telefone` já fica;
- o downgrade da 0003 revoga as autorizações (A2): depois de um downgrade, todo cliente precisa
  reautorizar;
- o leitor injetável do celular só existe como parâmetro de `main()`, para os testes; o
  `executar` (o comando instalado) lê sempre do terminal, sem eco (A3);
- o id do cliente nos comandos de autorização tem de seguir o formato do Asaas (`cus_…`) (A1).

7. O que quebra se estiver errado.

## Git
Branch `feat/cobranca-autorizacao-por-numero`, a partir de `main` (`37c641c`, com o PR #2).
Primeiro, commit e push só desta spec e do plano; esperar a aprovação. No fim: commit e push da
branch e PR para `main` com o relatório. **Sem merge.**
