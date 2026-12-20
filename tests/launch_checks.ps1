# Check the Windows launchers on disposable save files and ephemeral ports only.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$work = Join-Path ([IO.Path]::GetTempPath()) ("paath-v3-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null

function Test-PaathLauncher([string]$name, [string]$version, [bool]$rehearsal, [string]$stateName, [bool]$audio) {
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    $listener.Start()
    $port = $listener.LocalEndpoint.Port
    $listener.Stop()
    $url = "http://127.0.0.1:$port"
    $save = Join-Path $work $stateName
    $launcher = Join-Path $root $name
    $proc = Start-Process -FilePath $launcher -WorkingDirectory $root -WindowStyle Hidden -PassThru -ArgumentList @('--no-browser', '--port', $port, '--state-file', ('"' + $save + '"'))
    try {
        $ready = $false
        foreach ($attempt in 1..60) {
            Start-Sleep -Milliseconds 200
            if ($proc.HasExited) { throw "Launcher exited $name" }
            try {
                $health = Invoke-RestMethod "$url/api/health" -TimeoutSec 2
                if ($health.app) { $ready = $true; break }
            } catch { continue }
        }
        if (!$ready) {throw "Server unavailable for $name"}
        $own = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine.Contains($save) -and $_.CommandLine.Contains("--port $port") }
        if (!$own) {throw "Cannot verify the isolated process"}
        $r = Invoke-RestMethod "$url/api/state"
        if ($r.version -ne $version -or $r.suggest.active -or $r.suggest.practice_enabled -ne $rehearsal) {throw 'Wrong launch mode'}
        $headers = @{Origin=$url}
        if ($audio) {
            $body = @{action="practice";source="first";engine="paced";revision=$r.suggest.revision} | ConvertTo-Json
            $null = Invoke-RestMethod "$url/api/suggest" -Method Post -Body $body -ContentType application/json -Headers $headers
            $heard = $false
            foreach ($attempt in 1..40) {
                Start-Sleep -Milliseconds 500
                $s = (Invoke-RestMethod "$url/api/state" -TimeoutSec 6).suggest
                if (!$s.active) {throw $s.detail}
                if ($s.is_practice -and $s.progress -gt 0) { $heard = $true; break }
            }
            $null = Invoke-RestMethod "$url/api/suggest" -Method Post -Body '{"action":"stop"}' -ContentType application/json -Headers $headers
            if (!$heard) {throw 'No practice progress'}
        }
        if (Test-Path $save) {
            if ((Get-Content $save -Raw | ConvertFrom-Json).step_id -ne $r.current.id) { throw 'Did not resume' }
        }
        $move = Invoke-RestMethod "$url/api/state" -Method Post -Body '{"action":"next"}' -ContentType application/json -Headers $headers
        if ($move.current.id -ne $r.next.id -or (Invoke-RestMethod "$url/api/tv").current.id -ne $r.next.id) {throw "Move failed"}
        if ((Get-Content $save -Raw | ConvertFrom-Json).step_id -ne $move.current.id) {throw "Save failed"}
        Write-Output "$name $version $($r.current.id) -> $($move.current.id) OK"
    } finally {
        $children = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine.Contains($save) -and $_.CommandLine.Contains("--port $port") }
        foreach ($child in $children) {Stop-Process -Id $child.ProcessId -ErrorAction SilentlyContinue}
        if (!$proc.HasExited) { $proc.Kill() }
    }
}
Test-PaathLauncher 'Launch Paath.cmd' 'v3.2' $false 'live-test.json' $false
Test-PaathLauncher 'Launch Paath.cmd' 'v3.2' $false 'live-test.json' $false
Test-PaathLauncher 'Launch V3.cmd' 'v3.2' $true 'rehearsal.json' $true
if (Test-Path (Join-Path $root 'Launch V2 Backup.cmd')) {
    Test-PaathLauncher 'Launch V2 Backup.cmd' 'v2.6.2' $false 'old-test.json' $false
    Test-PaathLauncher 'Launch V2.cmd' 'v2.6.2' $true 'old-rehearsal.json' $false
}
