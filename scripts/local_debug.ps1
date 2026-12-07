[CmdletBinding()]
param([switch]$Install)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$env:PYTHONUTF8 = '1'
$python = Join-Path (Get-Location) '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    if (-not $Install) { throw '虚拟环境不存在。首次运行请加 -Install。' }
    py -3.11 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 虚拟环境创建失败。' }
}
if ($Install) {
    & $python -X utf8 -m pip install -r requirements.txt -i https://pypi.org/simple
    if ($LASTEXITCODE -ne 0) { throw '依赖安装失败，请保留 pip 错误，不要继续调试。' }
}
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw '依赖冲突。' }
& $python -m orchestrator.local_acceptance --out logs/v14_local
if ($LASTEXITCODE -ne 0) { throw '本地诊断有失败项，请查看 logs/v14_local。' }
Write-Output '本地诊断完成。正式评测仍需检查 all_report.json；本脚本不会连接 Neo4j 或调用付费 API。'
