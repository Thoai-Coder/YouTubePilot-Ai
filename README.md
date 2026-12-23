# YouTubePilot AI

Hệ thống sản xuất video YouTube đang phát triển, Python 3.12, CLI, SQLite và
provider abstraction. Thư mục dự án hiện tại:
`/home/me/Projects/YouTubePilot-AI`.

## Trạng thái đã kiểm tra

- Phase 0–1: nền tảng hiện có; Python, FFmpeg, database và regression hoạt động.
- Phase 2: implemented, đã bổ sung kiểm thử offline end-to-end; **chưa được nghiệm
  thu nội dung thực tế**. Không tự approve claim, kịch bản hoặc xuất bản.
- Phase 3–10: chưa triển khai chức năng. Các file voice/media/video/... trống là
  chỗ dành sẵn, không phải engine hoạt động.

Đọc báo cáo chi tiết tại
`/home/me/Projects/YouTubePilot-AI/docs/PROJECT_AUDIT_2026-12-23.md`.

Kết quả tiếp quản mới nhất:
`/home/me/Projects/YouTubePilot-AI/docs/PROJECT_HANDOVER_AUDIT_2026-12-23.md`.
Full regression **1264 PASS**, checkpoint **23/23 PASS**, API request phát sinh **0**.
Phiếu review thực tế giữ nguyên 4 `approve` / 13 `pending`; chưa có script được duyệt.

## Audit offline bằng một lệnh

```bash
bash /home/me/Projects/YouTubePilot-AI/tools/audit_phase2.sh \
  --research-id d9abcfa942754eadba2f0cee88dacd31
```

Chạy kiểm tra cú pháp, toàn bộ pytest, validator checkpoint/report và CLI dry-run;
đối chiếu hash, kích thước, mtime của dữ liệu nghiên cứu/verification/script,
schema/count database và toàn bộ hàng API usage. Dừng khi kiểm thử lỗi, không sửa
chữa hay tự duyệt dữ liệu. Log lưu riêng mỗi lần dưới
`/home/me/Projects/YouTubePilot-AI/logs/audit_<UTC timestamp>/`.

Audit chặn socket Internet trong các tiến trình Python được chạy trực tiếp.
Đây không phải sandbox cho mọi chương trình bên ngoài; các subprocess trong test
phải tiếp tục chỉ dùng provider mock. Không chạy cùng lúc với job ghi dữ liệu,
vì mọi thay đổi trong thời gian audit đều bị báo lỗi.

## CLI thống nhất

```bash
/home/me/Projects/YouTubePilot-AI/.venv/bin/python /home/me/Projects/YouTubePilot-AI/main.py --help
```

Kiểm tra kế hoạch, không gọi engine:

```bash
/home/me/Projects/YouTubePilot-AI/.venv/bin/python /home/me/Projects/YouTubePilot-AI/main.py \
  verify run --research-id d9abcfa942754eadba2f0cee88dacd31 --dry-run
```

Bỏ `--dry-run` để resume/tạo checkpoint thiếu. Mặc định API bị cấm; nếu thiếu bước
cần AI, kế hoạch bị chặn. Chỉ thêm `--allow-api` khi chủ dự án cho phép chi phí.
Lệnh `research` và `script generate` cũng yêu cầu `--allow-api` rõ ràng.
Checkpoint hỏng/stale không được tự ghi đè. Cần điều tra riêng trước khi chạy tiếp.

Duyệt claim trên terminal:

```bash
/home/me/Projects/YouTubePilot-AI/.venv/bin/python /home/me/Projects/YouTubePilot-AI/main.py \
  script review --research-id d9abcfa942754eadba2f0cee88dacd31
```

Sau khi người duyệt hoàn tất từng quyết định, dùng `script import --research-id
<id> --file <absolute-draft-path>` để nhập JSON offline; hoặc `script generate
--research-id <id> --allow-api` để tạo draft có tính phí. Các giá trị trong ngoặc
nhọn ở mô tả là đối số do người vận hành cung cấp, không phải file có sẵn.

Claim review chỉ cho phép tập dữ kiện đầu vào. **Gắn claim ID hợp lệ không chứng
minh đoạn văn LLM không thêm dữ kiện.** Bản thảo phải được duyệt lại từng đoạn:
`script approve --script <absolute-script-path> --reviewer <name>`.
Lệnh này hiển thị lời dẫn và claim đã duyệt, yêu cầu xác nhận + ghi chú từng đoạn;
từ chối một đoạn sẽ không tạo phiếu approval. `script check --script
<absolute-script-path>` kiểm tra toàn bộ provenance và phiếu duyệt, không gọi API.

Hợp đồng đầu vào Phase 3:

- `script.json`: cấu trúc draft hiện có, provenance report/review và hash draft,
  mục tiêu 360–900 giây, tập claim đã duyệt.
- `narration.txt`: UTF-8, phải khớp chính xác các section trong JSON.
- `script_approval.json`: file riêng, schema 1.0, người duyệt, ngôn ngữ `vi-VN`,
  hash script/narration/report/review và xác nhận từng section.
- Loader được kiểm thử: `engines.script_contract.load_approved_script`.
- Chưa có Voice Engine tiêu thụ hợp đồng này. Không dùng narration rời chưa kiểm
  tra làm cách bỏ qua approval. Approval kịch bản **không phải** approval xuất bản.

Ước tính độ dài hiện tại dùng 160 token phân cách bằng khoảng trắng/phút,
sai số mục tiêu ±15%. Đặc biệt với tiếng Việt, đây không phải phép đo giọng đọc;
thời lượng thực phải được kiểm tra sau TTS.

## Bảo toàn và giới hạn vận hành

- Không cần công nghệ mới, không thay đổi schema database, không dùng Git.
- API key chỉ ở secret storage/`.env`; không đưa vào fixtures hoặc log.
- Chi phí không biết vẫn là `NULL`, không coi thành 0 USD.
- Các đường lưu research/evidence/mapping/assessment và tool ghi checkpoint đã
  gia cố dùng writer atomic/no-overwrite; file hỏng cũng không tự bị thay thế.
  Authoring reject JSON duplicate keys và NaN/Infinity trước khi publish.
- Các lệnh write mới dùng advisory lock storage trên Linux. Không chạy song song
  công cụ cũ hoặc script tự viết không tuân theo cùng lock.
- `/home/me/Downloads/YouTubePilot-Phase2.sh` là installer nhúng phiên bản cũ:
  có thể dừng vì file khác phiên bản. Không dùng nó để ghi đè đợt cập nhật này.
  Không thay đổi hai script Downloads trong đợt audit.
- SHA256 phát hiện thay đổi, không xác thực danh tính người duyệt; workflow local
  tin cậy người có quyền ghi filesystem. Chưa có RBAC hay chữ ký approval.
- Grounding/source records không đồng nghĩa với tài liệu gốc đã được đọc/kiểm
  chứng độc lập. Nội dung thực tế vẫn cần người duyệt và đối chiếu nguồn.

## Kiểm thử thông thường

```bash
cd /home/me/Projects/YouTubePilot-AI
/home/me/Projects/YouTubePilot-AI/.venv/bin/python -m pytest tests/ -q
```

Không xóa hoặc bỏ qua test cũ để đạt kết quả PASS. Các bài acceptance mới thao tác
trên bản sao tạm của dữ liệu hiện có, không approve 17 claim trong storage gốc.
