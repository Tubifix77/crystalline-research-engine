param(
    [string]$Database = (Join-Path $env:USERPROFILE "Documents\CRE-Research\Active-Metamaterials\active_metamaterials.sqlite3"),
    [switch]$SkipTests,
    [switch]$ValidateFrontiers,
    [switch]$DiagnoseFrontiers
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


    if ($ValidateFrontiers) {
        $ValidationDB = Join-Path (Split-Path -Parent $Database) "frontiers_v6_validation.sqlite3"
        $ValidationReport = Join-Path (Split-Path -Parent $Database) "frontiers_v6_validation.json"
        Write-Host ""
        Write-Host "=== Re-ingest Frontiers sources with extractor v6 (separate validation DB) ===" -ForegroundColor Cyan
        & py -m cre.research_cli --db $ValidationDB ingest `
            "https://www.frontiersin.org/journals/materials/articles/10.3389/fmats.2024.1361408/full" `
            "https://www.frontiersin.org/journals/materials/articles/10.3389/fmats.2023.1132585/full"
        if ($LASTEXITCODE -ne 0) {
            throw "Frontiers validation ingestion failed with exit code $LASTEXITCODE"
        }

        Write-Host ""
        Write-Host "=== Frontiers v6 extraction audit ===" -ForegroundColor Cyan
        & py -m cre.corpus_audit --db $ValidationDB --json-output $ValidationReport
        if ($LASTEXITCODE -ne 0) {
            throw "Frontiers v6 integrity audit failed with exit code $LASTEXITCODE"
        }
        Write-Host "Frontiers validation report saved to: $ValidationReport" -ForegroundColor Green
    }

    if ($DiagnoseFrontiers) {
        $ValidationDB = Join-Path (Split-Path -Parent $Database) "frontiers_v6_validation.sqlite3"
        $ValidationReport = Join-Path (Split-Path -Parent $Database) "frontiers_html_diagnostics.json"
        if (-not (Test-Path $ValidationDB)) {
            throw "Frontiers validation database not found: $ValidationDB. Run -ValidateFrontiers first."
        }
        Write-Host ""
        Write-Host "=== Diagnose existing Frontiers HTML extractions (read-only) ===" -ForegroundColor Cyan
        & py -m cre.corpus_audit --db $ValidationDB --json-output $ValidationReport
        if ($LASTEXITCODE -ne 0) {
            throw "Frontiers diagnostic audit reported an integrity problem (exit code $LASTEXITCODE)"
        }
        Write-Host "Frontiers HTML diagnostics saved to: $ValidationReport" -ForegroundColor Green
    }

    Write-Host ""
    Write-Host "Audit report saved to: $ReportPath" -ForegroundColor Green
    Write-Host "Automated tests and database integrity checks passed." -ForegroundColor Green
    Write-Host "Review overall_status and quality_flags in the audit report before model extraction." -ForegroundColor Yellow
}
finally {
    Pop-Location
}
