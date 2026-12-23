"""Validated Phase 2 -> Phase 3 handoff, with separate human draft approval.

Claim IDs alone cannot prove that free-form prose contains no new assertions.
Every section therefore requires a human content attestation before TTS.
Hashes detect changes; they are not signatures or independent fact checks.
"""

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from engines.phase2_author import approved, fingerprint, template, validate_script
from engines.verification_checkpoint import CheckpointInspector
from engines.verification_checkpoint_writer import AtomicCheckpointWriter
from engines.verification_pipeline_models import CheckpointStatus
from engines.verification_report_validator import ReportCheckpointValidator


class ScriptBundle(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    research_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    report_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    review_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    target_seconds: int = Field(ge=360, le=900)
    publication_approved: Literal[False]
    manual_review_required: Literal[True]
    sections: list[dict]
    draft_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    estimated_seconds: int = Field(ge=360, le=900)
    approved_claims: dict[str, str] = Field(min_length=1)

    @field_validator("publication_approved", "manual_review_required", mode="before")
    @classmethod
    def strict_flags(cls, value):
        if type(value) is not bool:
            raise ValueError("Safety flags must be JSON booleans")
        return value

    @model_validator(mode="after")
    def validate_draft(self):
        if any(not key.isascii() or not key.isdecimal() or str(int(key)) != key
               or int(key) < 1 or not value.strip()
               for key, value in self.approved_claims.items()):
            raise ValueError("Invalid approved claim ID or text")
        claims = {int(key): value for key, value in self.approved_claims.items()}
        draft = {"sections": self.sections}
        estimate = validate_script(draft, claims, self.target_seconds)
        if estimate != self.estimated_seconds or fingerprint(draft) != self.draft_sha256:
            raise ValueError("Draft hash or duration mismatch")
        return self


class SectionApproval(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    section_index: int = Field(ge=0)
    text_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    claim_ids: list[int]
    approved_claims_only: Literal[True]
    notes: str = Field(min_length=1)

    @field_validator("approved_claims_only", mode="before")
    @classmethod
    def strict_approval(cls, value):
        if value is not True:
            raise ValueError("Section requires explicit approval")
        return value


class ScriptApproval(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    schema_version: Literal["1.0"] = "1.0"
    research_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    script_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    narration_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    report_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    review_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    reviewer: str = Field(min_length=1)
    created_at: str = Field(min_length=1)
    language: Literal["vi-VN"] = "vi-VN"
    sections: list[SectionApproval] = Field(min_length=3)
    publication_approved: Literal[False] = False

    @field_validator("publication_approved", mode="before")
    @classmethod
    def strict_publication_flag(cls, value):
        if value is not False:
            raise ValueError("Script approval is not publication approval")
        return value


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_script_bundle(
    script_path: Path,
    validator: ReportCheckpointValidator | None = None,
) -> tuple[ScriptBundle, dict[str, str]]:
    validator = validator if validator is not None else ReportCheckpointValidator()
    root = validator.inspector.storage_dir
    path = Path(script_path).absolute()
    if path.resolve() != path or not path.is_relative_to(root / "scripts"):
        raise ValueError("Script must be in the managed storage tree without symlinks")
    raw = path.read_bytes()
    bundle = ScriptBundle.model_validate(CheckpointInspector.decode_json(raw))
    expected = (root / "scripts" / bundle.research_id / bundle.report_sha256
                / bundle.review_sha256 / str(bundle.target_seconds) / "script.json")
    if path != expected:
        raise ValueError("Script path does not match its provenance")
    checkpoint = validator.validate_report(bundle.research_id)
    if checkpoint.status != CheckpointStatus.VALID or checkpoint.sha256 != bundle.report_sha256:
        raise ValueError("Verification report is invalid or changed")
    report = validator.validate_report_payload(validator.read_snapshot(checkpoint), bundle.research_id)
    research = validator.validate_research(bundle.research_id)
    if (research.status != CheckpointStatus.VALID
            or validator.read_snapshot(research).get("target_duration") != bundle.target_seconds):
        raise ValueError("Script duration does not match the research target")
    review_path = root / "scripts" / bundle.research_id / bundle.report_sha256 / "review.json"
    if review_path.resolve() != review_path:
        raise ValueError("Review symlinks are not allowed")
    form = CheckpointInspector.decode_json(review_path.read_bytes())
    claims = approved(template(report, checkpoint.sha256), form)
    if (fingerprint(form) != bundle.review_sha256
            or bundle.approved_claims != {str(key): value for key, value in claims.items()}):
        raise ValueError("Claim review changed or does not match the script")
    narration_path = path.with_name("narration.txt")
    if narration_path.resolve() != narration_path:
        raise ValueError("Narration symlinks are not allowed")
    narration = narration_path.read_bytes()
    expected_narration = ("\n\n".join(s["text"].strip() for s in bundle.sections) + "\n").encode("utf-8")
    if narration != expected_narration:
        raise ValueError("Narration does not match script sections")
    hashes = dict(script_sha256=digest(raw), narration_sha256=digest(narration))
    return bundle, hashes


def validate_approval(bundle: ScriptBundle, hashes: dict[str, str], approval: ScriptApproval) -> None:
    for key, value in dict(**hashes, research_id=bundle.research_id,
                           report_sha256=bundle.report_sha256,
                           review_sha256=bundle.review_sha256).items():
        if getattr(approval, key) != value:
            raise ValueError("Script approval provenance mismatch")
    if len(approval.sections) != len(bundle.sections):
        raise ValueError("Every section requires manual approval")
    for index, (section, decision) in enumerate(zip(bundle.sections, approval.sections)):
        if (decision.section_index != index
                or decision.text_sha256 != digest(section["text"].encode("utf-8"))
                or decision.claim_ids != section["claim_ids"]):
            raise ValueError("Section approval does not match the draft")


def save_approval(
    script_path: Path, reviewer: str, notes: list[str],
    *, expected_hashes: dict[str, str] | None = None,
) -> Path:
    from core.operation_lock import storage_operation_lock

    validator = ReportCheckpointValidator()
    with storage_operation_lock(validator.inspector.storage_dir):
        return _save_approval(script_path, reviewer, notes, expected_hashes)


def _save_approval(script_path, reviewer, notes, expected_hashes):
    bundle, hashes = load_script_bundle(script_path)
    if expected_hashes is not None and hashes != expected_hashes:
        raise ValueError("Draft changed during manual review")
    if len(notes) != len(bundle.sections):
        raise ValueError("Every section requires review notes")
    approval = ScriptApproval(
        **hashes, research_id=bundle.research_id, report_sha256=bundle.report_sha256,
        review_sha256=bundle.review_sha256, reviewer=reviewer,
        created_at=datetime.now(timezone.utc).isoformat(),
        sections=[SectionApproval(
            section_index=index, text_sha256=digest(section["text"].encode("utf-8")),
            claim_ids=section["claim_ids"], approved_claims_only=True, notes=note,
        ) for index, (section, note) in enumerate(zip(bundle.sections, notes))],
    )
    validate_approval(bundle, hashes, approval)
    # Re-read provenance after an interactive review; never overwrite approval.
    current, current_hashes = load_script_bundle(script_path)
    validate_approval(current, current_hashes, approval)
    return AtomicCheckpointWriter.write(
        Path(script_path).with_name("script_approval.json"), approval.model_dump(mode="json"),
    )


def load_approved_script(script_path: Path) -> tuple[ScriptBundle, ScriptApproval]:
    bundle, hashes = load_script_bundle(script_path)
    approval_path = Path(script_path).absolute().with_name("script_approval.json")
    if approval_path.resolve() != approval_path:
        raise ValueError("Approval symlinks are not allowed")
    approval = ScriptApproval.model_validate(CheckpointInspector.decode_json(approval_path.read_bytes()))
    validate_approval(bundle, hashes, approval)
    return bundle, approval