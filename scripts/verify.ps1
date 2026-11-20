param([switch]$UnitOnly)

$ErrorActionPreference = 'Stop'
$workspaceDir = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$pythonExe = Join-Path $workspaceDir '.venv\Scripts\python.exe'
$receiptPath = Join-Path $workspaceDir 'experiments\results\verification.json'
$testPath = Join-Path $workspaceDir 'experiments\results\hardening-tests.xml'
$receipt = @{ status='running'; unit_only=[bool]$UnitOnly; started_utc=[DateTime]::UtcNow.ToString('o') }
Push-Location $workspaceDir
try {
    if (-not (Test-Path -LiteralPath $pythonExe)) { throw 'Project Python environment is missing; follow README setup.' }
    & $pythonExe -m pytest -q "--junitxml=$testPath"
    if ($LASTEXITCODE -ne 0) { throw 'Regression tests failed' }
    [xml]$testReport = Get-Content -LiteralPath $testPath -Raw
    $suite = $testReport.testsuites.testsuite
    $receipt.tests = @{ count=[int]$suite.tests; failures=[int]$suite.failures; errors=[int]$suite.errors; skipped=[int]$suite.skipped; seconds=[double]$suite.time }
    if (-not $UnitOnly) {
        & $pythonExe scripts/check_full_episode_scoring.py
        if ($LASTEXITCODE -ne 0) { throw 'Full-episode scoring or dataset registry verification failed' }
        & $pythonExe scripts/check_monitors.py
        if ($LASTEXITCODE -ne 0) { throw 'Frozen monitor artifact or complete-episode score verification failed' }
        & $pythonExe scripts/check_detection.py
        if ($LASTEXITCODE -ne 0) { throw 'Frozen M6 detector or metric reproduction failed' }
        $receipt.detector_artifacts = 'passed'
        & $pythonExe scripts/check_recovery.py
        if ($LASTEXITCODE -ne 0) { throw 'M7 recovery artifact/accounting verification failed' }
        $receipt.recovery_artifacts = 'passed'
        & $pythonExe scripts/check_recovery_rl.py
        if ($LASTEXITCODE -ne 0) { throw 'M8 selector training/artifact verification failed' }
        $receipt.selector_artifacts = 'passed'
        $portableWindowsPath = $workspaceDir.Replace('\', '/')
        $convertedPath = & wsl -d Ubuntu-22.04 --exec wslpath -a $portableWindowsPath
        if ($LASTEXITCODE -ne 0 -or -not $convertedPath) { throw 'Configured WSL workspace path is unavailable' }
        $wslWorkspace = "$convertedPath".Trim()
        & wsl -d Ubuntu-22.04 --exec bash "$wslWorkspace/scripts/run-wsl-python.sh" -u scripts/verify_replay_matrix.py --quick
        if ($LASTEXITCODE -ne 0) { throw 'Learned-policy/controller/snapshot smoke test failed' }
        & wsl -d Ubuntu-22.04 --exec bash "$wslWorkspace/scripts/run-wsl-python.sh" -u scripts/check_monitors.py --physics
        if ($LASTEXITCODE -ne 0) { throw 'Passive-monitor physics or restoration verification failed' }
        & wsl -d Ubuntu-22.04 --exec bash "$wslWorkspace/scripts/run-wsl-python.sh" -u scripts/check_detector_physics.py
        if ($LASTEXITCODE -ne 0) { throw 'M6 passive detector physics verification failed' }
        $receipt.detector_physics = 'passed'
        & wsl -d Ubuntu-22.04 --exec bash "$wslWorkspace/scripts/run-wsl-python.sh" -u scripts/check_recovery.py --physics
        if ($LASTEXITCODE -ne 0) { throw 'M7 physical recovery/snapshot verification failed' }
        $receipt.recovery_physics = 'passed'
        & wsl -d Ubuntu-22.04 --exec bash "$wslWorkspace/scripts/run-wsl-python.sh" -u scripts/check_recovery_rl.py --physics
        if ($LASTEXITCODE -ne 0) { throw 'M8 frozen selector physics reproduction failed' }
        $receipt.selector_physics = 'passed'
        $receipt.scoring = 'passed'
        $receipt.learned_policy_physics_smoke = 'passed'
        $receipt.monitor_artifacts = 'passed'
        $receipt.passive_monitor_physics_smoke = 'passed'
    } else {
        $receipt.scoring = 'not_run_unit_only'
        $receipt.learned_policy_physics_smoke = 'not_run_unit_only'
        $receipt.monitor_artifacts = 'not_run_unit_only'
        $receipt.passive_monitor_physics_smoke = 'not_run_unit_only'
    }
    $receipt.status = 'passed'
} catch {
    $receipt.status = 'failed'
    $receipt.error = $_.Exception.Message
    throw
} finally {
    $receipt.completed_utc = [DateTime]::UtcNow.ToString('o')
    $receipt | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $receiptPath -Encoding utf8
    Pop-Location
}
$receipt | ConvertTo-Json -Depth 8
