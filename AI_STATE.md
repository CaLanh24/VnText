# Current checkpoint — Đã phát hành 0.1.50, 2026-12-08

**Release 0.1.50:** tag `v0.1.50` = `fb289f66eb27ed547964f199cfc52b36acc675ea`; https://github.com/CaLanh24/VnText/releases/tag/v0.1.50; digest 5/5 khớp; cập nhật 0.1.49→0.1.50: 7347 tệp, 0 lệch; gate bản đóng gói sáng + tối đạt. Chi tiết + NOT_PROVEN: `docs/RELEASE_0.1.50.md`; evidence `TEST_RUN/agent-evidence/release-0.1.50/`.
**Registry:** epoch `epoch-20261208-092-rb-release050` (rebaseline một lần do Owner duyệt trực tiếp); chuỗi chuyển thường lại có 8 bước.
**Trước đó:** 0.1.49 (không mất bản dịch) và các bản cũ hơn — xem docs release.

**Làm tiếp ở máy khác:** clone + chép `.vntext-secrets` + `setup.cmd`; phát hành bằng `release/release.py`. Hướng dẫn: [docs/NEW_MACHINE.md](docs/NEW_MACHINE.md).
Đã tập trên clone sạch (2026-12-08, cùng máy): thiết lập, cổng công khai, `epoch` khởi tạo mới, `baselines`, `publish`, `update-test` (7276 tệp, 0 lệch), `gate`, `cleanup`, `bump` + chuyển epoch. Chưa chứng minh: máy thứ hai thật; đường winget cài .NET 8/GitHub CLI; bước `github` của `release.py`. Bản dựng từ clone khác 0.1.50 công khai ở 72 tệp gói PyInstaller thừa (nay không còn) và các tệp nhúng đường dẫn/mã commit.

**Test đỏ sẵn (full regression trên clone sạch, 2026-12-09; mã app/test không đổi từ 0.1.50; chưa sửa):** 1839 test; sau khi dựng bộ cài bản Việt hóa còn 9 FAIL:
`test_wpf_workflow` (trang tiếng Anh còn một câu tiếng Việt khi CSV nạp lỗi, đỏ 3/3), `test_artifact_write_policy` (đường dẫn tuyệt đối trong `test_ux_0147.py`),
`test_owner_report_0136` (issue6), `test_renpy_multiline_dynamic`, `test_renpy_roundtrip`, `test_renpy_subset_patch_e2e`, `test_renpy_ui_inventory`, `test_patch_upgrade` (Ren'Py),
`test_setup_package` (bước tài nguyên: worker báo `Unexpected UTF-8 BOM`; chưa rõ do môi trường console hay lỗi thật). Nguyên nhân các test còn lại chưa chẩn đoán.

## Quyết định bền (không nằm ở AGENTS.md)

- Hai vai: Brain/PM lập kế hoạch và nghiệm thu, một DEV viết source. Mỗi vai là một phiên Claude Code; máy mới thì Owner mở phiên mới và đọc tệp này.
- DEV mặc định Sonnet; chỉ đề xuất Opus khi hai vòng chẩn đoán liên tiếp không thu hẹp nguyên nhân hoặc quyết định dễ mất dữ liệu/hỏng đường cập nhật. Không tự đổi model.
- Quyền ngoài quyền thường trực (xóa dữ liệu, sửa sổ epoch, rebaseline, đổi kiến trúc) cần Owner nói trực tiếp trong phiên làm việc đó; lời kể lại qua phiên khác không đủ.
- Không viết lại bằng Rust. Máy cũ 8 GB RAM: chạy tuần tự.
- Script lái giao diện chỉ gửi chuột/phím khi chắc cửa sổ đích là tiến trình đang kiểm; điền đường dẫn bằng thông điệp tới ô nhập, không gõ.
- Trả lời Owner bằng tiếng Việt, ngắn, kết luận trước.

## Điều còn hiệu lực từ các checkpoint trước

- **Writer:** một DEV cố định; không writer song song.
- **Công cụ UI native:** gate đóng gói dùng UI Automation trong `release/ui/`. agent-desktop (tùy chọn, không đi theo repo, `setup.cmd` không cài) chỉ có trên máy đã cài nó.
- **Bằng chứng theo hành trình:** `tests/tools/journey_check.py`, `vntext/bug_report.py`, `tests/tools/synth_from_report.py`; nhãn ẩn danh (`corpus-*`), không tên game.
- **Còn mở từ trước (chưa chạy):** journey Unity v22+ `--grow` thật (dừng vì RAM 8 GB); cỡ chữ Ren'Py chưa kiểm bằng mắt trong game chạy thật; tối ưu extract game rất lớn (~5 phút cho ~240 nghìn dòng); `test_renpy_roundtrip` (cổng glyph từ chối bản dịch còn CJK) chờ Owner quyết.
- **Ngân sách:** `release/budget_policy.json` giữ nguyên (1 GiB). Dọn tổng 2026-11-25 xóa 1.143 mục DISPOSABLE (0,48 GB, terminal PASS; báo cáo vẫn REVIEW_REQUIRED vì 35.491 cold-MISSING — đúng thiết kế, không chặn xóa nữa); build tạm `DEV_RUN/obj`, `*/patch_installer_publish` đã xóa. Non-exempt còn ~1,3 GB, toàn là bằng chứng (`TEST_RUN/agent-evidence` 418 MB, `artifact-registry-epochs` 454 MB, `renpy-three-game-qa` 169 MB). Owner 2026-11-26 chọn GIỮ, không rà/xóa thêm. Hệ quả: `run_with_cleanup.py` và các test tạo workspace Ren'Py từ chối chạy vì quota (≈75 test full suite, gồm `test_renpy_roundtrip`) cho tới khi có chỗ hoặc một release task cấp ngân sách tạm; gate public (`audit_gates.py --group public`) không bị ảnh hưởng.

## Dọn dự án theo audit 2026-11-25 — đã xong, commit `d8a2f6c` đã push (CI PASS)

- Đã làm: gỡ UI Python Tk/Qt/QML + PyInstaller + lock `build`/`legacy-qt` (`app.py` chỉ còn `--release-*`); xóa hàm chết; gate `test_dependency_lock_closure`; harness C# tách BLOCKED/FAIL; dọn tổng áp quy tắc cold-MISSING như dọn theo scope; docs gọn (ẩn danh tên game, bảng release trong INDEX, ngắt dòng dài, tách chữ dính); skill planning ở `.claude/skills/`; hook Impeccable chỉ chạy khi chạm tệp UI; hook `wait-guard.mjs` (ngoài repo) áp cho mọi phiên, không còn gắn ID phiên DEV (bản cũ `.bak-20261126`); Git `remote.origin.fetch` đã đặt lại (Owner 2026-11-26).
- Giữ nguyên có lý do: chuỗi duyệt quyền trong `cleanup_work_artifacts.py` (so từng chữ với epoch đã khóa); `evaluation/` (khóa hash theo đường dẫn); tokenizer thay `transformers` (lệch 3/186 bản dịch); `__all__` cho module constants (facade `import *`).
- Chưa chứng minh: Setup chưa dựng lại sau khi bỏ PyInstaller/profile build — kiểm ở release kế; khi đó tái tạo bảng dependency trong `THIRD_PARTY_NOTICES.md`.

Checkpoint cũ (0.1.21 → 0.1.26): [docs/history/AI_STATE_2026-11-25.md](docs/history/AI_STATE_2026-11-25.md).
