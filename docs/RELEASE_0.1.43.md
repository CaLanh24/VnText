# Release 0.1.43 — Ren'Py's own menus and dialogs in Vietnamese

The Owner's real bug package (a game patched with 0.1.41) showed the shape of "many sentences are still English": 1036 game rows in the package, 171 technical rows skipped, **302 strings that Ren'Py itself ships (menus, save pages, confirmation dialogs, accessibility and error screens)** excluded as "engine-common", 12 runtime-dynamic expressions, 5 unpromoted screen candidates, 2 unsupported blocks. The engine-common group was the one VNText could do something safe about. The standing permission of 2026-11-25 applies. Task `release-0.1.43`, exact `RELEASE_RUN/candidate-0.1.43`, 8 GiB temporary allocation, 48 MiB reserve, shared 11 GiB, terminal 1 GiB.

## Changes
- **Built-in Vietnamese table for Ren'Py's own strings** (`vntext/renpy_common_vi.py`, 248 of the 316 strings of Ren'Py 8.5.3's `renpy/common`, generated with `renpy.py … translate vietnamese --empty`): weekdays and months, save-page labels, "Are you sure you want to quit?" and the other confirmations, preferences/accessibility labels, sync, updater, renderer and exception screens. The patch writes the entries of the package's `renpy_engine_common_exclusions.json` that the table knows into `translate vietnamese strings:`; the rest (developer-only strings such as the director and console help, texts with links) stay English and are counted. Placeholders (`[text]`, `%s`, `{}`) and tags are kept exactly; every entry passes the 0.1.42 markup check, and a test compares the table keys with the SDK's own list.
- **Statistics** (`bao_cao_viet_hoa.txt`): a line "Chuỗi giao diện chuẩn của Ren'Py: N chuỗi đã dịch bằng bảng có sẵn; M chưa có trong bảng nên giữ tiếng Anh". `patch_verification.json` carries `common_ui_translated` / `common_ui_untranslated`.

## What each group means for a game of this kind
- **Engine-common (302 of the package):** now translated from the table, except developer strings (about a fifth).
- **Technical-skipped (171):** rows classified as code/identifiers (`is_renpy_control_text`, native technical blocks); counted in the statistics. Whether a real dialogue line is among them could not be checked: the package has no text, and game data is not used for development (AGENTS 2026-11-21).
- **Runtime-dynamic (12) / screen candidates (5) / unsupported blocks (2):** text built at run time or in forms Ren'Py's `translate` cannot reach; they stay English and are listed in `renpy_runtime_dynamic.json` / `review_only.csv`. The 5 screen candidates can be promoted by the person by hand in "Sửa bản dịch".
- **`ARCHIVE_SOURCE_RUNTIME_UNPROVEN` (37):** the game's `.rpy` scripts are inside an RPA archive; VNText read them there to find the text. The label only says VNText has not *run* the archived scripts (Ren'Py itself loads them at run time), so the extract is PARTIAL by design. It does not change what is patched and cannot cause the crash; the crash came from the broken markup fixed in 0.1.42.

## Tests
`tests/unit/test_renpy_common_ui_0143.py`: placeholders and markup of every table entry, coverage of the player-facing screens, table keys ⊆ SDK strings, the patch writes the known strings and counts the unknown ones, the statistics line.

## Published
Tag `v0.1.43` = `9b8a7b178b9559adff27bdb2f03850b163969748`; Setup sha256 `461ddd6eee2f7e439517905dad3394791299a783a22d6efa08c0ad117125a966`; GitHub digests of the 5 assets equal the local files; update 0.1.42→0.1.43 read-back: 7345 files, 0 mismatches.
