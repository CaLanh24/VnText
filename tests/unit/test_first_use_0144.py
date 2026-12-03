"""0.1.44: the first Vietnamese-ization flow (outside UX review of 0.1.41): clear main button, early Ren'Py-tool notice, no covering dialogs, visible result."""
import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "wpf_app" / "VNText.Studio.App"


def read(rel):
    return (APP / rel).read_text(encoding="utf-8")


class FirstUseFlow(unittest.TestCase):
    def test_p1a_main_button_names_its_action_and_opens_the_picker_without_a_source(self):
        xaml = read("MainWindow.xaml")
        self.assertIn('x:Name="ExtractRunLabelText" Text="{Binding ExtractRunLabel,', xaml)
        vm = read("ViewModels/MainViewModel.FirstUse.cs")
        self.assertIn('"Chọn thư mục game" : RenpyToolChecking ? "Đang kiểm tra công cụ…" : "Lấy text"', vm)
        workflow = read("ViewModels/MainViewModel.Workflow.cs")
        self.assertRegex(workflow, r"string\.IsNullOrWhiteSpace\(InputPath\)\)\s*\{[^}]*ChooseInput\(\)")

    def test_p1b_missing_renpy_tool_is_announced_before_extracting_with_both_actions(self):
        xaml = read("MainWindow.xaml")
        self.assertIn('x:Name="RenpyToolNotice"', xaml)
        block = xaml[xaml.index('x:Name="ExtractFooter"'):xaml.index('x:Name="PatchFooter"')]
        self.assertIn("RenpyToolNoticeVisible", block)
        self.assertIn("DownloadRenpySdkCommand", block)
        self.assertIn("ChooseRenpySdkCommand", block)
        self.assertIn("Chuẩn bị công cụ Ren'Py", block)
        self.assertIn("Chọn công cụ đã có", block)
        vm = read("ViewModels/MainViewModel.FirstUse.cs")
        self.assertIn("tệp này chưa dùng để dịch hoặc tạo bản Việt hóa", xaml)     # 0.1.47: the rescue export says so beside its button
        self.assertIn("RenpySdkOptionsVisible && !_renpyToolReady", vm)

    def test_p2a_finished_steps_use_a_toast_not_a_covering_dialog(self):
        worker = read("ViewModels/MainViewModel.Worker.cs")
        self.assertNotIn('RequestCompletion("VNText Studio — Hoàn tất", doneMsg, "success")', worker)
        self.assertIn('if (evt.Ok) ShowToast(ImageStatus, "info", playSound: false); else RequestCompletion("VNText Studio — Dịch ảnh"', worker)

    def test_p2b_progress_is_one_phase_line_and_hides_empty_fields(self):
        xaml = read("MainWindow.xaml")
        for flag in ("TranslateProgressHasItem", "ExtractProgressHasItem"):
            self.assertIn(flag, xaml)
        workflow = read("ViewModels/MainViewModel.Workflow.cs")
        self.assertIn('"Đang nạp bộ dịch…"', workflow)
        self.assertNotIn('"Đang dịch offline…"', workflow)

    def test_p2c_result_says_not_installed_and_is_brought_into_view(self):
        xaml = read("MainWindow.xaml")
        self.assertIn('x:Name="PatchBuiltNotInstalledText" Text="Đã tạo gói, chưa cài vào game."', xaml)
        code = (APP / "MainWindow.xaml.cs").read_text(encoding="utf-8")
        self.assertIn("PatchDeliveryInstructionsPanel.BringIntoView(); PatchInstallButton.Focus();", code)
        install = xaml.index('x:Name="PatchInstallButton"')
        opener = xaml.index('x:Name="PatchOpenFolderButton"')
        self.assertLess(install, opener)                     # install first, open-folder next to it
        self.assertLess(opener - install, 400)

    def test_new_strings_have_english_values(self):
        ui = read("Services/UiText.cs")
        for key in ("Chọn thư mục game", "Chuẩn bị công cụ Ren'Py", "Chọn công cụ đã có", "Đã tạo gói, chưa cài vào game.", "Đang nạp bộ dịch…"):
            self.assertRegex(ui, r'\["' + re.escape(key) + r'"\]\s*=\s*"')


if __name__ == "__main__":
    unittest.main()
