
import argparse

from unittest.mock import Mock

import pytest

from cli import verification


RESEARCH_ID = "a" * 32


@pytest.fixture
def parser():

    parser = argparse.ArgumentParser()

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    verification.register_verification_commands(
        commands
    )

    return parser


@pytest.mark.parametrize(
    "command",
    ["report", "status", "inspect"],
)
def test_parse_commands(parser, command):

    args = parser.parse_args([
        "verify",
        command,
        "--research-id",
        RESEARCH_ID,
    ])

    assert args.command == "verify"
    assert args.verify_command == command
    assert args.research_id == RESEARCH_ID


def test_report_dry_run(parser):

    args = parser.parse_args([
        "verify",
        "report",
        "--research-id",
        RESEARCH_ID,
        "--dry-run",
    ])

    assert args.dry_run is True


def test_report_default(parser):

    args = parser.parse_args([
        "verify",
        "report",
        "--research-id",
        RESEARCH_ID,
    ])

    assert args.dry_run is False


def test_inspect_claim_id(parser):

    args = parser.parse_args([
        "verify",
        "inspect",
        "--research-id",
        RESEARCH_ID,
        "--claim-id",
        "7",
    ])

    assert args.claim_id == 7


def test_inspect_sources(parser):

    args = parser.parse_args([
        "verify",
        "inspect",
        "--research-id",
        RESEARCH_ID,
        "--claim-id",
        "7",
        "--show-sources",
    ])

    assert args.show_sources is True


def test_inspect_defaults(parser):

    args = parser.parse_args([
        "verify",
        "inspect",
        "--research-id",
        RESEARCH_ID,
    ])

    assert args.claim_id is None
    assert args.show_sources is False


@pytest.mark.parametrize(
    "command",
    ["report", "status", "inspect"],
)
def test_research_id_required(
    parser,
    command,
):

    with pytest.raises(SystemExit) as exc:

        parser.parse_args([
            "verify",
            command,
        ])

    assert exc.value.code == 2


def test_subcommand_required(parser):

    with pytest.raises(SystemExit):

        parser.parse_args(["verify"])


def test_invalid_claim_id_type(parser):

    with pytest.raises(SystemExit):

        parser.parse_args([
            "verify",
            "inspect",
            "--research-id",
            RESEARCH_ID,
            "--claim-id",
            "invalid",
        ])


@pytest.mark.parametrize(
    "command",
    ["report", "status", "inspect"],
)
def test_dispatch(
    monkeypatch,
    parser,
    command,
):

    handler = Mock()
    console = Mock()

    monkeypatch.setattr(
        verification,
        f"handle_{command}",
        handler,
    )

    args = parser.parse_args([
        "verify",
        command,
        "--research-id",
        RESEARCH_ID,
    ])

    verification.handle_verification_command(
        args,
        console,
    )

    handler.assert_called_once_with(
        args,
        console,
    )


def test_unknown_command():

    args = argparse.Namespace(
        verify_command="invalid"
    )

    with pytest.raises(
        ValueError,
        match="Unknown verification command",
    ):

        verification.handle_verification_command(
            args,
            Mock(),
        )


def test_sources_require_claim_id():

    args = argparse.Namespace(
        research_id=RESEARCH_ID,
        claim_id=None,
        show_sources=True,
    )

    with pytest.raises(
        ValueError,
        match="requires --claim-id",
    ):

        verification.handle_inspect(
            args,
            Mock(),
        )


@pytest.mark.parametrize(
    "claim_id",
    [0, -1],
)
def test_nonpositive_claim_id(claim_id):

    args = argparse.Namespace(
        research_id=RESEARCH_ID,
        claim_id=claim_id,
        show_sources=False,
    )

    with pytest.raises(
        ValueError,
        match="Claim ID must be positive",
    ):

        verification.handle_inspect(
            args,
            Mock(),
        )


def test_missing_claim():

    report = Mock()
    report.claims = []

    with pytest.raises(
        ValueError,
        match="Claim not found",
    ):

        verification.show_claim_details(
            report,
            999,
            False,
            Mock(),
        )


def test_invalid_status_research_id():

    args = argparse.Namespace(
        research_id="../invalid"
    )

    with pytest.raises(
        ValueError,
        match="Invalid research ID",
    ):

        verification.handle_status(
            args,
            Mock(),
        )
