#!/bin/sh
# Cria os papéis do Vesper Cobrança no primeiro init do Postgres (pasta de dados vazia).
#
# A imagem oficial executa este arquivo (tem o bit de execução) ou o carrega com `source`: por
# isso não há `set -u` nem `exit`. O psql é o último comando, e o código dele é o do script.
#
# Os verificadores SCRAM vêm do ambiente do serviço no painel. Se faltar um, o init para aqui
# (a expansão com :? encerra o shell com erro, também no modo `source`).
: "${VESPER_DONO_VERIFICADOR:?falta VESPER_DONO_VERIFICADOR no ambiente do Postgres}"
: "${VESPER_SISTEMA_VERIFICADOR:?falta VESPER_SISTEMA_VERIFICADOR no ambiente do Postgres}"
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -v banco="$POSTGRES_DB" \
    -v dono=vesper_dono \
    -v sistema=vesper_sistema \
    -v verificador_dono="$VESPER_DONO_VERIFICADOR" \
    -v verificador_sistema="$VESPER_SISTEMA_VERIFICADOR" \
    -f /docker-entrypoint-initdb.d/papeis.psql
