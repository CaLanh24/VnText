# Làm tiếp ở máy khác

Cần: Windows 10/11 x64, Git, mạng, khoảng 5 GB trống để làm việc (thêm ~15 GB trong lúc dựng bản phát hành).

## 1. Chuẩn bị

1. Chép thư mục `.vntext-secrets` từ máy cũ (USB) vào `%USERPROFILE%\`. Hai tệp này không bao giờ vào repo.
2. Clone vào đường dẫn ngắn:

```powershell
git clone https://github.com/CaLanh24/VnText.git C:\v
```

3. Chạy một lệnh:

```powershell
C:\v\setup.cmd
```

4. Một lần duy nhất, trước khi push hoặc phát hành: `gh auth login`. Gắn thẻ phát hành còn cần danh tính Git: máy chưa khai thì đặt `GIT_COMMITTER_NAME` và `GIT_COMMITTER_EMAIL` cho phiên chạy.

`setup.cmd` cài .NET 8 SDK và GitHub CLI bằng winget nếu thiếu (Windows có thể hỏi quyền quản trị); mọi thứ khác nằm trong `.dev-env`
(Python 3.12.10 của python.org giải nén tại chỗ, gói Python theo lock có hash trong `.venv` để sửa/test và `release-venv` để đóng gói,
.NET SDK 10, gói NuGet, model dịch, Ren'Py SDK). `.venv` có sẵn từ trước bằng Python khác thì giữ nguyên.
Địa chỉ và mã băm ghim ở `release/machine_pins.json`. Chạy lại bao nhiêu lần cũng được. Thiếu tệp bí mật thì lệnh vẫn xong và báo rõ:
bản dựng khi đó không có nút "Gửi báo lỗi" và không được phát hành.

## 2. Sửa, kiểm, build

Đọc `AGENTS.md` và `AI_STATE.md` trước. Cổng nhanh, giống CI:

```powershell
C:\v\.dev-env\.venv\Scripts\python.exe -B C:\v\tests\tools\audit_gates.py --report C:\v\DEV_RUN\public-gates.json
```

Các lệnh test/build khác và điều kiện của chúng: `TEST_MATRIX.md` (mục Lệnh baseline), `docs/DEVELOPMENT.md`.
Smoke và test installer cần dựng bộ cài bản Việt hóa trước (`docs/DEVELOPMENT.md`).

## 3. Phát hành

Mọi bước là `release/release.py`; chạy từ gốc repo bằng `.dev-env\release-venv\Scripts\python.exe release\release.py <bước>`.

| Bước | Việc |
|---|---|
| `status` | Phiên bản, HEAD, sổ phát hành, bản công khai mới nhất, tệp bí mật |
| `bump 0.1.N --why "..."` | Sửa tệp phiên bản + mục ngân sách; rồi tự viết README, INDEX, `RELEASE_0.1.N.md` và commit |
| `epoch` | Gắn sổ phát hành vào HEAD sạch (máy mới: tự khởi tạo) |
| `baselines` | Tải Setup công khai trước đó và 0.1.7, kiểm mã băm, giải nén |
| `publish` | Dựng Setup và gói cập nhật (25–45 phút) |
| `update-test` | Cập nhật thử một bản cũ, đọc lại mọi tệp, kiểm dữ liệu người dùng còn nguyên |
| `gate` | Lái app đã đóng gói: câu hỏi ghi đè bản dịch, giao diện sáng và tối (không đụng chuột/phím khi chạy) |
| `github --notes-file ghi_chu.md` | Push, tag, tạo release, đối chiếu mã băm; từ chối nếu bản dựng thiếu kênh báo lỗi |
| `cleanup` | Xóa candidate đã phát hành |

Gate giao diện trong `release/ui/` kiểm đúng một hành vi; bản vá đổi giao diện khác thì viết gate riêng cạnh đó, dùng `uilib.ps1`
(thư viện này chỉ gửi thao tác khi chắc cửa sổ đích là app đang kiểm).

## 4. Sổ phát hành (registry/epoch)

Sổ đầy đủ chỉ nằm trên máy đã tạo ra nó và không vào repo. Trên clone mới, `epoch` dùng đường chính thức
`fresh-public-clone`: bắt đầu một sổ mới, ghi rõ là không có lịch sử riêng, không nhập hay dựng lại gì.
Bằng chứng công khai của các bản cũ là tag, asset trên GitHub và `docs/RELEASE_*.md`.

Mỗi sổ cho tối đa 8 bước chuyển thường; hết thì cần Owner cho phép rebaseline trực tiếp. Không sửa tay sổ.

Nếu quay lại máy cũ: máy cũ vẫn giữ sổ riêng của nó. `git pull` rồi `epoch`; nếu máy khác đã phát hành vài bản ở giữa,
sổ cũ có thể không nối thẳng được và lệnh sẽ dừng, khi đó báo Owner.

## 5. Báo lỗi từ người dùng

`tests/tools/fetch_reports.py` lấy gói báo lỗi (cần hai tệp bí mật), `tests/tools/synth_from_report.py` dựng lại cấu trúc game giả từ
gói ẩn danh. Xem `docs/REPORT_WEBHOOK.md`. Gói tải về để ngoài repo.

## 6. Không đi theo repo

`.dev-env`, `TEST_RUN`, `RELEASE_RUN`, `DEV_RUN` (dựng lại được hoặc là bằng chứng cục bộ), lịch sử chat và bộ nhớ của trợ lý,
`.vntext-secrets`. Việc gì cần nhớ phải nằm trong `AI_STATE.md` hoặc `AGENTS.md`.

## 7. Cuối đợt

Commit và push mọi thứ cần để làm tiếp (lệ ở `AGENTS.md`). Repo công khai: trước khi push, quét bí mật, đường dẫn người dùng, email, tên game.
