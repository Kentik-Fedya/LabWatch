# LabWatch managed Windows pilot. Run ONLY as an authorized elevated IT administrator.
# Installs a conventional, visible-to-administrators scheduled task. No security bypass.
[CmdletBinding()]
param(
    [ValidateSet('Install','Status','Start','Stop','RenewToken','Remove')][string]$Mode = 'Install',
    [string]$PythonExe,
    [string]$Server,
    [string]$Device,
    [string]$CaFile,
    [switch]$EnableRemediation
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Administrator elevation required. Student accounts cannot install or change LabWatch.'
}
$root = Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'LabWatchAgent'
$taskName = 'LabWatchAgent'
$config = Join-Path $root 'agent-config.json'
$cache = Join-Path $root 'cache'
$adminSid = New-Object Security.Principal.SecurityIdentifier('S-1-5-32-544')
$systemSid = New-Object Security.Principal.SecurityIdentifier('S-1-5-18')
$serviceSid = New-Object Security.Principal.SecurityIdentifier('S-1-5-19')

function Assert-PlainPath([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Reparse points are not allowed.' }
    return $item
}
function Protect-Directory([string]$Path,[bool]$ServiceWrite) {
    $null = Assert-PlainPath $Path
    $acl = New-Object Security.AccessControl.DirectorySecurity
    $acl.SetAccessRuleProtection($true,$false)
    $acl.SetOwner($adminSid)
    $inherit = [Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit'
    $prop = [Security.AccessControl.PropagationFlags]::None
    foreach ($sid in @($adminSid,$systemSid)) {
        $rule = New-Object Security.AccessControl.FileSystemAccessRule($sid,'FullControl',$inherit,$prop,'Allow')
        $acl.AddAccessRule($rule)
    }
    $rights = if ($ServiceWrite) { 'Modify' } else { 'ReadAndExecute' }
    $rule = New-Object Security.AccessControl.FileSystemAccessRule($serviceSid,$rights,$inherit,$prop,'Allow')
    $acl.AddAccessRule($rule)
    Set-Acl -LiteralPath $Path -AclObject $acl
    if (-not (Get-Acl -LiteralPath $Path).AreAccessRulesProtected) { throw 'Could not protect ACL.' }
}
function Read-DeviceToken {
    $secure = Read-Host 'Device token from the staff panel (hidden)' -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { $value = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr); $secure.Dispose() }
    if ($value -notmatch '^[A-Za-z0-9_-]{32,100}$') { throw 'Invalid device token.' }
    return $value
}
function Write-Config($Object) {
    $tmp = Join-Path $root ('config-' + [Guid]::NewGuid().ToString('N') + '.tmp')
    try {
        $json = ConvertTo-Json -InputObject $Object -Compress
        [IO.File]::WriteAllText($tmp,$json,(New-Object Text.UTF8Encoding($false)))
        Move-Item -LiteralPath $tmp -Destination $config -Force
    } finally { if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Force } }
}
function Assert-Installed {
    $task = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction Stop
    $null = Assert-PlainPath $root
    $null = Assert-PlainPath $config
    if (-not (Get-Acl -LiteralPath $root).AreAccessRulesProtected) { throw 'Installation ACL not protected; contact IT.' }
    return $task
}
function Stop-AgentTask {
    Disable-ScheduledTask -TaskName $taskName -TaskPath '\' | Out-Null
    Stop-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
}
if ($Mode -ne 'Install') {
    $null = Assert-Installed
    switch ($Mode) {
        'Status' {
            Get-ScheduledTask -TaskName $taskName -TaskPath '\' | Select-Object TaskName,State
            Get-ScheduledTaskInfo -TaskName $taskName -TaskPath '\' | Select-Object LastRunTime,LastTaskResult
        }
        'Stop' { Stop-AgentTask; Write-Host 'Agent stopped and disabled.' }
        'Start' {
            Enable-ScheduledTask -TaskName $taskName -TaskPath '\' | Out-Null
            Start-ScheduledTask -TaskName $taskName -TaskPath '\'
        }
        'RenewToken' {
            $settings = Get-Content -LiteralPath $config -Raw | ConvertFrom-Json
            $newToken = Read-DeviceToken
            Stop-AgentTask
            $settings.token = $newToken
            Write-Config $settings
            Enable-ScheduledTask -TaskName $taskName -TaskPath '\' | Out-Null
            Start-ScheduledTask -TaskName $taskName -TaskPath '\'
            Write-Host 'Token replaced. Check the new telemetry on the staff panel.'
        }
        'Remove' {
            Stop-AgentTask
            Unregister-ScheduledTask -TaskName $taskName -TaskPath '\' -Confirm:$false
            # Remove only our own credential. Leave protected code/cache for manual IT review.
            Remove-Item -LiteralPath $config -Force
            Write-Host ('Task removed, local token deleted. Revoke/rotate its server token. IT may inspect and delete: ' + $root)
        }
    }
    return
}
if ((Test-Path -LiteralPath $root) -or (Get-ScheduledTask -TaskPath '\' -TaskName $taskName -ErrorAction SilentlyContinue)) {
    throw 'Existing LabWatch installation. Use Status/RenewToken or Remove; IT must review/remove the old installation directory before reinstall.'
}
if (-not $PythonExe) {
    $found = @(Get-ChildItem -Path (Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'Python*\python.exe') -File -ErrorAction SilentlyContinue)
    if ($found.Count -ne 1) { throw 'Install trusted machine-wide Python 3.11+ in Program Files, or specify -PythonExe with its absolute path.' }
    $PythonExe = $found[0].FullName
}
$PythonExe = (Assert-PlainPath $PythonExe).FullName
$pf = ([Environment]::GetFolderPath('ProgramFiles')).TrimEnd('\') + '\'
if (-not $PythonExe.StartsWith($pf,[StringComparison]::OrdinalIgnoreCase) -or (Split-Path -Leaf $PythonExe) -ne 'python.exe') {
    throw 'Use an IT-installed machine-wide Python executable under Program Files; never a student profile or PATH executable.'
}
$cursor = Split-Path -Parent $PythonExe
while ($cursor.StartsWith($pf,[StringComparison]::OrdinalIgnoreCase)) {
    $null = Assert-PlainPath $cursor
    $cursor = Split-Path -Parent $cursor
}
& $PythonExe -I -S -B -c "import sys; assert sys.version_info >= (3,11)"
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11+ required.' }
$source = Join-Path $PSScriptRoot 'agent.py'
if (-not (Test-Path -LiteralPath $source)) { $source = Join-Path (Split-Path -Parent $PSScriptRoot) 'agent.py' }
$null = Assert-PlainPath $source
if (-not $Server) { $Server = Read-Host 'HTTPS address of the agent gateway (e.g. https://labwatch.school.example:8443)' }
if (-not $Device) { $Device = Read-Host 'Registered device ID' }
$Device = $Device.Trim().ToUpperInvariant()
if ($Device -notmatch '^[A-Z0-9][A-Z0-9_-]{0,31}$') { throw 'Invalid device ID.' }
$uri = [Uri]$Server
if (-not $uri.IsAbsoluteUri -or $uri.Scheme -ne 'https' -or $uri.UserInfo -or $uri.Query -or $uri.Fragment -or $uri.AbsolutePath -ne '/') { throw 'Agent gateway must use a verified HTTPS origin, without credentials or URL path.' }
if ($CaFile) { $null = Assert-PlainPath $CaFile }
Write-Host ('Token will be sent only to: ' + $uri.Host)
$token = Read-DeviceToken
# Create a new fixed directory under protected Program Files; never trust pre-created paths.
$created = $false
$registered = $false
try {
    New-Item -ItemType Directory -Path $root | Out-Null
    $created = $true
    Protect-Directory $root $false
    New-Item -ItemType Directory -Path $cache | Out-Null
    Protect-Directory $cache $true
    Copy-Item -LiteralPath $source -Destination (Join-Path $root 'agent.py')
    if ($CaFile) { Copy-Item -LiteralPath $CaFile -Destination (Join-Path $root 'server-ca.pem') }
    $settings = @{ device=$Device; server=$Server.TrimEnd('/'); token=$token; remediation_enabled=[bool]$EnableRemediation; custom_ca=[bool]$CaFile }
    Write-Config $settings
    $arg = '-I -S -B -X utf8 "' + (Join-Path $root 'agent.py') + '" --managed-config "' + $config + '"'
    $action = New-ScheduledTaskAction -Execute $PythonExe -Argument $arg -WorkingDirectory $root
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $p = New-ScheduledTaskPrincipal -UserId 'LOCALSERVICE' -LogonType ServiceAccount -RunLevel Limited
    $opts = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $taskName -TaskPath '\' -Action $action -Trigger $trigger -Principal $p -Settings $opts -Description 'LabWatch school device health agent (authorized IT pilot; no user activity tracking)' | Out-Null
    $registered = $true
    # Assign task ACL through supported Task Scheduler COM API.
    $scheduler = New-Object -ComObject 'Schedule.Service'
    $scheduler.Connect()
    $registeredTask = $scheduler.GetFolder('\').GetTask($taskName)
    $registeredTask.SetSecurityDescriptor('D:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;GRGX;;;LS)',0x10)
    Start-ScheduledTask -TaskName $taskName -TaskPath '\'
    Write-Host 'Agent task registered under LocalService. Check incoming telemetry in the staff panel; task is not hidden from IT.'
} catch {
    if ($registered) {
        Stop-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $taskName -TaskPath '\' -Confirm:$false -ErrorAction SilentlyContinue
    }
    if ($created -and -not (Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue)) {
        # Only remove files we just created in our fixed protected directory, never recurse.
        foreach ($file in @($config,(Join-Path $root 'agent.py'),(Join-Path $root 'server-ca.pem'),(Join-Path $cache 'agent-cache.json'))) {
            if (Test-Path -LiteralPath $file -PathType Leaf) { Remove-Item -LiteralPath $file -Force -ErrorAction SilentlyContinue }
        }
        try { [IO.Directory]::Delete($cache,$false) } catch {}
        try { [IO.Directory]::Delete($root,$false) } catch {}
    }
    throw 'Installation failed. Check administrator rights, Python path, task status and school PowerShell policy. Partial files are cleaned if safe; IT must inspect any remainder. No secrets printed.'
}
