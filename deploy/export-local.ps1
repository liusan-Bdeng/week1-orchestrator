[CmdletBinding()]
param([string]$Destination)

$ErrorActionPreference = 'Stop'
$source = Split-Path -Parent $PSScriptRoot
if (!$Destination) {
    $id = [guid]::NewGuid().ToString('N').Substring(0, 8)
    $Destination = Join-Path (Join-Path $source 'data/batch') "ecommerce-graphrag-$id"
}
$target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)
if (Test-Path -LiteralPath $target) {
    throw "请选择还未创建的目录：$target"
}

$paths = @(
    'README.md', 'docker-compose.yml', '.gitattributes', '.gitignore', '.dockerignore', 'requirements.txt',
    'api', 'common', 'deploy', 'docs', 'eval', 'graph', 'orchestrator', 'tests', 'vision'
)
foreach ($path in $paths) {
    if (!(Test-Path -LiteralPath (Join-Path $source $path))) {
        throw "项目源码不完整，缺少 $path"
    }
}

$null = New-Item -ItemType Directory -Path $target
$excluded = @('.git', '.venv', '__pycache__', '.pytest_cache', 'logs', 'cache', 'originals', 'raw_images')
foreach ($path in $paths) {
    $origin = Join-Path $source $path
    if (!(Test-Path -LiteralPath $origin -PathType Container)) {
        Copy-Item -LiteralPath $origin -Destination $target
        continue
    }
    $arguments = @(
        $origin, (Join-Path $target $path), '/E', '/XJ', '/R:1', '/W:1', '/NFL', '/NDL', '/NJH', '/NJS', '/NP',
        '/XD'
    ) + $excluded + @(
        (Join-Path $source 'eval/images'), $target, '/XF', '.env', '.env.*', '*.pyc', '*.log', 'orders_week2.csv'
    )
    $log = & robocopy.exe @arguments
    if ($LASTEXITCODE -ge 8) {
        throw "复制 $path 失败，robocopy 退出码 ${LASTEXITCODE}。$log"
    }
}
# Restore the distribution-safe example after excluding local .env variants.
Copy-Item -LiteralPath (Join-Path $source 'deploy/.env.example') -Destination (Join-Path $target 'deploy/.env.example')
$global:LASTEXITCODE = 0
Write-Output ((Get-Item -LiteralPath $target).FullName)
