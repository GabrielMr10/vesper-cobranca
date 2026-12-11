#!/bin/sh
# Roda dentro do container (ver Dockerfile). Imprime versões, contagem por status e cada mutante
# que não morreu, com o diff, para classificar em provas/saidas/mutmut-justificativas.md.
set -eu
cd /app
echo "== $(mutmut --version) | $(python --version) | $(uname -sm) =="
echo "== Fuso do container: $(date +%z) (os testes trocam para Asia/Tokyo, ver tests/conftest.py) =="
echo "== Arquivos mutados: regra.py, checagem.py, status.py, dinheiro.py, envio/{janela,telefone,link,modelos,portoes}.py, saneamento.py, asaas/{ids,erros,modelos,api}.py, envio/{endereco,modelos_email,mensagem_email,enviador_email,portoes_email}.py, config.py, db/scram.py, agendador.py | testes: tests/unit =="
echo "== Fora da rodada (ver pyproject.toml): test_local_do_erro.py::test_erro_nascido_numa_biblioteca_aponta_a_linha_do_projeto_que_a_chamou e ::test_erro_levantado_no_proprio_projeto, que conferem a linha e o nome de ApiAsaas._get e de ler_configuracao; a instrumentação do mutmut muda os dois =="
codigo=0
mutmut run > /tmp/mutmut-run.log 2>&1 || codigo=$?
echo "== mutmut run terminou com código ${codigo} (últimas linhas do log) =="
tr '\r' '\n' < /tmp/mutmut-run.log | grep -v '^\s*$' | tail -n 8
mutmut export-cicd-stats > /dev/null
echo "== Contagem por status =="
python - <<'PY'
import json
stats = json.load(open("mutants/mutmut-cicd-stats.json"))
for chave in ("total", "killed", "survived", "timeout", "no_tests", "suspicious", "skipped",
              "segfault", "caught_by_type_check", "check_was_interrupted_by_user"):
    if chave in stats:
        print(f"{chave}: {stats[chave]}")
PY
echo "== Mutantes que NÃO morreram =="
mutmut results > /tmp/nao-mortos.txt 2>&1 || true
if [ -s /tmp/nao-mortos.txt ]; then
    cat /tmp/nao-mortos.txt
    echo "== Diffs =="
    awk -F: '/:/ {gsub(/^[ \t]+/, "", $1); print $1}' /tmp/nao-mortos.txt | while read -r nome; do
        echo "---- ${nome}"
        mutmut show "${nome}" 2>&1 || true
    done
else
    echo "(nenhum)"
fi
echo "== Mutante do fuso da máquina (astimezone(FUSO_SP) -> astimezone(None)): tem de morrer =="
mutmut results --all true 2>&1 | grep "x_dentro_da_janela__mutmut_9:" || echo "(não encontrado)"
echo "== Mutantes do portão do número autorizado (Incremento 2.1): todos têm de morrer =="
mutmut results --all true 2>&1 | grep "x_portao_numero_autorizado__mutmut_" || echo "(não encontrado)"
echo "== Mutantes do código puro do PR A de segurança (saneamento, validar_parametro, unidades_utf16, portao_corpo), com o status =="
mutmut results --all true 2>&1 \
    | grep -E "vesper_cobranca\.saneamento\.|x_validar_parametro__mutmut_|x_unidades_utf16__mutmut_|x_portao_corpo__mutmut_" \
    || echo "(não encontrado)"
echo "== Mutantes do PR dos ids (asaas/ids.py, erros.py, modelos.py, api.py e checagem.py), com o status =="
mutmut results --all true 2>&1 | grep -E "vesper_cobranca\.(asaas|checagem)\." || echo "(não encontrado)"
echo "== Mutantes do PR do e-mail (envio/endereco, modelos_email, mensagem_email, enviador_email e portoes_email), com o status =="
mutmut results --all true 2>&1 \
    | grep -E "vesper_cobranca\.envio\.(endereco|modelos_email|mensagem_email|enviador_email|portoes_email)\." \
    || echo "(não encontrado)"
echo "== Mutantes da produção, parte 1 (config.py, db/scram.py e agendador.py), com o status =="
mutmut results --all true 2>&1 | grep -E "vesper_cobranca\.(config|db\.scram|agendador)\." || echo "(não encontrado)"
# Falha fechada: se o mutmut run falhou (a coleta dos testes, por exemplo), a contagem acima não
# vale, e o código de saída diz isso. Uma rodada com sobreviventes termina com 0 (medido).
if [ "${codigo}" -ne 0 ]; then
    echo "== FALHOU: mutmut run terminou com código ${codigo}; a contagem acima não vale =="
fi
exit "${codigo}"
