# Release 0.1.51 — cài đè bản Việt hóa mới, không tạo bản chỉ có chữ menu, đổi ngôn ngữ đủ chữ

Owner trả lời qua Brain ("Ừ, cho DEV làm": chẩn đoán và sửa 9 test đang đỏ). Task `release-0.1.51`, exact `RELEASE_RUN/candidate-0.1.51`.

## Lỗi người dùng gặp được (đã sửa)
- **Ren'Py, tạo bản mới khi game đang cài bản cũ** (từ khi có "cập nhật một bước"): bộ đọc chuỗi vẫn đọc tệp của chính bản đã cài. Tệp mới chép nguyên bản cũ rồi thêm câu mới bên dưới
  (thoại: Ren'Py 8.5.3 lấy khối sau cùng, game vẫn mở); và nếu người dùng sửa một chuỗi giao diện/lựa chọn thì bị từ chối, phải gỡ bản cũ trước. Giờ bản mới thay hẳn bản cũ.
- **Ren'Py, chưa dịch dòng nào** (từ 0.1.43): bảng chữ giao diện chuẩn khiến app vẫn tạo bản "Việt hóa" chỉ có chữ menu, hoặc báo lỗi tiếng Anh `no target evidence`. Giờ từ chối như trước, nói rõ lý do.
  Con số "game đã có sẵn" cũng không còn cộng chữ giao diện chuẩn.
- **Đổi ngôn ngữ giao diện:** bốn dòng chữ giữ ngôn ngữ cũ (nút chính ở bước Lấy text, câu báo thiếu công cụ Ren'Py, ghi chú bản dịch ở thư mục khác, câu "không có dòng nào trong bộ lọc").

Lưu ý: phông tự chọn không được app lưu giữa các lần mở. Bản mới dùng đúng phông đang hiện trên trang tạo bản Việt hóa; ai dùng phông riêng cần chọn lại trước khi tạo bản cập nhật.

## Test đỏ không phải lỗi app (sửa test, không nới điều kiện)
- `test_setup_package`: harness là chương trình console nên chạy từ console UTF-8 thì gửi BOM cho worker. Setup thật là chương trình giao diện, không gửi BOM (đã thử cả ACP UTF-8 bằng manifest).
  Harness nay dựng giống Setup; câu chữ trang cuối cập nhật theo 0.1.47.
- `test_owner_report_0136`: cấm đường dẫn trong bản xem trước, trong khi 0.1.42 cố ý ghi nơi lưu gói; nay chỉ cho đúng một dòng đó.
- `test_artifact_write_policy`: do `test_ux_0147` dùng đường dẫn tuyệt đối làm dữ liệu giả.

## Đã phát hành (2026-12-09)
Tag `v0.1.51` = `092eb65788b2e358951b5bf84f0552927356af15`; Setup sha256 `7633f4f458cfbab25e54f3412c3357f089cb1ff71a67337723c046c8ab37273c` (287,320,064 B); mã băm GitHub của 5 tệp khớp tệp cục bộ.
Cập nhật 0.1.50→0.1.51 đọc lại: 7347 tệp, 0 sai lệch, dữ liệu người dùng giữ nguyên. App đóng gói (sáng và tối, fixture 3 dòng): hộp hỏi lấy lại text của 0.1.50 vẫn đúng.
Full regression trên clone sạch của đúng commit này: 1840 test, 0 failure, 0 error, 9 skip (điều kiện ở TEST_MATRIX).
Chưa chứng minh trên bản đóng gói: ba sửa đổi của bản này (chỉ chạy từ source: test Ren'Py, bộ cài bản Việt hóa thật, harness WPF).
