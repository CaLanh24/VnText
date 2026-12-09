# Phát triển VNText Studio

Máy mới: chạy `setup.cmd` theo [NEW_MACHINE.md](NEW_MACHINE.md); các mục dưới là chi tiết khi cần làm tay.

> Hướng dẫn environment/build, không phải checkpoint task. Agent bắt đầu ở [AGENTS](../AGENTS.md) và [AI_STATE](../AI_STATE.md); tra chủ đề ở [INDEX](INDEX.md).

Quy trình dành cho clone public mới trên Windows x64; không cần repo private,
virtualenv, registry lịch sử hay artifact trên máy cũ. `v0.1` là bản công khai
đầu tiên; trạng thái public/source hiện tại xem [README](../README.md) và [AI_STATE](../AI_STATE.md); không lấy phiên bản lịch sử trong hướng dẫn này làm live status.

## Kiểm prerequisite trước khi tải

Luồng bootstrap công khai: chọn Python có sẵn để chạy script stdlib bên dưới.
Mặc định chỉ đọc, không cài/download/tạo environment. JSON stdout giữ từng
command, cwd, stdout/stderr và exit code; exit 2 là danh sách prerequisite/quota
chưa đủ, exit 1 là lỗi thực. Không suy Release PASS từ preflight DEV.

```powershell
# Sau setup.cmd dùng .venv; chưa chạy setup thì thay bằng Python 3.11+ đã kiểm (preflight chỉ cần stdlib).
.\.dev-env\.venv\Scripts\python.exe -B release/dev_bootstrap.py
# Khi dependency đã đủ: build offline bằng SDK/pack/NuGet cache hiện có.
.\.dev-env\.venv\Scripts\python.exe -B release/dev_bootstrap.py --action build
# Model phải có sẵn và được Owner cho phép sử dụng.
.\.dev-env\.venv\Scripts\python.exe -B release/dev_bootstrap.py --action smoke --model .dev-env/cache/models/opus-mt-en-vi-int8
$LASTEXITCODE
```

Script kiểm requirements bằng metadata và `pip check`, SDK8/WPF runtime/ref pack,
SDK10 local (thông tin optional), model file/hash và inventory toàn root theo
CONTRACTS §10a. NuGet readiness chỉ xác nhận sau build. Hash/version quan sát
không thay download receipt, model revision/license hoặc Release prerequisites.
Không đủ cache thì build báo lỗi; cài/restore từ nguồn chính thức là bước riêng
cần quyền tải/cài, không tự dùng mạng. Các lệnh thủ công phía dưới mô tả bước đó.

Output duy nhất của apply là `DEV_RUN/bootstrap-build`, có ownership marker;
không ghi đè directory có sẵn thiếu marker. Build dự phòng 128 MiB ngoài phần
miễn trừ, chặn trước nếu inventory thiếu hoặc vượt profile/cap hiện hành trong CONTRACTS §10a; các số mặc định không thay quyền release theo scope. Tái chạy dùng
cùng output/cache, không nhân bản venv/SDK/model. Môi trường APPDATA/LOCALAPPDATA
và NuGet riêng chỉ có hiệu lực trong child build; không sửa profile user.
Giữ command và JSON/exit code ngoài payload. Build/smoke không phải cleanup PASS.

Nếu thử source checkout cô lập trong cùng DEV đã được đăng ký owner/lifecycle,
truyền `--python <DEV-main>/.dev-env/.venv/Scripts/python.exe --model <DEV-main>/.dev-env/cache/models/opus-mt-en-vi-int8 --shared-root <DEV-main>`.
Script không copy dependency; shared-root phải nằm trong containing checkout.
Đây là nghiệm thu source sạch với environment dùng chung, không chứng minh cài
dependency trên máy mới. Không tạo snapshot/venv mới nếu chưa duyệt scope/budget.

Python 3.11+ cho DEV; publisher hiện yêu cầu Python **3.12.x** khi đóng runtime.
Kiểm `.dev-env/.venv` nếu có, `py -0p`, `Get-Command python,py,dotnet,git,pwsh`, và các
runtime/cache đã có trên máy. Ghi đường dẫn thực, `python --version`,
`dotnet --list-sdks`, `dotnet --list-runtimes`, `pip check` và version package.
Không sao chép virtualenv. Cache cùng máy có thể tái dùng khi nguồn/version/hash
được chứng minh; không dùng ZIP private hoặc suy provenance từ tên thư mục.

- Build DEV: Git, Python 3.11+, `requirements.txt`, SDK .NET 8 với WindowsDesktop
  targeting pack. NuGet restore cần nguồn chính thức hoặc cache package đủ.
- Smoke: các điều kiện DEV, model CT2/OPUS-MT đủ tokenizer/config/model, worker
  Python đúng `.dev-env/.venv`, và output/work root ghi được. Thiếu model không phải PASS.
- Harness/Release: thêm SDK .NET 10 tại `.dev-env/dotnet-sdk-10`; harness hiện pin
  runtime/ref pack 8.0.30 và apphost pack 10.0.12. Publisher còn cần matching
  .NET 8 core/WPF runtime + ref packs + hostfxr dưới Program Files, .NET Framework
  `csc.exe`, Python 3.12.x portable, Pillow (có trong `requirements.txt`), pinned model,
  baseline có provenance và registry/epoch hợp lệ. SDK 10 không thay SDK/runtime8.

Ren'Py native extract cần SDK8.5.3 được pin/hash ở runtime, nằm trong
`.dev-env/tools/renpy-8.5.3`; thiếu SDK thì chỉ có kết quả một phần. SDK parse
loose source trong workspace tạm và tạo template từ script source trong RPA2/3
đã qua kiểm tra index/member. Compiled-only/mixed-engine vẫn fail-closed: fixture
.rpyc tạo bằng SDK trả exit 0 cho lệnh translate nhưng không sinh dialogue unit
hay native identity đọc lại. Image text là tiện ích review riêng: Windows
`Windows.Media.Ocr` en-US và Pillow; inventory ảnh tĩnh PNG/JPEG/WebP từ loose
tree và RPA2/3, không đọc animation. OCR không có confidence score nên cần người
duyệt; render xuất PNG riêng, mặc định dùng Windows Arial (có fixture tiếng Việt),
hỗ trợ nền phẳng, thay toàn region bằng nền đã duyệt, hoặc xóa region về alpha 0
rồi vẽ glyph antialias. Vùng ngoài region và ảnh nguồn
được giữ nguyên; đây không phải bằng chứng native patch game.

Nếu thiếu, báo **một danh sách gộp**, đường dẫn/version đã kiểm, gate bị chặn,
nguồn tải và quyền cần thiết. Không cài admin, thay ACL/profile, chấp thuận license
hoặc tải model khi chưa được phép. Nguồn: [Python](https://www.python.org/downloads/windows/),
[Microsoft .NET](https://dotnet.microsoft.com/download/dotnet),
[script Microsoft](https://learn.microsoft.com/dotnet/core/tools/dotnet-install-script),
[PyPI](https://pypi.org), [NuGet](https://api.nuget.org/v3/index.json).

SDK 10.0.401 có thể cài local bằng script chính thức sau khi được phép:

```powershell
New-Item -ItemType Directory -Force .dev-env/cache | Out-Null
Invoke-WebRequest https://dot.net/v1/dotnet-install.ps1 -OutFile .dev-env/cache/dotnet-install.ps1
Get-FileHash .dev-env/cache/dotnet-install.ps1 -Algorithm SHA256
powershell -NoProfile -ExecutionPolicy Bypass -File .dev-env/cache/dotnet-install.ps1 -Version 10.0.401 -Architecture x64 -InstallDir .dev-env/dotnet-sdk-10 -NoPath -Verbose
.\.dev-env\dotnet-sdk-10\dotnet.exe --list-sdks
```

Giữ URL SDK thực trong raw output và đối chiếu SHA512 với release metadata của
Microsoft; hash tự tính chỉ chứng minh file hiện có. Script local không tự cung
cấp matching runtime8 dưới Program Files mà publisher hiện kiểm.

## Tạo Python worker mới

`setup.cmd` đã tạo `.dev-env/.venv` (DEV/test) và `.dev-env/release-venv` (đóng gói) bằng Python 3.12 trong `.dev-env/python-3.12`;
bỏ qua mục này nếu đã chạy. Làm tay thì chọn executable đã kiểm phiên bản (không giả định `py` có trên mọi máy), lock phải khớp phiên bản:

```powershell
New-Item -ItemType Directory -Force .dev-env/cache | Out-Null
# Python 3.12 do setup.cmd giải nén; có thể thay bằng đường dẫn Python 3.12 đã xác minh.
.\.dev-env\python-3.12\python.exe -m venv .dev-env/.venv
.\.dev-env\.venv\Scripts\python.exe --version
.\.dev-env\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements/locks/windows-cp312-runtime.txt
.\.dev-env\.venv\Scripts\python.exe -m pip check
.\.dev-env\.venv\Scripts\python.exe -X utf8 -m pip inspect > .dev-env/cache/pip-inspect.json
```

Release chỉ cần `requirements.txt` (lock runtime); không còn profile build/PyInstaller. Không cần PyTorch/Argos/VinAI;
CTranslate2 pin `4.8.1`. Ghi source URL, resolved version, install command/exit code;
package metadata không thay thế quyền phân phối trong `THIRD_PARTY_NOTICES.md`.

Model sản phẩm khai báo tại `vntext/mt_ct2_constants.py`: repo
`dekthedev/opus-mt-en-vi-ct2-int8`, revision
`c22547827b876e8ee939d6a9363965e5c9f769e1`. Sau quyền tải model, dùng đúng pin:

```powershell
$env:VNTEXT_CT2_MODEL = "$PWD/.dev-env/cache/models/opus-mt-en-vi-int8"
.\.dev-env\.venv\Scripts\python.exe -B -c "from vntext.mt_ct2_model import ensure_model; print(ensure_model())"
$env:VNTEXT_CT2_NO_DOWNLOAD = '1'
Get-ChildItem $env:VNTEXT_CT2_MODEL -Recurse -File | Get-FileHash -Algorithm SHA256
```

Giữ pin, log tải và inventory/hash. `ensure_model` chỉ kiểm `model.bin` có sẵn;
không chứng minh cache cũ đúng revision. Release phải đối chiếu inventory model
và license/provenance; model ngoài clone không phải source được commit.

## Build DEV và smoke

`DEV_RUN` ignored là output DEV. Không ghi đè bản cài/user data bên trong root này.
Build hiện hành dùng owner bootstrap gọi `dotnet build` và cache offline đã preflight:

```powershell
$env:DOTNET_ROOT_X64 = 'C:\Program Files\dotnet'
$env:DOTNET_ROOT = $env:DOTNET_ROOT_X64
.\.dev-env\.venv\Scripts\python.exe -B release/dev_bootstrap.py --action smoke --dotnet "$env:DOTNET_ROOT/dotnet.exe" --model .dev-env/cache/models/opus-mt-en-vi-int8
$env:VNTEXT_WORKER_CWD = "$PWD"
$env:VNTEXT_WORKER_PYTHON = "$PWD/.dev-env/.venv/Scripts/python.exe"
$env:VNTEXT_DATA_ROOT = "$PWD/DEV_RUN/bootstrap-build/data"
.\DEV_RUN\bootstrap-build\VNText.Studio.App.exe
```

Smoke báo JSON gồm `exit_code`, `failed_step`, error/summary của worker `complete`.
Cancel và crash là phép thử chủ động nên sự kiện `ok=false` của hai bước đó là
mong đợi; extract/translate/patch cần `ok=true` và assertion output thực đạt.
Với WPF GUI executable, dùng tiến trình chờ và `--report` để giữ evidence:

```powershell
$smoke = Start-Process -FilePath "$PWD/DEV_RUN/bootstrap-build/VNText.Studio.App.exe" -ArgumentList '--smoke-worker','--report',"`"$PWD/.dev-env/cache/smoke.json`"" -Wait -PassThru -WindowStyle Hidden -RedirectStandardOutput .dev-env/cache/smoke.stdout.log -RedirectStandardError .dev-env/cache/smoke.stderr.log
$smoke.ExitCode
Get-Content .dev-env/cache/smoke.json
```

Exit 24 là translate không thành công; đọc error/summary thực, không đổi thành
PASS từ worker readiness. Lỗi ghi report trả 1. `cleanup_error` không được che;
cleanup gate độc lập vẫn phải đạt. Lưu command, cwd, env liên quan không có secret,
stdout/stderr, report và exit code thực. Smoke không thay acceptance GUI/installer.

## Bộ cài bản Việt hóa cho test/smoke

Bước patch của smoke và các test installer cần `release/patch_installer_publish/VNTextPatchInstaller.exe` (bị Git bỏ qua, không đi
theo repo; app và test tự tìm ở đó). Dựng sau `setup.cmd`, và dựng lại khi sửa `wpf_app/VNText.PatchInstaller`:

```powershell
$env:NUGET_PACKAGES = "$PWD\.dev-env\cache\nuget"
$env:DOTNET_GENERATE_ASPNET_CERTIFICATE = 'false'
.\.dev-env\dotnet-sdk-10\dotnet.exe publish wpf_app\VNText.PatchInstaller\VNText.PatchInstaller.csproj -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true "-p:DirectoryBuildTargetsPath=$PWD\.dev-env\cache\restore\installer.targets" -o release\patch_installer_publish
```

## Test và Release

Test ghi artifact phải qua wrapper; đăng ký root trước tạo, giữ evidence ngoài
payload trước disposal. Clone/snapshot, staging/candidate, installed copy cần owner,
scope/lifecycle theo `CONTRACTS.md` §10a/b; private history vắng không là PASS/FAIL.
Không dọn `test-temp`, `DEV_RUN/v01_audit` hoặc đường dẫn chưa đủ ownership.

```powershell
.\.dev-env\.venv\Scripts\python.exe tests/tools/run_with_cleanup.py -- .\.dev-env\.venv\Scripts\python.exe -B -m unittest discover -s tests/unit -p test_entrypoint_docs_version.py -v
.\.dev-env\.venv\Scripts\python.exe tests/tools/run_with_cleanup.py -- .\.dev-env\.venv\Scripts\python.exe -B tests/unit/test_wpf_workflow.py
```

Harness fixture version độc lập với version sản phẩm; readiness phải đạt trước
bắt đầu timeout. Xem `tests/README.md`, `TEST_MATRIX.md`, `release/README.md` để
chọn gate. Publisher `publish.ps1` là local build, không upload/phát hành. Chỉ
build sau source commit sạch, epoch hợp lệ và inventory toàn root complete:
không miễn trừ <=1 GiB và `.dev-env` <=3 GiB theo exact roots trong CONTRACTS. Baseline
WPF/full-app phải có version và payload thực, không tạo metadata giả hoặc nới
validator để qua gate. Version package phải mới hơn baseline; version Owner chọn
cho candidate phải khớp source/EXE/manifests. Owner chọn Setup 0.1.2 cho người còn ở v0.1; full-app 0.1.4 từ baseline 0.1.3.
Dùng `publish.ps1 -SkipWpfUpdatePackage` để build Setup không kèm WPF delta
version cao hơn chưa được chọn. Chỉ yêu cầu full-app delta khi baseline thực
nhỏ hơn candidate và provenance/inventory khớp. SDK/dependency/worker/model đầy đủ
không tự chứng minh Release PASS. Public stable GitHub update đã được nghiệm thu trên bản cài Owner; các giới hạn còn lại giữ nguyên.


## DEV hiện hành và provenance

Output hiện hành do `release/dev_bootstrap.py` sở hữu là `DEV_RUN/bootstrap-build/VNText.Studio.App.exe`. Chạy build/smoke bằng lệnh bootstrap bên trên với `--dotnet` trỏ SDK/runtime8 đã preflight. Ví dụ máy có runtime tại `C:\Program Files\dotnet`: đặt `DOTNET_ROOT_X64` và `DOTNET_ROOT` về thư mục đó; không coi SDK10 chỉ có runtime10 là runtime8. Bootstrap phải ghi SHA source, dirty/diff identity, build config, executable SHA256, worker/model path và runtime path.

Build cũ top-level hoặc `wpf_publish` không đại diện source hiện hành chỉ vì cùng FileVersion. Giữ data/cache/env Owner; chỉ disposal output obsolete sau inventory và bằng chứng owner/permission. Evidence chuẩn bị disposition registry/epoch cũ vẫn ở checkout; không tự xóa epoch protected để làm cleanup xanh. Thứ tự game và evidence lifecycle nằm duy nhất tại `CONTRACTS.md` §10c.

Entrypoint DEV từ môi trường mới: double-click "DEV_RUN/bootstrap-build/Start-DEV.cmd". Launcher do bootstrap tạo giữ runtime8, Python, model và VNTEXT_LOCALAPPDATA trong output checkout; không thay đổi entrypoint Release.

## Audited dependency and harness profiles

Use the [Windows/Python locks](../requirements/locks/README.md) for repeatable worker dependency selection. WPF is the only UI; the legacy Python Tk/Qt/QML UIs and their build/legacy-qt lock profiles were removed on 2026-11-25.

Normal DEV does not infer a release budget from VERSION. A launcher checks the clean source and default project cap unless an explicit valid release task is supplied. Numeric policy is [budget_policy.json](../release/budget_policy.json); scoped historical approvals remain separately verified. Gzip history is logical-byte compatible, not a new epoch approval.

Debug includes native development probes. Release excludes their source and command entrypoints unless explicitly built with `-p:EnableDevProbes=true`; that build is a harness candidate, not the shipping artifact. Release smoke/verify and the product ImagePackageProbe reader remain included. Keep candidate provenance/config in the receipt. Never call a harness result live native PASS.

Run `.\.dev-env\.venv\Scripts\python.exe -B tests/tools/audit_gates.py --report DEV_RUN\public-gates.json` for the public deterministic groups. Installed model/native acceptance is separately listed and never implicitly PASS. CI config is read-only and runs the public groups only; this local task does not push or trigger it.

The shared Impeccable package is pinned by release/impeccable-pin.json. `.\.dev-env\.venv\Scripts\python.exe release/verify_skill.py` verifies it read-only (needs that shared package; `setup.cmd` does not install it); the small project adapter is .agents/skills/vntext-ui/SKILL.md. No automatic shared-tool installation or launcher download.

Publisher dependency acquisition now selects release/dependency_profiles.py for the actual Python 3.12/3.14 runtime and enforces `--require-hashes`. `UsePreinstalledDependencies` verifies exact installed versions against the selected profile; mismatch blocks without upgrading. A runtime without pip must also pass this exact-version check. Builds install only the runtime lock. Publisher execution and re-provisioning are outside this audit acceptance. Python 3.11 source development remains an unvalidated compatibility environment, not an audited publish lock profile.
