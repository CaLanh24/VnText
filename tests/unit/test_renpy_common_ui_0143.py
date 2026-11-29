"""0.1.43: the strings Ren'Py ships (engine-common) are written in Vietnamese from a built-in table instead of staying English."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from tests.unit.test_renpy_markup_0142 import PatchWritesNothingBroken
from vntext.patch_renpy import apply_renpy_translation_package
from vntext.patch_report import format_patch_report_vi, write_patch_report
from vntext.renpy_common_vi import COMMON_VI, vietnamese_for
from vntext.renpy_markup import markup_problems, overlay_problems

ROOT = Path(__file__).resolve().parents[2]
PLACEHOLDER = re.compile(r"\[[^\]]*\]|%s|\{\}")


class CommonTable(unittest.TestCase):
    def test_every_entry_keeps_placeholders_and_passes_the_markup_check(self):
        for source, vi in COMMON_VI.items():
            self.assertEqual(sorted(PLACEHOLDER.findall(source)), sorted(PLACEHOLDER.findall(vi)), source)
            self.assertEqual([], markup_problems(source, vi), source)
            self.assertEqual(source.count("\n"), vi.count("\n"), source)

    def test_table_covers_the_player_facing_screens(self):
        for source in ("Are you sure you want to quit?", "Page {}", "Quick save.", "{#weekday}Monday", "Return", "Yes", "No"):
            self.assertTrue(vietnamese_for(source), source)
        self.assertIsNone(vietnamese_for("Some string the engine does not have"))

    def test_table_matches_the_pinned_sdk_strings_when_the_template_is_available(self):
        template = ROOT / "DEV_RUN" / "tmp039" / "tg" / "game" / "tl" / "vietnamese" / "common.rpy"
        if not template.is_file():
            self.skipTest("SDK template of the dev environment not generated")
        olds = {json.loads(m.group(1)) for m in re.finditer(r'^    old ("(?:[^"\\]|\\.)*")', template.read_text(encoding="utf-8"), re.M)}
        self.assertEqual([], [k for k in COMMON_VI if k not in olds])


class PatchWritesCommonStrings(unittest.TestCase):
    def test_engine_common_strings_of_the_package_are_written_and_counted(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            helper = PatchWritesNothingBroken()
            game, csv, manifest = helper._package(base, "{i}Bạn có thể nghỉ ở đây, [name].{/i}")
            exclusions = {"entries": [
                {"import_method": "renpy_string", "source_text": "Are you sure you want to quit?", "locator": {"source": "Are you sure you want to quit?"}},
                {"import_method": "renpy_string", "source_text": "Click to toggle attribute, right click to toggle negative attribute.", "locator": {"source": "Click to toggle attribute, right click to toggle negative attribute."}},
            ]}
            (base / "renpy_engine_common_exclusions.json").write_text(json.dumps(exclusions), encoding="utf-8")
            apply_renpy_translation_package(str(csv), str(manifest), str(game), str(base / "out"))
            overlay = (base / "out/COPY_TO_GAME_ROOT/game/tl/vietnamese/vntext.rpy").read_text(encoding="utf-8")
            self.assertIn('new "Bạn có chắc muốn thoát không?"', overlay)
            self.assertNotIn("toggle attribute", overlay)
            self.assertEqual([], overlay_problems(overlay))
            verification = json.loads((base / "out/patch_verification.json").read_text(encoding="utf-8"))
            self.assertEqual(1, verification["common_ui_translated"])
            self.assertEqual(1, verification["common_ui_untranslated"])
            report = write_patch_report(base / "out")
            self.assertTrue(any("giao diện chuẩn của Ren'Py" in line and "1 chuỗi đã dịch" in line for line in report["lines"]))


if __name__ == "__main__":
    unittest.main()
