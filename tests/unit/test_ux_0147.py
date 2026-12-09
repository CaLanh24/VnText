"""0.1.47: outside UX review of 0.1.46 — structural pins; the visible behaviour is checked on the packaged app (see docs/RELEASE_0.1.47.md)."""
import json
import re
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "wpf_app" / "VNText.Studio.App"


def read(path):
    return path.read_text(encoding="utf-8-sig")


class Ux0147(unittest.TestCase):
    def test_renpy_tool_state_is_asked_at_startup_and_when_a_renpy_game_is_chosen(self):
        vm = read(APP / "ViewModels/MainViewModel.cs")
        self.assertIn("_ = ProbeRenpyToolAsync();       // 0.1.47", vm)
        self.assertIn("if (detected) _ = ProbeRenpyToolAsync();", vm)
        first = read(APP / "ViewModels/MainViewModel.FirstUse.cs")
        self.assertIn('"vntext.renpy_status_cli"', first)

    def test_status_cli_says_ready_only_when_the_tool_validates(self):
        from vntext import renpy_status_cli
        with mock.patch("vntext.renpy_toolchain.managed_sdk", return_value=None):
            self.assertFalse(renpy_status_cli.run()["ready"])
        with mock.patch("vntext.renpy_toolchain.managed_sdk", side_effect=RuntimeError("broken")):
            result = renpy_status_cli.run()
            self.assertTrue(result["ok"])
            self.assertFalse(result["ready"])
        sdk = mock.Mock(root=Path("tools") / "renpy")
        with mock.patch("vntext.renpy_toolchain.managed_sdk", return_value=sdk):
            self.assertTrue(renpy_status_cli.run()["ready"])

    def test_footer_holds_the_main_actions_and_the_sidebar_has_no_check_marks(self):
        xaml = read(APP / "MainWindow.xaml")
        footer = xaml[xaml.index('x:Name="PageActionFooter"'):xaml.index('x:Name="PageScrollViewer"')]
        for name in ("ExtractRunButton", "ExtractRescueButton", "RenpyToolInstallButton", "RenpyToolChooseButton",
                     "PatchBuildButton", "PatchInstallButton", "PatchOpenFolderButton", "PatchRebuildButton"):
            self.assertIn('x:Name="%s"' % name, footer)
            self.assertEqual(xaml.count('x:Name="%s"' % name), 1, name)
        self.assertNotIn("{Binding StepMark", xaml)
        self.assertIn('<Expander x:Name="PatchAdvancedExpander" Style="{StaticResource ThemedExpander}"', xaml)
        self.assertIn('x:Name="ExtractLogToolbar"', xaml)

    def test_wrong_game_folder_names_what_is_missing_and_setup_names_lost_features(self):
        service = read(ROOT / "wpf_app/VNText.PatchInstaller/InstallerService.cs")
        self.assertIn('"Sai thư mục game Ren\'Py: thiếu "', service)
        dialog = read(APP / "Services/PatchInstallDialog.cs")
        self.assertIn("Đã cài và kiểm tra tệp.", dialog)
        setup = read(ROOT / "release/Setup.cs")
        self.assertIn("MissingFeatures(resourceFailure)", setup)
        self.assertIn('step.StartsWith("Tải công cụ"', setup)


if __name__ == "__main__":
    unittest.main()
