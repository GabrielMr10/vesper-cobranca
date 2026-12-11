# Vesper Cobrança

Sistema de cobrança próprio da Vesper: lembretes de pagamento (WhatsApp e e-mail, com a
marca Vesper) para as cobranças emitidas no Asaas, no lugar das notificações pagas do Asaas.

O desenvolvimento acontece em incrementos, cada um em sua própria branch e PR.
O primeiro incremento ("saber o que cobrar") descobre, a cada dia, quais cobranças devem
receber qual lembrete, sem enviar nada. O segundo ("enviar os lembretes do dia") envia os
lembretes de WhatsApp, por enquanto com um enviador **falso**. O incremento do e-mail manda o
mesmo lembrete também por e-mail, também com um enviador **falso**.

A branch `main` recebe código apenas por PR revisado.

## Produção

A parte 1 da produção põe no ar o agendador do `planejar`, sem envio real: em produção o
`enviar` recusa com código 2. O passo a passo, com a conferência de cada passo e como desligar,
está em [docs/producao/runbook.md](docs/producao/runbook.md).

## Configuração: a chave do Asaas vai entre aspas simples

Copie `.env.exemplo` para `.env` (o `.env` nunca é versionado) e grave a chave do Asaas
**entre aspas simples**: `ASAAS_API_KEY='$aact_...'`.

`VESPER_AMBIENTE` é obrigatória e vale exatamente `sandbox` ou `producao`, sem valor padrão. Ela
escolhe a URL do Asaas, que vem de uma constante, e o prefixo da chave: a de homologação no
sandbox, a de produção em produção. A chave do outro ambiente e a do formato antigo são recusadas
antes de qualquer requisição, e a mensagem nunca repete a chave. `ASAAS_BASE_URL` não existe mais:
definida, com qualquer valor, o programa recusa. Tire a linha do seu `.env`.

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
- `vesper-cobranca enviar` (sem argumentos): envia os lembretes de WhatsApp planejados para hoje
  e, depois, os de e-mail (seção "E-mail (envio falso)"). A saída começa sempre com
  `ENVIO FALSO — nenhuma mensagem saiu`.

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

## E-mail (envio falso)

**Nada sai por e-mail neste incremento.** O `enviar` usa também um enviador falso de e-mail: a
mensagem é montada inteira (cabeçalhos e corpo) e guardada, e nenhuma mensagem sai. Não há SMTP,
provedor nem conexão de rede. Os textos dos três lembretes estão em `docs/modelos-email.md`.

A migração 0004 (`uv run alembic upgrade head`) acrescenta a autorização de e-mail aos clientes.
Todos começam **não autorizados** para e-mail.

Comandos:

- `vesper-cobranca autorizar-email <id do cliente no Asaas>`: registra que o cliente autorizou
  receber lembretes por e-mail **neste endereço**, com a data e hora. A autorização vale só para
  o endereço que autorizou.
  - Antes de perguntar qualquer coisa, o comando confere que o cliente está no banco e que o
    e-mail dele no Asaas está no formato aceito. Se não estiver, recusa sem perguntar.
  - O comando **pergunta** o e-mail que o cliente autorizou. A digitação não aparece na tela, e o
    endereço nunca vem na linha de comando nem aparece na saída ou no log. Como no
    `autorizar-whatsapp`, ele só roda num terminal interativo.
  - O e-mail digitado tem de ser o e-mail do cliente no Asaas. O domínio é comparado sem
    diferença de maiúsculas; a parte antes do `@`, exatamente (`Maria@` e `maria@` são endereços
    diferentes).
  - Autorizar de novo com o mesmo endereço mantém a data original. Com outro endereço (o e-mail
    mudou no Asaas), é um novo consentimento: endereço e data novos substituem os anteriores, e a
    saída avisa que a autorização anterior foi substituída.
- `vesper-cobranca revogar-email <id do cliente no Asaas>`: remove a autorização, o endereço e a
  data. **O opt-out de e-mail é manual:** o rodapé convida o cliente a responder, e quem lê a
  resposta roda o `revogar-email`.

Formato de endereço aceito. É a mesma regra para o e-mail do cliente, o e-mail digitado e o
remetente:

- antes do `@`: letras sem acento, dígitos e `_`, `+` e `-`, com o ponto só entre dois desses
  (nem no começo, nem no fim, nem dois seguidos);
- depois do `@`: partes de letras sem acento, dígitos e hífen, separadas por ponto, e no fim uma
  parte de 2 a 63 letras. Domínio internacionalizado (`xn--`) não é aceito;
- até 64 caracteres antes do `@` e até 254 no total;
- tudo o mais é recusado: espaço, aspas, apóstrofo, vírgula, ponto e vírgula, nome de exibição
  (`Ana <ana@...>`), `<` e `>`, quebra de linha e qualquer caractere fora do ASCII.

O que o operador vê em cada recusa do `autorizar-email`. Todas saem com código 2 e nada muda, e
nenhuma repete o endereço:

- e-mail do Asaas fora do formato, como um `o'neil@...`: `Cliente cus_... não tem e-mail aceito
  para envio no Asaas. Aceitos: ...`. **Corrija o e-mail no Asaas e rode
  `vesper-cobranca planejar` antes de autorizar;**
- e-mail digitado fora do formato: `O e-mail digitado não está no formato aceito: ...`;
- e-mail digitado diferente do Asaas: `O e-mail digitado não é o e-mail do cliente cus_... no
  Asaas (maiúsculas e minúsculas antes do @ contam). ...`.

Remetente: `VESPER_EMAIL_REMETENTE` é o endereço puro do remetente, sem nome
(`cobranca@example.com`, nunca `Vesper <cobranca@...>`). A variável é opcional, e está comentada
no `.env.exemplo`:

- sem ela, o WhatsApp roda normalmente. Os lembretes de e-mail de clientes autorizados saem como
  `remetente_nao_configurado`, sem reservar nada, e uma execução posterior no mesmo dia, já com
  o remetente, envia;
- fora do formato, o motivo é `remetente_invalido`;
- o valor nunca aparece na saída nem no log.

Portões, nesta ordem, antes de cada e-mail:

1. o lembrete ainda não tem envio registrado, como no WhatsApp;
2. o cliente está autorizado para e-mail (`nao_autorizado`) e não pediu para sair do e-mail
   (`optout_email`);
3. o e-mail atual do cliente está no formato aceito (`email_invalido`);
4. o e-mail atual é **o endereço que autorizou**. Se o e-mail mudou no Asaas depois da
   autorização, o motivo é `email_mudou_desde_autorizacao`, com o detalhe `cliente=<id>`, e a
   saída é 1: alguém precisa reautorizar ou revogar;
5. o remetente está configurado e no formato (`remetente_nao_configurado`,
   `remetente_invalido`). Esse portão vem antes da reconsulta, então sem remetente nada é
   consultado;
6. a cobrança é consultada **de novo** no Asaas, como no WhatsApp;
7. a cobrança ainda é do cliente (`cliente_divergente`);
8. o link da fatura é `https` num domínio de fatura do Asaas (`link_invalido`);
9. o nome passa pela mesma validação do WhatsApp (`parametro_invalido`). Nome com mais de 100
   caracteres ou com cara de link não barra: a saudação vira a genérica (`Olá!` ou `Olá.`);
10. a mensagem montada passa por uma segunda conferência do remetente, do destino e do assunto
    (`mensagem_invalida`, com o detalhe `remetente`, `destino` ou `assunto`);
11. a janela ainda está aberta e o lembrete é reservado no banco. A reserva confere de novo a
    autorização, o opt-out, o endereço autorizado e o e-mail lido no começo. Se algo mudou
    durante a execução, o motivo é `autorizacao_mudou_antes_da_reserva`.

A mensagem é texto puro (UTF-8, quoted-printable), sem HTML:

- `From` e `To` levam só o endereço, sem nome;
- o assunto não leva o nome do cliente;
- o `Date` vem do relógio do programa, no fuso de São Paulo;
- o `Message-ID` é aleatório, com o domínio do remetente, sem nome de máquina e sem consulta ao
  DNS.

Lembretes de e-mail de dias anteriores ficam como estão: nada é enviado com atraso.

Os dois canais são independentes. O `enviar` roda o WhatsApp e depois o e-mail, cada um com a
própria proteção:

- erro inesperado ou banco indisponível num canal interrompe aquele canal e não impede o outro;
  a saída é 1. O log nunca traz a mensagem do erro: o erro inesperado registra
  `erro_inesperado canal=<canal> tipo=<tipo> arquivo=<arquivo> linha=<n> funcao=<função>`, e o
  banco indisponível, `banco_indisponivel canal=<canal> erro=<tipo>`;
- fora da janela no começo, nenhum dos dois roda (código 2);
- se a janela fechar entre os canais, o e-mail não roda e a saída é 1.

A seção do e-mail na saída lista enviados e não enviados só com ids, etapa, modelo, motivo e
detalhe: sem prévia, sem endereço e sem nome. O código de saída do `enviar` é 1 se qualquer canal
falhou e 0 se os dois só tiveram envios e bloqueios legítimos. O 2 continua para uso errado,
enviador que não é o falso e fora da janela no início. O remetente ausente ou inválido não dá 2:
ele aparece em cada lembrete de e-mail de cliente autorizado, como acima.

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
  registro não entra no banco e o `planejar` sai com código 3 (concluído com falhas parciais). A
  linha em "Não planejadas" é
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

A falha aparece na saída, no log (`registro_rejeitado`) e no código 3, mas só para quem olhar: em
produção, `registro_rejeitado` precisa virar alerta. Dois limites do que aparece:

- a linha não diz qual é o registro, nem se é cliente ou cobrança, porque o valor recusado não é
  repetido;
- um cliente rejeitado deixa o `planejar` com código 3 em toda execução, porque a listagem de
  clientes não tem janela de datas. Uma cobrança rejeitada faz o mesmo enquanto o vencimento
  estiver na janela de 7 dias. Esse 3 constante pode esconder outra falha parcial de quem
  acompanha só o código de saída (a falha geral sai com 1).

## Segurança do CI e das dependências

O CI não confia em nome que pode mudar de conteúdo. Cada action, imagem e binário é fixado pelo
conteúdo, e uma guarda (`tests/guarda`) fica vermelha se alguma dessas travas voltar atrás.

| O que | Onde está fixado | Quem atualiza |
|---|---|---|
| Actions (`checkout`, `setup-uv`), por SHA do commit | `.github/workflows/ci.yml` | Dependabot |
| Dependências Python, incluído o pip-audit | `uv.lock` | Dependabot |
| Imagem do Python, por digest (`FROM`) | `provas/mutmut/Dockerfile` | Dependabot |
| Imagem do uv, por digest (`COPY --from=`) | `provas/mutmut/Dockerfile` | Dependabot, se ele ler o `COPY --from=` (a documentação não diz); senão, à mão |
| Postgres local, por digest | `docker-compose.yml` | Dependabot |
| Postgres do CI, por digest | `.github/workflows/ci.yml` (`services`) | à mão |
| uv do CI: versão e SHA-256 (`checksum`) | `.github/workflows/ci.yml` (`setup-uv`) | à mão |
| gitleaks: versão e SHA-256 de cada plataforma | `ci/gitleaks.py` | à mão |

O token do CI só lê (`permissions: contents: read`), o `checkout` não deixa credencial no
disco, e nenhum `run:` interpola `${{ }}`: valor dinâmico passa por `env:`. Nenhum job e nenhum
passo tem `if` ou `continue-on-error`, e os comandos de cada job estão fixados na guarda
(`COMANDOS`, em `tests/guarda/test_workflows.py`): um `|| true`, um passo apagado ou um comando
trocado deixam a guarda vermelha. Mudar um comando de propósito é mudar também essa lista, no
mesmo PR.

### Atualizar o que fica à mão

- **Postgres do CI:** copie a referência do `docker-compose.yml` para o `services` do workflow.
  A guarda exige que as duas sejam iguais.
- **uv do CI:** troque `version` e `checksum` no `setup-uv` dos três jobs. O `checksum` é o
  SHA-256 de `uv-x86_64-unknown-linux-gnu.tar.gz` no release oficial. A versão tem de ser a
  mesma da imagem do uv no Dockerfile, e a guarda confere isso.
- **gitleaks:** troque `VERSAO` e os dois SHA-256 em `ci/gitleaks.py`, com os valores do
  arquivo de checksums do release oficial.

### Depois de qualquer atualização, conferir de novo

```bash
uv run python -m ci.conferir_cadeia --saida provas/saidas/cadeia-de-suprimentos.txt
```

A conferência lê o que está fixado e confirma cada item na fonte oficial, só com leitura: o SHA
da action contra a tag do repositório oficial (seguindo a tag anotada até o commit, e exigindo
que o repositório não seja um fork), o digest da imagem no registro oficial e o SHA-256 do
binário no release oficial. A guarda exige uma linha `OK` nesse arquivo para cada item fixado.
Por isso um PR que muda um SHA ou um digest, inclusive do Dependabot, fica vermelho até alguém
rodar a conferência.

**A evidência é autodeclarada.** A guarda vê a linha `OK`; ela não prova que foi a ferramenta
que a escreveu. Por isso **o diff de `provas/saidas/cadeia-de-suprimentos.txt` é revisado em
todo PR, inclusive nos do Dependabot**: uma linha nova ali tem de vir de uma execução da
conferência, nunca de edição à mão.

**PR do Dependabot nunca é incorporado automaticamente.** Passa por revisão humana, como
qualquer outro.

### Auditoria das dependências

```bash
uv run --frozen --group auditoria python -m ci.auditar
```

Audita o `uv.lock` inteiro, de todos os grupos e para todas as plataformas. Vulnerabilidade
conhecida reprova. O risco aceito vai para `ci/excecoes-da-auditoria.toml`, uma entrada por
vulnerabilidade, com `id`, `pacote`, `justificativa` e `validade`. Também reprovam: exceção
vencida, exceção com validade a mais de 90 dias, exceção que não corresponde a nenhuma
vulnerabilidade de hoje e pacote que o pip-audit não conseguiu auditar.

Uma vulnerabilidade publicada depois do último push deixa a `main` vermelha sem mudança de
código, na execução agendada de segunda-feira. É o comportamento esperado.

### Varredura de segredos

O CI varre o histórico inteiro com o gitleaks, com a saída redigida. Além das regras padrão,
há uma regra para a chave do Asaas, com ou sem o `$` do começo: o `docker compose` trata
`$aact_...` como nome de variável e imprime a chave sem o `$` no aviso.

A varredura passa `--log-opts=--all --diff-merges=first-parent`: cada commit de merge é lido
contra o primeiro pai, e o que entrou só dentro de um merge também é varrido. Sem a opção, o
`git log` não mostra a mudança do merge e o gitleaks não a vê. A escolha foi medida em
`provas/saidas/gitleaks-merges.txt`: é a opção que pega a chave num merge de dois pais, num de
três e numa resolução de conflito, uma vez só. O custo é que um achado num commit de branch
aparece de novo no merge que o trouxe, com outra impressão digital (ver o falso positivo, abaixo).
A prova da regra (`provar-regra`, no CI) põe uma das seis chaves falsas só num commit de merge.

O código de saída do gitleaks não basta: quando o `git log` falha (uma opção recusada por um git
antigo, por exemplo), o gitleaks 8.30.1 registra o erro, varre 0 commits, sai com 0 e grava um
relatório vazio (medido). Por isso o `varrer` também reprova se a saída do gitleaks tiver uma
linha `ERR` ou não mostrar nenhum commit varrido.

Localmente, a varredura roda sobre um **clone numa pasta temporária**, nunca sobre a pasta do
projeto, para o `.env` ficar fora do alcance da ferramenta:

```bash
uv run python -m ci.gitleaks instalar <pasta temporária>/gitleaks
git clone --quiet --no-local . <pasta temporária>/clone
uv run python -m ci.gitleaks varrer <pasta temporária>/gitleaks/gitleaks <pasta temporária>/clone
```

Cada achado sai numa linha com a regra, o arquivo, a linha, o commit e a impressão digital, com
e sem o commit, nunca com o segredo, o trecho, o autor ou a mensagem do commit:

```text
achado: regra <regra> em <arquivo>:<linha> (commit <12 primeiros>); impressão digital: <commit>:<arquivo>:<regra>:<linha>; sem o commit: <arquivo>:<regra>:<linha>
```

Se a varredura apontar algo:

1. não cole o segredo em lugar nenhum (issue, PR, conversa);
2. se for um segredo de verdade, troque a chave no provedor antes de qualquer outra coisa;
3. o histórico só é reescrito com aprovação do dono do repositório;
4. se for falso positivo, a impressão digital vai para o `.gitleaksignore`, com a linha
   `# justificativa: ...` logo acima. A guarda recusa impressão digital sem justificativa.
   Use a forma **sem o commit** (`<arquivo>:<regra>:<linha>`). Num pull request, o CI varre o
   merge de teste que o GitHub monta, e o achado do branch aparece também nele; o SHA desse
   merge muda a cada push, então uma impressão digital com o commit dele nunca fica valendo.
   A forma sem o commit silencia o achado no commit e no merge (medido na seção 3 de
   `provas/saidas/gitleaks-merges.txt`). O custo: ela silencia aquela regra naquele arquivo e
   naquela linha em qualquer commit, inclusive um segredo de verdade que apareça depois no
   mesmo lugar. Se a linha mudar de número entre o commit e o merge, são duas entradas.

O gitleaks só olha o que entra no git. Um arquivo ignorado, como o `.env`, não é varrido.
