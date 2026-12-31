$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$TargetVbs = Join-Path $ProjectRoot "Iniciar_AlfaVet.vbs"
$DesktopPath = [Environment]::GetFolderPath("Desktop")
$ShortcutPath = Join-Path $DesktopPath "AlfaVet Veterinaria.lnk"

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = "wscript.exe"
$Shortcut.Arguments = "`"$TargetVbs`""
$Shortcut.WorkingDirectory = $ProjectRoot
$Shortcut.Description = "Iniciar AlfaVet - Sistema Local de Veterinaria y POS"
$Shortcut.Save()

Write-Output "Acceso directo creado en el Escritorio: $ShortcutPath"

