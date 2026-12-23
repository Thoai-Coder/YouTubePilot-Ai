from collections import Counter
from datetime import datetime, timezone
from engines.verification_pipeline_models import PipelineStage as Stage, API_STAGES
def require(ok,msg):
    if not ok: raise RuntimeError(msg)
def safe_path(path,base):
    from pathlib import Path
    p=Path(path).absolute()
    require(p.resolve()==p and p.is_relative_to(base),"Unsafe path")
    return p
def disabled(*args,**kwargs):
    raise PermissionError("API disabled")
def normalize(validator, data, paid):
    candidates = validator.verification_engine.extract_claims(data)
    result = paid(validator.verification_engine.normalize_claims, topic=data["topic"], claims=candidates)
    by_id = {c.id: c for c in candidates}
    claims = []
    for i, c in enumerate(result.claims, 1):
        ids = sorted({sid for cid in c.candidate_ids for sid in by_id[cid].source_ids})
        claims.append(dict(c.model_dump(mode="json"), id=i, source_ids=ids, status="unverified"))
    dropped = result.discarded_candidate_ids
    payload = dict(schema_version="1.0", research_id=data["research_id"], topic=data["topic"],
                   created_at=datetime.now(timezone.utc).isoformat(),
                   research_path=f"storage/research/{data['research_id']}.json",
                   candidate_count=len(candidates), normalized_count=len(claims),
                   discarded_count=len(dropped), discarded_candidate_ids=dropped,
                   categories=dict(Counter(c["category"] for c in claims)),
                   priorities=dict(Counter(c["priority"] for c in claims)),
                   claims=claims, verification_status="pending")
    validator.validate_normalization_payload(payload, data, candidates)
    return payload

def executor_class(writer, paid):
    from engines.verification_stage_executor import BaseStageExecutor
    from engines.evidence_mapping import EvidenceMapper
    from engines.source_quality import SourceQualityEngine
    from engines.assessment_input import AssessmentInputBuilder
    from engines.assessment import AssessmentEngine

    class Executor(BaseStageExecutor):
        def __init__(self, stage, validator, *, reuse_only=False):
            super().__init__(validator=validator)
            self._stage = stage
            self.reuse_only = reuse_only
            self.attempted = False

        @property
        def stage(self):
            return self._stage

        def execute_stage(self, options, checkpoint):
            self.attempted = True
            require(not self.reuse_only, "Cấm chạy engine khi kiểm thử tái sử dụng")
            stage, batch = checkpoint.stage, checkpoint.batch_id
            require(stage == self.stage and not options.dry_run and stage != Stage.RESEARCH,
                    "Sai điều kiện chạy stage")
            require(stage not in API_STAGES or options.allow_api, "API chưa được phép")
            v = self.validator
            target = safe_path(checkpoint.path, self.inspector.storage_dir)
            require(not target.exists(), f"Không ghi đè {target}")

            def read(parent, number=None):
                return v.read_snapshot(self.require_valid_dependency(options, parent, number))

            if stage == Stage.NORMALIZATION:
                payload = normalize(v, read(Stage.RESEARCH), paid)
            elif stage == Stage.EVIDENCE:
                norm = read(Stage.NORMALIZATION)
                group = next(g for g in v.build_expected_batches(norm) if g.batch_id == batch)
                response = paid(v.evidence_engine.search_batch, topic=norm["topic"], batch=group)
                payload = v.evidence_engine.build_evidence_report(
                    research_id=options.research_id, topic=norm["topic"], batch=group, result=response)
            elif stage == Stage.MAPPING:
                payload = EvidenceMapper().map_report(read(Stage.EVIDENCE, batch))
            elif stage == Stage.SOURCE_QUALITY:
                payload = SourceQualityEngine().assess_report(read(Stage.MAPPING, batch))
            elif stage == Stage.ASSESSMENT_INPUT:
                payload = AssessmentInputBuilder().build_payload(read(Stage.SOURCE_QUALITY, batch))
            elif stage == Stage.ASSESSMENT:
                engine = AssessmentEngine()
                data = read(Stage.ASSESSMENT_INPUT, batch)
                result, response = paid(engine.assess_batch, payload=data)
                payload = engine.build_report(payload=data, result=result, response=response)
            elif stage == Stage.REPORT:
                payload = v.report_store.build_envelope(v.report_builder.build_report(options.research_id))
            else:
                raise ValueError(f"Stage chưa hỗ trợ {stage}")
            writer.write(target, payload)

    return Executor


def registry(writer, paid=disabled):
    base=executor_class(writer,paid)
    def make(stage):
        class BoundExecutor(base):
            def __init__(self,validator,**kwargs):
                super().__init__(stage,validator,**kwargs)
        BoundExecutor.__name__=stage.name.title().replace("_","")+"Executor"
        return BoundExecutor
    return {stage: make(stage) for stage in Stage}
