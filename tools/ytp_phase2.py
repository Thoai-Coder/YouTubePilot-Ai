if __name__ != "__main__":
    raise ImportError("Run with python -m tools.ytp_phase2")
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from unittest.mock import patch

SAMPLE = "d9abcfa942754eadba2f0cee88dacd31"
parser = argparse.ArgumentParser(
    prog="bash ~/Downloads/YouTubePilot-Phase2.sh", allow_abbrev=False,
    description="Chạy kiểm thử và quy trình kiểm chứng đến báo cáo. Lưu checkpoint thiếu, mặc định tắt API.")
source = parser.add_mutually_exclusive_group()
source.add_argument("--research-id", help="ID nghiên cứu đã có, gồm 32 ký tự hex thường.")
source.add_argument("--topic", help="Tạo nghiên cứu mới, cần --allow-api và có thể tốn phí.")
parser.add_argument("--duration", type=int, help="Thời lượng mục tiêu theo giây cho --topic.")
parser.add_argument("--allow-api", action="store_true",
                    help="Cho phép gọi API tính phí và lưu từng checkpoint mới hợp lệ.")

parser.add_argument("--review", action="store_true",help="Duyệt từng nhận định trên Terminal.")
mode=parser.add_mutually_exclusive_group()
mode.add_argument("--generate",action="store_true",help="Tạo bản thảo sau duyệt. Cần --allow-api.")
mode.add_argument("--import-script",help="Nhập kịch bản JSON ngoại tuyến.")
args = parser.parse_args()
if args.generate and not args.allow_api: parser.error("--generate cần --allow-api")
if args.topic and (args.generate or args.import_script): parser.error("Tạo nghiên cứu trước rồi duyệt theo ID")
if args.import_script and args.allow_api: parser.error("Nhập kịch bản chỉ chạy ngoại tuyến")

if args.topic is not None:
    args.topic = args.topic.strip()
    if not args.topic or not args.allow_api:
        parser.error("--topic cần chủ đề hợp lệ và --allow-api vì có thể phát sinh phí.")
if args.duration is not None and (not args.topic or args.duration < 1):
    parser.error("--duration cần số giây dương và --topic.")
if args.research_id is not None and not re.fullmatch("[0-9a-f]{32}", args.research_id):
    parser.error("--research-id phải gồm đúng 32 ký tự 0-9, a-f.")
save_new = True
if sys.version_info < (3, 11):
    parser.error("Cần Python 3.11 trở lên trong .venv.")
print("Python", sys.version.split()[0], "| API", "BẬT, có thể tốn phí" if args.allow_api else "TẮT",
      "| Kết quả", "lưu file mới" if save_new else "bản sao tạm")
lock = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    sys.exit("Đang có một tiến trình YouTubePilot-All khác trong dự án.")

# Chỉ mở kết nối Python trong đúng lời gọi engine được cho phép.
NETWORK_GUARD = """
import socket, sys
network_allowed = False
def guard(event, args):
    if network_allowed:
        return
    if event in ("socket.connect", "socket.sendto", "socket.sendmsg") and getattr(args[0], "family", None) in (socket.AF_INET, socket.AF_INET6):
        raise PermissionError("YouTubePilot offline: network disabled")
sys.addaudithook(guard)
"""
exec(NETWORK_GUARD)

def paid(method, **kwargs):
    global network_allowed
    if not args.allow_api:
        raise PermissionError("Cần --allow-api.")
    network_allowed = True
    try:
        return method(**kwargs)
    finally:
        network_allowed = False

# Chạy từng lệnh trong tiến trình riêng để cô lập logger, argparse và pytest.
CHILD = NETWORK_GUARD + """
import runpy
from pathlib import Path
from unittest.mock import patch
from contextlib import nullcontext
sys.path[0] = str(Path.cwd())
root, module = sys.argv[1:3]
sys.argv = [module] + sys.argv[3:]
scope = nullcontext()
if root:
    from config.settings import settings
    scope = patch.object(type(settings), "storage_dir", property(lambda self: Path(root)))
with scope:
    runpy.run_module(module, run_name="__main__", alter_sys=True)
"""

class PilotError(RuntimeError):
    """Thông báo có thể hiển thị cho người dùng."""

def command(module, *params, storage=""):
    print("\n▶", " ".join([module, *params]))
    proc = subprocess.run([sys.executable, "-B", "-u", "-c", CHILD, str(storage), module, *params],
                          stdin=subprocess.DEVNULL)
    if proc.returncode:
        raise PilotError(f"{module} dừng với mã {proc.returncode}")

def require(ok, message):
    if not ok:
        raise PilotError(message)

def section(text):
    print("\n" + "═" * 58 + "\n" + text)

def load_writer_and_tests(tmp):
    from engines.verification_checkpoint_writer import AtomicCheckpointWriter
    command("pytest","-q","--tb=short","-p","no:cacheprovider","tests")
    return AtomicCheckpointWriter

def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def snapshot(root):
    results = {}
    for directory in (root / "research", root / "verification"):
        require(not directory.is_symlink(), f"Thư mục liên kết {directory}")
        if not directory.exists():
            continue
        for path in directory.rglob("*.json"):
            require(not path.is_symlink() and path.is_file(), f"Tệp JSON bất thường {path}")
            info = path.stat()
            results[path] = (digest(path), info.st_size, info.st_mtime_ns)
    return results

def verify_storage(expected):
    now = snapshot(ROOT)
    changed = sorted(str(p) for p in set(expected) | set(now) if now.get(p) != expected.get(p))
    require(not changed, "Checkpoint thay đổi ngoài kế hoạch: " + ", ".join(changed[:5]))

def safe_path(path, base):
    path = Path(path).absolute()
    require(path.is_relative_to(base) and path.resolve() == path, f"Đường dẫn không an toàn {path}")
    return path

def usage_counts():
    from database.usage import get_usage_summary
    rows = list(get_usage_summary())
    return tuple(sum(int(r[key] or 0) for r in rows) for key in ("requests", "total_tokens"))

def register_new(path, expected, sha=None):
    require(path not in expected, f"Đích đã có {path}")
    info = path.stat()
    actual = digest(path)
    require(not sha or actual == sha, f"SHA256 khác bản đã kiểm tra {path}")
    expected[path] = (actual, info.st_size, info.st_mtime_ns)

def research(expected):
    if not args.topic:
        return args.research_id or SAMPLE
    duration = args.duration if args.duration is not None else settings.default_duration
    if not settings.min_duration <= duration <= settings.max_duration:
        raise PilotError(f"Thời lượng cần từ {settings.min_duration} đến {settings.max_duration} giây.")
    section("Nghiên cứu mới bằng API")
    from engines.research import ResearchEngine
    output = paid(ResearchEngine().run, topic=args.topic, target_duration=duration)
    path = safe_path(output, ROOT)
    rid = path.stem
    require(re.fullmatch("[a-f0-9]{32}", rid) and path == ROOT / "research" / (rid + ".json"),
            f"Đường dẫn nghiên cứu ngoài dự kiến {path}")
    register_new(path, expected)
    print("Đã lưu nghiên cứu mới", path)
    print("Để tiếp tục lần sau, dùng --research-id", rid, "--allow-api thay cho --topic.")
    return rid

def copy_data(rid, work):
    inspector = CheckpointInspector(storage_dir=ROOT)
    for cp in inspector.inspect_research(rid):
        path = safe_path(cp.path, ROOT)
        if cp.status == Status.MISSING:
            continue
        require(cp.status == Status.PRESENT, f"{cp.key} không hợp lệ. {cp.reason}")
        target = work / path.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        require(digest(target) == cp.sha256, f"Dữ liệu thay đổi khi sao chép {cp.key}")
    require((work / "research" / f"{rid}.json").is_file(),
            f"Thiếu nghiên cứu {rid}. Chọn --research-id hoặc --topic kèm --allow-api.")

def pipeline(rid, work, expected, writer, Executor):
    validator = ReportCheckpointValidator()
    require(validator.inspector.storage_dir == work, "Không cô lập được storage")
    planner = ExecutionPlanner(validator=validator)
    options = PipelineOptions(research_id=rid, allow_api=args.allow_api)
    finished = {}
    # Trước khi chuẩn hóa, planner chỉ biết hai bước đầu tiên.
    for _ in range(2):
        plan = planner.build_plan(options)
        stats = plan.statistics
        print(f"Kế hoạch gồm {stats['total']} bước, dùng lại {stats['reuse']}, "
              f"cần chạy {stats['execute']}, bị chặn {stats['blocked']}, "
              f"bước cần API {stats['api_stages']}")
        if plan.blocked:
            for item in plan.stages:
                if item.action == Action.BLOCKED:
                    print("BLOCKED", item.checkpoint.key, item.reason)
            if not args.allow_api and any(i.checkpoint.status == Status.MISSING and
                    i.checkpoint.stage in API_STAGES for i in plan.stages):
                print("Thiếu bước cần API. Nếu chấp nhận chi phí, dùng --research-id", rid, "--allow-api")
            raise PilotError("Kế hoạch bị chặn. Kiểm tra dữ liệu và quyền API trước khi tiếp tục.")
        for item in plan.stages:
            cp = item.checkpoint
            if cp.key in finished:
                require(item.action == Action.REUSE and cp.sha256 == finished[cp.key],
                        f"Thay đổi sau khi lập lại kế hoạch {cp.key}")
                continue
            if item.action == Action.EXECUTE:
                verify_storage(expected)
            print(f"  {cp.key:<24} {item.action.value:<9}", end="", flush=True)
            result = Executor(cp.stage, validator).run(options, item)
            print(result.status.value, f"({result.elapsed_seconds:.2f}s)")
            if not result.successful:
                print("Trạng thái checkpoint", result.checkpoint.status.value)
                if result.checkpoint.reason and not args.allow_api:
                    print("Lý do", result.checkpoint.reason[:350])
                raise PilotError(f"{cp.key} {result.message} {result.error_type or ''}")
            out = result.checkpoint
            data = validator.read_snapshot(out)
            if item.action == Action.EXECUTE and save_new:
                verify_storage(expected)
                relative = safe_path(out.path, work).relative_to(work)
                destination = safe_path(ROOT / relative, ROOT)
                require(relative.parts[0] == "verification" and destination not in expected
                        and not destination.exists(), f"Không thể thêm {destination}")
                writer.write(destination, data)
                register_new(destination, expected, out.sha256)
                print("  Đã thêm", destination)
            finished[cp.key] = out.sha256
        if plan.stages[-1].checkpoint.stage == Stage.REPORT:
            break
    final = planner.build_plan(options)
    require(final.stages[-1].checkpoint.stage == Stage.REPORT and
            all(item.action == Action.REUSE for item in final.stages) and
            {item.checkpoint.key: item.checkpoint.sha256 for item in final.stages} == finished,
            "Chưa hoàn tất tất cả checkpoint hoặc dữ liệu đã thay đổi")
    report = validator.report_store.load_report(rid)
    require(report.manual_review_required is True and report.publication_approved is False and
            report.independent_verification is False and
            all(c.effective_script_action in ("review", "exclude") for c in report.claims),
            "Báo cáo không đạt chính sách an toàn")
    print(f"\n{len(finished)} checkpoint hợp lệ | {len(report.batches)} batch | "
          f"{len(report.claims)} nhận định | {len(report.sources)} nguồn")
    print("Thao tác", dict(Counter(c.effective_script_action for c in report.claims)))
    print("Cần duyệt thủ công. Chưa được phép xuất bản.")
    dest = ROOT / "verification" / "reports" / f"{rid}.json"
    print("SHA256 báo cáo", finished["report"])
    if dest in expected:
        require(expected[dest][0] == finished["report"], "Báo cáo lưu khác báo cáo đã kiểm tra")
        print("Báo cáo", dest)
    else:
        print("Báo cáo được dựng tạm. Thêm --save để lưu vào dự án.")
    return validator, final

def integration_checks(rid, work, validator, plan, Executor):
    # Dùng bản sao cho tất cả thử nghiệm xóa, sửa, tạo lỗi.
    require(work != ROOT and work == validator.inspector.storage_dir, "Sai thư mục thử nghiệm")
    if rid == SAMPLE and len(plan.stages) == 23 and validator.batch_size == 5:
        for name in ("tools.check_report_validation", "tools.check_execution_planner"):
            command(name, "--research-id", rid, storage=work)
    else:
        print("Hai bộ kiểm tra cố định 23 checkpoint chỉ áp dụng cho dữ liệu mẫu 4 batch.")
    section("Tích hợp BaseStageExecutor trên bản sao tạm")
    opts = PipelineOptions(research_id=rid, allow_api=False)
    total = 0
    def check(item, state, label, options=opts):
        nonlocal total
        executor = Executor(item.checkpoint.stage, validator, reuse_only=True)
        result = executor.run(options, item)
        require(result.status == state and not executor.attempted, f"{label} không đạt. {result.message}")
        total += 1
        print("PASS", label)

    for item in plan.stages:
        check(item, ExecutionStatus.REUSED, "reuse " + item.checkpoint.key)
    report = plan.stages[-1]
    check(report, ExecutionStatus.BLOCKED, "dry-run", PipelineOptions(research_id=rid, dry_run=True))
    mapping = next(i for i in plan.stages if i.checkpoint.stage == Stage.MAPPING)
    evidence = safe_path(validator.inspector.get_checkpoint_path(
        rid, Stage.EVIDENCE, mapping.checkpoint.batch_id), work)
    original = evidence.read_bytes()
    try:
        evidence.unlink()
        check(mapping, ExecutionStatus.BLOCKED, "thiếu dữ liệu phụ thuộc")
        evidence.write_bytes(b"{invalid")
        check(mapping, ExecutionStatus.BLOCKED, "dữ liệu phụ thuộc hỏng")
    finally:
        evidence.write_bytes(original)
    target = safe_path(mapping.checkpoint.path, work)
    original = target.read_bytes()
    try:
        target.write_bytes(original + b"\n")
        check(mapping, ExecutionStatus.BLOCKED, "SHA256 thay đổi")
    finally:
        target.write_bytes(original)
    norm = next(i for i in plan.stages if i.checkpoint.stage == Stage.NORMALIZATION)
    path = safe_path(norm.checkpoint.path, work)
    original = path.read_bytes()
    try:
        path.unlink()
        execute = PlannedStage(checkpoint=validator.validate_normalization(rid),
                               action=Action.EXECUTE, reason="Permission test")
        check(execute, ExecutionStatus.BLOCKED, "quyền API")
    finally:
        path.write_bytes(original)
    check(execute, ExecutionStatus.BLOCKED, "không ghi đè", PipelineOptions(research_id=rid, allow_api=True))
    check(report, ExecutionStatus.REUSED, "đọc lại báo cáo sau phục hồi")
    require(total == len(plan.stages) + 7, "Thiếu kịch bản tích hợp")
    print(f"BASE EXECUTOR INTEGRATION: {total}/{total} PASS")

def run():
    if args.topic:
        command("main", "init")
    expected = snapshot(ROOT)
    previous = usage_counts()
    try:
        section("Kiểm tra hệ thống và cơ sở dữ liệu")
        command("main", "status")
        command("main", "db")
        print("Ban đầu", previous[0], "yêu cầu API |", previous[1], "token")
        section("Kiểm tra cú pháp và toàn bộ pytest")
        files = [Path("main.py")]
        for directory in ("engines", "core", "cli", "prompts", "providers", "database", "config", "tests", "tools"):
            files.extend(Path(directory).rglob("*.py"))
        for path in files:
            compile(path.read_bytes(), str(path), "exec")
        print("Cú pháp hợp lệ trên", len(files), "file Python")
        with TemporaryDirectory(prefix="ytp_all_") as temp:
            tmp = Path(temp).resolve()
            writer = load_writer_and_tests(tmp)
            from engines.phase2_stages import registry
            executors = registry(writer, paid)
            def Executor(stage, validator, **kw):
                return executors[stage](validator, **kw)
            verify_storage(expected)
            require(usage_counts() == previous, "Số liệu API thay đổi khi chạy test")
            rid = research(expected)
            section("Kiểm chứng và lập báo cáo cho " + rid)
            work = tmp / "storage"
            copy_data(rid, work)
            with patch.object(type(settings), "storage_dir", property(lambda self: work)):
                require(Path(settings.storage_dir) == work, "Cấu hình storage_dir chưa trỏ đến bản sao")
                from core.operation_lock import storage_operation_lock
                with storage_operation_lock(ROOT):
                    validator, plan = pipeline(rid, work, expected, writer, Executor)
                integration_checks(rid, work, validator, plan, Executor)
            if save_new:
                saved = ReportCheckpointValidator().validate_report(rid)
                require(saved.status == Status.VALID and saved.sha256 == plan.stages[-1].checkpoint.sha256,
                        f"Báo cáo trong dự án không khớp. {saved.reason}")
                from engines.phase2_author import workflow
                live = ReportCheckpointValidator()
                report = live.validate_report_payload(live.read_snapshot(saved),rid)
                seconds = live.read_snapshot(live.validate_research(rid))["target_duration"]
                complete = workflow(ROOT,report,saved.sha256,seconds,args,writer,paid)
                print("PHASE 2: DRAFT READY" if complete else "PHASE 2: REVIEW / SCRIPT PENDING")
    finally:
        section("Đối chiếu checkpoint và mức dùng API")
        try:
            verify_storage(expected)
            print("Các checkpoint cũ không đổi. Không có thay đổi ngoài kế hoạch.")
        finally:
            command("main", "usage")
            current = usage_counts()
            print("Chênh lệch", current[0] - previous[0], "yêu cầu |", current[1] - previous[1], "token")
            require(args.allow_api or previous == current, "Số liệu API thay đổi khi chạy ngoại tuyến")

try:
    from config.settings import settings
    from core.logger import logger
    from engines.verification_pipeline_models import (
        PipelineStage as Stage, CheckpointStatus as Status, ExecutionAction as Action,
        PipelineOptions, PlannedStage, API_STAGES)
    from engines.verification_checkpoint import CheckpointInspector
    from engines.verification_execution_models import StageExecutionStatus as ExecutionStatus
    from engines.verification_report_validator import ReportCheckpointValidator
    from engines.verification_execution_planner import ExecutionPlanner
    ROOT = Path(settings.storage_dir).resolve()
    logger.disable("engines")
    run()
except KeyboardInterrupt:
    sys.exit(130)
except Exception as exc:
    message = str(exc).splitlines()[0] if str(exc) else ""
    message = re.sub(r"(?i)([?&]key=|api[_-]?key[=: ]+|bearer +)[^\s&]+",r"\1[hidden]",message)
    message = re.sub(r"AIza[0-9A-Za-z_-]{30,}", "[hidden]", message)
    if isinstance(exc, (RuntimeError, OSError, ImportError, SyntaxError, ValueError)) and not args.allow_api:
        print(f"\nLỗi {type(exc).__name__} — {message[:350]}")
    elif isinstance(exc, (PilotError, FileNotFoundError, ImportError, SyntaxError)):
        print(f"\nLỗi {type(exc).__name__} — {message[:350]}")
    elif type(exc).__name__=="ReviewError":
        print(message[:160])
    else:
        print(f"\nLỗi {type(exc).__name__}. Kiểm tra bước cuối và cấu hình dự án.")
    sys.exit(1)
print("\nKIỂM TRA PHASE 2: PASS")