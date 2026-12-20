$ErrorActionPreference = "Stop"

$Tag = "__COMPASSX_TAG__"
$Repo = "compassx-platform/compassx"
$InstallDir = if ($env:COMPASSX_HOME) { $env:COMPASSX_HOME } else { Join-Path $HOME "compassx" }
$PackName = "compassx-$Tag-quickstart.zip"
$PackUrl = "https://github.com/$Repo/releases/download/$Tag/$PackName"
$WaitSeconds = 600

function Fail([string]$Message) {
    Write-Error $Message
    exit 1
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Fail "Docker is not installed. Install Docker Desktop, then rerun this command."
}

docker info 1>$null 2>$null
if ($LASTEXITCODE -ne 0) {
    Fail "Docker is not running. Start Docker Desktop, wait until it is ready, then rerun this command."
}

docker compose version 1>$null 2>$null
if ($LASTEXITCODE -ne 0) {
    Fail "Docker Compose v2 is required. Update Docker Desktop, then rerun this command."
}

$TempDir = Join-Path ([System.IO.Path]::GetTempPath()) ("compassx-pack-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $TempDir | Out-Null
$ZipPath = Join-Path $TempDir $PackName

try {
    Write-Host "Downloading CompassX $Tag starter pack..."
    try {
        Invoke-WebRequest -Uri $PackUrl -OutFile $ZipPath
    } catch {
        Fail "Could not download $PackName from $PackUrl."
    }

    New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
    Expand-Archive -Path $ZipPath -DestinationPath $InstallDir -Force
} finally {
    Remove-Item -Recurse -Force $TempDir -ErrorAction SilentlyContinue
}

Set-Location $InstallDir

Write-Host "Pulling CompassX images..."
docker compose pull
if ($LASTEXITCODE -ne 0) {
    Fail "Image pull failed. Check the image tag named above, then rerun this command."
}

Write-Host "Starting CompassX..."
docker compose up -d --wait --wait-timeout $WaitSeconds
if ($LASTEXITCODE -ne 0) {
    docker compose ps
    Fail "CompassX did not become healthy within $WaitSeconds seconds. Check: docker compose -f $InstallDir\docker-compose.yml logs"
}

try {
    Invoke-WebRequest -Uri "http://localhost:8000/healthcheck" -UseBasicParsing | Out-Null
} catch {
    Fail "Backend health check failed at http://localhost:8000/healthcheck."
}

try {
    Invoke-WebRequest -Uri "http://localhost:5173" -UseBasicParsing | Out-Null
} catch {
    Fail "UI check failed at http://localhost:5173."
}

Write-Host "CompassX is ready at http://localhost:5173"
Write-Host "Install folder: $InstallDir"
Write-Host "Stop: docker compose -f $InstallDir\docker-compose.yml down"
