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

## Status on 2026-12-08: built and tested from source, NOT released
The official epoch transition 091→092 stopped in its dry run (`registry_writer_active`, `transition_active_epoch_integrity_failed`); nothing was changed.
- `TEST_RUN/.artifact-registry-epoch.writer.lock` is left over from the power cut during the 091 apply (its pid 16200 no longer exists).
- The epoch chain has used its 8 hops since the 0.1.41 rebaseline (`epoch_transition_depth_exceeded`).
Both need the Owner: delete that lock, and one no-delete metadata rebaseline for release-0.1.50 (as done for 0.1.41).
