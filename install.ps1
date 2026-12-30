# ============================================================
#  TicketProfiler - Installer (PowerShell)
#
#  Verwendung:
#    irm https://raw.githubusercontent.com/michaelblaess/ticketprofiler-tui/main/install.ps1 | iex
#
#  Klont das Repository, erstellt ein venv und installiert alle Dependencies.
#  Voraussetzung: Python 3.12+ muss installiert sein (siehe requires-python).
#
#  Installiert nach: %LOCALAPPDATA%\ticketprofiler-tui\
#  Erstellt Wrapper:  %LOCALAPPDATA%\ticketprofiler-tui\bin\ticketprofiler-tui.cmd
# ============================================================

$ErrorActionPreference = "Stop"

$Repo = "michaelblaess/ticketprofiler-tui"
$InstallDir = Join-Path $env:LOCALAPPDATA "ticketprofiler-tui"
$BinDir = Join-Path $InstallDir "bin"
$Wrapper = Join-Path $BinDir "ticketprofiler-tui.cmd"

Write-Host ""
Write-Host "  +================================================+" -ForegroundColor Cyan
Write-Host "  |   TicketProfiler - Installer                    |" -ForegroundColor Cyan
Write-Host "  +================================================+" -ForegroundColor Cyan
Write-Host ""

# --- Python pruefen ---
$PythonCmd = $null
foreach ($cmd in @("python", "python3", "py")) {
    try {
        $ver = & $cmd --version 2>&1
        if ($ver -match "Python 3\.(\d+)") {
            $minor = [int]$Matches[1]
            if ($minor -ge 12) {
                $PythonCmd = $cmd
                Write-Host "  [OK] $ver gefunden ($cmd)" -ForegroundColor Green
                break
            }
        }
    } catch {}
}

if (-not $PythonCmd) {
    Write-Host "  [FEHLER] Python 3.12+ nicht gefunden!" -ForegroundColor Red
    Write-Host "  Bitte installieren: https://python.org"
    exit 1
}
Write-Host ""

# --- Neuestes Release ermitteln ---
Write-Host "  Suche neuestes Release..."
$ApiUrl = "https://api.github.com/repos/${Repo}/releases/latest"

try {
    $Release = Invoke-RestMethod -Uri $ApiUrl -UseBasicParsing
    $Version = $Release.tag_name
    $ZipUrl = $Release.zipball_url
    Write-Host "  [OK] Release: $Version" -ForegroundColor Green
} catch {
    Write-Host "  [WARNUNG] Kein Release gefunden, verwende main-Branch" -ForegroundColor Yellow
    $Version = "main"
    $ZipUrl = "https://github.com/${Repo}/archive/refs/heads/main.zip"
}
Write-Host ""

# --- Download ---
$TmpDir = Join-Path $env:TEMP "ticketprofiler-tui-install"
if (Test-Path $TmpDir) { Remove-Item -Recurse -Force $TmpDir }
New-Item -ItemType Directory -Path $TmpDir -Force | Out-Null
$TmpFile = Join-Path $TmpDir "source.zip"

Write-Host "  Lade Quellcode herunter..."
try {
    Invoke-WebRequest -Uri $ZipUrl -OutFile $TmpFile -UseBasicParsing
} catch {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    (New-Object System.Net.WebClient).DownloadFile($ZipUrl, $TmpFile)
}
Write-Host "  [OK] Download abgeschlossen" -ForegroundColor Green
Write-Host ""

# --- Entpacken ---
Write-Host "  Entpacke nach: $InstallDir"

if (Test-Path $InstallDir) {
    # Bestehende .venv und settings beibehalten
    $VenvBackup = $null
    $VenvPath = Join-Path $InstallDir ".venv"
    if (Test-Path $VenvPath) {
        $VenvBackup = Join-Path $env:TEMP "ticketprofiler-tui-venv-bak"
        if (Test-Path $VenvBackup) { Remove-Item -Recurse -Force $VenvBackup }
        Move-Item $VenvPath $VenvBackup
    }
    Remove-Item -Recurse -Force $InstallDir -Exclude ".venv"
}

New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
Expand-Archive -Path $TmpFile -DestinationPath $TmpDir -Force

# GitHub zipball hat einen Unterordner — Inhalt nach InstallDir verschieben
$SubDir = Get-ChildItem -Path $TmpDir -Directory | Where-Object { $_.Name -ne "source.zip" } | Select-Object -First 1
if ($SubDir) {
    Get-ChildItem -Path $SubDir.FullName | Move-Item -Destination $InstallDir -Force
}

# .venv wiederherstellen
if ($VenvBackup -and (Test-Path $VenvBackup)) {
    Move-Item $VenvBackup (Join-Path $InstallDir ".venv")
}

Remove-Item -Recurse -Force $TmpDir
Write-Host "  [OK] Entpackt" -ForegroundColor Green
Write-Host ""

# --- venv + Dependencies ---
$VenvPython = Join-Path $InstallDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "  Erstelle Python venv..."
    & $PythonCmd -m venv (Join-Path $InstallDir ".venv")
}

# pip.ini fuer Firmen-Proxys, die TLS aufbrechen
$PipIni = Join-Path $InstallDir ".venv\pip.ini"
if (-not (Test-Path $PipIni)) {
    Set-Content -Path $PipIni -Value "[global]`ntrusted-host = pypi.org pypi.python.org files.pythonhosted.org"
}

Write-Host "  Installiere Dependencies..."
& $VenvPython -m pip install --upgrade pip --quiet 2>$null
& (Join-Path $InstallDir ".venv\Scripts\pip.exe") install -e $InstallDir --quiet 2>$null
Write-Host "  [OK] Dependencies installiert" -ForegroundColor Green
Write-Host ""

# --- Wrapper erstellen ---
New-Item -ItemType Directory -Path $BinDir -Force | Out-Null

$WrapperContent = @"
@echo off
REM TicketProfiler - Wrapper (automatisch generiert)
"$(Join-Path $InstallDir '.venv\Scripts\python.exe')" -m ticketprofiler_tui %*
"@
Set-Content -Path $Wrapper -Value $WrapperContent -Encoding ASCII
Write-Host "  [OK] Wrapper erstellt" -ForegroundColor Green

# --- PATH pruefen ---
$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($UserPath -notlike "*$BinDir*") {
    Write-Host ""
    Write-Host "  Fuege zum PATH hinzu: $BinDir" -ForegroundColor Yellow
    [Environment]::SetEnvironmentVariable("Path", "$BinDir;$UserPath", "User")
    $env:Path = "$BinDir;$env:Path"
    Write-Host "  [OK] PATH aktualisiert" -ForegroundColor Green
}

# --- Fertig ---
Write-Host ""
Write-Host "  +================================================+" -ForegroundColor Green
Write-Host "  |   Installation abgeschlossen! ($Version)" -ForegroundColor Green
Write-Host "  +================================================+" -ForegroundColor Green
Write-Host ""
Write-Host "  Starten mit:"
Write-Host "    ticketprofiler-tui" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Beim ersten Start [S] druecken fuer Settings."
Write-Host ""
Write-Host "  Aktualisieren:"
Write-Host "    Installer erneut ausfuehren." -ForegroundColor Gray
Write-Host ""
Write-Host "  Deinstallieren:" -ForegroundColor Gray
Write-Host "    Remove-Item -Recurse '$InstallDir'" -ForegroundColor Gray
Write-Host ""
Write-Host "  HINWEIS: Oeffne ein neues Terminal, damit der PATH wirkt." -ForegroundColor Yellow
Write-Host ""
