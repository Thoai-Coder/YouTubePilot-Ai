
import argparse
import json

from collections import Counter

from core.logger import setup_logger

from engines.verification_report import (
    VerificationReportBuilder,
)
from engines.verification_report_models import (
    VerificationReport,
)


DEFAULT_RESEARCH_ID = (
    "d9abcfa942754eadba2f0cee88dacd31"
)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--research-id",
        default=DEFAULT_RESEARCH_ID,
    )

    args = parser.parse_args()

    setup_logger()

    builder = VerificationReportBuilder()

    report = builder.build_report(
        args.research_id
    )

    print("\n--- VERIFICATION REPORT ---\n")

    print("Research ID:", report.research_id)
    print("Topic:", report.topic)
    print("Schema:", report.schema_version)
    print("Policy version:", report.policy_version)

    print("\n--- BATCHES ---\n")

    for batch in report.batches:

        print(f"Batch {batch.batch_id}")

        print("Claims:", batch.claim_ids)
        print("Sources:", batch.source_count)
        print("Supports:", batch.support_count)

        print(
            "Assessment SHA256:",
            batch.assessment_sha256,
        )

        print(
            "Quality SHA256:",
            batch.quality_sha256,
        )

        print(
            "Tokens:",
            batch.usage.total_tokens,
        )

        print()

    print("\n--- CLAIMS ---\n")

    for claim in report.claims:

        print(
            f"[{claim.claim_id}] "
            f"{claim.original_text}"
        )

        print("Status:", claim.status)
        print("Confidence:", claim.confidence)

        print(
            "Original action:",
            claim.script_action,
        )

        print(
            "Effective action:",
            claim.effective_script_action,
        )

        print(
            "Supporting sources:",
            claim.supporting_source_ids,
        )

        print(
            "Contradicting sources:",
            claim.contradicting_source_ids,
        )

        print("Policy flags:")

        for flag in claim.policy_flags:
            print(f"  - {flag}")

        print("Policy reasons:")

        for reason in claim.policy_reasons:
            print(f"  - {reason}")

        print()

    print("\n--- SOURCE NAMESPACE ---\n")

    source_ids = {
        source.source_id
        for source in report.sources
    }

    assert len(source_ids) == len(
        report.sources
    )

    for batch in report.batches:

        batch_sources = [
            source
            for source in report.sources
            if source.batch_id == batch.batch_id
        ]

        print(
            f"Batch {batch.batch_id}: "
            f"{len(batch_sources)} sources"
        )

        print(
            "First:",
            batch_sources[0].source_id,
        )

        print(
            "Last:",
            batch_sources[-1].source_id,
        )

    print("\n--- STATISTICS ---\n")

    for key, value in report.statistics.items():

        print(f"{key}: {value}")

    print("\n--- SCRIPT SAFETY POLICY ---\n")

    policy_flags = Counter(
        flag
        for claim in report.claims
        for flag in claim.policy_flags
    )

    print("Policy version:", report.policy_version)

    for flag, count in policy_flags.most_common():

        print(f"{flag}: {count}")

    assert report.policy_version == "1.0"

    for claim in report.claims:

        assert claim.policy_flags
        assert claim.policy_reasons

        assert "policy_pending" not in claim.policy_flags

        assert claim.effective_script_action in {
            "review",
            "exclude",
        }

        assert claim.manual_review_required is True
        assert claim.independent_verification is False
        assert claim.publication_approved is False

    print("\nPolicy validation: PASSED")

    print("\n--- ASSESSMENT TOKEN USAGE ---\n")

    for key, value in report.usage.model_dump().items():

        print(f"{key}: {value:,}")

    print("\n--- JSON ROUNDTRIP ---\n")

    serialized = report.model_dump_json()

    restored = (
        VerificationReport.model_validate_json(
            serialized
        )
    )

    assert restored == report

    assert restored.statistics == report.statistics

    print(
        "Serialized bytes:",
        len(serialized.encode("utf-8")),
    )

    print("JSON roundtrip: PASSED")

    if args.research_id == DEFAULT_RESEARCH_ID:

        assert len(report.batches) == 4
        assert len(report.claims) == 17
        assert len(report.sources) == 106

        assert report.statistics[
            "support_count"
        ] == 203

        assert report.statistics["statuses"] == {
            "supported": 12,
            "partially_supported": 3,
            "disputed": 2,
        }

        assert report.statistics[
            "effective_script_actions"
        ] == {
            "review": 17,
        }

        assert report.usage.total_tokens == 45372

    assert report.manual_review_required is True
    assert report.independent_verification is False
    assert report.publication_approved is False

    assert report.verification_status == "pending"

    print("\n--- FINAL STATUS ---\n")

    print("Report Builder: PASSED")
    print("Source namespace: PASSED")
    print("Claim coverage: PASSED")
    print("Checkpoint integrity: PASSED")
    print("Script Safety Policy: PASSED")
    print("Independent verification: PENDING")
    print("Publication approved: False")
    print("No report file was written.")
    print("No API request was made.")


if __name__ == "__main__":

    main()
