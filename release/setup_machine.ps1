# One-command setup of a development/release machine after `git clone`.  Run `setup.cmd` in the repository root.
# Everything it creates stays under .dev-env (ignored by Git); the only system installs are the .NET 8 SDK and GitHub CLI through winget, when missing.
# Downloads are pinned in release/machine_pins.json and checked by hash.  Safe to run again: finished steps are skipped.
param(
    [switch]$SkipSystemInstall    # never call winget; report what is missing instead
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$Root = Split-Path -Parent $PSScriptRoot
$DevEnv = Join-Path $Root '.dev-env'
$Downloads = Join-Path $DevEnv 'cache\downloads'
$Pins = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'machine_pins.json') -Raw | ConvertFrom-Json
$Warnings = New-Object System.Collections.Generic.List[string]

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Done($text) { Write-Host "   OK  $text" -ForegroundColor Green }
function Warn($text) { Write-Host "   !!  $text" -ForegroundColor Yellow; $Warnings.Add($text) }
function Assert-Exit($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" } }

function Get-Pinned([string]$Url, [string]$Name, [string]$Algorithm, [string]$Hash) {
    New-Item -ItemType Directory -Force -Path $Downloads | Out-Null
    $target = Join-Path $Downloads $Name
    if (-not (Test-Path -LiteralPath $target) -or (Get-FileHash -LiteralPath $target -Algorithm $Algorithm).Hash -ne $Hash) {
        Write-Host "   tải $Url"
        Invoke-WebRequest -Uri $Url -OutFile $target -UseBasicParsing
    }
    $actual = (Get-FileHash -LiteralPath $target -Algorithm $Algorithm).Hash
    if ($actual -ne $Hash) { Remove-Item -LiteralPath $target -Force; throw "Hash mismatch for $Url ($Algorithm $actual)" }
    return $target
}

Step 'Máy'
if (-not [Environment]::Is64BitOperatingSystem) { throw 'Cần Windows x64.' }
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw 'Chưa có git trong PATH.' }
Done "Windows x64, $(git --version)"

Step '.NET 8 SDK (hệ thống) và GitHub CLI'
$SystemDotnet = Join-Path $env:ProgramFiles 'dotnet'
function Get-Net8Version {
    $shared = Join-Path $SystemDotnet 'shared\Microsoft.NETCore.App'
    if (-not (Test-Path -LiteralPath $shared)) { return $null }
    Get-ChildItem -LiteralPath $shared -Directory | Where-Object {
        $_.Name -match '^8\.' -and
        (Test-Path (Join-Path $SystemDotnet "shared\Microsoft.WindowsDesktop.App\$($_.Name)")) -and
        (Test-Path (Join-Path $SystemDotnet "packs\Microsoft.NETCore.App.Ref\$($_.Name)")) -and
        (Test-Path (Join-Path $SystemDotnet "packs\Microsoft.WindowsDesktop.App.Ref\$($_.Name)")) -and
        (Test-Path (Join-Path $SystemDotnet "packs\Microsoft.AspNetCore.App.Ref\$($_.Name)"))
    } | Sort-Object { [version]$_.Name } -Descending | Select-Object -First 1 -ExpandProperty Name
}
function Install-System($id, $label) {
    if ($SkipSystemInstall -or -not (Get-Command winget -ErrorAction SilentlyContinue)) { Warn "Thiếu $label. Cài tay: winget install --id $id"; return }
    Write-Host "   cài $label bằng winget (Windows có thể hỏi quyền quản trị)"
    winget install --id $id --exact --silent --accept-source-agreements --accept-package-agreements
    if ($LASTEXITCODE -ne 0) { Warn "winget không cài được $label (exit $LASTEXITCODE)" }
}
if (-not (Get-Net8Version)) { Install-System 'Microsoft.DotNet.SDK.8' '.NET 8 SDK' }
$Net8 = Get-Net8Version
if (-not $Net8) { throw "Chưa có .NET 8 SDK đầy đủ trong $SystemDotnet. Cài xong rồi chạy lại setup.cmd." }
Done ".NET $Net8"
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { Install-System 'GitHub.cli' 'GitHub CLI (cần khi phát hành)' }
if (Get-Command gh -ErrorAction SilentlyContinue) { Done (gh --version | Select-Object -First 1) } else { Warn 'Chưa thấy gh trong PATH của cửa sổ này; mở cửa sổ mới sau khi cài.' }

Step "Python $($Pins.python.version) (bản của python.org, giải nén vào .dev-env, không cài vào máy)"
$PyHome = Join-Path $DevEnv 'python-3.12'
$Python = Join-Path $PyHome 'python.exe'
if (-not (Test-Path -LiteralPath $Python)) {
    foreach ($file in $Pins.python.files) {
        $msi = Get-Pinned $file.url "python-$($Pins.python.version)-$($file.name)" 'SHA256' $file.sha256
        $signature = Get-AuthenticodeSignature -LiteralPath $msi
        if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Python Software Foundation') { throw "Chữ ký không hợp lệ: $($file.name)" }
        $run = Start-Process msiexec.exe -ArgumentList "/a `"$msi`" TARGETDIR=`"$PyHome`" /qn" -Wait -PassThru
        if ($run.ExitCode -ne 0) { throw "Giải nén $($file.name) lỗi $($run.ExitCode)" }
    }
    Get-ChildItem -LiteralPath $PyHome -Filter '*.msi' | Remove-Item -Force
}
& $Python -c "import ssl, sqlite3, venv, tkinter"; Assert-Exit 'Python check'
Done $PyHome

Step 'Môi trường gói (release-venv, theo lock có hash)'
$Venv = Join-Path $DevEnv 'release-venv'
$VenvPython = Join-Path $Venv 'Scripts\python.exe'
$Lock = Join-Path $Root 'requirements\locks\windows-cp312-runtime.txt'
$LockStamp = Join-Path $DevEnv 'cache\release-venv.lock.sha256'   # outside the venv: the venv is copied into the product
$LockHash = (Get-FileHash -LiteralPath $Lock).Hash
if (-not (Test-Path -LiteralPath $VenvPython)) { & $Python -m venv $Venv; Assert-Exit 'venv' }
if (-not (Test-Path -LiteralPath $LockStamp) -or (Get-Content -LiteralPath $LockStamp -Raw).Trim() -ne $LockHash) {
    $env:PIP_CACHE_DIR = Join-Path $DevEnv 'cache\pip'
    & $VenvPython -m pip install --disable-pip-version-check --require-hashes -r $Lock; Assert-Exit 'pip install'
    & $VenvPython -m pip check; Assert-Exit 'pip check'
    Set-Content -LiteralPath $LockStamp -Value $LockHash -Encoding ascii
}
& $VenvPython -B -c "import UnityPy, ctranslate2; from transformers import MarianTokenizer"; Assert-Exit 'worker imports'
Done $Venv

Step 'Môi trường DEV/test (.venv, cùng Python và cùng lock)'
# Tests, dev_bootstrap and the documented commands use .venv; release-venv stays untouched by them because it is copied into the product.
$DevVenv = Join-Path $DevEnv '.venv'
$DevPython = Join-Path $DevVenv 'Scripts\python.exe'
$DevStamp = Join-Path $DevEnv 'cache\dev-venv.lock.sha256'
if (-not (Test-Path -LiteralPath $DevPython)) { & $Python -m venv $DevVenv; Assert-Exit 'venv' }
$DevHome = (Get-Content -LiteralPath (Join-Path $DevVenv 'pyvenv.cfg') | Where-Object { $_ -match '^home\s*=' }) -replace '^home\s*=\s*', ''
if ($DevHome.Trim() -ne $PyHome) {
    Done "$DevVenv đã có từ trước (Python ở $($DevHome.Trim())): giữ nguyên, không cài đè"
} else {
    if (-not (Test-Path -LiteralPath $DevStamp) -or (Get-Content -LiteralPath $DevStamp -Raw).Trim() -ne $LockHash) {
        $env:PIP_CACHE_DIR = Join-Path $DevEnv 'cache\pip'
        & $DevPython -m pip install --disable-pip-version-check --require-hashes -r $Lock; Assert-Exit 'pip install'
        & $DevPython -m pip check; Assert-Exit 'pip check'
        Set-Content -LiteralPath $DevStamp -Value $LockHash -Encoding ascii
    }
    Done $DevVenv
}

Step ".NET SDK $($Pins.dotnet10.version) (cục bộ, dùng khi build)"
$Sdk10 = Join-Path $DevEnv 'dotnet-sdk-10'
if (-not (Test-Path -LiteralPath (Join-Path $Sdk10 "sdk\$($Pins.dotnet10.version)"))) {
    $zip = Get-Pinned $Pins.dotnet10.url "dotnet-sdk-$($Pins.dotnet10.version).zip" 'SHA512' $Pins.dotnet10.sha512
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($zip, $Sdk10)
    Remove-Item -LiteralPath $zip -Force
}
foreach ($pack in 'Microsoft.NETCore.App.Ref', 'Microsoft.WindowsDesktop.App.Ref', 'Microsoft.AspNetCore.App.Ref') {
    $to = Join-Path $Sdk10 "packs\$pack\$Net8"
    if (-not (Test-Path -LiteralPath $to)) {
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $to) | Out-Null
        Copy-Item -LiteralPath (Join-Path $SystemDotnet "packs\$pack\$Net8") -Destination $to -Recurse
    }
}
Done $Sdk10

Step 'Gói NuGet cho build ngoại tuyến'
$NuGet = Join-Path $DevEnv 'cache\nuget'
$Stamp = Join-Path $NuGet "vntext-restored-$Net8.txt"
if (-not (Test-Path -LiteralPath $Stamp)) {
    $work = Join-Path $DevEnv 'cache\restore'
    New-Item -ItemType Directory -Force -Path $work, $NuGet | Out-Null
    $env:NUGET_PACKAGES = $NuGet
    $env:DOTNET_ROOT = $Sdk10
    $env:DOTNET_CLI_HOME = Join-Path $DevEnv 'dotnet-home'
    $env:DOTNET_CLI_TELEMETRY_OPTOUT = '1'
    $env:DOTNET_SKIP_FIRST_TIME_EXPERIENCE = '1'
    $env:DOTNET_ADD_GLOBAL_TOOLS_TO_PATH = '0'
    $env:DOTNET_GENERATE_ASPNET_CERTIFICATE = 'false'    # otherwise the first run adds an HTTPS dev certificate to the user's store
    $dotnet = Join-Path $Sdk10 'dotnet.exe'
    $config = Join-Path $work 'NuGet.Config'
    Set-Content -LiteralPath $config -Encoding utf8 -Value '<?xml version="1.0" encoding="utf-8"?><configuration><packageSources><clear /><add key="nuget.org" value="https://api.nuget.org/v3/index.json" /></packageSources></configuration>'
    # The same framework versions release/publish.ps1 forces, so every pack its offline restore asks for is cached.
    $hostPack = Get-ChildItem -LiteralPath (Join-Path $Sdk10 'packs\Microsoft.NETCore.App.Host.win-x64') -Directory | Sort-Object { [version]$_.Name } -Descending | Select-Object -First 1 -ExpandProperty Name
    $names = 'Microsoft.NETCore.App', 'Microsoft.AspNetCore.App', 'Microsoft.WindowsDesktop.App', 'Microsoft.WindowsDesktop.App.WPF', 'Microsoft.WindowsDesktop.App.WindowsForms'
    $known = ($names | ForEach-Object { "<KnownFrameworkReference Update=`"$_`" TargetingPackVersion=`"$Net8`" LatestRuntimeFrameworkVersion=`"$Net8`" />" }) -join ''
    foreach ($variant in @{ name = 'app'; host = $hostPack }, @{ name = 'installer'; host = $Net8 }) {
        Set-Content -LiteralPath (Join-Path $work "$($variant.name).targets") -Encoding utf8 -Value "<Project><ItemGroup>$known<KnownAppHostPack Update=`"Microsoft.NETCore.App`" AppHostPackVersion=`"$($variant.host)`" /></ItemGroup></Project>"
    }
    $packageList = ('Microsoft.NETCore.App.Runtime.win-x64', 'Microsoft.WindowsDesktop.App.Runtime.win-x64', 'Microsoft.AspNetCore.App.Runtime.win-x64', 'Microsoft.NETCore.App.Host.win-x64' |
        ForEach-Object { "<PackageDownload Include=`"$_`" Version=`"[$Net8]`" />" }) -join ''
    Set-Content -LiteralPath (Join-Path $work 'packs.csproj') -Encoding utf8 -Value "<Project Sdk=`"Microsoft.NET.Sdk`"><PropertyGroup><TargetFramework>net8.0</TargetFramework></PropertyGroup><ItemGroup>$packageList</ItemGroup></Project>"
    & $dotnet restore (Join-Path $work 'packs.csproj') --configfile $config; Assert-Exit 'restore runtime packs'
    $restores = @(
        @{ project = 'wpf_app\VNText.Studio.App\VNText.Studio.App.csproj'; variant = 'app'; extra = @('-r', 'win-x64') },
        @{ project = 'wpf_app\VNText.PatchInstaller\VNText.PatchInstaller.csproj'; variant = 'installer'; extra = @('-r', 'win-x64', '-p:SelfContained=true', '-p:PublishSingleFile=true') },
        @{ project = 'wpf_app\VNText.Studio.Workflow.Tests\VNText.Studio.Workflow.Tests.csproj'; variant = 'app'; extra = @() }
    )
    foreach ($item in $restores) {
        $targets = Join-Path $work "$($item.variant).targets"
        & $dotnet restore (Join-Path $Root $item.project) --configfile $config "-p:DirectoryBuildTargetsPath=$targets" @($item.extra); Assert-Exit "restore $($item.project)"
    }
    & $dotnet build-server shutdown | Out-Null
    Set-Content -LiteralPath $Stamp -Value (Get-Date -Format s) -Encoding ascii
}
Done $NuGet

Step "Model dịch ($($Pins.model.repository))"
$Model = Join-Path $DevEnv 'cache\models\opus-mt-en-vi-int8'
New-Item -ItemType Directory -Force -Path $Model | Out-Null
foreach ($file in $Pins.model.files) {
    $to = Join-Path $Model $file.name
    if ((Test-Path -LiteralPath $to) -and (Get-FileHash -LiteralPath $to).Hash -eq $file.sha256) { continue }
    Move-Item -LiteralPath (Get-Pinned $file.url "model-$($file.name)" 'SHA256' $file.sha256) -Destination $to -Force
}
Done $Model

Step "Ren'Py SDK $($Pins.renpy.version) (dùng cho test và gate)"
$Renpy = Join-Path $DevEnv "tools\renpy-$($Pins.renpy.version)"
if (-not (Test-Path -LiteralPath (Join-Path $Renpy 'renpy.py'))) {
    $zip = Get-Pinned $Pins.renpy.url "renpy-$($Pins.renpy.version)-sdk.zip" 'SHA256' $Pins.renpy.sha256
    $stage = Join-Path $DevEnv 'tools\renpy-extract'
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($zip, $stage)
    $inner = Get-ChildItem -LiteralPath $stage -Directory | Where-Object { Test-Path (Join-Path $_.FullName 'renpy.py') } | Select-Object -First 1
    if (-not $inner) { throw "Zip Ren'Py không có renpy.py" }
    Move-Item -LiteralPath $inner.FullName -Destination $Renpy
    Remove-Item -LiteralPath $stage -Recurse -Force
    Remove-Item -LiteralPath $zip -Force
}
Done $Renpy

Step 'Tệp bí mật (chỉ kiểm có và đúng dạng, không in nội dung)'
& $VenvPython -B (Join-Path $PSScriptRoot 'release.py') secrets
if ($LASTEXITCODE -ne 0) { Warn 'Thiếu tệp bí mật: chép thư mục .vntext-secrets từ máy cũ vào %USERPROFILE%\ rồi chạy lại. Vẫn build được, nhưng bản dựng không có nút "Gửi báo lỗi" và không được phát hành.' }

Write-Host ''
if ($Warnings.Count -gt 0) {
    Write-Host 'XONG, còn việc cần để ý:' -ForegroundColor Yellow
    foreach ($warning in $Warnings) { Write-Host "  - $warning" -ForegroundColor Yellow }
} else {
    Write-Host 'XONG. Máy đã sẵn sàng.' -ForegroundColor Green
}
if (Get-Command gh -ErrorAction SilentlyContinue) {
    gh auth status *> $null
    if ($LASTEXITCODE -ne 0) { Write-Host 'Trước khi push/phát hành: chạy "gh auth login" một lần.' -ForegroundColor Yellow }
}
Write-Host 'Đọc tiếp: docs\NEW_MACHINE.md và AI_STATE.md.'
exit 0
