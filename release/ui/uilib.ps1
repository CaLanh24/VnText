# UI Automation helpers for the packaged-app gates.  Input is only ever sent to the process under test; anything else aborts the script.
# Dot-source with $ev (screenshot folder) already set.
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing, System.Windows.Forms
Add-Type -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
public delegate bool EnumProc(IntPtr h, IntPtr l);
[DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc p, IntPtr l);
[DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, System.Text.StringBuilder s, int n);
[DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
[DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
[DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
[DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n);
[DllImport("user32.dll")] public static extern bool MoveWindow(IntPtr h, int x, int y, int w, int hh, bool r);
[DllImport("user32.dll")] public static extern IntPtr GetDlgItem(IntPtr h, int id);
[DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, string l);
[DllImport("user32.dll", EntryPoint="PostMessageW")] public static extern bool Post(IntPtr h, uint m, IntPtr w, IntPtr l);
'@ -Name W -Namespace Win
[Win.W]::SetProcessDPIAware() | Out-Null
$AE = [Windows.Automation.AutomationElement]
$ErrorActionPreference = 'Stop'
$script:appPid = 0
$script:installDir = ''
function U($s) { [regex]::Replace($s, '\{([0-9A-F]{4})\}', { param($m) [string][char][Convert]::ToInt32($m.Groups[1].Value, 16) }) }
function Cond($prop, $val) { New-Object Windows.Automation.PropertyCondition($prop, $val) }
function Get-Wins { $AE::RootElement.FindAll('Children', (Cond $AE::ProcessIdProperty ([int]$script:appPid))) }
function Get-Main { Get-Wins | Where-Object { $_.Current.Name -eq 'VNText Studio' } | Select-Object -First 1 }
function ById($id, $scope) { if (-not $scope) { $scope = Get-Main }; if (-not $scope) { return $null }; $scope.FindFirst('Descendants', (Cond $AE::AutomationIdProperty $id)) }
function ByName($name, $scope) { if (-not $scope) { $scope = Get-Main }; if (-not $scope) { return $null }; $scope.FindFirst('Descendants', (Cond $AE::NameProperty $name)) }
function NavButton($name) { (Get-Main).FindFirst('Descendants', (New-Object Windows.Automation.AndCondition((Cond $AE::NameProperty $name), (Cond $AE::ControlTypeProperty ([Windows.Automation.ControlType]::Button))))) }
function Invoke-El($e) { if (-not $e) { throw 'element not found' }; $e.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke() }
function Owner-Pid($h) { $p = [uint32]0; [Win.W]::GetWindowThreadProcessId($h, [ref]$p) | Out-Null; [int]$p }
function Assert-Foreground {
  if ($script:appPid -le 0) { throw 'SAFETY: no app under test; no keys sent' }
  if ((Owner-Pid ([Win.W]::GetForegroundWindow())) -ne $script:appPid) {
    $m = Get-Main; if ($m) { [Win.W]::SetForegroundWindow([IntPtr]$m.Current.NativeWindowHandle) | Out-Null; Start-Sleep -Milliseconds 400 }
    if ((Owner-Pid ([Win.W]::GetForegroundWindow())) -ne $script:appPid) { throw 'SAFETY: the app under test is not in the foreground; no keys sent' }
  }
}
function Keys($k) { Assert-Foreground; [System.Windows.Forms.SendKeys]::SendWait($k); Start-Sleep -Milliseconds 450 }
function Focused { $f = $AE::FocusedElement; $f.Current.Name + ' [' + $f.Current.AutomationId + ']' }
function Shot($name, $el) {
  if (-not $el) { $el = Get-Main }
  $r = $el.Current.BoundingRectangle
  $bmp = New-Object System.Drawing.Bitmap ([int]$r.Width), ([int]$r.Height)
  $g = [System.Drawing.Graphics]::FromImage($bmp); $g.CopyFromScreen([int]$r.X, [int]$r.Y, 0, 0, $bmp.Size); $g.Dispose()
  $bmp.Save("$ev\$name.png"); $bmp.Dispose()
}
function Find-Hwnd($re) {
  $script:hit = [IntPtr]::Zero
  $cb = [Win.W+EnumProc]{ param($h, $l)
    $p = 0; [Win.W]::GetWindowThreadProcessId($h, [ref]$p) | Out-Null
    if ($p -eq $script:appPid -and [Win.W]::IsWindowVisible($h)) { $sb = New-Object System.Text.StringBuilder 256; [Win.W]::GetWindowText($h, $sb, 256) | Out-Null; if ($sb.ToString() -match $re) { $script:hit = $h } }
    return $true }
  [Win.W]::EnumWindows($cb, [IntPtr]::Zero) | Out-Null
  $script:hit
}
function Wait-Until([scriptblock]$test, $secs) { $end = (Get-Date).AddSeconds($secs); while ((Get-Date) -lt $end) { if (& $test) { return $true }; Start-Sleep 2 }; return $false }
function Visible($id) { $e = ById $id; return [bool]($e -and -not $e.Current.IsOffscreen) }
function Start-App($installRoot, $theme, $scale, $pxWidth = 1583, $pxHeight = 1080) {
  $script:installDir = $installRoot
  $env:DOTNET_ROOT = "$installRoot\app\dotnet"; $env:DOTNET_ROOT_X64 = $env:DOTNET_ROOT
  New-Item -ItemType Directory -Force "$installRoot\data" | Out-Null
  $settings = [ordered]@{ Theme = $theme; UiScale = $scale; AutoCheckUpdates = $false; NotifyUpdates = $false; WindowLeft = 4; WindowTop = 4; WindowWidth = 1055; WindowHeight = 720 }
  [IO.File]::WriteAllText("$installRoot\data\wpf_settings.json", ($settings | ConvertTo-Json), (New-Object System.Text.UTF8Encoding $false))
  if (-not (Test-Path "$installRoot\data\resource-status.json")) { [IO.File]::WriteAllText("$installRoot\data\resource-status.json", '{"resources": []}') }
  Start-Process "$installRoot\VNText Studio.exe" -WorkingDirectory $installRoot | Out-Null
  $end = (Get-Date).AddSeconds(60)
  do {
    Start-Sleep 3
    $x = Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($installRoot, [StringComparison]::OrdinalIgnoreCase) -and $_.Name -eq 'VNText Studio.exe' } | Select-Object -First 1
    if ($x) { $script:appPid = [int]$x.ProcessId }
  } while ((-not (Get-Main)) -and (Get-Date) -lt $end)
  if ($script:appPid -le 0 -or -not (Get-Main)) { throw "SAFETY: the app did not start from $installRoot" }
  Start-Sleep 8
  $close = ByName (U '{0110}{00F3}ng')
  if ($close) { Invoke-El $close; Start-Sleep 1 }
  $m = Get-Main
  if ($m) { $h = [IntPtr]$m.Current.NativeWindowHandle; [Win.W]::ShowWindow($h, 9) | Out-Null; [Win.W]::MoveWindow($h, 4, 4, $pxWidth, $pxHeight, $true) | Out-Null; [Win.W]::SetForegroundWindow($h) | Out-Null; Start-Sleep 2 }
}
function Stop-App { Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($script:installDir, [StringComparison]::OrdinalIgnoreCase) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; Start-Sleep 2 }
# Fills the folder picker through its own controls (no typing into whatever window has the focus).
function Choose-Folder($button, $path) {
  Invoke-El $button
  if (-not (Wait-Until { (Find-Hwnd 'game$') -ne [IntPtr]::Zero } 20)) { throw 'folder picker not shown' }
  Start-Sleep 2; $h = Find-Hwnd 'game$'
  [Win.W]::SendMessage([Win.W]::GetDlgItem($h, 1152), 0x000C, [IntPtr]::Zero, $path) | Out-Null; Start-Sleep 1
  [Win.W]::Post([Win.W]::GetDlgItem($h, 1), 0x00F5, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null
  Start-Sleep 16
}
