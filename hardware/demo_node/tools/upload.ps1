# CoolTwin sensor demo - upload the program to the board
. (Join-Path $PSScriptRoot 'common.ps1')
Say ''
Say '  CoolTwin sensor demo - upload the program' Cyan
Say '  -----------------------------------------' Cyan
Say '  Close the live display page and any Serial Monitor first.' Yellow
Say ''
if (-not (Test-Cli)) { Fail 'The software is not installed yet. Double-click  1 INSTALL software - run once  first.'; exit 1 }

Say 'Looking for your Arduino...'
$b = Find-Board
if (-not $b) {
    Fail 'No Arduino found. Check that the USB cable is pushed in at both ends and a light on the board is on. Try another USB port, then run this again.'
    exit 1
}
Ok ("found " + $b.Name + " on " + $b.Port)

Say 'Building and uploading the program (about 1 minute)...'
& $Cli compile --fqbn $b.Fqbn --upload -p $b.Port "$Sketch"
if ($LASTEXITCODE -ne 0) {
    Fail 'The upload did not finish. Close the live display page, press the small RESET button on the board twice quickly, then run this again.'
    exit 1
}
Say ''
Say '  PROGRAM UPLOADED.' Green
Say '  Next: double-click  3 OPEN live display  and press Connect sensor.' Green
Say ''
