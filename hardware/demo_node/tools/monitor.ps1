# CoolTwin sensor demo - show the raw readings as text
. (Join-Path $PSScriptRoot 'common.ps1')
Say ''
Say '  CoolTwin sensor demo - raw readings' Cyan
Say '  -----------------------------------' Cyan
if (-not (Test-Cli)) { Fail 'The software is not installed yet. Double-click  1 INSTALL software - run once  first.'; exit 1 }
$b = Find-Board
if (-not $b) { Fail 'No Arduino found. Check the USB cable, then run this again.'; exit 1 }
Ok ("found " + $b.Name + " on " + $b.Port)
Say '  A new line should appear every 2 seconds, like  room_c:26.42,rh_pct:61.3,ceiling_c:27.06' Yellow
Say '  Close this window before opening the live display.' Yellow
Say ''
& $Cli monitor -p $b.Port -c baudrate=115200
