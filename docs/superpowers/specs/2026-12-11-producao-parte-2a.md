# Spec — Vesper Cobrança: produção, parte 2a (agendador e banco robustos)

**Data:** 2026-12-11. **Base:** `main` em `c6ffde7` (PR #10 mergeado). **Branch:**
`feat/producao-parte-2a`.

## Objetivo

A parte 2 virou três PRs pequenos: 2a (robustez), 2b (backup) e 2c (alertas). A chave de
produção do Asaas só entra depois dos três. Este é o 2a. Ao fim dele, o agendador e o banco
aguentam um `planejar` preso, uma consulta presa e uma falha passageira, sem repetir o que não
deve. O superusuário sai da rede, e o log do Postgres para de guardar dado pessoal.

São sete itens, e só eles:

1. **M5:** tempo máximo para o processo filho do `planejar`.
2. **Limites do banco:** `statement_timeout`, `lock_timeout` e
   `idle_in_transaction_session_timeout`, aplicados pelo `migrar`.
3. **VÃO 15:** nova tentativa limitada e espaçada no mesmo dia, só para a falha geral (código
   1). O `planejar` concluído com falhas parciais sai com o código novo 3, sem nova tentativa.
4. **VÃO 12:** o superusuário não entra pela rede.
5. **M4:** término com código diferente de 0 em WARNING, e o caso no "Pare e registre".
6. **M8:** o log do Postgres sem dado pessoal.
7. **M10:** `start_period` no healthcheck do Postgres.

## Regras que continuam valendo

- Não abrir o `.env`. Nenhum comando que imprima ambiente ou configuração resolvida. Usar
  `command -v`, nunca `which`. Todo `docker compose` leva `--env-file` com um arquivo vazio.
- Nenhuma chamada ao Asaas, de produção ou sandbox. Nenhuma chave real; a chave falsa é montada
  na hora.
- Caracteres ocultos só como escape. Sempre LF. A palavra `token` não aparece nos `.py` de `src`.
- Relógio injetado, fuso de São Paulo, nada de float, `empresa_id` em tudo, falha fechada.
- Log e saída sem nome, telefone, e-mail, valor ou segredo.
- Proibido afrouxar CHECK, FK ou teste.
- O PR fica pequeno: o que crescer além dos sete itens para e vai ao dono.
- Sem merge.

## Decisões do dono (2026-12-11)

1. **Os limites vão pelo `migrar`, a cada deploy, com `ALTER DATABASE vesper SET ...`.**
   - Valem para todos os papéis no banco `vesper`.
   - Se uma migração futura precisar de mais tempo, o `migrar` sobe o limite na própria sessão.
   - **Não é barreira de segurança, só robustez.** Qualquer sessão pode baixar ou zerar esses
     limites para si com `SET`.
2. **A linha `reject` do superusuário** entra depois das linhas de loopback e antes da regra que
   a imagem acrescenta. A posição é medida no `pg_hba.conf` real, na prova do zero.
3. **O tempo máximo do `planejar`.** Hoje são 1 ou 2 clientes e poucas cobranças em aberto por
   mês. O tempo máximo é 3 vezes o pior caso calculado pelo código para até 50 clientes e 50
   cobranças em aberto, com mínimo de 5 minutos. A conta está na seção 1.
4. **Aceitas como propostas:**
   - `PGAPPNAME` por rodada, com `pg_terminate_backend` só das sessões dela;
   - o código 124;
   - uma linha por dia, com a coluna `tentativa` e CHECK de 1 a 4;
   - 3 novas tentativas, 30 minutos depois do fim da anterior;
   - `log_error_verbosity=terse`, provado com um marcador.
5. **Na aprovação da spec: nova tentativa só para a falha geral** (seção 3.6).
   - **Falha geral** (a sincronização ou o planejamento não chegou ao fim): código 1, com nova
     tentativa. A nova rodada resolve o dia.
   - **Concluído com falhas parciais** (reconsulta individual, registro rejeitado): código 3,
     sem nova tentativa, com o término em WARNING. A cobrança cuja reconsulta falhou já teve os
     lembretes de hoje cancelados (terminal), e a nova rodada só reconsultaria as outras.
   - **Erro inesperado depois que o plano do dia foi gravado:** continua código 1, com nova
     tentativa. O agendador não o distingue de um erro inesperado antes da gravação (VÃO 25).

## O que existe hoje (medido no `main` `c6ffde7`)

- **O agendador** (`agendador.py`, `db/agendamento.py`, `cli.py`):
  - reserva a linha do dia (única por empresa, tarefa e dia) antes de chamar o `planejar`, e
    grava o fim (`terminada_em`, `codigo`);
  - roda o filho por `subprocess.run(["vesper-cobranca", "planejar"])`, **sem tempo máximo**: um
    filho preso prende o agendador, e os dias seguintes não rodam (M5);
  - emite `planejar_agendado_terminado` em INFO com qualquer código (M4);
  - nunca repete uma rodada, terminada ou não.
- **A tabela `execucoes_agendadas`** (migração 0005):
  - `codigo` não tem CHECK de valores;
  - `ck_execucoes_agendadas_termino` exige `terminada_em` e `codigo` juntos.
- **Os códigos do `planejar`** (`cli.py`):
  - 0: ok;
  - 1: falha controlada. Pode ser a sincronização que falhou, o banco indisponível
    (`OperationalError`), um erro inesperado ou **uma falha parcial** (`houve_falha`: a
    reconsulta de alguma cobrança falhou e o resto foi planejado);
  - 2: uso ou configuração, inclusive empresa ausente e banco sem migração.
- **Os papéis:** o `migrar` roda como `vesper_dono`, criado com `NOCREATEROLE`.
  - Pelo Postgres 17, só o superusuário, ou um papel com `CREATEROLE` e `ADMIN OPTION`, muda os
    padrões de outro papel ([ALTER ROLE][pg-alterrole]).
  - O dono do banco muda os padrões do banco ([ALTER DATABASE][pg-alterdb]).
- **O `pg_hba`:**
  - a imagem oficial acrescenta `host all all all scram-sha-256` antes dos scripts do init;
  - não há `reject`, então o superusuário entra pela rede interna com a senha (VÃO 12);
  - o healthcheck é `pg_isready -h 127.0.0.1 -U vesper_super`. Ele não precisa de credencial
    certa ([libpq][pg-ping]), mas uma conexão recusada fica no log do servidor.
- **O log do Postgres** tem a verbosidade padrão.
  - Uma violação de CHECK grava `DETAIL: Failing row contains (...)` com a linha inteira (M8).
  - O `STATEMENT` (`log_min_error_statement = ERROR`) leva o texto do comando. O psycopg 3 manda
    os valores à parte (`$1`), e o padrão de `log_parameter_max_length_on_error` (0) não os
    grava ([log][pg-log]).
- **O healthcheck do Postgres:** `interval 5s`, `timeout 3s`, `retries 30`, sem `start_period`
  (M10).
- **Medido em 2026-12-11**, com o Asaas falso, o banco local e um teste descartável (apagado
  depois). O cenário: um `planejar` com 50 clientes e 50 cobranças vencendo hoje.
  - Fez **52 requisições** e 59 execuções SQL; contando cada linha de um executemany, são 157
    comandos.
  - Levou **0,36 a 0,47 s**.
  - Importar o `cli` leva **1,8 a 2,0 s**, com o `uv run`.

## Fora de escopo

- Backup (2b), alertas (2c) e envio real (parte 3).
- M1, M2, M3, M6, M7 e M9 da parte 1. Do M2 entra só o que o M5 testa do processo filho.
- Mudar o que o `planejar` faz. Muda só o código de saída da falha parcial (seção 3.6). O
  cancelamento de lembrete quando a reconsulta falha numa reexecução continua o do ADR-0001.
- O código do `enviar`. Ele continua saindo com 1 na falha parcial. A parte 3, que o agenda,
  decide se separa os dois casos.
- Matar o grupo de processos do filho (VÃO 21).

## Desenho

### 1. Tempo máximo do `planejar` (M5)

**A conta.** É o pior caso pelo código, com 50 clientes e 50 cobranças em aberto, todas
candidatas no dia.

| Parte | Pelo código | Segundos |
|---|---|---|
| Requisições ao Asaas | 1 página de clientes, mais 1 página de cobranças da janela de D-3 a D+3 (até 100 por página), mais 1 reconsulta por candidata (50): 52. O falso mediu 52. | |
| Cada requisição | O `ApiAsaas` usa `httpx.Timeout(10)`: até 10 s para conectar, 10 s para enviar e 10 s por leitura. Conto as três operações no limite, sem estourar. | 30 |
| Rede | 52 × 30 | 1560 |
| Conexão ao banco | `connect_timeout` do `criar_engine`, uma vez (o pool reaproveita a conexão) | 10 |
| Comandos no banco e processamento | medidos: 0,47 s, arredondado para cima | 1 |
| Subida do processo filho | medida: 2 s | 2 |
| **Pior caso** | | **1573** (26 min 13 s) |
| **Tempo máximo** | 3 × 1573 = 4719, arredondado para cima ao minuto | **4740** (79 min) |

O mínimo de 5 minutos não pesa. A conta não é um teto absoluto:
- **Resposta que chega aos poucos.** Ela não tem teto pelo código, porque cada leitura tem os
  próprios 10 s. É o caso que o tempo máximo corta.
- **Resposta que pede mais de uma leitura.** Soma 10 s por leitura, e a folga de 3 vezes cobre.
- **Comando preso no banco.** Ele não entra na conta pelo limite dele: o `statement_timeout` ou o
  `lock_timeout` (seção 2) o corta, e ele vira código 1, com nova tentativa (seção 3), e não uma
  rodada lenta. A folga de 3146 s é seis mil vezes o custo medido do banco.

`TEMPO_MAXIMO_DO_PLANEJAR_S = 4_740` fica no `agendador.py`. Um teste refaz a conta com as
constantes do código (tamanho da página, timeout do httpx, `connect_timeout`) e o medido (3 s).
Se alguém mudar um timeout, o teste aponta.

**O mecanismo** fica em `src/vesper_cobranca/processo.py`, um módulo novo.
- **`rodar_com_limite(comando, limite_s, encerrar_sessoes) -> int`** roda o filho com o ambiente
  herdado e mais `PGAPPNAME=vesper-planejar-<uuid4 em hexa>`, um nome por rodada. A libpq usa o
  `PGAPPNAME` como `application_name` quando a URL não traz um, e nenhuma URL do projeto traz.
  - **Dentro do limite:** devolve o código do filho.
  - **Passou do limite:**
    1. mata o filho (`kill`, que no Linux é SIGKILL) e espera ele sair;
    2. chama `encerrar_sessoes(nome)`;
    3. registra `planejar_filho_encerrado sessoes=<n>` em WARNING;
    4. devolve **124** (`CODIGO_TEMPO_ESGOTADO`), o mesmo do `timeout` do GNU. O `planejar` só
       sai com 0, 1, 2 ou 3.
- **"O que ele abriu".** O filho é um processo Python só. O que ele abre são sessões no banco.
  Morto o processo, o backend dele pode seguir preso num comando, segurando um lock: o Postgres
  só percebe que o cliente saiu quando tenta falar com ele.
- **`encerrar_sessoes(engine, nome) -> int`** fica em `db/agendamento.py`.
  - Chama `pg_terminate_backend(pid, 5000)` para cada sessão com aquele `application_name` e do
    próprio papel (`usename = current_user`), fora a sessão que pergunta.
  - O papel encerra as próprias sessões sem permissão extra ([funções][pg-admin]). O teste prova
    isso com o papel de teste, que tem só a lista medida.
- **O SIGTERM** continua atendido entre as voltas. Durante o filho, o agendador espera o filho ou
  o limite.

No agendador, o código 124:
- grava o término como qualquer outro;
- emite `planejar_agendado_tempo_esgotado dia= tentativa= limite_s=4740` em WARNING;
- **nunca** é repetido: o agendador segue para o dia seguinte.

### 2. Limites do banco

O módulo novo `src/vesper_cobranca/db/limites.py` traz `LIMITES` e `aplicar_limites(conexao)`.

O `migrar` aplica os limites depois das permissões, na mesma transação:
- roda `ALTER DATABASE <banco atual> SET <parâmetro> = '<valor>'` para cada um;
- emite `limites_aplicados statement_timeout=30s lock_timeout=5s
  idle_in_transaction_session_timeout=60s`;
- acrescenta "limites do banco aplicados" à linha final.

É idempotente e roda a cada deploy. Os valores valem para as sessões novas.

| Parâmetro | Valor | Por quê |
|---|---|---|
| `statement_timeout` | 30 s | O comando mais longo do `planejar` medido leva milissegundos; as migrações de hoje também. |
| `lock_timeout` | 5 s | As transações do sistema são curtas (a reserva do dia, o plano). Esperar mais é sinal de outra coisa presa ou de uma migração rodando. |
| `idle_in_transaction_session_timeout` | 60 s | Nenhum código do sistema deixa transação aberta durante rede ou terminal. O `planejar` lê o Asaas fora da transação, e o `autorizar-*` lê o terminal fora dela. |

- **Comando cortado.** Vira `OperationalError` (`QueryCanceled` ou `LockNotAvailable`, os dois
  do psycopg) e cai na barreira que já existe: `banco_indisponivel erro=<tipo>` e código 1. No
  `planejar` agendado, isso tem nova tentativa.
- **Reserva do dia presa por mais de 5 s.** O `agendar` sai com 1 (`erro_inesperado`), e o
  contêiner reinicia (`unless-stopped`). A reserva desfeita deixa o dia livre.
- **Alcance.** Os limites valem para todos os papéis no banco `vesper`, inclusive o dono e o
  superusuário. Uma sessão manual de `psql` parada dentro de uma transação por mais de 60 s cai.
- **`pg_dump`.** Ele zera os três na própria sessão; a parte 2b mede (VÃO 22).
- **Não é barreira de segurança, só robustez** (decisão 1).

### 3. Nova tentativa no mesmo dia (VÃO 15)

**3.1 A linha.** Continua uma linha por dia: a restrição única é a garantia de "só um roda".
- A migração `0006` acrescenta `tentativa smallint NOT NULL DEFAULT 1`, com
  `CHECK (tentativa BETWEEN 1 AND 4)` (`ck_execucoes_agendadas_tentativa`).
- As linhas antigas ficam com 1. O downgrade tira a coluna. O modelo acompanha.

**3.2 A regra.**
- Só código 1 (falha geral), no máximo 4 tentativas (a primeira e mais 3).
- Cada nova tentativa começa 30 minutos **reais** (em UTC) depois do fim da anterior, e só se esse
  instante ainda cair no mesmo dia de São Paulo.
- Rodada sem término e códigos 3, 124, 2 ou qualquer outro: nunca repetidos sozinhos.

**3.3 Tomar a tentativa.** `DiarioNoBanco.retomar(dia, agora) -> int | None` roda numa transação
própria:

```sql
UPDATE execucoes_agendadas
   SET tentativa = tentativa + 1, iniciada_em = :agora, terminada_em = NULL, codigo = NULL
 WHERE empresa_id = :empresa_id AND tarefa = :tarefa AND dia = :dia
   AND codigo = :codigo_que_repete AND tentativa < :maximo AND terminada_em <= :fim_ate
RETURNING tentativa
```

- **Os parâmetros.** `codigo_que_repete` (1), `maximo` (4) e `fim_ate` (`agora` menos 30 min, em
  UTC) vêm das constantes do agendador.
- **Dois agendadores ao mesmo tempo.**
  1. O segundo espera a trava da linha.
  2. Se o primeiro confirma, o Postgres reavalia o WHERE na linha nova (`codigo` nulo) e não acha
     nada: o segundo não roda.
  3. Se o primeiro desfaz, o segundo toma.

  É a mesma garantia da reserva, sem consulta antes do UPDATE.
- **A rodada sem término nunca é tomada.** `codigo = 1` exige término, pelo CHECK do término.

**3.4 O agendador.**
- **Depois de uma rodada.** Depois da própria rodada, ou ao achar a linha de outra (reinício,
  outro agendador), o agendador lê a situação e calcula a próxima tentativa pela regra 3.2. A
  leitura é `situacao(dia) -> Situacao(tentativa, terminada_em, codigo)`, que substitui o
  `terminou`.
- **O sono.** Dorme até a próxima tentativa ou até as 08:05 do dia seguinte, o que vier antes,
  nunca mais de 60 s por vez.
- **Na hora da tentativa,** chama `retomar`.
  - Tomou: roda.
  - Não tomou (outro tomou): relê a situação e segue a mesma regra. Se a linha está sem término,
    o outro está rodando: emite `planejar_agendado_sem_termino` e deixa o dia com ele.
- **Reinício no meio do dia.** A regra vem do banco, não da memória. Um reinício às 08:20, depois
  de uma falha às 08:10, roda às 08:40, uma vez.

**3.5 Eventos.** Os que mudam ou nascem; todos levam `dia=`.

| Evento | Nível | Campos |
|---|---|---|
| `planejar_agendado_iniciado` | INFO | `tentativa` |
| `planejar_agendado_terminado` | INFO com código 0; **WARNING com qualquer outro** (M4) | `tentativa`, `codigo` |
| `planejar_agendado_tempo_esgotado` | WARNING | `tentativa`, `limite_s` |
| `planejar_agendado_nova_tentativa` | INFO | `tentativa` (a próxima), `em` (UTC, ISO) |
| `planejar_agendado_sem_nova_tentativa` | WARNING | `tentativa`, `motivo=limite` ou `motivo=fim_do_dia` |
| `planejar_agendado_ja_rodou` | INFO | `tentativa`, `codigo` |
| `planejar_agendado_sem_termino` | WARNING | `tentativa` |
| `planejar_filho_encerrado` (do processo) | WARNING | `sessoes` |

**3.6 Falha geral e falha parcial** (decisão 5 do dono). Medido no `main` `c6ffde7`, o
`planejar` sai com 1 em sete casos:

| Caso | Onde | Agora |
|---|---|---|
| A sincronização falhou (listar clientes ou cobranças) | `FalhaSincronizacao` | 1, geral |
| Banco indisponível, inclusive um comando cortado pelos limites | `OperationalError` | 1, geral |
| Erro inesperado antes de gravar o plano | última barreira | 1, geral |
| Erro inesperado depois de gravar o plano (o laço dos absorvidos, a impressão do relatório) | última barreira, ou o Python fora do `try` | 1, geral (VÃO 25) |
| Reconsulta: falha do Asaas, id divergente, não encontrada, id fora do formato | `decisao.falha` | **3**, parcial |
| Reconsulta: status desconhecido | `decisao.falha` | **3**, parcial |
| Sincronização: registro rejeitado ou status desconhecido | `rejeitados`, `desconhecidos` | **3**, parcial |

- **O código 3** (`CODIGO_FALHA_PARCIAL`, no `cli.py`) sai quando o relatório tem `houve_falha`.
  O relatório e o `resumo_do_planejar` continuam iguais.
- **Por que a parcial não repete.** A cobrança cuja reconsulta falhou já teve os lembretes de hoje
  cancelados, e `cancelado` é terminal ([ADR-0001][adr1]). A nova rodada só reconsultaria as
  outras, e num dia de Asaas instável cancelaria mais. Um registro rejeitado se repete todo dia: 4
  tentativas inúteis, 208 requisições.
- **Por que a geral repete.** Nada ou nem tudo foi gravado: o plano é uma transação só. A nova
  rodada resolve o dia.
- **No agendador,** o 3 grava o término e emite `planejar_agendado_terminado` em WARNING (seção
  5), sem nova tentativa, como o 2.
- O ADR-0001 ganha uma nota datada com a regra.

### 4. O superusuário fora da rede (VÃO 12)

O script novo `docker/producao/postgres-init/02-rede.sh` roda no primeiro init, depois do
`01-papeis.sh`. No git, ele tem o modo 100755, como o `01-papeis.sh`.
1. Confere que a regra da imagem (`host all all all scram-sha-256`) está no
   `$PGDATA/pg_hba.conf` exatamente uma vez.
2. Põe `host all <POSTGRES_USER> all reject` logo antes dela.
3. Confere que a linha nova está lá uma vez.

Se uma conferência falha, o script sai com erro e o init para: o arquivo não é o medido. O formato
exato é medido na prova do zero antes de ser fixado.

- O `pg_hba` vale pela primeira linha que casa, sem volta ([pg_hba][pg-hba]).
- As linhas de loopback do `initdb` (`127.0.0.1/32` e `::1/128`) vêm antes da `reject`. O
  healthcheck continua entrando, sem gerar recusa no log.
- O socket local continua aberto para o `psql` do operador dentro do contêiner do Postgres e para
  os scripts do init.
- O init só roda com o volume vazio. Como a produção ainda não subiu, isso basta.

### 5. Término diferente de 0 (M4)

O nível dos eventos está na seção 3.5. O runbook ganha, no "Pare e registre":
- `planejar_agendado_terminado` com `codigo` diferente de 0, em WARNING: registre.
- Com código 1 (falha geral), o agendador tenta de novo até 3 vezes. Anote se a última também
  falhou (`planejar_agendado_sem_nova_tentativa`).
- Com código 3 (concluído com falhas parciais), não há nova tentativa. Veja os
  `nao_planejada` da rodada: cada um diz a cobrança e o motivo.
- `planejar_agendado_tempo_esgotado` (código 124): não é repetido.

### 6. Log do Postgres sem dado pessoal (M8)

O serviço `postgres` ganha `command: ["postgres", "-c", "log_error_verbosity=terse"]`.
- O `TERSE` tira do log o `DETAIL`, o `HINT`, o `QUERY` e o `CONTEXT` ([log][pg-log]). O "Failing
  row contains" é `DETAIL`.
- Só o superusuário, ou quem tem o `SET` desse parâmetro, muda o valor. Por isso ele vai na linha
  de comando do servidor, e não no `ALTER DATABASE` do `migrar`.
- A guarda do compose passa a exigir esse `command`.

O que fica no log:
- a linha `ERROR`, com o nome da restrição;
- o `STATEMENT`, com o texto do comando e `$1` no lugar dos valores, porque o psycopg 3 manda os
  valores à parte.

Um `psql` manual com valores literais leva os valores para o `STATEMENT`. Esse é o M3, fora de
escopo.

**Medida e prova, na prova do zero.** Um marcador sorteado faz o papel do dado pessoal, numa
violação de `ck_clientes_autorizado_whatsapp_telefone_formato` em `clientes`.
- **Controle:** o superusuário, pelo socket local, com `SET log_error_verbosity = default` e o
  valor por parâmetro (`\bind` do `psql`). O log mostra `DETAIL:  Failing row contains` com o
  marcador 1.
- **Prova:** o papel do sistema, pela rede interna e pelo psycopg, como o sistema faz. A linha
  `ERROR` da restrição aparece, e o marcador 2 não aparece em linha nenhuma do log.

### 7. `start_period` (M10)

- O healthcheck do `postgres` ganha `start_period: 60s`. As falhas durante a subida, como o init
  do primeiro deploy, não contam nas 30 tentativas.
- A guarda passa a exigir o healthcheck inteiro como está.
- A prova do zero mede, com o volume vazio (`up --wait`), o tempo até o Postgres ficar saudável e
  confere que fica abaixo de 60 s.

### 8. Documentos

- **Runbook:**
  - a linha do topo passa a "depois que as partes 2a, 2b e 2c estiverem no `main`";
  - o passo 10 mostra `tentativa=1`;
  - o "Pare e registre" ganha a seção 5;
  - os VÃOS 12 e 15 são fechados, com o que ficou deles;
  - entram os VÃOS 21 a 25.
- **ADRs:** o ADR-0001 ganha a nota datada da seção 3.6, com a regra nova, e o ADR-0005, uma nota
  datada que fecha o VÃO 12.
- **README:** os trechos que dizem que o `planejar` sai com 1 numa falha parcial passam a dizer
  3.
- **Docstrings:** a do agendador deixa de citar o VÃO 15 como aberto.

## Testes do caminho ruim

- **Filho preso numa sessão.** Passa do limite com uma sessão presa num comando: devolve 124, a
  sessão cai, e outra sessão do mesmo papel fica.
- **Códigos que não se repetem.** 3, 124, 2 e negativo (filho morto por sinal): nunca
  repetidos, sempre em WARNING.
- **Falha parcial no `planejar`.** Reconsulta que falha, registro rejeitado e status
  desconhecido saem com 3; sincronização que falha, banco indisponível e erro inesperado, com 1.
- **Código 1 quatro vezes.** Quatro rodadas e `sem_nova_tentativa motivo=limite`.
- **Falha às 23:40.** `sem_nova_tentativa motivo=fim_do_dia`, e o dia seguinte roda às 08:05.
- **Fim do horário de verão** (2019-02-16, a hora 23 se repete). São 30 minutos reais: a tentativa
  cai no mesmo dia e roda.
- **Reinícios.** Entre tentativas, roda na hora da regra, uma vez. Depois da tentativa 4 com
  falha, não roda.
- **Dois agendadores na hora da nova tentativa.** Um roda. Com a trava presa por outro, espera: se
  o outro confirmou, não roda; se desfez, roda.
- **`retomar` recusa:** sem término; códigos 0, 2 e 124; tentativa 4; fim há menos de 30 min.
- **CHECK da 0006:** recusa 0 e 5.
- **Lock preso:** a consulta do sistema é cortada com `LockNotAvailable`.

## Provas

- **P1.** Cada item tem mutante com sintoma declarado (tabela abaixo). A P1 roda inteira duas
  vezes, com o tempo medido. Na parte 1 ela levou 33,7 min, acima dos 30; com 17 mutantes a mais
  (o do filho sem limite soma 30 s), deve passar de novo, e o tempo vai no PR.
- **mutmut.** O `agendador.py` continua no `only_mutate`. O `processo.py` e o `db/limites.py`
  ficam com a P1 e a integração, porque precisam de processo e de banco.
- **Prova do zero**, com as conferências novas:
  - o `pg_hba` medido: a `reject` logo antes da regra da imagem e depois do loopback;
  - o superusuário recusado pela rede, mesmo com a senha certa;
  - nenhuma recusa de 127.0.0.1 ou de ::1 no log;
  - `limites_aplicados` no log do `migrar`, e os três valores lidos como o sistema;
  - o marcador, no controle e na prova;
  - o Postgres saudável em menos de 60 s.
- **Suíte, guarda, gitleaks e CI verde.**

| Item | Mutante | Sintoma |
|---|---|---|
| 1 | `prod-filho-sem-limite` | o `planejar` preso prende o agendador: o filho roda até o fim |
| 1 | `prod-filho-sem-encerrar-sessoes` | o filho morto deixa a sessão dele presa no banco |
| 1 | `prod-filho-encerra-sessoes-de-outros` | o encerramento derruba a sessão de outro |
| 1 | `prod-tempo-maximo-menor` | o tempo máximo deixa de ser 3 vezes o pior caso |
| 2 | `prod-banco-sem-lock-timeout` | uma consulta presa no lock espera sem fim |
| 2 | `prod-migrar-sem-limites` | o `migrar` não aplica os limites |
| 3 | `prod-agenda-repete-124` | o tempo esgotado é repetido |
| 3 | `prod-agenda-repete-sem-espaco` | a nova tentativa sai na hora, sem os 30 min |
| 3 | `prod-agenda-repete-sem-limite` | o agendador passa de 4 tentativas |
| 3 | `prod-agenda-retoma-sem-condicao` | o `retomar` toma a linha sem conferir: dois agendadores repetem a mesma tentativa |
| 3 | `prod-agenda-repete-outro-dia` | a nova tentativa cai no dia seguinte |
| 3 | `prod-planejar-parcial-com-1` | a falha parcial sai com 1 e ganha nova tentativa |
| 3 | `prod-agenda-repete-parcial` | o agendador repete o código 3 |
| 4 | `prod-hba-sem-reject` | o superusuário entra pela rede |
| 5 | `prod-agenda-falha-em-info` | código diferente de 0 sai em INFO |
| 6 | `prod-postgres-sem-terse` | o `DETAIL` volta ao log |
| 7 | `prod-postgres-sem-start-period` | o healthcheck perde o `start_period` |

## Decisões que tomei (mudam se o dono disser)

1. **Os valores dos limites:** 30 s, 5 s e 60 s (seção 2).
2. **A conta do tempo máximo.** Conto 30 s por requisição (conectar, enviar e uma leitura). O
   banco entra medido, e não como 157 × 30 s (seção 1).
3. **A linha guarda só a tentativa atual.** A tentativa reescreve `iniciada_em`, `terminada_em` e
   `codigo`; o código de cada tentativa anterior fica só no log JSON.
4. **Só no mesmo dia.** A nova tentativa só roda no mesmo dia de São Paulo. A que cairia no dia
   seguinte é descartada, com `sem_nova_tentativa motivo=fim_do_dia`.
5. **Os 30 minutos** contam do fim da tentativa anterior, em tempo real.
6. **O filho é morto direto,** com SIGKILL. O SIGTERM padrão do Python também encerra sem limpeza,
   e o banco desfaz a transação aberta.
7. **`pg_terminate_backend`** espera até 5 s por sessão.
8. **O agendador que perde** a nova tentativa para outro deixa o dia com ele.
9. **`start_period: 60s`.**
10. **O marcador da M8** fica numa violação do formato do número autorizado de WhatsApp em
    `clientes`: é o caso real de dado pessoal numa linha recusada.
11. **Os nomes e os níveis** dos eventos da seção 3.5.

## VÃOS (novos; a numeração segue a do runbook)

- **VÃO 21:** o filho morto não leva junto processos que ele tenha aberto. Hoje ele não abre
  nenhum. Se um dia abrir, matar o grupo (`start_new_session` e `killpg`), o que só se testa no
  Linux.
- **VÃO 22:** o `pg_dump` da parte 2b e os limites do banco. Medir na 2b que o `pg_dump` zera os
  três na sessão dele.
- **VÃO 23:** um dia com o Asaas lento a ponto de estourar os 79 min fica sem `planejar` até o dia
  seguinte, porque o 124 não é repetido. O alerta é da parte 2c.
- **VÃO 24:** o tempo máximo é uma conta, não uma medida contra o Asaas de produção (nesta parte
  não há chamadas). A primeira semana de produção mostra o tempo real, pelo `momento` de
  `planejar_agendado_iniciado` e de `planejar_agendado_terminado`.
- **VÃO 25:** um erro inesperado depois que o plano do dia foi gravado sai com 1 e tem nova
  tentativa (decisão 5). Se for um bug que se repete, são até 3 rodadas a mais (156
  requisições), e cada uma pode cancelar lembretes de hoje de uma cobrança cuja reconsulta falhe.
  Ele sai em ERROR (`erro_inesperado`), e o término, em WARNING.

[adr1]: ../../adr/0001-idempotencia-e-falha-fechada.md
[pg-admin]: https://www.postgresql.org/docs/17/functions-admin.html
[pg-alterdb]: https://www.postgresql.org/docs/17/sql-alterdatabase.html
[pg-alterrole]: https://www.postgresql.org/docs/17/sql-alterrole.html
[pg-hba]: https://www.postgresql.org/docs/17/auth-pg-hba-conf.html
[pg-log]: https://www.postgresql.org/docs/17/runtime-config-logging.html
[pg-ping]: https://www.postgresql.org/docs/17/libpq-connect.html
