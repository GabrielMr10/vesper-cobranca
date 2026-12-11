# P2 — mutmut: classificação e justificativas

Ambiente: container `python:3.13-slim` (Python 3.13.18, Linux x86_64) e mutmut 3.10.0.
Comando: `provas/mutmut/rodar.ps1` (Windows) ou `provas/mutmut/rodar.sh`.
Arquivos mutados: `regra.py`, `checagem.py`, `status.py`, `dinheiro.py`. Testes: só `tests/unit`
(o container não tem Postgres). A saída completa da rodada final está em `provas/saidas/mutmut.txt`.

## Rodadas

| rodada | total | mortos | sobreviventes | timeout | sem teste | suspeitos |
|---|---|---|---|---|---|---|
| 1ª (testes originais) | 266 | 224 | 42 | 0 | 0 | 0 |
| 2ª (com os testes novos) | 266 | 265 | 1 | 0 | 0 | 0 |
| 3ª (após a revisão final: limite do BIGINT em `para_centavos`) | 272 | 268 | 4 | 0 | 0 | 0 |
| **final** (mensagem do limite fixada em teste) | **272** | **271** | **1** | 0 | 0 | 0 |

"Sem teste" ficou em **0** em todas as rodadas: todo mutante foi exercitado por algum teste.

## Os 42 sobreviventes da 1ª rodada e o que os matou

O padrão foi um só: os testes unitários conferiam a decisão principal (planeja ou não, motivo),
mas não os campos e textos que o resto do sistema usa. Nenhum desses mutantes era equivalente,
porque cada campo tem consumidor:

- **`checagem.py`, 25 mutantes.** Em cada caminho que não planeja, os mutantes trocavam
  `asaas_id`, `detalhe`, `atual` ou `status_atual` da `Decisao` por `None`, ou removiam o
  argumento. Esses campos são usados pelo planejamento: `asaas_id` e `detalhe` vão para o
  relatório "Não planejadas"; `atual` e `status_atual` atualizam a cobrança no banco, já que a
  consulta é a fonte da verdade. Outros mutantes mudavam o texto do log `cobranca_nao_planejada`
  ou passavam `cobranca_id=None` ao `mapear_status`, o que tira o id do alerta. Morreram com
  `test_decisao_completa_e_log_de_cada_caminho_sem_plano`, que compara a `Decisao` **inteira** e a
  linha de log exata em 9 caminhos (não encontrada, falha na consulta, id divergente, apagada,
  paga, cancelada, bloqueada conhecida, bloqueada desconhecida, sem etapa), e com
  `test_status_desconhecido_na_checagem_loga_o_id_da_cobranca`.
- **`dinheiro.py`, 12 mutantes.** Trocavam ou removiam as mensagens de `ValorInvalido` e da
  recusa de `NaN`/`Infinity`. A mensagem vira o motivo do registro rejeitado no relatório.
  Morreram com `test_para_centavos_mensagem_exata` e
  `test_json_sem_float_mensagem_exata_da_constante`.
- **`status.py`, 4 mutantes.** Mudavam o texto dos logs `status_desconhecido` e
  `status_conhecido_nao_cobravel`, ou passavam a mostrar `<ausente>`/`None` no lugar do status
  recebido. Morreram com `test_mensagem_exata_do_alerta_de_desconhecido` e
  `test_mensagem_exata_do_aviso_de_conhecido_nao_cobravel`.

A prova de que cada teste novo "falha contra o mutante e passa contra o original" é a própria
rodada final: os 41 mutantes passaram de *survived* a *killed* sem mudança no código de produção,
e os testes passam na suíte normal.

## Os 3 sobreviventes da 3ª rodada

A revisão final acrescentou a `para_centavos` a recusa de valor fora do BIGINT, com a mensagem
"valor fora do limite". Os 3 sobreviventes trocavam essa mensagem (por `None`, `XX…XX` ou
maiúsculas). Morreram quando `test_para_centavos_recusa_valor_fora_do_limite` passou a conferir a
mensagem exata. Os mutantes da fronteira (`>` por `>=`, o limite ±1, `scaleb`, sem `abs`) já
morriam com `test_para_centavos_aceita_o_maior_valor_do_bigint` e com os casos `máximo + 0,01`
e `-1E+999999`.

## O sobrevivente restante: equivalente (justificado)

`vesper_cobranca.status.x_mapear_status__mutmut_8`

```diff
-    interno = MAPA_STATUS_ASAAS.get(status_asaas) if status_asaas is not None else None
+    interno = MAPA_STATUS_ASAAS.get(status_asaas) if (status_asaas is not None) or True else None
```

**Por que é equivalente.** O mutante sempre chama `MAPA_STATUS_ASAAS.get(status_asaas)`, inclusive
quando `status_asaas is None`. O mapa só tem chaves `str`, então `get(None)` devolve `None`, o mesmo
valor do ramo `else` original. Para toda entrada possível, `interno` é igual nos dois códigos, e
nenhum teste consegue distinguir os dois. O teste `test_desconhecido_ou_ausente_bloqueia_com_alerta`
com `None` passa nos dois, como deve.

**Por que o código não foi simplificado para eliminar o mutante:** `Mapping[str, ...].get` com
argumento `str | None` é um erro de tipo. A condição explícita documenta que "ausente" é um caso
tratado de propósito.

## Resultado

Zero sobreviventes sem justificativa, zero "sem teste", zero timeouts.

---

# Incremento 2 — módulos puros do envio

Ambiente: o mesmo container (Python 3.13.18, Linux x86_64, mutmut 3.10.0), com o mesmo comando.
Arquivos mutados: os 4 do Incremento 1 mais `envio/janela.py`, `envio/telefone.py`,
`envio/link.py`, `envio/modelos.py` e `envio/portoes.py`. `envio/orquestracao.py` e
`envio/enviador.py` ficam fora: não são lógica pura (banco, rede, threads), e quem os prova é a
P1 (os 7 mutantes manuais do envio) e os testes de integração.

Ajustes na configuração do mutmut (`pyproject.toml`):

- `also_copy = ["docs"]`: o teste "documento = código" dos modelos lê `docs/modelos-whatsapp.md`,
  e sem a cópia a rodada limpa falhava antes de mutar qualquer coisa;
- `--ignore=tests/unit/test_rodar_provas.py`: esse teste é da ferramenta da P1 (`provas/`, que
  não entra na imagem do mutmut) e não exercita nenhum módulo mutado.

## Rodadas

| rodada | total | mortos | sobreviventes | timeout | sem teste | suspeitos |
|---|---|---|---|---|---|---|
| 1ª (testes das Tasks 2–6) | 524 | 521 | 3 | 0 | 0 | 0 |
| 2ª (com `test_fuso_sem_deslocamento_e_recusado`) | 524 | 522 | 2 | 0 | 0 | 0 |
| 3ª (depois da revisão final: `portao_cliente` em `portoes.py`; container em UTC) | 533 | 531 | 2 | 0 | 0 | 0 |
| **final** (container em America/Sao_Paulo; testes trocam para Asia/Tokyo) | **533** | **531** | **2** | 0 | 0 | 0 |

Dos 533, 272 são dos módulos do Incremento 1 (mesmo resultado de antes: 271 mortos e o
equivalente `status_8`) e 261 são dos módulos do envio. Os 9 mutantes novos vêm de
`portao_cliente` (o único código novo nos módulos mutados) e morreram todos; o único teste
unitário que chama esse portão é `test_portoes.py::test_portao_cliente`. "Sem teste" ficou em **0**.

## O mutante que dependia do fuso da máquina

`vesper_cobranca.envio.janela.x_dentro_da_janela__mutmut_9`

```diff
-    local = agora.astimezone(FUSO_SP)
+    local = agora.astimezone(None)
```

O mutante usa o fuso da máquina no lugar de São Paulo. Os testes só o pegam numa máquina fora de
São Paulo, e por isso o resultado dependia de onde o mutmut rodava (achado da revisão
independente do PR #2):

- **Antes do conftest novo (`09229b5`), container em UTC:** morto. Por isso a 3ª rodada contou 531.
- **Mesmo código, container em `TZ=America/Sao_Paulo`:** **sobreviveu** (medido de novo com
  `mutmut run` só desse mutante).
- **Agora:** `tests/conftest.py` troca o fuso do processo para Asia/Tokyo, nem UTC nem São Paulo,
  onde existe `time.tzset`. O script do mutmut roda o container em `TZ=America/Sao_Paulo`, o pior
  caso, e imprime o status desse mutante no fim de `mutmut.txt`: `killed`.

A contagem não mudou (533, 531 e 2), mas agora ela não depende do fuso da máquina. No Windows não
existe `time.tzset`: a suíte local roda no fuso da máquina e não pega esse tipo de bug. O mutmut só
roda em Linux, e a CI também.

## O sobrevivente que um teste novo matou

`vesper_cobranca.envio.janela.x_dentro_da_janela__mutmut_1`

```diff
-    if agora.tzinfo is None or agora.utcoffset() is None:
+    if agora.tzinfo is None and agora.utcoffset() is None:
```

Com `and`, um instante com `tzinfo` cujo `utcoffset()` devolve `None` passaria pela guarda, e o
Python o converteria como se fosse hora local da máquina: a janela seria decidida no fuso do
servidor, e não no de São Paulo. Morreu com `test_fuso_sem_deslocamento_e_recusado`, que usa um
`tzinfo` sem deslocamento e exige o `ValueError` com a mensagem exata.

## Sobrevivente equivalente (justificado)

`vesper_cobranca.envio.janela.x_dentro_da_janela__mutmut_18`

```diff
-    hora = time(local.hour, local.minute, local.second, local.microsecond)
+    hora = time(local.hour, local.minute, local.second, )
```

**Por que é equivalente.** Os limites da janela (`INICIO = 08:00` e `FIM = 20:00`) caem em minutos
inteiros. Descartar os microssegundos só diminui a hora em menos de 1 segundo, e nunca a leva
para o outro lado de um limite: para `hora >= 08:00:00`, a hora truncada continua `>= 08:00:00`;
para `hora < 20:00:00`, a truncada continua menor. Para toda entrada possível, o resultado é
igual nos dois códigos. Os casos `07:59:59.999999` (fora) e `19:59:59.999999` (dentro) de
`test_dentro_da_janela` passam nos dois, como devem.

**Por que o código não foi simplificado.** Comparar a hora completa deixa explícito que não há
arredondamento. Com o código truncado (só hora e minuto), o mutante equivalente apenas mudaria de
lugar.

`vesper_cobranca.status.x_mapear_status__mutmut_8` continua equivalente, pelo motivo já dado acima.

## Resultado

Zero sobreviventes sem justificativa, zero "sem teste", zero timeouts.

---

# Incremento 2.1 — o portão do número autorizado

Ambiente e comando iguais aos do Incremento 2: container `python:3.13-slim` (Python 3.13.18,
Linux x86_64, mutmut 3.10.0) com `TZ=America/Sao_Paulo` (o script mostra `Fuso do container:
-0300`), e os testes trocam o fuso para Asia/Tokyo. Arquivos mutados: os mesmos nove. O único
código novo neles é `portao_numero_autorizado` em `envio/portoes.py`. A autorização
(`autorizacao.py`), a migração e a orquestração não são lógica pura: quem as prova é a P1 (os
mutantes `numero-a` a `numero-d` e o `envio-ca1` refeito) e os testes de integração.

| rodada | total | mortos | sobreviventes | timeout | sem teste | suspeitos |
|---|---|---|---|---|---|---|
| **única** (container em America/Sao_Paulo) | **543** | **541** | **2** | 0 | 0 | 0 |

Os 10 mutantes novos são de `portao_numero_autorizado`, e morreram todos (`mutmut.txt` lista os
10 como `killed`). O teste unitário desse portão é `test_portoes.py::test_portao_numero_autorizado`.
Ele compara o `Barrado` inteiro (motivo, detalhe e `falha=True`) para o número diferente e para o
número autorizado nulo, e exige `None` para o número igual.

Os 2 sobreviventes são os mesmos equivalentes já justificados acima:
`status.x_mapear_status__mutmut_8` e `janela.x_dentro_da_janela__mutmut_18`. O mutante do fuso da
máquina (`janela.x_dentro_da_janela__mutmut_9`) continua `killed`.

## Resultado

Zero sobreviventes sem justificativa, zero "sem teste", zero timeouts.

# Segurança, PR A — texto vindo de fora

Ambiente e comando iguais aos anteriores: container `python:3.13-slim` (Python 3.13.18, Linux
x86_64, mutmut 3.10.0) com `TZ=America/Sao_Paulo`, e os testes trocam o fuso para Asia/Tokyo.
Arquivos mutados: os nove de antes e `saneamento.py`. O código puro novo é o módulo
`saneamento.py` inteiro, a checagem das categorias barradas em `validar_parametro`,
`unidades_utf16` (em `envio/modelos.py`) e `portao_corpo` (em `envio/portoes.py`). A saída da
CLI, o handler do log e a orquestração não são lógica pura: quem as prova é a P1 (os mutantes
`texto-a` a `texto-e`) e os testes de integração.

| rodada | total | mortos | sobreviventes | timeout | sem teste | suspeitos |
|---|---|---|---|---|---|---|
| 1ª | 628 | 611 | 2 | 0 | 0 | 15 |
| 2ª (ids de teste só com ASCII simples) | 628 | 624 | 4 | 0 | 0 | 0 |
| 3ª (casos na fronteira do plano básico) | 628 | 626 | 2 | 0 | 0 | 0 |
| 4ª (depois da revisão final: `status.py` sem o `repr`) | 627 | 625 | 2 | 0 | 0 | 0 |
| **5ª** (Zl e Zp nas categorias barradas) | **627** | **625** | **2** | 0 | 0 | 0 |

## Os 15 suspeitos da 1ª rodada: ids de teste com aspas e barras

Os 15 eram mutantes de `barrado`, `escape` e `unidades_utf16`. Os testes deles eram
parametrizados com `ids=ascii`, o que gera ids como `test_escape['\\x1b'-'\\\\u001b']`. O mutmut
roda os testes de cada mutante pelo id, e marca como suspeito todo código de saída fora da sua
tabela e toda exceção no executor. Rodados à mão dentro do container, os mesmos ids passam
(código 0): o problema está em como o mutmut repassa esses nomes, não nos testes. Não isolei o
mecanismo exato dentro do mutmut.

Os ids passaram a ser ASCII simples (`U+001B`, `escape`, `vazio`, `emoji`...). Na 2ª rodada,
zero suspeitos. Suspeito não é morto: 2 dos 15 eram sobreviventes de verdade.

## Os 2 sobreviventes da 2ª rodada: a fronteira do plano básico

- `envio.modelos.x_unidades_utf16__mutmut_6`: `ord(caractere) > 0xFFFF` virou `>= 0xFFFF`.
- `envio.modelos.x_unidades_utf16__mutmut_7`: `0xFFFF` virou `65536`.

Nenhum caso caía em U+FFFF ou em U+10000. Entraram dois casos em
`test_modelos_whatsapp.py::test_unidades_utf16`: `"\uffff"` conta 1 (`ultimo_do_bmp`) e
`"\U00010000"` conta 2 (`primeiro_fora_do_bmp`). Com cada mutante aplicado à mão, o caso dele
falhou (1 falha, 7 passam). Sem o mutante, os 8 passam. Na 3ª rodada os dois morreram.

## A 4ª rodada: o `status.py` mudou na revisão final

A revisão final achou o log do status desconhecido escapado duas vezes: `repr` e depois o
formatador. O status passou a ir entre aspas, sem `repr`, e o total caiu de 628 para 627.

## A 5ª rodada: Zl e Zp nas categorias barradas

Por decisão do dono (2026-12-09), U+2028 e U+2029 passaram a ser barrados: as categorias Zl e Zp
entraram em `CATEGORIAS_BARRADAS`. O total não mudou, porque o mutmut só muta funções e o
conjunto é uma constante do módulo. Quem prova o conjunto é `test_categorias_barradas`, que
compara o conjunto exato, e `test_barrado`, com os dois caracteres. A 5ª rodada é sobre o código
final.

## Resultado

Zero sobreviventes sem justificativa, zero "sem teste", zero timeouts, zero suspeitos. São 84
mutantes a mais que no Incremento 2.1 (627, eram 543). Os 115 mutantes do código puro deste PR
morreram todos, e `mutmut.txt` lista cada um com o status:

| função | mutantes |
|---|---|
| `saneamento` | 53 |
| `validar_parametro` | 38 |
| `unidades_utf16` | 8 |
| `portao_corpo` | 16 |

Os 2 sobreviventes são os equivalentes já justificados acima: `status.x_mapear_status__mutmut_8`
e `janela.x_dentro_da_janela__mutmut_18`. O mutante do fuso da máquina
(`janela.x_dentro_da_janela__mutmut_9`) continua `killed`.

O `rodar.ps1` agora grava o `mutmut.txt` com quebra de linha LF. O `WriteAllLines` gravava
CRLF, e a guarda do repositório lê a árvore de trabalho e recusa o CR.

---

# Segurança, PR dos ids — formato dos ids do Asaas e caminho da URL

Ambiente e comando iguais aos anteriores: container `python:3.13-slim` (Python 3.13.18, Linux
x86_64, mutmut 3.10.0) com `TZ=America/Sao_Paulo`, e os testes trocam o fuso para Asia/Tokyo.
Arquivos mutados: os dez de antes e os quatro do Asaas: `asaas/ids.py` (novo), `asaas/erros.py`,
`asaas/modelos.py` e `asaas/api.py`. Os três últimos entram no mutmut pela primeira vez, então a
rodada cobre também o código antigo deles. O planejamento, a orquestração do envio e a CLI não
são lógica pura: quem os prova é a P1 (os mutantes `ids-a` a `ids-j`) e os testes de integração.

| rodada | total | mortos | sobreviventes | timeout | sem teste | suspeitos |
|---|---|---|---|---|---|---|
| 1ª (parou na coleta, nenhum mutante testado) | 1005 | 0 | 0 | 0 | 0 | 0 |
| 2ª (um teste fora da seleção) | 1005 | 956 | 49 | 0 | 0 | 0 |
| 3ª (com os testes novos) | 1005 | 999 | 6 | 0 | 0 | 0 |
| 4ª (a listagem passa a trazer a checagem) | 1005 | 999 | 6 | 0 | 0 | 0 |
| **5ª** (verificação do zero, sobre o código final) | **1005** | **999** | **6** | 0 | 0 | 0 |

## A 1ª rodada parou antes de testar: um teste confere a linha e o nome da função

Com `asaas/api.py` na lista, o mutmut parou em "failed to collect stats" e deixou os 1005
mutantes como "not checked". O teste que falhou foi
`test_local_do_erro.py::test_erro_nascido_numa_biblioteca_aponta_a_linha_do_projeto_que_a_chamou`.
Ele confere que `cli.local_do_erro` aponta a **linha** e o **nome** da função `ApiAsaas._get`.

Causa, medida dentro do container:

- o mutmut grava a função original e cada mutante no mesmo arquivo. O trecho que o teste procura
  (`resposta = self._http.get(caminho, params=parametros)`) aparece 15 vezes no arquivo
  instrumentado e 1 vez no original;
- o quadro do erro passa a se chamar `ApiAsaas.xǁApiAsaasǁ_get__mutmut_orig`, e não
  `ApiAsaas._get`.

O teste mede a identidade do código, que é o que a ferramenta reescreve: ele não tem como passar
no código instrumentado. É o único nessa situação. Rodada sem parar na primeira falha, a suíte
unitária contra o código instrumentado dá 1 falha e 916 aprovados.

Decisão: esse teste fica fora da seleção do mutmut (`--deselect` em
`pytest_add_cli_args_test_selection`, no `pyproject.toml`). O teste não mudou e continua na suíte
e no CI. O alvo dele, `cli.local_do_erro`, não está entre os arquivos mutados. O custo: um
mutante de `ApiAsaas._get` que só ele mataria apareceria como sobrevivente, à vista. Os 18
mutantes de `_get` morreram.

## Os 47 sobreviventes novos da 2ª rodada

Eram 29 em `api.py`, 17 em `modelos.py` e 1 em `erros.py`. Os 6 mutantes de `ids.py` morreram
já na 2ª rodada. Dos 47, 43 não eram equivalentes: todos em código antigo, que nunca tinha
passado pelo mutmut. Cada um foi aplicado à mão, o teste novo dele ficou vermelho, e sem o
mutante o teste passa.

| onde | mutantes | o que nenhum teste unitário conferia | teste novo |
|---|---|---|---|
| `ApiAsaas.__init__`, URL do sandbox | 2, 3, 4, 6 | a barra no fim é aceita; espaço, quebra de linha ou letra no fim são recusados; o texto da recusa | `test_url_do_sandbox_com_barra_no_fim_e_aceita`, `test_api_recusa_url_do_sandbox_com_sobra_no_fim` |
| `ApiAsaas.__init__`, tamanho da página | 8, 9, 11, 12, 13 | 1 e 100 são aceitos; o texto da recusa | `test_tamanho_de_pagina_nos_limites_do_asaas_e_aceito`, `test_tamanho_de_pagina_fora_do_limite_diz_o_limite` |
| `ApiAsaas.__init__`, tempo limite | 1, 18, 23, 36 | 10 segundos por padrão, e o valor escolhido chega ao transporte | `test_tempo_limite_de_cada_requisicao` |
| `ApiAsaas.__init__`, redirecionamento | 37 | uma resposta 302 não é seguida | `test_redirecionamento_nao_e_seguido` |
| `ApiAsaas.__init__`, headers | 27, 29, 30, 31, 32, 33, 34, 35 | o nome e o valor exatos de `access_token`, `User-Agent` e `Accept` | `test_headers_saem_com_o_nome_e_o_valor_exatos` |
| `ApiAsaas._listar`, envelope | 17, 18 | só `data` inválido, só `hasMore` inválido, e corpo que não é objeto | `test_envelope_fora_do_esperado_e_resposta_invalida` |
| `ApiAsaas._listar`, progresso da paginação | 37 | o servidor que alterna duas páginas (A, B, A) | `test_servidor_que_alterna_duas_paginas_nao_vira_laco_infinito` |
| `FalhaAsaas.__init__` | 1 | a mensagem da exceção é o motivo | `test_erros_asaas.py::test_a_mensagem_da_falha_e_o_motivo` |
| `_objeto` | 2, 3, 4, 5 | o texto do motivo | `test_registro_que_nao_e_objeto_diz_o_motivo` |
| `_texto_opcional` | 5, 8 | o texto do motivo, com o nome do campo | `test_motivo_do_cliente_rejeitado` |
| `_data` | 7, 9 | o texto do motivo | `test_motivo_da_cobranca_rejeitada` |
| `cobranca_de_json` | 42, 43, 44, 47, 50, 51, 61, 62, 63 | o texto dos motivos de `status` e de `deleted` | `test_motivo_da_cobranca_rejeitada` |

Três observações:

- **o redirecionamento.** O código já usava `follow_redirects=False`; faltava o teste. Medido com
  o httpx 0.29.0: com `True`, a segunda requisição vai para o host do `Location` e leva o header
  `access_token`.
- **o progresso da paginação** (`_listar`, mutante 37): `ids_brutos_vistos |= ids_da_pagina`
  virou `=`. Com o mutante, um servidor que alterna duas páginas com `hasMore=true` não é
  detectado, e a listagem não termina. A linha é do Incremento 1 (commit `e2292b5`); este PR
  só acrescentou o comentário acima dela. Uma versão anterior deste texto dizia que a linha era
  deste PR: estava errado, e a revisão final apontou.
- **a caixa do nome dos headers** (27, 29, 30, 32, 33). Pelo HTTP, o nome de um header não
  diferencia maiúsculas de minúsculas, então esses cinco seriam equivalentes para um servidor que
  segue a norma. Os bytes enviados mudam, e por isso o teste fixa os nomes como a documentação do
  Asaas escreve, em vez de eu justificar a equivalência.

O motivo de uma rejeição vai para o terminal (`registro_rejeitado | <motivo>`) e para o log: o
texto é comportamento, e agora tem teste.

## Os 4 sobreviventes novos: equivalentes (justificados)

### `vesper_cobranca.asaas.api.xǁApiAsaasǁ__init____mutmut_25` e `__mutmut_20`

```diff
-        follow_redirects=False,
-    )
+        )
```

```diff
-        follow_redirects=False,
+        follow_redirects=None,
```

**Por que são equivalentes.** No httpx 0.29.0, a versão fixada no `uv.lock`, o padrão de
`httpx.Client` já é `follow_redirects: bool = False`: sem o argumento (mutante 25), o cliente
fica no mesmo estado. Com `None` (mutante 20), o único uso do valor é o `if follow_redirects:`
de `Client._send_handling_redirects`, e `None` cai no mesmo ramo que `False`. Medido: com
`False`, com `None` e sem o argumento, a resposta 302 volta como está e só uma requisição sai.
`test_redirecionamento_nao_e_seguido` passa nos dois mutantes e mata o mutante 37 (`True`).

**Por que o código não foi simplificado.** O `False` explícito registra a decisão no lugar em
que ela vale. Se uma versão futura do httpx mudar o padrão, o mutante 25 deixa de ser
equivalente, e o teste novo falha na troca da versão.

### `vesper_cobranca.asaas.api.xǁApiAsaasǁobter_cobranca__mutmut_7`

```diff
-        corpo = self._get(caminho, {})
+        corpo = self._get(caminho, None)
```

**Por que é equivalente.** O valor vai para `self._http.get(caminho, params=...)`. Medido com
o httpx 0.29.0: `params={}` e `params=None` diferem quando o caminho traz uma query crua
(`payments/pay_1?x=1` sai como `/v3/payments/pay_1` com `{}` e com a query com `None`). O
caminho montado aqui é `payments/<segmento>`, e o segmento vem de `segmento_de_caminho`, que
codifica `?` como `%3F` e `#` como `%23`: nunca há query crua. Para `payments/pay_1`,
`payments/pay_Mq7Zx9Kd%3Fx%3D1` e `payments/pay_a%23b`, as duas formas geram o mesmo
`raw_path` e a mesma URL.
`test_obter_cobranca_com_id_conhecido_pede_o_caminho_exato`, que compara o caminho byte a byte,
passa nos dois.

**Por que o código não foi simplificado.** `_get` declara `parametros: dict[str, Any]`, e a
listagem sempre passa um dicionário. Aceitar `None` só para eliminar o mutante afrouxaria o tipo.

### `vesper_cobranca.asaas.api.x_segmento_de_caminho__mutmut_6`

```diff
-        segmento = quote(valor, safe="")
+        segmento = quote(valor, safe="XXXX")
```

**Por que é equivalente.** `safe` só acrescenta caracteres que o `quote` deixa sem codificar. O
`X` é uma letra ASCII, e o `quote` nunca codifica letras, dígitos nem `_`, `.`, `-` e `~`. O
conjunto de caracteres preservados é o mesmo nos dois códigos, e a saída é igual para toda
entrada. Os 22 casos de `test_segmento_de_caminho` passam nos dois.

`vesper_cobranca.status.x_mapear_status__mutmut_8` e
`vesper_cobranca.envio.janela.x_dentro_da_janela__mutmut_18` continuam equivalentes, pelos
motivos já dados acima.

## O que o mutmut não muta

Os dois padrões (`pay_[A-Za-z0-9_]{1,64}` e `cus_[A-Za-z0-9_]{1,64}`) são constantes do módulo
`asaas/ids.py`, e o mutmut só muta funções. `ids.py` tem 6 mutantes, 3 por função, todos mortos.
Quem prova os padrões é a P1: `ids-d` (`match` com `$`), `ids-e` (`\w`), `ids-f` (limite 65) e
`ids-g` (`IGNORECASE`).

## Resultado

Zero sobreviventes sem justificativa, zero "sem teste", zero timeouts, zero suspeitos. São 378
mutantes a mais que no PR A (1005, eram 627): 371 nos quatro módulos do Asaas e 7 em
`checagem.py`, o único arquivo já mutado que mudou neste PR. `mutmut.txt` lista cada um dos
mutantes do Asaas e da checagem com o status.

| módulo | mutantes | mortos | equivalentes |
|---|---|---|---|
| `asaas/ids.py` | 6 | 6 | 0 |
| `asaas/erros.py` | 8 | 8 | 0 |
| `asaas/modelos.py` | 171 | 171 | 0 |
| `asaas/api.py` | 186 | 182 | 4 |

Os 6 sobreviventes são equivalentes justificados: os 2 de antes e os 4 desta seção. O mutante do
fuso da máquina (`janela.x_dentro_da_janela__mutmut_9`) continua `killed`.

# PR do e-mail falso — os cinco módulos puros do e-mail

Ambiente e comando iguais aos anteriores: container `python:3.13-slim` (Python 3.13.18, Linux
x86_64, mutmut 3.10.0) com `TZ=America/Sao_Paulo`, e os testes trocam o fuso para Asia/Tokyo.
Arquivos mutados: os catorze de antes e os cinco novos, `envio/endereco.py`,
`envio/modelos_email.py`, `envio/mensagem_email.py`, `envio/enviador_email.py` e
`envio/portoes_email.py`. A orquestração do e-mail, a autorização e a CLI não são lógica pura:
quem as prova é a P1 (os mutantes `email-a` a `email-ao`) e os testes de integração.

| rodada | total | mortos | sobreviventes | timeout | sem teste | suspeitos |
|---|---|---|---|---|---|---|
| 1ª | 1302 | 1198 | 18 | 0 | 0 | 86 |
| 2ª (o id do teste corrigido e os testes da mensagem) | 1302 | 1283 | 19 | 0 | 0 | 0 |
| **3ª** (os casos de cada marca de link) | **1302** | **1292** | **10** | 0 | 0 | 0 |

## Os 86 suspeitos da 1ª rodada: um id de teste que não voltava

Eram todos os mutantes de `saneamento.barrado`, `saneamento.primeiro_barrado`,
`modelos.validar_parametro`, `modelos_email._parece_link` e `modelos_email.escolher_nome`: a
cadeia que `test_nome_legitimo_passa_igual` chama. "Suspicious" é como o mutmut chama um código
de saída que ele não espera. Aqui era o 4 do pytest, erro de uso: um id de teste não foi achado.

Causa, medida no container e no Windows: o `ids=` desse teste escapava o que não é ASCII
(`backslashreplace`), e o pytest escapa a barra de novo. O id ficava com duas barras
(`Bia \\U0001f642`). Um id assim é achado no primeiro `pytest.main` de um processo, e não no
segundo. O mutmut roda os testes de cada mutante num processo que já coletou a suíte. Os ids do
WhatsApp, escapados só pelo pytest, têm uma barra e voltam sempre.

Correção: o teste usa o id padrão do pytest, como os do WhatsApp. Os casos e a asserção não
mudaram. Medido depois: os 7 ids voltam com código 0 no segundo `pytest.main`. Na 2ª rodada, os
suspeitos foram a zero.

## Os sobreviventes que ganharam teste: 18

Cada um foi aplicado à mão: o teste novo fica vermelho com ele e verde sem ele.

Os 9 de `mensagem_email.py`, da 1ª rodada:

| mutante | o que nenhum teste conferia | teste novo |
|---|---|---|
| `MensagemRecusada.__init__` 1 | o texto da exceção (`<campo> fora da forma aceita`) | `test_a_mensagem_da_recusa_diz_o_campo` |
| `_message_id` 2 (`randbits(129)`) | o id tem 32 dígitos sempre, e não só quando o sorteio cabe em 32 | `test_message_id_tem_128_bits` |
| `montar_mensagem` 1 (`or` virou `and`) | um fuso cujo `utcoffset()` é `None`: com o mutante, o `astimezone` usaria o fuso da máquina | `test_fuso_sem_deslocamento_e_recusado` |
| `montar_mensagem` 4, 5, 6 e 7 | o texto do `ValueError` do instante sem fuso | `test_instante_sem_fuso_e_recusado` (a asserção do texto) |
| `montar_mensagem` 57 e 59 | o `Content-Type` nos bytes crus: `text/PLAIN` e `charset="UTF-8"` | `test_content_type_nos_bytes_crus` |

Sobre o 57 e o 59: pela norma, tipo e charset não diferenciam maiúsculas, e um leitor que segue a
norma lê os dois do mesmo jeito. Os bytes enviados mudam, e por isso o teste fixa a forma escrita,
como no caso dos nomes dos headers do Asaas. O 59 continua vivo no container, pelo motivo da
seção dos equivalentes.

Os 9 de `modelos_email._parece_link`, que só apareceram na 2ª rodada, depois dos suspeitos:

| mutante | o que nenhum teste conferia | caso novo em `PARECE_LINK` |
|---|---|---|
| `"www." ... and "@"`, `"XX@XX"` | o `@` sozinho, sem ponto | `arroba_sem_ponto` (`Ana@empresa`) |
| `"://" and "www."`, `"XX://XX"` | o `://` sozinho, sem ponto | `protocolo_sem_ponto` (`Ana https://123`) |
| `"XXwww.XX"`, `"WWW."` (depois do `casefold`) | o `www.` sem duas letras depois, em outra caixa | `www_sem_letras_depois` (`Ana Www.123`) |
| `i > 1` | o ponto no índice 1 | `ponto_no_indice_1` (`x.co`) |
| `texto[i - 2]` | o rótulo de uma letra depois de um espaço | `rotulo_de_uma_letra` (`Ana x.co`) |
| `i >= 0` | o ponto no índice 0, que não tem caractere antes: com o mutante, `texto[-1]` lia o último caractere | `.Net Consultoria` em `test_nome_legitimo_passa_igual` |

Os casos de antes com `://`, `www.` e `@` também tinham um ponto seguido de duas letras, e a
regra do ponto os pegava sozinha. Os casos novos isolam cada marca, como a spec as lista.

## Os sobreviventes equivalentes (justificados)

### `vesper_cobranca.envio.endereco.x_dominio_do_endereco__mutmut_2`

```diff
-    return endereco.rpartition("@")[2]
+    return endereco.partition("@")[2]
```

**Por que é equivalente.** `partition` e `rpartition` só diferem quando o texto tem mais de um
`@`. A função recebe um endereço já normalizado, e um endereço normalizado tem exatamente um `@`:
o padrão de `endereco_email` exige um `@` entre as duas partes, e nenhuma das classes das partes
contém `@`. O único uso é `_message_id(remetente)`, e `montar_mensagem` só chega lá depois de
conferir `endereco_email(remetente) == remetente`.

**Por que o código não foi mudado.** O `rpartition` é a forma que continuaria certa se a regra um
dia aceitasse `@` entre aspas na parte local. Trocar só para eliminar o mutante não muda nenhuma
saída.

### `vesper_cobranca.envio.mensagem_email.x_montar_mensagem__mutmut_53` e `__mutmut_54`

```diff
-    mensagem.set_content(corpo, subtype="plain", charset="utf-8", cte="quoted-printable")
+    mensagem.set_content(corpo, charset="utf-8", cte="quoted-printable")
```

```diff
-    mensagem.set_content(corpo, subtype="plain", charset="utf-8", cte="quoted-printable")
+    mensagem.set_content(corpo, subtype="plain", cte="quoted-printable")
```

**Por que são equivalentes.** No Python 3.13, a assinatura de
`email.contentmanager.set_text_content` é `(msg, string, subtype='plain', charset='utf-8',
cte=None, ...)`: sem o argumento, o valor é o mesmo. Medido no 3.13.13 do Windows: as mensagens
montadas sem o argumento têm os mesmos bytes que a montada com ele.

**Por que o código não foi simplificado.** Os valores explícitos registram a decisão (texto puro,
UTF-8) no lugar em que ela vale. Se uma versão futura mudar o padrão, os mutantes deixam de ser
equivalentes, e `test_content_type_nos_bytes_crus` falha na troca da versão.

### `vesper_cobranca.envio.mensagem_email.x_montar_mensagem__mutmut_59`, só no container

```diff
-    mensagem.set_content(corpo, subtype="plain", charset="utf-8", cte="quoted-printable")
+    mensagem.set_content(corpo, subtype="plain", charset="UTF-8", cte="quoted-printable")
```

**Por que é equivalente no container, e não no Windows.** O projeto fixa o Python 3.13
(`.python-version` e o CI), sem a versão de correção. Medido com o mesmo script nos dois:

- no 3.13.18 do container, `charset="UTF-8"` sai como `charset="utf-8"` nos bytes, e a mensagem
  é igual à de hoje;
- no 3.13.13 do Windows, sai `charset="UTF-8"`. Ali `test_content_type_nos_bytes_crus` mata o
  mutante, medido à mão.

O teste fica como está: ele confere a forma que as duas versões escrevem para o código de hoje.

### Os 6 de antes

`vesper_cobranca.status.x_mapear_status__mutmut_8`,
`vesper_cobranca.envio.janela.x_dentro_da_janela__mutmut_18` e os 4 de `asaas/api.py`
(`__init__` 20 e 25, `obter_cobranca` 7 e `segmento_de_caminho` 6) continuam equivalentes,
pelos motivos já dados acima. Nenhum dos arquivos deles mudou neste PR.

## O que o mutmut não muta

O padrão do endereço (`_ENDERECO`) é constante do módulo `envio/endereco.py`, e o mutmut só muta
funções. Quem prova o padrão é a P1: `email-a` (`match` com `$`), `email-b` (`\w`), `email-c`
(`IGNORECASE`), `email-d` (limite 65), `email-e` (limite 255), `email-f` (punycode) e `email-h`
(ponto solto). Os textos dos modelos (`MODELO_EMAIL_POR_ETAPA`, `RODAPE` e `ASSINATURA`) também
são constantes: quem os prova é `test_textos_exatos`, que compara cada texto inteiro, e
`test_documento_igual_ao_codigo`.

## Resultado

Zero sobreviventes sem justificativa, zero "sem teste", zero timeouts, zero suspeitos. São 297
mutantes a mais que no PR dos ids (1302, eram 1005), todos nos cinco módulos novos: nenhum
arquivo que já era mutado mudou neste PR. `mutmut.txt` lista cada um dos mutantes do e-mail com
o status.

| módulo | mutantes | mortos | equivalentes |
|---|---|---|---|
| `envio/endereco.py` | 26 | 25 | 1 |
| `envio/modelos_email.py` | 99 | 99 | 0 |
| `envio/mensagem_email.py` | 72 | 69 | 3 |
| `envio/enviador_email.py` | 15 | 15 | 0 |
| `envio/portoes_email.py` | 85 | 85 | 0 |

Os 10 sobreviventes são equivalentes justificados: os 6 de antes e os 4 desta seção. O mutante do
fuso da máquina (`janela.x_dentro_da_janela__mutmut_9`) continua `killed`.

# Produção, parte 1 (`feat/producao-parte-1`)

Módulos novos no `only_mutate`: `config.py`, `db/scram.py` e `agendador.py`. Também mudaram, e
são mutados desde antes, `saneamento.py` (`linha_json` e `FormatoDeLogJson`) e `asaas/api.py` (a
URL só das duas constantes).

## As rodadas que não testaram nada

Desde `2c97a20`, os testes montam as chaves falsas com `ci/gitleaks.py` (`tests/fakes/ambiente.py`),
e a pasta `ci` não ia para `mutants/`. A coleta falhava (`ModuleNotFoundError: No module named
'ci'`), os 1657 mutantes ficavam `not checked`, e o roteiro saía com 0. A pasta `ci` entrou no
`also_copy`, e `dentro_do_container.sh`, `rodar.ps1` e `rodar.sh` passaram a falhar com o código
do `mutmut run` (uma rodada com sobreviventes sai com 0, medido na `main`).

A rodada seguinte falhou fechada, já com a correção: a rodada limpa reprovou em
`test_local_do_erro.py::test_erro_levantado_no_proprio_projeto`, que confere a linha do `raise`
da chave vazia e o nome `ler_configuracao`. Com `config.py` mutado, o trecho aparece em cada
cópia do mutmut e o nome muda. O teste saiu só da rodada do mutmut, como o de `ApiAsaas._get`;
na suíte e no CI ele continua igual.

## Rodadas

| rodada | total | mortos | sobreviventes | timeout | sem teste | suspeitos |
|---|---|---|---|---|---|---|
| 1ª (testes da branch) | 1657 | 1614 | 38 | 5 | 0 | 0 |
| **final** (com os testes novos) | **1657** | **1636** | **21** | **0** | 0 | 0 |

## Os sobreviventes e os timeouts que ganharam teste: 22

| mutantes | o que mudavam | teste que mata |
|---|---|---|
| `config.ler_ambiente` 7 e 12, `_ler_url_banco` 9, `_conferir_prefixo` 20 e 24, `ler_configuracao` 7 e 20 | o texto de cada recusa (`XX...XX`) | `test_config.py::test_mensagem_exata_de_cada_recusa`, `test_mensagem_exata_da_chave_no_formato_antigo` |
| `config.ler_configuracao` 17 | a chave ausente vira `"XXXX"` e recebe a recusa de texto que não é chave | `test_mensagem_exata_de_cada_recusa[sem-chave]` |
| `config._conferir_prefixo` 9 | `>` vira `>=`: o prefixo sozinho do outro ambiente passava por chave dele | `test_so_o_prefixo_do_outro_ambiente_nao_e_chave_do_outro_ambiente` |
| `config.Segredo.__repr__` 1, 2 e 3 | o texto do `repr` | `test_repr_do_segredo_e_exato` |
| `db.scram.SegredosDoBanco.__post_init__` 4 | o texto da recusa da senha | `test_scram.py::test_mensagem_exata_da_senha_fora_do_formato` |
| `saneamento.FormatoDeLogJson.format` 21 | `split(" ", 1)` vira `split(None, 1)`: a mensagem vazia quebrava o formatador | `test_saneamento.py::test_log_json_com_mensagem_vazia_sai_mesmo_assim` |
| `agendador.rodar` 28, `_tratar` 3 e 27 | o `agora` da reserva e do término vira `None` (o `iniciada_em` é NOT NULL no banco) ou o término grava o instante de antes do `planejar` | `test_agendador.py::test_reserva_grava_o_instante_de_agora_e_o_termino_o_de_depois_do_planejar` |
| `agendador._segundos_ate` 5 e 9, `rodar` 13, 17 e 37 (timeouts) | o sono vira 0 ou negativo, o laço não para, ou o dia tratado é esquecido e o laço gira sem dormir | o mundo falso de `test_agendador.py` falha com sono menor que 1 s ou mais de 10.000 voltas (`LIMITE_DE_VOLTAS`) |

## Os sobreviventes equivalentes (justificados): 11 novos

### `vesper_cobranca.db.scram.x__b64__mutmut_4`, `x_verificador_scram__mutmut_11` e `__mutmut_14`

`decode("ascii")` vira `decode("ASCII")`, `pbkdf2_hmac("sha256", ...)` vira `"SHA256"`, e
`encode("utf-8")` vira `"UTF-8"`. O Python normaliza o nome do codec, e o `hashlib` aceita o
nome do digest sem diferença de caixa. Medido no Windows e no container: o resultado é o mesmo, e
`test_verificador_reproduz_o_exemplo_da_rfc_7677` passa com os três.

### `vesper_cobranca.saneamento.x_linha_json__mutmut_5`

Tira o `ensure_ascii=True` do `json.dumps`, e o padrão do `json.dumps` já é `True`. O argumento
explícito fica: ele registra a decisão (a linha JSON é só ASCII) no lugar em que ela vale.

### `vesper_cobranca.saneamento.xǁFormatoDeLogJsonǁformat__mutmut_24` e `__mutmut_27`

`mensagem.split(" ", 1)[0]` vira `split(" ")[0]` e `split(" ", 2)[0]`. O limite de divisões não
muda o primeiro pedaço.

### `vesper_cobranca.agendador.x_proxima_execucao__mutmut_11` e `x_rodar__mutmut_19`

`agora.astimezone(FUSO_SP)` vira `agora.astimezone(None)`, o fuso da máquina, numa **comparação**
com um instante de São Paulo. Entre dois instantes com fuso, o Python compara o instante em UTC,
e `astimezone` não muda o instante. O mutante do fuso da máquina que tem de morrer é o que usa o
fuso para tirar a data (`janela.x_dentro_da_janela__mutmut_9`, `killed`), e as datas do agendador
vêm de `hoje_em_sao_paulo`.

### `vesper_cobranca.agendador.x__segundos_ate__mutmut_3` e `__mutmut_4`

Um dos lados da subtração passa ao fuso da máquina. Com fusos diferentes nos dois lados, o Python
subtrai os instantes em UTC; só com o **mesmo** `tzinfo` ele subtrairia o relógio de parede, que
é o erro que o comentário da função evita. O fuso da máquina sai de `astimezone(None)` como
deslocamento fixo, então nem no caso de os dois lados terem o mesmo deslocamento a conta muda.

### `vesper_cobranca.agendador.x_rodar__mutmut_12`

`tratado: date | None = None` vira `""`. Nenhuma data é igual a `None` nem a `""`: o primeiro dia
é tratado nos dois casos.

### Os 10 de antes

Continuam equivalentes, pelos motivos já dados acima. São estes:
- `status.x_mapear_status__mutmut_8`;
- `janela.x_dentro_da_janela__mutmut_18`;
- `endereco.x_dominio_do_endereco__mutmut_2`;
- `mensagem_email.x_montar_mensagem__mutmut_53`, `54` e `59`;
- os 4 de `asaas/api.py`.

Em `asaas/api.py`, o `__init__` mudou nesta branch (a URL só das duas constantes), e os dois
mutantes do `follow_redirects` mudaram de número: o antigo 20 (`None`) é o 24, e o antigo 25 (sem
o argumento) é o 29. A mutação de cada um é a mesma, conferida no diff de `mutmut.txt`.

## O que o mutmut não muta

As constantes dos módulos novos: `HORARIO`, `MAXIMO_DE_SONO`, `URL_DO_ASAAS`, `PREFIXO_DA_CHAVE`,
`ITERACOES` e o padrão das senhas (`_SENHA`). Quem as prova são os testes que as usam pelo valor
(`test_horario_e_0805`, `test_nunca_dorme_mais_de_60_segundos`, os da URL e do prefixo em
`test_config.py`, `test_verificador_reproduz_o_exemplo_da_rfc_7677`) e a P1 (`prod-agenda-*`,
`prod-chave-*`, `prod-ambiente-*`). O `cli.py` e o `db/agendamento.py` ficam com a P1 e a
integração, como a orquestração do envio.

## Resultado

Zero sobreviventes sem justificativa, zero "sem teste", zero timeouts e zero suspeitos. São 355
mutantes a mais que na `main` (1657, eram 1302).

| módulo | mutantes | mortos | equivalentes |
|---|---|---|---|
| `config.py` | 109 | 109 | 0 |
| `db/scram.py` | 79 | 76 | 3 |
| `agendador.py` | 123 | 118 | 5 |
| `saneamento.py` (eram 53: entram `linha_json` com 9, `FormatoDeLogJson.format` com 30 e `_copia_com_espacos_juntos` com 7, e `FormatoDeLogSaneado.format`, que passou a usá-la, cai de 9 para 3) | 93 | 90 | 3 |
| `asaas/api.py` (4 novos) | 190 | 186 | 4 |

Os 21 sobreviventes são equivalentes justificados: os 10 de antes e os 11 desta seção.
