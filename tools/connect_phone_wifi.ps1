# Bind VisionNav backend to the current Wi-Fi IP and refresh the phone APK.
# Usage (from repo root, PowerShell):
#   .\tools\connect_phone_wifi.ps1
#   .\tools\connect_phone_wifi.ps1 -SkipApk
#   .\tools\connect_phone_wifi.ps1 -Ip 192.168.1.50

param(
    [string]$Ip = "",
    [switch]$SkipApk,
    [switch]$ClearSettings,
    [string]$DeviceId = "169c2de9",
    [string]$OrsApiKey = $env:ORS_API_KEY,
    [string]$VisionnavApiKey = $env:VISIONNAV_API_KEY
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

function Get-WifiIpv4 {
    $wifi = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object {
            $_.IPAddress -notlike "127.*" -and
            $_.IPAddress -notlike "169.254.*" -and
            $_.InterfaceAlias -match "Wi-?Fi|WLAN"
        } |
        Select-Object -First 1
    if ($wifi) { return $wifi.IPAddress }

    # Fallback: first private LAN address that is not WSL/APIPA
    $lan = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object {
            $_.IPAddress -match "^(192\.168\.|10\.|172\.(1[6-9]|2[0-9]|3[0-1])\.)" -and
            $_.InterfaceAlias -notmatch "WSL|vEthernet|Loopback|Bluetooth"
        } |
        Select-Object -First 1
    if ($lan) { return $lan.IPAddress }
    return $null
}

if (-not $Ip) {
    $Ip = Get-WifiIpv4
}
if (-not $Ip) {
    throw "No Wi-Fi / LAN IPv4 found. Connect to Wi-Fi first, then re-run."
}

$ApiUrl = "http://${Ip}:8000"
Write-Host "PC Wi-Fi IP: $Ip"
Write-Host "Backend URL: $ApiUrl"

# Ensure Docker is up
docker info 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    $dockerExe = "$env:LOCALAPPDATA\Programs\DockerDesktop\Docker Desktop.exe"
    if (Test-Path $dockerExe) {
        Write-Host "Starting Docker Desktop..."
        Start-Process $dockerExe
        $deadline = (Get-Date).AddMinutes(3)
        do {
            Start-Sleep -Seconds 5
            docker info 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) { break }
            Write-Host "waiting for Docker..."
        } while ((Get-Date) -lt $deadline)
    }
    docker info 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Docker is not ready." }
}

Write-Host "Recreating visionnav_wifi on 0.0.0.0:8000 (reachable at $ApiUrl)..."
docker stop visionnav_wifi 2>$null | Out-Null
docker rm visionnav_wifi 2>$null | Out-Null

docker run -d `
  --name visionnav_wifi `
  --restart unless-stopped `
  --cpus=8 `
  -p 8000:8000 `
  -e VISIONNAV_ENV=development `
  -e DEPTH_ANYTHING_ENVIRONMENT=indoor `
  -e DETECTION_CONF=0.15 `
  -e PORT=8000 `
  -e WEIGHTS_ROOT=/opt/visionnav-weights `
  -e HF_HOME=/app/cache/huggingface `
  -e TORCH_HOME=/app/cache/torch `
  -e EASYOCR_MODULE_PATH=/app/cache/easyocr `
  -v visionnav_wifi_cache:/app/cache `
  -v visionnav_wifi_config:/app/config `
  -v visionnav_wifi_runs:/app/runs `
  -v "${ProjectRoot}/pipeline/config.py:/app/pipeline/config.py:ro" `
  -v "${ProjectRoot}/pipeline/bus_route/identifier.py:/app/pipeline/bus_route/identifier.py:ro" `
  -v "${ProjectRoot}/pipeline/bus_route/fleet_appearance.py:/app/pipeline/bus_route/fleet_appearance.py:ro" `
  -v "${ProjectRoot}/pipeline/models.py:/app/pipeline/models.py:ro" `
  -v "${ProjectRoot}/main.py:/app/main.py:ro" `
  visionnav-backend:local `
  uvicorn main:app --host 0.0.0.0 --port 8000 --workers 1 | Out-Null

$deadline = (Get-Date).AddMinutes(3)
do {
    Start-Sleep -Seconds 5
    $health = docker inspect visionnav_wifi --format "{{.State.Health.Status}}" 2>$null
    Write-Host "health: $health"
    if ($health -eq "healthy") { break }
} while ((Get-Date) -lt $deadline)

try {
    $ready = (Invoke-WebRequest -Uri "$ApiUrl/ready" -UseBasicParsing -TimeoutSec 15).Content
    Write-Host "PC /ready => $ready"
} catch {
    throw "Backend not reachable at $ApiUrl/ready : $($_.Exception.Message)"
}

if (-not $SkipApk) {
    $env:JAVA_HOME = "D:\Android Studio\jbr"
    $env:ANDROID_HOME = "D:\AndroidSDK"
    $env:PATH = "C:\Users\ropri\develop\flutter-3.35.7\bin;D:\Android Studio\jbr\bin;D:\AndroidSDK\platform-tools;$env:PATH"

    Push-Location "$ProjectRoot\visionnav_app"
    try {
        Write-Host "Building APK with VISIONNAV_API_URL=$ApiUrl ..."
        $defines = @(
            "--dart-define=VISIONNAV_ENV=development",
            "--dart-define=VISIONNAV_API_URL=$ApiUrl"
        )
        if (-not [string]::IsNullOrWhiteSpace($VisionnavApiKey)) {
            $defines += "--dart-define=VISIONNAV_API_KEY=$VisionnavApiKey"
            Write-Host "Including backend API key from -VisionnavApiKey / env."
        }
        if (-not [string]::IsNullOrWhiteSpace($OrsApiKey)) {
            $defines += "--dart-define=ORS_API_KEY=$OrsApiKey"
            Write-Host "Including OpenRouteService key from -OrsApiKey / env."
        } else {
            Write-Host "ORS_API_KEY not set — walking routes need Settings key or -OrsApiKey."
        }
        flutter build apk --debug -t lib/main.dart @defines

        $apk = "$ProjectRoot\visionnav_app\build\app\outputs\flutter-apk\app-debug.apk"
        adb devices
        adb -s $DeviceId install -r $apk
        # Only wipe phone settings when explicitly requested (keeps ORS / API keys).
        if ($ClearSettings) {
            adb -s $DeviceId shell pm clear com.visionnav.visionnav_app | Out-Null
        }
        adb -s $DeviceId shell monkey -p com.visionnav.visionnav_app -c android.intent.category.LAUNCHER 1 | Out-Null

        Write-Host "Phone probe:"
        adb -s $DeviceId shell "curl -s -m 8 $ApiUrl/ready"
        Write-Host ""
    } finally {
        Pop-Location
    }
}

# Start / refresh LAN discovery beacon so the phone can auto-find this PC.
$py = Join-Path $ProjectRoot "venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
  Where-Object { $_.CommandLine -match "visionnav_lan_beacon.py" } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Process -FilePath $py -ArgumentList @(
  (Join-Path $ProjectRoot "tools\visionnav_lan_beacon.py"),
  "--port", "8000",
  "--beacon-port", "41234"
) -WindowStyle Minimized
Write-Host "LAN beacon started (UDP 41234)."

Write-Host ""
Write-Host "Done."
Write-Host "1) Phone and PC must be on the SAME Wi-Fi."
Write-Host "2) App default backend: $ApiUrl"
Write-Host "3) App also auto-finds the laptop (beacon + Wi-Fi scan)."
Write-Host "4) Settings -> Find Backend on Wi-Fi if needed."
Write-Host "5) Assistant launch: Hey Google, open Vision Nav app"
