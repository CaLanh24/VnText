# Current checkpoint — Đã phát hành 0.1.48, 2026-12-07

**Release 0.1.48:** tag `v0.1.48` (annotated) = `373abd1da38db6786eb9dce8ab8b658bd6460559`. https://github.com/CaLanh24/VnText/releases/tag/v0.1.48. Digest GitHub = local 5/5: Setup `9f0e8bd6e40d8ef334c18368cbf59fb9b27c6cecb7f4050de99bc7467f472432` (287.315.456 B). Cập nhật 0.1.47→0.1.48: 7346 tệp, 0 lệch; release_verify + smoke publisher PASS; WPF harness (gồm fixture nút 'Tiếp') terminal PASS, chỉ assert dọn >1 GiB fail trước epoch; test renpy_extract*/worker* lỗi giống hệt bản chưa sửa (môi trường ngân sách).
**Nội dung:** 'Tiếp' chỉ cho kết quả của đúng game đang chọn (`source_path` trong extract_status.json), không đứng cạnh 'Chuẩn bị công cụ'; mỗi màn một CTA chính. Gói cũ không có `source_path` thì không hiện 'Tiếp' đến khi lấy text lại.
**Đã kiểm trên bản đóng gói:** chưa lấy text → chỉ 'Lấy text'; lấy xong → 'Tiếp' + 'Lấy lại text'; dịch xong → 'Tiếp' + 'Dịch lại'; đổi game cùng nơi lưu → không 'Tiếp'; thiếu công cụ và sau 'Xuất danh sách' → chỉ 'Chuẩn bị công cụ'. Ảnh/log: `TEST_RUN/agent-evidence/release-0.1.48/`.
**LỖI CÓ TỪ TRƯỚC, CHƯA SỬA (cần Owner quyết):** Lấy text lại vào cùng nơi lưu — gồm 'Xuất danh sách câu để xem' khi thiếu công cụ — ghi đè `translation.csv` đã dịch, không hỏi, không giữ bản sao (`.mt/backup/translation.csv.prev` chỉ là bản trước khi dịch). Tái hiện trên bản đóng gói 0.1.48 với fixture giả.
**NOT_PROVEN:** nút 'Tiếp' ở màn Sửa bản dịch và ca chọn tệp CSV khác chỉ kiểm bằng code/harness; ca đổi nơi lưu chỉ bằng harness.
**Trước đó:** 0.1.47 (8 mục UX), 0.1.46, 0.1.45 — xem docs release tương ứng.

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
