param(
    [string]$TargetDir = "",
    [int]$KeepLast = 30
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$EnvPath = Join-Path $ProjectRoot ".env"

$EnvMap = @{}
if (Test-Path $EnvPath) {
    Get-Content $EnvPath | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            $EnvMap[$parts[0].Trim()] = $parts[1].Trim()
        }
    }
}

$DbName = if ($EnvMap.ContainsKey("DB_NAME")) { $EnvMap["DB_NAME"] } else { "alfavet_db" }
$DbUser = if ($EnvMap.ContainsKey("DB_USER")) { $EnvMap["DB_USER"] } else { "root" }
$DbPass = if ($EnvMap.ContainsKey("DB_PASSWORD")) { $EnvMap["DB_PASSWORD"] } else { "" }
$DbHost = if ($EnvMap.ContainsKey("DB_HOST")) { $EnvMap["DB_HOST"] } else { "127.0.0.1" }
$DbPort = if ($EnvMap.ContainsKey("DB_PORT")) { $EnvMap["DB_PORT"] } else { "3307" }
$DestDir = if ($TargetDir) { $TargetDir } elseif ($EnvMap.ContainsKey("BACKUP_LOCAL_DIR")) { $EnvMap["BACKUP_LOCAL_DIR"] } else { "C:\Backups_AlfaVet" }

if (-not (Test-Path $DestDir)) {
    New-Item -ItemType Directory -Path $DestDir -Force | Out-Null
}

$DumpBin = $null
$WampMaria = "C:\wamp64\bin\mariadb"
if (Test-Path $WampMaria) {
    $Found = Get-ChildItem -Path $WampMaria -Filter "mariadb-dump.exe" -Recurse -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
    if (-not $Found) {
        $Found = Get-ChildItem -Path $WampMaria -Filter "mysqldump.exe" -Recurse -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
    }
    if ($Found) { $DumpBin = $Found.FullName }
}
if (-not $DumpBin) {
    $Cmd = Get-Command "mariadb-dump", "mysqldump" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($Cmd) { $DumpBin = $Cmd.Source }
}
if (-not $DumpBin) {
    throw "No se encontro mariadb-dump.exe ni mysqldump.exe"
}

$Stamp = Get-Date -Format "yyyy-MM-dd_HHmmss"
$SqlPath = Join-Path $DestDir "alfavet_$Stamp.sql"
$ZipPath = Join-Path $DestDir "alfavet_$Stamp.sql.zip"

if ($DbPass) { $env:MYSQL_PWD = $DbPass }
try {
    & $DumpBin "--host=$DbHost" "--port=$DbPort" "--user=$DbUser" "--single-transaction" "--routines" "--triggers" "--default-character-set=utf8mb4" $DbName --result-file="$SqlPath"
    if ($LASTEXITCODE -ne 0) {
        throw "Error ejecutando mariadb-dump (codigo $LASTEXITCODE)"
    }
    Compress-Archive -Path $SqlPath -DestinationPath $ZipPath -Force
} finally {
    if (Test-Path $SqlPath) { Remove-Item $SqlPath -Force }
    if ($DbPass) { Remove-Item Env:MYSQL_PWD -ErrorAction SilentlyContinue }
}

Get-ChildItem -Path $DestDir -Filter "alfavet_*.sql.zip" | Sort-Object LastWriteTime -Descending | Select-Object -Skip $KeepLast | Remove-Item -Force
Write-Output "Respaldo completado: $ZipPath"

