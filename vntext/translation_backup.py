"""A dated copy of a translated package before anything rewrites it (0.1.49: the person's translation is never lost).

The copies live in ``<package>/ban_sao_ban_dich/<date-time>/``.  A copy is never overwritten and never removed by the application.  Only a CSV that
actually holds translated text is copied; an unreadable CSV is copied too, because "cannot tell" must not mean "nothing to lose".
"""
from __future__ import annotations

import csv
import hashlib
import shutil
import time
from pathlib import Path

BACKUP_FOLDER = "ban_sao_ban_dich"
# What belongs to a translation besides the CSV itself (copied when present).
_COMPANIONS = ("manifest.json", "extract_status.json", "user_exclusions.json", ".mt/translate_status.json", "images/report.json")


def has_translations(csv_path: str | Path) -> bool:
    path = Path(csv_path)
    if not path.is_file():
        return False
    try:
        csv.field_size_limit(16 * 1024 * 1024)
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if str(row.get("translation") or row.get("translated_text") or "").strip():
                    return True
        return False
    except (OSError, UnicodeError, csv.Error):
        return True


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def new_dated_folder(parent: Path) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    parent.mkdir(parents=True, exist_ok=True)
    for index in range(1, 1000):
        folder = parent / (stamp if index == 1 else f"{stamp}-{index}")
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            continue
    raise OSError(f"Không tạo được thư mục mới trong {parent}")


def snapshot_translation(csv_path: str | Path) -> Path | None:
    """Copy the translated CSV and its companions to a new dated folder; None when there is no translation to protect.

    Raises ``OSError`` when the copy cannot be made or verified: the caller must then NOT write anything."""
    path = Path(csv_path)
    if not has_translations(path):
        return None
    package = path.parent
    folder = new_dated_folder(package / BACKUP_FOLDER)
    try:
        for source in [path, *(package / name for name in _COMPANIONS)]:
            if not source.is_file() or source.is_symlink():
                continue
            target = folder / source.relative_to(package)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            if _digest(source) != _digest(target):
                raise OSError(f"Bản sao không khớp tệp gốc: {source.name}")
    except OSError:
        shutil.rmtree(folder, ignore_errors=True)      # only the folder this call has just created
        raise
    return folder


def backup_note(folder: Path) -> str:
    return f"Bản dịch cũ đã được sao lưu tại: {folder}"
