# Current checkpoint — Đã phát hành 0.1.45, 2026-11-29

**Release 0.1.45:** tag `v0.1.45` (annotated) = `14f1133514a3e5bb533b87a9c1f7b79b6f21df7d` (main + tag đã push). https://github.com/CaLanh24/VnText/releases/tag/v0.1.45. Digest GitHub = local 5/5: Setup `16258b184571cf0c148cda6545ef722357acb55e4790a50026c1584c63edcfc9` (287.309.312 B). Cập nhật 0.1.44→0.1.45: 7345 tệp, 0 lệch; release_verify PASS; WPF harness 37 fixture, terminal PASS (chỉ assert dọn dự án >1 GiB fail do ngân sách trước epoch).
**Nội dung (hoàn thiện 5 mục UX còn thiếu):** P1-b dòng trạng thái/câu phân tích đổi thành 'Chưa có công cụ Ren'Py — chỉ xuất để xem' và nút chính 'Chỉ xuất để xem' khi thiếu công cụ (quay về 'Lấy text' khi có công cụ); P2-b tiến trình dịch 'Đang nạp bộ dịch…' → 'Đang dịch…' (bỏ nhãn kỹ thuật OPUS-MT) → 'Đã lưu N/N câu'.
**Đã kiểm trên bản đóng gói (ảnh chụp đã mất, xem Receipts):** ca thiếu công cụ (Light 100% và Dark 120%, nhãn + trạng thái + 2 nút, vòng focus), Tab: Cài công cụ → Chọn công cụ đã có → Chỉ xuất để xem → … đúng thứ tự; ca CÓ công cụ (nút 'Lấy text', xuất → dịch 3/3 → tạo gói), thấy 'Đang nạp bộ dịch' và 'Đã lưu 3/3 câu'; panel 'Đã tạo gói, chưa cài vào game.' + 'Cài trong VNText' (focus) + 'Mở thư mục bản Việt hóa'.
**NOT_PROVEN / còn mở:** pha giữa 'Đang dịch…' chưa thấy trực quan (3 dòng dịch quá nhanh); chưa bấm 'Cài trong VNText' để ghi vào game; chưa chụp Light 120%/Dark 100% riêng, chưa kiểm Tab toàn trang; DPI hệ điều hành chỉ kiểm bằng tỷ lệ giao diện 120% của app. Thư mục `Documents/VNText Studio` (không phải của DEV) chưa xóa, chờ Owner.
Receipts: thư mục `TEST_RUN/agent-evidence/release-0.1.45/` (ảnh chụp QA, log publisher) đã bị script dọn dẹp sau release xóa nhầm; kết quả kiểm được ghi bằng chữ ở trên và trong docs/RELEASE_0.1.45.md, không còn ảnh.
**Trước đó:** 0.1.44 (luồng Việt hóa lần đầu), 0.1.43, 0.1.42 — xem docs release tương ứng.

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
