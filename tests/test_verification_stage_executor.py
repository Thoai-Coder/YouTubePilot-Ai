from itertools import product
from unittest.mock import Mock

import pytest
from engines.verification_stage_executor import (
    BaseStageExecutor, StageExecutionBlockedError, StageExecutionError,
)
from engines.verification_execution_models import StageExecutionStatus as Result
from engines.verification_pipeline_models import (
    PipelineStage as Stage, PipelineOptions, StageCheckpoint,
    CheckpointStatus as Status, ExecutionAction as Action, PlannedStage,
    API_STAGES, BATCH_STAGES,
)

RID = 'a' * 32

class DummyExecutor(BaseStageExecutor):
    def __init__(self, stage=Stage.MAPPING):
        super().__init__()
        self._stage = stage
        self.engine = Mock()

    @property
    def stage(self):
        return self._stage

    def execute_stage(self, options, checkpoint):
        self.engine(options, checkpoint)


def checkpoint(e, stage, status, batch=None, digest='a'):
    return StageCheckpoint(
        stage=stage, batch_id=batch,
        path=str(e.inspector.get_checkpoint_path(RID, stage, batch)),
        status=status, sha256=digest * 64 if status == Status.VALID else None,
    )


@pytest.mark.parametrize('stage,action,dry,allow', [
    (s,a,d,p) for s,a,d,p in product(Stage,Action,(False,True),(False,True))
    if not (s == Stage.RESEARCH and a == Action.EXECUTE)
])
def test_permissions(stage, action, dry, allow):
    e = DummyExecutor(stage)
    c = checkpoint(e, stage, Status.VALID if action == Action.REUSE else Status.MISSING,
                   1 if stage in BATCH_STAGES else None)
    p = PlannedStage(checkpoint=c, action=action, reason='test')
    o = PipelineOptions(research_id=RID, dry_run=dry, allow_api=allow)
    blocked = dry or action == Action.BLOCKED or (action == Action.EXECUTE and stage in API_STAGES and not allow)
    if blocked:
        with pytest.raises(StageExecutionBlockedError):
            e.validate_permissions(o,p)
    else:
        e.validate_permissions(o,p)
    e.engine.assert_not_called()


@pytest.mark.parametrize('kind', ['stage','path','research'])
def test_identity(kind):
    e = DummyExecutor()
    c = checkpoint(e, Stage.SOURCE_QUALITY if kind == 'stage' else Stage.MAPPING, Status.MISSING, 1)
    if kind == 'path':
        c.path = '/tmp/wrong.json'
    o = PipelineOptions(research_id='b'*32 if kind == 'research' else RID)
    p = PlannedStage(checkpoint=c, action=Action.EXECUTE, reason='test')
    with pytest.raises(StageExecutionBlockedError):
        e.validate_permissions(o,p)


@pytest.mark.parametrize('status', list(Status))
def test_dependency_status(status):
    e = DummyExecutor()
    c = checkpoint(e, Stage.EVIDENCE, status, 1)
    e.planner.validate_checkpoint = Mock(return_value=c)
    o = PipelineOptions(research_id=RID)
    if status == Status.VALID:
        assert e.require_valid_dependency(o, Stage.EVIDENCE, 1) == c
    else:
        with pytest.raises(StageExecutionBlockedError):
            e.require_valid_dependency(o, Stage.EVIDENCE, 1)


@pytest.mark.parametrize('scenario,expected,calls', [
    ('success',Result.COMPLETED,1), ('reuse',Result.REUSED,0),
    ('dry',Result.BLOCKED,0), ('blocked',Result.BLOCKED,0),
    ('existing',Result.BLOCKED,0), ('reuse_missing',Result.BLOCKED,0),
    ('reuse_changed',Result.BLOCKED,0), ('dependency',Result.BLOCKED,0),
    ('engine_error',Result.FAILED,1), ('missing_output',Result.FAILED,1),
    ('changed_dependency',Result.FAILED,1), ('validator_error',Result.FAILED,0),
    ('snapshot_error',Result.FAILED,1), ('post_dependency',Result.FAILED,1),
    ('wrong_path',Result.FAILED,0), ('wrong_batch',Result.FAILED,0),
])
def test_lifecycle(scenario, expected, calls):
    e = DummyExecutor()
    m = checkpoint(e, Stage.MAPPING, Status.MISSING, 1)
    v = checkpoint(e, Stage.MAPPING, Status.VALID, 1)
    d = checkpoint(e, Stage.EVIDENCE, Status.VALID, 1, 'b')
    action = Action.REUSE if scenario.startswith('reuse') else Action.BLOCKED if scenario == 'blocked' else Action.EXECUTE
    p = PlannedStage(checkpoint=v if action == Action.REUSE else m, action=action, reason='test')
    o = PipelineOptions(research_id=RID, dry_run=scenario == 'dry')
    e.validate_dependencies = Mock(return_value=[d])
    e.validator.read_snapshot = Mock(return_value={})
    e.validate_checkpoint = Mock(side_effect=[m,v])
    if scenario in ('reuse','existing'):
        e.validate_checkpoint = Mock(return_value=v)
    elif scenario == 'reuse_missing':
        e.validate_checkpoint = Mock(return_value=m)
    elif scenario == 'reuse_changed':
        e.validate_checkpoint = Mock(return_value=v.model_copy(update={'sha256':'c'*64}))
    elif scenario == 'dependency':
        e.validate_dependencies.side_effect = StageExecutionBlockedError('blocked')
    elif scenario == 'engine_error':
        e.engine.side_effect = RuntimeError('test')
    elif scenario == 'missing_output':
        e.validate_checkpoint.side_effect = [m,m]
    elif scenario == 'changed_dependency':
        e.validate_dependencies.side_effect = [[d],[d.model_copy(update={'sha256':'d'*64})]]
    elif scenario == 'validator_error':
        e.validate_checkpoint.side_effect = RuntimeError('test')
    elif scenario == 'snapshot_error':
        e.validator.read_snapshot.side_effect = ValueError('test')
    elif scenario == 'post_dependency':
        e.validate_dependencies.side_effect = [[d],StageExecutionBlockedError('test')]
    elif scenario == 'wrong_path':
        e.validate_checkpoint.side_effect = [m.model_copy(update={'path':'/tmp/wrong.json'})]
    elif scenario == 'wrong_batch':
        e.validate_checkpoint.side_effect = [m.model_copy(update={'batch_id':2})]
    result = e.run(o,p)
    assert result.status == expected
    assert e.engine.call_count == calls
    assert result.elapsed_seconds >= 0
    assert bool(result.error_type) == (expected == Result.FAILED)


@pytest.mark.parametrize('kind', ['duplicate','invalid'])
def test_fingerprint_rejects(kind):
    e = DummyExecutor()
    d = checkpoint(e, Stage.EVIDENCE, Status.VALID if kind == 'duplicate' else Status.MISSING, 1)
    with pytest.raises(StageExecutionError):
        e.dependency_fingerprint([d,d] if kind == 'duplicate' else [d])
