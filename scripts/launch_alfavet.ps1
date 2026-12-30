$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$EnvPath = Join-Path $ProjectRoot ".env"

$Port = 8000
if (Test-Path $EnvPath) {
    Get-Content $EnvPath | ForEach-Object {
        $line = $_.Trim()
        if ($line -match "^ALFAVET_PORT\s*=\s*(\d+)$") {
            $Port = [int]$Matches[1]
        }
    }
}

function Test-LocalPort([int]$TargetPort) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $iar = $client.BeginConnect("127.0.0.1", $TargetPort, $null, $null)
        $ok = $iar.AsyncWaitHandle.WaitOne(350, $false)
        if ($ok) {
            $client.EndConnect($iar)
            return $true
        }
        return $false
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

if (-not (Test-LocalPort -TargetPort $Port)) {
    $PythonW = Join-Path $ProjectRoot ".venv\Scripts\pythonw.exe"
    $PythonExe = if (Test-Path $PythonW) { $PythonW } else { Join-Path $ProjectRoot ".venv\Scripts\python.exe" }
    $WaitressScript = Join-Path $ProjectRoot "scripts\run_waitress.py"

    Start-Process -FilePath $PythonExe -ArgumentList "`"$WaitressScript`"" -WorkingDirectory $ProjectRoot -WindowStyle Hidden

    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Milliseconds 350
        if (Test-LocalPort -TargetPort $Port) { break }
    }
}

$Url = "http://127.0.0.1:$Port"
$Edge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
$Chrome = "C:\Program Files\Google\Chrome\Application\chrome.exe"

if (Test-Path $Chrome) {
    Start-Process -FilePath $Chrome -ArgumentList "--app=$Url"
} elseif (Test-Path $Edge) {
    Start-Process -FilePath $Edge -ArgumentList "--app=$Url"
} else {
    Start-Process $Url
}

