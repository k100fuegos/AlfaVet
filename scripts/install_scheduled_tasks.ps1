param(
    [string]$BackupTime = "19:00",
    [switch]$EnableLAN
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$BackupScript = Join-Path $ProjectRoot "scripts\backup_db.ps1"
$PythonW = Join-Path $ProjectRoot ".venv\Scripts\pythonw.exe"
$WaitressScript = Join-Path $ProjectRoot "scripts\run_waitress.py"

$EnvPath = Join-Path $ProjectRoot ".env"
$Port = 8000
if (Test-Path $EnvPath) {
    Get-Content $EnvPath | ForEach-Object {
        if ($_.Trim() -match "^ALFAVET_PORT\s*=\s*(\d+)$") {
            $Port = [int]$Matches[1]
        }
    }
}

# 1. Tarea diaria de respaldo automático MariaDB
$BackupAction = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$BackupScript`""
$BackupTrigger = New-ScheduledTaskTrigger -Daily -At $BackupTime
Register-ScheduledTask -TaskName "AlfaVet_Backup_Diario" -Action $BackupAction -Trigger $BackupTrigger -Description "Respaldo diario automático MariaDB para AlfaVet" -Force | Out-Null
Write-Output "Tarea programada 'AlfaVet_Backup_Diario' registrada a las $BackupTime."

# 2. Tarea de arranque automático del servidor local al iniciar sesión
$ServerAction = New-ScheduledTaskAction -Execute $PythonW -Argument "`"$WaitressScript`"" -WorkingDirectory $ProjectRoot
$ServerTrigger = New-ScheduledTaskTrigger -AtLogOn
Register-ScheduledTask -TaskName "AlfaVet_Servidor_Local" -Action $ServerAction -Trigger $ServerTrigger -Description "Inicia el servidor local Waitress de AlfaVet al iniciar sesión" -Force | Out-Null
Write-Output "Tarea programada 'AlfaVet_Servidor_Local' registrada al inicio de sesión."

# 3. Regla de Firewall opcional si se comparte en red Wi-Fi local (LAN)
if ($EnableLAN) {
    New-NetFirewallRule -DisplayName "AlfaVet Local $Port" -Direction Inbound -Protocol TCP -LocalPort $Port -Profile Private -Action Allow -ErrorAction SilentlyContinue | Out-Null
    Write-Output "Regla de Firewall privada habilitada para el puerto TCP $Port."
}

