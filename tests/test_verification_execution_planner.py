from unittest.mock import Mock

import pytest

from engines.verification_execution_planner import (
    ExecutionPlanner,
)

from engines.verification_pipeline_models import (
    PipelineStage,
    CheckpointStatus,
    ExecutionAction,
    PipelineOptions,
    StageCheckpoint,
    PlannedStage,
    BATCH_STAGES,
    API_STAGES,
)


RID = "a" * 32

VALID = CheckpointStatus.VALID
MISSING = CheckpointStatus.MISSING
PRESENT = CheckpointStatus.PRESENT
INVALID = CheckpointStatus.INVALID
STALE = CheckpointStatus.STALE

REUSE = ExecutionAction.REUSE
EXECUTE = ExecutionAction.EXECUTE
BLOCKED = ExecutionAction.BLOCKED


def make_options(
    allow_api=False,
    dry_run=False,
):

    return PipelineOptions(
        research_id=RID,
        allow_api=allow_api,
        dry_run=dry_run,
    )


def make_checkpoint(
    stage,
    status=VALID,
    batch_id=None,
):

    return StageCheckpoint(
        stage=stage,
        batch_id=batch_id,
        path=(
            f"mock/{stage.value}/"
            f"{batch_id or RID}.json"
        ),
        status=status,
        reason="Test checkpoint",
        sha256=(
            "a" * 64
            if status == VALID
            else None
        ),
    )


def make_dependency(action):

    statuses = {
        REUSE: VALID,
        EXECUTE: MISSING,
        BLOCKED: INVALID,
    }

    return PlannedStage(
        checkpoint=make_checkpoint(
            PipelineStage.EVIDENCE,
            statuses[action],
            1,
        ),
        action=action,
        reason="Test dependency",
    )


@pytest.mark.parametrize(
    "status",
    list(CheckpointStatus),
)
@pytest.mark.parametrize(
    "dependency_action",
    list(ExecutionAction),
)
def test_decision_matrix(
    status,
    dependency_action,
):

    checkpoint = make_checkpoint(
        PipelineStage.MAPPING,
        status,
        1,
    )

    result = ExecutionPlanner.decide_action(
        checkpoint=checkpoint,
        options=make_options(
            allow_api=True
        ),
        dependencies=[
            make_dependency(
                dependency_action
            )
        ],
    )

    if dependency_action == BLOCKED:
        expected = BLOCKED

    elif status == VALID:
        expected = (
            REUSE
            if dependency_action == REUSE
            else BLOCKED
        )

    elif status == MISSING:
        expected = EXECUTE

    else:
        expected = BLOCKED

    assert result.action == expected


@pytest.mark.parametrize(
    "allow_api",
    [False, True],
)
@pytest.mark.parametrize(
    "stage",
    list(PipelineStage),
)
def test_api_permission(
    allow_api,
    stage,
):

    checkpoint = make_checkpoint(
        stage,
        MISSING,
        1 if stage in BATCH_STAGES else None,
    )

    result = ExecutionPlanner.decide_action(
        checkpoint,
        make_options(
            allow_api=allow_api
        ),
    )

    if stage == PipelineStage.RESEARCH:
        expected = BLOCKED

    elif stage in API_STAGES and not allow_api:
        expected = BLOCKED

    else:
        expected = EXECUTE

    assert result.action == expected

    assert result.requires_api == (
        expected == EXECUTE
        and stage in API_STAGES
    )


@pytest.fixture
def prepared():

    validator = Mock()

    statuses = {}

    def validate(
        stage,
        research_id,
        batch_id=None,
    ):

        assert research_id == RID

        return make_checkpoint(
            stage,
            statuses.get(
                (stage, batch_id),
                VALID,
            ),
            batch_id,
        )

    for stage, method_name in (
        ExecutionPlanner.VALIDATOR_METHODS.items()
    ):

        def handler(
            research_id,
            batch_id=None,
            stage=stage,
        ):

            return validate(
                stage,
                research_id,
                batch_id,
            )

        setattr(
            validator,
            method_name,
            Mock(side_effect=handler),
        )

    validator.read_snapshot.return_value = {
        "research_id": RID,
    }

    validator.build_expected_batches.return_value = [
        Mock(batch_id=1),
        Mock(batch_id=2),
    ]

    inspector = validator.inspector

    inspector.discover_all_batch_ids.return_value = [
        1,
        2,
    ]

    inspector.inspect_checkpoint.return_value = (
        make_checkpoint(
            PipelineStage.REPORT,
            MISSING,
        )
    )

    planner = ExecutionPlanner(
        validator=validator
    )

    return planner, validator, statuses


def actions_by_key(plan):

    return {
        item.checkpoint.key: item.action
        for item in plan.stages
    }


@pytest.mark.parametrize(
    "dry_run",
    [False, True],
)
def test_full_reuse_plan(
    prepared,
    dry_run,
):

    planner, _, _ = prepared

    plan = planner.build_plan(
        make_options(
            dry_run=dry_run
        )
    )

    assert len(plan.stages) == 13

    assert all(
        item.action == REUSE
        for item in plan.stages
    )

    assert plan.api_stage_count == 0
    assert plan.blocked is False
    assert plan.executable == (not dry_run)


def test_stage_order(prepared):

    planner, _, _ = prepared

    plan = planner.build_plan(
        make_options()
    )

    expected = [
        (PipelineStage.RESEARCH, None),
        (PipelineStage.NORMALIZATION, None),
    ]

    for batch_id in (1, 2):

        expected.extend(
            (stage, batch_id)
            for stage in planner.BATCH_ORDER
        )

    expected.append(
        (PipelineStage.REPORT, None)
    )

    actual = [
        (
            item.checkpoint.stage,
            item.checkpoint.batch_id,
        )
        for item in plan.stages
    ]

    assert actual == expected


@pytest.mark.parametrize(
    "allow_api",
    [False, True],
)
def test_partial_normalization_plan(
    prepared,
    allow_api,
):

    planner, validator, statuses = prepared

    statuses[
        PipelineStage.NORMALIZATION,
        None,
    ] = MISSING

    validator.inspector \
        .discover_all_batch_ids \
        .return_value = []

    plan = planner.build_plan(
        make_options(
            allow_api=allow_api
        )
    )

    assert len(plan.stages) == 2

    assert plan.stages[0].action == REUSE

    assert plan.stages[1].action == (
        EXECUTE if allow_api else BLOCKED
    )

    assert plan.api_stage_count == (
        1 if allow_api else 0
    )

    validator.build_expected_batches \
        .assert_not_called()

    validator.validate_evidence \
        .assert_not_called()

    validator.validate_report \
        .assert_not_called()


@pytest.mark.parametrize(
    "status",
    [MISSING, PRESENT, INVALID, STALE],
)
def test_unusable_research(
    prepared,
    status,
):

    planner, validator, statuses = prepared

    statuses[
        PipelineStage.RESEARCH,
        None,
    ] = status

    statuses[
        PipelineStage.NORMALIZATION,
        None,
    ] = MISSING

    validator.inspector \
        .discover_all_batch_ids \
        .return_value = []

    plan = planner.build_plan(
        make_options(
            allow_api=True
        )
    )

    assert len(plan.stages) == 2

    assert all(
        item.action == BLOCKED
        for item in plan.stages
    )

    assert plan.blocked is True
    assert plan.executable is False
    assert plan.api_stage_count == 0


@pytest.mark.parametrize(
    "status",
    [PRESENT, INVALID, STALE],
)
def test_unusable_normalization(
    prepared,
    status,
):

    planner, validator, statuses = prepared

    statuses[
        PipelineStage.NORMALIZATION,
        None,
    ] = status

    validator.inspector \
        .discover_all_batch_ids \
        .return_value = []

    plan = planner.build_plan(
        make_options(
            allow_api=True
        )
    )

    assert len(plan.stages) == 2
    assert plan.stages[0].action == REUSE
    assert plan.stages[1].action == BLOCKED
    assert plan.blocked is True


@pytest.mark.parametrize(
    "allow_api",
    [False, True],
)
def test_missing_batch_chain(
    prepared,
    allow_api,
):

    planner, _, statuses = prepared

    for stage in planner.BATCH_ORDER:

        statuses[stage, 1] = MISSING

    statuses[
        PipelineStage.REPORT,
        None,
    ] = MISSING

    plan = planner.build_plan(
        make_options(
            allow_api=allow_api
        )
    )

    actions = actions_by_key(plan)

    expected = (
        EXECUTE if allow_api else BLOCKED
    )

    for stage in planner.BATCH_ORDER:

        assert actions[
            f"{stage.value}:001"
        ] == expected

        assert actions[
            f"{stage.value}:002"
        ] == REUSE

    assert actions["report"] == expected

    assert plan.api_stage_count == (
        2 if allow_api else 0
    )

    assert plan.blocked == (not allow_api)


def test_resume_missing_assessment(
    prepared,
):

    planner, _, statuses = prepared

    statuses[
        PipelineStage.ASSESSMENT,
        2,
    ] = MISSING

    statuses[
        PipelineStage.REPORT,
        None,
    ] = MISSING

    plan = planner.build_plan(
        make_options(
            allow_api=True
        )
    )

    actions = actions_by_key(plan)

    assert actions[
        "assessment:002"
    ] == EXECUTE

    assert actions["report"] == EXECUTE

    assert sum(
        action == REUSE
        for action in actions.values()
    ) == 11

    assert plan.api_stage_count == 1
    assert plan.blocked is False


def test_offline_report_generation(
    prepared,
):

    planner, _, statuses = prepared

    statuses[
        PipelineStage.REPORT,
        None,
    ] = MISSING

    plan = planner.build_plan(
        make_options()
    )

    assert plan.stages[-1].action == EXECUTE

    assert plan.api_stage_count == 0

    assert plan.blocked is False
    assert plan.executable is True


@pytest.mark.parametrize(
    "status",
    [PRESENT, INVALID, STALE],
)
def test_blocked_batch_propagation(
    prepared,
    status,
):

    planner, _, statuses = prepared

    statuses[
        PipelineStage.MAPPING,
        1,
    ] = status

    for stage in (
        PipelineStage.SOURCE_QUALITY,
        PipelineStage.ASSESSMENT_INPUT,
        PipelineStage.ASSESSMENT,
    ):

        statuses[stage, 1] = MISSING

    statuses[
        PipelineStage.REPORT,
        None,
    ] = MISSING

    plan = planner.build_plan(
        make_options(
            allow_api=True
        )
    )

    actions = actions_by_key(plan)

    assert actions["evidence:001"] == REUSE

    for stage in (
        PipelineStage.MAPPING,
        PipelineStage.SOURCE_QUALITY,
        PipelineStage.ASSESSMENT_INPUT,
        PipelineStage.ASSESSMENT,
    ):

        assert actions[
            f"{stage.value}:001"
        ] == BLOCKED

    assert actions["report"] == BLOCKED
    assert actions["assessment:002"] == REUSE

    assert plan.blocked is True
    assert plan.executable is False


def test_valid_child_with_missing_parent(
    prepared,
):

    planner, _, statuses = prepared

    statuses[
        PipelineStage.EVIDENCE,
        1,
    ] = MISSING

    plan = planner.build_plan(
        make_options(
            allow_api=True
        )
    )

    actions = actions_by_key(plan)

    assert actions["evidence:001"] == EXECUTE
    assert actions["mapping:001"] == BLOCKED
    assert actions["report"] == BLOCKED


def test_orphan_batch_detection(
    prepared,
):

    planner, _, statuses = prepared

    statuses[
        PipelineStage.NORMALIZATION,
        None,
    ] = MISSING

    with pytest.raises(
        ValueError,
        match="Downstream checkpoints exist",
    ):

        planner.build_plan(
            make_options(
                allow_api=True
            )
        )


def test_orphan_report_detection(
    prepared,
):

    planner, validator, statuses = prepared

    statuses[
        PipelineStage.NORMALIZATION,
        None,
    ] = MISSING

    validator.inspector \
        .discover_all_batch_ids \
        .return_value = []

    validator.inspector \
        .inspect_checkpoint \
        .return_value = make_checkpoint(
            PipelineStage.REPORT,
            PRESENT,
        )

    with pytest.raises(
        ValueError,
        match="Downstream checkpoints exist",
    ):

        planner.build_plan(
            make_options(
                allow_api=True
            )
        )


def test_unexpected_batch_detection(
    prepared,
):

    planner, validator, _ = prepared

    validator.inspector \
        .discover_all_batch_ids \
        .return_value = [1, 2, 3]

    with pytest.raises(
        ValueError,
        match="Unexpected batch checkpoints",
    ):

        planner.build_plan(
            make_options()
        )


@pytest.mark.parametrize(
    "batch_ids",
    [
        [],
        [2],
        [1, 3],
        [1, 1],
        [2, 1],
    ],
)
def test_invalid_batch_sequence(
    prepared,
    batch_ids,
):

    planner, validator, _ = prepared

    validator.build_expected_batches.return_value = [
        Mock(batch_id=batch_id)
        for batch_id in batch_ids
    ]

    with pytest.raises(ValueError):

        planner.get_expected_batch_ids(
            make_checkpoint(
                PipelineStage.NORMALIZATION
            )
        )


def test_expected_batches_require_normalization(
    prepared,
):

    planner, _, _ = prepared

    with pytest.raises(
        ValueError,
        match="Expected normalization",
    ):

        planner.get_expected_batch_ids(
            make_checkpoint(
                PipelineStage.RESEARCH
            )
        )


@pytest.mark.parametrize(
    "status",
    [MISSING, PRESENT, INVALID, STALE],
)
def test_expected_batches_require_valid(
    prepared,
    status,
):

    planner, _, _ = prepared

    with pytest.raises(
        ValueError,
        match="Normalization must be valid",
    ):

        planner.get_expected_batch_ids(
            make_checkpoint(
                PipelineStage.NORMALIZATION,
                status,
            )
        )


def test_validator_stage_mismatch(
    prepared,
):

    planner, validator, _ = prepared

    validator.validate_research.side_effect = None

    validator.validate_research.return_value = (
        make_checkpoint(
            PipelineStage.NORMALIZATION
        )
    )

    with pytest.raises(
        ValueError,
        match="unexpected stage",
    ):

        planner.validate_checkpoint(
            RID,
            PipelineStage.RESEARCH,
        )


def test_validator_batch_mismatch(
    prepared,
):

    planner, validator, _ = prepared

    validator.validate_evidence.side_effect = None

    validator.validate_evidence.return_value = (
        make_checkpoint(
            PipelineStage.EVIDENCE,
            VALID,
            2,
        )
    )

    with pytest.raises(
        ValueError,
        match="unexpected batch ID",
    ):

        planner.validate_checkpoint(
            RID,
            PipelineStage.EVIDENCE,
            1,
        )


def test_dry_run_with_execution_actions(
    prepared,
):

    planner, _, statuses = prepared

    statuses[
        PipelineStage.REPORT,
        None,
    ] = MISSING

    plan = planner.build_plan(
        make_options(
            dry_run=True
        )
    )

    assert plan.stages[-1].action == EXECUTE
    assert plan.blocked is False
    assert plan.executable is False


def test_repeatable_plan(prepared):

    planner, _, _ = prepared

    options = make_options()

    first = planner.build_plan(options)
    second = planner.build_plan(options)

    assert first == second


def test_options_not_mutated(prepared):

    planner, _, _ = prepared

    options = make_options(
        dry_run=True
    )

    original = options.model_dump()

    planner.build_plan(options)

    assert options.model_dump() == original
