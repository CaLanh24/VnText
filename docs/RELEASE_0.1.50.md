# Release 0.1.50 — in questions that overwrite or delete, the safe answer is the highlighted one

Owner answer relayed by Brain ("Sửa luôn"). Task `release-0.1.50`, exact `RELEASE_RUN/candidate-0.1.50`.

## Defect
In 0.1.49 the question before extracting again defaulted to "Không", but "Có" was the highlighted button.

## Change
For a question whose "yes" overwrites or deletes, the keeping button is highlighted and answers Enter, Esc and ×; the other button is secondary. Both buttons name their outcome.

| Question | Secondary | Highlighted (default) |
| --- | --- | --- |
| Lấy text lại over a translation | Lấy lại text | Giữ bản dịch |
| Replace all | Thay thế | Giữ nguyên |
| Undo the last replace-all | Hoàn tác | Giữ nguyên |
| Clear translations of blocked rows | Xóa bản dịch | Giữ lại |
| Re-translate blocked rows | Dịch lại | Giữ nguyên |
| Translate selected rows, only when some already hold a translation | Dịch lại | Giữ nguyên |
| Skip one row / delete selected rows | Xóa dòng | Giữ lại |
| Delete a glossary term | Xóa thuật ngữ | Giữ lại |
| Delete a log file | Xóa tệp | Giữ lại |
| Remove broken lines from the installed translation | Gỡ dòng lỗi | Giữ nguyên |
| Install into the game | Cài vào game | Chưa cài |
| Remove and restore / back to the clean original | Gỡ bản Việt hóa / Về bản gốc | Giữ nguyên |

## Reviewed and unchanged
- Unsaved edits (Save / Discard / Cancel): Cancel already answers Enter and Esc and nothing is lost by saving.
- Close while a task runs, apply an update, build the safe partial translation, recover an interrupted install, create and send a bug report, translate selected rows with none translated: nothing of the person's is overwritten or deleted.
- Setup: uninstall already defaults to Cancel; the repair/upgrade question keeps the data folder.

## Release block and its clearing (2026-12-08)
The ordinary epoch transition 091→092 stopped in its dry run, changing nothing: a writer lock left by the power cut during the 091 apply, and the epoch chain's 8 hops since the 0.1.41 rebaseline were used up.
The Owner then allowed, in the DEV session, deleting that lock (copy and hash kept in the evidence) and one no-delete metadata rebaseline for 0.1.50.

## Published
Tag `v0.1.50` = `fb289f66eb27ed547964f199cfc52b36acc675ea`; Setup sha256 `07e43295246ad7a6b260b605060ad9831d39f08145c7a65207011cf4704da811` (287,319,552 B); GitHub digests of the 5 assets equal the local files; update 0.1.49→0.1.50 read-back: 7347 files, 0 mismatches. The first publisher run was cut by a shutdown; the build was redone from the start.
Packaged app, light and dark, synthetic 3-line fixture: buttons 'Lấy lại text' / 'Giữ bản dịch' with focus on 'Giữ bản dịch'; Enter, Esc and the keep button left the CSV hash unchanged with no copy; 'Lấy lại text' replaced the CSV and made a copy with the old hash.
Not proven on the packaged build: the other questions in the table (source-built fixtures and code review only).
