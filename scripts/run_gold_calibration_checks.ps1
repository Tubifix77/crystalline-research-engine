param(
    [string]$Packet = (Join-Path $env:USERPROFILE "Documents\CRE-Research\Active-Metamaterials\gold_annotation_packet.json")
)

$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $false
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot
try {
    Write-Host "=== CRE human-gold calibration checks ===" -ForegroundColor Cyan
    Write-Host "Repository: $RepoRoot"
    Write-Host "Source inventory: $Packet"

    if (-not (Test-Path -LiteralPath $Packet -PathType Leaf)) {
        throw "Source inventory packet not found: $Packet. Export it with scripts/export_gold_annotation_packet.py first."
    }

    Write-Host ""
    Write-Host "=== Full automated test suite ===" -ForegroundColor Cyan
    & py -m pytest -q
    if ($LASTEXITCODE -ne 0) {
        throw "Pytest failed with exit code $LASTEXITCODE"
    }

    Write-Host ""
    Write-Host "=== Calibration provenance and exact-anchor validation (read-only) ===" -ForegroundColor Cyan
    & py scripts/validate_gold_calibration.py --packet $Packet --calibration evals/gold_calibration_batch.json
    if ($LASTEXITCODE -ne 0) {
        throw "Gold calibration validation failed with exit code $LASTEXITCODE"
    }

    Write-Host ""
    Write-Host "All automated tests and calibration source/offset checks passed." -ForegroundColor Green
    Write-Host "The questions and evidence anchors remain drafts; no gold labels or benchmark results were created." -ForegroundColor Yellow
}
finally {
    Pop-Location
}
