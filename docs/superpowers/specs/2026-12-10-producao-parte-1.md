# Spec — Vesper Cobrança: produção, parte 1 (sem envio real)

Junta o prompt do dono de 2026-12-10, as respostas dele à primeira rodada do mesmo dia e as
decisões que tomei ao desenhar. As duas perguntas da primeira versão e os acréscimos do dono na
aprovação, também de 2026-12-10, estão em "Respostas às perguntas". O que a documentação oficial
não diz está nos VÃOS, sem invenção.

## Objetivo

Deixar o sistema pronto para rodar na VPS própria da cobrança, com o `planejar` lendo o Asaas
de produção uma vez por dia e o `enviar` travado. Nada sai para cliente nesta parte. A VPS é
uma Hostinger KVM 1 com o modelo Ubuntu 24.04 com Easypanel.

## Regras que continuam valendo

- Relógio injetado, fuso America/Sao_Paulo, nenhum relógio solto; nada de float.
- `empresa_id` em toda tabela, consulta e escrita.
- Falha fechada: na dúvida, não roda.
- Saída e log sem telefone, e-mail, nome, valor ou segredo. Em produção, nem no relatório do
  `planejar` (seção 3).
- Todo `docker compose` com `--env-file` apontando para um arquivo vazio. Nunca rodar comando
  que imprima variáveis de ambiente ou configuração resolvida (`env`, `printenv`, `set`,
  `docker compose config`, `docker inspect`). O `.env` não é aberto. Para achar um programa,
  `command -v`, nunca `which`.
- Nenhuma chamada ao Asaas de produção nem ao sandbox; nenhuma chave real. Chave falsa só
  montada em tempo de execução, nunca escrita em arquivo do repositório.
- Todo caractere invisível ou parecido com outro aparece em código, teste e documento só como
  escape.
- Proibido afrouxar CHECK, FK ou teste para algo passar.
- A palavra `token` não aparece em nenhum `.py` de `src`, nem em comentário.
- Onde existe `time.tzset`, os testes rodam em Asia/Tokyo (`tests/conftest.py`).
- Sempre LF.

## Decisões do dono (2026-12-10)

Do prompt:
1. **Sem webhook do Asaas.** A reconsulta antes de cada envio já barra cobrança paga. Vai como
   ADR-0003, com a evidência (seção 10).
2. **Servidor próprio para a cobrança,** separado da VPS do n8n. O IP dela é o único liberado no
   Asaas. Vai como ADR-0004.
3. **Segredos de produção nas variáveis do serviço no painel desse servidor.** Nunca no
   repositório, nunca na sessão do Claude Code. Vai como ADR-0005.
4. **Pix copia-e-cola fora** por enquanto: a fatura do Asaas já oferece Pix.

Da primeira rodada:
- **Painel:** Easypanel. **Provedor:** Hostinger, KVM 1, VPS separada da do n8n. **Sistema:**
  o modelo Ubuntu 24.04 com Easypanel pré-instalado.
- **Firewall:** o gerenciado da Hostinger (hPanel), que filtra antes do servidor. Só a porta do
  SSH aberta, SSH só por chave. A porta 3000 do Easypanel fica fechada; o acesso é por túnel
  SSH. As portas 80 e 443 também ficam fechadas, porque o sistema não recebe conexão.
- O runbook cita a documentação oficial da Hostinger e do Easypanel. O que não estiver
  documentado vai como VÃO.
- **Log em produção:** só JSON no stdout. O id do Asaas (`pay_`, `cus_`) pode ir para o log;
  nome, telefone, e-mail e valor nunca. Teste com marcador nesses quatro campos.
- **`ASAAS_BASE_URL`:** recusada sempre que estiver definida, sem ecoar o valor, e fora do
  `.env.exemplo`. O dono edita o `.env` dele depois do merge.
- **Chave no formato antigo:** recusada nos dois ambientes.
- **`VESPER_AMBIENTE` ausente:** falha sempre, sem valor padrão nem para sandbox.
- **"Nem ler fora do esquema dele"** cobre outro esquema e outro banco, não o catálogo do
  Postgres. As tabelas ficam no `public`.
- **O `enviar` em produção** recusa sempre nesta parte, com código 2, antes do banco e do Asaas.
- **Aceitas, como propostas:**
  - três segredos do banco (superusuário, dono e sistema);
  - `.dockerignore` próprio;
  - usuário da imagem conferido com `id -u`;
  - mutmut nos módulos de `src` e P1 para as guardas de `ci`;
  - ADRs 0003 a 0005;
  - dependabot para os arquivos novos.
- **Acréscimo do dono:** cada contêiner recebe só os próprios segredos. O sistema recebe só a
  URL do papel do sistema e a chave do Asaas. O passo das migrações recebe só a URL do dono. O
  superusuário fica só no Postgres, usado só na primeira inicialização. Uma guarda no compose de
  produção confere isso.

## O que existe hoje (medido no `main` `8e54601`)

- **Configuração.** `config.py` lê `VESPER_DATABASE_URL`, `ASAAS_API_KEY`, `ASAAS_BASE_URL`
  (padrão e único valor aceito: o sandbox) e `VESPER_EMAIL_REMETENTE`.
- **Guardas de ambiente.** `tests/unit/test_sem_meta.py` confere que a configuração lê
  exatamente essas quatro, e que o ambiente só é lido no `cli.py`.
- **`enviar`.** Só aceita os enviadores falsos (`cli.py:239`), com código 2 se vier outro.
- **Saída.** O relatório do `planejar` vai ao stdout com o nome do cliente e o valor
  (`cli.py:506`). O log vai ao stderr, em texto, pelo `FormatoDeLogSaneado`.
- **Imagens.** Não há Dockerfile do sistema; só o da P2 (`provas/mutmut/Dockerfile`), com
  `python:3.13.18-slim` e `uv:0.13.13` por digest. O `docker-compose.yml` é de desenvolvimento
  e publica a porta do Postgres em `127.0.0.1:5434`.
- **Migrações.** As 0001 a 0004 criam as tabelas sem nomear esquema, logo no `public`. A 0001
  semeia a empresa `vesper`. As chaves primárias são colunas identity.
- **Operações no banco que o código faz,** levantadas em `src` e confirmadas na seção 4 rodando
  os testes de integração com o papel do sistema:

  | Tabela | Operações | Onde |
  |---|---|---|
  | `empresas` | SELECT | `db/empresa.py` |
  | `clientes` | SELECT, INSERT, UPDATE; `ON CONFLICT DO UPDATE`; `FOR UPDATE` e `FOR SHARE` | sincronização, autorizações, reserva do envio |
  | `cobrancas` | SELECT, INSERT, UPDATE; `ON CONFLICT DO UPDATE` | sincronização, planejamento |
  | `lembretes_planejados` | SELECT, INSERT, UPDATE; `ON CONFLICT DO NOTHING`; `FOR SHARE` | planejamento, envio |
  | `envios` | SELECT, INSERT, UPDATE; `ON CONFLICT DO NOTHING` | envio |

  O código não usa DELETE, TRUNCATE, DDL, `alembic_version` nem trava consultiva.
  - `FOR UPDATE` e `FOR SHARE` exigem UPDATE na tabela travada ([SELECT][pg-select]).
  - `ON CONFLICT DO UPDATE` exige UPDATE, e toda forma de `ON CONFLICT` exige SELECT nas colunas
    lidas ([INSERT][pg-insert]).
  - Se o INSERT numa coluna identity pede privilégio na sequência, a documentação não diz. A
    medição responde (VÃO 10).

## Fora de escopo (partes seguintes ou VÃOS)

- **Parte 2:** backup e alertas.
- **Parte 3:** envio real de e-mail, com o host de fatura de produção e a forma JSON do
  relatório do `enviar`.
- **Sem parte marcada:**
  - WhatsApp real, Pix e webhook;
  - permissão por coluna: as permissões são por tabela e por operação;
  - endurecer o `pg_hba` para o superusuário não entrar pela rede interna (VÃO 12).

## Desenho

### 1. Ambiente explícito (`src/vesper_cobranca/config.py`)

- **`Ambiente`** (`StrEnum`): `SANDBOX = "sandbox"`, `PRODUCAO = "producao"`.
- **URL por ambiente, em constante** ([autenticação do Asaas][asaas-auth]):
  `URL_DO_ASAAS = {SANDBOX: "https://api-sandbox.asaas.com/v3", PRODUCAO: "https://api.asaas.com/v3"}`.
  `URL_SANDBOX` continua existindo, com o mesmo valor.
- **Prefixo da chave por ambiente:** `$aact_hmlg_` no sandbox, `$aact_prod_` em produção (mesma
  página).

`ler_configuracao(ambiente)` confere, nesta ordem, e para no primeiro erro com
`ConfiguracaoInvalida`. Nenhuma mensagem repete valor recebido.

1. **`VESPER_AMBIENTE`.** Ausente: "VESPER_AMBIENTE não definida: use sandbox ou producao".
   Qualquer valor que não seja exatamente `sandbox` ou `producao` também falha: vazio, com
   espaço, em maiúsculas, `prod`. A mensagem é "VESPER_AMBIENTE inválida: use exatamente sandbox
   ou producao, em minúsculas e sem espaços". Sem `strip` e sem `lower`.
2. **`ASAAS_BASE_URL` definida, com qualquer valor, até vazio:** "ASAAS_BASE_URL não é aceita:
   a URL do Asaas vem de VESPER_AMBIENTE; tire a variável".
3. **`VESPER_DATABASE_URL`:** obrigatória, como hoje.
4. **`ASAAS_API_KEY`:** obrigatória, com o `strip` de hoje. Depois a chave tem de começar com o
   prefixo do ambiente e ter corpo depois dele. Cada falha tem a sua mensagem:
   - chave do outro ambiente: "ASAAS_API_KEY é de sandbox, e VESPER_AMBIENTE é producao", ou o
     contrário;
   - `$aact_` sem `prod_` nem `hmlg_`: "ASAAS_API_KEY no formato antigo: gere uma chave nova no
     Asaas". O Asaas diz que as chaves antigas continuam funcionando ([novidade do
     prefixo][asaas-prefixo]); a recusa é decisão do dono;
   - qualquer outra coisa: "ASAAS_API_KEY não é uma chave do Asaas".
5. **`VESPER_EMAIL_REMETENTE`:** como hoje.

`Configuracao` ganha `ambiente: Ambiente`, e `asaas_url` passa a ser `URL_DO_ASAAS[ambiente]`. A
guarda das variáveis conhecidas continua exata: `VESPER_AMBIENTE`, `VESPER_DATABASE_URL`,
`ASAAS_API_KEY`, `ASAAS_BASE_URL` (lida só para recusar) e `VESPER_EMAIL_REMETENTE`.

Tudo isso roda antes de criar o engine e o cliente HTTP, então nenhuma requisição sai com
configuração errada.

O `.env.exemplo` perde `ASAAS_BASE_URL` e ganha `VESPER_AMBIENTE=sandbox`. O README diz o mesmo.

### 2. `enviar` travado em produção (`cli.py`)

- **Onde:** depois de `ler_configuracao` dar certo e antes de `criar_engine`.
- **Regra:** se o ambiente é `producao` e algum enviador é falso, sai com
  "enviar recusado em producao: os enviadores deste incremento são falsos. Nada foi reservado" e
  código 2. A condição é escrita assim ("enquanto forem falsos"), e não "sempre", para a parte 3
  trocar só a aceitação do enviador real. A trava que só aceita enviador falso continua como
  está.
- **Efeito:** nada abre o banco nem o Asaas. Não nasce linha em `envios`, e os lembretes
  continuam `planejado`.
- **O que roda em produção:** o `planejar` e os quatro comandos de autorização.

### 3. Saída e log em produção: só JSON

**Modo de saída.**
- **Regra:** `modo_de_saida(ambiente)` devolve `TEXTO` só quando `VESPER_AMBIENTE` é exatamente
  `sandbox`. Em qualquer outro caso devolve `JSON`: `producao`, ausente ou inválido. É falha
  fechada também no formato: um ambiente torto nunca imprime o relatório de texto com nomes.
- **Quem usa:** o `main` (stdout) e o `executar` (logging), que leem a mesma variável.

**Modo `TEXTO` (sandbox)** fica exatamente como hoje: relatório no stdout e log de texto no
stderr.

**Modo `JSON`:**
- **Formato das linhas.** Tudo vai ao stdout, uma linha por objeto, com
  `json.dumps(..., ensure_ascii=True)`. Todo caractere fora do ASCII vira escape, e nenhum
  caractere de controle chega cru ao log.
- **Linha de log.** `FormatoDeLogJson` em `saneamento.py` gera, por registro:
  - `momento`: UTC, ISO 8601, do próprio registro;
  - `nivel`;
  - `origem`: o nome do logger;
  - `evento`: a primeira palavra da mensagem, que já segue `evento chave=valor`;
  - `mensagem`: a linha, com o mesmo saneamento do `FormatoDeLogSaneado` (espaços juntos e
    escape).

  Nunca leva traceback nem `stack_info`, mesmo que algum registro traga `exc_info`. O
  stderr não recebe nada.
- **Linha do terminal.** Cada linha que hoje passa por `_escrever` vira
  `{"momento", "nivel": "INFO", "origem": "vesper_cobranca.cli", "evento": "saida", "mensagem"}`.
  A mensagem passa pela mesma marcação de terminal de hoje. O `momento` vem do relógio injetado
  do `main`.
- **Relatório do `planejar`.** Em JSON ele não tem nome nem valor. Os eventos são:
  - `lembrete_do_dia`: `cobranca` (o `pay_`), `vencimento`, `etapa`, `canal`, `novo`;
  - `nao_planejada`: `cobranca` (o `pay_` ou `null`), `motivo`, `detalhe`;
  - `resumo_do_planejar`: `data`, `na_lista`, `novos`, `cancelados`, `nao_planejadas`, `falha`.

  O `detalhe` vem só de constantes do código e do status do Asaas, já saneados (`checagem.py`,
  `planejamento.py`).
- **Relatórios do `enviar`.** Não têm forma JSON nesta parte: em produção o `enviar` recusa
  antes. Se alguém os chamar em modo JSON, eles levantam erro em vez de imprimir (falha fechada).
  A forma JSON fica para a parte 3.
- **Exceção.** O `-h` do argparse continua escrevendo texto direto, como hoje: é texto do código
  e só aparece se alguém pedir.

**Teste do dado pessoal.** O teste com marcador roda em modo JSON:
- **Marcadores:** um em cada um dos quatro campos (nome, telefone, e-mail e valor) dos dados do
  Asaas falso, mais o corpo da chave falsa.
- **Comandos:** `planejar`, os dois `autorizar-*` (com o telefone e o e-mail digitados), os dois
  `revogar-*` e o `enviar` recusado.
- **O que confere:** nenhum marcador aparece no stdout, no log nem no texto de exceção. Cada
  linha do stdout é um JSON válido. O stderr fica vazio.
- **Como confere:** sem repetir o marcador na mensagem de falha. A comparação vira um booleano
  antes do `assert`, para a chave falsa não ir parar nas saídas da P1.

### 4. Banco: três papéis, cada contêiner com o próprio segredo

**Papéis.** São criados pelo superusuário no `init` da imagem oficial, que só roda com a pasta de
dados vazia ([imagem postgres][pg-imagem]).
- **`vesper_super`** (`POSTGRES_USER`): o superusuário. Só o contêiner do Postgres tem a senha.
  Não é usado depois da primeira inicialização.
- **`vesper_dono`:** `LOGIN`, sem `SUPERUSER`, `CREATEDB` nem `CREATEROLE`. É dono do banco
  `vesper` e, por isso, do `public` ([pg_database_owner][pg-papeis]). Só o passo das migrações
  usa este papel.
- **`vesper_sistema`:** `LOGIN`, sem nada além do que a lista medida pede.

**SQL dos papéis.**
- **Onde fica:** `docker/producao/postgres-init/papeis.psql`. A extensão `.psql` faz o entrypoint
  da imagem ignorar o arquivo; quem o roda é `01-papeis.sh`, com `psql -v ON_ERROR_STOP=1` e as
  variáveis passadas por `-v`. O psql cita cada valor com `:'nome'` e `:"nome"`, então nenhum
  valor entra no SQL sem aspas.
- **O que faz:**
  - cria os dois papéis com o verificador recebido (ver P1 abaixo);
  - `ALTER DATABASE vesper OWNER TO vesper_dono`;
  - `REVOKE ALL ON DATABASE vesper FROM PUBLIC`, que tira o `CONNECT` e o `TEMPORARY` que o
    PUBLIC tem por padrão ([privilégios][pg-priv]);
  - `GRANT CONNECT ON DATABASE vesper TO vesper_sistema`;
  - `REVOKE ALL ON SCHEMA public FROM PUBLIC` e `GRANT USAGE ON SCHEMA public TO vesper_sistema`
    ([esquemas][pg-esquemas]);
  - `REVOKE CONNECT ON DATABASE postgres, template1 FROM PUBLIC`.
- **Testes:** o teste de integração roda o mesmo arquivo. Uma guarda confere que ele só usa
  variáveis `:'x'` e `:"x"` e nenhum comando de barra do psql, para o executor do teste ser fiel.

**Como o init recebe as senhas do dono e do sistema (P1, decidida).** Para criar os papéis com
senha, o init precisa delas, e isso quebraria "cada contêiner só os próprios segredos". O dono
escolheu o **verificador SCRAM**:
- **Como funciona:** o contêiner do Postgres recebe, além da senha dele, o verificador
  `SCRAM-SHA-256$<iterações>:<sal>$<StoredKey>:<ServerKey>` de cada senha. Uma senha já cifrada
  em SCRAM é gravada como veio ([CREATE ROLE][pg-createrole]; formato em [pg_authid][pg-authid]).
- **Por que não serve para entrar:** o verificador é o mesmo valor que o Postgres guarda no
  banco. Para entrar seria preciso a `ClientKey`, que não sai da `StoredKey`
  ([RFC 5802][rfc5802]). Com senha aleatória de 256 bits, nem a adivinhação offline anda.
- **Quem gera:** o comando `vesper-cobranca segredos-do-banco`, que o Gabriel roda na máquina
  dele, fora do Claude Code. Ele sorteia as três senhas com `secrets.randbits(256)`, em
  hexadecimal, e imprime as seis linhas que vão para o painel:
  - `VESPER_SUPER_SENHA`;
  - os dois verificadores;
  - `VESPER_DONO_URL` e `VESPER_SISTEMA_URL`, com a senha dentro.

  Os valores com `$` saem entre aspas simples, que o Compose lê literalmente
  ([interpolação][compose-interp]).
- **Onde recusa:** em modo JSON, para senha nunca ir a log de produção.
- **Alternativas descartadas:**
  - (b) o Postgres recebe as senhas puras só na primeira inicialização, e o Gabriel as apaga do
    painel depois. É mais simples, mas quebra a regra durante o init e depende de um passo à mão;
  - (c) os papéis nascem sem senha, e o Gabriel define as duas com `\password` num
    `docker exec` no Postgres. Nenhuma senha passa pelo painel do Postgres, mas são dois passos
    interativos e manuais.

**Permissões medidas.** Ficam em `src/vesper_cobranca/db/permissoes.py`:
- `PAPEL_DO_SISTEMA = "vesper_sistema"`, `PAPEL_DONO = "vesper_dono"`;
- `aplicar_permissoes(conexao, papel=PAPEL_DO_SISTEMA)` revoga tudo do papel nas tabelas e
  sequências do `public` e concede a lista medida: SELECT em `empresas`; SELECT, INSERT e UPDATE
  em `clientes`, `cobrancas`, `lembretes_planejados`, `envios` e, com a migração 0005,
  `execucoes_agendadas` (seção 7);
- se a medição mostrar que as colunas identity pedem USAGE na sequência, esse GRANT entra, com o
  resultado registrado.

**Comando `vesper-cobranca migrar`.** É o passo à parte. Lê exatamente `VESPER_AMBIENTE` e
`VESPER_DATABASE_URL`, e tem guarda exata própria. Não lê a chave do Asaas.
1. Recusa rodar como superusuário (`rolsuper`) ou como `vesper_sistema`.
2. Roda `alembic upgrade head` pela API do Alembic com o `alembic.ini` da pasta atual (`/app` na
   imagem).
3. Aplica as permissões ao `vesper_sistema` e emite `migracao_concluida` e
   `permissoes_aplicadas`.
4. Se o papel do sistema não existe, falha com código 1.

Em desenvolvimento continua `uv run alembic upgrade head`, como no README.

**Testes de integração** (`tests/integracao/test_papeis.py`):
- **Preparação.** Um banco `vesper_papeis_teste` e papéis de nome próprio de teste, criados pelo
  `papeis.psql` com verificadores gerados na hora. O `migrar` roda como o dono, e as permissões
  são aplicadas.
- **Recusas.** Como sistema, cada caso tem de dar `InsufficientPrivilege` (ou recusa de conexão):
  - `CREATE TABLE`, `CREATE TEMP TABLE`, `CREATE SCHEMA`, `CREATE FUNCTION`;
  - `ALTER TABLE clientes ADD COLUMN`, `DROP TABLE envios`, `TRUNCATE envios`,
    `DELETE FROM envios`;
  - `SELECT` em `alembic_version`, `SELECT` numa tabela do esquema `outro` (criado pelo dono);
  - conexão ao banco `postgres`, `SET ROLE vesper_dono`.
- **Suficiência.** Os testes de integração do `cli` passam a abrir o banco com um papel de
  sistema de teste: a fixture `url_banco` devolve a URL dele, e as permissões vêm do mesmo
  `aplicar_permissoes`. A suíte inteira prova que a lista basta, e qualquer código novo que
  precise de mais falha no teste. Quem prepara os dados continua sendo o superusuário de teste.
- **Efeito colateral.** O `REVOKE CONNECT` em `postgres` e `template1` vale para o cluster de
  desenvolvimento e do CI. Não muda nada lá, porque só o superusuário conecta.

### 5. Imagem do sistema (`docker/producao/Dockerfile`)

**Etapas.**
- **`construcao`:**
  - `python:3.13.18-slim` por digest, a mesma da P2;
  - `uv:0.13.13` por digest, copiado de `ghcr.io/astral-sh/uv`, a mesma versão do CI;
  - `uv sync --locked --no-dev --no-install-project` com só `pyproject.toml`, `uv.lock`,
    `.python-version` e `README.md`;
  - depois, `uv sync --locked --no-dev --no-editable` com `src/`;
  - `UV_COMPILE_BYTECODE=1`, `UV_LINK_MODE=copy`, `UV_PYTHON_DOWNLOADS=never`, conforme a
    [integração do uv com Docker][uv-docker].
- **`final`:**
  - a mesma base;
  - usuário `vesper` com UID e GID 10001, sem shell de login;
  - copia só `/opt/venv`, `alembic.ini` e `migrations/`, com `WORKDIR /app`;
  - `USER 10001:10001`, sem `EXPOSE` e sem `ENTRYPOINT`. O comando de cada serviço vem do compose.

**Contexto.** `docker/producao/Dockerfile.dockerignore` lista o que entra e ignora o resto
([ignore por Dockerfile][docker-ctx]). Começa com `*` e libera só os caminhos acima. Isso
importa porque o Easypanel grava um `.env` com os segredos na pasta do build quando "Create .env
file" está ligado ([compose do Easypanel][ep-compose]).

**Guarda** (`ci/producao.py`, testes em `tests/ci/test_producao.py` e
`tests/guarda/test_producao.py`). Lê o Dockerfile e o ignore, e cada regra devolve um problema
por item:
- toda imagem de `FROM` e de `COPY --from` com tag e digest (o `ci/imagens.py` de hoje);
- a última etapa tem `USER` e ele não é root: nem `root`, nem `0`, nem `0:0`;
- nenhum `ADD` de URL (`http://`, `https://`, `git@`, `ssh://`);
- nenhum segredo:
  - nenhum `ARG` nem `ENV` com nome de segredo (`KEY`, `SECRET`, `SENHA`, `PASSWORD`, `PASSWD`,
    `TOKEN`, `CREDENCIAL`, `DATABASE_URL`, `ASAAS`), com valor ou sem;
  - nenhum texto que a regra do Asaas do gitleaks pegue
    ([ARG e ENV ficam na imagem][docker-secrets]);
- nenhum `EXPOSE`;
- o ignore começa com `*` e não libera nada que case com `.env`.

Mais duas conferências de imagem: o uv da imagem tem de ser o mesmo do CI, e o Python, o mesmo
da P2.

**Conferência da imagem construída.** O comando `uv run --frozen python -m ci.imagem conferir
<tag>` confere três coisas:
- `id -u` dentro do contêiner não é 0;
- `/app/.env` não existe;
- `vesper-cobranca enviar` com `VESPER_AMBIENTE=producao` e `--network none` sai com código 2
  e só JSON. A chave falsa de produção é montada na hora e passa por variável, sem ir para o
  log.

O módulo chama o `docker` com argumentos fixos, nunca `inspect` nem `history`, e tem testes com
um executor falso.

### 6. Compose de produção (`compose.producao.yml`, na raiz)

**Lugar.** Fica na raiz porque o Easypanel resolve os caminhos relativos a partir da pasta do
build. Assim o mesmo arquivo funciona no painel e no teste local
([compose do Easypanel][ep-compose]). O deploy do painel roda `docker compose up --build -d`.

**Serviços.**
- **`postgres`:**
  - `postgres:17.12` com o mesmo digest do compose de desenvolvimento e do CI;
  - variáveis:
    - `POSTGRES_USER: vesper_super`, `POSTGRES_DB: vesper` (literais);
    - `POSTGRES_PASSWORD: ${VESPER_SUPER_SENHA}`;
    - `VESPER_DONO_VERIFICADOR: ${VESPER_DONO_VERIFICADOR}`;
    - `VESPER_SISTEMA_VERIFICADOR: ${VESPER_SISTEMA_VERIFICADOR}`;
  - volume nomeado `dados_postgres` em `/var/lib/postgresql/data`, e
    `./docker/producao/postgres-init` em `/docker-entrypoint-initdb.d`, só leitura;
  - só na rede `interna`;
  - healthcheck `pg_isready -h 127.0.0.1 -U vesper_super -d vesper`. Durante o init, o servidor
    temporário só escuta no socket ([imagem postgres][pg-imagem]), e o serviço só fica saudável
    quando o servidor de verdade sobe. Sem `-U`, o `pg_isready` entra como `root`, e o servidor
    registra `FATAL: role "root" does not exist` a cada checagem (medido);
  - `security_opt: ["no-new-privileges:true"]`. Medido em 2026-12-10 com a mesma imagem e um
    script de init: sobe, roda o init, fica pronto em 2 s, e o processo principal tem
    `NoNewPrivs: 1`. Sem `cap_drop`, porque o entrypoint precisa trocar de usuário e acertar o
    dono da pasta de dados.
- **`migracoes`:**
  - build do Dockerfile acima, comando `vesper-cobranca migrar`;
  - variáveis: `VESPER_AMBIENTE: producao` (literal) e `VESPER_DATABASE_URL: ${VESPER_DONO_URL}`;
  - só na rede `interna`, com `restart: "no"`;
  - depende do `postgres` saudável.
- **`sistema`:**
  - o mesmo build, com o comando do agendamento (seção 7);
  - variáveis: `VESPER_AMBIENTE: producao` (literal),
    `VESPER_DATABASE_URL: ${VESPER_SISTEMA_URL}` e `ASAAS_API_KEY: ${ASAAS_API_KEY}`;
  - nas redes `interna` e `saida`;
  - depende de `migracoes` com `service_completed_successfully`
    ([depends_on][compose-deps]). Se a migração falha, o sistema não sobe;
  - `restart: unless-stopped`.

**Endurecimento de `migracoes` e `sistema`** (acréscimo do dono): `read_only: true`,
`cap_drop: [ALL]` e `security_opt: ["no-new-privileges:true"]`. `tmpfs` só onde a medição da
prova local pedir, e o que ela mediu fica registrado. A documentação do Easypanel não fala dessas
chaves (VÃO 14).

**Redes e volume.**
- **`interna`:** `internal: true`, isolada de fora ([redes][compose-redes]).
- **`saida`:** só o sistema está nela, para falar com o Asaas.
- **Volume:** só `dados_postgres`.

Nenhum serviço tem `ports`, `container_name`, `env_file`, `secrets`, `network_mode` ou
`privileged`. O Easypanel desaconselha `ports` e `container_name` em compose
([compose do Easypanel][ep-compose]).

**Guarda do compose** (`ci/producao.py`):
- toda `image` com tag e digest; o `build` aponta para `docker/producao/Dockerfile` com contexto
  `.`;
- o Postgres é a mesma imagem do compose de desenvolvimento;
- nenhuma das chaves proibidas acima;
- `interna` é `internal: true`; `postgres` e `migracoes` só em `interna`; o `sistema` em `interna`
  e `saida`;
- o volume nomeado e o init só leitura;
- **o acréscimo do dono:** as variáveis de cada serviço são exatamente as listadas acima. Cada
  variável do painel (`VESPER_SUPER_SENHA`, os dois verificadores, as duas URLs e
  `ASAAS_API_KEY`) aparece em exatamente um serviço, inteira (`${NOME}`), e nenhuma em `command`;
- `depends_on`: migrações com o Postgres saudável, sistema com as migrações concluídas;
- o endurecimento: `read_only: true`, `cap_drop` exatamente `[ALL]` e `no-new-privileges:true` em
  `migracoes` e `sistema`; `no-new-privileges:true` no `postgres`; nenhum `cap_add`; `tmpfs` só
  nos caminhos medidos.

**Prova local do zero** (uma vez, para o PR, sem rede além dos registros de imagem):
`docker compose -f compose.producao.yml --env-file <arquivo vazio> -p vesper-prod-teste`, com os
valores sorteados na hora e passados pelo ambiente do processo, nunca impressos. Sobem o
`postgres` e as `migracoes`, e a prova confere:
- as migrações concluídas e as permissões aplicadas;
- o sistema sem DDL e o superusuário fora do sistema;
- `docker compose run --rm --no-deps sistema vesper-cobranca enviar` recusado com código 2;
- o endurecimento, de dentro de cada contêiner e sem `docker inspect`: gravar na raiz falha em
  `migracoes` e `sistema`; `CapEff` zerado neles; `NoNewPrivs: 1` nos três, lido no
  `/proc/1/status`.

O `planejar` nunca roda nessa prova, porque chamaria o Asaas de produção. No fim, `down -v`.

### 7. Agendamento do `planejar` (P2 em aberto)

O `planejar` é idempotente: rodar duas vezes no mesmo dia não duplica lembrete (ADR-0001).
Proponho uma vez por dia, às **08:05 de São Paulo**, todos os dias. Hoje só ele é agendado; o
`enviar` continua travado. As quatro opções:

| | Como | Segurança: prós | Segurança: contras |
|---|---|---|---|
| (a) Agendador do painel | "Scripts" com cron do Easypanel | Nada novo na imagem; aparece no painel | Só existe para serviço App, não para Compose ([App][ep-app], [cron][ep-cron]), e separar o sistema do Postgres quebra a rede interna (a rede entre App e Compose não está documentada); "segue a hora do servidor" ([App][ep-app]); a configuração fica fora do repositório e do PR |
| (b) supercronic no contêiner | binário v0.2.52 baixado na construção, com SHA1 (o único que o projeto publica) e SHA-256 (do digest do GitHub) conferidos; `crontab` versionado | Versionado e revisado no PR; não depende do painel; roda sem root | Binário novo fora do dependabot; a saída do job sai embrulhada em linhas de texto no stderr, sem modo JSON documentado ([README][supercronic]), o que fere "só JSON"; contornar exige redirecionar para `/proc/1/fd/1` |
| (c) Timer do sistema | `systemd` na VPS chamando `docker exec` no contêiner | Fuso explícito no `OnCalendar`; recupera execução perdida (`Persistent=`) | Configuração na VPS, fora do repositório e do CI, como root; o nome do contêiner que o Easypanel gera não está documentado; a saída vai ao journald, não aos logs do painel |
| (d) Agendador próprio no contêiner | `vesper-cobranca agendar`: espera até 08:05 de São Paulo pelo relógio injetado e roda `vesper-cobranca planejar` como subprocesso, com a saída indo direto ao stdout do contêiner | Nenhum binário nem dependência nova; JSON nativo; fuso pelo `zoneinfo`; testado com relógio falso e coberto pelo mutmut; versionado; ao subir depois das 08:05, roda o dia na hora, então um deploy ou um reinício não faz perder o dia | Código nosso para manter; um processo Python fica no ar o dia todo |

**O dono escolheu (d)** em 2026-12-10, só para o `planejar`. O horário do `enviar` se decide na
parte 3.
- **Por que não (b):** a "versão e checksum fixos" pedida se cumpre sem binário de fora. O
  supercronic esbarraria no "só JSON no stdout".
- **Por que não (a) e (c):** (a) obrigaria a desmontar o compose, e (c) põe configuração fora do
  repositório.
- **Como (d) funciona:**
  - `agendar` confere a configuração inteira ao subir: se estiver torta, o contêiner sai e o
    erro aparece no log;
  - confere o horário a cada minuto, no máximo, então um salto de relógio não faz pular o dia;
  - **uma vez por dia é garantia, no banco** (acréscimo do dono). A tabela
    `execucoes_agendadas` (migração 0005) tem uma linha única por empresa, tarefa e dia de São
    Paulo, com a hora do início, a do término e o código de saída:
    - às 08:05, ou ao subir depois delas, o `agendar` reserva o dia **antes** de chamar o
      `planejar`, com um INSERT que não faz nada se a linha já existe;
    - só quem reservou chama o `planejar`. No fim, grava na mesma linha a hora do término e o
      código de saída;
    - reinício no mesmo dia não roda, tenha terminado ou não. Se a linha não tem término, o
      `agendar` emite `planejar_agendado_sem_termino`, que vira alerta na parte 2; se tem,
      `planejar_agendado_ja_rodou`;
    - dois `agendar` ao mesmo tempo: a linha única deixa só um reservar;
    - rodar de novo no mesmo dia fica só pelo comando `planejar`, à mão, que não lê nem grava
      essa tabela;
  - **motivo do dono:** num ciclo de reinícios depois das 08:05, cada rodada consultaria o
    Asaas, e centenas de consultas por hora podem bloquear a chave;
  - no SIGTERM, espera o `planejar` em curso e sai. Se o Docker cortar antes, a linha fica sem
    término, e o dia não é repetido sozinho;
  - a falha controlada (código 1) também ocupa o dia; a nova tentativa tem prazo (VÃO 15).

### 8. CI

- **Job `testes`:** `uv sync --frozen` vira `uv sync --locked`. O `--locked` falha se o
  `uv.lock` não bate com o `pyproject.toml`.
- **Job novo `imagem`:**
  1. checkout e setup-uv, com a mesma fixação dos outros jobs;
  2. a guarda (`uv run --frozen pytest tests/guarda/test_producao.py -q`);
  3. `docker build --file docker/producao/Dockerfile --tag vesper-cobranca:ci .`;
  4. `uv run --frozen python -m ci.imagem conferir vesper-cobranca:ci`.

  Nenhuma action nova; sem `${{ }}` em `run`.
- **Guarda dos workflows:** a lista `COMANDOS` de `tests/guarda/test_workflows.py` ganha o job
  novo e o `--locked`.
- **Dependabot:** ganha `docker` em `/docker/producao`, com o mesmo `ignore` do Python da P2. A
  documentação não diz se o ecossistema `docker-compose` lê `compose.producao.yml` (VÃO 11).
  Por isso a guarda que exige o mesmo Postgres nos dois compose deixa vermelho o PR do
  dependabot que só atualizar um, e a troca fica à vista.

### 9. Rede nos testes: o bloqueio de hoje basta

O `tests/conftest.py` já faz `httpx.HTTPTransport.handle_request` levantar "rede real bloqueada
nos testes" em todo teste não marcado `sandbox`, com prova em `tests/unit/test_infra_testes.py`.
Com a URL de produção no código, é ele que garante que um teste que esqueça o transporte falso
falhe, em vez de chamar o Asaas de produção. Nada muda nele.

### 10. ADRs

- **0003, sem webhook do Asaas.** A evidência:
  - `checagem.py`, `Motivo.PAGA` (`paga_na_checagem`);
  - `test_pagou_depois_do_planejar_nao_recebe` em `tests/integracao/test_envio.py` e em
    `tests/integracao/test_envio_email.py`;
  - os mutantes da P1 que desligam ou ignoram a reconsulta: `envio-ca3-sem-consulta`,
    `envio-ca3-consulta-ignorada` e `email-s-reconsulta-ignorada`.

  A consequência é a dependência do Asaas no momento do envio: se ele não responde, não envia.
- **0004, servidor próprio.** Uma VPS só para a cobrança, separada da do n8n, com o IP dela como
  o único liberado na lista de IPs do Asaas ([whitelist][asaas-ip]).
- **0005, segredos no painel.**
  - **Onde ficam:** nas variáveis do serviço no Easypanel, cada contêiner com os seus (a guarda
    do compose), os verificadores SCRAM no lugar das senhas no Postgres (se P1 for aceita), e
    nunca no repositório nem na sessão do Claude Code;
  - **Fora desta parte:** como girar cada segredo fica nos VÃOS.

### 11. Runbook (`docs/producao/runbook.md`)

Para o Gabriel executar, com links oficiais. Cada citação é conferida na página antes do commit.

1. **Criar a VPS** com o modelo Ubuntu 24.04 com Easypanel ([modelo][ho-easypanel]). **Antes de
   abrir o painel, ativar o firewall:** a primeira visita à porta 3000 cria a conta de
   administrador ([modelo][ho-easypanel]), e quem chegar primeiro fica com ela.
2. **Firewall do hPanel:** uma regra de aceitação TCP 22 e mais nada. Ativar e aplicar.
   - Depois de ativado, o firewall descarta o que não tiver regra, antes do servidor, em IPv4 e
     IPv6 ([firewall][ho-firewall], [segurança da VPS][ho-seguranca]).
   - Conferir de fora que 3000, 80 e 443 não respondem.
3. **SSH só por chave,** sem depender de a chave no hPanel desligar a senha (VÃO 7):
   - a chave entra pelo hPanel ([chaves SSH][ho-ssh]);
   - criar um usuário com sudo e entrar com ele por chave, numa sessão nova;
   - o arquivo `/etc/ssh/sshd_config.d/00-hardening.conf` leva `PasswordAuthentication no`,
     `KbdInteractiveAuthentication no` e `PermitRootLogin no` ([segurança da VPS][ho-seguranca],
     [sshd_config][man-sshd-config]). Os arquivos da pasta entram em ordem lexical, e o sshd
     fica com o primeiro valor que lê, então o `00-` vale sobre os outros;
   - conferir a sintaxe com `sshd -t` e a configuração efetiva com `sshd -T` ([sshd][man-sshd]):
     as três chaves têm de sair com `no`;
   - recarregar o serviço e, de fora, abrir uma conexão nova forçando senha
     (`ssh -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive`).
     Ela tem de ser recusada, e só depois a sessão atual é fechada.
4. **Atualizações automáticas de segurança** (`unattended-upgrades`), conferidas com o
   `--dry-run` ([Ubuntu][ub-updates]).
5. **Túnel para o painel:** `ssh -N -L 3000:127.0.0.1:3000 usuario@IP` ([ssh][man-ssh]). Criar
   a conta e ligar o 2FA. O 2FA existe ([API][ep-2fa], [changelog 2.38.1][ep-2fa-log]); onde
   ligá-lo na interface não está documentado (VÃO 5). Atualização do painel:
   [manutenção][ep-manutencao].
6. **Serviço Compose do Git:**
   - o repositório é privado, com a chave SSH do serviço como deploy key só de leitura;
   - caminho do build `/`, arquivo `compose.producao.yml`
     ([compose do Easypanel][ep-compose]).
7. **Segredos:**
   - rodar `vesper-cobranca segredos-do-banco` na própria máquina, fora do Claude Code, com o
     `VESPER_AMBIENTE=sandbox` do `.env` de desenvolvimento (em modo JSON o comando recusa), e
     colar as linhas no ambiente do serviço;
   - pôr a chave de produção do Asaas entre aspas simples;
   - ligar "Create .env file" ([compose do Easypanel][ep-compose]);
   - o Easypanel copia `.env.example` para o editor quando o repositório não tem `.env` (mesma
     página). O daqui se chama `.env.exemplo` e não é copiado: o editor começa vazio;
   - o `.dockerignore` mantém esse `.env` fora da imagem.
8. **Subir:** o deploy do painel. No log, conferir que as migrações terminaram
   (`migracao_concluida`, `permissoes_aplicadas`) e que o sistema subiu. Depois, conferir o
   endurecimento de dentro dos contêineres, sem `docker inspect`, que mostraria as variáveis com
   os segredos: `grep -E 'NoNewPrivs|CapEff' /proc/1/status` e uma tentativa de gravar na raiz,
   que tem de falhar. O que o Easypanel não aplicar vai para o VÃO 14.
9. **Conferir o primeiro `planejar`:**
   - rodar uma vez na mão, por SSH, com `docker exec -it <contêiner do sistema>
     vesper-cobranca planejar`; o contêiner se acha por `docker ps --filter
     label=com.docker.compose.service=sistema`, que imprime só o nome;
   - ler os eventos JSON e conferir que não há nome nem valor no log;
   - conferir a execução agendada no dia seguinte.
10. **Travas do Asaas:**
    - o IP da VPS na lista de IPs autorizados: IP fora dela recebe 403 ([whitelist][asaas-ip]);
    - deixar ligado o "Evento crítico em requisições de saque", que já é o padrão: o saque pela
      API espera aprovação manual (mesma página; [ações críticas][asaas-criticas]).
11. **Como desligar:** parar o serviço no painel. Nada é enviado nesta parte, então não há o que
    desfazer.
12. **VÃOS** da operação.

## Testes do caminho ruim

| Caso | Resultado esperado |
|---|---|
| `VESPER_AMBIENTE` ausente, vazio, ` producao`, `producao `, `PRODUCAO`, `Sandbox`, `prod` | `ConfiguracaoInvalida`, código 2, nenhuma requisição, nenhum engine |
| `ASAAS_BASE_URL` com a URL do sandbox, a de produção, vazia, outra | recusa sem ecoar; o valor leva marcador e o marcador não aparece |
| chave `$aact_hmlg_` em `producao`; `$aact_prod_` em `sandbox`; formato antigo nos dois; só o prefixo; sem o `$` | recusa antes de qualquer requisição; o corpo da chave falsa não aparece em saída, log nem exceção |
| `enviar` em `producao` com enviador falso | código 2, nenhuma linha em `envios`, lembretes `planejado`, nenhuma chamada ao Asaas falso |
| papel do sistema com DDL, TRUNCATE, DELETE, tabela temporária, outro esquema, outro banco | `InsufficientPrivilege` ou conexão recusada |
| marcadores em nome, telefone, e-mail e valor, em modo JSON | nenhum aparece; cada linha do stdout é JSON; stderr vazio |
| `migrar` como superusuário ou sem o papel do sistema | recusa, código 1 ou 2, nada migrado |
| dois `agendar` no mesmo dia, em sequência | o segundo não chama o `planejar`; no dia seguinte, chama |
| dois `agendar` ao mesmo tempo | só um chama o `planejar` |
| reinício depois de uma rodada sem término | não chama; emite `planejar_agendado_sem_termino` |
| `migracoes` ou `sistema` gravável, com capacidades ou sem `no-new-privileges`; `postgres` sem `no-new-privileges` | a guarda do compose aponta |
| teste que esquece o transporte falso | o bloqueio de hoje: "rede real bloqueada nos testes" |

## Provas

- **Mutantes da P1**, cada um com sintoma declarado, os nomes com prefixo `prod-`:
  - **ambiente:** padrão quando ausente; `strip` ou `lower`; `ASAAS_BASE_URL` aceita;
  - **chave:** prefixo não conferido; formato antigo aceito; chave ecoada na mensagem;
  - **`enviar`:** roda em produção; recusa depois de reservar;
  - **saída e log:** log de texto em produção; nome no relatório JSON; traceback no JSON; modo
    texto com ambiente inválido;
  - **imagem:** imagem sem digest, `USER` root, `ADD` de URL, `ARG` com nome de segredo,
    `EXPOSE`, ignore aberto;
  - **compose:**
    - porta publicada;
    - Postgres na rede de saída;
    - rede `interna` sem `internal`;
    - chave do Asaas no serviço das migrações;
    - URL do dono no sistema;
    - `env_file`;
    - imagem sem digest;
    - sistema sem esperar as migrações;
    - `read_only` fora do sistema e desligado nas migrações;
    - `cap_drop` fora do sistema e parcial nas migrações;
    - `no-new-privileges` fora do sistema e do Postgres;
  - **papéis:**
    - sistema com DELETE ou TRUNCATE;
    - sistema sem UPDATE em `envios` (os testes do `cli` ficam vermelhos);
    - TEMPORARY não revogado;
    - CREATE no `public`;
    - privilégio padrão amplo, que deixa o sistema ler outro esquema e `alembic_version`;
    - CONNECT em `postgres` não revogado;
    - `migrar` como superusuário;
  - **CI:** `--frozen` de volta, job `imagem` sem a conferência;
  - **agendamento:**
    - roda fora das 08:05;
    - chama o `planejar` sem ter reservado o dia;
    - a linha do dia sem a restrição única, e dois `agendar` ao mesmo tempo rodam os dois;
    - retoma a rodada sem término;
- **mutmut** em `config.py`, `saneamento.py` (com o formatador novo), `db/scram.py` e no
  agendador. `permissoes.py` precisa de Postgres e fica com a P1 e a integração, como a
  orquestração.
- **Suíte inteira** verde.
- **P1 completa duas vezes seguidas,** as duas com o total novo. São mais uns 47 mutantes. Pela
  conta do PR #9, isso passa dos 30 minutos, que é o gatilho que o dono deu para o PR da pasta
  de bytecode compartilhada. Registro o tempo e, se passar, aviso.
- **gitleaks** num clone temporário.
- **Prova local do zero** do compose (seção 6).
- **CI verde.**
- **Revisão final por revisor novo;** depois, verificação do zero num clone limpo.

## Respostas às perguntas (2026-12-10)

- **P1 (seção 4):** verificador SCRAM.
- **P2 (seção 7):** (d), `agendar` às 08:05 de São Paulo, todos os dias, só para o `planejar`.
  Acréscimo: "uma vez por dia" vira garantia no banco, com a reserva do dia no início e o término
  na mesma linha. Testes: dois `agendar` no mesmo dia, em que o segundo não chama o `planejar`; o
  dia seguinte chama; dois `agendar` ao mesmo tempo, em que só um chama. Mutante na P1.
- **Endurecimento do compose (seção 6):** `read_only`, `cap_drop: [ALL]` e `no-new-privileges` em
  `migracoes` e `sistema`; `no-new-privileges` no `postgres`, com a subida e o init medidos. A
  guarda confere, com mutantes. O que o Easypanel não aceitar vira VÃO.
- **Runbook do SSH (seção 11):** não depender de a chave desligar a senha. O sshd desliga a senha
  e o root, e o `sshd -T` e uma conexão forçando senha conferem antes de fechar a sessão atual.
  `PermitRootLogin no`, com usuário sudo.
- **P1 da prova:** se passar de 30 minutos, avisar com o número. O PR da pasta de bytecode
  compartilhada vem logo depois deste.

## Decisões que tomei (mudam se o dono disser)

1. **Nomes:**
   - papéis `vesper_super`, `vesper_dono` e `vesper_sistema`, banco `vesper`;
   - variáveis do painel `VESPER_SUPER_SENHA`, `VESPER_DONO_VERIFICADOR`,
     `VESPER_SISTEMA_VERIFICADOR`, `VESPER_DONO_URL`, `VESPER_SISTEMA_URL` e `ASAAS_API_KEY`.
2. **`VESPER_AMBIENTE: producao`** escrito no compose, não no painel: o arquivo de produção não
   tem como rodar em sandbox.
3. **`VESPER_EMAIL_REMETENTE`** fora do sistema em produção nesta parte: não há e-mail.
4. **`migrar` e `segredos-do-banco` como subcomandos do `cli`,** cada um com a própria guarda
   exata de variáveis. Assim o ambiente continua sendo lido só no `cli.py`.
5. **A migração roda a cada deploy,** como serviço de uma vez só. É idempotente e reaplica as
   permissões.
6. **Lugares dos arquivos:** o compose de produção na raiz, como `compose.producao.yml`; o
   Dockerfile, o ignore e o init em `docker/producao/`.
7. **Healthcheck do Postgres por TCP** (seção 6).
8. **Runbook em `docs/producao/runbook.md`.**

## VÃOS (não documentado ou para depois)

1. **Easypanel:** `profiles` e `depends_on` com condição não estão na documentação dele. Como o
   deploy é `docker compose up --build -d`, vale a do Compose
   ([depends_on][compose-deps]). A prova local confere.
2. **Easypanel:** se a interpolação funciona sem "Create .env file", e onde os valores ficam
   guardados no servidor.
3. **Easypanel:** se o painel liga os serviços do compose a uma rede própria. O runbook confere
   com `docker network ls`.
4. **Easypanel:** shell e TTY para serviço Compose. O runbook usa SSH e `docker exec -it`.
5. **Easypanel:** onde ligar o 2FA na interface, e HTTPS ou restrição do painel pela interface.
6. **Easypanel:** retenção dos logs (parte 2).
7. **Hostinger:**
   - se o firewall deixa passar as respostas das conexões que a VPS abre. O "só vale para
     conexões novas" sugere que sim, mas não está escrito. O primeiro `planejar` confere;
   - o número máximo de regras;
   - se adicionar a chave SSH desliga a senha. O runbook não depende disso: desliga a senha no
     sshd.
8. **Asaas:** como é o formato antigo da chave; se a lista de IPs aceita CIDR e IPv6, e se vale
   por chave ou por conta. Há também uma divergência no nome do menu ("Segurança" e "Mecanismos
   de segurança").
9. **Túnel:** se o painel responde em `127.0.0.1:3000` dentro da VPS. Se não, o túnel aponta
   para o IP público, por dentro dela.
10. **Postgres:** se o INSERT em coluna identity pede USAGE na sequência. A medição da seção 4
    responde.
11. **Dependabot:** quais nomes de compose o ecossistema `docker-compose` lê.
12. **Superusuário pela rede interna:** o `pg_hba` da imagem aceita qualquer papel com senha
    ([pg_hba][pg-hba]; a imagem escreve a regra antes do init). Uma linha `reject` para o
    superusuário fica para a parte 2, com teste.
13. **Giro dos segredos** (como trocar cada senha e a chave do Asaas): parte 2.
14. **Easypanel e o endurecimento:** a documentação do compose só aponta conflito com
    `container_name` e `ports` ([compose do Easypanel][ep-compose]). Sobre `read_only`,
    `cap_drop`, `security_opt` e `tmpfs`, não diz nada. Como o deploy é
    `docker compose up --build -d`, vale o Compose; o runbook confere de dentro dos contêineres.
15. **Nova tentativa do `planejar` agendado. Prazo: antes de agendar o `enviar` (parte 3).** Hoje
    uma falha controlada às 08:05 (Asaas fora do ar, código 1) perde o `planejar` do dia. Com o
    envio agendado, isso perderia os lembretes do dia, porque a regra só envia no dia exato.
    Antes da parte 3 entra uma nova tentativa limitada e espaçada, só para código 1. Rodada sem
    término nunca é repetida sozinha.
16. **Backend de build sem versão** (achado na execução, Task 8). O `pyproject.toml` pede
    `hatchling` sem versão, e o `uv.lock` não trava o backend de build: a imagem o baixa do PyPI
    ao construir, como o CI já faz. Proposta para depois: `build-constraint-dependencies` com
    hash.
17. **Escrita do `agendar` e do `planejar` com `read_only`** (achado na execução, Task 9). A prova
    do zero mediu o `migrar` e o `enviar` recusado: nada pediu escrita, nenhum `tmpfs`. O
    `agendar` e o `planejar` não rodam na prova, porque chamariam o Asaas. O código não grava
    arquivo, e com `PYTHONDONTWRITEBYTECODE` o Python não grava `.pyc`. Se algo pedir escrita em
    produção, o log JSON mostra `Read-only file system` com o caminho, e ele entra em
    `TMPFS_MEDIDOS` (`ci/producao.py`) com o motivo.

[asaas-auth]: https://docs.asaas.com/docs/autentica%C3%A7%C3%A3o-1
[asaas-prefixo]: https://docs.asaas.com/changelog/novidade-novo-prefixo-de-identifica%C3%A7%C3%A3o-das-chaves-api
[asaas-ip]: https://docs.asaas.com/docs/whitelist-de-ips
[asaas-criticas]: https://docs.asaas.com/docs/como-testar-a%C3%A7%C3%B5es-cr%C3%ADticas
[pg-select]: https://www.postgresql.org/docs/17/sql-select.html
[pg-insert]: https://www.postgresql.org/docs/17/sql-insert.html
[pg-createrole]: https://www.postgresql.org/docs/17/sql-createrole.html
[pg-authid]: https://www.postgresql.org/docs/17/catalog-pg-authid.html
[pg-priv]: https://www.postgresql.org/docs/17/ddl-priv.html
[pg-esquemas]: https://www.postgresql.org/docs/17/ddl-schemas.html
[pg-papeis]: https://www.postgresql.org/docs/17/predefined-roles.html
[pg-hba]: https://www.postgresql.org/docs/17/auth-pg-hba-conf.html
[pg-imagem]: https://hub.docker.com/_/postgres
[rfc5802]: https://www.rfc-editor.org/rfc/rfc5802
[docker-ctx]: https://docs.docker.com/build/concepts/context/
[docker-secrets]: https://docs.docker.com/build/building/secrets/
[compose-deps]: https://docs.docker.com/reference/compose-file/workload-spec/
[compose-redes]: https://docs.docker.com/reference/compose-file/networks/
[compose-interp]: https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/
[uv-docker]: https://docs.astral.sh/uv/guides/integration/docker/
[supercronic]: https://github.com/aptible/supercronic
[ep-compose]: https://easypanel.io/docs/services/compose
[ep-app]: https://easypanel.io/docs/services/app
[ep-cron]: https://easypanel.io/docs/guides/cron-job
[ep-2fa]: https://easypanel.io/docs/api-reference/two-factor-authentication/enable
[ep-2fa-log]: https://easypanel.io/changelog/2-38-1
[ep-manutencao]: https://easypanel.io/docs/maintenance
[ho-easypanel]: https://www.hostinger.com/support/8703798-how-to-use-the-easypanel-vps-template
[ho-firewall]: https://www.hostinger.com/support/8172641-how-to-use-a-managed-vps-firewall-at-hostinger/
[ho-seguranca]: https://www.hostinger.com/tutorials/vps-security/
[ho-ssh]: https://www.hostinger.com/support/4792364-how-to-use-ssh-keys-at-hostinger-vps/
[ub-updates]: https://ubuntu.com/server/docs/how-to/software/automatic-updates/
[man-ssh]: https://manpages.ubuntu.com/manpages/noble/man1/ssh.1.html
[man-sshd]: https://manpages.ubuntu.com/manpages/noble/man8/sshd.8.html
[man-sshd-config]: https://manpages.ubuntu.com/manpages/noble/man5/sshd_config.5.html
