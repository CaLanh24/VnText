"""Release steps of VNText Studio, usable from any clone (run setup.cmd first).

    .dev-env\\release-venv\\Scripts\\python.exe release\\release.py STEP

Order for a new version N:
    status                       what this machine has now
    bump N --why "..."           version files and the release budget entry; then write docs and commit
    epoch                        release registry for the clean HEAD (creates it on a new clone)
    baselines                    download + verify the previous public Setup and 0.1.7
    publish                      build Setup and update packages (25-45 minutes)
    update-test                  update a copy of the previous version and read every file back
    gate                         drive the packaged app: the overwrite question in light and dark
    github --notes-file FILE     push, tag, GitHub release, compare asset hashes
    cleanup                      remove the published candidate
`secrets` only checks that the two private files exist and have the right shape; it never prints them.
Details: docs/NEW_MACHINE.md.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "release"
DEV_ENV = ROOT / ".dev-env"
VENV_PYTHON = DEV_ENV / "release-venv" / "Scripts" / "python.exe"
REPOSITORY = ("CaLanh24", "VnText")
LEGACY = ("0.1.7", "82667f5333b4cdc1699e68f2ab1ccdf202f6b42f9057315693bd8912c67a90f6", 222392320)
RENPY = DEV_ENV / "tools" / "renpy-8.5.3"


def version() -> str:
    return (ROOT / "VERSION.txt").read_text(encoding="utf-8").strip()


def paths(release: str) -> dict:
    base = ROOT / "RELEASE_RUN" / f"candidate-{release}"
    scope = "setup" + release.replace(".", "")
    return {
        "base": base, "source": base / "source", "baselines": base / "baselines", "scope": scope,
        "release_root": base / scope / "ReleaseRoot", "installed": base / "update-test" / "installed",
        "evidence": ROOT / "TEST_RUN" / "agent-evidence" / f"release-{release}",
    }


def fail(message: str) -> int:
    print("DỪNG: " + message)
    raise SystemExit(1)


def git(*args: str, cwd: Path = ROOT) -> str:
    return subprocess.check_output(["git", "-C", str(cwd), *args], text=True, encoding="utf-8").strip()


def gh_json(endpoint: str):
    return json.loads(subprocess.check_output(["gh", "api", endpoint], text=True, encoding="utf-8"))


def tooling():
    """The registry/budget tool of this checkout, imported in process."""
    sys.path[:0] = [str(ROOT / "tests" / "tools"), str(ROOT / "tests" / "lib")]
    os.environ["VNTEXT_ARTIFACT_SCOPE_ROOT"] = str(ROOT)
    import cleanup_work_artifacts
    return cleanup_work_artifacts


def register(artifact_id: str, path: Path, kind: str, release: str, purpose: str) -> None:
    tooling()
    from work_paths import register_artifact
    register_artifact(artifact_id=artifact_id, path=path, kind=kind, created_by="release/release.py", owner=f"release-{release}",
                      purpose=purpose, lifecycle="RETAINED", scope_root=paths(release)["base"])


def sha256(path: Path) -> str:
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


# ---------------------------------------------------------------- secrets / status

def secret_problems() -> list[str]:
    sys.path.insert(0, str(ROOT / "tests" / "tools"))
    import fetch_reports as reports
    problems = []
    checks = (
        ("report_webhook.txt", "VNTEXT_REPORT_WEBHOOK_FILE", lambda line: bool(reports._WEBHOOK.match(line))),
        ("discord_bot_token.txt", "VNTEXT_REPORT_BOT_TOKEN_FILE", lambda line: len(line) >= 50 and not any(c.isspace() for c in line)),
    )
    for name, override, shape_ok in checks:
        path = Path(os.environ.get(override) or (reports.SECRETS / name))
        if not path.is_file():
            problems.append(f"{name}: chưa có")
            continue
        try:
            good = shape_ok(reports.read_secret_line(path, name))
        except (reports.FetchError, UnicodeDecodeError) as error:
            problems.append(str(error) if isinstance(error, reports.FetchError) else f"{name}: không đọc được")
            continue
        if not good:
            problems.append(f"{name}: sai dạng")
    return problems


def cmd_secrets(_args) -> int:
    problems = secret_problems()
    for problem in problems:
        print("  " + problem)
    if not problems:
        print("  hai tệp bí mật: có và đúng dạng")
    return 1 if problems else 0


def cmd_status(_args) -> int:
    print(f"VERSION {version()}  HEAD {git('rev-parse', 'HEAD')[:12]}  {'dirty' if git('status', '--porcelain') else 'clean'}")
    result = tooling().verify_prospective_epoch()
    print(f"sổ phát hành: {result.get('status')} epoch={result.get('epoch_id')} {', '.join(result.get('reasons', []))}")
    latest = subprocess.run(["gh", "release", "view", "-R", "/".join(REPOSITORY), "--json", "tagName", "-q", ".tagName"], capture_output=True, text=True)
    print("bản công khai mới nhất:", latest.stdout.strip() or "không đọc được (gh auth login?)")
    cmd_secrets(_args)
    return 0


# ---------------------------------------------------------------- bump

def cmd_bump(args) -> int:
    old, new, why = version(), args.version, args.why.strip().rstrip(".")
    if not re.fullmatch(r"\d+\.\d+\.\d+", new) or tuple(map(int, new.split("."))) <= tuple(map(int, old.split("."))):
        return fail(f"phiên bản mới phải lớn hơn {old}")
    if any(c in why for c in "'\"\\\n") or not why.isascii():
        return fail("--why viết một dòng ASCII, không dùng nháy hay gạch chéo ngược")

    def substitute(relative: str, pairs) -> None:
        path = ROOT / relative
        text = path.read_bytes().decode("utf-8")
        for before, after in pairs:
            if before not in text:
                fail(f"{relative}: không thấy {before!r}")
            text = text.replace(before, after)
        path.write_bytes(text.encode("utf-8"))

    o, n = old.split("."), new.split(".")
    substitute("VERSION.txt", [(old, new)])
    substitute("vntext/__init__.py", [(f'"{old}"', f'"{new}"')])
    substitute("vntext/app_backend.py", [(f'VERSION = "{old}"', f'VERSION = "{new}"')])
    substitute("release/version_info.txt", [(f"{', '.join(o)}, 0", f"{', '.join(n)}, 0"), (f"{old}.0", f"{new}.0"), (f"u'{old}'", f"u'{new}'")])
    substitute("release/publish.ps1", [(f"'candidate-{old}')", f"'candidate-{old}', 'candidate-{new}')"), (f"'{old}')", f"'{old}', '{new}')")])

    path = ROOT / "tests" / "tools" / "cleanup_work_artifacts.py"
    raw = path.read_bytes().decode("utf-8")
    crlf = "\r\n" in raw
    text = raw.replace("\r\n", "\n")
    old_key = f"RELEASE_TASK_{int(o[0])}{int(o[1])}{int(o[2]):02d}"
    new_key = f"RELEASE_TASK_{int(n[0])}{int(n[1])}{int(n[2]):02d}"

    def after(anchor: str, addition: str) -> None:
        nonlocal text
        if text.count(anchor) != 1:
            fail(f"cleanup_work_artifacts.py: mốc không duy nhất: {anchor[:60]!r}")
        text = text.replace(anchor, anchor + addition)

    approval = (
        "Owner standing permission (AGENTS.md 2026-11-25) to release VNText patches when the mandatory gate passes and to download public baselines; "
        f"one release {new}: {why}. Public {old} and 0.1.7 baselines and owned cleanup follow that permission. "
    )
    limits = f"Use 8 GiB total only under exact candidate-{new}, with 48 MiB reserve, shared 11 GiB, terminal 1 GiB, and preserve user data and evidence."
    after(f'{old_key}_BUDGET_ID = "release-{old}"\n',
          f'{new_key}_BUDGET_ID = "release-{new}"\n{new_key}_BUDGET_LIMIT_BYTES = 8 * 1024**3\n{new_key}_BUDGET_APPROVAL = (\n'
          f'    "{approval}"\n    "{limits}"\n)\n')
    after(f'    if task_id == {old_key}_BUDGET_ID:\n        return task_id, "{old}", {old_key}_BUDGET_APPROVAL\n',
          f'    if task_id == {new_key}_BUDGET_ID:\n        return task_id, "{new}", {new_key}_BUDGET_APPROVAL\n')
    after(f'    if task_id == {old_key}_BUDGET_ID:\n        return {old_key}_BUDGET_LIMIT_BYTES\n',
          f'    if task_id == {new_key}_BUDGET_ID:\n        return {new_key}_BUDGET_LIMIT_BYTES\n')
    marker = f"target_task_id == {old_key}_BUDGET_ID) or "
    start = text.rfind("    return (previous_task_id == ", 0, text.find(marker))
    if text.count(marker) != 1 or start < 0:
        return fail("cleanup_work_artifacts.py: không thấy chuỗi chuyển epoch")
    text = text[:start] + f"    return (previous_task_id == {old_key}_BUDGET_ID and target_task_id == {new_key}_BUDGET_ID) or " + text[start + len("    return "):]
    lines = text.split("\n")
    for index, line in enumerate(lines):
        if ("release_task_id not in (" in line or "choices=(RELEASE_TASK_BUDGET_ID" in line) and f"{old_key}_BUDGET_ID" in line:
            lines[index] = line.replace(f"{old_key}_BUDGET_ID", f"{old_key}_BUDGET_ID, {new_key}_BUDGET_ID", 1)
    text = "\n".join(lines)
    path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
    print(f"{old} -> {new}. Còn viết tay: README (phiên bản in đậm), docs/INDEX.md, docs/RELEASE_{new}.md; rồi commit và chạy `epoch`.")
    return 0


# ---------------------------------------------------------------- release registry

def cmd_epoch(_args) -> int:
    release = version()
    task = f"release-{release}"
    os.environ["VNTEXT_RELEASE_TASK_ID"] = task
    registry = tooling()
    if git("status", "--porcelain"):
        return fail("cây làm việc chưa sạch; commit trước")
    head = git("rev-parse", "HEAD")
    state = registry.verify_prospective_epoch()
    if not state.get("ok"):
        manifest, _raw, errors = registry._strict_registry_snapshot()
        if errors:
            return fail("sổ phát hành hỏng: " + ", ".join(errors))
        active = manifest.get("prospective_epoch")
        today = datetime.date.today().strftime("%Y%m%d")
        if not isinstance(active, dict):
            # A clone without the private registry: the official fresh-public-clone start.  It claims no history.
            options = {"epoch_id": f"epoch-{today}-001-release{release.replace('.', '')}", "fresh_public_clone": True}
        else:
            number = re.match(r"epoch-\d{8}-(\d+)", str(active.get("epoch_id")))
            options = {
                "epoch_id": f"epoch-{today}-{int(number.group(1)) + 1 if number else 1:03d}-release{release.replace('.', '')}",
                "transition_from_epoch_id": active.get("epoch_id"),
                "expected_manifest_sha256": registry._sha256_file(registry.MANIFEST_PATH),
                "owner_transition_authorization": registry._release_budget_spec(task)[2],
            }
        for dry_run in (True, False):
            result = registry.activate_prospective_epoch(dry_run=dry_run, source_sha=head, release_task_id=task, **options)
            if not result.get("ok"):
                reasons = result.get("reasons", [])
                if any("depth" in str(reason) for reason in reasons) or "transition_active_epoch_integrity_failed" in reasons:
                    print("Chuỗi chuyển epoch có thể đã đầy (tối đa 8 bước). Chỉ Owner mới cho phép rebaseline; không sửa tay sổ.")
                return fail("sổ phát hành từ chối: " + ", ".join(map(str, reasons)))
        print("epoch:", options["epoch_id"], "(mới)" if options.get("fresh_public_clone") else "(chuyển tiếp)")
    scope = registry.register_release_task_scope()
    if not scope.get("ok"):
        return fail("đăng ký phạm vi phát hành lỗi: " + ", ".join(scope.get("reasons", [])))
    print("phạm vi", task, "đã đăng ký cho", head[:12])
    return 0


# ---------------------------------------------------------------- baselines

def download(url: str, target: Path, size: int, expected: str) -> None:
    """Parallel ranged download with a length and sha256 check."""
    chunk = 4 * 1024 * 1024
    with target.open("wb") as handle:
        handle.truncate(size)
    lock = threading.Lock()

    def fetch(start: int) -> None:
        end = min(start + chunk, size) - 1
        for attempt in range(6):
            try:
                request = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}"})
                data = urllib.request.urlopen(request, timeout=60).read()
                if len(data) != end - start + 1:
                    raise OSError("short read")
                with lock, target.open("r+b") as handle:
                    handle.seek(start)
                    handle.write(data)
                return
            except OSError:
                if attempt == 5:
                    raise

    with ThreadPoolExecutor(32) as pool:
        list(pool.map(fetch, range(0, size, chunk)))
    if sha256(target) != expected:
        target.unlink()
        fail(f"sai mã băm: {url}")


def previous_version(release: str) -> str:
    tags = [item["tag_name"] for item in gh_json(f"repos/{'/'.join(REPOSITORY)}/releases?per_page=30") if not item["draft"] and not item["prerelease"]]
    older = [t[1:] for t in tags if re.fullmatch(r"v\d+\.\d+\.\d+", t) and tuple(map(int, t[1:].split("."))) < tuple(map(int, release.split(".")))]
    if not older:
        fail("không thấy bản công khai cũ hơn")
    return max(older, key=lambda value: tuple(map(int, value.split("."))))


def cmd_baselines(_args) -> int:
    import extract_setup_payload
    release = version()
    place = paths(release)
    previous = previous_version(release)
    register(f"release-{release}-baselines", place["baselines"], "release_baselines", release,
             f"Verified public {previous} and {LEGACY[0]} installed layouts for the update routes; dispose after release")
    receipts = []
    for tag in (previous, LEGACY[0]):
        installed = place["baselines"] / f"v{tag}" / "installed"
        if (installed / "app" / "VERSION.txt").is_file():
            print(tag, "đã có")
            continue
        name = f"VNTextStudio-{tag}-Setup.exe"
        asset = next(a for a in gh_json(f"repos/{'/'.join(REPOSITORY)}/releases/tags/v{tag}")["assets"] if a["name"] == name)
        digest = str(asset.get("digest") or "").removeprefix("sha256:")
        if tag == LEGACY[0]:
            if digest and digest != LEGACY[1]:
                return fail("mã băm công khai của 0.1.7 khác bản đã ghim")
            digest = LEGACY[1]
        if len(digest) != 64:
            return fail(f"GitHub không cho mã băm của {name}")
        installed.parent.mkdir(parents=True, exist_ok=True)
        setup = installed.parent / name
        print("tải", name, asset["size"], "byte", flush=True)
        download(asset["browser_download_url"], setup, asset["size"], digest)
        if extract_setup_payload.main([str(setup), str(installed)]) != 0:
            return fail("giải nén payload lỗi")
        setup.unlink()
        receipts.append({"version": tag, "setup_sha256": digest, "setup_bytes": asset["size"]})
    place["evidence"].mkdir(parents=True, exist_ok=True)
    if receipts:
        (place["evidence"] / "baselines.json").write_text(json.dumps(receipts, indent=2), encoding="utf-8")
    return 0


# ---------------------------------------------------------------- publish

def run_logged(command: list[str], log: Path, env: dict | None = None) -> int:
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("wb") as sink:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=str(ROOT))
        for line in process.stdout:
            sink.write(line)
            sys.stdout.buffer.write(line)
            sys.stdout.flush()
        return process.wait()


def cmd_publish(args) -> int:
    release = version()
    place = paths(release)
    previous = previous_version(release)
    baseline = place["baselines"] / f"v{previous}" / "installed"
    legacy = place["baselines"] / f"v{LEGACY[0]}" / "installed"
    if not (baseline / "app" / "VERSION.txt").is_file() or not (legacy / "app" / "VERSION.txt").is_file():
        return fail("chạy `baselines` trước")
    head = git("rev-parse", "HEAD")
    if git("status", "--porcelain"):
        return fail("cây làm việc chưa sạch")
    if secret_problems() and not args.without_report_channel:
        return fail("thiếu tệp bí mật; chép .vntext-secrets vào %USERPROFILE%, hoặc thêm --without-report-channel để dựng thử (không phát hành được)")
    scope_dir = place["base"] / place["scope"]
    if scope_dir.exists():
        if not args.fresh:
            return fail(f"{scope_dir} đã có; thêm --fresh để xóa bản dựng dở và dựng lại")
        deleted: list = []
        if not tooling().safe_rmtree(scope_dir, deleted, reason=f"rebuild of the unfinished {release} publish scope", allow_registered_disposable=True):
            return fail("không xóa được bản dựng dở")
    if not place["source"].exists():
        register(f"release-{release}-source", place["source"], "release_source_snapshot", release, "Exact clean source for the isolated publisher")
        subprocess.run(["git", "-C", str(ROOT), "worktree", "add", "--detach", str(place["source"]), head], check=True)
    if git("rev-parse", "HEAD", cwd=place["source"]) != head or git("status", "--porcelain", cwd=place["source"]):
        return fail(f"{place['source']} không khớp HEAD sạch; gỡ bằng: git worktree remove --force")
    model = baseline / "app" / "worker" / "models" / "opus-mt-en-vi-int8"
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1", TRANSFORMERS_VERBOSITY="error",
               TRANSFORMERS_NO_ADVISORY_WARNINGS="1", PYTHONWARNINGS="ignore", PYTHONPATH=os.pathsep.join([str(ROOT / "tests" / "tools"), str(ROOT / "tests" / "lib")]),
               VNTEXT_RELEASE_TASK_ID=f"release-{release}", VNTEXT_CT2_NO_DOWNLOAD="1", VNTEXT_CT2_MODEL=str(model),
               DOTNET_GENERATE_ASPNET_CERTIFICATE="false", DOTNET_ADD_GLOBAL_TOOLS_TO_PATH="0")
    command = [
        "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(place["source"] / "release" / "publish.ps1"),
        "-ReleaseRoot", str(place["release_root"]), "-DevRunRoot", str(ROOT / "DEV_RUN"), "-ArtifactWorkRoot", str(ROOT / "RELEASE_RUN"),
        "-ArtifactHelpersRoot", str(ROOT / "tests" / "lib"), "-ArtifactScopeId", place["scope"], "-ArtifactScopeParentRoot", str(place["base"]),
        "-RequireIsolatedArtifacts", "-PythonPath", str(VENV_PYTHON), "-WorkerVenvRoot", str(DEV_ENV / "release-venv"), "-ModelRoot", str(model),
        "-DotnetSdkRoot", str(DEV_ENV / "dotnet-sdk-10"), "-NuGetPackagesRoot", str(DEV_ENV / "cache" / "nuget"), "-SourceRevision", head,
        "-FullAppUpdateBaselineRoot", str(baseline), "-FullAppUpdateLegacyBaselineRoot", str(legacy),
        "-GitHubOwner", REPOSITORY[0], "-GitHubRepository", REPOSITORY[1], "-SkipWpfUpdatePackage", "-UsePreinstalledDependencies",
        "-SkipTests", "-SkipIconGeneration", "-CleanupTimeoutSeconds", "600",
    ]
    code = run_logged(command, place["evidence"] / "publish.log", env)
    if code != 0:
        return fail(f"publish.ps1 lỗi {code}; log: {place['evidence'] / 'publish.log'}")
    setup = place["release_root"] / f"VNTextStudio-{release}-Setup.exe"
    record = {"version": release, "source": head, "previous": previous, "setup_sha256": sha256(setup), "setup_bytes": setup.stat().st_size,
              "report_channel": has_report_channel(setup)}
    (place["evidence"] / "publish.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(json.dumps(record, indent=2))
    return 0


def has_report_channel(setup: Path) -> bool:
    """True when the packaged worker carries the embedded bug-report address (never read, only looked up by name)."""
    import tempfile
    import extract_setup_payload
    with tempfile.TemporaryDirectory(prefix="vnt-rc-") as tmp:
        exe, payload = Path(tmp) / "ResourceDump.exe", Path(tmp) / "Payload.zip"
        subprocess.run([str(extract_setup_payload.CSC), "/nologo", "/target:exe", f"/out:{exe}", str(RELEASE / "ResourceDump.cs")], check=True, capture_output=True)
        subprocess.run([str(exe), str(setup), str(payload)], check=True, timeout=600)
        with zipfile.ZipFile(payload) as archive:
            return any(name.replace("\\", "/").endswith("vntext/report_endpoint.bin") for name in archive.namelist())


# ---------------------------------------------------------------- update test and UI gate

def cmd_update_test(_args) -> int:
    release = version()
    place = paths(release)
    record = json.loads((place["evidence"] / "publish.json").read_text(encoding="utf-8"))
    previous = record["previous"]
    installed = place["installed"]
    if installed.exists():
        return fail(f"{installed} đã có; xóa thư mục update-test của candidate rồi chạy lại")
    register(f"release-{release}-update-test", installed.parent, "release_update_test", release, "Disposable copy of the previous version for the update test")
    shutil.copytree(place["baselines"] / f"v{previous}" / "installed", installed)
    updates = place["release_root"] / "Updates"
    package = next(updates.glob(f"full-app-update-from-{previous}-to-{release}-*.zip"), None)
    if package is None:
        return fail("không thấy gói cập nhật")
    code = run_logged(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(RELEASE / "ui" / "update_test.ps1"),
                       "-Install", str(installed), "-Updates", str(updates), "-Package", str(package), "-From", previous, "-To", release,
                       "-Work", str(place["base"]), "-Log", str(place["evidence"] / "update.log"), "-Owner", REPOSITORY[0], "-Repository", REPOSITORY[1]],
                      place["evidence"] / "update-test.log")
    if code != 0:
        return fail("cập nhật thử không đạt")
    with zipfile.ZipFile(package) as archive:
        manifest = json.loads(archive.read("full-app-update-manifest.json"))
    wrong = [name for name, item in manifest["files"].items()
             if not (installed / name).is_file() or (installed / name).stat().st_size != item["size"] or sha256(installed / name) != item["sha256"].lower()]
    result = {"version": manifest["version"], "source": manifest["source_sha"], "files": len(manifest["files"]), "mismatches": wrong}
    (place["evidence"] / "update-readback.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({**result, "mismatches": len(wrong)}))
    return 1 if wrong else 0


def write_fixture(folder: Path) -> None:
    """A tiny invented Ren'Py project (no game data)."""
    (folder / "game").mkdir(parents=True, exist_ok=True)
    lines = ["Good morning.", "The library opens at nine.", "I left my umbrella by the door.", "Would you like some tea?", "See you tomorrow."]
    body = "label start:\n" + "".join(f'    "{line}"\n' for line in lines) + "    return\n"
    (folder / "game" / "script.rpy").write_text(body, encoding="utf-8", newline="\n")


def cmd_gate(args) -> int:
    release = version()
    place = paths(release)
    installed = Path(args.install).resolve() if args.install else place["installed"]
    if not (installed / "VNText Studio.exe").is_file():
        return fail("chạy `update-test` trước, hoặc chỉ --install tới một bản đã cài thử")
    if not RENPY.is_dir():
        return fail("thiếu Ren'Py SDK; chạy setup.cmd")
    tool = installed / "data" / "tools" / RENPY.name
    if not tool.exists():
        shutil.copytree(RENPY, tool)
    fixture = ROOT / "TEST_RUN" / "ui-gate" / release / "game"
    write_fixture(fixture)
    output = installed / "data" / "output"
    if output.exists():
        shutil.rmtree(output)      # only the disposable update-test copy
    log = place["evidence"] / "gate.log"
    code = run_logged(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(RELEASE / "ui" / "overwrite_gate.ps1"),
                       "-App", str(installed), "-Fixture", str(fixture), "-Evidence", str(place["evidence"])], log)
    text = log.read_text(encoding="utf-8", errors="replace")
    if code != 0 or "ABORT" in text or "False" in text:
        return fail(f"gate không đạt; xem {log}")
    print("gate: không có ABORT hay False; xem thêm ảnh trong", place["evidence"])
    return 0


# ---------------------------------------------------------------- GitHub and cleanup

def cmd_github(args) -> int:
    release = version()
    place = paths(release)
    record = json.loads((place["evidence"] / "publish.json").read_text(encoding="utf-8"))
    setup = place["release_root"] / f"VNTextStudio-{release}-Setup.exe"
    if git("status", "--porcelain"):
        return fail("cây làm việc chưa sạch")
    if record["version"] != release or sha256(setup) != record["setup_sha256"]:
        return fail("Setup không khớp publish.json")
    if not record.get("report_channel") or not has_report_channel(setup):
        return fail("bản dựng KHÔNG có kênh gửi báo lỗi: không được phát hành. Chép .vntext-secrets rồi dựng lại.")
    readback = json.loads((place["evidence"] / "update-readback.json").read_text(encoding="utf-8"))
    if readback["source"] != record["source"] or readback["mismatches"]:
        return fail("update-test chưa đạt cho đúng source này")
    notes = Path(args.notes_file).resolve()
    assets = [setup, *sorted(p for p in (place["release_root"] / "Updates").iterdir() if p.is_file())]
    repo = "/".join(REPOSITORY)
    subprocess.run(["git", "-C", str(ROOT), "push", "origin", "HEAD:main"], check=True)
    subprocess.run(["git", "-C", str(ROOT), "tag", "-a", f"v{release}", record["source"], "-m", f"VNText Studio {release}"], check=True)
    subprocess.run(["git", "-C", str(ROOT), "push", "origin", f"v{release}"], check=True)
    subprocess.run(["gh", "release", "create", f"v{release}", *map(str, assets), "-R", repo, "--title", f"VNText Studio {release}",
                    "--notes-file", str(notes), "--verify-tag"], check=True)
    public = {a["name"]: a for a in gh_json(f"repos/{repo}/releases/tags/v{release}")["assets"]}
    wrong = [p.name for p in assets if public.get(p.name, {}).get("digest") != "sha256:" + sha256(p)]
    (place["evidence"] / "published.json").write_text(json.dumps({"tag": f"v{release}", "source": record["source"], "assets": len(assets), "digest_mismatches": wrong}, indent=2), encoding="utf-8")
    if wrong:
        return fail("mã băm công khai khác: " + ", ".join(wrong))
    print(f"đã phát hành v{release}: {len(assets)} asset khớp mã băm. Ghi AI_STATE/docs, commit, push, rồi `cleanup`.")
    return 0


def cmd_cleanup(_args) -> int:
    release = version()
    place = paths(release)
    base = place["base"]
    if not (place["evidence"] / "published.json").is_file():
        return fail("chưa phát hành bản này; không xóa candidate")
    registry = tooling()
    from work_paths import mark_artifacts_missing_under, set_artifact_status
    if place["source"].exists():
        subprocess.run(["git", "-C", str(ROOT), "worktree", "remove", "--force", str(place["source"])], check=True)
    subprocess.run(["git", "-C", str(ROOT), "worktree", "prune"], check=True)
    manifest, _raw, errors = registry._strict_registry_snapshot()
    if errors:
        return fail("sổ phát hành hỏng")
    for entry in manifest["artifacts"]:
        if str(entry.get("owner") or "") == f"release-{release}" and str(entry.get("lifecycle") or "").upper() not in ("DISPOSABLE", "MISSING"):
            set_artifact_status(str(entry["id"]), "DISPOSABLE", lifecycle="DISPOSABLE")
    if not base.is_dir() or base.resolve() != base or base.is_junction():
        return fail(f"{base} không phải thư mục candidate thật")
    deleted: list = []
    reason = f"post-release cleanup of the published {release} candidate; assets are public, evidence stays in TEST_RUN/agent-evidence"
    if not registry.safe_rmtree(base, deleted, reason=reason, allow_registered_disposable=True):
        return fail("công cụ dọn từ chối xóa candidate")
    proof = registry._proof_from_deleted_record(deleted[-1], deleted_by="release/release.py", evidence_source="safe_rmtree")
    mark_artifacts_missing_under(base, purpose="post-release cleanup", deletion_provenance=proof)
    snapshot = registry._project_size_snapshot()
    print("non_exempt_bytes", snapshot["non_exempt_bytes"], "within_limit", snapshot["within_limit"])
    return 0


def main(argv: list[str] | None = None) -> int:
    sys.path.insert(0, str(RELEASE))
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="step", required=True)
    for name, handler in (("secrets", cmd_secrets), ("status", cmd_status), ("epoch", cmd_epoch), ("baselines", cmd_baselines),
                          ("update-test", cmd_update_test), ("cleanup", cmd_cleanup)):
        sub.add_parser(name).set_defaults(handler=handler)
    bump = sub.add_parser("bump")
    bump.add_argument("version")
    bump.add_argument("--why", required=True, help="one ASCII line: what this release changes")
    bump.set_defaults(handler=cmd_bump)
    publish = sub.add_parser("publish")
    publish.add_argument("--fresh", action="store_true", help="remove an unfinished publish of this version first")
    publish.add_argument("--without-report-channel", action="store_true", help="trial build on a machine without the private files; cannot be released")
    publish.set_defaults(handler=cmd_publish)
    gate = sub.add_parser("gate")
    gate.add_argument("--install", help="another disposable installed copy to drive")
    gate.set_defaults(handler=cmd_gate)
    github = sub.add_parser("github")
    github.add_argument("--notes-file", required=True)
    github.set_defaults(handler=cmd_github)
    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
