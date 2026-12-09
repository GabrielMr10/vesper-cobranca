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
