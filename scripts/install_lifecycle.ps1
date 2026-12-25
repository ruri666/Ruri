param(
    [ValidateSet('codex', 'api', 'dsh')][string]$Engine = 'codex',
    [string]$Root,
    [int]$Port,
    [string]$TaskName,
    [string]$ApiConfig,
    [string]$DshConfig
)
$ErrorActionPreference = 'Stop'
$projectPath = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$pythonPath = Join-Path $projectPath '.venv\Scripts\pythonw.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Install the project .venv first.' }
if (-not $Root) { $Root = switch ($Engine) { 'api' { 'D:\memory\standalone' } 'dsh' { 'D:\memory\dsh' } default { 'D:\memory' } } }
if (-not $Port) { $Port = switch ($Engine) { 'api' { 8769 } 'dsh' { 8770 } default { 8768 } } }
if (-not $TaskName) { $TaskName = switch ($Engine) { 'api' { 'ArtificialLife-LinDeng-API' } 'dsh' { 'ArtificialLife-LinDeng-DSH' } default { 'ArtificialLife-LinDeng' } } }
$arguments = '-m artificial_life.daemon --supervise --engine {0} --root "{1}" --port {2}' -f $Engine, $Root, $Port
if ($Engine -eq 'codex') {
    $codexPath = (Get-Command codex -ErrorAction Stop).Source
    $arguments += ' --codex "{0}"' -f $codexPath
} elseif ($Engine -eq 'api' -and $ApiConfig) {
    $configPath = (Resolve-Path -LiteralPath $ApiConfig).Path
    $arguments += ' --api-config "{0}"' -f $configPath
}
if ($Engine -eq 'dsh' -and $DshConfig) {
    $configPath = (Resolve-Path -LiteralPath $DshConfig).Path
    $arguments += ' --dsh-config "{0}"' -f $configPath
}
$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing -and ($existing.Actions.Execute -ne $pythonPath -or $existing.Actions.Arguments -notlike '*artificial_life.daemon*')) {
    throw 'Task name belongs to another application; refusing to replace it.'
}
$action = New-ScheduledTaskAction -Execute $pythonPath -Argument $arguments -WorkingDirectory $projectPath
$trigger = New-ScheduledTaskTrigger -AtLogOn -User ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name)
$principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description "Independent Artificial Life service; engine=$Engine, root=$Root, lifetime independent of chat/UI." -Force | Out-Null
Start-ScheduledTask -TaskName $TaskName
Get-ScheduledTask -TaskName $TaskName | Select-Object TaskName, State
