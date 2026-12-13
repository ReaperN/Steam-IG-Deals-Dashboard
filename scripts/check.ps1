$ErrorActionPreference = "Stop"

python -m compileall -q main.py show_csv.py src scripts tests
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -m ruff format --check main.py show_csv.py src scripts tests
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -m ruff check main.py show_csv.py src scripts tests
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -m pyright
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -m pip_audit
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -m pytest
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
