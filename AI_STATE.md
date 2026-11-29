# Current checkpoint — Đã phát hành 0.1.44, 2026-11-29

**Release 0.1.44:** tag `v0.1.44` (annotated) = `3a8e2132ce2815d55a6a05fc98de0dd2b1b16b15` (main + tag đã push). https://github.com/CaLanh24/VnText/releases/tag/v0.1.44. Digest GitHub = local 5/5: Setup `1ab28e9798cbf3cd77b6cfb8159ea2e6e0993c24955c745de38cb280412a30aa` (287.308.800 B). Cập nhật 0.1.43→0.1.44: 7345 tệp, 0 lệch; release_verify PASS; WPF harness 37/37 fixture PASS (OFFSCREEN; chỉ assert dọn dự án >1 GiB fail do ngân sách trước epoch).
**Nội dung (UX luồng Việt hóa lần đầu, từ rà soát ngoài 0.1.41):** P1-a nút chính 'Chọn thư mục game' mở picker khi chưa có nguồn (đã xác minh trên bản đóng gói); P1-b khối thông báo thiếu công cụ Ren'Py ngay sau nhận diện với 'Cài công cụ Ren'Py' / 'Chọn công cụ đã có' (đã thấy trên bản đóng gói, fixture Ren'Py 3 dòng); P2-a hoàn tất bằng toast thay hộp thoại; P2-b tiến trình 'Đang nạp bộ dịch…' + ẩn 'Mục: —'; P2-c nhãn 'Đã tạo gói, chưa cài vào game.' + cuộn tới/focus 'Cài trong VNText'.
**NOT_PROVEN / còn mở:** dòng trạng thái vẫn ghi 'Sẵn sàng lấy text' cạnh khối cảnh báo thiếu công cụ (nên đổi chữ ở bản kế); chưa chạy ca CÓ công cụ Ren'Py, chưa đi hết tới gói cài 3/3 câu trên bản đóng gói, chưa kiểm Light/Dark và 100%/120%, chưa kiểm bằng Tab từng nút; P2-b/P2-c chỉ kiểm bằng test cấu trúc + harness, chưa xem trực quan. Thư mục `Documents/VNText Studio` (Setup 0.1.41, tạo 11/18, ghi gần nhất 11/28 20:56, 903 MB, có data/tools) không phải của DEV; chưa xóa, chờ Owner.
Receipts: `TEST_RUN/agent-evidence/release-0.1.44/`.
**Trước đó:** 0.1.43 (bảng giao diện chuẩn Ren'Py), 0.1.42, 0.1.41 — xem docs release tương ứng.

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
