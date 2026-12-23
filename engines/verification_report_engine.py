
from core.logger import logger

from engines.verification_report import (
    VerificationReportBuilder,
)

from engines.verification_report_models import (
    VerificationReport,
)

from engines.verification_report_store import (
    VerificationReportStore,
)


class VerificationReportEngine:

    def __init__(
        self,
        builder=None,
        store=None,
    ):

        self.builder = (
            builder
            if builder is not None
            else VerificationReportBuilder()
        )

        self.store = (
            store
            if store is not None
            else VerificationReportStore()
        )


    @staticmethod
    def comparable_payload(
        report: VerificationReport,
    ) -> dict:

        data = report.model_dump(
            mode="json"
        )

        # Ignore the creation timestamp without
        # modifying the original payload.

        return {
            key: value
            for key, value in data.items()
            if key != "created_at"
        }


    def validate_consistency(
        self,
        saved: VerificationReport,
        current: VerificationReport,
    ):

        if (
            saved.research_id
            != current.research_id
        ):

            raise ValueError(
                "Report research identity mismatch"
            )

        saved_payload = (
            self.comparable_payload(saved)
        )

        current_payload = (
            self.comparable_payload(current)
        )

        if saved_payload != current_payload:

            raise ValueError(
                "Saved verification report does "
                "not match current checkpoints"
            )

    def load_existing(
        self,
        research_id: str,
    ) -> VerificationReport:

        saved = self.store.load_report(
            research_id
        )

        current = self.builder.build_report(
            research_id
        )

        self.validate_consistency(
            saved,
            current,
        )

        logger.success(
            "Existing verification report reused | "
            "Research: {} | Claims: {}",
            research_id,
            len(saved.claims),
        )

        return saved

    def run(
        self,
        research_id: str,
    ) -> VerificationReport:

        path = self.store.get_output_path(
            research_id
        )

        if path.exists():

            return self.load_existing(
                research_id
            )

        report = self.builder.build_report(
            research_id
        )

        if report.research_id != research_id:

            raise ValueError(
                "Built report research ID mismatch"
            )

        try:

            self.store.save_report(report)

        except FileExistsError:

            # Another process may have
            # created the checkpoint.

            return self.load_existing(
                research_id
            )

        loaded = self.store.load_report(
            research_id
        )

        if loaded != report:

            raise ValueError(
                "Saved report roundtrip mismatch"
            )

        logger.success(
            "Verification report completed | "
            "Research: {} | Claims: {} | Sources: {}",
            research_id,
            len(loaded.claims),
            len(loaded.sources),
        )

        return loaded
