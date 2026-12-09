"""WPF workflow + path picker tests (console harness, no NuGet)."""

from __future__ import annotations
import re

import sys
from pathlib import Path

def _tests_lib_on_path() -> None:
    cur = Path(__file__).resolve().parent
    while cur.name != "tests" and cur.parent != cur:
        cur = cur.parent
    lib = cur / "lib"
    p = str(lib)
    if p not in sys.path:
        sys.path.insert(0, p)
    tools = cur / "tools"
    p = str(tools)
    if p not in sys.path:
        sys.path.insert(0, p)

_tests_lib_on_path()
from bootstrap import bootstrap
TESTS, ROOT, LIB = bootstrap(__file__)

import subprocess
import os
import xml.etree.ElementTree as ET
import unittest
import unittest.mock
from pathlib import Path
from uuid import uuid4

from cleanup_work_artifacts import cleanup_after_test
from work_paths import ambient_scope, new_scope_id, register_artifacts
from tests.lib import path_hygiene
from tests.lib.dev_environment import dotnet_executable, nuget_cache

DEV_RUN_ROOT = Path(os.environ.get("VNTEXT_DEV_RUN_ROOT", str(ROOT / "DEV_RUN"))).expanduser()
DOTNET = dotnet_executable()
WORKFLOW_PROJECT = ROOT / "wpf_app" / "VNText.Studio.Workflow.Tests"
DOTNET_LAYOUT_VERSION = os.environ.get("VNTEXT_DOTNET_FRAMEWORK_VERSION", "8.0.30")
APPHOST_PACK_VERSION = os.environ.get("VNTEXT_APPHOST_PACK_VERSION", "10.0.12")


def _raw_registry_paths() -> dict[str, tuple[str, int]]:
    """Raw persistent PATH values and registry kinds (User and Machine); read-only."""
    import winreg

    out = {}
    for name, hive, sub in (
        ("user", winreg.HKEY_CURRENT_USER, "Environment"),
        ("machine", winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
    ):
        with winreg.OpenKey(hive, sub) as key:
            value, kind = winreg.QueryValueEx(key, "Path")
        out[name] = (value, kind)
    return out


def _harness_env(work_root: Path) -> dict[str, str]:
    env = os.environ.copy()
    env.setdefault("VNTEXT_WORKER_CWD", str(ROOT))
    # The publish regression runner may itself be the portable Release venv.
    # Pass that exact interpreter through the dev/test seam so the WPF harness
    # never falls back to a stale system Python path.
    env["VNTEXT_WORKER_PYTHON"] = sys.executable
    runtime = work_root / "runtime"
    appdata = runtime / "appdata"
    localappdata = runtime / "localappdata"
    dotnet_home = runtime / "dotnet"
    temp = runtime / "temp"
    nuget_packages = nuget_cache()
    nuget_http_cache = runtime / "nuget-http-cache"
    cache = runtime / "cache"
    nuget_packages.mkdir(parents=True, exist_ok=True)
    env["APPDATA"] = str(appdata)
    env["LOCALAPPDATA"] = str(localappdata)
    env["DOTNET_CLI_HOME"] = str(dotnet_home)
    env["DOTNET_ROOT"] = str(DOTNET.parent)
    env["DOTNET_SKIP_FIRST_TIME_EXPERIENCE"] = "1"
    # Explicit process-only guard: first-use must never add the fresh CLI home's tools dir to the persistent User PATH.
    env["DOTNET_ADD_GLOBAL_TOOLS_TO_PATH"] = "0"
    # Process-only: retained stale `.dotnet\tools` homes in the persistent User PATH are not passed to the harness.
    path_hygiene.sanitize_env_path(env, ROOT)
    env["DOTNET_CLI_TELEMETRY_OPTOUT"] = "1"
    env["DOTNET_MULTILEVEL_LOOKUP"] = "0"
    env["NUGET_PACKAGES"] = str(nuget_packages)
    env["NUGET_HTTP_CACHE_PATH"] = str(nuget_http_cache)
    env["TEMP"] = env["TMP"] = env["TMPDIR"] = str(temp)
    env["HF_HOME"] = str(cache / "huggingface")
    env["HF_HUB_CACHE"] = str(cache / "huggingface" / "hub")
    env["TRANSFORMERS_CACHE"] = str(cache / "huggingface" / "transformers")
    env["TORCH_HOME"] = str(cache / "torch")
    env["VNTEXT_DIRECT_GPU_ROOT"] = str(cache / "gpu")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["VNTEXT_LOCALAPPDATA"] = str(localappdata)
    env["VNTEXT_WPF_TEST_WORK_ROOT"] = str(work_root)
    for name in ("VNTEXT_WPF_BASELINE_EXE", "VNTEXT_WPF_CANDIDATE_EXE", "VNTEXT_WPF_FUTURE_EXE"):
        if os.environ.get(name):
            env[name] = os.environ[name]
        else:
            env.pop(name, None)
    return env


def _run_harness(env: dict[str, str], artifacts_root: Path, args: list[str] | None = None) -> subprocess.CompletedProcess[str]:
    apphost = artifacts_root / "bin" / "VNText.Studio.Workflow.Tests" / "release" / "VNText.Studio.Workflow.Tests.exe"
    if not apphost.is_file():
        raise AssertionError(f"workflow harness apphost missing: {apphost}")
    runtime_env = env.copy()
    runtime_env["DOTNET_ROOT"] = str(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "dotnet")
    if args is not None:
        run_args = args
    elif env.get("VNTEXT_WPF_GITHUB_HANDOFF_ONLY") == "1":
        run_args = ["--github-handoff-only"]
    elif env.get("VNTEXT_WPF_FULL_APP_UPDATE_ONLY") == "1":
        run_args = ["--full-app-update-only"]
    elif env.get("VNTEXT_WPF_PREFERENCES_ONLY") == "1":
        run_args = ["--preferences-only"]
    elif env.get("VNTEXT_WPF_PROGRESS_ONLY") == "1":
        run_args = ["--progress-only"]
    else:
        run_args = []
    return subprocess.run(
        [str(apphost), *run_args],
        cwd=str(ROOT),
        env=runtime_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        # The first window of a run in a fresh LOCALAPPDATA rebuilds the WPF font cache (224 s measured on a slow remote session), so 300 s timed out at random.
        timeout=900,
    )


def _build_versioned_exe_fixture(
    project_root: Path,
    artifacts_root: Path,
    version: str,
    nuget_config: Path,
    layout_targets: Path,
) -> Path:
    project = project_root / "UpdateVersionFixture.csproj"
    project.write_text(
        "<Project Sdk=\"Microsoft.NET.Sdk\"><PropertyGroup>"
        "<OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework>"
        f"<Version>{version}</Version><InformationalVersion>{version}</InformationalVersion>"
        f"<AssemblyVersion>{version}.0</AssemblyVersion><FileVersion>{version}.0</FileVersion>"
        "<IncludeSourceRevisionInInformationalVersion>false</IncludeSourceRevisionInInformationalVersion>"
        "</PropertyGroup></Project>\n",
        encoding="utf-8",
    )
    (project_root / "Program.cs").write_text(
        "internal static class Program { private static int Main() => 0; }\n",
        encoding="utf-8",
    )
    build = subprocess.run(
        [
            str(DOTNET),
            "build",
            str(project),
            "-c",
            "Release",
            "--artifacts-path",
            str(artifacts_root),
            "-p:RestoreConfigFile=" + str(nuget_config),
            "-p:DirectoryBuildTargetsPath=" + str(layout_targets),
            "-p:RestorePackagesPath=" + str(nuget_cache()),
            "-p:NuGetAudit=false",
            "-p:UseSharedCompilation=false",
        ],
        cwd=str(ROOT),
        env=_harness_env(project_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    if build.returncode:
        raise AssertionError(build.stdout + build.stderr)
    executable = artifacts_root / "bin" / "UpdateVersionFixture" / "release" / "UpdateVersionFixture.exe"
    if not executable.is_file():
        raise AssertionError(f"versioned updater test fixture missing: {executable}")
    return executable


class WpfWorkflowTests(unittest.TestCase):
    def test_translate_preflight_validates_the_selected_csv(self):
        workflow = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.Workflow.cs").read_text(encoding="utf-8")
        run = workflow[workflow.index("private async void RunTranslate()"):workflow.index("private void ExportCloudRepairPackage()")]
        self.assertIn("var csv = ResolveActiveCsvPath();", run)
        self.assertIn("CsvPackageValidator.Validate(csv, requireTranslations: false)", run)
        self.assertIn("if (!validation.Ok && !imageOnly)", run)
        self.assertIn("BuildTranslateParameters(csv)", run)
        self.assertNotIn("WorkflowStatus.Evaluate", run)

    def test_completion_notifications_use_the_app_theme_surface(self):
        window = (ROOT / "wpf_app" / "VNText.Studio.App" / "MainWindow.xaml.cs").read_text(encoding="utf-8")
        self.assertIn("vm.ShowCompletionToast(next)", window)
        self.assertIn("dialog.ShowDialog()", window)
        self.assertIn("DispatcherPriority.ContextIdle", window)
        self.assertNotIn("MessageBox.Show(", window[window.index("private void OnCompletionRequested"):window.index("private void MainWindow_SizeChanged")])

    def test_harness_env_forces_process_only_global_tools_guard_over_any_inherited_value(self):
        for label, inherited in (("missing", None), ("stale_one", "1"), ("malicious_true", "true"), ("empty", "")):
            with self.subTest(inherited=label):
                before = dict(os.environ)
                patched = {k: v for k, v in os.environ.items() if k != "DOTNET_ADD_GLOBAL_TOOLS_TO_PATH"}
                if inherited is not None:
                    patched["DOTNET_ADD_GLOBAL_TOOLS_TO_PATH"] = inherited
                with unittest.mock.patch.dict(os.environ, patched, clear=True):
                    env = _harness_env(ROOT / "TEST_RUN" / "vntext-guard-probe-never-created")
                    caller_value = os.environ.get("DOTNET_ADD_GLOBAL_TOOLS_TO_PATH")
                self.assertEqual("0", env["DOTNET_ADD_GLOBAL_TOOLS_TO_PATH"])
                self.assertEqual(inherited, caller_value)  # the caller's own mapping is not rewritten
                self.assertEqual(before, dict(os.environ))

    def test_real_sdk_first_use_in_two_fresh_cli_homes_never_touches_persistent_path(self):
        import hashlib
        import json

        if os.name != "nt":
            self.skipTest("Windows registry PATH invariant")
        if not DOTNET.is_file():
            self.skipTest(f".NET SDK 10 is not installed at {DOTNET}")
        import winreg

        from release import dev_bootstrap
        from work_paths import work_temp_dir

        before = _raw_registry_paths()
        process_path_before = os.environ.get("PATH", "")
        homes = []
        results = []
        runs = []
        # Home A: the real owned test-harness environment (SKIP_FIRST_TIME removed so first use genuinely runs).
        # Home B: the bootstrap/runner boundary with an explicit stale inherited value.
        # Home C: the harness boundary again, while the inherited PATH carries a stale repo-owned `.dotnet\\tools` entry (as the
        # persistent User PATH did before the repair): the SDK child must never receive it, and first use must still add nothing.
        stale_entry = str(ROOT / "TEST_RUN" / ("wpf_workflow_" + "0" * 32) / "runtime" / "dotnet" / ".dotnet" / "tools")
        for label, inherited in (("harness_stale_one", "1"), ("bootstrap_malicious_true", "true"), ("harness_polluted_inherited_path", "false")):
            work_root = work_temp_dir(f"dotnet-path-guard-{label}")
            homes.append(work_root)
            inherited_env = {"DOTNET_ADD_GLOBAL_TOOLS_TO_PATH": inherited}
            if label == "harness_polluted_inherited_path":
                inherited_env["PATH"] = os.environ.get("PATH", "") + ";" + stale_entry
            with unittest.mock.patch.dict(os.environ, inherited_env):
                if label.startswith("harness"):
                    env = _harness_env(work_root)
                    if label == "harness_polluted_inherited_path":
                        child_path = env.get("PATH", env.get("Path", ""))
                        self.assertNotIn(stale_entry.lower(), [e.lower() for e in child_path.split(";")])
                        self.assertGreater(len(child_path.split(";")), 3)
                    env.pop("DOTNET_SKIP_FIRST_TIME_EXPERIENCE", None)
                    cli_home = Path(env["DOTNET_CLI_HOME"])
                    self.assertEqual("0", env["DOTNET_ADD_GLOBAL_TOOLS_TO_PATH"])
                    receipt = dev_bootstrap.run([str(DOTNET), "new", "list"], env=env)
                else:
                    cli_home = work_root / "dotnet-home"
                    os.environ.pop("DOTNET_SKIP_FIRST_TIME_EXPERIENCE", None)
                    os.environ.update(
                        DOTNET_CLI_HOME=str(cli_home), APPDATA=str(work_root / "appdata"),
                        LOCALAPPDATA=str(work_root / "localappdata"), DOTNET_CLI_TELEMETRY_OPTOUT="1",
                        DOTNET_MULTILEVEL_LOOKUP="0", DOTNET_ADD_GLOBAL_TOOLS_TO_PATH=inherited,
                    )
                    receipt = dev_bootstrap.run([str(DOTNET), "new", "list"])  # inherited-environment boundary
                    self.assertEqual(inherited, os.environ["DOTNET_ADD_GLOBAL_TOOLS_TO_PATH"])  # caller env unchanged
            self.assertEqual(0, receipt["exit_code"], receipt["stderr"][-400:])
            sentinels = sorted(p.name for p in (cli_home / ".dotnet").glob("*dotnetFirstUseSentinel"))
            self.assertTrue(sentinels, f"first-use did not run in {cli_home}")
            self.assertFalse((cli_home / ".dotnet" / "tools").exists(), "global tools directory created")
            runs.append({"home": str(cli_home), "inherited_guard": inherited, "exit_code": receipt["exit_code"], "first_use_sentinels": sentinels})
        self.assertEqual(3, len({r["home"] for r in runs}))               # three distinct fresh homes, three real first uses
        after = _raw_registry_paths()
        self.assertEqual(before, after)  # exact raw value and registry kind, User and Machine
        self.assertEqual(process_path_before, os.environ.get("PATH", ""))  # this process's PATH is unchanged too
        for scope in before:
            self.assertEqual(before[scope][0].count(".dotnet"), after[scope][0].count(".dotnet"))
            for home in homes:
                self.assertNotIn(str(home).lower(), after[scope][0].lower())
        receipt_path = os.environ.get("VNTEXT_DOTNET_PATH_RECEIPT")
        if receipt_path:
            Path(receipt_path).write_text(json.dumps({
                "command": "dotnet new list (SDK first use, SKIP_FIRST_TIME_EXPERIENCE removed)",
                "sdk": str(DOTNET), "runs": runs,
                "path_before": {k: {"length": len(v[0]), "kind": v[1], "sha256": hashlib.sha256(v[0].encode("utf-8")).hexdigest()} for k, v in before.items()},
                "path_after": {k: {"length": len(v[0]), "kind": v[1], "sha256": hashlib.sha256(v[0].encode("utf-8")).hexdigest()} for k, v in after.items()},
                "identical": before == after,
            }, indent=2), encoding="utf-8")

    def test_translate_model_tooltip_is_scoped_to_its_description(self):
        xaml = (ROOT / "wpf_app" / "VNText.Studio.App" / "MainWindow.xaml").read_text(encoding="utf-8")
        styles = (ROOT / "wpf_app" / "VNText.Studio.App" / "Themes" / "ControlStyles.xaml").read_text(encoding="utf-8")
        self.assertNotIn('ToolTip="Dịch bằng mô hình đã có trên máy, không gửi nội dung lên mạng."', xaml)
        self.assertIn('Text="Dịch Anh → Việt trên máy" ToolTip="Dịch Anh → Việt ngay trên máy, không gửi dữ liệu đi đâu."', xaml)
        tooltip_style = styles.split('<Style TargetType="ToolTip">', 1)[1].split('</Style>', 1)[0]
        self.assertIn('Value="400"', tooltip_style)
        self.assertIn('CornerRadius="8"', tooltip_style)
        self.assertIn("DropShadowEffect", tooltip_style)
        self.assertIn('TextWrapping="Wrap"', tooltip_style)

    def test_workflow_options_are_not_duplicated(self):
        xaml = (ROOT / "wpf_app" / "VNText.Studio.App" / "MainWindow.xaml").read_text(encoding="utf-8")
        glossary_probe = (ROOT / "wpf_app" / "VNText.Studio.App" / "Services" / "BulkGlossaryUiProbe.cs").read_text(encoding="utf-8")
        for option in (
            'Content="Ghi đè bản dịch cũ"',
            'Content="Duyệt bản dịch trước khi tạo bản Việt hóa"',
        ):
            with self.subTest(option=option):
                self.assertEqual(xaml.count(option), 1)
        self.assertIn('x:Name="GlossaryOverlay"', xaml)
        self.assertIn('Click="GlossaryEditButton_Click"', xaml)
        self.assertIn('PreviewKeyDown="GlossaryOverlay_PreviewKeyDown"', xaml)
        self.assertIn('FindName("GlossaryEditButton")', glossary_probe)
        self.assertIn("overlay?.Visibility == Visibility.Visible", glossary_probe)

    def test_renpy_tool_options_are_conditional_and_explain_partial_extraction(self):
        xaml = (ROOT / "wpf_app" / "VNText.Studio.App" / "MainWindow.xaml").read_text(encoding="utf-8")
        view_model = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.cs").read_text(encoding="utf-8")
        recovery = (ROOT / "wpf_app" / "VNText.Studio.App" / "Services" / "RenpySdkRecovery.cs").read_text(encoding="utf-8")
        workflow_tests = (ROOT / "wpf_app" / "VNText.Studio.Workflow.Tests" / "Program.cs").read_text(encoding="utf-8")
        worker = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.Worker.cs").read_text(encoding="utf-8")
        # Owner 2026-11-02: no duplicated SDK explanation/action block on Extract; resources live in Settings > Data.
        self.assertNotIn('x:Name="RenpySdkOptionsPanel"', xaml)
        self.assertNotIn("Game Ren'Py được nhận diện", xaml)
        self.assertNotIn("Tiếp tục, chỉ xuất để xem lại", xaml)
        self.assertNotIn('x:Name="ExtractOptionsPanel"', xaml)
        self.assertNotIn("Tuỳ chọn trích xuất", xaml)
        self.assertNotIn("Tách dòng cần duyệt", xaml)
        self.assertIn("RenpyGameDetector.HasSdkRecoveryEvidence", view_model)
        self.assertIn("Lấy text chưa đầy đủ do thiếu công cụ Ren'Py", worker)
        self.assertIn("Chọn công cụ…", xaml)      # choosing an installed SDK is a Settings > Data action
        self.assertNotIn("Tải công cụ rồi lấy text", xaml)
        self.assertNotIn("không dùng parser thay thế", xaml)
        self.assertIn('"missing" => "Chưa dùng được công cụ Ren’Py 8.5.3.', recovery)
        self.assertIn('"ready" => "Công cụ Ren’Py 8.5.3 đã sẵn sàng."', recovery)
        self.assertIn("RenpySdkRecovery.ResolveAction", worker)
        self.assertIn("RenpySdkRecovery_StatusRequiresSuccessfulEvidence", workflow_tests)

    def test_resources_card_owns_its_progress_and_cancel(self):
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        xaml = (app / "MainWindow.xaml").read_text(encoding="utf-8")
        resources = (app / "ViewModels" / "MainViewModel.Resources.cs").read_text(encoding="utf-8")
        card = xaml[xaml.index('Text="Chuẩn bị thành phần sau khi cài ứng dụng"'):xaml.index('x:Name="ResourceProgressText"')]
        self.assertIn('Command="{Binding CancelResourcesCommand}"', card)
        self.assertNotIn('Command="{Binding CancelCommand}"', card)
        self.assertIn("Value=\"{Binding ResourceProgressPercent, Mode=OneWay}\"", card)
        self.assertNotIn("Binding ProgressPercent", card)
        self.assertNotIn("Binding ProgressSubtitle", card)
        self.assertEqual(3, xaml.count("Binding ResourcesActive"))     # cancel, bar and text show only for the resources task
        self.assertIn('public bool ResourcesActive => Busy && _runningTask == "resources";', resources)
        self.assertIn("if (!ResourcesActive) return;", resources)
        main = (app / "ViewModels" / "MainViewModel.Workflow.cs").read_text(encoding="utf-8")
        self.assertIn("separate_review = true,", main)
        self.assertNotIn("separate_review = SeparateReview", main)

    def test_extract_journal_is_inline_complete_and_run_scoped(self):
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        xaml = (app / "MainWindow.xaml").read_text(encoding="utf-8")
        journal = (app / "ViewModels" / "MainViewModel.Journal.cs").read_text(encoding="utf-8")
        runs = (app / "ViewModels" / "MainViewModel.ExtractRunLog.cs").read_text(encoding="utf-8")
        card = xaml[xaml.index('x:Name="ExtractLogCard"'):xaml.index('<!-- Translate page -->')]
        self.assertNotIn("lịch sử đầy đủ ở mục Nhật ký bên trái", xaml)
        self.assertIn("{Binding ExtractLogTitle}", card)
        self.assertIn('x:Name="ExtractLogList"', card)
        self.assertIn('VirtualizingPanel.IsVirtualizing="True"', card)                  # every line reachable, only visible rows realised
        self.assertIn('x:Name="ExtractRunSelector"', card)                              # earlier runs inline
        self.assertNotIn("<Expander", card)
        self.assertNotIn("RemoveAt(0)", runs)                                           # no eviction of the run
        self.assertNotIn("Count > 200", runs)
        self.assertIn('"extract" or "analyze" => WorkflowTabs.Extract', journal)      # the automatic analysis is a run of the same Extract journal
        for other in ('"resources"', '"image_inventory"', '"image_extract"', '"image_batch"'):
            self.assertNotIn(other + " or", journal[journal.index("LogOwner"):journal.index("BeginTaskLog")].split("WorkflowTabs.Translate")[0])
        self.assertIn("IsLiveExtractRun(id)", runs)
        self.assertIn("FileShare.ReadWrite", runs)

    def test_app_has_no_collapsible_disclosures_and_journals_are_titled_nhat_ky(self):
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        xaml = (app / "MainWindow.xaml").read_text(encoding="utf-8")
        panel = (app / "Controls" / "ImageWorkspacePanel.xaml").read_text(encoding="utf-8")
        for name, text in (("MainWindow.xaml", xaml), ("ImageWorkspacePanel.xaml", panel)):
            # 0.1.37 (Owner UX review): the only disclosure is the closed "Tùy chọn nâng cao" on the build page.
            self.assertEqual(1 if name == "MainWindow.xaml" else 0, text.count("<Expander"), name)
            self.assertEqual(1 if name == "MainWindow.xaml" else 0, text.count("IsExpanded="), name)
            if name == "MainWindow.xaml":
                self.assertIn('<Expander x:Name="PatchAdvancedExpander"', text)
                self.assertIn('IsExpanded="False"', text)
        for card in ("TranslateLogCard", "PatchLogCard"):
            block = xaml[xaml.index(f'x:Name="{card}"'):xaml.index(f'x:Name="{card}"') + 900]
            self.assertIn('Text="Nhật ký"', block)
        self.assertNotIn("Nhật ký lấy text", xaml)
        ui_text = (app / "Services" / "UiText.cs").read_text(encoding="utf-8")
        self.assertNotIn("Nhật ký lấy text", ui_text)
        self.assertIn('["Nhật ký"] = "Journal"', ui_text)
        runs = (app / "ViewModels" / "MainViewModel.ExtractRunLog.cs").read_text(encoding="utf-8")
        self.assertIn('UiText.Translate("Nhật ký")', runs)
        # content that used to hide behind a header is still reachable and bounded
        self.assertIn('x:Name="PatchDiagnosticsPanel"', xaml)
        self.assertIn('x:Name="TranslateLogScrollViewer"', xaml)
        self.assertIn('x:Name="PatchLogScrollViewer"', xaml)
        # About: author/license keep the destination cards' hover and keyboard-focus language but remain non-clickable
        style = xaml[xaml.index('x:Key="AboutInfoSurfaceStyle"'):xaml.index("</Window.Resources>")]
        self.assertIn('<Trigger Property="IsMouseOver" Value="True">', style)
        self.assertIn('<Trigger Property="IsKeyboardFocused" Value="True">', style)
        self.assertIn('ctrl:HoverMotion.Kind" Value="AboutCard"', style)
        for label in ("Tác giả: Calanh", "Giấy phép: Apache-2.0"):
            card = xaml[xaml.index(f'AutomationProperties.Name="{label}"') - 260:xaml.index(f'AutomationProperties.Name="{label}"') + 40]
            self.assertIn("AboutInfoSurfaceStyle", card)
            self.assertNotIn("<Button", card)           # no invented link or command

    def test_nested_log_wheel_and_follow_never_trap_or_pull_the_page(self):
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        router = (app / "Services" / "NestedScrollRouter.cs").read_text(encoding="utf-8")
        window = (app / "MainWindow.xaml.cs").read_text(encoding="utf-8")
        self.assertIn("NestedScrollRouter.Attach(ExtractLogList)", window)
        self.assertIn("NestedScrollRouter.Attach(TranslateLogScrollViewer)", window)
        self.assertIn("NestedScrollRouter.Attach(PatchLogScrollViewer)", window)
        self.assertIn("ScrollToBottom()", router)            # follow scrolls the log itself
        self.assertNotIn("ScrollIntoView", router + window)  # ScrollIntoView/BringIntoView would drag the outer page
        self.assertIn("RequestBringIntoView", router)
        self.assertIn("MouseWheelEvent", router)             # the wheel step continues to the page at the log's boundary
        harness = (ROOT / "wpf_app" / "VNText.Studio.Workflow.Tests" / "Program.cs").read_text(encoding="utf-8")
        self.assertIn("--scroll-routing-fixture", harness)

    def test_limitations_map_to_a_neutral_warning_and_only_failures_to_the_red_error(self):
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        xaml = (app / "MainWindow.xaml").read_text(encoding="utf-8")
        worker = (app / "ViewModels" / "MainViewModel.Worker.cs").read_text(encoding="utf-8")
        persistent = (app / "ViewModels" / "MainViewModel.PersistentError.cs").read_text(encoding="utf-8")
        event = (app / "Models" / "WorkerEvent.cs").read_text(encoding="utf-8")
        banner = xaml[xaml.index('x:Name="ExtractErrorBanner"'):xaml.index('x:Name="ExtractLogCard"')]
        self.assertIn('Binding PersistentErrorIsWarning', banner)
        self.assertIn('WarningBrush', banner)                                       # the warning is amber, the error stays red
        self.assertIn('ErrorBrush', banner)
        self.assertNotIn('BorderBrush="{DynamicResource ErrorBrush}"', banner)      # a local value would beat the warning trigger
        self.assertIn('evt.Severity == "error"', worker)
        self.assertIn("RecordPersistentNotice(\"extract\"", worker)
        self.assertIn("RecordPersistentError(\"extract\"", worker)
        self.assertIn('"[cảnh báo] "', worker)
        self.assertIn('Cảnh báo {0} lúc {1}', persistent)
        self.assertIn('public string Severity', event)
        protocol = (ROOT / "vntext_worker" / "protocol.py").read_text(encoding="utf-8")
        runners = (ROOT / "vntext_worker" / "task_runners.py").read_text(encoding="utf-8")
        self.assertIn('severity in ("ok", "warning", "error")', protocol)
        self.assertIn('"severity",', runners)
        extract = (ROOT / "vntext" / "renpy_extract.py").read_text(encoding="utf-8")
        self.assertNotIn('stats["errors"].append("Archived', extract)               # expected limits never enter the error list
        self.assertIn("ARCHIVE_SOURCE_RUNTIME_UNPROVEN", extract)

    def test_release_0114_ui_fixes_stay_wired(self):
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        xaml = (app / "MainWindow.xaml").read_text(encoding="utf-8")
        csv_vm = (app / "ViewModels" / "MainViewModel.CsvEditor.cs").read_text(encoding="utf-8")
        styles = (app / "Themes" / "ControlStyles.xaml").read_text(encoding="utf-8")
        tokens = (app / "Themes" / "DesignTokens.xaml").read_text(encoding="utf-8")
        appearance = (app / "Services" / "UiAppearance.cs").read_text(encoding="utf-8")
        dialog = (app / "Services" / "AppDialogWindow.cs").read_text(encoding="utf-8")
        journal = (app / "JournalWindow.cs").read_text(encoding="utf-8")
        update = (app / "UpdateWindow.cs").read_text(encoding="utf-8")
        main_code = (app / "MainWindow.xaml.cs").read_text(encoding="utf-8")
        # (2) a rejected CSV never blanks the open document: the early clear is gone and the error is inline
        self.assertNotIn("ClearSilentThenNotify", csv_vm)
        self.assertIn("FailCsvEditorLoad(pathCopy, err);", csv_vm)
        self.assertIn('x:Name="CsvEditorLoadErrorBanner"', xaml)
        # (3) the save result carries count, reason and fills the status column
        self.assertIn("ApplyValidationFromBatch(validation.IssuesByKey", csv_vm)
        self.assertIn("BuildCsvWarningSummary(validation)", csv_vm)
        # (4) bulk preview is readable: scrolls instead of a 54 DIP clip
        self.assertNotIn('MaxHeight="54"', xaml)
        self.assertIn('x:Name="CsvBulkPreviewScroll"', xaml)
        # (7) one backdrop and one scale rule for every modal, the glossary overlay included
        self.assertIn("internal static readonly Color BackdropColor", dialog)
        for source in (dialog, journal, update):
            self.assertIn("UiAppearance.Scaled", source)
        self.assertNotIn("Color.FromArgb(155,15,23,42)", journal)
        self.assertIn("SetGlossaryBackdrop(true)", main_code)
        self.assertIn("ModalBackdrop.BlurBackground(root, GlossaryOverlay", main_code)
        self.assertNotIn("foreach (UIElement child in root.Children)", main_code)   # blur policy lives in ModalBackdrop only
        toast_layer = xaml[xaml.index("Panel.ZIndex=\"200\""):xaml.index("x:Name=\"GlossaryOverlay\"")]
        self.assertIn("ToastMessage", toast_layer)                                   # the toast host sits above the overlay (z 200 > 100)
        self.assertIn('Background="#8C181F2D"', xaml)
        self.assertIn("UiAppearance.Scale = vm.UiScale;", main_code)
        # (8) primary fill is blue to cyan with elevation, disabled stays flat, commands and geometry untouched
        self.assertIn('x:Key="PrimaryFillBrush"', tokens)
        self.assertIn('x:Key="PrimaryElevation"', tokens)
        self.assertIn('DynamicResource PrimaryFillBrush', styles)
        self.assertIn('Property="Effect" Value="{x:Null}"', styles)
        self.assertIn('"PrimaryFillBrush"', appearance)
        # (9) wording, local time and the badge
        for old in ("Open nhật ký", "Copy Vị trí tệp", "Copy khắc phục lỗi"):
            self.assertNotIn(old, journal)
        self.assertIn("UiText.FormatLocalTime(", journal)
        self.assertNotIn('Text="Chạy trên máy"', xaml)
        self.assertIn("{Binding LocalProcessingLabel}", xaml)

    @staticmethod
    def _contrast(foreground: str, background: str) -> float:
        def luminance(color: str) -> float:
            color = color.lstrip("#")
            channels = [int(color[index:index + 2], 16) / 255 for index in (0, 2, 4)]
            linear = [value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
            return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
        high, low = sorted((luminance(foreground), luminance(background)), reverse=True)
        return (high + 0.05) / (low + 0.05)

    def test_style_system_sizes_hover_about_modal_and_labels_are_shared(self):
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        xaml = (app / "MainWindow.xaml").read_text(encoding="utf-8")
        styles = (app / "Themes" / "ControlStyles.xaml").read_text(encoding="utf-8")
        tokens = (app / "Themes" / "DesignTokens.xaml").read_text(encoding="utf-8")
        appearance = (app / "Services" / "UiAppearance.cs").read_text(encoding="utf-8")
        journal = (app / "JournalWindow.cs").read_text(encoding="utf-8")
        dialog = (app / "Services" / "AppDialogWindow.cs").read_text(encoding="utf-8")
        update = (app / "UpdateWindow.cs").read_text(encoding="utf-8")
        image = (app / "Controls" / "ImageWorkspacePanel.xaml").read_text(encoding="utf-8")
        # Dynamic update chrome is an app message (native 0.1.17 finding: UiText.Apply replayed the first catalog string at READY)
        self.assertIn("UiText.SetAppText(_status, TextBlock.TextProperty,", update)
        self.assertIn("UiText.SetAppText(_primary, AutomationProperties.NameProperty, state.PrimaryLabel)", update)
        self.assertIn("UiText.SetAppText(_later, ContentControl.ContentProperty,", update)
        self.assertIn("UiText.SetAppText(_later, AutomationProperties.NameProperty, laterLabel)", update)      # same state as the visible label (success dialog UIA name was "Huy")
        # (1) two shared sizes; Primary and Outline share the standard one, compact is explicit
        self.assertIn('x:Key="UiControlHeightStandard">36<', tokens)
        self.assertIn('x:Key="UiControlHeightCompact">30<', tokens)
        self.assertEqual(2, styles.count('Property="MinHeight" Value="{StaticResource UiControlHeightStandard}"'))
        for key in ("GuiPrimaryButtonStyle", "GuiOutlineButtonStyle"):
            block = styles[styles.index('x:Key="%s"' % key):]
            block = block[:block.index("</Style>")]
            self.assertIn('Property="VerticalAlignment" Value="Center"', block, key)
        self.assertIn('x:Key="CompactOutlineButton"', styles)
        self.assertIn('Property="MinHeight" Value="{StaticResource UiControlHeightCompact}"', styles)
        self.assertIn('x:Name="ExtractRunButton" Style="{StaticResource PrimaryButton}" Margin="4" Command="{Binding RunExtractCommand}"', xaml)
        self.assertNotIn("Height=38", journal)
        self.assertNotIn('Padding="14,7"', image)
        # (2) the Journal toggle/buttons use a theme pair, not the hard-coded light hover
        self.assertNotIn("JournalHoverBrush", journal)
        self.assertNotIn("240,246,252", journal)
        self.assertEqual(2, journal.count('Value="{DynamicResource HoverSurfaceBrush}"'))
        self.assertGreaterEqual(journal.count('<Setter Property="Foreground" Value="{DynamicResource InkBrush}"/>'), 4)
        self.assertIn('Property="FocusVisualStyle" Value="{DynamicResource KeyboardFocusStyle}"', journal)
        for theme, ink, hover in (("light", "#111827", "#F0F6FC"), ("dark", "#EDF1F7", "#354258")):
            self.assertIn(hover.lstrip("#"), (tokens + appearance).upper().replace("#", ""), theme)
            self.assertGreaterEqual(self._contrast(ink, hover), 7.0, theme)
        self.assertIn('Set("HoverSurfaceBrush", C("#F0F6FC", "#354258"))', appearance)
        # (3) the bulk action buttons size to their content
        self.assertEqual(3, xaml.count('MinWidth="96"'))
        # (4) Owner 2026-11-02: the author/license cards share the destination cards' hover and keyboard-focus language (they stay non-clickable)
        info = xaml[xaml.index('x:Key="AboutInfoSurfaceStyle"'):xaml.index("</Window.Resources>")]
        self.assertIn("HoverMotion", info)
        self.assertIn("IsMouseOver", info)
        self.assertIn("IsKeyboardFocused", info)
        self.assertIn("DropShadowEffect", info)
        destination = xaml[xaml.index('x:Key="AboutDestinationStyle"'):xaml.index('x:Key="AboutInfoSurfaceStyle"')]
        self.assertIn("HoverMotion.Kind", destination)
        self.assertIn("IsMouseOver", destination)
        # (5) the empty image workspace reserves nothing until there is data
        self.assertIn('Visibility="{Binding ImageHasPreview, Converter={StaticResource PanelBoolToVis}}"', image)
        self.assertEqual(2, image.count('Visibility="{Binding ImageHasRegions, Converter={StaticResource PanelBoolToVis}}"'))
        self.assertIn("Binding ImageEmptyHint", image)
        # (6) one modal header: title size/weight, padding and body from the same values
        self.assertIn('x:Key="UiDialogTitleSize">20<', tokens)
        self.assertIn('x:Key="UiDialogHeaderPadding">28,20,24,20<', tokens)
        self.assertIn("HeaderTitleSize = 20;", dialog)
        self.assertIn("HeaderPadding = new(28, 20, 24, 20);", dialog)
        self.assertIn("BodyPadding = new(28, 20, 28, 20);", dialog)
        for source in (journal, update):
            self.assertIn("AppDialogWindow.HeaderPadding", source)
            self.assertIn("AppDialogWindow.HeaderTitleSize", source)
            self.assertIn("AppDialogWindow.BodyPadding", source)
        self.assertIn("HeaderTitleSize, FontWeight = FontWeights.Bold", dialog)
        self.assertIn("HeaderTitleSize, FontWeight = FontWeights.Bold", update)
        self.assertIn('Padding="{StaticResource UiDialogHeaderPadding}"', xaml)
        self.assertIn('FontSize="{StaticResource UiDialogTitleSize}" FontWeight="Bold"', xaml)
        # (7) names
        self.assertNotIn("Dịch local", xaml)
        self.assertNotIn("Chọn tệp bản dịch", xaml)
        self.assertNotIn('Content="Chọn tệp"', xaml)

    def test_toast_severity_pairs_are_readable_in_both_themes_and_the_second_style_batch_is_wired(self):
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        xaml = (app / "MainWindow.xaml").read_text(encoding="utf-8")
        tokens = (app / "Themes" / "DesignTokens.xaml").read_text(encoding="utf-8")
        appearance = (app / "Services" / "UiAppearance.cs").read_text(encoding="utf-8")
        panel = (app / "Controls" / "ImageWorkspacePanel.xaml").read_text(encoding="utf-8")
        dialog = (app / "Services" / "AppDialogWindow.cs").read_text(encoding="utf-8")
        paths = (app / "ViewModels" / "MainViewModel.Paths.cs").read_text(encoding="utf-8")
        filters = (app / "Services" / "CsvFilterModes.cs").read_text(encoding="utf-8")
        # (1) every severity has its own background/foreground/border pair per theme; text >= 4.5:1, border >= 3:1
        severities = ("Info", "Success", "Warning", "Error")
        light = dict(re.findall(r'x:Key="(Toast\w+Brush)" Color="(#[0-9A-Fa-f]{6})"', tokens))
        dark = {key: night for key, _day, night in re.findall(r'Set\("(Toast\w+Brush)", C\("(#[0-9A-Fa-f]{6})", "(#[0-9A-Fa-f]{6})"\)\)', appearance)}
        self.assertEqual(12, len(light))
        self.assertEqual(12, len(dark))
        for name, palette in (("light", light), ("dark", dark)):
            for severity in severities:
                background = palette[f"Toast{severity}BackgroundBrush"]
                self.assertGreaterEqual(self._contrast(palette[f"Toast{severity}ForegroundBrush"], background), 4.5, (name, severity))
                self.assertGreaterEqual(self._contrast(palette[f"Toast{severity}BorderBrush"], background), 3.0, (name, severity))
        # the reported pair (light ink on the light warning surface) can no longer happen
        self.assertLess(self._contrast("#EDF1F7", light["ToastWarningBackgroundBrush"]), 1.5)
        self.assertNotEqual(dark["ToastWarningBackgroundBrush"].upper(), light["ToastWarningBackgroundBrush"].upper())
        toast = xaml[xaml.index("<!-- Toast -->"):xaml.index('<Grid x:Name="GlossaryOverlay"')]
        self.assertNotIn("InkBrush", toast)
        for kind, severity in (("error", "Error"), ("warning", "Warning"), ("info", "Info")):
            self.assertIn(f'Binding ToastKind}}" Value="{kind}"', toast)
            for part in ("Background", "Border", "Foreground"):
                self.assertIn(f"DynamicResource Toast{severity}{part}Brush", toast)
        for part in ("Background", "Border", "Foreground"):
            self.assertIn(f"DynamicResource ToastSuccess{part}Brush", toast)       # the default (success) pair
        # (2) the shared dialog keeps header and footer inside the work area when content grows after loading
        self.assertIn("GetMonitorInfo", dialog)
        self.assertIn("SizeChanged += (_, e) => { if (e.HeightChanged || e.WidthChanged) PositionWithinOwner(); };", dialog)
        self.assertIn("Loaded += (_, _) => { UiText.Apply(this); AttachOverlay(); PositionWithinOwner(); FocusDefault(); };", dialog)
        self.assertIn("CenterOverOwner(this, _shellOwner)", dialog)
        self.assertIn("FitToWorkArea();", dialog)
        # (3) image choices follow the theme
        self.assertIn('Foreground="{DynamicResource InkBrush}"', panel)
        self.assertIn('<Style TargetType="RadioButton" BasedOn="{StaticResource ThemedRadioButtonStyle}" />', panel)      # U2: scoped semantic templates, no stock white face
        self.assertIn('x:Key="ApproveBoxStyle" TargetType="CheckBox" BasedOn="{StaticResource ThemedCheckBoxStyle}"', panel)      # U3: approval follows the themed template and disables while a draft is invalid
        self.assertIn('Style="{StaticResource ApproveBoxStyle}"', panel)
        self.assertIn("DisabledForegroundBrush", (ROOT / "wpf_app" / "VNText.Studio.App" / "Themes" / "ControlStyles.xaml").read_text(encoding="utf-8"))
        # (4) the two Lấy text actions share one row and one centre line; the status has its own row
        self.assertNotIn('x:Name="ExtractImageTextButton"', xaml)         # the image workspace lives only in Translate; Extract has one action
        self.assertGreater(xaml.index('x:Name="ExtractRunButton"'), xaml.index('x:Name="PageActionFooter"'))   # 0.1.47: the main action lives in the always-visible footer
        self.assertIn('Grid.Row="0" Grid.Column="0" Grid.ColumnSpan="2"', xaml)
        # (5) readable filter label with the stored value untouched; the Patch picker names its own step
        self.assertIn('public const string ReviewOnly = "review_only";', filters)
        self.assertIn('new(ReviewOnly, "Cần xem lại")', filters)
        self.assertIn('PatchCsvPickerTitle = "Chọn bản dịch để tạo bản Việt hóa"', paths)
        self.assertIn("SelectedTab == WorkflowTabs.Patch ? PatchCsvPickerTitle : TranslateCsvPickerTitle", paths)
        self.assertIn('TranslateCsvPickerTitle = "Chọn bản dịch cần dịch"', paths)

    def test_polish_batch_csv_collapse_empty_states_ocr_details_and_select_sizes_are_wired(self):
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        xaml = (app / "MainWindow.xaml").read_text(encoding="utf-8")
        code = (app / "MainWindow.xaml.cs").read_text(encoding="utf-8")
        vm = (app / "ViewModels" / "MainViewModel.CsvEditor.cs").read_text(encoding="utf-8")
        panel = (app / "Controls" / "ImageWorkspacePanel.xaml").read_text(encoding="utf-8")
        journal = (app / "JournalWindow.cs").read_text(encoding="utf-8")
        # (N1) Owner 2026-11-02: no collapsible disclosure; the find/replace tools are visible whenever a CSV is open
        self.assertNotIn('x:Name="CsvBulkSummary"', xaml)
        self.assertNotIn('Content="Mở công cụ"', xaml)
        self.assertNotIn('Content="Thu gọn"', xaml)
        self.assertIn('Visibility="{Binding CsvBulkPanelVisible, Converter={StaticResource BoolToVis}}"', xaml)
        self.assertIn("public bool CsvBulkPanelVisible => CsvEditorHasDocument && (!_csvToolsTight || _csvToolsOpen);", vm)   # open whenever there is room; V1 folds it into one bar only when the MEASURED table viewport cannot keep three rows
        self.assertNotIn("ToggleCsvBulkCommand", vm)
        self.assertNotIn("ToggleCsvBulkCommand", xaml)
        self.assertIn("SetCsvLowHeight(ActualHeight / Math.Max(1, UiAppearance.Scale) < 900)", code)
        grid_start = xaml.index('x:Name="CsvEditorGrid"')
        self.assertIn("ScrollViewer.CanContentScroll=\"True\"", xaml[grid_start:grid_start + 1800])     # the table keeps its own virtualized viewport
        # (N2) CSV and glossary empty states
        self.assertIn('x:Name="CsvEmptyState"', xaml)
        self.assertIn('x:Name="CsvEmptyChooseButton"', xaml)
        self.assertIn('Visibility="{Binding CsvEditorHasDocument, Converter={StaticResource InvBoolToVis}}"', xaml)
        self.assertIn('x:Name="GlossaryEmptyState"', xaml)
        self.assertEqual(1, xaml.count('Command="{Binding AddGlossaryEntryCommand}"'))           # no second Add button
        self.assertIn("GlossaryTermTextBox.Focus()", code)
        self.assertIn('Binding GlossaryEntries.Count}" Value="0"><Setter Property="MaxHeight" Value="150" /><Setter Property="MinHeight" Value="150"', xaml)      # the empty list is compact; a filled list yields height to the detail strip
        # (N3) OCR: short lead + one safety sentence, the complete original text unchanged inside Details
        self.assertIn('x:Name="LeadText"', panel)
        self.assertIn('x:Name="SafetyText"', panel)
        self.assertIn('<Border x:Name="IntroDetails"', panel)
        details = panel[panel.index('x:Name="IntroDetails"'):panel.index("</Border>", panel.index('x:Name="IntroDetails"'))]
        for phrase in ("Tự nhận diện chữ tiếng Anh", "chỉ đọc ảnh gốc", "thư mục ngôn ngữ của game bạn chọn", "có nhật ký cài/gỡ và kiểm tra lại các tệp đã ghi"):
            self.assertIn(phrase, details)
        # (N4) selects use the two shared sizes
        self.assertNotIn('Width="150" Height="34"', xaml)
        self.assertGreaterEqual(xaml.count('Height="{StaticResource UiControlHeightStandard}"'), 5)
        self.assertIn('var compactHeight=(double)owner.FindResource("UiControlHeightCompact")', journal)
        for member in ("_files.Height=compactHeight", "_level.Height=compactHeight", "_size.Height=compactHeight"):
            self.assertIn(member, journal)
        self.assertNotIn("_files.Height=24", journal)

    def test_csv_preview_keeps_one_summary_line_and_status_uses_a_short_label_with_the_full_diagnostic(self):
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        xaml = (app / "MainWindow.xaml").read_text(encoding="utf-8")
        vm = (app / "ViewModels" / "MainViewModel.CsvEditor.cs").read_text(encoding="utf-8")
        row = (app / "Models" / "CsvEditorRow.cs").read_text(encoding="utf-8")
        # preview: summary line and the Trước/Sau examples are always visible (bounded scroller); no show/hide button
        self.assertIn('x:Name="CsvBulkPreviewSummaryText"', xaml)
        self.assertNotIn('x:Name="CsvBulkPreviewDetailButton"', xaml)
        self.assertNotIn("ToggleCsvBulkPreviewDetailCommand", xaml)
        scroll = xaml[xaml.index('x:Name="CsvBulkPreviewScroll"'):xaml.index("</ScrollViewer>", xaml.index('x:Name="CsvBulkPreviewScroll"'))]
        # 0.1.17 small-window fix: the bound is 120 at a normal height and 64 at a low height (examples beside the find/replace group) (still visible, scrollable), via the view model
        self.assertIn('MaxHeight="{Binding CsvPreviewMaxHeight}"', scroll)
        self.assertIn("public double CsvPreviewMaxHeight => CsvCompact ? 48 : 120;", (app / "ViewModels" / "MainViewModel.CsvEditor.cs").read_text(encoding="utf-8"))
        self.assertIn("CsvBulkPreviewDetailOpen", scroll)
        self.assertIn("public bool CsvBulkPreviewDetailOpen => CsvBulkHasPreviewDetail;", vm)
        # the stored preview, the Apply guard and its signature are untouched
        self.assertIn("public bool CsvBulkCanApply => _csvBulkPendingPreview is { Ok: true, Count: > 0 } &&", vm)
        self.assertIn("string.Equals(_csvBulkPendingSignature, CsvBulkSignature(), StringComparison.Ordinal);", vm)
        # status column: short label, never wrapped, full diagnostic in tooltip and accessible help; no validator change
        col = xaml[xaml.index('Header="TRẠNG THÁI"'):xaml.index("</DataGridTextColumn>", xaml.index('Header="TRẠNG THÁI"'))]
        self.assertIn('Binding="{Binding IssueShort}"', col)
        self.assertIn('TextWrapping" Value="NoWrap"', col)
        self.assertIn('TextTrimming" Value="CharacterEllipsis"', col)
        self.assertIn('ToolTip" Value="{Binding IssueDisplay, Converter={StaticResource UiTextDynamic}}"', col)
        self.assertIn('AutomationProperties.HelpText" Value="{Binding IssueDisplay, Converter={StaticResource UiTextDynamic}}"', col)
        self.assertIn('"Mất/sai mã trong {…}" => "Sai placeholder"', row)
        self.assertIn("_ => display,", row)                                     # every other diagnostic is passed through unchanged
        self.assertEqual(1, row.count('"Sai placeholder"'))
        patch_gate = (ROOT / "vntext" / "patch_gate.py").read_text(encoding="utf-8")
        self.assertIn('"placeholder mismatch": "Mất/sai mã trong {…}",', patch_gate)

    def test_csv_validation_line_has_no_local_value_that_beats_its_style_and_low_height_gaps_are_bound(self):
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        xaml = (app / "MainWindow.xaml").read_text(encoding="utf-8")
        vm = (app / "ViewModels" / "MainViewModel.CsvEditor.cs").read_text(encoding="utf-8")
        # a LOCAL TextWrapping attribute outranks a style trigger, so neither validation block may declare one on its element
        for name in ("CsvEditorValidationText", "CsvEditorValidationShortText"):
            start = xaml.index(f'x:Name="{name}"')
            opening = xaml[start:xaml.index(">", start)]
            self.assertNotIn("TextWrapping=", opening, name)
            self.assertNotIn("TextTrimming=", opening, name)
            self.assertNotIn("Visibility=", opening, name)
        full = xaml[xaml.index('x:Name="CsvEditorValidationText"'):xaml.index('x:Name="CsvEditorValidationShortText"')]
        short = xaml[xaml.index('x:Name="CsvEditorValidationShortText"'):xaml.index("</TextBlock>", xaml.index('x:Name="CsvEditorValidationShortText"'))]
        self.assertIn('<Setter Property="TextWrapping" Value="Wrap" />', full)
        self.assertIn('<Setter Property="TextWrapping" Value="NoWrap" />', short)
        self.assertIn('<Setter Property="TextTrimming" Value="CharacterEllipsis" />', short)
        for block in (full, short):
            self.assertIn("AutomationProperties.HelpText", block)
            self.assertIn("ToolTip=", block)
        self.assertIn("CsvEditorValidationCompact", full)
        # the short summary keeps the meaning (cut at the first dash/sentence) and never replaces the stored message
        self.assertIn('message.IndexOf(" — ", StringComparison.Ordinal)', vm)
        # low-height gaps are bound values, with no literal margin left on those elements
        for binding in ("CsvBannerMargin", "CsvBulkAreaMargin", "CsvPreviewAreaMargin", "CsvGridMargin"):
            self.assertIn("Margin=\"{Binding %s}\"" % binding, xaml)
            self.assertIn("public Thickness %s" % binding, vm)
        # columns fit the small card: minimum widths 150 + 220 + status 120 stay under the ~560 DIP card of a 1043 px window at UI 120%
        self.assertIn('Width="2*" MinWidth="150"', xaml)
        self.assertIn('Width="3*" MinWidth="190"', xaml)
        self.assertIn('Binding="{Binding IssueShort}" IsReadOnly="True" Width="140" MinWidth="120"', xaml)

    def test_six_qa_findings_are_wired_without_touching_shared_styles_or_guards(self):
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        xaml = (app / "MainWindow.xaml").read_text(encoding="utf-8")
        panel = (app / "Controls" / "ImageWorkspacePanel.xaml").read_text(encoding="utf-8")
        styles = (app / "Themes" / "ControlStyles.xaml").read_text(encoding="utf-8")
        main_vm = (app / "ViewModels" / "MainViewModel.cs").read_text(encoding="utf-8")
        paths_vm = (app / "ViewModels" / "MainViewModel.Paths.cs").read_text(encoding="utf-8")
        image_vm = (app / "ViewModels" / "MainViewModel.ImageText.cs").read_text(encoding="utf-8")
        journal = (app / "JournalWindow.cs").read_text(encoding="utf-8")
        ui_text = (app / "Services" / "UiText.cs").read_text(encoding="utf-8")
        # (1) the Patch results follow the source; the guards and validators are not touched
        self.assertIn("InvalidatePatchSourceState();", main_vm)
        for member in ("PatchDeliveryReady = false;", "PatchPreflightEvaluated = false;", "PatchResultsAvailable = false;", "CsvValidationOk = false;", "ReadyForPatch = false;"):
            self.assertIn(member, paths_vm)
        self.assertIn('x:Name="PatchBadgeText" Text="{Binding PatchBadgeText, Converter={StaticResource UiTextDynamic}}"', xaml)
        self.assertIn('Binding="{Binding PatchBadgeKind}" Value="ready"', xaml)
        self.assertEqual(2, xaml.count('Binding="{Binding PatchBadgeKind}" Value="idle"'))                    # initial/unchecked is neutral for both background and text
        paths_vm = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.Paths.cs").read_text(encoding="utf-8")
        self.assertIn(': "idle";', paths_vm)
        self.assertIn('"idle" => "CHƯA KIỂM TRA",', paths_vm)
        self.assertEqual(2, paths_vm.count("CsvPackageValidator.Validate(path, requireTranslations)"))      # the pre-check and the check itself are unchanged
        # (2)+(3) OCR translation editor is the themed input; the delete button is fixed locally, the shared compact style is unchanged
        editor = panel[panel.index('x:Key="RegionTranslationEditor"'):panel.index('<Style x:Key="FormField"')]
        for part in ('BasedOn="{StaticResource FieldTextBoxStyle}"', 'CaretBrush" Value="{DynamicResource InkBrush}"', 'SelectionBrush" Value="{DynamicResource BlueBrush}"', 'AcceptsReturn" Value="True"', 'TextWrapping" Value="Wrap"'):
            self.assertIn(part, editor)
        self.assertIn('<TextBox Style="{StaticResource RegionTranslationEditor}" Loaded="OnRegionTranslationEditorLoaded" Text="{Binding Translation, UpdateSourceTrigger=PropertyChanged}" />', panel)
        self.assertIn('Content="Xóa" Style="{StaticResource CompactOutlineButton}" MinWidth="0" Padding="10,3"', panel)
        compact = styles[styles.index('x:Key="CompactOutlineButton"'):styles.index("</Style>", styles.index('x:Key="CompactOutlineButton"'))]
        self.assertNotIn("MinWidth", compact)                       # the shared style was not changed to cure one table
        self.assertIn('Command="{Binding DataContext.RemoveImageRegionCommand, RelativeSource={RelativeSource AncestorType=DataGrid}}"', panel)
        # (4) short English sidebar label; the Vietnamese label is unchanged
        self.assertIn('["Dịch tự động"] = "Auto translate",', ui_text)
        self.assertIn('<TextBlock Text="Dịch tự động" />', xaml)
        # (5) an invalid expression is its own message, the read failure keeps its own
        self.assertIn('Biểu thức tìm kiếm không hợp lệ.', journal)
        self.assertIn("catch(ArgumentException ex)", journal)
        self.assertIn('_content.Text=UiText.Format("Không đọc được nhật ký: {0}",ex.Message);', journal)
        # (6) saved reviews explain the re-approval, failures keep their context, the guards are untouched
        self.assertIn('"Đã mở bản xem lại. Để an toàn, hãy chọn lại chế độ nền và duyệt các vùng trước khi dựng ảnh."', image_vm)
        self.assertIn("TryLoadImageReview(p, fromSavedReview: true)", image_vm)
        self.assertIn('ImageStatus = UiText.Msg("Không mở được bản xem lại: {0}", e.Message)', image_vm)
        for guard in ('throw new InvalidDataException(UiText.Msg("Bản xem lại ảnh vượt 2 MiB."));', "document.Regions.Count > 500", "mã kiểm tra của bản xem lại không khớp", "region.Approved = false;"):
            self.assertIn(guard, image_vm)

    def test_every_translated_binding_is_re_read_on_a_language_switch(self):
        """A converter binding keeps the old language until its property is raised again."""
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        bound = set()
        for xaml in app.glob("*.xaml"):
            bound.update(re.findall(r"\{Binding (?:Path=)?(\w+)[^{}]*Converter=\{StaticResource UiTextDynamic\}", xaml.read_text(encoding="utf-8-sig")))
        source = "".join(path.read_text(encoding="utf-8-sig") for path in (app / "ViewModels").glob("*.cs"))
        raised = set()
        for method in ("RefreshLocalizedOptions", "RaisePatchFont"):          # the second is called by the first
            body = source[source.index(f"void {method}()"):]
            raised.update(re.findall(r"nameof\((\w+)\)", body[:re.search(r"\r?\n    }", body).start()]))
        self.assertGreater(len(bound), 30)
        self.assertEqual(set(), bound - raised - {"IssueDisplay"})              # IssueDisplay is a row property, re-read by row.RaiseLanguageText()

    def test_ocr_workspace_text_is_fully_covered_by_the_english_catalog_without_touching_user_data(self):
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        panel = (app / "Controls" / "ImageWorkspacePanel.xaml").read_text(encoding="utf-8")
        ui_text = (app / "Services" / "UiText.cs").read_text(encoding="utf-8")
        image_vm = (app / "ViewModels" / "MainViewModel.ImageText.cs").read_text(encoding="utf-8")
        model = (app / "Models" / "ImageTextDocument.cs").read_text(encoding="utf-8")
        picker = (app / "Services" / "WpfPathPickerService.cs").read_text(encoding="utf-8")
        dialog = (app / "Services" / "AppDialogWindow.cs").read_text(encoding="utf-8")
        keys = set(re.findall(r'^\s*\["((?:[^"\\]|\\.)*)"\]\s*=', ui_text, re.M))
        vietnamese = re.compile("[ăâđêôơưàáạảãầấậẩẫằắặẳẵèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ]", re.I)
        # every literal label/tooltip/automation text in the OCR panel (and the entry buttons) has an English entry
        missing = []
        for attribute in ("Text", "Content", "Header", "ToolTip", "AutomationProperties.Name", "AutomationProperties.HelpText"):
            for value in re.findall(r'(?<![\w.])%s="([^"{]*)"' % re.escape(attribute), panel):
                if vietnamese.search(value) and value not in keys:
                    missing.append(value)
        self.assertEqual([], missing)
        # every status/summary message the view model and the model can show is in the catalog or matched by an anchored pattern
        for message in re.findall(r'"([^"]*[ăâđêôơưàáạảãầấậẩẫằắặẳẵèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ][^"]*)"', model):
            self.assertIn(message, keys, message)
        for message in ("Chọn ảnh tĩnh để nhận dạng chữ; kết quả cần xem lại, không tự tạo bản Việt hóa.", "Không thấy chữ; chọn vùng cắt hoặc ảnh khác, hoặc thêm vùng chữ thủ công.",
                        "Bản xem lại ảnh vượt 2 MiB.", "Ảnh nguồn đã đổi hoặc mã kiểm tra của bản xem lại không khớp.", "Chọn nơi lưu bản dịch trước.", "Đang xử lý chữ trong ảnh…"):
            self.assertIn(message, image_vm)
            self.assertIn(message, keys, message)
        # display-time translation: converter bindings in the panel, exact Vietnamese pass-through, anchored patterns, prefixes
        for name in ("ImageWorkspaceTaskText", "ImageWorkspaceProgressText", "ImageWorkspaceSummary", "ImageEmptyHint", "ImageStatus"):
            self.assertIn("Text=\"{Binding %s, Converter={StaticResource UiTextDynamic}}\"" % name, panel)
        self.assertIn("Binding=\"{Binding ModeSummary, Mode=OneWay, Converter={StaticResource UiTextDynamic}}\"", panel)
        self.assertIn('if (Language != "en" || string.IsNullOrEmpty(text)) return text;', ui_text)
        self.assertEqual(0, ui_text.count("Replace(\"Chọn"))                       # no substring replacement of user text anywhere
        # automation names, grid headers and templated cells are localized by the same catalog; dialogs apply it on load; pickers use it
        self.assertIn("AutomationProperties.NameProperty", ui_text)
        self.assertIn("column.Header = Translate(original);", ui_text)
        self.assertIn("raw = element.GetValue(property)", ui_text)
        self.assertIn("UiText.Apply(this); AttachOverlay();", dialog)
        self.assertIn('UiText.Translate(review ? "Mở bản xem lại chữ trong ảnh" : "Chọn ảnh có chữ")', picker)
        # every Vietnamese literal the image workers can raise to the UI has a catalog entry (the technical tail of the OCR failure stays raw)
        worker_errors = 0
        for relative in ("vntext/image_text.py", "vntext/image_batch.py", "vntext_worker/image_tasks.py"):
            source = (ROOT / relative).read_text(encoding="utf-8")
            for match in re.finditer(r'raise ValueError\(\s*(["\'])((?:(?!\1).)*[^\x00-\x7f](?:(?!\1).)*)\1\s*\)', source):
                worker_errors += 1
                self.assertIn(match.group(2), keys, match.group(2))
        self.assertGreaterEqual(worker_errors, 45)
        for phrase in ('("Tính năng nhận dạng chữ của Windows báo lỗi: ", "Windows OCR failed: ")', "{1}% • Step: {2}{3}{4}", "TranslateEta"):
            self.assertIn(phrase, ui_text)
        # a language switch refreshes the bound OCR text
        self.assertIn("RaiseImageLanguageText();", (app / "ViewModels" / "MainViewModel.Settings.cs").read_text(encoding="utf-8"))
        # the Vietnamese UI strings themselves are unchanged
        for exact in ('"Chọn ảnh để xem trước và nhận dạng chữ"', '"Đã mở bản xem lại. Để an toàn, hãy chọn lại chế độ nền và duyệt các vùng trước khi dựng ảnh."', '"Không mở được bản xem lại: {0}"'):
            self.assertIn(exact, image_vm)

    def test_csv_secondary_text_and_banners_meet_contrast_in_both_themes_and_save_error_is_wired(self):
        import re
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        xaml = (app / "MainWindow.xaml").read_text(encoding="utf-8")
        appearance = (app / "Services" / "UiAppearance.cs").read_text(encoding="utf-8")
        tokens = (app / "Themes" / "DesignTokens.xaml").read_text(encoding="utf-8")
        csv_vm = (app / "ViewModels" / "MainViewModel.CsvEditor.cs").read_text(encoding="utf-8")
        settings_vm = (app / "ViewModels" / "MainViewModel.Settings.cs").read_text(encoding="utf-8")
        # the preview and validation lines no longer use the 2.56:1 soft grey
        preview = xaml[xaml.index('x:Name="CsvBulkPreviewScroll"'):xaml.index("</ScrollViewer>", xaml.index('x:Name="CsvBulkPreviewScroll"'))]
        validation = xaml[xaml.index('x:Name="CsvEditorValidationText"'):xaml.index("</TextBlock>", xaml.index('x:Name="CsvEditorValidationText"'))]
        for block in (preview, validation):
            self.assertIn('Foreground="{DynamicResource MutedBrush}"', block)
            self.assertNotIn("SoftTextBrush", block)
        self.assertLess(self._contrast("#94A3B8", "#FFFFFF"), 3.0)          # the old pair, for the record
        def pair(key: str):
            match = re.search(r'"%s"[^\n]*?C\("(#[0-9A-Fa-f]{6})", "(#[0-9A-Fa-f]{6})"\)' % key, appearance)
            return match.groups()
        muted = pair("MutedBrush")
        surface = pair("SurfaceBrush")
        ink = pair("InkBrush")
        subtle = pair("SubtlePanelBrush")
        for theme in (0, 1):
            self.assertGreaterEqual(self._contrast(muted[theme], surface[theme]), 4.5, f"muted on surface, theme {theme}")
            self.assertGreaterEqual(self._contrast(ink[theme], subtle[theme]), 4.5, f"banner ink on its panel, theme {theme}")
        # both banners use that themed pair (never the warning colour as text on a cream fill)
        for name in ("CsvEditorLoadErrorBanner", "CsvEditorSaveErrorBanner"):
            banner = xaml[xaml.index('x:Name="%s"' % name):xaml.index("</Border>", xaml.index('x:Name="%s"' % name))]
            self.assertIn('Background="{DynamicResource SubtlePanelBrush}"', banner)
            self.assertIn('Foreground="{DynamicResource InkBrush}"', banner)
        # durable inline save error: set at each refusal for the open document, cleared only by a successful save or a loaded document
        self.assertIn("SetCsvEditorSaveError(path", csv_vm)
        self.assertGreaterEqual(csv_vm.count("SetCsvEditorSaveError("), 7)
        self.assertIn('CsvEditorSaveError = "";                      // only a successful save', csv_vm)
        self.assertIn('CsvEditorSaveError = "";                      // a loaded document starts clean', csv_vm)
        self.assertNotIn("CsvEditorSaveError = \"\"", csv_vm.split("private void ApplyValidationFromBatch")[1])   # validation never clears it
        # Settings: one short status + one ellipsized path with the full tooltip, raw diagnostic kept as the tooltip/ModelStatus
        self.assertIn('Text="{Binding ModelStatusDisplay}"', xaml)
        self.assertIn('x:Name="ModelInstallButton"', xaml)       # the path leaves the row; the button follows the state
        self.assertIn("PresentModelStatus", settings_vm)
        body = settings_vm[settings_vm.index("internal static string PresentModelStatus"):settings_vm.index("internal void TestSetModelStatus")]
        self.assertNotIn("EndsWith(", body)      # exact known messages only, never a generic path pattern
        self.assertNotIn("IndexOf(", body)

    def test_csv_editor_controls_stay_visible_and_validation_stays_automatic(self):
        xaml = (ROOT / "wpf_app" / "VNText.Studio.App" / "MainWindow.xaml").read_text(encoding="utf-8")
        editor = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.CsvEditor.cs").read_text(encoding="utf-8")
        self.assertNotIn('x:Name="CsvControlsScrollViewer"', xaml)
        self.assertNotIn('MaxHeight="220"', xaml)
        self.assertIn('Text="Tìm và thay thế bản dịch"', xaml)
        self.assertIn('x:Name="CsvEditorCard"', xaml)
        self.assertIn('x:Name="CsvEditorSearchBox"', xaml)
        self.assertNotIn('<UniformGrid Grid.Column="1" Columns="3"', xaml)
        self.assertIn('<WrapPanel Grid.Row="3" Grid.ColumnSpan="2" Margin="{Binding CsvBulkButtonRowMargin}">', xaml)     # scope + Preview/Apply/Undo wrap instead of running under the examples column
        self.assertIn('x:Name="CsvBulkFindTextBox"', xaml)
        self.assertIn('x:Name="CsvBulkReplaceTextBox"', xaml)
        self.assertIn('Text="Tìm nguyên bản hoặc bản dịch"', xaml)
        self.assertIn('Content="Xem trước"', xaml)
        self.assertIn('Content="Áp dụng"', xaml)
        self.assertIn('Command="{Binding ApplyBulkReplaceCsvCommand}"', xaml)
        self.assertIn('Header="MÃ DÒNG" Binding="{Binding Key}" IsReadOnly="True" Width="0" MinWidth="0" Visibility="Collapsed"', xaml)
        self.assertIn('ToolTip="{Binding CsvEditorPathToolTip}"', xaml)
        self.assertIn('IsReadOnly="{Binding CsvEditorGridReadOnly}"', xaml)
        self.assertIn('Text="{Binding CsvEditorLockText, Converter={StaticResource UiTextDynamic}}"', xaml)
        self.assertIn("if (Busy)", editor)  # direct-entry save guard
        self.assertIn('ToolTipService.IsEnabled', xaml)
        self.assertIn('Text="{Binding CsvEditorSelectionDetails, Converter={StaticResource UiTextDynamic}}"', xaml)
        self.assertIn('Text="{Binding ExtractProgressStep}"', xaml)
        self.assertIn("Text=\"{Binding PatchProgressStep, Converter={StaticResource UiTextFormatLabel}, ConverterParameter='Bước: {0}'}\"", xaml)
        self.assertIn('Visibility="{Binding ExtractProgressHasEta, Converter={StaticResource BoolToVis}}"', xaml)
        self.assertIn('Visibility="{Binding PatchProgressHasEta, Converter={StaticResource BoolToVis}}"', xaml)
        self.assertIn('Style="{StaticResource GreenThinProgressBarStyle}"', xaml)
        styles = (ROOT / "wpf_app" / "VNText.Studio.App" / "Themes" / "ControlStyles.xaml").read_text(encoding="utf-8")
        self.assertIn('<Setter Property="GridLinesVisibility" Value="All" />', styles)
        for command in ("ClearBlockedCsvCommand", "ValidateCsvEditorCommand", "RetranslateBlockedCsvCommand", "ApproveCsvMemoryCommand"):
            self.assertNotIn(f'Command="{{Binding {command}}}"', xaml)
        self.assertIn("ValidateCsvEditor(showLog: false)", editor)
        self.assertIn('Text="{Binding CsvEditorUserValidationMessage, Converter={StaticResource UiTextDynamic}}"', xaml)
        self.assertIn('ToolTip="{Binding CsvEditorValidationMessage, Converter={StaticResource UiTextDynamic}}"', xaml)

    def test_csv_editor_save_is_async_and_protects_exit_and_external_edits(self):
        editor = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.CsvEditor.cs").read_text(encoding="utf-8")
        window = (ROOT / "wpf_app" / "VNText.Studio.App" / "MainWindow.xaml.cs").read_text(encoding="utf-8")
        api = (ROOT / "vntext" / "csv_editor_api.py").read_text(encoding="utf-8")
        self.assertIn("private async Task<bool> SaveCsvEditorCoreAsync()", editor)
        self.assertIn("await CsvEditorSaveExecutor(() => RunCsvEditorSave", editor)
        self.assertIn("static work => Task.Run(work)", editor)
        self.assertNotIn("Application.Current?.Dispatcher is null", editor)
        self.assertIn("expectedSha256", editor)
        self.assertIn("WaitForCsvEditorSaveAsync()", window)
        self.assertIn("await vm.TrySaveCsvEditorForExitAsync()", window)
        self.assertIn("Chọn Lưu", window)
        self.assertIn("Bỏ thay đổi", window)
        self.assertIn("CsvEditorDirty = false", editor)
        self.assertIn("editGeneration == Volatile.Read(ref _csvEditorEditGeneration)", editor)
        self.assertIn("CsvEditorExternalChange", api)
        self.assertIn("written_sha256", api)
        workflow_tests = (ROOT / "wpf_app" / "VNText.Studio.Workflow.Tests" / "Program.cs").read_text(encoding="utf-8")
        self.assertIn("CsvEditor_SaveAsyncKeepsDispatcherResponsiveAndCoalesces", workflow_tests)
        self.assertIn("CsvEditor_SaveExternalEditFailsClosedAndKeepsDirty", workflow_tests)
        self.assertIn("test_save_compare_and_swap_rechecks_after_backup", (ROOT / "tests" / "unit" / "test_csv_editor_api.py").read_text(encoding="utf-8"))

    def test_path_picker_cancellation_does_not_prompt_about_or_discard_csv_edits(self):
        paths = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.Paths.cs").read_text(encoding="utf-8")
        # N8: folder and asset-file are two explicit routes sharing ONE apply method; Cancel (null) never reaches the CSV prompt and opens no second picker.
        self.assertIn("private void ChooseInput() => ApplyChosenInput(_pathPicker.PickInputPath);", paths)
        self.assertIn("private void ChooseInputAsset() => ApplyChosenInput(_pathPicker.PickInputAssetFile);", paths)
        input_method = paths.split("private async void ApplyChosenInput(Func<string?> pick)", 1)[1].split("private async void ChooseOutput()", 1)[0]
        output_method = paths.split("private async void ChooseOutput()", 1)[1].split("private void ChooseTranslationCsv()", 1)[0]
        picker_service = (ROOT / "wpf_app" / "VNText.Studio.App" / "Services" / "WpfPathPickerService.cs").read_text(encoding="utf-8")
        self.assertNotIn("OpenFileDialog", picker_service.split("public string? PickInputPath()", 1)[1].split("public string? PickInputAssetFile()", 1)[0])
        for method, picker in ((input_method, "pick()"), (output_method, "PickOutputFolder")):
            self.assertLess(method.index(picker), method.index("ConfirmCsvBeforeSourceChange"))
            self.assertIn("!string.IsNullOrWhiteSpace(path)", method)
            self.assertIn("StringComparison.OrdinalIgnoreCase", method)

    def test_wpf_app_dialogs_use_the_shared_rounded_dialog_shell(self):
        app_dir = ROOT / "wpf_app" / "VNText.Studio.App"
        dialog = (app_dir / "Services" / "AppDialogService.cs").read_text(encoding="utf-8")
        shell = (app_dir / "Services" / "AppDialogWindow.cs").read_text(encoding="utf-8")
        styles = (app_dir / "Themes" / "ControlStyles.xaml").read_text(encoding="utf-8")
        memory = (app_dir / "ViewModels" / "MainViewModel.ReviewedMemory.cs").read_text(encoding="utf-8")
        xaml = (app_dir / "MainWindow.xaml").read_text(encoding="utf-8")
        dialog_fixture = (ROOT / "wpf_app" / "VNText.Studio.Workflow.Tests" / "AppDialogFixtureTests.cs").read_text(encoding="utf-8")
        # Shared shell: borderless transparent window, rounded card, custom X, scrolling body, overlay.
        for needle in ("WindowStyle = WindowStyle.None", "AllowsTransparency = true", "CardRadius = 18",
                       '"DialogCloseButton"', "VerticalScrollBarVisibility = ScrollBarVisibility.Auto",
                       "Key.Escape", "BlurEffect", "Keyboard.Focus(_previousFocus)", '"PrimaryButton" : "OutlineButton"'):
            self.assertIn(needle, shell, needle)
        self.assertIn('x:Key="DialogCloseButton"', styles)
        self.assertIn("IsMouseOver", styles.split('x:Key="DialogCloseButton"')[1].split("</Style>")[0])
        self.assertIn("IsPressed", styles.split('x:Key="DialogCloseButton"')[1].split("</Style>")[0])
        # Every AppDialogService prompt goes through the shell with safe dismiss defaults.
        self.assertIn("new AppDialogWindow(", dialog)
        self.assertIn('MessageBoxButton.YesNo => MessageBoxResult.No', dialog)
        self.assertIn('MessageBoxButton.YesNoCancel or MessageBoxButton.OKCancel => MessageBoxResult.Cancel', dialog)
        self.assertIn('owner ??= app?.Windows.OfType<Window>()', dialog)
        self.assertIn("shared rounded shell/custom X/scroll body", dialog_fixture)
        self.assertIn("new AppDialogWindow(", memory)
        self.assertIsNone(re.search(r"new Window\s*[({]", memory))
        # Update and Journal shells share the same X style, card radius token and button styles.
        for name in ("UpdateWindow.cs", "JournalWindow.cs"):
            text = (app_dir / name).read_text(encoding="utf-8")
            self.assertIn('"DialogCloseButton"', text, name)
            self.assertIn("AppDialogWindow.CardRadius", text, name)
            self.assertIn('"PrimaryButton" : "OutlineButton"', text, name)
            self.assertNotIn('"GhostButton"', text, name)
        self.assertIn("new CornerRadius(0, 0, CardRadius, CardRadius)", shell)
        self.assertIn("_wrappedHost", shell)
        glossary = xaml.split('x:Name="GlossaryOverlay"')[1].split("GlossaryListBox")[0]
        self.assertIn('CornerRadius="18"', glossary)
        self.assertIn('DialogCloseButton', glossary)
        for path in app_dir.rglob("*.cs"):
            if "obj" in path.parts or "bin" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            if path.name != "AppDialogService.cs":
                self.assertNotIn("MessageBox.Show(", text, str(path))
            # No plain titled Window may be constructed for an app-owned dialog.
            if path.name not in {"App.xaml.cs"} and "Probe" not in path.name:
                self.assertIsNone(re.search(r"new Window\s*[({]", text), str(path))

    def test_workflow_probe_only_accepts_ct2_and_uses_the_selected_local_model(self):
        app = (ROOT / "wpf_app" / "VNText.Studio.App" / "App.xaml.cs").read_text(encoding="utf-8")
        probe = (ROOT / "wpf_app" / "VNText.Studio.App" / "Services" / "WpfWorkflowE2eProbe.cs").read_text(encoding="utf-8")
        workflow = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.Workflow.cs").read_text(encoding="utf-8")
        view_model = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.cs").read_text(encoding="utf-8")
        settings = (ROOT / "wpf_app" / "VNText.Studio.App" / "Services" / "AppSettingsStore.cs").read_text(encoding="utf-8")
        xaml = (ROOT / "wpf_app" / "VNText.Studio.App" / "MainWindow.xaml").read_text(encoding="utf-8")
        self.assertIn('"--translation-model"', app)
        self.assertIn('"--model-dir"', app)
        self.assertIn('"--model-revision"', app)
        self.assertIn("MODEL_SELECTION_WIRING_FAILURE", probe)
        self.assertNotIn("vinai", probe.lower())
        self.assertIn('"model_metadata"', probe)
        self.assertIn('"actual_model_id"', probe)
        self.assertIn('"actual_model_engine"', probe)
        self.assertIn('"actual_model_dir"', probe)
        self.assertIn('if (model != "ct2")', probe)
        self.assertIn("vm.Busy || outputStarted()", probe)
        self.assertIn("OutputIsReady(validateOutput)", probe)
        self.assertIn('Path.Combine(outputPath, "Patch_Viet_Hoa")', probe)
        self.assertIn("WPF E2E output must be a fresh, empty generated package directory", probe)
        self.assertIn('model = "ct2"', workflow)
        self.assertIn('model = "ct2"', (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.CsvEditor.cs").read_text(encoding="utf-8"))
        self.assertIn("human_review_required = HumanReviewRequired", workflow)
        self.assertIn("human_review_required = HumanReviewRequired", (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.CsvEditor.cs").read_text(encoding="utf-8"))
        self.assertIn("public bool HumanReviewRequired", view_model)
        self.assertIn("public bool HumanReviewRequired", settings)
        self.assertIn("Duyệt bản dịch trước khi tạo bản Việt hóa", xaml)
        self.assertIn('Content="Duyệt bản dịch trước khi tạo bản Việt hóa"', xaml)
        self.assertNotIn('Text="Thiết bị"', xaml)
        self.assertNotIn('DataTrigger Binding="{Binding StatusText}" Value="Sẵn sàng"', xaml)
        self.assertIn('DataTrigger Binding="{Binding GlossaryStatus}" Value="Danh sách từ được lưu cùng gói dịch."', xaml)

    def test_content_disclosures_bind_to_real_presentation_states(self):
        view_model = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.cs").read_text(encoding="utf-8")
        analyze = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.Analyze.cs").read_text(encoding="utf-8")
        xaml = (ROOT / "wpf_app" / "VNText.Studio.App" / "MainWindow.xaml").read_text(encoding="utf-8")
        # Owner 2026-11-01: engine analysis details are always visible (no Details dropdown) and detection is automatic (no manual Analyze button).
        self.assertNotIn('x:Name="AnalyzeDetailsHeading"', xaml)
        self.assertNotIn('Header="Chi tiết phân tích"', xaml)
        self.assertNotIn('IsExpanded="{Binding AnalyzeResultsExpanded', xaml)
        self.assertNotIn('x:Name="AnalyzeButton"', xaml)
        self.assertIn('Visibility="{Binding AnalyzeHasReport, Converter={StaticResource BoolToVis}}"', xaml)
        self.assertNotIn('Text="{Binding AnalyzeEngineDetails}"', xaml)
        # Persistent inline summary of the automatic detection: engine + next action, busy bar; identification never claims patchability.
        self.assertIn('Text="{Binding AnalyzeNextActionText}"', xaml)
        self.assertNotIn('x:Name="AnalyzeBusyBar"', xaml)
        self.assertIn("Sẵn sàng lấy text", analyze)
        self.assertIn("AnalyzeOutcome.Cancelled", analyze)
        # A finished task is announced even when the window is hidden to the tray: restore once, then dialog + sound; never a silent return.
        window_cs = (ROOT / "wpf_app" / "VNText.Studio.App" / "MainWindow.xaml.cs").read_text(encoding="utf-8")
        handler = window_cs[window_cs.index("private void OnCompletionRequested"):window_cs.index("private readonly Queue<CompletionNotification>")]
        self.assertNotIn("if (!IsVisible || _completionDialogs.Count == 0", handler)
        self.assertIn("_tray.Restore()", handler)
        self.assertIn("ShowCompletionToast(hidden)", handler)
        # Newest-version banner (Cockpit 1.3.80 reference, measured): hairline lighter border, tighter padding, same global palette family.
        tokens = (ROOT / "wpf_app" / "VNText.Studio.App" / "Themes" / "DesignTokens.xaml").read_text(encoding="utf-8")
        self.assertIn('AboutCurrentBackgroundBrush" Color="#D8EDE1"', tokens)
        self.assertIn('AboutCurrentBorderBrush" Color="#A1E2BA"', tokens)
        self.assertIn('<Setter Property="BorderThickness" Value="0.75" />', xaml)
        self.assertIn('GetRenpyEvidenceKind(InputPath', analyze)
        self.assertNotIn('IsExpanded="{Binding PatchResultsExpanded', xaml)
        self.assertIn('Visibility="{Binding PatchResultsAvailable, Converter={StaticResource BoolToVis}}"', xaml)
        self.assertIn('Visibility="{Binding PatchPreflightEvaluated, Converter={StaticResource BoolToVis}}"', xaml)
        self.assertIn('Visibility="{Binding CloudRepairPackageReady, Converter={StaticResource BoolToVis}}"', xaml)
        xaml_root = ET.parse(ROOT / "wpf_app" / "VNText.Studio.App" / "MainWindow.xaml").getroot()
        x_name = "{http://schemas.microsoft.com/winfx/2006/xaml}Name"
        named = {element.attrib[x_name]: element for element in xaml_root.iter() if x_name in element.attrib}
        parents = {child: parent for parent in xaml_root.iter() for child in parent}
        patch_card = named["PatchCheckCard"]
        self.assertNotIn("Height", patch_card.attrib)
        self.assertEqual("Top", patch_card.attrib.get("VerticalAlignment"))
        row_definitions = next(element for element in patch_card.iter() if element.tag.endswith("Grid.RowDefinitions"))
        self.assertTrue(all(row.attrib.get("Height") == "Auto" for row in row_definitions))
        self.assertIn('Text="{Binding ExtractProgressStep}"', xaml)
        self.assertIn('Value="{Binding ExtractProgressPercent, Mode=OneWay}"', xaml)
        self.assertIn('Value="{Binding TranslateProgressPercent, Mode=OneWay}"', xaml)
        self.assertIn('Value="{Binding PatchProgressPercent, Mode=OneWay}"', xaml)
        self.assertIn('Text="{Binding TranslateWorkflowStatusText, Converter={StaticResource UiTextDynamic}}" FontSize="{StaticResource UiCaptionSize}"', xaml)   # localized display-time translation
        self.assertIn('RefreshWorkflow();\n                RefreshTranslateReadiness();', view_model)
        self.assertIn('CommandParameter="images"', xaml)
        self.assertNotIn('Command="{Binding CancelAndExitCommand}"', xaml)
        self.assertIn('x:Name="ExtractStatusLine" Text="{Binding ExtractStatusText, Converter={StaticResource UiTextDynamic}}"', xaml)   # the Extract status line stays bound to the real status, localized at display time
        window_code = (ROOT / "wpf_app" / "VNText.Studio.App" / "MainWindow.xaml.cs").read_text(encoding="utf-8")
        self.assertIn("vm.CancelAndExitCommand.Execute(null)", window_code)
        self.assertIn("await vm.TrySaveCsvEditorForExitAsync()", window_code)
        self.assertIn("MessageBoxButton.YesNoCancel", window_code)
        delivery_panel = named["PatchDeliveryInstructionsPanel"]
        self.assertEqual(
            "{Binding PatchDeliveryReady, Converter={StaticResource BoolToVis}}",
            delivery_panel.attrib.get("Visibility"),
        )
        self.assertNotIn("ExtractOptionsPanel", named)
        self.assertNotIn("RenpySdkOptionsPanel", named)
        self.assertIn('ToolTip="Nếu bản dịch thuộc gói ZIP, ứng dụng đối chiếu gói trước khi tạo bản Việt hóa."', xaml)
        self.assertIn('ToolTip="Chỉ nhập dòng khớp mã và câu gốc; dòng khác được giữ để sửa."', xaml)
        self.assertIn('ToolTip="Dịch Anh → Việt ngay trên máy, không gửi dữ liệu đi đâu."', xaml)
        self.assertNotIn("Chưa kiểm tra translation.csv", view_model)
        self.assertNotIn("Chưa kiểm tra chất lượng bản Việt hóa", view_model)
        self.assertNotIn("Chưa có lỗi quét được ghi nhận.", analyze)
        self.assertNotIn("Báo cáo sẽ được ghi ngoài thư mục game.", analyze)

    def test_extract_completion_revalidates_the_generated_csv_after_workflow_refresh(self):
        worker = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.Worker.cs").read_text(encoding="utf-8")
        refresh = worker.index("RefreshWorkflow();")
        extract_refresh = worker.index('if (completedTask == "extract" && fullyComplete)', refresh)
        csv_path = worker.index('TranslationCsvPath = Path.Combine(WorkflowStatus.ResolvePackageDir(OutputPath), "translation.csv");', extract_refresh)
        readiness = worker.index("RefreshTranslateReadiness(syncCsvValidation: true);", csv_path)
        self.assertLess(refresh, extract_refresh)
        self.assertLess(csv_path, readiness)
        workflow = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.Workflow.cs").read_text(encoding="utf-8")
        readiness_apply = re.search(r"void Apply\(CsvValidationResult result\b[^)]*\)", workflow).start()
        self.assertIn("if (syncCsvValidation)", workflow[readiness_apply:])
        self.assertIn("CsvValidationOk = result.Ok;", workflow[readiness_apply:])
        self.assertIn("CsvValidationMessage = result.Message;", workflow[readiness_apply:])
        self.assertIn("Raise(nameof(TranslateWorkflowStatusText));", workflow[readiness_apply:])
        paths = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.Paths.cs").read_text(encoding="utf-8")
        strict_patch_validation = paths[paths.index("private bool ValidateTranslationCsv"):paths.index("private bool ValidateTranslationCsv") + 900]
        self.assertIn("CsvPackageValidator.Validate(path, requireTranslations);", strict_patch_validation)

    def test_retry_running_text_is_not_the_cancelled_summary(self):
        workflow = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.Workflow.cs").read_text(encoding="utf-8")
        begin = workflow[workflow.index("private void BeginTask("):]
        # shown only after the worker accepted the task (a failed send keeps the honest last state)
        self.assertLess(begin.index("_worker.RunTask(_activeTaskId"), begin.index("ShowTranslateRunningState()"))
        # the late readiness completion of a cancelled run cannot overwrite the running text of a retry
        self.assertIn("if (cancelledSummary && !Busy && taskGeneration == Volatile.Read(ref _taskStartGeneration))", workflow)
        self.assertIn("Interlocked.Increment(ref _taskStartGeneration);", workflow)

    def test_patch_cancel_copy_is_patch_specific(self):
        worker = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.Worker.cs").read_text(encoding="utf-8")
        self.assertIn("CancelledTerminalText(completedTask, evt)", worker)
        helper = worker[worker.index("internal static string CancelledTerminalText"):]
        helper = helper[:helper.index("private void ApplyPatchDelivery")]
        patch_branch = helper[:helper.index("return \"Đã hủy tác vụ")]
        self.assertIn("PatchInstallInstructions", patch_branch)
        self.assertNotIn("dịch tiếp", patch_branch)

    def test_image_workspace_is_reachable_and_every_command_is_bound(self):
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        panel = (app / "Controls" / "ImageWorkspacePanel.xaml").read_text(encoding="utf-8")
        window = (app / "MainWindow.xaml").read_text(encoding="utf-8")
        window_code = (app / "MainWindow.xaml.cs").read_text(encoding="utf-8")
        image_vm = (app / "ViewModels" / "MainViewModel.ImageText.cs").read_text(encoding="utf-8")
        # Every stage of the OCR -> review -> render -> delivery -> install workflow has a real binding in the XAML.
        for command in (
            "DiscoverImagesCommand", "ChooseOcrImageCommand", "RunImageOcrCommand", "OpenImageReviewCommand",
            "SaveImageReviewCommand", "RenderImageCommand", "CreateImageDeliveryCommand", "InstallImageDeliveryCommand",
            "RecoverImageDeliveryCommand", "AddImageRegionCommand", "RemoveImageRegionCommand", "OpenOutputCommand",
        ):
            with self.subTest(command=command):
                self.assertRegex(panel, r"Command=\"\{Binding (DataContext\.)?" + command + r"\b")
                if command != "OpenOutputCommand":
                    self.assertIn(f"public RelayCommand {command}", image_vm)
        for binding in ("ImageResults", "ImagePath", "ImagePreview", "ImageRegions", "ImageStatus", "ImageWorkspaceSummary", "ImageGridEnabled"):
            with self.subTest(binding=binding):
                self.assertIn("{Binding " + binding, panel)
        for approval in ("FlatBackgroundApproved", "ReplacementBackgroundApproved", "TransparentTextApproved", "CloneBackgroundApproved"):
            self.assertIn("IsChecked=\"{Binding " + approval + ", Mode=OneWay}\"", panel)
        self.assertIn('IsChecked="{Binding Approved}"', panel)
        self.assertEqual(4, panel.count('GroupName="RegionBackgroundMode"'))
        self.assertEqual(4, panel.count('Click="OnBackgroundModeClick"'))
        # The workspace is opened through the shared themed dialog shell from both entry points.
        self.assertIn('CommandParameter="images"', window)
        self.assertIn('<ctrl:ImageWorkspacePanel />', window)
        self.assertIn("vm.NavigateTab(WorkflowTabs.Images)", window_code)
        self.assertIn("ImageWorkspaceRequested", window_code)
        # The modal has its own Cancel (the owner window, with its Cancel button, is disabled while a modal is open),
        # shows the owning task and the progress/cancel-acknowledgement line, and offers a spinner only while Busy.
        self.assertRegex(panel, r'Command="\{Binding CancelCommand\}"')
        self.assertIn("Binding ImageWorkspaceTaskText", panel)
        self.assertIn("Binding ImageWorkspaceProgressText", panel)
        self.assertRegex(panel, r'x:Name="TaskBanner"[^>]*\n?[^>]*Visibility="\{Binding Busy')
        # Compact main grid; crop/font/colour/background options are in a labelled detail form bound to the selection.
        self.assertIn("SelectedItem=\"{Binding SelectedImageRegion", panel)
        grid_xaml = panel[panel.index('x:Name="RegionGrid"'):panel.index("</DataGrid>")]
        self.assertLessEqual(grid_xaml.count("<DataGridTextColumn ") + grid_xaml.count("<DataGridCheckBoxColumn ") + grid_xaml.count("<DataGridTemplateColumn "), 5)
        for field in ("X", "Y", "Width", "Height", "FontSize", "Background", "Foreground", "DonorX", "DonorY"):
            self.assertRegex(panel, r'(Text="\{Binding ' + field + r',|<Binding Path="' + field + '")')      # U3: numeric fields bind through a rule-carrying Binding element
        # The candidate source cannot change while a task runs, cancellation is its own state, and a cancelled/failed OCR keeps the source.
        self.assertRegex(panel, r'x:Name="ImageResultList"[^>]*IsEnabled="\{Binding ImageGridEnabled\}"')
        complete = image_vm[image_vm.index("private void CompleteImageTask"):]
        self.assertIn("Đã hủy {0}", complete)
        self.assertIn("kết quả cũ bị bỏ", complete)
        prepare = image_vm[image_vm.index("internal void PrepareImageExtractState"):image_vm.index("private string _imageTaskImagePath")]
        self.assertNotIn('ImagePath = ""', prepare)
        self.assertIn("PrepareImageExtractState();", image_vm[image_vm.index("private void StartImageTask"):image_vm.index("internal void PrepareImageExtractState")])
        # Region boxes are source PIXELS: the preview canvas must use PixelWidth/PixelHeight, never the DPI-scaled Width/Height.
        self.assertIn('x:Name="PreviewCanvas" Width="{Binding ImagePreviewPixelWidth}" Height="{Binding ImagePreviewPixelHeight}"', panel)
        self.assertIn('Stretch="Fill"', panel)
        self.assertNotIn("ImagePreview.Width", panel)
        self.assertNotIn("ImagePreview.Height", panel)
        self.assertIn("PixelWidth", image_vm)
        # A rendered snapshot / delivery package belongs to the review it was made from.
        self.assertIn("_renderedReviewVersion == _imageReviewVersion", image_vm)
        self.assertIn("_packageReviewVersion == _imageReviewVersion", image_vm)
        self.assertIn("ImageRegions.CollectionChanged += OnImageRegionsChanged", image_vm)
        self.assertIn("Bản xem lại đã đổi trong lúc xử lý", image_vm)
        # RelayCommand.Execute does not consult CanExecute: the delegates re-check before the picker / root / task.
        delivery = image_vm[image_vm.index("CreateImageDeliveryCommand = new RelayCommand"):image_vm.index("InstallImageDeliveryCommand = new RelayCommand")]
        self.assertLess(delivery.index("CanCreateImageDelivery()"), delivery.index("NewImageRoot()"))
        install = image_vm[image_vm.index("InstallImageDeliveryCommand = new RelayCommand"):image_vm.index("RecoverImageDeliveryCommand = new RelayCommand")]
        self.assertLess(install.index("CanInstallImageDelivery()"), install.index("PickInputPath()"))
        # Only the install step writes to the chosen game; image sources stay intact.
        self.assertNotIn("game không bị sửa", panel)
        self.assertIn("Chỉ bước “Cài gói vào game…” ghi ảnh Việt hoá", panel)
        self.assertIn("ảnh gốc được giữ nguyên", panel)
        # Restore geometry is fitted to the logical work area, always (also when window memory is off).
        settings = (app / "ViewModels" / "MainViewModel.Settings.cs").read_text(encoding="utf-8")
        restore = settings[settings.index("internal void RestoreWindow"):settings.index("internal void SaveWindow")]
        self.assertIn("WindowGeometry.Compute", restore)
        self.assertIn("SystemParameters.WorkArea", restore)
        self.assertNotIn("if (!_settings.RememberWindow) return;", restore)
        self.assertIn("RefitWindow", window_code)
        # The empty-text-CSV path never feeds the image commands: they depend on Busy/paths/review state only.
        for line in re.findall(r"new RelayCommand\([^\n]*", image_vm):
            self.assertNotIn("CsvValidationOk", line)
            self.assertNotIn("PatchPreflightOk", line)

    def test_non_applicable_unity_scan_summary_is_not_an_error_log(self):
        journal = (ROOT / "wpf_app" / "VNText.Studio.App" / "Services" / "AppJournalStore.cs").read_text(encoding="utf-8")
        classifier = (ROOT / "wpf_app" / "VNText.Studio.App" / "Converters" / "LogSeverityConverter.cs").read_text(encoding="utf-8")
        self.assertIn(r"scan_errors=(?<count>\d+)", classifier)
        self.assertIn('text.StartsWith("Unity analyzer:"', classifier)
        self.assertNotIn(r"\berrors?\b", journal)                                       # V4: no free substring inference of ERROR from wording
        self.assertIn("LogSeverityConverter.ClassifyText(text)", journal)                  # one anchored classifier for page and persisted journal

    def test_cloud_repair_controls_route_and_preserve_active_csv_on_failure(self):
        view_model = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.cs").read_text(encoding="utf-8")
        workflow = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.Workflow.cs").read_text(encoding="utf-8")
        worker = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.Worker.cs").read_text(encoding="utf-8")
        paths = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.Paths.cs").read_text(encoding="utf-8")
        xaml = (ROOT / "wpf_app" / "VNText.Studio.App" / "MainWindow.xaml").read_text(encoding="utf-8")
        task_runners = (ROOT / "vntext_worker" / "task_runners.py").read_text(encoding="utf-8")

        self.assertIn("ExportCloudRepairPackageCommand", view_model)
        self.assertNotIn("ImportCloudRepairResultCommand", view_model)
        self.assertIn("ImportExistingTranslationCommand", view_model)
        self.assertIn('cloud_action = "export"', workflow)
        self.assertIn('cloud_action = "import"', workflow)
        self.assertIn('cloud_action = "external_import"', workflow)
        self.assertIn('workerTask: "patch"', workflow)
        self.assertIn("_pendingCloudRepairImportOutputPath", worker)
        self.assertIn("TryActivateCloudRepairImport", worker)
        self.assertIn("_pendingExternalTranslationImportTargetPath", worker)
        self.assertIn("TryActivateExternalTranslationImport", worker)
        self.assertIn("translation.cloud_repair.csv", workflow)
        self.assertIn("BeginCloudRepairImport(path)", paths)
        self.assertIn("SelectedTab == WorkflowTabs.Patch", paths)
        self.assertIn("PickCloudRepairPackagePath", paths)
        self.assertNotIn("candidateDir", paths)
        self.assertIn("Dịch bằng công cụ bên ngoài", xaml)
        self.assertIn("Dùng lại bản dịch cũ", xaml)
        self.assertIn('Command="{Binding ExportCloudRepairPackageCommand}"', xaml)
        self.assertNotIn('Command="{Binding ImportCloudRepairResultCommand}"', xaml)
        self.assertIn('Command="{Binding ImportExistingTranslationCommand}"', xaml)
        self.assertIn('cloud_action in {"export", "import", "external_import"}', task_runners)
        self.assertIn("run_cloud_repair_import_task", task_runners)
        self.assertIn("run_external_translation_import_task", task_runners)

        translate_page = xaml[xaml.index('x:Name="TranslatePage"'):xaml.index('<!-- Patch page -->')]
        patch_page = xaml[xaml.index('<!-- Patch page -->'):]
        self.assertIn('Content="Xuất ZIP"', translate_page)
        self.assertNotIn("Nhập kết quả", translate_page)
        self.assertIn('ToolTip="Nếu bản dịch thuộc gói ZIP, ứng dụng đối chiếu gói trước khi tạo bản Việt hóa."', patch_page)
        self.assertIn('Command="{Binding ChooseTranslationCsvCommand}"', patch_page)

        page_root = ET.parse(ROOT / "wpf_app" / "VNText.Studio.App" / "MainWindow.xaml").getroot()
        parents = {child: parent for parent in page_root.iter() for child in parent}
        export = next(e for e in page_root.iter() if e.attrib.get("Command") == "{Binding ExportCloudRepairPackageCommand}")
        reuse = next(e for e in page_root.iter() if e.attrib.get("Command") == "{Binding ImportExistingTranslationCommand}")
        self.assertLess(list(page_root.iter()).index(export), list(page_root.iter()).index(reuse))
        for action in (export, reuse):
            self.assertEqual("1", action.attrib.get("Grid.Column"))
            self.assertEqual("Center", action.attrib.get("VerticalAlignment"))
            row = parents[action]
            labels = next(e for e in row if e.tag.endswith("StackPanel"))
            self.assertEqual("Wrap", list(labels)[0].attrib.get("TextWrapping"))
            self.assertEqual("{StaticResource OutlineButton}", action.attrib.get("Style"))

    def test_wpf_internal_update_controls_are_available_and_rechecked(self):
        xaml = (ROOT / "wpf_app" / "VNText.Studio.App" / "MainWindow.xaml").read_text(encoding="utf-8")
        view_model = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.cs").read_text(encoding="utf-8")
        updater = (ROOT / "wpf_app" / "VNText.Studio.App" / "Services" / "WpfUpdateService.cs").read_text(encoding="utf-8")
        self.assertIn('Header="Giới thiệu"', xaml)
        self.assertIn('Text="{Binding CurrentVersionDisplay}"', xaml)
        self.assertIn('Click="CheckUpdates_Click"', xaml)
        adapter = (ROOT / "wpf_app" / "VNText.Studio.App" / "UpdatePresentation.cs").read_text(encoding="utf-8")
        self.assertIn("_vm.RecheckUpdateCommand.Execute(null)", adapter)
        self.assertIn("_vm.RestartForUpdate()", adapter)
        self.assertIn('Text="{Binding GitHubUpdateStatus, Converter={StaticResource UiTextDynamic}}"', xaml)
        self.assertIn('AutomationProperties.Name="Kiểm tra cập nhật"', xaml)
        self.assertIn('DataTrigger Binding="{Binding GitHubUpdateStatus}" Value="Kiểm tra phiên bản mới khi bạn sẵn sàng."', xaml)
        self.assertIn('"Chưa cấu hình nguồn cập nhật."', view_model)
        self.assertNotIn('Local Updates preview', xaml)
        self.assertNotIn('Apply local preview', xaml)
        self.assertNotIn('Stable public releases (GitHub)', xaml)
        self.assertNotIn('GitHubUpdateStatus', xaml[:xaml.index('<!-- Main content -->')])
        self.assertNotIn('RecheckUpdateCommand', xaml[:xaml.index('<!-- Main content -->')])
        self.assertIn('ImageSource="Assets/brand-owner.png"', xaml)
        self.assertNotIn('Text="Dự án game"', xaml)
        self.assertNotIn('Text="PROJECT"', xaml)
        self.assertNotIn('Text="Unity project"', xaml)
        self.assertNotIn('BrandMarkGeometry', xaml)
        self.assertNotIn('BrandDarkBrush}" StrokeThickness', xaml[xaml.index('<StackPanel Grid.Row="0"'):xaml.index('<StackPanel Grid.Row="1"')])
        self.assertNotIn('Background="{StaticResource BrandDarkBrush}"', xaml[xaml.index('<StackPanel Grid.Row="0"'):xaml.index('<StackPanel Grid.Row="1"')])
        self.assertNotIn("áp dụng bản cập nhật thử nghiệm", view_model)
        self.assertIn("public bool GitHubUpdateChecking", view_model)
        self.assertIn("public string GitHubUpdateButtonText", view_model)
        self.assertIn("HandleUpdateAction", view_model)
        self.assertIn("WpfUpdateService.CheckGitHubUpdateAsync", view_model)
        self.assertIn("WpfUpdateService.TryGetAvailableUpdateVersion", view_model)
        self.assertIn("ReadAndValidatePackage(root, source)", updater)
        self.assertIn("IsStrictlyNewerVersion(baselineVersion, manifest.Version)", updater)
        self.assertIn('FeedManifestName = "wpf-update-current.json"', updater)
        self.assertIn('JsonPropertyName("updates_root")', updater)

    def test_release_worker_managed_paths_are_install_root_relative(self):
        paths = (ROOT / "wpf_app" / "VNText.Studio.App" / "Services" / "WorkerPaths.cs").read_text(encoding="utf-8")
        settings = (ROOT / "wpf_app" / "VNText.Studio.App" / "Services" / "AppSettingsStore.cs").read_text(encoding="utf-8")
        worker = (ROOT / "wpf_app" / "VNText.Studio.App" / "Services" / "PythonWorkerHost.cs").read_text(encoding="utf-8")
        vm = (ROOT / "wpf_app" / "VNText.Studio.App" / "ViewModels" / "MainViewModel.cs").read_text(encoding="utf-8")
        self.assertIn('Path.Combine(installRoot, "data")', paths)
        self.assertIn('Path.Combine(start, "app")', paths)
        self.assertIn('Path.Combine(installRoot, MainExeName)', paths)
        self.assertIn('Directory.GetParent(appRoot)?.FullName ?? appRoot', paths)
        self.assertIn('Path.Combine(AppDataRoot(), "work")', paths)
        self.assertIn('Environment.GetEnvironmentVariable("VNTEXT_WORK_ARTIFACTS_ROOT")', paths)
        self.assertIn("WorkerPaths.AppDataRoot()", settings)
        self.assertIn("WorkerPaths.ConfigureReleaseEnvironment(psi.Environment)", worker)
        self.assertIn('environment["TEMP"] = environment["TMP"] = environment["TMPDIR"] = temp', paths)
        self.assertIn('environment["LOCALAPPDATA"] = environment["APPDATA"] = data', paths)
        self.assertIn("WorkerPaths.ConfigureReleaseEnvironment(psi.Environment)", (ROOT / "wpf_app" / "VNText.Studio.App" / "Services" / "ReleaseVerifyRunner.cs").read_text(encoding="utf-8"))
        self.assertIn('Path.Combine(WorkerPaths.AppDataRoot(), "output")', vm)
        self.assertIn("ReleaseManagedPaths_StayUnderInstallRoot", (ROOT / "wpf_app" / "VNText.Studio.Workflow.Tests" / "Program.cs").read_text(encoding="utf-8"))

    def test_fixed8_batch_markup_and_save_invalidation_contracts(self):
        app = ROOT / "wpf_app" / "VNText.Studio.App"
        xaml = (app / "MainWindow.xaml").read_text(encoding="utf-8")
        panel = (app / "Controls" / "ImageWorkspacePanel.xaml").read_text(encoding="utf-8")
        csv_vm = (app / "ViewModels" / "MainViewModel.CsvEditor.cs").read_text(encoding="utf-8")
        # F1: the summary card and the diagnostics expander own separate Auto rows (no overlay in Grid.Row=1)
        self.assertIn('x:Name="PatchDiagnosticsPanel"', xaml)
        self.assertRegex(xaml, r'x:Name="PatchDiagnosticsPanel" Grid\.Row="1"')
        self.assertRegex(xaml, r'x:Name="PatchSummaryCard" Grid\.Row="2"')
        # F2: the CSV translation cell editor is themed, wraps, and is not a global row-height change
        self.assertIn('x:Key="CsvCellEditor"', xaml)
        self.assertIn("EditingElementStyle", xaml)
        # F5: one exclusive background-mode group, none chosen by default
        for name in ("FlatModeBox", "TransparentModeBox", "SolidModeBox", "CloneModeBox"):
            self.assertRegex(panel, r'<RadioButton x:Name="%s" GroupName="RegionBackgroundMode"' % name)
        self.assertIn('x:Name="NoModeHint"', panel)
        # F7: the six sidebar buttons carry an accessible name that is the visible label
        for label in ("Lấy text", "Dịch tự động", "Sửa bản dịch", "Tạo bản Việt hóa", "Nhật ký", "Cài đặt"):
            self.assertIn('AutomationProperties.Name="%s"' % label, xaml)
        # F3: only a save of the CURRENT Patch csv drops the old results; another csv never re-points or resets them
        self.assertIn("SameCsvPath(patchSource, path)", csv_vm)
        self.assertIn("if (savedCurrentPatchCsv) InvalidatePatchSourceState(csvRevisionChanged: true);", csv_vm)
        # R1/R2/R3: cell edit transaction, visible recheck cue + artifact freshness, action labels sized by their real content
        self.assertIn("BeginningEdit=\"CsvEditorGrid_BeginningEdit\"", xaml)
        self.assertIn("EndCsvCellEdit(e.Row.Item as VNText.Studio.App.Models.CsvEditorRow, e.EditAction == DataGridEditAction.Cancel)", (app / "MainWindow.xaml.cs").read_text(encoding="utf-8"))
        self.assertIn("PatchCheckCardVisible", xaml)
        self.assertIn("x:Name=\"PatchRecheckNote\"", xaml)
        self.assertIn("patchArtifactCurrent && Directory.Exists(patchDir)", (app / "Services" / "WorkflowStatus.cs").read_text(encoding="utf-8"))
        self.assertIn("void FitFooter()", (app / "JournalWindow.cs").read_text(encoding="utf-8"))
        self.assertIn("<DataGridTemplateColumn Header=\"XÓA\" Width=\"Auto\" MinWidth=\"96\">", panel)       # N3: reserved measured width, not a fixed 96
        self.assertNotRegex(csv_vm, r"\n\s{8}TranslationCsvPath = path;\s*\n\s*var unchanged")

    def test_wpf_workflow_harness_passes(self):
        if not DOTNET.is_file():
            self.skipTest(f".NET SDK 10 is not installed at {DOTNET}")
        registry_before = _raw_registry_paths() if os.name == "nt" else None
        process_path_before = os.environ.get("PATH", "")
        owned_root = ROOT / "TEST_RUN" / f"wpf_workflow_{uuid4().hex}"
        ambient = ambient_scope()
        scope_id = ambient["scope_id"]
        run_id = ambient["run_id"]
        scope_root = Path(ambient["scope_root"]).resolve()
        if scope_id == "legacy":
            scope_id = run_id = new_scope_id("wpf-workflow")
        harness_env = _harness_env(owned_root)
        artifacts_root = owned_root / "dotnet-artifacts"
        nuget_config = owned_root / "NuGet.Config"
        layout_targets = owned_root / "dotnet-layout.targets"
        runtime = owned_root / "runtime"
        owned_roots = (
            (owned_root, "test_workspace", "temporary WPF workflow harness outputs"),
            (artifacts_root, "build_output", "offline WPF workflow harness build outputs"),
            (runtime, "runtime_scope", "registered WPF harness runtime parent"),
            (runtime / "appdata", "profile_cache", "WPF harness APPDATA"),
            (runtime / "localappdata", "profile_cache", "WPF harness LOCALAPPDATA"),
            (runtime / "dotnet", "tool_cache", "WPF harness .NET CLI home"),
            (runtime / "temp", "temporary", "WPF harness TEMP and TMP"),
            (runtime / "nuget-http-cache", "dependency_cache", "offline NuGet HTTP cache"),
            (runtime / "cache", "model_cache", "WPF harness model and GPU cache roots"),
            (nuget_config, "build_configuration", "offline NuGet source configuration"),
            (layout_targets, "build_configuration", "local installed .NET pack version pins"),
        )
        registrations = register_artifacts([
            {
                "artifact_id": f"wpf-workflow:{owned_root.name}:{index}",
                "path": path,
                "kind": kind,
                "created_by": "test_wpf_workflow.py",
                "owner": "test_wpf_workflow.py",
                "purpose": purpose,
                "lifecycle": "DISPOSABLE",
                "scope_id": scope_id,
                "run_id": run_id,
                "scope_root": scope_root,
            }
            for index, (path, kind, purpose) in enumerate(owned_roots)
        ])
        self.assertTrue(
            all(
                record["scope_id"] == scope_id
                and record["run_id"] == run_id
                and Path(record["scope_root"]) == scope_root
                for record in registrations
            ),
            "WPF artifact registrations must use the active cleanup scope",
        )
        owned_root.mkdir(parents=True, exist_ok=True)
        for path, kind, _ in owned_roots[1:]:
            if kind != "build_configuration":
                path.mkdir(parents=True, exist_ok=True)
        outcome = "FAIL"
        cleanup_report = None
        try:
            nuget_config.write_text(
                '<?xml version="1.0" encoding="utf-8"?><configuration><packageSources><clear /><add key="nuget.org" value="https://api.nuget.org/v3/index.json" protocolVersion="3" /></packageSources></configuration>\n',
                encoding="utf-8",
            )
            layout_targets.write_text(
                "<Project><ItemGroup>"
                f'<KnownFrameworkReference Update="Microsoft.NETCore.App" TargetingPackVersion="{DOTNET_LAYOUT_VERSION}" LatestRuntimeFrameworkVersion="{DOTNET_LAYOUT_VERSION}" />'
                f'<KnownFrameworkReference Update="Microsoft.AspNetCore.App" TargetingPackVersion="{DOTNET_LAYOUT_VERSION}" LatestRuntimeFrameworkVersion="{DOTNET_LAYOUT_VERSION}" />'
                f'<KnownFrameworkReference Update="Microsoft.WindowsDesktop.App" TargetingPackVersion="{DOTNET_LAYOUT_VERSION}" LatestRuntimeFrameworkVersion="{DOTNET_LAYOUT_VERSION}" />'
                f'<KnownFrameworkReference Update="Microsoft.WindowsDesktop.App.WPF" TargetingPackVersion="{DOTNET_LAYOUT_VERSION}" LatestRuntimeFrameworkVersion="{DOTNET_LAYOUT_VERSION}" />'
                f'<KnownFrameworkReference Update="Microsoft.WindowsDesktop.App.WindowsForms" TargetingPackVersion="{DOTNET_LAYOUT_VERSION}" LatestRuntimeFrameworkVersion="{DOTNET_LAYOUT_VERSION}" />'
                f'<KnownAppHostPack Update="Microsoft.NETCore.App" AppHostPackVersion="{APPHOST_PACK_VERSION}" />'
                "</ItemGroup></Project>\n",
                encoding="utf-8",
            )
            harness_env["NUGET_CONFIG_FILE"] = str(nuget_config)
            build = subprocess.run(
                [
                    str(DOTNET),
                    "build",
                    str(WORKFLOW_PROJECT),
                    "-c",
                    "Release",
                    "--artifacts-path",
                    str(artifacts_root),
                    "-p:RestoreConfigFile=" + str(nuget_config),
                    "-p:DirectoryBuildTargetsPath=" + str(layout_targets),
                    "-p:RestorePackagesPath=" + str(nuget_cache()),
                    "-p:NuGetAudit=false",
                    "-p:RestoreIgnoreFailedSources=true",
                    f"-p:TargetingPackVersion={DOTNET_LAYOUT_VERSION}",
                    f"-p:LatestRuntimeFrameworkVersion={DOTNET_LAYOUT_VERSION}",
                    f"-p:AppHostPackVersion={DOTNET_LAYOUT_VERSION}",
                ],
                cwd=str(ROOT),
                env=harness_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
            )
            self.assertEqual(0, build.returncode, build.stdout + build.stderr)
            if not all(os.environ.get(name) for name in ("VNTEXT_WPF_BASELINE_EXE", "VNTEXT_WPF_CANDIDATE_EXE")):
                baseline_root = owned_root / "update-version-fixtures" / "baseline"
                candidate_root = owned_root / "update-version-fixtures" / "candidate"
                baseline_root.mkdir(parents=True)
                candidate_root.mkdir(parents=True)
                harness_env["VNTEXT_WPF_BASELINE_EXE"] = str(
                    _build_versioned_exe_fixture(
                        baseline_root,
                        artifacts_root / "update-baseline",
                        "1.0.0",
                        nuget_config,
                        layout_targets,
                    )
                )
                harness_env["VNTEXT_WPF_CANDIDATE_EXE"] = str(
                    _build_versioned_exe_fixture(
                        candidate_root,
                        artifacts_root / "update-candidate",
                        "1.0.1",
                        nuget_config,
                        layout_targets,
                    )
                )
            if harness_env.get("VNTEXT_WPF_FULL_APP_UPDATE_ONLY") == "1" and not harness_env.get("VNTEXT_WPF_FUTURE_EXE"):
                future_root = owned_root / "update-version-fixtures" / "future"
                future_root.mkdir(parents=True)
                harness_env["VNTEXT_WPF_FUTURE_EXE"] = str(_build_versioned_exe_fixture(
                    future_root, artifacts_root / "update-future", "1.0.2", nuget_config, layout_targets))
            proc = _run_harness(harness_env, artifacts_root)
            self.assertEqual(0, proc.returncode, (proc.stdout or "") + (proc.stderr or ""))
            self.assertIn("PASS", proc.stdout)
            dialog_proc = _run_harness(harness_env, artifacts_root, ["--app-dialog-fixture"])
            self.assertEqual(0, dialog_proc.returncode, (dialog_proc.stdout or "") + (dialog_proc.stderr or ""))
            self.assertIn("WPF app dialog interaction fixture: PASS", dialog_proc.stdout)
            workspace_proc = _run_harness(harness_env, artifacts_root, ["--image-workspace-fixture"])
            self.assertEqual(0, workspace_proc.returncode, (workspace_proc.stdout or "") + (workspace_proc.stderr or ""))
            self.assertIn("WPF image workspace fixture: PASS", workspace_proc.stdout)
            scroll_proc = _run_harness(harness_env, artifacts_root, ["--scroll-routing-fixture"])
            self.assertEqual(0, scroll_proc.returncode, (scroll_proc.stdout or "") + (scroll_proc.stderr or ""))
            self.assertIn("WPF scroll routing fixture: PASS", scroll_proc.stdout)
            csv_layout_proc = _run_harness(harness_env, artifacts_root, ["--csv-layout-fixture"])
            self.assertEqual(0, csv_layout_proc.returncode, (csv_layout_proc.stdout or "") + (csv_layout_proc.stderr or ""))
            self.assertIn("WPF CSV low-height layout fixture: PASS", csv_layout_proc.stdout)
            native_repro_proc = _run_harness(harness_env, artifacts_root, ["--csv-native-repro-fixture"])
            self.assertEqual(0, native_repro_proc.returncode, (native_repro_proc.stdout or "") + (native_repro_proc.stderr or ""))
            self.assertIn("WPF CSV native-repro fixture: PASS", native_repro_proc.stdout)
            csv_budget_proc = _run_harness(harness_env, artifacts_root, ["--csv-budget-fixture"])
            self.assertEqual(0, csv_budget_proc.returncode, (csv_budget_proc.stdout or "") + (csv_budget_proc.stderr or ""))
            self.assertIn("WPF CSV budget fixture: PASS", csv_budget_proc.stdout)
            v_batch_proc = _run_harness(harness_env, artifacts_root, ["--v-batch-fixture"])
            self.assertEqual(0, v_batch_proc.returncode, (v_batch_proc.stdout or "") + (v_batch_proc.stderr or ""))
            self.assertIn("WPF V-batch fixture: PASS", v_batch_proc.stdout)
            n15_proc = _run_harness(harness_env, artifacts_root, ["--n15-fixture"])
            self.assertEqual(0, n15_proc.returncode, (n15_proc.stdout or "") + (n15_proc.stderr or ""))
            self.assertIn("WPF N1-N10 fixture: PASS", n15_proc.stdout)
            u16_proc = _run_harness(harness_env, artifacts_root, ["--u16-fixture"])
            self.assertEqual(0, u16_proc.returncode, (u16_proc.stdout or "") + (u16_proc.stderr or ""))
            self.assertIn("WPF U1-U9/C1-C6 fixture: PASS", u16_proc.stdout)
            h19_proc = _run_harness(harness_env, artifacts_root, ["--h19-fixture"])
            self.assertEqual(0, h19_proc.returncode, (h19_proc.stdout or "") + (h19_proc.stderr or ""))
            self.assertIn("WPF H19 header fixture: PASS", h19_proc.stdout)
            f20_proc = _run_harness(harness_env, artifacts_root, ["--f20-fixture"])
            self.assertEqual(0, f20_proc.returncode, (f20_proc.stdout or "") + (f20_proc.stderr or ""))
            self.assertIn("WPF F20 fixture: PASS", f20_proc.stdout)
            b18_proc = _run_harness(harness_env, artifacts_root, ["--b18-fixture"])
            self.assertEqual(0, b18_proc.returncode, (b18_proc.stdout or "") + (b18_proc.stderr or ""))
            self.assertIn("WPF B18 Q1 fixture: PASS", b18_proc.stdout)
            transition_proc = _run_harness(harness_env, artifacts_root, ["--update-window-transition-fixture"])
            self.assertEqual(0, transition_proc.returncode, (transition_proc.stdout or "") + (transition_proc.stderr or ""))
            self.assertIn("WPF update window transition fixture: PASS", transition_proc.stdout)
            region_grid_proc = _run_harness(harness_env, artifacts_root, ["--region-grid-fixture"])
            self.assertEqual(0, region_grid_proc.returncode, (region_grid_proc.stdout or "") + (region_grid_proc.stderr or ""))
            self.assertIn("WPF region grid fixture: PASS", region_grid_proc.stdout)
            english_pages_proc = _run_harness(harness_env, artifacts_root, ["--english-pages-fixture"])
            self.assertEqual(0, english_pages_proc.returncode, (english_pages_proc.stdout or "") + (english_pages_proc.stderr or ""))
            self.assertIn("WPF English pages fixture: PASS", english_pages_proc.stdout)
            fixture_out = os.environ.get("VNTEXT_UPDATER_PRESENTATION_FIXTURE_OUT")
            if fixture_out:
                import shutil
                destination = Path(fixture_out).resolve()
                self.assertEqual(destination, (ROOT / "DEV_RUN" / "bootstrap-build").resolve())
                for filename in ("VNText.Studio.Workflow.Tests.dll", "VNText.Studio.Workflow.Tests.deps.json", "VNText.Studio.Workflow.Tests.runtimeconfig.json"):
                    candidates = [artifacts_root / "bin" / "VNText.Studio.Workflow.Tests" / "release" / filename]
                    self.assertTrue(candidates, filename)
                    destination.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(candidates[0], destination / filename)
            outcome = "PASS"
            # Real SDK boundary: the baseline/candidate fixture builds (fresh CLI homes), `dotnet build`/`run` and the
            # harness all ran above; none may leave a `<home>\\.dotnet\\tools` entry (or any change) in the persistent
            # User/Machine PATH, and this process's PATH is unchanged (no growth between task boundaries).
            if registry_before is not None:
                self.assertEqual(registry_before, _raw_registry_paths())
                self.assertEqual(process_path_before, os.environ.get("PATH", ""))
        finally:
            subprocess.run(
                [str(DOTNET), "build-server", "shutdown"],
                cwd=str(ROOT),
                env=harness_env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            cleanup_report = cleanup_after_test(
                [owned_root],
                reason="test_wpf_workflow.py",
                outcome=outcome,
                scope_id=scope_id,
                run_id=run_id,
            )
        if outcome == "PASS":
            self.assertTrue(cleanup_report and cleanup_report.get("ok"), cleanup_report)


if __name__ == "__main__":
  unittest.main()
