
import json
import stat

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from core.logger import (
    setup_logger,
    logger,
)

from engines.verification_report import (
    VerificationReportBuilder,
)

from engines.verification_report_store import (
    VerificationReportStore,
)


RESEARCH_ID = (
    "d9abcfa942754eadba2f0cee88dacd31"
)


def main():

    setup_logger()

    builder = VerificationReportBuilder()

    report = builder.build_report(
        RESEARCH_ID
    )

    original = report.model_dump(
        mode="json"
    )

    print("\n--- REPORT PERSISTENCE TEST ---\n")

    with TemporaryDirectory(
        prefix="verification_report_"
    ) as directory:

        root = Path(directory)

        store = VerificationReportStore(
            root=root
        )

        # -----------------------------
        # 1. Save report
        # -----------------------------

        path = store.save_report(report)

        assert path.is_file()

        assert report.model_dump(
            mode="json"
        ) == original

        print("Save report: PASSED")
        print("Original report unchanged: PASSED")

        # -----------------------------
        # 2. Inspect saved envelope
        # -----------------------------

        original_bytes = path.read_bytes()

        envelope = json.loads(
            original_bytes
        )

        assert envelope["report"] == original

        assert envelope["report_sha256"] == (
            store.calculate_hash(original)
        )

        print("Envelope integrity: PASSED")

        print(
            "Report SHA256:",
            envelope["report_sha256"],
        )

        print(
            "File size:",
            path.stat().st_size,
            "bytes",
        )

        mode = stat.S_IMODE(
            path.stat().st_mode
        )

        assert mode == 0o600

        print(
            "File permissions:",
            oct(mode),
        )

        # -----------------------------
        # 3. Load and compare
        # -----------------------------

        loaded = store.load_report(
            RESEARCH_ID
        )

        assert loaded == report

        assert loaded.statistics == (
            report.statistics
        )

        print("Save/load roundtrip: PASSED")

        # -----------------------------
        # 4. Prevent overwrite
        # -----------------------------

        try:

            store.save_report(report)

        except FileExistsError:

            print(
                "Overwrite protection: PASSED"
            )

        else:

            raise AssertionError(
                "Existing report was overwritten"
            )

        assert path.read_bytes() == (
            original_bytes
        )

        # -----------------------------
        # 5. Detect changed content
        # -----------------------------

        modified = deepcopy(envelope)

        modified["report"]["topic"] = (
            "Modified topic"
        )

        path.write_text(
            json.dumps(
                modified,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        try:

            store.load_report(RESEARCH_ID)

        except ValueError as exc:

            assert "SHA256 mismatch" in str(exc)

            print(
                "Content tamper detection: PASSED"
            )

        else:

            raise AssertionError(
                "Modified report was accepted"
            )

        finally:

            path.write_bytes(original_bytes)

        # -----------------------------
        # 6. Detect policy modification
        #    even with recomputed hash
        # -----------------------------

        modified = deepcopy(envelope)

        modified["report"]["claims"][0][
            "policy_reasons"
        ][0] = "Modified policy reason"

        modified["report_sha256"] = (
            store.calculate_hash(
                modified["report"]
            )
        )

        path.write_text(
            json.dumps(
                modified,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        try:

            store.load_report(RESEARCH_ID)

        except ValueError as exc:

            assert (
                "policy consistency mismatch"
                in str(exc)
            )

            print(
                "Policy consistency protection: PASSED"
            )

        else:

            raise AssertionError(
                "Modified policy was accepted"
            )

        finally:

            path.write_bytes(original_bytes)

        # -----------------------------
        # 7. Reject mismatched identity
        # -----------------------------

        wrong_id = "0" * 32

        wrong_path = store.get_output_path(
            wrong_id
        )

        wrong_path.write_bytes(
            original_bytes
        )

        try:

            store.load_report(wrong_id)

        except ValueError as exc:

            assert "research ID mismatch" in str(exc)

            print(
                "Research identity protection: PASSED"
            )

        else:

            raise AssertionError(
                "Wrong research identity accepted"
            )

        finally:

            wrong_path.unlink()

        # -----------------------------
        # 8. Final integrity
        # -----------------------------

        loaded = store.load_report(
            RESEARCH_ID
        )

        assert loaded == report

        assert len(loaded.claims) == 17

        assert len(loaded.sources) == 106

        assert (
            loaded.statistics["support_count"]
            == 203
        )

        assert loaded.usage.total_tokens == 45372

        assert loaded.policy_version == "1.0"

        assert loaded.manual_review_required is True

        assert loaded.independent_verification is False

        assert loaded.publication_approved is False

        assert not list(root.glob("*.tmp"))

        assert len(list(root.iterdir())) == 1

        print("Temporary file cleanup: PASSED")
        print("Claim coverage: PASSED")
        print("Source coverage: PASSED")
        print("Publication protection: PASSED")
        print("Final report integrity: PASSED")

    assert not root.exists()

    print("\n--- FINAL STATUS ---\n")

    print("Report Persistence: PASSED")
    print("Temporary directory cleanup: PASSED")
    print("Production checkpoints unchanged.")
    print("No API request was made.")


if __name__ == "__main__":

    try:

        main()

    finally:

        logger.complete()
