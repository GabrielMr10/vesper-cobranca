# ADR-0005: Segredos de produção nas variáveis do painel, cada contêiner com os seus

**Status:** Aceito
**Data:** 2026-12-10
**Decisores:** Gabriel Meira (dono do produto), com implementação de Claude Code

## Contexto

A produção tem quatro segredos: a chave do Asaas e três senhas do banco (superusuário, dono e
sistema). No painel, eles viram seis valores: a senha do superusuário, dois verificadores SCRAM,
duas URLs com a senha dentro e a chave do Asaas. Eles precisam chegar aos contêineres sem passar pelo repositório, pela imagem ou
pela sessão do Claude Code, que lê arquivos e roda comandos na máquina de desenvolvimento.

As forças:
- **O que vai para o Git fica no histórico para sempre.** O CI varre o histórico com o gitleaks,
  mas a varredura acha, não desfaz.
- **`ARG` e `ENV` de build ficam na imagem** ([segredos no build][docker-secrets]).
- **O Easypanel grava um `.env` na pasta do build** quando "Create .env file" está ligado
  ([compose do Easypanel][ep-compose]).
- **Um contêiner invadido só deve levar o que ele mesmo usa.**

## Decisão

1. **Os segredos ficam nas variáveis do serviço no Easypanel.** Nunca no repositório, nunca na
   imagem, nunca na sessão do Claude Code.
2. **Quem gera é o dono, na máquina dele:** `vesper-cobranca segredos-do-banco` sorteia as três
   senhas (`secrets.randbits(256)`) e imprime as linhas para o painel. O comando recusa rodar
   fora do sandbox, para as senhas nunca irem a um log de produção. A chave do Asaas é colada
   pelo dono, vinda do painel do Asaas.
3. **Cada contêiner recebe só os seus** (acréscimo do dono, conferido pela guarda do compose em
   `tests/guarda/test_producao.py`):
   - `postgres`: a senha do superusuário e os dois verificadores;
   - `migracoes`: só a URL do papel dono;
   - `sistema`: só a URL do papel do sistema e a chave do Asaas.

   Cada variável do painel aparece em exatamente um serviço, inteira (`${NOME}`), e nenhuma em
   `command`.
4. **O Postgres recebe verificadores SCRAM, não senhas** (a P1 da spec). O init cria os papéis
   dono e sistema com o verificador, que é o mesmo valor que o Postgres guarda e não serve para
   entrar ([RFC 5802][rfc5802]).
5. **A imagem não carrega nada.** O ignore do Dockerfile começa com `*` e libera só o que a
   imagem usa; a guarda recusa `ARG` e `ENV` com nome de segredo; a conferência da imagem
   (`python -m ci.imagem conferir`) prova que `/app/.env` não existe.

## Opções consideradas

### Opção A: variáveis do painel, por serviço (escolhida)

| Dimensão | Avaliação |
|----------|-----------|
| Exposição | Só o servidor e o painel; cada contêiner com os seus |
| Operação | O dono cola seis linhas uma vez |
| Giro | À mão, pelo painel (parte 2) |

### Opção B: arquivo `.env` no servidor

Mesma exposição da A, mais um arquivo a proteger, e o risco de ele entrar no contexto do build.
A guarda recusa `env_file` no compose.

### Opção C: `secrets` do Compose ou um cofre externo

| Dimensão | Avaliação |
|----------|-----------|
| Exposição | Menor: o valor não fica no ambiente do processo |
| Operação | Arquivos de segredo no servidor ou um serviço a mais |
| Suporte | A documentação do Easypanel não fala de `secrets` |

Pode ser revista quando o giro dos segredos for desenhado (parte 2).

## Consequências

- **O ambiente do processo guarda os segredos.** Por isso nada no projeto imprime o ambiente: o
  runbook nunca usa `docker inspect`, `docker compose config` nem `env`, e confere o
  endurecimento de dentro dos contêineres.
- **O superusuário só serve na primeira inicialização.** Depois, nenhum serviço além do Postgres
  tem a senha dele. Que ele ainda entra pela rede interna com senha é o VÃO 12. **(2026-12-11,
  produção parte 2a)** VÃO 12 fechado: o `02-rede.sh` põe `host all vesper_super all reject` no
  `pg_hba` no primeiro init; pela rede, ele é recusado (a prova do zero confere).
- **Giro dos segredos** (como trocar cada senha e a chave do Asaas): VÃO 13, para a parte 2.

## Itens de ação

1. [x] `segredos-do-banco`, os verificadores SCRAM e o init dos papéis.
2. [x] Compose com a guarda dos segredos por serviço e a imagem sem segredo.
3. [ ] Giro dos segredos (parte 2).

[docker-secrets]: https://docs.docker.com/build/building/secrets/
[ep-compose]: https://easypanel.io/docs/services/compose
[rfc5802]: https://www.rfc-editor.org/rfc/rfc5802
