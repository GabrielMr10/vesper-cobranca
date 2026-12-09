# P2 (Windows): constrói a imagem e roda o mutmut; saída em provas/saidas/mutmut.txt (UTF-8 sem BOM).
# Sem "Stop": no PowerShell 5.1 o progresso do docker (stderr) viraria erro fatal; vale o $LASTEXITCODE.
$ErrorActionPreference = "Continue"
# O container roda em America/Sao_Paulo, o pior caso: os testes trocam o fuso para Asia/Tokyo
# (tests/conftest.py); se não trocassem, um código que usa o fuso da máquina passaria.
$raiz = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $raiz
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
docker build -f provas/mutmut/Dockerfile -t vesper-mutmut .
if ($LASTEXITCODE -ne 0) { throw "docker build falhou ($LASTEXITCODE)" }
$saida = docker run --rm -e TZ=America/Sao_Paulo vesper-mutmut
if ($LASTEXITCODE -ne 0) { throw "docker run falhou ($LASTEXITCODE)" }
New-Item -ItemType Directory -Force (Join-Path $raiz "provas\saidas") | Out-Null
[System.IO.File]::WriteAllLines((Join-Path $raiz "provas\saidas\mutmut.txt"), [string[]]$saida, (New-Object System.Text.UTF8Encoding $false))
$saida
