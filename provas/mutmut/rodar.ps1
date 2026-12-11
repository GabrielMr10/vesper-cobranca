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
# O arquivo é gravado antes da conferência do código: a saída de uma rodada que falhou é o diagnóstico.
$codigo = $LASTEXITCODE
New-Item -ItemType Directory -Force (Join-Path $raiz "provas\saidas") | Out-Null
# Quebra de linha LF, não CRLF: a guarda do repositório (tests/guarda) recusa o CR em arquivo versionado.
$texto = ([string[]]$saida -join "`n") + "`n"
[System.IO.File]::WriteAllText((Join-Path $raiz "provas\saidas\mutmut.txt"), $texto, (New-Object System.Text.UTF8Encoding $false))
$saida
if ($codigo -ne 0) { throw "mutmut falhou ($codigo): veja provas/saidas/mutmut.txt" }
