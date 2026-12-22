# Post-install smoke test. Does not install anything, elevate, change
# configuration, start/stop services or read pairing credentials.
param([int]$TimeoutSeconds = 120)
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem) {
    throw 'Windows x64 is required.'
}
$root = Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'LabWatchHealth'
$exe = Join-Path $root 'LabWatch.exe'
$marker = Join-Path $root 'cache\accepted.txt'
$service = Get-CimInstance -ClassName Win32_Service -Filter "Name='LabWatchHealth'"
if (-not $service) { throw 'LabWatchHealth is not installed.' }
if ($service.PathName.Trim('"') -ne $exe) { throw 'Unexpected service image path.' }
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Missing service executable.' }
if ($service.StartMode -ne 'Auto') { throw 'Automatic startup is not configured.' }
if ($service.StartName -notin @('NT AUTHORITY\LocalService','NT AUTHORITY\Local Service')) {
    throw 'Unexpected service account.'
}
if ($service.State -ne 'Running') { throw 'Service is not running. Check Windows system events.' }
Write-Output 'PASS registered service, startup mode, service account, path and running state'
# The service updates this marker after a successful telemetry acknowledgement.
# Wait for a new one so a successful run from yesterday cannot satisfy the test.
$start = [DateTime]::UtcNow
$until = $start.AddSeconds([Math]::Min(300,[Math]::Max(75,$TimeoutSeconds)))
do {
    if ((Get-Service -Name LabWatchHealth).Status -ne 'Running') { throw 'Service stopped during the test.' }
    if (Test-Path -LiteralPath $marker -PathType Leaf) {
        $at = (Get-Item -LiteralPath $marker).LastWriteTimeUtc
        if ($at -ge $start -and $at -le [DateTime]::UtcNow) {
            Write-Output 'PASS fresh server acknowledgement. Verify the device ID and timestamp in the dashboard.'
            return
        }
    }
    Start-Sleep -Seconds 2
} while ([DateTime]::UtcNow -lt $until)
throw 'No new acknowledgement. Check pause, revocation, network and the dashboard. Do not reinstall blindly.'
