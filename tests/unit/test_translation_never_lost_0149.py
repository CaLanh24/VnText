"""0.1.49: the person's translation is never lost — view-only export goes to its own folder; any rewrite of a translated CSV is preceded by a dated copy."""
import csv
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.lib.work_paths import work_temp_dir
from vntext import extract_output
from vntext.app_tasks import run_extract_task, run_external_translation_import_task

WORK = work_temp_dir("translation-never-lost-0149")
SCRIPT = 'label start:\n    "Hello, traveler."\n    "The road is long."\n    "Good luck."\n    return\n'
MARK = "Đường còn dài (tôi sửa tay)."


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._prior = tempfile.tempdir
        tempfile.tempdir = str(WORK)

    @classmethod
    def tearDownClass(cls):
        tempfile.tempdir = cls._prior

    def _folders(self, temp):
        base = Path(temp)
        game = base / "game_dir"
        (game / "game").mkdir(parents=True)
        (game / "renpy").mkdir()
        (game / "game" / "script.rpy").write_text(SCRIPT, encoding="utf-8")
        out = base / "out"
        out.mkdir()
        return game, out

    def _translated_package(self, out):
        """A package the person has already translated (a hand-edited sentence in it)."""
        with (out / "translation.csv").open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["key", "source_text", "translation"])
            writer.writerow(["k1", "The road is long.", MARK])
        (out / "manifest.json").write_text(json.dumps({"entries": []}), encoding="utf-8")
        (out / "extract_status.json").write_text(json.dumps({"status": "COMPLETE", "complete": True, "main": 1, "review": 0, "errors": 0}), encoding="utf-8")
        return {name: digest(out / name) for name in ("translation.csv", "manifest.json", "extract_status.json")}

    def _extract(self, game, out, **kwargs):
        done = []
        run_extract_task(str(game), str(out), "deep", "balanced", True, "", "none",
                         progress=lambda *_a, **_k: None, log=lambda *_a: None, complete=done.append, **kwargs)
        return done[-1]

    def _copies(self, out):
        return sorted((out / "ban_sao_ban_dich").glob("*/translation.csv")) if (out / "ban_sao_ban_dich").is_dir() else []


class ViewOnlyExport(Base):
    def test_view_only_export_leaves_the_translated_package_exactly_as_it_was(self):
        with tempfile.TemporaryDirectory() as temp:
            game, out = self._folders(temp)
            before = self._translated_package(out)
            result = self._extract(game, out)
            self.assertTrue(result.get("renpy_sdk_missing"), result)
            self.assertEqual(before, {name: digest(out / name) for name in before})
            exported = list((out / "danh_sach_de_xem").glob("*/danh_sach_cau_de_xem.csv"))
            self.assertEqual(1, len(exported), "the list goes to its own folder")
            self.assertIn("Hello, traveler.", exported[0].read_text(encoding="utf-8-sig"))
            self.assertIn(str(exported[0].parent), str(result.get("error")) + str(result.get("summary")))

    def test_view_only_export_into_an_empty_folder_creates_no_package(self):
        with tempfile.TemporaryDirectory() as temp:
            game, out = self._folders(temp)
            self._extract(game, out)
            self.assertFalse((out / "translation.csv").exists())
            self.assertFalse((out / "extract_status.json").exists())


class ReExtract(Base):
    def _produce(self, stage, done, log):
        stage = Path(stage)
        (stage / "translation.csv").write_text("key,source_text,translation\nn1,New line,\n", encoding="utf-8")
        (stage / "manifest.json").write_text('{"entries": [1]}', encoding="utf-8")
        (stage / "extract_status.json").write_text('{"status": "COMPLETE"}', encoding="utf-8")
        done({"ok": True, "summary": "Xong.", "error": ""})

    def _refresh(self, game, out, produce=None, cancelled=None):
        done = []
        extract_output.refresh_extract(str(game), str(out), produce or self._produce, done.append, lambda *_a: None, cancelled)
        return done[-1]

    def test_a_dated_copy_is_made_before_writing_and_older_copies_stay(self):
        with tempfile.TemporaryDirectory() as temp:
            game, out = self._folders(temp)
            self._translated_package(out)
            old = digest(out / "translation.csv")
            result = self._refresh(game, out)
            copies = self._copies(out)
            self.assertEqual(1, len(copies))
            self.assertEqual(old, digest(copies[0]))
            self.assertIn(str(copies[0].parent), result["summary"])
            self.assertEqual(str(copies[0].parent), result["translation_backup"])
            # translate again by hand, extract again within the same second: a second copy, the first untouched
            (out / "translation.csv").write_text("key,source_text,translation\nn1,New line,Dòng mới\n", encoding="utf-8")
            self._refresh(game, out)
            self.assertEqual(2, len(self._copies(out)))
            self.assertEqual(old, digest(copies[0]))

    def test_no_copy_when_there_is_nothing_translated(self):
        with tempfile.TemporaryDirectory() as temp:
            game, out = self._folders(temp)
            (out / "translation.csv").write_text("key,source_text,translation\nk,Hello,\n", encoding="utf-8")
            self._refresh(game, out)
            self.assertEqual([], self._copies(out))

    def test_cancel_failure_and_full_disk_keep_the_old_translation(self):
        def explode(stage, done, log):
            self._produce(stage, lambda _r: None, log)
            raise OSError(28, "No space left on device")

        for label in ("cancel", "failure", "disk full while writing", "disk full on the copy"):
            with self.subTest(label), tempfile.TemporaryDirectory() as temp:
                game, out = self._folders(temp)
                before = self._translated_package(out)
                if label == "cancel":
                    with self.assertRaises(Exception):
                        self._refresh(game, out, cancelled=lambda: True)
                elif label == "failure":
                    with self.assertRaises(Exception):
                        self._refresh(game, out, produce=explode)
                elif label == "disk full while writing":
                    real = extract_output._write

                    def failing(path, data, expected):
                        if Path(path).name == "extract_status.json" and b"COMPLETE" in data and (out / "translation.csv").read_bytes().find(b"New line") >= 0:
                            raise OSError(28, "No space left on device")
                        return real(path, data, expected)

                    with mock.patch.object(extract_output, "_write", failing), self.assertRaises(Exception):
                        self._refresh(game, out)
                else:
                    with mock.patch("vntext.translation_backup.shutil.copy2", side_effect=OSError(28, "No space left on device")), self.assertRaises(Exception):
                        self._refresh(game, out)
                self.assertEqual(before["translation.csv"], digest(out / "translation.csv"))
                self.assertEqual(before["manifest.json"], digest(out / "manifest.json"))


class OtherWriters(Base):
    def test_importing_an_older_translation_keeps_a_copy_first(self):
        with tempfile.TemporaryDirectory() as temp:
            _game, out = self._folders(temp)
            self._translated_package(out)
            old = digest(out / "translation.csv")
            source = Path(temp) / "older.csv"
            source.write_text("key,source_text,translation\nk1,The road is long.,Khác\n", encoding="utf-8")
            run_external_translation_import_task(out / "translation.csv", source, log=lambda *_a: None, complete=lambda *_a: None)
            self.assertEqual([old], [digest(path) for path in self._copies(out)])

    def test_translating_over_existing_text_keeps_a_copy_first(self):
        from vntext import app_tasks
        with tempfile.TemporaryDirectory() as temp:
            _game, out = self._folders(temp)
            self._translated_package(out)
            old = digest(out / "translation.csv")
            for run in (lambda: app_tasks.run_translate_ct2_task(out / "translation.csv", out, True, progress=lambda *_a, **_k: None, log=lambda *_a: None, complete=lambda *_a: None),):
                with mock.patch.object(app_tasks, "_run_traced_translation", side_effect=RuntimeError("stop here")):
                    run()
            self.assertIn(old, [digest(path) for path in self._copies(out)])


if __name__ == "__main__":
    unittest.main()
