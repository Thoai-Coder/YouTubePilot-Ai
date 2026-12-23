# Tiếp quản — audit và gia cố Phase 2, 23/12/2026

## 1. Kết luận

- **Project Audit: đã thực hiện**, trên mã nguồn và dữ liệu hiện có, không dựng lại.
- **Phase 2: implemented + offline tested; chưa accepted nội dung thực tế.**
- **Phase 3: pending**, chưa triển khai vượt cổng nghiệm thu Phase 2.
- Không gọi Gemini/TTS thật, không tự approve claim, script hoặc quyền xuất bản.

Đây là kết quả đợt tiếp quản sau các cập nhật đã có trong
`/home/me/Projects/YouTubePilot-AI/docs/PROJECT_AUDIT_2026-12-23.md`.
Các con số trong báo cáo trước là lịch sử, không thay thế kết quả dưới đây.

## 2. Audit cấu trúc, môi trường và phạm vi hoạt động

Root: `/home/me/Projects/YouTubePilot-AI`.

- Python 3.12.16 trong `.venv`; FFmpeg/FFprobe 8.1.4; SQLite 3.51.2.
- Requirements: python-dotenv, pydantic, pydantic-settings, httpx, loguru, rich,
  pytest, google-genai. Không thêm thư viện; `pip check` PASS. Versions chưa pin.
- Kiểm kê source theo module/class/function; kiểm tra cú pháp 136 file Python.
- CLI đã có `research`, `verify` và `script`, không tạo một CLI thay thế.
- Phase 2 đã có `Phase2Pipeline`, concrete executors, manual claim review,
  script generator/import và hợp đồng handoff có approval riêng.
- `providers/tts.py`, `engines/voice.py`, media/subtitle/video/thumbnail/quality/
  publisher, scheduler/master pipeline và Telegram bot vẫn là file trống.
  Không coi các tên file này là chức năng đã triển khai.
- Không sử dụng Git, frontend, Docker hoặc stack mới. Không đọc/in giá trị secret.

Database có schema topics/videos/pipeline_jobs/api_usage, số hàng 0/0/0/13.
Research hiện lưu trên filesystem, chưa có job/video end-to-end trong database.
`quick_check` trả `ok`; không có foreign key violation; journal mode là WAL.
Connection module bật foreign keys và quản lý commit/rollback.

## 3. Baseline và kết quả kiểm thử

| Kiểm tra | Kết quả xác nhận |
| --- | --- |
| Mốc bàn giao | 1120 PASS |
| Baseline thực tế trước sửa đợt tiếp quản | 1159 PASS, 24,88 giây |
| Test tập trung persistence + engine liên quan | 156 PASS, exit 0 |
| Phase 2 acceptance + stage execution + workflow | 44 PASS, exit 0 |
| Full regression sau sửa | **1264 PASS, 30,21 giây, exit 0** |
| Chạy lại qua shell wrapper sau cập nhật tài liệu | **1264 PASS, 24,76 giây, exit 0** |
| Cú pháp source/test/tool | 136 file PASS |
| Checkpoint content và dependency validation | **23/23 PASS** |
| Report validation, safety policy, stale config | PASS |
| CLI help và verify dry-run | PASS |
| CLI verify resume thật, không cấp quyền API | PASS, exit 0 |
| Protected files + database schema/counts + API usage | Không thay đổi |
| Dependency compatibility (`pip check`) | PASS |

Các tập test có giao nhau với full regression, **không cộng dồn** thành số test mới.
Đợt này bổ sung 105 test: persistence 87, JSON authoring 10, legacy tools 8.
Không xóa test hoặc thêm skip để đạt PASS. Test thao tác trên storage tạm/bản sao.

Acceptance offline đã thực thi:

- Tạo mới cả 7 stage sau research, không chỉ reuse checkpoint.
- Chuỗi từ research-only tới report qua engine/validator thật, thay provider bằng
  mock; giữ publication approval ở false.
- Failure/retry/resume, dry-run, API permission guard và cạnh tranh thao tác.
- Manual review lưu tiến độ từng phần, không approve toàn bộ dữ liệu gốc.
- Generator chỉ nhận tập approved claims; resume không gọi lại mock API.
- Kịch bản fixture UTF-8 tiếng Việt, kiểm tra độ dài, provenance, metadata,
  narration, approval từng section và phát hiện dữ liệu bị thay đổi.

Đó là kiểm thử kỹ thuật, không phải nghiệm thu chất lượng phim tài liệu tiếng Việt.

## 4. Gia cố đã hoàn thành

### Lưu checkpoint trực tiếp và các công cụ cũ

Research từng dùng `replace()` nên có thể ghi đè file hiện hữu. Evidence/mapping
và một số tool kiểm tra tồn tại trước khi `replace()` nhưng vẫn có race giữa hai
writer. Assessment đã dùng hard link nhưng chưa thống nhất flush/fsync.

Thêm `save_engine_checkpoint()` dùng lại `CheckpointInspector` để chọn đường dẫn
và `AtomicCheckpointWriter` để publish:

- Research ID phải là chính xác 32 ký tự hex thường; batch là positive integer,
  không nhận boolean, chuỗi, khoảng trắng hoặc path traversal.
- Từ chối target hiện hữu, kể cả checkpoint hỏng hoặc dangling symlink.
- Từ chối parent symlink đã có tại thời điểm kiểm tra.
- Publish bằng hard link từ file tạm riêng, không replace target khi cạnh tranh.
- UTF-8 JSON, từ chối NaN/Infinity; flush/fsync file và directory theo writer cũ.
- Lỗi trước publish dọn file tạm và có thể thử lại. Nếu directory fsync lỗi sau
  publish, giữ nguyên checkpoint đã tạo; lần tiếp theo phải validate/reuse thay vì
  tự xóa hoặc ghi đè.

Persistence boundary kiểm tra identity/filesystem/serialization, **không thay thế**
content/dependency validator. Storage phải thuộc môi trường filesystem tin cậy;
kiểm tra đường dẫn không phải sandbox chống người khác đổi directory đồng thời.

Tool normalization bỏ research ID hardcode trong logic, yêu cầu `--research-id`;
chỉ gọi AI khi checkpoint thiếu và có `--allow-api`. Checkpoint invalid/stale bị
chặn, checkpoint valid được giữ nguyên. Quality/assessment-input tools dùng writer
chung khi cần tạo file mới. CLI thống nhất vẫn là đường vận hành được khuyến nghị.

### JSON authoring

Review, cached script, imported draft và phản hồi LLM dùng chung strict JSON
decoder hiện có: reject duplicate keys, NaN/Infinity và top-level không là object.
Test xác nhận input mơ hồ không được publish và không làm thay đổi bundle đã lưu.

## 5. File tạo mới trong đợt này

- `/home/me/Projects/YouTubePilot-AI/engines/engine_checkpoint_store.py`
- `/home/me/Projects/YouTubePilot-AI/tests/test_phase2_persistence.py`
- `/home/me/Projects/YouTubePilot-AI/tests/test_authoring_json.py`
- `/home/me/Projects/YouTubePilot-AI/tests/test_legacy_checkpoint_tools.py`
- `/home/me/Projects/YouTubePilot-AI/docs/PROJECT_HANDOVER_AUDIT_2026-12-23.md`

## 6. File chỉnh sửa trong đợt này

- `/home/me/Projects/YouTubePilot-AI/engines/research.py`
- `/home/me/Projects/YouTubePilot-AI/engines/evidence.py`
- `/home/me/Projects/YouTubePilot-AI/engines/evidence_mapping.py`
- `/home/me/Projects/YouTubePilot-AI/engines/assessment.py`
- `/home/me/Projects/YouTubePilot-AI/engines/phase2_author.py`
- `/home/me/Projects/YouTubePilot-AI/tools/check_normalization.py`
- `/home/me/Projects/YouTubePilot-AI/tools/check_source_quality.py`
- `/home/me/Projects/YouTubePilot-AI/tools/check_assessment_input.py`
- `/home/me/Projects/YouTubePilot-AI/README.md`
- `/home/me/Projects/YouTubePilot-AI/docs/PROJECT_AUDIT_2026-12-23.md`

Không thay SQLite schema, checkpoint/report schema, requirements, cấu hình hoặc
`.env`. Source quality và assessment input engines đã backup dự phòng nhưng không
chỉnh sửa. Không đổi script vận hành trong Downloads.

## 7. Backup và bằng chứng chạy thực tế

Backup trước sửa source, có manifest SHA256 đã đối chiếu:

`/home/me/Projects/YouTubePilot-AI/backups/handover_immutability_20261223T091108_779853Z/`

Backup trước cập nhật README/báo cáo cũ:

`/home/me/Projects/YouTubePilot-AI/backups/handover_report_20261223T0945Z/`

Backup báo cáo trước bổ sung kết quả shell wrapper cuối:

`/home/me/Projects/YouTubePilot-AI/backups/handover_closeout_20261223T095358_646147Z/`

Full audit (before/after snapshots, summary, regression/checkpoints/report/CLI):

`/home/me/Projects/YouTubePilot-AI/logs/audit_20261223T093737_035338Z/`

Chạy lại chính shell wrapper sau cập nhật tài liệu: syntax 136 file, regression,
23/23 checkpoint, report, CLI help/dry-run và bảo toàn dữ liệu/usage đều PASS,
summary exit code 0. Kết quả này không thay thế nghiệm thu nội dung:

`/home/me/Projects/YouTubePilot-AI/logs/audit_20261223T094750_180546Z/`

Bằng chứng bổ sung: test nhóm, pip check, resume CLI, review gate, inventory,
source diff so với backup và đối chiếu initial-to-final:

`/home/me/Projects/YouTubePilot-AI/logs/handover_20261223T0945Z/`

Terminal shell integration đôi lúc không trả stdout/exit status đáng tin cậy.
Kết quả ở trên dựa vào file log, summary có exit code và marker hoàn tất đã đọc
lại; không coi thông báo tool thành công là bằng chứng test đã chạy xong.

## 8. Dữ liệu thực và API usage

Research `d9abcfa942754eadba2f0cee88dacd31`: 17 claims, 4 batches, 106 source
records, 23 checkpoint valid. Không suy diễn đó là 106 tài liệu độc lập đã xác minh.

SHA256 report gốc vẫn là:

`3ed44b0613cac853cac63001e7d3a80d6274a45ef573d747fc0ce4e94e77badb`

Phiếu review đã có từ trước đợt này: **4 `approve`, 13 `pending`, 0 `exclude`**.
Không thay đổi phiếu; cổng authoring chặn đúng với “Còn 13 nhận định chưa duyệt”.
Các quyết định tồn tại trên đĩa không phải bằng chứng audit đã tự đọc/kiểm chứng
nguồn. Chưa có `script.json` hay `script_approval.json` trong storage gốc.

**API request phát sinh: 0.** Gemini vẫn có 13 requests; input 57925, output 26614,
thinking 29376, total 113915. Tất cả `cost_usd` vẫn NULL/Unknown, không ghi 0 USD.
Đối chiếu toàn bộ hàng usage, không chỉ tổng số. Không mua dịch vụ/subscription.

## 9. Giới hạn và cổng nghiệm thu còn thiếu

- Người có thẩm quyền cần đối chiếu nguồn, duyệt/loại 13 claim còn pending.
- Cần draft thực tế tiếng Việt 6–15 phút được duyệt từng đoạn; fixture lặp câu chỉ
  thử tính đúng của hợp đồng, không chứng minh chất lượng nội dung.
- Ước tính 160 whitespace tokens/phút, sai số mục tiêu ±15%, không đo thời lượng
  giọng đọc tiếng Việt. Chưa có audio để xác nhận thời lượng thực.
- Claim IDs và hash không chứng minh lời văn không thêm dữ kiện. Approval từng
  section là xác nhận của người duyệt, không phải độc lập fact-check bằng máy.
- Approval local dựa vào quyền ghi filesystem và reviewer tin cậy, không phải chữ
  ký số/RBAC. Không có quyền xuất bản tự động.
- Audit chặn socket Internet trong Python child trực tiếp, không sandbox mọi
  subprocess/executable bên ngoài. Không được thay mock bằng provider thật.
- Không nghiệm thu TTS provider, quyền thương mại hoặc sản xuất 24/7.

## 10. Roadmap và công việc tiếp theo

1. Phase 0–1: nền tảng hiện hữu hoạt động; không viết lại.
2. Phase 2: đã gia cố và kiểm thử offline; còn nghiệm thu nội dung thực.
3. Dùng CLI `script review` hoàn tất quyết định; tạo draft bằng `script import`
   offline hoặc chỉ dùng Gemini sau khi được cho phép; duyệt từng đoạn bằng
   `script approve`, xác nhận bằng `script check`.
4. Sau khi Phase 2 được chấp nhận, tiếp tục Voice Engine offline: TTS interface +
   mock, chunking, manifest, audio processing/validation, cache/resume, usage và
   CLI. Tái sử dụng `load_approved_script()` làm cổng input, không nhận narration
   rời để bỏ qua approval. Chỉ tích hợp TTS thật khi chủ dự án chọn provider.
5. Phase 4–10 vẫn pending, không bắt đầu VPS hoặc public upload sớm.

Audit có thể chạy lại bằng một lệnh, không cần cài lại hoặc sao chép code:

```bash
bash /home/me/Projects/YouTubePilot-AI/tools/audit_phase2.sh \
  --research-id d9abcfa942754eadba2f0cee88dacd31
```