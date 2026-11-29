# Release 0.1.44 — the first Vietnamese-ization flow, from an outside UX review of 0.1.41

The Owner asked (chat, 2026-11-29, relayed by Brain) to fold the outside review of the *first-use* flow (3-line synthetic Ren'Py game, with and without the Ren'Py tool, on the packaged 0.1.41) into one release. 0.1.43 had already been published, so this is **0.1.44**. Wording and presentation of the flow only; no extraction, translation, patch or schema behaviour changed. The standing permission of 2026-11-25 applies. Task `release-0.1.44`, exact `RELEASE_RUN/candidate-0.1.44`, 8 GiB temporary allocation, 48 MiB reserve, shared 11 GiB, terminal 1 GiB.

## Changes
- **P1-a — Lấy text without a game:** with no source chosen the main button reads **"Chọn thư mục game"** and opens the folder picker itself (the data-file route stays in the source menu); with a source it is **"Lấy text"** again. The reminder that pointed at the log is gone.
- **P1-b — missing Ren'Py tool, said at once:** right after a Ren'Py game is recognised and the tool is not on the machine, the extract page shows a notice — "chỉ xuất được các dòng để xem (chưa dịch được)" — with **"Cài công cụ Ren'Py"** (the hash-checked download that already existed) and **"Chọn công cụ đã có"**, before any run. After the tool is ready the same source is extracted; data already exported is kept.
- **P2-a — no covering dialogs:** a finished extract / translate / patch (and an image scan that found nothing) is announced by a toast and the page's own status; the dialog stays for warnings, errors and decisions. Automatic page change and the filled CSV are unchanged.
- **P2-b — one progress state:** the translate task starts as "Đang nạp bộ dịch…" (not a second "Đang dịch offline…"), and the empty "Mục: —" line is hidden on the translate and extract progress.
- **P2-c — the result is where the eye is:** the delivery panel opens with **"Đã tạo gói, chưa cài vào game."**, is scrolled into view when the package is built, and the keyboard focus lands on **"Cài trong VNText"**, with "Mở thư mục bản Việt hóa" next to it. The confirmation before anything is written into the game is unchanged.

## Tests
`tests/unit/test_first_use_0144.py` (six structural pins), the WPF harness fixture `FirstUse0144_MainButtonOpensThePickerWhenThereIsNoGame`, and the updated pins (`CompletionNotification_ExactlyOncePerOutcome` now expects the dialog only for the warning and the error).

## Published
Tag `v0.1.44` = `3a8e2132ce2815d55a6a05fc98de0dd2b1b16b15`; Setup sha256 `1ab28e9798cbf3cd77b6cfb8159ea2e6e0993c24955c745de38cb280412a30aa`; GitHub digests of the 5 assets equal the local files; update 0.1.43→0.1.44 read-back: 7345 files, 0 mismatches. Checked on the packaged app with a 3-line Ren'Py fixture and no Ren'Py tool: the main button reads "Chọn thư mục game" and opens the picker; after the folder is chosen the missing-tool notice with both buttons is shown.
