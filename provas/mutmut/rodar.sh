#!/bin/sh
# P2 (Linux/macOS): constrói a imagem e roda o mutmut; saída em provas/saidas/mutmut.txt.
set -eu
# O container roda em America/Sao_Paulo, o pior caso: os testes trocam o fuso para Asia/Tokyo
# (tests/conftest.py); se não trocassem, um código que usa o fuso da máquina passaria.
cd "$(dirname "$0")/../.."
docker build -f provas/mutmut/Dockerfile -t vesper-mutmut .
mkdir -p provas/saidas
# Sem pipe para o tee: no sh o código de um pipe é o do último comando, e uma rodada que falhou
# sairia com 0. O arquivo é gravado antes da conferência: a saída de uma rodada que falhou é o
# diagnóstico.
codigo=0
docker run --rm -e TZ=America/Sao_Paulo vesper-mutmut > provas/saidas/mutmut.txt || codigo=$?
cat provas/saidas/mutmut.txt
if [ "${codigo}" -ne 0 ]; then
    echo "mutmut falhou (${codigo}): veja provas/saidas/mutmut.txt" >&2
    exit "${codigo}"
fi
