# Runs the real updater on a disposable copy of the previous version and checks that user data survives.
# The copy gets what a used install has: a canary file, an old translation CSV, a stale extract lock and leftovers of a killed translation.
param(
    [Parameter(Mandatory)][string]$Install,
    [Parameter(Mandatory)][string]$Updates,
    [Parameter(Mandatory)][string]$Package,
    [Parameter(Mandatory)][string]$From,
    [Parameter(Mandatory)][string]$To,
    [Parameter(Mandatory)][string]$Work,      # the candidate folder (private app data for this test)
    [Parameter(Mandatory)][string]$Log,
    [Parameter(Mandatory)][string]$Owner,
    [Parameter(Mandatory)][string]$Repository
)
$ErrorActionPreference = 'Stop'
$work = Join-Path $Install '.update\work'
$updater = Join-Path $Install '.update\updater.exe'
$source = Join-Path $Install '.vntext-update-source.json'
if ((Get-Content "$Install\app\VERSION.txt" -Raw).Trim() -ne $From) { throw "update-test baseline must be $From" }
New-Item -ItemType Directory -Path $work, "$Install\data\output\.mt", "$Work\qa-local" -Force | Out-Null
$canary = "$Install\data\upgrade-check.txt"
$oldCsv = "$Install\data\output\translation.csv"
[IO.File]::WriteAllText($canary, "$From upgrade canary")
[IO.File]::WriteAllText("$Install\data\output\.vntext-extract.lock", '{"pid": 44372}')
[IO.File]::WriteAllText($oldCsv, "key,source_text,translation`nk1,Hello,Xin chao`n")
[IO.File]::WriteAllText("$Install\data\output\.mt\traceability.lock", '{"pid": 7844, "start": "1"}')
[IO.File]::WriteAllText("$Install\data\output\.mt\traceability.sqlite3-wal", 'x')
[IO.File]::WriteAllText("$Install\data\output\.mt\traceability.sqlite3-shm", 'x')
$canaryBefore = (Get-FileHash $canary).Hash
$csvBefore = (Get-FileHash $oldCsv).Hash
$feed = [ordered]@{ updates_root = $Updates; github_owner = $Owner; github_repository = $Repository; work_root = $work; backup_root = "$Install\.update\backup"; staging_root = "$Install\.update\staging"; updater_path = $updater; log_path = "$Install\.update\update.log"; fault_inject_after_first_replace = $false }
[IO.File]::WriteAllText($source, ($feed | ConvertTo-Json), (New-Object System.Text.UTF8Encoding $false))
$staged = Join-Path $work (Split-Path -Leaf $Package)
Copy-Item -LiteralPath $Package -Destination $staged
Copy-Item -LiteralPath "$Install\VNText Studio.exe" -Destination $updater
$env:VNTEXT_LOCALAPPDATA = "$Work\qa-local"
$env:DOTNET_ROOT = "$Install\app\dotnet"
$env:DOTNET_ROOT_X64 = $env:DOTNET_ROOT
$arguments = @('--apply-github-full-app-update', "`"$source`"", "`"$Install`"", '2147483647', '""', "`"$staged`"", (Get-FileHash $staged).Hash, $To)
$process = Start-Process -FilePath $updater -WorkingDirectory $Install -ArgumentList $arguments -PassThru
# The updater restarts the app as a child, so -Wait never returns: wait for its log line (bounded), then close only processes of this install.
$deadline = (Get-Date).AddSeconds(420); $done = $false
while ((Get-Date) -lt $deadline) {
  Start-Sleep -Seconds 3
  if ((Get-Content "$Install\.update\update.log" -ErrorAction SilentlyContinue) -match 'full-app update completed') { $done = $true; break }
  if ($process.HasExited -and $process.ExitCode -ne 0) { break }
}
Start-Sleep -Seconds 8
Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($Install, [StringComparison]::OrdinalIgnoreCase) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 2
Copy-Item "$Install\.update\update.log" $Log -ErrorAction SilentlyContinue
if (-not $done) { throw 'Updater did not report completion' }
if ((Get-FileHash $canary).Hash -ne $canaryBefore) { throw 'Data changed' }
if ((Get-FileHash $oldCsv).Hash -ne $csvBefore) { throw 'Old CSV changed by the update' }
if ((Get-Content "$Install\app\VERSION.txt" -Raw).Trim() -ne $To) { throw 'Wrong installed version' }
'update completed; user data unchanged'
exit 0
