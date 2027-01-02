param(
    [string]$Database = (Join-Path $env:USERPROFILE "Documents\CRE-Research\Active-Metamaterials\active_metamaterials.sqlite3"),
    [switch]$SkipTests
)

$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $false
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot
try {
    Write-Host "=== Crystalline Research Engine: local checks ===" -ForegroundColor Cyan
    Write-Host "Repository: $RepoRoot"
    Write-Host "Database:   $Database"

    if (-not $SkipTests) {
        Write-Host ""
        Write-Host "=== Full automated test suite ===" -ForegroundColor Cyan
        & py -m pytest -q
        if ($LASTEXITCODE -ne 0) {
            throw "Pytest failed with exit code $LASTEXITCODE"
        }
    }

    $ReportPath = Join-Path (Split-Path -Parent $Database) "research_corpus_audit.json"
    Write-Host ""
    Write-Host "=== Research corpus audit (read-only) ===" -ForegroundColor Cyan
    & py -m cre.corpus_audit --db $Database --json-output $ReportPath
    if ($LASTEXITCODE -ne 0) {
        throw "Corpus audit reported a problem (exit code $LASTEXITCODE)"
    }

    Write-Host ""
    Write-Host "Audit report saved to: $ReportPath" -ForegroundColor Green
    Write-Host "Automated tests and database integrity checks passed." -ForegroundColor Green
    Write-Host "Review overall_status and quality_flags in the audit report before model extraction." -ForegroundColor Yellow
}
finally {
    Pop-Location
}
