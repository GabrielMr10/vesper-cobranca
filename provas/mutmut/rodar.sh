#!/bin/sh
# P2 (Linux/macOS): constrói a imagem e roda o mutmut; saída em provas/saidas/mutmut.txt.
set -eu
cd "$(dirname "$0")/../.."
docker build -f provas/mutmut/Dockerfile -t vesper-mutmut .
mkdir -p provas/saidas
docker run --rm vesper-mutmut | tee provas/saidas/mutmut.txt
