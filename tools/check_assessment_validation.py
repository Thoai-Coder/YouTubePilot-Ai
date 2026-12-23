import argparse

from collections import Counter
from pathlib import Path
from unittest.mock import patch

from rich.console import Console
from rich.table import Table
from rich.text import Text

from core.logger import setup_logger, logger

from engines.verification_assessment_validator import (
    AssessmentCheckpointValidator,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
)


DEFAULT_RESEARCH_ID = (
    "d9abcfa942754eadba2f0cee88dacd31"
)


def snapshot_checkpoints(validator, research_id):

    checkpoints = (
        validator.inspector.inspect_research(
            research_id
        )
    )

    snapshots = {
        item.key: (
            item.sha256,
            Path(item.path).stat().st_mtime_ns,
        )
        for item in checkpoints
        if item.status == CheckpointStatus.PRESENT
    }

    return checkpoints, snapshots


def validate_all(research_id, batch_size=None):

    validator = AssessmentCheckpointValidator(
        batch_size=batch_size,
    )

    console = Console()

    before, snapshots = snapshot_checkpoints(
        validator,
        research_id,
    )

    normalization = validator.validate_normalization(
        research_id
    )

    assert normalization.status == CheckpointStatus.VALID

    normalized = validator.read_snapshot(
        normalization
    )

    batches = validator.build_expected_batches(
        normalized
    )

    expected_ids = {
        batch.batch_id
        for batch in batches
    }

    discovered_ids = set(
        validator.inspector.discover_batch_ids(
            research_id,
            PipelineStage.ASSESSMENT,
        )
    )

    batch_ids = sorted(
        expected_ids | discovered_ids
    )

    results = [
        validator.validate_assessment(
            research_id,
            batch_id,
        )
        for batch_id in batch_ids
    ]

    table = Table(
        title="Assessment Checkpoint Validation"
    )

    table.add_column("Stage")
    table.add_column("Status")
    table.add_column("Reason")

    for item in results:

        table.add_row(
            item.key,
            Text(
                item.status.value,
                style=(
                    "green"
                    if item.status == CheckpointStatus.VALID
                    else "yellow"
                ),
            ),
            Text(item.reason),
        )

    console.print(table)

    checkpoint_statuses = Counter(
        item.status.value
        for item in results
    )

    totals = Counter()
    assessment_statuses = Counter()
    confidence = Counter()
    script_actions = Counter()

    observed_claim_ids = []

    for item in results:

        if item.status != CheckpointStatus.VALID:
            continue

        report = validator.read_snapshot(item)

        input_checkpoint = (
            validator.validate_assessment_input(
                research_id,
                item.batch_id,
            )
        )

        assert (
            input_checkpoint.status
            == CheckpointStatus.VALID
        )

        payload = validator.read_snapshot(
            input_checkpoint
        )

        result = validator.validate_assessment_payload(
            report
        )

        validator.validate_assessment_dependency(
            report,
            payload,
            result,
        )

        totals["claims"] += len(
            result.assessments
        )

        totals["sources"] += len(
            report["sources"]
        )

        totals["supports"] += sum(
            len(claim["supports"])
            for claim in payload["claims"]
        )

        totals.update(report["usage"])

        for assessment in result.assessments:

            observed_claim_ids.append(
                assessment.claim_id
            )

            assessment_statuses[
                assessment.status
            ] += 1

            confidence[
                assessment.confidence
            ] += 1

            script_actions[
                assessment.script_action
            ] += 1

        assert (
            report["independent_verification"]
            is False
        )

        assert (
            report["publication_approved"]
            is False
        )

        assert (
            report["verification_status"]
            == "pending"
        )

        for source in report["sources"]:

            assert source["content_verified"] is False
            assert source["destination_verified"] is False
            assert source["peer_review_verified"] is False

    repeated = [
        validator.validate_assessment(
            research_id,
            batch_id,
        )
        for batch_id in batch_ids
    ]

    assert repeated == results

    after, current_snapshots = snapshot_checkpoints(
        validator,
        research_id,
    )

    assert before == after
    assert snapshots == current_snapshots

    print("\n--- CHECKPOINT STATISTICS ---")

    print("Research ID:", research_id)
    print("Expected batches:", sorted(expected_ids))
    print("Discovered batches:", sorted(discovered_ids))

    for status in CheckpointStatus:

        print(
            f"{status.value}:",
            checkpoint_statuses[status.value],
        )

    assert expected_ids == discovered_ids

    assert (
        checkpoint_statuses["valid"]
        == len(batches)
    )

    expected_claim_ids = {
        claim["id"]
        for claim in normalized["claims"]
    }

    assert (
        set(observed_claim_ids)
        == expected_claim_ids
    )

    assert len(observed_claim_ids) == len(
        set(observed_claim_ids)
    )

    print("\n--- ASSESSMENT TOTALS ---")

    for key, value in totals.items():
        print(key, value)

    print("\nAssessment statuses:")
    print(dict(assessment_statuses))

    print("\nConfidence:")
    print(dict(confidence))

    print("\nScript actions:")
    print(dict(script_actions))

    if research_id == DEFAULT_RESEARCH_ID:

        assert len(results) == 4
        assert totals["claims"] == 17
        assert totals["sources"] == 106
        assert totals["supports"] == 203

        assert totals["input_tokens"] == 41354
        assert totals["output_tokens"] == 4018
        assert totals["thinking_tokens"] == 0
        assert totals["total_tokens"] == 45372

        assert assessment_statuses == {
            "supported": 12,
            "partially_supported": 3,
            "disputed": 2,
        }

        assert confidence == {
            "high": 9,
            "medium": 8,
        }

        assert script_actions == {
            "include": 12,
            "qualify": 5,
        }

    print("\n--- FINAL STATUS ---")

    print("Assessment validation: PASSED")
    print("Assessment input dependency: PASSED")
    print("Input SHA256 validation: PASSED")
    print("Claim metadata validation: PASSED")
    print("Source references: PASSED")
    print("Assessment statistics: PASSED")
    print("Safety flags: PASSED")
    print("Global claim coverage: PASSED")
    print("Repeated validation: PASSED")
    print("Checkpoint immutability: PASSED")

    print("Independent verification: NOT PERFORMED")
    print("Publication approved: NO")
    print("No checkpoint was modified.")


def main():

    parser = argparse.ArgumentParser(
        description="Validate assessment checkpoints"
    )

    parser.add_argument(
        "--research-id",
        default=DEFAULT_RESEARCH_ID,
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=None,
    )

    args = parser.parse_args()

    with patch(
        "engines.assessment.get_llm_provider",
        side_effect=AssertionError(
            "API calls are forbidden"
        ),
    ) as provider:

        validate_all(
            args.research_id,
            args.batch_size,
        )

        provider.assert_not_called()

    print("Assessment API protection: PASSED")


if __name__ == "__main__":

    setup_logger()

    try:

        main()

    finally:

        logger.complete()
