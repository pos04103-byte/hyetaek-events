# 국내 PC에서 훑기 돌리기

경남·경북·대구 등 약 60개 기관 누리집은 해외(GitHub 서버) 접속을 막는다. 그래서 한국 PC 한 대가 매일 05:30에
`scripts/run_local_scan.ps1`을 돌려 후보를 채운다. GitHub 실행(05:40)과 결과가 합쳐지므로 PC가 꺼진 날도 문제없다.

## 새 PC에 설정 (예: 집 컴퓨터)

1. Python 3, Git, GitHub CLI(`gh auth login`)가 있어야 한다.
2. 저장소 받기: `git clone https://github.com/pos04103-byte/hyetaek-events`
3. 작업 등록 (PowerShell, 저장소 폴더에서):

```powershell
$s = (Resolve-Path scripts\run_local_scan.ps1).Path
$a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$s`""
$t = New-ScheduledTaskTrigger -Daily -At 5:30
$o = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Minutes 20)
Register-ScheduledTask -TaskName '응모의민족 설문훑기' -Action $a -Trigger $t -Settings $o -Force
```

4. 예전 PC의 작업은 지운다: `Unregister-ScheduledTask -TaskName '응모의민족 설문훑기' -Confirm:$false`
   (두 대가 같이 돌아도 결과는 합쳐지지만 커밋이 두 번 생긴다.)

실행 기록: `%LOCALAPPDATA%\eungmo-scan.log`
