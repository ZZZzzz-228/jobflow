#Requires -Version 5.1
<#
.SYNOPSIS
  Restores a backup archive created by scripts/backup.ps1 (PostgreSQL dump, optionally .env and volumes).

.DESCRIPTION
  - Supports plain .zip and encrypted .zip.enc archives (AES-256-CBC + HMAC-SHA256, password from BACKUP_PASSWORD or prompt).
  - Rejects archives with unsafe paths (Zip Slip) before extracting into a private temp directory.
  - Asks for confirmation unless -Force is specified.
  - Restores the database with psql --single-transaction against the "postgres" service.
  - With -RestoreEnv and -RestoreVolumes restores .env (keeping a .env.before-restore-* copy) and telegram_sessions/application_data volumes.
  - Restarts backend and worker so migrations/connections are refreshed.

.PARAMETER BackupPath
  Path to jobagg-backup-*.zip or .zip.enc.

.PARAMETER Force
  Skip interactive confirmation (for automation).

.PARAMETER RestoreEnv
  Restore .env from env.secret inside the archive.

.PARAMETER RestoreVolumes
  Restore telegram_sessions and application_data volumes from data/ inside the archive.

.PARAMETER ProjectName
  Compose project name for volume names (default: jobagg).
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$BackupPath,
    [switch]$Force,
    [switch]$RestoreEnv,
    [switch]$RestoreVolumes,
    [switch]$NoRestart,
    [string]$ProjectName = 'jobagg'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

function Get-RestorePassword {
    if ($env:BACKUP_PASSWORD) { return $env:BACKUP_PASSWORD }
    $secure = Read-Host -AsSecureString 'Пароль расшифровки резервной копии'
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

function Unprotect-File([string]$Source, [string]$Destination, [string]$Password) {
    $data = [IO.File]::ReadAllBytes($Source)
    if ($data.Length -lt 8 + 16 + 16 + 32 + 16) { throw 'Зашифрованный файл повреждён или слишком мал.' }
    $magic = [Text.Encoding]::ASCII.GetString($data, 0, 8)
    if ($magic -ne 'JAGGENC1') { throw 'Неизвестный формат зашифрованного архива.' }
    $salt = $data[8..23]
    $iv = $data[24..39]
    $cipherLength = $data.Length - 32 - 40
    $cipher = New-Object byte[] $cipherLength
    [Array]::Copy($data, 40, $cipher, 0, $cipherLength)
    $tag = New-Object byte[] 32
    [Array]::Copy($data, $data.Length - 32, $tag, 0, 32)
    $authData = New-Object byte[] ($data.Length - 32)
    [Array]::Copy($data, 0, $authData, 0, $authData.Length)
    $kdf = New-Object System.Security.Cryptography.Rfc2898DeriveBytes($Password, $salt, 200000, [System.Security.Cryptography.HashAlgorithmName]::SHA256)
    $encKey = $kdf.GetBytes(32)
    $macKey = $kdf.GetBytes(32)
    $hmac = New-Object System.Security.Cryptography.HMACSHA256(,$macKey)
    $expected = $hmac.ComputeHash($authData)
    $diff = 0
    for ($i = 0; $i -lt 32; $i++) { $diff = $diff -bor ($expected[$i] -bxor $tag[$i]) }
    if ($diff -ne 0) { throw 'Неверный пароль или архив повреждён (HMAC не совпал).' }
    $aes = [System.Security.Cryptography.Aes]::Create()
    $aes.KeySize = 256; $aes.Mode = 'CBC'; $aes.Padding = 'PKCS7'; $aes.Key = $encKey; $aes.IV = $iv
    $decryptor = $aes.CreateDecryptor()
    $ms = New-Object IO.MemoryStream(,$cipher)
    $cs = New-Object System.Security.Cryptography.CryptoStream($ms, $decryptor, [System.Security.Cryptography.CryptoStreamMode]::Read)
    $out = New-Object IO.MemoryStream
    try { $cs.CopyTo($out) } finally { $cs.Dispose(); $ms.Dispose(); $aes.Dispose(); $hmac.Dispose() }
    [IO.File]::WriteAllBytes($Destination, $out.ToArray())
    $out.Dispose()
}

function Assert-SafeArchive([string]$ZipPath) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
    try {
        foreach ($entry in $zip.Entries) {
            $name = $entry.FullName -replace '\\', '/'
            if ($name.StartsWith('/') -or $name -match '^[A-Za-z]:' -or ($name -split '/') -contains '..') {
                throw "Архив содержит небезопасный путь: $($entry.FullName)"
            }
        }
    } finally { $zip.Dispose() }
}

if (-not (Test-Path -LiteralPath $BackupPath)) { throw "Файл резервной копии не найден: $BackupPath" }
$resolvedBackup = (Resolve-Path -LiteralPath $BackupPath).Path
$sizeMb = [Math]::Round((Get-Item -LiteralPath $resolvedBackup).Length / 1MB, 2)

Write-Host "Резервная копия: $resolvedBackup ($sizeMb МБ)"
if (-not $Force) {
    $answer = Read-Host 'Текущие данные базы и (если выбрано) volumes будут перезаписаны. Введите YES для продолжения'
    if ($answer -ne 'YES') { Write-Host 'Восстановление отменено.'; return }
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Docker CLI не найден.' }
$container = (docker compose ps -q postgres 2>$null | Select-Object -First 1)
if (-not $container) { throw 'Контейнер postgres не запущен. Сначала выполните: docker compose up -d postgres' }

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$work = Join-Path ([IO.Path]::GetTempPath()) "jobagg-restore-$stamp"
New-Item -ItemType Directory -Path $work | Out-Null
$restoredVolumes = $false
try {
    $zipPath = $resolvedBackup
    if ($resolvedBackup -like '*.enc') {
        $password = Get-RestorePassword
        if ([string]::IsNullOrEmpty($password)) { throw 'Пароль расшифровки пуст.' }
        $zipPath = Join-Path $work 'backup.zip'
        Unprotect-File $resolvedBackup $zipPath $password
        Write-Host '==> Архив расшифрован'
    }
    Assert-SafeArchive $zipPath
    Expand-Archive -LiteralPath $zipPath -DestinationPath $work -Force

    $manifestPath = Join-Path $work 'manifest.json'
    $dumpPath = Join-Path $work 'database.sql'
    if (-not (Test-Path -LiteralPath $manifestPath)) { throw 'В архиве отсутствует manifest.json' }
    if (-not (Test-Path -LiteralPath $dumpPath)) { throw 'В архиве отсутствует database.sql' }
    $manifest = Get-Content -LiteralPath $manifestPath -Encoding UTF8 -Raw | ConvertFrom-Json
    $envMap = @{}
    if (Test-Path -LiteralPath '.env') {
        foreach ($line in [IO.File]::ReadAllLines((Resolve-Path -LiteralPath '.env'), [Text.Encoding]::UTF8)) {
            if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$') { $envMap[$Matches[1]] = $Matches[2].Trim() }
        }
    }
    $dbUser = if ($envMap['POSTGRES_USER']) { $envMap['POSTGRES_USER'] } elseif ($manifest.database_user) { $manifest.database_user } else { 'jobagg' }
    $dbName = if ($envMap['POSTGRES_DB']) { $envMap['POSTGRES_DB'] } elseif ($manifest.database) { $manifest.database } else { 'jobagg' }

    Write-Host "==> Восстановление базы данных $dbName (пользователь $dbUser)"
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = 'docker'
    $psi.Arguments = "compose exec -T postgres psql -U $dbUser -d $dbName -v ON_ERROR_STOP=1 --single-transaction"
    $psi.WorkingDirectory = $root
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.UseShellExecute = $false
    $proc = [System.Diagnostics.Process]::Start($psi)
    $inStream = [IO.File]::OpenRead($dumpPath)
    try { $inStream.CopyTo($proc.StandardInput.BaseStream) } finally { $inStream.Dispose() }
    $proc.StandardInput.Close()
    $stderrTask = $proc.StandardError.ReadToEndAsync()
    $stdoutTask = $proc.StandardOutput.ReadToEndAsync()
    $proc.WaitForExit()
    if ($proc.ExitCode -ne 0) { throw "psql завершился с ошибкой: $($stderrTask.Result)" }
    [void]$stdoutTask.Result
    Write-Host '    База данных восстановлена'

    $project = $ProjectName
    $composeLine = Get-Content -LiteralPath 'docker-compose.yml' -ErrorAction SilentlyContinue | Select-Object -First 5 | Where-Object { $_ -match '^name:\s*(\S+)' } | Select-Object -First 1
    if ($composeLine -and $composeLine -match '^name:\s*(\S+)') { $project = $Matches[1] }

    $envSecret = Join-Path $work 'env.secret'
    if ($RestoreEnv -and (Test-Path -LiteralPath $envSecret)) {
        if (Test-Path -LiteralPath '.env') { Copy-Item -LiteralPath '.env' -Destination (".env.before-restore-$stamp") }
        Copy-Item -LiteralPath $envSecret -Destination '.env' -Force
        Write-Host '==> .env восстановлен (предыдущий сохранён как .env.before-restore-*)'
    }

    if ($RestoreVolumes) {
        foreach ($pair in @(@('telegram', ($project + '_telegram_sessions')), @('application', ($project + '_application_data')))) {
            $src = Join-Path $work ("data/" + $pair[0])
            if (Test-Path -LiteralPath $src) {
                $mounts = @('-v', ($pair[1] + ':/target'), '-v', ($src + ':/src:ro'))
                & docker run --rm @mounts alpine:3.20 sh -c 'rm -rf /target/* && cp -a /src/. /target/' | Out-Null
                if ($LASTEXITCODE -ne 0) { throw "Не удалось восстановить volume $($pair[1])" }
                $restoredVolumes = $true
                Write-Host "==> Volume восстановлен: $($pair[1])"
            }
        }
    }

    if (-not $NoRestart) {
        $services = @((docker compose config --services 2>$null) | Where-Object { $_ -in @('backend', 'worker') })
        if ($services.Count -gt 0) {
            Write-Host '==> Перезапуск backend и worker'
            docker compose restart @services | Out-Null
        }
    }
    Write-Host "Готово. Восстановление из $resolvedBackup завершено."
} finally {
    if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue }
}

