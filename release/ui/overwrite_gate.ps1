# Packaged gate: extracting again over a hand-edited translation asks first; Enter, Esc and the highlighted button keep it, the other
# button replaces it after saving a copy.  Light and dark.  Prints lines; any ABORT or False is a failure (release.py gate reads them).
param(
    [Parameter(Mandatory)][string]$App,        # a disposable installed copy
    [Parameter(Mandatory)][string]$Fixture,    # an invented Ren'Py project folder (its name must be "game")
    [Parameter(Mandatory)][string]$Evidence
)
$ev = $Evidence
New-Item -ItemType Directory -Force $ev | Out-Null
. (Join-Path $PSScriptRoot 'uilib.ps1')
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$outDir = "$App\data\output"
$csv = "$outDir\translation.csv"
function Hash($p) { if (Test-Path $p) { (Get-FileHash $p).Hash.Substring(0,16) } else { '(missing)' } }
function Copies { @(Get-ChildItem "$outDir\ban_sao_ban_dich\*\translation.csv" -ErrorAction SilentlyContinue) }
function Make-Package {
  Invoke-El (ById 'ExtractRunButton')
  if (-not (Wait-Until { Visible 'TranslateStartButton' } 300)) { throw 'translate page not reached' }
  Start-Sleep 3; Invoke-El (ById 'TranslateStartButton')
  if (-not (Wait-Until { Visible 'PatchBuildButton' } 420)) { throw 'patch page not reached' }
  Start-Sleep 4
}
function Hand-Edit { $rows = Import-Csv $csv -Encoding UTF8; $rows[1].translation = (U 'T{00F4}i s{1EED}a tay c{00E2}u n{00E0}y'); $rows | Export-Csv $csv -NoTypeInformation -Encoding UTF8 }
function Ask-Dialog { $h = Find-Hwnd '^L.y text l.i$'; if ($h -ne [IntPtr]::Zero) { return $AE::FromHandle($h) }; return $null }
function Open-Question { Invoke-El (ById 'ExtractRerunButton'); if (-not (Wait-Until { Ask-Dialog } 20)) { throw 'no question was asked' }; Start-Sleep 2; return (Ask-Dialog) }
function Buttons-Of($d) { ($d.FindAll('Descendants', (Cond $AE::ControlTypeProperty ([Windows.Automation.ControlType]::Button))) | ForEach-Object { $_.Current.Name }) -join ' | ' }
$keep = U 'Gi{1EEF} b{1EA3}n d{1ECB}ch'
$redo = U 'L{1EA5}y l{1EA1}i text'
try {
  foreach ($theme in 'light','dark') {
    "=== $theme"
    Start-App $App $theme 1.0
    Choose-Folder (ById 'ExtractRunButton') $Fixture
    Shot "after-choose-$theme"
    if (-not (Test-Path $csv)) { Make-Package; Hand-Edit; Invoke-El (NavButton (U 'L{1EA5}y text')); Start-Sleep 5 }
    $h = Hash $csv
    "before: sha=$h copies=$((Copies).Count)"
    foreach ($way in 'enter','escape') {
      $d = Open-Question
      "$way : buttons=[$(Buttons-Of $d)] focus=$(Focused)"
      if ($way -eq 'enter') { Shot "ask-$theme" $d; Keys '{ENTER}' } else { Keys '{ESC}' }
      Start-Sleep 4
      "$way : closed=$(-not (Ask-Dialog)) unchanged=$((Hash $csv) -eq $h)"
    }
    $d = Open-Question; Invoke-El (ByName $keep $d); Start-Sleep 4
    "keep button: unchanged=$((Hash $csv) -eq $h)"
    if ($theme -eq 'dark') {
      $d = Open-Question; Invoke-El (ByName $redo $d)
      if (-not (Wait-Until { Visible 'TranslateStartButton' } 300)) { throw 'extract did not finish' }
      Start-Sleep 4; $c = @(Copies)
      "redo button: changed=$((Hash $csv) -ne $h) copyEqualsOld=$((Hash $c[-1].FullName) -eq $h)"
    }
    Stop-App
  }
} catch { 'ABORT: ' + $_.Exception.Message + ' @ ' + $_.ScriptStackTrace }
if ($script:installDir) { Stop-App }
