# 개인비서 설치 / Personal Assistant setup
# Python 확인(없으면 설치) → 전용 공간(.venv) → 부품 설치 → 자체 점검 → 설정 파일(.env)
# Checks/installs Python → private environment (.venv) → packages → self-test → settings file (.env)
# install.bat을 더블클릭하면 실행된다. / Run by double-clicking install.bat.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

function Say($msg) { Write-Host "`n▶ $msg" -ForegroundColor Cyan }
function Ok($msg)  { Write-Host "  ✔ $msg" -ForegroundColor Green }
function Fail($msg) { Write-Host "`n✖ $msg" -ForegroundColor Red; exit 1 }

function Find-Python {
    # Prefer 3.12, then 3.11 / 3.13 / 3.10: the speech-to-text parts ship ready-made for these versions.
    foreach ($ver in "312", "311", "313", "310") {
        foreach ($c in @("$env:LOCALAPPDATA\Programs\Python\Python$ver\python.exe", "C:\Program Files\Python$ver\python.exe")) {
            if (Test-Path $c) { return $c }
        }
    }
    return $null
}

Write-Host "=== 개인비서 설치 / Personal Assistant setup ===" -ForegroundColor White
Write-Host "5~10분 걸려요. 창을 닫지 말고 기다려 주세요. / Takes 5-10 minutes. Please keep this window open."

Say "1/4 Python 확인 / Checking Python"
$py = Find-Python
if (-not $py) {
    Write-Host "  Python이 없어서 설치합니다 (python.org 공식) / Installing Python from python.org..."
    winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements --disable-interactivity
    $py = Find-Python
    if (-not $py) { Fail "Python 설치 실패: https://www.python.org/downloads/ 에서 3.12를 설치하고 다시 실행하세요. / Could not install Python: install 3.12 from python.org, then run install.bat again." }
}
Ok "Python: $py"

Say "2/4 전용 공간 만들기 / Creating the private environment (.venv)"
if (-not (Test-Path "$root\.venv\Scripts\python.exe")) {
    & $py -m venv "$root\.venv"
    if ($LASTEXITCODE -ne 0) { Fail "전용 공간을 만들지 못했어요. / Could not create .venv." }
    Ok "만들었어요 / created"
} else {
    Ok "이미 있어요 / already there"
}
$vpy = "$root\.venv\Scripts\python.exe"

Say "3/4 부품 설치 (가장 오래 걸려요) / Installing packages (the slow part)"
& $vpy -m pip install --upgrade pip --quiet --disable-pip-version-check
& $vpy -m pip install -r "$root\requirements.txt" --quiet --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { Fail "부품 설치 실패: 인터넷 연결을 확인하고 다시 실행하세요. / Package install failed: check the internet connection and run again." }
& $vpy "$root\tests\test_offline.py" | Out-Null
if ($LASTEXITCODE -ne 0) { Fail "설치는 됐지만 자체 점검에 실패했어요. / Installed, but the self-test failed." }
Ok "설치·자체 점검 통과 / installed and self-test passed"

Say "4/4 설정 파일 만들기 / Creating the settings file (.env)"
if (-not (Test-Path "$root\.env")) {
    Copy-Item "$root\.env.example" "$root\.env"
    Ok ".env 만들었어요 / created"
} else {
    Ok ".env가 이미 있어 그대로 뒀어요 / kept the existing one"
}

Write-Host "`n=== 설치 완료 / Done ===" -ForegroundColor Green
Write-Host "다음: Claude 앱에서 이 폴더를 열고 '설치해 줘'라고 하거나, README의 Notion 단계부터 하세요."
Write-Host "Next: open this folder in the Claude app and say 'set it up', or continue with the Notion step in the README."
