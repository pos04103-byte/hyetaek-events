# 한국 인터넷으로 설문·퀴즈 훑기를 돌리고 결과를 올린다 (Windows 작업 스케줄러가 매일 05:30에 실행).
# GitHub 서버(해외)에서는 막히는 지자체·공공기관 누리집을 여기서 채운다. 결과는 GitHub 실행분과 합쳐진다.
# 다른 PC로 옮길 때: 저장소를 받고 이 파일 위치 그대로 두면 된다. 등록 방법은 sources/LOCAL_SCAN.md 참고.

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$log = Join-Path $env:LOCALAPPDATA 'eungmo-scan.log'
Start-Transcript -Path $log -Append | Out-Null
try {
    Set-Location $repo
    git pull -q --rebase
    python -I scripts/scan_boards.py
    python -I scripts/fetch_membership.py
    python -I scripts/fetch_icons.py
    git add candidates.json sources/boards.json membership.json icons.json
    git diff --cached --quiet
    if ($LASTEXITCODE -ne 0) {
        git commit -q -m "설문·퀴즈 후보·멤버십 혜택 갱신 (국내 PC)"
        git pull -q --rebase
        git push -q
    }
} finally {
    Stop-Transcript | Out-Null
}
