param([string]$TaskName = 'ArtificialLife-LinDeng')
$ErrorActionPreference = 'Stop'
$task = Get-ScheduledTask -TaskName $TaskName
if ($task.Actions.Arguments -notlike '*artificial_life.daemon*') { throw 'Refusing to stop an unrelated task.' }
Disable-ScheduledTask -TaskName $TaskName | Out-Null
Stop-ScheduledTask -TaskName $TaskName
Write-Output 'Lifecycle task disabled and stopped. Memory files were preserved.'
