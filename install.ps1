[CmdletBinding()]
param(
    [Parameter()]
    [string]$WorkspacePath = $PSScriptRoot,

    [Parameter()]
    [switch]$Force
)

$ErrorActionPreference = "Stop"

$source = Join-Path $PSScriptRoot ".agents\skills\bscc-a-hpc-workflow"
$workspace = (Resolve-Path -LiteralPath $WorkspacePath).Path
$destination = Join-Path $workspace ".agents\skills\bscc-a-hpc-workflow"

if (-not (Test-Path -LiteralPath $source -PathType Container)) {
    throw "Skill source directory was not found: $source"
}

# When this repository is itself the workspace, source and destination are identical.
$sourceFull = [System.IO.Path]::GetFullPath($source).TrimEnd('\')
$destinationFull = [System.IO.Path]::GetFullPath($destination).TrimEnd('\')
if ($sourceFull -ieq $destinationFull) {
    Write-Host "The Skill is already in the requested workspace:"
    Write-Host "  $destination"
    exit 0
}

if ((Test-Path -LiteralPath $destination) -and -not $Force) {
    throw "Skill already exists at '$destination'. Re-run with -Force to update its files."
}

$parent = Split-Path -Parent $destination
New-Item -ItemType Directory -Path $parent -Force | Out-Null

if (Test-Path -LiteralPath $destination) {
    Remove-Item -LiteralPath $destination -Recurse -Force
}
New-Item -ItemType Directory -Path $destination -Force | Out-Null
Copy-Item -Path (Join-Path $source "*") -Destination $destination -Recurse -Force

Write-Host "Installed bscc-a-hpc-workflow to:"
Write-Host "  $destination"
Write-Host ""
Write-Host "The installer only copied local Skill files. It did not modify SSH, contact BSCC, upload data, install software, or submit jobs."
