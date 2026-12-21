# Use only the package reviewed and authorized by school IT.
$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Right-click Install-LabWatch.cmd and choose Run as administrator.'
}
$pf = [Environment]::GetFolderPath('ProgramFiles')
$python = @(Get-ChildItem -Path (Join-Path $pf 'Python*\python.exe') -File -ErrorAction SilentlyContinue)
if ($python.Count -eq 0) {
    throw 'Install Python 3.11+ from python.org for all users in Program Files, then run this installer again.'
}
& (Join-Path $PSScriptRoot 'install-agent.ps1')
