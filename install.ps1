<#
.SYNOPSIS
    Installs DinoDedupe (the `dinodedupe` command) on Windows.

.DESCRIPTION
    Installs uv if it is missing, then installs DinoDedupe from this folder with
    exactly the package versions in uv.lock, in its own environment. uv also provides
    Python 3.12, so Python doesn't need to be installed first. No admin rights needed.

    With an NVIDIA graphics card you are asked whether to install the GPU version of
    PyTorch (about 2.5 GB, much faster) or the CPU version (about 200 MB).
    Run the installer again with -Gpu or -Cpu to switch later.

.PARAMETER Gpu
    Install the GPU (NVIDIA CUDA) version of PyTorch without asking.

.PARAMETER Cpu
    Install the CPU version of PyTorch without asking.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File install.ps1
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File install.ps1 -Cpu
#>
param([switch]$Gpu, [switch]$Cpu)

$ErrorActionPreference = "Stop"
$Repo = $PSScriptRoot
$MinUv = [version]"0.13.0"   # first uv version tested with --torch-backend for tool installs

function Stop-Install([string]$Message) {
    Write-Host "ERROR: $Message" -ForegroundColor Red
    exit 1
}

# Native programs don't stop the script when they fail, so check their exit code.
function Assert-Success([string]$What) {
    if ($LASTEXITCODE -ne 0) { Stop-Install "$What failed (exit code $LASTEXITCODE)." }
}

if ($Gpu -and $Cpu) { Stop-Install "Choose either -Gpu or -Cpu, not both." }
if (-not (Test-Path (Join-Path $Repo "uv.lock"))) {
    Stop-Install "uv.lock not found next to install.ps1. Run the installer from the DinoDedupe folder."
}

# ----------------------------------------------------------------- 1. uv
$UvHome = Join-Path $env:USERPROFILE ".local\bin"        # where uv's own installer puts uv
if (-not (Get-Command uv -ErrorAction SilentlyContinue) -and (Test-Path (Join-Path $UvHome "uv.exe"))) {
    $env:Path = "$UvHome;$env:Path"                       # installed before, but this window doesn't know yet
}
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv, the program that installs DinoDedupe and its Python..."
    Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
    $env:Path = "$UvHome;$env:Path"
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { Stop-Install "uv could not be installed." }
}
$UvVersion = [version]((uv --version) -split " ")[1]
if ($UvVersion -lt $MinUv) {
    Stop-Install "uv $UvVersion is too old (need $MinUv or newer). Update it with: uv self update"
}
Write-Host "Using uv $UvVersion."

# ----------------------------------------------------------------- 2. GPU or CPU version of PyTorch
$HasNvidia = $false
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    $null = & nvidia-smi -L                               # lists the cards; fails without a working driver
    $HasNvidia = ($LASTEXITCODE -eq 0)
}

if ($Gpu) {
    $UseGpu = $true
    if (-not $HasNvidia) { Write-Host "WARNING: no NVIDIA graphics card found; installing the GPU version anyway." -ForegroundColor Yellow }
} elseif ($Cpu) {
    $UseGpu = $false
} elseif ($HasNvidia) {
    Write-Host "An NVIDIA graphics card was found."
    do {
        $Answer = (Read-Host "Install the GPU version (about 2.5 GB, much faster) or the CPU version (about 200 MB)? [G/c]").Trim().ToLower()
    } until ($Answer -in @("", "g", "gpu", "c", "cpu"))
    $UseGpu = ($Answer -in @("", "g", "gpu"))
} else {
    Write-Host "No NVIDIA graphics card found: installing the CPU version."
    $UseGpu = $false
}
# "auto" picks the CUDA build that matches the installed NVIDIA driver.
$Backend = if ($UseGpu) { "auto" } else { "cpu" }

# ----------------------------------------------------------------- 3. install with the locked versions
# uv tool install reads only pyproject.toml, so the exact versions from uv.lock are
# passed as constraints.
$Constraints = Join-Path ([IO.Path]::GetTempPath()) "dinodedupe-constraints.txt"
uv export --project $Repo --frozen --no-hashes --no-dev --no-emit-project --quiet -o $Constraints
Assert-Success "Reading the versions from uv.lock"

Write-Host "Installing DinoDedupe ($(if ($UseGpu) { 'GPU' } else { 'CPU' }) version). This can take a few minutes..."
uv tool install --python 3.12 --torch-backend $Backend --constraints $Constraints --reinstall $Repo
$InstallExit = $LASTEXITCODE
Remove-Item $Constraints -ErrorAction SilentlyContinue
if ($InstallExit -ne 0) { Stop-Install "Installing DinoDedupe failed (exit code $InstallExit)." }

# ----------------------------------------------------------------- 4. make `dinodedupe` available
$ToolBin = (uv tool dir --bin).Trim()
uv tool update-shell --quiet                             # adds $ToolBin to your PATH for new windows
if (($env:Path -split ";") -notcontains $ToolBin) { $env:Path = "$ToolBin;$env:Path" }
$Exe = Join-Path $ToolBin "dinodedupe.exe"

# ----------------------------------------------------------------- 5. check the install
# Save the whole output first: piping into Select-Object -First stops dinodedupe early (exit code -1).
$VersionLines = & $Exe --version
Assert-Success "Running dinodedupe"
$Version = $VersionLines | Where-Object { $_ -like "dinodedupe *" } | Select-Object -First 1
$StatusLines = & $Exe status
$DeviceLine = $StatusLines | Where-Object { $_ -like "Embedding device*" } | Select-Object -First 1
Write-Host ""
Write-Host "Installed: $Version"
Write-Host ""
Write-Host $DeviceLine
if ($UseGpu -and $DeviceLine -match "CPU") {
    Write-Host ""
    Write-Host "WARNING: the GPU version is installed, but the graphics card can't be used, so DinoDedupe" -ForegroundColor Yellow
    Write-Host "will run on the CPU. Update the NVIDIA driver, or install the CPU version: install.ps1 -Cpu" -ForegroundColor Yellow
}

# ----------------------------------------------------------------- 6. next steps
# Spacing like the program itself: one empty line between points, two between topics.
Write-Host ""
Write-Host ""
Write-Host "Done. If 'dinodedupe' is not found, open a new terminal window. A terminal inside an editor"
Write-Host "such as VS Code only finds it after the editor is closed completely and opened again."
Write-Host ""
Write-Host "Then run for example:"
Write-Host '    dinodedupe process "C:\Path\To\Your\Photos"'
Write-Host '    dinodedupe review'
Write-Host ""
Write-Host "Help on every command: dinodedupe --help"
Write-Host ""
Write-Host ""
Write-Host "Switch between the GPU and CPU version: run this installer again with -Gpu or -Cpu."
Write-Host ""
Write-Host "Uninstall: uv tool uninstall dinodedupe, then delete $env:LOCALAPPDATA\DinoDedupe"
Write-Host "(that folder holds the downloaded models and what DinoDedupe stored about your photo folders)."
Write-Host ""
