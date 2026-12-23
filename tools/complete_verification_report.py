
import argparse
import hashlib
import json
import stat

from core.logger import (
    setup_logger,
    logger,
)

from engines.verification_report_engine import (
    VerificationReportEngine,
)


DEFAULT_RESEARCH_ID = (
    "d9abcfa942754eadba2f0cee88dacd31"
)


def main():

    parser = argparse.ArgumentParser(
        description=(
            "Complete verification report"
        )
    )

    parser.add_argument(
        "--research-id",
        default=DEFAULT_RESEARCH_ID,
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
    )

    args = parser.parse_args()

    setup_logger()

    engine = VerificationReportEngine()

    research_id = args.research_id

    path = engine.store.get_output_path(
        research_id
    )

    print("\n--- VERIFICATION REPORT PLAN ---\n")

    print("Research ID:", research_id)
    print("Output:", path)
    print("Existing report:", path.exists())
    print("Dry run:", args.dry_run)
    print("API requests required: 0")

    if args.dry_run:

        if path.exists():

            report = engine.load_existing(
                research_id
            )

        else:

            report = engine.builder.build_report(
                research_id
            )

        envelope = engine.store.build_envelope(
            report
        )

        print("\n--- DRY RUN RESULT ---\n")

        print("Claims:", len(report.claims))
        print("Sources:", len(report.sources))

        print(
            "Report SHA256:",
            envelope["report_sha256"],
        )

        print("Dry run: PASSED")
        print("No report file was written.")
        print("No API request was made.")

        return

    existed = path.exists()

    report = engine.run(research_id)

    assert path.is_file()

    original_bytes = path.read_bytes()

    original_stat = path.stat()

    original_file_hash = hashlib.sha256(
        original_bytes
    ).hexdigest()

    # Run again to verify checkpoint reuse.

    reused = engine.run(research_id)

    assert reused == report

    assert path.read_bytes() == original_bytes

    assert (
        path.stat().st_mtime_ns
        == original_stat.st_mtime_ns
    )

    envelope = json.loads(original_bytes)

    assert envelope["report_sha256"] == (
        engine.store.calculate_hash(
            envelope["report"]
        )
    )

    assert report.manual_review_required is True

    assert report.independent_verification is False

    assert report.publication_approved is False

    mode = stat.S_IMODE(
        path.stat().st_mode
    )

    assert mode == 0o600

    print("\n--- VERIFICATION REPORT ---\n")

    print("Research ID:", report.research_id)
    print("Topic:", report.topic)
    print("Schema:", report.schema_version)
    print("Policy version:", report.policy_version)

    print(
        "Checkpoint:",
        "REUSED" if existed else "CREATED",
    )

    print("\n--- STATISTICS ---\n")

    for key, value in report.statistics.items():

        print(f"{key}: {value}")

    print("\n--- ASSESSMENT USAGE ---\n")

    for key, value in report.usage.model_dump().items():

        print(f"{key}: {value:,}")

    print("\n--- CHECKPOINT INTEGRITY ---\n")

    print(
        "Report SHA256:",
        envelope["report_sha256"],
    )

    print(
        "File SHA256:",
        original_file_hash,
    )

    print("File size:", len(original_bytes), "bytes")
    print("File permissions:", oct(mode))

    print("Save/load validation: PASSED")
    print("Checkpoint reuse: PASSED")
    print("Checkpoint consistency: PASSED")
    print("File content unchanged: PASSED")
    print("File modification time unchanged: PASSED")
    print("Publication protection: PASSED")

    print("\n--- FINAL STATUS ---\n")

    print("Verification Report Engine: PASSED")
    print("Official checkpoint:", path)
    print("Manual review required: True")
    print("Independent verification: PENDING")
    print("Publication approved: False")
    print("No API request was made.")


if __name__ == "__main__":

    try:

        main()

    finally:

        logger.complete()
