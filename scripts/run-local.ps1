#Requires -Version 5.1
<#
.SYNOPSIS
  Runs the whole project locally on Windows: dev PostgreSQL/Redis (optional), migrations, backend, worker and frontend.

.DESCRIPTION
  - Ensures backend\.venv and frontend\node_modules exist (clear error if not).
  - Optionally starts docker-compose.dev.yml (PostgreSQL on 127.0.0.1:55432 and Redis on 127.0.0.1:56379)
    when running PostgreSQL/Redis locally; otherwise uses SQLite and no ARQ queue.
  - Applies Alembic migrations against the configured database.
  - Starts uvicorn (port 8000), the local Telegram collector (optional) and Vite dev server (port 5173).

.PARAMETER Database
  "sqlite" (default) or "postgres". Postgres requires DATABASE_URL in backend\.env or .env.

.PARAMETER NoWorker
  Do not start the local Telegram collector process.

.PARAMETER NoFrontend
  Do not start the Vite dev server.

.PARAMETER DevInfra
  Start docker compose -f docker-compose.dev.yml (postgres + redis/dev) before running.
#>
[CmdletBinding()]
param(
    [ValidateSet('sqlite', 'postgres')]
    [string]$Database = 'sqlite',
    [switch]$NoWorker,
    [switch]$NoFrontend,
    [switch]$DevInfra
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$python = Join-Path $backend '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw "Не найдено виртуальное окружение backend\.venv. Создайте его: python -m venv backend\.venv; backend\.venv\Scripts\pip install -e backend"
}
if (-not $NoFrontend -and -not (Test-Path -LiteralPath (Join-Path $frontend 'node_modules'))) {
    throw 'Не установлены зависимости frontend. Выполните: cd frontend; pnpm install'
}

if ($DevInfra) {
    Write-Host '==> Запуск postgres/redis из docker-compose.dev.yml'
    docker compose -f (Join-Path $root 'docker-compose.dev.yml') up -d
    if ($LASTEXITCODE -ne 0) { throw 'docker compose -f docker-compose.dev.yml up завершился с ошибкой' }
}

if (-not $env:APP_ENV) { $env:APP_ENV = 'development' }
$envText = ''
foreach ($candidate in @((Join-Path $backend '.env'), (Join-Path $root '.env'))) {
    if (Test-Path -LiteralPath $candidate) {
        $envText = Get-Content -LiteralPath $candidate -Raw -Encoding UTF8
        break
    }
}
if ($Database -eq 'postgres') {
    if ($envText -notmatch '(?m)^DATABASE_URL=postgres') {
        throw 'DATABASE_URL для PostgreSQL не задан в backend\.env (пример: postgresql+asyncpg://jobagg:jobagg_dev_password@127.0.0.1:55432/jobagg). Используйте -DevInfra для запуска postgres.'
    }
} elseif ($envText -match '(?m)^DATABASE_URL=postgres') {
    Write-Host 'Внимание: в .env указан PostgreSQL DATABASE_URL; он будет использован вместо SQLite.'
}

Write-Host '==> Применение миграций Alembic'
Push-Location -LiteralPath $backend
try {
    & $python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'alembic upgrade head завершился с ошибкой' }
} finally { Pop-Location }

$procs = New-Object System.Collections.ArrayList
function Start-Background([string]$Title, [string]$FilePath, [string]$ArgumentList, [string]$WorkingDirectory) {
    Write-Host "==> Запуск: $Title"
    $proc = Start-Process -FilePath $FilePath -ArgumentList $ArgumentList -WorkingDirectory $WorkingDirectory -PassThru -WindowStyle Hidden
    [void]$procs.Add(@{ Title = $Title; Process = $proc })
}

try {
    Start-Background 'Backend API (http://127.0.0.1:8000)' $python '-m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload' $backend
    $backendReady = $false
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Milliseconds 700
        try {
            $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 2
            if ($health.status -eq 'ok') { $backendReady = $true; break }
        } catch { }
    }
    if (-not $backendReady) { Write-Host 'Предупреждение: backend пока не отвечает на /api/health (проверьте его окно/логи).' }

    if (-not $NoWorker) {
        Start-Background 'Telegram Collector (local)' $python '-m app.worker.local_collector' $backend
        Write-Host '    Collector запустится только после авторизации Telegram в разделе "Настройки".'
    }
    if (-not $NoFrontend) {
        # pnpm.ps1 is a PowerShell script that cannot be started directly with Start-Process; prefer pnpm.cmd.
        $pnpm = (Get-Command pnpm.cmd -ErrorAction SilentlyContinue)
        if (-not $pnpm) { $pnpm = (Get-Command pnpm -ErrorAction SilentlyContinue) }
        if (-not $pnpm) { Write-Host 'pnpm не найден — пропускаю запуск frontend.' }
        else { Start-Background 'Frontend Vite (http://localhost:5173)' $pnpm.Source 'dev' $frontend }
    }

    Write-Host ''
    Write-Host 'Сервисы запущены. Интерфейс: http://localhost:5173 · API docs: http://127.0.0.1:8000/api/docs'
    Write-Host 'Нажмите Enter (или Ctrl+C) для остановки.'
    [void](Read-Host)
} finally {
    foreach ($item in ($procs | Sort-Object { $_.Title -notlike 'Backend*' })) {
        if ($item.Process -and -not $item.Process.HasExited) {
            # Kill the whole process tree: uvicorn --reload and pnpm.cmd spawn child processes.
            try {
                & taskkill.exe /PID $item.Process.Id /T /F *> $null
            } catch { }
            Start-Sleep -Milliseconds 300
        }
    }
}

