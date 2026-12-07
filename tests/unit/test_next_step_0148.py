"""0.1.48: the extraction package records its source, so the UI can offer "next step" only for the selected game."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8-sig")


class NextStep(unittest.TestCase):
    def test_extract_status_records_the_source(self):
        self.assertIn('"source_path": os.path.abspath(src),', read("vntext/app_tasks.py"))

    def test_guide_requires_the_current_source_and_no_second_main_action(self):
        guide = read("wpf_app/VNText.Studio.App/ViewModels/MainViewModel.Guide.cs")
        self.assertIn("if (!_extractSourceMatches) return null;", guide)
        self.assertIn("RenpyToolNoticeVisible || RenpyToolChecking", guide)
        xaml = read("wpf_app/VNText.Studio.App/MainWindow.xaml")
        for name in ("ExtractRerunButton", "TranslateRerunButton", "TranslateStartButton"):
            self.assertEqual(1, xaml.count('x:Name="%s"' % name), name)


if __name__ == "__main__":
    unittest.main()
