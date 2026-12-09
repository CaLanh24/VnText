"""Focused hash and path-boundary checks for the single-file Setup payload."""
from __future__ import annotations

import sys
from pathlib import Path
import os
import stat
import base64
import subprocess
import unittest
import zipfile
import hashlib
import json
import re
from uuid import uuid4

def _bootstrap_tests():
    cur = Path(__file__).resolve().parent
    while cur.name != "tests" and cur.parent != cur:
        cur = cur.parent
    sys.path.insert(0, str(cur / "lib"))
    from bootstrap import bootstrap
    return bootstrap(__file__)

TESTS, ROOT, _LIB = _bootstrap_tests()
sys.path.insert(0, str(ROOT / "release"))
import package_installer
import publish_owner_wpf_update
from work_paths import WORK_ROOT, new_scope_id, register_artifact, artifact_scope
sys.path.insert(0, str(TESTS / "tools"))
from cleanup_work_artifacts import cleanup_after_test


class SetupPackageTests(unittest.TestCase):
    def test_isolated_publisher_scope_can_be_nested_under_registered_candidate(self):
        from work_paths import work_temp_dir

        work = work_temp_dir("setup-version-guard")
        parent = work / "candidate-0.1.5"
        source = parent / "source"
        source.mkdir(parents=True)
        run_scope = "setup-publish-test"
        run_root = parent / run_scope
        release_root = run_root / "ReleaseRoot"
        helper = ["Resolve-IsolatedPublishArtifactRoot"]

        def invoke(dev=source, parent_arg=parent, release=release_root, work_root=work):
            command = ("Resolve-IsolatedPublishArtifactRoot "
                       f"'{dev}' '{work_root}' '{parent_arg}' '{run_scope}' '{release}' $true")
            return self._publisher_call(helper, command)

        allowed = invoke()
        self.assertEqual(0, allowed.returncode, allowed.stdout + allowed.stderr)
        self.assertEqual(str(run_root), allowed.stdout.strip())
        run_root.mkdir()
        reused = invoke()
        self.assertNotEqual(0, reused.returncode)
        self.assertIn("Refusing to reuse", reused.stderr)
        run_root.rmdir()
        wrong_source = invoke(dev=work / "other-source")
        self.assertNotEqual(0, wrong_source.returncode)
        wrong_parent = invoke(parent_arg=work / "elsewhere")
        self.assertNotEqual(0, wrong_parent.returncode)
        outside_release = invoke(release=work / "ReleaseRoot")
        self.assertNotEqual(0, outside_release.returncode)
        contradictory_snapshot_work_root = invoke(work_root=source / "RELEASE_RUN")
        self.assertNotEqual(0, contradictory_snapshot_work_root.returncode)

    def test_wpf_brand_assets_require_all_product_files_and_exact_hashes(self):
        import shutil
        names = ("release/assets/vntext_studio.ico",
                 "wpf_app/VNText.Studio.App/Assets/vntext_studio.ico",
                 "wpf_app/VNText.Studio.App/Assets/vntext_studio_logo_128.png",
                 "wpf_app/VNText.Studio.App/Assets/vntext_studio_logo_256.png")
        generated = WORK_ROOT / f"wpf-brand-{uuid4().hex}"
        with artifact_scope(generated, artifact_id=generated.name, kind="test_fixture",
                            owner="test_setup_package.py", purpose="WPF brand integrity test"):
            for name in names:
                target = generated / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
            command = f"Assert-WpfBrandAssets '{generated}' '{ROOT}'"
            helpers = ["Get-Sha256", "Assert-WpfBrandAssets"]
            result = self._publisher_call(helpers, command)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            for name in names:
                target = generated / name
                original = target.read_bytes()
                target.write_bytes(b"tampered")
                self.assertNotEqual(0, self._publisher_call(helpers, command).returncode, name)
                target.unlink()
                self.assertNotEqual(0, self._publisher_call(helpers, command).returncode, name)
                target.write_bytes(original)

    def test_in_app_release_policy_requires_complete_older_baseline_and_full_app_route(self):
        work = WORK_ROOT / f"update-policy-{uuid4().hex}"
        with artifact_scope(work, artifact_id=work.name, kind="test_fixture", owner="test_setup_package.py", purpose="In-app release admission and no mutation"):
            (work / "app").mkdir(parents=True)
            (work / "VNText Studio.exe").write_bytes(b"fixture: admission only; not a valid package")
            (work / "app/VERSION.txt").write_text("0.1.7")
            (work / "app/RELEASE.json").write_text('{"version":"0.1.7"}')
            def call(version="0.1.8", baseline=str(work), skip="$true", owner="owner", repo="repo"):
                return self._publisher_call(["Assert-InAppReleasePolicy"], f"Assert-InAppReleasePolicy '{version}' '{baseline}' {skip} '{owner}' '{repo}'")
            before = {str(p.relative_to(work)): p.read_bytes() for p in work.rglob('*') if p.is_file()}
            self.assertEqual(0, call().returncode)
            for kwargs in ({"baseline":""}, {"skip":"$false"}, {"owner":""}, {"repo":""}, {"version":"0.1.7-rc"}):
                self.assertNotEqual(0, call(**kwargs).returncode, kwargs)
            self.assertEqual(0, call(version="0.1.7", baseline="", skip="$false", owner="", repo="").returncode)
            self.assertEqual(before, {str(p.relative_to(work)): p.read_bytes() for p in work.rglob('*') if p.is_file()})
            self.assertNotEqual(0, call(version="0.1.9").returncode)  # previous baseline + legacy0.1.7 required
            legacy = work / "legacy"
            (legacy / "app").mkdir(parents=True)
            (legacy / "VNText Studio.exe").write_bytes(b"legacy fixture")
            (legacy / "app/VERSION.txt").write_text("0.1.7")
            (legacy / "app/RELEASE.json").write_text('{"version":"0.1.7"}')
            (work / "app/VERSION.txt").write_text("0.1.8")
            (work / "app/RELEASE.json").write_text('{"version":"0.1.8"}')
            self.assertNotEqual(0, call(version="0.1.9").returncode)
            routed = self._publisher_call(["Assert-InAppReleasePolicy"], f"Assert-InAppReleasePolicy '0.1.9' '{work}' $true 'owner' 'repo' '{legacy}'")
            self.assertEqual(0, routed.returncode, routed.stdout + routed.stderr)
            (legacy / "app/VERSION.txt").write_text("0.1.6")
            self.assertNotEqual(0, self._publisher_call(["Assert-InAppReleasePolicy"], f"Assert-InAppReleasePolicy '0.1.9' '{work}' $true 'owner' 'repo' '{legacy}'").returncode)
            for version in ("0.1.6", "0.1.8"):
                (work / "app/VERSION.txt").write_text(version)
                (work / "app/RELEASE.json").write_text(json.dumps({"version":version}))
                self.assertNotEqual(0, call().returncode)
            (work / "app/VERSION.txt").write_text("0.1.7")
            self.assertNotEqual(0, call().returncode)  # metadata still0.1.8
            (work / "app/RELEASE.json").unlink()
            self.assertNotEqual(0, call().returncode)

    def test_in_app_release_policy_accepts_distinct_direct_route_baselines(self):
        work = WORK_ROOT / f"update-additional-baselines-{uuid4().hex}"
        with artifact_scope(work, artifact_id=work.name, kind="test_fixture", owner="test_setup_package.py", purpose="Direct-to-latest candidate route admission"):
            def make_root(name, version):
                root = work / name
                (root / "app").mkdir(parents=True)
                (root / "VNText Studio.exe").write_bytes(b"fixture")
                (root / "app/VERSION.txt").write_text(version)
                (root / "app/RELEASE.json").write_text(json.dumps({"version": version}))
                return root

            primary = make_root("primary", "0.1.10")
            legacy = make_root("legacy", "0.1.7")
            old_a = make_root("old-a", "0.1.8")
            old_b = make_root("old-b", "0.1.9")

            def call(extras):
                extra_args = "@(" + ",".join(f"'{root}'" for root in extras) + ")" if extras else "@()"
                command = (f"Assert-InAppReleasePolicy '0.1.11' '{primary}' $true 'owner' 'repo' "
                           f"'{legacy}' {extra_args}")
                return self._publisher_call(["Assert-InAppReleasePolicy"], command)

            accepted = call([old_a, old_b])
            self.assertEqual(0, accepted.returncode, accepted.stdout + accepted.stderr)
            self.assertNotEqual(0, call([old_a, old_a]).returncode)
            self.assertNotEqual(0, call([make_root("future", "0.1.12")]).returncode)
            mismatched = make_root("mismatch", "0.1.8")
            (mismatched / "app/RELEASE.json").write_text('{"version":"0.1.9"}')
            self.assertNotEqual(0, call([mismatched]).returncode)

    def test_baseline_route_copy_checks_identity_digest_and_immutable_collision(self):
        work = WORK_ROOT / f"route-copy-{uuid4().hex}"
        with artifact_scope(work, artifact_id=work.name, kind="test_fixture", owner="test_setup_package.py", purpose="Actual baseline route publication copy"):
            stage, output = work / "stage", work / "output"
            stage.mkdir(parents=True); output.mkdir()
            data = b"fixture package: copying guard only"
            digest = hashlib.sha256(data).hexdigest()
            name = f"full-app-update-from-0.1.8-to-0.1.9-{digest[:16]}.zip"
            feed_name = "full-app-update-from-0.1.8-to-0.1.9-current.json"
            (stage / name).write_bytes(data)
            feed = {"package_file":name, "package_sha256":digest, "manifest":{"version":"0.1.9", "source_sha":"1"*40, "source_tree_sha256":"2"*64}}
            (stage / feed_name).write_text(json.dumps(feed))
            (output / "legacy-sentinel.zip").write_bytes(b"retain old package")
            def copy():
                return self._publisher_call(["Get-Sha256", "Copy-BaselineUpdateRoutes"], f"Copy-BaselineUpdateRoutes '{stage}' '{output}' '0.1.9' '{'1'*40}' '{'2'*64}'")
            first = copy(); self.assertEqual(0, first.returncode, first.stdout + first.stderr)
            self.assertEqual(data, (output / name).read_bytes())
            self.assertEqual(0, copy().returncode)
            (output / name).write_bytes(b"collision")
            self.assertNotEqual(0, copy().returncode)
            self.assertEqual(b"collision", (output / name).read_bytes())
            self.assertEqual(b"retain old package", (output / "legacy-sentinel.zip").read_bytes())
            (output / name).write_bytes(data)
            feed['manifest']['source_sha'] = '3'*40
            (stage / feed_name).write_text(json.dumps(feed))
            self.assertNotEqual(0, copy().returncode)
            self.assertEqual(data, (output / name).read_bytes())

    def test_setup_mode_rejects_ambiguous_or_invalid_wpf_versions(self):
        helper = ["Get-WpfUpdateVersionNumeric"]
        self.assertEqual(0, self._publisher_call(helper, "Get-WpfUpdateVersionNumeric '' $true").returncode)
        for command in ("Get-WpfUpdateVersionNumeric '0.1.2' $true",
                        "Get-WpfUpdateVersionNumeric '' $false",
                        "Get-WpfUpdateVersionNumeric 'invalid' $false"):
            self.assertNotEqual(0, self._publisher_call(helper, command).returncode, command)
        valid = self._publisher_call(helper, "Get-WpfUpdateVersionNumeric '0.1.3' $false")
        self.assertEqual(0, valid.returncode, valid.stdout + valid.stderr)
        self.assertEqual("0.1.3.0", valid.stdout.strip())

    def test_update_feed_switch_preserves_backup_and_fails_without_pending(self):
        work = WORK_ROOT / f"feed-switch-{uuid4().hex}"
        with artifact_scope(work, artifact_id=work.name, kind="test_fixture",
                            owner="test_setup_package.py", purpose="Actual atomic feed switch and no-feed mode"):
            work.mkdir()
            pending, current, previous = (work / name for name in ("pending", "current", "previous"))
            def switch(has_staged, had_previous):
                return self._publisher_call(["Switch-UpdateFeed"],
                    f"Switch-UpdateFeed '{pending}' '{current}' '{previous}' ${str(has_staged).lower()} ${str(had_previous).lower()}")
            empty = switch(False, False)
            self.assertEqual(0, empty.returncode, empty.stderr)
            self.assertEqual("False", empty.stdout.strip())
            self.assertFalse(current.exists())
            current.write_bytes(b"old feed")
            removed = switch(False, True)
            self.assertEqual(0, removed.returncode, removed.stderr)
            self.assertFalse(current.exists())
            self.assertEqual(b"old feed", previous.read_bytes())
            def restore(had_previous):
                return self._publisher_call(["Restore-UpdateFeed"],
                    f"Restore-UpdateFeed '{current}' '{previous}' '{work / 'failed'}' ${str(had_previous).lower()}")
            rollback_removed = restore(True)
            self.assertEqual(0, rollback_removed.returncode, rollback_removed.stderr)
            self.assertEqual(b"old feed", current.read_bytes())
            missing = switch(True, True)
            self.assertNotEqual(0, missing.returncode)
            self.assertEqual(b"old feed", current.read_bytes())
            pending.write_bytes(b"new feed")
            replaced = switch(True, True)
            self.assertEqual(0, replaced.returncode, replaced.stderr)
            self.assertEqual(b"new feed", current.read_bytes())
            self.assertEqual(b"old feed", previous.read_bytes())
            self.assertFalse(pending.exists())
            rollback_replaced = restore(True)
            self.assertEqual(0, rollback_replaced.returncode, rollback_replaced.stderr)
            self.assertEqual(b"old feed", current.read_bytes())
            self.assertFalse(previous.exists())
            current.unlink()
            pending.write_bytes(b"first feed")
            created = switch(True, False)
            self.assertEqual(0, created.returncode, created.stderr)
            self.assertEqual(b"first feed", current.read_bytes())
            self.assertFalse(previous.exists())
            rollback_first = restore(False)
            self.assertEqual(0, rollback_first.returncode, rollback_first.stderr)
            self.assertFalse(current.exists())

    def _publisher_call(self, names, command):
        source = str(ROOT / "release" / "publish.ps1").replace("'", "''")
        selected = ",".join("'" + name + "'" for name in names)
        script = f"""
$ErrorActionPreference = 'Stop'
$tokens = $null; $errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile('{source}', [ref]$tokens, [ref]$errors)
if ($errors.Count) {{ throw ($errors | Out-String) }}
$names = @({selected})
$functions = @($ast.FindAll({{ param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -in $names }}, $false))
if ($functions.Count -ne $names.Count) {{ throw 'Publisher helper missing' }}
foreach ($function in $functions) {{ . ([scriptblock]::Create($function.Extent.Text)) }}
{command}
"""
        return subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                              capture_output=True, text=True, timeout=30)

    def test_project_notices_copy_hash_and_missing_source(self):
        from work_paths import work_temp_dir
        import shutil

        work = work_temp_dir("setup-notices")
        sources = {
            "LICENSE": "APACHE-2.0.txt", "NOTICE": "NOTICE",
            "THIRD_PARTY_NOTICES.md": "THIRD_PARTY_NOTICES.md",
            **{f"release/licenses/{name}": f"python/{name}" for name in (
                "ctranslate2-MIT.txt", "sentencepiece-darts_clone.txt",
                "sentencepiece-esaxx.txt", "sentencepiece-protobuf-lite.txt")},
            **{f"release/licenses/{name}": f"native/{name}" for name in (
                "cudnn-9.10.2-eula.html", "cudnn-9.10.2-acknowledgements.html",
                "intel-2025.3-cpp-eula.rtf", "intel-2025.3-customer-terms.txt", "intel-2025.3-credist.txt",
                "intel-2025.3-compiler-third-party-programs.txt",
                "intel-2025.3-openmp-third-party-programs.txt", "intel-2025.3-tbb-license.txt",
                "intel-2025.3-tbb-third-party-programs.txt")},
        }
        fixture = work / "source"
        app = work / "app"
        for relative in sources:
            target = fixture / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, target)
        def copy():
            return self._publisher_call(["Copy-ProjectNotices"], f"Copy-ProjectNotices '{fixture}' '{app}'")
        copied = copy()
        self.assertEqual(0, copied.returncode, copied.stdout + copied.stderr)
        for relative, destination in sources.items():
            self.assertEqual((ROOT / relative).read_bytes(), (app / "licenses" / destination).read_bytes())
        for relative in sources:
            saved = (fixture / relative).read_bytes()
            (fixture / relative).unlink()
            missing = copy()
            self.assertNotEqual(0, missing.returncode)
            self.assertIn("Release license source missing", missing.stderr)
            (fixture / relative).write_bytes(saved)
        publish_source = (ROOT / "release" / "publish.ps1").read_text(encoding="utf-8")
        layout = publish_source[publish_source.index("function Assert-ReleaseLayout("):]
        for name in (
            "intel-2025.3-cpp-eula.rtf", "intel-2025.3-credist.txt",
            "intel-2025.3-customer-terms.txt",
            "intel-2025.3-compiler-third-party-programs.txt",
            "intel-2025.3-openmp-third-party-programs.txt", "intel-2025.3-tbb-license.txt",
            "intel-2025.3-tbb-third-party-programs.txt",
        ):
            self.assertIn(f'"native\\{name}"', layout)
        print(f"NOTICE_COPY: {len(sources)} exact copy/hash matches; {len(sources)} missing-input rejections")

    def test_installer_version_guard_rejects_mismatch(self):
        from work_paths import work_temp_dir

        work = work_temp_dir("setup-version-guard")
        source = work / "fixture.cs"
        source.write_text("class Fixture { static void Main() {} }", encoding="utf-8")
        csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        assembly = work / "fixture.exe"
        built = subprocess.run([str(csc), "/nologo", f"/out:{assembly}", str(source)],
                               capture_output=True, text=True, timeout=90)
        self.assertEqual(0, built.returncode, built.stdout + built.stderr)
        rejected = self._publisher_call(["Assert-SetupVersion"], f"Assert-SetupVersion '{assembly}' '2.3.4' '2.3.4.0'")
        self.assertNotEqual(0, rejected.returncode)
        self.assertIn("Installer version mismatch", rejected.stderr)
        invalid = self._publisher_call(["Write-SetupVersionSource"], f"Write-SetupVersionSource '{work / 'invalid.cs'}' '2.3.4' '2.3.5.0'")
        self.assertNotEqual(0, invalid.returncode)
        self.assertFalse((work / "invalid.cs").exists())

    def test_publisher_layout_rejects_fmod_binaries(self):
        from work_paths import work_temp_dir

        root = work_temp_dir("setup-fmod-guard")
        source = (ROOT / "release" / "publish.ps1").read_text(encoding="utf-8")
        start = source.index("function Assert-ReleaseLayout(")
        end = source.index("\nif ($RequireIsolatedArtifacts)", start)
        function = source[start:end]
        for name in ("fmod.dll", "FMODSTUDIO.DLL", "libfmod.so.13", "libfmod.dylib"):
            binary = root / name
            binary.write_bytes(b"vendor fixture")
            quoted_root = str(root).replace("'", "''")
            command = function + f"\nAssert-ReleaseLayout '{quoted_root}' '8.0.30' '8.0.30'"
            proc = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                capture_output=True, text=True, timeout=30,
            )
            self.assertNotEqual(0, proc.returncode)
            self.assertIn("RELEASE contains vendor FMOD binaries", proc.stderr)
            binary.unlink()

    def test_hash_inventory_and_traversal_rejection(self):
        work = WORK_ROOT / f"setup-package-{uuid4().hex}"
        scope = os.environ.get("VNTEXT_ARTIFACT_SCOPE_ID") or new_scope_id("setup-package")
        run_id = os.environ.get("VNTEXT_ARTIFACT_RUN_ID") or scope
        register_artifact(artifact_id=f"setup-package:{work.name}", path=work, kind="test_workspace", created_by="test_setup_package.py", owner="test_setup_package.py", purpose="Setup package hash and traversal test", lifecycle="DISPOSABLE", scope_id=scope, run_id=run_id)
        payload = work / "payload"
        archive = work / "payload.zip"
        payload.mkdir(parents=True, exist_ok=True)
        (payload / "app" / "worker").mkdir(parents=True, exist_ok=True)
        (payload / "app" / "worker" / "app.py").write_text("payload", encoding="utf-8")
        license_dir = payload / "app" / "licenses"
        license_dir.mkdir(parents=True)
        copied = self._publisher_call(["Copy-ProjectNotices"], f"Copy-ProjectNotices '{ROOT}' '{payload / 'app'}'")
        self.assertEqual(0, copied.returncode, copied.stdout + copied.stderr)
        (payload / "VNText Studio.exe").write_bytes(b"main app")
        (payload / "Uninstall.exe").write_bytes(b"uninstaller")
        outcome = "FAIL"
        try:
            manifest = package_installer.build(payload, archive)
            self.assertEqual({
                "app/worker/app.py",
                "app/licenses/APACHE-2.0.txt",
                "app/licenses/NOTICE",
                "app/licenses/THIRD_PARTY_NOTICES.md",
                "app/licenses/python/ctranslate2-MIT.txt",
                "app/licenses/python/sentencepiece-darts_clone.txt",
                "app/licenses/python/sentencepiece-esaxx.txt",
                "app/licenses/python/sentencepiece-protobuf-lite.txt",
                "app/licenses/native/cudnn-9.10.2-eula.html",
                "app/licenses/native/cudnn-9.10.2-acknowledgements.html",
                "app/licenses/native/intel-2025.3-cpp-eula.rtf",
                "app/licenses/native/intel-2025.3-customer-terms.txt",
                "app/licenses/native/intel-2025.3-credist.txt",
                "app/licenses/native/intel-2025.3-compiler-third-party-programs.txt",
                "app/licenses/native/intel-2025.3-openmp-third-party-programs.txt",
                "app/licenses/native/intel-2025.3-tbb-license.txt",
                "app/licenses/native/intel-2025.3-tbb-third-party-programs.txt",
                "VNText Studio.exe",
                "Uninstall.exe",
            }, set(manifest["files"]))
            self.assertEqual(manifest, package_installer.verify(archive))
            (payload / "unexpected.txt").write_text("not allowed", encoding="utf-8")
            with self.assertRaises(ValueError):
                package_installer.build(payload, work / "invalid-layout.zip")
            (payload / "unexpected.txt").unlink()
            csc = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
            if not csc.is_file():
                csc = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework" / "v4.0.30319" / "csc.exe"
            source = ROOT / "release" / "Setup.cs"
            references = [f"/reference:{name}.dll" for name in ("System.Windows.Forms", "System.Web.Extensions", "System.IO.Compression", "System.IO.Compression.FileSystem")]
            setup_exe = work / "Setup.exe"
            uninstaller = work / "Uninstall.exe"
            version = (ROOT / "VERSION.txt").read_text(encoding="utf-8").strip()
            numeric = version.split("-", 1)[0] + ".0"
            attributes = work / "SetupVersion.cs"
            generated = self._publisher_call(["Write-SetupVersionSource"], f"Write-SetupVersionSource '{attributes}' '{version}' '{numeric}'")
            self.assertEqual(0, generated.returncode, generated.stdout + generated.stderr)
            built = subprocess.run([str(csc), "/nologo", "/target:winexe", f"/out:{setup_exe}", f"/resource:{archive},Payload.zip", *references, str(source), str(attributes)], capture_output=True, text=True, timeout=90)
            self.assertEqual(0, built.returncode, built.stdout + built.stderr)
            built_uninstaller = subprocess.run([str(csc), "/nologo", "/target:winexe", "/define:UNINSTALLER", f"/out:{uninstaller}", *references, str(source), str(attributes)], capture_output=True, text=True, timeout=90)
            self.assertEqual(0, built_uninstaller.returncode, built_uninstaller.stdout + built_uninstaller.stderr)
            self.assertTrue(setup_exe.is_file() and uninstaller.is_file())
            for executable in (setup_exe, uninstaller):
                checked = self._publisher_call(["Assert-SetupVersion"], f"Assert-SetupVersion '{executable}' '{version}' '{numeric}'")
                self.assertEqual(0, checked.returncode, checked.stdout + checked.stderr)
            print(f"INSTALLER_VERSION: actual Setup + Uninstall PE Product={version}; File/Assembly={numeric}")
            changed = work / "changed.zip"
            with zipfile.ZipFile(archive) as original, zipfile.ZipFile(changed, "w") as altered:
                for item in original.infolist():
                    altered.writestr(item.filename, b"tampered" if item.filename == "app/worker/app.py" else original.read(item))
            with self.assertRaises(ValueError):
                package_installer.verify(changed)
            traversal = work / "traversal.zip"
            with zipfile.ZipFile(archive) as original, zipfile.ZipFile(traversal, "w") as altered:
                for item in original.infolist():
                    altered.writestr(item.filename, original.read(item))
                altered.writestr("../escape.txt", "unsafe")
            with self.assertRaises(ValueError):
                package_installer.verify(traversal)
            setup_source = source.read_text(encoding="utf-8")
            publish_source = (ROOT / "release" / "publish.ps1").read_text(encoding="utf-8")
            self.assertIn("function Copy-ProjectNotices", publish_source)
            self.assertIn("Copy-ProjectNotices $DevRoot $stagingApp", publish_source)
            self.assertIn('"python\\sentencepiece-protobuf-lite.txt"', publish_source)
            self.assertIn('Source = "release\\licenses\\ctranslate2-MIT.txt"', publish_source)
            self.assertIn('Source = "release\\licenses\\intel-2025.3-cpp-eula.rtf"', publish_source)
            self.assertIn('Source = "release\\licenses\\intel-2025.3-customer-terms.txt"', publish_source)
            self.assertIn('"native\\intel-2025.3-customer-terms.txt"', publish_source)
            self.assertIn("private const string IntelTermsPath", setup_source)
            self.assertIn("private const string IntelEulaPath", setup_source)
            self.assertIn("View original Intel agreement", setup_source)
            self.assertIn("ShowOriginalIntelEula(eula)", setup_source)
            install_source = setup_source[setup_source.index("private static int Install(string[] args)"):setup_source.index("private const string ShortcutRecordName")]
            self.assertIn("try { accepted = ConfirmIntelTerms(); }", install_source)
            self.assertLess(install_source.index("termsVietnamese = UseVietnamese(args)"), install_source.index("ConfirmIntelTerms()"))   # /lang applies to the legal chrome too
            for localized in ("Chấp nhận và tiếp tục", "Từ chối", "Xem thỏa thuận Intel gốc"):
                self.assertIn(localized, setup_source)
            self.assertLess(install_source.index("ConfirmIntelTerms()"), install_source.index("new SetupWizard("))      # terms first, then the wizard; nothing is written by either before Install
            self.assertIn("if (!accepted) return 1;", install_source)
            self.assertIn("Setup could not verify the Intel terms in its payload:", install_source)
            self.assertIn("return 2;", install_source)
            consent_source = setup_source[setup_source.index("private static bool ConfirmIntelTerms"):setup_source.index("private static void ShowOriginalIntelEula")]
            self.assertIn('accept.DialogResult = DialogResult.Yes;', consent_source)
            self.assertIn('decline.DialogResult = DialogResult.No;', consent_source)
            self.assertIn('return form.ShowDialog() == DialogResult.Yes;', consent_source)
            self.assertEqual(2, consent_source.count("VerifyPayloadEntry(zip, manifest,"))
            self.assertNotIn("VerifyPayload(zip, manifest", consent_source)
            self.assertNotIn("Directory.CreateDirectory", consent_source)
            self.assertNotIn("File.Write", consent_source)
            self.assertIn("private static ZipArchiveEntry VerifyPayloadEntry(ZipArchive zip, PayloadManifest manifest, string relative)", setup_source)
            self.assertIn('throw new InvalidDataException("Payload hash mismatch: " + relative);', setup_source)
            terms_source = (ROOT / "release" / "licenses" / "intel-2025.3-customer-terms.txt").read_text(encoding="utf-8")
            self.assertIn("7.1 Intel will not be liable", terms_source)
            self.assertIn("will not exceed $100", terms_source)
            self.assertIn("not to VNText Studio source code", terms_source)
            self.assertIn("Apache License 2.0", terms_source)
            self.assertIn('entry.FullName, "VNText Studio.exe"', setup_source)
            self.assertIn('SafeTarget(root, entry.FullName)', setup_source)
            self.assertNotIn('CreateShortcut(root)', setup_source)
            self.assertIn('LegacyShortcutName = "VNText Studio.lnk"', setup_source)
            self.assertIn('data/install-manifest.json', setup_source)
            self.assertIn('RemoveEmptyProgramDirectories(root, obsolete)', setup_source)
            self.assertIn('WriteUpdateSource(root)', setup_source)
            self.assertIn('"github_owner", githubIdentity[0]', setup_source)
            self.assertIn('"github_repository", githubIdentity[1]', setup_source)
            self.assertIn('GetManifestResourceStream(GitHubUpdateSourceResourceName)', setup_source)
            self.assertNotIn('OWNER_PREVIEW', setup_source)
            self.assertNotIn('.preview/wpf-update-current.zip', setup_source)
            self.assertIn("[string]$WpfUpdateVersion", publish_source)
            self.assertIn('[string]$GitHubOwner = ""', publish_source)
            self.assertIn('[string]$GitHubRepository = ""', publish_source)
            self.assertIn('$githubConfigJson = @{ owner = $GitHubOwner; repository = $GitHubRepository } | ConvertTo-Json -Compress', publish_source)
            self.assertIn('$setupCompileArgs += [string]::Concat("/resource:", $githubConfigResource, ",VNText.Studio.GitHubUpdateSource.json")', publish_source)
            self.assertIn('VNText.Studio.GitHubUpdateSource.json', publish_source)
            self.assertIn('GitHub stable updates: unconfigured', publish_source)
            self.assertIn("Build WPF Updates candidate $WpfUpdateVersion", publish_source)
            self.assertIn("release\\publish_owner_wpf_update.py", publish_source)
            self.assertIn("$updatesStaging", publish_source)
            self.assertIn("GetVersionInfo($wpfUpdateExe).ProductVersion", publish_source)
            self.assertIn("$wpfUpdateProductVersion -ne $WpfUpdateVersion", publish_source)
            feed_commit = publish_source.index("$updateFeedCommitted = Switch-UpdateFeed")
            setup_hash_check = publish_source.index("if ((Get-Sha256 $pendingSetup) -ne $setupSha)")
            self.assertLess(setup_hash_check, feed_commit, "Updates feed must not replace its manifest before the new Setup hash is verified.")
            self.assertIn("WPF Updates retention:", publish_source)
            uninstall_source = setup_source[setup_source.index("private static int Uninstall("):]
            self.assertIn("BuildUninstallCleanupCommand(root", uninstall_source)
            self.assertIn("BackgroundWorker", uninstall_source)
            self.assertIn("System.Windows.Forms.Timer", uninstall_source)
            self.assertIn("UI heartbeat", uninstall_source)
            self.assertIn("Application.Run(progress)", uninstall_source)
            self.assertNotIn("ChooseUninstallMode", setup_source)
            self.assertNotIn("CreateUninstallPlan", setup_source)
            self.assertNotIn(".vntext-uninstall-plan-", setup_source)
            self.assertNotIn('Start-Sleep', uninstall_source)
            self.assertNotIn('SilentlyContinue', uninstall_source)
            self.assertNotIn("Remove-Item", uninstall_source)
            # One explicit confirmation in the shared installer frame (header/footer); Enter and Escape both choose the safe Cancel.
            self.assertEqual(1, uninstall_source.count("ConfirmUninstall(root)"))
            self.assertEqual(1, uninstall_source.count("DialogResult = DialogResult.Yes"))
            self.assertEqual(1, uninstall_source.count("form.AcceptButton = no; form.CancelButton = no;"))
            self.assertNotIn("MessageBoxButtons.YesNo", uninstall_source)
            self.assertIn("data/", uninstall_source)
            self.assertIn("thư mục cài đặt vẫn còn nhưng trống", uninstall_source)
            self.assertIn("Final uninstall cleanup failed", uninstall_source)
            worker_source = setup_source[setup_source.index("private static void RemoveUninstallContents") :]
            self.assertIn("FileShare.None", worker_source)
            self.assertIn("FileAttributes.ReparsePoint", worker_source)
            self.assertIn('phase = "blocked"', worker_source)
            self.assertIn('phase = "failed"', worker_source)

            install_root = work / "uninstall-fixture"
            (install_root / "app").mkdir(parents=True)
            (install_root / "data").mkdir()
            (install_root / "Uninstall.exe").write_bytes(b"uninstaller")
            (install_root / "VNText Studio.exe").write_bytes(b"main app")
            (install_root / "app" / ".vntext-uninstall-plan-b80d5fe4d3cb42178e81b61f848bfee2.json").write_text(
                "stale plan from earlier uninstall", encoding="utf-8"
            )
            (install_root / "data" / "user.txt").write_text("user data", encoding="utf-8")
            (install_root / "unowned-note.txt").write_text("inside the chosen install folder", encoding="utf-8")
            synthetic_dir = install_root / "app" / "synthetic"
            synthetic_dir.mkdir(parents=True)
            (install_root / "app" / "subfolder").mkdir()
            (install_root / "app" / "subfolder" / "fixture.txt").write_text("app fixture", encoding="utf-8")
            for index in range(512):
                (synthetic_dir / f"file-{index:04d}.txt").write_text("fixture", encoding="utf-8")
            owner_root = work / "install-root"
            (owner_root / "app" / "Assets" / "Fonts").mkdir(parents=True)
            (owner_root / "app" / "Assets" / "Fonts" / "LICENSE.txt").write_text("same support file", encoding="utf-8")
            (owner_root / "data").mkdir()
            expected_entries = sum(1 for entry in install_root.rglob("*") if entry != install_root / "Uninstall.exe")
            harness_source = work / "uninstall_harness.cs"
            intel_tampered = work / "intel-terms-tampered.zip"
            intel_missing = work / "intel-terms-missing.zip"
            terms_path = "app/licenses/native/intel-2025.3-customer-terms.txt"
            for destination, omit_terms, tamper_terms in (
                (intel_tampered, False, True), (intel_missing, True, False),
            ):
                with zipfile.ZipFile(archive) as original, zipfile.ZipFile(destination, "w") as altered:
                    for item in original.infolist():
                        if omit_terms and item.filename == terms_path:
                            continue
                        content = original.read(item)
                        if tamper_terms and item.filename == terms_path:
                            content += b"tampered"
                        altered.writestr(item, content)
            harness_source.write_text(r"""
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;

internal static class UninstallHarness
{
    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }

    private static void VerifyPayload(Assembly assembly, string archivePath, string root)
    {
        var type = assembly.GetType("Setup", true);
        var read = type.GetMethod("ReadManifest", BindingFlags.NonPublic | BindingFlags.Static);
        var verify = type.GetMethod("VerifyPayload", BindingFlags.NonPublic | BindingFlags.Static);
        using (var file = File.OpenRead(archivePath))
        using (var zip = new System.IO.Compression.ZipArchive(file, System.IO.Compression.ZipArchiveMode.Read))
        {
            var manifest = read.Invoke(null, new object[] { zip });
            verify.Invoke(null, new object[] { zip, manifest, root });
        }
    }

    private static bool VerifyIntelEntries(Assembly assembly, string archivePath)
    {
        var type = assembly.GetType("Setup", true);
        var read = type.GetMethod("ReadManifest", BindingFlags.NonPublic | BindingFlags.Static);
        var manifestType = assembly.GetType("PayloadManifest", true);
        var verify = type.GetMethod("VerifyPayloadEntry", BindingFlags.NonPublic | BindingFlags.Static,
            null, new[] { typeof(System.IO.Compression.ZipArchive), manifestType, typeof(string) }, null);
        try
        {
            using (var file = File.OpenRead(archivePath))
            using (var zip = new System.IO.Compression.ZipArchive(file, System.IO.Compression.ZipArchiveMode.Read))
            {
                var manifest = read.Invoke(null, new object[] { zip });
                verify.Invoke(null, new object[] { zip, manifest, "app/licenses/native/intel-2025.3-customer-terms.txt" });
                verify.Invoke(null, new object[] { zip, manifest, "app/licenses/native/intel-2025.3-cpp-eula.rtf" });
            }
            return true;
        }
        catch (TargetInvocationException) { return false; }
    }

    private static bool InvokeConsent(Assembly assembly, string buttonName)
    {
        var setup = assembly.GetType("Setup", true);
        var confirm = setup.GetMethod("ConfirmIntelTerms", BindingFlags.NonPublic | BindingFlags.Static);
        var clicked = false;
        var timer = new System.Windows.Forms.Timer { Interval = 50 };
        timer.Tick += delegate
        {
            foreach (System.Windows.Forms.Form open in System.Windows.Forms.Application.OpenForms)
            {
                if (open.Text != "Intel oneAPI Redistributable Terms") continue;
                var buttons = open.Controls.Find(buttonName, true);
                if (buttons.Length == 0) continue;
                clicked = true;
                timer.Stop();
                ((System.Windows.Forms.Button)buttons[0]).PerformClick();
                return;
            }
        };
        timer.Start();
        var result = (bool)confirm.Invoke(null, null);
        timer.Stop();
        timer.Dispose();
        Require(clicked, "Intel consent button was not exercised: " + buttonName);
        return result;
    }

    private static int InvokeDeclinedInstall(Assembly assembly)
    {
        var setup = assembly.GetType("Setup", true);
        var install = setup.GetMethod("Install", BindingFlags.NonPublic | BindingFlags.Static);
        var clicked = false;
        var timer = new System.Windows.Forms.Timer { Interval = 50 };
        timer.Tick += delegate
        {
            foreach (System.Windows.Forms.Form open in System.Windows.Forms.Application.OpenForms)
            {
                if (open.Text != "Intel oneAPI Redistributable Terms") continue;
                var buttons = open.Controls.Find("declineIntelTerms", true);
                if (buttons.Length == 0) continue;
                clicked = true;
                timer.Stop();
                ((System.Windows.Forms.Button)buttons[0]).PerformClick();
                return;
            }
        };
        System.EventHandler startTimerWhenMessagePumpIsReady = null;
        startTimerWhenMessagePumpIsReady = delegate
        {
            System.Windows.Forms.Application.Idle -= startTimerWhenMessagePumpIsReady;
            timer.Start();
        };
        System.Windows.Forms.Application.Idle += startTimerWhenMessagePumpIsReady;
        int result;
        try
        {
            result = (int)install.Invoke(null, new object[] { new string[0] });
        }
        finally
        {
            System.Windows.Forms.Application.Idle -= startTimerWhenMessagePumpIsReady;
            timer.Stop();
            timer.Dispose();
        }
        Require(clicked, "Install did not present the Intel terms before opening the setup wizard.");
        return result;
    }

    [STAThread]
    private static int Main(string[] args)
    {
        var assembly = Assembly.LoadFrom(args[3]);
        var setupType = assembly.GetType("Setup", true);
        var helper = setupType.GetMethod("BuildUninstallCleanupCommand", BindingFlags.NonPublic | BindingFlags.Static);
        var progressFactory = setupType.GetMethod("CreateUninstallProgressForm", BindingFlags.NonPublic | BindingFlags.Static);
        Require(helper != null && progressFactory != null, "Uninstall progress or final helper entry point was not found.");
        var fixtureRoot = Path.GetFullPath(args[0]);
        var selfPath = Path.Combine(fixtureRoot, "Uninstall.exe");
        Require(VerifyIntelEntries(assembly, args[5]), "Valid Intel terms/EULA entries were rejected.");
        Require(!VerifyIntelEntries(assembly, args[6]), "Tampered Intel terms passed hash verification.");
        Require(!VerifyIntelEntries(assembly, args[7]), "Missing Intel terms passed manifest verification.");
        var beforeDeclinedInstall = Directory.GetFileSystemEntries(fixtureRoot).Length;
        Require(InvokeDeclinedInstall(assembly) == 1, "Declined Setup did not return the non-install exit code.");
        Require(Directory.GetFileSystemEntries(fixtureRoot).Length == beforeDeclinedInstall,
            "Declined Setup wrote into the selected test root.");
        Require(InvokeConsent(assembly, "acceptIntelTerms"), "Explicit Intel acceptance did not continue.");
        Require(!InvokeConsent(assembly, "declineIntelTerms"), "Intel decline did not stop consent.");
        Console.WriteLine("Intel terms accept/decline/tamper/missing/no-write checks PASS");
        var generated = (string)helper.Invoke(null, new object[] { fixtureRoot, 2147483647, selfPath });
        Require(generated.Contains("WaitForExit"), "Final helper does not wait for the uninstaller process.");
        Require(generated.Contains("[IO.File]::Delete($selfPath)") && generated.Contains("[IO.Directory]::GetFileSystemEntries($root).Length -ne 0"), "Final helper does not delete Uninstall.exe and verify the empty install folder.");
        Require(!generated.Contains("[IO.Directory]::Delete($root"), "Final helper deletes the install root.");
        Require(generated.Contains("GetPathRoot") && generated.Contains("ReparsePoint") && generated.Contains("Unexpected item appeared during final cleanup"), "Final helper lost its drive-root, reparse-point or exact-path guard.");
        Require(generated.Contains("Final uninstall cleanup failed") && generated.Contains("exit 1") && generated.Contains("exit 0"), "Final helper does not report failure with a nonzero exit code.");
        Require(!generated.Contains("Remove-Item") && !generated.Contains("Stop-Process"), "Final helper recurses or force-stops a process.");
        Require(!generated.Contains(".vntext-uninstall-plan-"), "Uninstall still creates a temporary plan file.");
        var parentStillRunning = true;
        try { Process.GetProcessById(2147483647).Dispose(); }
        catch (ArgumentException) { parentStillRunning = false; }
        Require(!parentStillRunning, "Final helper test requires a parent PID sentinel that is absent.");
        File.WriteAllText(args[1], generated, System.Text.Encoding.Unicode);

        var evidence = new List<Dictionary<string, object>>();
        var form = (System.Windows.Forms.Form)progressFactory.Invoke(null,
            new object[] { fixtureRoot, selfPath, 2147483647, false, evidence });
        form.Opacity = 0;
        form.ShowInTaskbar = false;
        var watchdogState = "waiting for progress form to complete";
        var watchdog = new System.Threading.Timer(delegate
        {
            Console.WriteLine("WATCHDOG: " + watchdogState);
            Console.Out.Flush();
            Environment.Exit(124);
        }, null, 10000, System.Threading.Timeout.Infinite);
        var details = (System.Windows.Forms.TextBox)form.Controls.Find("uninstallDetails", true)[0];
        var heartbeatControl = (System.Windows.Forms.Label)form.Controls.Find("uninstallHeartbeat", true)[0];
        var detailsText = details.Text;
        var heartbeatText = heartbeatControl.Text;
        form.FormClosing += delegate
        {
            detailsText = details.Text;
            heartbeatText = heartbeatControl.Text;
        };
        System.Windows.Forms.Application.Run(form);
        watchdog.Dispose();
        Require(Convert.ToInt32(form.Tag) == 0, "Fixture uninstall progress flow did not complete: " + detailsText);
        Console.WriteLine("UI_HEARTBEAT:" + heartbeatText);
        foreach (var update in evidence)
            Console.WriteLine("PROGRESS:" + new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(update));
        Require(File.Exists(selfPath), "Progress worker removed its own running executable.");
        Require(!File.Exists(Path.Combine(fixtureRoot, "data", "user.txt")), "Progress worker preserved install data.");
        Require(Directory.Exists(fixtureRoot), "Progress worker removed the root before the handoff helper.");
        Console.WriteLine("uninstall progress form and descendant cleanup PASS");
        var setupAssembly = Assembly.LoadFrom(args[3]);
        var ownerRoot = Path.GetFullPath(args[4]);
        VerifyPayload(setupAssembly, args[5], ownerRoot);
        var setup = setupAssembly.GetType("Setup", true);
        setup.GetMethod("WriteUpdateSource", BindingFlags.NonPublic | BindingFlags.Static).Invoke(null, new object[] { ownerRoot });
        setup.GetMethod("WriteInstallManifest", BindingFlags.NonPublic | BindingFlags.Static).Invoke(null,
            new object[] { Path.Combine(ownerRoot, "data", "install-manifest.json"), new List<string> { ".vntext-update-source.json" } });
        Console.WriteLine("Setup payload and local Updates source PASS");
        return 0;
    }
}
""", encoding="utf-8")
            harness = work / "uninstall_harness.exe"
            helper_script = work / "uninstall_helper.ps1"
            built_harness = subprocess.run([str(csc), "/nologo", "/target:exe", f"/out:{harness}", "/reference:System.Windows.Forms.dll", "/reference:System.Web.Extensions.dll", "/reference:System.IO.Compression.dll", str(harness_source)], capture_output=True, text=True, timeout=90)
            self.assertEqual(0, built_harness.returncode, built_harness.stdout + built_harness.stderr)
            try:
                exercised = subprocess.run([str(harness), str(install_root), str(helper_script), str(uninstaller), str(setup_exe), str(owner_root), str(archive), str(intel_tampered), str(intel_missing)], capture_output=True, text=True, timeout=30)
            except subprocess.TimeoutExpired as error:
                self.fail(f"Uninstall fixture exceeded its watchdog timeout; stdout={error.stdout!r}; stderr={error.stderr!r}")
            self.assertEqual(0, exercised.returncode, exercised.stdout + exercised.stderr)
            self.assertIn("uninstall progress form and descendant cleanup PASS", exercised.stdout)
            self.assertIn("Intel terms accept/decline/tamper/missing/no-write checks PASS", exercised.stdout)
            self.assertIn("Setup payload and local Updates source PASS", exercised.stdout)
            installed_update_source = json.loads((owner_root / ".vntext-update-source.json").read_text(encoding="utf-8"))
            self.assertEqual("", installed_update_source["github_owner"])
            self.assertEqual("", installed_update_source["github_repository"])
            heartbeat = re.search(r"UI_HEARTBEAT:UI heartbeat: (\d+); max delay: (\d+) ms", exercised.stdout)
            self.assertIsNotNone(heartbeat, exercised.stdout)
            self.assertGreaterEqual(int(heartbeat.group(1)), 2, exercised.stdout)
            self.assertLess(int(heartbeat.group(2)), 5000, exercised.stdout)
            print("UI_HEARTBEAT_EVIDENCE:" + heartbeat.group(0))
            progress = [json.loads(line.removeprefix("PROGRESS:")) for line in exercised.stdout.splitlines() if line.startswith("PROGRESS:")]
            phases = {item["phase"] for item in progress}
            self.assertTrue({"scanning", "checking", "deleting", "handoff"}.issubset(phases), progress)
            scanning = [item for item in progress if item["phase"] == "scanning"]
            self.assertTrue(scanning, progress)
            self.assertEqual(expected_entries + 1, scanning[-1]["done"])
            self.assertLess(len(scanning), expected_entries, "Scan progress was not coalesced.")
            for phase in ("scanning", "checking", "deleting"):
                elapsed = [item["elapsedMilliseconds"] for item in progress if item["phase"] == phase]
                self.assertTrue(elapsed and elapsed == sorted(elapsed), f"Missing or regressing {phase} timing: {progress}")
                print(f"PHASE_TIMING:{phase}:{elapsed[-1]} ms")

            # Explicit Owner-approved test input only; publisher defaults remain unconfigured.
            github_owner = "Calanh24"
            github_repository = "VnText"
            github_config = work / "github-config.json"
            github_config.write_text(json.dumps({"owner": github_owner, "repository": github_repository}), encoding="utf-8")
            configured_setup = work / "Setup-configured.exe"
            configured_resource = f"/resource:{github_config},VNText.Studio.GitHubUpdateSource.json"
            configured_build = subprocess.run(
                [str(csc), "/nologo", "/target:winexe", f"/out:{configured_setup}", f"/resource:{archive},Payload.zip", configured_resource, *references, str(source), str(attributes)],
                capture_output=True,
                text=True,
                timeout=90,
            )
            self.assertEqual(0, configured_build.returncode, configured_build.stdout + configured_build.stderr)
            identity_harness_source = work / "github_identity_harness.cs"
            identity_harness_source.write_text(r"""
using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Web.Script.Serialization;

internal static class GitHubIdentityHarness
{
    private static int Main(string[] args)
    {
        var assembly = Assembly.LoadFrom(args[0]);
        var setup = assembly.GetType("Setup", true);
        setup.GetMethod("WriteUpdateSource", BindingFlags.NonPublic | BindingFlags.Static).Invoke(null, new object[] { args[1] });
        var values = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(File.ReadAllText(Path.Combine(args[1], ".vntext-update-source.json")));
        if (!String.Equals(Convert.ToString(values["github_owner"]), args[2], StringComparison.Ordinal) ||
            !String.Equals(Convert.ToString(values["github_repository"]), args[3], StringComparison.Ordinal)) return 1;
        var updates = Path.GetFullPath(Convert.ToString(values["updates_root"])).TrimEnd(Path.DirectorySeparatorChar);
        var install = Path.GetFullPath(args[1]).TrimEnd(Path.DirectorySeparatorChar);
        if (String.Equals(updates, install, StringComparison.OrdinalIgnoreCase)
            || updates.StartsWith(install + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)
            || install.StartsWith(updates + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)) return 2;
        Console.WriteLine("explicit GitHub identity embedded in Setup and installed source PASS");
        return 0;
    }
}
""", encoding="utf-8")
            identity_harness = work / "github_identity_harness.exe"
            built_identity_harness = subprocess.run(
                [str(csc), "/nologo", "/target:exe", f"/out:{identity_harness}", "/reference:System.Web.Extensions.dll", str(identity_harness_source)],
                capture_output=True,
                text=True,
                timeout=90,
            )
            self.assertEqual(0, built_identity_harness.returncode, built_identity_harness.stdout + built_identity_harness.stderr)
            configured_root = work / "configured-install-root"
            configured_root.mkdir()
            configured_identity = subprocess.run(
                [str(identity_harness), str(configured_setup), str(configured_root), github_owner, github_repository],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(0, configured_identity.returncode, configured_identity.stdout + configured_identity.stderr)
            self.assertIn("explicit GitHub identity embedded in Setup and installed source PASS", configured_identity.stdout)
            import shutil
            nested_root = work / "nested-install-root"
            nested_setup = nested_root / ".update" / "downloads" / "Setup.exe"
            nested_setup.parent.mkdir(parents=True)
            shutil.copyfile(configured_setup, nested_setup)
            canary = nested_root / "data" / "owner.csv"
            canary.parent.mkdir()
            canary.write_bytes(b"key,translation\nk,kept\n")
            nested_identity = subprocess.run(
                [str(identity_harness), str(nested_setup), str(nested_root), github_owner, github_repository],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(0, nested_identity.returncode, nested_identity.stdout + nested_identity.stderr)
            nested_source = json.loads((nested_root / ".vntext-update-source.json").read_text(encoding="utf-8-sig"))
            self.assertEqual(str(nested_root.parent / (nested_root.name + ".updates")), nested_source["updates_root"])
            self.assertEqual(b"key,translation\nk,kept\n", canary.read_bytes())

            for phase in ("checking", "deleting"):
                self.assertEqual(expected_entries, next(item["total"] for item in progress if item["phase"] == phase))
                self.assertLess(sum(1 for item in progress if item["phase"] == phase), expected_entries, f"{phase} progress was not coalesced.")
            self.assertTrue(install_root.is_dir(), "Fixture worker removed the install root before handoff.")
            self.assertEqual([install_root / "Uninstall.exe"], list(install_root.iterdir()), "Fixture worker did not remove all descendants, including data.")
            powershell = Path(os.environ["WINDIR"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
            helper_command = helper_script.read_text(encoding="utf-16")
            encoded_helper = base64.b64encode(helper_command.encode("utf-16le")).decode("ascii")
            finalized = subprocess.run(
                [str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded_helper],
                capture_output=True,
                text=True,
                timeout=20,
            )
            self.assertEqual(0, finalized.returncode, finalized.stdout + finalized.stderr)
            self.assertFalse((install_root / "Uninstall.exe").exists(), "Final helper kept Uninstall.exe.")
            for relative in (
                "VNText Studio.exe",
                "app",
                "app/synthetic",
                "app/subfolder/fixture.txt",
                "data",
                "data/user.txt",
                "unowned-note.txt",
            ):
                self.assertFalse((install_root / relative).exists(), f"Final helper kept install content: {relative}")
            root_stat = install_root.stat(follow_symlinks=False)
            self.assertTrue(stat.S_ISDIR(root_stat.st_mode), "Final helper removed or replaced the install root.")
            self.assertEqual(0, getattr(root_stat, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400), "Install root became a reparse point.")
            self.assertEqual([], list(install_root.iterdir()), "Final helper did not leave an empty install root.")
            update_source = json.loads((owner_root / ".vntext-update-source.json").read_text(encoding="utf-8"))
            updates_root = work / "Updates"
            self.assertEqual(str(updates_root), update_source["updates_root"])
            self.assertEqual([".vntext-update-source.json"], json.loads((owner_root / "data" / "install-manifest.json").read_text(encoding="utf-8")))

            installed_exe = owner_root / "VNText Studio.exe"
            installed_exe.write_bytes(b"installed A")
            version = "1.44.9-dev"
            (owner_root / "app" / "VERSION.txt").write_text(version + "\n", encoding="utf-8")
            (owner_root / "app" / "RELEASE.json").write_text(json.dumps({"version": version, "sha256": hashlib.sha256(installed_exe.read_bytes()).hexdigest()}), encoding="utf-8")
            candidate = work / "wpf-output"
            (candidate / "Assets" / "Fonts").mkdir(parents=True)
            (candidate / "VNText.Studio.App.exe").write_bytes(b"installed B")
            (candidate / "Assets" / "Fonts" / "LICENSE.txt").write_text("same support file", encoding="utf-8")
            source_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
            result = publish_owner_wpf_update.publish(candidate, owner_root, updates_root, "1.44.10-dev", source_sha, notes="WPF internal")
            self.assertEqual(version, result["current_version"])
            self.assertEqual(["app/Assets/Fonts/LICENSE.txt"], [item["path"] for item in result["unchanged_support_files"]])
            package_path = Path(result["package_path"])
            self.assertEqual(result["package_sha256"], hashlib.sha256(package_path.read_bytes()).hexdigest())
            feed_path = updates_root / publish_owner_wpf_update.FEED_NAME
            previous_feed = feed_path.read_bytes()
            published_feed = json.loads(previous_feed)
            self.assertEqual(package_path.name, published_feed["package_file"])
            self.assertEqual(result["package_sha256"], published_feed["package_sha256"])
            with zipfile.ZipFile(package_path) as package:
                self.assertEqual({"wpf-update-manifest.json", *publish_owner_wpf_update.ALLOWLIST}, set(package.namelist()))
                update_manifest = json.loads(package.read("wpf-update-manifest.json"))
                self.assertEqual("1.44.10-dev", update_manifest["version"])
                self.assertEqual(source_sha, update_manifest["source_sha"])
                self.assertEqual(hashlib.sha256(b"installed A").hexdigest(), update_manifest["base_files"]["VNText Studio.exe"]["sha256"])
            previous_package_hash = result["package_sha256"]
            (candidate / "Assets" / "Fonts" / "LICENSE.txt").write_text("changed support file", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "outside the updater allowlist"):
                publish_owner_wpf_update.publish(candidate, owner_root, updates_root, "1.44.11-dev", source_sha)
            self.assertEqual(previous_package_hash, hashlib.sha256(package_path.read_bytes()).hexdigest())
            self.assertEqual(previous_feed, feed_path.read_bytes())
            (candidate / "Assets" / "Fonts" / "LICENSE.txt").write_text("same support file", encoding="utf-8")
            with self.assertRaises(ValueError):
                publish_owner_wpf_update.publish(candidate, owner_root, updates_root, version, source_sha)
            self.assertEqual(previous_package_hash, hashlib.sha256(package_path.read_bytes()).hexdigest())
            self.assertEqual(previous_feed, feed_path.read_bytes())
            (candidate / "Assets" / "Fonts" / "LICENSE.txt").write_text("same support file", encoding="utf-8")
            (candidate / "VNText.Studio.App.exe").write_bytes(b"installed C")
            newer = publish_owner_wpf_update.publish(candidate, owner_root, updates_root, "1.44.11-dev", source_sha)
            self.assertNotEqual(package_path.name, Path(newer["package_path"]).name)
            self.assertTrue(package_path.is_file(), "Superseded WPF package was deleted.")
            self.assertEqual(2, newer["retained_package_count"])
            outcome = "PASS"
        finally:
            report = cleanup_after_test([work], reason="test_setup_package.py", outcome=outcome, scope_id=scope, run_id=run_id)
        if outcome == "PASS":
            self.assertTrue(report.get("ok"), report)

    def test_setup_wizard_validation_shortcuts_pages_and_progress(self):
        work = WORK_ROOT / f"setup-wizard-{uuid4().hex}"
        scope = os.environ.get("VNTEXT_ARTIFACT_SCOPE_ID") or new_scope_id("setup-wizard")
        run_id = os.environ.get("VNTEXT_ARTIFACT_RUN_ID") or scope
        register_artifact(artifact_id=f"setup-wizard:{work.name}", path=work, kind="test_workspace", created_by="test_setup_package.py", owner="test_setup_package.py", purpose="Setup wizard validation, shortcut and progress fixture", lifecycle="DISPOSABLE", scope_id=scope, run_id=run_id)
        outcome = "FAIL"
        try:
            payload = work / "payload"
            (payload / "app").mkdir(parents=True)
            (payload / "app" / "readme.txt").write_text("payload", encoding="utf-8")
            (payload / "VNText Studio.exe").write_bytes(b"main app")
            (payload / "Uninstall.exe").write_bytes(b"uninstaller")
            archive = work / "payload.zip"
            package_installer.build(payload, archive)
            csc = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
            references = [f"/reference:{name}.dll" for name in ("System.Windows.Forms", "System.Web.Extensions", "System.IO.Compression", "System.IO.Compression.FileSystem")]
            setup_exe = work / "Setup.exe"
            built = subprocess.run([str(csc), "/nologo", "/target:winexe", f"/out:{setup_exe}", f"/resource:{archive},Payload.zip", *references, str(ROOT / "release" / "Setup.cs")], capture_output=True, text=True, timeout=90)
            self.assertEqual(0, built.returncode, built.stdout + built.stderr)
            harness_source = work / "wizard_harness.cs"
            harness_source.write_text(r"""
using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

internal static class WizardHarness
{
    static void Require(bool ok, string message)
    {
        if (!ok) { Console.WriteLine("FAIL: " + message); Environment.Exit(1); }
    }

    static int Main(string[] args)
    {
        var assembly = Assembly.LoadFrom(args[0]);
        var work = Path.GetFullPath(args[1]);
        var setup = assembly.GetType("Setup", true);
        var statics = BindingFlags.NonPublic | BindingFlags.Static;
        var instance = BindingFlags.NonPublic | BindingFlags.Instance;
        var programs = Path.Combine(work, "Programs");
        var desktop = Path.Combine(work, "Desktop");
        Directory.CreateDirectory(programs);
        Directory.CreateDirectory(desktop);

        var validateMenu = setup.GetMethod("ValidateMenuFolder", statics);
        foreach (var bad in new[] { "", "..\\evil", "a\\..\\..\\b", "C:\\x", "\\\\server\\share", "a|b", ".", "name.", "x:y" })
        {
            var call = new object[] { bad, false, programs, null };
            Require((string)validateMenu.Invoke(null, call) != null, "accepted menu folder: " + bad);
        }
        foreach (var good in new[] { "VNText Studio", "Games\\VNText Studio" })
        {
            var call = new object[] { good, false, programs, null };
            Require(validateMenu.Invoke(null, call) == null && ((string)call[3]).Length > 0, "rejected menu folder: " + good);
        }

        var validateDestination = setup.GetMethod("ValidateDestination", statics);
        var driveRoot = new object[] { Path.GetPathRoot(work), false, null, false };
        Require((string)validateDestination.Invoke(null, driveRoot) != null, "accepted a drive root");
        Require((string)validateDestination.Invoke(null, new object[] { "  ", false, null, false }) != null, "accepted an empty destination");
        var occupied = Path.Combine(work, "occupied");
        Directory.CreateDirectory(occupied);
        File.WriteAllText(Path.Combine(occupied, "other.txt"), "not ours");
        Require((string)validateDestination.Invoke(null, new object[] { occupied, false, null, false }) != null, "accepted a foreign non-empty folder");
        var fresh = new object[] { Path.Combine(work, "fresh", "child"), false, null, false };
        Require(validateDestination.Invoke(null, fresh) == null && !Directory.Exists(Path.Combine(work, "fresh")), "validation must accept a new path without creating it");
        var existing = Path.Combine(work, "existing");
        Directory.CreateDirectory(Path.Combine(existing, "data"));
        File.WriteAllText(Path.Combine(existing, "data", "install-manifest.json"), "[]");
        var existingCall = new object[] { existing, false, null, false };
        Require(validateDestination.Invoke(null, existingCall) == null && (bool)existingCall[3], "existing install not recognised");

        var installRoot = Path.Combine(work, "install");
        var progress = new List<int>();
        var install = setup.GetMethod("InstallPayload", statics);
        install.Invoke(null, new object[] { installRoot, new Action<int, string>(delegate(int percent, string name) { progress.Add(percent); }) });
        Require(File.Exists(Path.Combine(installRoot, "VNText Studio.exe")) && File.Exists(Path.Combine(installRoot, "data", "install-manifest.json")), "payload not installed");
        Require(progress.Count > 0 && progress[progress.Count - 1] == 100, "progress did not finish at 100");
        for (var i = 1; i < progress.Count; i++) Require(progress[i] >= progress[i - 1], "progress went backwards");

        var create = setup.GetMethod("CreateShortcuts", statics);
        var remove = setup.GetMethod("RemoveRecordedShortcuts", statics);
        var save = setup.GetMethod("SaveShortcut", statics);
        var target = setup.GetMethod("ShortcutTarget", statics);
        var exe = Path.Combine(installRoot, "VNText Studio.exe");
        var foreignExe = Path.Combine(work, "other.exe");
        File.WriteAllBytes(foreignExe, new byte[] { 1 });
        var foreignLink = Path.Combine(desktop, "VNText Studio.lnk");
        save.Invoke(null, new object[] { foreignLink, foreignExe, work, "someone else" });
        var skipped = (List<string>)create.Invoke(null, new object[] { installRoot, desktop, programs, "VNText Studio", false });
        Require(skipped.Count == 1 && skipped[0].Contains("Skipped"), "foreign desktop shortcut was not skipped");
        Require(String.Equals((string)target.Invoke(null, new object[] { foreignLink }), foreignExe, StringComparison.OrdinalIgnoreCase), "foreign desktop shortcut was overwritten");
        var menuLink = Path.Combine(programs, "VNText Studio", "VNText Studio.lnk");
        Require(File.Exists(menuLink) && String.Equals((string)target.Invoke(null, new object[] { menuLink }), exe, StringComparison.OrdinalIgnoreCase), "Start Menu shortcut missing or wrong target");
        File.Delete(foreignLink);
        var created = (List<string>)create.Invoke(null, new object[] { installRoot, desktop, programs, "VNText Studio", true });
        Require(created.Count == 0 && File.Exists(foreignLink), "desktop shortcut not created");
        Require(File.ReadAllText(Path.Combine(installRoot, "data", "shortcuts.json")).Contains("VNText Studio.lnk"), "shortcut record missing");

        var bystander = Path.Combine(programs, "Other Product");
        Directory.CreateDirectory(bystander);
        save.Invoke(null, new object[] { Path.Combine(bystander, "VNText Studio.lnk"), foreignExe, work, "other" });
        remove.Invoke(null, new object[] { installRoot, programs });
        Require(!File.Exists(foreignLink) && !File.Exists(menuLink), "recorded shortcuts were not removed");
        Require(!Directory.Exists(Path.Combine(programs, "VNText Studio")), "empty Start Menu folder was not removed");
        Require(File.Exists(Path.Combine(bystander, "VNText Studio.lnk")), "uninstall touched an unrecorded shortcut");

        var wizardType = assembly.GetType("Setup+SetupWizard", true);
        foreach (var vietnamese in new[] { true, false })
        {
            var wizard = (Form)Activator.CreateInstance(wizardType, instance, null, new object[] { vietnamese }, null);
            var destination = (TextBox)wizardType.GetField("destination", instance).GetValue(wizard);
            var menu = (TextBox)wizardType.GetField("menuFolder", instance).GetValue(wizard);
            var title = (Label)wizardType.GetField("title", instance).GetValue(wizard);
            var next = (Button)wizardType.GetField("next", instance).GetValue(wizard);
            var summary = (TextBox)wizardType.GetField("summary", instance).GetValue(wizard);
            var diskNote = (Label)wizardType.GetField("diskNote", instance).GetValue(wizard);
            var body = (Panel)wizardType.GetField("body", instance).GetValue(wizard);
            wizard.Show();
            Application.DoEvents();
            Require(diskNote.Top >= 0 && diskNote.Bottom <= body.ClientSize.Height, "disk-space note is clipped below the wizard body");
            Require(summary.Top >= 0 && summary.Bottom <= body.ClientSize.Height, "ready summary overlaps footer");
            var desktopBox = (CheckBox)wizardType.GetField("desktopShortcut", instance).GetValue(wizard);
            var pageField = wizardType.GetField("page", instance);
            var advance = wizardType.GetMethod("Advance", instance);
            var go = wizardType.GetMethod("Go", instance);
            var chosen = Path.Combine(work, "wizard-" + vietnamese);
            destination.Text = chosen;
            menu.Text = "Wizard Menu";
            Require((int)pageField.GetValue(wizard) == 0, "wizard did not start at destination");
            Require(title.Text.Contains(vietnamese ? "Chọn thư mục cài đặt" : "Select Destination"), "destination title language");
            advance.Invoke(wizard, null);
            Require((int)pageField.GetValue(wizard) == 1 && title.Text.Contains(vietnamese ? "Start Menu" : "Start Menu"), "to Start Menu page");
            advance.Invoke(wizard, null);
            Require((int)pageField.GetValue(wizard) == 2 && desktopBox.Checked, "to additional tasks with the desktop shortcut on");
            advance.Invoke(wizard, null);
            Require((int)pageField.GetValue(wizard) == 3, "to Ready page");
            Require(summary.Text.Contains(chosen) && summary.Text.Contains("Wizard Menu"), "ready summary lacks the choices");
            Require(next.Text == (vietnamese ? "Cài đặt" : "Install"), "ready page action label");
            go.Invoke(wizard, new object[] { 2 });
            Require((int)pageField.GetValue(wizard) == 2, "Back did not return to the tasks page");
            Require(!Directory.Exists(chosen), "the wizard created the destination before Install");
            wizard.Dispose();
        }
        Console.WriteLine("setup wizard validation, shortcuts, pages and progress PASS");
        return 0;
    }
}
""", encoding="utf-8")
            harness = work / "wizard_harness.exe"
            built_harness = subprocess.run([str(csc), "/nologo", "/target:exe", f"/out:{harness}", "/reference:System.Windows.Forms.dll", "/reference:System.Web.Extensions.dll", "/reference:System.IO.Compression.dll", str(harness_source)], capture_output=True, text=True, timeout=90)
            self.assertEqual(0, built_harness.returncode, built_harness.stdout + built_harness.stderr)
            run = subprocess.run([str(harness), str(setup_exe), str(work)], capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
            self.assertEqual(0, run.returncode, run.stdout + run.stderr)
            self.assertIn("setup wizard validation, shortcuts, pages and progress PASS", run.stdout)
            outcome = "PASS"
        finally:
            report = cleanup_after_test([work], reason="test_setup_package.py wizard", outcome=outcome, scope_id=scope, run_id=run_id)
        if outcome == "PASS":
            self.assertTrue(report.get("ok"), report)


    def test_setup_resource_step_hands_off_to_the_worker_and_uninstall_uses_the_installer_frame(self):
        """Actual invocation of the Setup resource step (success, failure, cancel, stubborn worker, crash, silent worker, foreign task id, local validated
        cache, offline) through the worker's real JSON-line protocol, the wizard's honest outcome pages, and every uninstall state in the installer frame."""
        work = WORK_ROOT / f"setup-resources-{uuid4().hex}"
        scope = os.environ.get("VNTEXT_ARTIFACT_SCOPE_ID") or new_scope_id("setup-resources")
        run_id = os.environ.get("VNTEXT_ARTIFACT_RUN_ID") or scope
        register_artifact(artifact_id=f"setup-resources:{work.name}", path=work, kind="test_workspace", created_by="test_setup_package.py", owner="test_setup_package.py", purpose="Setup resource step and uninstall chrome fixture", lifecycle="DISPOSABLE", scope_id=scope, run_id=run_id)
        outcome = "FAIL"
        try:
            payload = work / "payload"
            (payload / "app").mkdir(parents=True)
            (payload / "app" / "readme.txt").write_text("payload", encoding="utf-8")
            (payload / "VNText Studio.exe").write_bytes(b"main app")
            (payload / "Uninstall.exe").write_bytes(b"uninstaller")
            archive = work / "payload.zip"
            package_installer.build(payload, archive)
            csc = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
            references = [f"/reference:{name}.dll" for name in ("System.Windows.Forms", "System.Web.Extensions", "System.IO.Compression", "System.IO.Compression.FileSystem")]
            setup_exe = work / "Setup.exe"
            built = subprocess.run([str(csc), "/nologo", "/target:winexe", f"/out:{setup_exe}", f"/resource:{archive},Payload.zip", *references, str(ROOT / "release" / "Setup.cs")], capture_output=True, text=True, timeout=90)
            self.assertEqual(0, built.returncode, built.stdout + built.stderr)
            setup_source = (ROOT / "release" / "Setup.cs").read_text(encoding="utf-8")
            # one worker handoff, no second downloader inside Setup
            self.assertIn('{ "task", "resources" }', setup_source)
            self.assertIn('{ "download", true }', setup_source)
            for forbidden in ("WebClient", "HttpClient", "HttpWebRequest", "DownloadFile", "SDK_URL"):
                self.assertNotIn(forbidden, setup_source, "Setup must not carry its own downloader")
            self.assertIn("Resources already in the installation are skipped", setup_source)
            fake = work / "fake_worker.py"
            fake.write_text(r'''
import json, os, sys, time
mode = os.environ["FAKE_MODE"]
pid_file = os.environ.get("FAKE_PID")
if pid_file:
    open(pid_file, "w").write(str(os.getpid()))
def emit(**message):
    sys.stdout.write(json.dumps({"v": 1, **message}, ensure_ascii=False) + "\n"); sys.stdout.flush()
if mode == "silent":
    time.sleep(60)
print("a library banner that is not protocol output"); sys.stdout.flush()
emit(type="ready")
for line in sys.stdin:
    command = json.loads(line)
    if command["type"] == "run":
        assert command["task"] == "resources" and command["params"] == {"download": True}, command
        task = command["id"]
        if mode == "success":
            emit(type="progress", id=task, done=0, total=0, step="Kiểm tra tài nguyên", item="model")
            emit(type="progress", id=task, done=5 * 1048576, total=10 * 1048576, step="Tải công cụ Ren’Py 8.5.3")
            emit(type="complete", id=task, ok=True, summary="Tài nguyên đã sẵn sàng.", error="")
            break
        if mode == "failure":
            emit(type="progress", id=task, done=0, total=0, step="Kiểm tra tài nguyên", item="renpy")
            emit(type="complete", id=task, ok=False, summary="Tài nguyên chưa đầy đủ.", error="renpy: Không tải được công cụ Ren’Py 8.5.3: offline")
            break
        if mode == "crash":
            sys.stderr.write("worker exploded"); sys.stderr.flush(); sys.exit(3)
        if mode == "foreign":
            emit(type="complete", id="some-other-task", ok=True, summary="not ours", error="")
        emit(type="progress", id=task, done=1, total=0, step="Kiểm tra tài nguyên", item="model")
        if mode == "stubborn":
            time.sleep(60)
    elif command["type"] == "cancel" and mode in ("cancel", "foreign"):
        emit(type="complete", id=command["id"], ok=False, summary="", error="cancelled")
        break
''', encoding="utf-8")
            harness_source = work / "resource_harness.cs"
            harness_source.write_text(r"""
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

internal static class ResourceHarness
{
    static MethodInfo run;
    static void Require(bool ok, string message) { if (!ok) { Console.WriteLine("FAIL: " + message); Environment.Exit(1); } }
    static T Field<T>(object target, string name) { return (T)target.GetType().GetField(name).GetValue(target); }

    static object Run(string python, string arguments, string cwd, Dictionary<string, string> environment, List<string> progress, Func<bool> cancelled, int readySeconds, int graceSeconds)
    {
        Action<long, long, string, string> report = delegate(long done, long total, string step, string item) { progress.Add(done + "/" + total + "/" + step + "/" + item); };
        return run.Invoke(null, new object[] { python, arguments, cwd, environment, report, cancelled, readySeconds, graceSeconds });
    }

    static Dictionary<string, string> Fake(string mode, string pidFile)
    {
        var environment = new Dictionary<string, string>();
        environment["FAKE_MODE"] = mode;
        environment["PYTHONUTF8"] = "1";
        if (pidFile != null) environment["FAKE_PID"] = pidFile;
        return environment;
    }

    static int Main(string[] args)
    {
        Console.SetOut(new StreamWriter(Console.OpenStandardOutput(), new System.Text.UTF8Encoding(false)) { AutoFlush = true });
        var setup = Assembly.LoadFrom(args[0]).GetType("Setup", true);
        var statics = BindingFlags.NonPublic | BindingFlags.Static;
        run = setup.GetMethod("RunResourceWorker", statics);
        var python = args[1]; var fake = "-u \"" + args[2] + "\""; var repo = args[3]; var work = args[4]; var tools = args[5];
        var neverCancel = new Func<bool>(delegate { return false; });

        var progress = new List<string>();
        var r = Run(python, fake, work, Fake("success", null), progress, neverCancel, 30, 5);
        Require(Field<bool>(r, "Ok") && !Field<bool>(r, "Cancelled"), "success was not reported: " + Field<string>(r, "Error"));
        Require(progress.Count == 2 && progress[1].StartsWith("5242880/10485760/Tải công cụ Ren’Py"), "SDK download progress did not reach Setup: " + String.Join("|", progress.ToArray()));
        Console.WriteLine("RES success PASS");

        r = Run(python, fake, work, Fake("failure", null), new List<string>(), neverCancel, 30, 5);
        Require(!Field<bool>(r, "Ok") && !Field<bool>(r, "Cancelled") && Field<string>(r, "Error").Contains("renpy:") && Field<string>(r, "Error").Contains("offline"), "failure was reported as success or lost its reason: " + Field<string>(r, "Error"));
        Console.WriteLine("RES failure keeps the readable reason PASS");

        var polled = new List<string>();
        var cancelAfterProgress = new Func<bool>(delegate { return polled.Count > 0; });
        r = Run(python, fake, work, Fake("cancel", null), polled, cancelAfterProgress, 30, 10);
        Require(!Field<bool>(r, "Ok") && Field<bool>(r, "Cancelled"), "cancel was not reported as cancelled (Ok=" + Field<bool>(r, "Ok") + ")");
        Console.WriteLine("RES graceful cancel PASS");

        var pidFile = Path.Combine(work, "stubborn.pid");
        polled = new List<string>();
        var clock = Stopwatch.StartNew();
        r = Run(python, fake, work, Fake("stubborn", pidFile), polled, cancelAfterProgress, 30, 2);
        Require(!Field<bool>(r, "Ok") && Field<bool>(r, "Cancelled"), "a worker that ignores cancel was not reported as cancelled");
        Require(clock.Elapsed.TotalSeconds < 20, "stubborn worker was waited for too long");
        var pid = int.Parse(File.ReadAllText(pidFile));
        var alive = true;
        try { using (var gone = Process.GetProcessById(pid)) { gone.WaitForExit(5000); alive = !gone.HasExited; } } catch (ArgumentException) { alive = false; }
        Require(!alive, "the stubborn worker process was left running");
        Console.WriteLine("RES stubborn worker is killed and reported cancelled PASS");

        r = Run(python, fake, work, Fake("crash", null), new List<string>(), neverCancel, 30, 5);
        Require(!Field<bool>(r, "Ok") && Field<string>(r, "Error").Contains("exit code 3") && Field<string>(r, "Error").Contains("worker exploded"), "crash not reported with its reason: " + Field<string>(r, "Error"));
        Console.WriteLine("RES worker crash PASS");

        r = Run(python, fake, work, Fake("silent", null), new List<string>(), neverCancel, 2, 2);
        Require(!Field<bool>(r, "Ok") && Field<string>(r, "Error").Contains("did not become ready"), "a silent worker was not reported: " + Field<string>(r, "Error"));
        Console.WriteLine("RES silent worker PASS");

        polled = new List<string>();
        var cancelSoon = new Func<bool>(delegate { return polled.Count > 0; });
        r = Run(python, fake, work, Fake("foreign", null), polled, cancelSoon, 30, 5);
        Require(!Field<bool>(r, "Ok"), "a completion for ANOTHER task id was accepted as ours");
        Console.WriteLine("RES foreign task id is ignored PASS");

        // The worker start: bundled layout and the environment the app gives its worker; an incomplete install is an error, never a silent success.
        var installRoot = Path.Combine(work, "install-layout");
        var env = new Dictionary<string, string>();
        var startArgs = new object[] { installRoot, null, null, null, env };
        var startMethod = setup.GetMethod("BuildResourceWorkerStart", statics);
        Require(startMethod.Invoke(null, startArgs) != null, "an install without app/worker produced a worker command");
        Directory.CreateDirectory(Path.Combine(installRoot, "app", "worker", "vntext_worker"));
        Directory.CreateDirectory(Path.Combine(installRoot, "app", "worker", "python"));
        Directory.CreateDirectory(Path.Combine(installRoot, "app", "worker", ".venv", "Scripts"));
        File.WriteAllText(Path.Combine(installRoot, "app", "worker", "python", "python.exe"), "x");
        File.WriteAllText(Path.Combine(installRoot, "app", "worker", ".venv", "Scripts", "python.exe"), "x");
        startArgs = new object[] { installRoot, null, null, null, env };
        Require(startMethod.Invoke(null, startArgs) == null, "a complete worker layout was rejected");
        Require((string)startArgs[3] == Path.Combine(installRoot, "app", "worker") && ((string)startArgs[2]).Contains("vntext_worker.worker_main"), "worker command is wrong");
        Require(env["VNTEXT_DATA_ROOT"] == Path.Combine(installRoot, "data") && env["PYTHONHOME"] == Path.Combine(installRoot, "app", "worker", "python")
            && env["VNTEXT_RENPY_TOOL_ROOT"] == Path.Combine(installRoot, "data", "tools") && env["PYTHONNOUSERSITE"] == "1", "worker environment differs from the app's");
        Console.WriteLine("RES worker layout and environment PASS");

        // The REAL worker with the REAL resources task against local validated caches (bundled-style model + an installed SDK): nothing is downloaded.
        if (tools.Length > 0)
        {
            var local = Path.Combine(work, "real-local");
            Directory.CreateDirectory(local);
            var real = new Dictionary<string, string>();
            real["LOCALAPPDATA"] = local; real["VNTEXT_DATA_ROOT"] = ""; real["VNTEXT_RENPY_TOOL_ROOT"] = tools; real["PYTHONDONTWRITEBYTECODE"] = "1"; real["PYTHONUTF8"] = "1";
            real["HTTPS_PROXY"] = "http://127.0.0.1:9"; real["https_proxy"] = "http://127.0.0.1:9";       // a download attempt would fail loudly: cached resources must not need it
            var realProgress = new List<string>();
            r = Run(python, "-m vntext_worker.worker_main", repo, real, realProgress, neverCancel, 120, 15);
            var error = Field<string>(r, "Error");
            Console.WriteLine("REAL_CACHE ok=" + Field<bool>(r, "Ok") + " error=" + error.Replace("\r", " ").Replace("\n", " | "));
            Require(Field<bool>(r, "Ok") || (error.StartsWith("ocr:") && !error.Contains("renpy") && !error.Contains("model")), "cached model/SDK were not accepted as ready: " + error);
            Require(!realProgress.Exists(delegate(string line) { return line.Contains("Tải công cụ Ren’Py"); }), "a valid cached SDK was downloaded again");
            Console.WriteLine("RES real worker with local validated cache PASS");

            // Offline with no cached SDK: the real worker fails with a readable reason, and Setup does not call that ready.
            var emptyTools = Path.Combine(work, "empty-tools");
            Directory.CreateDirectory(emptyTools);
            real["VNTEXT_RENPY_TOOL_ROOT"] = emptyTools;
            r = Run(python, "-m vntext_worker.worker_main", repo, real, new List<string>(), neverCancel, 120, 15);
            error = Field<string>(r, "Error");
            Console.WriteLine("REAL_OFFLINE ok=" + Field<bool>(r, "Ok") + " error=" + error.Replace("\r", " ").Replace("\n", " | "));
            Require(!Field<bool>(r, "Ok") && error.Contains("renpy:"), "an offline run without a cached SDK was reported ready: " + error);
            Console.WriteLine("RES real worker offline PASS");
        }

        // Native finding: the terms footer cut "Accept and continue" / "View original Intel agreement".  Every footer button now measures its own caption
        // (Vietnamese and English), so nothing is clipped at any DPI scale.
        var footerMethod = setup.GetMethod("InstallerFooter", statics);
        foreach (var caption in new[] { "Chấp nhận và tiếp tục", "Xem thỏa thuận Intel gốc", "Từ chối", "Accept and continue", "View original Intel agreement", "Decline" })
        {
            var probe = new Button { Text = caption };
            footerMethod.Invoke(null, new object[] { new Button[] { probe } });
            using (var measure = new System.Drawing.Font("Segoe UI", 9F))
                Require(probe.Width >= TextRenderer.MeasureText(caption, measure).Width + 24 && probe.Width >= 96, "footer button is narrower than its caption: " + caption + " " + probe.Width);
        }
        Console.WriteLine("RES terms footer captions fit PASS");

        // The wizard's outcome pages never claim readiness that did not happen.
        var instance = BindingFlags.NonPublic | BindingFlags.Instance;
        var wizardType = Assembly.LoadFrom(args[0]).GetType("Setup+SetupWizard", true);
        foreach (var vietnamese in new[] { true, false })
        {
            var wizard = (Form)Activator.CreateInstance(wizardType, instance, null, new object[] { vietnamese }, null);
            wizard.Opacity = 0; wizard.ShowInTaskbar = false; wizard.Show(); Application.DoEvents();
            wizardType.GetField("root", instance).SetValue(wizard, Path.Combine(work, "wizard-no-worker-" + vietnamese));
            var page = wizardType.GetField("page", instance);
            var next = (Button)wizardType.GetField("next", instance).GetValue(wizard);
            var cancel = (Button)wizardType.GetField("cancel", instance).GetValue(wizard);
            var status = (Label)wizardType.GetField("resStatus", instance).GetValue(wizard);
            var detail = (Label)wizardType.GetField("resDetail", instance).GetValue(wizard);
            var doneNotes = (Label)wizardType.GetField("doneNotes", instance).GetValue(wizard);
            wizardType.GetField("preparing", instance).SetValue(wizard, false);
            wizardType.GetMethod("StartResources", instance).Invoke(wizard, null);        // no app/worker in this root: a failed run
            Application.DoEvents();
            Require((int)page.GetValue(wizard) == 5, "a failed resource run left the resource page");
            Require(next.Enabled && next.Text == (vietnamese ? "Thử lại" : "Retry"), "no Retry after a failed run");
            Require(cancel.Enabled && cancel.Text == (vietnamese ? "Bỏ qua" : "Skip"), "no Skip after a failed run");
            Require(status.Text == (vietnamese ? "Tài nguyên chưa sẵn sàng" : "Resources are not ready") && detail.Text.Contains("app\\worker"), "the failure reason is not readable: " + detail.Text);
            Require(!(bool)wizardType.GetField("resourcesReady", instance).GetValue(wizard), "resources were marked ready after a failure");
            cancel.PerformClick();                                                       // Skip
            Application.DoEvents();
            Require((int)page.GetValue(wizard) == 6, "Skip did not reach the final page");
            // 0.1.47 wording: the page says the install is LIMITED, lists what is missing and where to prepare it again.
            Require(!doneNotes.Text.Contains(vietnamese ? "đã sẵn sàng." : "are ready.") && doneNotes.Text.Contains(vietnamese ? "GIỚI HẠN, còn thiếu:" : "LIMITED features; still missing:")
                && doneNotes.Text.Contains("→") && doneNotes.Text.Contains(vietnamese ? "Cài đặt › Dữ liệu" : "Settings › Data"), "the final page claims ready resources after a failure: " + doneNotes.Text);
            wizardType.GetField("resourcesReady", instance).SetValue(wizard, true);
            wizardType.GetMethod("ShowDone", instance).Invoke(wizard, null);
            Require(doneNotes.Text.Contains(vietnamese ? "đã sẵn sàng." : "are ready."), "the final page does not report ready resources after success");
            wizard.Dispose();
        }
        Console.WriteLine("RES wizard outcome pages PASS");

        // Every uninstall state in the installer frame: running copy is owned and localized, the heartbeat is hidden, failures list their reason.
        var progressFactory = setup.GetMethod("CreateUninstallProgressForm", statics);
        var languageField = setup.GetField("uninstallVietnamese", statics);
        foreach (var vietnamese in new[] { true, false })
        {
            languageField.SetValue(null, vietnamese);
            foreach (var state in new[] { "success", "blocked", "failed" })
            {
                var root = Path.Combine(work, "uninstall-" + state + "-" + vietnamese);
                Directory.CreateDirectory(Path.Combine(root, "data"));
                File.WriteAllText(Path.Combine(root, "data", "user.txt"), "user");
                var self = Path.Combine(root, "Uninstall.exe");
                File.WriteAllText(self, "x");
                FileStream locked = null;
                if (state == "blocked") { File.WriteAllText(Path.Combine(root, "in-use.dll"), "x"); locked = new FileStream(Path.Combine(root, "in-use.dll"), FileMode.Open, FileAccess.Read, FileShare.None); }
                if (state == "failed")
                {
                    var target = Path.Combine(work, "junction-target-" + vietnamese);
                    Directory.CreateDirectory(target);
                    var mk = Process.Start(new ProcessStartInfo("cmd.exe", "/c mklink /J \"" + Path.Combine(root, "link") + "\" \"" + target + "\"") { UseShellExecute = false, CreateNoWindow = true });
                    mk.WaitForExit();
                    Require(mk.ExitCode == 0, "could not create the reparse-point fixture");
                }
                var form = (Form)progressFactory.Invoke(null, new object[] { root, self, 2147483647, false, null });
                form.Opacity = 0; form.ShowInTaskbar = false;
                var watchdog = new System.Threading.Timer(delegate { Console.WriteLine("WATCHDOG uninstall " + state); Console.Out.Flush(); Environment.Exit(124); }, null, 20000, System.Threading.Timeout.Infinite);
                var visibleText = new List<string>();
                var headerText = "";
                var statusText = ""; var detailText = ""; var detailsVisible = false; var heartbeatVisible = true; var closeText = "";
                form.FormClosing += delegate
                {
                    foreach (Control c in form.Controls.Find("uninstallHeartbeat", true)) heartbeatVisible = c.Visible;
                    foreach (Control c in form.Controls.Find("uninstallDetails", true)) { detailsVisible = c.Visible; detailText = c.Text; }
                    statusText = form.Controls.Find("progressStatus", true)[0].Text;
                    closeText = form.Controls.Find("closeUninstall", true)[0].Text;
                    foreach (Control c in form.Controls.Find("uninstallMessage", true)) visibleText.Add(c.Text);
                    foreach (Control c in form.Controls) if (c is Panel && c.Controls.Count == 3) headerText = c.Controls[0].Text + " / " + c.Controls[1].Text;
                    visibleText.Add(statusText);
                };
                Application.Run(form);
                watchdog.Dispose();
                if (locked != null) locked.Dispose();
                if (state == "failed") Directory.Delete(Path.Combine(root, "link"), false);      // removes the junction only, so cleanup never meets a link
                var all = String.Join(" || ", visibleText.ToArray()) + " || " + headerText;
                Console.WriteLine("UNINSTALL " + state + "/" + (vietnamese ? "vi" : "en") + " tag=" + form.Tag + " header=" + headerText + " status=" + statusText);
                Require(!heartbeatVisible, "the engineering heartbeat is visible in the product UI");
                Require(!all.Contains("heartbeat") && !all.Contains("Checking files") && !all.Contains("active locks") && !all.Contains("Scanning the install folder."), "engineering text is in the product UI: " + all);
                Require(closeText == (vietnamese ? "Đóng" : "Close"), "close button language/text: " + closeText);
                if (state == "success")
                {
                    Require(Convert.ToInt32(form.Tag) == 0 && !detailsVisible, "success state is wrong");
                    Require(statusText == (vietnamese ? "Đã gỡ cài đặt VNText Studio" : "VNText Studio was uninstalled"), "success headline: " + statusText);
                    Require(!File.Exists(Path.Combine(root, "data", "user.txt")) && File.Exists(self), "uninstall ownership changed (data removed, own exe kept for the helper)");
                }
                else if (state == "blocked")
                {
                    Require(Convert.ToInt32(form.Tag) == 2 && detailsVisible && detailText.Contains("in-use.dll"), "blocked state does not list the file in use: " + detailText);
                    Require(File.Exists(Path.Combine(root, "data", "user.txt")), "a blocked uninstall removed data");
                    Require(statusText == (vietnamese ? "Chưa thể gỡ cài đặt" : "Uninstall cannot continue yet"), "blocked headline: " + statusText);
                }
                else
                {
                    Require(Convert.ToInt32(form.Tag) == 2 && detailsVisible && detailText.Length > 0, "failed state has no readable reason");
                    Require(File.Exists(Path.Combine(root, "data", "user.txt")), "a failed pre-delete scan removed data");
                    Require(statusText == (vietnamese ? "Gỡ cài đặt dừng giữa chừng" : "Uninstall stopped part-way"), "failed headline: " + statusText);
                }
            }
        }
        Console.WriteLine("RES uninstall states PASS");
        return 0;
    }
}
""", encoding="utf-8")
            harness = work / "resource_harness.exe"
            # winexe like the real Setup: .NET Framework takes the worker's stdin encoding from the parent's console, and a console harness run from a
            # UTF-8 console (code page 65001) would send a byte-order mark that the console-less Setup never sends.
            built_harness = subprocess.run([str(csc), "/nologo", "/target:winexe", f"/out:{harness}", "/reference:System.Windows.Forms.dll", "/reference:System.Drawing.dll", "/reference:System.Web.Extensions.dll", "/reference:System.IO.Compression.dll", str(harness_source)], capture_output=True, text=True, timeout=90)
            self.assertEqual(0, built_harness.returncode, built_harness.stdout + built_harness.stderr)
            tools = ROOT / ".dev-env" / "tools"
            have_cache = (tools / "renpy-8.5.3" / "renpy.py").is_file() and (ROOT / ".dev-env" / "cache" / "models" / "opus-mt-en-vi-int8" / "model.bin").is_file()
            from tests.lib.dev_environment import worker_python as configured_worker_python
            venv_python = configured_worker_python()
            worker_python = str(venv_python) if venv_python.is_file() else sys.executable
            run = subprocess.run([str(harness), str(setup_exe), worker_python, str(fake), str(ROOT), str(work), str(tools) if have_cache else ""], capture_output=True, encoding="utf-8", errors="replace", timeout=420, stdin=subprocess.DEVNULL, cwd=str(work))
            self.assertEqual(0, run.returncode, run.stdout + run.stderr)
            for marker in ("RES success PASS", "RES failure keeps the readable reason PASS", "RES graceful cancel PASS", "RES stubborn worker is killed and reported cancelled PASS",
                           "RES worker crash PASS", "RES silent worker PASS", "RES foreign task id is ignored PASS", "RES worker layout and environment PASS",
                           "RES wizard outcome pages PASS", "RES uninstall states PASS", "RES terms footer captions fit PASS"):
                self.assertIn(marker, run.stdout)
            if have_cache:
                self.assertIn("RES real worker with local validated cache PASS", run.stdout)
                self.assertIn("RES real worker offline PASS", run.stdout)
            print(run.stdout)
            outcome = "PASS"
        finally:
            report = cleanup_after_test([work], reason="test_setup_package.py resource step", outcome=outcome, scope_id=scope, run_id=run_id)
        if outcome == "PASS":
            self.assertTrue(report.get("ok"), report)


if __name__ == "__main__":
    unittest.main()
