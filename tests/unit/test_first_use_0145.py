"""0.1.45: the missing pieces of the first-use review: no 'ready' beside the missing-tool notice, three translate phases, the 'Đã lưu N/N câu' end state."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "wpf_app" / "VNText.Studio.App"


def read(rel):
    return (APP / rel).read_text(encoding="utf-8")


class FirstUseCompletion(unittest.TestCase):
    def test_status_line_and_analysis_sentence_do_not_say_ready_when_the_tool_is_missing(self):
        vm = read("ViewModels/MainViewModel.cs")
        self.assertIn("RenpyToolNoticeVisible ? \"Chưa có công cụ Ren'Py — chỉ xuất để xem\" : \"Sẵn sàng lấy text\"", vm)
        analyze = read("ViewModels/MainViewModel.Analyze.cs")
        self.assertIn("AnalyzeOutcome.Identified when RenpyToolNoticeVisible", analyze)
        first = read("ViewModels/MainViewModel.FirstUse.cs")
        self.assertIn("Raise(nameof(ExtractStatusText)); Raise(nameof(AnalyzeNextActionText));", first)

    def test_translate_progress_has_three_phases(self):
        pipeline = (ROOT / "vntext" / "mt_ct2_pipeline.py").read_text(encoding="utf-8")
        self.assertNotIn("Đang dịch OPUS-MT", pipeline)
        self.assertIn('step="Đang dịch…"', pipeline)
        self.assertIn('"Đang nạp bộ dịch…"', read("ViewModels/MainViewModel.Workflow.cs"))
        worker = read("ViewModels/MainViewModel.Worker.cs")
        self.assertIn('"Đã lưu {0}/{0} câu"', worker)
        ui = read("Services/UiText.cs")
        for key in ("Đã lưu {0}/{0} câu", "Chỉ xuất để xem"):
            self.assertIn('["%s"]' % key, ui)


if __name__ == "__main__":
    unittest.main()
