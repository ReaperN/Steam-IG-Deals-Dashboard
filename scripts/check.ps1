$ErrorActionPreference = "Stop"

python -m compileall -q main.py show_csv.py src scripts tests
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -m ruff format --check main.py show_csv.py src scripts tests
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -m ruff check main.py show_csv.py src scripts tests
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -m pyright
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$pythonMinor = python -c "import sys; print(sys.version_info.minor)"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if ([int]$pythonMinor -ge 11) {
    python -m pip_audit
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
    Write-Host "Skipping pip-audit; CI runs it under Python 3.13."
}

python -m pytest --cov=src --cov=scripts --cov-report=term-missing --cov-fail-under=75
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
