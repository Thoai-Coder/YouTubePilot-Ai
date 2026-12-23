import argparse
from pathlib import Path

from config.settings import settings
from engines.phase2_author import workflow
from engines.verification_pipeline_models import CheckpointStatus
from engines.verification_report_validator import ReportCheckpointValidator
from engines.verification_checkpoint_writer import AtomicCheckpointWriter


def register_authoring_commands(commands):
    script_parser = commands.add_parser(
        "script",
        help="Review and generate a script from an immutable verification report",
    )
    modes = script_parser.add_subparsers(
        dest="script_command",
        required=True,
    )

    review_parser = modes.add_parser(
        "review",
        help="Review claims manually in the terminal",
    )
    review_parser.add_argument("--research-id", required=True)

    generate_parser = modes.add_parser(
        "generate",
        help="Generate a draft from reviewed claims (may incur API cost)",
    )
    generate_parser.add_argument("--research-id", required=True)
    generate_parser.add_argument(
        "--allow-api",
        action="store_true",
        required=True,
        help="Explicitly permit a paid LLM request",
    )

    import_parser = modes.add_parser(
        "import",
        help="Validate an offline JSON script against approved claims",
    )
    import_parser.add_argument("--research-id", required=True)
    import_parser.add_argument("--file", dest="import_script", required=True)

    approve_parser = modes.add_parser(
        "approve", help="Manually review every draft section before voice generation",
    )
    approve_parser.add_argument("--script", type=Path, required=True)
    approve_parser.add_argument("--reviewer", required=True)
    check_parser = modes.add_parser("check", help="Validate the approved Phase 3 script input")
    check_parser.add_argument("--script", type=Path, required=True)
    return script_parser


def handle_script_command(args):
    if args.script_command in ("approve", "check"):
        from engines.script_contract import load_approved_script, load_script_bundle, save_approval

        if args.script_command == "check":
            bundle, _ = load_approved_script(args.script)
            print(f"Approved voice input: {len(bundle.sections)} sections; publication NOT approved.")
            return True
        bundle, hashes = load_script_bundle(args.script)
        notes = []
        with open("/dev/tty", "r", encoding="utf-8") as tty:
            for index, section in enumerate(bundle.sections):
                print(f"\nSection {index + 1}:\n{section['text']}")
                print("Approved claims:", {str(k): bundle.approved_claims[str(k)] for k in section["claim_ids"]})
                print("After checking that this section adds no unapproved facts, type APPROVE:", flush=True)
                if tty.readline().strip() != "APPROVE":
                    raise ValueError("Draft not approved; no approval file was written")
                print("Review notes (required):", flush=True)
                note = tty.readline().strip()
                if not note:
                    raise ValueError("Review notes are required")
                notes.append(note)
        _, current_hashes = load_script_bundle(args.script)
        if hashes != current_hashes:
            raise ValueError("Draft changed during manual review")
        print("Saved separate content approval:", save_approval(
            args.script, args.reviewer, notes, expected_hashes=hashes,
        ))
        return True
    research_id = args.research_id
    validator = ReportCheckpointValidator()
    report_checkpoint = validator.validate_report(research_id)
    if report_checkpoint.status != CheckpointStatus.VALID:
        raise ValueError(
            "A valid verification report is required: "
            f"{report_checkpoint.status.value} {report_checkpoint.reason}"
        )

    report_payload = validator.read_snapshot(report_checkpoint)
    report = validator.validate_report_payload(report_payload, research_id)
    research_checkpoint = validator.validate_research(research_id)
    if research_checkpoint.status != CheckpointStatus.VALID:
        raise ValueError("A valid research checkpoint is required")
    research = validator.read_snapshot(research_checkpoint)
    seconds = research.get("target_duration")
    if type(seconds) is not int or not settings.min_duration <= seconds <= settings.max_duration:
        raise ValueError("Research target duration must be between 360 and 900 seconds")

    review = args.script_command == "review"
    generate = args.script_command == "generate"
    import_script = args.import_script if args.script_command == "import" else None
    allow_api = bool(getattr(args, "allow_api", False))
    if generate and not allow_api:
        raise PermissionError("Script generation requires --allow-api")

    def paid(operation, *operation_args, **operation_kwargs):
        if not allow_api:
            raise PermissionError("API execution is not allowed")
        return operation(*operation_args, **operation_kwargs)

    options = argparse.Namespace(
        review=review,
        generate=generate,
        import_script=import_script,
    )
    return workflow(
        Path(settings.storage_dir),
        report,
        report_checkpoint.sha256,
        seconds,
        options,
        AtomicCheckpointWriter,
        paid,
    )
