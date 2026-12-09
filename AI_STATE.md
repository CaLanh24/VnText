# Current checkpoint — Đã phát hành 0.1.51, 2026-12-09

**Release 0.1.51:** tag `v0.1.51` = `092eb65788b2e358951b5bf84f0552927356af15`; https://github.com/CaLanh24/VnText/releases/tag/v0.1.51; digest 5/5 khớp; cập nhật 0.1.50→0.1.51: 7347 tệp, 0 lệch; gate bản đóng gói sáng + tối đạt; full regression 1840 test, 0 lỗi, 9 skip. Chi tiết + NOT_PROVEN: `docs/RELEASE_0.1.51.md`; evidence `TEST_RUN/agent-evidence/release-0.1.51/`.
**Registry:** epoch `epoch-20261209-093-release0151` (chuyển thường, bước 1/8 kể từ rebaseline 0.1.50).
**Trước đó:** 0.1.50 (nút giữ an toàn là nút nổi bật) và các bản cũ hơn — xem docs release.

**Làm tiếp ở máy khác:** clone + chép `.vntext-secrets` + `setup.cmd`; phát hành bằng `release/release.py`. Hướng dẫn: [docs/NEW_MACHINE.md](docs/NEW_MACHINE.md).
Đã tập trên clone sạch (2026-12-08, cùng máy): thiết lập, cổng công khai, `epoch` khởi tạo mới, `baselines`, `publish`, `update-test` (7276 tệp, 0 lệch), `gate`, `cleanup`, `bump` + chuyển epoch. Chưa chứng minh: máy thứ hai thật; đường winget cài .NET 8/GitHub CLI. Bước `github` đã chạy thật ở 0.1.51 (máy gốc). Bản dựng từ clone khác 0.1.50 công khai ở 72 tệp gói PyInstaller thừa (nay không còn) và các tệp nhúng đường dẫn/mã commit.

**Bộ test (clone sạch, đã dựng bộ cài bản Việt hóa):** 9 test đỏ ngày 2026-12-09 đã chẩn đoán và sửa trong 0.1.51 (3 lỗi người dùng gặp được, còn lại là test sai/lỗi thời/do console) — xem [RELEASE_0.1.51](docs/RELEASE_0.1.51.md). SKIP còn lại là điều kiện ngoài repo, ghi ở TEST_MATRIX.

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
- **Còn mở từ trước (chưa chạy):** journey Unity v22+ `--grow` thật (dừng vì RAM 8 GB); cỡ chữ Ren'Py chưa kiểm bằng mắt trong game chạy thật; tối ưu extract game rất lớn (~5 phút cho ~240 nghìn dòng).
- **Ngân sách:** `release/budget_policy.json` giữ nguyên (1 GiB). Dọn tổng 2026-11-25 xóa 1.143 mục DISPOSABLE (0,48 GB, terminal PASS; báo cáo vẫn REVIEW_REQUIRED vì 35.491 cold-MISSING — đúng thiết kế, không chặn xóa nữa); build tạm `DEV_RUN/obj`, `*/patch_installer_publish` đã xóa. Non-exempt còn ~1,3 GB, toàn là bằng chứng (`TEST_RUN/agent-evidence` 418 MB, `artifact-registry-epochs` 454 MB, `renpy-three-game-qa` 169 MB). Owner 2026-11-26 chọn GIỮ, không rà/xóa thêm. Hệ quả: `run_with_cleanup.py` và các test tạo workspace Ren'Py từ chối chạy vì quota (≈75 test full suite, gồm `test_renpy_roundtrip`) cho tới khi có chỗ hoặc một release task cấp ngân sách tạm; gate public (`audit_gates.py --group public`) không bị ảnh hưởng.

## Dọn dự án theo audit 2026-11-25 — đã xong, commit `d8a2f6c` đã push (CI PASS)

- Đã làm: gỡ UI Python Tk/Qt/QML + PyInstaller + lock `build`/`legacy-qt` (`app.py` chỉ còn `--release-*`); xóa hàm chết; gate `test_dependency_lock_closure`; harness C# tách BLOCKED/FAIL; dọn tổng áp quy tắc cold-MISSING như dọn theo scope; docs gọn (ẩn danh tên game, bảng release trong INDEX, ngắt dòng dài, tách chữ dính); skill planning ở `.claude/skills/`; hook Impeccable chỉ chạy khi chạm tệp UI; hook `wait-guard.mjs` (ngoài repo) áp cho mọi phiên, không còn gắn ID phiên DEV (bản cũ `.bak-20261126`); Git `remote.origin.fetch` đã đặt lại (Owner 2026-11-26).
- Giữ nguyên có lý do: chuỗi duyệt quyền trong `cleanup_work_artifacts.py` (so từng chữ với epoch đã khóa); `evaluation/` (khóa hash theo đường dẫn); tokenizer thay `transformers` (lệch 3/186 bản dịch); `__all__` cho module constants (facade `import *`).
- Chưa chứng minh: Setup chưa dựng lại sau khi bỏ PyInstaller/profile build — kiểm ở release kế; khi đó tái tạo bảng dependency trong `THIRD_PARTY_NOTICES.md`.

Checkpoint cũ (0.1.21 → 0.1.26): [docs/history/AI_STATE_2026-11-25.md](docs/history/AI_STATE_2026-11-25.md).
