# CoolTwin sensor demo - shared settings and helpers (Windows PowerShell 5.1 or later)
$ErrorActionPreference = 'Continue'
$CliDir      = Join-Path $env:LOCALAPPDATA 'CoolTwin\arduino-cli'
$Cli         = Join-Path $CliDir 'arduino-cli.exe'
$DemoFolder  = Split-Path -Parent $PSScriptRoot
$Sketch      = Join-Path $DemoFolder 'cooltwin_demo'
$Page        = Join-Path $DemoFolder 'CoolTwin_Live_Sensor.html'
$DefaultFqbn = 'arduino:renesas_uno:unor4wifi'

function Say([string]$msg, [string]$color = 'White') { Write-Host $msg -ForegroundColor $color }
function Ok([string]$msg)   { Write-Host "   OK   $msg" -ForegroundColor Green }
function Fail([string]$msg) { Write-Host ''; Write-Host "   PROBLEM: $msg" -ForegroundColor Red; Write-Host '' }

function Test-Cli { return (Test-Path $Cli) }

function Find-Board {
    # Returns an object with Port, Fqbn and Name, or $null if no Arduino is plugged in.
    $raw = (& $Cli board list --format json 2>$null) | Out-String
    if (-not $raw -or -not $raw.Trim()) { return $null }
    try { $j = $raw | ConvertFrom-Json } catch { return $null }
    if ($j -and ($j.PSObject.Properties.Name -contains 'detected_ports')) { $items = $j.detected_ports } else { $items = $j }
    $found = @()
    foreach ($it in @($items)) {
        if (-not $it) { continue }
        $port = $it.port
        if (-not $port) { continue }
        if ($port.protocol -ne 'serial') { continue }
        $boards = @(@($it.matching_boards) | Where-Object { $_ -and $_.fqbn })
        $found += [pscustomobject]@{ Port = $port.address; Label = [string]$port.protocol_label; Boards = $boards }
    }
    foreach ($f in $found) {
        $b = $f.Boards | Where-Object { $_.fqbn -like 'arduino:renesas_uno:*' -or $_.fqbn -like 'arduino:avr:*' } | Select-Object -First 1
        if ($b) { return [pscustomobject]@{ Port = $f.Port; Fqbn = $b.fqbn; Name = $b.name } }
    }
    $usb = @($found | Where-Object { $_.Label -match 'USB' })
    if ($usb.Count -eq 1) { return [pscustomobject]@{ Port = $usb[0].Port; Fqbn = $DefaultFqbn; Name = 'Arduino board' } }
    return $null
}

function Open-InBrowser([string]$file) {
    $uri = (New-Object System.Uri $file).AbsoluteUri
    foreach ($b in @('chrome', 'msedge')) {
        try { Start-Process $b -ArgumentList $uri -ErrorAction Stop; return $b } catch { }
    }
    Start-Process $file
    return 'your default browser'
}
