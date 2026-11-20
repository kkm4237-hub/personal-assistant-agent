# 개인비서 실행기: .\run.ps1 check | collect | push <file> | mark-run | setup-notion <URL>
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Push-Location $root
try {
    & "$root\.venv\Scripts\python.exe" -m pa @args
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $code
