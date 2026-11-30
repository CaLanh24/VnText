"""0.1.46: a game font without Vietnamese letters no longer stops the patch; the font is checked first; reading a multi-GB RPA does not re-hash it per member."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.lib.work_paths import work_temp_dir
from tests.unit import test_renpy_patch
from tests.unit.test_renpy_archive import write_rpa
from tests.unit.test_renpy_font_lacking_vietnamese import LATIN, VIETNAMESE, sfnt
from vntext import renpy_font_support as support
from vntext.patch_renpy import RenPyPatchError, apply_renpy_translation_package
from vntext.patch_report import build_patch_report, format_patch_report_vi
from vntext.renpy_archive import RenPyArchive

WORK = work_temp_dir("renpy-font-fallback-0146")
COMBINING = list(range(0x300, 0x370))


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._prior = tempfile.tempdir
        tempfile.tempdir = str(WORK)

    @classmethod
    def tearDownClass(cls):
        tempfile.tempdir = cls._prior


class BundledFontReplacesALackingFont(Base):
    def _package(self, base, font_codepoints):
        game, csv, manifest = test_renpy_patch.RenPyPatchTests._package(None, base)
        chosen = base / "GameFont.ttf"
        chosen.write_bytes(sfnt(font_codepoints))
        return game, csv, manifest, chosen

    def test_font_without_vietnamese_letters_patches_with_the_bundled_font_and_says_so(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            game, csv, manifest, chosen = self._package(base, LATIN)
            apply_renpy_translation_package(str(csv), str(manifest), str(game), str(base / "out"), replacement_font=str(chosen))
            evidence = json.loads((base / "out/font_preflight.json").read_text(encoding="utf-8"))
            self.assertEqual(evidence["missing"], [])
            self.assertEqual(evidence["font_name"], "DejaVu Sans")
            self.assertTrue(evidence["fallback_missing"])
            self.assertTrue(evidence["early_check"]["will_use_bundled_font"])
            self.assertLess(evidence["early_check"]["seconds"], 5)
            report = build_patch_report(base / "out")
            text = "\n".join(format_patch_report_vi(report))
            self.assertIn("Đã thay phông vì phông bạn chọn thiếu chữ Việt", text)
            self.assertNotIn("glyph", text.lower())
            self.assertNotIn("GameFont", text)                                   # no file name in a text that can go into a bug package

    def test_a_font_with_every_letter_is_used_unchanged(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            game, csv, manifest, chosen = self._package(base, LATIN + VIETNAMESE + COMBINING)
            apply_renpy_translation_package(str(csv), str(manifest), str(game), str(base / "out"), replacement_font=str(chosen))
            evidence = json.loads((base / "out/font_preflight.json").read_text(encoding="utf-8"))
            self.assertNotIn("fallback_from", evidence)
            self.assertEqual(evidence["glyph_status"], "PASS")
            self.assertFalse(evidence["early_check"]["will_use_bundled_font"])
            self.assertNotIn("Đã thay phông", "\n".join(format_patch_report_vi(build_patch_report(base / "out"))))

    def test_an_unreadable_font_stops_at_once_in_plain_words_before_anything_is_written(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            game, csv, manifest, chosen = self._package(base, LATIN)
            chosen.write_bytes(b"not a font")
            with mock.patch("vntext.patch_renpy.RenPyArchive", side_effect=AssertionError("the archive must not be opened before the font is checked")):
                with self.assertRaises(RenPyPatchError) as caught:
                    apply_renpy_translation_package(str(csv), str(manifest), str(game), str(base / "out"), replacement_font=str(chosen))
            self.assertIn("Không đọc được phông bạn đã chọn", str(caught.exception))
            self.assertNotIn("glyph", str(caught.exception).lower())
            self.assertFalse((base / "out").exists())


class ArchiveBatchReads(Base):
    def _archive(self, base, count):
        game = base / "game"
        game.mkdir()
        members = {f"fonts/f{index}.ttf": sfnt(LATIN) for index in range(count)}
        members["script.rpy"] = b'label start:\n    "Hello"\n    return\n'
        write_rpa(game / "assets.rpa", members)
        return game / "assets.rpa", members

    def test_default_strict_reads_still_prove_the_whole_file_every_time(self):
        with tempfile.TemporaryDirectory() as temp:
            path, members = self._archive(Path(temp), 5)
            archive = RenPyArchive(path, fresh=True)
            with mock.patch.object(RenPyArchive, "_hash_file", autospec=True, side_effect=RenPyArchive._hash_file) as spy:
                for name in list(members)[:4]:
                    archive.read_member(name)
            self.assertEqual(spy.call_count, 4)

    def test_batch_reads_check_size_and_time_only_and_one_final_proof_catches_a_change(self):
        with tempfile.TemporaryDirectory() as temp:
            path, members = self._archive(Path(temp), 40)
            archive = RenPyArchive(path, fresh=True)
            with mock.patch.object(RenPyArchive, "_hash_file", autospec=True, side_effect=RenPyArchive._hash_file) as spy:
                for name in members:
                    archive.read_member(name, defer_proof=True)
            self.assertEqual(spy.call_count, 0)
            data = bytearray(path.read_bytes())
            data[len(data) // 2] ^= 0xFF
            stamp = path.stat()
            path.write_bytes(bytes(data))
            import os
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))             # same size and time: only the full-file proof can see it
            with self.assertRaises(Exception):
                archive.verify_unchanged()

    def test_font_support_over_an_archive_hashes_it_once_not_per_member(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            path, members = self._archive(base, 60)
            chosen = base / "Chosen.ttf"
            chosen.write_bytes(sfnt(LATIN + VIETNAMESE + COMBINING))
            archive = RenPyArchive(path, fresh=True)
            with mock.patch.object(RenPyArchive, "_hash_file", autospec=True, side_effect=RenPyArchive._hash_file) as spy:
                support.prepare_font_support(base, {}, {path: archive}, chosen)
            self.assertLessEqual(spy.call_count, 2, "was one full-file hash per archive member (~100 hashes of a 3.5 GB archive = ~17 minutes)")


if __name__ == "__main__":
    unittest.main()
