# Current checkpoint — 0.1.50 chờ Owner duyệt registry (chưa phát hành), 2026-12-08

**Source:** `main` có 0.1.50 trên máy, CHƯA push, chưa tag. Hộp hỏi ghi đè/xóa: nút giữ an toàn nổi bật + mặc định (Enter/Esc/×), chữ nút nói rõ việc — `docs/RELEASE_0.1.50.md`.
**Đã kiểm (bản build từ source):** fixture hộp hỏi, hộp cài đặt, trang tiếng Anh PASS; WPF harness chỉ còn 3 FAIL + 21 BLOCKED do thiếu exe A/B (tiền đề). Ảnh sáng/tối: `TEST_RUN/agent-evidence/release-0.1.50/fixtures/`.
**Chặn:** dry run epoch 092 dừng, không thay đổi gì: khóa writer cũ `TEST_RUN/.artifact-registry-epoch.writer.lock` (từ lần tắt máy, bản sao + hash trong evidence) và chuỗi epoch hết 8 bước kể từ rebaseline 0.1.41.
**Cần Owner (trực tiếp):** cho xóa đúng tệp khóa đó + một lần rebaseline metadata (không xóa dữ liệu) cho release-0.1.50. Chưa có thì không làm.
**Chưa chạy:** đóng gói, cập nhật 0.1.49→0.1.50, ảnh bản đóng gói, release.
**Việc nối tiếp, làm SAU khi 0.1.50 phát hành (Owner qua Brain 2026-12-08):** clone sạch + một lệnh thiết lập là tiếp tục được ở máy mới.
Gồm: đưa script phát hành ngoài repo vào repo (tham số hóa); tự tải + kiểm hash Python/.NET/model/Ren'Py SDK; cách nối tiếp sổ epoch mà không commit nguyên khối và không sửa tay (đổi quy tắc epoch/evidence thì nêu phương án trước);
repo công khai nên quét bí mật/đường dẫn/tên game trước khi push; hai tệp bí mật Owner tự chép USB vào `%USERPROFILE%/.vntext-secrets/` (lệnh thiết lập chỉ kiểm tồn tại/đúng dạng, không in); ghi thành lệ cuối đợt là commit + push (sửa AGENTS/WORKFLOW cần Owner xác nhận);
nghiệm thu bằng clone sạch ở thư mục khác tới mức dựng được candidate.

## Checkpoint trước — đã phát hành 0.1.49

**Release 0.1.49:** tag `v0.1.49` (annotated) = `16e068fd9c798c19b26f05178069706e51d29cd7`. https://github.com/CaLanh24/VnText/releases/tag/v0.1.49. Digest GitHub = local 5/5: Setup `c7e2b65734e3b8a788858023be73d677a0d734415928dfab995dfe224b026f2f` (287.318.528 B). Cập nhật 0.1.48→0.1.49: 7347 tệp, 0 lệch; release_verify + smoke publisher PASS; WPF harness 37/37 OK; test hồi quy mới 7/7 (tái hiện lỗi trước khi sửa: 6 FAIL + 1 ERROR).
**Nội dung:** không còn mất bản dịch — xuất để xem ghi ra `danh_sach_de_xem/`; bản sao `ban_sao_ban_dich/<ngày-giờ>/` trước mọi lần ghi đè (lớp worker); lấy lại text hỏi trước (mặc định 'Không'); lỗi giữa chừng trả lại CSV/manifest cũ. Bảng các đường đã rà: docs/RELEASE_0.1.49.md.
**Đã kiểm trên bản đóng gói:** 'Không' → hash CSV (có câu sửa tay) không đổi, không tạo bản sao; 'Có' → bản sao trùng hash bản cũ, app báo đường dẫn; thiếu công cụ + 'Xuất danh sách' → hash CSV/status/manifest không đổi, danh sách ở thư mục riêng. Ảnh/log: `TEST_RUN/agent-evidence/release-0.1.49/`.
**Sự cố:** tắt máy giữa lúc apply epoch 091; Owner xác nhận trực tiếp cho xóa đúng tệp `.pending.json` (nội dung + hash lưu trong evidence), `--verify-prospective-epoch` PASS sau đó.
**NOT_PROVEN:** bản sao trước Dịch lại / dịch dòng chọn / nhập bản dịch cũ chỉ kiểm bằng test (không chạy trên bản đóng gói); hết đĩa chỉ mô phỏng; chưa có nút khôi phục trong app (chép tay từ thư mục sao lưu).
**Trước đó:** 0.1.48 (nút 'Tiếp'), 0.1.47 (8 mục UX), 0.1.46 — xem docs release tương ứng.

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
