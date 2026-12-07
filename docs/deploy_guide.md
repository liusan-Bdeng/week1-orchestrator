> **版本提示：** 本文件保留早期 E 对接说明。1.3 实际操作、A 路径与本机配置以 [LOCAL_DEBUG.md](LOCAL_DEBUG.md) 为准。

# E-2 本地部署与试装

新目录的第二周安装请直接按 [README](../README.md) 执行。下文的 33 节点、28 关系和截图对应第一周。新环境会自动导入第二周的 38 节点、33 关系。

本指南使用电脑上已有的项目文件。打开 Docker Desktop，等引擎运行后，在**同一个 Windows PowerShell 窗口**按顺序执行。建议至少 8 GB 内存，Docker Desktop 使用 WSL 2 Linux 引擎。

## 1. 进入本地项目目录

```powershell
Set-Location -LiteralPath 'C:\Users\19195\ecommerce-graphrag'
docker info --format '{{.OSType}}'
```

其他电脑可把第一行的路径改为本地项目目录。第二行应显示 `linux`。

## 2. 检查 Compose 启动入口

```powershell
if (-not (Test-Path -LiteralPath 'deploy/docker-compose.yml')) { throw '当前目录缺少 deploy/docker-compose.yml，请进入正确的项目目录。' }
if (-not (Test-Path -LiteralPath 'docker-compose.yml')) {
    Set-Content -LiteralPath 'docker-compose.yml' -Encoding ASCII -Value 'include:', '  - deploy/docker-compose.yml'
}
```

如果本地副本缺少根目录的 Compose 入口，这一步会补上。

## 3. 检查本机 `.env`

旧数据库继续使用原来的 `.env`。下面先清除当前 PowerShell 窗口里的 Compose 变量覆盖，再检查配置。如果这是首次启动且默认数据卷也不存在，才从模板生成密码。

```powershell
'NEO4J_PASSWORD','API_PORT','NEO4J_HTTP_PORT','NEO4J_BOLT_PORT','COMPOSE_PROJECT_NAME','COMPOSE_FILE','COMPOSE_PROFILES' | ForEach-Object {
    Remove-Item -LiteralPath "Env:$_" -ErrorAction SilentlyContinue
}
if (-not (Test-Path -LiteralPath '.env')) {
    $project = (Get-Item -LiteralPath '.').Name.ToLowerInvariant() -replace '[^a-z0-9_-]', '' -replace '^[^a-z0-9]+', ''
    $volumes = @(docker volume ls --format '{{.Name}}')
    if ($LASTEXITCODE -ne 0) { throw 'Docker 引擎不可用，请确认 Docker Desktop 已启动。' }
    if ($volumes -contains "${project}_neo4j_data") { throw '当前项目已有 Neo4j 卷，请先恢复这个卷原来的 .env。' }
    $password = [guid]::NewGuid().ToString('N')
    $template = (Get-Content -LiteralPath 'deploy/.env.example' | Where-Object {
        $_ -match '^(NEO4J_PASSWORD|NEO4J_HTTP_PORT|NEO4J_BOLT_PORT|API_PORT)='
    }) -join [Environment]::NewLine
    [IO.File]::WriteAllText((Join-Path $PWD '.env'), $template.Replace('NEO4J_PASSWORD=', "NEO4J_PASSWORD=$password"))
}
docker compose --env-file .env config -q
if ($LASTEXITCODE -ne 0) { throw 'Compose 配置检查失败，请查看错误提示。' }
```

使用过自定义 Compose 项目名的旧库也需要找回原来的 `.env`，包括它的 `COMPOSE_PROJECT_NAME`。

## 4. 启动服务

第一周的现有项目在根目录先执行一次构建和启动，沿用当前数据卷。第二周独立目录按 README 先构建镜像，再启动服务和自动导入。

```powershell
docker compose --env-file .env up -d --build --wait --wait-timeout 90
```

已完成本版构建的电脑，日常启动可复用镜像，等待健康检查最多 45 秒。

```powershell
docker compose --env-file .env up -d --no-build --wait --wait-timeout 45
```

首次构建需要下载基础镜像和依赖。普通运行和第二周自测可直接使用已构建的本地镜像。

看到 `api` 和 `neo4j` 都是 `Healthy` 后继续。如果 Neo4j 显示 `unhealthy`，直接查看下方故障处理。

## 5. 打开 Swagger 并检查结果

```powershell
docker compose --env-file .env ps
$address = docker compose --env-file .env port api 8000
if ($LASTEXITCODE -ne 0 -or -not $address) { throw 'API 尚未启动，请先完成第 4 步。' }
$apiUrl = "http://$address"
curl.exe -fsS --max-time 5 "$apiUrl/health"
if ($LASTEXITCODE -ne 0) { throw '健康接口请求失败。' }
Start-Process "$apiUrl/docs"
```

`/health` 应显示 `"status":"ok"` 和 `"neo4j":"connected"`。Swagger 默认地址为 `http://127.0.0.1:8000/docs`。展开 `GET /health` 和 `GET /version` 可在各自的 **Responses** 区看到实时结果。

第二周独立环境可在 Swagger 实跑带图的离线演示。诊断任务、正式配图与订单的放置位置，以及正式评测命令见[售后接口与评测](api_chat.md)。

第一周空库需要演示数据时，启动成功后执行以下命令。成功后会打印 `项目节点 33，项目关系 28`。

```powershell
docker compose --env-file .env exec api python /app/deploy/init_data.py
```

日常停机使用 `docker compose --env-file .env stop`。下次重复第 1、3、4、5 步即可继续使用原数据卷。

## Neo4j 一直 Waiting 或显示 unhealthy

先查看容器状态和最近的探测结果。

```powershell
docker compose --env-file .env ps -a
$dbContainer = docker compose --env-file .env ps -aq neo4j
if ($dbContainer) {
    docker inspect --format '{{range .State.Health.Log}}{{.ExitCode}} {{.Output}}{{end}}' $dbContainer
    docker compose --env-file .env logs --tail 30 neo4j
}
```

| 看到的提示 | 处理办法 |
| --- | --- |
| `Started.` 后持续出现 `authentication failure` | Neo4j 已启动，健康探测登录失败。恢复当前数据卷对应的 `.env`，在同一个窗口重复第 3、4 步。数据卷已有密码时，重新生成 `.env` 会造成不匹配。 |
| `port is already allocated` | 用 `docker ps --format '{{.Names}} {{.Ports}}'` 找占用者。可关闭自己先前启动的容器，或在 `.env` 修改冲突的宿主端口，然后重做第 4、5 步。 |
| `exit 137` 或 `OOMKilled` | 检查 Docker Desktop 和 WSL 2 的可用内存，恢复 Docker 引擎后重做第 4 步。 |
| `chown … Read-only file system` | 检查本地 `deploy/docker-compose.yml` 是否把种子目录只读挂到 `/seed`，并把 `/data` 留给可写卷。 |
| 拉取 Python 时出现 `failed to fetch oauth token` | 检查 Docker Desktop 网络，或依次执行 `docker pull public.ecr.aws/docker/library/python:3.11.9-slim`、`docker tag public.ecr.aws/docker/library/python:3.11.9-slim python:3.11.9-slim`，然后重做第 4 步。 |

2026-11-29 本机出现认证失败时，Neo4j 日志约 8 秒便显示 `Started.`。使用原卷对应的 `.env` 重新启动后，复用镜像实测 24.2 秒达到双容器 `healthy`，Swagger 返回 HTTP 200，原图谱仍为 33 个节点、28 条关系。

## 数据卷、备份与清库

Neo4j 数据存放在 Docker Desktop 管理的 `<COMPOSE_PROJECT_NAME>_neo4j_data` 卷，容器内路径为 `/data`。备份时，在项目目录执行下列命令。归档会出现在当前目录，文件名包含时间。备份完成后会重新启动服务。

```powershell
$dbContainer = docker compose --env-file .env ps -aq neo4j
if ($LASTEXITCODE -ne 0 -or -not $dbContainer) { throw '请先完成第 4 步以创建容器。' }
$backupName = 'neo4j_data_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '.tar.gz'
docker compose --env-file .env stop api neo4j
if ($LASTEXITCODE -ne 0) { throw '停库失败，未开始备份。' }
docker run --rm --volumes-from "${dbContainer}:ro" --mount "type=bind,source=$($PWD.Path),target=/backup" python:3.11-slim tar -czf "/backup/$backupName" -C /data .
if ($LASTEXITCODE -ne 0) { throw '备份失败。先重做第 4 步恢复服务，再排查备份错误。' }
Get-Item -LiteralPath $backupName
docker compose --env-file .env up -d --no-build --wait --wait-timeout 45
```

下面的命令会**删除本次试装项目的整个 Neo4j 数据卷**。仅在确认已备份、且当前试装库允许清空时执行。第二周配置会自动重灌。第一周重建后再运行第一周的导入命令。

```powershell
docker compose --env-file .env down -v
if ($LASTEXITCODE -ne 0) { throw '清库失败。' }
docker compose --env-file .env up -d --no-build --wait --wait-timeout 180
if ($LASTEXITCODE -ne 0) { throw '启动失败，请先查看报错表。' }
```

## 运行截图与组长验收

1. [Swagger 页面](week1_acceptance/deploy_step1_20261127.png)
2. [Neo4j 已连接](week1_acceptance/deploy_step2_20261127.png)
3. [停库时 API 仍可访问](week1_acceptance/deploy_step3_20261127.png)
4. [Neo4j 恢复连接](week1_acceptance/deploy_step4_20261127.png)

2026-11-28 本机在独立目录按五步从零复跑。默认端口已被占用，脚本自动分配了可用端口。镜像已缓存，旧版试装流程用时 23.7 秒，另验证了数据卷备份和清库后重新灌数。

非 E 成员拿到本地项目文件后，从第 1 步开始计时，第 5 步成功后填写，由组长核验是否在 30 分钟内完成。

| 试装人 | 日期和耗时 | 两服务状态 | Swagger 与 `/health` 结果 | 本人签认 |
| --- | --- | --- | --- | --- |
| 待填写 | 待填写 | 待填写 | 待填写 | 待填写 |
