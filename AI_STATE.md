# Current checkpoint — Đã phát hành 0.1.43, 2026-11-29

**Release 0.1.43:** tag `v0.1.43` (annotated) = `9b8a7b178b9559adff27bdb2f03850b163969748` (main + tag đã push). https://github.com/CaLanh24/VnText/releases/tag/v0.1.43. Digest GitHub = local 5/5: Setup `461ddd6eee2f7e439517905dad3394791299a783a22d6efa08c0ad117125a966` (287.308.288 B); full update `2fdef4c2…`; from-0.1.42 `302cbcbe…`; hai `-current.json`. Cập nhật 0.1.42→0.1.43: 7345 tệp, 0 lệch; app đã cập nhật hiện 'Cập nhật thành công v0.1.43'; bảng 248 chuỗi chạy trong bản cài; release_verify PASS.
**Nội dung:** gói báo lỗi thật của Owner (game Ren'Py từ RPA, tạo bằng 0.1.41) → nhóm câu còn tiếng Anh: engine-common 302 (nay dịch bằng bảng `vntext/renpy_common_vi.py`, 248/316 chuỗi của Ren'Py 8.5.3; phần dev-only/liên kết giữ tiếng Anh và được đếm), technical-skipped 171, runtime-dynamic 12, screen candidate 5, khối kinetic_text_tags 2 (không dịch được qua tl), user_excluded 56 (hợp lệ). `ARCHIVE_SOURCE_RUNTIME_UNPROVEN` 37 chỉ nghĩa VNText chưa chạy script trong RPA; không đổi nội dung patch, không gây crash. Công cụ đọc kênh: `tests/tools/fetch_reports.py` (bot token ngoài Git; cần Message Content Intent).
**NOT_PROVEN:** 171 câu technical-skipped có chứa thoại thật hay không (gói không có chữ; không dùng dữ liệu game); chất lượng từng câu của bảng tiếng Việt chưa có người Việt rà; chưa chạy game thật với bản 0.1.43; 'Báo lỗi game' chưa bấm với traceback thật; WPF harness không chạy lại (không đổi UI so với 0.1.42); bộ unittest đầy đủ không chạy lại sau epoch (release_verify PASS). Quyền rebaseline 0.1.41 đã tiêu thụ; các epoch sau là chuyển tiếp thường.
Receipts: `TEST_RUN/agent-evidence/release-0.1.43/`.
**Trước đó:** 0.1.42 (cổng dấu [ ]/{ } của Ren'Py, thống kê, Báo lỗi game), 0.1.41, 0.1.40 — xem docs release tương ứng.

## Điều còn hiệu lực từ các checkpoint trước

- **Writer:** DEV cố định là phiên "Dev" (`local_5bb2cdc3-cfd5-4f74-b1e3-4e11d68cceb1`); Brain/PM là phiên "PM". Không writer song song.
- **Công cụ UI native:** agent-desktop v1.0.2 tại `C:/Users/VNTextDev/.codex/tools/agent-desktop/v1.0.2/agent-desktop.exe` (gọi bằng đường dẫn tuyệt đối, quy tắc ở `ROUTING.md` thư mục cha). Dùng trước Computer Use.
- **Bằng chứng theo hành trình:** `tests/tools/journey_check.py`, `vntext/bug_report.py`, `tests/tools/synth_from_report.py`; nhãn ẩn danh (`corpus-*`), không tên game.
- **Còn mở từ trước (chưa chạy):** journey Unity v22+ `--grow` thật (dừng vì RAM 8 GB); cỡ chữ Ren'Py chưa kiểm bằng mắt trong game chạy thật; tối ưu extract game rất lớn (~5 phút cho ~240 nghìn dòng); `test_renpy_roundtrip` (cổng glyph từ chối bản dịch còn CJK) chờ Owner quyết.
- **Ngân sách:** `release/budget_policy.json` giữ nguyên (1 GiB). Dọn tổng 2026-11-25 xóa 1.143 mục DISPOSABLE (0,48 GB, terminal PASS; báo cáo vẫn REVIEW_REQUIRED vì 35.491 cold-MISSING — đúng thiết kế, không chặn xóa nữa); build tạm `DEV_RUN/obj`, `*/patch_installer_publish` đã xóa. Non-exempt còn ~1,3 GB, toàn là bằng chứng (`TEST_RUN/agent-evidence` 418 MB, `artifact-registry-epochs` 454 MB, `renpy-three-game-qa` 169 MB). Owner 2026-11-26 chọn GIỮ, không rà/xóa thêm. Hệ quả: `run_with_cleanup.py` và các test tạo workspace Ren'Py từ chối chạy vì quota (≈75 test full suite, gồm `test_renpy_roundtrip`) cho tới khi có chỗ hoặc một release task cấp ngân sách tạm; gate public (`audit_gates.py --group public`) không bị ảnh hưởng.

## Dọn dự án theo audit 2026-11-25 — đã xong, commit `d8a2f6c` đã push (CI PASS)

- Đã làm: gỡ UI Python Tk/Qt/QML + PyInstaller + lock `build`/`legacy-qt` (`app.py` chỉ còn `--release-*`); xóa hàm chết; gate `test_dependency_lock_closure`; harness C# tách BLOCKED/FAIL; dọn tổng áp quy tắc cold-MISSING như dọn theo scope; docs gọn (ẩn danh tên game, bảng release trong INDEX, ngắt dòng dài, tách chữ dính); skill planning ở `.claude/skills/`; hook Impeccable chỉ chạy khi chạm tệp UI; hook `wait-guard.mjs` (ngoài repo) áp cho mọi phiên, không còn gắn ID phiên DEV (bản cũ `.bak-20261126`); Git `remote.origin.fetch` đã đặt lại (Owner 2026-11-26).
- Giữ nguyên có lý do: chuỗi duyệt quyền trong `cleanup_work_artifacts.py` (so từng chữ với epoch đã khóa); `evaluation/` (khóa hash theo đường dẫn); tokenizer thay `transformers` (lệch 3/186 bản dịch); `__all__` cho module constants (facade `import *`).
- Chưa chứng minh: Setup chưa dựng lại sau khi bỏ PyInstaller/profile build — kiểm ở release kế; khi đó tái tạo bảng dependency trong `THIRD_PARTY_NOTICES.md`.

Checkpoint cũ (0.1.21 → 0.1.26): [docs/history/AI_STATE_2026-11-25.md](docs/history/AI_STATE_2026-11-25.md).
