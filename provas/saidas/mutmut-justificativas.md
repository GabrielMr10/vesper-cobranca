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
