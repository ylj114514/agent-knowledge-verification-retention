param([int]$Port = 8501)
$ErrorActionPreference = 'Stop'
$taskRoot = $PSScriptRoot
$taskPython = Join-Path $taskRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $taskPython)) {
    throw '找不到 .venv。请先按照 README 创建 Python 3.11+ 环境并安装依赖。'
}
Set-Location -LiteralPath $taskRoot
& $taskPython -m streamlit run (Join-Path $taskRoot 'app.py') --server.address 127.0.0.1 --server.port $Port
exit $LASTEXITCODE
