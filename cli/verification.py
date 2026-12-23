
import argparse

from rich.console import Console
from rich.table import Table
from rich.text import Text

from config.settings import settings

from engines.verification_report_engine import (
    VerificationReportEngine,
)

from engines.verification_report_store import (
    VerificationReportStore,
)


def register_verification_commands(commands):

    verify_parser = commands.add_parser(
        "verify",
        help="Manage fact verification",
    )

    subcommands = verify_parser.add_subparsers(
        dest="verify_command",
        required=True,
    )

    run_parser = subcommands.add_parser(
        "run", help="Resume verification, creating only missing checkpoints",
    )
    run_parser.add_argument("--research-id", required=True)
    run_parser.add_argument("--dry-run", action="store_true")
    run_parser.add_argument("--allow-api", action="store_true")

    report_parser = subcommands.add_parser(
        "report",
        help="Build or reuse verification report",
    )

    report_parser.add_argument(
        "--research-id",
        required=True,
        help="Research checkpoint ID",
    )

    report_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate without saving",
    )

    status_parser = subcommands.add_parser(
        "status",
        help="Show verification checkpoint status",
    )

    status_parser.add_argument(
        "--research-id",
        required=True,
        help="Research checkpoint ID",
    )

    inspect_parser = subcommands.add_parser(
        "inspect",
        help="Inspect verification claims",
    )

    inspect_parser.add_argument(
        "--research-id",
        required=True,
        help="Research checkpoint ID",
    )

    inspect_parser.add_argument(
        "--claim-id",
        type=int,
        default=None,
        help="Inspect a specific claim",
    )

    inspect_parser.add_argument(
        "--show-sources",
        action="store_true",
        help="Display source details",
    )


def show_report_summary(report, console: Console):

    table = Table(
        title="Verification Report"
    )

    table.add_column("Field", style="cyan")
    table.add_column("Value")

    rows = [
        ("Research ID", report.research_id),
        ("Topic", report.topic),
        ("Schema", report.schema_version),
        ("Policy", report.policy_version),
        ("Claims", len(report.claims)),
        ("Sources", len(report.sources)),
        ("Batches", len(report.batches)),
        (
            "Supports",
            report.statistics["support_count"],
        ),
        (
            "Verification status",
            report.verification_status,
        ),
        (
            "Manual review required",
            report.manual_review_required,
        ),
        (
            "Independent verification",
            report.independent_verification,
        ),
        (
            "Publication approved",
            report.publication_approved,
        ),
        (
            "Assessment tokens",
            f"{report.usage.total_tokens:,}",
        ),
    ]

    for key, value in rows:

        table.add_row(
            key,
            Text(str(value)),
        )

    console.print(table)

    actions = Table(
        title="Effective Script Actions"
    )

    actions.add_column("Action")
    actions.add_column(
        "Claims",
        justify="right",
    )

    for action, count in sorted(
        report.statistics[
            "effective_script_actions"
        ].items()
    ):

        actions.add_row(
            action,
            str(count),
        )

    console.print(actions)


def handle_report(args, console: Console):

    engine = VerificationReportEngine()

    research_id = args.research_id

    path = engine.store.get_output_path(
        research_id
    )

    existed = path.exists()

    if args.dry_run:

        if existed:

            report = engine.load_existing(
                research_id
            )

        else:

            report = engine.builder.build_report(
                research_id
            )

        engine.store.build_envelope(report)

        show_report_summary(report, console)

        console.print(
            "[green]Dry run completed[/green]"
        )

        console.print(
            "No report file was written."
        )

    else:

        report = engine.run(research_id)

        show_report_summary(report, console)

        console.print(
            "[green]Verification report ready[/green]"
        )

        console.print(
            "Checkpoint:",
            "REUSED" if existed else "READY",
        )

        console.print(Text(str(path)))

    console.print(
        "No API request was made."
    )


def handle_status(args, console: Console):

    research_id = args.research_id

    VerificationReportStore.validate_research_id(
        research_id
    )

    root = (
        settings.storage_dir
        / "verification"
    )

    table = Table(
        title="Verification Checkpoints"
    )

    table.add_column("Stage")
    table.add_column(
        "Files",
        justify="right",
    )
    table.add_column("Status")

    research_path = (
        settings.storage_dir
        / "research"
        / f"{research_id}.json"
    )

    normalized_path = (
        root
        / "normalized"
        / f"{research_id}.json"
    )

    report_path = (
        root
        / "reports"
        / f"{research_id}.json"
    )

    def add_file(stage, path):

        exists = path.is_file()

        table.add_row(
            stage,
            "1" if exists else "0",
            "[green]Present[/green]"
            if exists
            else "[yellow]Missing[/yellow]",
        )

    add_file("Research", research_path)

    add_file(
        "Normalized claims",
        normalized_path,
    )

    for stage, directory in [
        ("Evidence", "evidence"),
        ("Evidence mapping", "mapped"),
        ("Source quality", "quality"),
        (
            "Assessment input",
            "assessment_input",
        ),
        ("Fact assessment", "assessment"),
    ]:

        batch_dir = (
            root
            / directory
            / research_id
        )

        files = [
            path
            for path in batch_dir.glob(
                "batch_*.json"
            )
            if path.is_file()
        ]

        table.add_row(
            stage,
            str(len(files)),
            "[green]Present[/green]"
            if files
            else "[yellow]Missing[/yellow]",
        )

    add_file(
        "Verification report",
        report_path,
    )

    console.print(
        Text(f"Research ID: {research_id}")
    )

    console.print(table)

    console.print(
        "[dim]File presence does not "
        "guarantee checkpoint validity "
        "or completeness.[/dim]"
    )

    if report_path.is_file():

        engine = VerificationReportEngine()

        report = engine.load_existing(
            research_id
        )

        show_report_summary(
            report,
            console,
        )

        console.print(
            "[green]Report consistency: PASSED[/green]"
        )

    console.print(
        "No API request was made."
    )


def show_claim_list(report, console: Console):

    table = Table(
        title="Verification Claims"
    )

    table.add_column(
        "ID",
        justify="right",
    )

    table.add_column("Claim")
    table.add_column("Status")
    table.add_column("Confidence")
    table.add_column("Action")

    for claim in report.claims:

        table.add_row(
            str(claim.claim_id),
            Text(claim.original_text),
            claim.status,
            claim.confidence,
            claim.effective_script_action,
        )

    console.print(table)


def show_claim_details(
    report,
    claim_id: int,
    show_sources: bool,
    console: Console,
):

    claim = next(
        (
            item
            for item in report.claims
            if item.claim_id == claim_id
        ),
        None,
    )

    if claim is None:

        raise ValueError(
            f"Claim not found: {claim_id}"
        )

    table = Table(
        title=f"Claim #{claim_id}"
    )

    table.add_column("Field", style="cyan")
    table.add_column("Value")

    rows = [
        ("Original text", claim.original_text),
        ("Category", claim.category),
        ("Priority", claim.priority),
        ("Status", claim.status),
        ("Confidence", claim.confidence),
        ("Explanation", claim.explanation),
        (
            "Corrected text",
            claim.corrected_text or "-",
        ),
        ("Original action", claim.script_action),
        (
            "Effective action",
            claim.effective_script_action,
        ),
        (
            "Manual review",
            claim.manual_review_required,
        ),
        (
            "Publication approved",
            claim.publication_approved,
        ),
        (
            "Limitations",
            "\n".join(claim.limitations),
        ),
        (
            "Policy flags",
            "\n".join(claim.policy_flags),
        ),
        (
            "Policy reasons",
            "\n".join(claim.policy_reasons),
        ),
        (
            "Supporting sources",
            "\n".join(
                claim.supporting_source_ids
            ) or "-",
        ),
        (
            "Contradicting sources",
            "\n".join(
                claim.contradicting_source_ids
            ) or "-",
        ),
    ]

    for key, value in rows:

        table.add_row(
            key,
            Text(str(value)),
        )

    console.print(table)

    if not show_sources:

        return

    supporting = set(
        claim.supporting_source_ids
    )

    contradicting = set(
        claim.contradicting_source_ids
    )

    source_ids = supporting | contradicting

    source_table = Table(
        title="Claim Sources"
    )

    source_table.add_column("ID")
    source_table.add_column("Role")
    source_table.add_column("Source")
    source_table.add_column("Priority")
    source_table.add_column("Flags")

    for source in report.sources:

        if source.source_id not in source_ids:

            continue

        if (
            source.source_id in supporting
            and source.source_id in contradicting
        ):

            role = "Both"

        elif source.source_id in supporting:

            role = "Supporting"

        else:

            role = "Contradicting"

        source_table.add_row(
            source.source_id,
            role,
            Text(
                f"{source.title}\n"
                f"{source.domain}\n"
                f"{source.url}"
            ),
            source.review_priority,
            Text(
                "\n".join(source.flags)
                or "-"
            ),
        )

    console.print(source_table)

    console.print(
        "[yellow]Source content and "
        "destination URLs have not been "
        "independently verified.[/yellow]"
    )


def handle_inspect(args, console: Console):

    if (
        args.show_sources
        and args.claim_id is None
    ):

        raise ValueError(
            "--show-sources requires --claim-id"
        )

    if (
        args.claim_id is not None
        and args.claim_id <= 0
    ):

        raise ValueError(
            "Claim ID must be positive"
        )

    engine = VerificationReportEngine()

    report = engine.load_existing(
        args.research_id
    )

    if args.claim_id is None:

        show_claim_list(
            report,
            console,
        )

    else:

        show_claim_details(
            report,
            args.claim_id,
            args.show_sources,
            console,
        )

    console.print(
        "No API request was made."
    )


def handle_run(args, console: Console):
    from engines.phase2_pipeline import Phase2Pipeline
    from engines.verification_pipeline_models import PipelineOptions

    options = PipelineOptions(
        research_id=args.research_id,
        dry_run=args.dry_run,
        allow_api=args.allow_api,
    )

    def paid(operation, *operation_args, **operation_kwargs):
        if not options.allow_api:
            raise PermissionError("API execution requires --allow-api")
        return operation(*operation_args, **operation_kwargs)

    plan = Phase2Pipeline(paid=paid).run(options)
    table = Table(title="Verification execution plan" if options.dry_run else "Verification completed")
    for label in ("Checkpoint", "Status", "Action", "Reason"):
        table.add_column(label)
    for item in plan.stages:
        table.add_row(item.checkpoint.key, item.checkpoint.status.value,
                      item.action.value, Text(item.reason))
    console.print(table)
    console.print("Dry-run: no engines called or files written." if options.dry_run
                  else "Manual claim review and script review are still required. Publication is not approved.")


def handle_verification_command(
    args: argparse.Namespace,
    console: Console,
):

    handlers = {
        "run": handle_run,
        "report": handle_report,
        "status": handle_status,
        "inspect": handle_inspect,
    }

    handler = handlers.get(
        args.verify_command
    )

    if handler is None:

        raise ValueError(
            "Unknown verification command"
        )

    handler(args, console)
