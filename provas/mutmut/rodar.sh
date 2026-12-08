#!/bin/sh
# P2 (Linux/macOS): constrói a imagem e roda o mutmut; saída em provas/saidas/mutmut.txt.
set -eu
# O container roda em America/Sao_Paulo, o pior caso: os testes trocam o fuso para Asia/Tokyo
# (tests/conftest.py); se não trocassem, um código que usa o fuso da máquina passaria.
cd "$(dirname "$0")/../.."
docker build -f provas/mutmut/Dockerfile -t vesper-mutmut .
mkdir -p provas/saidas
docker run --rm -e TZ=America/Sao_Paulo vesper-mutmut | tee provas/saidas/mutmut.txt
