# Release 0.1.45 — the missing parts of the first-use flow (follow-up of 0.1.44)

The Owner asked (chat 2026-11-29, relayed by Brain) to finish what 0.1.44 left open from the outside UX review. Wording and presentation only; no extraction, translation, patch or schema behaviour changed. Task `release-0.1.45`, exact `RELEASE_RUN/candidate-0.1.45`, 8 GiB temporary allocation, 48 MiB reserve, shared 11 GiB, terminal 1 GiB.

## Changes
- **P1-b:** with a Ren'Py game recognised and no Ren'Py tool, nothing says "ready" any more: the status line reads "Chưa có công cụ Ren'Py — chỉ xuất để xem", the analysis sentence says the same, and the main button is labelled **"Chỉ xuất để xem"** before the run (it returns to "Lấy text" once the tool is ready).
- **P2-b:** the translate progress has three plain phases: "Đang nạp bộ dịch…" → "Đang dịch…" (the technical "OPUS-MT" label is gone from the visible step) → "Đã lưu N/N câu" when the run finishes.
- **P2-c / checks:** see the Published section for what was looked at on the packaged app.

## Tests
`tests/unit/test_first_use_0145.py`, the updated 0.1.44 pin, WPF harness.
