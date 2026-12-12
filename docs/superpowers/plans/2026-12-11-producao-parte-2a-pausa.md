# Produção, parte 2a: pausada

Pausada pelo dono em 2026-12-12, junto com o projeto inteiro. Branch `feat/producao-parte-2a`, a
partir do `main` em `c6ffde7`. Sem PR e sem merge.

Este arquivo guarda o que só existia no registro local da execução, que fica fora do git: onde
parou, o que ficou testado, as decisões tomadas durante a execução e os menores adiados.

- Plano: [2026-12-11-producao-parte-2a.md](2026-12-11-producao-parte-2a.md)
- Spec: [../specs/2026-12-11-producao-parte-2a.md](../specs/2026-12-11-producao-parte-2a.md)

## Onde parou

As Tasks 1 a 9 do plano estão completas. Da Task 10 (fechamento) foram feitos:

- a revisão final por um revisor novo;
- a passada de correção (`7e435c3`);
- o gitleaks até o `0ffa1ae`.

O resto da Task 10 parou quando o disco da máquina de desenvolvimento encheu e o Docker deixou de
subir.

## O que ficou testado

| Task | Commits | Testes do brief | Resultado |
|---|---|---|---|
| 1 | `f18a905..eae4c9f` | `test_migracao_0006`, `test_migracao_0005`, `test_migracao` | 31 passed |
| 2 | `eae4c9f..6493d11` | `test_diario`, `test_agendar` | 26 passed |
| 3 | `6493d11..43f79b9` | `test_processo`, `unit/test_agendador`, `test_agendar` | 41 passed |
| 4 | `43f79b9..565e258` | `test_cli`, `test_log_saneado` | 225 passed |
| 5 | `565e258..e1a90b4` | `tests/unit`, `test_agendar`, `test_diario`, `test_processo` | 1386 passed |
| 6 | `e1a90b4..638d263` | `test_limites`, `test_migrar`, `test_papeis`, `tests/guarda` | 429 passed |
| 7 | `638d263..564c3b8` | `tests/guarda` | 404 passed |
| 8 | `564c3b8..09e5419` | `tests/ci/test_compose_de_producao.py`, `tests/guarda` | 535 passed |
| 9 | `09e5419..e5d7f9c` | `tests/guarda` | 405 passed |

- **Suíte inteira** na árvore do `0ffa1ae`, antes da passada de correção: 3268 passed,
  1 deselected, em 192 s.
- **Passada de correção** (`7e435c3`), com o resultado depois dela: guarda e testes unitários,
  1754 passed. A suíte inteira não rodou de novo localmente; o CI do push desta branch a roda.
  - `os.environ` dentro de `assert` em `tests/integracao/test_processo.py`. Pela regra do dono,
    senha e URL nunca ficam na expressão do assert, e no CI o ambiente traz a URL com senha. O
    teste é a guarda nova
    `tests/guarda/test_ambiente_fora_dos_asserts.py::test_nenhum_assert_leva_o_ambiente_do_processo`:
    vermelho com 4 linhas, depois verde.
  - O "Pare e registre" do runbook ganhou `banco_indisponivel erro=QueryCanceled/LockNotAvailable`,
    a causa que os limites do banco criam. É documento, sem teste; a guarda ficou verde.
- **Prova do zero** da Task 7: ok, com 18 conferências, as 3 novas em ok. A da Task 8, sobre o
  `09e5419`, também deu ok:
  - o Postgres ficou saudável em 6 s com o volume vazio;
  - o controle mostra o DETAIL com o marcador 1, e o marcador 2 não aparece no log;
  - como sistema, `statement_timeout` 30s, `lock_timeout` 5s e
    `idle_in_transaction_session_timeout` 1min.

  Depois dela só mudaram documentos, testes e dois patches da P1. O código de produção é o mesmo.
- **gitleaks** 8.30.1 num clone novo do `0ffa1ae`: 213 commits, nenhum achado.
- **P1:** 17 mutantes novos, cada um com o seu patch; são 171 no total, eram 154 no `main`. A P1
  inteira não rodou com eles, e `provas/saidas` ainda não tem as saídas deles.

## O que ficou pela metade (Task 10)

1. **Suíte inteira local** depois da passada de correção. Por enquanto, quem a roda é o CI do push.
2. **mutmut** (`provas/mutmut/rodar.ps1`): não rodou. Falta tratar os sobreviventes do
   `agendador.py`, com um teste que os mate ou uma decisão registrada. O revisor sugeriu olhar o
   `em > perdida` do `_retomar`.
3. **P1 inteira duas vezes**, com o tempo medido, e depois o commit de `provas/saidas`
   (`test: saídas da P1 com os mutantes da parte 2a`).
4. **Prova do zero** sobre a árvore final.
5. **gitleaks** de novo sobre um clone novo do commit final.
6. **CI verde e PR** para o `main`. O corpo do PR leva os sete itens, a conta do tempo máximo, as
   decisões, os tempos da P1, o mutmut, a prova do zero e as listas abaixo. Sem merge.

## Decisões tomadas na execução

Estão na ordem em que foram tomadas, e cada uma diz o que custa se estiver errada.

1. **Task 2.** O Step 2 esperava `AttributeError` em `situacao`; o vermelho foi `ImportError` de
   `Situacao`, porque o tipo vem antes. O motivo é o mesmo, recurso ausente. Custo: nulo.
2. **Task 2.** Acrescentei quatro testes:
   - `test_situacao_sem_termino`;
   - `test_situacao_sem_linha_levanta`;
   - `test_retomar_recusa[codigo-3]`;
   - `test_retomar_recusa_instante_sem_fuso`: o `retomar` recusa um instante sem fuso com
     `ValueError`, falha fechada.

   O `_esperar_alguem_bloqueado` foi para `tests/integracao/travas.py`. Ficou mais estrito que o
   plano. Custo: nenhum.
3. **Task 3.** `rodar_com_limite` ganhou o parâmetro nomeado `ambiente` (Mapping), e o cli passa o
   `lido`, porque a guarda `test_ambiente_so_e_lido_no_cli` exige que só o cli leia o ambiente.
   - Teste novo: `test_o_filho_recebe_o_ambiente_dado`.
   - O teste da ligação confere que o ambiente passado é o mesmo objeto.

   Custo: nenhum; em produção, o `lido` é o `os.environ`.
4. **Task 3.** O teste do filho preso compara os pids das sessões de rodada antes e depois. A
   rodada sem mutante vem logo depois da com mutante, e o filho órfão segue no `pg_sleep` até 30 s.
   A testemunha derrubada virou asserção, porque a P1 exige falha de asserção. Os 4 mutantes foram
   provados um a um, todos OK. Custo: nenhum.
5. **Task 4.** O teste novo
   `test_cliente_rejeitado_sai_com_3_e_as_outras_cobrancas_sao_planejadas` não foi escrito. O
   `test_registro_sujo_nao_derruba_a_execucao_nem_vaza_contato` já confere o código 3, a cobrança
   boa na lista e o `registro_rejeitado` em "Não planejadas". Custo se errado: nenhum, o caso está
   coberto.
6. **Task 4.** Os três asserts do `test_log_saneado` que mudaram guardam o código numa variável
   antes, porque a explicação do pytest mostrava a URL com a senha do papel de teste. Há mais 38
   linhas antigas com `assert _rodar(url_banco, ...)` em `test_cli_autorizacao*`,
   `test_cli_envio` e outros; ficaram fora do escopo e foram para os menores.
   - Custo: a senha sorteada do papel de teste pode aparecer numa explicação de falha local.
   - Conferido: nenhuma saída da P1 guardada tem URL com senha.
7. **Task 5.** O `prod-agenda-retoma-sem-condicao` tinha o `test_retomar_recusa[tentativa-4]`
   entre os vermelhos. Com o mutante, o CHECK `tentativa BETWEEN 1 AND 4` recusa a tentativa 5 com
   `IntegrityError`, e não por asserção.
   - Troquei esse caso pelo `[codigo-3]` na declaração, sem mexer no teste.
   - A recusa da tentativa 5 segue provada pelo CHECK (`test_migracao_0006`).

   Se errado, o mutante deixa de cobrir o limite de 4 na camada do UPDATE, que o CHECK cobre de
   qualquer forma.
8. **Task 6.** O Step 2 esperava `ModuleNotFoundError`, mas os testes de `test_limites.py` medem
   o comportamento pelo `migrar` real e não importam o módulo. O vermelho saiu por asserção:
   - limites 0;
   - "nenhum erro" depois dos 20 s da rede;
   - `pg_db_role_setting` vazio.

   Se errado, nada: o vermelho prova a falta dos limites, que é o que importa. Também mudaram duas
   coisas:
   - o `test_migrar` confere `'limites_aplicados' in eventos` antes do `index`, o que dá falha de
     asserção e não `ValueError`;
   - o passo 9 do runbook passa a citar `limites_aplicados`.
9. **Task 8.** O plano dizia `SET log_error_verbosity = default`. Sem aspas, o `DEFAULT` volta ao
   padrão da sessão, que é o terse da linha de comando, e o controle não mostrou o DETAIL (medido
   na prova do zero). Usei `'default'` entre aspas, o valor do enum. Se errado, o controle não
   prova nada, mas a medida mostrou o contrário.
10. **Task 10.** O `prod-compose-postgres-sem-nnp` e o `prod-compose-sem-digest` não aplicavam
    depois do `command` e do `start_period` no compose. Foram regenerados com as mesmas linhas de
    bug (lado a lado, idênticas) e o mesmo sintoma medido. Se errado, a P1 os acusa como não
    aplicáveis.
11. **Task 10.** A revisão final rodou antes da P1 cronometrada, em paralelo ao mutmut, e não
    depois. Assim as duas rodadas da P1 e a prova do zero pegam a árvore já corrigida. Se errado,
    nada: a P1 e a prova do zero rodam do mesmo jeito sobre a árvore final.
12. **Fechamento.** O revisor deixou de julgar alguns pontos, e todos ficam como estão:
    - o VÃO 21 (grupo de processos);
    - o stop do Docker no meio do filho, que é anterior à 2a;
    - o `enviar` com código 1, fora de escopo;
    - o VÃO 25, decisão do dono;
    - o trust no socket e no loopback, registrado no VÃO 12;
    - o `02-rede.sh`, que só roda no init, porque a produção ainda não subiu;
    - o `pg_dump` (VÃO 22);
    - o alerta do 124 (VÃO 23);
    - a conta de 30 s por requisição (VÃO 24);
    - o wall-clock em `proxima_execucao`, que é anterior;
    - as duas classes `Situacao`, que só repetem o nome.

    Cada um é escopo declarado da spec ou decisão do dono. Se errado, algum vira PR próprio.

## Menores adiados

1. O `processo.py` devolve 124 mesmo se o filho sair sozinho na janela entre o `TimeoutExpired` e
   o kill, que é de milissegundos aos 79 min. E, se o `encerrar_sessoes` levantar com o banco fora
   do ar no estouro, o 124 não é gravado nem logado.
2. A spec diz `erro_inesperado` para a reserva presa por mais de 5 s (linhas 194-195). Na verdade
   é `banco_indisponivel erro=LockNotAvailable` (`OperationalError`), com código 1. E nenhum teste
   roda o `agendar` num banco com os limites.
3. O `limites.py` e a decisão 1 dizem que "o migrar sobe o limite na própria sessão", mas as
   migrações rodam na sessão do `env.py`. Uma migração longa no futuro precisa de `SET LOCAL` na
   própria migração ou no `env.py`.
4. O `test_agendar.py::test_nova_tentativa_presa_por_outro_agendar_espera` espera no `reservar`,
   porque o `ON CONFLICT` espera a transação, e não no `retomar`. A espera do `retomar` está provada
   em `test_diario.py`. O nome e o comentário deveriam dizer que é o caminho do reinício.
5. O `agendador.py` descarta sem log a tentativa pendente quando acorda depois da meia-noite, com o
   host suspenso. A regra do mesmo dia vale; falta o rastro
   (`sem_nova_tentativa motivo=fim_do_dia`).
6. O `db/agendamento.py` tem três linhas em branco antes de `encerrar_sessoes`.
7. As 38 linhas antigas com `assert _rodar(url_banco, ...)` mostram a senha do papel de teste numa
   falha. Vem da decisão 6, fora do diff.

## Para retomar

Retome na Task 10 do plano, a partir do Step 1, com o Docker de pé e espaço em disco. A revisão
final e a passada de correção não precisam ser refeitas.
