[CmdletBinding()]
param(
    [Parameter()]
    [string]$WorkspacePath = $PSScriptRoot,

    [Parameter()]
    [switch]$Force
)

$ErrorActionPreference = "Stop"

$source = Join-Path $PSScriptRoot ".agents\skills\bscc-a-hpc-workflow"
if (-not (Test-Path -LiteralPath $WorkspacePath -PathType Container)) {
    throw "Workspace directory does not exist: $WorkspacePath"
}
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

New-Item -ItemType Directory -Path $destination -Force | Out-Null
# Do not delete the existing directory: preserve local job records and other
# generated files that are not part of the tracked Skill source.
Get-ChildItem -LiteralPath $source -Force |
    Copy-Item -Destination $destination -Recurse -Force

Write-Host "Installed bscc-a-hpc-workflow to:"
Write-Host "  $destination"
Write-Host ""
Write-Host "The installer only copied local Skill files. It did not modify SSH, contact BSCC, upload data, install software, or submit jobs."
