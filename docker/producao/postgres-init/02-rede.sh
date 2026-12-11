#!/bin/sh
# O superusuário não entra pela rede (VÃO 12, parte 2a). Roda no primeiro init, depois do
# 01-papeis.sh, com o pg_hba.conf que a imagem já escreveu.
#
# Medido na prova do zero em 2026-12-11 (postgres:17.12), as linhas não comentadas do arquivo:
# as seis do initdb em trust (socket local e loopback 127.0.0.1/32 e ::1/128, para all e para
# replication) e, por último, a da imagem: `host all all all scram-sha-256`. O pg_hba vale pela
# primeira linha que casa, sem volta: o reject entra logo antes da regra da imagem e depois do
# loopback, então o healthcheck (pg_isready em 127.0.0.1) continua entrando, e o socket local
# continua aberto para o psql do operador dentro do contêiner.
#
# Como no 01-papeis.sh, sem `set -u` nem `exit`: cada passo só roda se o anterior deu certo, e o
# último dá o código do script. Se a regra da imagem não estiver lá exatamente uma vez, ou a
# linha nova não aparecer uma vez, o init para: o arquivo não é o medido.

regra='host all all all scram-sha-256'
recusa="host all $POSTGRES_USER all reject"
hba="$PGDATA/pg_hba.conf"

[ "$(grep -cxF "$regra" "$hba")" = 1 ] &&
    sed -i "/^$regra\$/i $recusa" "$hba" &&
    [ "$(grep -cxF "$recusa" "$hba")" = 1 ]
