# CoolTwin sensor demo - open the live display page in Chrome or Edge
. (Join-Path $PSScriptRoot 'common.ps1')
$used = Open-InBrowser $Page
Say ("Opened the live display in " + $used + ". Press Connect sensor, pick the Arduino port, then Connect.") Green
Say 'Press F11 for full screen.'
