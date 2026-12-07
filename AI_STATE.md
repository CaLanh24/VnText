# Current checkpoint — Đã phát hành 0.1.47, 2026-12-07

**Release 0.1.47:** tag `v0.1.47` (annotated) = `29f18ff3b3b750b34f553292a4ffa2a35fdfc949` (main + tag đã push). https://github.com/CaLanh24/VnText/releases/tag/v0.1.47. Digest GitHub = local 5/5: Setup `f7f195d2da5d8478c937a1d9774509080d2b8b3689874a17b91ddbbc0ada1228` (287.314.944 B). Cập nhật 0.1.46→0.1.47: 7346 tệp, 0 lệch; release_verify + smoke publisher PASS; WPF harness terminal PASS (chỉ assert dọn >1 GiB fail trước epoch; một lần fixture U16 glossary fail rồi đạt khi chạy lại).
**Nội dung:** 8 mục đánh giá UX ngoài trên 0.1.46 (chi tiết docs/RELEASE_0.1.47.md).
**Đã kiểm trên bản đóng gói (Windows 150%, cửa sổ 1583×1080, ảnh + log trong `TEST_RUN/agent-evidence/release-0.1.47/`):** Setup thật cài mới (tải + kiểm SDK, app báo 'Lấy text' ngay) và Setup offline (nêu thành phần + tính năng mất, Thử lại, Bỏ qua, 'GIỚI HẠN'); bản nâng cấp có SDK sẵn không cần vào Cài đặt; fixture 3/3 câu → gói → xác nhận cài (focus mặc định 'Không') → gỡ → hash tệp gốc 4/4 không đổi; lỗi sai thư mục nêu phần thiếu; Light/Dark × UI 100/120%: footer, Expander (focus/hover/pressed/mở/đóng), thanh Nhật ký, Tab/Shift+Tab/Esc; 3 nút mục 3 (Chuẩn bị, Chọn công cụ đã có, Xuất danh sách để xem) đã bấm thật.
**NOT_PROVEN / ghi nhận:** màn điều khoản Intel của Setup chỉ được bấm trong 2 lần cài thử theo phép của Owner (07/12); chưa kiểm DPI khác 150%; 'Chuẩn bị công cụ' tải xong thì chạy luôn Lấy text (như trước); sau khi xuất danh sách để xem, app bảo chọn nơi lưu mới khi lấy lại với công cụ (hành vi cũ, chưa đổi, chưa kiểm).
Receipts: `TEST_RUN/agent-evidence/release-0.1.47/` (giữ nguyên). `TEST_RUN/dec1-0146/` giữ nguyên (còn consumer). Thư mục `Documents/VNText Studio` chưa đụng, chờ Owner.
**Trước đó:** 0.1.46 (phông thiếu chữ Việt, băm lại kho RPA), 0.1.45, 0.1.44 — xem docs release tương ứng.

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
