# Current checkpoint — Đã phát hành 0.1.50, 2026-12-08

**Release 0.1.50:** tag `v0.1.50` = `fb289f66eb27ed547964f199cfc52b36acc675ea`; https://github.com/CaLanh24/VnText/releases/tag/v0.1.50; digest 5/5 khớp; cập nhật 0.1.49→0.1.50: 7347 tệp, 0 lệch; gate bản đóng gói sáng + tối đạt. Chi tiết + NOT_PROVEN: `docs/RELEASE_0.1.50.md`; evidence `TEST_RUN/agent-evidence/release-0.1.50/`.
**Registry:** epoch `epoch-20261208-092-rb-release050` (rebaseline một lần do Owner duyệt trực tiếp); chuỗi chuyển thường lại có 8 bước.
**Trước đó:** 0.1.49 (không mất bản dịch) và các bản cũ hơn — xem docs release.

**Việc nối tiếp, đang làm (Owner qua Brain 2026-12-08):** clone sạch + một lệnh thiết lập là tiếp tục được ở máy mới.
Gồm: đưa script phát hành ngoài repo vào repo (tham số hóa); tự tải + kiểm hash Python/.NET/model/Ren'Py SDK; cách nối tiếp sổ epoch mà không commit nguyên khối và không sửa tay (đổi quy tắc epoch/evidence thì nêu phương án trước);
repo công khai nên quét bí mật/đường dẫn/tên game trước khi push; hai tệp bí mật Owner tự chép USB vào `%USERPROFILE%/.vntext-secrets/` (lệnh thiết lập chỉ kiểm tồn tại/đúng dạng, không in); ghi thành lệ cuối đợt là commit + push (đã ghi AGENTS.md, Owner duyệt 2026-12-08);
nghiệm thu bằng clone sạch ở thư mục khác tới mức dựng được candidate.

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
