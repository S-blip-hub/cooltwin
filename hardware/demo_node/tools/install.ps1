# CoolTwin sensor demo - one-time software setup
. (Join-Path $PSScriptRoot 'common.ps1')
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }
$ProgressPreference = 'SilentlyContinue'

Say ''
Say '  CoolTwin sensor demo - one-time software setup' Cyan
Say '  ----------------------------------------------' Cyan
Say '  This downloads a few hundred MB from Arduino, so keep the internet on.'
Say '  It usually takes 10 to 20 minutes. Do not close this window.'
Say '  If Windows asks to install a driver or to allow changes, click Yes / Install.' Yellow
Say ''

# 1. Arduino command-line tool
Say '[1/5] Getting the Arduino tool...'
if (Test-Cli) {
    Ok 'already installed'
} else {
    New-Item -ItemType Directory -Force -Path $CliDir | Out-Null
    $zip = Join-Path $env:TEMP 'cooltwin_arduino-cli.zip'
    $got = $false
    try {
        Invoke-WebRequest -UseBasicParsing -Uri 'https://downloads.arduino.cc/arduino-cli/arduino-cli_latest_Windows_64bit.zip' -OutFile $zip -ErrorAction Stop
        $got = $true
    } catch {
        Say '   (first download source failed, trying Arduino on GitHub...)' DarkYellow
        try {
            $rel = Invoke-RestMethod -UseBasicParsing -Uri 'https://api.github.com/repos/arduino/arduino-cli/releases/latest' -Headers @{ 'User-Agent' = 'CoolTwin-setup' } -ErrorAction Stop
            $asset = $rel.assets | Where-Object { $_.name -like '*_Windows_64bit.zip' } | Select-Object -First 1
            if ($asset) {
                Invoke-WebRequest -UseBasicParsing -Uri $asset.browser_download_url -OutFile $zip -ErrorAction Stop
                $got = $true
            }
        } catch { }
    }
    if (-not $got) { Fail 'Could not download the Arduino tool. Check the internet connection and run this again.'; exit 1 }
    try { Expand-Archive -Path $zip -DestinationPath $CliDir -Force -ErrorAction Stop } catch { Fail 'Could not unpack the Arduino tool. Run this again.'; exit 1 }
    Remove-Item $zip -ErrorAction SilentlyContinue
    if (-not (Test-Cli)) { Fail 'The Arduino tool did not install. Run this again.'; exit 1 }
    Ok 'installed'
}
& $Cli config init --overwrite *> $null
& $Cli config set updater.enable_notification false *> $null

# 2. Board and library lists
Say '[2/5] Updating the lists of boards and libraries...'
& $Cli core update-index
if ($LASTEXITCODE -ne 0) { Fail 'Could not reach the Arduino servers. Check the internet and run this again.'; exit 1 }
& $Cli lib update-index
if ($LASTEXITCODE -ne 0) { Fail 'Could not reach the Arduino servers. Check the internet and run this again.'; exit 1 }
Ok 'lists updated'

# 3. UNO R4 board support (the large download)
Say '[3/5] Installing support for the Arduino UNO R4 (the big download, please wait)...'
& $Cli core install arduino:renesas_uno
if ($LASTEXITCODE -ne 0) { Fail 'The UNO R4 board support did not install. Run this again; it continues where it stopped.'; exit 1 }
Ok 'UNO R4 board support installed'

# 4. Sensor libraries
Say '[4/5] Installing the sensor libraries...'
& $Cli lib install 'DHT sensor library' 'Adafruit Unified Sensor' 'OneWire' 'DallasTemperature'
if ($LASTEXITCODE -ne 0) { Fail 'The sensor libraries did not install. Run this again.'; exit 1 }
Ok 'DHT sensor library, Adafruit Unified Sensor, OneWire, DallasTemperature'

# 5. Test build of the CoolTwin program (no board needed)
Say '[5/5] Test-building the CoolTwin program...'
& $Cli board list *> $null
& $Cli compile --fqbn $DefaultFqbn "$Sketch"
if ($LASTEXITCODE -ne 0) { Fail 'The test build failed. Send a photo of this window for help.'; exit 1 }
Ok 'the program builds for your board'

Say ''
Say '  ALL DONE. Everything is installed and works without internet from now on.' Green
Say '  Next: wire the sensors, plug the board into the laptop with the USB cable,' Green
Say '  then double-click  2 UPLOAD program to board' Green
Say ''
