#Requires -Version 5.1
<#
.SYNOPSIS
  One-command production bootstrap: fills .env secrets, builds/starts the Docker stack, waits for health, creates the admin.

.DESCRIPTION
  - Requires Docker (Desktop or Engine) with Compose v2 and PowerShell 5.1+.
  - Copies .env.production.example to .env when missing.
  - Generates POSTGRES_PASSWORD, JWT_SECRET, APP_ENCRYPTION_KEY (Fernet), ADMIN_PASSWORD when they are empty.
  - Replaces the reserved .local admin e-mail with admin@example.com (or -AdminEmail).
  - Runs "docker compose up -d --build" (or "up -d" with -NoBuild) and waits for /api/health.
  - Creates the initial administrator inside the backend container (idempotent).
  - Prints the URL and admin e-mail; the password only with -ShowAdminPassword.

.PARAMETER FrontendPort
  Publish the UI on 127.0.0.1:<port> (written to FRONTEND_PORT in .env). Default: value from .env or 8080.

.PARAMETER AdminEmail
  Override ADMIN_EMAIL in .env (must be a valid public e-mail domain; .local is rejected by the API validator).

.PARAMETER NoBuild
  Skip "docker compose build"; reuse existing images.

.PARAMETER ShowAdminPassword
  Print the administrator password from .env to the console (use only on a private screen).

.PARAMETER WaitSeconds
  How long to wait for /api/health after starting the stack (default 180).
#>
[CmdletBinding()]
param(
    [int]$FrontendPort = 0,
    [string]$AdminEmail = '',
    [switch]$NoBuild,
    [switch]$ShowAdminPassword,
    [int]$WaitSeconds = 180
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw 'Docker CLI не найден. Установите Docker Desktop (Windows) или Docker Engine + Compose v2 (Linux).'
}
docker info *> $null
if ($LASTEXITCODE -ne 0) { throw 'Docker daemon недоступен. Запустите Docker Desktop или сервис docker.' }
docker compose version *> $null
if ($LASTEXITCODE -ne 0) { throw 'Не найден Docker Compose v2 (команда "docker compose").' }

function Get-EnvMap([string[]]$Lines) {
    $map = @{}
    foreach ($line in $Lines) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$') {
            $value = $Matches[2].Trim()
            if ($value.Length -ge 2 -and (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'")))) {
                $value = $value.Substring(1, $value.Length - 2)
            }
            $map[$Matches[1]] = $value
        }
    }
    return $map
}

function Set-EnvValue([System.Collections.Generic.List[string]]$Lines, [string]$Name, [string]$Value) {
    $pattern = '^\s*' + [regex]::Escape($Name) + '\s*='
    for ($i = 0; $i -lt $Lines.Count; $i++) {
        if ($Lines[$i] -match $pattern) {
            $Lines[$i] = "$Name=$Value"
            return
        }
    }
    $Lines.Add("$Name=$Value")
}

function New-HexSecret([int]$ByteCount) {
    $buffer = New-Object byte[] $ByteCount
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($buffer) } finally { $rng.Dispose() }
    $builder = New-Object System.Text.StringBuilder
    foreach ($b in $buffer) { [void]$builder.Append($b.ToString('x2')) }
    return $builder.ToString()
}

function New-FernetKey {
    $buffer = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($buffer) } finally { $rng.Dispose() }
    return [Convert]::ToBase64String($buffer).Replace('+', '-').Replace('/', '_')
}

$envPath = Join-Path $root '.env'
$examplePath = Join-Path $root '.env.production.example'
if (-not (Test-Path -LiteralPath $examplePath)) { throw 'Не найден .env.production.example в корне проекта.' }
if (-not (Test-Path -LiteralPath $envPath)) {
    Copy-Item -LiteralPath $examplePath -Destination $envPath
    Write-Host '==> Создан .env из .env.production.example'
}

$lines = New-Object System.Collections.Generic.List[string]
foreach ($line in [IO.File]::ReadAllLines($envPath, [Text.Encoding]::UTF8)) { [void]$lines.Add($line) }
$map = Get-EnvMap $lines.ToArray()
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)

if ([string]::IsNullOrWhiteSpace($map['POSTGRES_PASSWORD'])) {
    Set-EnvValue $lines 'POSTGRES_PASSWORD' (New-HexSecret 24)
    Write-Host '==> Сгенерирован POSTGRES_PASSWORD'
}
if ([string]::IsNullOrWhiteSpace($map['JWT_SECRET'])) {
    Set-EnvValue $lines 'JWT_SECRET' (New-HexSecret 32)
    Write-Host '==> Сгенерирован JWT_SECRET'
}
if ([string]::IsNullOrWhiteSpace($map['APP_ENCRYPTION_KEY'])) {
    Set-EnvValue $lines 'APP_ENCRYPTION_KEY' (New-FernetKey)
    Write-Host '==> Сгенерирован APP_ENCRYPTION_KEY (Fernet)'
}
if ([string]::IsNullOrWhiteSpace($map['ADMIN_PASSWORD'])) {
    Set-EnvValue $lines 'ADMIN_PASSWORD' (New-HexSecret 16)
    Write-Host '==> Сгенерирован ADMIN_PASSWORD'
}
if ($map['ADMIN_EMAIL'] -match '\.local$' -or [string]::IsNullOrWhiteSpace($map['ADMIN_EMAIL'])) {
    Set-EnvValue $lines 'ADMIN_EMAIL' 'admin@example.com'
}
if ($AdminEmail) {
    $cleanEmail = $AdminEmail.Trim().ToLowerInvariant()
    if ($cleanEmail -notmatch '^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$' -or $cleanEmail -match '\.local$') {
        throw 'AdminEmail должен быть корректным e-mail с публичным доменом (не .local).'
    }
    Set-EnvValue $lines 'ADMIN_EMAIL' $cleanEmail
}
if ($FrontendPort -gt 0) {
    if ($FrontendPort -gt 65535) { throw 'FrontendPort должен быть в диапазоне 1..65535.' }
    Set-EnvValue $lines 'FRONTEND_PORT' "$FrontendPort"
}
Set-EnvValue $lines 'APP_ENV' 'production'
[IO.File]::WriteAllLines($envPath, $lines.ToArray(), $utf8NoBom)

$map = Get-EnvMap $lines.ToArray()
$port = 8080
if ($map['FRONTEND_PORT'] -match '^\d+$') { $port = [int]$map['FRONTEND_PORT'] }
if ($port -lt 1 -or $port -gt 65535) { throw 'FRONTEND_PORT в .env должен быть числом 1..65535.' }

Write-Host '==> Запуск стека: docker compose up -d' $(if ($NoBuild) { '(без пересборки)' } else { '--build' })
if ($NoBuild) { docker compose up -d } else { docker compose up -d --build }
if ($LASTEXITCODE -ne 0) { throw 'docker compose up завершился с ошибкой. Проверьте вывод выше.' }

$url = "http://127.0.0.1:$port"
Write-Host "==> Ожидание готовности $url/api/health (до $WaitSeconds с)"
$healthy = $false
$deadline = (Get-Date).AddSeconds($WaitSeconds)
while ((Get-Date) -lt $deadline) {
    try {
        $health = Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 3
        if ($health.status -eq 'ok') { $healthy = $true; break }
    } catch { }
    Start-Sleep -Seconds 2
}
if (-not $healthy) {
    docker compose ps
    docker compose logs --tail 30 backend worker frontend
    throw "Стек не ответил на $url/api/health за $WaitSeconds с. Проверьте: docker compose logs backend worker"
}

Write-Host '==> Создание администратора (идемпотентно)'
docker compose exec -T backend python /app/scripts/init_admin.py
if ($LASTEXITCODE -ne 0) { throw 'init_admin.py завершился с ошибкой. Проверьте ADMIN_* в .env и логи backend.' }

$map = Get-EnvMap ([IO.File]::ReadAllLines($envPath, [Text.Encoding]::UTF8))
Write-Host ''
Write-Host "Готово. Интерфейс: $url"
Write-Host "Администратор: $($map['ADMIN_EMAIL'])"
if ($ShowAdminPassword) {
    Write-Host "Пароль администратора (из .env): $($map['ADMIN_PASSWORD'])"
} else {
    Write-Host 'Пароль администратора хранится в .env (ADMIN_PASSWORD). Показать: -ShowAdminPassword.'
}
Write-Host 'Доступ с других устройств: см. deploy/README.md (Tailscale Serve).'

