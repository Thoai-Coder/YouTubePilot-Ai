
import argparse
import json

from config.settings import settings
from engines.assessment_input import AssessmentInputBuilder


def main():

    parser = argparse.ArgumentParser(
        description="Assessment Input Integration Test"
    )

    parser.add_argument(
        "--research-id",
        default="d9abcfa942754eadba2f0cee88dacd31",
    )

    parser.add_argument(
        "--batch",
        type=int,
        default=1,
    )

    args = parser.parse_args()

    builder = AssessmentInputBuilder()

    report = builder.load_quality(
        args.research_id,
        args.batch,
    )

    payload = builder.build_payload(report)

    allowed_sources = builder.build_allowed_sources(
        report
    )

    stats = builder.measure_payload(
        report,
        payload,
    )

    print("\n--- ASSESSMENT INPUT ---\n")

    print("Research ID:", payload["research_id"])
    print("Batch:", payload["batch_id"])
    print("Topic:", payload["topic"])
    print("Claims:", len(payload["claims"]))
    print("Sources:", len(payload["sources"]))

    total_supports = 0

    for claim in payload["claims"]:

        claim_id = claim["claim_id"]

        total_supports += len(claim["supports"])

        assert set(claim["source_ids"]) == (
            allowed_sources[claim_id]
        )

        print(f"\nClaim #{claim_id}")
        print("Text:", claim["text"])
        print("Sources:", claim["source_ids"])
        print("Supports:", len(claim["supports"]))
        print("Status:", claim["status"])

    print("\n--- ALLOWED SOURCES ---\n")

    for claim_id, source_ids in allowed_sources.items():

        print(
            f"Claim #{claim_id}:",
            sorted(source_ids),
        )

    print("\n--- PAYLOAD SIZE ---\n")

    print(
        json.dumps(
            stats,
            ensure_ascii=False,
            indent=2,
        )
    )

    assert len(payload["claims"]) == len(
        report["claims"]
    )

    assert total_supports == report["statistics"][
        "mapped_support_count"
    ]

    assert payload["independent_verification"] is False

    output_path = (
        settings.storage_dir
        / "verification"
        / "assessment_input"
        / args.research_id
        / f"batch_{args.batch:03d}.json"
    )

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    if output_path.exists():

        existing = json.loads(
            output_path.read_text(
                encoding="utf-8"
            )
        )

        if existing != payload:

            raise ValueError(
                "Existing checkpoint mismatch"
            )

        print("\nCheckpoint already exists.")

    else:

        temp_path = output_path.with_suffix(".tmp")

        try:

            temp_path.write_text(
                builder.serialize(payload),
                encoding="utf-8",
            )

            temp_path.replace(output_path)

        finally:

            temp_path.unlink(missing_ok=True)

    print("\nSaved:", output_path)

    print("Total supports:", total_supports)

    print("\nAssessment input: PASSED")

    print("Independent verification: PENDING")

    print("No API request was made.")


if __name__ == "__main__":

    main()
