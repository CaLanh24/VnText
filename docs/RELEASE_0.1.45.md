# Release 0.1.45 — the missing parts of the first-use flow (follow-up of 0.1.44)

The Owner asked (chat 2026-11-29, relayed by Brain) to finish what 0.1.44 left open from the outside UX review. Wording and presentation only; no extraction, translation, patch or schema behaviour changed. Task `release-0.1.45`, exact `RELEASE_RUN/candidate-0.1.45`, 8 GiB temporary allocation, 48 MiB reserve, shared 11 GiB, terminal 1 GiB.

## Changes
- **P1-b:** with a Ren'Py game recognised and no Ren'Py tool, nothing says "ready" any more: the status line reads "Chưa có công cụ Ren'Py — chỉ xuất để xem", the analysis sentence says the same, and the main button is labelled **"Chỉ xuất để xem"** before the run (it returns to "Lấy text" once the tool is ready).
- **P2-b:** the translate progress has three plain phases: "Đang nạp bộ dịch…" → "Đang dịch…" (the technical "OPUS-MT" label is gone from the visible step) → "Đã lưu N/N câu" when the run finishes.
- **P2-c / checks:** see the Published section for what was looked at on the packaged app.

## Tests
`tests/unit/test_first_use_0145.py`, the updated 0.1.44 pin, WPF harness.

## Published
Tag `v0.1.45` = `14f1133514a3e5bb533b87a9c1f7b79b6f21df7d`; Setup sha256 `16258b184571cf0c148cda6545ef722357acb55e4790a50026c1584c63edcfc9`; GitHub digests of the 5 assets equal the local files; update 0.1.44→0.1.45 read-back: 7345 files, 0 mismatches. Checked on the packaged app (the screenshots and logs in `TEST_RUN/agent-evidence/release-0.1.45/` were removed by the post-release cleanup script, so only this text remains): missing-tool case (Light 100%, Dark 120%, Tab order), with-tool case through to the built package (3/3 lines), the built-package panel. Not proven: the middle translate phase on screen (too fast), pressing Install, Light 120%/Dark 100% separately.
