
from collections import Counter

from core.logger import logger

from engines.verification_report_models import (
    VerificationClaim,
    VerificationSource,
    VerificationReport,
)


class ScriptSafetyPolicy:

    VERSION = "1.0"

    @staticmethod
    def evaluate_claim(
        claim: VerificationClaim,
        sources: dict[str, VerificationSource],
    ) -> VerificationClaim:

        flags = []
        reasons = []

        def add_flag(code: str, reason: str):

            if code not in flags:
                flags.append(code)
                reasons.append(reason)

        # ---------------------------------
        # Independent verification
        # ---------------------------------

        if not claim.independent_verification:

            add_flag(
                "independent_verification_pending",
                "Nhận định chưa được xác minh độc lập.",
            )

        # ---------------------------------
        # Assessment status
        # ---------------------------------

        if claim.status == "partially_supported":

            add_flag(
                "partial_support",
                "Bằng chứng chỉ hỗ trợ một phần nhận định.",
            )

        elif claim.status == "disputed":

            add_flag(
                "disputed_claim",
                "Nhận định đang có tranh cãi.",
            )

        elif claim.status == "unsupported":

            add_flag(
                "unsupported_claim",
                "Chưa có đủ bằng chứng hỗ trợ nhận định.",
            )

        elif claim.status == "contradicted":

            add_flag(
                "contradicted_claim",
                "Nhận định bị bằng chứng bác bỏ.",
            )

        elif claim.status == "unverified":

            add_flag(
                "unverified_claim",
                "Nhận định chưa được đánh giá đầy đủ.",
            )

        # ---------------------------------
        # Claim category and priority
        # ---------------------------------

        if claim.category == "hypothesis":

            add_flag(
                "hypothesis_claim",
                "Không được trình bày giả thuyết "
                "như sự thật đã được chứng minh.",
            )

        if claim.category == "disputed":

            add_flag(
                "disputed_category",
                "Nội dung liên quan đến tranh luận "
                "cần được kiểm tra ngữ cảnh.",
            )

        if claim.priority == "high":

            add_flag(
                "high_priority_claim",
                "Nhận định có mức ưu tiên xác minh cao.",
            )

        # ---------------------------------
        # Assessment confidence
        # ---------------------------------

        if claim.confidence == "low":

            add_flag(
                "low_confidence",
                "Assessment có độ tin cậy thấp.",
            )

        # ---------------------------------
        # Original assessment action
        # ---------------------------------

        if claim.script_action == "exclude":

            add_flag(
                "assessment_excluded",
                "Assessment yêu cầu loại bỏ nhận định.",
            )

        elif claim.script_action == "review":

            add_flag(
                "assessment_review_required",
                "Assessment yêu cầu kiểm tra thủ công.",
            )

        elif claim.script_action == "qualify":

            add_flag(
                "qualified_wording_required",
                "Nhận định cần được diễn đạt "
                "kèm điều kiện và giới hạn.",
            )

        # ---------------------------------
        # Evidence references
        # ---------------------------------

        supporting_ids = set(
            claim.supporting_source_ids
        )

        contradicting_ids = set(
            claim.contradicting_source_ids
        )

        referenced_ids = (
            supporting_ids | contradicting_ids
        )

        if not supporting_ids:

            add_flag(
                "no_supporting_sources",
                "Không có nguồn hỗ trợ được tham chiếu.",
            )

        if contradicting_ids:

            add_flag(
                "contradicting_evidence",
                "Có nguồn được Assessment phân loại "
                "là bằng chứng phản biện.",
            )

        if supporting_ids & contradicting_ids:

            add_flag(
                "mixed_source_stance",
                "Một hoặc nhiều nguồn được tham chiếu "
                "ở cả hai phía; cần kiểm tra ngữ cảnh.",
            )

        # ---------------------------------
        # Source quality
        # ---------------------------------

        referenced_sources = []

        for source_id in sorted(referenced_ids):

            if source_id not in sources:

                raise ValueError(
                    f"Unknown policy source: {source_id}"
                )

            source = sources[source_id]

            if source.batch_id != claim.batch_id:

                raise ValueError(
                    "Cross-batch policy source reference"
                )

            referenced_sources.append(source)

        if any(
            not source.content_verified
            for source in referenced_sources
        ):

            add_flag(
                "source_content_unverified",
                "Chưa đối chiếu nội dung tài liệu gốc.",
            )

        if any(
            not source.destination_verified
            for source in referenced_sources
        ):

            add_flag(
                "source_destination_unverified",
                "Chưa xác minh địa chỉ đích của nguồn.",
            )

        if any(
            source.review_priority == "review"
            for source in referenced_sources
        ):

            add_flag(
                "source_review_required",
                "Có nguồn được phân loại cần xem xét.",
            )

        if any(
            "potential_conflict_of_interest"
            in source.flags
            for source in referenced_sources
        ):

            add_flag(
                "potential_conflict_of_interest",
                "Có nguồn mang dấu hiệu "
                "xung đột lợi ích tiềm ẩn.",
            )

        if any(
            "peer_review_not_confirmed"
            in source.flags
            for source in referenced_sources
        ):

            add_flag(
                "peer_review_not_confirmed",
                "Có nguồn chưa xác nhận "
                "tình trạng bình duyệt khoa học.",
            )

        if any(
            "original_source_required"
            in source.flags
            for source in referenced_sources
        ):

            add_flag(
                "original_source_required",
                "Cần tìm và đối chiếu tài liệu gốc.",
            )

        if any(
            source.category == "unknown"
            for source in referenced_sources
        ):

            add_flag(
                "unknown_source_type",
                "Có nguồn chưa xác định được loại.",
            )

        # ---------------------------------
        # Evidence limitations
        # ---------------------------------

        if claim.limitations:

            add_flag(
                "evidence_limitations_present",
                "Cần xem xét các giới hạn bằng chứng "
                "trước khi sử dụng nhận định.",
            )

        # ---------------------------------
        # Fail-closed decision
        # ---------------------------------

        if (
            claim.script_action == "exclude"
            or claim.effective_script_action == "exclude"
            or claim.status in {
                "unsupported",
                "contradicted",
            }
        ):

            effective_action = "exclude"

            add_flag(
                "policy_excluded",
                "Policy không cho phép sử dụng nhận định.",
            )

        else:

            effective_action = "review"

            add_flag(
                "manual_review_required",
                "Cần kiểm tra thủ công trước khi "
                "cho phép sử dụng nhận định.",
            )

        # ---------------------------------
        # Preserve original assessment
        # ---------------------------------

        data = claim.model_dump()

        data.update(
            {
                "effective_script_action": (
                    effective_action
                ),
                "policy_flags": flags,
                "policy_reasons": reasons,
                "manual_review_required": True,
                "independent_verification": False,
                "publication_approved": False,
            }
        )

        return VerificationClaim.model_validate(data)

    def apply(
        self,
        report: VerificationReport,
    ) -> VerificationReport:

        report = VerificationReport.model_validate(
            report.model_dump()
        )

        source_map = {
            source.source_id: source
            for source in report.sources
        }

        if len(source_map) != len(report.sources):

            raise ValueError(
                "Duplicate policy source IDs"
            )

        claims = [
            self.evaluate_claim(
                claim,
                source_map,
            )
            for claim in report.claims
        ]

        data = report.model_dump()

        data.update(
            {
                "policy_version": self.VERSION,
                "claims": [
                    claim.model_dump()
                    for claim in claims
                ],
                "manual_review_required": True,
                "independent_verification": False,
                "publication_approved": False,
                "verification_status": "pending",
            }
        )

        result = VerificationReport.model_validate(
            data
        )

        actions = Counter(
            claim.effective_script_action
            for claim in result.claims
        )

        logger.success(
            "Script Safety Policy applied | "
            "Version: {} | Claims: {} | Actions: {}",
            self.VERSION,
            len(result.claims),
            dict(actions),
        )

        return result
