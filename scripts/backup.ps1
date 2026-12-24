#Requires -Version 5.1
<#
.SYNOPSIS
  Creates a timestamped backup archive: PostgreSQL dump + compose/config files + optional secrets and Telegram session data.

.DESCRIPTION
  - Dumps the database from the running "postgres" service (pg_dump --clean --if-exists).
  - Saves docker-compose files, manifest and (with -IncludeSecrets) .env and persistent volumes
    (telegram_sessions, application_data) unpacked through a temporary alpine container.
  - The resulting archive contains Telegram credentials when -IncludeSecrets is used: store it as a secret.
  - With -Encrypt, the archive is encrypted with AES-256-CBC + HMAC-SHA256 using a PBKDF2-derived key.
    The password is taken from BACKUP_PASSWORD or prompted as a secure string; it is never logged.

.PARAMETER BackupDir
  Output directory for archives (default: <repo>\backups).

.PARAMETER IncludeSecrets
  Include .env and Telegram session / application data.

.PARAMETER RestrictPermissions
  Restrict the archive ACL to the current user and SYSTEM.

.PARAMETER Encrypt
  Encrypt the archive to .zip.enc (requires BACKUP_PASSWORD or interactive prompt).

.PARAMETER KeepLast
  Keep only the N newest archives in BackupDir (0 = keep all).
#>
[CmdletBinding()]
param(
    [string]$BackupDir = '',
    [switch]$IncludeSecrets,
    [switch]$RestrictPermissions,
    [switch]$Encrypt,
    [int]$KeepLast = 0,
    [string]$ProjectName = 'jobagg'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
if ([string]::IsNullOrWhiteSpace($BackupDir)) { $BackupDir = Join-Path $root 'backups' }
$BackupDir = [IO.Path]::GetFullPath($BackupDir)
if (-not (Test-Path -LiteralPath $BackupDir)) { New-Item -ItemType Directory -Path $BackupDir | Out-Null }
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Docker CLI не найден.' }

function Read-EnvMap([string]$Path) {
    $map = @{}
    if (Test-Path -LiteralPath $Path) {
        foreach ($line in [IO.File]::ReadAllLines((Resolve-Path -LiteralPath $Path), [Text.Encoding]::UTF8)) {
            if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$') { $map[$Matches[1]] = $Matches[2].Trim() }
        }
    }
    return $map
}

function Get-BackupPassword {
    if ($env:BACKUP_PASSWORD) { return $env:BACKUP_PASSWORD }
    $secure = Read-Host -AsSecureString 'Пароль шифрования резервной копии'
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

function Protect-File([string]$Source, [string]$Destination, [string]$Password) {
    $salt = New-Object byte[] 16
    $iv = New-Object byte[] 16
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($salt); $rng.GetBytes($iv)
    $kdf = New-Object System.Security.Cryptography.Rfc2898DeriveBytes($Password, $salt, 200000, [System.Security.Cryptography.HashAlgorithmName]::SHA256)
    $encKey = $kdf.GetBytes(32)
    $macKey = $kdf.GetBytes(32)
    $aes = [System.Security.Cryptography.Aes]::Create()
    $aes.KeySize = 256; $aes.Mode = 'CBC'; $aes.Padding = 'PKCS7'; $aes.Key = $encKey; $aes.IV = $iv
    $plain = [IO.File]::ReadAllBytes($Source)
    $ms = New-Object IO.MemoryStream
    $ms.Write([Text.Encoding]::ASCII.GetBytes('JAGGENC1'), 0, 8)
    $ms.Write($salt, 0, 16); $ms.Write($iv, 0, 16)
    $encryptor = $aes.CreateEncryptor()
    $cs = New-Object System.Security.Cryptography.CryptoStream($ms, $encryptor, [System.Security.Cryptography.CryptoStreamMode]::Write)
    $cs.Write($plain, 0, $plain.Length); $cs.FlushFinalBlock(); $cs.Dispose()
    $body = $ms.ToArray()
    $hmac = New-Object System.Security.Cryptography.HMACSHA256(,$macKey)
    $tag = $hmac.ComputeHash($body)
    [IO.File]::WriteAllBytes($Destination, [byte[]]($body + $tag))
    $aes.Dispose(); $hmac.Dispose(); $ms.Dispose()
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$work = Join-Path ([IO.Path]::GetTempPath()) "jobagg-backup-$stamp"
New-Item -ItemType Directory -Path $work | Out-Null
try {
    $envMap = Read-EnvMap (Join-Path $root '.env')
    $dbUser = if ($envMap['POSTGRES_USER']) { $envMap['POSTGRES_USER'] } else { 'jobagg' }
    $dbName = if ($envMap['POSTGRES_DB']) { $envMap['POSTGRES_DB'] } else { 'jobagg' }
    $project = $ProjectName
    $composeLine = Get-Content -LiteralPath 'docker-compose.yml' -ErrorAction SilentlyContinue | Select-Object -First 5 | Where-Object { $_ -match '^name:\s*(\S+)' } | Select-Object -First 1
    if ($composeLine -and $composeLine -match '^name:\s*(\S+)') { $project = $Matches[1] }

    $telegramVol = $project + '_telegram_sessions'
    $appVol = $project + '_application_data'
    $telegramHint = "docker run --rm -v " + $telegramVol + ':/target -v <распакованная_папка>:/src:ro alpine:3.20 sh -c "cp -a /src/. /target/"'
    $appHint = "docker run --rm -v " + $appVol + ':/target -v <распакованная_папка>:/src:ro alpine:3.20 sh -c "cp -a /src/. /target/"'

    Write-Host '==> pg_dump базы данных'
    $container = (docker compose ps -q postgres 2>$null | Select-Object -First 1)
    if (-not $container) { throw 'Контейнер postgres не запущен (docker compose up -d).' }
    $dumpPath = Join-Path $work 'database.sql'
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = 'docker'
    $psi.Arguments = "compose exec -T postgres pg_dump -U $dbUser -d $dbName --no-owner --no-privileges --clean --if-exists"
    $psi.WorkingDirectory = $root
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.UseShellExecute = $false
    $proc = [System.Diagnostics.Process]::Start($psi)
    $stderrTask = $proc.StandardError.ReadToEndAsync()
    $outStream = [IO.File]::Create($dumpPath)
    try { $proc.StandardOutput.BaseStream.CopyTo($outStream) } finally { $outStream.Dispose() }
    $stderr = $stderrTask.Result
    $proc.WaitForExit()
    if ($proc.ExitCode -ne 0) { throw "pg_dump завершился с ошибкой: $stderr" }
    $dbSize = (Get-Item -LiteralPath $dumpPath).Length
    if ($dbSize -lt 100) { throw 'Дамп базы данных подозрительно мал; проверьте состояние postgres.' }
    Write-Host "    Дамп сохранён: $dbSize байт"

    Write-Host '==> Конфигурация'
    @{
        created_at = (Get-Date).ToUniversalTime().ToString('o')
        project = $project
        database = $dbName
        database_dump = 'database.sql'
        includes_secrets = [bool]$IncludeSecrets
        format_version = 1
    } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $work 'manifest.json') -Encoding UTF8
    foreach ($file in @('docker-compose.yml', 'docker-compose.dev.yml', '.env.production.example', '.env.development.example', 'docker/nginx.conf')) {
        if (Test-Path -LiteralPath $file) {
            $dest = Join-Path $work $file
            $destDir = Split-Path -Parent $dest
            if (-not (Test-Path -LiteralPath $destDir)) { New-Item -ItemType Directory -Path $destDir | Out-Null }
            Copy-Item -LiteralPath $file -Destination $dest
        }
    }
    if ($IncludeSecrets) {
        if (Test-Path -LiteralPath '.env') { Copy-Item -LiteralPath '.env' -Destination (Join-Path $work 'env.secret') }
        Write-Host '    Секреты (.env) включены в архив'
        $existingVolumes = @(docker volume ls --format '{{.Name}}' | Where-Object { $_ -eq $telegramVol -or $_ -eq $appVol })
        if ($existingVolumes.Count -gt 0) {
            $mounts = @('-v', ($telegramVol + ':/telegram:ro'), '-v', ($appVol + ':/appdata:ro'), '-v', ($work + ':/backup'))
            & docker run --rm @mounts alpine:3.20 sh -c 'mkdir -p /backup/data/telegram /backup/data/application; cp -a /telegram/. /backup/data/telegram/ 2>/dev/null || true; cp -a /appdata/. /backup/data/application/ 2>/dev/null || true' | Out-Null
            if ($LASTEXITCODE -ne 0) { throw 'Не удалось скопировать данные из Docker volumes' }
        }
        foreach ($pair in @(@('telegram', $telegramVol, $telegramHint, 'Telegram session-файлы; после восстановления может потребоваться повторная авторизация.'), @('application', $appVol, $appHint, 'Зашифрованные credentials и данные приложения.'))) {
            $subPath = Join-Path $work ("data/" + $pair[0])
            if (Test-Path -LiteralPath $subPath) {
                @{ volume = $pair[1]; hint = $pair[2]; note = $pair[3] } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $subPath 'RESTORE_VOLUME.json') -Encoding UTF8
            }
        }
        Write-Host '    Telegram session и application data включены (архив содержит секреты)'
    }

    $archive = Join-Path $BackupDir "jobagg-backup-$stamp.zip"
    Compress-Archive -Path (Join-Path $work '*') -DestinationPath $archive -CompressionLevel Optimal
    if ($Encrypt) {
        $password = Get-BackupPassword
        if ([string]::IsNullOrEmpty($password)) { throw 'Пароль шифрования пуст.' }
        $encrypted = $archive + '.enc'
        Protect-File $archive $encrypted $password
        Remove-Item -LiteralPath $archive -Force
        $archive = $encrypted
        Write-Host '==> Архив зашифрован (AES-256-CBC + HMAC-SHA256)'
    }
    if ($RestrictPermissions) {
        $me = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
        icacls $archive /inheritance:r /grant:r ($me + ':(F)') 'SYSTEM:(F)' | Out-Null
    }
    Write-Host "==> Резервная копия создана: $archive"

    if ($KeepLast -gt 0) {
        Get-ChildItem -LiteralPath $BackupDir -File | Where-Object { $_.Name -like 'jobagg-backup-*' } | Sort-Object LastWriteTime -Descending | Select-Object -Skip $KeepLast | ForEach-Object { Remove-Item -LiteralPath $_.FullName -Force }
    }
} finally {
    if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue }
}

