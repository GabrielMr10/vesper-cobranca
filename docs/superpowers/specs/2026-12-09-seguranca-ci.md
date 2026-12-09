# Vesper Cobrança — Segurança, PR B: CI e cadeia de dependências

Branch `feat/seguranca-ci`, a partir da `main` depois do merge do PR #5 (`85b490b`). Um PR para
`main`, **sem merge**. É o terceiro e último PR de segurança, depois do texto externo (PR #4) e
dos ids do Asaas (PR #5).

**Estado: aprovado pelo dono em 2026-12-09**, com os dez pontos D1 a D10 como recomendados e
dois acréscimos (seção "Acréscimos do dono na aprovação").

## Objetivo

O CI e as dependências deixam de confiar em nome que pode mudar de conteúdo:

- cada action, imagem e binário do CI é fixado pelo conteúdo (SHA do commit, digest, SHA-256);
- o token do CI só lê;
- vulnerabilidade conhecida numa dependência e segredo no histórico reprovam o CI;
- uma guarda impede que qualquer uma dessas travas volte atrás sem alguém perceber.

## Regras que continuam valendo

- Tudo dos incrementos anteriores: relógio injetado, fuso de São Paulo, falha fechada, log e saída
  sem telefone, e-mail ou segredo, proibido afrouxar CHECK, FK ou teste para algo passar.
- Não abrir o `.env`. Nenhum comando que imprima variáveis de ambiente ou configuração resolvida
  (`env`, `printenv`, `set`, `docker compose config`, `docker inspect`).
- Todo `docker compose` com `--env-file` apontando para um arquivo vazio.
- Nenhuma chamada ao sandbox do Asaas. Envio continua FALSO. Nada de produção, Meta ou e-mail.
- **Nunca uma chave, nem falsa, neste repositório.** Nenhum texto com formato de chave do Asaas
  entra em arquivo versionado: a chave falsa dos testes é montada em tempo de execução.
- Caractere invisível só como escape. A guarda do repositório roda antes de cada commit.
- PR sem merge. O merge é do dono.

## Estado de hoje (medido em 2026-12-09, na `main`)

`.github/workflows/ci.yml`, um job (`testes`):

| O que | Como está |
|---|---|
| `actions/checkout` | `@v4` (tag móvel) |
| `astral-sh/setup-uv` | `@v6` (tag móvel), sem `version`: instala o uv mais recente a cada execução |
| `permissions` | ausente: vale o padrão do repositório |
| `persist-credentials` | ausente: o padrão é `true` |
| Postgres do CI | `postgres:17` (tag móvel) |
| Postgres local (`docker-compose.yml`) | `postgres:17` (tag móvel) |
| Imagem do mutmut (`provas/mutmut/Dockerfile`) | `python:3.13-slim` e `ghcr.io/astral-sh/uv:0.13.6`, sem digest |
| Auditoria de dependências | não existe |
| Varredura de segredos | não existe; há só o passo que recusa `ASAAS_API_KEY` definida no CI |
| Dependabot | não existe; os alertas do Dependabot estão desligados no repositório |
| Merge automático no repositório | desligado (`allow_auto_merge=false`) |

O repositório é privado. Hoje só existe a branch `main` no GitHub.

## O que foi combinado antes e não está neste prompt

O prompt original de segurança e os itens B1 a B10, aprovados pelo dono em 2026-12-08, trazem
pontos que o prompt de hoje não repete. **Mantenho todos**, por já estarem aprovados:

| | Combinado antes | Onde entra nesta spec |
|---|---|---|
| a | Prova local da auditoria: arquivo de teste **fora** do repositório, com uma versão sabidamente vulnerável, mostrando a falha | Provas locais |
| b | Prova local dos segredos: repositório temporário **fora** deste, com chave falsa, mostrando a detecção. Evidência com `--redact`, conferida antes do commit (B9) | Provas locais |
| c | Um teste falha se `yaml.load` aparecer no repositório (B8 reforçado) | CA9 |
| d | `pull_request_target` barrado também por busca de texto, até em comentário (B8) | CA9 |
| e | Se a varredura achar um segredo **real** no histórico, paro e aviso. Não reescrevo histórico sem aprovação. Falso positivo só é liberado pela impressão digital, com justificativa escrita (B2) | gitleaks |
| f | A regra do Asaas pega `$aact_` seguido do corpo, **com ou sem** `prod_` ou `hmlg_` (B3). Cobre os dois prefixos do prompt e o formato antigo | gitleaks |
| g | A auditoria cobre **todos os grupos** do `uv.lock`, e um teste confere que nenhuma exceção está sem justificativa (B4) | Auditoria |
| h | Fixar a versão **mais recente** de cada action, e não as de hoje, que rodam em Node 20 (B6) | Valores |
| i | A spec diz o que o Dependabot atualiza. O que ele não atualiza vira vão, com atualização à mão (B7) | Dependabot |

## Pontos para decisão do dono

São acréscimos ou escolhas que o prompt não fixa. A spec e o plano já estão escritos com a
recomendação. Se algum for recusado, tiro a regra, o teste e o mutante correspondentes.

**Decisão do dono (2026-12-09): ficam os dez, como recomendados.**

| | Ponto | Recomendação | Custo de não fazer |
|---|---|---|---|
| D1 | **Injeção em `run:`.** O prompt barra `${{ github.event.* }}`. Isso não cobre `github.head_ref` (o nome da branch, que quem abre o PR escolhe) nem `inputs.*` | Barrar **qualquer** `${{ }}` dentro de `run:`. Valor dinâmico passa por `env:`. O workflow de hoje não tem nenhuma expressão em `run:` | Uma interpolação de `github.head_ref` passaria pela guarda |
| D2 | **Guarda para os itens 3, 4 e 5.** O prompt pede guarda para quatro regras. `persist-credentials`, digest e versão do uv ficariam sem guarda | Uma regra e um mutante para cada um | Alguém tira o digest ou o `persist-credentials: false`, e nada fica vermelho |
| D3 | **Listas de permitidos.** Gatilhos: só `push`, `pull_request` e `schedule`. Actions: só `actions/checkout` e `astral-sh/setup-uv` | Fazer. Barra também `workflow_run` e `issue_comment`, e uma action de nome parecido (`action/checkout`) | A guarda só conheceria `pull_request_target`, e qualquer action nova entraria desde que fixada por SHA |
| D4 | **Execução semanal agendada do CI** (`schedule`) | Fazer, às segundas-feiras | Uma exceção vencida ou uma vulnerabilidade publicada depois do último push só aparece no push seguinte |
| D5 | **Guarda cruzada com a conferência.** Todo SHA, digest e SHA-256 fixado tem de constar em `provas/saidas/cadeia-de-suprimentos.txt` | Fazer. É o que pega um SHA de 40 caracteres trocado por outro (o commit impostor), que a regra do formato não vê | A conferência seria uma foto do dia do PR. **Consequência de fazer:** o PR do Dependabot que muda um SHA ou um digest fica vermelho até alguém rodar a conferência de novo |
| D6 | **uv 0.13.13, e não o 0.13.6 de hoje.** O 0.13.6 tem um aviso publicado: GHSA-vjvj-3m3f-fgmm, severidade baixa, de 2026-11-24, corrigido acima de 0.13.10. No CI, o uv fica com a versão e o SHA-256 do arquivo (`checksum`), e sem cache | Fazer. A imagem do uv no Dockerfile do mutmut sobe junto | O CI e a imagem do mutmut ficariam fixados numa versão com aviso conhecido. A sua máquina tem o uv 0.13.6: atualizar é decisão sua (`uv self update`), não mexo |
| D7 | **Dependabot com quatro ecossistemas.** Na documentação, `docker-compose` é um ecossistema separado de `docker`. E ignorar a troca de versão maior do Postgres e de versão menor do Python | `github-actions`, `uv`, `docker` e `docker-compose`, com as duas regras de `ignore` | Sem `docker-compose`, o digest do Postgres local nunca é atualizado. Sem o `ignore`, o Dependabot propõe Postgres 18 e Python 3.14 |
| D8 | **Exceções da auditoria.** Validade de no máximo 90 dias. Exceção que não corresponde a nenhuma vulnerabilidade atual também reprova | Fazer | Uma exceção com validade em 2099 equivale a não ter validade, e o arquivo acumula entradas mortas |
| D9 | **Binário do gitleaks em duas plataformas.** Linux x64 (CI) e Windows x64 (prova local), cada um com o SHA-256 versionado. A prova com o binário de verdade é um passo do CI e um comando local, não um teste do pytest | Fazer | Um teste do pytest que dependesse do binário teria de ser pulado onde ele não existe, e a P5 proíbe teste pulado |
| D10 | **mutmut fora das ferramentas de CI.** Elas ficam no pacote `ci/`, fora de `src/`, e o mutmut do projeto só muta `src/` | Não incluir neste PR. A lógica (exceções, SHA-256, auditoria, `yaml.load`) ganha mutantes de código na P1 | Incluir significa configurar o mutmut para um pacote fora de `src/`, o que não medi |

## Acréscimos do dono na aprovação (2026-12-09)

- **A1 — o `$` da regra do Asaas é opcional.** O vazamento real deste projeto veio do aviso do
  `docker compose`, que trata `$aact_...` como nome de variável e imprime a chave **sem** o `$`.
  - A regra pega as três formas (produção, sandbox e formato antigo), com e sem o `$`: seis.
  - O modelo do README e os prefixos sozinhos continuam sem casar, com e sem o `$`.
  - Nenhum arquivo versionado casa com a regra. Medido antes de executar, já sem o `$`: nenhum
    arquivo e nenhum commit do histórico casa.
  - A prova com o binário de verdade usa as seis chaves falsas.
  - A P1 ganha um mutante: a regra volta a exigir o `$`.
- **A2 — a evidência da conferência (D5) é autodeclarada.** A guarda vê a linha `OK`; ela não
  prova que foi a ferramenta que a escreveu. Vai aos VÃOS, com a regra de processo: **o diff de
  `provas/saidas/cadeia-de-suprimentos.txt` é revisado em todo PR, inclusive nos do
  Dependabot.** A regra fica no README, no comentário do `dependabot.yml` e no relatório do PR.

## Valores medidos em 2026-12-09

Lidos por API, só leitura. Na execução, a conferência versionada lê tudo de novo e grava a
evidência; se um valor tiver mudado, vale o da execução, com registro.

| O que | Valor |
|---|---|
| `actions/checkout` | `v7.0.1`, commit `3d3c42e5aac5ba805825da76410c181273ba90b1` (tag leve; o repositório não é fork) |
| `astral-sh/setup-uv` | `v10.4.2`, commit `36300bab3f61b84e19f32b6bd26b7897f3c7e951` (tag leve; o repositório não é fork) |
| uv | `0.13.13`; `uv-x86_64-unknown-linux-gnu.tar.gz` com SHA-256 `f5721ccf97321af0b405ca7d615a830a332848e3dfb293bcd93e95c829ab37a9` |
| Imagem do uv | `ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af` |
| Postgres | `postgres:17.12@sha256:97fb53376be3e4fb1a8a61421daa69dcc3bf2fa39bda3259f5245f9a455af1a9` (o mesmo digest da tag `17` de hoje) |
| Python do mutmut | `python:3.13.18-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7` (o mesmo digest da tag `3.13-slim` de hoje) |
| gitleaks | `8.30.1`; `gitleaks_8.30.1_linux_x64.tar.gz` com SHA-256 `551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb`; `gitleaks_8.30.1_windows_x64.zip` com SHA-256 `d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e` |
| pip-audit | `2.10.1` |

Os três digests de imagem são do índice de várias arquiteturas, e não de uma arquitetura só: a
mesma referência serve no CI e na máquina local. Foram lidos do registro por HTTP (cabeçalho
`Docker-Content-Digest`), sem `docker inspect`.

Três sondagens, sem alterar nada no repositório:
- o pip-audit 2.10.1 aceita a exportação do `uv.lock` com hashes. Auditou 34 pacotes e não achou
  vulnerabilidade conhecida;
- `flask==0.5` é apontado como vulnerável (`PYSEC-2019-179` e `PYSEC-2018-66`), com código 1. É
  o pacote da prova local;
- nenhum arquivo versionado e nenhum commit do histórico casa com a regra do Asaas desta spec
  (busca do git, listando só nomes de arquivo). As regras padrão do gitleaks ainda não rodaram:
  isso é da execução.

## Escopo

1. **Actions por SHA.** Todo `uses:` com o SHA de 40 caracteres e a tag num comentário na mesma
   linha. Cada SHA é conferido pela API do GitHub contra a tag do repositório oficial, seguindo
   a tag anotada até o commit. A conferência fica em `provas/saidas`.
2. **`permissions: contents: read`** no topo. Nenhum job com escrita.
3. **`actions/checkout` com `persist-credentials: false`.**
4. **Imagens por digest:** Postgres no CI e no `docker-compose.yml`; a imagem base e a imagem do
   uv no Dockerfile do mutmut.
5. **Versão do uv fixada no CI** (com o SHA-256, D6).
6. **pip-audit** num grupo travado no `uv.lock`. Arquivo de exceções com justificativa e data de
   validade em cada entrada. Exceção vencida reprova o CI.
7. **gitleaks** como binário de versão fixada, com SHA-256 conferido contra um valor
   versionado, `--redact`, histórico inteiro (`fetch-depth: 0`) e uma regra própria para chaves
   do Asaas. O teste da regra monta a chave falsa em tempo de execução.
8. **Dependabot** semanal e agrupado. Nunca merge automático.
9. **Guarda sobre os workflows**, lendo o YAML só com `yaml.safe_load`.

## Fora de escopo (vai aos VÃOS)

- **Configuração do repositório no GitHub:** proteção da `main`, alertas do Dependabot,
  permissão padrão do token. Não é código; não mexo. Os alertas estão desligados hoje.
- **O interpretador Python do CI.** O `setup-uv` só define `UV_PYTHON=3.13`, e o uv instala o
  3.13 mais recente. A versão de correção não é fixada.
- **A imagem do runner** (`ubuntu-latest`) é do GitHub e muda toda semana.
- **O que uma action faz por dentro.** Fixar o SHA fixa o código da action, não o que ela baixa
  em tempo de execução.
- **Avisos de segurança do uv e do gitleaks.** Eles são binários, não estão no `uv.lock`, e o
  pip-audit não os vê. O aviso do uv 0.13.6 foi achado por consulta à mão.
- **mutmut nas ferramentas de CI** (D10).
- Envio real, Meta, e-mail e produção.

## Desenho

### Onde fica cada coisa

| Caminho | O que é |
|---|---|
| `.github/workflows/ci.yml` | três jobs: `testes`, `auditoria`, `segredos` |
| `.github/dependabot.yml` | atualizações semanais e agrupadas |
| `docker-compose.yml`, `provas/mutmut/Dockerfile` | imagens por digest |
| `.gitleaks.toml` | regras padrão do gitleaks e a regra do Asaas |
| `ci/` (pacote novo, fora de `src/`) | as ferramentas do CI, em Python, com teste |
| `ci/workflows.py` | regras da guarda dos workflows |
| `ci/yaml_seguro.py` | acha carregamento inseguro de YAML num código Python |
| `ci/imagens.py` | lê as imagens do compose, do Dockerfile e do workflow |
| `ci/excecoes.py`, `ci/excecoes-da-auditoria.toml` | as exceções da auditoria e a validação delas |
| `ci/auditar.py` | exporta o `uv.lock`, roda o pip-audit e decide |
| `ci/gitleaks.py` | instala o binário com SHA-256, monta o comando da varredura e prova a regra do Asaas |
| `ci/conferir_cadeia.py` | confere SHAs, digests e SHA-256 nas fontes oficiais e escreve a evidência |
| `tests/ci/` | testes das ferramentas, com entradas montadas no teste |
| `tests/guarda/` | testes que leem os arquivos de verdade do repositório |
| `provas/saidas/cadeia-de-suprimentos.txt` | a conferência registrada |
| `provas/saidas/auditoria-local.txt`, `provas/saidas/gitleaks-local.txt` | as provas locais |

As ferramentas são Python, e não shell, por três motivos: têm teste (TDD), aceitam mutante na
P1, e rodam iguais no CI e no Windows. O `ci/` não entra no pacote instalado (`hatch` só empacota
`src/vesper_cobranca`).

Os testes de `ci/` ficam fora de `tests/unit`, que é a seleção do mutmut: a cópia que o mutmut
faz não tem o pacote `ci/` nem o git.

### O workflow depois da mudança

```yaml
name: CI

on:
  push:
    branches: ["**"]
  pull_request:
  schedule:
    - cron: "23 10 * * 1"

permissions:
  contents: read

jobs:
  testes:
    runs-on: ubuntu-latest
    timeout-minutes: 20
    services:
      postgres:
        image: postgres:17.12@sha256:97fb53376be3e4fb1a8a61421daa69dcc3bf2fa39bda3259f5245f9a455af1a9
        # env, ports e options como hoje
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2
        with:
          version: "0.13.13"
          checksum: "f5721ccf97321af0b405ca7d615a830a332848e3dfb293bcd93e95c829ab37a9"
          python-version: "3.13"
          enable-cache: false
      # os quatro passos de hoje, sem mudança

  auditoria:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      # checkout e setup-uv como acima
      - name: Auditoria das dependências do uv.lock
        run: uv run --frozen --group auditoria python -m ci.auditar

  segredos:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      # checkout como acima, com fetch-depth: 0; setup-uv como acima
      - name: Instalar o gitleaks (versão fixada, SHA-256 conferido)
        run: uv run --frozen python -m ci.gitleaks instalar "$RUNNER_TEMP/gitleaks"
      - name: Varrer o histórico inteiro
        run: uv run --frozen python -m ci.gitleaks varrer "$RUNNER_TEMP/gitleaks/gitleaks" .
      - name: Provar a regra do Asaas com uma chave falsa montada na hora
        run: uv run --frozen python -m ci.gitleaks provar-regra "$RUNNER_TEMP/gitleaks/gitleaks"
```

`$RUNNER_TEMP` é variável do shell, não expressão do GitHub: passa pela regra D1.

### Regras da guarda dos workflows

Cada regra é uma função `regra(nome_do_arquivo, texto) -> list[str]` em `ci/workflows.py`. Vale
para todo arquivo `.yml` e `.yaml` de `.github/workflows`. O YAML é lido só com
`yaml.safe_load`. Arquivo que não é YAML válido, tem mais de um documento ou não é um objeto no
topo é um problema em toda regra (falha fechada). A chave `on` é lida também como `True`, que é
como o YAML 1.1 a interpreta.

| Regra | O que exige | Origem |
|---|---|---|
| `uses_por_sha` | todo `uses:`, de passo ou de job, é `dono/repo[/caminho]@<40 hexadecimais minúsculos>`, numa linha própria, com o comentário `# v<versão>` na mesma linha. `docker://` e `./` são recusados | item 1 |
| `actions_permitidas` | o `dono/repo` de todo `uses:` está na lista: `actions/checkout`, `astral-sh/setup-uv` | D3 |
| `permissions` | o topo tem exatamente `permissions: {contents: read}`. Em job, `permissions` só pode ser objeto, e sem nenhum valor `write` | item 2 |
| `gatilhos` | todo gatilho está na lista: `push`, `pull_request`, `schedule`. E o texto `pull_request_target` não aparece no arquivo, nem em comentário | item 9, D3, B8 |
| `run_sem_expressao` | nenhum `run:` contém `${{` | item 9, D1 |
| `checkout_sem_credencial` | todo passo com `actions/checkout` tem `with.persist-credentials` igual ao booleano `false` | item 3, D2 |
| `uv_fixado` | todo passo com `astral-sh/setup-uv` tem `version` com três números (`0.13.13`), `checksum` com 64 hexadecimais e `enable-cache` igual a `false` | item 5, D2, D6 |
| `imagens_por_digest` | toda imagem de `services` e de `container` é `nome:tag@sha256:<64 hexadecimais>` | item 4, D2 |

**Cuidados com as regex**, os mesmos do PR dos ids: só `fullmatch`, nunca `$` sozinho; classes
ASCII explícitas (`[0-9a-f]`, `[A-Za-z0-9._-]`), nunca `\w` nem `\d`; sem `IGNORECASE`.

Fora dos workflows, em `tests/guarda`:

| Teste | O que exige |
|---|---|
| imagens do compose e do Dockerfile | toda imagem de `docker-compose.yml`, e todo `FROM` e `COPY --from=` do Dockerfile que não seja um estágio, é `nome:tag@sha256:<64 hexadecimais>`. Imagem vinda de variável (`FROM ${X}`) é recusada |
| a mesma imagem | o Postgres do CI e o do compose são a mesma referência; a versão do uv no CI é a da imagem do uv no Dockerfile |
| conferência (D5) | cada action, imagem e binário fixado tem a linha `... OK` em `provas/saidas/cadeia-de-suprimentos.txt` |
| YAML seguro | em todo `.py` versionado, do módulo `yaml` só se usa `safe_load` e `YAMLError`. A conferência é pela árvore sintática, e não por busca de texto, para um comentário ou um documento não a disparar |
| Dependabot | o `.github/dependabot.yml` tem os quatro ecossistemas, semanais e agrupados |
| regra do Asaas | ver "gitleaks" |

### Conferência da cadeia e evidência

`uv run python -m ci.conferir_cadeia` lê o que está fixado no repositório e confere cada item na
fonte oficial, só com leitura:

- **action:** a tag do comentário, no repositório escrito no `uses:`. Lê
  `git/ref/tags/<tag>`; se o objeto for uma tag anotada, segue `git/tags/<sha>` até chegar num
  commit. O commit tem de ser o SHA fixado. O repositório não pode ser fork. É isso que afasta
  o commit impostor: um SHA que só existe num fork não é o commit de nenhuma tag do repositório
  oficial;
- **imagem:** o digest existe no repositório oficial do registro (`library/postgres`,
  `library/python`, `astral-sh/uv`). O relatório diz também se a tag ainda aponta para ele;
  tag que andou é informação, não falha;
- **binário:** o SHA-256 do gitleaks contra o arquivo de checksums do release oficial; o do uv
  contra o digest do arquivo no release oficial.

A saída vai para `provas/saidas/cadeia-de-suprimentos.txt`, uma linha por item:

```
action actions/checkout v7.0.1 3d3c42e5aac5ba805825da76410c181273ba90b1 OK (tag leve; não é fork)
imagem postgres:17.12@sha256:97fb5337... OK (existe em docker.io/library/postgres; a tag aponta para ele)
binario gitleaks 8.30.1 linux_x64 551f6fc8... OK (checksums do release oficial)
```

O acesso à rede é um parâmetro da função: os testes usam respostas montadas, incluindo a tag
anotada e o SHA que não bate. A conferência não roda no CI: depende de rede e de tag de imagem,
que anda. Quem a amarra ao repositório é a guarda D5.

### Auditoria e exceções

- `pyproject.toml` ganha o grupo `auditoria = ["pip-audit>=2.10"]`. O `uv.lock` trava a versão
  e os hashes, e o Dependabot atualiza.
- `python -m ci.auditar`:
  1. exporta o `uv.lock` inteiro: `uv export --frozen --all-groups --no-emit-project`, com
     hashes;
  2. **tira os marcadores de plataforma** das linhas. Sem isso, no Linux do CI, o pip-audit
     pularia os pacotes que só o Windows instala (`colorama`);
  3. roda `pip-audit --require-hashes --disable-pip -f json` sobre esse arquivo;
  4. lê o relatório e decide.
- **Reprova** (código 1) quando há:
  - vulnerabilidade sem exceção;
  - exceção vencida;
  - exceção com validade além de 90 dias (D8);
  - exceção sem uso (D8);
  - pacote que o pip-audit pulou, relatório ilegível ou qualquer erro do pip-audit (falha
    fechada).
- **O arquivo de exceções**, `ci/excecoes-da-auditoria.toml`, nasce vazio. Cada entrada:

  ```toml
  [[excecao]]
  id = "PYSEC-0000-000"        # PYSEC, GHSA ou CVE
  pacote = "nome-do-pacote"
  justificativa = "Por que o risco é aceito e o que falta para tirar a exceção."
  validade = 2027-01-15        # data do TOML: o último dia em que a exceção vale
  ```

  São recusados: campo faltando ou a mais, `id` fora do formato, justificativa em branco ou com
  menos de 20 caracteres, `validade` que não seja uma data do TOML, e `id` repetido.
- **Vencida** é `hoje > validade`, com o dia de São Paulo, tirado de um relógio injetado
  (`vesper_cobranca.relogio`).
- A exceção casa com a vulnerabilidade pelo `id` ou por um dos apelidos dela, e pelo pacote.
- A saída lista pacote, versão, id e versão corrigida. Não há segredo nela.

### gitleaks e a regra do Asaas

- `ci/gitleaks.py` guarda a versão, o nome do arquivo e o SHA-256 de cada plataforma. `instalar`
  baixa do release oficial por HTTPS, **confere o SHA-256 antes de extrair** e extrai só o
  binário. Hash diferente: nada é extraído, código 1.
- **Varredura:** `gitleaks git --config .gitleaks.toml --redact --no-banner --log-opts=--all`.
  O modo `git` lê o histórico (`git log -p`), não a pasta de trabalho. O `--log-opts=--all`
  cobre todas as branches e tags que o `fetch-depth: 0` traz.
- **Localmente, a varredura roda sobre um clone numa pasta temporária**, nunca sobre a pasta do
  projeto: assim o `.env` não fica ao alcance da ferramenta.
- **`.gitleaks.toml`:** as regras padrão (`[extend] useDefault = true`) e a regra própria:

  ```toml
  [[rules]]
  id = "asaas-api-key"
  description = "Chave de API do Asaas (produção, sandbox ou formato antigo)"
  regex = '''\$?aact_[A-Za-z0-9_+/=-]{16,}'''
  keywords = ["aact_"]
  ```

  Ela pega `$aact_prod_...`, `$aact_hmlg_...` e o formato antigo sem os dois. Exige 16 ou mais
  caracteres de corpo, então o modelo `$aact_...` do README e do `.env.exemplo` não dispara.
  O `$` é opcional (A1): a chave impressa sem ele, como no aviso do `docker compose`, também é
  pega.
- **O teste da regra** (`tests/guarda/test_regra_do_asaas.py`) lê a regex do `.gitleaks.toml` e
  monta as chaves falsas em tempo de execução, por concatenação. Confere que:
  - as três formas casam, com e sem o `$` (seis casos), e o corpo de 15 caracteres não casa;
  - o modelo do README e os prefixos sozinhos não casam, com e sem o `$`;
  - **nenhum arquivo versionado casa com a regra**.

  A regex só usa o que o Go e o Python leem igual (classe de caracteres e contagem).
- **A prova com o binário de verdade** (`provar-regra`): cria um repositório git numa pasta
  temporária, grava as seis chaves falsas, faz o commit e roda o gitleaks com a configuração
  versionada. Exige código 1, a regra `asaas-api-key` no relatório para cada chave, e que
  nenhuma chave apareça na saída nem no relatório. Roda no CI a cada execução e localmente.
- **Achado no histórico (B2):**
  - segredo real: paro e aviso. Não reescrevo histórico sem aprovação;
  - falso positivo: entra no `.gitleaksignore` pela impressão digital, com uma linha de
    justificativa acima. Um teste recusa impressão digital sem justificativa.
- O README do gitleaks diz que o projeto está completo e só recebe correções de segurança. Vai
  aos VÃOS.

### Dependabot

`.github/dependabot.yml`, versão 2, quatro entradas, todas com `schedule.interval: weekly` e um
grupo que junta tudo (`patterns: ["*"]`):

| Ecossistema | Pasta | O que atualiza | `ignore` |
|---|---|---|---|
| `github-actions` | `/` | o SHA e o comentário da tag de cada `uses:` | — |
| `uv` | `/` | `pyproject.toml` e `uv.lock`, incluído o pip-audit | — |
| `docker` | `/provas/mutmut` | o Dockerfile do mutmut | `python`: versão maior e menor |
| `docker-compose` | `/` | o `docker-compose.yml` | `postgres`: versão maior |

**Nunca merge automático:**
- o merge automático está desligado no repositório (`allow_auto_merge=false`, lido pela API);
- nenhum workflow tem permissão de escrita, e a guarda garante isso: nenhum job consegue
  aprovar ou incorporar um PR;
- o README registra a regra: PR do Dependabot passa por revisão humana, como qualquer outro, e o diff
  de `provas/saidas/cadeia-de-suprimentos.txt` é revisado (A2).

**O que o Dependabot não atualiza** (pela documentação lida ou por não constar nela), e fica à
mão, com o passo a passo no README:
- a imagem do Postgres dentro do workflow (`services`);
- a versão e o `checksum` do uv no `setup-uv`;
- a versão e os SHA-256 do gitleaks.

As duas primeiras ficam presas pelas guardas "a mesma imagem": quando o Dependabot mudar o
compose ou o Dockerfile, o PR dele fica vermelho até o workflow acompanhar.

Não dá para testar localmente o que o Dependabot faz. A documentação lida não diz se ele
atualiza imagem fixada por digest, nem `COPY --from=`. Vai aos VÃOS, para observar depois do
merge.

## Critérios de aceite

- **CA1 (actions por SHA).**
  - Todo `uses:` do repositório passa em `uses_por_sha` e em `actions_permitidas`.
  - São recusados: tag (`@v7`), branch (`@main`), SHA de 7, 39 e 41 caracteres, SHA com
    maiúscula, falta do comentário, comentário sem versão, `docker://`, `./`, `uses:` de job
    por tag, e `uses:` escrito fora de linha própria.
  - A conferência de cada SHA contra a tag do repositório oficial está em
    `provas/saidas/cadeia-de-suprimentos.txt`.
- **CA2 (permissões).** O topo é exatamente `contents: read`. São recusados: `permissions`
  ausente, `write-all`, `read-all`, objeto vazio, uma permissão a mais, `contents: write`, e
  job com qualquer `write` ou com `permissions` em texto.
- **CA3 (checkout).** Todo checkout tem `persist-credentials: false`. São recusados: sem `with`,
  `true`, o texto `"false"` e a chave ausente.
- **CA4 (imagens).** Postgres do CI, Postgres do compose, imagem base e imagem do uv do
  Dockerfile: todas `nome:tag@sha256:<64>`. São recusados: só tag, só digest, digest curto,
  `FROM` com variável. `FROM <estágio>` e `COPY --from=<estágio>` são aceitos. O Postgres do CI
  e o do compose são a mesma referência.
- **CA5 (uv).** O `setup-uv` tem `version` exata, `checksum` e `enable-cache: false`. São
  recusados: sem `version`, `latest`, faixa (`>=0.13`), sem `checksum`, `checksum` curto, cache
  ligado ou ausente. A versão do CI é a da imagem do uv no Dockerfile.
- **CA6 (auditoria).**
  - O pip-audit está num grupo do `pyproject.toml`, travado no `uv.lock`.
  - A auditoria cobre todos os grupos e todas as plataformas (o `colorama` aparece no relatório
    do Linux).
  - Vulnerabilidade sem exceção reprova. Com exceção válida, aprova.
  - Exceção vencida reprova. No último dia da validade, ainda vale. O dia é o de São Paulo: às
    23h30 de São Paulo do último dia, vale, embora em UTC já seja o dia seguinte.
  - Exceção sem justificativa, com validade em texto, com validade além de 90 dias, repetida ou
    sem uso reprova.
  - Pacote pulado pelo pip-audit e relatório ilegível reprovam.
- **CA7 (segredos).**
  - Binário com SHA-256 diferente do versionado não é extraído.
  - Do arquivo baixado só sai o binário, mesmo que haja outro membro ou um caminho com `../`.
  - O comando da varredura tem `git`, `--redact` e `--log-opts=--all`.
  - A regra do Asaas pega as três formas, com e sem o `$`, e não pega os modelos. Nenhum arquivo versionado casa
    com ela.
  - A prova com o binário de verdade detecta as seis chaves falsas, com a saída redigida.
  - O job `segredos` usa `fetch-depth: 0`, e um teste da guarda confere isso.
- **CA8 (Dependabot).** Quatro ecossistemas, semanais, agrupados, com os dois `ignore`. Merge
  automático desligado no repositório, registrado.
- **CA9 (guarda).**
  - Cada regra da tabela reprova os casos ruins montados no teste e aprova os workflows do
    repositório.
  - Gatilhos: `pull_request_target` é recusado como chave, em lista, como texto único e num
    comentário. `workflow_run` é recusado.
  - `run:`: são recusados `${{ github.event.pull_request.title }}`, `${{ github.head_ref }}`,
    a expressão sem espaços e a expressão na segunda linha de um bloco. A expressão em `env:` é
    aceita.
  - Nenhum `.py` versionado usa `yaml.load` ou outro carregamento que não seja `safe_load`.
  - YAML inválido, com dois documentos ou com lista no topo é problema em toda regra.
- **CA10 (o que já existia).** A suíte, os 33 mutantes da P1 e o resultado do mutmut (1005
  mutantes, 999 mortos, 6 equivalentes) continuam iguais. O `docker compose` sobe com a imagem
  por digest, e a imagem do mutmut constrói.

## Provas exigidas

- **P1.** Mutação manual: vermelho por asserção do teste-alvo, com o sintoma declarado, e verde
  sem o bug. Vinte e dois mutantes novos; os quatro primeiros são os do prompt.

  | Mutante | Bug | Teste que fica vermelho |
  |---|---|---|
  | `ci-a-action-por-tag` | um `uses:` volta para `@v7` | workflows do repositório, `uses_por_sha` |
  | `ci-b-sem-permissions` | o `permissions` do topo sai | `permissions` |
  | `ci-c-pull-request-target` | o gatilho entra no `on:` | `gatilhos` |
  | `ci-d-github-event-no-run` | um `run:` interpola `github.event` | `run_sem_expressao` |
  | `ci-e-job-com-escrita` | um job ganha `contents: write` | `permissions` |
  | `ci-f-checkout-com-credencial` | sai o `persist-credentials: false` | `checkout_sem_credencial` |
  | `ci-g-uv-sem-versao` | sai o `version` do `setup-uv` | `uv_fixado` |
  | `ci-h-postgres-do-ci-sem-digest` | a imagem do `services` fica só com a tag | `imagens_por_digest` |
  | `ci-i-compose-sem-digest` | a imagem do compose fica só com a tag | imagens do compose |
  | `ci-j-dockerfile-sem-digest` | o `FROM` fica só com a tag | imagens do Dockerfile |
  | `ci-k-uv-do-dockerfile-sem-digest` | o `COPY --from=` fica só com a tag | imagens do Dockerfile |
  | `ci-l-sha-nao-conferido` | um SHA troca o último caractere (continua com 40) | conferência (D5); `uses_por_sha` continua verde |
  | `ci-m-action-fora-da-lista` | entra um passo com uma action de outro dono, fixada por SHA | `actions_permitidas`; `uses_por_sha` continua verde |
  | `ci-n-yaml-load` | `ci/workflows.py` troca `safe_load` por `yaml.load` | YAML seguro |
  | `ci-o-excecao-vencida-aceita` | a comparação da validade é invertida | exceção vencida reprova |
  | `ci-p-excecao-sem-justificativa` | sai a exigência da justificativa | exceção sem justificativa é recusada |
  | `ci-q-achado-ignorado` | a auditoria deixa de contar a vulnerabilidade sem exceção | vulnerabilidade sem exceção reprova |
  | `ci-r-gitleaks-sem-sha256` | `conferir_sha256` não compara | arquivo com outro SHA-256 é recusado |
  | `ci-s-varredura-sem-redact` | o comando perde o `--redact` | comando da varredura |
  | `ci-t-regra-do-asaas-so-producao` | a regex passa a exigir `prod_` | a regra pega a chave de sandbox; a de produção continua verde |
  | `ci-u-historico-raso` | sai o `fetch-depth: 0` do job `segredos` | o job que varre segredos baixa o histórico inteiro |
  | `ci-v-regra-do-asaas-exige-cifrao` | a regex volta a exigir o `$` | a regra pega a chave de sandbox sem o `$`; a com `$` continua verde |

  O texto exato de cada sintoma é fixado ao ver o vermelho e vai para `provas/rodar_provas.py`.
  Onde couber, a coluna "continua verde com o mutante" mostra que as outras regras não mudaram.
  A P1 inteira termina com código 0, com 55 mutantes.
- **P2.** mutmut no container, agora construído com as imagens por digest. Nenhum módulo de
  `src/` muda neste PR: o resultado tem de ser o do PR #5 (1005, 999, 6 equivalentes).
- **P3.** CI verde do zero, com os três jobs, nas execuções de push e de pull request.
- **P4.** Nenhuma chamada ao sandbox.
- **P5.** Nenhum teste pulado.
- **Provas locais** (itens a e b do combinado), com a saída em `provas/saidas`:
  - **auditoria:** o `uv.lock` de hoje aprova. Um arquivo fora do repositório com `flask==0.5`
    reprova, com código 1. O mesmo arquivo com uma exceção válida aprova, e com uma exceção
    vencida reprova;
  - **gitleaks:** o binário com o SHA-256 certo instala, e com o SHA-256 trocado é recusado. A
    varredura do histórico inteiro, num clone temporário. A prova da regra do Asaas num
    repositório temporário. Antes do commit, confiro que a evidência não contém nenhuma chave.

## Relatório final (descrição do PR), no formato de sempre

1. O que foi feito. 2. Tabela CA1–CA10. 3. P1. 4. P2. 5. CI (P3–P5), provas locais e a
conferência da cadeia. 6. VÃOS DECLARADOS, com pelo menos:
- **o Dependabot não é testável localmente.** O que ele faz com imagem por digest, com
  `COPY --from=` e com os `ignore` só se vê depois do merge;
- **o que o Dependabot não atualiza** e fica à mão: a imagem do Postgres no workflow, a versão
  e o `checksum` do uv, a versão e os SHA-256 do gitleaks;
- **a conferência não roda no CI.** A guarda D5 só garante que o que está fixado é o que foi
  conferido; conferir de novo é um comando, rodado por uma pessoa;
- **a evidência da conferência é autodeclarada (A2).** A guarda vê a linha `OK`, e não prova que
  a ferramenta a escreveu: quem editar o arquivo à mão passa pela guarda. Por isso o diff de
  `provas/saidas/cadeia-de-suprimentos.txt` é revisado em todo PR, inclusive nos do Dependabot;
- **configuração do repositório:** proteção da `main` e alertas do Dependabot ficam fora do
  código. Os alertas estão desligados;
- **o Python do CI e a imagem do runner** não são fixados;
- **fixar o SHA não audita a action.** O código de `checkout` e de `setup-uv` não foi lido;
- **o uv, o gitleaks e as actions não passam pelo pip-audit;**
- **o gitleaks está em modo de manutenção**, segundo o próprio README;
- **a auditoria depende de um serviço externo** (PyPI). Fora do ar, o CI fica vermelho;
- **uma vulnerabilidade nova deixa a `main` vermelha sem mudança de código.** É o
  comportamento pedido;
- **mutmut fora das ferramentas de CI** (D10);
- **a regra do Asaas** é uma suposição sobre o formato da chave: prefixo `aact_`, com ou sem o `$`, e 16 ou mais
  caracteres de base64. Não li a chave real para conferir;
- **o gitleaks só olha o que entra no git.** Um segredo num arquivo ignorado, como o `.env`, não
  é varrido, de propósito.

7. O que quebra se estiver errado.

Antes de pedir o merge, a lista de conferência do skill `engineering:deploy-checklist`, adaptada
a uma mudança de CI: o que conferir antes, o que observar na primeira semana (o primeiro PR do
Dependabot e a primeira execução agendada) e como desfazer (reverter o PR).

## Git

A spec e o plano vão num commit com push, e o trabalho para até a aprovação do dono. Depois vêm:
- a execução nativa, tarefa por tarefa, com TDD;
- uma revisão final por um revisor novo;
- a suíte completa em ambiente limpo, a P1, o mutmut e o CI verde;
- o push da branch e o PR para `main` com o relatório.

**Sem merge.**
