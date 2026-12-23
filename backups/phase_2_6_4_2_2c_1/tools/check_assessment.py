
import argparse
import json

from collections import Counter

from config.settings import settings
from core.logger import setup_logger, logger

from engines.assessment import AssessmentEngine
from engines.assessment_models import BatchAssessmentResult

from prompts.assessment import (
    ASSESSMENT_PROMPT_VERSION,
    ASSESSMENT_SYSTEM_PROMPT,
    build_assessment_prompt,
)


DEFAULT_RESEARCH_ID = (
    "d9abcfa942754eadba2f0cee88dacd31"
)


def validate_saved_report(
    engine,
    payload,
    report,
):

    if report["research_id"] != payload["research_id"]:
        raise ValueError("Research ID mismatch")

    if report["batch_id"] != payload["batch_id"]:
        raise ValueError("Batch ID mismatch")

    if report["input_sha256"] != (
        engine.calculate_hash(payload)
    ):
        raise ValueError("Input hash mismatch")

    if report["prompt_version"] != (
        ASSESSMENT_PROMPT_VERSION
    ):
        raise ValueError("Prompt version mismatch")

    if report["claim_ids"] != [
        claim["claim_id"]
        for claim in payload["claims"]
    ]:
        raise ValueError("Claim IDs mismatch")

    if report["sources"] != payload["sources"]:
        raise ValueError("Source records mismatch")

    if report["source_id_scope"] != "batch":
        raise ValueError("Invalid source scope")

    if report["assessment_status"] != "completed":
        raise ValueError("Assessment incomplete")

    if report["verification_status"] != "pending":
        raise ValueError("Invalid verification status")

    if report["independent_verification"] is not False:
        raise ValueError("Unexpected verification status")

    if report["publication_approved"] is not False:
        raise ValueError("Unexpected publication approval")

    finish_reason = str(
        report["finish_reason"]
    ).split(".")[-1].upper()

    if finish_reason != "STOP":
        raise ValueError("Incomplete response")

    assessments = []

    original_claims = {
        claim["claim_id"]: claim
        for claim in payload["claims"]
    }

    for item in report["assessments"]:

        data = dict(item)

        original = original_claims[data["claim_id"]]

        for report_key, input_key in [
            ("original_text", "text"),
            ("category", "category"),
            ("priority", "priority"),
        ]:

            if data.pop(report_key) != original[input_key]:
                raise ValueError(
                    f"Claim metadata mismatch: {report_key}"
                )

        assessments.append(data)

    result = BatchAssessmentResult.model_validate(
        {"assessments": assessments}
    )

    engine.validate_result(payload, result)

    expected_statistics = {
        "claim_count": len(result.assessments),
        "statuses": dict(
            Counter(
                item.status
                for item in result.assessments
            )
        ),
        "confidence": dict(
            Counter(
                item.confidence
                for item in result.assessments
            )
        ),
        "script_actions": dict(
            Counter(
                item.script_action
                for item in result.assessments
            )
        ),
    }

    if report["statistics"] != expected_statistics:
        raise ValueError("Statistics mismatch")


def print_report(report):

    sources = {
        source["id"]: source
        for source in report["sources"]
    }

    print("\n--- CLAIM ASSESSMENTS ---\n")

    for item in report["assessments"]:

        print("=" * 75)
        print("Claim ID:", item["claim_id"])
        print("Original:", item["original_text"])
        print("Category:", item["category"])
        print("Priority:", item["priority"])

        print("\nStatus:", item["status"])
        print("Confidence:", item["confidence"])
        print("Script action:", item["script_action"])

        print("\nExplanation:")
        print(item["explanation"])

        print("\nCorrected text:")
        print(item["corrected_text"] or "(None)")

        print("\nSupporting sources:")

        for source_id in item["supporting_source_ids"]:

            source = sources[source_id]

            print(
                f"  [{source_id}]",
                source.get("domain")
                or source.get("title")
                or "Unknown",
            )

        print("\nContradicting sources:")

        for source_id in item["contradicting_source_ids"]:

            source = sources[source_id]

            print(
                f"  [{source_id}]",
                source.get("domain")
                or source.get("title")
                or "Unknown",
            )

        print("\nLimitations:")

        for limitation in item["limitations"]:
            print("-", limitation)

        print()

    print("\n--- ASSESSMENT STATISTICS ---\n")

    for key, value in report["statistics"].items():
        print(f"{key}: {value}")

    print("\n--- API USAGE ---\n")

    for key, value in report["usage"].items():
        print(f"{key}: {value}")

    print("\n--- REPORT STATUS ---\n")

    print("Provider:", report["provider"])
    print("Model:", report["model"])
    print("Finish reason:", report["finish_reason"])
    print("Input SHA256:", report["input_sha256"])
    print("Assessment:", report["assessment_status"])
    print("Verification:", report["verification_status"])

    print(
        "Independent verification:",
        report["independent_verification"],
    )

    print(
        "Publication approved:",
        report["publication_approved"],
    )


def main():

    parser = argparse.ArgumentParser(
        description="Fact Assessment Integration Test"
    )

    parser.add_argument(
        "--research-id",
        default=DEFAULT_RESEARCH_ID,
    )

    parser.add_argument(
        "--batch",
        type=int,
        default=1,
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
    )

    args = parser.parse_args()

    engine = AssessmentEngine()

    payload = engine.load_input(
        args.research_id,
        args.batch,
    )

    path = engine.get_output_path(
        args.research_id,
        args.batch,
    )

    prompt = build_assessment_prompt(payload)

    print("\n--- ASSESSMENT PLAN ---\n")

    print("Research ID:", args.research_id)
    print("Batch:", args.batch)
    print("Topic:", payload["topic"])
    print("Claims:", len(payload["claims"]))
    print("Sources:", len(payload["sources"]))

    print(
        "Supports:",
        sum(
            len(claim["supports"])
            for claim in payload["claims"]
        ),
    )

    print(
        "Input SHA256:",
        engine.calculate_hash(payload),
    )

    print("\n--- GENERATION CONFIG ---\n")

    print("Provider:", settings.llm_provider)
    print("Temperature:", settings.assessment_temperature)
    print("Max tokens:", settings.assessment_max_tokens)
    print("Thinking:", settings.assessment_thinking_level)

    print(
        "Total request bytes:",
        len(prompt.encode("utf-8"))
        + len(ASSESSMENT_SYSTEM_PROMPT.encode("utf-8")),
    )

    print("Output path:", path)
    print("Checkpoint exists:", path.exists())

    for claim in payload["claims"]:

        print(
            f'\n[{claim["claim_id"]}]',
            claim["text"],
        )

    if args.dry_run:

        print("\nDry run: PASSED")
        print("No API request was made.")

        return

    if path.exists():

        print("\nExisting checkpoint found.")
        print("Skipping API request.")

    else:

        print("\nStarting live assessment...")

        path = engine.run(
            args.research_id,
            args.batch,
        )

    report = json.loads(
        path.read_text(encoding="utf-8")
    )

    validate_saved_report(
        engine,
        payload,
        report,
    )

    print_report(report)

    print("\nSaved report:", path)
    print("Assessment integration: PASSED")
    print("Manual evidence review: REQUIRED")
    print("Independent verification: PENDING")


if __name__ == "__main__":

    setup_logger()

    try:
        main()
    finally:
        logger.complete()
