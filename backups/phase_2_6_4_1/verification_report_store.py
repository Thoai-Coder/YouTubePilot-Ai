
import hashlib
import hmac
import json
import os
import re

from pathlib import Path
from tempfile import NamedTemporaryFile

from config.settings import settings
from core.logger import logger

from engines.script_safety import ScriptSafetyPolicy

from engines.verification_report_models import (
    VerificationReport,
)


class VerificationReportStore:

    FORMAT_VERSION = "1.0"
    HASH_ALGORITHM = "sha256"

    ENVELOPE_FIELDS = {
        "format_version",
        "hash_algorithm",
        "report_sha256",
        "report",
    }

    def __init__(
        self,
        root: Path | None = None,
    ):

        self.root = (
            Path(root)
            if root is not None
            else (
                settings.storage_dir
                / "verification"
                / "reports"
            )
        )

    @staticmethod
    def validate_research_id(
        research_id: str,
    ):

        if (
            not isinstance(research_id, str)
            or not re.fullmatch(
                r"[a-f0-9]{32}",
                research_id,
            )
        ):

            raise ValueError(
                "Invalid research ID"
            )

    def get_output_path(
        self,
        research_id: str,
    ) -> Path:

        self.validate_research_id(
            research_id
        )

        return (
            self.root
            / f"{research_id}.json"
        )

    @staticmethod
    def canonical_json(
        data: dict,
    ) -> bytes:

        return json.dumps(
            data,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")

    @classmethod
    def calculate_hash(
        cls,
        data: dict,
    ) -> str:

        return hashlib.sha256(
            cls.canonical_json(data)
        ).hexdigest()

    @staticmethod
    def validate_policy(
        report: VerificationReport,
    ):

        if (
            report.policy_version
            != ScriptSafetyPolicy.VERSION
        ):

            raise ValueError(
                "Unsupported or pending policy version"
            )

        if report.publication_approved:

            raise ValueError(
                "Publication must not be approved"
            )

        if report.independent_verification:

            raise ValueError(
                "Unexpected independent verification"
            )

        if not report.manual_review_required:

            raise ValueError(
                "Manual review must remain required"
            )

        for claim in report.claims:

            if claim.effective_script_action not in {
                "review",
                "exclude",
            }:

                raise ValueError(
                    "Unsafe effective script action"
                )

            if not claim.policy_flags:

                raise ValueError(
                    "Missing policy flags"
                )

            if not claim.policy_reasons:

                raise ValueError(
                    "Missing policy reasons"
                )

            if "policy_pending" in claim.policy_flags:

                raise ValueError(
                    "Claim policy is still pending"
                )

        expected = ScriptSafetyPolicy().apply(
            report
        )

        if expected != report:

            raise ValueError(
                "Report policy consistency mismatch"
            )

    def build_envelope(
        self,
        report: VerificationReport,
    ) -> dict:

        if not isinstance(
            report,
            VerificationReport,
        ):

            raise TypeError(
                "Expected VerificationReport"
            )

        validated = (
            VerificationReport.model_validate(
                report.model_dump(mode="json")
            )
        )

        self.validate_policy(validated)

        data = validated.model_dump(
            mode="json"
        )

        return {
            "format_version": (
                self.FORMAT_VERSION
            ),
            "hash_algorithm": (
                self.HASH_ALGORITHM
            ),
            "report_sha256": (
                self.calculate_hash(data)
            ),
            "report": data,
        }

    def validate_envelope(
        self,
        envelope: dict,
        research_id: str,
    ) -> VerificationReport:

        self.validate_research_id(
            research_id
        )

        if not isinstance(envelope, dict):

            raise ValueError(
                "Invalid report envelope"
            )

        if set(envelope) != self.ENVELOPE_FIELDS:

            raise ValueError(
                "Invalid envelope fields"
            )

        if (
            envelope["format_version"]
            != self.FORMAT_VERSION
        ):

            raise ValueError(
                "Unsupported report format"
            )

        if (
            envelope["hash_algorithm"]
            != self.HASH_ALGORITHM
        ):

            raise ValueError(
                "Unsupported hash algorithm"
            )

        stored_hash = envelope["report_sha256"]

        if (
            not isinstance(stored_hash, str)
            or not re.fullmatch(
                r"[a-f0-9]{64}",
                stored_hash,
            )
        ):

            raise ValueError(
                "Invalid report SHA256"
            )

        data = envelope["report"]

        if not isinstance(data, dict):

            raise ValueError(
                "Invalid report payload"
            )

        actual_hash = self.calculate_hash(data)

        if not hmac.compare_digest(
            stored_hash,
            actual_hash,
        ):

            raise ValueError(
                "Verification report SHA256 mismatch"
            )

        report = (
            VerificationReport.model_validate(data)
        )

        if report.research_id != research_id:

            raise ValueError(
                "Verification report research ID mismatch"
            )

        self.validate_policy(report)

        return report

    @staticmethod
    def sync_directory(
        directory: Path,
    ):

        fd = os.open(
            directory,
            os.O_RDONLY | os.O_DIRECTORY,
        )

        try:

            os.fsync(fd)

        finally:

            os.close(fd)

    def save_report(
        self,
        report: VerificationReport,
    ) -> Path:

        envelope = self.build_envelope(
            report
        )

        path = self.get_output_path(
            report.research_id
        )

        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        if path.exists():

            raise FileExistsError(
                f"Report already exists: {path}"
            )

        temp_path = None

        try:

            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=path.parent,
                prefix=f".{path.stem}.",
                suffix=".tmp",
                delete=False,
            ) as temp:

                temp_path = Path(temp.name)

                json.dump(
                    envelope,
                    temp,
                    ensure_ascii=False,
                    indent=2,
                    allow_nan=False,
                )

                temp.write("\n")
                temp.flush()

                os.fsync(temp.fileno())

            # Atomic publication.
            # Fails if destination already exists.

            path.hardlink_to(temp_path)

            self.sync_directory(path.parent)

        finally:

            if temp_path is not None:

                temp_path.unlink(
                    missing_ok=True
                )

        logger.success(
            "Verification report saved | "
            "Research: {} | SHA256: {} | Path: {}",
            report.research_id,
            envelope["report_sha256"],
            path,
        )

        return path

    def load_report(
        self,
        research_id: str,
    ) -> VerificationReport:

        path = self.get_output_path(
            research_id
        )

        with path.open(
            "r",
            encoding="utf-8",
        ) as file:

            envelope = json.load(file)

        report = self.validate_envelope(
            envelope,
            research_id,
        )

        logger.success(
            "Verification report loaded | "
            "Research: {} | Claims: {}",
            research_id,
            len(report.claims),
        )

        return report
