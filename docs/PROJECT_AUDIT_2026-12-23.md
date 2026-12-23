# Project audit & Phase 2 — 23/12/2026

> Báo cáo lịch sử của đợt cập nhật trước. Kết quả tiếp quản mới nhất nằm tại
> `/home/me/Projects/YouTubePilot-AI/docs/PROJECT_HANDOVER_AUDIT_2026-12-23.md`:
> 1264 tests PASS, 23/23 checkpoint PASS; phiếu review hiện có 4 approve / 13 pending,
> chưa có script được nghiệm thu. Không dùng các số test/trạng thái review lịch sử
> dưới đây làm trạng thái hiện tại.

## Phạm vi và cách kiểm tra

Dự án: `/home/me/Projects/YouTubePilot-AI`.
Kiểm kê cây source, đọc requirements/config/database/CLI và đường đi Phase 2;
chạy regression, validator trên dữ liệu thực, kiểm thử thực thi trên bản sao tạm.
Không gọi API thật, không dùng Git, không sửa `.env`, không migrate database.
Đây không phải tuyên bố đã review thủ công từng dòng của hơn 1.000 test.

## Trạng thái audit ban đầu

- Python 3.12.16; FFmpeg/FFprobe 8.1.4; SQLite 3.51.2.
- Requirements hiện có: python-dotenv, pydantic, pydantic-settings, httpx, loguru,
  rich, pytest, google-genai. Không thêm dependency; chưa pin versions.
- Regression ban đầu: **1123 PASS**, exit 0. Mốc bàn giao 1120 không bị suy giảm.
- 23/23 checkpoint VALID, 17 claims, 4 batches, 106 source records.
- Database có topics/videos/pipeline_jobs/api_usage; counts lần lượt 0/0/0/13.
  Database chưa phản ánh job/video end-to-end, dù nghiên cứu đã có trên filesystem.
- Usage: 13 requests; input 57925, output 26614, thinking 29376, total 113915.
  `cost_usd` là NULL. Không đánh đồng tổng token với input+output vì có thinking.
- WAL được kiểm tra trong audit; connection module bật foreign keys và transaction.
- Report gốc giữ SHA256
  `3ed44b0613cac853cac63001e7d3a80d6274a45ef573d747fc0ce4e94e77badb`.

## Chức năng thực sự có / chưa có

### Có triển khai và kiểm thử

Research/Gemini abstraction, normalization, evidence, mapping, source quality,
assessment input/assessment, verification report, safety policy, checkpoint writer,
inspector/validators, planner/base executor, concrete stage registry, claim review,
script drafting. Sau đợt này có orchestrator tái sử dụng và CLI thống nhất hoạt động.

### Chưa có chức năng hoạt động

Voice/TTS, media provider/engine, subtitle, video rendering engine, thumbnail,
quality engine, publisher, scheduler, master pipeline và Telegram bot hiện là các
file trống. FFmpeg render mẫu có sẵn không đồng nghĩa với Video Engine hoàn chỉnh.
Không đánh dấu Phase 3–10 implemented chỉ vì tồn tại tên file/thư mục.

## Các lỗi/khoảng trống đã khắc phục

1. CLI chính thiếu import verification: `main.py --help` đã tái hiện `NameError`,
   mặc dù 1123 test PASS. Bổ sung import và test subprocess.
2. Công cụ checkpoint trước đây chỉ gọi content validator research/normalization
   nhưng in trạng thái PASS tổng quát. Nay dùng planner/report validator để kiểm
   tra toàn bộ chuỗi đến report.
3. Concrete executor trước đây chủ yếu được test reuse hoặc mapping. Nay kiểm thử
   tạo mới cả 7 stage sau research, resume không ghi đè; chạy chuỗi từ research-only
   qua engine thật, chỉ thay external provider bằng mock.
4. Orchestration bị gắn trong script vận hành. Thêm `Phase2Pipeline` dùng lại
   planner/executor hiện có và CLI `verify run`/dry-run/allow-api.
5. Metadata script lưu lại chưa đối chiếu approved_claims/estimated_seconds.
   Bổ sung kiểm tra và Pydantic handoff model, reject duplicate JSON keys/unsafe
   flags, đối chiếu report/review/narration và duration target.
6. ID claim hợp lệ không bảo đảm lời văn không bịa thêm. Thêm approval từng đoạn,
   người duyệt + ghi chú; lưu riêng và gắn hash. Không gọi đó là xác minh độc lập
   bằng thuật toán. Approval không thay đổi report gốc hoặc quyền xuất bản.
7. Narration từng được ghi trực tiếp vào đích: nay publish atomic, no-overwrite,
   cleanup khi lỗi, resume từ script đã lưu mà không gọi lại provider.
8. Chặn ghi đồng thời trong các đường write mới bằng advisory lock storage;
   thêm test bị chặn trước khi truy cập API. Legacy tool không dùng lock vẫn cần
   chạy độc quyền, không coi advisory lock là bảo mật filesystem.
9. `research` CLI yêu cầu `--allow-api` rõ ràng, giống script generation.
10. Thêm audit offline lặp lại được, log/summary riêng và đối chiếu dữ liệu/usage
    trước-sau; chặn network socket trong tiến trình Python chạy trực tiếp.

## Backup trước chỉnh sửa

`/home/me/Projects/YouTubePilot-AI/backups/phase2_acceptance_20261223_122635/`

Có manifest SHA256 và bản gốc của main.py, phase2_author.py, phase2_stages.py,
cli/authoring.py, cli/verification.py, tools/ytp_phase2.py,
tools/check_verification_checkpoints.py, README.md. Một số file backup không phải
file đã sửa; chúng được lưu dự phòng trước khi chọn phạm vi thay đổi.
Không backup `.env`, không sao chép secret.

## File thay đổi và hợp đồng

Tạo mới:

- `/home/me/Projects/YouTubePilot-AI/core/operation_lock.py`
- `/home/me/Projects/YouTubePilot-AI/engines/phase2_pipeline.py`
- `/home/me/Projects/YouTubePilot-AI/engines/script_contract.py`
- `/home/me/Projects/YouTubePilot-AI/tests/test_phase2_acceptance.py`
- `/home/me/Projects/YouTubePilot-AI/tests/test_offline_audit.py`
- `/home/me/Projects/YouTubePilot-AI/tools/audit_offline.py`
- `/home/me/Projects/YouTubePilot-AI/tools/audit_phase2.sh`
- `/home/me/Projects/YouTubePilot-AI/docs/PROJECT_AUDIT_2026-12-23.md`

Sửa:

- `/home/me/Projects/YouTubePilot-AI/main.py`
- `/home/me/Projects/YouTubePilot-AI/cli/authoring.py`
- `/home/me/Projects/YouTubePilot-AI/cli/verification.py`
- `/home/me/Projects/YouTubePilot-AI/engines/phase2_author.py`
- `/home/me/Projects/YouTubePilot-AI/tools/ytp_phase2.py`
- `/home/me/Projects/YouTubePilot-AI/tools/check_verification_checkpoints.py`
- `/home/me/Projects/YouTubePilot-AI/README.md`

Không đổi schema SQLite, report/checkpoint cũ, requirements hoặc cấu hình.
Script JSON giữ layout cũ; thêm hợp đồng kiểm tra kiểu dữ liệu/provenance.
File mới `script_approval.json` schema 1.0 nằm cùng script/narration, dùng cho cổng
đầu vào Voice trong tương lai. Không có file approval nào được tạo cho dữ liệu gốc.

## Kết quả kiểm tra và giới hạn nghiệm thu

Kết quả kiểm tra cuối được ghi trong `logs/audit_<timestamp>/summary.json` và các
log regression/checkpoints/report/cli. Không dựa riêng vào code đã viết.

- Lượt offline đã xác nhận 1154 PASS trước đợt bổ sung test safety flag cuối.
- Validator thực: 23/23 PASS, immutability, safety policy, stale configuration PASS.
- Planner integration thực: 16/16 PASS.
- Bài acceptance bao gồm unit/error/invalid input, fresh checkpoints, full mock
  pipeline, fail-closed API, retry/resume, partial manual review, draft rejection,
  metadata/provenance tampering, atomic narration recovery và concurrent guard.
- Không có integration TTS thật hoặc script Gemini thật được gọi trong đợt này.

**Phase 2: implemented + offline tested; chưa accepted nội dung thực tế.**
17 claims vẫn cần manual review. Chưa có script tiếng Việt thực tế 6–15 phút được
người duyệt chấp nhận. Fixture lời dẫn chỉ thử encoding/độ dài/provenance, không
phải mẫu phim tài liệu đủ chất lượng để xuất bản. Ước tính 160 whitespace tokens
phút không thay thế thời lượng audio thực và chưa có language detection tự động.

Approval local dựa trên quyền filesystem và trung thực của reviewer, không phải
chữ ký số hay hệ thống phân quyền. Không tự đọc nguồn gốc hoặc xác thực nội dung
trên Internet; grounding không được coi là độc lập kiểm chứng.

**Phase 3: pending, chưa triển khai.** Theo thứ tự bàn giao, không vượt cổng nghiệm
thu Phase 2 bằng cách tự approve dữ liệu. TTS provider thương mại chưa được chọn.

## Công việc tiếp theo

1. Người có thẩm quyền đối chiếu nguồn và duyệt/loại từng claim thực tế qua CLI.
2. Nhập draft offline hoặc cho phép Gemini tạo draft sau duyệt claim.
3. Duyệt nội dung từng đoạn tiếng Việt; chạy `script check` để xác nhận handoff.
4. Khi Phase 2 được chấp nhận, triển khai Voice Engine offline trước: provider
   interface + mock, chunking, manifest, FFmpeg processing/validation, cache,
   checkpoint/resume, usage tracking và CLI. Chưa gọi TTS thương mại.
5. Chỉ sau đó tiếp tục Media/Subtitle/Video/QC/Automation/Publisher/Deployment.

Script installer Downloads nhúng phiên bản cũ sẽ dừng khi source khác bản nhúng.
Không chạy để rollback đợt này. Dùng lệnh audit mới trong README và CLI hiện tại.