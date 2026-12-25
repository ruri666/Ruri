param(
    [ValidateSet('list','activate')][string]$Action,
    [long]$WindowId = 0
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class ChatWindows {
    public delegate bool WindowCallback(IntPtr hwnd, IntPtr context);
    [DllImport("user32.dll")] public static extern bool EnumWindows(WindowCallback callback, IntPtr context);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hwnd, out uint pid);
    [DllImport("user32.dll")] public static extern bool ShowWindowAsync(IntPtr hwnd, int command);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hwnd);
}
"@
$processes = @{}
Get-Process -Name QQ,WeChat,Weixin -ErrorAction SilentlyContinue | ForEach-Object { $processes[[uint32]$_.Id] = $_ }
$found = [System.Collections.Generic.List[object]]::new()
[void][ChatWindows]::EnumWindows({
    param($handle, $context)
    $processId = [uint32]0
    [void][ChatWindows]::GetWindowThreadProcessId($handle, [ref]$processId)
    $process = $processes[$processId]
    if ($process -and [ChatWindows]::IsWindowVisible($handle)) {
        $found.Add([ordered]@{
            id = $handle.ToInt64()
            app = $process.ProcessName + '.exe'
            main = ($process.MainWindowHandle -eq $handle)
            minimized = [ChatWindows]::IsIconic($handle)
        })
    }
    return $true
}, [IntPtr]::Zero)
$windows = @($found.ToArray() | Sort-Object -Property main -Descending)
if ($Action -eq 'list') {
    ConvertTo-Json -InputObject $windows -Compress
    exit
}
$selected = @($windows | Where-Object { $_.id -eq $WindowId })
if ($selected.Count -ne 1) { throw 'Chat window is no longer available.' }
if ($Action -eq 'activate') {
    $handle = [IntPtr]$WindowId
    if ([ChatWindows]::IsIconic($handle)) { [void][ChatWindows]::ShowWindowAsync($handle, 9) }
    [void][ChatWindows]::SetForegroundWindow($handle)
    'true'
    exit
}
