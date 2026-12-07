[CmdletBinding()]
param([switch]$IsolatedPorts)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $root '.env'

if (Test-Path -LiteralPath $envPath) {
    Write-Output '已找到项目的 .env。下次启动继续使用这份配置。'
    return
}

$docker = (Get-Command docker.exe).Source
$engine = & $docker info --format '{{.OSType}}'
if ($LASTEXITCODE -ne 0 -or $engine -ne 'linux') {
    throw '请启动 Docker Desktop 并切换到 Linux 容器。'
}

$project = 'graphrag-' + [guid]::NewGuid().ToString('N').Substring(0, 12)
$template = [IO.File]::ReadAllText((Join-Path $root 'deploy/.env.example'))
$template = $template.Replace('NEO4J_PASSWORD=', 'NEO4J_PASSWORD=' + [guid]::NewGuid().ToString('N'))
$override = [Environment]::NewLine + 'COMPOSE_PROJECT_NAME=' + $project + [Environment]::NewLine
if ($IsolatedPorts) {
    $template = $template.Replace('API_PORT=8000', 'API_PORT=0')
    $template = $template.Replace('NEO4J_HTTP_PORT=7474', 'NEO4J_HTTP_PORT=0')
    $template = $template.Replace('NEO4J_BOLT_PORT=7687', 'NEO4J_BOLT_PORT=0')
}

$stream = [IO.File]::Open($envPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
try {
    $bytes = [Text.Encoding]::UTF8.GetBytes($template.TrimEnd() + $override)
    $stream.Write($bytes, 0, $bytes.Length)
} finally {
    $stream.Dispose()
}
Write-Output "已生成本机配置，Compose 项目为 $project。"
