param([string]$PythonPath, [ValidateRange(1,65535)][int]$Port = 8765)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (!$PythonPath) {
    foreach ($candidate in @('.venv/Scripts/python.exe','data/python-runtime/tools/python.exe','python.exe')) {
        if (Get-Command $candidate -ErrorAction SilentlyContinue) {
            try {
                & $candidate -c 'import sys; sys.exit(sys.version_info < (3, 13))' 2>$null
                if ($LASTEXITCODE -eq 0) { $PythonPath = $candidate; break }
            } catch { continue }
        }
    }
}
if (!$PythonPath) { throw 'Install CPython 3.13 or pass its executable with -PythonPath.' }
& $PythonPath -m agent --port $Port
exit $LASTEXITCODE
