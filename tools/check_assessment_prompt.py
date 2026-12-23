
import argparse
import json
import re

from config.settings import settings

from engines.assessment_input import AssessmentInputBuilder

from prompts.assessment import (
    ASSESSMENT_PROMPT_VERSION,
    ASSESSMENT_SYSTEM_PROMPT,
    build_assessment_prompt,
)


def main():

    parser = argparse.ArgumentParser(
        description="Assessment Prompt Integration Test"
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

    parser.add_argument(
        "--show-prompt",
        action="store_true",
    )

    args = parser.parse_args()

    if not re.fullmatch(
        r"[a-f0-9]{32}",
        args.research_id,
    ):
        raise ValueError("Invalid research ID")

    if args.batch < 1:
        raise ValueError("Invalid batch ID")

    path = (
        settings.storage_dir
        / "verification"
        / "assessment_input"
        / args.research_id
        / f"batch_{args.batch:03d}.json"
    )

    payload = json.loads(
        path.read_text(encoding="utf-8")
    )

    if payload["research_id"] != args.research_id:
        raise ValueError("Research ID mismatch")

    if payload["batch_id"] != args.batch:
        raise ValueError("Batch ID mismatch")

    builder = AssessmentInputBuilder()

    quality_report = builder.load_quality(
        args.research_id,
        args.batch,
    )

    expected_payload = builder.build_payload(
        quality_report
    )

    if payload != expected_payload:
        raise ValueError("Input checkpoint mismatch")

    prompt = build_assessment_prompt(payload)

    system_bytes = len(
        ASSESSMENT_SYSTEM_PROMPT.encode("utf-8")
    )

    prompt_bytes = len(
        prompt.encode("utf-8")
    )

    payload_bytes = len(
        builder.serialize(payload).encode("utf-8")
    )

    total_bytes = system_bytes + prompt_bytes

    print("\n--- ASSESSMENT PROMPT ---\n")

    print("Version:", ASSESSMENT_PROMPT_VERSION)
    print("Research ID:", args.research_id)
    print("Batch:", args.batch)
    print("Topic:", payload["topic"])

    print(
        "Claim IDs:",
        [
            claim["claim_id"]
            for claim in payload["claims"]
        ],
    )

    print("Claims:", len(payload["claims"]))
    print("Sources:", len(payload["sources"]))

    print(
        "Supports:",
        sum(
            len(claim["supports"])
            for claim in payload["claims"]
        ),
    )

    print("\n--- PROMPT SIZE ---\n")

    print("System prompt bytes:", system_bytes)
    print("User prompt bytes:", prompt_bytes)
    print("Payload bytes:", payload_bytes)
    print("Total request text bytes:", total_bytes)

    print(
        "Prompt overhead bytes:",
        total_bytes - payload_bytes,
    )

    if args.show_prompt:

        print("\n--- SYSTEM PROMPT ---\n")
        print(ASSESSMENT_SYSTEM_PROMPT)

        print("\n--- USER PROMPT ---\n")
        print(prompt)

    print("\nAssessment prompt: PASSED")
    print("Independent verification: PENDING")
    print("No API request was made.")


if __name__ == "__main__":

    main()
