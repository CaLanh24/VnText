# Chỉ mục tài liệu VNText Studio

Đây là bản đồ truy xuất, không phải task tracker hay danh sách phải đọc hết. [AGENTS](../AGENTS.md) + [AI_STATE](../AI_STATE.md) là bootstrap; [WORKFLOW](WORKFLOW.md) quy định cập nhật/compact/history. Owner decision mới nhất > snapshot cũ; source/test/live receipt kiểm chứng behavior. Một lịch sử có chữ 'active/current' chỉ active tại thời điểm snapshot.

## Đọc gì cho câu hỏi nào

| Câu hỏi | Đọc trước | Chỉ mở thêm nếu cần |
|---|---|---|
| Đang làm gì, quyền gì, bước kế tiếp? | AI_STATE | Receipt/live DEV delta từ cursor |
| Batch đơn giản hóa CSV/ảnh/Patch 2026-11-13? | [Usability batch](USABILITY_2026-11-13.md) (HISTORY, đã vào các release sau) | Evidence của release tương ứng |
| Source owner/caller ở đâu? | ARCHITECTURE theo heading | Source/tests ở owner đó |
| Invariant/cleanup/epoch/quyền đang có? | CONTRACTS đúng § | Authority/receipt mà § trỏ tới |
| Cần chạy gate nào? | TEST_MATRIX theo vùng thay đổi | Script/harness tương ứng; không mọi history |
| Một release cụ thể đã làm gì, còn thiếu gì? | Bảng "Release ledger" bên dưới | Exact receipt, rồi snapshot nếu cần nguồn gốc |
| Vì sao từng đổi một hành vi? | Topic router ở bảng dưới | Chọn heading/ID trong archive, không đọc toàn file |
| Khôi phục sau compact/resume? | AGENTS + AI_STATE | Delta/receipt; lịch sử chỉ cho câu hỏi chưa trả lời |

## Điểm vào và invariant

| Tài liệu | Vai trò / disposition |
|---|---|
| [AGENTS.md](../AGENTS.md) | CANONICAL — tra mục liên quan |
| [AI_STATE.md](../AI_STATE.md) | HIỆN HÀNH — checkpoint, xác minh Git/live |
| [ARCHITECTURE.md](../ARCHITECTURE.md) | CANONICAL — tra mục liên quan |
| [CONTRACTS.md](../CONTRACTS.md) | CANONICAL — tra mục liên quan |
| [docs/WORKFLOW.md](WORKFLOW.md) | CANONICAL — vận hành/compact/checkpoint/history chi tiết; mục theo chủ đề: [bootstrap](workflows/bootstrap.md), [cleanup](workflows/cleanup.md), [context](workflows/context.md), [coordination](workflows/coordination.md), [dev-lifecycle](workflows/dev-lifecycle.md), [git-data](workflows/git-data.md), [native-lifecycle](workflows/native-lifecycle.md), [product](workflows/product.md), [release](workflows/release.md), [workspace](workflows/workspace.md) |
| [docs/INDEX.md](INDEX.md) | ROUTER — chỉ mục này, không task tracker |
| [docs/validation/SPECIALIZED_GATES.md](validation/SPECIALIZED_GATES.md) | GATE CATALOG — tra theo owner, không chạy mọi phase |
| [README.md](../README.md) | CỬA VÀO SẢN PHẨM — không bootstrap kỹ thuật |
| [TEST_MATRIX.md](../TEST_MATRIX.md) | CANONICAL — tra mục liên quan |

## Release và vận hành

| Tài liệu | Vai trò / disposition |
|---|---|
| [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) | HƯỚNG DẪN — chỉ đọc khi chạm owner tương ứng |
| [docs/NEW_MACHINE.md](NEW_MACHINE.md) | HƯỚNG DẪN — clone máy mới, `setup.cmd`, các bước `release/release.py`, sổ phát hành |
| [docs/DEVELOPMENT.md](DEVELOPMENT.md) | HƯỚNG DẪN — chỉ đọc khi chạm owner tương ứng |
| [docs/DEV_VM_PLAN.md](DEV_VM_PLAN.md) | DEFERRED — không provision VM từ tài liệu này |
| [release/README.md](../release/README.md) | HƯỚNG DẪN — chỉ đọc khi chạm owner tương ứng |
| [release/licenses/intel-2025.3-provenance.md](../release/licenses/intel-2025.3-provenance.md) | HƯỚNG DẪN — chỉ đọc khi chạm owner tương ứng |

## Release ledger

Mọi bản từ v0.1.6 tới v0.1.35 đều ĐÃ PHÁT HÀNH trên GitHub Releases (kiểm `gh release list` 2026-11-25); ledger là lịch sử, không tự mở lại quyền/task. Bản mới nhất là bản trong AI_STATE. v0.1.22 và v0.1.26 không có ledger riêng (xem checkpoint lưu trữ [AI_STATE 2026-11-25](history/AI_STATE_2026-11-25.md) và lịch sử Git của tag).

| Bản | Ledger | Ghi chú / receipt |
|---|---|---|
| 0.1.35 | [RELEASE_0.1.35](RELEASE_0.1.35.md) | nút Gửi báo lỗi (xem trước rồi mới gửi, kênh Discord; URL nhúng đã che, không trong repo) + che chuỗi trong log báo lỗi; `TEST_RUN/agent-evidence/release-0.1.35/` |
| 0.1.36 | [RELEASE_0.1.36](RELEASE_0.1.36.md) | Sửa CSV/Tạo patch theo báo cáo Owner: chọn hàng loạt chưa dịch/cần xem lại, lý do + cách xử lý từng dòng, Dịch đã chọn không còn im lặng, số câu bỏ qua khớp giữa hai màn + danh sách, xung đột bản dịch có sẵn trong game không còn làm hỏng patch, lỗi hiện tại chỗ kèm Gửi báo lỗi; `TEST_RUN/agent-evidence/release-0.1.36/` |
| 0.1.37 | [RELEASE_0.1.37](RELEASE_0.1.37.md) | Ngôn ngữ thường theo đánh giá UX ngoài: lỗi thiếu bộ dịch/thành phần kèm nút Cài bộ dịch / Sửa tự động, một bộ từ vựng (Tạo bản Việt hóa, Sửa bản dịch, Thư mục game, Nơi lưu bản dịch), đánh số bước 1–4 + nút Tiếp, Tùy chọn nâng cao đóng sẵn, menu Thao tác; `TEST_RUN/agent-evidence/release-0.1.37/` |
| 0.1.38 | [RELEASE_0.1.38](RELEASE_0.1.38.md) | Bản nối tiếp 0.1.37: hiện dung lượng tải, nhãn lý do tiếng Việt cho mọi mã kiểm tra, cảnh báo 'cần chú ý', câu chữ sót sau đổi tên, sửa test font CJK, bảng dependency; `TEST_RUN/agent-evidence/release-0.1.38/` |
| 0.1.39 | [RELEASE_0.1.39](RELEASE_0.1.39.md) | Sửa lỗi 'Sửa tự động'/'Cài bộ dịch' không tải được model (worker chạy offline); `TEST_RUN/agent-evidence/release-0.1.39/` |
| 0.1.40 | [RELEASE_0.1.40](RELEASE_0.1.40.md) | Chạy game thật (2 Ren'Py + 1 Unity) và sửa mọi phát hiện: cỡ chữ không tới worker, khối `nvl clear`, extract nhanh hơn, ghi chú đường CSV, bộ test 1 process sạch; `TEST_RUN/agent-evidence/release-0.1.40/` |
| 0.1.41 | [RELEASE_0.1.41](RELEASE_0.1.41.md) | Chữ tiếng Việt thường trên trang Dịch ảnh và toàn app (đánh giá UX bên ngoài), dòng tiến độ dịch dở, hàng Bộ dịch ở Cài đặt, nhật ký cũ; `TEST_RUN/agent-evidence/release-0.1.41/` |
| 0.1.42 | [RELEASE_0.1.42](RELEASE_0.1.42.md) | Kiểm dấu [ ] / thẻ { } của Ren'Py trước khi ghi vào game (sửa lỗi crash), kiểm lại tệp sinh ra, thống kê câu còn tiếng Anh, "Báo lỗi game" đọc traceback.txt, đường dẫn gói báo lỗi + nút mở thư mục; `TEST_RUN/agent-evidence/release-0.1.42/` |
| 0.1.43 | [RELEASE_0.1.43](RELEASE_0.1.43.md) | Bảng tiếng Việt có sẵn cho chuỗi giao diện chuẩn của Ren'Py (menu, trang lưu, hộp xác nhận…), thống kê chuỗi chuẩn; giải thích các nhóm câu còn tiếng Anh; `TEST_RUN/agent-evidence/release-0.1.43/` |
| 0.1.44 | [RELEASE_0.1.44](RELEASE_0.1.44.md) | Luồng Việt hóa lần đầu (đánh giá UX ngoài): nút chính 'Chọn thư mục game', báo thiếu công cụ Ren'Py ngay, thông báo bằng toast thay hộp thoại, tiến trình một dòng, kết quả gói thấy ngay; `TEST_RUN/agent-evidence/release-0.1.44/` |
| 0.1.45 | [RELEASE_0.1.45](RELEASE_0.1.45.md) | Hoàn thiện luồng Việt hóa lần đầu: không còn 'Sẵn sàng' cạnh cảnh báo thiếu công cụ Ren'Py, nút 'Chỉ xuất để xem', tiến trình dịch 3 pha ('Đã lưu N/N câu'), kiểm bản đóng gói có ảnh; `TEST_RUN/agent-evidence/release-0.1.45/` |
| 0.1.46 | [RELEASE_0.1.46](RELEASE_0.1.46.md) | Phông game thiếu chữ Việt không còn chặn tạo bản Việt hóa (tự dùng DejaVu Sans đi kèm, ghi trong báo cáo); sửa chỗ băm lại cả kho RPA sau mỗi lần đọc (~17 phút → vài giây); `TEST_RUN/agent-evidence/release-0.1.46/` |
| 0.1.47 | [RELEASE_0.1.47](RELEASE_0.1.47.md) | Tám mục của đánh giá UX ngoài trên 0.1.46: trạng thái công cụ Ren'Py đúng ngay khi mở, nút chính luôn thấy ở chân trang, luồng thiếu công cụ, bỏ dấu ✓ sidebar, Expander theo theme, thanh Nhật ký xuống hàng, hộp cài rõ hơn, một nút chính sau khi tạo gói; `TEST_RUN/agent-evidence/release-0.1.47/` |
| 0.1.48 | [RELEASE_0.1.48](RELEASE_0.1.48.md) | Nút 'Tiếp' chỉ hiện cho kết quả của đúng game đang chọn, không đứng cạnh 'Chuẩn bị công cụ'; mỗi màn một nút chính; `TEST_RUN/agent-evidence/release-0.1.48/` |
| 0.1.49 | [RELEASE_0.1.49](RELEASE_0.1.49.md) | Không còn mất bản dịch: xuất để xem ghi ra thư mục riêng; lấy lại text hỏi trước; bản sao có ngày giờ trước mọi lần ghi đè; `TEST_RUN/agent-evidence/release-0.1.49/` |
| 0.1.50 | [RELEASE_0.1.50](RELEASE_0.1.50.md) | Hộp hỏi ghi đè/xóa: nút giữ an toàn là nút nổi bật (Enter, Esc, ×), chữ nút nói rõ việc; `TEST_RUN/agent-evidence/release-0.1.50/` |
| 0.1.51 | [RELEASE_0.1.51](RELEASE_0.1.51.md) | Ren'Py: bản mới thay hẳn bản đang cài (sửa chữ menu không còn bị từ chối); không tạo bản chỉ có chữ giao diện chuẩn; đổi ngôn ngữ đủ chữ; `TEST_RUN/agent-evidence/release-0.1.51/` |
| 0.1.34 | [RELEASE_0.1.34](RELEASE_0.1.34.md) | đếm đơn vị native Ren'Py luôn khớp (dòng đã loại, đối chiếu định danh, lệch → cảnh báo che tên); `TEST_RUN/agent-evidence/release-0.1.34/` |
| 0.1.33 | [RELEASE_0.1.33](RELEASE_0.1.33.md) | an toàn nhật ký cài + khóa HĐH theo game + phục hồi cài dở; `TEST_RUN/agent-evidence/release-0.1.33/` |
| 0.1.32 | [RELEASE_0.1.32](RELEASE_0.1.32.md) | nâng cấp patch một bước + nhật ký cài + phục hồi khi bị ngắt; `TEST_RUN/agent-evidence/release-0.1.32/` |
| 0.1.31 | [RELEASE_0.1.31](RELEASE_0.1.31.md) | nút báo lỗi khi bận + thông báo patch + giải phóng handle; `TEST_RUN/agent-evidence/release-0.1.31/` |
| 0.1.30 | [RELEASE_0.1.30](RELEASE_0.1.30.md) | hoàn thiện khóa/report/preview; `TEST_RUN/agent-evidence/release-0.1.30/` |
| 0.1.29 | [RELEASE_0.1.29](RELEASE_0.1.29.md) | khóa HĐH + audit block Ren'Py + report ẩn danh; `TEST_RUN/agent-evidence/release-0.1.29/` |
| 0.1.28 | [RELEASE_0.1.28](RELEASE_0.1.28.md) | hotfix khóa extract; `TEST_RUN/agent-evidence/release-0.1.28/` |
| 0.1.27 | [RELEASE_0.1.27](RELEASE_0.1.27.md) | cỡ chữ Ren'Py + Unity v22+; `TEST_RUN/agent-evidence/release-0.1.27/` |
| 0.1.26 | — | Không có ledger riêng |
| 0.1.25 | [RELEASE_0.1.25](RELEASE_0.1.25.md) | Ren'Py font replacement tổng quát; `TEST_RUN/agent-evidence/release-0.1.25/` |
| 0.1.24 | [RELEASE_0.1.24](RELEASE_0.1.24.md) | Ren'Py image overlay + Unity TMP adapter; `TEST_RUN/agent-evidence/release-0.1.24/` |
| 0.1.23 | [RELEASE_0.1.23](RELEASE_0.1.23.md) | Ren'Py generated-font payload; `TEST_RUN/agent-evidence/release-0.1.23/` |
| 0.1.22 | — | Không có ledger riêng |
| 0.1.21 | [RELEASE_0.1.21](RELEASE_0.1.21.md) | updater hotfix; `TEST_RUN/agent-evidence/release-0.1.21/` |
| 0.1.20 | [RELEASE_0.1.20](RELEASE_0.1.20.md) | `TEST_RUN/agent-evidence/release-0.1.20/` |
| 0.1.19 | [RELEASE_0.1.19](RELEASE_0.1.19.md) | hotfix cập nhật; `TEST_RUN/agent-evidence/release-0.1.19/` |
| 0.1.18 | [RELEASE_0.1.18](RELEASE_0.1.18.md) |  |
| 0.1.17 | [RELEASE_0.1.17](RELEASE_0.1.17.md) |  |
| 0.1.16 | [RELEASE_0.1.16](RELEASE_0.1.16.md) |  |
| 0.1.15 | [RELEASE_0.1.15](RELEASE_0.1.15.md) |  |
| 0.1.14 | [RELEASE_0.1.14](RELEASE_0.1.14.md) |  |
| 0.1.13 | [RELEASE_0.1.13](RELEASE_0.1.13.md) |  |
| 0.1.12 | [RELEASE_0.1.12](RELEASE_0.1.12.md) |  |
| 0.1.11 | [RELEASE_0.1.11](RELEASE_0.1.11.md) |  |
| 0.1.10 | [RELEASE_0.1.10](RELEASE_0.1.10.md) |  |
| 0.1.9 | [RELEASE_0.1.9](RELEASE_0.1.9.md) |  |
| 0.1.8 | [RELEASE_0.1.8](RELEASE_0.1.8.md) |  |
| 0.1.7 | [RELEASE_0.1.7](RELEASE_0.1.7.md) |  |
| 0.1.6 | [RELEASE_0.1.6](RELEASE_0.1.6.md) |  |
| 0.1.19 (kế hoạch) | [RELEASE_0.1.19_REBASELINE_PLAN](RELEASE_0.1.19_REBASELINE_PLAN.md) | Rebaseline một lần, đã tiêu thụ 2026-11-13 |
| 0.1.7 (sửa cập nhật) | [UPDATE_0.1.7_REPAIR](UPDATE_0.1.7_REPAIR.md) | HISTORY |
| 0.1.17 (candidate cục bộ) | [WORKFLOW_CANDIDATE_2026-11-09](WORKFLOW_CANDIDATE_2026-11-09.md) | HISTORY — đã vào các bản sau |

## UI và UX

| Tài liệu | Vai trò / disposition |
|---|---|
| [docs/APP_JOURNAL.md](APP_JOURNAL.md) | TOPIC CONTRACT/HISTORY — không task đang mở; current contracts/Owner ưu tiên |
| [docs/AUTOMATIC_IMAGES.md](AUTOMATIC_IMAGES.md) | TOPIC CONTRACT/HISTORY — không task đang mở; current contracts/Owner ưu tiên |
| [docs/POST_0.1.11_UX_REMEDIATION.md](POST_0.1.11_UX_REMEDIATION.md) | ROUTER — summary hiện hành + snapshot lịch sử |
| [docs/SETTINGS_PLAN.md](SETTINGS_PLAN.md) | TOPIC CONTRACT/HISTORY — không task đang mở; current contracts/Owner ưu tiên |
| [docs/UPDATE_UI.md](UPDATE_UI.md) | ROUTER — summary hiện hành + snapshot lịch sử |

## RenPy và extraction

| Tài liệu | Vai trò / disposition |
|---|---|
| [docs/RENPY_EXTRACTOR_COMPLETENESS_AUDIT.md](RENPY_EXTRACTOR_COMPLETENESS_AUDIT.md) | HƯỚNG DẪN — chỉ đọc khi chạm owner tương ứng |
| [docs/RENPY_FINAL_ACCEPTANCE_20261022.md](RENPY_FINAL_ACCEPTANCE_20261022.md) | ROUTER — summary hiện hành + snapshot lịch sử |
| [docs/RENPY_FONT_COMPATIBILITY_PROPOSAL_20261022.md](RENPY_FONT_COMPATIBILITY_PROPOSAL_20261022.md) | HƯỚNG DẪN — chỉ đọc khi chạm owner tương ứng |
| [docs/RENPY_MULTILINE_DYNAMIC_20261022.md](RENPY_MULTILINE_DYNAMIC_20261022.md) | HƯỚNG DẪN — chỉ đọc khi chạm owner tương ứng |
| [docs/RENPY_REMEDIATION_20261021.md](RENPY_REMEDIATION_20261021.md) | HƯỚNG DẪN — chỉ đọc khi chạm owner tương ứng |

## Translation và đánh giá

| Tài liệu | Vai trò / disposition |
|---|---|
| [docs/QWEN_RESOURCE_READINESS.md](QWEN_RESOURCE_READINESS.md) | TRA CỨU — product translation memory/evaluation; research paused, không agent memory |
| [docs/TRANSLATION_APPROVED_MEMORY_ENTRYPOINT.md](TRANSLATION_APPROVED_MEMORY_ENTRYPOINT.md) | TRA CỨU — product translation memory/evaluation; research paused, không agent memory |
| [docs/TRANSLATION_APPROVED_MEMORY_SCOPE.md](TRANSLATION_APPROVED_MEMORY_SCOPE.md) | TRA CỨU — product translation memory/evaluation; research paused, không agent memory |
| [docs/TRANSLATION_CANDIDATE_FEASIBILITY.md](TRANSLATION_CANDIDATE_FEASIBILITY.md) | TRA CỨU — product translation memory/evaluation; research paused, không agent memory |
| [docs/TRANSLATION_DELIVERY_20261021.md](TRANSLATION_DELIVERY_20261021.md) | TRA CỨU — product translation memory/evaluation; research paused, không agent memory |
| [docs/TRANSLATION_QUALITY_PLAN.md](TRANSLATION_QUALITY_PLAN.md) | ROUTER — summary hiện hành + snapshot lịch sử |
| [docs/TRANSLATION_SEMANTIC_ACCEPTANCE.md](TRANSLATION_SEMANTIC_ACCEPTANCE.md) | TRA CỨU — product translation memory/evaluation; research paused, không agent memory |
| [docs/TRANSLATION_SEMANTIC_CAMPAIGN_20261021.md](TRANSLATION_SEMANTIC_CAMPAIGN_20261021.md) | TRA CỨU — product translation memory/evaluation; research paused, không agent memory |
| [docs/TRANSLATION_TRAINING_PILOT_PROPOSAL.md](TRANSLATION_TRAINING_PILOT_PROPOSAL.md) | TRA CỨU — product translation memory/evaluation; research paused, không agent memory |
| [evaluation/translation_owner_approval_v1/README.md](../evaluation/translation_owner_approval_v1/README.md) | TRA CỨU — product translation memory/evaluation; research paused, không agent memory |
| [evaluation/translation_owner_review_v1/REVIEW.md](../evaluation/translation_owner_review_v1/REVIEW.md) | TRA CỨU — product translation memory/evaluation; research paused, không agent memory |
| [evaluation/translation_quality_goal_v1/README.md](../evaluation/translation_quality_goal_v1/README.md) | TRA CỨU — product translation memory/evaluation; research paused, không agent memory |
| [evaluation/translation_quality_goal_v1/SEMANTIC_DECISION.md](../evaluation/translation_quality_goal_v1/SEMANTIC_DECISION.md) | TRA CỨU — product translation memory/evaluation; research paused, không agent memory |
| [evaluation/translation_silver_packet_v1/README.md](../evaluation/translation_silver_packet_v1/README.md) | TRA CỨU — product translation memory/evaluation; research paused, không agent memory |

## Planning cục bộ

| Tài liệu | Vai trò / disposition |
|---|---|
| [.claude/skills/vntext-planning/SKILL.md](../.claude/skills/vntext-planning/SKILL.md) | ON DEMAND — spec/ticket/triage khi Owner yêu cầu; không runtime authority |
| [docs/agents/domain.md](agents/domain.md) | ON DEMAND — spec/ticket/triage khi Owner yêu cầu; không runtime authority |
| [docs/agents/issue-tracker.md](agents/issue-tracker.md) | ON DEMAND — spec/ticket/triage khi Owner yêu cầu; không runtime authority |
| [docs/agents/triage-labels.md](agents/triage-labels.md) | ON DEMAND — spec/ticket/triage khi Owner yêu cầu; không runtime authority |

## Hướng dẫn chuyên biệt

| Tài liệu | Vai trò / disposition |
|---|---|
| [tests/README.md](../tests/README.md) | HƯỚNG DẪN — chỉ đọc khi chạm owner tương ứng |
| [wpf_app/README.md](../wpf_app/README.md) | HƯỚNG DẪN — chỉ đọc khi chạm owner tương ứng |

## Snapshot lịch sử đã tách

Chỉ đọc theo câu hỏi/task ID. Nội dung evidence của snapshot giữ nguyên; ba relative link của translation history đã rebase theo vị trí mới. SHA trong bảng là Git blob gốc tại origin/commit, không phải hash file sau sửa link điều hướng. Không dùng một raw snapshot làm bootstrap/authority hiện tại. Origin và commit đủ để tìm lại lịch sử Git, không cần giữ binary/game/cache.

| Origin / topic | Snapshot | Original Git-blob bytes SHA256 |
|---|---|---|
| `docs/UPDATE_UI.md` @ `b7e842419bef` | [docs/history/UPDATE_UI.md](history/UPDATE_UI.md) | `11361a440c972cc20d6b0b96d395a90cdeafe9311aafc60ac756fe913825ce43` |
| `docs/TRANSLATION_QUALITY_PLAN.md` @ `b7e842419bef` | [docs/history/TRANSLATION_QUALITY_PLAN.md](history/TRANSLATION_QUALITY_PLAN.md) | `aa557f60e683e8f8ca199a9f7db44ed5262e2cd329b9deacdc53e724d60bb27f` |
| `docs/RENPY_FINAL_ACCEPTANCE_20261022.md` @ `b7e842419bef` | [docs/history/RENPY_FINAL_ACCEPTANCE_20261022.md](history/RENPY_FINAL_ACCEPTANCE_20261022.md) | `d5abe7f04d0d39d6f73df10dce3fa6207f515bb14653e1bde1616f7bbe5cd2e8` |
| `docs/POST_0.1.11_UX_REMEDIATION.md` @ `b7e842419bef` | [docs/history/POST_0.1.11_UX_REMEDIATION.md](history/POST_0.1.11_UX_REMEDIATION.md) | `766a93b9c033e9b623afe682d0b7fab5bd8fc9b32f480acc757307273bfdda26` |
| `TEST_MATRIX.md` @ `b7e842419bef` | [docs/history/TEST_MATRIX.md](history/TEST_MATRIX.md) | `8bb010300480cdbe648b5b63d783b4b44a015b867e24d191047afcad94ccd059` |
| `AI_STATE.md` @ `a7bd48b` (checkpoint 0.1.21–0.1.26, tên game đã ẩn danh) | [docs/history/AI_STATE_2026-11-25.md](history/AI_STATE_2026-11-25.md) | — (không còn byte-identical vì đã ẩn danh) |
| `docs/WORKFLOW.md` @ `a7bd48b` (mục bridge Codex) | [docs/history/WORKFLOW_codex_bridge.md](history/WORKFLOW_codex_bridge.md) | — (đoạn trích nguyên văn) |

## Duy trì bản đồ

Khi thêm/đổi disposition tài liệu, cập nhật đúng hàng này và con trỏ task hiện hành; không thêm một tracker/summary thứ hai. Landing page giữ kết quả/contract còn hiệu lực và đường dẫn archive; archive bất biến, không làm mới chữ pending/current cũ. Lịch sử chưa tách vẫn tra theo heading/câu hỏi; không nhập toàn bộ vào session.

## Audit 2026-11-11 (đã triển khai R01–R12)

- [R01-R12 implementation ledger](audit-2026-11-11-implementation.md), [original review](audit-2026-11-11.html).
- Contracts: [retention/budgets](contracts/artifact-retention.md), [epoch authority/history](contracts/registry-epoch.md), [DEV/game validation](contracts/dev-validation.md). Origin SHAs retained in each topic; CONTRACTS keeps compatibility section anchors.
- WORKFLOW routes bounded operations to workflows/ by owner. No historical task resumes through a router.
- [Platform dependency locks](../requirements/locks/README.md), [public gate runner](../tests/tools/audit_gates.py), [MT finite corpus](../tests/golden/mt-quality/corpus.json).
